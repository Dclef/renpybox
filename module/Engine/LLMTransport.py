"""翻译通道（TaskRequester）与 Agent 通道（AgentRequester）共用的 LLM 传输与协议底座。

收口两处重复维护的：
- 供应商 SDK 懒加载包装（``LazyModule``）
- 模型系列正则与思考挡位归一化（``ThinkingLevel`` / Gemini / Claude）
- 统一 ``User-Agent``、带代理与超时设置的 ``httpx`` 客户端创建及 HTTP 观测挂接
- 客户端关闭状态探测与安全释放
"""

from __future__ import annotations

import importlib
import re
from typing import Any, Literal, Mapping

from base.VersionManager import VersionManager
from base.compat import StrEnum
from module.ProxySettings import create_httpx_client, default_http_timeout


class ThinkingLevel(StrEnum):
    """思考挡位枚举。"""

    OFF = "OFF"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    MAX = "MAX"


THINKING_LEVELS: frozenset[str] = frozenset(level.value for level in ThinkingLevel)


class LazyModule:
    """首次访问属性时再导入供应商 SDK，避免应用启动阶段阻塞。"""

    def __init__(self, module_name: str) -> None:
        self._module_name = module_name
        self._module: Any | None = None

    def _load(self) -> Any:
        if self._module is None:
            self._module = importlib.import_module(self._module_name)
        return self._module

    def __getattr__(self, name: str) -> Any:
        return getattr(self._load(), name)


# 共用模型系列识别正则
RE_O_SERIES: re.Pattern = re.compile(r"o\d$|o\d-", flags=re.IGNORECASE)

RE_CLAUDE: tuple[re.Pattern, ...] = (
    re.compile(r"claude-3-7-sonnet", flags=re.IGNORECASE),
    re.compile(r"claude-opus-4-0", flags=re.IGNORECASE),
    re.compile(r"claude-sonnet-4-0", flags=re.IGNORECASE),
)

RE_GEMINI_2_5_PRO: re.Pattern = re.compile(r"gemini-2\.5-pro", flags=re.IGNORECASE)
RE_GEMINI_2_5_FLASH: re.Pattern = re.compile(r"gemini-2\.5-flash", flags=re.IGNORECASE)
RE_GEMINI_3_PRO: re.Pattern = re.compile(r"gemini-3-pro", flags=re.IGNORECASE)
RE_GEMINI_3_FLASH: re.Pattern = re.compile(r"gemini-3-flash", flags=re.IGNORECASE)
RE_GEMINI_3_1_PRO: re.Pattern = re.compile(r"gemini-3\.1-pro", flags=re.IGNORECASE)

GOOGLE_THINKING_BUDGETS: dict[str, int] = {
    "OFF": 0,
    "LOW": 384,
    "MEDIUM": 768,
    "HIGH": 1024,
    "MAX": 1024,
}

ANTHROPIC_AGENT_THINKING_BUDGETS: dict[str, int] = {
    "LOW": 1024,
    "MEDIUM": 2048,
    "HIGH": 4096,
    "MAX": 8192,
}


def normalize_thinking_level(value: Any) -> str:
    """兼容旧布尔值与新档位结构，非法值回退为 ``OFF``。"""
    if isinstance(value, dict):
        value = value.get("level", "OFF")
    elif value is True:
        value = "HIGH"
    level = str(value or "OFF").upper().strip()
    return level if level in THINKING_LEVELS else "OFF"


def build_user_agent(version: str | None = None) -> str:
    """构造格式合法且统一的 RenpyBox User-Agent。"""
    resolved = str(version or "").strip() or VersionManager.get().get_version()
    return f"RenpyBox/{resolved} (https://github.com/dclef/RenpyBox)"


def is_client_closed(client: Any) -> bool:
    """尽量兼容不同供应商 SDK，判断底层连接客户端是否已关闭。"""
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


def close_client_safely(client: Any) -> None:
    """安全关闭 SDK 客户端，吞掉清理阶段的非致命异常。"""
    if client is None:
        return
    try:
        close = getattr(client, "close", None)
        if callable(close):
            close()
    except Exception:
        pass


