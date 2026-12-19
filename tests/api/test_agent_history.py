"""Agent 会话历史的 API 桥接：落盘、切换、删除。"""

import time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.agent import AgentSession
from api.routes import agent
from module.Agent.AgentService import AgentService
from module.Agent.AgentSessionStore import AgentSessionStore
from module.Agent.types import AgentRequestResult, AgentRunResult
from module.Config import Config
from module.Engine.TaskRequester import TaskRequester


@pytest.fixture
def history_app(monkeypatch, tmp_path):
    config = Config(agent_platform=0, activate_platform=1, platforms=[{
        "id": 0, "api_format": "OpenAI", "api_url": "https://example.invalid/v1",
        "model": "fixture-model", "api_key": [], "thinking": {"level": "OFF"},
    }])
    monkeypatch.setattr(
        TaskRequester,
        "request_tools",
        lambda *_args, **_kwargs: AgentRequestResult(
            True,
            text="已完成。",
            usage={"input_tokens": 10, "output_tokens": 5},
        ),
    )
    service = AgentService(config_loader=lambda: config)
    session = AgentSession(service, lambda _payload: None, store=AgentSessionStore(tmp_path))
    app = FastAPI()
    app.include_router(agent.router)
    app.state.agent = session
    app.state.config = config
    with TestClient(app) as client:
        bundle = SimpleNamespace(client=client, session=session, store=session.store)
        try:
            yield bundle
        finally:
            session.close()


def _wait_idle(client):
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        snapshot = client.get("/api/agent").json()
        if snapshot["status"] == "idle":
            return snapshot
        time.sleep(0.01)
    raise AssertionError("Agent 快照未在时限内回到空闲")


def _wait_saved(store, session_id):
    # 状态回到 idle 与会话落盘分属两条线程，偶发先后倒置；轮询等待而不是一次性断言，避免 CI 随机红灯。
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        if store.load(session_id) is not None:
            return
        time.sleep(0.01)
    raise AssertionError("会话未在时限内落盘")


def test_finished_run_is_saved_and_listed(history_app) -> None:
    client = history_app.client

    client.post("/api/agent/message", json={"message": "查看项目", "thinking_level": "OFF"})
    _wait_idle(client)

    sessions = client.get("/api/agent/sessions").json()["sessions"]
    assert len(sessions) == 1
    assert sessions[0]["title"] == "查看项目"
    assert sessions[0]["message_count"] == 2
    assert history_app.store.load(sessions[0]["id"]) is not None


def test_new_task_keeps_previous_session_in_history(history_app) -> None:
    client = history_app.client
    client.post("/api/agent/message", json={"message": "第一个任务", "thinking_level": "OFF"})
    first = _wait_idle(client)
    first_id = first["session_id"]

    reset = client.post("/api/agent/reset").json()

    assert reset["session_id"] != first_id
    assert reset["messages"] == []
    sessions = client.get("/api/agent/sessions").json()["sessions"]
    assert any(item["id"] == first_id and item["title"] == "第一个任务" for item in sessions)


def test_open_session_restores_messages_and_context(history_app) -> None:
    client = history_app.client
    client.post("/api/agent/message", json={"message": "查看项目", "thinking_level": "OFF"})
    finished = _wait_idle(client)
    saved_id = finished["session_id"]
    saved_messages = finished["messages"]

    client.post("/api/agent/reset")
    opened = client.post(f"/api/agent/sessions/{saved_id}/open").json()

    assert opened["session_id"] == saved_id
    assert [item["content"] for item in opened["messages"]] == [
        item["content"] for item in saved_messages
    ]
    # 恢复的会话要能继续追问：service 上下文里有原来的 system + user 消息。
    assert any(item.get("role") == "user" for item in history_app.session.service.messages)


def test_context_compacted_survives_session_save_and_restore(history_app, monkeypatch) -> None:
    def fake_run(text, callback=None, **_kwargs):
        if callback is not None:
            callback("context_compacted", {
                "code": "CONTEXT_LENGTH_EXCEEDED",
                "message": "上下文超长，已压缩较早对话后重试。",
                "retries": 1,
                "strategy": "drop_oldest",
            })
            callback("context_compacted", {
                "retries": 2,
                "strategy": "summarize",
                "message": "再次压缩",
            })
        return AgentRunResult(True, "已继续完成")

    monkeypatch.setattr(history_app.session.service, "run", fake_run)
    client = history_app.client
    client.post("/api/agent/message", json={"message": "继续翻译", "thinking_level": "OFF"})
    finished = _wait_idle(client)
    saved_id = finished["session_id"]
    stored = finished["messages"][-1]
    assert stored["context_compacted_count"] == 2
    assert stored["context_compacted_last"]["retries"] == 2
    assert stored["context_compacted_last"]["strategy"] == "summarize"
    assert stored["context_compacted_last"]["message"] == "再次压缩"

    _wait_saved(history_app.store, saved_id)
    client.post("/api/agent/reset")
    opened = client.post(f"/api/agent/sessions/{saved_id}/open").json()
    restored = opened["messages"][-1]
    assert restored["context_compacted_count"] == 2
    assert restored["context_compacted_last"] == stored["context_compacted_last"]


