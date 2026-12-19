"""LlmTrace 环形存储、分级日志、落盘和只读路由。"""

from __future__ import annotations

import json
import threading
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from base.Base import Base
from base.LogManager import LogManager
from module.Agent.AgentRequester import AgentRequester
from module.Config import Config
from module.Engine.LlmTrace import (
    CHUNK_PREVIEW_BYTES,
    RESPONSE_BYTES,
    THINK_BYTES,
    LlmTraceStore,
    _on_httpx_response,
    get_llm_trace_store,
)
from module.Engine.TaskRequester import TaskRequester


class _CaptureLog:
    def __init__(self) -> None:
        self.lines: list[tuple[str, str]] = []

    def _add(self, level: str, msg: str, *_args: object, **_kwargs: object) -> None:
        self.lines.append((level, str(msg)))

    def info(self, msg: str, *args: object, **kwargs: object) -> None:
        self._add("INFO", msg, *args, **kwargs)

    def warning(self, msg: str, *args: object, **kwargs: object) -> None:
        self._add("WARNING", msg, *args, **kwargs)

    def debug(self, msg: str, *args: object, **kwargs: object) -> None:
        self._add("DEBUG", msg, *args, **kwargs)

    def error(self, msg: str, *args: object, **kwargs: object) -> None:
        self._add("ERROR", msg, *args, **kwargs)

    def print(self, msg: str, *args: object, **kwargs: object) -> None:
        self._add("INFO", msg, *args, **kwargs)

    def is_expert_mode(self) -> bool:
        return False

    def of(self, level: str) -> list[str]:
        return [msg for kind, msg in self.lines if kind == level]


@pytest.fixture(autouse=True)
def llm_logs(monkeypatch: pytest.MonkeyPatch) -> _CaptureLog:
    logger = _CaptureLog()
    monkeypatch.setattr(LogManager, "get", lambda: logger)
    return logger


def test_ring_evicts_oldest_and_lists_newest_first() -> None:
    store = LlmTraceStore(capacity=2)
    first = store.begin(caller="translate", label="a")
    store.finish(first, status="ok", response_text="a", log=False)
    second = store.begin(caller="translate", label="b")
    store.finish(second, status="ok", response_text="b", log=False)
    third = store.begin(caller="glossary", label="c", sources=["a.py", "b.py", "c.py", "d.py"])

    assert store.get(first) is None
    assert store.get(second) is not None
    assert [item.trace_id for item in store.list_recent()] == [third, second]
    assert store.get(third).sources == ["a.py", "b.py", "c.py"]
    assert store.list_recent(caller="glossary")[0].trace_id == third
    assert store.list_recent(caller="missing") == []

    store.clear()
    assert store.get(third) is None
    assert len(store) == 0


def test_default_capacity_keeps_two_hundred() -> None:
    store = LlmTraceStore()
    ids = [store.begin(caller="agent", label=str(index), log=False) for index in range(201)]
    # 全部 running 时允许临时扩到 2 倍上限，201 条仍保留最早一条。
    assert len(store) == 201
    assert store.get(ids[0]) is not None
    store.finish(ids[0], status="ok", response_text="done", log=False)
    extra = store.begin(caller="agent", label="after-finish", log=False)
    assert store.get(ids[0]) is None
    assert store.get(extra) is not None
    assert len(store) == 201


def test_all_running_traces_overflow_until_double_capacity(llm_logs: _CaptureLog) -> None:
    store = LlmTraceStore(capacity=2)
    ids = [store.begin(caller="agent", label=str(index), log=False) for index in range(4)]
    assert len(store) == 4
    assert all(store.get(trace_id) is not None for trace_id in ids)
    assert store.count(status="running") == 4
    assert [item.trace_id for item in store.list_recent(limit=10)] == list(reversed(ids))

    fifth = store.begin(caller="agent", label="overflow", log=False)
    assert store.get(ids[0]) is None
    assert store.get(ids[1]) is not None
    assert store.get(fifth) is not None
    assert len(store) == 4
    assert any("丢弃运行中记录" in msg and ids[0] in msg for msg in llm_logs.of("WARNING"))


def test_append_think_is_thread_safe_and_capped() -> None:
    store = LlmTraceStore(capacity=4)
    trace_id = store.begin(caller="agent")
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            for _ in range(50):
                store.append_think(trace_id, "ab")
        except BaseException as exc:  # noqa: BLE001 - 线程里的失败要带回主线程
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    stored = store.get(trace_id)
    assert stored is not None
    assert stored.think == "ab" * 400
    assert len(stored.think.encode("utf-8")) <= THINK_BYTES

    store.append_think(trace_id, "c" * (THINK_BYTES + 100))
    capped = store.get(trace_id)
    assert capped is not None
    assert len(capped.think.encode("utf-8")) <= THINK_BYTES
    store.append_think("missing", "x")
    assert store.finish("missing") is None


def test_begin_finish_cycle_is_thread_safe() -> None:
    store = LlmTraceStore(capacity=32)
    errors: list[BaseException] = []

    def worker(name: int) -> None:
        try:
            for index in range(20):
                trace_id = store.begin(caller="agent", label=f"{name}-{index}", chunk_preview="ping")
                store.append_think(trace_id, "think")
                store.finish(trace_id, status="ok", response_text="ok", think="think", output_count=1)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(name,)) for name in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    recent = store.list_recent(limit=100)
    assert 0 < len(store) <= 32
    assert len(recent) == len(store)
    assert all(item.status == "ok" and item.think == "think" for item in recent)


