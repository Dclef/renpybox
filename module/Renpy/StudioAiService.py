"""Ren'Py 创作工作台 AI 剧本与 Lint 修复助手服务。

复用 RenpyBox 统一的 ``TaskRequester``（覆盖 OpenAI / Anthropic / Google / SakuraLLM、
网络代理、密钥管理与 LlmTrace 观测），为 Studio 提供：
- ``continue``：结合上下文、角色表与素材库续写 Ren'Py 剧本
- ``branch``：生成合法的 ``menu:`` 多分支选项段落
- ``polish``：润色选中或当前段落对白，保留 Ren'Py 语法与占位符
- ``fix_lint``：根据官方 Lint 报错自动修复脚本
"""

from __future__ import annotations

import re
import time
from typing import Any, Literal, Sequence

from base.Base import Base
from module.Engine.TaskRequester import TaskRequester

AssistMode = Literal["continue", "branch", "polish", "fix_lint"]

LLM_API_FORMATS: frozenset[str] = frozenset({
    str(Base.APIFormat.OPENAI),
    str(Base.APIFormat.GOOGLE),
    str(Base.APIFormat.ANTHROPIC),
    str(Base.APIFormat.SAKURALLM),
})

_RE_CODE_FENCE = re.compile(
    r"```(?:renpy|rpy|python|text)?[ \t]*\r?\n(.*?)```",
    re.DOTALL | re.IGNORECASE,
)

MAX_CONTEXT_CHARS = 16000


class StudioAiError(RuntimeError):
    """Studio AI 辅助调用失败（含建议 HTTP 状态码）。"""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _is_llm_platform(platform: dict[str, Any] | None) -> bool:
    if not isinstance(platform, dict):
        return False
    fmt = str(platform.get("api_format") or "").strip()
    return fmt in LLM_API_FORMATS


def list_llm_platforms(config: Any) -> list[dict[str, Any]]:
    """列出配置中所有支持创作助手的 LLM 平台（排除传统机翻引擎）。"""
    platforms = getattr(config, "platforms", None)
    if not isinstance(platforms, list):
        return []
    preferred_id = int(getattr(config, "agent_platform", 0) or 0) or int(
        getattr(config, "activate_platform", 0) or 0
    )
    items: list[dict[str, Any]] = []
    for raw in platforms:
        if not _is_llm_platform(raw):
            continue
        pid = int(raw.get("id", 0) or 0)
        items.append({
            "id": pid,
            "name": str(raw.get("name") or f"Platform {pid}"),
            "api_format": str(raw.get("api_format") or ""),
            "model": str(raw.get("model") or ""),
            "active": pid == preferred_id,
        })
    return items


def resolve_studio_llm_platform(
    config: Any,
    platform_id: int | None = None,
) -> dict[str, Any]:
    """解析可用于 Studio AI 创作的 LLM 平台配置。"""
    if platform_id is not None and int(platform_id) > 0:
        chosen = config.get_platform(int(platform_id))
        if chosen is None:
            raise StudioAiError(f"未找到指定接口（id={platform_id}）", status_code=404)
        if not _is_llm_platform(chosen):
            raise StudioAiError(
                "当前所选接口为传统机翻格式，不支持剧本创作；请改选 OpenAI / Anthropic / Google / SakuraLLM 接口。",
                status_code=400,
            )
        return dict(chosen)

    for candidate_id in (
        int(getattr(config, "agent_platform", 0) or 0),
        int(getattr(config, "activate_platform", 0) or 0),
    ):
        if candidate_id > 0:
            found = config.get_platform(candidate_id)
            if _is_llm_platform(found):
                return dict(found)

    platforms = getattr(config, "platforms", None)
    if isinstance(platforms, list):
        for raw in platforms:
            if _is_llm_platform(raw) and str(raw.get("model") or "").strip():
                return dict(raw)

    raise StudioAiError(
        "尚未配置可用的大语言模型接口，请先在「接口管理」配置 OpenAI / Anthropic / Google 或本地模型接口。",
        status_code=409,
    )