def test_error_code_survives_session_save_and_restore(history_app, monkeypatch) -> None:
    def fake_run(text, callback=None, **_kwargs):
        if callback is not None:
            callback("error", {"code": "MAX_ITERATIONS", "message": "已达轮次上限"})
        return AgentRunResult(False, "已达轮次上限", code="MAX_ITERATIONS")

    monkeypatch.setattr(history_app.session.service, "run", fake_run)
    client = history_app.client
    client.post("/api/agent/message", json={"message": "继续翻译", "thinking_level": "OFF"})
    finished = _wait_idle(client)
    saved_id = finished["session_id"]
    assert finished["messages"][-1]["error_code"] == "MAX_ITERATIONS"

    _wait_saved(history_app.store, saved_id)
    client.post("/api/agent/reset")
    opened = client.post(f"/api/agent/sessions/{saved_id}/open").json()

    assert opened["messages"][-1]["error_code"] == "MAX_ITERATIONS"
    assert opened["messages"][-1]["error"] == "已达轮次上限"


def test_open_missing_session_returns_404(history_app) -> None:
    assert history_app.client.post("/api/agent/sessions/missing/open").status_code == 404


def test_delete_session_removes_it_from_history(history_app) -> None:
    client = history_app.client
    client.post("/api/agent/message", json={"message": "第一个任务", "thinking_level": "OFF"})
    finished = _wait_idle(client)
    saved_id = finished["session_id"]
    client.post("/api/agent/reset")

    response = client.delete(f"/api/agent/sessions/{saved_id}")

    assert response.json() == {"deleted": True}
    assert client.get("/api/agent/sessions").json()["sessions"] == []
    assert history_app.store.load(saved_id) is None


def test_delete_current_session_branch_starts_clean(history_app) -> None:
    client = history_app.client
    client.post("/api/agent/message", json={"message": "第一个任务", "thinking_level": "OFF"})
    finished = _wait_idle(client)
    current_id = finished["session_id"]

    client.delete(f"/api/agent/sessions/{current_id}")

    snapshot = client.get("/api/agent").json()
    assert snapshot["session_id"] != current_id
    assert snapshot["messages"] == []


def test_delete_current_session_stays_deleted(history_app) -> None:
    """删掉当前会话后它不能又被写回历史（表现为「要删两次」）。"""
    client = history_app.client
    client.post("/api/agent/message", json={"message": "第一个任务", "thinking_level": "OFF"})
    finished = _wait_idle(client)
    current_id = finished["session_id"]
    _wait_saved(history_app.store, current_id)

    assert client.delete(f"/api/agent/sessions/{current_id}").json() == {"deleted": True}

    assert history_app.store.load(current_id) is None
    sessions = client.get("/api/agent/sessions").json()["sessions"]
    assert [item["id"] for item in sessions] == []


def test_delete_deletes_again_after_reload(history_app) -> None:
    """删完后重新拉历史列表仍然是空的，不需要用户再点一次。"""
    client = history_app.client
    client.post("/api/agent/message", json={"message": "第一个任务", "thinking_level": "OFF"})
    finished = _wait_idle(client)
    current_id = finished["session_id"]
    client.delete(f"/api/agent/sessions/{current_id}")

    # 面板关掉再打开 = 重新拉一次列表。
    assert client.get("/api/agent/sessions").json()["sessions"] == []
    assert history_app.store.load(current_id) is None


def test_busy_session_refuses_switch(history_app, monkeypatch) -> None:
    import threading

    release = threading.Event()

    def request(*_args, **_kwargs):
        release.wait(3)
        return AgentRequestResult(True, text="完成")

    monkeypatch.setattr(TaskRequester, "request_tools", request)
    client = history_app.client
    client.post("/api/agent/message", json={"message": "长任务", "thinking_level": "OFF"})
    try:
        assert client.post("/api/agent/sessions/anything/open").status_code == 409
    finally:
        release.set()
        _wait_idle(client)


