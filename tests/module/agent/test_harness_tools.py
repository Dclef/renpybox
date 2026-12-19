"""内置 Agent 完整 Harness 工具单测：路径穿越拦截、tl 快照编辑与回档、词库 CRUD、日志/Trace 观测与计划。"""

from __future__ import annotations

from pathlib import Path

from base.LogManager import LogManager
from module.Agent.ToolDispatcher import ToolDispatcher
from module.Config import Config
from module.Engine.LlmTrace import get_llm_trace_store
from module.Engine.Translator.ProjectAssetsRepository import ProjectAssetsRepository


def _setup_workspace(tmp_path: Path, monkeypatch) -> tuple[Path, Config]:
    monkeypatch.setattr(ProjectAssetsRepository, "_resolve_active_project", lambda self: None)
    project = tmp_path / "my_vn"
    game_dir = project / "game"
    tl_dir = game_dir / "tl" / "chinese"
    tl_dir.mkdir(parents=True)
    (game_dir / "script.rpy").write_text(
        'define a = Character("[mc]")\nlabel start:\n    a "Hello [mc]!"\n    return\n',
        encoding="utf-8",
    )
    (tl_dir / "script.rpy").write_text(
        'translate chinese start_1:\n    # a "Hello [mc]!"\n    a "你好 [mc]！"\n',
        encoding="utf-8",
    )
    (tmp_path / "secret.txt").write_text("TOP_SECRET", encoding="utf-8")

    config = Config()
    config.renpy_project_path = str(project)
    config.renpy_game_folder = str(game_dir)
    config.renpy_tl_folder = str(tl_dir)
    config.renpy_tl_name = "chinese"
    config.input_folder = str(tl_dir)
    config.output_folder = str(project / "RenpyBox_Translation" / "chinese")
    config.cache_use_sqlite = False
    ProjectAssetsRepository.from_config(config).load(config)
    return project, config


def test_source_exploration_and_path_traversal_blocked(tmp_path, monkeypatch):
    project, config = _setup_workspace(tmp_path, monkeypatch)
    dispatcher = ToolDispatcher(config_loader=lambda: config)

    listed = dispatcher.execute("list_project_files", {"subdir": "game", "pattern": "*.rpy"})
    assert listed.success and listed.data["count"] >= 2

    read_ok = dispatcher.execute("read_project_file", {"path": "game/script.rpy", "start_line": 1, "line_count": 10})
    assert read_ok.success and "Hello [mc]!" in read_ok.data["content"]

    grep_ok = dispatcher.execute("grep_project_files", {"pattern": "Hello", "subdir": "game"})
    assert grep_ok.success and grep_ok.data["count"] >= 1

    for bad_path in ("../secret.txt", str(tmp_path / "secret.txt")):
        r_read = dispatcher.execute("read_project_file", {"path": bad_path})
        assert not r_read.success and r_read.code == "PATH_OUTSIDE_PROJECT"
    r_list = dispatcher.execute("list_project_files", {"subdir": ".."})
    assert not r_list.success and r_list.code == "PATH_OUTSIDE_PROJECT"
    r_grep = dispatcher.execute("grep_project_files", {"pattern": "TOP_SECRET", "subdir": ".."})
    assert not r_grep.success and r_grep.code == "PATH_OUTSIDE_PROJECT"


