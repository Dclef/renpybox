"""内置 Agent 完整 Harness 工具集：源码探索、受快照保护的 tl 编辑、词库读写、日志/LLM Trace 观测与计划管理。"""

from __future__ import annotations

import contextvars
import fnmatch
import os
import threading
import time
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import regex as regex_lib

from base.LogManager import LogManager
from module.Agent.tools.project_tools import ConfigLoader, _config, _not_set, _resolve_paths
from module.Agent.types import ToolResult
from module.Cache.CacheManager import CacheManager
from module.Config import Config
from module.Engine.Engine import Engine
from module.Engine.LlmTrace import get_llm_trace_store
from module.Engine.Translator.ProjectAssetsRepository import ProjectAssetsRepository
from module.Localizer.Localizer import Localizer
from module.Tool import LexiconOps
from module.Tool.TlBackupService import (
    TlBackupError,
    create_snapshot,
    list_snapshots,
    restore_snapshot,
)
from module.Workbench.WorkbenchData import normalize_character_cards, normalize_text, normalize_worldbook

MAX_READ_LINES = 300
MAX_READ_BYTES = 5 * 1024 * 1024
MAX_LIST_FILES = 200
MAX_GREP_MATCHES = 100
MAX_GREP_PATTERN_CHARS = 256
MAX_GREP_LINE_CHARS = 4096
MAX_LOG_LINES = 500
# 单行与整次 grep 的正则匹配时限，防止组合爆炸把工具卡死。
GREP_LINE_TIMEOUT_SECONDS = 0.5
GREP_CALL_TIMEOUT_SECONDS = 1.0
# Agent 每次改 tl 都会打快照，单独计数保留，不挤占抽取/合并/回档前的快照名额。
AGENT_EDIT_SNAPSHOT_KEEP = 5
_EXCLUDED_DIRS = frozenset({".git", "__pycache__", "node_modules", ".venv", "cache", "saves"})
_BINARY_SUFFIXES = frozenset({
    ".rpa", ".rpyc", ".rpymc", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".ico",
    ".ogg", ".mp3", ".wav", ".flac", ".opus", ".mp4", ".webm", ".mkv", ".avi",
    ".ttf", ".otf", ".woff", ".woff2", ".zip", ".7z", ".rar", ".exe", ".dll", ".so", ".pyd", ".sqlite", ".db",
})

_PLAN_LOCK = threading.Lock()
_PLANS: dict[str, list[dict[str, str]]] = {}
# 会话级计划：api 层在新建/切换/删除会话时显式 bind 或 apply，
# 计划随会话 JSON 落盘；load() 只读文件，不再改这里的全局状态。
# 工具执行时优先读 ContextVar，避免多个 AgentSession 共用进程内“当前会话”。
_CURRENT_AGENT_SESSION: contextvars.ContextVar[str] = contextvars.ContextVar(
    "renpybox_agent_session_id",
    default="",
)
_CURRENT_SESSION_ID = ""
_LATEST_PLAN: list[dict[str, str]] = []
_LATEST_PLAN_KEY = ""
_SESSION_PLANS: dict[str, tuple[str, list[dict[str, str]]]] = {}


def set_current_agent_session(session_id: str) -> contextvars.Token[str]:
    """把当前工具调用所属会话写入 ContextVar，返回可用于恢复的 token。"""
    return _CURRENT_AGENT_SESSION.set(str(session_id or ""))


def get_current_agent_session() -> str:
    """读取当前上下文中的会话 id；未设置时返回空串。"""
    return str(_CURRENT_AGENT_SESSION.get() or "")


@contextmanager
def agent_session_context(session_id: str) -> Iterator[str]:
    """在 with 块内把计划读写绑定到指定会话，退出后恢复原上下文。"""
    sid = str(session_id or "")
    token = set_current_agent_session(sid)
    try:
        yield sid
    finally:
        _CURRENT_AGENT_SESSION.reset(token)


def _active_session_id_unlocked() -> str:
    """有会话上下文时用 ContextVar；否则回退到 bind/apply 留下的进程绑定。"""
    return get_current_agent_session() or _CURRENT_SESSION_ID


def _is_within(target: Path, root: Path) -> bool:
    try:
        root_norm = os.path.normcase(os.path.realpath(root))
        target_norm = os.path.normcase(os.path.realpath(target))
        return os.path.commonpath([root_norm, target_norm]) == root_norm
    except (OSError, ValueError):
        return False


def _has_unc_or_device_prefix(raw: str) -> bool:
    return raw.startswith(("\\\\", "//"))


def _resolve_project_subpath(project_root: Path, rel_path: str) -> Path | None:
    """将相对路径安全解析到 project_root 内部；词法预检在前、realpath 校验在后，拦截 UNC、越界与软链/junction 逃逸。"""
    try:
        root_resolved = Path(os.path.realpath(project_root))
    except OSError:
        return None
    raw = str(rel_path or "").strip()
    if "\x00" in raw or _has_unc_or_device_prefix(raw):
        return None
    if not raw or raw in (".", "./"):
        return root_resolved
    candidate = Path(raw)
    if candidate.drive and not candidate.is_absolute():
        return None
    # 先做纯词法归一化检查，确认落在项目根内后再触碰磁盘 realpath，避免触发 UNC/外部路径访问。
    lexical = Path(os.path.abspath(candidate if candidate.is_absolute() else (root_resolved / candidate)))
    try:
        root_lex = os.path.normcase(os.path.abspath(root_resolved))
        target_lex = os.path.normcase(str(lexical))
        if os.path.commonpath([root_lex, target_lex]) != root_lex:
            return None
    except ValueError:
        return None
    try:
        resolved = Path(os.path.realpath(lexical))
    except OSError:
        return None
    if not _is_within(resolved, root_resolved):
        return None
    return resolved


