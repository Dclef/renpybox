"""真实 AgentService 的 API 桥接，模型请求和写入工具均用受控替身。"""

import io
import threading
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.agent import AgentSession, _serializable_context
from api.hub import ConnectionHub
from base.AppPaths import AppPaths
from api.jobs import JobManager
from api.routes import agent, ws
from module.Agent.AgentImage import prepare_image
from module.Agent.AgentService import AgentService
from module.Agent.AgentSessionStore import AgentSessionStore
from module.Agent.types import AgentRequestResult, AgentRunResult, AgentToolCall, ToolDef, ToolResult
from module.Config import Config
from module.Engine.TaskRequester import TaskRequester


class Dispatcher:
    def __init__(self):
        self.calls = []
        self.tools = {"unpack_rpa_files": ToolDef(
            "unpack_rpa_files", "解包资源", {"type": "object", "properties": {}},
            lambda: ToolResult(True, "完成"), requires_confirmation=True,
        )}

    def execute(self, name, arguments, **options):
        self.calls.append((name, arguments, options))
        return ToolResult(True, "工具完成", {"api_key": "never-expose"})


@pytest.fixture
def agent_app(monkeypatch):
    config = Config(agent_platform=0, activate_platform=1, platforms=[{
        "id": 0, "api_format": "OpenAI", "api_url": "https://example.invalid/v1",
        "model": "fixture-model", "api_key": [], "thinking": {"level": "OFF"},
    }])
    dispatcher = Dispatcher()
    service = AgentService(config_loader=lambda: config, dispatcher=dispatcher)
    monkeypatch.setattr(service, "confirmation_context", lambda _name: {"game_dir": "C:/fixture/game", "count": 2})
    hub = ConnectionHub()
    updates = []

    def notify(payload):
        updates.append(payload)
        hub.broadcast_threadsafe(payload)

    session = AgentSession(service, notify)
    app = FastAPI()
    app.include_router(agent.router)
    app.include_router(ws.router)
    app.state.agent = session
    app.state.config = config
    app.state.hub = hub
    app.state.jobs = JobManager()
    app.state.app_version = "fixture"
    app.state.bridge_event_names = ("AGENT_UPDATE",)
    with TestClient(app) as client:
        try:
            yield SimpleNamespace(client=client, config=config, service=service, session=session, dispatcher=dispatcher, updates=updates)
        finally:
            session.close()


def wait_snapshot(client, predicate):
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        snapshot = client.get("/api/agent").json()
        if predicate(snapshot):
            return snapshot
        time.sleep(0.01)
    raise AssertionError("Agent 快照未在时限内进入预期状态")


def test_streaming_busy_barrier_history_and_reset(agent_app, monkeypatch):
    release = threading.Event()
    platforms = []
    histories = []

    def request(requester, messages, tools, **callbacks):
        platforms.append(requester.platform)
        histories.append(list(messages))
        callbacks["on_text_delta"]("部分回复")
        callbacks["on_reasoning_delta"]("检查项目")
        assert release.wait(3)
        return AgentRequestResult(True, text="最终回复")

    monkeypatch.setattr(TaskRequester, "request_tools", request)
    client = agent_app.client
    assert client.post("/api/agent/message", json={"message": "第一条", "thinking_level": "HIGH"}).status_code == 200
    streaming = wait_snapshot(client, lambda snapshot: snapshot["messages"][-1]["content"] == "部分回复")
    assert streaming["status"] == "running"
    assert streaming["messages"][-1]["reasoning"] == "检查项目"
    assert client.post("/api/agent/message", json={"message": "重复"}).status_code == 409
    assert client.post("/api/agent/reset").status_code == 409
    release.set()
    completed = wait_snapshot(client, lambda snapshot: snapshot["status"] == "idle")
    assert completed["messages"][-1]["content"] == "最终回复"
    assert platforms[0]["thinking"]["level"] == "HIGH"
    assert agent_app.config.platforms[0]["thinking"]["level"] == "OFF"
    # 一条龙的批量翻译要沿用本轮 Agent 的思考等级，而不是平台里的固定值。
    assert agent_app.config.agent_thinking_level == "HIGH"
    assert agent_app.config.activate_platform == 1
    assert client.post("/api/agent/message", json={"message": "第二条"}).status_code == 200
    wait_snapshot(client, lambda snapshot: snapshot["status"] == "idle")
    assert [entry["content"] for entry in histories[-1] if entry["role"] == "user"] == ["第一条", "第二条"]
    assert client.post("/api/agent/reset").json()["messages"] == []
    assert agent_app.service.messages == []