def test_sandbox_blocks_unc_large_file_redos_and_escaped_link(tmp_path, monkeypatch):
    import os
    import time
    import module.Agent.tools.harness_tools as harness_tools_module

    project, config = _setup_workspace(tmp_path, monkeypatch)
    dispatcher = ToolDispatcher(config_loader=lambda: config)

    # 1. UNC / 设备路径与空字节在 realpath 之前被词法拦截，绝不触发网络/外部路径解析
    real_realpath = os.path.realpath

    def guarded_realpath(path):
        text = str(path)
        assert "evil-host" not in text and "secret.txt" not in text, f"realpath touched forbidden path: {text}"
        return real_realpath(path)

    monkeypatch.setattr(harness_tools_module.os.path, "realpath", guarded_realpath)
    for bad_path in (
        r"\\evil-host\share\a.rpy",
        "//evil-host/share/a.rpy",
        r"\\?\C:\Windows\win.ini",
        "game/script.rpy\x00.txt",
        str(tmp_path / "secret.txt"),
    ):
        res = dispatcher.execute("read_project_file", {"path": bad_path})
        assert not res.success and res.code == "PATH_OUTSIDE_PROJECT"

    # 2. 超大文件直接返回 FILE_TOO_LARGE，不整份读入内存
    monkeypatch.setattr(harness_tools_module, "MAX_READ_BYTES", 32)
    big_file = project / "game" / "big.rpy"
    big_file.write_text("x" * 100, encoding="utf-8")
    too_big = dispatcher.execute("read_project_file", {"path": "game/big.rpy"})
    assert not too_big.success and too_big.code == "FILE_TOO_LARGE"

    # 3. 组合爆炸正则必须在超时内返回，不能卡住
    redos_file = project / "game" / "redos.rpy"
    redos_file.write_text("a" * 4096 + "!\n", encoding="utf-8")
    started = time.monotonic()
    grep_res = dispatcher.execute("grep_project_files", {"pattern": "(a+)+$", "subdir": "game"})
    elapsed = time.monotonic() - started
    assert elapsed < 2.0
    assert grep_res.code in {"OK", "GREP_TIMEOUT"}
    if not grep_res.success:
        assert grep_res.code == "GREP_TIMEOUT"
        assert grep_res.data["literal_fallback"] is False

    # 4. 指向项目根目录外的 junction / 目录链接在遍历与读取中均被拦截
    outside_dir = tmp_path / "outside_dir"
    outside_dir.mkdir()
    (outside_dir / "leak.rpy").write_text('a "LEAKED_SECRET"\n', encoding="utf-8")
    link_dir = project / "game" / "escaped_link"
    link_dir.mkdir()
    (link_dir / "leak.rpy").write_text('a "LEAKED_SECRET"\n', encoding="utf-8")

    def fake_realpath_escape(path):
        p = real_realpath(path)
        if os.path.normcase(p).startswith(os.path.normcase(real_realpath(link_dir))):
            return real_realpath(outside_dir) + p[len(real_realpath(link_dir)):]
        return p

    monkeypatch.setattr(harness_tools_module.os.path, "realpath", fake_realpath_escape)
    assert dispatcher.execute("read_project_file", {"path": "game/escaped_link/leak.rpy"}).code == "PATH_OUTSIDE_PROJECT"
    listed = dispatcher.execute("list_project_files", {"subdir": "game"})
    assert listed.success and not any("escaped_link" in item["path"] for item in listed.data["files"])
    grepped = dispatcher.execute("grep_project_files", {"pattern": "LEAKED_SECRET", "subdir": "game"})
    assert grepped.success and grepped.data["count"] == 0


def test_edit_tl_file_snapshot_rollback_and_source_write_forbidden(tmp_path, monkeypatch):
    project, config = _setup_workspace(tmp_path, monkeypatch)
    dispatcher = ToolDispatcher(config_loader=lambda: config)

    unconfirmed_edit = dispatcher.execute(
        "edit_tl_file",
        {"path": "game/tl/chinese/script.rpy", "old_text": "你好 [mc]！", "new_text": "欢迎你，[mc]！"},
    )
    assert not unconfirmed_edit.success and unconfirmed_edit.code == "CONFIRMATION_REQUIRED"

    bad = dispatcher.execute(
        "edit_tl_file",
        {"path": "game/script.rpy", "old_text": "Hello", "new_text": "Hacked"},
        confirmed=True,
    )
    assert not bad.success and bad.code == "WRITE_OUTSIDE_TL_FORBIDDEN"
    assert "Hello" in (project / "game" / "script.rpy").read_text(encoding="utf-8")

    tl_file = project / "game" / "tl" / "chinese" / "script.rpy"
    original_text = tl_file.read_text(encoding="utf-8")
    edited = dispatcher.execute(
        "edit_tl_file",
        {"path": "game/tl/chinese/script.rpy", "old_text": "你好 [mc]！", "new_text": "欢迎你，[mc]！"},
        confirmed=True,
    )
    assert edited.success, edited.message
    snap_id = edited.data["snapshot_id"]
    assert snap_id
    assert "欢迎你，[mc]！" in tl_file.read_text(encoding="utf-8")

    snaps = dispatcher.execute("list_tl_snapshots", {"language": "chinese"})
    assert snaps.success and any(s["snapshot_id"] == snap_id for s in snaps.data["snapshots"])

    unconfirmed = dispatcher.execute("restore_tl_snapshot", {"snapshot_id": snap_id, "language": "chinese"})
    assert not unconfirmed.success and unconfirmed.code == "CONFIRMATION_REQUIRED"

    restored = dispatcher.execute(
        "restore_tl_snapshot",
        {"snapshot_id": snap_id, "language": "chinese"},
        confirmed=True,
    )
    assert restored.success, restored.message
    assert tl_file.read_text(encoding="utf-8") == original_text
    assert restored.data.get("pre_restore_snapshot", {}).get("snapshot_id")