def extract_renpy_code_block(raw_text: str) -> str:
    """从模型输出提取纯净的 Ren'Py 代码（自动剥离 Markdown 代码围栏）。"""
    text = str(raw_text or "").strip()
    if not text:
        return ""
    match = _RE_CODE_FENCE.search(text)
    if match:
        return match.group(1).strip("\r\n")
    return text


def _slice_script_window(content: str, cursor_line: int, *, radius: int = 80) -> str:
    lines = content.splitlines()
    if len(content) <= MAX_CONTEXT_CHARS and len(lines) <= radius * 2:
        return content
    idx = max(0, min(len(lines) - 1, cursor_line - 1)) if lines else 0
    start = max(0, idx - radius)
    end = min(len(lines), idx + radius)
    numbered = [f"{i + 1}: {lines[i]}" for i in range(start, end)]
    return "\n".join(numbered)[:MAX_CONTEXT_CHARS]


def build_assist_messages(
    *,
    mode: AssistMode,
    script_path: str,
    script_content: str,
    cursor_line: int = 1,
    selection: str = "",
    instruction: str = "",
    characters: Sequence[dict[str, Any]] = (),
    assets: dict[str, list[dict[str, Any]]] | None = None,
    lint_issues: Sequence[dict[str, Any]] = (),
) -> list[dict[str, str]]:
    """构造面向 Ren'Py 8 剧本创作与修复的系统/用户消息。"""
    char_lines = [
        f"- `{c.get('var', '')}` = {c.get('name', '')}"
        + (f" (image={c['image']})" if c.get("image") else "")
        for c in list(characters)[:30]
        if c.get("var")
    ]
    image_tags = [
        str(item.get("tag") or item.get("name") or "")
        for item in ((assets or {}).get("images") or [])[:40]
        if item.get("tag") or item.get("name")
    ]
    audio_paths = [
        str(item.get("path") or "")
        for item in ((assets or {}).get("audio") or [])[:20]
        if item.get("path")
    ]

    context_parts = [f"当前脚本: `game/{script_path}`（光标位于第 {max(1, int(cursor_line))} 行）"]
    if char_lines:
        context_parts.append("已定义角色:\n" + "\n".join(char_lines))
    if image_tags:
        context_parts.append("可用图片 tag: " + ", ".join(image_tags))
    if audio_paths:
        context_parts.append("可用音频路径: " + ", ".join(audio_paths))
    context_summary = "\n\n".join(context_parts)

    system_prompt = (
        "你是一位精通 Ren'Py 8 视觉小说脚本语法与叙事演出的专业编剧助手。\n"
        "硬性要求：\n"
        "1. 只输出合法、可直接运行的 Ren'Py 8 代码，不要附带寒暄或长篇解释；如需说明请用极简 `#` 注释。\n"
        "2. 严格遵守 4 空格缩进、双引号转义以及角色变量/图片 tag 的真实名称（优先复用上下文里已定义的角色和素材）。\n"
        "3. 严禁破坏已有的 `[变量]` 插值、Ren'Py 文本标签（如 `{b}`、`{i}`、`{w}`）和 label 跳转目标。"
    )

    clean_instruction = str(instruction or "").strip()
    clean_selection = str(selection or "").strip()

    if mode == "continue":
        window = _slice_script_window(script_content, cursor_line)
        user_prompt = (
            f"{context_summary}\n\n"
            f"请紧接光标所在位置续写 6~12 行 Ren'Py 剧情（含对白与适量 scene/show/with 演出指令），"
            f"只输出新增的片段，不要重复已有上下文。\n"
            + (f"创作要求：{clean_instruction}\n" if clean_instruction else "")
            + f"\n当前脚本片段：\n```renpy\n{window}\n```"
        )
    elif mode == "branch":
        window = _slice_script_window(script_content, cursor_line)
        user_prompt = (
            f"{context_summary}\n\n"
            f"请在光标位置设计一个高质量的 Ren'Py `menu:` 分支选择块（2~3 个有差异化的选项，每个分支包含简短角色反应与后续推进）。"
            f"只输出 `menu:` 及其分支代码，保持合法缩进。\n"
            + (f"分支方向要求：{clean_instruction}\n" if clean_instruction else "")
            + f"\n当前脚本片段：\n```renpy\n{window}\n```"
        )
    elif mode == "polish":
        target_block = clean_selection or _slice_script_window(script_content, cursor_line, radius=25)
        user_prompt = (
            f"{context_summary}\n\n"
            f"请润色以下 Ren'Py 剧本片段的对白表现力与角色语气，严格保持原有 Ren'Py 结构、缩进、说话人变量名及所有控制流语句不变。"
            f"只输出润色后的代码片段。\n"
            + (f"润色风格要求：{clean_instruction}\n" if clean_instruction else "")
            + f"\n待润色片段：\n```renpy\n{target_block}\n```"
        )
    else:  # fix_lint
        issue_lines = [
            f"- {item.get('file', script_path)}:{item.get('line', '')} {item.get('message') or item.get('raw') or ''}".strip()
            for item in list(lint_issues)[:30]
        ]
        issues_text = "\n".join(issue_lines) if issue_lines else "- 请检查并修复脚本中的 Ren'Py 语法或缩进错误。"
        clipped_script = script_content[:MAX_CONTEXT_CHARS]
        user_prompt = (
            f"{context_summary}\n\n"
            f"Ren'Py Lint 报告了以下问题：\n{issues_text}\n\n"
            + (f"补充要求：{clean_instruction}\n\n" if clean_instruction else "")
            + f"请修复上述错误并输出修复后的**完整** `game/{script_path}` 脚本内容，保留原有剧情与结构。\n"
            f"```renpy\n{clipped_script}\n```"
        )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