def test_success_logs_request_response_think_and_payload(llm_logs: _CaptureLog) -> None:
    store = LlmTraceStore()
    trace_id = store.begin(
        caller="glossary",
        label="块1/2",
        model="demo",
        input_items=2,
        input_bytes=10,
        sources=["a.py:1", "b.py", "c.py", "d.py"],
        chunk_preview="发给模型的片段",
    )
    done = store.finish(
        trace_id,
        status="ok",
        think="先想清楚",
        response_text="术语",
        output_count=1,
        finish_reason="stop",
        input_tokens=3,
        output_tokens=4,
        elapsed_s=1.25,
    )

    assert done is not None
    assert done.status == "ok"
    info = "\n".join(llm_logs.of("INFO"))
    assert f"[LLM][REQ] id={trace_id} caller=glossary label=块1/2 model=demo items=2 bytes=10 sources=a.py:1,b.py,c.py" in info
    assert "d.py" not in info.split("[LLM][REQ]", 1)[1].split("\n", 1)[0]
    assert f"[LLM][RES] id={trace_id} status=ok elapsed=1.250s tokens=3/4 think=4字 out=1 finish=stop" in info
    assert f"[LLM][THINK] id={trace_id} label=块1/2 先想清楚" in info
    assert any(msg.startswith(f"[LLM][PAYLOAD] id={trace_id} ") and "发给模型的片段" in msg for msg in llm_logs.of("DEBUG"))
    assert llm_logs.of("WARNING") == []
    summary = done.to_summary()
    assert summary["has_think"] is True
    assert "chunk_preview" not in summary
    assert summary["ttft_ms"] is None
    assert summary["http_status"] is None
    assert summary["attempt"] == 1
    assert done.to_detail()["chunk_preview"] == "发给模型的片段"
    assert done.to_detail()["attempt"] == 1


def test_think_log_truncates_and_zero_means_full(llm_logs: _CaptureLog) -> None:
    store = LlmTraceStore()
    long_think = "测" * 2001
    trace_id = store.begin(caller="agent", label="长思考")
    store.finish(trace_id, status="ok", think=long_think, response_text="ok")
    logged = next(msg for msg in llm_logs.of("INFO") if "[LLM][THINK]" in msg)
    assert ("测" * 2000) in logged
    assert ("测" * 2001) not in logged
    assert "...(共 2001 字，完整见 trace 详情)" in logged
    assert store.get(trace_id).think == long_think

    llm_logs.lines.clear()
    full = "测" * 2500
    trace_id = store.begin(caller="agent")
    store.finish(
        trace_id,
        status="ok",
        think=full,
        response_text="ok",
        config=SimpleNamespace(llm_trace_log_think_chars=0, llm_trace_save_full=False),
    )
    logged = next(msg for msg in llm_logs.of("INFO") if "[LLM][THINK]" in msg)
    assert full in logged
    assert "完整见 trace 详情" not in logged


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    (
        ({"status": "warning", "warning_reason": "解析失败"}, "解析失败"),
        ({"status": "error", "error_message": "上游超时"}, "上游超时"),
        ({"status": "ok", "finish_reason": "length"}, "finish_reason=length"),
        ({"status": "ok", "empty_response": True}, "空响应"),
        ({"status": "ok", "response_text": "[]"}, "空结果"),
        ({"status": "ok", "parse_failed": True}, "解析失败"),
        ({"status": "ok", "candidates_rejected": True}, "候选被拒"),
        ({"status": "ok", "retry": True}, "重试"),
        ({"status": "ok", "upstream_error": True}, "上游错误"),
    ),
)
def test_warning_conditions_log_response_head_and_think_tail(
    llm_logs: _CaptureLog,
    kwargs: dict,
    reason: str,
) -> None:
    options = dict(kwargs)
    response = options.pop("response_text", "R" + ("x" * 400))
    think = ("y" * 400) + "THINKTAIL"
    store = LlmTraceStore()
    trace_id = store.begin(caller="glossary", chunk_preview="chunk")
    done = store.finish(trace_id, think=think, response_text=response, **options)

    assert done is not None
    assert done.status in {"warning", "error"}
    warn = next(msg for msg in llm_logs.of("WARNING") if msg.startswith("[LLM][WARN]"))
    assert f"id={trace_id}" in warn
    assert "reason=" in warn and reason in warn
    assert "返回: " in warn
    assert response[:300] in warn
    assert "思考末尾: " in warn
    assert think[-300:] in warn
    if len(response) > 300:
        assert response not in warn
    if len(think) > 300:
        assert think not in warn


def test_memory_caps_and_save_full_json(monkeypatch: pytest.MonkeyPatch, tmp_path, llm_logs: _CaptureLog) -> None:
    monkeypatch.setattr(
        "module.Engine.LlmTrace.get_app_paths",
        lambda: SimpleNamespace(log_path=tmp_path),
    )
    config = SimpleNamespace(llm_trace_save_full=True, llm_trace_log_think_chars=20)
    chunk = "片" * 30 + "b" * (40 * 1024)
    think = "思" + "a" * (70 * 1024)
    response = "返" + "c" * (40 * 1024)
    store = LlmTraceStore()
    trace_id = store.begin(caller="workbench_worldbook", chunk_preview=chunk, config=config)
    store.finish(
        trace_id,
        status="ok",
        think=think,
        response_text=response,
        config=config,
    )

    stored = store.get(trace_id)
    assert stored is not None
    assert len(stored.chunk_preview.encode("utf-8")) <= CHUNK_PREVIEW_BYTES
    assert len(stored.think.encode("utf-8")) <= THINK_BYTES
    assert len(stored.response_text.encode("utf-8")) <= RESPONSE_BYTES

    files = list(tmp_path.joinpath("llm").rglob("*.json"))
    assert len(files) == 1
    assert files[0].name == f"{trace_id}.json"
    raw = files[0].read_text(encoding="utf-8")
    assert "片" in raw
    payload = json.loads(raw)
    assert payload["chunk_preview"] == chunk
    assert payload["think"] == think
    assert payload["response_text"] == response
    assert payload["caller"] == "workbench_worldbook"
    assert any("...(共 " in msg and "完整见 trace 详情" in msg for msg in llm_logs.of("INFO"))


