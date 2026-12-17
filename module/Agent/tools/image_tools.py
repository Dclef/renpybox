"""只读看图工具。不改文件，不启动游戏。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image

from module.Agent.AgentImage import ImageError, prepare_image_file
from module.Agent.types import ToolResult
from module.Config import Config
from module.Localizer.Localizer import Localizer
from module.Renpy.SceneContext import get_scanner

from .project_tools import _config, _not_set, _resolve_paths


ConfigLoader = Any
_LIST_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
_VIEW_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
_MAX_LISTED = 200


def _vision_disabled(config: Config) -> bool:
    """只有平台明确关闭图片输入才拒绝。缺省 None 与 True 都放行。"""

    try:
        platform_id = int(getattr(config, "agent_platform", -1))
    except (TypeError, ValueError):
        return False
    platforms = getattr(config, "platforms", None) or []
    if platform_id < 0 or platform_id >= len(platforms):
        return False
    platform = platforms[platform_id]
    return isinstance(platform, dict) and platform.get("vision") is False


def _safe_game_file(game_dir: Path, relative: str) -> Path | None:
    """与 SceneContextScanner._safe_path 相同：挡住 .. 和绝对路径。"""

    raw_path = str(relative or "").strip()
    if not raw_path or Path(raw_path).is_absolute():
        return None
    raw = raw_path.replace("\\", "/").lstrip("/")
    if not raw or ".." in raw.split("/"):
        return None
    root = game_dir.resolve()
    candidate = (game_dir / raw).resolve()
    if not candidate.is_relative_to(root):
        return None
    return candidate


def _relative_folder(folder: str) -> str | None:
    raw = str(folder or "").strip().replace("\\", "/")
    if not raw:
        return "gui"
    if raw.startswith("/") or Path(raw).is_absolute():
        return None
    parts = [part for part in raw.split("/") if part not in {"", "."}]
    if not parts or any(part == ".." for part in parts):
        return None
    return "/".join(parts)


def _header(path: Path) -> tuple[int, int, bool] | None:
    """只读文件头。不调用 load，避免把整张像素读进内存。"""

    try:
        with Image.open(path) as image:
            alpha = image.mode in {"RGBA", "LA", "PA"} or (
                image.mode == "P" and "transparency" in image.info
            )
            width, height = image.size
            return width, height, alpha
    except (OSError, ValueError, SyntaxError):
        return None


def list_project_images(
    folder: str = "",
    *,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    current = _config(config, config_loader)
    paths = _resolve_paths(current)
    if paths is None:
        return _not_set()
    relative = _relative_folder(folder)
    if relative is None:
        return ToolResult(
            False,
            Localizer.get().agent_tool_image_invalid_path,
            code="INVALID_PATH",
        )
    root = paths.game_dir.resolve()
    target = (paths.game_dir / relative).resolve()
    if not target.is_relative_to(root):
        return ToolResult(
            False,
            Localizer.get().agent_tool_image_invalid_path,
            code="INVALID_PATH",
        )
    found: list[dict[str, Any]] = []
    if target.is_dir():
        for path in target.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in _LIST_SUFFIXES:
                continue
            resolved = path.resolve()
            if not resolved.is_relative_to(root):
                continue
            header = _header(path)
            if header is None:
                continue
            width, height, alpha = header
            found.append({
                "path": resolved.relative_to(root).as_posix(),
                "width": width,
                "height": height,
                "alpha": alpha,
            })
    found.sort(key=lambda item: item["path"])
    total = len(found)
    localizer = Localizer.get()
    return ToolResult(
        True,
        localizer.agent_tool_image_listed.format(folder=relative, total=total),
        data={
            "folder": relative,
            "total": total,
            "images": found[:_MAX_LISTED],
            "truncated": total > _MAX_LISTED,
        },
    )


def view_image(
    path: str,
    *,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    current = _config(config, config_loader)
    paths = _resolve_paths(current)
    if paths is None:
        return _not_set()
    if _vision_disabled(current):
        return ToolResult(
            False,
            Localizer.get().agent_tool_vision_required,
            code="VISION_REQUIRED",
        )
    candidate = _safe_game_file(paths.game_dir, path)
    if candidate is None:
        return ToolResult(
            False,
            Localizer.get().agent_tool_image_invalid_path,
            code="INVALID_PATH",
        )
    if candidate.suffix.lower() not in _VIEW_SUFFIXES:
        return ToolResult(
            False,
            Localizer.get().agent_tool_image_unsupported,
            code="UNSUPPORTED_IMAGE",
        )
    if not candidate.is_file():
        return ToolResult(
            False,
            Localizer.get().agent_tool_image_not_found,
            code="IMAGE_NOT_FOUND",
        )
    try:
        image = prepare_image_file(candidate, name=candidate.name)
    except ImageError as exc:
        return ToolResult(False, str(exc), code=exc.code)
    relative = candidate.resolve().relative_to(paths.game_dir.resolve()).as_posix()
    localizer = Localizer.get()
    return ToolResult(
        True,
        localizer.agent_tool_image_viewed.format(
            path=relative,
            width=image.width,
            height=image.height,
        ),
        data={
            "path": relative,
            "width": image.width,
            "height": image.height,
            "original_width": image.original_width,
            "original_height": image.original_height,
            "note": localizer.agent_tool_image_whole_view_note,
        },
        images=[image],
    )


def view_scene(
    text: str,
    file: str,
    label: str = "",
    *,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """text 与 file 都必填，不能只给其中一个。

    TranslationIndex 的公开入口只有 take/peek(relative, src)，没有按原文反查
    file/line 的函数，所以不能从台词猜源脚本。text 用来在给定脚本里定位行，
    file 用来指出是哪一个源脚本。
    """

    current = _config(config, config_loader)
    paths = _resolve_paths(current)
    if paths is None:
        return _not_set()
    if _vision_disabled(current):
        return ToolResult(
            False,
            Localizer.get().agent_tool_vision_required,
            code="VISION_REQUIRED",
        )
    source = str(text or "").strip()
    relative = str(file or "").strip()
    if not source:
        return ToolResult(
            False,
            Localizer.get().agent_tool_image_text_required,
            code="TEXT_REQUIRED",
        )
    if not relative:
        return ToolResult(
            False,
            Localizer.get().agent_tool_image_file_required,
            code="FILE_REQUIRED",
        )
    candidate = _safe_game_file(paths.game_dir, relative)
    if candidate is None:
        return ToolResult(
            False,
            Localizer.get().agent_tool_image_invalid_path,
            code="INVALID_PATH",
        )
    game_relative = candidate.resolve().relative_to(paths.game_dir.resolve()).as_posix()
    chosen_label = str(label or "")
    line = get_scanner(paths.game_dir).locate_line(game_relative, source, chosen_label)
    source_data = {"file": game_relative, "line": line, "label": chosen_label}
    if line <= 0:
        return ToolResult(
            False,
            Localizer.get().agent_tool_image_line_not_found,
            code="LINE_NOT_FOUND",
            data={"source": source_data, "background_image": None},
        )
    stage = get_scanner(paths.game_dir).stage_at(game_relative, line)
    source_data["line"] = line
    if stage.reason:
        return ToolResult(
            False,
            stage.reason,
            code="STAGE_UNAVAILABLE",
            data={
                "source": source_data,
                "stage": stage.as_dict(),
                "background_image": None,
            },
        )
    localizer = Localizer.get()
    background = stage.background.relative if stage.background is not None else ""
    images = []
    background_image = None
    background_path = _safe_game_file(paths.game_dir, background) if background else None
    if background_path is not None and background_path.is_file():
        try:
            images.append(prepare_image_file(background_path, name=background_path.name))
        except ImageError as exc:
            return ToolResult(
                False,
                str(exc),
                code=exc.code,
                data={
                    "source": source_data,
                    "stage": stage.as_dict(),
                    "background_image": None,
                },
            )
        background_image = background_path.resolve().relative_to(paths.game_dir.resolve()).as_posix()
    return ToolResult(
        True,
        localizer.agent_tool_image_scene_restored.format(file=game_relative, line=line),
        data={
            "source": source_data,
            "stage": stage.as_dict(),
            "background_image": background_image,
            "note": localizer.agent_tool_image_whole_view_note,
        },
        images=images,
    )