@pytest.mark.parametrize("approved", [True, False])
def test_confirmation_is_explicit_single_use_and_masks_keys(agent_app, monkeypatch, approved):
    replies = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "unpack_rpa_files", {})]),
        AgentRequestResult(True, text="操作完成"),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(replies))
    client = agent_app.client
    client.post("/api/agent/message", json={"message": "解包"})
    pending = wait_snapshot(client, lambda snapshot: snapshot["confirmation"] is not None)["confirmation"]
    assert not agent_app.dispatcher.calls
    assert pending["data"] == {"game_dir": "C:/fixture/game", "count": 2}
    assert client.post("/api/agent/confirm", json={"confirmation_id": "0" * 32, "approved": True}).status_code == 409
    response = client.post("/api/agent/confirm", json={"confirmation_id": pending["id"], "approved": approved})
    assert response.status_code == 200
    completed = wait_snapshot(client, lambda snapshot: snapshot["status"] == "idle")
    assert len(agent_app.dispatcher.calls) == int(approved)
    assert completed["messages"][-1]["status"] == ("done" if approved else "cancelled")
    if approved:
        assert agent_app.dispatcher.calls[0][2]["trusted_context"] == pending["data"]
        assert completed["messages"][-1]["tools"][0]["data"]["api_key"] == "***"
    assert "never-expose" not in client.get("/api/agent").text
    assert client.post("/api/agent/confirm", json={"confirmation_id": pending["id"], "approved": True}).status_code == 409


@pytest.mark.parametrize("mode", ["stop", "timeout", "project-change"])
def test_stop_timeout_and_project_change_never_run_stale_write(agent_app, monkeypatch, mode):
    replies = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "unpack_rpa_files", {})]),
        AgentRequestResult(True, text="已跳过工具"),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(replies))
    if mode == "timeout":
        agent_app.service.confirmation_timeout = 0.15
    client = agent_app.client
    client.post("/api/agent/message", json={"message": "解包"})
    pending = wait_snapshot(client, lambda snapshot: snapshot["confirmation"] is not None)["confirmation"]
    if mode == "stop":
        assert client.post("/api/agent/stop").status_code == 200
    elif mode == "project-change":
        monkeypatch.setattr(agent_app.service, "confirmation_context", lambda _name: {"game_dir": "C:/different/game", "count": 2})
        assert client.post("/api/agent/confirm", json={"confirmation_id": pending["id"], "approved": True}).status_code == 200
    completed = wait_snapshot(client, lambda snapshot: snapshot["status"] == "idle")
    assert not agent_app.dispatcher.calls
    assert completed["confirmation"] is None
    assert client.post("/api/agent/confirm", json={"confirmation_id": pending["id"], "approved": True}).status_code == 409
    expected = {"stop": "USER_CANCELLED", "timeout": "CONFIRMATION_TIMEOUT", "project-change": "CONFIRMATION_STALE"}
    assert completed["messages"][-1]["tools"][0]["code"] == expected[mode]


def test_errors_are_terminal_and_invalid_messages_never_start(agent_app, monkeypatch):
    client = agent_app.client
    agent_app.config.agent_platform = -1
    assert client.post("/api/agent/message", json={"message": "你好"}).status_code == 400
    agent_app.config.agent_platform = 0
    agent_app.config.platforms[0]["api_format"] = "SakuraLLM"
    assert client.post("/api/agent/message", json={"message": "你好"}).status_code == 400
    agent_app.config.platforms[0]["api_format"] = "OpenAI"
    assert client.post("/api/agent/message", json={"message": "   "}).status_code == 400
    assert client.post("/api/agent/message", json={"message": "x" * 16001}).status_code == 422
    assert client.post("/api/agent/message", json={"message": "你好", "thinking_level": "UNKNOWN"}).status_code == 422

    def fail(*_args, **_kwargs):
        raise RuntimeError("credential-must-not-leak")

    monkeypatch.setattr(TaskRequester, "request_tools", fail)
    client.post("/api/agent/message", json={"message": "检查"})
    completed = wait_snapshot(client, lambda snapshot: snapshot["status"] == "idle")
    assert completed["messages"][-1]["status"] == "failed"
    assert "credential-must-not-leak" not in client.get("/api/agent").text