def test_save_full_off_does_not_touch_disk(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    def explode():
        raise AssertionError("save_full 关闭时不应读日志目录")

    monkeypatch.setattr("module.Engine.LlmTrace.get_app_paths", explode)
    store = LlmTraceStore()
    trace_id = store.begin(caller="agent", chunk_preview="hi")
    store.finish(
        trace_id,
        response_text="yo",
        think="t",
        config=SimpleNamespace(llm_trace_save_full=False),
    )
    assert not (tmp_path / "llm").exists()


def test_save_full_disk_error_does_not_raise(monkeypatch: pytest.MonkeyPatch, tmp_path, llm_logs: _CaptureLog) -> None:
    blocked = tmp_path / "not-a-directory"
    blocked.write_text("x", encoding="utf-8")
    monkeypatch.setattr(
        "module.Engine.LlmTrace.get_app_paths",
        lambda: SimpleNamespace(log_path=blocked),
    )
    store = LlmTraceStore()
    config = SimpleNamespace(llm_trace_save_full=True, llm_trace_log_think_chars=100)
    trace_id = store.begin(caller="agent", chunk_preview="hi", config=config)
    done = store.finish(trace_id, response_text="yo", think="思考", config=config)

    assert done is not None
    assert done.status == "ok"
    assert any("落盘失败" in msg for msg in llm_logs.of("WARNING"))


def _system_router():
    """只加载 system 路由。

    ``import api`` 会执行包初始化并拉起全部路由，当前环境没有 python-multipart 时
    会在上传接口处失败。这里补一个带 __path__ 的空包，让 system.py 仍按包路径导入。
    """

    import sys
    import types
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    if "api" not in sys.modules:
        package = types.ModuleType("api")
        package.__path__ = [str(root / "api")]
        package.__package__ = "api"
        sys.modules["api"] = package
    if "api.routes" not in sys.modules:
        routes = types.ModuleType("api.routes")
        routes.__path__ = [str(root / "api" / "routes")]
        routes.__package__ = "api.routes"
        sys.modules["api.routes"] = routes
    from api.routes.system import router

    return router


def test_llm_trace_routes_list_filter_and_detail() -> None:
    router = _system_router()

    store = get_llm_trace_store()
    store.clear()
    app = FastAPI()
    app.include_router(router)
    try:
        with TestClient(app) as client:
            glossary = store.begin(caller="glossary", label="块1", model="m", chunk_preview="术语片段")
            store.finish(glossary, status="ok", think="术语思考", response_text="候选", output_count=1)
            world = store.begin(caller="workbench_worldbook", chunk_preview="世界观")
            store.finish(world, status="warning", warning_reason="空响应", empty_response=True, response_text="")
            failed = store.begin(caller="translate", chunk_preview="句子")
            store.finish(failed, status="error", error_message="上游错误", response_text="半截")

            listed = client.get("/api/system/llm-traces")
            assert listed.status_code == 200
            body = listed.json()
            assert body["total"] == 3
            assert [item["trace_id"] for item in body["items"]] == [failed, world, glossary]
            assert "chunk_preview" not in body["items"][0]
            assert body["items"][2]["has_think"] is True
            assert body["items"][1]["warning_reason"]

            limited = client.get("/api/system/llm-traces", params={"limit": 1, "caller": "glossary"})
            assert limited.status_code == 200
            limited_body = limited.json()
            assert limited_body["total"] == 1
            assert limited_body["items"][0]["trace_id"] == glossary

            errors = client.get("/api/system/llm-traces", params={"status": "error"})
            assert errors.json()["total"] == 1
            assert errors.json()["items"][0]["caller"] == "translate"

            missing = client.get("/api/system/llm-traces/does-not-exist")
            assert missing.status_code == 404

            detail = client.get(f"/api/system/llm-traces/{glossary}")
            assert detail.status_code == 200
            payload = detail.json()
            assert payload["chunk_preview"] == "术语片段"
            assert payload["think"] == "术语思考"
            assert payload["response_text"] == "候选"
            assert payload["warning_reason"] == ""
            assert payload["ttft_ms"] is None
            assert payload["http_status"] is None
            assert payload["attempt"] == 1
            assert body["items"][0]["attempt"] == 1
    finally:
        store.clear()


def test_task_requester_retry_is_warning_and_records_trace(monkeypatch: pytest.MonkeyPatch, llm_logs: _CaptureLog) -> None:
    get_llm_trace_store().clear()
    clock = {"now": 0.0}

    def monotonic() -> float:
        return clock["now"]

    def sleep(seconds: float) -> None:
        clock["now"] += float(seconds)

    monkeypatch.setattr("module.Engine.TaskRequester.time.monotonic", monotonic)
    monkeypatch.setattr("module.Engine.TaskRequester.time.sleep", sleep)
    monkeypatch.setattr(TaskRequester, "is_cancel_requested", classmethod(lambda cls: False))

    requester = TaskRequester(
        Config(),
        {
            "api_key": ["test-key"],
            "api_url": "https://example.invalid",
            "api_format": Base.APIFormat.OPENAI,
            "model": "test-model",
            "thinking": False,
        },
        1,
    )

    def request_openai(messages, thinking_level, args, *, response_shape):
        del messages, thinking_level, args, response_shape
        requester.last_error_message = "连接超时"
        return True, "想过", None, None, None

    monkeypatch.setattr(requester, "request_openai", request_openai)
    result = requester.request([{"role": "user", "content": "你好"}])

    assert result[0] is True
    warnings = llm_logs.of("WARNING")
    assert any("请求失败，1秒后重试" in msg and "连接超时" in msg for msg in warnings)
    assert any("请求失败，2秒后重试" in msg and "连接超时" in msg for msg in warnings)
    assert all("秒后重试" not in msg for msg in llm_logs.of("DEBUG"))
    assert any(msg.startswith("[LLM][WARN]") and "重试" in msg and "想过" in msg for msg in warnings)
    traces = get_llm_trace_store().list_recent(caller="translate")
    assert len(traces) == 1
    assert traces[0].status == "error"
    assert "连接超时" in traces[0].error_message
    get_llm_trace_store().clear()


def test_translate_trace_keeps_short_preview(monkeypatch: pytest.MonkeyPatch) -> None:
    get_llm_trace_store().clear()
    monkeypatch.setattr(TaskRequester, "is_cancel_requested", classmethod(lambda cls: False))
    requester = TaskRequester(
        Config(),
        {
            "api_key": ["test-key"],
            "api_url": "https://example.invalid",
            "api_format": Base.APIFormat.OPENAI,
            "model": "test-model",
            "thinking": False,
        },
        0,
    )
    content = "字" * 5000

    def request_openai(messages, thinking_level, args, *, response_shape):
        del messages, thinking_level, args, response_shape
        return False, "思考摘要", "译文", 8, 9

    monkeypatch.setattr(requester, "request_openai", request_openai)
    result = requester.request([{"role": "user", "content": content}])

    assert result == (False, "思考摘要", "译文", 8, 9)
    trace = get_llm_trace_store().list_recent(caller="translate")[0]
    assert len(trace.chunk_preview.encode("utf-8")) <= 8 * 1024
    assert trace.chunk_preview.startswith("user: ")
    assert trace.input_bytes > 8 * 1024
    assert trace.think == "思考摘要"
    assert trace.response_text == "译文"
    assert trace.input_tokens == 8
    assert trace.output_tokens == 9
    assert trace.status == "ok"
    assert trace.label == "第1轮"
    assert result == (False, "思考摘要", "译文", 8, 9)
    get_llm_trace_store().clear()


def test_agent_trace_records_success_failure_and_can_opt_out(monkeypatch: pytest.MonkeyPatch, llm_logs: _CaptureLog) -> None:
    get_llm_trace_store().clear()
    requester = AgentRequester(
        Config(),
        {
            "api_key": ["test-key"],
            "api_url": "https://example.invalid/v1",
            "api_format": Base.APIFormat.OPENAI,
            "model": "test-model",
        },
    )
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **_kwargs: SimpleNamespace(
                    choices=[SimpleNamespace(
                        message=SimpleNamespace(
                            content="已读取",
                            reasoning_content="因为所以",
                            tool_calls=[],
                        ),
                        finish_reason="stop",
                    )],
                    usage=SimpleNamespace(prompt_tokens=3, completion_tokens=4),
                ),
            ),
        ),
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    result = requester.request_text(
        [{"role": "user", "content": "查看项目"}],
        trace_caller="glossary",
    )
    assert result.success is True
    traces = get_llm_trace_store().list_recent(caller="glossary")
    assert len(traces) == 1
    assert traces[0].status == "ok"
    assert traces[0].think == "因为所以"
    assert traces[0].response_text == "已读取"
    assert traces[0].input_tokens == 3
    assert traces[0].output_tokens == 4
    assert any("[LLM][THINK]" in msg and "因为所以" in msg for msg in llm_logs.of("INFO"))

    llm_logs.lines.clear()
    skipped = requester.request_text(
        [{"role": "user", "content": "不要记"}],
        record_trace=False,
    )
    assert skipped.success is True
    assert get_llm_trace_store().list_recent() == traces
    assert not any("[LLM][REQ]" in msg for msg in llm_logs.of("INFO"))

    failed = AgentRequester(
        Config(),
        {
            "api_key": ["test-key"],
            "api_url": "http://localhost",
            "api_format": Base.APIFormat.GOOGLEFREE,
            "model": "free",
        },
    )
    outcome = failed.request_tools([], [], trace_caller="agent")
    assert outcome.success is False
    recorded = get_llm_trace_store().list_recent(caller="agent", status="error")
    assert recorded
    assert recorded[0].error_message
    assert any(msg.startswith("[LLM][WARN]") for msg in llm_logs.of("WARNING"))
    get_llm_trace_store().clear()


