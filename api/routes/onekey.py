"""一键翻译：检测、解包/反编译/抽取、路径准备与应用译文。

翻译启停复用 /api/translation，不在此另建翻译器。
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import os
from pathlib import Path, PureWindowsPath
from typing import Any, Literal

from collections.abc import Mapping

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from api.jobs import Job
from base.LogManager import LogManager
from module.Cache.CacheManager import CacheManager
from module.Engine.Engine import Engine
from module.Extract.ReplaceGenerator import (
    clear_declined_candidates,
    declined_candidates_path,
    load_declined_candidates,
)
from module.Extract.UnifiedExtractor import UnifiedExtractor
from module.OneKey.flow import (
    apply_full_translation,
    apply_incremental_translation,
    configure_incremental_translation_paths,
    configure_main_translation_paths,
    detect_game_status,
    existing_translation_summary,
    extract_project_text,
    incremental_in_place_enabled,
    prepare_extraction_paths,
    resolve_extraction_incremental,
)
from module.Renpy.ProjectPaths import RenpyProjectPaths
from module.Tool import LexiconOps
from module.Tool.ArchiveOps import decompile_target, unpack_game
from module.Tool.RenpyDecompiler import RenpyDecompiler

router = APIRouter(prefix="/api/onekey", tags=["onekey"])

ONEKEY_KINDS = ("onekey_prepare", "onekey_apply")


class OneKeyBase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    project_key: str = ""
    game_dir: str = ""
    language: str = Field(min_length=1, max_length=64)


class DetectBody(OneKeyBase):
    pass


class PrepareBody(OneKeyBase):
    incremental: bool = False
    # None 为旧 API 调用，沿用 incremental 字段；auto 按是否已有译文自动选择。
    mode: Literal["auto", "full", "incremental"] | None = None
    confirm_write: bool = False
    # True：已有主 TL 时跳过解包/反编译/抽取，仅配置主翻译路径（兼容旧调用，默认 False）。
    skip_extraction: bool = False
    # None 为旧 API 调用，保留自动查找游戏 EXE；False 表示明确关闭官方抽取。
    official_extract: bool | None = None
    exe_path: str | None = None
    # None 表示沿用已保存配置；UnifiedExtractor 从磁盘配置读取，因此显式值会先落盘。
    supplement_mode: Literal["off", "precise", "aggressive"] | None = None
    inject_ui_pack: bool | None = None
    # 抽取完成后顺手准备禁翻表（扫描 [variable]）。
    # None 表示沿用配置里的 onekey_prepare_lexicon；该字段不再触发术语抽取。
    prepare_lexicon: bool | None = None
    # 抽取完成后用 Agent 提取术语与人名。
    # None 表示沿用配置里的 onekey_prepare_glossary（默认 False）。
    prepare_glossary: bool | None = None


class ApplyBody(OneKeyBase):
    incremental: bool = False
    confirm: bool = False
    incremental_output: str | None = None
    incremental_target: str | None = None
    main_output: str | None = None
    # None 表示读取 renpy_incremental_auto_merge_cleanup；只影响增量合并后的去重清理。
    auto_merge_cleanup: bool | None = None


class DeclinedClearBody(OneKeyBase):
    confirm: bool = False


def _norm(value: str) -> str:
    return os.path.normcase(os.path.abspath(value)) if value else ""


def _safe_language(language: str) -> str:
    text = str(language or "").strip()
    if (
        not text or text.endswith((".", " ")) or PureWindowsPath(text).is_reserved()
        or any(ord(char) < 32 or char in '<>:"/\\|?*' for char in text)
        or text in {".", ".."}
    ):
        raise HTTPException(status_code=400, detail="语言目录名非法")
    return text


def _directory_has_rpy(directory: Path) -> bool:
    if not directory.is_dir():
        return False
    try:
        return any(path.is_file() and path.suffix.lower() == ".rpy" for path in directory.rglob("*"))
    except OSError:
        return False


def _resolve_game_snapshot(config: Any, game_dir: str, language: str) -> tuple[RenpyProjectPaths, str]:
    language = _safe_language(language)
    raw = str(game_dir or "").strip() or getattr(config, "renpy_project_path", "") or getattr(config, "renpy_game_folder", "")
    if not raw:
        raise HTTPException(status_code=400, detail="请先选择游戏目录")
    paths = RenpyProjectPaths.from_path(raw, language)
    if paths is None or not paths.game_dir.is_dir():
        raise HTTPException(status_code=400, detail="路径不是有效的 Ren'Py 项目")
    if paths.language != language:
        raise HTTPException(status_code=400, detail="语言名不能是保留目录或增量目录名")
    return paths, language


def _ensure_project_key(body_key: str, paths: RenpyProjectPaths) -> str:
    current = paths.project_key
    if body_key and body_key != current:
        raise HTTPException(status_code=409, detail="项目已切换，请重新加载后再操作")
    return current


def _acquire_engine() -> Engine:
    engine = Engine.get()
    if engine.has_stop_barrier() or engine.has_single_tasks():
        raise HTTPException(status_code=409, detail="已有任务正在运行或收尾，请稍后再试")
    if not engine.try_set_status(Engine.Status.IDLE, Engine.Status.TESTING):
        raise HTTPException(status_code=409, detail="已有任务正在运行或收尾，请稍后再试")
    return engine


def _project_identity(config: Any) -> tuple[str, ...]:
    return tuple(_norm(str(getattr(config, field, "") or "")) for field in (
        "renpy_project_path", "renpy_game_folder", "renpy_tl_folder", "input_folder", "output_folder",
    ))


def _persist_project_paths(live: Any, configured: Any) -> None:
    """只在磁盘保存成功后更新共享配置，保留任务期间其他设置改动。"""
    fields = (
        "renpy_project_path", "renpy_game_folder", "renpy_tl_folder",
        "input_folder", "output_folder", "renpy_source_translate", "renpy_hook_translate",
    )
    candidate = copy.deepcopy(live)
    for field in fields:
        setattr(candidate, field, getattr(configured, field))
    candidate.save(strict=True)
    for field in fields:
        setattr(live, field, getattr(candidate, field))


def _persist_fields(live: Any, values: dict[str, Any]) -> None:
    """抽取选项先写盘再更新共享配置；写盘失败时共享配置保持原样。"""
    if not values:
        return
    candidate = copy.deepcopy(live)
    for field, value in values.items():
        setattr(candidate, field, value)
    candidate.save(strict=True)
    for field, value in values.items():
        setattr(live, field, value)


def _derived_layout(paths: RenpyProjectPaths) -> dict:
    """返回由项目身份派生的写入范围，供确认框逐项展示。"""
    language = paths.language
    return {
        "tl_dir": str(paths.tl_language_dir),
        "incremental_dir": str(paths.tl_root / f"{language}_new"),
        "output_dir": str(paths.translation_output_dir),
        "incremental_output_dir": str(paths.translation_output_dir.parent / f"{language}_new"),
        "full_backup_pattern": str(paths.project_root / f"tl_backup_{language}_<时间戳>"),
        "ui_pack_dir": str(paths.tl_language_dir / "base_box"),
    }


def _latest_job(request: Request, kind: str | None = None, project_key: str | None = None) -> Job | None:
    key = project_key
    if key is None:
        paths = RenpyProjectPaths.from_config(request.app.state.config)
        key = paths.project_key if paths else ""
    kinds = (kind,) if kind else ONEKEY_KINDS
    return next(
        (
            job for job in request.app.state.jobs.list()
            if job.kind in kinds and isinstance(job.result, dict)
            and (
                job.result.get("project_key") == key
                or job.result.get("owner_identity") == _project_identity(request.app.state.config)
            )
        ),
        None,
    )


def _agent_platform(config: Any) -> tuple[dict[str, Any] | None, str]:
    """按配置的 Agent 接口取平台；-1 视为未配置，绝不回落到翻译平台。"""
    try:
        platform_id = int(getattr(config, "agent_platform", -1))
    except (TypeError, ValueError):
        platform_id = -1
    if platform_id < 0:
        from module.Localizer.Localizer import Localizer

        return None, Localizer.get().lexicon_agent_unset_glossary
    from module.Localizer.Localizer import Localizer

    try:
        platform = config.get_platform(platform_id)
    except Exception as exc:
        return None, Localizer.get().onekey_glossary_failed.format(error = exc)
    if not isinstance(platform, dict):
        return None, Localizer.get().onekey_glossary_failed.format(
            error = Localizer.get().agent_api_missing,
        )
    return platform, ""


def _prepare_lexicon_safely(
    request: Request,
    check_cancel,
    progress,
    config: Any,
    body: PrepareBody,
    *,
    expected_identity: tuple[str, ...] | None = None,
    prepared_config: Any | None = None,
    scan_scope_root: str = "",
) -> dict:
    """准备词库并把取消以外的异常降级成警告，不阻断翻译。"""
    from module.Localizer.Localizer import Localizer

    try:
        return _prepare_lexicon_after_extract(
            request,
            check_cancel,
            progress,
            config,
            prepare_glossary_enabled = body.prepare_glossary,
            prepare_preserve_enabled = body.prepare_lexicon,
            expected_identity = expected_identity,
            prepared_config = prepared_config,
            scan_scope_root = scan_scope_root,
        )
    except asyncio.CancelledError:
        raise
    except InterruptedError:
        # 词库准备内部用 InterruptedError 表达取消，必须映射回任务取消，不能当失败吞掉。
        raise asyncio.CancelledError()
    except Exception as exc:
        message = Localizer.get().onekey_lexicon_prepare_failed.format(error = exc)
        return {
            "success": True,
            "message": message,
            "warnings": [message],
            "glossary": {"status": "failed", "message": message, "added": 0},
            "preserve": {"status": "skipped", "message": Localizer.get().onekey_preserve_skipped, "added": 0},
        }


def _confined_scan_config(config: Any, scope_root: str) -> Any:
    """复制一份扫描专用配置，把所有项目路径规范到本次请求的项目内。

    LexiconOps 的术语/禁翻候选都从 config 的 input_folder / output_folder /
    renpy_game_folder / renpy_tl_folder / renpy_project_path 推断扫描根；换项目时
    旧项目的路径仍留在 live 配置里，扫描就会跨回旧项目。这里只在副本上做规范化，
    不改 live 持久化语义。
    """
    raw_scope = str(scope_root or "").strip()
    if raw_scope == "":
        return config
    scope = Path(raw_scope).expanduser()
    try:
        scope = scope.resolve()
    except Exception:
        pass
    if not scope.is_dir():
        return config

    confined = copy.deepcopy(config)
    game_dir = scope / "game"
    if not game_dir.is_dir():
        game_dir = scope
    confined.renpy_project_path = str(scope)
    confined.renpy_game_folder = str(game_dir)

    def _inside(raw: str) -> Path | None:
        text = str(raw or "").strip()
        if text == "":
            return None
        candidate = Path(text).expanduser()
        try:
            candidate = candidate.resolve()
        except Exception:
            pass
        try:
            candidate.relative_to(scope)
        except ValueError:
            return None
        return candidate

    tl_root = _inside(getattr(config, "renpy_tl_folder", ""))
    if tl_root is None or not tl_root.is_dir():
        tl_root = None
        for base in (game_dir, scope):
            candidate_tl = base / "tl"
            if candidate_tl.is_dir():
                for child in sorted(
                    (item for item in candidate_tl.iterdir() if item.is_dir()),
                    key = lambda item: item.name.lower(),
                ):
                    tl_root = child
                    break
                if tl_root is not None:
                    break
    confined.renpy_tl_folder = str(tl_root) if tl_root is not None else ""
    confined.input_folder = str(tl_root) if tl_root is not None else str(game_dir)
    confined.output_folder = ""
    return confined

def _confined_scan_paths(
    config: Any, scope_root: str,
) -> tuple[Path | None, Path | None]:
    """只在本次请求的项目根内解析源码目录，绝不回退到别的项目。

    LexiconOps.resolve_renpy_scan_paths 会按 input/output/tl/game/project 顺序取
    第一个有 .rpy 的目录；换项目时旧路径仍留在配置里，就会跨回旧项目。这里把
    候选全部限制在 scope_root 之内，找不到源码就返回 None（如实失败）。
    """
    raw_scope = str(scope_root or "").strip()
    if raw_scope == "":
        return None, None
    scope = Path(raw_scope).expanduser()
    try:
        scope = scope.resolve()
    except Exception:
        pass
    if not scope.is_dir():
        return None, None

    candidates: list[Path] = [scope / "game", scope]
    for attribute in (
        "renpy_game_folder", "input_folder", "output_folder", "renpy_tl_folder",
    ):
        raw = str(getattr(config, attribute, "") or "").strip()
        if raw == "":
            continue
        candidate = Path(raw).expanduser()
        try:
            candidate = candidate.resolve()
        except Exception:
            pass
        try:
            candidate.relative_to(scope)
        except ValueError:
            # 落在项目根之外的旧路径一律丢弃，避免跨项目扫描。
            continue
        candidates.append(candidate)

    ordered: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate).lower()
        if key in seen or not candidate.is_dir():
            continue
        seen.add(key)
        ordered.append(candidate)

    source_root: Path | None = None
    for candidate in ordered:
        try:
            if LexiconOps.count_source_rpy_files(candidate) > 0:
                source_root = candidate
                break
        except Exception:
            continue
    if source_root is None:
        return None, None

    tl_root: Path | None = None
    for base in (source_root, source_root.parent, scope):
        for tl_dir in (base / "tl", base / "game" / "tl"):
            if not tl_dir.is_dir():
                continue
            for child in sorted(
                (item for item in tl_dir.iterdir() if item.is_dir()),
                key = lambda item: item.name.lower(),
            ):
                tl_root = child
                break
            if tl_root is not None:
                break
        if tl_root is not None:
            break
    return source_root, tl_root


def _scope_has_tl_rpy(scope_root: str) -> bool:
    """项目内已有官方/手工 tl 脚本时，禁翻扫描不能因为源码被打包就直接失败。"""
    raw = str(scope_root or "").strip()
    if raw == "":
        return False
    root = Path(raw)
    for tl_dir in (root / "game" / "tl", root / "tl"):
        if not tl_dir.is_dir():
            continue
        try:
            for file in tl_dir.rglob("*.rpy"):
                if "_filtered_suspicious" in [part.lower() for part in file.parts]:
                    continue
                if file.is_file():
                    return True
        except OSError:
            continue
    return False

def _glossary_rows(repository: Any, live_config: Any) -> tuple[list[dict[str, Any]], Any]:
    """读取当前词库全量行（正式 + 候选），用于判断哪些 src 已存在。"""
    state = repository.load(live_config)
    metadata = (
        state.analysis_candidates.get("glossary_metadata", {})
        if hasattr(state, "analysis_candidates") else {}
    )
    rows: list[dict[str, Any]] = []
    for candidate, items in ((False, state.assets.glossary), (True, state.analysis_candidates.get("items", []))):
        for item in items:
            data = item.to_dict() if hasattr(item, "to_dict") else item
            record_id = str(data.get("record_id", "") or "")
            meta = metadata.get(record_id, {}) if isinstance(metadata, Mapping) else {}
            rows.append({
                "record_id": record_id,
                "src": str(data.get("source", data.get("src", "")) or ""),
                "dst": str(data.get("target", data.get("dst", "")) or ""),
                "info": str(data.get("note", data.get("comment", "")) or ""),
                "comment": str(data.get("note", data.get("comment", "")) or ""),
                "type": str(meta.get("type", "") or ""),
                "case_sensitive": bool(meta.get("case_sensitive", False)),
                "enabled": bool(data.get("enabled", True)),
                "regex": bool(data.get("regex", False)),
                "candidate": candidate,
                "candidate_confirmed": False if candidate else bool(meta.get("candidate_confirmed", False)),
            })
    return rows, state


def _prepare_lexicon_after_extract(
    request: Request,
    check_cancel,
    progress,
    config: Any,
    *,
    prepare_glossary_enabled: bool | None = None,
    prepare_preserve_enabled: bool | None = None,
    expected_identity: tuple[str, ...] | None = None,
    prepared_config: Any | None = None,
    scan_scope_root: str = "",
) -> dict:
    """抽取完成后准备词库：术语走 Agent，禁翻表沿用结构扫描。

    prepared_config 是路径配置完成后、持锁捕获的配置快照：术语扫描必须以它为准，
    否则用户在 body.game_dir 里换到 gameB 时仍会去读旧的 gameA。
    expected_identity 是本任务写入后应得的项目身份：既接受本任务自己的路径变化，
    又拒绝真正的外部项目切换。
    只补缺失的 src：已有译名、备注与禁用状态一律不动；写盘前重读当前库再筛一次。
    """
    from module.Engine.Translator.ProjectAssetsRepository import ProjectAssetsRepository
    from module.Localizer.Localizer import Localizer
    from module.OneKey.lexicon_prep import (
        STATUS_FAILED as PREP_FAILED,
        STATUS_SKIPPED as PREP_SKIPPED,
        existing_src_keys,
        merge_preserve_entries,
        prepare_glossary,
        select_new_entries,
    )

    progress(Localizer.get().onekey_lexicon_preparing, 94, stage="lexicon")
    check_cancel()

    warnings: list[str] = []
    # 路径配置后的正确快照；缺省时退回调用方快照（纯函数测试与旧调用）。
    snapshot = prepared_config if prepared_config is not None else config
    # 身份必须取自真实快照：受限副本会改写 input/output，不能拿来核对 live 配置。
    expected = (
        expected_identity
        if expected_identity is not None
        else _project_identity(snapshot)
    )
    # 术语与禁翻统一使用受限副本：项目外残留路径全部规范到本次请求的项目内，
    # 否则 LexiconOps 会按 input/output/game 顺序回退到旧项目。
    scan_config = _confined_scan_config(snapshot, scan_scope_root)

    want_glossary = (
        prepare_glossary_enabled
        if prepare_glossary_enabled is not None
        else bool(getattr(scan_config, "onekey_prepare_glossary", False))
    )
    want_preserve = (
        prepare_preserve_enabled
        if prepare_preserve_enabled is not None
        else bool(getattr(scan_config, "onekey_prepare_lexicon", True))
    )

    def _locked_snapshot() -> tuple[Any, Any, str]:
        """锁内取当前配置与仓库；返回 (repository, live_config, 失败原因)。"""
        live_config = request.app.state.config
        if _project_identity(live_config) != expected:
            return None, live_config, Localizer.get().onekey_lexicon_project_changed
        repository = ProjectAssetsRepository.from_config(live_config)
        if not getattr(repository, "has_storage", False):
            return None, live_config, Localizer.get().onekey_lexicon_storage_missing
        return repository, live_config, ""

    # 网络与源码扫描全部在全局锁外完成，避免长时间占住 CacheManager.LOCK。
    glossary_entries: list[dict[str, Any]] = []
    glossary_status = PREP_SKIPPED
    glossary_added = 0
    glossary_error = ""

    # 术语与禁翻共用同一个受限源码根：解析不到就如实失败，绝不回退旧项目。
    confined_source: Path | None = None
    try:
        confined_source, _confined_tl = _confined_scan_paths(scan_config, scan_scope_root)
    except Exception:
        confined_source = None

    if want_glossary:
        platform = None
        reason = ""
        try:
            platform, reason = _agent_platform(scan_config)
        except Exception as exc:
            # 接口配置异常只影响术语这一路，禁翻仍要继续。
            reason = Localizer.get().onekey_glossary_failed.format(error = exc)
        if platform is None:
            glossary_status = PREP_FAILED
            glossary_error = reason
            warnings.append(reason)
        else:
            source = confined_source
            if source is None:
                glossary_status = PREP_FAILED
                glossary_error = Localizer.get().onekey_lexicon_game_dir_unresolved
                warnings.append(glossary_error)
            else:
                known_rows: list[dict[str, Any]] | None = None
                read_error = ""
                try:
                    with CacheManager.LOCK:
                        repository, live_config, read_error = _locked_snapshot()
                        if repository is not None:
                            known_rows, _state = _glossary_rows(repository, live_config)
                except Exception as exc:
                    known_rows = None
                    read_error = Localizer.get().onekey_lexicon_write_failed.format(error = exc)
                if known_rows is None:
                    glossary_status = PREP_FAILED
                    glossary_error = read_error
                    warnings.append(read_error)
                else:
                    def extract() -> Mapping[str, Any]:
                        # 一键选项是「术语提取」：完整术语服务，不对类型做任何筛选。
                        from module.Extract.GlossaryCandidateService import extract_glossary_candidates

                        def cancelled() -> bool:
                            try:
                                check_cancel()
                            except asyncio.CancelledError:
                                return True
                            return False

                        return extract_glossary_candidates(
                            config = scan_config,
                            target_path = str(source),
                            platform = platform,
                            progress_callback = lambda message, percent: progress(
                                str(message), int(percent), stage = "glossary"
                            ),
                            cancel_callback = cancelled,
                        )

                    try:
                        result = prepare_glossary(scan_config, known_rows, extract = extract)
                    except InterruptedError:
                        raise
                    except Exception as exc:
                        result = None
                        glossary_status = PREP_FAILED
                        glossary_error = Localizer.get().onekey_glossary_failed.format(error = exc)
                        warnings.append(glossary_error)
                    if result is not None:
                        glossary_entries = list(result.entries)
                        glossary_status = result.status
                        glossary_error = result.error
                        warnings.extend(result.warnings)

    check_cancel()

    preserve_new: list[dict[str, Any]] = []
    preserve_status = PREP_SKIPPED
    preserve_scanned = 0
    preserve_added = 0
    preserve_enabled = False
    preserve_error = ""

    tl_scripts_ready = _scope_has_tl_rpy(scan_scope_root)
    if want_preserve and confined_source is None and not tl_scripts_ready:
        # 项目内没有源码、也没有可复用的 tl：不许回退扫描旧项目。
        preserve_status = PREP_FAILED
        preserve_error = Localizer.get().onekey_lexicon_game_dir_unresolved
        warnings.append(preserve_error)
    elif want_preserve:
        # 已有行完整复制，enabled / regex / 嵌套 metadata 都不能在这一步丢掉。
        # 扫描走受限配置：源码与 tl/<lang> 都只落在本次项目内。
        existing_preserve = [
            dict(item)
            for item in (getattr(scan_config, "text_preserve_data", None) or [])
            if isinstance(item, Mapping) and str(item.get("src", "") or "").strip()
        ]
        try:
            scanned = LexiconOps.scan_preserve_variables(scan_config, check_cancel)
        except InterruptedError:
            raise
        except Exception as exc:
            scanned = None
            preserve_status = PREP_FAILED
            preserve_error = Localizer.get().onekey_preserve_failed.format(error = exc)
            warnings.append(preserve_error)
        if scanned is not None:
            scanned_entries = [
                dict(item)
                for item in (scanned.get("entries") or [])
                if isinstance(item, Mapping)
            ]
            preserve_status = "completed"
            preserve_scanned = int(scanned.get("found_count", len(scanned_entries)) or 0)
            preserve_enabled = bool(scanned.get("enabled", False)) or bool(existing_preserve)
            known_preserve = {
                LexiconOps.normalize_preserve_src(str(item.get("src", "") or ""))
                for item in existing_preserve
            }
            # 只保留本次新扫到的条目；写盘时与当前表合并，避免覆盖并发编辑。
            preserve_new = [
                {"src": str(item.get("src", "") or "").strip(), "comment": ""}
                for item in scanned_entries
                if str(item.get("src", "") or "").strip()
                and LexiconOps.normalize_preserve_src(str(item.get("src", "") or ""))
                not in known_preserve
            ]

    check_cancel()

    # 落盘：两路各自独立 try / 核对身份 / 记录状态，互不阻断。
    # 落盘前都重读当前库，再按最新内容筛一次，绝不覆盖并发编辑。
    if glossary_entries:
        glossary_write_error = ""
        try:
            with CacheManager.LOCK:
                repository, live_config, glossary_write_error = _locked_snapshot()
                if repository is not None:
                    current_rows, _state = _glossary_rows(repository, live_config)
                    fresh = select_new_entries(
                        glossary_entries, existing_src_keys(current_rows)
                    )
                    if fresh:
                        repository.merge_analysis_terms(fresh)
                        glossary_added = len(fresh)
        except Exception as exc:
            glossary_write_error = Localizer.get().onekey_lexicon_write_failed.format(
                error = exc
            )
        if glossary_write_error:
            # 只有这一路失败：禁翻照常写，术语按失败如实报告且计数归零。
            warnings.append(glossary_write_error)
            glossary_status = PREP_FAILED
            glossary_added = 0
            glossary_error = glossary_write_error

    if preserve_new:
        preserve_write_error = ""
        try:
            with CacheManager.LOCK:
                _repository_ignored, live_config, preserve_write_error = _locked_snapshot()
                if preserve_write_error == "":
                    current_preserve = [
                        dict(item)
                        for item in (getattr(live_config, "text_preserve_data", None) or [])
                        if isinstance(item, Mapping)
                        and str(item.get("src", "") or "").strip()
                    ]
                    merged_now, added_now = merge_preserve_entries(
                        current_preserve, preserve_new
                    )
                    if added_now:
                        _persist_fields(
                            live_config,
                            {
                                "text_preserve_data": merged_now,
                                "text_preserve_enable": preserve_enabled,
                            },
                        )
                        preserve_added = added_now
        except Exception as exc:
            preserve_write_error = Localizer.get().onekey_lexicon_write_failed.format(
                error = exc
            )
        if preserve_write_error:
            # 禁翻这一路失败时，已成功的术语必须保留真实计数与状态。
            warnings.append(preserve_write_error)
            preserve_status = PREP_FAILED
            preserve_added = 0
            preserve_error = preserve_write_error

    if glossary_status == PREP_FAILED:
        glossary_message = Localizer.get().onekey_glossary_failed.format(
            error = glossary_error or Localizer.get().lexicon_agent_result_unavailable,
        )
    elif glossary_status == "partial":
        glossary_message = Localizer.get().onekey_glossary_partial.format(count = glossary_added)
    elif glossary_status == "completed":
        glossary_message = Localizer.get().onekey_glossary_completed.format(count = glossary_added)
    else:
        glossary_message = Localizer.get().onekey_glossary_skipped

    if preserve_status == PREP_FAILED:
        preserve_message = Localizer.get().onekey_preserve_failed.format(
            error = preserve_error,
        )
    elif preserve_status == "completed":
        preserve_message = Localizer.get().onekey_preserve_completed.format(count = preserve_added)
    else:
        preserve_message = Localizer.get().onekey_preserve_skipped

    report: dict[str, Any] = {
        "success": True,
        "warnings": warnings,
        "glossary": {
            "status": glossary_status,
            "added": glossary_added,
            "message": glossary_message,
        },
        "preserve": {
            "status": preserve_status,
            "added": preserve_added,
            "scanned": preserve_scanned,
            "message": preserve_message,
        },
    }
    report["message"] = "；".join(
        part for part in (glossary_message, preserve_message) if part
    )
    return report

@router.get("")
def read_onekey(request: Request) -> dict:
    """返回当前项目最近一次一键准备或应用任务。"""
    job = _latest_job(request)
    return {"job": job.snapshot() if job else None}


@router.post("/detect")
def detect(request: Request, body: DetectBody) -> dict:
    """同步检测是否需要解包/反编译。"""
    with CacheManager.LOCK:
        config = request.app.state.config
        paths, language = _resolve_game_snapshot(config, body.game_dir, body.language)
        project_key = _ensure_project_key(body.project_key, paths)
    status, message = detect_game_status(str(paths.project_root), language)
    auto_exe = RenpyDecompiler()._find_game_exe(paths.project_root)
    if auto_exe is not None:
        resolved = Path(auto_exe).resolve()
        # 只展示会被 prepare 接受的 EXE，避免确认框显示一个随后被拒绝的路径。
        auto_exe = str(resolved) if resolved.is_file() and resolved.parent == paths.project_root else None
    return {
        "project_key": project_key,
        "game_dir": str(paths.game_dir),
        "project_root": str(paths.project_root),
        "language": language,
        "status": status,
        "message": message,
        "existing_translation": existing_translation_summary(paths),
        "layout": _derived_layout(paths),
        "auto_exe": auto_exe,
        "declined_count": len(load_declined_candidates(paths.project_root, language)),
        "declined_path": str(declined_candidates_path(paths.project_root, language)),
    }


@router.post("/declined/clear")
def clear_declined(request: Request, body: DeclinedClearBody) -> dict:
    """确认后清除当前项目的大写缩写“判定不译”清单（旧 Qt 同名按钮）。"""
    if not body.confirm:
        raise HTTPException(status_code=400, detail="清除判定不译清单需要 confirm=true")
    with CacheManager.LOCK:
        paths, language = _resolve_game_snapshot(request.app.state.config, body.game_dir, body.language)
        project_key = _ensure_project_key(body.project_key, paths)
    # 翻译收尾会追加该清单，运行期间清除会与写入竞争。
    engine = _acquire_engine()
    try:
        cleared = clear_declined_candidates(paths.project_root, language)
    finally:
        engine.release_status(Engine.Status.TESTING)
    if declined_candidates_path(paths.project_root, language).exists():
        # 旧函数删除失败时只记日志并返回 0，这里不能把失败报告成“清单为空”。
        raise HTTPException(status_code=500, detail="判定不译清单删除失败，请检查文件占用或权限")
    return {"project_key": project_key, "language": language, "cleared": cleared}


@router.post("/prepare")
async def prepare(request: Request, body: PrepareBody) -> dict:
    """检测 → 必要解包/反编译 → 抽取 → 配置翻译路径。不自动启动收费翻译。"""
    if not body.confirm_write:
        raise HTTPException(status_code=400, detail="抽取可能写入文件，需要 confirm_write=true")
    with CacheManager.LOCK:
        live = request.app.state.config
        paths, language = _resolve_game_snapshot(live, body.game_dir, body.language)
        project_key = _ensure_project_key(body.project_key, paths)
        owner_identity = _project_identity(live)
        config = copy.deepcopy(live)
    game_root = str(paths.project_root)
    game_dir = str(paths.game_dir)
    existing = existing_translation_summary(paths)
    # 跳过抽取：复用已有主 TL，不查找 EXE、不落盘抽取选项、不触碰主 TL / <lang>_new。
    if body.skip_extraction:
        if not existing["exists"]:
            raise HTTPException(status_code=400, detail="主 TL 目录没有可复用的译文，无法跳过抽取")
        incremental = False
        exe_path = None
        option_values: dict[str, Any] = {}
    else:
        if body.mode is None:
            incremental = bool(body.incremental)
        else:
            incremental = resolve_extraction_incremental(body.mode, bool(existing["exists"]))
        if body.official_extract is False and body.supplement_mode == "off":
            raise HTTPException(status_code=400, detail="未启用官方抽取时不能选择“仅官方抽取”，否则没有可执行的抽取方式")
        if body.official_extract is False:
            selected_exe = None
        else:
            selected_exe = body.exe_path or RenpyDecompiler()._find_game_exe(paths.project_root)
        exe_path = None
        if selected_exe:
            executable = Path(selected_exe).resolve()
            if not executable.is_file() or executable.suffix.lower() != ".exe" or executable.parent != paths.project_root:
                raise HTTPException(status_code=400, detail="游戏可执行文件必须位于当前项目根目录")
            exe_path = str(executable)
        # 与旧 Qt 下拉框一致：off 即“仅官方抽取”，同步关闭补充抽取总开关。
        option_values = {}
        if body.supplement_mode is not None:
            option_values["extract_supplement_mode"] = body.supplement_mode
            option_values["extract_use_custom"] = body.supplement_mode != "off"
        if body.inject_ui_pack is not None:
            option_values["onekey_inject_base_box"] = bool(body.inject_ui_pack)
        if exe_path and not getattr(live, "extract_use_official", True):
            # 抽取器还会检查该开关；用户已明确选择并确认 EXE，不能被旧配置静默跳过。
            option_values["extract_use_official"] = True
    # 词库开关与抽取选项独立：用户提供的值先保存，跳过抽取的路径同样要保存。
    if body.prepare_lexicon is not None:
        option_values["onekey_prepare_lexicon"] = bool(body.prepare_lexicon)
    if body.prepare_glossary is not None:
        option_values["onekey_prepare_glossary"] = bool(body.prepare_glossary)
    engine = _acquire_engine()
    manager = request.app.state.jobs
    try:
        with CacheManager.LOCK:
            live = request.app.state.config
            if _project_identity(live) != owner_identity:
                raise HTTPException(status_code=409, detail="项目已切换，请重新加载后再操作")
            try:
                _persist_fields(live, option_values)
            except Exception:
                raise HTTPException(status_code=500, detail="抽取选项保存失败，未开始准备") from None
        job = manager.create("onekey_prepare", cooperative_cancel=True)
    except BaseException:
        engine.release_status(Engine.Status.TESTING)
        raise
    job.result = {
        "project_key": project_key,
        "game_dir": game_dir,
        "project_root": game_root,
        "owner_identity": owner_identity,
        "language": language,
        "incremental": incremental,
        "mode": body.mode or ("incremental" if incremental else "full"),
        "existing_translation": existing,
        "skipped_extraction": bool(body.skip_extraction),
        "official_exe": exe_path,
        "supplement_mode": str(getattr(live, "extract_supplement_mode", "precise") or "precise")
        if getattr(live, "extract_use_custom", True) else "off",
        "inject_ui_pack": bool(getattr(live, "onekey_inject_base_box", False)),
        "prepare_lexicon": bool(getattr(live, "onekey_prepare_lexicon", True)),
        "prepare_glossary": bool(getattr(live, "onekey_prepare_glossary", False)),
        "message": "正在配置翻译路径" if body.skip_extraction else "准备检测项目",
        "worker_active": True,
        "stage": "paths" if body.skip_extraction else "detect",
    }
    loop = asyncio.get_running_loop()

    def check_cancel() -> None:
        if job.cancel_event.is_set():
            raise asyncio.CancelledError()

    def publish(message: str, *, stage: str | None = None, done: int | None = None, total: int | None = None) -> None:
        if not isinstance(job.result, dict) or not job.result.get("worker_active"):
            return
        job.result["message"] = message
        if stage:
            job.result["stage"] = stage
        manager.progress(job.id, done=done, total=total)

    def progress(message: str, percent: int = 0, *, stage: str | None = None) -> None:
        # 子进程日志可能由读取线程回调，取消只能在任务阶段边界检查。
        if job.cancel_event.is_set():
            return
        loop.call_soon_threadsafe(
            lambda: publish(message, stage=stage, done=percent, total=100 if percent else None)
        )

    def compute() -> dict:
        # 已有译文：只配置主 TL → RenpyBox_Translation/<lang>，不跑检测/解包/反编译/抽取。
        if body.skip_extraction:
            check_cancel()
            progress("正在配置翻译路径", 90, stage="paths")
            with CacheManager.LOCK:
                live_config = request.app.state.config
                if _project_identity(live_config) != owner_identity:
                    raise RuntimeError("项目或翻译路径已切换，本次路径配置未写入")
                configured = copy.deepcopy(live_config)
                tl_dir, output_dir = configure_main_translation_paths(
                    configured, game_root, language, remember_run=True,
                )
                _persist_project_paths(live_config, configured)
                # 本任务刚把路径写进共享配置：以写入后的身份作为词库阶段的预期，
                # 既认可自己的路径变化，又能识别真正的外部项目切换。
                prepared_identity = _project_identity(live_config)
                # 同时捕获路径配置后的配置快照：后续扫描必须用它，不能用旧快照。
                prepared_config = copy.deepcopy(live_config)
            payload = {
                "project_key": project_key,
                "game_dir": game_dir,
                "project_root": game_root,
                "language": language,
                "incremental": False,
                "skipped_extraction": True,
                "detect_status": "ready",
                "message": "已跳过抽取，可开始翻译",
                "stage": "ready",
                "tl_dir": str(tl_dir),
                "output_dir": str(output_dir),
                "incremental_dir": None,
                "main_output_dir": str(output_dir),
                "preserved_cache": None,
                "input_folder": str(tl_dir),
                "output_folder": str(output_dir),
                "extraction_success": True,
                "worker_active": True,
            }
            # 跳过抽取也要执行用户选择的词库准备，否则开关在复用路径上失效。
            payload["lexicon"] = _prepare_lexicon_safely(
                request, check_cancel, progress, config, body,
                expected_identity = prepared_identity,
                prepared_config = prepared_config,
                scan_scope_root = game_root,
            )
            return payload

        check_cancel()
        progress("正在检测脚本状态", 5, stage="detect")
        status, message = detect_game_status(
            game_root, language, cancel_check=lambda: job.cancel_event.is_set(),
        )
        if status == "cancelled":
            raise asyncio.CancelledError()
        if status == "error":
            raise RuntimeError(message or "脚本检测失败")
        if status == "empty":
            raise RuntimeError(message or "没有可抽取的脚本")
        job.result["detect_status"] = status
        job.result["detect_message"] = message

        if status == "need_unpack":
            progress("正在解包 RPA", 15, stage="unpack")
            unpack = unpack_game(game_dir, direct=True, script_only=False, progress_callback=lambda m: progress(m, 20, stage="unpack"))
            check_cancel()
            if not unpack.get("success"):
                raise RuntimeError(unpack.get("message") or "解包失败")
            job.result["unpack"] = {k: unpack[k] for k in ("success", "method", "count", "archives_removed") if k in unpack}
            status, message = detect_game_status(
                game_root, language, cancel_check=lambda: job.cancel_event.is_set(),
            )
            if status == "cancelled":
                raise asyncio.CancelledError()

        if status == "need_decompile":
            progress("正在反编译脚本", 30, stage="decompile")
            decompiled = decompile_target(
                game_root,
                overwrite=False,
                use_unren=True,
                fallback_unren_options="2x",
                progress_callback=lambda m: progress(m, 35, stage="decompile"),
            )
            check_cancel()
            if not decompiled.get("success"):
                raise RuntimeError(decompiled.get("message") or "反编译失败")
            job.result["decompile"] = {
                "success": True,
                "method": decompiled.get("method"),
                "overwrite": False,
            }
            status, message = detect_game_status(
                game_root, language, cancel_check=lambda: job.cancel_event.is_set(),
            )
            if status == "cancelled":
                raise asyncio.CancelledError()

        check_cancel()
        if status != "ready":
            raise RuntimeError(message or "预处理后仍无可抽取脚本")
        progress("正在抽取文本", 45, stage="extract")

        def extract_progress(msg: str, pct: int) -> None:
            progress(msg, max(45, min(85, 45 + int(pct * 0.4))), stage="extract")

        in_place = bool(incremental and incremental_in_place_enabled(config))
        success, extract_message, result = extract_project_text(
            game_root,
            language,
            incremental=incremental,
            exe_path=exe_path,
            output_to_separate_folder=not in_place,
            in_place=in_place,
            progress_callback=extract_progress,
            cancel_check=lambda: job.cancel_event.is_set(),
        )
        if getattr(result, "cancelled", False) or job.cancel_event.is_set():
            raise asyncio.CancelledError()
        if not success:
            raise RuntimeError(extract_message or "文本抽取失败")

        # 与 Qt5 一致：抽取成功后才配置翻译路径并备份旧增量输出缓存，
        # 抽取失败或取消时不能挪走用户尚未应用的 <lang>_new 译文。
        # 原地合并已经写回 tl/<lang>，翻译输入必须是主目录，不能再指向 _new。
        check_cancel()
        progress("正在配置翻译路径", 90, stage="paths")
        use_incremental_paths = bool(incremental and not in_place)
        prepared = prepare_extraction_paths(
            config, game_root, language, incremental=use_incremental_paths,
        )

        # 把路径写回共享配置（仍锁定在快照项目）；不再二次备份增量缓存。
        with CacheManager.LOCK:
            live_config = request.app.state.config
            if _project_identity(live_config) != owner_identity:
                raise RuntimeError("项目或翻译路径已切换，本次路径配置未写入")
            configured = copy.deepcopy(live_config)
            if use_incremental_paths:
                configure_incremental_translation_paths(
                    configured, game_root, language, Path(prepared["incremental_dir"]),
                )
            else:
                configure_main_translation_paths(
                    configured, game_root, language, remember_run=True,
                )
            _persist_project_paths(live_config, configured)
            prepared_identity = _project_identity(live_config)
            prepared_config = copy.deepcopy(live_config)

        payload = {
            "project_key": project_key,
            "game_dir": game_dir,
            "project_root": game_root,
            "language": language,
            # 原地合并后译文走主目录，应用也按全量走；前端据此决定是否带 _new 路径。
            "incremental": bool(incremental and not in_place),
            "in_place": bool(incremental and in_place),
            "snapshot": getattr(result, "snapshot", None) if result is not None else None,
            "skipped_extraction": False,
            "detect_status": "ready",
            "message": extract_message,
            "stage": "ready",
            "tl_dir": prepared["main_tl_dir"],
            "output_dir": prepared["output_dir"],
            "incremental_dir": prepared["incremental_dir"],
            "main_output_dir": prepared["main_output_dir"],
            "preserved_cache": prepared["preserved_cache"],
            "input_folder": str(getattr(config, "input_folder", "") or ""),
            "output_folder": str(getattr(config, "output_folder", "") or ""),
            "extraction_success": True,
            "worker_active": True,
        }
        if result is not None:
            payload["incremental_dir"] = str(getattr(result, "incremental_dir", None) or prepared["incremental_dir"] or "")
            payload["tl_dir"] = str(getattr(result, "tl_dir", None) or prepared["main_tl_dir"])
            payload["snapshot"] = getattr(result, "snapshot", None)
        if incremental and in_place:
            payload["incremental_dir"] = None
            payload["input_folder"] = str(getattr(config, "input_folder", "") or payload.get("tl_dir") or "")
            payload["output_folder"] = str(getattr(config, "output_folder", "") or payload.get("main_output_dir") or "")

        # 抽取完成后准备词库：术语走 Agent，禁翻表独立扫描。
        # 整段包在 try 里：词库准备失败绝不能把已成功的抽取判成失败。
        payload["lexicon"] = _prepare_lexicon_safely(
            request, check_cancel, progress, config, body,
            expected_identity = prepared_identity,
            prepared_config = prepared_config,
            scan_scope_root = game_root,
        )
        return payload

    async def worker(_: Job) -> dict:
        try:
            check_cancel()
            future = loop.run_in_executor(None, compute)
            try:
                result = await asyncio.shield(future)
            except asyncio.CancelledError:
                job.cancel_event.set()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await asyncio.shield(future)
                raise
            check_cancel()
            job.result.update(result)
            manager.progress(job.id, done=100, total=100)
            return job.result
        except asyncio.CancelledError:
            if isinstance(job.result, dict):
                job.result["message"] = "任务已取消，未启动翻译"
                job.result["stage"] = "cancelled"
            raise
        except Exception as exc:
            if job.cancel_event.is_set():
                if isinstance(job.result, dict):
                    job.result["message"] = "任务已取消，未启动翻译"
                    job.result["stage"] = "cancelled"
                raise asyncio.CancelledError() from exc
            if isinstance(job.result, dict):
                job.result["message"] = str(exc)
                job.result["stage"] = "failed"
            raise
        finally:
            if isinstance(job.result, dict):
                job.result["worker_active"] = False
            engine.release_status(Engine.Status.TESTING)

    try:
        await manager.run(job.id, worker)
    except BaseException:
        if isinstance(job.result, dict):
            job.result["worker_active"] = False
        engine.release_status(Engine.Status.TESTING)
        raise
    return {"job": job.snapshot()}


@router.post("/apply")
async def apply(request: Request, body: ApplyBody) -> dict:
    """确认后应用译文；增量模式走合并+缓存迁移。"""
    if not body.confirm:
        raise HTTPException(status_code=400, detail="应用译文会覆盖游戏内文件，需要 confirm=true")
    with CacheManager.LOCK:
        live = request.app.state.config
        paths, language = _resolve_game_snapshot(live, body.game_dir, body.language)
        project_key = _ensure_project_key(body.project_key, paths)
        current_paths = RenpyProjectPaths.from_config(live)
        if current_paths is None or current_paths.project_key != project_key:
            raise HTTPException(status_code=409, detail="项目或语言已切换，请重新加载后再应用")
        config = copy.deepcopy(live)
    game_root = str(paths.project_root)
    incremental = bool(body.incremental)
    auto_merge_cleanup = (
        bool(getattr(config, "renpy_incremental_auto_merge_cleanup", True))
        if body.auto_merge_cleanup is None else bool(body.auto_merge_cleanup)
    )
    main_output = paths.translation_output_dir
    input_dir = paths.application_target_dir
    incremental_dir = paths.tl_root / f"{paths.language}_new"
    output_dir = main_output.parent / f"{paths.language}_new" if incremental else main_output
    expected_target = incremental_dir if incremental else input_dir
    # 删除与覆盖目标只能由项目身份派生；请求路径只用于检测页面快照是否过期。
    for supplied, expected in (
        (body.incremental_output, output_dir),
        (body.incremental_target, expected_target),
        (body.main_output, main_output),
        (None, input_dir),
    ):
        if expected.resolve() != expected or (supplied and Path(supplied).resolve() != expected):
            raise HTTPException(status_code=400, detail="应用路径与当前项目不一致，或目录包含符号链接")
    checked_paths = [str(output_dir)]
    skip_duplicate_merge = False
    fallback_note = ""
    if not output_dir.is_dir():
        main_tl = Path(input_dir) if input_dir is not None else paths.tl_language_dir
        if incremental:
            checked_paths = [str(output_dir), str(main_output), str(main_tl)]
            if _directory_has_rpy(main_output):
                LogManager.get().info(
                    "增量输出目录不存在，改用主翻译目录并校验应用："
                    f"{main_output}；已检查：{'；'.join(checked_paths)}"
                )
                incremental = False
                output_dir = main_output
                fallback_note = "增量输出目录不存在，已改用主翻译目录并校验应用"
            elif _directory_has_rpy(main_tl):
                LogManager.get().info(
                    "增量输出目录不存在，主翻译目录已有译文，跳过重复合并："
                    f"{main_tl}；已检查：{'；'.join(checked_paths)}"
                )
                skip_duplicate_merge = True
                fallback_note = "增量输出目录不存在，主 TL 已有译文，已跳过重复合并"
            else:
                raise HTTPException(
                    status_code=400,
                    detail="找不到翻译输出目录。已检查：" + "；".join(checked_paths),
                )
        else:
            raise HTTPException(
                status_code=400,
                detail="找不到翻译输出目录。已检查：" + "；".join(checked_paths),
            )
    engine = _acquire_engine()
    manager = request.app.state.jobs
    try:
        job = manager.create("onekey_apply", cooperative_cancel=True)
    except Exception:
        engine.release_status(Engine.Status.TESTING)
        raise
    job.result = {
        "project_key": project_key,
        "game_dir": str(paths.game_dir),
        "language": language,
        "incremental": incremental,
        "auto_merge_cleanup": auto_merge_cleanup,
        "message": "准备应用译文",
        "worker_active": True,
        "stage": "apply",
    }
    loop = asyncio.get_running_loop()

    def check_cancel() -> None:
        if job.cancel_event.is_set():
            raise asyncio.CancelledError()

    def publish(message: str, done: int | None = None) -> None:
        if isinstance(job.result, dict) and job.result.get("worker_active"):
            job.result["message"] = message
            manager.progress(job.id, done=done, total=100)

    def progress(message: str, percent: int = 0) -> None:
        # 应用中的合并、缓存迁移和路径恢复是一个收尾段，不能从回调中断事务。
        loop.call_soon_threadsafe(lambda: publish(message, done=percent))

    def compute() -> dict:
        check_cancel()
        if skip_duplicate_merge:
            return {
                "project_key": project_key,
                "message": fallback_note,
                "stage": "done",
                "incremental": True,
                "skipped_merge": True,
                "checked_paths": checked_paths,
                "payload": {},
                "worker_active": True,
            }
        extractor = UnifiedExtractor()
        if incremental:
            if input_dir is None:
                raise RuntimeError("增量应用缺少目标目录")
            ok, message, payload = apply_incremental_translation(
                extractor=extractor,
                config=config,
                game_dir=game_root,
                tl_name=language,
                output_dir=Path(output_dir),
                main_output=Path(main_output),
                incremental_dir=incremental_dir,
                progress_callback=progress,
                clean_duplicates=auto_merge_cleanup,
            )
        else:
            files = [
                path for path in Path(output_dir).rglob("*.rpy")
                if path.is_file()
            ]
            if not files:
                raise RuntimeError("输出目录中没有可应用的 .rpy 文件")
            if input_dir is None:
                raise RuntimeError("应用目标目录无效")
            ok, message, payload = apply_full_translation(
                config=config,
                output_files=files,
                output_dir=Path(output_dir),
                input_dir=Path(input_dir),
                project_root=game_root,
                project_language=language,
                progress_callback=progress,
            )
        if not ok:
            raise RuntimeError(message or "应用译文失败")
        # 同步配置到共享实例（仅当项目未切换）。
        with CacheManager.LOCK:
            live_config = request.app.state.config
            live_paths = RenpyProjectPaths.from_config(live_config)
            if live_paths is not None and live_paths.project_key == project_key:
                _persist_project_paths(live_config, config)
        done = {
            "project_key": project_key,
            "message": message if not fallback_note else f"{fallback_note}。{message}",
            "stage": "done",
            "incremental": incremental,
            "payload": payload or {},
            "worker_active": True,
        }
        if fallback_note:
            done["fallback"] = fallback_note
            done["checked_paths"] = checked_paths
        return done

    async def worker(_: Job) -> dict:
        try:
            check_cancel()
            future = loop.run_in_executor(None, compute)
            try:
                result = await asyncio.shield(future)
            except asyncio.CancelledError:
                job.cancel_event.set()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await asyncio.shield(future)
                raise
            job.result.update(result)
            manager.progress(job.id, done=100, total=100)
            return job.result
        except asyncio.CancelledError:
            if isinstance(job.result, dict):
                job.result["message"] = "任务已取消"
                job.result["stage"] = "cancelled"
            raise
        except Exception as exc:
            if job.cancel_event.is_set():
                if isinstance(job.result, dict):
                    job.result["message"] = "任务已取消"
                raise asyncio.CancelledError() from exc
            if isinstance(job.result, dict):
                job.result["message"] = str(exc)
                job.result["stage"] = "failed"
            raise
        finally:
            if isinstance(job.result, dict):
                job.result["worker_active"] = False
            engine.release_status(Engine.Status.TESTING)

    try:
        await manager.run(job.id, worker)
    except BaseException:
        if isinstance(job.result, dict):
            job.result["worker_active"] = False
        engine.release_status(Engine.Status.TESTING)
        raise
    return {"job": job.snapshot()}