def test_websocket_updates_and_reconnected_snapshot(agent_app, monkeypatch):
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: AgentRequestResult(True, text="已检查"))
    client = agent_app.client
    with client.websocket_connect("/ws") as socket:
        assert "AGENT_UPDATE" in socket.receive_json()["events"]
        client.post("/api/agent/message", json={"message": "检查项目"})
        event = socket.receive_json()
        assert event["event"] == "AGENT_UPDATE"
        assert "messages" not in event["data"]
    completed = wait_snapshot(client, lambda snapshot: snapshot["status"] == "idle")
    assert completed["messages"][-1]["content"] == "已检查"
    with client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        assert client.get("/api/agent").json() == completed


def _app_root(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("api.routes.agent.AppPaths.detect", lambda: AppPaths.from_root(tmp_path))


def _jpeg_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (2, 2), (200, 10, 10)).save(buffer, format="JPEG")
    return buffer.getvalue()


def test_attachment_outside_the_upload_dir_is_rejected(agent_app, tmp_path, monkeypatch):
    _app_root(monkeypatch, tmp_path)
    outside = tmp_path / "evil.png"
    outside.write_bytes(_jpeg_bytes())

    response = agent_app.client.post("/api/agent/message", json={
        "message": "看",
        "attachments": [str(outside)],
    })

    assert response.status_code == 400
    assert response.json()["detail"] == "附件路径不在允许范围内"


def test_vision_disabled_rejects_attachments(agent_app, tmp_path, monkeypatch):
    _app_root(monkeypatch, tmp_path)
    agent_app.config.platforms[0]["vision"] = False
    folder = tmp_path / "storage" / "agent_uploads" / agent_app.session.session_id
    folder.mkdir(parents=True)
    target = folder / "inside.png"
    target.write_bytes(_jpeg_bytes())

    response = agent_app.client.post("/api/agent/message", json={
        "message": "看",
        "attachments": [str(target)],
    })

    assert response.status_code == 400
    assert response.json()["detail"] == "当前接口未开启图片输入"