def test_evict_preserves_running_trace_when_finished_traces_exist() -> None:
    store = LlmTraceStore(capacity=2)
    slow = store.begin(caller="workbench_worldbook", label="slow", log=False)
    fast1 = store.begin(caller="translate", label="f1", log=False)
    store.finish(fast1, status="ok", response_text="ok", log=False)
    fast2 = store.begin(caller="translate", label="f2", log=False)
    store.finish(fast2, status="ok", response_text="ok", log=False)

    assert store.get(slow) is not None
    assert store.get(fast1) is None
    assert store.get(fast2) is not None
    closed = store.finish(slow, status="ok", think="慢请求思考", response_text="done", log=False)
    assert closed is not None and closed.think == "慢请求思考"


def test_default_trace_limits_are_relaxed() -> None:
    config = Config()
    assert config.llm_trace_think_bytes == 64 * 1024
    assert config.llm_trace_chunk_preview_bytes == 32 * 1024
    assert config.llm_trace_response_bytes == 32 * 1024
    assert config.llm_trace_translate_preview_bytes == 8 * 1024
    assert THINK_BYTES == 64 * 1024
    assert CHUNK_PREVIEW_BYTES == 32 * 1024
    assert RESPONSE_BYTES == 32 * 1024


def test_config_limits_override_memory_and_translate_preview(monkeypatch: pytest.MonkeyPatch) -> None:
    store = LlmTraceStore()
    config = SimpleNamespace(
        llm_trace_think_bytes=8,
        llm_trace_chunk_preview_bytes=6,
        llm_trace_response_bytes=5,
        llm_trace_log_think_chars=2000,
        llm_trace_save_full=False,
    )
    trace_id = store.begin(caller="agent", chunk_preview="abcdefghij", config=config, log=False)
    store.append_think(trace_id, "1234567890")
    stored = store.get(trace_id)
    assert stored is not None
    assert stored.chunk_preview == "abcdef"
    assert stored.think == "12345678"
    done = store.finish(trace_id, think="1234567890", response_text="xyzxyz", config=config, log=False)
    assert done is not None
    assert done.think == "12345678"
    assert done.response_text == "xyzxy"

    get_llm_trace_store().clear()
    monkeypatch.setattr(TaskRequester, "is_cancel_requested", classmethod(lambda cls: False))
    requester = TaskRequester(
        Config(llm_trace_translate_preview_bytes=8),
        {
            "api_key": ["test-key"],
            "api_url": "https://example.invalid",
            "api_format": Base.APIFormat.OPENAI,
            "model": "test-model",
            "thinking": False,
        },
        0,
    )
    monkeypatch.setattr(
        requester,
        "request_openai",
        lambda *args, **kwargs: (False, "思考", "译文", 1, 1),
    )
    requester.request([{"role": "user", "content": "字" * 50}])
    preview = get_llm_trace_store().list_recent(caller="translate")[0].chunk_preview
    assert len(preview.encode("utf-8")) <= 8
    get_llm_trace_store().clear()