def test_edit_tl_file_guards_crlf_encoding_snapshot_and_empty_restore(tmp_path, monkeypatch):
    project, config = _setup_workspace(tmp_path, monkeypatch)
    dispatcher = ToolDispatcher(config_loader=lambda: config)

    # 1. 拒绝改写 RenpyBox_Translation 下的缓存/输出
    cache_dir = project / "RenpyBox_Translation" / "chinese"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / "script.rpy"
    cache_file.write_text('a "cached"\n', encoding="utf-8")
    blocked = dispatcher.execute(
        "edit_tl_file",
        {"path": "RenpyBox_Translation/chinese/script.rpy", "old_text": "cached", "new_text": "edited"},
        confirmed=True,
    )
    assert not blocked.success and blocked.code == "WRITE_OUTSIDE_TL_FORBIDDEN"
    assert cache_file.read_text(encoding="utf-8") == 'a "cached"\n'

    # 2. 保留 CRLF 换行
    crlf_file = project / "game" / "tl" / "chinese" / "crlf.rpy"
    crlf_file.write_bytes(b'translate chinese c1:\r\n    a "old"\r\n')
    edited = dispatcher.execute(
        "edit_tl_file",
        {"path": "game/tl/chinese/crlf.rpy", "old_text": 'a "old"', "new_text": 'a "new"'},
        confirmed=True,
    )
    assert edited.success, edited.message
    snap_id = edited.data["snapshot_id"]
    assert crlf_file.read_bytes() == b'translate chinese c1:\r\n    a "new"\r\n'

    # 3. 非 UTF-8 文件返回 READ_FAILED 而不崩溃
    bad_utf8 = project / "game" / "tl" / "chinese" / "bad.rpy"
    bad_utf8.write_bytes(b"\xff\xfe\x00invalid")
    bad_res = dispatcher.execute(
        "edit_tl_file",
        {"path": "game/tl/chinese/bad.rpy", "old_text": "invalid", "new_text": "fixed"},
        confirmed=True,
    )
    assert not bad_res.success and bad_res.code == "READ_FAILED"

    # 4. 快照返回 None 时中止写入
    import module.Agent.tools.harness_tools as harness_tools_module

    before_bytes = crlf_file.read_bytes()
    monkeypatch.setattr(harness_tools_module, "create_snapshot", lambda *args, **kwargs: None)
    aborted = dispatcher.execute(
        "edit_tl_file",
        {"path": "game/tl/chinese/crlf.rpy", "old_text": 'a "new"', "new_text": 'a "never"'},
        confirmed=True,
    )
    assert not aborted.success and aborted.code == "SNAPSHOT_FAILED"
    assert crlf_file.read_bytes() == before_bytes

    # 5. tl 目录为空时回档（pre_restore_snapshot 为 None）不崩溃
    tl_dir = project / "game" / "tl" / "chinese"
    for item in list(tl_dir.iterdir()):
        item.unlink()
    restored = dispatcher.execute(
        "restore_tl_snapshot",
        {"snapshot_id": snap_id, "language": "chinese"},
        confirmed=True,
    )
    assert restored.success, restored.message
    assert restored.data.get("pre_restore_snapshot") is None
    assert "为空" in restored.message
    assert (tl_dir / "crlf.rpy").read_bytes() == b'translate chinese c1:\r\n    a "old"\r\n'


