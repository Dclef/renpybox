"""tl/<lang> 的 zip 快照与回档。

快照放在 ``<project_root>/RenpyBox_Translation/.backups/``。
目录不存在或没有任何文件时 ``create_snapshot`` 返回 None，不视为失败。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import threading
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from module.Renpy.ProjectPaths import RenpyProjectPaths

META_NAME = ".renpybox_snapshot.json"
AGENT_EDIT_REASON = "agent_edit"
_BACKUP_PARTS = ("RenpyBox_Translation", ".backups")
_UNSAFE_CHARS = set('<>:"/\\|?*')
_REASON_RE = re.compile(r"[^A-Za-z0-9_-]+")
_SEQUENCE = 0
_ISSUED_STEMS: set[tuple[str, str]] = set()
_ALLOCATE_LOCK = threading.Lock()
# 默认 ZIP_DEFLATED 级别是 6。级别 3 能明显缩短打包时间，体积增幅仍控制在约 10% 内。
_ZIP_COMPRESSLEVEL = 3
ProgressCallback = Callable[[str, int, int], None]


class TlBackupError(RuntimeError):
    """快照或回档无法安全完成。调用方应中止对 tl 的写入。"""


def create_snapshot(
    project_root: str | Path,
    language: str,
    reason: str,
    keep: int = 10,
) -> dict[str, Any] | None:
    """把当前 ``tl/<language>`` 打成 zip。空目录返回 None。"""
    root = _resolve_project_root(project_root)
    lang = _safe_language(language)
    safe_reason = _safe_reason(reason)
    tl_dir = _tl_dir(root, lang)
    files = _list_tl_files(tl_dir)
    if not files:
        return None

    backup_dir = _backup_dir(root)
    backup_dir.mkdir(parents=True, exist_ok=True)
    _assert_within(root, backup_dir)

    created, sequence = _next_stamp()
    destination = _allocate_zip_path(backup_dir, lang, safe_reason, created)
    _assert_within(backup_dir, destination)
    snapshot_id = destination.stem
    total_bytes = 0
    for path in files:
        total_bytes += path.stat().st_size
    meta = {
        "snapshot_id": snapshot_id,
        "language": lang,
        "reason": safe_reason,
        "created_at": created.isoformat(timespec="microseconds"),
        "file_count": len(files),
        "total_bytes": total_bytes,
        "sequence": sequence,
    }
    partial = destination.with_name(destination.name + ".partial")
    try:
        with zipfile.ZipFile(
            partial,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=_ZIP_COMPRESSLEVEL,
        ) as archive:
            for path in files:
                relative = path.relative_to(tl_dir).as_posix()
                _validate_member(relative)
                archive.write(path, relative)
            archive.writestr(META_NAME, json.dumps(meta, ensure_ascii=False, indent=2))
        partial.replace(destination)
    except Exception as exc:
        partial.unlink(missing_ok=True)
        if destination.exists() and destination.stat().st_size == 0:
            destination.unlink(missing_ok=True)
        raise TlBackupError(f"写入快照失败：{exc}") from exc

    _log(f"已创建翻译快照 {snapshot_id}（{meta['file_count']} 个文件）")
    prune_snapshots(root, lang, keep=max(1, int(keep)), reason=safe_reason)
    stored = _read_meta(destination)
    stored["path"] = str(destination)
    return stored


def list_snapshots(
    project_root: str | Path,
    language: str | None = None,
) -> list[dict[str, Any]]:
    """按创建时间倒序列出快照。``language`` 为空时返回全部语言。"""
    root = _resolve_project_root(project_root)
    lang = _safe_language(language) if language else ""
    directory = _backup_dir(root)
    if not directory.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for path in directory.glob("*.zip"):
        if not path.is_file():
            continue
        try:
            resolved = path.resolve()
            _assert_within(directory, resolved)
            meta = _read_meta(resolved)
        except (OSError, TlBackupError, zipfile.BadZipFile, json.JSONDecodeError, ValueError):
            continue
        item_lang = str(meta.get("language") or "")
        if lang and item_lang.casefold() != lang.casefold():
            continue
        meta["path"] = str(resolved)
        items.append(meta)
    items.sort(
        key=lambda item: (
            str(item.get("created_at") or ""),
            int(item.get("sequence") or 0),
            str(item.get("snapshot_id") or ""),
        ),
        reverse=True,
    )
    return items


def restore_snapshot(
    project_root: str | Path,
    language: str,
    snapshot_id: str,
    progress: ProgressCallback | None = None,
) -> dict[str, Any]:
    """回档前先对当前 tl 打 ``pre_restore`` 快照，再清空并恢复。"""
    root = _resolve_project_root(project_root)
    requested = str(language or "").strip()
    lang = _safe_language(requested) if requested else ""
    snap_id = _safe_snapshot_id(snapshot_id)
    directory = _backup_dir(root)
    zip_path = _assert_within(directory, (directory / f"{snap_id}.zip").resolve())
    if not zip_path.is_file():
        raise TlBackupError(f"找不到快照：{snap_id}")

    meta = _read_meta(zip_path)
    meta_lang = _safe_language(str(meta.get("language") or ""))
    if lang and meta_lang.casefold() != lang.casefold():
        raise TlBackupError(f"快照语言是 {meta_lang}，与请求的 {lang} 不一致")
    lang = meta_lang
    tl_dir = _tl_dir(root, lang)
    _validate_zip(zip_path, tl_dir)
    total_files = max(0, int(meta.get("file_count") or 0))

    # 先复制 zip。pre_restore 的清理可能删掉正要回档的那一份。
    temp_copy = _copy_zip(zip_path)
    try:
        _validate_zip(Path(temp_copy), tl_dir)
        _notify_progress(progress, "正在创建回档前快照", 0, total_files)
        try:
            pre = create_snapshot(root, lang, "pre_restore", keep=10)
        except TlBackupError:
            raise
        except Exception as exc:
            raise TlBackupError(f"回档前快照失败，已中止恢复：{exc}") from exc
        staging = tl_dir.parent / f".{lang}.restore-staging"
        backup_old = tl_dir.parent / f".{lang}.restore-old"
        pre_id = ""
        if isinstance(pre, dict):
            pre_id = str(pre.get("snapshot_id") or "")
        pre_note = f"pre_restore 快照 {pre_id}" if pre_id else "pre_restore 快照未知"
        if staging.exists():
            shutil.rmtree(staging)
        if backup_old.exists():
            shutil.rmtree(backup_old)
        staging.mkdir(parents=True, exist_ok=False)
        moved_old = False
        try:
            file_count = _extract_zip(Path(temp_copy), staging, progress=progress, total=total_files)
            if tl_dir.exists():
                tl_dir.rename(backup_old)
                moved_old = True
            try:
                staging.rename(tl_dir)
            except Exception:
                if moved_old and backup_old.exists() and not tl_dir.exists():
                    backup_old.rename(tl_dir)
                    moved_old = False
                raise
            if backup_old.exists():
                shutil.rmtree(backup_old, ignore_errors=True)
                moved_old = False
        except Exception as exc:
            shutil.rmtree(staging, ignore_errors=True)
            if not tl_dir.exists() and backup_old.exists():
                try:
                    backup_old.rename(tl_dir)
                except Exception:
                    pass
            raise TlBackupError(f"回档写入失败，当前译文未替换完成（{pre_note}）：{exc}") from exc
    finally:
        Path(temp_copy).unlink(missing_ok=True)

    _notify_progress(progress, f"正在恢复 {file_count}/{file_count} 个文件", file_count, file_count)
    _log(f"已回档翻译快照 {snap_id}（{file_count} 个文件）")
    return {
        "restored_id": snap_id,
        "pre_restore_snapshot": pre,
        "file_count": file_count,
    }


def prune_snapshots(
    project_root: str | Path,
    language: str,
    keep: int = 10,
    reason: str | None = None,
) -> list[str]:
    """删除同一语言超出 ``keep`` 份的最旧快照，返回被删除的 snapshot_id。

    传 ``reason`` 时，``agent_edit`` 与其它原因分开计数，Agent 的频繁修改不会挤掉抽取、合并、回档前的快照。
    """
    lang = _safe_language(language)
    retain = max(0, int(keep))
    items = list_snapshots(project_root, lang)
    if reason is not None:
        is_agent = _safe_reason(reason) == AGENT_EDIT_REASON
        items = [item for item in items if (str(item.get("reason") or "") == AGENT_EDIT_REASON) == is_agent]
    removed: list[str] = []
    for item in items[retain:]:
        path = Path(str(item.get("path") or ""))
        try:
            if path.is_file():
                path.unlink()
                removed.append(str(item.get("snapshot_id") or path.stem))
        except OSError as exc:
            raise TlBackupError(f"清理旧快照失败：{path.name}：{exc}") from exc
    return removed


class TlBackupService:
    """与模块函数相同的入口，便于按类调用。"""

    create_snapshot = staticmethod(create_snapshot)
    list_snapshots = staticmethod(list_snapshots)
    restore_snapshot = staticmethod(restore_snapshot)
    prune_snapshots = staticmethod(prune_snapshots)


def _next_stamp() -> tuple[datetime, int]:
    global _SEQUENCE
    _SEQUENCE += 1
    return datetime.now(timezone.utc), _SEQUENCE


def _resolve_project_root(project_root: str | Path) -> Path:
    text = str(project_root or "").strip()
    if not text or "\x00" in text:
        raise TlBackupError("项目根目录无效")
    path = Path(text).expanduser()
    try:
        resolved = path.resolve()
    except OSError as exc:
        raise TlBackupError(f"项目根目录无法解析：{exc}") from exc
    if not resolved.is_dir():
        raise TlBackupError(f"项目根目录不存在：{resolved}")
    return resolved


def _safe_language(language: str) -> str:
    text = str(language or "").strip()
    if text in {"", ".", ".."} or text != Path(text).name:
        raise TlBackupError(f"语言目录名非法：{language}")
    if text.endswith((".", " ")) or any(ord(char) < 32 or char in _UNSAFE_CHARS for char in text):
        raise TlBackupError(f"语言目录名非法：{language}")
    return text


def _safe_reason(reason: str) -> str:
    cleaned = _REASON_RE.sub("_", str(reason or "").strip()).strip("_")
    if not cleaned:
        cleaned = "snapshot"
    return cleaned[:48]


def _safe_snapshot_id(snapshot_id: str) -> str:
    text = str(snapshot_id or "").strip()
    if (
        not text
        or text in {".", ".."}
        or text != Path(text).name
        or text.lower().endswith(".zip")
        or ".." in text
        or any(ord(char) < 32 or char in _UNSAFE_CHARS for char in text)
    ):
        raise TlBackupError(f"快照编号非法：{snapshot_id}")
    return text


def _backup_dir(project_root: Path) -> Path:
    directory = project_root.joinpath(*_BACKUP_PARTS)
    try:
        resolved = directory.resolve()
    except OSError as exc:
        raise TlBackupError(f"备份目录无法解析：{exc}") from exc
    _assert_within(project_root, resolved)
    return resolved


def _tl_dir(project_root: Path, language: str) -> Path:
    paths = RenpyProjectPaths.from_path(project_root, language)
    if paths is None:
        raise TlBackupError("无法解析项目翻译目录")
    if paths.language.casefold() != language.casefold():
        raise TlBackupError("语言目录与请求不一致")
    try:
        target = paths.tl_language_dir.resolve()
    except OSError as exc:
        raise TlBackupError(f"翻译目录无法解析：{exc}") from exc
    _assert_within(project_root, target)
    if target.name.casefold() != language.casefold():
        raise TlBackupError("翻译目录越界或语言不匹配")
    return target


def _assert_within(root: Path, target: Path) -> Path:
    root_norm = os.path.normcase(os.path.abspath(root))
    target_norm = os.path.normcase(os.path.abspath(target))
    try:
        if os.path.commonpath([root_norm, target_norm]) != root_norm:
            raise TlBackupError(f"路径越界：{target}")
    except ValueError as exc:
        raise TlBackupError(f"路径越界：{target}") from exc
    return target


def _list_tl_files(tl_dir: Path) -> list[Path]:
    if not tl_dir.is_dir():
        return []
    files: list[Path] = []
    for path in tl_dir.rglob("*"):
        if not path.is_file():
            continue
        try:
            resolved = path.resolve()
        except OSError as exc:
            raise TlBackupError(f"无法读取译文文件：{path}：{exc}") from exc
        _assert_within(tl_dir, resolved)
        files.append(resolved)
    files.sort(key=lambda item: item.relative_to(tl_dir).as_posix())
    return files


def _allocate_zip_path(directory: Path, language: str, reason: str, now: datetime) -> Path:
    """同秒冲突追加毫秒或短序号。已清理的旧文件名也不会被重新占用。"""
    stamp = now.strftime("%Y%m%d-%H%M%S")
    base = f"{language}-{stamp}-{reason}"
    directory_key = os.path.normcase(os.path.abspath(directory))

    def claim(stem: str) -> Path | None:
        if (directory_key, stem) in _ISSUED_STEMS or (directory / f"{stem}.zip").exists():
            _ISSUED_STEMS.add((directory_key, stem))
            return None
        _ISSUED_STEMS.add((directory_key, stem))
        return directory / f"{stem}.zip"

    with _ALLOCATE_LOCK:
        chosen = claim(base)
        if chosen is not None:
            return chosen
        milli = f"{now.microsecond // 1000:03d}"
        chosen = claim(f"{base}-{milli}")
        index = 1
        while chosen is None:
            chosen = claim(f"{base}-{milli}-{index}")
            index += 1
            if index > 1000:
                raise TlBackupError("同一秒内快照文件名冲突过多")
        return chosen


def _validate_member(name: str) -> str:
    raw = str(name or "").replace("\\", "/")
    if not raw or raw.startswith("/") or re.match(r"^[A-Za-z]:", raw) or "\x00" in raw:
        raise TlBackupError(f"快照包含非法路径：{name}")
    pure = PurePosixPath(raw)
    if pure.is_absolute() or any(part in {"", ".", ".."} for part in pure.parts):
        raise TlBackupError(f"快照包含非法路径：{name}")
    return pure.as_posix()


def _member_stays_inside(tl_dir: Path, relative: str, original: str) -> None:
    """按词法确认解压目标仍在 tl/<lang> 内，不要求目录已经存在。"""
    lexical = os.path.normcase(os.path.abspath(tl_dir / Path(relative)))
    root_norm = os.path.normcase(os.path.abspath(tl_dir))
    try:
        if os.path.commonpath([root_norm, lexical]) != root_norm:
            raise TlBackupError(f"快照路径越界：{original}")
    except ValueError as exc:
        raise TlBackupError(f"快照路径越界：{original}") from exc


def _validate_zip(zip_path: Path, tl_dir: Path) -> None:
    try:
        archive = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as exc:
        raise TlBackupError(f"快照压缩包损坏：{exc}") from exc
    with archive:
        for info in archive.infolist():
            raw_name = str(info.filename)
            if raw_name.endswith("/"):
                relative = _validate_member(raw_name.rstrip("/"))
            else:
                relative = _validate_member(raw_name)
            if PurePosixPath(relative).name == META_NAME and "/" not in relative:
                continue
            _member_stays_inside(tl_dir, relative, raw_name)


def _notify_progress(progress: ProgressCallback | None, message: str, done: int, total: int) -> None:
    if progress is None:
        return
    try:
        progress(message, int(done), int(total))
    except Exception:
        return


def _extract_zip(
    zip_path: Path,
    destination: Path,
    progress: ProgressCallback | None = None,
    total: int = 0,
) -> int:
    """解压到已存在的空目录，跳过元数据文件。返回写入的文件数。"""
    count = 0
    planned = max(0, int(total or 0))
    with zipfile.ZipFile(zip_path) as archive:
        members = archive.infolist()
        if planned <= 0:
            planned = 0
            for info in members:
                if str(info.filename).endswith("/"):
                    continue
                relative = _validate_member(info.filename)
                if PurePosixPath(relative).name == META_NAME and "/" not in relative:
                    continue
                planned += 1
        for info in members:
            if str(info.filename).endswith("/"):
                relative = _validate_member(str(info.filename).rstrip("/"))
                if PurePosixPath(relative).name == META_NAME and "/" not in relative:
                    continue
                target = (destination / Path(relative)).resolve()
                _assert_within(destination, target)
                target.mkdir(parents=True, exist_ok=True)
                continue
            relative = _validate_member(info.filename)
            if PurePosixPath(relative).name == META_NAME and "/" not in relative:
                continue
            target = (destination / Path(relative)).resolve()
            _assert_within(destination, target)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info, "r") as source, target.open("wb") as handle:
                shutil.copyfileobj(source, handle)
            count += 1
            shown_total = planned or count
            _notify_progress(progress, f"正在恢复 {count}/{shown_total} 个文件", count, shown_total)
    return count


def _copy_zip(zip_path: Path) -> str:
    handle = tempfile.NamedTemporaryFile(prefix="renpybox-snapshot-", suffix=".zip", delete=False)
    handle.close()
    try:
        shutil.copyfile(zip_path, handle.name)
    except Exception as exc:
        Path(handle.name).unlink(missing_ok=True)
        raise TlBackupError(f"复制快照失败：{exc}") from exc
    return handle.name


def _read_meta(zip_path: Path) -> dict[str, Any]:
    with zipfile.ZipFile(zip_path) as archive:
        try:
            payload = archive.read(META_NAME)
        except KeyError as exc:
            raise TlBackupError(f"快照缺少元数据：{zip_path.name}") from exc
    data = json.loads(payload.decode("utf-8"))
    if not isinstance(data, dict):
        raise TlBackupError(f"快照元数据无效：{zip_path.name}")
    required = ("snapshot_id", "language", "reason", "created_at", "file_count", "total_bytes")
    missing = [key for key in required if key not in data]
    if missing:
        raise TlBackupError(f"快照元数据不完整：{', '.join(missing)}")
    data["file_count"] = int(data["file_count"])
    data["total_bytes"] = int(data["total_bytes"])
    data["snapshot_id"] = str(data["snapshot_id"])
    data["language"] = str(data["language"])
    data["reason"] = str(data["reason"])
    data["created_at"] = str(data["created_at"])
    return data


def _log(message: str) -> None:
    try:
        from base.LogManager import LogManager

        LogManager.get().info(message)
    except Exception:
        return