def test_save_full_redacts_secrets_on_disk_only(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setattr(
        "module.Engine.LlmTrace.get_app_paths",
        lambda: SimpleNamespace(log_path=tmp_path),
    )
    secret = "sk-1234567890abcdefghijklmnop"
    config = SimpleNamespace(llm_trace_save_full=True, llm_trace_log_think_chars=2000)
    store = LlmTraceStore()
    chunk = f"prompt {secret} 普通原文"
    think = f"think {secret}"
    response = f"resp {secret}"
    trace_id = store.begin(caller="agent", chunk_preview=chunk, config=config)
    store.finish(trace_id, think=think, response_text=response, config=config)

    stored = store.get(trace_id)
    assert stored is not None
    assert secret in stored.chunk_preview
    assert secret in stored.think
    assert secret in stored.response_text
    payload = json.loads(next(tmp_path.joinpath("llm").rglob("*.json")).read_text(encoding="utf-8"))
    assert secret not in payload["chunk_preview"]
    assert secret not in payload["think"]
    assert secret not in payload["response_text"]
    assert "普通原文" in payload["chunk_preview"]
    assert "sk-***" in payload["chunk_preview"]


def test_save_full_cleans_expired_day_directories(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setattr(
        "module.Engine.LlmTrace.get_app_paths",
        lambda: SimpleNamespace(log_path=tmp_path),
    )
    llm_root = tmp_path / "llm"
    old_dir = llm_root / "2020-01-01"
    old_dir.mkdir(parents=True)
    (old_dir / "old.json").write_text("{}", encoding="utf-8")
    keep_dir = llm_root / "2099-01-01"
    keep_dir.mkdir()
    (keep_dir / "keep.json").write_text("{}", encoding="utf-8")
    config = SimpleNamespace(
        llm_trace_save_full=True,
        llm_trace_log_think_chars=20,
        llm_trace_save_full_keep_days=7,
    )
    store = LlmTraceStore()
    trace_id = store.begin(caller="agent", chunk_preview="hi", config=config)
    store.finish(trace_id, response_text="yo", think="t", config=config)
    assert not old_dir.exists()
    assert keep_dir.exists()

    disabled = SimpleNamespace(
        llm_trace_save_full=True,
        llm_trace_log_think_chars=20,
        llm_trace_save_full_keep_days=0,
    )
    stale = llm_root / "2019-01-01"
    stale.mkdir()
    (stale / "stale.json").write_text("{}", encoding="utf-8")
    trace_id = store.begin(caller="agent", chunk_preview="hi", config=disabled)
    store.finish(trace_id, response_text="yo", think="t", config=disabled)
    assert stale.exists()


def test_translate_trace_records_finish_reason_and_context_overflow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_llm_trace_store().clear()
    monkeypatch.setattr(TaskRequester, "is_cancel_requested", classmethod(lambda cls: False))
    requester = TaskRequester(
        Config(),
        {
            "api_key": ["test-key"],
            "api_url": "https://example.invalid",
            "api_format": Base.APIFormat.OPENAI,
            "model": "test-model",
            "thinking": False,
        },
        0,
    )

    def request_openai(messages, thinking_level, args, *, response_shape):
        del messages, thinking_level, args, response_shape
        requester.last_finish_reason = "length"
        return False, "思考", "半截", 3, 4

    monkeypatch.setattr(requester, "request_openai", request_openai)
    result = requester.request([{"role": "user", "content": "Hello"}])
    assert result == (False, "思考", "半截", 3, 4)
    assert requester.last_finish_reason == "length"
    assert requester.last_request_metrics.get("finish_reason") == "length"
    trace = get_llm_trace_store().list_recent(caller="translate")[0]
    assert trace.finish_reason == "length"
    assert "finish_reason=length" in trace.warning_reason

    get_llm_trace_store().clear()
    overflow = TaskRequester(
        Config(),
        {
            "api_key": ["test-key"],
            "api_url": "https://example.invalid",
            "api_format": Base.APIFormat.OPENAI,
            "model": "test-model",
            "thinking": False,
            "context_window_tokens": 32,
            "max_output_tokens": 16,
        },
        0,
    )
    overflow.config.max_output_tokens = 16
    monkeypatch.setattr(overflow, "request_openai", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("should not call")))
    monkeypatch.setattr(overflow, "warning", lambda *args, **kwargs: None)
    failed = overflow.request([{"role": "user", "content": "Hello " * 80}])
    assert failed[0] is True
    assert overflow.last_finish_reason == "context_length_exceeded"
    recorded = get_llm_trace_store().list_recent(caller="translate")[0]
    assert recorded.status == "error"
    assert recorded.finish_reason == "context_length_exceeded"
    assert "context_length_exceeded" in recorded.warning_reason
    assert "上游错误" not in recorded.warning_reason
    get_llm_trace_store().clear()


def test_debug_payload_is_capped_and_redacts_secrets(llm_logs: _CaptureLog) -> None:
    store = LlmTraceStore(capacity=4)
    secret_a = "sk-1234567890abcdefghijklmnop"
    secret_b = "Bearer tok_secret_abcdefghijklmno"
    huge_payload = f"auth={secret_b} key={secret_a} " + ("A" * 40000)
    tid = store.begin(caller="glossary", label="big", chunk_preview=huge_payload)
    store.finish(
        tid,
        status="warning",
        think=f"token {secret_b}",
        response_text=f"leaked {secret_a}",
        warning_reason=f"upstream {secret_a}",
    )

    debug_lines = llm_logs.of("DEBUG")
    assert len(debug_lines) == 1
    assert "已截断" in debug_lines[0]
    assert len(debug_lines[0].encode("utf-8")) < CHUNK_PREVIEW_BYTES + 1024
    all_logs = "\n".join(msg for _lvl, msg in llm_logs.lines)
    assert secret_a not in all_logs
    assert "tok_secret_abcdefghijklmno" not in all_logs


def test_note_warning_upgrades_ok_trace_and_workbench_parse_failure_logs_warning(
    monkeypatch: pytest.MonkeyPatch,
    llm_logs: _CaptureLog,
) -> None:
    from module.Workbench.AnalysisService import AnalysisServiceError, WorkbenchAnalysisService

    get_llm_trace_store().clear()
    service = WorkbenchAnalysisService()
    monkeypatch.setattr(
        TaskRequester,
        "request",
        lambda self, messages, *, response_shape="none": (False, "分析思考", "not valid json {{{", 12, 8),
    )
    with pytest.raises(AnalysisServiceError) as exc_info:
        service.generate_worldbook_draft(
            Config(),
            {"api_format": Base.APIFormat.OPENAI, "api_url": "https://example.invalid", "model": "m"},
            "current",
            [],
            [],
        )
    tid = exc_info.value.trace_id
    assert tid
    record = get_llm_trace_store().get(tid)
    assert record is not None
    assert record.status == "warning"
    assert "世界观草稿解析失败" in record.warning_reason
    assert any("[LLM][WARN]" in msg and tid in msg for msg in llm_logs.of("WARNING"))
    get_llm_trace_store().clear()


def test_cancelled_translate_trace_closes_without_warning_spam(
    monkeypatch: pytest.MonkeyPatch,
    llm_logs: _CaptureLog,
) -> None:
    get_llm_trace_store().clear()
    monkeypatch.setattr(TaskRequester, "is_cancel_requested", classmethod(lambda cls: True))
    requester = TaskRequester(
        Config(),
        {
            "api_key": ["test-key"],
            "api_url": "https://example.invalid",
            "api_format": Base.APIFormat.OPENAI,
            "model": "test-model",
            "thinking": False,
        },
        0,
    )
    requester.request([{"role": "user", "content": "Hello"}])
    traces = get_llm_trace_store().list_recent(caller="translate")
    assert len(traces) == 1
    assert traces[0].status == "warning"
    assert "用户取消" in traces[0].warning_reason
    assert not llm_logs.of("WARNING")
    get_llm_trace_store().clear()


def test_glossary_timeout_chunk_preserves_trace_id(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    import threading
    import module.Extract.GlossaryCandidateService as glossary_module
    from module.Extract.GlossaryCandidateService import GlossaryCandidateService

    get_llm_trace_store().clear()
    release = threading.Event()
    game = tmp_path / "game"
    game.mkdir()
    (game / "story.rpy").write_text('e "Luma walked into Eastwatch."\n', encoding="utf-8")

    class HangingRequester:
        def __init__(self, *args, **kwargs):
            pass

        def request_text(self, messages, on_text_delta=None, on_reasoning_delta=None, **kwargs):
            if callable(on_reasoning_delta):
                on_reasoning_delta("超时前的部分思考")
            release.wait(timeout=1.5)
            return SimpleNamespace(success=False, text="", error_code="CANCELLED", error_message="cancelled")

        def cancel(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(glossary_module, "AgentRequester", HangingRequester)
    svc = GlossaryCandidateService(
        config=Config(),
        target_path=game,
        platform={"api_format": "OpenAI", "api_url": "http://localhost", "model": "fake"},
    )
    svc.CHUNK_CONCURRENCY = 1
    svc.CHUNK_TIMEOUT_SECONDS = 0.08
    svc.CLOSE_TIMEOUT_SECONDS = 0.05
    try:
        svc.run()
        recent = svc.progress.snapshot()["recent_chunks"]
        assert recent and recent[0]["trace_id"]
        trace = get_llm_trace_store().get(recent[0]["trace_id"])
        assert trace is not None
        assert trace.status == "error"
        assert "超时前的部分思考" in trace.think
    finally:
        release.set()
        get_llm_trace_store().clear()


def test_summary_detail_and_store_metrics_defaults_and_updates() -> None:
    store = LlmTraceStore()
    trace_id = store.begin(caller="agent", label="metrics", log=False)
    running = store.get(trace_id)
    assert running is not None
    assert running.ttft_ms is None
    assert running.http_status is None
    assert running.attempt == 1

    store.note_ttft(trace_id, 12.3456)
    store.note_http_status(trace_id, 200)
    store.note_attempt(trace_id, 2)
    store.update_metrics("missing", ttft_ms=1, http_status=500, attempt=9)
    store.note_ttft("missing", 3)
    updated = store.get(trace_id)
    assert updated is not None
    assert updated.ttft_ms == 12.346
    assert updated.http_status == 200
    assert updated.attempt == 2

    done = store.finish(trace_id, status="ok", response_text="ok", log=False)
    assert done is not None
    summary = done.to_summary()
    detail = done.to_detail()
    assert summary["ttft_ms"] == 12.346
    assert summary["http_status"] == 200
    assert summary["attempt"] == 2
    assert detail["ttft_ms"] == 12.346
    assert detail["http_status"] == 200
    assert detail["attempt"] == 2

    other = store.begin(caller="translate", log=False)
    finished = store.finish(
        other,
        status="ok",
        response_text="译文",
        ttft_ms=8.5,
        http_status=201,
        attempt=3,
        log=False,
    )
    assert finished is not None
    assert finished.to_summary()["ttft_ms"] == 8.5
    assert finished.to_detail()["http_status"] == 201
    assert finished.attempt == 3


def test_translate_trace_records_attempt_ttft_and_http_status(monkeypatch: pytest.MonkeyPatch) -> None:
    get_llm_trace_store().clear()
    monkeypatch.setattr(TaskRequester, "is_cancel_requested", classmethod(lambda cls: False))
    requester = TaskRequester(
        Config(),
        {
            "api_key": ["test-key"],
            "api_url": "https://example.invalid",
            "api_format": Base.APIFormat.OPENAI,
            "model": "test-model",
            "thinking": False,
        },
        0,
    )

    class Stream:
        response = SimpleNamespace(status_code=200)

        def __iter__(self):
            yield SimpleNamespace(
                choices=[SimpleNamespace(
                    finish_reason="stop",
                    delta=SimpleNamespace(reasoning_content="想", content="译文"),
                )],
                usage=None,
            )

        def close(self) -> None:
            return None

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **_kwargs: Stream())),
    )
    monkeypatch.setattr(TaskRequester, "get_client", classmethod(lambda cls, **_kwargs: client))
    monkeypatch.setattr(requester, "generate_openai_args", lambda *args, **kwargs: {"model": "test-model", "messages": []})

    result = requester.request([{"role": "user", "content": "Hello"}])
    assert result[0] is False
    trace = get_llm_trace_store().list_recent(caller="translate")[0]
    assert trace.attempt == 1
    assert trace.http_status == 200
    assert trace.ttft_ms is not None and trace.ttft_ms >= 0
    get_llm_trace_store().clear()