def _compile_grep_regex(query: str, flags: int) -> tuple[Any, bool]:
    """编译 grep 正则；过长或语法非法时回退为字面匹配。灾难性回溯交给 regex timeout。"""
    if len(query) > MAX_GREP_PATTERN_CHARS:
        return regex_lib.compile(regex_lib.escape(query), flags), True
    try:
        return regex_lib.compile(query, flags), False
    except regex_lib.error:
        return regex_lib.compile(regex_lib.escape(query), flags), True


def _copy_plan(steps: list[dict[str, str]] | None) -> list[dict[str, str]]:
    copied: list[dict[str, str]] = []
    for item in steps or ():
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "") or "").strip()
        if not title:
            continue
        copied.append({
            "id": str(item.get("id", "") or ""),
            "title": title,
            "status": str(item.get("status", "pending") or "pending"),
            "note": str(item.get("note", "") or ""),
        })
    return copied


def _remember_plan_unlocked(plan_key: str, steps: list[dict[str, str]]) -> None:
    global _LATEST_PLAN, _LATEST_PLAN_KEY
    stored = _copy_plan(steps)
    _PLANS[plan_key] = stored
    _LATEST_PLAN = stored
    _LATEST_PLAN_KEY = plan_key
    session_id = _active_session_id_unlocked()
    if session_id:
        _SESSION_PLANS[session_id] = (plan_key, stored)


def _stash_current_session_unlocked() -> None:
    sid = _CURRENT_SESSION_ID
    # 会话计划已按 id 落在 _SESSION_PLANS 时不要用 _LATEST_PLAN 覆盖，
    # 否则另一会话在 ContextVar 里刚写下的清单会串进来。
    if sid and sid not in _SESSION_PLANS:
        _SESSION_PLANS[sid] = (_LATEST_PLAN_KEY, _copy_plan(_LATEST_PLAN))


def export_plan_for_session_save(session_id: str) -> dict[str, Any]:
    """供会话落盘读取当前应写入该 session 的计划；打开其它会话后仍保存被切走的那份。"""
    sid = str(session_id or "")
    with _PLAN_LOCK:
        global _CURRENT_SESSION_ID
        if sid and sid in _SESSION_PLANS:
            plan_key, steps = _SESSION_PLANS[sid]
            return {"plan": _copy_plan(steps), "plan_project": plan_key}
        active = _active_session_id_unlocked()
        if sid and active and active != sid:
            return {"plan": [], "plan_project": ""}
        if not _CURRENT_SESSION_ID and sid:
            _CURRENT_SESSION_ID = sid
        plan_key = _LATEST_PLAN_KEY
        steps = _copy_plan(_LATEST_PLAN)
        if sid:
            _SESSION_PLANS[sid] = (plan_key, steps)
        return {"plan": steps, "plan_project": plan_key}


def bind_agent_session(session_id: str) -> None:
    """切换到新会话：当前会话默认没有计划，避免读到上一会话的清单。"""
    sid = str(session_id or "")
    with _PLAN_LOCK:
        global _CURRENT_SESSION_ID, _LATEST_PLAN, _LATEST_PLAN_KEY
        if _CURRENT_SESSION_ID and _CURRENT_SESSION_ID != sid:
            _stash_current_session_unlocked()
        _CURRENT_SESSION_ID = sid
        _LATEST_PLAN = []
        _LATEST_PLAN_KEY = ""
        if sid:
            _SESSION_PLANS[sid] = ("", [])
    set_current_agent_session(sid)


def apply_plan_from_session_load(session_id: str, payload: dict[str, Any] | None) -> None:
    """打开历史会话时恢复该会话保存的计划；旧文件没有 plan 字段时视为空计划。"""
    sid = str(session_id or "")
    data = payload if isinstance(payload, dict) else {}
    plan_key = str(data.get("plan_project") or "")
    steps = _copy_plan(data.get("plan") if isinstance(data.get("plan"), list) else [])
    with _PLAN_LOCK:
        global _CURRENT_SESSION_ID, _LATEST_PLAN, _LATEST_PLAN_KEY
        if _CURRENT_SESSION_ID and _CURRENT_SESSION_ID != sid:
            _stash_current_session_unlocked()
        _CURRENT_SESSION_ID = sid
        _SESSION_PLANS[sid] = (plan_key, steps)
        _LATEST_PLAN = steps
        _LATEST_PLAN_KEY = plan_key
        if plan_key:
            _PLANS[plan_key] = steps
        elif not steps:
            # 旧会话没有计划时不要误清其它项目仍在内存里的清单。
            pass
    set_current_agent_session(sid)


def import_plan_from_session_load(session_id: str, payload: dict[str, Any] | None) -> None:
    """兼容旧名：显式恢复历史会话计划。"""
    apply_plan_from_session_load(session_id, payload)


def reset_agent_plan_state_for_tests() -> None:
    """测试隔离：清空内存中的计划与会话绑定。"""
    with _PLAN_LOCK:
        global _CURRENT_SESSION_ID, _LATEST_PLAN, _LATEST_PLAN_KEY
        _PLANS.clear()
        _SESSION_PLANS.clear()
        _CURRENT_SESSION_ID = ""
        _LATEST_PLAN = []
        _LATEST_PLAN_KEY = ""
    set_current_agent_session("")


def _tl_write_language(target: Path, tl_root: Path) -> str | None:
    """目标在 tl/<语言>/ 里时返回语言目录名，否则 None。

    快照只覆盖 tl/<语言>，写权限也只开到这一层；RenpyBox_Translation 下是缓存和输出，
    改它绕过缓存且无快照，译文应走 write_translation_batch。
    """
    try:
        rel = target.resolve().relative_to(tl_root.resolve())
    except ValueError:
        return None
    if len(rel.parts) < 2 or rel.parts[0].startswith("."):
        return None
    return rel.parts[0]


# ------------------------------------------------------------------ 1. 项目源码只读探索


