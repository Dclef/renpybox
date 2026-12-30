"""Ren'Py SDK 统一路由：状态检测、自动扫描、项目 Lint、试玩启动与新建骨架。"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from module.Cache.CacheManager import CacheManager
from module.Renpy.ProjectPaths import RenpyProjectPaths
from module.Renpy.SdkService import RenpySdkService
from module.Tool.ErrorRepairer import ErrorRepairer

router = APIRouter(prefix="/api/sdk", tags=["sdk"])


class SdkDetectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sdk_path: str = ""
    save_to_config: bool = False


class SdkLintBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_path: str = ""
    sdk_path: str = ""
    prefer_sdk: bool = False
    timeout: float = Field(default=300.0, ge=5.0, le=3600.0)


class SdkLaunchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_path: str = ""
    sdk_path: str = ""
    prefer_sdk: bool = True
    warp: str = ""
    language: str = ""


class SdkScaffoldBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_dir: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=120)
    language: str = "chinese"
    width: int = Field(default=1920, ge=320, le=7680)
    height: int = Field(default=1080, ge=240, le=4320)
    accent_color: str = "#6ea8fe"
    overwrite: bool = False


def _configured_sdk_path(request: Request, explicit: str = "") -> str:
    chosen = str(explicit or "").strip()
    if chosen:
        return chosen
    with CacheManager.LOCK:
        return str(getattr(request.app.state.config, "renpy_sdk_path", "") or "").strip()


def _resolve_project_path(request: Request, explicit: str = "") -> Path:
    chosen = str(explicit or "").strip()
    if chosen:
        path = Path(chosen).expanduser().resolve()
        if not path.exists():
            raise HTTPException(status_code=400, detail=f"项目路径不存在: {path}")
        return path
    with CacheManager.LOCK:
        paths = RenpyProjectPaths.from_config(request.app.state.config)
    if paths is None or not paths.project_root.exists():
        raise HTTPException(status_code=409, detail="请先打开或指定一个有效的 Ren'Py 项目目录")
    return paths.project_root


@router.get("/status")
def read_sdk_status(request: Request, sdk_path: str = "", project_path: str = "") -> dict[str, Any]:
    """返回当前已配置的 Ren'Py SDK 状态及当前项目可用运行时。"""
    configured = _configured_sdk_path(request, sdk_path)
    sdk_info = RenpySdkService.inspect_sdk(configured)
    runtime_dict: dict[str, Any] | None = None
    target = str(project_path or "").strip()
    if not target:
        with CacheManager.LOCK:
            paths = RenpyProjectPaths.from_config(request.app.state.config)
        if paths is not None and paths.project_root.exists():
            target = str(paths.project_root)
    if target:
        runtime_dict = RenpySdkService.resolve_runtime(
            target,
            sdk_root=configured or None,
        ).as_dict()
    return {
        "ok": True,
        "sdk_path": configured,
        "sdk": sdk_info.as_dict(),
        "runtime": runtime_dict,
    }


@router.post("/detect")
def detect_sdk(request: Request, body: SdkDetectBody) -> dict[str, Any]:
    """校验指定 SDK 路径或自动扫描本机可用的 Ren'Py SDK。"""
    explicit = str(body.sdk_path or "").strip()
    if explicit:
        info = RenpySdkService.inspect_sdk(explicit)
    else:
        configured = _configured_sdk_path(request)
        info = RenpySdkService.auto_detect_sdk([configured] if configured else ())
        if info is None:
            return {
                "ok": False,
                "found": False,
                "sdk": RenpySdkService.inspect_sdk("").as_dict(),
            }

    if body.save_to_config and info.valid:
        with CacheManager.LOCK:
            config = request.app.state.config
            config.renpy_sdk_path = str(info.sdk_root)
            config.save()

    return {
        "ok": info.valid,
        "found": info.valid,
        "sdk": info.as_dict(),
    }


@router.post("/lint")
async def run_sdk_lint(request: Request, body: SdkLintBody) -> dict[str, Any]:
    """使用游戏运行时或配置的 Ren'Py SDK 执行语法与资源 Lint 检查。"""
    project_path = _resolve_project_path(request, body.project_path)
    sdk_path = _configured_sdk_path(request, body.sdk_path)
    result = await asyncio.to_thread(
        RenpySdkService.run_lint,
        project_path,
        sdk_root=sdk_path or None,
        prefer_sdk=body.prefer_sdk,
        timeout=body.timeout,
    )
    parsed = ErrorRepairer().parse_lint_errors(result.output) if result.output else []
    return {
        "ok": result.ok,
        "returncode": result.returncode,
        "timed_out": result.timed_out,
        "runtime_source": result.runtime_source,
        "error": result.error,
        "output": result.output,
        "issues": parsed,
        "issue_count": len(parsed),
    }


@router.post("/launch")
def launch_renpy_project(request: Request, body: SdkLaunchBody) -> dict[str, Any]:
    """非阻塞启动 Ren'Py 项目试玩（支持指定跳转位置和语言）。"""
    project_path = _resolve_project_path(request, body.project_path)
    sdk_path = _configured_sdk_path(request, body.sdk_path)
    try:
        return RenpySdkService.launch_project(
            project_path,
            sdk_root=sdk_path or None,
            prefer_sdk=body.prefer_sdk,
            warp=body.warp or None,
            language=body.language or None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/scaffold")
def scaffold_renpy_project(body: SdkScaffoldBody) -> dict[str, Any]:
    """创建最小可运行的 Ren'Py 8 项目骨架，供游戏制作工作流起步。"""
    try:
        return RenpySdkService.create_project_scaffold(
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