def test_translate_retry_increments_attempt_and_keeps_error_status(monkeypatch: pytest.MonkeyPatch) -> None:
    get_llm_trace_store().clear()
    clock = {"now": 0.0}
    monkeypatch.setattr("module.Engine.TaskRequester.time.monotonic", lambda: clock["now"])
    monkeypatch.setattr("module.Engine.TaskRequester.time.sleep", lambda seconds: clock.__setitem__("now", clock["now"] + float(seconds)))
    monkeypatch.setattr(TaskRequester, "is_cancel_requested", classmethod(lambda cls: False))
    requester = TaskRequester(
        Config(),
        {
            "api_key": ["test-key"],
            "api_url": "https://example.invalid",
            "api_format": Base.APIFormat.OPENAI,
            "model": "test-model",
            "thinking": False,
        },
        0,
    )
    calls = {"n": 0}

    def request_openai(messages, thinking_level, args, *, response_shape):
        del messages, thinking_level, args, response_shape
        calls["n"] += 1
        if calls["n"] == 1:
            error = RuntimeError("upstream")
            error.status_code = 503
            requester._record_request_failure(error)
            return True, None, None, None, None
        requester._note_http_status(200)
        return False, "", "译文", 1, 1

    monkeypatch.setattr(requester, "request_openai", request_openai)
    monkeypatch.setattr(requester, "warning", lambda *args, **kwargs: None)
    result = requester.request([{"role": "user", "content": "Hello"}])
    assert result[0] is False
    trace = get_llm_trace_store().list_recent(caller="translate")[0]
    assert trace.attempt == 2
    assert trace.http_status == 200
    get_llm_trace_store().clear()