def list_project_files(
    *,
    subdir: str = "",
    pattern: str = "*",
    limit: int = 100,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """列出当前项目目录（或指定子目录）内匹配 glob 的文件，严格限制在项目根内。"""
    current = _config(config, config_loader)
    paths = _resolve_paths(current)
    if paths is None:
        return _not_set()

    base = _resolve_project_subpath(paths.project_root, subdir)
    if base is None:
        return ToolResult(False, Localizer.get().agent_tool_path_outside_project, code="PATH_OUTSIDE_PROJECT")
    if not base.exists() or not base.is_dir():
        return ToolResult(False, Localizer.get().agent_tool_dir_not_found.format(path=subdir or "."), code="DIR_NOT_FOUND")

    cap = max(1, min(int(limit or 100), MAX_LIST_FILES))
    pat = str(pattern or "*").strip() or "*"
    root_resolved = Path(os.path.realpath(paths.project_root))

    matched: list[dict[str, Any]] = []
    truncated = False
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in _EXCLUDED_DIRS and not d.startswith(".") and _is_within(Path(dirpath) / d, root_resolved)
        )
        for fname in sorted(filenames):
            full = Path(dirpath) / fname
            if not _is_within(full, root_resolved):
                continue
            rel = full.relative_to(root_resolved).as_posix()
            if fnmatch.fnmatch(fname, pat) or fnmatch.fnmatch(rel, pat):
                if len(matched) >= cap:
                    truncated = True
                    break
                try:
                    size = full.stat().st_size
                except OSError:
                    size = 0
                matched.append({"path": rel, "bytes": size})
        if truncated:
            break

    localizer = Localizer.get()
    truncated_note = localizer.agent_tool_list_truncated_suffix if truncated else ""
    return ToolResult(
        True,
        localizer.agent_tool_list_project_files_done.format(
            subdir=subdir or ".",
            count=len(matched),
            truncated=truncated_note,
        ),
        data={
            "subdir": subdir or ".",
            "pattern": pat,
            "count": len(matched),
            "truncated": truncated,
            "files": matched,
        },
    )


