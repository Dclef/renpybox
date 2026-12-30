"""OpenAI 兼容接口的思考控制参数与响应思考字段提取。

翻译通道（``TaskRequester``）与 Agent 通道（``AgentRequester``）共用本模块，
确保两处对 Ollama 端点识别、平台级思考参数覆写与思考文本读取保持同一语义。
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit


THINKING_PARAMS: tuple[str, ...] = (
    "auto",
    "reasoning_effort",
    "reasoning",
    "enable_thinking",
    "chat_template_kwargs",
    "thinking",
    "none",
)

_THINKING_PARAM_SET = frozenset(THINKING_PARAMS)

# qwen3_instruct_8b_q6k（本地/Sakura 常见命名）
RE_QWEN3: re.Pattern = re.compile(r"qwen3", flags = re.IGNORECASE)

# qwen3.5（OpenAI 兼容接口常见命名）
RE_QWEN3_5: re.Pattern = re.compile(r"qwen3(?:\.|-)?5", flags = re.IGNORECASE)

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


def normalize_thinking_param(value: Any) -> str:
    """归一化平台思考参数策略，缺失或非法值回退为 ``auto``。"""
    if not isinstance(value, str):
        return "auto"
    normalized = value.strip().lower()
    return normalized if normalized in _THINKING_PARAM_SET else "auto"


def is_ollama_endpoint(api_url: Any) -> bool:
    """判断接口地址是否为 Ollama OpenAI 兼容端点。"""
    raw = str(api_url or "").strip()
    if not raw:
        return False
    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError:
        return False
    if port == 11434:
        return True
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        return False
    return "ollama" in hostname.split(".")


def _append_no_think(messages: list[dict[str, Any]], *, only_user: bool) -> None:
    if not messages:
        return
    last = messages[-1]
    if not isinstance(last, dict):
        return
    if only_user and last.get("role") != "user":
        return
    content = last.get("content")
    if not isinstance(content, str):
        return
    if "/no_think" not in content:
        last["content"] = (content.rstrip() if only_user else content) + "\n/no_think"


def apply_openai_thinking(
    extra_body: dict[str, Any],
    messages: list[dict[str, Any]],
    *,
    model: str,
    api_url: str,
    thinking_level: Any,
    thinking_param: Any = "auto",
    is_index_translate: bool = False,
    only_user_no_think: bool = False,
) -> dict[str, Any]:
    """按平台思考参数策略与模型约定，向 ``extra_body`` 写入思考控制字段。"""
    if is_index_translate:
        extra_body["chat_template_kwargs"] = {"enable_thinking": False}
        return extra_body

    level = str(thinking_level or "OFF").upper().strip()
    is_off = level == "OFF"
    param = normalize_thinking_param(thinking_param)

    if param == "none":
        return extra_body

    if param == "reasoning_effort":
        extra_body["reasoning_effort"] = "none" if is_off else level.lower()
        return extra_body

    if param == "reasoning":
        extra_body["reasoning"] = {"effort": "none" if is_off else level.lower()}
        return extra_body

    if param == "enable_thinking":
        extra_body["enable_thinking"] = not is_off
        return extra_body

    if param == "chat_template_kwargs":
        extra_body["chat_template_kwargs"] = {"enable_thinking": not is_off}
        return extra_body

    if param == "thinking":
        extra_body["thinking"] = {"type": "disabled" if is_off else "enabled"}
        return extra_body

    # auto：先识别 Ollama 端点（其 OpenAI 兼容层只认 reasoning_effort / reasoning.effort，
    # 会忽略 enable_thinking 与 thinking.type）。
    if is_ollama_endpoint(api_url):
        extra_body["reasoning_effort"] = "none" if is_off else level.lower()
        return extra_body

    # GPT-5 系列支持 reasoning_effort 多挡位控制。
    if RE_GPT5.search(model) is not None:
        extra_body["reasoning_effort"] = "none" if is_off else level.lower()
    # Qwen3.5 在 OpenAI 兼容接口上使用 enable_thinking 开关。
    elif RE_QWEN3_5.search(model) is not None:
        extra_body["enable_thinking"] = not is_off
    # 豆包 seed 系列通过 reasoning_effort 控制推理强度。
    elif any(pattern.search(model) is not None for pattern in RE_DOUBAO):
        extra_body["reasoning_effort"] = "minimal" if is_off else level.lower()
    # GLM / Kimi / DeepSeek 等模型通过 thinking.type 切换思考模式。
    elif any(pattern.search(model) is not None for pattern in RE_THINKING):
        if is_off:
            extra_body["thinking"] = {"type": "disabled"}
        else:
            extra_body["thinking"] = {"type": "enabled"}
            # DeepSeek V4 支持 reasoning_effort=low/high/max。
            # 这里仅对 DeepSeek 追加该参数，避免把未验证字段传给 GLM / Kimi。
            if "deepseek" in model.casefold():
                if level == "LOW":
                    extra_body["reasoning_effort"] = "low"
                elif level == "MAX":
                    extra_body["reasoning_effort"] = "max"
                else:
                    extra_body["reasoning_effort"] = "high"
    # 本地 qwen3 / 兼容源沿用 /no_think 兜底语义，避免破坏旧接口行为。
    elif RE_QWEN3.search(model) is not None and is_off:
        _append_no_think(messages, only_user = only_user_no_think)

    return extra_body


def extract_openai_reasoning(obj: Any) -> str:
    """提取 OpenAI 兼容消息或流式 delta 中的思考内容。

    DeepSeek / DashScope / 部分 vLLM 返回 ``reasoning_content``；
    Ollama / OpenRouter / 部分 vLLM 版本返回 ``reasoning``。
    """
    if obj is None:
        return ""
    if isinstance(obj, dict):
        for field in ("reasoning_content", "reasoning"):
            value = obj.get(field)
            if isinstance(value, str) and value:
                return value
        return ""
    for field in ("reasoning_content", "reasoning"):
        value = getattr(obj, field, None)
        if isinstance(value, str) and value:
            return value
    extra = getattr(obj, "model_extra", None)
    if isinstance(extra, dict):
        for field in ("reasoning_content", "reasoning"):
            value = extra.get(field)
            if isinstance(value, str) and value:
                return value
    return ""