def test_httpx_observer_records_success_status() -> None:
    import httpx

    from module.Engine.LlmTrace import (
        attach_sdk_http_observer,
        consume_http_observation,
        reset_http_observation,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(201, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert attach_sdk_http_observer(client) is True
    assert attach_sdk_http_observer(client) is True
    assert client.event_hooks["response"].count(_on_httpx_response) == 1
    reset_http_observation()
    response = client.get("https://example.invalid/ok")
    assert response.status_code == 201
    status, headers_at = consume_http_observation()
    client.close()
    assert status == 201
    assert headers_at is not None


def test_httpx_observer_skips_unknown_sdk_client_without_raising() -> None:
    from module.Engine.LlmTrace import attach_sdk_http_observer

    class BareSdk:
        pass

    class BoomSdk:
        @property
        def _client(self):
            raise RuntimeError("sdk internals changed")

        @property
        def _api_client(self):
            raise RuntimeError("sdk internals changed")

    assert attach_sdk_http_observer(BareSdk()) is False
    assert attach_sdk_http_observer(BoomSdk()) is False
    assert attach_sdk_http_observer(None) is False


def test_httpx_observer_finds_nested_google_style_client() -> None:
    import httpx

    from module.Engine.LlmTrace import (
        attach_sdk_http_observer,
        consume_http_observation,
        reset_http_observation,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(204)

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    sdk = SimpleNamespace(_api_client=SimpleNamespace(_httpx_client=http_client))
    assert attach_sdk_http_observer(sdk) is True
    reset_http_observation()
    response = http_client.get("https://example.invalid/ok")
    status, _headers_at = consume_http_observation()
    http_client.close()
    assert response.status_code == 204
    assert status == 204


def test_translate_request_continues_when_httpx_observer_cannot_attach(monkeypatch: pytest.MonkeyPatch) -> None:
    from module.Engine.LlmTrace import attach_sdk_http_observer

    get_llm_trace_store().clear()
    monkeypatch.setattr(TaskRequester, "is_cancel_requested", classmethod(lambda cls: False))
    requester = TaskRequester(
        Config(),
        {
            "api_key": ["test-key"],
            "api_url": "https://example.invalid",
            "api_format": Base.APIFormat.OPENAI,
            "model": "test-model",
            "thinking": False,
        },
        0,
    )
    class Stream:
        def __iter__(self):
            yield SimpleNamespace(
                choices=[SimpleNamespace(
                    finish_reason="stop",
                    delta=SimpleNamespace(reasoning_content="", content="译文"),
                )],
                usage=None,
            )

        def close(self) -> None:
            return None

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **_kwargs: Stream())),
    )
    assert attach_sdk_http_observer(client) is False
    monkeypatch.setattr(TaskRequester, "get_client", classmethod(lambda cls, **_kwargs: client))
    monkeypatch.setattr(requester, "generate_openai_args", lambda *args, **kwargs: {"model": "test-model", "messages": []})

    result = requester.request([{"role": "user", "content": "Hello"}])
    assert result[0] is False
    trace = get_llm_trace_store().list_recent(caller="translate")[0]
    assert trace.http_status is None
    get_llm_trace_store().clear()