def test_upload_extension_follows_magic_and_illegal_names_are_rejected(agent_app, tmp_path, monkeypatch):
    _app_root(monkeypatch, tmp_path)
    session_id = agent_app.session.session_id

    response = agent_app.client.post(
        "/api/agent/upload",
        data={"session_id": session_id},
        files={"file": ("x.png", _jpeg_bytes(), "image/png")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "x.png"
    assert body["width"] == 2
    assert body["height"] == 2
    assert body["path"].endswith(".jpeg")
    assert Path(body["path"]).read_bytes().startswith(b"\xff\xd8\xff")
    rejected = agent_app.client.get("/api/agent/uploads", params={
        "session_id": session_id,
        "filename": "../x.png",
    })
    assert rejected.status_code == 400
    assert rejected.json()["detail"] == "文件名不合法"
    stored = agent_app.client.get("/api/agent/uploads", params={
        "session_id": session_id,
        "filename": Path(body["path"]).name,
    })
    assert stored.status_code == 200
    assert stored.content.startswith(b"\xff\xd8\xff")


def test_narration_before_tools_stays_in_order_and_final_reply_is_clean(agent_app, monkeypatch):
    # 以前每轮旁白直接接在一起（「先看看项目。再提取」），结束时又被最终回复整段替换。
    replies = iter([
        ("先看看项目。", AgentRequestResult(True, text="先看看项目。", tool_calls=[
            AgentToolCall("call-1", "get_project_info", {}),
            AgentToolCall("call-2", "list_rpa_files", {}),
        ])),
        ("再检查脚本。", AgentRequestResult(True, text="再检查脚本。", tool_calls=[
            AgentToolCall("call-3", "scan_script_errors", {}),
        ])),
        ("全部完成", AgentRequestResult(True, text="全部完成")),
    ])

    def request(_requester, _messages, _tools, **callbacks):
        narration, result = next(replies)
        callbacks["on_text_delta"](narration)
        return result

    monkeypatch.setattr(TaskRequester, "request_tools", request)
    client = agent_app.client
    client.post("/api/agent/message", json={"message": "检查一下"})
    completed = wait_snapshot(client, lambda snapshot: snapshot["status"] == "idle")
    message = completed["messages"][-1]

    assert message["content"] == "全部完成"
    assert [tool.get("note") for tool in message["tools"]] == ["先看看项目。", None, "再检查脚本。"]


def test_context_compacted_event_is_kept_on_assistant_message():
    service = AgentService(config_loader=lambda: Config(), dispatcher=Dispatcher())
    session = AgentSession(service, lambda _payload: None)
    message = {"id": "1-assistant", "role": "assistant", "content": "", "tools": []}
    session._messages = [message]

    session._event(message, "context_compacted", {
        "code": "CONTEXT_LENGTH_EXCEEDED",
        "message": "上下文超长，已压缩较早对话后重试。",
        "retries": 1,
        "strategy": "drop_oldest",
        "summary": "dropped 2 turns",
    })
    snapshot = session.snapshot()
    stored = snapshot["messages"][-1]
    assert stored["context_compacted_count"] == 1
    assert stored["context_compacted_last"] == {
        "retries": 1,
        "strategy": "drop_oldest",
        "message": "上下文超长，已压缩较早对话后重试。",
    }

    session._event(message, "context_compacted", {
        "retries": 2,
        "strategy": "summarize",
        "message": "再次压缩",
    })
    stored = session.snapshot()["messages"][-1]
    assert stored["context_compacted_count"] == 2
    assert stored["context_compacted_last"] == {
        "retries": 2,
        "strategy": "summarize",
        "message": "再次压缩",
    }


def test_tool_images_event_copies_data_url_into_src():
    service = AgentService(config_loader=lambda: Config(), dispatcher=Dispatcher())
    session = AgentSession(service, lambda _payload: None)
    message = {"id": "1-assistant", "role": "assistant", "content": "", "tools": []}
    session._event(message, "tool_images", {
        "name": "view_image",
        "images": [
            {"name": "a.webp", "width": 4, "height": 4, "data_url": "data:image/webp;base64,AAAA"},
            {"name": "old.png", "width": 1, "height": 1},
        ],
    })

    assert message["tool_images"][0]["src"].startswith("data:")
    assert message["tool_images"][0]["name"] == "a.webp"
    assert "data_url" not in message["tool_images"][0]
    assert message["tool_images"][1] == {"name": "old.png", "width": 1, "height": 1}


def test_context_images_round_trip_and_expire_oldest(tmp_path: Path):
    buffer = io.BytesIO()
    Image.new("RGB", (2, 2), (1, 2, 3)).save(buffer, format="PNG")
    image = prepare_image(buffer.getvalue(), name="tiny.png")
    fat = "data:image/webp;base64," + ("A" * 1_200_000)
    messages = []
    originals = []
    for index in range(4):
        stored = replace(image, data_url=fat, data="A", name=f"{index}.webp")
        originals.append(stored)
        messages.append({
            "role": "user",
            "content": [
                {"type": "text", "text": f"n{index}"},
                {"type": "agent_image", "image": stored},
            ],
        })

    converted = _serializable_context(messages)

    assert converted[0]["content"][1] == {"type": "text", "text": "[image expired]"}
    assert converted[1]["content"][1]["type"] == "agent_image"
    assert converted[1]["content"][1]["data_url"] == fat
    assert messages[0]["content"][1]["image"] is originals[0]

    store = AgentSessionStore(tmp_path)
    service = AgentService(config_loader=lambda: Config(), dispatcher=Dispatcher())
    session = AgentSession(service, lambda _payload: None, store=store)
    session.service.messages = [
        {"role": "system", "content": "s"},
        {"role": "user", "content": [
            {"type": "text", "text": "看这张"},
            {"type": "agent_image", "image": image},
        ]},
    ]
    session._messages = [{"id": "1-user", "role": "user", "content": "看这张"}]
    session._persist()
    loaded = store.load(session.session_id)
    stored_part = loaded["context"][1]["content"][1]
    assert stored_part["data_url"] == image.data_url
    assert stored_part["width"] == image.width
    assert "image" not in stored_part
    assert session.service.messages[1]["content"][1]["image"] is image

    other = AgentSession(
        AgentService(config_loader=lambda: Config(), dispatcher=Dispatcher()),
        lambda _payload: None,
        store=store,
    )
    other.open_session(session.session_id)
    restored = other.service.messages[1]["content"][1]["image"]
    assert restored.data_url == image.data_url
    assert restored.width == image.width
    assert restored.original_width == image.original_width
    assert restored.name == image.name


def test_max_iterations_error_code_is_kept_on_snapshot(agent_app, monkeypatch):
    def fake_run(text, callback=None, **_kwargs):
        if callback is not None:
            callback("error", {"code": "MAX_ITERATIONS", "message": "已达轮次上限"})
        return AgentRunResult(False, "已达轮次上限", code="MAX_ITERATIONS")

    monkeypatch.setattr(agent_app.service, "run", fake_run)
    client = agent_app.client
    assert client.post("/api/agent/message", json={"message": "继续翻译"}).status_code == 200
    snapshot = wait_snapshot(client, lambda item: item["status"] == "idle")
    message = snapshot["messages"][-1]
    assert message["error"] == "已达轮次上限"
    assert message["error_code"] == "MAX_ITERATIONS"


def test_ask_user_answer_is_returned_to_waiting_session(agent_app, monkeypatch):
    replies = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "ask_user", {
            "question": "目标语言？",
            "options": ["中文", "英文"],
        })]),
        AgentRequestResult(True, text="按中文继续"),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(replies))
    client = agent_app.client
    client.post("/api/agent/message", json={"message": "开始翻译"})
    pending = wait_snapshot(client, lambda snapshot: snapshot["confirmation"] is not None)["confirmation"]
    assert pending["kind"] == "ask_user"
    assert pending["name"] == "ask_user"
    assert pending["question"] == "目标语言？"
    assert pending["options"] == ["中文", "英文"]
    assert client.post("/api/agent/confirm", json={"confirmation_id": pending["id"], "approved": True}).status_code == 409
    assert client.post("/api/agent/answer", json={"confirmation_id": "0" * 32, "answer": "中文"}).status_code == 409
    response = client.post("/api/agent/answer", json={"confirmation_id": pending["id"], "answer": "中文"})
    assert response.status_code == 200
    completed = wait_snapshot(client, lambda snapshot: snapshot["status"] == "idle")
    tool = completed["messages"][-1]["tools"][0]
    assert tool["success"] is True
    assert tool["data"]["answer"] == "中文"
    assert completed["messages"][-1]["content"] == "按中文继续"
    assert client.post("/api/agent/answer", json={"confirmation_id": pending["id"], "answer": "中文"}).status_code == 409