def test_upsert_lexicon_preserves_fields_and_table_switches(tmp_path, monkeypatch):
    _project, config = _setup_workspace(tmp_path, monkeypatch)
    dispatcher = ToolDispatcher(config_loader=lambda: config)
    repo = ProjectAssetsRepository.from_config(config)

    # 初始：术语表关闭、禁翻表关闭，各预置一条带自定义字段的条目
    repo.replace_glossary(
        [{"src": "Avalon", "dst": "阿瓦隆", "info": "旧备注", "type": "地名", "enabled": False, "case_sensitive": True}],
        enabled=False,
    )
    repo.replace_do_not_translate(
        [{"src": "[hero]", "info": "主角名", "enabled": False}],
        enabled=False,
    )

    blocked_g = dispatcher.execute(
        "upsert_glossary_entries",
        {"entries": [{"src": "avalon", "dst": "阿瓦隆圣岛"}]},
    )
    assert not blocked_g.success and blocked_g.code == "CONFIRMATION_REQUIRED"
    up_g = dispatcher.execute(
        "upsert_glossary_entries",
        {"entries": [{"src": "avalon", "dst": "阿瓦隆圣岛"}]},
        confirmed=True,
    )
    assert up_g.success and up_g.data["updated"] == 1
    assert up_g.data["table_enabled"] is False
    assert "术语表开关当前关闭" in up_g.message
    lg = dispatcher.execute("list_glossary", {"query": "Avalon"})
    assert lg.data["enabled"] is False
    row_g = lg.data["entries"][0]
    assert row_g["src"] == "Avalon"
    assert row_g["dst"] == "阿瓦隆圣岛"
    assert row_g["info"] == "旧备注"
    assert row_g["type"] == "地名"
    assert row_g["enabled"] is False
    assert row_g["case_sensitive"] is True

    up_p = dispatcher.execute(
        "upsert_preserve_entries",
        {"entries": [{"src": "[hero]"}]},
        confirmed=True,
    )
    assert up_p.success and up_p.data["updated"] == 1
    assert up_p.data["table_enabled"] is False
    assert "禁翻表开关当前关闭" in up_p.message
    lp = dispatcher.execute("list_preserve", {"query": "[hero]"})
    assert lp.data["enabled"] is False
    row_p = lp.data["entries"][0]
    assert row_p["info"] == "主角名"
    assert row_p["enabled"] is False


def test_lexicon_crud_and_preserve_scan(tmp_path, monkeypatch):
    _project, config = _setup_workspace(tmp_path, monkeypatch)
    dispatcher = ToolDispatcher(config_loader=lambda: config)

    up = dispatcher.execute(
        "upsert_glossary_entries",
        {"entries": [{"src": "Avalon", "dst": "阿瓦隆", "type": "地名", "info": "圣岛"}]},
        confirmed=True,
    )
    assert up.success and up.data["added"] == 1
    lg = dispatcher.execute("list_glossary", {"query": "Avalon"})
    assert lg.success and lg.data["total"] == 1 and lg.data["entries"][0]["dst"] == "阿瓦隆"
    blocked_g = dispatcher.execute("delete_glossary_entries", {"srcs": ["Avalon"]})
    assert not blocked_g.success and blocked_g.code == "CONFIRMATION_REQUIRED"
    dg = dispatcher.execute("delete_glossary_entries", {"srcs": ["Avalon"]}, confirmed=True)
    assert dg.success and dg.data["removed"] == 1

    up_p = dispatcher.execute(
        "upsert_preserve_entries",
        {"entries": [{"src": "CUSTOM_TAG", "info": "手工条目"}]},
        confirmed=True,
    )
    assert up_p.success and up_p.data["added"] == 1
    scanned = dispatcher.execute("scan_preserve_variables", {"merge": True})
    assert scanned.success, scanned.message
    lp = dispatcher.execute("list_preserve", {})
    srcs = {e["src"] for e in lp.data["entries"]}
    assert "CUSTOM_TAG" in srcs and "[mc]" in srcs
    blocked_p = dispatcher.execute("delete_preserve_entries", {"srcs": ["CUSTOM_TAG"]})
    assert not blocked_p.success and blocked_p.code == "CONFIRMATION_REQUIRED"
    dp = dispatcher.execute("delete_preserve_entries", {"srcs": ["CUSTOM_TAG"]}, confirmed=True)
    assert dp.success and dp.data["removed"] == 1