def _plan_workspace(tmp_path, monkeypatch):
    from module.Engine.Translator.ProjectAssetsRepository import ProjectAssetsRepository

    monkeypatch.setattr(ProjectAssetsRepository, "_resolve_active_project", lambda self: None)
    project = tmp_path / "my_vn"
    game_dir = project / "game"
    tl_dir = game_dir / "tl" / "chinese"
    tl_dir.mkdir(parents=True)
    (game_dir / "script.rpy").write_text("label start:\n    return\n", encoding="utf-8")
    config = Config()
    config.renpy_project_path = str(project)
    config.renpy_game_folder = str(game_dir)
    config.renpy_tl_folder = str(tl_dir)
    config.renpy_tl_name = "chinese"
    config.input_folder = str(tl_dir)
    config.output_folder = str(project / "RenpyBox_Translation" / "chinese")
    config.cache_use_sqlite = False
    ProjectAssetsRepository.from_config(config).load(config)
    return config


def test_reset_and_open_keep_session_plans_isolated(monkeypatch, tmp_path) -> None:
    from module.Agent.ToolDispatcher import ToolDispatcher
    import module.Agent.tools.harness_tools as harness_tools_module

    config = _plan_workspace(tmp_path, monkeypatch)
    dispatcher = ToolDispatcher(config_loader=lambda: config)
    harness_tools_module.reset_agent_plan_state_for_tests()
    store = AgentSessionStore(tmp_path / "sessions")
    session = AgentSession(AgentService(config_loader=lambda: config), lambda _payload: None, store=store)
    try:
        session._messages = [{"id": "1-user", "role": "user", "content": "会话A"}]
        dispatcher.execute("update_agent_plan", {"steps": [{"title": "A 计划", "status": "in_progress"}]})
        session._persist()
        session_a = session.session_id
        saved_a = store.load(session_a)
        assert saved_a is not None
        assert saved_a["plan"][0]["title"] == "A 计划"

        session.reset()
        assert dispatcher.execute("get_app_workspace_state", {}).data["agent_plan"] == []

        session._messages = [{"id": "1-user", "role": "user", "content": "会话B"}]
        dispatcher.execute("update_agent_plan", {"steps": [{"title": "B 计划", "status": "pending"}]})
        session._persist()
        session_b = session.session_id
        saved_b = store.load(session_b)
        assert saved_b is not None
        assert saved_b["plan"][0]["title"] == "B 计划"
        reloaded_a = store.load(session_a)
        assert reloaded_a is not None
        assert reloaded_a["plan"][0]["title"] == "A 计划"

        session.open_session(session_a)
        restored_a = dispatcher.execute("get_app_workspace_state", {})
        assert restored_a.data["agent_plan"][0]["title"] == "A 计划"

        session.open_session(session_b)
        restored_b = dispatcher.execute("get_app_workspace_state", {})
        assert restored_b.data["agent_plan"][0]["title"] == "B 计划"

        session.delete_session(session_b)
        assert session.session_id != session_b
        assert dispatcher.execute("get_app_workspace_state", {}).data["agent_plan"] == []
    finally:
        session.close()
        harness_tools_module.reset_agent_plan_state_for_tests()


def test_two_agent_sessions_do_not_share_plan_state(monkeypatch, tmp_path) -> None:
    from module.Agent.ToolDispatcher import ToolDispatcher
    import module.Agent.tools.harness_tools as harness_tools_module

    config = _plan_workspace(tmp_path, monkeypatch)
    dispatcher = ToolDispatcher(config_loader=lambda: config)
    harness_tools_module.reset_agent_plan_state_for_tests()
    store = AgentSessionStore(tmp_path / "sessions")
    session_a = AgentSession(AgentService(config_loader=lambda: config), lambda _payload: None, store=store)
    session_b = AgentSession(AgentService(config_loader=lambda: config), lambda _payload: None, store=store)
    try:
        with harness_tools_module.agent_session_context(session_a.session_id):
            dispatcher.execute("update_agent_plan", {"steps": [{"title": "会话A计划", "status": "in_progress"}]})
        with harness_tools_module.agent_session_context(session_b.session_id):
            dispatcher.execute("update_agent_plan", {"steps": [{"title": "会话B计划", "status": "pending"}]})

        session_a._messages = [{"id": "1-user", "role": "user", "content": "A"}]
        session_b._messages = [{"id": "1-user", "role": "user", "content": "B"}]
        session_a._persist()
        session_b._persist()
        saved_a = store.load(session_a.session_id)
        saved_b = store.load(session_b.session_id)
        assert saved_a is not None and saved_a["plan"][0]["title"] == "会话A计划"
        assert saved_b is not None and saved_b["plan"][0]["title"] == "会话B计划"

        with harness_tools_module.agent_session_context(session_a.session_id):
            visible_a = dispatcher.execute("get_app_workspace_state", {})
        with harness_tools_module.agent_session_context(session_b.session_id):
            visible_b = dispatcher.execute("get_app_workspace_state", {})
        assert visible_a.data["agent_plan"][0]["title"] == "会话A计划"
        assert visible_b.data["agent_plan"][0]["title"] == "会话B计划"
    finally:
        session_a.close()
        session_b.close()
        harness_tools_module.reset_agent_plan_state_for_tests()