def attach_http_trace_observer(target: Any) -> None:
    """安全挂载 LLM HTTP 观测钩子，挂接失败不影响主请求。"""
    if target is None:
        return
    try:
        from module.Engine.LlmTrace import attach_sdk_http_observer

        attach_sdk_http_observer(target)
    except Exception:
        pass


def create_observed_httpx_client(
    proxy_url: str | None,
    timeout_seconds: float,
    *,
    verify: Any = True,
) -> Any:
    """创建遵循网络代理设置并已挂接观测钩子的 ``httpx.Client``。"""
    client = create_httpx_client(
        proxy_url,
        default_http_timeout(timeout_seconds),
        verify=verify,
    )
    attach_http_trace_observer(client)
    return client


def is_claude_thinking_model(model: str) -> bool:
    text = str(model or "")
    return any(pattern.search(text) is not None for pattern in RE_CLAUDE)


def build_anthropic_thinking_payload(
    model: str,
    thinking_level: Any,
    *,
    budgets: Mapping[str, int] | None = None,
) -> dict[str, Any] | None:
    """为支持思考模式的 Claude 模型构造 ``thinking`` 参数；不支持的模型返回 ``None``。"""
    if not is_claude_thinking_model(model):
        return None
    level = normalize_thinking_level(thinking_level)
    if level == "OFF":
        return {"type": "disabled"}
    budget_map = budgets or {"LOW": 1024, "MEDIUM": 1024, "HIGH": 1024, "MAX": 1024}
    budget = int(budget_map.get(level, 1024))
    return {"type": "enabled", "budget_tokens": max(1024, budget)}


def build_google_thinking_config(
    types_module: Any,
    model: str,
    thinking_level: Any,
    *,
    mode: Literal["translation", "agent"] = "translation",
) -> Any:
    """统一构造 Gemini 2.5 / 3.x 的 ``ThinkingConfig``，兼容新旧 ``google-genai`` SDK。"""
    model_str = str(model or "")
    level = normalize_thinking_level(thinking_level)
    thinking_config_type = getattr(types_module, "ThinkingConfig", None)
    thinking_level_enum = getattr(types_module, "ThinkingLevel", None)

    if mode == "agent":
        lowered = model_str.casefold()
        if not any(token in lowered for token in ("gemini-2.5", "gemini-3")):
            return None
        budget = GOOGLE_THINKING_BUDGETS.get(level, 0)
        if not callable(thinking_config_type):
            return {"thinking_budget": budget, "include_thoughts": level != "OFF"}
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

    # translation 模式：严格区分 Gemini 3.x（优先 ThinkingLevel）与 2.5（thinking_budget）
    def _by_level(level_name: str, fallback_budget: int, include_thoughts: bool) -> Any:
        if thinking_level_enum is not None and hasattr(thinking_level_enum, level_name):
            return thinking_config_type(
                thinking_level=getattr(thinking_level_enum, level_name),
                include_thoughts=include_thoughts,
            )
        return thinking_config_type(
            thinking_budget=fallback_budget,
            include_thoughts=include_thoughts,
        )

    if RE_GEMINI_3_1_PRO.search(model_str) is not None or RE_GEMINI_3_FLASH.search(model_str) is not None:
        table = {
            "OFF": ("MINIMAL", 0, False),
            "LOW": ("LOW", 384, True),
            "MEDIUM": ("MEDIUM", 768, True),
            "HIGH": ("HIGH", 1024, True),
            "MAX": ("HIGH", 1024, True),
        }
        return _by_level(*table[level])

    if RE_GEMINI_3_PRO.search(model_str) is not None:
        table = {
            "OFF": ("MINIMAL", 0, False),
            "LOW": ("LOW", 384, True),
            "MEDIUM": ("LOW", 384, True),
            "HIGH": ("HIGH", 1024, True),
            "MAX": ("HIGH", 1024, True),
        }
        return _by_level(*table[level])

    if RE_GEMINI_2_5_PRO.search(model_str) is not None or RE_GEMINI_2_5_FLASH.search(model_str) is not None:
        budget = GOOGLE_THINKING_BUDGETS.get(level, 0)
        return thinking_config_type(
            thinking_budget=budget,
            include_thoughts=level != "OFF",
        )

    return None
