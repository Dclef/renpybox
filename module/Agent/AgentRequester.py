"""Agent 专用的工具请求器。

翻译请求器的取消标记和客户端注册表是全局共享的，不能直接拿来跑 Agent。
本类保留相同的三家 SDK 依赖，但把生命周期完全隔离出来。
"""

from __future__ import annotations

import importlib
import json
import re
import threading
import time
from typing import Any, Callable

from base.Base import Base
from base.LogManager import LogManager
from module.Secret.SecretStore import SecretStore
from base.VersionManager import VersionManager
from module.Agent.AgentImage import AgentImage
from module.Agent.types import AgentRequestResult, AgentToolCall, ToolDef, ToolResult
from module.Config import Config
from module.Localizer.Localizer import Localizer


TextDeltaCallback = Callable[[str], None]


def _content_parts(content: Any) -> tuple[str, list[AgentImage]]:
    """把内部 content 拆成文本和图片。字符串保持原样，其它形态按 str() 兜底。"""

    if isinstance(content, str):
        return content, []
    if isinstance(content, list):
        texts: list[str] = []
        images: list[AgentImage] = []
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "text":
                texts.append(str(part.get("text") or ""))
            elif part.get("type") == "agent_image" and isinstance(part.get("image"), AgentImage):
                images.append(part["image"])
        return "".join(texts), images
    return str(content), []


def _with_images(text: str, images: list[AgentImage], vendor: str) -> Any:
    """没有图片时返回原文本；有图片时返回该供应商的 content parts。"""

    if not images:
        return text
    if vendor == "anthropic":
        return [{"type": "text", "text": text}, *[image.anthropic_part() for image in images]]
    if vendor == "google":
        return [
            AgentRequester._google_text_part(text),
            *[image.google_part() for image in images],
        ]
    if vendor == "openai":
        return [{"type": "text", "text": text}, *[image.openai_part() for image in images]]
    return text


def _openai_message(message: dict[str, Any]) -> dict[str, Any]:
    """字符串 content 原样透传；list content 转成端点认识的 image_url parts。"""

    if "thinking_blocks" in message:
        # Anthropic 专用的思考块；严格的 OpenAI 兼容端点会拒绝不认识的字段。
        message = {key: value for key, value in message.items() if key != "thinking_blocks"}
    content = message.get("content")
    if not isinstance(content, list):
        return message
    text, images = _content_parts(content)
    converted = dict(message)
    if images:
        converted["content"] = _with_images(text, images, "openai")
    else:
        converted["content"] = [{"type": "text", "text": text}]
    return converted


THINKING_LEVELS = {"OFF", "LOW", "MEDIUM", "HIGH", "MAX"}

# Agent 的输出预算与翻译任务的行数上限无关：一次 write_translation_batch 要吐
# 一整批 JSON，被 token_threshold（默认 20 行）压到 1024 会直接截断参数，
# 表现成「缺少必填参数：translations」并且模型反复重试也修不好。
AGENT_MIN_OUTPUT_TOKENS = 8192


class _LazyModule:
    """首次访问属性时再加载供应商 SDK，避免打开 Agent 页面时阻塞启动。"""

    def __init__(self, module_name: str) -> None:
        self._module_name = module_name
        self._module: Any | None = None

    def _load(self) -> Any:
        if self._module is None:
            self._module = importlib.import_module(self._module_name)
        return self._module

    def __getattr__(self, name: str) -> Any:
        return getattr(self._load(), name)


# 保留模块级名称，兼容已有测试和外部调用方的补丁入口；实际导入延迟到请求发送时。
anthropic = _LazyModule("anthropic")
httpx = _LazyModule("httpx")
openai = _LazyModule("openai")
genai = _LazyModule("google.genai")
types = _LazyModule("google.genai.types")


