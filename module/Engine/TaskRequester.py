import importlib
import json
import re
import threading
import time
from typing import Any, Iterable, Literal

from base.Base import Base
from module.Secret.SecretStore import SecretStore
from base.VersionManager import VersionManager
from base.compat import StrEnum
from module.Config import Config
from module.Engine.API import BingTranslate, IndexTranslate
from module.Engine.DegradationDetector import DegradationDetector
from module.Engine.Engine import Engine
from module.Localizer.Localizer import Localizer
from module.ProxySettings import create_httpx_client, default_http_timeout, proxies_for_url, resolve_proxy_url
from module.Engine import LiveActivity


class ThinkingLevel(StrEnum):
    """思考挡位枚举"""

    OFF = "OFF"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    MAX = "MAX"


ResponseShape = Literal["none", "json_object"]


class _LazyModule:
    """首次使用时再导入供应商 SDK，避免打开应用时阻塞主线程。"""

    def __init__(self, module_name: str) -> None:
        self._module_name = module_name
        self._module: Any | None = None

    def _load(self) -> Any:
        if self._module is None:
            self._module = importlib.import_module(self._module_name)
        return self._module

    def __getattr__(self, name: str) -> Any:
        return getattr(self._load(), name)


# 保留模块级名称，兼容现有测试的 monkeypatch 路径；真实导入延迟到请求阶段。
anthropic = _LazyModule("anthropic")
httpx = _LazyModule("httpx")
openai = _LazyModule("openai")
genai = _LazyModule("google.genai")
types = _LazyModule("google.genai.types")
pygtrans = _LazyModule("pygtrans")