def test_google_stream_records_http_status_after_lazy_iteration(monkeypatch: pytest.MonkeyPatch) -> None:
    from module.Engine.LlmTrace import note_http_observation

    get_llm_trace_store().clear()
    monkeypatch.setattr(TaskRequester, "is_cancel_requested", classmethod(lambda cls: False))
    requester = TaskRequester(
        Config(),
        {
            "api_key": ["test-key"],
            "api_url": "https://example.invalid",
            "api_format": Base.APIFormat.GOOGLE,
            "model": "gemini-2.5-flash",
            "thinking": False,
        },
        0,
    )

    class Stream:
        def __iter__(self):
            note_http_observation(200)
            yield SimpleNamespace(
                candidates=[SimpleNamespace(
                    finish_reason="STOP",
                    content=SimpleNamespace(
                        parts=[SimpleNamespace(text='{"translations":[]}', thought=False)],
                    ),
                )],
                usage_metadata=SimpleNamespace(prompt_token_count=1, total_token_count=2),
                prompt_feedback=None,
            )

        def close(self) -> None:
            return None

    client = SimpleNamespace(models=SimpleNamespace(generate_content_stream=lambda **_kwargs: Stream()))
    monkeypatch.setattr(TaskRequester, "get_client", classmethod(lambda cls, **_kwargs: client))
    monkeypatch.setattr(requester, "generate_google_args", lambda *args, **kwargs: {})

    requester.request([{"role": "user", "content": "Hello"}])
    trace = get_llm_trace_store().list_recent(caller="translate")[0]
    assert trace.http_status == 200
    assert trace.ttft_ms is not None and trace.ttft_ms >= 0
    get_llm_trace_store().clear()


def test_googlefree_nonstream_uses_header_ttft_when_observed(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    from base.BaseLanguage import BaseLanguage
    from module.Engine.LlmTrace import note_http_observation

    get_llm_trace_store().clear()
    monkeypatch.setattr(TaskRequester, "is_cancel_requested", classmethod(lambda cls: False))
    requester = TaskRequester(
        Config(source_language=BaseLanguage.Enum.EN, target_language=BaseLanguage.Enum.ZH),
        {
            "api_key": ["no_key_required"],
            "api_url": "",
            "api_format": Base.APIFormat.GOOGLEFREE,
            "model": "free",
            "thinking": False,
        },
        0,
    )

    class FakeItem:
        def __init__(self, text: str) -> None:
            self.translatedText = text

    class FakeClient:
        def translate(self, q, **kwargs):
            del kwargs
            note_http_observation(200)
            time.sleep(0.06)
            return [FakeItem(f"T:{v}") for v in q]

    monkeypatch.setattr(TaskRequester, "get_client", classmethod(lambda cls, **_kwargs: FakeClient()))
    result = requester.request([{
        "role": "user",
        "content": '```jsonline\n{"0": "hello"}\n```',
    }])
    assert result[0] is False
    trace = get_llm_trace_store().list_recent(caller="translate")[0]
    assert trace.http_status == 200
    assert trace.ttft_ms is not None
    assert trace.ttft_ms < 40
    get_llm_trace_store().clear()


def test_googlefree_nonstream_falls_back_to_elapsed_ttft(monkeypatch: pytest.MonkeyPatch) -> None:
    from base.BaseLanguage import BaseLanguage

    get_llm_trace_store().clear()
    monkeypatch.setattr(TaskRequester, "is_cancel_requested", classmethod(lambda cls: False))
    requester = TaskRequester(
        Config(source_language=BaseLanguage.Enum.EN, target_language=BaseLanguage.Enum.ZH),
        {
            "api_key": ["no_key_required"],
            "api_url": "",
            "api_format": Base.APIFormat.GOOGLEFREE,
            "model": "free",
            "thinking": False,
        },
        0,
    )

    class FakeItem:
        def __init__(self, text: str) -> None:
            self.translatedText = text

    class FakeClient:
        def translate(self, q, **kwargs):
            del kwargs
            return [FakeItem(f"T:{v}") for v in q]

    monkeypatch.setattr(TaskRequester, "get_client", classmethod(lambda cls, **_kwargs: FakeClient()))
    result = requester.request([{
        "role": "user",
        "content": '```jsonline\n{"0": "hello"}\n```',
    }])
    assert result[0] is False
    trace = get_llm_trace_store().list_recent(caller="translate")[0]
    assert trace.http_status is None
    assert trace.ttft_ms is not None and trace.ttft_ms >= 0
    get_llm_trace_store().clear()