class AgentRequester:
    """执行一次 Agent 回合，并按需回报文本与思考增量。"""

    CLIENT_REGISTRY: dict[tuple[str, str, str, int, int], Any] = {}
    CLIENT_LOCK = threading.RLock()
    MAX_RETRY = 2
    # 限流退避：按尝试次序取用。只对限流生效，普通失败仍然立即重试 ——
    # 网络抖动等故障等待没有意义，反而拖慢用户可见的失败时间。
    RETRY_BACKOFF_SECONDS = (2.0, 4.0)
    # 退避期间的分段长度：用户点停止要能立刻生效，不能一次睡到底。
    BACKOFF_SLICE_SECONDS = 0.1
    RE_RATE_LIMIT = re.compile(
        r"\b(429|rate[\s_-]?limit|too many requests|resource[\s_-]?exhausted)\b",
        re.IGNORECASE,
    )
    # 上下文超长：必须先于限流/普通失败识别，否则会被当成 REQUEST_FAILED 原样重试。
    RE_CONTEXT_LENGTH = re.compile(
        r"("
        r"context[\s_-]?length(?:_exceeded)?"
        r"|maximum context length"
        r"|prompt is too long"
        r"|input is too long"
        r"|reduce the length of the messages"
        r"|too many tokens"
        r"|exceeds the context window"
        r"|context window"
        r")",
        re.IGNORECASE,
    )
    RE_SECRET = re.compile(r"sk-[A-Za-z0-9_-]{6,}")
    RE_O_SERIES = re.compile(r"o\d(?:$|-)", re.IGNORECASE)
    RE_GPT5 = re.compile(r"gpt-5", re.IGNORECASE)
    RE_QWEN3_5 = re.compile(r"qwen3(?:\.|-)?5", re.IGNORECASE)
    RE_QWEN3 = re.compile(r"qwen3", re.IGNORECASE)
    RE_DOUBAO = (
        re.compile(r"doubao-seed-1(?:\.|-)6", re.IGNORECASE),
        re.compile(r"doubao-seed-1(?:\.|-)8", re.IGNORECASE),
        re.compile(r"doubao-seed-2(?:\.|-)0", re.IGNORECASE),
    )
    RE_THINKING = tuple(
        re.compile(name, re.IGNORECASE) for name in ("glm", "kimi", "deepseek")
    )
    RE_CLAUDE = tuple(
        re.compile(name, re.IGNORECASE)
        for name in ("claude-3-7-sonnet", "claude-opus-4-0", "claude-sonnet-4-0")
    )

    def __init__(
        self,
        config: Config,
        platform: dict[str, Any],
        *,
        thinking_level: Any = None,
    ) -> None:
        self.config = config
        self.platform = platform
        self.cancel_event = threading.Event()
        self.last_error_message = ""
        self._last_error_type = ""
        self._last_error_status = None
        # 本轮是否撞过限流；每次工具请求开始时重置，用于把最终失败归因为限流。
        self._rate_limited = False
        # 被端点以「上限过高」拒绝后动态下调；0 表示仍用按模型推导的值。
        self._output_limit_override = 0
        self._llm_trace_id = ""
        self._llm_trace_log = True
        self._trace_attempt = 1
        self._trace_ttft_ms: float | None = None
        self._trace_http_status: int | None = None
        self._trace_attempt_started = 0.0
        self._trace_ttft_noted = False
        self.thinking_level = self._normalize_thinking_level(
            platform.get("thinking") if thinking_level is None else thinking_level
        )

    @staticmethod
    def _normalize_thinking_level(value: Any) -> str:
        """兼容平台旧布尔值与新档位结构，非法值保持关闭。"""
        if isinstance(value, dict):
            value = value.get("level", "OFF")
        elif value is True:
            value = "HIGH"
        level = str(value or "OFF").upper().strip()
        return level if level in THINKING_LEVELS else "OFF"

    @staticmethod
    def _value(value: Any, name: str, default: Any = None) -> Any:
        if isinstance(value, dict):
            return value.get(name, default)
        return getattr(value, name, default)

    @staticmethod
    def _format_name(value: Any) -> str:
        return str(value or "").casefold()

    def _api_format(self) -> str:
        return self._format_name(self.platform.get("api_format"))

    def _api_key(self) -> str:
        keys = SecretStore.get().resolve_keys(self.platform)
        if isinstance(keys, str):
            return keys
        if isinstance(keys, (list, tuple)):
            return str(keys[0]) if keys else "no_key_required"
        return "no_key_required"

    def _timeout(self) -> int:
        try:
            return max(1, int(getattr(self.config, "request_timeout", 60)))
        except (TypeError, ValueError):
            return 60

    def _output_token_limit(self) -> int:
        """Agent 的输出上限，按模型容量推导，与翻译任务的行数无关。

        这里必须用 ModelBudget，而不是 ``config.token_threshold``：后者是每次翻译
        的行数（默认 20），当输出上限会算成 1024，整批工具参数的 JSON 直接被截断，
        模型只能看到「缺少必填参数」，怎么重试都修不好。

        优先级：本次运行内被端点拒绝后的降档 > 本进程记住的模型实测值 > 模型容量。
        """
        if self._output_limit_override > 0:
            return self._output_limit_override
        remembered = self._remembered_output_limit()
        if remembered > 0:
            return remembered
        from module.Agent.ModelBudget import resolve_capability

        # 容量解析要带上运行时模型目录，与 AgentService._apply_model_budget 同口径：
        # 目录是现取的，模型换代不必改代码。目录只读缓存不联网，不会拖慢请求。
        catalog = None
        try:
            from module.Agent.ModelCatalog import get as get_catalog

            catalog = get_catalog(self.platform)
        except Exception:  # noqa: BLE001 - 目录缺失退回内置表
            catalog = None
        try:
            _context, output = resolve_capability(self.platform, catalog)
            budget = int(output)
        except (TypeError, ValueError):
            budget = 0
        return max(AGENT_MIN_OUTPUT_TOKENS, budget)

    def _model_key(self) -> str:
        return str(self.platform.get("model") or "").strip().casefold()

    def _remembered_output_limit(self) -> int:
        """读取「这个模型实际能接受多大输出」的历史结论。"""
        table = self.config.__dict__.setdefault("_agent_output_limits", {})
        if not isinstance(table, dict) or not self._model_key():
            return 0
        try:
            value = int(table.get(self._model_key()) or 0)
        except (TypeError, ValueError):
            return 0
        return value if value >= AGENT_MIN_OUTPUT_TOKENS else 0

    def _remember_output_limit(self, value: int) -> None:
        """把降档结果记住，下次开新会话不必再先撞一次 400。

        只放在当前进程内存里，不写 config.json：这是端点行为的实测缓存，
        不该变成一个用户可见、需要同步的手工配置项。
        """
        key = self._model_key()
        if not key:
            return
        table = self.config.__dict__.setdefault("_agent_output_limits", {})
        if not isinstance(table, dict):
            table = {}
            self.config.__dict__["_agent_output_limits"] = table
        # 只记「比当前生效值更小」的结论；同名模型换了接口也不该放大预算。
        previous = 0
        try:
            previous = int(table.get(key) or 0)
        except (TypeError, ValueError):
            previous = 0
        if previous and previous <= value:
            return
        table[key] = int(value)

    def _client_key(self) -> tuple[str, str, str, int, int]:
        return (
            str(self.platform.get("api_url") or ""),
            self._api_key(),
            self._api_format(),
            self._timeout(),
            id(self),
        )

    @classmethod
    def _close_client(cls, client: Any) -> None:
        try:
            close = getattr(client, "close", None)
            if callable(close):
                close()
        except Exception:
            pass

    def _get_client(self) -> Any:
        key = self._client_key()
        with self.CLIENT_LOCK:
            cached = self.CLIENT_REGISTRY.get(key)
            if cached is not None:
                try:
                    from module.Engine.LlmTrace import attach_sdk_http_observer

                    attach_sdk_http_observer(cached)
                except Exception:
                    pass
                return cached

        timeout = self._timeout()
        url = str(self.platform.get("api_url") or "")
        api_key = self._api_key()
        api_format = self._api_format()
        if api_format == str(Base.APIFormat.GOOGLE).casefold():
            client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(
                    base_url=url,
                    timeout=timeout * 1000,
                    headers={
                        "User-Agent": f"RenpyBox/{VersionManager.get().get_version()} (https://github.com/dclef/RenpyBox",
                    },
                ),
            )
        elif api_format == str(Base.APIFormat.ANTHROPIC).casefold():
            client = anthropic.Anthropic(
                base_url=url,
                api_key=api_key,
                timeout=httpx.Timeout(read=timeout, pool=8.0, write=8.0, connect=8.0),
                max_retries=1,
            )
        else:
            client = openai.OpenAI(
                base_url=url,
                api_key=api_key,
                timeout=httpx.Timeout(read=timeout, pool=8.0, write=8.0, connect=8.0),
                max_retries=1,
            )

        with self.CLIENT_LOCK:
            existing = self.CLIENT_REGISTRY.get(key)
            if existing is not None:
                self._close_client(client)
                try:
                    from module.Engine.LlmTrace import attach_sdk_http_observer

                    attach_sdk_http_observer(existing)
                except Exception:
                    pass
                return existing
            self.CLIENT_REGISTRY[key] = client
            try:
                from module.Engine.LlmTrace import attach_sdk_http_observer

                attach_sdk_http_observer(client)
            except Exception:
                pass
            return client

    @classmethod
    def close_all_clients(cls) -> None:
        with cls.CLIENT_LOCK:
            clients = list({id(client): client for client in cls.CLIENT_REGISTRY.values()}.values())
            cls.CLIENT_REGISTRY.clear()
        for client in clients:
            cls._close_client(client)

    def cancel(self) -> None:
        self.cancel_event.set()
        self.close()

    def close(self) -> None:
        """释放当前 Agent 请求独占的客户端。"""
        # 注册键包含 requester 身份，停止时不会关闭其他 Agent 会话。
        key = self._client_key()
        with self.CLIENT_LOCK:
            client = self.CLIENT_REGISTRY.pop(key, None)
        if client is not None:
            self._close_client(client)

    def _cancelled(self) -> bool:
        return self.cancel_event.is_set()

    @staticmethod
    def _tool_defs(tools: list[ToolDef | dict[str, Any]]) -> list[ToolDef]:
        result: list[ToolDef] = []
        for item in tools:
            if isinstance(item, ToolDef):
                result.append(item)
                continue
            if not isinstance(item, dict):
                continue
            function = item.get("function", item)
            if not isinstance(function, dict) or not function.get("name"):
                continue
            schema = function.get("parameters") or item.get("input_schema") or {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            }
            result.append(ToolDef(
                name=str(function["name"]),
                description=str(function.get("description", "")),
                parameters_schema=schema,
                handler=lambda **_: ToolResult(
                    False,
                    Localizer.get().agent_request_schema_only,
                    code="SCHEMA_ONLY",
                ),
            ))
        return result

    @staticmethod
    def _decode_arguments(value: Any) -> dict[str, Any]:
        if isinstance(value, dict):
            return value
        if not isinstance(value, str) or not value.strip():
            return {}
        try:
            decoded = json.loads(value)
        except (TypeError, ValueError):
            return {}
        return decoded if isinstance(decoded, dict) else {}

    @staticmethod
    def _is_complete_json(value: str) -> bool:
        """判断流式拼起来的参数是不是一个完整的 JSON 对象。"""
        try:
            return isinstance(json.loads(value), dict)
        except (TypeError, ValueError):
            return False

    def _truncation_failure(self) -> AgentRequestResult:
        """输出被 max_tokens 截断时的统一失败结果。

        不算「模型不会用工具」：告诉它降低单次条目数就能继续，避免原地重试。
        """
        return AgentRequestResult.failure(
            "TOOL_ARGUMENTS_TRUNCATED",
            Localizer.get().agent_tool_arguments_truncated.format(
                limit=self._output_token_limit()
            ),
        )

    @staticmethod
    def _openai_hit_length(response: Any) -> bool:
        choices = AgentRequester._value(response, "choices", []) or []
        if not choices:
            return False
        return str(AgentRequester._value(choices[0], "finish_reason", "") or "") == "length"

    @staticmethod
    def _anthropic_hit_limit(response: Any) -> bool:
        return str(AgentRequester._value(response, "stop_reason", "") or "") == "max_tokens"

    @staticmethod
    def _google_hit_limit(response: Any) -> bool:
        candidates = AgentRequester._value(response, "candidates", []) or []
        if not candidates:
            return False
        reason = AgentRequester._value(candidates[0], "finish_reason", "")
        name = str(getattr(reason, "name", reason) or "")
        return name.upper() == "MAX_TOKENS" or name == "2"

    @staticmethod
    def _nested_value(value: Any, path: str, default: Any = None) -> Any:
        """按点号路径取值，例如 ``prompt_tokens_details.cached_tokens``。

        供应商的缓存命中字段普遍嵌在 usage 子对象里，``_value`` 只能取一层，
        这里补一条可读的嵌套通道；任一层缺失就返回默认值。
        """

        current = value
        for part in str(path).split("."):
            if current is None:
                return default
            current = AgentRequester._value(current, part, None)
        return default if current is None else current

    @staticmethod
    def _usage(
        value: Any,
        input_names: tuple[str, ...],
        output_names: tuple[str, ...],
        cached_names: tuple[str, ...] = (),
    ) -> dict[str, int]:
        result: dict[str, int] = {}
        for name in input_names:
            amount = AgentRequester._nested_value(value, name, None)
            if amount is not None:
                result["input_tokens"] = int(amount)
                break
        for name in output_names:
            amount = AgentRequester._nested_value(value, name, None)
            if amount is not None:
                result["output_tokens"] = int(amount)
                break
        for name in cached_names:
            amount = AgentRequester._nested_value(value, name, None)
            if amount is not None:
                result["cached_tokens"] = int(amount)
                break
        return result

    def _emit_text(self, callback: TextDeltaCallback | None, text: Any) -> None:
        """把供应商增量安全地交给 UI；UI 回调异常不能中断网络流。"""
        if not isinstance(text, str) or not text:
            return
        self._note_first_token()
        if callback is None:
            return
        try:
            callback(text)
        except Exception:
            pass

    def _agent_trace_preview(self, messages: list[dict[str, Any]]) -> str:
        parts: list[str] = []
        for message in messages or []:
            if not isinstance(message, dict):
                parts.append(str(message))
                continue
            content = message.get("content")
            if isinstance(content, list):
                text, _images = _content_parts(content)
            else:
                text = "" if content is None else str(content)
            role = str(message.get("role") or "")
            parts.append(f"{role}: {text}" if role else text)
        return "\n".join(parts)

    def _begin_agent_trace(
        self,
        messages: list[dict[str, Any]],
        tools: list[Any],
        caller: str,
        *,
        log: bool = True,
    ) -> str:
        try:
            from module.Engine.LlmTrace import get_llm_trace_store

            preview = self._agent_trace_preview(messages)
            tool_count = len(tools or [])
            platform = self.platform if isinstance(self.platform, dict) else {}
            return get_llm_trace_store().begin(
                caller=str(caller or "agent"),
                label="text" if tool_count == 0 else f"tools:{tool_count}",
                model=str(platform.get("model") or ""),
                input_items=len(messages or []),
                input_bytes=len(preview.encode("utf-8", errors="replace")),
                chunk_preview=preview,
                config=getattr(self, "config", None),
                log=log,
            )
        except Exception:
            return ""

    def _finish_agent_trace(
        self,
        trace_id: str,
        result: AgentRequestResult | None,
        *,
        log: bool = True,
    ) -> None:
        if not trace_id:
            return
        try:
            from module.Engine.LlmTrace import get_llm_trace_store

            if result is None:
                result = AgentRequestResult.failure(
                    "REQUEST_FAILED",
                    self.last_error_message or "请求失败",
                )
            response = result.text or ""
            if result.tool_calls and not response.strip():
                response = result.tool_payload()
            usage = result.usage or {}
            warning_reason = ""
            empty_response = False
            finish_reason = ""
            upstream_error = False
            if result.success:
                status = "ok"
                if not response.strip():
                    status = "warning"
                    warning_reason = "空响应"
                    empty_response = True
            elif result.error_code == "CANCELLED":
                status = "warning"
                # 取消单独记一条 WARNING，原因固定为「用户取消」，避免和空响应等异常混在一起。
                warning_reason = "用户取消"
            else:
                status = "error"
                warning_reason = result.error_code or result.error_message or "请求失败"
                if result.error_code == "TOOL_ARGUMENTS_TRUNCATED":
                    finish_reason = "length"
                upstream_error = result.error_code not in {"NO_TOOLS", "UNSUPPORTED_AGENT_PLATFORM"}
            self._flush_trace_metrics(result)
            get_llm_trace_store().finish(
                trace_id,
                status=status,
                think=result.reasoning or None,
                response_text=response,
                output_count=(1 if (result.text or "").strip() else 0) + len(result.tool_calls),
                finish_reason=finish_reason,
                input_tokens=usage.get("input_tokens"),
                output_tokens=usage.get("output_tokens"),
                warning_reason=warning_reason,
                error_message="" if result.success or result.error_code == "CANCELLED" else (
                    result.error_message or warning_reason
                ),
                ttft_ms=self._trace_ttft_ms,
                http_status=self._trace_http_status,
                attempt=self._trace_attempt,
                empty_response=empty_response,
                upstream_error=upstream_error,
                log=log,
                config=getattr(self, "config", None),
            )
        except Exception:
            return

    def _reset_trace_metrics(self) -> None:
        self._trace_attempt = 1
        self._trace_ttft_ms = None
        self._trace_http_status = None
        self._trace_attempt_started = time.perf_counter()
        self._trace_ttft_noted = False

    def _begin_trace_attempt(self, attempt: int) -> None:
        try:
            number = int(attempt)
        except (TypeError, ValueError):
            number = 1
        self._trace_attempt = max(1, number)
        self._trace_attempt_started = time.perf_counter()
        self._trace_ttft_noted = False
        self._trace_ttft_ms = None
        try:
            from module.Engine.LlmTrace import reset_http_observation

            reset_http_observation()
        except Exception:
            pass
        self._push_trace_metrics(attempt=self._trace_attempt)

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
        self._trace_http_status = value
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

    def _note_http_from(self, value: Any) -> None:
        status = self._http_status_from(value)
        if status is not None:
            self._note_http_status(status)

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
        if self._trace_ttft_noted:
            return
        started = self._trace_attempt_started or 0.0
        if started <= 0 or not isinstance(headers_at, (int, float)):
            return
        self._trace_ttft_ms = round(max(0.0, (float(headers_at) - started) * 1000), 3)
        self._trace_ttft_noted = True
        self._push_trace_metrics(ttft_ms=self._trace_ttft_ms)

    def _note_first_token(self) -> None:
        if self._trace_ttft_noted:
            return
        started = self._trace_attempt_started or 0.0
        if started <= 0:
            return
        self._trace_ttft_ms = round(max(0.0, (time.perf_counter() - started) * 1000), 3)
        self._trace_ttft_noted = True
        self._push_trace_metrics(ttft_ms=self._trace_ttft_ms)

    def _flush_trace_metrics(self, result: AgentRequestResult | None) -> None:
        if self._trace_ttft_ms is None and result is not None and result.success:
            started = self._trace_attempt_started or 0.0
            if started > 0:
                self._trace_ttft_ms = round(max(0.0, (time.perf_counter() - started) * 1000), 3)
        self._push_trace_metrics(
            ttft_ms=self._trace_ttft_ms,
            http_status=self._trace_http_status,
            attempt=self._trace_attempt,
        )

    def _note_trace_retry(self, reason: str) -> None:
        trace_id = getattr(self, "_llm_trace_id", "")
        if not trace_id:
            return
        try:
            from module.Engine.LlmTrace import get_llm_trace_store

            text = " ".join(str(reason or "").split()) or "请求失败"
            if not text.startswith("重试"):
                text = f"重试：{text}"
            get_llm_trace_store().note_warning(
                trace_id,
                text,
                config=getattr(self, "config", None),
                log=bool(getattr(self, "_llm_trace_log", True)),
            )
        except Exception:
            return

    def _capture_reasoning(self, trace_id: str, callback: TextDeltaCallback) -> TextDeltaCallback:
        def wrapped(delta: str) -> None:
            if isinstance(delta, str) and delta:
                try:
                    from module.Engine.LlmTrace import get_llm_trace_store

                    get_llm_trace_store().append_think(trace_id, delta)
                except Exception:
                    pass
            callback(delta)

        return wrapped

    def request_text(
        self,
        messages: list[dict[str, Any]],
        *,
        on_text_delta: TextDeltaCallback | None = None,
        on_reasoning_delta: TextDeltaCallback | None = None,
        trace_caller: str = "agent",
        record_trace: bool = True,
    ) -> AgentRequestResult:
        """不带工具跑一次纯文本请求，用于上下文摘要。

        复用同一个 requester 实例（同一套客户端缓存与密钥轮换），
        只是把工具列表清空 —— 摘要不需要模型调用任何工具。
        ``record_trace=False`` 时不记这条调用，方便外层（如术语提取）自己记一条。
        """

        return self.request_tools(
            messages,
            [],
            on_text_delta=on_text_delta,
            on_reasoning_delta=on_reasoning_delta,
            trace_caller=trace_caller,
            record_trace=record_trace,
        )

    def request_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[ToolDef | dict[str, Any]],
        *,
        on_text_delta: TextDeltaCallback | None = None,
        on_reasoning_delta: TextDeltaCallback | None = None,
        trace_caller: str = "agent",
        record_trace: bool = True,
    ) -> AgentRequestResult:
        """执行一次工具请求；传入回调时按 token 增量回报可见文本。"""

        write_log = True
        self._llm_trace_log = write_log
        self._reset_trace_metrics()
        trace_id = ""
        if record_trace:
            trace_id = self._begin_agent_trace(messages, tools, trace_caller, log=write_log)
        previous = getattr(self, "_llm_trace_id", "")
        self._llm_trace_id = trace_id
        if trace_id:
            self._push_trace_metrics(attempt=self._trace_attempt)
        if trace_id and on_reasoning_delta is not None:
            on_reasoning_delta = self._capture_reasoning(trace_id, on_reasoning_delta)
        result: AgentRequestResult | None = None
        try:
            result = self._execute_request_tools(
                messages,
                tools,
                on_text_delta=on_text_delta,
                on_reasoning_delta=on_reasoning_delta,
            )
            return result
        except Exception as exc:
            if result is None:
                result = AgentRequestResult.failure("REQUEST_FAILED", str(exc))
            raise
        finally:
            self._llm_trace_id = previous
            if trace_id:
                self._finish_agent_trace(trace_id, result, log=write_log)

    def _execute_request_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[ToolDef | dict[str, Any]],
        *,
        on_text_delta: TextDeltaCallback | None = None,
        on_reasoning_delta: TextDeltaCallback | None = None,
    ) -> AgentRequestResult:
        """执行一次工具请求；传入回调时按 token 增量回报可见文本。"""
        api_format = self._api_format()
        if api_format in {str(fmt).casefold() for fmt in Base.MACHINE_API_FORMATS} | {
            str(Base.APIFormat.SAKURALLM).casefold(),
        }:
            return AgentRequestResult.failure(
                "UNSUPPORTED_AGENT_PLATFORM",
                Localizer.get().agent_request_unsupported_platform,
            )
        if api_format not in {
            str(Base.APIFormat.OPENAI).casefold(),
            str(Base.APIFormat.ANTHROPIC).casefold(),
            str(Base.APIFormat.GOOGLE).casefold(),
        }:
            return AgentRequestResult.failure(
                "UNSUPPORTED_AGENT_PLATFORM",
                Localizer.get().agent_request_unsupported_format,
            )

        definitions = self._tool_defs(tools)
        # 摘要请求（request_text）传空工具列表：不是错误，只是不带工具跑一次。
        if tools and not definitions:
            return AgentRequestResult.failure(
                "NO_TOOLS",
                Localizer.get().agent_request_no_tools,
            )

        self._rate_limited = False
        for attempt in range(self.MAX_RETRY):
            if self._cancelled():
                return AgentRequestResult.failure(
                    "CANCELLED",
                    Localizer.get().agent_request_cancelled,
                )
            self._begin_trace_attempt(attempt + 1)
            try:
                if api_format == str(Base.APIFormat.ANTHROPIC).casefold():
                    return self._request_anthropic(
                        messages,
                        definitions,
                        on_text_delta=on_text_delta,
                        on_reasoning_delta=on_reasoning_delta,
                    )
                if api_format == str(Base.APIFormat.GOOGLE).casefold():
                    return self._request_google(
                        messages,
                        definitions,
                        on_text_delta=on_text_delta,
                        on_reasoning_delta=on_reasoning_delta,
                    )
                return self._request_openai(
                    messages,
                    definitions,
                    on_text_delta=on_text_delta,
                    on_reasoning_delta=on_reasoning_delta,
                )
            except openai.BadRequestError as exc:
                self._remember_error(exc)
                # 上下文超长经常以 400 返回。原样重试没有意义，交给会话层压缩后再发。
                if self._is_context_length_exceeded(exc):
                    return AgentRequestResult.failure(
                        "CONTEXT_LENGTH_EXCEEDED",
                        Localizer.get().agent_request_context_length,
                    )
                # 不少兼容端点不接受「比它自己支持值更大」的 max_tokens，会在
                # 参数校验阶段直接 400。此时把输出预算减半再试一次，而不是让用户
                # 看到「请求失败」却不知道是预算过高。
                if self._shrink_output_budget(str(exc)) and attempt + 1 < self.MAX_RETRY:
                    self._note_trace_retry("输出上限被拒绝")
                    continue
                return AgentRequestResult.failure(
                    "BAD_REQUEST",
                    Localizer.get().agent_request_bad_request,
                )
            except Exception as exc:
                self._remember_error(exc)
                if self._cancelled():
                    return AgentRequestResult.failure(
                        "CANCELLED",
                        Localizer.get().agent_request_cancelled,
                    )
                # 上下文超长不能当限流或普通失败：同一份消息再打一次仍会溢出。
                if self._is_context_length_exceeded(exc):
                    return AgentRequestResult.failure(
                        "CONTEXT_LENGTH_EXCEEDED",
                        Localizer.get().agent_request_context_length,
                    )
                # 限流是唯一值得等待的错误：背靠背重试两次大概率仍是 429。
                # 普通异常保持立即重试，不改变既有行为。
                if self._is_rate_limited(exc) and attempt + 1 < self.MAX_RETRY:
                    if self._backoff(attempt):
                        self._rate_limited = True
                        self._note_trace_retry("限流")
                        continue
                    return AgentRequestResult.failure(
                        "CANCELLED",
                        Localizer.get().agent_request_cancelled,
                    )
                if attempt + 1 < self.MAX_RETRY:
                    self._note_trace_retry(self.last_error_message or "请求失败")
                    continue
        if self._rate_limited:
            return AgentRequestResult.failure(
                "RATE_LIMITED",
                Localizer.get().agent_request_rate_limited,
            )
        return AgentRequestResult.failure(
            "REQUEST_FAILED",
            self._request_failed_message(),
        )

    def _remember_error(self, exc: BaseException) -> None:
        self.last_error_message = str(exc)
        self._last_error_type = type(exc).__name__
        status = getattr(exc, "status_code", None)
        try:
            self._last_error_status = int(status) if status is not None else None
        except (TypeError, ValueError):
            self._last_error_status = None
        if self._last_error_status is None:
            self._last_error_status = self._http_status_from(exc)
        if self._last_error_status is None:
            self._last_error_status = self._http_status_from(getattr(exc, "response", None))
        if self._last_error_status is not None:
            self._note_http_status(self._last_error_status)

    def _request_failed_message(self) -> str:
        """真实失败原因：类型、HTTP 状态、截断后的消息。密钥打码，不含请求体。"""
        message = self.RE_SECRET.sub("sk-***", str(self.last_error_message or ""))
        message = " ".join(message.split())
        if len(message) > 160:
            message = message[:160]
        status = "" if self._last_error_status is None else str(self._last_error_status)
        reason = " ".join(part for part in (self._last_error_type, status, message) if part).strip()
        if not reason:
            return Localizer.get().agent_request_failed
        return Localizer.get().agent_request_failed_detail.format(reason=reason)

    def _error_haystack(self, exc: BaseException) -> str:
        """拼出可用于分类的错误文本：消息、code、body 都看一眼。"""

        parts = [str(exc)]
        for attr in ("code", "type", "message"):
            value = getattr(exc, attr, None)
            if value:
                parts.append(str(value))
        body = getattr(exc, "body", None)
        if body is not None:
            parts.append(str(body))
        return " ".join(parts)

    def _is_context_length_exceeded(self, exc: BaseException) -> bool:
        """识别上下文超长。必须先于限流判断，避免被当成可重试的上游错误。"""

        name = type(exc).__name__.casefold()
        if "contextlength" in name or "contextwindow" in name:
            return True
        return bool(self.RE_CONTEXT_LENGTH.search(self._error_haystack(exc)))

    def _is_rate_limited(self, exc: Exception) -> bool:
        """识别限流。兼容端点的报错文本不可控，所以类型与文本两路都看。"""

        name = type(exc).__name__.casefold()
        if "ratelimit" in name or "toomanyrequests" in name:
            return True
        status = getattr(exc, "status_code", None)
        if status is not None:
            try:
                if int(status) == 429:
                    return True
            except (TypeError, ValueError):
                pass
        return bool(self.RE_RATE_LIMIT.search(str(exc)))

    def _backoff(self, attempt: int) -> bool:
        """按尝试次序退避。返回 False 表示期间被取消。"""

        table = self.RETRY_BACKOFF_SECONDS
        seconds = table[min(attempt, len(table) - 1)]
        slice_seconds = self.BACKOFF_SLICE_SECONDS
        waited = 0.0
        while waited < seconds:
            if self._cancelled():
                return False
            step = min(slice_seconds, seconds - waited)
            time.sleep(step)
            waited += step
        return not self._cancelled()

    def _shrink_output_budget(self, message: str) -> bool:
        """识别「输出上限过高」类报错并下调预算，返回是否已下调。"""
        text = str(message or "").casefold()
        if not any(
            token in text
            for token in ("max_tokens", "max_output_tokens", "max_completion_tokens")
        ):
            return False
        current = self._output_token_limit()
        if current <= AGENT_MIN_OUTPUT_TOKENS:
            return False
        self._output_limit_override = max(AGENT_MIN_OUTPUT_TOKENS, current // 2)
        # 记住这次降档：同一模型下次直接按记住的值发，不必再撞一次 400。
        self._remember_output_limit(self._output_limit_override)
        LogManager.get().warning(
            f"Agent 输出上限 {current} 被拒绝，下调到 {self._output_limit_override} 重试"
        )
        return True

    def _apply_openai_thinking(self, payload: dict[str, Any], messages: list[dict[str, Any]]) -> None:
        """按 OpenAI 兼容模型的约定写入思考控制参数。"""
        model = str(self.platform.get("model") or "")
        level = self.thinking_level
        extra_body = dict(payload.get("extra_body") or {})

        if self.RE_GPT5.search(model):
            extra_body["reasoning_effort"] = "none" if level == "OFF" else level.lower()
        elif self.RE_QWEN3_5.search(model):
            extra_body["enable_thinking"] = level != "OFF"
        elif any(pattern.search(model) for pattern in self.RE_DOUBAO):
            extra_body["reasoning_effort"] = "minimal" if level == "OFF" else level.lower()
        elif any(pattern.search(model) for pattern in self.RE_THINKING):
            if level == "OFF":
                extra_body["thinking"] = {"type": "disabled"}
            else:
                extra_body["thinking"] = {"type": "enabled"}
                if "deepseek" in model.casefold():
                    extra_body["reasoning_effort"] = (
                        "low" if level == "LOW" else "max" if level == "MAX" else "high"
                    )
        elif self.RE_QWEN3.search(model) and level == "OFF" and messages:
            # 旧版 Qwen 兼容端点没有 thinking 字段时，用提示后缀关闭思考。
            last = messages[-1]
            if last.get("role") == "user" and isinstance(last.get("content"), str):
                if "/no_think" not in last["content"]:
                    last["content"] = last["content"].rstrip() + "\n/no_think"

        if extra_body:
            payload["extra_body"] = extra_body

    @classmethod
    def _google_thinking_config(cls, model: str, level: str) -> Any:
        """构造 Gemini 思考配置；未知模型不强行注入供应商私有字段。"""
        lowered = model.casefold()
        known = any(token in lowered for token in ("gemini-2.5", "gemini-3"))
        if not known:
            return None

        budgets = {"OFF": 0, "LOW": 384, "MEDIUM": 768, "HIGH": 1024, "MAX": 1024}
        budget = budgets.get(level, 0)
        thinking_config_type = getattr(types, "ThinkingConfig", None)
        if not callable(thinking_config_type):
            return {"thinking_budget": budget, "include_thoughts": level != "OFF"}

        thinking_level_enum = getattr(types, "ThinkingLevel", None)
        if level != "OFF" and thinking_level_enum is not None:
            enum_name = "HIGH" if level == "MAX" else level
            enum_value = getattr(thinking_level_enum, enum_name, None)
            if enum_value is not None:
                try:
                    return thinking_config_type(
                        thinking_level=enum_value,
                        include_thoughts=True,
                    )
                except Exception:
                    pass
        try:
            return thinking_config_type(
                thinking_budget=budget,
                include_thoughts=level != "OFF",
            )
        except Exception:
            return {"thinking_budget": budget, "include_thoughts": level != "OFF"}

    def _request_openai(
        self,
        messages: list[dict[str, Any]],
        tools: list[ToolDef],
        *,
        on_text_delta: TextDeltaCallback | None = None,
        on_reasoning_delta: TextDeltaCallback | None = None,
    ) -> AgentRequestResult:
        client = self._get_client()
        messages = [_openai_message(item) for item in messages]
        payload: dict[str, Any] = {
            "model": self.platform.get("model"),
            "messages": messages,
        }
        # 摘要请求不带工具：有些兼容端点不接受空 tools 数组，直接不传该键。
        if tools:
            payload["tools"] = [tool.openai_schema() for tool in tools]
            payload["tool_choice"] = "auto"
        max_tokens = self._output_token_limit()
        model = str(self.platform.get("model") or "")
        api_url = str(self.platform.get("api_url") or "")
        if api_url.startswith("https://api.openai.com") or self.RE_O_SERIES.search(model):
            payload["max_completion_tokens"] = max_tokens
        else:
            payload["max_tokens"] = max_tokens
        self._apply_openai_thinking(payload, messages)
        if on_text_delta is not None or on_reasoning_delta is not None:
            return self._request_openai_stream(
                client,
                payload,
                on_text_delta,
                on_reasoning_delta,
            )

        response = client.chat.completions.create(**payload)
        self._consume_http_observation(note_header_ttft=True)
        self._note_http_from(response)
        return self._parse_openai_response(response)

    def _parse_openai_response(self, response: Any) -> AgentRequestResult:
        choices = self._value(response, "choices", []) or []
        message = self._value(choices[0], "message", {}) if choices else {}
        calls: list[AgentToolCall] = []
        for index, call in enumerate(self._value(message, "tool_calls", []) or []):
            function = self._value(call, "function", {})
            calls.append(
                AgentToolCall(
                    call_id=str(self._value(call, "id", f"call-{index}")),
                    name=str(self._value(function, "name", "")),
                    arguments=self._decode_arguments(self._value(function, "arguments", "{}")),
                )
            )
        usage = self._usage(
            self._value(response, "usage", None),
            ("prompt_tokens", "input_tokens"),
            ("completion_tokens", "output_tokens"),
            (
                "prompt_tokens_details.cached_tokens",
                "prompt_cache_hit_tokens",
                "cache_read_input_tokens",
                "cached_tokens",
            ),
        )
        # finish_reason=length 说明输出被 max_tokens 砍断，参数一定不完整。
        if self._openai_hit_length(response):
            return self._truncation_failure()
        text = str(self._value(message, "content", "") or "")
        reasoning = str(self._value(message, "reasoning_content", "") or "")
        if text or reasoning or calls:
            self._note_first_token()
        return AgentRequestResult(
            success=True,
            text=text,
            reasoning=reasoning,
            tool_calls=calls,
            usage=usage,
        )

    def _request_openai_stream(
        self,
        client: Any,
        payload: dict[str, Any],
        callback: TextDeltaCallback | None,
        reasoning_callback: TextDeltaCallback | None,
    ) -> AgentRequestResult:
        """使用底层块流；SDK 的便捷管理器不接受 tools/tool_choice 参数。"""
        completions = client.chat.completions
        raw_stream = completions.create(**payload, stream=True)
        self._consume_http_observation()
        self._note_http_from(raw_stream)
        texts: list[str] = []
        reasoning: list[str] = []
        calls: dict[int, dict[str, Any]] = {}
        usage: dict[str, int] = {}
        try:
            for chunk in raw_stream:
                if self._cancelled():
                    return AgentRequestResult.failure(
                        "CANCELLED",
                        Localizer.get().agent_request_cancelled,
                    )
                usage = self._usage(
                    self._value(chunk, "usage", None),
                    ("prompt_tokens", "input_tokens"),
                    ("completion_tokens", "output_tokens"),
                    (
                        "prompt_tokens_details.cached_tokens",
                        "prompt_cache_hit_tokens",
                        "cache_read_input_tokens",
                        "cached_tokens",
                    ),
                ) or usage
                choices = self._value(chunk, "choices", []) or []
                delta = self._value(choices[0], "delta", {}) if choices else {}
                content = self._value(delta, "content", "")
                if isinstance(content, str) and content:
                    texts.append(content)
                    self._emit_text(callback, content)
                thought = self._value(delta, "reasoning_content", "")
                if isinstance(thought, str) and thought:
                    reasoning.append(thought)
                    self._emit_text(reasoning_callback, thought)
                tool_deltas = self._value(delta, "tool_calls", []) or []
                if tool_deltas:
                    self._note_first_token()
                for call_delta in tool_deltas:
                    index = int(self._value(call_delta, "index", len(calls)))
                    item = calls.setdefault(index, {"id": f"call-{index}", "name": "", "arguments": ""})
                    call_id = self._value(call_delta, "id", None)
                    if call_id:
                        item["id"] = str(call_id)
                    function = self._value(call_delta, "function", {})
                    name = self._value(function, "name", None)
                    if name:
                        item["name"] = str(name)
                    arguments = self._value(function, "arguments", "")
                    if isinstance(arguments, str):
                        item["arguments"] += arguments
        finally:
            close = getattr(raw_stream, "close", None)
            if callable(close):
                close()
        parsed_calls = [
            AgentToolCall(
                call_id=str(item["id"]),
                name=str(item["name"]),
                arguments=self._decode_arguments(item["arguments"]),
            )
            for _, item in sorted(calls.items())
        ]
        # 参数被 max_tokens 截断时 JSON 不完整，_decode_arguments 只能退回空对象。
        # 如实告诉模型是「截断」而不是「漏传」，否则它会一次次原样重试。
        if any(
            isinstance(item["arguments"], str)
            and item["arguments"].strip()
            and not self._is_complete_json(item["arguments"])
            for _, item in sorted(calls.items())
        ):
            return AgentRequestResult.failure(
                "TOOL_ARGUMENTS_TRUNCATED",
                Localizer.get().agent_tool_arguments_truncated.format(
                    limit=self._output_token_limit()
                ),
            )
        return AgentRequestResult(
            success=True,
            text="".join(texts),
            reasoning="".join(reasoning),
            tool_calls=parsed_calls,
            usage=usage,
        )

    @staticmethod
    def _anthropic_messages(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
        system = "\n".join(str(item.get("content", "")) for item in messages if item.get("role") == "system")
        converted: list[dict[str, Any]] = []
        for item in messages:
            role = item.get("role")
            if role == "system":
                continue
            if role == "assistant" and item.get("tool_calls"):
                # 开启思考时，带签名的 thinking 块必须排在 tool_use 前面原样带回。
                content: list[dict[str, Any]] = [
                    dict(block) for block in item.get("thinking_blocks") or [] if isinstance(block, dict)
                ]
                raw_content = item.get("content")
                if raw_content:
                    if isinstance(raw_content, list):
                        text, _images = _content_parts(raw_content)
                        if text:
                            content.append({"type": "text", "text": text})
                    else:
                        content.append({"type": "text", "text": str(raw_content)})
                for call in item["tool_calls"]:
                    function = call.get("function", {})
                    content.append({
                        "type": "tool_use",
                        "id": call.get("id", ""),
                        "name": function.get("name", ""),
                        "input": AgentRequester._decode_arguments(function.get("arguments", {})),
                    })
                converted.append({"role": "assistant", "content": content})
                continue
            if role == "tool":
                converted.append({
                    "role": "user",
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": item.get("tool_call_id", ""),
                        "content": str(item.get("content", "")),
                    }],
                })
                continue
            if role == "user" and isinstance(item.get("content"), list):
                text, images = _content_parts(item["content"])
                converted.append({
                    "role": "user",
                    "content": _with_images(text, images, "anthropic"),
                })
                continue
            converted.append({"role": role or "user", "content": item.get("content", "")})
        return system, converted

    def _request_anthropic(
        self,
        messages: list[dict[str, Any]],
        tools: list[ToolDef],
        *,
        on_text_delta: TextDeltaCallback | None = None,
        on_reasoning_delta: TextDeltaCallback | None = None,
    ) -> AgentRequestResult:
        client = self._get_client()
        system, converted = self._anthropic_messages(messages)
        model = str(self.platform.get("model") or "")
        # Anthropic 要求 budget_tokens ≥ 1024 且小于 max_tokens，低于下限会被 400 拒绝。
        thinking_budget = {"LOW": 1024, "MEDIUM": 2048, "HIGH": 4096, "MAX": 8192}.get(
            self.thinking_level,
            0,
        )
        payload: dict[str, Any] = {
            "model": self.platform.get("model"),
            "messages": converted,
            # thinking 预算要额外算进输出上限，否则开启思考后会顶掉工具参数的空间。
            "max_tokens": max(self._output_token_limit(), thinking_budget + 1024),
        }
        # 摘要请求不带工具：空 tools 数组会被部分端点拒绝，直接不传该键。
        if tools:
            payload["tools"] = [tool.anthropic_schema() for tool in tools]
        if system:
            payload["system"] = system
        if any(pattern.search(model) for pattern in self.RE_CLAUDE):
            payload["thinking"] = (
                {"type": "disabled"}
                if self.thinking_level == "OFF"
                else {"type": "enabled", "budget_tokens": thinking_budget}
            )
        if on_text_delta is not None or on_reasoning_delta is not None:
            with client.messages.stream(**payload) as stream:
                self._consume_http_observation()
                self._note_http_from(stream)
                for event in stream:
                    if self._cancelled():
                        return AgentRequestResult.failure(
                            "CANCELLED",
                            Localizer.get().agent_request_cancelled,
                        )
                    if str(self._value(event, "type", "")) != "content_block_delta":
                        continue
                    delta = self._value(event, "delta", {})
                    delta_type = str(self._value(delta, "type", ""))
                    if delta_type == "text_delta":
                        self._emit_text(on_text_delta, self._value(delta, "text", ""))
                    elif delta_type == "thinking_delta":
                        self._emit_text(
                            on_reasoning_delta,
                            self._value(delta, "thinking", ""),
                        )
                response = stream.get_final_message()
        else:
            response = client.messages.create(**payload)
            self._consume_http_observation(note_header_ttft=True)
            self._note_http_from(response)
        return self._parse_anthropic_response(response)

    def _parse_anthropic_response(self, response: Any) -> AgentRequestResult:
        calls: list[AgentToolCall] = []
        texts: list[str] = []
        thinking: list[str] = []
        thinking_blocks: list[dict[str, Any]] = []
        for index, block in enumerate(self._value(response, "content", []) or []):
            block_type = self._value(block, "type", "")
            if block_type == "text":
                texts.append(str(self._value(block, "text", "") or ""))
            elif block_type == "thinking":
                text = str(self._value(block, "thinking", "") or "")
                thinking.append(text)
                signature = str(self._value(block, "signature", "") or "")
                if signature:
                    thinking_blocks.append({"type": "thinking", "thinking": text, "signature": signature})
            elif block_type == "redacted_thinking":
                data = str(self._value(block, "data", "") or "")
                if data:
                    thinking_blocks.append({"type": "redacted_thinking", "data": data})
            elif block_type == "tool_use":
                calls.append(AgentToolCall(
                    call_id=str(self._value(block, "id", f"call-{index}")),
                    name=str(self._value(block, "name", "")),
                    arguments=self._decode_arguments(self._value(block, "input", {})),
                ))
        usage = self._usage(
            self._value(response, "usage", None),
            ("input_tokens", "prompt_tokens"),
            ("output_tokens", "completion_tokens"),
            ("cache_read_input_tokens", "cached_tokens"),
        )
        if self._anthropic_hit_limit(response):
            return self._truncation_failure()
        if texts or thinking or calls:
            self._note_first_token()
        return AgentRequestResult(
            success=True,
            text="".join(texts),
            reasoning="".join(thinking),
            tool_calls=calls,
            usage=usage,
            thinking_blocks=thinking_blocks,
        )

    @staticmethod
    def _google_content(role: str, parts: list[Any]) -> Any:
        try:
            return types.Content(role=role, parts=parts)
        except Exception:
            return {"role": role, "parts": parts}

    @staticmethod
    def _google_text_part(text: str) -> Any:
        try:
            return types.Part.from_text(text=text)
        except Exception:
            return {"text": text}

    @staticmethod
    def _google_function_call_part(name: str, args: dict[str, Any]) -> Any:
        try:
            return types.Part.from_function_call(name=name, args=args)
        except Exception:
            return {"function_call": {"name": name, "args": args}}

    @staticmethod
    def _google_function_response_part(name: str, content: str) -> Any:
        try:
            return types.Part.from_function_response(name=name, response={"content": content})
        except Exception:
            return {"function_response": {"name": name, "response": {"content": content}}}

    def _google_contents(self, messages: list[dict[str, Any]]) -> tuple[str, list[Any]]:
        system = "\n".join(str(item.get("content", "")) for item in messages if item.get("role") == "system")
        contents: list[Any] = []
        for item in messages:
            role = item.get("role")
            if role == "system":
                continue
            if role == "assistant" and item.get("tool_calls"):
                parts: list[Any] = []
                raw_content = item.get("content")
                if raw_content:
                    if isinstance(raw_content, list):
                        text, _images = _content_parts(raw_content)
                        if text:
                            parts.append(self._google_text_part(text))
                    else:
                        parts.append(self._google_text_part(str(raw_content)))
                for call in item["tool_calls"]:
                    function = call.get("function", {})
                    parts.append(self._google_function_call_part(
                        str(function.get("name", "")),
                        self._decode_arguments(function.get("arguments", {})),
                    ))
                contents.append(self._google_content("model", parts))
                continue
            if role == "tool":
                name = str(item.get("name") or item.get("tool_call_id") or "tool")
                contents.append(self._google_content(
                    "user",
                    [self._google_function_response_part(name, str(item.get("content", "")))],
                ))
                continue
            if role == "user" and isinstance(item.get("content"), list):
                text, images = _content_parts(item["content"])
                rendered = _with_images(text, images, "google")
                google_parts = (
                    [self._google_text_part(rendered)]
                    if isinstance(rendered, str)
                    else rendered
                )
                contents.append(self._google_content("user", google_parts))
                continue
            contents.append(self._google_content(
                "user" if role != "assistant" else "model",
                [self._google_text_part(str(item.get("content", "") or ""))],
            ))
        return system, contents

    def _request_google(
        self,
        messages: list[dict[str, Any]],
        tools: list[ToolDef],
        *,
        on_text_delta: TextDeltaCallback | None = None,
        on_reasoning_delta: TextDeltaCallback | None = None,
    ) -> AgentRequestResult:
        client = self._get_client()
        system, contents = self._google_contents(messages)
        declarations: list[Any] = []
        config_kwargs: dict[str, Any] = {
            "max_output_tokens": self._output_token_limit(),
        }
        # 摘要请求不带工具：部分端点对空 function_declarations 会报错。
        if tools:
            for tool in tools:
                try:
                    declarations.append(types.FunctionDeclaration(
                        name=tool.name,
                        description=tool.description,
                        parameters=tool.parameters_schema,
                    ))
                except Exception:
                    declarations.append(tool.google_schema())
            try:
                google_tool = types.Tool(function_declarations=declarations)
            except Exception:
                google_tool = {"function_declarations": declarations}
            config_kwargs["tools"] = [google_tool]
        thinking_config = self._google_thinking_config(
            str(self.platform.get("model") or ""),
            self.thinking_level,
        )
        if thinking_config is not None:
            config_kwargs["thinking_config"] = thinking_config
        if system:
            config_kwargs["system_instruction"] = system
        try:
            request_config = types.GenerateContentConfig(**config_kwargs)
        except Exception:
            request_config = config_kwargs
        if on_text_delta is not None or on_reasoning_delta is not None:
            return self._request_google_stream(
                client,
                contents,
                request_config,
                on_text_delta,
                on_reasoning_delta,
            )
        response = client.models.generate_content(
            model=self.platform.get("model"),
            contents=contents,
            config=request_config,
        )
        self._consume_http_observation(note_header_ttft=True)
        self._note_http_from(response)
        return self._parse_google_response(response)

    def _parse_google_response(self, response: Any) -> AgentRequestResult:
        candidates = self._value(response, "candidates", []) or []
        content = self._value(candidates[0], "content", {}) if candidates else {}
        parts = self._value(content, "parts", []) or []
        texts: list[str] = []
        reasoning: list[str] = []
        calls: list[AgentToolCall] = []
        for index, part in enumerate(parts):
            text = self._value(part, "text", None)
            if isinstance(text, str) and text:
                (reasoning if self._value(part, "thought", False) else texts).append(text)
            function_call = self._value(part, "function_call", None)
            if function_call is not None:
                calls.append(AgentToolCall(
                    call_id=str(self._value(function_call, "id", f"call-{index}")),
                    name=str(self._value(function_call, "name", "")),
                    arguments=self._decode_arguments(self._value(function_call, "args", {})),
                ))
        usage = self._usage(
            self._value(response, "usage_metadata", None),
            ("prompt_token_count", "input_tokens"),
            ("candidates_token_count", "output_token_count", "output_tokens"),
            ("cached_content_token_count", "cached_tokens"),
        )
        if self._google_hit_limit(response):
            return self._truncation_failure()
        if texts or reasoning or calls:
            self._note_first_token()
        return AgentRequestResult(
            success=True,
            text="".join(texts),
            reasoning="".join(reasoning),
            tool_calls=calls,
            usage=usage,
        )

    def _request_google_stream(
        self,
        client: Any,
        contents: list[Any],
        request_config: Any,
        callback: TextDeltaCallback | None,
        reasoning_callback: TextDeltaCallback | None,
    ) -> AgentRequestResult:
        texts: list[str] = []
        rendered_text = ""
        calls: dict[int, dict[str, Any]] = {}
        usage: dict[str, int] = {}
        stream = client.models.generate_content_stream(
            model=self.platform.get("model"),
            contents=contents,
            config=request_config,
        )
        self._consume_http_observation()
        self._note_http_from(stream)
        try:
            for chunk in stream:
                # Google 流在首次迭代前不会真正发请求，状态码要等响应头到达后再取。
                self._consume_http_observation()
                if self._cancelled():
                    return AgentRequestResult.failure(
                        "CANCELLED",
                        Localizer.get().agent_request_cancelled,
                    )
                usage = self._usage(
                    self._value(chunk, "usage_metadata", None),
                    ("prompt_token_count", "input_tokens"),
                    ("candidates_token_count", "output_token_count", "output_tokens"),
                    ("cached_content_token_count", "cached_tokens"),
                ) or usage
                candidates = self._value(chunk, "candidates", []) or []
                content = self._value(candidates[0], "content", {}) if candidates else {}
                for index, part in enumerate(self._value(content, "parts", []) or []):
                    text = self._value(part, "text", None)
                    if isinstance(text, str) and text:
                        if bool(self._value(part, "thought", False)):
                            self._emit_text(reasoning_callback, text)
                            continue
                        # 兼容少数端点返回累计文本，避免每个分片都重新 join 全部历史。
                        delta = (
                            text[len(rendered_text):]
                            if rendered_text and text.startswith(rendered_text)
                            else text
                        )
                        if delta:
                            texts.append(delta)
                            rendered_text += delta
                            self._emit_text(callback, delta)
                    function_call = self._value(part, "function_call", None)
                    if function_call is None:
                        continue
                    self._note_first_token()
                    item = calls.setdefault(index, {
                        "id": f"call-{index}",
                        "name": "",
                        "arguments": {},
                    })
                    name = self._value(function_call, "name", None)
                    if name:
                        item["name"] = str(name)
                    args = self._value(function_call, "args", {})
                    if isinstance(args, dict):
                        item["arguments"].update(args)
        finally:
            self._consume_http_observation()
            close = getattr(stream, "close", None)
            if callable(close):
                close()
        parsed_calls = [
            AgentToolCall(
                call_id=str(item["id"]),
                name=str(item["name"]),
                arguments=item["arguments"],
            )
            for _, item in sorted(calls.items())
        ]
        return AgentRequestResult(
            success=True,
            text="".join(texts),
            tool_calls=parsed_calls,
            usage=usage,
        )
