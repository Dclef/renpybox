"""Ren'Py 游戏创作工作台路由（/api/studio）。

封装源码工程总览、脚本读写增删、角色声明维护、素材导入与新建并自动绑定工程，
与 ``/api/sdk``（试玩 / Lint）和 ``/api/story-blueprint``（剧情蓝图）无缝衔接。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from api.routes.story_blueprint import invalidate_scan_cache
from module.Cache.CacheManager import CacheManager
from module.Project.ProjectStore import ProjectStore, ensure_output_folder, resolve_target_language
from module.Renpy.ProjectPaths import RenpyProjectPaths
from module.Renpy.SdkService import RenpySdkService
from module.Renpy.StudioService import (
    StudioConflictError,
    StudioPathError,
    StudioService,
)

router = APIRouter(prefix="/api/studio", tags=["studio"])


class StudioSaveScriptBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=300)
    content: str
    expected_mtime: float | None = None


class StudioCreateScriptBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=300)
    template: Literal["chapter", "characters", "blank"] = "chapter"
    label_name: str = ""


class StudioDeleteScriptBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=300)


class StudioUpsertCharacterBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    var_name: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=120)
    color: str = "#6ea8fe"
    image_tag: str = ""
    file_path: str = "characters.rpy"


class StudioImportAssetBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_path: str = Field(min_length=1)
    category: Literal["images", "audio", "fonts"]
    target_name: str = ""
    overwrite: bool = False


class StudioScaffoldBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_dir: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=120)
    language: str = "chinese"
    width: int = Field(default=1920, ge=320, le=7680)
    height: int = Field(default=1080, ge=240, le=4320)
    accent_color: str = "#6ea8fe"
    overwrite: bool = False
    bind_project: bool = True


def _require_project(request: Request) -> tuple[RenpyProjectPaths, str]:
    with CacheManager.LOCK:
        config = request.app.state.config
        paths = RenpyProjectPaths.from_config(config)
        sdk_path = str(getattr(config, "renpy_sdk_path", "") or "").strip()
    if paths is None or not paths.game_dir.is_dir():
        raise HTTPException(status_code=409, detail="请先新建或打开一个有效的 Ren'Py 工程目录")
    return paths, sdk_path


@router.get("/overview")
def read_studio_overview(request: Request) -> dict[str, Any]:
    """返回当前工程的创作工作台总览：脚本树、角色列表、素材清单与 SDK 状态。"""
    with CacheManager.LOCK:
        config = request.app.state.config
        paths = RenpyProjectPaths.from_config(config)
        sdk_path = str(getattr(config, "renpy_sdk_path", "") or "").strip()

    sdk_info = RenpySdkService.inspect_sdk(sdk_path)
    if paths is None or not paths.game_dir.is_dir():
        return {
            "ok": True,
            "bound": False,
            "project": None,
            "sdk_path": sdk_path,
            "sdk": sdk_info.as_dict(),
            "runtime": None,
            "scripts": [],
            "characters": [],
            "assets": {"images": [], "audio": [], "fonts": []},
        }

    runtime = RenpySdkService.resolve_runtime(paths.project_root, sdk_root=sdk_path or None)
    scripts = StudioService.list_scripts(paths.game_dir)
    characters = StudioService.list_characters(paths.game_dir)
    assets = StudioService.list_assets(paths.game_dir)
    return {
        "ok": True,
        "bound": True,
        "project": {
            "project_key": paths.project_key,
            "project_root": str(paths.project_root),
            "game_dir": str(paths.game_dir),
            "tl_dir": str(paths.tl_language_dir),
            "language": paths.language,
            "name": paths.project_root.name,
        },
        "sdk_path": sdk_path,
        "sdk": sdk_info.as_dict(),
        "runtime": runtime.as_dict(),
        "scripts": scripts,
        "characters": characters,
        "assets": assets,
    }


@router.get("/script")
def read_studio_script(
    request: Request,
    path: str = Query(min_length=1, max_length=300),
) -> dict[str, Any]:
    paths, _ = _require_project(request)
    try:
        return StudioService.read_script(paths.game_dir, path)
    except StudioPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/script")
def save_studio_script(request: Request, body: StudioSaveScriptBody) -> dict[str, Any]:
    paths, _ = _require_project(request)
    try:
        result = StudioService.save_script(
            paths.game_dir,
            body.path,
            body.content,
            expected_mtime=body.expected_mtime,
        )
    except StudioPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except StudioConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    invalidate_scan_cache()
    return result


@router.post("/script")
def create_studio_script(request: Request, body: StudioCreateScriptBody) -> dict[str, Any]:
    paths, _ = _require_project(request)
    try:
        result = StudioService.create_script(
            paths.game_dir,
            body.path,
            template=body.template,
            label_name=body.label_name,
        )
    except StudioPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except StudioConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    invalidate_scan_cache()
    return result


@router.post("/script/delete")
def delete_studio_script(request: Request, body: StudioDeleteScriptBody) -> dict[str, Any]:
    paths, _ = _require_project(request)
    try:
        result = StudioService.delete_script(paths.game_dir, body.path)
    except StudioPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    invalidate_scan_cache()
    return result


@router.post("/characters")
def upsert_studio_character(request: Request, body: StudioUpsertCharacterBody) -> dict[str, Any]:
    paths, _ = _require_project(request)
    try:
        result = StudioService.upsert_character(
            paths.game_dir,
            var_name=body.var_name,
            display_name=body.display_name,
            color=body.color,
            image_tag=body.image_tag,
            file_path=body.file_path,
        )
    except StudioPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    invalidate_scan_cache()
    return result


@router.post("/assets/import")
def import_studio_asset(request: Request, body: StudioImportAssetBody) -> dict[str, Any]:
    paths, _ = _require_project(request)
    try:
        return StudioService.import_asset(
            paths.game_dir,
            source_path=body.source_path,
            category=body.category,
            target_name=body.target_name,
            overwrite=body.overwrite,
        )
    except StudioPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except StudioConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/scaffold")
def create_studio_project(request: Request, body: StudioScaffoldBody) -> dict[str, Any]:
    """创建 Ren'Py 8 工程骨架，并按需立即绑定为当前活动工程。"""
    try:
        created = RenpySdkService.create_project_scaffold(
            body.target_dir,
            title=body.title,
            language=body.language,
            width=body.width,
            height=body.height,
            accent_color=body.accent_color,
            overwrite=body.overwrite,
        )
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # 补充默认 characters.rpy 方便角色面板立即使用
    game_dir = Path(created["game_dir"])
    if not (game_dir / "characters.rpy").exists():
        StudioService.upsert_character(
            game_dir,
            var_name="guide",
            display_name="向导",
            color=body.accent_color,
            file_path="characters.rpy",
        )

    bound = False
    if body.bind_project:
        paths = RenpyProjectPaths.from_path(created["project_root"], body.language)
        if paths is not None:
            with CacheManager.LOCK:
                config = request.app.state.config
                ProjectStore.get().apply_resolved(
                    config,
                    paths,
                    mutate=lambda cfg: setattr(cfg, "target_language", resolve_target_language(cfg, paths)),
                    persist=True,
                )
            ensure_output_folder(paths)
            bound = True

    invalidate_scan_cache()
    return {**created, "bound": bound}
