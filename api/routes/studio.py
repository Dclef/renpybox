"""Ren'Py 游戏创作工作台路由（/api/studio）。

封装源码工程总览、脚本读写增删、角色声明维护、素材导入与新建并自动绑定工程，
与 ``/api/sdk``（试玩 / Lint）和 ``/api/story-blueprint``（剧情蓝图）无缝衔接。
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from api.jobs import Job
from api.routes.story_blueprint import invalidate_scan_cache
from module.Cache.CacheManager import CacheManager
from module.Extract.UnifiedExtractor import UnifiedExtractor
from module.Project.ProjectStore import ProjectStore, ensure_output_folder, resolve_target_language
from module.Renpy.ProjectPaths import RenpyProjectPaths
from module.Renpy.SdkService import RenpySdkService
from module.Renpy.StudioAiService import (
    AssistMode,
    StudioAiError,
    StudioAiService,
    list_llm_platforms,
)
from module.Renpy.StudioService import (
    ASSET_EXTENSIONS,
    StudioConflictError,
    StudioPathError,
    StudioService,
    resolve_safe_game_path,
)
from module.Tool.ErrorRepairer import ErrorRepairer

router = APIRouter(prefix="/api/studio", tags=["studio"])

MAX_RECENT_PROJECTS = 8
_STUDIO_ASSET_EXTENSIONS = frozenset().union(*ASSET_EXTENSIONS.values())


class StudioOpenProjectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_path: str = Field(min_length=1)


class StudioPlayBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    warp: str = ""
    language: str = ""
    prefer_sdk: bool = True


class StudioLintBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prefer_sdk: bool = True
    timeout: float = Field(default=300.0, ge=5.0, le=3600.0)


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


class StudioAiAssistBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: AssistMode = "continue"
    script_path: str = Field(min_length=1, max_length=300)
    script_content: str = ""
    cursor_line: int = Field(default=1, ge=1)
    selection: str = ""
    instruction: str = Field(default="", max_length=2000)
    lint_issues: list[dict[str, Any]] = Field(default_factory=list)
    platform_id: int | None = None


class StudioPrepareTlBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: str = Field(default="english", min_length=1, max_length=64)
    use_official: bool = True
    bind_for_translation: bool = False


class StudioDistributeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    packages: list[Literal["pc", "win", "mac", "market", "web", "all"]] = Field(
        default_factory=lambda: ["pc"]
    )
    destination: str = ""
    sdk_path: str = ""


def _resolve_studio_paths(config: Any) -> RenpyProjectPaths | None:
    """只读取创作工作台独立的 ``studio_project_path``，绝不串用汉化工程。"""
    raw = str(getattr(config, "studio_project_path", "") or "").strip()
    if not raw:
        return None
    return RenpyProjectPaths.from_path(raw)


def _record_recent_studio_project(config: Any, project_root: str) -> None:
    norm = str(Path(project_root).expanduser().resolve())
    existing = list(getattr(config, "studio_recent_projects", None) or [])
    deduped = [norm]
    for item in existing:
        text = str(item or "").strip()
        if not text:
            continue
        try:
            resolved = str(Path(text).expanduser().resolve())
        except OSError:
            resolved = text
        if resolved != norm and resolved not in deduped:
            deduped.append(resolved)
    config.studio_recent_projects = deduped[:MAX_RECENT_PROJECTS]


def _recent_projects_payload(config: Any) -> list[dict[str, Any]]:
    raw_list = list(getattr(config, "studio_recent_projects", None) or [])
    items: list[dict[str, Any]] = []
    for raw in raw_list[:MAX_RECENT_PROJECTS]:
        text = str(raw or "").strip()
        if not text:
            continue
        p = Path(text)
        exists = (p / "game").is_dir()
        items.append({
            "project_root": str(p),
            "name": p.name or text,
            "exists": exists,
        })
    return items


def _require_project(request: Request) -> tuple[RenpyProjectPaths, str]:
    with CacheManager.LOCK:
        config = request.app.state.config
        paths = _resolve_studio_paths(config)
        sdk_path = str(getattr(config, "renpy_sdk_path", "") or "").strip()
    if paths is None or not paths.game_dir.is_dir():
        raise HTTPException(status_code=409, detail="请先在创作工作台新建或打开一个 Ren'Py 游戏工程")
    return paths, sdk_path


@router.get("/overview")
def read_studio_overview(request: Request) -> dict[str, Any]:
    """返回创作工作台独立工程的总览：脚本树、角色列表、素材清单、最近工程与 SDK 状态。"""
    with CacheManager.LOCK:
        config = request.app.state.config
        paths = _resolve_studio_paths(config)
        sdk_path = str(getattr(config, "renpy_sdk_path", "") or "").strip()
        recent = _recent_projects_payload(config)

    sdk_info = RenpySdkService.inspect_sdk(sdk_path)
    if paths is None or not paths.game_dir.is_dir():
        return {
            "ok": True,
            "bound": False,
            "project": None,
            "recent_projects": recent,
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
        "recent_projects": recent,
        "sdk_path": sdk_path,
        "sdk": sdk_info.as_dict(),
        "runtime": runtime.as_dict(),
        "scripts": scripts,
        "characters": characters,
        "assets": assets,
    }


@router.post("/project/open")
def open_studio_project(request: Request, body: StudioOpenProjectBody) -> dict[str, Any]:
    """打开一个独立的创作工程目录，不修改汉化模式的当前项目。"""
    paths = RenpyProjectPaths.from_path(body.project_path)
    if paths is None or not paths.game_dir.is_dir():
        raise HTTPException(status_code=400, detail="所选目录不是有效的 Ren'Py 工程（缺少 game/ 子目录）")
    with CacheManager.LOCK:
        config = request.app.state.config
        config.studio_project_path = str(paths.project_root)
        _record_recent_studio_project(config, str(paths.project_root))
        config.save()
    return read_studio_overview(request)


@router.post("/project/close")
def close_studio_project(request: Request) -> dict[str, Any]:
    """关闭当前创作工程（保留最近工程列表，完全不影响汉化项目）。"""
    with CacheManager.LOCK:
        config = request.app.state.config
        config.studio_project_path = ""
        config.save()
    return read_studio_overview(request)


@router.get("/asset")
def read_studio_asset(
    request: Request,
    path: str = Query(min_length=1, max_length=600),
) -> FileResponse:
    """安全回源创作工程自身 ``game/`` 下的图片/音频/字体素材。"""
    paths, _ = _require_project(request)
    try:
        target, _rel = resolve_safe_game_path(paths.game_dir, path)
    except StudioPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if target.suffix.casefold() not in _STUDIO_ASSET_EXTENSIONS:
        raise HTTPException(status_code=403, detail="只允许读取图片、音频或字体素材文件")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="素材文件不存在")
    return FileResponse(target, headers={"Cache-Control": "public, max-age=3600"})


@router.get("/blueprint")
def read_studio_blueprint(request: Request) -> dict[str, Any]:
    """返回创作工程自身源码的剧情蓝图节点与分支连线。"""
    paths, _ = _require_project(request)
    blueprint = StudioService.build_blueprint(paths.game_dir)
    return {"ok": True, "project_name": paths.project_root.name, **blueprint}


@router.post("/play")
def play_studio_project(request: Request, body: StudioPlayBody) -> dict[str, Any]:
    """仅针对创作工程自身启动试玩（支持 --warp 跳转到指定节点或行号）。"""
    paths, sdk_path = _require_project(request)
    try:
        return RenpySdkService.launch_project(
            paths.project_root,
            sdk_root=sdk_path or None,
            prefer_sdk=body.prefer_sdk,
            warp=body.warp or None,
            language=body.language or None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/lint")
async def lint_studio_project(request: Request, body: StudioLintBody) -> dict[str, Any]:
    """仅针对创作工程自身执行官方 Ren'Py Lint 语法与资源体检。"""
    paths, sdk_path = _require_project(request)
    result = await asyncio.to_thread(
        RenpySdkService.run_lint,
        paths.project_root,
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
                config.studio_project_path = str(paths.project_root)
                _record_recent_studio_project(config, str(paths.project_root))
                config.save()
            bound = True

    return {**created, "bound": bound}


@router.get("/ai/platforms")
def read_studio_ai_platforms(request: Request) -> dict[str, Any]:
    """列出当前可用于创作工作台 AI 助手的大语言模型接口。"""
    with CacheManager.LOCK:
        config = request.app.state.config
        platforms = list_llm_platforms(config)
    return {"ok": True, "platforms": platforms}


@router.post("/ai/assist")
async def run_studio_ai_assist(request: Request, body: StudioAiAssistBody) -> dict[str, Any]:
    """调用当前配置的 LLM 接口续写对白、生成分支、润色文风或修复 Lint 报错。"""
    paths, _ = _require_project(request)
    characters = StudioService.list_characters(paths.game_dir)
    assets = StudioService.list_assets(paths.game_dir)
    with CacheManager.LOCK:
        config = request.app.state.config

    try:
        return await asyncio.to_thread(
            StudioAiService.run_assist,
            config,
            mode=body.mode,
            script_path=body.script_path,
            script_content=body.script_content,
            cursor_line=body.cursor_line,
            selection=body.selection,
            instruction=body.instruction,
            characters=characters,
            assets=assets,
            lint_issues=body.lint_issues,
            platform_id=body.platform_id,
        )
    except StudioAiError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/pipeline/prepare-tl")
async def prepare_studio_tl_pipeline(request: Request, body: StudioPrepareTlBody) -> dict[str, Any]:
    """从创作工程一键抽取 ``game/tl/<language>/``，并绑定输入/输出路径以便直接进入翻译流程。"""
    paths, sdk_path = _require_project(request)
    lang = str(body.language or "").strip()
    target_paths = RenpyProjectPaths.from_path(paths.project_root, lang)
    if target_paths is None or target_paths.language != lang:
        raise HTTPException(status_code=400, detail=f"非法的目标语言目录名: {lang!r}")

    def _run_extract() -> dict[str, Any]:
        method = "custom"
        output = ""
        message = ""
        runtime = RenpySdkService.resolve_runtime(paths.project_root, sdk_root=sdk_path or None)
        if body.use_official and runtime.runnable:
            sdk_res = RenpySdkService.run_translate(
                paths.project_root,
                lang,
                sdk_root=sdk_path or None,
                prefer_sdk=True,
            )
            output = sdk_res.output
            if sdk_res.ok:
                method = f"official ({sdk_res.runtime_source})"
                message = "已通过 Ren'Py 官方命令生成 tl 模板"
            else:
                message = sdk_res.error or "官方抽取未成功，已自动回退到内置解析抽取"

        tl_dir = target_paths.tl_language_dir
        tl_dir.mkdir(parents=True, exist_ok=True)
        existing_rpy = sorted(p for p in tl_dir.rglob("*.rpy") if p.is_file())
        if not existing_rpy:
            extractor = UnifiedExtractor()
            res = extractor.extract_regular(paths.project_root, lang, use_official=False)
            method = "unified_extractor"
            message = res.message or message or "已通过内置解析器抽取可翻译文本"
            existing_rpy = sorted(p for p in tl_dir.rglob("*.rpy") if p.is_file())

        return {
            "tl_dir": str(tl_dir),
            "file_count": len(existing_rpy),
            "files": [p.relative_to(tl_dir).as_posix() for p in existing_rpy[:50]],
            "method": method,
            "output": output,
            "message": message,
        }

    extracted = await asyncio.to_thread(_run_extract)

    if body.bind_for_translation:
        with CacheManager.LOCK:
            config = request.app.state.config
            ProjectStore.get().apply_resolved(
                config,
                target_paths,
                mutate=lambda cfg: setattr(cfg, "target_language", resolve_target_language(cfg, target_paths)),
                persist=True,
            )
        ensure_output_folder(target_paths)

    invalidate_scan_cache()
    return {
        "ok": True,
        "language": lang,
        "bound_for_translation": body.bind_for_translation,
        **extracted,
    }


@router.post("/distribute")
async def start_studio_distribute(request: Request, body: StudioDistributeBody) -> dict[str, Any]:
    """通过后台 Job 启动 Ren'Py SDK 分发打包（PC / Windows / macOS / Web 等）。"""
    paths, configured_sdk = _require_project(request)
    sdk_path = str(body.sdk_path or configured_sdk or "").strip()
    sdk_info = RenpySdkService.inspect_sdk(sdk_path)
    try:
        _, dest_dir = RenpySdkService.build_distribute_command(
            sdk_info,
            paths.project_root,
            packages=body.packages,
            destination=body.destination or None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    jobs = request.app.state.jobs
    job = jobs.create("studio_distribute", total=100, cooperative_cancel=True)
    logs: list[str] = []
    job.result = {
        "destination": str(dest_dir),
        "packages": list(body.packages),
        "logs": logs,
        "artifacts": [],
    }

    async def _worker(current_job: Job) -> dict[str, Any]:
        loop = asyncio.get_running_loop()

        def _checkpoint() -> None:
            if current_job.cancel_event.is_set():
                raise asyncio.CancelledError("用户取消了打包分发任务")

        def _on_line(line: str) -> None:
            logs.append(line)
            if len(logs) > 200:
                del logs[:-200]
            done = min(90, 10 + len(logs) * 2)
            loop.call_soon_threadsafe(jobs.progress, current_job.id, done, 100)

        jobs.progress(current_job.id, 10, 100)
        res = await asyncio.to_thread(
            RenpySdkService.run_distribute,
            paths.project_root,
            sdk_root=sdk_info.sdk_root,
            packages=body.packages,
            destination=dest_dir,
            checkpoint=_checkpoint,
            on_line=_on_line,
        )
        artifacts = sorted(
            p.name for p in dest_dir.iterdir() if p.is_file()
        ) if dest_dir.is_dir() else []
        payload = {
            "ok": res.ok,
            "destination": str(dest_dir),
            "packages": list(body.packages),
            "returncode": res.returncode,
            "logs": logs[-200:],
            "output": res.output,
            "artifacts": artifacts,
        }
        if not res.ok:
            raise RuntimeError(res.error or f"Ren'Py 分发打包失败（退出码 {res.returncode}）")
        jobs.progress(current_job.id, 100, 100)
        return payload

    asyncio.create_task(jobs.run(job.id, _worker))
    return {
        "ok": True,
        "job": job.snapshot(),
        "destination": str(dest_dir),
    }

