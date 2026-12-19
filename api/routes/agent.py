"""复用现有 AgentService，网页和 Electron 共用一份会话。"""

import io
import re
import uuid
from dataclasses import replace
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from PIL import Image
from pydantic import BaseModel, Field

from api.routes.settings import _sanitise
from api.schemas import AgentConfirmationRequest, AgentMessageRequest
from base.AppPaths import AppPaths
from module.Agent.AgentImage import INPUT_MAX_BYTES, ImageError, prepare_image_file, read_image_head
from module.Agent.AgentSessionStore import SESSION_ID_PATTERN
from module.Renpy.ProjectPaths import RenpyProjectPaths

router = APIRouter(prefix="/api/agent", tags=["agent"])


class AgentAnswerRequest(BaseModel):
    confirmation_id: str = Field(min_length=32, max_length=32)
    answer: str = Field(default="", max_length=16000)


_UPLOAD_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}\.[a-z0-9]{2,5}$")


def _upload_root() -> Path:
    return AppPaths.detect().app("storage", "agent_uploads")


def _is_within(path: Path, parent: Path) -> bool:
    try:
        return path.resolve().is_relative_to(parent.resolve())
    except (OSError, ValueError):
        return False


def _game_dir(config: object) -> Path | None:
    paths = RenpyProjectPaths.from_config(config)
    if paths is None or not paths.game_dir.is_dir():
        return None
    return paths.game_dir


def _prepare_attachments(request: Request, platform: dict, attachments: list[str]) -> list:
    if platform.get("vision") is False:
        raise HTTPException(status_code=400, detail="当前接口未开启图片输入")
    session_id = str(request.app.state.agent.session_id)
    upload_dir = _upload_root() / session_id
    game_dir = _game_dir(request.app.state.config)
    images = []
    for raw in attachments:
        path = Path(str(raw or "")).resolve()
        in_upload = _is_within(path, upload_dir)
        in_game = game_dir is not None and _is_within(path, game_dir)
        if not in_upload and not in_game:
            raise HTTPException(status_code=400, detail="附件路径不在允许范围内")
        try:
            image = prepare_image_file(path, name=path.name)
        except ImageError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=400, detail="附件无法读取") from exc
        if in_upload:
            image = replace(image, ref=path.name)
        images.append(image)
    return images


@router.get("")
def read_session(request: Request) -> dict:
    return _sanitise(request.app.state.agent.snapshot())


@router.post("/message")
def send_message(request: Request, body: AgentMessageRequest) -> dict:
    config = request.app.state.config
    platform = config.get_platform(config.agent_platform)
    if not isinstance(platform, dict):
        raise HTTPException(status_code=400, detail="请先在 Agent 页选择接口；没有可用接口时请前往接口管理添加")
    if str(platform.get("api_format", "")).casefold() not in {"openai", "anthropic", "google"}:
        raise HTTPException(status_code=400, detail="Agent 需要支持工具调用的 OpenAI、Anthropic 或 Google 接口，不能使用机器翻译或 SakuraLLM 接口")
    images = _prepare_attachments(request, platform, body.attachments) if body.attachments else None
    try:
        snapshot = request.app.state.agent.start(body.message, body.thinking_level, images=images)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    # 记住本轮 Agent 的思考等级：一条龙里的批量翻译会复用它（见 api/pipeline_bridge.py），
    # 否则平台里给人工翻译配的 MAX 思考会把每条批次的输出 token 拉高数倍。
    config.agent_thinking_level = body.thinking_level
    return _sanitise(snapshot)


@router.post("/upload")
def upload_image(
    file: UploadFile = File(...),
    session_id: str = Form(...),
) -> dict:
    if not SESSION_ID_PATTERN.match(str(session_id or "")):
        raise HTTPException(status_code=400, detail="会话编号不合法")
    raw = file.file.read()
    if not raw or len(raw) > INPUT_MAX_BYTES:
        raise HTTPException(status_code=400, detail="图片为空或超过 20MB。")
    kind = read_image_head(raw)
    if kind is None:
        raise HTTPException(status_code=400, detail="不支持的图片格式。")
    try:
        with Image.open(io.BytesIO(raw)) as image:
            width, height = image.size
    except Exception as exc:
        raise HTTPException(status_code=400, detail="图片解码失败。") from exc
    folder = _upload_root() / session_id
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{uuid.uuid4().hex}.{kind}"
    target.write_bytes(raw)
    return {
        "path": str(target.resolve()),
        "name": str(file.filename or ""),
        "width": width,
        "height": height,
    }


@router.get("/uploads")
def read_upload(
    session_id: str = Query(...),
    filename: str = Query(...),
) -> FileResponse:
    if not SESSION_ID_PATTERN.match(str(session_id or "")):
        raise HTTPException(status_code=400, detail="会话编号不合法")
    if not _UPLOAD_NAME.match(str(filename or "")):
        raise HTTPException(status_code=400, detail="文件名不合法")
    root = (_upload_root() / session_id).resolve()
    path = (root / filename).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(path)


@router.post("/stop")
def stop_session(request: Request) -> dict:
    return _sanitise(request.app.state.agent.cancel())


@router.post("/reset")
def reset_session(request: Request) -> dict:
    try:
        return _sanitise(request.app.state.agent.reset())
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/confirm")
def confirm_tool(request: Request, body: AgentConfirmationRequest) -> dict:
    try:
        return _sanitise(request.app.state.agent.confirm(body.confirmation_id, body.approved))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/answer")
def answer_question(request: Request, body: AgentAnswerRequest) -> dict:
    try:
        return _sanitise(request.app.state.agent.answer(body.confirmation_id, body.answer))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/sessions")
def list_sessions(request: Request) -> dict:
    return {"sessions": _sanitise(request.app.state.agent.list_sessions())}


@router.post("/sessions/{session_id}/open")
def open_session(request: Request, session_id: str) -> dict:
    try:
        return _sanitise(request.app.state.agent.open_session(session_id))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.delete("/sessions/{session_id}")
def delete_session(request: Request, session_id: str) -> dict:
    try:
        return {"deleted": bool(request.app.state.agent.delete_session(session_id))}
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