def read_project_file(
    path: str,
    *,
    start_line: int = 1,
    line_count: int = 120,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """只读读取项目内文本文件的指定行区间（单次最多 300 行），严格拦截路径穿越。"""
    current = _config(config, config_loader)
    paths = _resolve_paths(current)
    if paths is None:
        return _not_set()
    if not str(path or "").strip():
        return ToolResult(False, Localizer.get().agent_tool_read_path_required, code="INVALID_ARGUMENT")

    target = _resolve_project_subpath(paths.project_root, path)
    if target is None:
        return ToolResult(False, Localizer.get().agent_tool_read_outside_project, code="PATH_OUTSIDE_PROJECT")
    if not target.exists() or not target.is_file():
        return ToolResult(False, Localizer.get().agent_tool_file_not_found.format(path=path), code="FILE_NOT_FOUND")
    if target.suffix.lower() in _BINARY_SUFFIXES:
        return ToolResult(False, Localizer.get().agent_tool_binary_file_read.format(path=path), code="BINARY_FILE")
    try:
        file_size = target.stat().st_size
    except OSError as exc:
        return ToolResult(False, Localizer.get().agent_tool_file_read_failed.format(error=exc), code="READ_FAILED")
    if file_size > MAX_READ_BYTES:
        return ToolResult(
            False,
            Localizer.get().agent_tool_file_too_large.format(
                size=file_size,
                limit_mb=MAX_READ_BYTES // (1024 * 1024),
            ),
            code="FILE_TOO_LARGE",
        )

    start = max(1, int(start_line or 1))
    count = max(1, min(int(line_count or 120), MAX_READ_LINES))
    try:
        raw_lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return ToolResult(False, Localizer.get().agent_tool_file_read_failed.format(error=exc), code="READ_FAILED")

    total_lines = len(raw_lines)
    slice_lines = raw_lines[start - 1: start - 1 + count]
    numbered = "\n".join(f"{idx}: {line}" for idx, line in enumerate(slice_lines, start=start))
    end_line = start + len(slice_lines) - 1 if slice_lines else start - 1
    rel = target.relative_to(paths.project_root.resolve()).as_posix()
    return ToolResult(
        True,
        Localizer.get().agent_tool_file_read_done.format(
            path=rel,
            start=start,
            end=end_line,
            total=total_lines,
        ),
        data={
            "path": rel,
            "start_line": start,
            "end_line": end_line,
            "total_lines": total_lines,
            "has_more": end_line < total_lines,
            "content": numbered,
        },
    )


def grep_project_files(
    pattern: str,
    *,
    subdir: str = "",
    max_matches: int = 50,
    case_sensitive: bool = False,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """在项目文本文件中正则搜索（严格限制在项目根内）。"""
    current = _config(config, config_loader)
    paths = _resolve_paths(current)
    if paths is None:
        return _not_set()
    query = str(pattern or "")
    if not query.strip():
        return ToolResult(False, Localizer.get().agent_tool_grep_query_required, code="INVALID_ARGUMENT")

    base = _resolve_project_subpath(paths.project_root, subdir)
    if base is None:
        return ToolResult(False, Localizer.get().agent_tool_grep_outside_project, code="PATH_OUTSIDE_PROJECT")
    if not base.exists():
        return ToolResult(False, Localizer.get().agent_tool_dir_not_found.format(path=subdir or "."), code="DIR_NOT_FOUND")

    flags = 0 if case_sensitive else regex_lib.IGNORECASE
    compiled, literal_fallback = _compile_grep_regex(query, flags)

    cap = max(1, min(int(max_matches or 50), MAX_GREP_MATCHES))
    root_resolved = Path(os.path.realpath(paths.project_root))
    matches: list[dict[str, Any]] = []
    truncated = False
    deadline = time.monotonic() + GREP_CALL_TIMEOUT_SECONDS

    iter_files: list[Path] = []
    if base.is_file():
        iter_files.append(base)
    else:
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(
                d for d in dirnames
                if d not in _EXCLUDED_DIRS and not d.startswith(".") and _is_within(Path(dirpath) / d, root_resolved)
            )
            for fname in sorted(filenames):
                full = Path(dirpath) / fname
                if full.suffix.lower() in _BINARY_SUFFIXES:
                    continue
                if not _is_within(full, root_resolved):
                    continue
                iter_files.append(full)

    for full in iter_files:
        try:
            if full.stat().st_size > 2 * 1024 * 1024:
                continue
            text = full.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        rel = full.relative_to(root_resolved).as_posix()
        for lineno, line in enumerate(text.splitlines(), start=1):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return ToolResult(
                    False,
                    Localizer.get().agent_tool_grep_timeout,
                    code="GREP_TIMEOUT",
                    data={
                        "pattern": query,
                        "subdir": subdir or ".",
                        "count": len(matches),
                        "truncated": True,
                        "literal_fallback": literal_fallback,
                        "matches": matches,
                    },
                )
            try:
                matched = compiled.search(
                    line[:MAX_GREP_LINE_CHARS],
                    timeout=min(GREP_LINE_TIMEOUT_SECONDS, remaining),
                )
            except TimeoutError:
                return ToolResult(
                    False,
                    Localizer.get().agent_tool_grep_timeout,
                    code="GREP_TIMEOUT",
                    data={
                        "pattern": query,
                        "subdir": subdir or ".",
                        "count": len(matches),
                        "truncated": True,
                        "literal_fallback": literal_fallback,
                        "matches": matches,
                    },
                )
            except regex_lib.error as exc:
                return ToolResult(
                    False,
                    Localizer.get().agent_tool_grep_regex_error.format(error=exc),
                    code="GREP_REGEX_ERROR",
                    data={
                        "pattern": query,
                        "subdir": subdir or ".",
                        "count": len(matches),
                        "truncated": truncated,
                        "literal_fallback": literal_fallback,
                        "matches": matches,
                    },
                )
            if matched:
                matches.append({"path": rel, "line": lineno, "text": line[:240]})
                if len(matches) >= cap:
                    truncated = True
                    break
        if truncated:
            break

    localizer = Localizer.get()
    truncated_note = localizer.agent_tool_grep_truncated_suffix if truncated else ""
    return ToolResult(
        True,
        localizer.agent_tool_grep_done.format(count=len(matches), truncated=truncated_note),
        data={
            "pattern": query,
            "subdir": subdir or ".",
            "count": len(matches),
            "truncated": truncated,
            "literal_fallback": literal_fallback,
            "matches": matches,
        },
    )


# ------------------------------------------------------------------ 2. 受自动快照保护的 tl 编辑与回档


def edit_tl_file(
    path: str,
    old_text: str,
    new_text: str,
    *,
    replace_all: bool = False,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """修改 game/tl/<语言>/ 下的译文文件；写入前给该语言目录打快照，打不成就不写。"""
    current = _config(config, config_loader)
    paths = _resolve_paths(current)
    if paths is None:
        return _not_set()
    if not str(path or "").strip() or not old_text:
        return ToolResult(False, Localizer.get().agent_tool_edit_tl_args_required, code="INVALID_ARGUMENT")

    target = _resolve_project_subpath(paths.project_root, path)
    if target is None:
        return ToolResult(False, Localizer.get().agent_tool_path_outside_project, code="PATH_OUTSIDE_PROJECT")
    language = _tl_write_language(target, paths.tl_root)
    if language is None:
        return ToolResult(
            False,
            Localizer.get().agent_tool_edit_tl_forbidden,
            code="WRITE_OUTSIDE_TL_FORBIDDEN",
        )
    if not target.exists() or not target.is_file():
        return ToolResult(False, Localizer.get().agent_tool_edit_tl_not_found.format(path=path), code="FILE_NOT_FOUND")
    if target.suffix.lower() in _BINARY_SUFFIXES:
        return ToolResult(False, Localizer.get().agent_tool_edit_tl_binary, code="BINARY_FILE")

    try:
        original = target.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return ToolResult(False, Localizer.get().agent_tool_file_read_failed.format(error=exc), code="READ_FAILED")

    # read_project_file 返回的行不带 \r：统一按 \n 匹配，写回时还原文件原有换行。
    newline = "\r\n" if "\r\n" in original else "\n"
    text = original.replace("\r\n", "\n")
    old = old_text.replace("\r\n", "\n")
    new = new_text.replace("\r\n", "\n")
    occurrences = text.count(old)
    if occurrences == 0:
        return ToolResult(False, Localizer.get().agent_tool_edit_tl_old_missing, code="OLD_TEXT_NOT_FOUND")
    if occurrences > 1 and not replace_all:
        return ToolResult(
            False,
            Localizer.get().agent_tool_edit_tl_old_not_unique.format(count=occurrences),
            code="OLD_TEXT_NOT_UNIQUE",
        )

    try:
        snapshot = create_snapshot(paths.project_root, language, "agent_edit", keep=AGENT_EDIT_SNAPSHOT_KEEP)
    except (TlBackupError, OSError) as exc:
        return ToolResult(False, Localizer.get().agent_tool_edit_tl_snapshot_failed.format(error=exc), code="SNAPSHOT_FAILED")
    if snapshot is None:
        return ToolResult(
            False,
            Localizer.get().agent_tool_edit_tl_snapshot_missing.format(language=language),
            code="SNAPSHOT_FAILED",
        )

    updated = text.replace(old, new) if replace_all else text.replace(old, new, 1)
    try:
        target.write_bytes(updated.replace("\n", newline).encode("utf-8"))
    except OSError as exc:
        return ToolResult(
            False,
            Localizer.get().agent_tool_edit_tl_write_failed.format(
                snapshot_id=snapshot["snapshot_id"],
                error=exc,
            ),
            code="WRITE_FAILED",
        )

    rel = target.relative_to(paths.project_root.resolve()).as_posix()
    replaced_count = occurrences if replace_all else 1
    return ToolResult(
        True,
        Localizer.get().agent_tool_edit_tl_done.format(
            path=rel,
            count=replaced_count,
            snapshot_id=snapshot["snapshot_id"],
        ),
        data={
            "path": rel,
            "replaced": replaced_count,
            "language": language,
            "snapshot_id": snapshot["snapshot_id"],
        },
    )


def list_tl_snapshots(
    *,
    language: str = "",
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """列出当前项目 RenpyBox_Translation/.backups/ 下的 tl 快照列表。"""
    current = _config(config, config_loader)
    paths = _resolve_paths(current)
    if paths is None:
        return _not_set()
    lang = str(language or "").strip() or None
    snaps = list_snapshots(paths.project_root, lang)
    return ToolResult(
        True,
        Localizer.get().agent_tool_tl_snapshots_listed.format(count=len(snaps)),
        data={"language": lang or "", "count": len(snaps), "snapshots": snaps},
    )


def restore_tl_snapshot(
    snapshot_id: str,
    *,
    language: str = "",
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """从指定快照恢复 tl/<lang>（恢复前自动为当前状态再打一份 pre_restore 快照）。"""
    current = _config(config, config_loader)
    paths = _resolve_paths(current)
    if paths is None:
        return _not_set()
    lang = str(language or "").strip() or str(getattr(current, "renpy_tl_name", "") or "chinese")
    try:
        res = restore_snapshot(paths.project_root, lang, snapshot_id)
    except (TlBackupError, OSError) as exc:
        return ToolResult(False, Localizer.get().agent_tool_restore_snapshot_failed.format(error=exc), code="SNAPSHOT_RESTORE_FAILED")
    pre_id = str((res.get("pre_restore_snapshot") or {}).get("snapshot_id") or "")
    localizer = Localizer.get()
    backup_note = (
        localizer.agent_tool_restore_backup_note.format(snapshot_id=pre_id)
        if pre_id
        else localizer.agent_tool_restore_empty_note
    )
    return ToolResult(
        True,
        localizer.agent_tool_restore_snapshot_done.format(snapshot_id=snapshot_id, note=backup_note),
        data=res,
    )


# ------------------------------------------------------------------ 3. 词库（术语表 / 禁翻表）直接读写


def _glossary_rows(repository: ProjectAssetsRepository, config: Config) -> tuple[list[dict[str, Any]], bool]:
    state = repository.load_into_config(config)
    metadata = state.analysis_candidates.get("glossary_metadata", {})
    rows: list[dict[str, Any]] = []
    for candidate, items in ((False, state.assets.glossary), (True, state.analysis_candidates.get("items", []))):
        for item in items:
            data = item.to_dict() if hasattr(item, "to_dict") else dict(item)
            meta = metadata.get(data.get("record_id", ""), {})
            rows.append({
                "record_id": data.get("record_id", ""),
                "src": data.get("source", ""),
                "dst": data.get("target", ""),
                "info": data.get("note", ""),
                "type": str(meta.get("type", "")),
                "regex": bool(data.get("regex", False)),
                "enabled": bool(data.get("enabled", True)),
                "case_sensitive": bool(meta.get("case_sensitive", False)),
                "candidate": candidate,
                "candidate_confirmed": False if candidate else bool(meta.get("candidate_confirmed", False)),
            })
    return rows, bool(state.assets.glossary_enabled)


def list_glossary(
    *,
    query: str = "",
    limit: int = 100,
    offset: int = 0,
    include_candidates: bool = True,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """列出当前项目术语表（支持关键字过滤与分页）。"""
    current = _config(config, config_loader)
    if _resolve_paths(current) is None:
        return _not_set()
    with CacheManager.LOCK:
        repo = ProjectAssetsRepository.from_config(current)
        rows, enabled = _glossary_rows(repo, current)
    if not include_candidates:
        rows = [r for r in rows if not r["candidate"]]
    q = normalize_text(query).casefold()
    if q:
        rows = [
            r for r in rows
            if q in r["src"].casefold() or q in r["dst"].casefold() or q in r["info"].casefold() or q in r["type"].casefold()
        ]
    total = len(rows)
    start = max(0, int(offset or 0))
    cap = max(1, min(int(limit or 100), 200))
    page = rows[start: start + cap]
    return ToolResult(
        True,
        Localizer.get().agent_tool_glossary_listed.format(
            total=total,
            start=start + 1,
            end=start + len(page),
        ),
        data={"enabled": enabled, "total": total, "offset": start, "entries": page},
    )


def upsert_glossary_entries(
    entries: list[dict[str, Any]],
    *,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """新增或更新术语表条目并写入 ProjectAssetsRepository。"""
    current = _config(config, config_loader)
    if _resolve_paths(current) is None:
        return _not_set()
    if not isinstance(entries, list) or not entries:
        return ToolResult(False, Localizer.get().agent_tool_entries_required, code="INVALID_ARGUMENT")

    with CacheManager.LOCK:
        repo = ProjectAssetsRepository.from_config(current)
        rows, enabled = _glossary_rows(repo, current)
        by_key = {(r["src"].casefold(), bool(r["regex"])): idx for idx, r in enumerate(rows)}
        added = 0
        updated = 0
        consumed: list[str] = []

        for raw in entries:
            if not isinstance(raw, dict):
                continue
            src = normalize_text(raw.get("src", raw.get("source", "")))
            if not src:
                continue
            dst = normalize_text(raw.get("dst", raw.get("target", "")))
            regex = bool(raw.get("regex", False))
            key = (src.casefold(), regex)
            new_row = {
                "src": src,
                "dst": dst,
                "info": normalize_text(raw.get("info", raw.get("comment", raw.get("note", "")))),
                "type": normalize_text(raw.get("type", "")),
                "regex": regex,
                "enabled": bool(raw.get("enabled", True)),
                "case_sensitive": bool(raw.get("case_sensitive", False)),
                "candidate": False,
                "candidate_confirmed": True,
            }
            if key in by_key:
                idx = by_key[key]
                old = rows[idx]
                if old.get("candidate") and old.get("record_id"):
                    consumed.append(old["record_id"])
                merged = {**old, "candidate": False, "candidate_confirmed": True}
                for field in ("dst", "info", "type"):
                    if new_row[field]:
                        merged[field] = new_row[field]
                for field in ("enabled", "case_sensitive"):
                    if field in raw:
                        merged[field] = bool(raw[field])
                rows[idx] = merged
                updated += 1
            else:
                rows.append(new_row)
                by_key[key] = len(rows) - 1
                added += 1

        repo.replace_glossary(rows, enabled=enabled, consumed_candidate_ids=consumed)
        repo.load_into_config(current)

    localizer = Localizer.get()
    suffix = "" if enabled else localizer.agent_tool_glossary_disabled_suffix
    return ToolResult(
        True,
        localizer.agent_tool_glossary_saved.format(
            added=added,
            updated=updated,
            total=len(rows),
            suffix=suffix,
        ),
        data={"added": added, "updated": updated, "total": len(rows), "table_enabled": enabled},
    )


def delete_glossary_entries(
    srcs: list[str],
    *,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """按原文列表删除术语表条目。"""
    current = _config(config, config_loader)
    if _resolve_paths(current) is None:
        return _not_set()
    targets = {normalize_text(s).casefold() for s in (srcs or []) if normalize_text(s)}
    if not targets:
        return ToolResult(False, Localizer.get().agent_tool_glossary_delete_required, code="INVALID_ARGUMENT")

    with CacheManager.LOCK:
        repo = ProjectAssetsRepository.from_config(current)
        rows, enabled = _glossary_rows(repo, current)
        kept: list[dict[str, Any]] = []
        removed = 0
        consumed: list[str] = []
        for row in rows:
            if row["src"].casefold() in targets:
                removed += 1
                if row.get("candidate") and row.get("record_id"):
                    consumed.append(row["record_id"])
            else:
                kept.append(row)
        repo.replace_glossary(kept, enabled=enabled, consumed_candidate_ids=consumed)
        repo.load_into_config(current)

    return ToolResult(
        True,
        Localizer.get().agent_tool_glossary_deleted.format(removed=removed, remaining=len(kept)),
        data={"removed": removed, "remaining": len(kept)},
    )


def _preserve_rows(repository: ProjectAssetsRepository, config: Config) -> tuple[list[dict[str, Any]], bool]:
    state = repository.load_into_config(config)
    rows: list[dict[str, Any]] = []
    for item in state.assets.do_not_translate:
        data = item.to_dict() if hasattr(item, "to_dict") else dict(item)
        rows.append({
            "src": data.get("source", ""),
            "info": data.get("note", ""),
            "regex": bool(data.get("regex", False)),
            "enabled": bool(data.get("enabled", True)),
        })
    return rows, bool(state.assets.do_not_translate_enabled)


def list_preserve(
    *,
    query: str = "",
    limit: int = 100,
    offset: int = 0,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """列出当前项目禁翻表条目。"""
    current = _config(config, config_loader)
    if _resolve_paths(current) is None:
        return _not_set()
    with CacheManager.LOCK:
        repo = ProjectAssetsRepository.from_config(current)
        rows, enabled = _preserve_rows(repo, current)
    q = normalize_text(query).casefold()
    if q:
        rows = [r for r in rows if q in r["src"].casefold() or q in r["info"].casefold()]
    total = len(rows)
    start = max(0, int(offset or 0))
    cap = max(1, min(int(limit or 100), 200))
    return ToolResult(
        True,
        Localizer.get().agent_tool_preserve_listed.format(
            total=total,
            start=start + 1,
            end=start + len(rows[start:start + cap]),
        ),
        data={"enabled": enabled, "total": total, "offset": start, "entries": rows[start: start + cap]},
    )


def upsert_preserve_entries(
    entries: list[dict[str, Any]],
    *,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """新增或更新禁翻表条目。"""
    current = _config(config, config_loader)
    if _resolve_paths(current) is None:
        return _not_set()
    if not isinstance(entries, list) or not entries:
        return ToolResult(False, Localizer.get().agent_tool_entries_required, code="INVALID_ARGUMENT")

    with CacheManager.LOCK:
        repo = ProjectAssetsRepository.from_config(current)
        rows, enabled = _preserve_rows(repo, current)
        by_key = {(r["src"], bool(r["regex"])): idx for idx, r in enumerate(rows)}
        added = 0
        updated = 0
        for raw in entries:
            if not isinstance(raw, dict):
                continue
            src = normalize_text(raw.get("src", raw.get("source", "")))
            if not src:
                continue
            regex = bool(raw.get("regex", False))
            key = (src, regex)
            item = {
                "src": src,
                "info": normalize_text(raw.get("info", raw.get("comment", raw.get("note", "")))),
                "regex": regex,
                "enabled": bool(raw.get("enabled", True)),
            }
            if key in by_key:
                old = rows[by_key[key]]
                merged = dict(old)
                if item["info"]:
                    merged["info"] = item["info"]
                if "enabled" in raw:
                    merged["enabled"] = bool(raw["enabled"])
                rows[by_key[key]] = merged
                updated += 1
            else:
                rows.append(item)
                by_key[key] = len(rows) - 1
                added += 1
        repo.replace_do_not_translate(rows, enabled=enabled)
        repo.load_into_config(current)

    localizer = Localizer.get()
    suffix = "" if enabled else localizer.agent_tool_preserve_disabled_suffix
    return ToolResult(
        True,
        localizer.agent_tool_preserve_saved.format(
            added=added,
            updated=updated,
            total=len(rows),
            suffix=suffix,
        ),
        data={"added": added, "updated": updated, "total": len(rows), "table_enabled": enabled},
    )


def delete_preserve_entries(
    srcs: list[str],
    *,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """按原文列表删除禁翻表条目。"""
    current = _config(config, config_loader)
    if _resolve_paths(current) is None:
        return _not_set()
    targets = {normalize_text(s) for s in (srcs or []) if normalize_text(s)}
    if not targets:
        return ToolResult(False, Localizer.get().agent_tool_preserve_delete_required, code="INVALID_ARGUMENT")

    with CacheManager.LOCK:
        repo = ProjectAssetsRepository.from_config(current)
        rows, enabled = _preserve_rows(repo, current)
        kept = [r for r in rows if r["src"] not in targets]
        removed = len(rows) - len(kept)
        repo.replace_do_not_translate(kept, enabled=enabled)
        repo.load_into_config(current)

    return ToolResult(
        True,
        Localizer.get().agent_tool_preserve_deleted.format(removed=removed, remaining=len(kept)),
        data={"removed": removed, "remaining": len(kept)},
    )


def scan_preserve_variables(
    *,
    merge: bool = True,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """扫描项目源码与已有 tl/<lang> 中的 [variable] 插值，默认非破坏性合并写入禁翻表。"""
    current = _config(config, config_loader)
    if _resolve_paths(current) is None:
        return _not_set()
    with CacheManager.LOCK:
        repo = ProjectAssetsRepository.from_config(current)
        repo.load_into_config(current)
        # 项目资产把禁翻表写在 do_not_translate_data；扫描合并入口读 text_preserve_data。
        current.text_preserve_data = list(getattr(current, "do_not_translate_data", None) or [])
        try:
            res = LexiconOps.scan_preserve_variables(current, merge=bool(merge))
        except LexiconOps.LexiconOpsError as exc:
            return ToolResult(False, str(exc), code="SCAN_PRESERVE_FAILED")
        entries = list(res.get("entries", []))
        repo.replace_do_not_translate(entries, enabled=True)
        repo.load_into_config(current)

    return ToolResult(
        True,
        Localizer.get().agent_tool_preserve_scan_done.format(
            merge=bool(merge),
            total=len(entries),
            added=res.get("added", 0),
        ),
        data={
            "merge": bool(merge),
            "total": len(entries),
            "added": res.get("added", 0),
            "game_path": str(res.get("game_path", "")),
        },
    )


# ------------------------------------------------------------------ 4. 软件状态、日志与 LLM Trace 观测


def get_app_workspace_state(
    *,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """汇总当前软件工程状态：项目路径、引擎状态、关键开关、tl/快照、词库与工作台摘要、近期 LLM trace 状态。"""
    current = _config(config, config_loader)
    paths = _resolve_paths(current)
    engine_status = str(getattr(Engine.get().get_status(), "name", Engine.get().get_status()))

    trace_store = get_llm_trace_store()
    recent_traces = [r.to_summary() for r in trace_store.list_recent(limit=20)]
    warn_or_err = [t for t in recent_traces if t.get("status") in ("warning", "error")]

    state_data: dict[str, Any] = {
        "project_set": paths is not None,
        "engine_status": engine_status,
        "switches": {
            "renpy_incremental_in_place": bool(getattr(current, "renpy_incremental_in_place", True)),
            "renpy_incremental_auto_merge_cleanup": bool(getattr(current, "renpy_incremental_auto_merge_cleanup", True)),
            "llm_trace_log_think_chars": int(getattr(current, "llm_trace_log_think_chars", 2000)),
            "llm_trace_save_full": bool(getattr(current, "llm_trace_save_full", False)),
            "onekey_prepare_lexicon": bool(getattr(current, "onekey_prepare_lexicon", True)),
            "onekey_prepare_glossary": bool(getattr(current, "onekey_prepare_glossary", False)),
        },
        "recent_llm_traces": {
            "total": len(recent_traces),
            "warning_or_error_count": len(warn_or_err),
            "latest": recent_traces[:5],
        },
    }

    if paths is not None:
        tl_lang = str(getattr(current, "renpy_tl_name", "") or "chinese")
        tl_dir = paths.game_dir / "tl" / tl_lang
        tl_files = len(list(tl_dir.rglob("*.rpy"))) if tl_dir.is_dir() else 0
        snaps = list_snapshots(paths.project_root)

        with CacheManager.LOCK:
            repo = ProjectAssetsRepository.from_config(current)
            glossary_rows, glossary_enabled = _glossary_rows(repo, current)
            preserve_rows, preserve_enabled = _preserve_rows(repo, current)
            cards = normalize_character_cards(getattr(current, "renpy_workbench_character_cards", []))
            drafts = normalize_character_cards(getattr(current, "renpy_workbench_generated_character_drafts", []))
            worldbook = normalize_worldbook(getattr(current, "renpy_workbench_worldbook_data", {}))

        plan_key = str(paths.project_root.resolve())
        with _PLAN_LOCK:
            session_id = _active_session_id_unlocked()
            if session_id:
                session_key, session_steps = _SESSION_PLANS.get(session_id, ("", []))
                current_plan = list(session_steps) if session_key in ("", plan_key) else []
            else:
                current_plan = list(_PLANS.get(plan_key, []))
                if not current_plan and _LATEST_PLAN_KEY in ("", plan_key):
                    current_plan = list(_LATEST_PLAN)

        state_data.update({
            "project_root": str(paths.project_root),
            "game_dir": str(paths.game_dir),
            "tl_language": tl_lang,
            "tl_rpy_count": tl_files,
            "snapshot_count": len(snaps),
            "assets": {
                "glossary_enabled": glossary_enabled,
                "glossary_formal": sum(1 for r in glossary_rows if not r["candidate"]),
                "glossary_candidates": sum(1 for r in glossary_rows if r["candidate"]),
                "preserve_enabled": preserve_enabled,
                "preserve_count": len(preserve_rows),
                "character_cards": len(cards),
                "character_drafts": len(drafts),
                "worldbook_filled_fields": sum(1 for v in worldbook.values() if v),
            },
            "agent_plan": current_plan,
        })

    return ToolResult(
        True,
        Localizer.get().agent_tool_workspace_state_ready,
        data=state_data,
    )


def read_recent_logs(
    *,
    lines: int = 100,
    level: str = "ALL",
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """从 log/app.log 读取最近 N 行，支持按 ALL / INFO / WARNING / ERROR / DEBUG / LLM / THINK 筛选。"""
    del config, config_loader
    log_file = Path(LogManager.PATH) / "app.log"
    if not log_file.exists():
        return ToolResult(True, Localizer.get().agent_tool_log_missing, data={"path": str(log_file), "lines": []})

    cap = max(1, min(int(lines or 100), MAX_LOG_LINES))
    lvl = str(level or "ALL").strip().upper()

    def matches(line: str) -> bool:
        if lvl in ("", "ALL"):
            return True
        if lvl == "LLM":
            return "[LLM]" in line
        if lvl == "THINK":
            return "[LLM][THINK]" in line or "思考" in line
        return f"[{lvl}]" in line

    ring: deque[str] = deque(maxlen=cap)
    try:
        with log_file.open("r", encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                line = raw.rstrip("\r\n")
                if matches(line):
                    ring.append(line)
    except OSError as exc:
        return ToolResult(False, Localizer.get().agent_tool_log_read_failed.format(error=exc), code="LOG_READ_FAILED")

    result_lines = list(ring)
    return ToolResult(
        True,
        Localizer.get().agent_tool_log_read_done.format(count=len(result_lines), level=lvl),
        data={"level": lvl, "count": len(result_lines), "content": "\n".join(result_lines)},
    )


def list_llm_traces(
    *,
    limit: int = 20,
    caller: str = "",
    status: str = "",
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """列出最近的 LLM 调用追踪记录摘要，便于排查术语/角色卡/翻译/Agent 调用异常。"""
    del config, config_loader
    cap = max(1, min(int(limit or 20), 100))
    c_filter = str(caller or "").strip() or None
    s_filter = str(status or "").strip() or None
    traces = [
        r.to_summary()
        for r in get_llm_trace_store().list_recent(limit=cap, caller=c_filter, status=s_filter)
    ]
    return ToolResult(
        True,
        Localizer.get().agent_tool_llm_traces_listed.format(count=len(traces)),
        data={"count": len(traces), "traces": traces},
    )


def get_llm_trace(
    trace_id: str,
    *,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """读取单条 LLM 调用追踪详情（含发送给 AI 的 chunk 原文、完整 think、返回正文与告警原因）。"""
    del config, config_loader
    tid = str(trace_id or "").strip()
    if not tid:
        return ToolResult(False, Localizer.get().agent_tool_llm_trace_id_required, code="INVALID_ARGUMENT")
    record = get_llm_trace_store().get(tid)
    if record is None:
        return ToolResult(
            False,
            Localizer.get().agent_tool_llm_trace_not_found.format(trace_id=tid),
            code="TRACE_NOT_FOUND",
        )
    return ToolResult(
        True,
        Localizer.get().agent_tool_llm_trace_read.format(
            trace_id=tid,
            caller=record.caller,
            status=record.status,
            think_chars=len(record.think),
        ),
        data=record.to_detail(),
    )


# ------------------------------------------------------------------ 5. 多步任务计划清单


def update_agent_plan(
    steps: list[dict[str, Any]],
    *,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """记录并更新当前多步任务的执行清单，便于复杂任务分步自检与向界面展示进度。"""
    if not isinstance(steps, list) or not steps:
        return ToolResult(False, Localizer.get().agent_tool_plan_steps_required, code="INVALID_ARGUMENT")

    valid_statuses = {"pending", "in_progress", "completed", "blocked", "skipped"}
    normalized: list[dict[str, str]] = []
    for idx, step in enumerate(steps, start=1):
        if isinstance(step, str):
            title = step.strip()
            status = "pending"
            note = ""
        elif isinstance(step, dict):
            title = str(step.get("title", step.get("content", "")) or "").strip()
            status = str(step.get("status", "pending") or "pending").strip().lower()
            note = str(step.get("note", "") or "").strip()
        else:
            continue
        if not title:
            continue
        if status not in valid_statuses:
            status = "pending"
        normalized.append({"id": str(idx), "title": title, "status": status, "note": note})

    if not normalized:
        return ToolResult(False, Localizer.get().agent_tool_plan_titles_required, code="INVALID_ARGUMENT")

    current = _config(config, config_loader)
    paths = _resolve_paths(current)
    plan_key = str(paths.project_root.resolve()) if paths is not None else "__global__"
    with _PLAN_LOCK:
        _remember_plan_unlocked(plan_key, normalized)

    counts = {
        "total": len(normalized),
        "pending": sum(1 for s in normalized if s["status"] == "pending"),
        "in_progress": sum(1 for s in normalized if s["status"] == "in_progress"),
        "completed": sum(1 for s in normalized if s["status"] == "completed"),
        "blocked": sum(1 for s in normalized if s["status"] == "blocked"),
    }
    return ToolResult(
        True,
        Localizer.get().agent_tool_plan_updated.format(
            total=counts["total"],
            completed=counts["completed"],
            in_progress=counts["in_progress"],
            pending=counts["pending"],
        ),
        data={"steps": normalized, "counts": counts},
    )