class StudioAiService:
    """Studio AI 剧本与 Lint 修复服务。"""

    @classmethod
    def run_assist(
        cls,
        config: Any,
        *,
        mode: AssistMode,
        script_path: str,
        script_content: str,
        cursor_line: int = 1,
        selection: str = "",
        instruction: str = "",
        characters: Sequence[dict[str, Any]] = (),
        assets: dict[str, list[dict[str, Any]]] | None = None,
        lint_issues: Sequence[dict[str, Any]] = (),
        platform_id: int | None = None,
    ) -> dict[str, Any]:
        platform = resolve_studio_llm_platform(config, platform_id=platform_id)
        messages = build_assist_messages(
            mode=mode,
            script_path=script_path,
            script_content=script_content,
            cursor_line=cursor_line,
            selection=selection,
            instruction=instruction,
            characters=characters,
            assets=assets,
            lint_issues=lint_issues,
        )

        started = time.perf_counter()
        requester = TaskRequester(config, platform, 0)
        skip, thinking, raw_result, input_tokens, output_tokens = requester.request(
            messages,
            response_shape="none",
        )
        elapsed_s = round(time.perf_counter() - started, 2)

        if skip or not str(raw_result or "").strip():
            detail = str(getattr(requester, "last_error_message", "") or "").strip()
            raise StudioAiError(
                detail or "AI 助手请求失败或返回空内容，请检查接口配置与网络连接。",
                status_code=502,
            )

        code = extract_renpy_code_block(raw_result)
        return {
            "ok": True,
            "mode": mode,
            "code": code,
            "raw": raw_result,
            "thinking": thinking or "",
            "model": str(platform.get("model") or ""),
            "platform_id": int(platform.get("id", 0) or 0),
            "platform_name": str(platform.get("name") or ""),
            "elapsed_s": elapsed_s,
            "input_tokens": int(input_tokens or 0),
            "output_tokens": int(output_tokens or 0),
        }