class TaskRequester(Base):

    @classmethod
    def resolve_output_token_limit(cls, config, platform) -> int:
        """Resolve translation output independently from the source batch budget."""
        default = cls.DEFAULT_MAX_OUTPUT_TOKENS
        if (
            platform.get("api_format") == Base.APIFormat.GOOGLE
            and cls.RE_GEMINI_2_5_FLASH.search(str(platform.get("model") or ""))
        ):
            default = cls.GOOGLE_GEMINI_25_FLASH_MAX_OUTPUT_TOKENS
        configured = int(getattr(config, "max_output_tokens", 0) or 0)
        budget = configured if configured > 0 else max(default, int(config.token_threshold))
        # Respect explicitly supplied model metadata; do not guess limits from names.
        for key in ("max_output_tokens", "max_completion_tokens", "output_token_limit"):
            limit = platform.get(key)
            if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0:
                budget = min(budget, limit)
        return budget

    def _output_token_limit(self) -> int:
        return self.resolve_output_token_limit(self.config, self.platform)

    # 密钥索引
    API_KEY_INDEX: int = 0
    MAX_REQUEST_RETRY: int = 3
    FREE_QUOTA_NOTIFIED: set[str] = set()
    RE_FREE_QUOTA = re.compile(
        r"\b(?:too many (?:requests|429)|rate[ _-]?limit(?:ed|ing)?|resource[ _-]exhausted|"
        r"quota(?:[ _-](?:exceeded|exhausted|limit))?|request limit|unusual traffic|"
        r"throttl(?:ed|ing)|(?:http(?: error)?|status(?: code)?|error)[:= ]*429)\b|"
        r"限流|频率限制|请求(?:过多|过于频繁|次数超限)|请求频繁|配额|额度(?:不足|已用完|耗尽|限制|超限)",
        re.IGNORECASE,
    )
    DEFAULT_MAX_OUTPUT_TOKENS: int = 4 * 1024
    GOOGLE_GEMINI_25_FLASH_MAX_OUTPUT_TOKENS: int = 16 * 1024
    TRANSLATION_RESULT_SCHEMA: dict[str, Any] = {
        "type": "object",
        "properties": {
            "translations": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "request_index": {
                            "type": "integer",
                            "minimum": 0,
                        },
                        "text": {"type": "string"},
                    },
                    "required": ["request_index", "text"],
                    "additionalProperties": False,
                },
            },
            "new_glossary": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "src": {"type": "string"},
                        "dst": {"type": "string"},
                        "info": {"type": "string"},
                    },
                    "required": ["src", "dst"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["translations"],
        "additionalProperties": False,
    }

    # 连接缓存（用于停止任务时快速中断网络请求）
    CLIENT_REGISTRY: dict[tuple[str, str, Base.APIFormat, int], Any] = {}
    CLIENT_GENERATIONS: dict[tuple[str, str, Base.APIFormat, int], int] = {}
    CLIENT_GENERATION: int = 0
    CLIENT_GENERATION_LOCK: threading.Lock = threading.Lock()
    # 上一次建连时使用的代理地址；变化时立刻废弃整池连接。
    _last_proxy_url: str = ""

    # 当前翻译运行的取消标记。停止任务时先设置标记，再异步关闭客户端，
    # 这样重试等待和流式请求可以立即返回，不必等待网络超时。
    CANCEL_EVENT: threading.Event = threading.Event()

    # 取消标记按线程对象隔离。全局 CANCEL_EVENT 需要在新一轮任务开始时
    # 清除；保留旧线程对象集合可以避免旧请求在新一轮开始后继续发起网络
    # 请求或写回缓存，同时不会误伤新建的线程。
    CANCELLED_THREADS: set[threading.Thread] = set()
    CANCELLED_THREADS_LOCK: threading.Lock = threading.Lock()

    # 每轮翻译都有独立取消事件。线程池工作线程通过线程局部上下文绑定
    # 对应事件，避免新一轮 reset 清除全局事件后让旧请求重新继续。
    RUN_CANCEL_CONTEXT = threading.local()

    # qwen3_instruct_8b_q6k（本地/Sakura 常见命名）
    RE_QWEN3: re.Pattern = re.compile(r"qwen3", flags = re.IGNORECASE)

    # qwen3.5（OpenAI 兼容接口常见命名）
    RE_QWEN3_5: re.Pattern = re.compile(r"qwen3(?:\.|-)?5", flags = re.IGNORECASE)

    # gemini-2.5-pro
    RE_GEMINI_2_5_PRO: re.Pattern = re.compile(r"gemini-2\.5-pro", flags = re.IGNORECASE)

    # gemini-2.5-flash
    RE_GEMINI_2_5_FLASH: re.Pattern = re.compile(r"gemini-2\.5-flash", flags = re.IGNORECASE)

    # gemini-3-pro
    RE_GEMINI_3_PRO: re.Pattern = re.compile(r"gemini-3-pro", flags = re.IGNORECASE)

    # gemini-3-flash
    RE_GEMINI_3_FLASH: re.Pattern = re.compile(r"gemini-3-flash", flags = re.IGNORECASE)

    # gemini-3.1-pro
    RE_GEMINI_3_1_PRO: re.Pattern = re.compile(r"gemini-3\.1-pro", flags = re.IGNORECASE)

    # gpt-5 系列
    RE_GPT5: re.Pattern = re.compile(r"gpt-5", flags = re.IGNORECASE)

    # doubao-seed 系列（兼容 2.0 / 2-0 两种写法）
    RE_DOUBAO: tuple[re.Pattern, ...] = (
        re.compile(r"doubao-seed-1(?:\.|-)6", flags = re.IGNORECASE),
        re.compile(r"doubao-seed-1(?:\.|-)8", flags = re.IGNORECASE),
        re.compile(r"doubao-seed-2(?:\.|-)0", flags = re.IGNORECASE),
    )

    # thinking.type 系列（GLM / Kimi / DeepSeek）
    RE_THINKING: tuple[re.Pattern, ...] = (
        re.compile(r"glm", flags = re.IGNORECASE),
        re.compile(r"kimi", flags = re.IGNORECASE),
        re.compile(r"deepseek", flags = re.IGNORECASE),
    )

    # Claude
    RE_CLAUDE: tuple[re.Pattern] = (
        re.compile(r"claude-3-7-sonnet", flags = re.IGNORECASE),
        re.compile(r"claude-opus-4-0", flags = re.IGNORECASE),
        re.compile(r"claude-sonnet-4-0", flags = re.IGNORECASE),
    )

    # o1 o3-mini o4-mini-20240406
    RE_O_SERIES: re.Pattern = re.compile(r"o\d$|o\d-", flags = re.IGNORECASE)

    # 正则
    RE_LINE_BREAK: re.Pattern = re.compile(r"\n+")
    RE_JSONLINE_FENCE: re.Pattern = re.compile(r"```(?:json|jsonline)\s*(.*?)\s*```", flags = re.IGNORECASE | re.DOTALL)
    RE_INLINE_JSON_OBJECT: re.Pattern = re.compile(r"\{[^{}]+\}")

    # 客户端注册表锁。请求入口历史上会在调用 get_client() 前先持锁，
    # get_client() 自身也需要检查/更新注册表，因此必须使用可重入锁，
    # 否则真实网络请求会在首次建连时自锁死。
    LOCK: threading.RLock = threading.RLock()

    @classmethod
    def _is_client_closed(cls, client: Any) -> bool:
        """尽量兼容不同 SDK，判断底层客户端是否已关闭。"""
        if client is None:
            return True

        try:
            direct_flag = getattr(client, "is_closed", None)
            if isinstance(direct_flag, bool):
                return direct_flag
        except Exception:
            pass

        inner = getattr(client, "_client", None)
        if inner is not None:
            try:
                inner_flag = getattr(inner, "is_closed", None)
                if isinstance(inner_flag, bool):
                    return inner_flag
            except Exception:
                pass

        return False

    @classmethod
    def _discard_client(cls, url: str, key: str, format: Base.APIFormat, timeout: int, client: Any = None) -> None:
        """从缓存中移除指定客户端，并尽量安全关闭。"""
        cache_key = (url, key, format, timeout)

        with cls.LOCK:
            cached = cls.CLIENT_REGISTRY.get(cache_key)
            # 旧请求可能在新一轮已经注册同键客户端后才收到“连接已关闭”
            # 异常。此时只能关闭旧请求实际使用的对象，不能摘掉新客户端。
            if client is None or cached is client:
                cached = cls.CLIENT_REGISTRY.pop(cache_key, None)
                cls.CLIENT_GENERATIONS.pop(cache_key, None)
            else:
                cached = None

        target = client if client is not None else cached
        if target is None:
            return

        try:
            close = getattr(target, "close", None)
            if callable(close):
                close()
        except Exception:
            pass

    @classmethod
    def _take_all_clients(cls) -> list[Any]:
        """在锁内摘除客户端；实际关闭必须在锁外执行。"""
        with cls.LOCK:
            clients: list[Any] = []
            seen: set[int] = set()
            for client in cls.CLIENT_REGISTRY.values():
                identity = id(client)
                if identity in seen:
                    continue
                seen.add(identity)
                clients.append(client)
            cls.CLIENT_REGISTRY.clear()
            cls.CLIENT_GENERATIONS.clear()
            return clients

    @classmethod
    def _advance_client_generation(cls) -> int:
        """切换客户端代次，返回停止前的代次。"""
        with cls.CLIENT_GENERATION_LOCK:
            cutoff = cls.CLIENT_GENERATION
            cls.CLIENT_GENERATION = cls.CLIENT_GENERATION + 1
            return cutoff

    @classmethod
    def _current_client_generation(cls) -> int:
        with cls.CLIENT_GENERATION_LOCK:
            return cls.CLIENT_GENERATION

    @classmethod
    def _take_clients_before_generation(cls, cutoff: int) -> list[Any]:
        """只摘取停止前的客户端，避免迟到清理关闭新一轮连接。"""
        with cls.LOCK:
            clients: list[Any] = []
            seen: set[int] = set()
            for cache_key, client in list(cls.CLIENT_REGISTRY.items()):
                generation = cls.CLIENT_GENERATIONS.get(cache_key, 0)
                if generation > cutoff:
                    continue
                identity = id(client)
                if identity not in seen:
                    seen.add(identity)
                    clients.append(client)
                cls.CLIENT_REGISTRY.pop(cache_key, None)
                cls.CLIENT_GENERATIONS.pop(cache_key, None)
            return clients

    @classmethod
    def _close_clients(cls, clients: list[Any]) -> None:
        """关闭一组客户端；此方法不持有客户端注册表锁。"""
        for client in clients:
            try:
                close = getattr(client, "close", None)
                if callable(close):
                    close()
            except Exception:
                # 关闭阶段的异常不能阻止其他连接继续释放。
                pass

    @classmethod
    def _close_stream(cls, stream: Any) -> None:
        """安全关闭流对象；不同 SDK 可能没有 close 方法。"""
        try:
            close = getattr(stream, "close", None)
            if callable(close):
                close()
        except Exception:
            # 取消阶段以尽快退出为先，流关闭异常不能掩盖取消结果。
            pass

    def __init__(self, config: Config, platform: dict[str, Any], current_round: int) -> None:
        super().__init__()

        # 初始化
        self.config = config
        self.platform = platform
        self.current_round = current_round
        self.thinking_level = self.resolve_thinking_level(self.platform.get("thinking"))
        self.last_error_message = ""
        self.last_request_metrics: dict[str, object] = {}
        self.last_finish_reason = ""
        self._agent_requester = None
        self._llm_trace_id = ""

    def request_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[Any],
        *,
        on_text_delta=None,
        on_reasoning_delta=None,
    ):
        """调用与翻译请求隔离的 Agent 工具通道。"""
        from module.Agent.AgentRequester import AgentRequester

        if self._agent_requester is None:
            self._agent_requester = AgentRequester(
                self.config,
                self.platform,
                thinking_level=self.thinking_level,
            )
        if on_text_delta is None and on_reasoning_delta is None:
            return self._agent_requester.request_tools(messages, tools)
        return self._agent_requester.request_tools(
            messages,
            tools,
            on_text_delta=on_text_delta,
            on_reasoning_delta=on_reasoning_delta,
        )

    def request_text(
        self,
        messages: list[dict[str, Any]],
        *,
        on_text_delta=None,
        on_reasoning_delta=None,
    ):
        """调用与翻译请求隔离的纯文本通道，供上下文摘要使用。"""
        from module.Agent.AgentRequester import AgentRequester

        if self._agent_requester is None:
            self._agent_requester = AgentRequester(
                self.config,
                self.platform,
                thinking_level=self.thinking_level,
            )
        if on_text_delta is None and on_reasoning_delta is None:
            return self._agent_requester.request_text(messages)
        return self._agent_requester.request_text(
            messages,
            on_text_delta=on_text_delta,
            on_reasoning_delta=on_reasoning_delta,
        )

    def cancel_tools(self) -> None:
        """只取消当前 Agent 请求，不设置翻译全局取消标记。"""
        if self._agent_requester is not None:
            self._agent_requester.cancel()

    def close_tools(self) -> None:
        """释放当前 Agent 请求的客户端，不改变取消状态。"""
        if self._agent_requester is not None:
            self._agent_requester.close()
            self._agent_requester = None

    @classmethod
    def resolve_thinking_level(cls, thinking: Any) -> ThinkingLevel:
        """兼容旧布尔配置与新思考挡位配置，统一解析为 ThinkingLevel。"""

        if isinstance(thinking, dict):
            level = str(thinking.get("level", "OFF")).upper().strip()
            try:
                return ThinkingLevel(level)
            except ValueError:
                return ThinkingLevel.OFF

        if thinking == True:
            return ThinkingLevel.HIGH

        return ThinkingLevel.OFF

    # 重置
    @classmethod
    def reset(cls) -> None:
        # 停止超时后迟到的旧翻译线程不能重置全局客户端；否则它可能在新轮
        # 已开始后关闭新轮连接。该线程会在后续取消检查处自行退出。
        if cls._is_current_thread_cancelled() or cls._is_bound_run_cancelled():
            return
        cls._advance_client_generation()
        cls.API_KEY_INDEX: int = 0
        # 先取消旧请求，再同步释放旧连接；新一轮开始前清除标记。
        cls.CANCEL_EVENT.set()
        cls.close_all_clients()
        cls.CANCEL_EVENT.clear()
        with cls.LOCK:
            cls.FREE_QUOTA_NOTIFIED.clear()
        cls._prune_cancelled_threads()

    @classmethod
    def _prune_cancelled_threads(cls) -> None:
        """清理已经退出的旧线程，避免取消集合无限增长。"""
        with cls.CANCELLED_THREADS_LOCK:
            cls.CANCELLED_THREADS = {
                thread
                for thread in cls.CANCELLED_THREADS
                if thread.is_alive()
            }

    @classmethod
    def _mark_cancelled_threads(
        cls,
        threads: Iterable[threading.Thread] | None = None,
    ) -> None:
        """登记本轮已有工作线程，使其与后续任务的取消状态隔离。"""
        if threads is None:
            threads = (
                thread
                for thread in threading.enumerate()
                if thread.name.startswith(Engine.TASK_PREFIX)
            )
        with cls.CANCELLED_THREADS_LOCK:
            cls.CANCELLED_THREADS.update(thread for thread in threads if thread is not None)

    @classmethod
    def _is_current_thread_cancelled(cls) -> bool:
        current = threading.current_thread()
        with cls.CANCELLED_THREADS_LOCK:
            cancelled = current in cls.CANCELLED_THREADS
            if not cancelled:
                # 顺便回收已经结束的旧线程引用。
                cls.CANCELLED_THREADS = {
                    thread
                    for thread in cls.CANCELLED_THREADS
                    if thread.is_alive()
                }
            return cancelled

    @classmethod
    def bind_run_cancel_event(cls, event: threading.Event | None) -> None:
        """把当前线程绑定到一次翻译运行的独立取消事件。"""
        cls.RUN_CANCEL_CONTEXT.event = event

    @classmethod
    def unbind_run_cancel_event(cls) -> None:
        """清理当前线程的运行取消上下文，供线程池复用该线程。"""
        if hasattr(cls.RUN_CANCEL_CONTEXT, "event"):
            del cls.RUN_CANCEL_CONTEXT.event

    @classmethod
    def _is_bound_run_cancelled(cls) -> bool:
        event = getattr(cls.RUN_CANCEL_CONTEXT, "event", None)
        return bool(event is not None and event.is_set())

    @classmethod
    def is_cancel_requested(cls) -> bool:
        """判断当前请求是否已被用户取消。"""
        if (
            cls._is_bound_run_cancelled()
            or cls._is_current_thread_cancelled()
            or cls.CANCEL_EVENT.is_set()
        ):
            return True
        try:
            return Engine.get().get_status() == Engine.Status.STOPPING
        except Exception:
            return False

    @classmethod
    def cancel_all_clients(
        cls,
        *,
        asynchronous: bool = True,
        threads: Iterable[threading.Thread] | None = None,
    ) -> threading.Thread | None:
        """设置取消标记并释放连接；默认不阻塞调用方线程。"""
        cutoff = cls._advance_client_generation()
        cls._mark_cancelled_threads(threads)
        cls.CANCEL_EVENT.set()
        if asynchronous:
            return cls.close_all_clients_async(cutoff = cutoff)
        cls.close_all_clients()
        return None

    # 关闭所有客户端连接（用于停止任务时快速中断网络请求）
    @classmethod
    def close_all_clients(cls) -> None:
        # 不能在 LOCK 内调用第三方 SDK 的 close()：请求线程的异常清理也
        # 需要同一把锁，某些 SDK 会因此形成锁互等或长时间阻塞。
        cls._close_clients(cls._take_all_clients())

    @classmethod
    def close_all_clients_async(cls, *, cutoff: int | None = None) -> threading.Thread | None:
        """异步关闭所有客户端，供 UI 停止操作使用。"""
        # 摘取注册表本身也需要等待 LOCK，必须和第三方 close 一起放到后台；
        # 否则请求线程正创建客户端时，Qt 停止回调仍可能卡在锁等待上。
        if cutoff is None:
            # 为“直接调用异步清理”建立代次屏障。否则新客户端可能在
            # 清理线程尚未取得 LOCK 时沿用同一代次，随后被误摘取关闭。
            cutoff = cls._advance_client_generation()

        def close_snapshot() -> None:
            cls._close_clients(cls._take_clients_before_generation(cutoff))

        thread = threading.Thread(
            target = close_snapshot,
            # 客户端释放线程不是翻译工作线程，不能被 Engine 的任务计数器
            # 纳入停止等待条件，否则 SDK close() 阻塞时 watcher 会误判仍有任务。
            name = "REN_TRANSLATION_CLIENT_CLOSE",
            daemon = True,
        )
        thread.start()
        return thread

    @classmethod
    def get_key(cls, keys: list[str]) -> str:
        key: str = ""

        if len(keys) == 0:
            key = "no_key_required"
        elif len(keys) == 1:
            key = keys[0]
        else:
            key = keys[cls.API_KEY_INDEX % len(keys)]
            cls.API_KEY_INDEX = cls.API_KEY_INDEX + 1

        return key

    # 获取客户端
    @classmethod
    def get_client(cls, url: str, key: str, format: Base.APIFormat, timeout: int, proxy_url: str | None = None):
        # connect (连接超时):
        #   建议值: 5.0 到 10.0 秒。
        #   解释: 建立到 LLM API 服务器的 TCP 连接。通常这个过程很快，但网络波动时可能需要更长时间。设置过短可能导致在网络轻微抖动时连接失败。
        # read (读取超时):
        #   建议值: 非常依赖具体场景。
        #   对于快速响应的简单任务（如分类、简单问答）：10.0 到 30.0 秒。
        #   对于中等复杂任务或中等长度输出：30.0 到 90.0 秒。
        #   对于复杂任务或长文本生成（如 GPT-4 生成大段代码或文章）：60.0 到 180.0 秒，甚至更长。
        #   解释: 这是从发送完请求到接收完整个响应体的最大时间。这是 LLM 请求中最容易超时的部分。你需要根据你的模型、提示和期望输出来估算一个合理的上限。强烈建议监控你的P95/P99响应时间来调整这个值。
        # write (写入超时):
        #   建议值: 5.0 到 10.0 秒。
        #   解释: 发送请求体（包含你的 prompt）到服务器的时间。除非你的 prompt 非常巨大（例如，包含超长上下文），否则这个过程通常很快。
        # pool (从连接池获取连接超时):
        #   建议值: 5.0 到 10.0 秒 (如果并发量高，可以适当增加)。
        #   解释: 如果你使用 httpx.Client 并且并发发起大量请求，可能会耗尽连接池中的连接。此参数定义了等待可用连接的最长时间。
        cache_key = (url, key, format, timeout)

        # 代理变了就作废旧连接池：旧客户端是按上一个代理（或直连）建立的，
        # 继续复用会让「改了代理设置却不生效」。不把代理塞进 cache_key，
        # 否则 _discard_client 那几处 4 元组查找会全部落空。
        if cls._last_proxy_url != (proxy_url or ""):
            cls._last_proxy_url = proxy_url or ""
            cls.close_all_clients()

        with cls.LOCK:
            cached = cls.CLIENT_REGISTRY.get(cache_key)
        if cached is not None:
            if cls._is_client_closed(cached):
                with cls.LOCK:
                    if cls.CLIENT_REGISTRY.get(cache_key) is cached:
                        cls.CLIENT_REGISTRY.pop(cache_key, None)
                        cls.CLIENT_GENERATIONS.pop(cache_key, None)
            else:
                try:
                    from module.Engine.LlmTrace import attach_sdk_http_observer

                    attach_sdk_http_observer(cached)
                except Exception:
                    pass
                return cached

        # 显式代理（以及「跟随系统代理」的 trust_env）必须落到 SDK 自己的 httpx
        # 客户端上，否则「网络代理」设置对 OpenAI / Anthropic / Google 全都不生效。
        if format == Base.APIFormat.INDEX_TRANSLATE:
            http_client = create_httpx_client(proxy_url, default_http_timeout(timeout), verify = IndexTranslate.tls_context())
        else:
            http_client = create_httpx_client(proxy_url, default_http_timeout(timeout))
        try:
            from module.Engine.LlmTrace import attach_sdk_http_observer

            attach_sdk_http_observer(http_client)
        except Exception:
            pass

        if format == Base.APIFormat.SAKURALLM:
            client = openai.OpenAI(
                base_url = url,
                api_key = key,
                timeout = httpx.Timeout(
                    read = timeout,
                    pool = 8.00,
                    write = 8.00,
                    connect = 8.00,
                ),
                max_retries = 1,
                http_client = http_client,
            )
        elif format == Base.APIFormat.GOOGLE:
            # https://github.com/googleapis/python-genai
            client = genai.Client(
                api_key = key,
                http_options = types.HttpOptions(
                    base_url = url,
                    timeout = timeout * 1000,
                    headers = {
                        "User-Agent": f"RenpyBox/{VersionManager.get().get_version()} (https://github.com/dclef/RenpyBox",
                    },
                    httpx_client = http_client,
                ),
            )
        elif format == Base.APIFormat.ANTHROPIC:
            client = anthropic.Anthropic(
                base_url = url,
                api_key = key,
                timeout = httpx.Timeout(
                    read = timeout,
                    pool = 8.00,
                    write = 8.00,
                    connect = 8.00,
                ),
                max_retries = 1,
                http_client = http_client,
            )
        elif format == Base.APIFormat.GOOGLEFREE:
            client = pygtrans.Translate(
                fmt = "text",
                timeout = timeout,
                trust_env = True,
                proxies = proxies_for_url(proxy_url),
                # ponytail: pygtrans 1.6.2 默认 UA 的 f-string 漏写 f 前缀，
                # 带花括号的非法 UA 会被新版 urllib3 拒绝，这里固定为文档推荐的稳定 UA。
                user_agent = "GoogleTranslate/6.18.0.06.376053713 (Linux; U; Android 11; GM1900)",
            )
            # pygtrans 未提供 close()，挂到 session 上以接入统一的客户端清理流程
            client.close = client.session.close
        else:
            client = openai.OpenAI(
                base_url = url,
                api_key = key,
                timeout = httpx.Timeout(
                    read = timeout,
                    pool = 8.00,
                    write = 8.00,
                    connect = 8.00,
                ),
                max_retries = 1,
                http_client = http_client,
            )

        duplicate: Any = None
        with cls.LOCK:
            existing = cls.CLIENT_REGISTRY.get(cache_key)
            if existing is not None and not cls._is_client_closed(existing):
                # 第三方 SDK 的 close 可能阻塞，不能在注册表锁内执行。
                duplicate = client
            else:
                cls.CLIENT_REGISTRY[cache_key] = client
                cls.CLIENT_GENERATIONS[cache_key] = cls._current_client_generation()
                try:
                    from module.Engine.LlmTrace import attach_sdk_http_observer

                    attach_sdk_http_observer(client)
                except Exception:
                    pass
                return client

        if duplicate is not None:
            try:
                close = getattr(duplicate, "close", None)
                if callable(close):
                    close()
            except Exception:
                pass
        return existing

    @staticmethod
    def _source_text_from_messages(messages) -> str:
        """只拼接 user 消息原文，供流式退化检测按原文放宽阈值。

        system 提示词里的分隔线会白白抬高阈值，所以不能算进去。
        messages 不是 list、元素不是 dict、user 内容不是 str、或没有 user 消息时返回空串。
        """
        if not isinstance(messages, list):
            return ""

        parts: list[str] = []
        for message in messages:
            if not isinstance(message, dict):
                return ""
            if message.get("role") != "user":
                continue
            content = message.get("content")
            if not isinstance(content, str):
                return ""
            parts.append(content)

        if parts == []:
            return ""
        return "\n".join(parts)

    def _translate_input_text(self, messages: list[dict]) -> str:
        """拼一份给追踪用的输入文本。翻译请求只把其中前 8KB 放进 trace。"""

        parts: list[str] = []
        for message in messages or []:
            if not isinstance(message, dict):
                parts.append(str(message))
                continue
            content = message.get("content")
            if not isinstance(content, str):
                content = "" if content is None else str(content)
            role = str(message.get("role") or "")
            parts.append(f"{role}: {content}" if role else content)
        return "\n".join(parts)

    def _ensure_request_metrics(self) -> dict[str, object]:
        metrics = getattr(self, "last_request_metrics", None)
        if not isinstance(metrics, dict):
            self.last_request_metrics = {}
        return self.last_request_metrics

    def _push_trace_metrics(self, **fields: Any) -> None:
        trace_id = str(getattr(self, "_llm_trace_id", "") or "")
        if not trace_id:
            return
        try:
            from module.Engine.LlmTrace import get_llm_trace_store

            get_llm_trace_store().update_metrics(trace_id, **fields)
        except Exception:
            return

    def _note_http_status(self, status: Any) -> None:
        try:
            value = int(status)
        except (TypeError, ValueError):
            return
        if value < 100 or value > 599:
            return
        metrics = self._ensure_request_metrics()
        metrics["http_status"] = value
        metrics["http_observation_supported"] = True
        self._push_trace_metrics(http_status=value)

    def _http_status_from(self, value: Any) -> int | None:
        seen: set[int] = set()
        current = value
        for _ in range(4):
            if current is None:
                return None
            marker = id(current)
            if marker in seen:
                return None
            seen.add(marker)
            for name in ("status_code", "status"):
                raw = getattr(current, name, None)
                if raw is None and isinstance(current, dict):
                    raw = current.get(name)
                try:
                    status = int(raw)
                except (TypeError, ValueError):
                    continue
                if 100 <= status <= 599:
                    return status
            current = (
                getattr(current, "response", None)
                or getattr(current, "_response", None)
                or getattr(current, "http_response", None)
                or getattr(current, "sdk_http_response", None)
                or getattr(current, "_raw_stream", None)
            )
        return None

    def _consume_http_observation(self, *, note_header_ttft: bool = False) -> None:
        try:
            from module.Engine.LlmTrace import consume_http_observation

            status, headers_at = consume_http_observation()
        except Exception:
            return
        if status is not None:
            self._note_http_status(status)
        if note_header_ttft:
            self._note_header_ttft(headers_at)

    def _note_header_ttft(self, headers_at: Any) -> None:
        metrics = self._ensure_request_metrics()
        if metrics.get("_ttft_noted"):
            return
        started = metrics.get("attempt_started_at")
        if not isinstance(started, (int, float)):
            started = metrics.get("logical_started_at")
        if not isinstance(started, (int, float)) or not isinstance(headers_at, (int, float)):
            return
        ms = round(max(0.0, (float(headers_at) - float(started)) * 1000), 3)
        samples = list(metrics.get("first_content_ms_samples") or [])
        samples.append(ms)
        metrics["first_content_ms_samples"] = samples
        metrics["_ttft_noted"] = True
        self._push_trace_metrics(ttft_ms=ms)

    def _note_http_from(self, value: Any) -> None:
        status = self._http_status_from(value)
        if status is not None:
            self._note_http_status(status)

    def _begin_attempt_metrics(self) -> None:
        metrics = self._ensure_request_metrics()
        metrics["attempt_started_at"] = time.perf_counter()
        metrics["_ttft_noted"] = False
        try:
            from module.Engine.LlmTrace import reset_http_observation

            reset_http_observation()
        except Exception:
            pass

    def _note_first_token(self) -> None:
        metrics = self._ensure_request_metrics()
        if metrics.get("_ttft_noted"):
            return
        started = metrics.get("attempt_started_at")
        if not isinstance(started, (int, float)):
            started = metrics.get("logical_started_at")
        if not isinstance(started, (int, float)):
            return
        ms = round(max(0.0, (time.perf_counter() - float(started)) * 1000), 3)
        samples = list(metrics.get("first_content_ms_samples") or [])
        samples.append(ms)
        metrics["first_content_ms_samples"] = samples
        metrics["_ttft_noted"] = True
        self._push_trace_metrics(ttft_ms=ms)

    def _trace_metrics_snapshot(self, elapsed_s: float, *, success: bool) -> dict[str, Any]:
        metrics = self._ensure_request_metrics()
        attempt = metrics.get("provider_attempt_count", 1)
        try:
            attempt_n = max(1, int(attempt))
        except (TypeError, ValueError):
            attempt_n = 1
        samples = metrics.get("first_content_ms_samples") or []
        ttft = None
        if isinstance(samples, list) and samples:
            try:
                ttft = float(samples[-1])
            except (TypeError, ValueError):
                ttft = None
        elif success:
            ttft = round(max(0.0, float(elapsed_s) * 1000), 3)
        status = metrics.get("http_status")
        try:
            status_n = int(status) if status is not None else None
        except (TypeError, ValueError):
            status_n = None
        return {"ttft_ms": ttft, "http_status": status_n, "attempt": attempt_n}

    def _translate_error_summary(self) -> str:
        text = " ".join(str(getattr(self, "last_error_message", "") or "").split())
        if len(text) > 300:
            return text[:300]
        return text

    def _note_finish_reason(self, value: Any) -> None:
        text = str(value or "").strip()
        if not text:
            return
        token = text.split(".")[-1]
        folded = token.casefold().replace("-", "_")
        if folded in {"length", "max_tokens", "max_output_tokens", "max_tokens_reached"}:
            self.last_finish_reason = "length"
            return
        if folded in {"stop", "end_turn", "eos", "stop_sequence"}:
            self.last_finish_reason = "stop"
            return
        if "context" in folded and "length" in folded:
            self.last_finish_reason = "context_length_exceeded"
            return
        self.last_finish_reason = token

    def _is_context_length_error(self, summary: str) -> bool:
        blob = " ".join(
            (
                str(summary or ""),
                str(getattr(self, "last_error_message", "") or ""),
                str(getattr(self, "last_finish_reason", "") or ""),
            )
        ).casefold()
        return (
            "batch_exceeds_context_window" in blob
            or "context_length_exceeded" in blob
            or "maximum context length" in blob
            or "context window" in blob
        )

    def _begin_translate_trace(self, messages: list[dict]) -> str:
        if getattr(self, "_disable_translate_trace", False):
            return ""
        try:
            from module.Engine.LlmTrace import clip_utf8, get_llm_trace_store, translate_preview_bytes

            full = self._translate_input_text(messages)
            preview = clip_utf8(full, translate_preview_bytes(getattr(self, "config", None)))
            platform = self.platform if isinstance(self.platform, dict) else {}
            try:
                round_index = int(getattr(self, "current_round", 0)) + 1
            except (TypeError, ValueError):
                round_index = 1
            raw_bytes = len(full.encode("utf-8", errors = "replace"))
            return get_llm_trace_store().begin(
                caller = "translate",
                label = f"第{round_index}轮",
                model = str(platform.get("model") or ""),
                input_items = len(messages or []),
                input_bytes = raw_bytes,
                sources = [],
                chunk_preview = preview,
                config = getattr(self, "config", None),
            )
        except Exception:
            return ""

    def _finish_translate_trace(
        self,
        trace_id: str,
        result: tuple,
        *,
        failed: bool,
        cancelled: bool,
        elapsed_s: float,
    ) -> None:
        if not trace_id:
            return
        try:
            from module.Engine.LlmTrace import get_llm_trace_store

            skip = True
            think: Any = ""
            text: Any = ""
            input_tokens: Any = None
            output_tokens: Any = None
            if isinstance(result, tuple) and len(result) >= 5:
                skip, think, text, input_tokens, output_tokens = result[:5]
            think_text = think if isinstance(think, str) else ""
            response_text = text if isinstance(text, str) else ""
            summary = self._translate_error_summary()
            status = "ok"
            warning_reason = ""
            error_message = ""
            empty_response = False
            upstream_error = False
            finish_reason = str(getattr(self, "last_finish_reason", "") or "")
            if cancelled:
                status = "warning"
                warning_reason = "用户取消"
            elif self._is_context_length_error(summary):
                status = "error"
                finish_reason = "context_length_exceeded"
                error_message = summary or "context_length_exceeded"
                warning_reason = "context_length_exceeded"
                upstream_error = False
            elif failed or skip is True:
                status = "error"
                error_message = summary or "请求失败"
                warning_reason = error_message
                upstream_error = True
            elif not response_text.strip():
                status = "warning"
                warning_reason = "空响应"
                empty_response = True
            metrics = self._trace_metrics_snapshot(
                elapsed_s,
                success = not failed and not cancelled and skip is False,
            )
            get_llm_trace_store().finish(
                trace_id,
                status = status,
                think = think_text,
                response_text = response_text,
                output_count = 1 if response_text.strip() else 0,
                finish_reason = finish_reason,
                input_tokens = input_tokens if isinstance(input_tokens, int) and not isinstance(input_tokens, bool) else None,
                output_tokens = output_tokens if isinstance(output_tokens, int) and not isinstance(output_tokens, bool) else None,
                warning_reason = warning_reason,
                error_message = error_message,
                elapsed_s = elapsed_s,
                ttft_ms = metrics.get("ttft_ms"),
                http_status = metrics.get("http_status"),
                attempt = metrics.get("attempt"),
                empty_response = empty_response,
                upstream_error = upstream_error,
                config = getattr(self, "config", None),
                # 用户主动停止会同时中止所有并发请求，只在内存闭环 trace，不在日志刷一排 WARNING。
                log = not cancelled,
            )
        except Exception:
            return

    def _note_translate_retry(self, trace_id: str, summary: str, result: tuple) -> None:
        if not trace_id:
            return
        try:
            from module.Engine.LlmTrace import get_llm_trace_store

            think = ""
            text = ""
            if isinstance(result, tuple) and len(result) >= 3:
                think = result[1] if isinstance(result[1], str) else ""
                text = result[2] if isinstance(result[2], str) else ""
            reason = f"重试：{summary}" if summary else "重试"
            get_llm_trace_store().note_warning(
                trace_id,
                reason,
                response_text = text,
                think = think,
                config = getattr(self, "config", None),
            )
        except Exception:
            return

    # 发起请求
    def request(
        self,
        messages: list[dict],
        *,
        response_shape: ResponseShape = "none",
    ) -> tuple[bool, str, str, int, int]:
        request_started_at = time.perf_counter()
        self.last_request_metrics = {
            "logical_request_count": 1,
            "provider_attempt_count": 0,
            "http_attempt_count": 0,
            "http_error_count": 0,
            "http_429_count": 0,
            "http_5xx_count": 0,
            "transport_error_count": 0,
            "logical_failure_count": 0,
            "cancelled_request_count": 0,
            "http_observation_supported": False,
            "http_observed_logical_count": 0,
            "logical_request_ms_samples": [],
            "http_headers_ms_samples": [],
            "first_content_ms_samples": [],
        }
        self.last_error_message = ""
        self.last_finish_reason = ""
        self.last_request_metrics["logical_started_at"] = request_started_at
        trace_id = self._begin_translate_trace(messages)
        self._llm_trace_id = trace_id
        trace_closed = False

        def mark_outcome(*, failed: bool = False, cancelled: bool = False) -> None:
            if failed:
                self.last_request_metrics["logical_failure_count"] = int(
                    self.last_request_metrics.get("logical_failure_count", 0)
                ) + 1
            if cancelled:
                self.last_request_metrics["cancelled_request_count"] = int(
                    self.last_request_metrics.get("cancelled_request_count", 0)
                ) + 1

        def finish_result(
            result: tuple[bool, str, str, int, int],
            *,
            failed: bool = False,
            cancelled: bool = False,
        ) -> tuple[bool, str, str, int, int]:
            nonlocal trace_closed
            mark_outcome(failed=failed, cancelled=cancelled)
            self.last_request_metrics["logical_request_ms_samples"] = [
                round((time.perf_counter() - request_started_at) * 1000, 3)
            ]
            if self._is_context_length_error(self._translate_error_summary()):
                self.last_finish_reason = "context_length_exceeded"
            self.last_request_metrics["finish_reason"] = str(self.last_finish_reason or "")
            if trace_closed is False:
                trace_closed = True
                self._finish_translate_trace(
                    trace_id,
                    result,
                    failed = failed,
                    cancelled = cancelled,
                    elapsed_s = time.perf_counter() - request_started_at,
                )
            self._llm_trace_id = ""
            return result

        # 添加请求入口日志
        self.debug(f"[API-REQUEST] 准备请求: model={self.platform.get('model')}, "
                   f"api_format={self.platform.get('api_format')}, "
                   f"messages={len(messages)}, round={self.current_round+1}")

        # The complete generated messages include source, context and assets.
        # Check a known context window before entering network retries. A failed
        # batch remains untranslated and can be split by the next translation round.
        from module.Engine.Translator.TranslationPreflightService import TranslationPreflightService
        context_window = TranslationPreflightService._context_window(self.platform)
        if context_window > 0 and self.platform.get("api_format") not in Base.MACHINE_API_FORMATS:
            from module.Cache.CacheItem import CacheItem
            estimated_input = 3 + sum(
                CacheItem(src=str(message.get("content") or "")).get_token_count() + 8
                for message in messages
            )
            reserved_output = self._output_token_limit()
            if estimated_input + reserved_output > context_window:
                self.last_error_message = (
                    f"BATCH_EXCEEDS_CONTEXT_WINDOW: {estimated_input} input + "
                    f"{reserved_output} output > {context_window}"
                )
                self.warning(self.last_error_message)
                return finish_result((True, None, None, None, None), failed=True)
        
        args: dict[str, float] = {}
        if self.platform.get('top_p_custom_enable') == True:
            args["top_p"] = self.platform.get('top_p')
        if self.platform.get('temperature_custom_enable') == True:
            args["temperature"] = self.platform.get('temperature')
        if self.platform.get('presence_penalty_custom_enable') == True:
            args["presence_penalty"] = self.platform.get('presence_penalty')
        if self.platform.get('frequency_penalty_custom_enable') == True:
            args["frequency_penalty"] = self.platform.get('frequency_penalty')

        thinking_level = self.thinking_level

        def dispatch() -> tuple[bool, str, str, int, int]:
            if self.platform.get('api_format') == Base.APIFormat.SAKURALLM:
                return self.request_sakura(messages, thinking_level, args)
            elif self.platform.get('api_format') == Base.APIFormat.GOOGLE:
                return self.request_google(
                    messages,
                    thinking_level,
                    args,
                    response_shape = response_shape,
                )
            elif self.platform.get('api_format') == Base.APIFormat.ANTHROPIC:
                return self.request_anthropic(messages, thinking_level, args)
            elif self.platform.get('api_format') == Base.APIFormat.GOOGLEFREE:
                return self.request_googlefree(messages)
            elif self.platform.get('api_format') == Base.APIFormat.BING:
                return self.request_bing(messages)
            else:
                return self.request_openai(
                    messages,
                    thinking_level,
                    args,
                    response_shape = response_shape,
                )

        last_result: tuple[bool, str, str, int, int] = (True, None, None, None, None)
        for attempt in range(1, __class__.MAX_REQUEST_RETRY + 1):
            # If user has requested a stop, abort new requests immediately
            if __class__.is_cancel_requested():
                self.debug("[API-REQUEST] 用户请求停止，中断请求")
                return finish_result((True, None, None, None, None), cancelled=True)

            self.debug(f"[API-REQUEST] 尝试 {attempt}/{__class__.MAX_REQUEST_RETRY}")
            try:
                provider_started_at = time.perf_counter()
                self.last_request_metrics["provider_attempt_count"] = int(self.last_request_metrics.get("provider_attempt_count", 0)) + 1
                self._push_trace_metrics(attempt=int(self.last_request_metrics["provider_attempt_count"]))
                self._begin_attempt_metrics()
                try:
                    last_result = dispatch()
                finally:
                    self.last_request_metrics["provider_ms"] = self.last_request_metrics.get("provider_ms", 0) + (time.perf_counter() - provider_started_at) * 1000
                    self.last_request_metrics["logical_request_ms_samples"] = [round((time.perf_counter() - request_started_at) * 1000, 3)]
            except openai.BadRequestError as e:
                self._record_request_failure(e)
                self.warning("[API-REQUEST] 请求参数错误，不再重试")
                return finish_result((True, None, None, None, None), failed=True)
            skip = last_result[0]
            if skip is False:
                self.last_error_message = ""
                self.debug("[API-REQUEST] 请求成功")
                return finish_result(last_result)

            # 取消造成的连接关闭不应进入退避重试，也不应把用户主动停止
            # 记录成普通请求失败。
            if __class__.is_cancel_requested():
                return finish_result((True, None, None, None, None), cancelled=True)

            if attempt < __class__.MAX_REQUEST_RETRY:
                delay = min(2 ** (attempt - 1), 5)
                self.last_request_metrics["retry_wait_ms"] = self.last_request_metrics.get("retry_wait_ms", 0) + delay * 1000
                summary = self._translate_error_summary()
                retry_message = f"[API-REQUEST] 请求失败，{delay}秒后重试"
                if summary:
                    retry_message = f"{retry_message}：{summary}"
                self.warning(retry_message)
                self._note_translate_retry(trace_id, summary, last_result)
                deadline = time.monotonic() + delay
                while time.monotonic() < deadline:
                    if __class__.is_cancel_requested():
                        return finish_result((True, None, None, None, None), cancelled=True)
                    time.sleep(min(0.1, max(0.0, deadline - time.monotonic())))

        self.warning("[API-REQUEST] 请求失败，已达最大重试次数")
        return finish_result(last_result, failed=True)

    CLOSED_CLIENT_MARKERS = (
        "client has been closed",
        "cannot send a request, as the client has been closed",
        "closed client",
    )

    @classmethod
    def is_closed_client_error(cls, exc: Any) -> bool:
        """判断异常是否属于「缓存客户端已被关闭」。"""
        lowered = str(exc or "").lower()
        return any(marker in lowered for marker in cls.CLOSED_CLIENT_MARKERS)

    @classmethod
    def is_cancellation_side_effect(cls, exc: Any) -> bool:
        """判断异常是否只是用户主动停止的副作用。

        停止翻译会先 ``cancel_all_clients`` 关掉连接池，正在途中的请求随即
        抛 ``Cannot send a request, as the client has been closed.``。这不是
        故障，但以前被当成普通失败打了整段 ERROR + traceback，用户看到红字
        以为出错了（2026-10-18 反馈）。
        """
        if cls.is_closed_client_error(exc) is False:
            return False
        return bool(cls.is_cancel_requested())

    def _free_translation_quota_hint(self, exc: BaseException) -> str:
        fmt = self.platform.get("api_format")
        if fmt not in Base.MACHINE_API_FORMATS and not (
            fmt == Base.APIFormat.INDEX_TRANSLATE and IndexTranslate.is_public_url(self.platform.get("api_url"))
        ):
            return ""

        response = getattr(exc, "response", None)
        status = getattr(exc, "status_code", None) or getattr(response, "status_code", None)
        if status == 429 or self.RE_FREE_QUOTA.search(str(exc)):
            return Localizer.get().free_translation_quota_hint
        # Some free services return HTTP 403 with a rate-limit explanation in the body.
        if (
            status == 403 and fmt in Base.MACHINE_API_FORMATS
            and self.RE_FREE_QUOTA.search(str(getattr(response, "text", ""))[:4096])
        ):
            return Localizer.get().free_translation_quota_hint
        return ""

    def _notify_free_translation_quota(self, hint: str) -> None:
        cls = type(self)
        if cls.is_cancel_requested() or Engine.get().get_status() == Engine.Status.TESTING:
            return  # Interface tests already show the hint in their result banner.
        fmt = str(self.platform.get("api_format"))
        with cls.LOCK:
            if fmt in cls.FREE_QUOTA_NOTIFIED:
                return
            cls.FREE_QUOTA_NOTIFIED.add(fmt)
        self.emit(Base.Event.APP_TOAST_SHOW, {"type": Base.ToastType.WARNING, "message": hint})

    def _record_request_failure(
        self,
        exc: BaseException,
        *,
        client: Any = None,
        key: str | None = None,
    ) -> None:
        """记录请求异常：用户主动停止只留 debug，真失败才打 ERROR + traceback。"""
        if __class__.is_cancellation_side_effect(exc):
            self._recover_closed_cached_client(exc, client = client, key = key)
            self.last_error_message = ""
            self.debug("[API-REQUEST] 用户停止任务，忽略关闭客户端产生的异常")
            return
        hint = self._free_translation_quota_hint(exc)
        self.last_error_message = f"{hint}\n{exc}" if hint else str(exc)
        self._note_http_from(exc)
        if self._ensure_request_metrics().get("http_status") is None:
            self._note_http_from(getattr(exc, "response", None))
        self._recover_closed_cached_client(exc, client = client, key = key)
        message = Localizer.get().log_task_fail
        self.error(f"{message} {hint}" if hint else message, exc)
        if hint:
            self._notify_free_translation_quota(hint)

    def _recover_closed_cached_client(
        self,
        exc: BaseException,
        *,
        client: Any = None,
        key: str | None = None,
    ) -> bool:
        """命中“client 已关闭”类错误时，清理缓存并允许上层重试。"""
        if __class__.is_closed_client_error(exc) is False:
            return False

        try:
            url = self.platform.get('api_url')
            format = self.platform.get('api_format')
            timeout = self.config.request_timeout
            # 用户主动停止时不提示「正在丢弃并等待重试」——不会有下一次重试。
            if __class__.is_cancel_requested():
                self.debug("[API-REQUEST] 用户停止任务，丢弃已关闭的缓存客户端")
            else:
                self.warning("[API-REQUEST] 检测到已关闭的缓存客户端，正在丢弃并等待重试")
            if key is not None:
                __class__._discard_client(
                    url,
                    key,
                    format,
                    timeout,
                    client = client,
                )
            else:
                api_keys = SecretStore.get().resolve_keys(self.platform)
                if isinstance(api_keys, list) and api_keys:
                    for api_key in api_keys:
                        __class__._discard_client(url, api_key, format, timeout)
                else:
                    __class__._discard_client(url, "no_key_required", format, timeout)
        except Exception:
            pass
        return True

    # 生成请求参数
    def generate_sakura_args(self, messages: list[dict[str, str]], thinking_level: ThinkingLevel, args: dict[str, float]) -> dict:
        args: dict = args | {
            "model": self.platform.get('model'),
            "messages": messages,
            "max_tokens": self._output_token_limit(),
            "extra_headers": {
                "User-Agent": f"Renpybox/{VersionManager.get().get_version()} (https://github.com/dclef/RenpyBox)"
            }
        }

        # 思考模式切换 - QWEN3（与 OpenAI 格式保持一致）
        if __class__.RE_QWEN3.search(self.platform.get('model')) is not None:
            if thinking_level == ThinkingLevel.OFF and len(messages) > 0:
                if "/no_think" not in messages[-1].get("content", ""):
                    messages[-1]["content"] = messages[-1].get('content') + "\n" + "/no_think"

        return args

    # 发起请求
    def request_sakura(self, messages: list[dict[str, str]], thinking_level: ThinkingLevel, args: dict[str, float]) -> tuple[bool, str, str, int, int]:
        client = None
        client_key = None
        try:
            # 获取客户端
            with __class__.LOCK:
                client_key = __class__.get_key(SecretStore.get().resolve_keys(self.platform))
                client = __class__.get_client(
                    url = self.platform.get('api_url'),
                    key = client_key,
                    format = self.platform.get('api_format'),
                    timeout = self.config.request_timeout,
                    proxy_url = resolve_proxy_url(self.config),
                )

            sakura_args = self.generate_sakura_args(messages, thinking_level, args)
            sakura_args["stream"] = True
            sakura_args["stream_options"] = {"include_usage": True}

            # 流式请求
            stream = client.chat.completions.create(**sakura_args)
            self._consume_http_observation()
            self._note_http_from(stream)
            self._begin_attempt_metrics()

            response_think_parts: list[str] = []
            response_result_parts: list[str] = []
            input_tokens = 0
            output_tokens = 0
            detector = DegradationDetector(source_text = __class__._source_text_from_messages(messages))
            degraded = False

            for chunk in stream:
                # 用户中断检测
                if __class__.is_cancel_requested():
                    stream.close()
                    return True, None, None, None, None

                if not chunk.choices and hasattr(chunk, 'usage') and chunk.usage is not None:
                    input_tokens = getattr(chunk.usage, 'prompt_tokens', 0) or 0
                    output_tokens = getattr(chunk.usage, 'completion_tokens', 0) or 0
                    continue

                if not chunk.choices:
                    continue

                choice = chunk.choices[0]
                self._note_finish_reason(getattr(choice, "finish_reason", None))
                delta = choice.delta
                if delta is None:
                    continue

                reasoning = getattr(delta, 'reasoning_content', None)
                if isinstance(reasoning, str) and reasoning:
                    self._note_first_token()
                    response_think_parts.append(reasoning)
                    LiveActivity.append('think', reasoning)

                content = getattr(delta, 'content', None)
                if isinstance(content, str) and content:
                    self._note_first_token()
                    response_result_parts.append(content)
                    LiveActivity.append('content', content)
                    if detector.feed(content):
                        degraded = True
                        self.warning("[STREAM] 检测到输出退化，提前中断")
                        stream.close()
                        break

            response_think = __class__.RE_LINE_BREAK.sub("\n", "".join(response_think_parts).strip())
            response_result = "".join(response_result_parts).strip()

            if not response_think and "</think>" in response_result:
                splited = response_result.split("</think>")
                response_think = __class__.RE_LINE_BREAK.sub("\n", splited[0].removeprefix("<think>").strip())
                response_result = splited[-1].strip()

            if degraded:
                return False, "", response_result, 0, 0

        except openai.BadRequestError:
            raise
        except Exception as e:
            self._record_request_failure(e, client = client, key = client_key)
            return True, None, None, None, None

        return False, "", response_result, input_tokens, output_tokens

    # 生成请求参数
    def generate_openai_args(
        self,
        messages: list[dict[str, str]],
        thinking_level: ThinkingLevel,
        args: dict[str, float],
        *,
        response_shape: ResponseShape = "none",
    ) -> dict:
        is_index_translate = self.platform.get("api_format") == Base.APIFormat.INDEX_TRANSLATE
        args: dict = args | {
            "model": self.platform.get('model'),
            "messages": messages,
            "max_tokens": self._output_token_limit(),
        }
        if not is_index_translate:
            args["extra_headers"] = {
                "User-Agent": f"Renpybox/{VersionManager.get().get_version()} (https://github.com/dclef/RenpyBox)"
            }

        model = str(self.platform.get('model') or "")

        # OpenAI O-Series 模型兼容性处理
        if not is_index_translate and (
            self.platform.get('api_url').startswith("https://api.openai.com") or
            __class__.RE_O_SERIES.search(model) is not None
        ):
            args.pop("max_tokens", None)
            args["max_completion_tokens"] = self._output_token_limit()

        extra_body: dict[str, Any] = {}

        if is_index_translate:
            # 官方客户端关闭思考，避免输出推理过程而非译文。
            args.setdefault("temperature", 0.0)
            extra_body["chat_template_kwargs"] = {"enable_thinking": False}
        # GPT-5 系列支持 reasoning_effort 多挡位控制。
        elif __class__.RE_GPT5.search(model) is not None:
            if thinking_level == ThinkingLevel.OFF:
                extra_body["reasoning_effort"] = "none"
            else:
                extra_body["reasoning_effort"] = thinking_level.lower()

        # Qwen3.5 在 OpenAI 兼容接口上使用 enable_thinking 开关。
        elif __class__.RE_QWEN3_5.search(model) is not None:
            extra_body["enable_thinking"] = thinking_level != ThinkingLevel.OFF

        # 豆包 seed 系列通过 reasoning_effort 控制推理强度。
        elif any(v.search(model) is not None for v in __class__.RE_DOUBAO):
            if thinking_level == ThinkingLevel.OFF:
                extra_body["reasoning_effort"] = "minimal"
            else:
                extra_body["reasoning_effort"] = thinking_level.lower()

        # GLM / Kimi / DeepSeek 等模型通过 thinking.type 切换思考模式。
        elif any(v.search(model) is not None for v in __class__.RE_THINKING):
            if thinking_level == ThinkingLevel.OFF:
                extra_body["thinking"] = {"type": "disabled"}
            else:
                extra_body["thinking"] = {"type": "enabled"}
                # DeepSeek V4 支持 reasoning_effort=low/high/max。
                # 这里仅对 DeepSeek 追加该参数，避免把未验证字段传给 GLM / Kimi。
                if "deepseek" in model.lower():
                    if thinking_level == ThinkingLevel.LOW:
                        extra_body["reasoning_effort"] = "low"
                    elif thinking_level == ThinkingLevel.MAX:
                        extra_body["reasoning_effort"] = "max"
                    else:
                        extra_body["reasoning_effort"] = "high"

        # 本地 qwen3 / Sakura 兼容源沿用 /no_think 兜底语义，避免破坏旧接口行为。
        elif __class__.RE_QWEN3.search(model) is not None:
            if thinking_level == ThinkingLevel.OFF and len(messages) > 0:
                if "/no_think" not in messages[-1].get("content", ""):
                    messages[-1]["content"] = messages[-1].get('content') + "\n" + "/no_think"

        if extra_body != {}:
            args["extra_body"] = extra_body

        # 结构化输出由本次请求声明，不能复用全局翻译协议。
        if response_shape == "json_object":
            if any("json" in str(message.get("content", "")) for message in messages):
                args["response_format"] = {"type": "json_object"}
            else:
                self.warning("[API-REQUEST] 提示词未包含小写 json，已跳过 json_object 输出约束")

        return args

    # 发起请求（流式 + 退化检测）
    def request_openai(
        self,
        messages: list[dict[str, str]],
        thinking_level: ThinkingLevel,
        args: dict[str, float],
        *,
        response_shape: ResponseShape = "none",
    ) -> tuple[bool, str, str, int, int]:
        client = None
        client_key = None
        try:
            # 获取客户端
            with __class__.LOCK:
                client_key = __class__.get_key(SecretStore.get().resolve_keys(self.platform))
                client = __class__.get_client(
                    url = self.platform.get('api_url'),
                    key = client_key,
                    format = self.platform.get('api_format'),
                    timeout = self.config.request_timeout,
                    proxy_url = resolve_proxy_url(self.config),
                )

            openai_args = self.generate_openai_args(
                messages,
                thinking_level,
                args,
                response_shape = response_shape,
            )
            if self.platform.get("api_format") == Base.APIFormat.INDEX_TRANSLATE:
                openai_args["extra_headers"] = IndexTranslate.openai_headers(client_key)
            openai_args["stream"] = True
            openai_args["stream_options"] = {"include_usage": True}

            # 流式请求
            stream = client.chat.completions.create(**openai_args)
            self._consume_http_observation()
            self._note_http_from(stream)
            self._begin_attempt_metrics()

            response_think_parts: list[str] = []
            response_result_parts: list[str] = []
            input_tokens = 0
            output_tokens = 0
            detector = DegradationDetector(source_text = __class__._source_text_from_messages(messages))
            degraded = False

            for chunk in stream:
                # 用户中断检测
                if __class__.is_cancel_requested():
                    stream.close()
                    return True, None, None, None, None

                if not chunk.choices and hasattr(chunk, 'usage') and chunk.usage is not None:
                    # 最终的 usage 块（无 choices）
                    input_tokens = getattr(chunk.usage, 'prompt_tokens', 0) or 0
                    output_tokens = getattr(chunk.usage, 'completion_tokens', 0) or 0
                    continue

                if not chunk.choices:
                    continue

                choice = chunk.choices[0]
                self._note_finish_reason(getattr(choice, "finish_reason", None))
                delta = choice.delta
                if delta is None:
                    continue

                # reasoning_content（思考内容）
                reasoning = getattr(delta, 'reasoning_content', None)
                if isinstance(reasoning, str) and reasoning:
                    self._note_first_token()
                    response_think_parts.append(reasoning)
                    LiveActivity.append('think', reasoning)

                # content（正文内容）
                content = getattr(delta, 'content', None)
                if isinstance(content, str) and content:
                    self._note_first_token()
                    response_result_parts.append(content)
                    LiveActivity.append('content', content)
                    # 退化检测
                    if detector.feed(content):
                        degraded = True
                        self.warning("[STREAM] 检测到输出退化，提前中断")
                        stream.close()
                        break

            response_think = __class__.RE_LINE_BREAK.sub("\n", "".join(response_think_parts).strip())
            response_result = "".join(response_result_parts).strip()

            # 处理 <think> 标签（部分模型不通过 reasoning_content 返回）
            if not response_think and "</think>" in response_result:
                splited = response_result.split("</think>")
                response_think = __class__.RE_LINE_BREAK.sub("\n", splited[0].removeprefix("<think>").strip())
                response_result = splited[-1].strip()

            # 退化的响应仍然返回（让 ResponseChecker 做最终判定），但标记 token 为 0
            if degraded:
                return False, response_think, response_result, 0, 0

        except openai.BadRequestError:
            raise
        except Exception as e:
            self._record_request_failure(e, client = client, key = client_key)
            return True, None, None, None, None

        return False, response_think, response_result, input_tokens, output_tokens

    # 生成请求参数
    def generate_google_args(
        self,
        messages: list[dict[str, str]],
        thinking_level: ThinkingLevel,
        args: dict[str, float],
        *,
        response_shape: ResponseShape = "none",
    ) -> dict[str, str | int | float]:
        # Gemini 2.5 Flash 在长文本批次下容易命中 4096 输出上限导致截断。
        # 这里提高默认上限，降低 JSONLINE 行数不匹配（如 2/9）的重试概率。
        model = str(self.platform.get("model") or "")
        max_output_tokens = self._output_token_limit()

        args: dict = args | {
            "max_output_tokens": max_output_tokens,
            "safety_settings": (
                types.SafetySetting(
                    category = "HARM_CATEGORY_HARASSMENT",
                    threshold = "BLOCK_NONE",
                ),
                types.SafetySetting(
                    category = "HARM_CATEGORY_HATE_SPEECH",
                    threshold = "BLOCK_NONE",
                ),
                types.SafetySetting(
                    category = "HARM_CATEGORY_SEXUALLY_EXPLICIT",
                    threshold = "BLOCK_NONE",
                ),
                types.SafetySetting(
                    category = "HARM_CATEGORY_DANGEROUS_CONTENT",
                    threshold = "BLOCK_NONE",
                ),
            ),
        }

        # 兼容不同 google-genai 版本：新版本支持 thinking_level，旧版本仅支持 thinking_budget。
        # 为避免旧环境报错，这里按档位提供等价 fallback budget。
        def set_google_thinking_config_by_level(level_name: str, fallback_budget: int, include_thoughts: bool = True) -> None:
            thinking_level_enum = getattr(types, "ThinkingLevel", None)
            if thinking_level_enum is not None and hasattr(thinking_level_enum, level_name):
                args["thinking_config"] = types.ThinkingConfig(
                    thinking_level = getattr(thinking_level_enum, level_name),
                    include_thoughts = include_thoughts,
                )
            else:
                args["thinking_config"] = types.ThinkingConfig(
                    thinking_budget = fallback_budget,
                    include_thoughts = include_thoughts,
                )

        # Gemini
        if __class__.RE_GEMINI_3_1_PRO.search(model) is not None:
            if thinking_level == ThinkingLevel.OFF:
                set_google_thinking_config_by_level("MINIMAL", 0, False)
            elif thinking_level == ThinkingLevel.LOW:
                set_google_thinking_config_by_level("LOW", 384, True)
            elif thinking_level == ThinkingLevel.MEDIUM:
                set_google_thinking_config_by_level("MEDIUM", 768, True)
            elif thinking_level == ThinkingLevel.HIGH:
                set_google_thinking_config_by_level("HIGH", 1024, True)

        elif __class__.RE_GEMINI_3_PRO.search(model) is not None:
            if thinking_level == ThinkingLevel.OFF:
                set_google_thinking_config_by_level("MINIMAL", 0, False)
            elif thinking_level in (ThinkingLevel.LOW, ThinkingLevel.MEDIUM):
                set_google_thinking_config_by_level("LOW", 384, True)
            elif thinking_level == ThinkingLevel.HIGH:
                set_google_thinking_config_by_level("HIGH", 1024, True)

        elif __class__.RE_GEMINI_3_FLASH.search(model) is not None:
            if thinking_level == ThinkingLevel.OFF:
                set_google_thinking_config_by_level("MINIMAL", 0, False)
            elif thinking_level == ThinkingLevel.LOW:
                set_google_thinking_config_by_level("LOW", 384, True)
            elif thinking_level == ThinkingLevel.MEDIUM:
                set_google_thinking_config_by_level("MEDIUM", 768, True)
            elif thinking_level == ThinkingLevel.HIGH:
                set_google_thinking_config_by_level("HIGH", 1024, True)

        elif __class__.RE_GEMINI_2_5_PRO.search(model) is not None:
            if thinking_level == ThinkingLevel.OFF:
                args["thinking_config"] = types.ThinkingConfig(
                    thinking_budget = 0,
                    include_thoughts = False,
                )
            elif thinking_level == ThinkingLevel.LOW:
                args["thinking_config"] = types.ThinkingConfig(
                    thinking_budget = 384,
                    include_thoughts = True,
                )
            elif thinking_level == ThinkingLevel.MEDIUM:
                args["thinking_config"] = types.ThinkingConfig(
                    thinking_budget = 768,
                    include_thoughts = True,
                )
            elif thinking_level == ThinkingLevel.HIGH:
                args["thinking_config"] = types.ThinkingConfig(
                    thinking_budget = 1024,
                    include_thoughts = True,
                )

        elif __class__.RE_GEMINI_2_5_FLASH.search(model) is not None:
            if thinking_level == ThinkingLevel.OFF:
                args["thinking_config"] = types.ThinkingConfig(
                    thinking_budget = 0,
                    include_thoughts = False,
                )
            elif thinking_level == ThinkingLevel.LOW:
                args["thinking_config"] = types.ThinkingConfig(
                    thinking_budget = 384,
                    include_thoughts = True,
                )
            elif thinking_level == ThinkingLevel.MEDIUM:
                args["thinking_config"] = types.ThinkingConfig(
                    thinking_budget = 768,
                    include_thoughts = True,
                )
            elif thinking_level == ThinkingLevel.HIGH:
                args["thinking_config"] = types.ThinkingConfig(
                    thinking_budget = 1024,
                    include_thoughts = True,
                )

        # 将 system 消息传为 Google 的 system_instruction
        system_parts = [v.get('content') for v in messages if v.get('role') == "system"]
        if system_parts:
            args["system_instruction"] = "\n".join(system_parts)

        # 结构化输出由本次请求声明，避免给 JSONLINE 或纯文本套翻译 schema。
        if response_shape == "json_object":
            args["response_mime_type"] = "application/json"
            args["response_schema"] = __class__.TRANSLATION_RESULT_SCHEMA

        return {
            "model": self.platform.get('model'),
            "contents": [v.get('content') for v in messages if v.get('role') == "user"],
            "config": types.GenerateContentConfig(**args),
        }

    # 发起请求（流式 + 退化检测）
    def request_google(
        self,
        messages: list[dict[str, str]],
        thinking_level: ThinkingLevel,
        args: dict[str, float],
        *,
        response_shape: ResponseShape = "none",
    ) -> tuple[bool, str, str, int, int]:
        client = None
        client_key = None
        try:
            # 获取客户端
            with __class__.LOCK:
                client_key = __class__.get_key(SecretStore.get().resolve_keys(self.platform))
                client = __class__.get_client(
                    url = self.platform.get('api_url'),
                    key = client_key,
                    format = self.platform.get('api_format'),
                    timeout = self.config.request_timeout,
                    proxy_url = resolve_proxy_url(self.config),
                )

            google_args = self.generate_google_args(
                messages,
                thinking_level,
                args,
                response_shape = response_shape,
            )

            # 流式请求
            stream = client.models.generate_content_stream(**google_args)
            self._consume_http_observation()
            self._note_http_from(stream)
            self._begin_attempt_metrics()

            response_think_parts: list[str] = []
            response_result_parts: list[str] = []
            input_tokens = 0
            output_tokens = 0
            detector = DegradationDetector(source_text = __class__._source_text_from_messages(messages))
            degraded = False
            finish_reason = None
            prompt_feedback = None

            for chunk in stream:
                # Google 的 generate_content_stream 是惰性生成器，响应头要到第一次迭代才到。
                self._consume_http_observation()
                # 用户中断检测
                if __class__.is_cancel_requested():
                    __class__._close_stream(stream)
                    return True, None, None, None, None

                # 记录安全过滤信息
                candidate = chunk.candidates[-1] if getattr(chunk, 'candidates', None) else None
                if candidate is not None:
                    fr = getattr(candidate, 'finish_reason', None)
                    if fr is not None:
                        finish_reason = fr
                        self._note_finish_reason(fr)

                pf = getattr(chunk, 'prompt_feedback', None)
                if pf is not None:
                    prompt_feedback = pf

                # 提取 usage
                usage = getattr(chunk, 'usage_metadata', None)
                if usage is not None:
                    pt = getattr(usage, 'prompt_token_count', None)
                    tt = getattr(usage, 'total_token_count', None)
                    if pt is not None:
                        input_tokens = int(pt)
                    if tt is not None and pt is not None:
                        output_tokens = int(tt) - int(pt)

                # 提取文本
                parts = []
                if candidate is not None:
                    content = getattr(candidate, 'content', None)
                    parts = getattr(content, 'parts', None) or []

                for part in parts:
                    text = getattr(part, 'text', None)
                    if not isinstance(text, str) or not text:
                        continue
                    self._note_first_token()
                    if getattr(part, 'thought', False):
                        response_think_parts.append(text)
                    else:
                        response_result_parts.append(text)
                        if detector.feed(text):
                            degraded = True
                            self.warning("[STREAM] 检测到输出退化，提前中断")
                            break

                if degraded:
                    break

            self._consume_http_observation()
            response_think = __class__.RE_LINE_BREAK.sub("\n", "".join(response_think_parts).strip())
            response_result = "".join(response_result_parts).strip()

            if degraded:
                return False, response_think, response_result, 0, 0

            if not response_result:
                # 检查是否是内容审查导致的阻止
                is_prohibited = False
                if finish_reason and 'PROHIBITED' in str(finish_reason):
                    is_prohibited = True
                if prompt_feedback and 'PROHIBITED' in str(prompt_feedback):
                    is_prohibited = True

                if is_prohibited:
                    self.warning("Content blocked by safety filter (PROHIBITED_CONTENT), marking batch as blocked")
                    response_result = '{"translations":[],"glossary":[],"blocked":true}'
                    return False, "", response_result, 0, 0
                else:
                    self.warning(
                        f"Gemini response empty content, finish_reason={finish_reason}, prompt_feedback={prompt_feedback}"
                    )
                    return True, None, None, None, None
        except Exception as e:
            self._record_request_failure(e, client = client, key = client_key)
            return True, None, None, None, None

        return False, response_think, response_result, input_tokens, output_tokens

    def generate_anthropic_args(self, messages: list[dict[str, str]], thinking_level: ThinkingLevel, args: dict[str, float]) -> dict:
        # 提取 system 消息作为 Anthropic 的 system 参数
        system_parts = [v.get('content') for v in messages if v.get('role') == "system"]
        non_system_messages = [v for v in messages if v.get('role') != "system"]

        args: dict = args | {
            "model": self.platform.get('model'),
            "messages": non_system_messages,
            "max_tokens": self._output_token_limit(),
            "extra_headers": {
                "User-Agent": f"Renpybox/{VersionManager.get().get_version()} (https://github.com/dclef/RenpyBox"
            }
        }

        if system_parts:
            system_text = "\n".join(system_parts)
            # Anthropic Prompt Caching：将 system 消息标记为可缓存，
            # 大批量翻译时相同的 system 指令只在首次请求中计费输入 token。
            args["system"] = [
                {
                    "type": "text",
                    "text": system_text,
                    "cache_control": {"type": "ephemeral"},
                }
            ]

        # 移除 Anthropic 模型不支持的参数
        args.pop("presence_penalty", None)
        args.pop("frequency_penalty", None)

        # 思考模式切换：Anthropic 要求 budget_tokens ≥ 1024，低档只能取到下限。
        if any(v.search(self.platform.get('model')) is not None for v in __class__.RE_CLAUDE):
            if thinking_level == ThinkingLevel.OFF:
                args["thinking"] = {"type": "disabled"}
            elif thinking_level in (ThinkingLevel.LOW, ThinkingLevel.MEDIUM, ThinkingLevel.HIGH):
                args["thinking"] = {"type": "enabled", "budget_tokens": 1024}
                args.pop("top_p", None)
                args.pop("temperature", None)

        return args

    # 发起请求（流式 + 退化检测）
    def request_anthropic(self, messages: list[dict[str, str]], thinking_level: ThinkingLevel, args: dict[str, float]) -> tuple[bool, str, str, int, int]:
        client = None
        client_key = None
        try:
            # 获取客户端
            with __class__.LOCK:
                client_key = __class__.get_key(SecretStore.get().resolve_keys(self.platform))
                client = __class__.get_client(
                    url = self.platform.get('api_url'),
                    key = client_key,
                    format = self.platform.get('api_format'),
                    timeout = self.config.request_timeout,
                    proxy_url = resolve_proxy_url(self.config),
                )

            anthropic_args = self.generate_anthropic_args(messages, thinking_level, args)

            # 流式请求：text_stream 实时退化检测，最终消息提取思考内容和 usage
            detector = DegradationDetector(source_text = __class__._source_text_from_messages(messages))
            degraded = False
            response_result_parts: list[str] = []

            with client.messages.stream(**anthropic_args) as stream:
                self._consume_http_observation()
                self._note_http_from(stream)
                self._begin_attempt_metrics()
                for text in stream.text_stream:
                    # 用户中断检测
                    if __class__.is_cancel_requested():
                        return True, None, None, None, None

                    if not isinstance(text, str) or not text:
                        continue

                    self._note_first_token()
                    response_result_parts.append(text)
                    if detector.feed(text):
                        degraded = True
                        self.warning("[STREAM] 检测到输出退化，提前中断")
                        break

                # 获取最终消息（包含 thinking 和 usage）
                if not degraded:
                    final_message = stream.get_final_message()
                else:
                    final_message = None

            response_result = "".join(response_result_parts).strip()

            if degraded:
                return False, "", response_result, 0, 0

            # 从最终消息提取思考内容
            response_think = ""
            if final_message is not None:
                think_messages = [
                    msg for msg in final_message.content
                    if hasattr(msg, "thinking") and isinstance(msg.thinking, str)
                ]
                if think_messages:
                    response_think = __class__.RE_LINE_BREAK.sub("\n", think_messages[-1].thinking.strip())

            # 获取 token 使用量
            input_tokens = 0
            output_tokens = 0
            if final_message is not None:
                self._note_finish_reason(getattr(final_message, "stop_reason", None))
                usage = getattr(final_message, 'usage', None)
                if usage is not None:
                    input_tokens = getattr(usage, 'input_tokens', 0) or 0
                    output_tokens = getattr(usage, 'output_tokens', 0) or 0

        except Exception as e:
            self._record_request_failure(e, client = client, key = client_key)
            return True, None, None, None, None

        return False, response_think, response_result, input_tokens, output_tokens

    def _parse_jsonline_entries(self, text: str) -> list[tuple[int, str]]:
        entries: list[tuple[int, str]] = []
        if not isinstance(text, str) or text.strip() == "":
            return entries

        def parse_record(data: object) -> tuple[int, str] | None:
            if not isinstance(data, dict) or set(data) != {"request_index", "text"}:
                return None
            request_index = data.get("request_index")
            value = data.get("text")
            if type(request_index) is not int or request_index < 0 or not isinstance(value, str):
                return None
            return request_index, value

        def align(values: list[tuple[int, str]]) -> list[tuple[int, str]]:
            indices = [index for index, _ in values]
            if len(indices) != len(set(indices)) or set(indices) != set(range(len(values))):
                return []
            return sorted(values, key = lambda item: item[0])

        for raw in text.splitlines():
            line = raw.strip()
            if line == "":
                continue

            try:
                data = json.loads(line)
            except Exception:
                continue

            record = parse_record(data)
            if record is not None:
                entries.append(record)
                continue

            if isinstance(data, dict) and len(data) == 1:
                key, value = next(iter(data.items()))
                if str(key).isdigit() and isinstance(value, str):
                    entries.append((int(key), value))

        if entries != []:
            return align(entries)

        try:
            data = json.loads(text)
        except Exception:
            return []

        if not isinstance(data, dict):
            return []

        inputs = data.get("inputs")
        if isinstance(inputs, list):
            structured_entries: list[tuple[int, str]] = []
            for item in inputs:
                record = parse_record(item)
                if record is None:
                    return []
                structured_entries.append(record)
            return align(structured_entries)

        record = parse_record(data)
        if record is not None:
            return [record] if record[0] == 0 else []

        for key, value in data.items():
            if str(key).isdigit() and isinstance(value, str):
                entries.append((int(key), value))

        return align(entries)

    def _extract_translation_inputs(self, messages: list[dict[str, str]]) -> list[str]:
        for msg in messages:
            if msg.get("role") != "user":
                continue
            content = msg.get("content", "")
            if not isinstance(content, str) or content.strip() == "":
                continue

            blocks = __class__.RE_JSONLINE_FENCE.findall(content)
            for block in blocks:
                entries = self._parse_jsonline_entries(block)
                if entries != []:
                    return [value for _, value in entries]

            entries = self._parse_jsonline_entries(content)
            if entries != []:
                return [value for _, value in entries]

            inline_entries: list[tuple[int, str]] = []
            for matched in __class__.RE_INLINE_JSON_OBJECT.findall(content):
                try:
                    data = json.loads(matched)
                except Exception:
                    continue

                if not isinstance(data, dict) or len(data) != 1:
                    if isinstance(data, dict) and set(data) == {"request_index", "text"}:
                        request_index = data.get("request_index")
                        value = data.get("text")
                        if type(request_index) is int and request_index >= 0 and isinstance(value, str):
                            inline_entries.append((request_index, value))
                    continue

                key, value = next(iter(data.items()))
                if str(key).isdigit() and isinstance(value, str):
                    inline_entries.append((int(key), value))

            if inline_entries != []:
                indices = [index for index, _ in inline_entries]
                if len(indices) != len(set(indices)) or set(indices) != set(range(len(indices))):
                    continue
                inline_entries.sort(key = lambda item: item[0])
                return [value for _, value in inline_entries]

        return []

    def _build_translation_jsonline_response(self, translations: list[str]) -> str:
        return "\n".join(
            json.dumps(
                {"request_index": i, "text": value},
                ensure_ascii = False,
            )
            for i, value in enumerate(translations)
        )

    def _get_google_language_codes(self) -> tuple[str | None, str]:
        """配置语言码 (ZH/EN/JA) 转 Google Translate 语言码 (zh-CN/en/ja)。"""
        def to_google_code(value: object) -> str:
            code = str(value or "").strip().upper()
            if code == "ZH":
                return "zh-CN"
            return code.lower()

        target_lang = to_google_code(self.config.target_language) or "zh-CN"
        source_lang = to_google_code(self.config.source_language)
        return (source_lang or None), target_lang

    def request_googlefree(self, messages: list[dict[str, str]]) -> tuple[bool, str, str, int, int]:
        srcs = self._extract_translation_inputs(messages)
        if srcs == []:
            self.warning("GoogleFree 请求失败：未从提示词中提取到待翻译文本")
            return True, None, None, None, None
        if __class__.is_cancel_requested():
            return True, None, None, None, None

        client = None
        key = None
        try:
            with __class__.LOCK:
                key = __class__.get_key(SecretStore.get().resolve_keys(self.platform))
                client = __class__.get_client(
                    url = self.platform.get('api_url'),
                    key = key,
                    format = self.platform.get('api_format'),
                    timeout = self.config.request_timeout,
                    proxy_url = resolve_proxy_url(self.config),
                )

            source_lang, target_lang = self._get_google_language_codes()

            # ponytail: pygtrans 内部已处理 429 退避和 100KB 请求体分块，直接整批提交
            self._begin_attempt_metrics()
            results = client.translate(
                srcs,
                source = source_lang,
                target = target_lang,
            )
            self._consume_http_observation(note_header_ttft=True)
            self._note_http_from(results)
            if not isinstance(results, list):
                # pygtrans returns a Null wrapper instead of raising on HTTP errors.
                response = getattr(results, "response", None)
                self._note_http_from(response)
                if response is not None:
                    response.raise_for_status()
                raise ValueError(f"GoogleFree 请求失败: {results}")
            dsts = [str(item.translatedText) for item in results]
            if len(dsts) != len(srcs):
                self.warning(f"GoogleFree 返回数量不匹配: {len(dsts)}/{len(srcs)}")
                return True, None, None, None, None
        except Exception as e:
            self._record_request_failure(e, client = client, key = key)
            return True, None, None, None, None

        self._note_first_token()
        input_tokens = sum(len(v) for v in srcs)
        output_tokens = sum(len(v) for v in dsts)
        return False, "", self._build_translation_jsonline_response(dsts), input_tokens, output_tokens

    def _get_translators_language_codes(self) -> tuple[str, str]:
        """配置语言码 (ZH/EN/JA) 转 translators 语言码（小写）。"""
        def to_code(value: object) -> str:
            code = str(value or "").strip().upper()
            if code == "ZH":
                return "zh"
            return code.lower()

        target_lang = to_code(self.config.target_language) or "zh"
        source_lang = to_code(self.config.source_language) or "auto"
        return source_lang, target_lang

    def request_bing(self, messages: list[dict[str, str]]) -> tuple[bool, str, str, int, int]:
        srcs = self._extract_translation_inputs(messages)
        if srcs == []:
            self.warning("Bing 请求失败：未从提示词中提取到待翻译文本")
            return True, None, None, None, None
        if __class__.is_cancel_requested():
            return True, None, None, None, None

        try:
            source_lang, target_lang = self._get_translators_language_codes()
            self._begin_attempt_metrics()

            dsts: list[str] = []
            for text in srcs:
                if __class__.is_cancel_requested():
                    return True, None, None, None, None
                # ponytail: translators 库只有单条接口，逐条请求；失败由外层重试/拆批兜底
                dsts.append(BingTranslate.translate_text(
                    text,
                    from_language = source_lang,
                    to_language = target_lang,
                    timeout = self.config.request_timeout,
                ))
            self._consume_http_observation(note_header_ttft=True)
        except Exception as e:
            self._record_request_failure(e)
            return True, None, None, None, None

        self._note_first_token()
        input_tokens = sum(len(v) for v in srcs)
        output_tokens = sum(len(v) for v in dsts)
        return False, "", self._build_translation_jsonline_response(dsts), input_tokens, output_tokens