def test_ask_user_timeout_continues_the_conversation(agent_app, monkeypatch):
    replies = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "ask_user", {"question": "还要继续吗？"})]),
        AgentRequestResult(True, text="先按已有信息继续"),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(replies))
    agent_app.config.agent_ask_user_timeout = 0.15
    client = agent_app.client
    client.post("/api/agent/message", json={"message": "开始翻译"})
    pending = wait_snapshot(client, lambda snapshot: snapshot["confirmation"] is not None)["confirmation"]
    assert pending["kind"] == "ask_user"
    completed = wait_snapshot(client, lambda snapshot: snapshot["status"] == "idle")
    tool = completed["messages"][-1]["tools"][0]
    assert tool["success"] is True
    assert tool["code"] == "ASK_USER_TIMEOUT"
    assert tool["data"]["timed_out"] is True
    assert completed["messages"][-1]["content"] == "先按已有信息继续"
    assert completed["confirmation"] is None


def test_ask_user_uses_independent_timeout(agent_app, monkeypatch):
    replies = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "ask_user", {"question": "还要继续吗？"})]),
        AgentRequestResult(True, text="先按已有信息继续"),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(replies))
    client = agent_app.client
    assert agent_app.service.confirmation_timeout == 120.0
    assert agent_app.service.ask_user_timeout == 300.0
    client.post("/api/agent/message", json={"message": "开始翻译"})
    pending = wait_snapshot(client, lambda snapshot: snapshot["confirmation"] is not None)["confirmation"]
    remaining = pending["expires_at"] - time.time()
    assert 250 < remaining <= 300
    assert client.post("/api/agent/answer", json={"confirmation_id": pending["id"], "answer": "继续"}).status_code == 200
    wait_snapshot(client, lambda snapshot: snapshot["status"] == "idle")


def test_ask_user_timeout_follows_runtime_config(agent_app, monkeypatch):
    replies = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "ask_user", {"question": "还要继续吗？"})]),
        AgentRequestResult(True, text="先按已有信息继续"),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(replies))
    agent_app.config.agent_ask_user_timeout = 1
    client = agent_app.client
    client.post("/api/agent/message", json={"message": "开始翻译"})
    pending = wait_snapshot(client, lambda snapshot: snapshot["confirmation"] is not None)["confirmation"]
    remaining = pending["expires_at"] - time.time()
    assert 0.2 < remaining <= 1.0
    completed = wait_snapshot(client, lambda snapshot: snapshot["status"] == "idle")
    tool = completed["messages"][-1]["tools"][0]
    assert tool["code"] == "ASK_USER_TIMEOUT"
    assert completed["messages"][-1]["content"] == "先按已有信息继续"