def test_workspace_state_logs_llm_traces_and_plan(tmp_path, monkeypatch):
    _project, config = _setup_workspace(tmp_path, monkeypatch)
    dispatcher = ToolDispatcher(config_loader=lambda: config)

    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "app.log").write_text(
        "[2026-12-07 01:00:00] [INFO] [LLM][REQ] id=t1 caller=glossary\n"
        "[2026-12-07 01:00:01] [INFO] [LLM][THINK] id=t1 思考正文\n"
        "[2026-12-07 01:00:02] [WARNING] [LLM][WARN] id=t1 空结果\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(LogManager, "PATH", str(log_dir))

    store = get_llm_trace_store()
    tid = store.begin(
        caller="glossary",
        label="块1/2",
        model="test-model",
        input_items=5,
        input_bytes=64,
        sources=["script.rpy:1-5"],
        chunk_preview="a 'Hello [mc]!'",
        config=config,
        log=False,
    )
    store.finish(
        tid,
        status="warning",
        think="完整思考内容：正在检查实体",
        response_text="[]",
        warning_reason="空结果",
        config=config,
        log=False,
    )

    logs_warn = dispatcher.execute("read_recent_logs", {"lines": 20, "level": "WARNING"})
    assert logs_warn.success and logs_warn.data["count"] == 1 and "空结果" in logs_warn.data["content"]

    logs_think = dispatcher.execute("read_recent_logs", {"lines": 20, "level": "THINK"})
    assert logs_think.success and logs_think.data["count"] == 1 and "思考正文" in logs_think.data["content"]

    traces = dispatcher.execute("list_llm_traces", {"caller": "glossary", "status": "warning"})
    assert traces.success and any(t["trace_id"] == tid for t in traces.data["traces"])

    detail = dispatcher.execute("get_llm_trace", {"trace_id": tid})
    assert detail.success and "完整思考内容" in detail.data["think"]
    assert "Hello [mc]!" in detail.data["chunk_preview"]

    plan = dispatcher.execute(
        "update_agent_plan",
        {
            "steps": [
                {"title": "排查漏提 trace", "status": "completed"},
                {"title": "补建缺失角色卡", "status": "in_progress"},
            ]
        },
    )
    assert plan.success and plan.data["counts"]["completed"] == 1 and plan.data["counts"]["in_progress"] == 1

    ws = dispatcher.execute("get_app_workspace_state", {})
    assert ws.success and ws.data["project_set"] is True
    assert ws.data["switches"]["renpy_incremental_in_place"] is True
    assert ws.data["switches"]["llm_trace_log_think_chars"] == 2000
    assert len(ws.data["agent_plan"]) == 2


def test_grep_redos_bypass_patterns_return_within_timeout(tmp_path, monkeypatch):
    import time

    project, config = _setup_workspace(tmp_path, monkeypatch)
    dispatcher = ToolDispatcher(config_loader=lambda: config)
    (project / "game" / "redos.rpy").write_text("a" * 512 + "x\n", encoding="utf-8")

    for pattern in (".*.*.*x", "(.*a){20}", "(a{1,3}){3}b", "a*a*a*a*b", "(a+)+$"):
        started = time.monotonic()
        result = dispatcher.execute("grep_project_files", {"pattern": pattern, "subdir": "game"})
        elapsed = time.monotonic() - started
        assert elapsed < 2.0, pattern
        assert result.code in {"OK", "GREP_TIMEOUT"}, (pattern, result.code, result.message)
        assert "matches" in result.data


def test_agent_plan_roundtrips_with_session_file(tmp_path, monkeypatch):
    from module.Agent.AgentSessionStore import AgentSessionStore
    import module.Agent.tools.harness_tools as harness_tools_module

    _project, config = _setup_workspace(tmp_path, monkeypatch)
    dispatcher = ToolDispatcher(config_loader=lambda: config)
    harness_tools_module.reset_agent_plan_state_for_tests()

    plan = dispatcher.execute(
        "update_agent_plan",
        {"steps": [{"title": "核对术语", "status": "in_progress"}]},
    )
    assert plan.success

    store = AgentSessionStore(tmp_path / "sessions")
    saved = store.save(
        session_id="plan01",
        messages=[{"id": "1-user", "role": "user", "content": "列计划"}],
    )
    assert saved is not None
    assert saved["plan"][0]["title"] == "核对术语"

    harness_tools_module.reset_agent_plan_state_for_tests()
    cleared = dispatcher.execute("get_app_workspace_state", {})
    assert cleared.data["agent_plan"] == []

    loaded = store.load("plan01")
    assert loaded is not None
    still_cleared = dispatcher.execute("get_app_workspace_state", {})
    assert still_cleared.data["agent_plan"] == []
    harness_tools_module.apply_plan_from_session_load("plan01", loaded)
    restored = dispatcher.execute("get_app_workspace_state", {})
    assert restored.data["agent_plan"][0]["title"] == "核对术语"
    assert restored.data["agent_plan"][0]["status"] == "in_progress"


def test_bind_agent_session_hides_previous_session_plan(tmp_path, monkeypatch):
    import module.Agent.tools.harness_tools as harness_tools_module

    _project, config = _setup_workspace(tmp_path, monkeypatch)
    dispatcher = ToolDispatcher(config_loader=lambda: config)
    harness_tools_module.reset_agent_plan_state_for_tests()
    harness_tools_module.bind_agent_session("session-a")
    dispatcher.execute("update_agent_plan", {"steps": [{"title": "A 的计划", "status": "in_progress"}]})
    visible = dispatcher.execute("get_app_workspace_state", {})
    assert visible.data["agent_plan"][0]["title"] == "A 的计划"

    harness_tools_module.bind_agent_session("session-b")
    hidden = dispatcher.execute("get_app_workspace_state", {})
    assert hidden.data["agent_plan"] == []


def test_session_plans_stay_isolated_across_contexts_and_threads(tmp_path, monkeypatch):
    import threading

    import module.Agent.tools.harness_tools as harness_tools_module

    _project, config = _setup_workspace(tmp_path, monkeypatch)
    dispatcher = ToolDispatcher(config_loader=lambda: config)
    harness_tools_module.reset_agent_plan_state_for_tests()
    harness_tools_module.bind_agent_session("session-a")
    dispatcher.execute("update_agent_plan", {"steps": [{"title": "A 计划", "status": "in_progress"}]})
    harness_tools_module.bind_agent_session("session-b")
    dispatcher.execute("update_agent_plan", {"steps": [{"title": "B 计划", "status": "pending"}]})

    # 主线程当前绑在 B，但显式上下文仍应读到 A。
    with harness_tools_module.agent_session_context("session-a"):
        visible_a = dispatcher.execute("get_app_workspace_state", {})
    assert visible_a.data["agent_plan"][0]["title"] == "A 计划"
    with harness_tools_module.agent_session_context("session-b"):
        visible_b = dispatcher.execute("get_app_workspace_state", {})
    assert visible_b.data["agent_plan"][0]["title"] == "B 计划"

    results: dict[str, str] = {}
    barrier = threading.Barrier(2)

    def worker(session_id: str, title: str) -> None:
        with harness_tools_module.agent_session_context(session_id):
            dispatcher.execute("update_agent_plan", {"steps": [{"title": title, "status": "in_progress"}]})
            barrier.wait()
            plan = dispatcher.execute("get_app_workspace_state", {}).data["agent_plan"]
            results[session_id] = plan[0]["title"] if plan else ""

    threads = [
        threading.Thread(target=worker, args=("session-a", "线程 A 计划")),
        threading.Thread(target=worker, args=("session-b", "线程 B 计划")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == {"session-a": "线程 A 计划", "session-b": "线程 B 计划"}
    exported_a = harness_tools_module.export_plan_for_session_save("session-a")
    exported_b = harness_tools_module.export_plan_for_session_save("session-b")
    assert exported_a["plan"][0]["title"] == "线程 A 计划"
    assert exported_b["plan"][0]["title"] == "线程 B 计划"
