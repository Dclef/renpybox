from pathlib import Path
from dataclasses import replace
from module.Agent.ToolDispatcher import ToolDispatcher
from module.Agent.AgentPromptBuilder import AgentPromptBuilder
from module.Agent.types import ToolResult
from module.Agent.tools.archive_tools import unpack_rpa_files
from module.Agent.tools.project_tools import (
    list_rpa_files,
    scan_script_errors,
    set_project,
)
from module.Agent.tools.translation_tools import (
    old_new_replace_confirmation_context,
    optimize_old_new_translations,
)
from module.Config import Config
from module.Engine.Engine import Engine
from module.Localizer.Localizer import Localizer
import pytest

from module.Agent.tools import project_tools
from base.BaseLanguage import BaseLanguage


def _config_for(root: Path) -> Config:
    config = Config()
    config.platforms = []
    config.renpy_project_path = str(root)
    config.renpy_game_folder = str(root)
    config.renpy_tl_folder = str(root / "game" / "tl" / "chinese")
    config.input_folder = str(root / "game" / "tl" / "chinese")
    config.target_language = "ZH"
    config.save = lambda: config
    return config


def test_dispatcher_exposes_tools_without_model_paths() -> None:
    dispatcher = ToolDispatcher()
    assert list(dispatcher.tools) == [
        "set_project",
        "get_project_info",
        "inspect_translation_project",
        "list_rpa_files",
        "scan_script_errors",
        "unpack_rpa_files",
        "optimize_old_new_translations",
        "decompile_rpyc_files",
        "run_project_extraction",
        "run_onekey_pipeline",
        "set_stage",
        "translation_status",
        "refresh_replace_fallback",
        "start_translation",
        "stop_translation",
        "apply_translation",
        "list_skills",
        "read_skill",
        "read_translation_batch",
        "write_translation_batch",
        "list_project_images",
        "view_image",
        "view_scene",
        "list_character_cards",
        "get_character_card",
        "upsert_character_card",
        "delete_character_card",
        "extract_characters_from_worldbook",
        "import_characters_from_glossary",
        "get_worldbook",
        "update_worldbook",
        "list_project_files",
        "read_project_file",
        "grep_project_files",
        "edit_tl_file",
        "list_tl_snapshots",
        "restore_tl_snapshot",
        "list_glossary",
        "upsert_glossary_entries",
        "delete_glossary_entries",
        "list_preserve",
        "upsert_preserve_entries",
        "delete_preserve_entries",
        "scan_preserve_variables",
        "get_app_workspace_state",
        "read_recent_logs",
        "list_llm_traces",
        "get_llm_trace",
        "update_agent_plan",
        "ask_user",
    ]
    assert "path" in dispatcher.tools["set_project"].parameters_schema["properties"]
    for name in (
        "get_project_info",
        "inspect_translation_project",
        "list_rpa_files",
        "scan_script_errors",
        "unpack_rpa_files",
        "optimize_old_new_translations",
        "decompile_rpyc_files",
        "run_project_extraction",
        "run_onekey_pipeline",
        "set_stage",
        "translation_status",
        "refresh_replace_fallback",
        "start_translation",
        "stop_translation",
        "apply_translation",
    ):
        schema = dispatcher.tools[name].parameters_schema
        assert "game_dir" not in schema.get("properties", {})
        assert "project_root" not in schema.get("properties", {})
        assert "path" not in schema.get("properties", {})
    unpack = dispatcher.tools["unpack_rpa_files"]
    assert unpack.requires_confirmation is True
    assert unpack.requires_idle_engine is True
    optimize = dispatcher.tools["optimize_old_new_translations"]
    assert optimize.requires_confirmation is True
    assert optimize.requires_idle_engine is True
    decompile = dispatcher.tools["decompile_rpyc_files"]
    assert decompile.requires_confirmation is True
    assert decompile.requires_idle_engine is True
    extract = dispatcher.tools["run_project_extraction"]
    assert extract.requires_confirmation is True
    assert extract.requires_idle_engine is True
    assert extract.parameters_schema["properties"]["incremental"]["type"] == "boolean"
    status = dispatcher.tools["translation_status"]
    assert status.requires_confirmation is False
    assert status.requires_idle_engine is False
    assert "wait_seconds" in status.parameters_schema["properties"]
    assert dispatcher.tools["read_translation_batch"].parameters_schema["properties"]["mode"]["enum"] == [
        "translate",
        "polish",
        "review",
    ]
    assert dispatcher.tools["write_translation_batch"].parameters_schema["properties"]["mode"]["enum"] == [
        "translate",
        "polish",
    ]
    refresh = dispatcher.tools["refresh_replace_fallback"]
    assert refresh.requires_confirmation is True
    assert refresh.requires_idle_engine is True
    start = dispatcher.tools["start_translation"]
    assert start.requires_confirmation is True
    assert start.requires_idle_engine is False
    assert set(start.parameters_schema["properties"]) == {
        "status",
        "preflight_confirmed",
        "use_agent_model",
    }
    assert start.parameters_schema["properties"]["status"]["default"] == "untranslated"
    assert start.parameters_schema["properties"]["preflight_confirmed"]["default"] is False
    assert "mode" not in start.parameters_schema["properties"]
    stop = dispatcher.tools["stop_translation"]
    assert stop.requires_confirmation is False
    assert stop.requires_idle_engine is False
    assert stop.parameters_schema["properties"] == {}
    apply = dispatcher.tools["apply_translation"]
    assert apply.requires_confirmation is True
    assert apply.requires_idle_engine is True
    assert apply.parameters_schema["properties"]["mode"]["enum"] == ["full", "incremental"]
    assert apply.parameters_schema["properties"]["mode"]["default"] == "full"
    inspect = dispatcher.tools["inspect_translation_project"]
    assert inspect.requires_confirmation is False
    assert inspect.requires_idle_engine is False
    edit_tl = dispatcher.tools["edit_tl_file"]
    assert edit_tl.requires_confirmation is True
    assert edit_tl.requires_idle_engine is True
    restore_snap = dispatcher.tools["restore_tl_snapshot"]
    assert restore_snap.requires_confirmation is True
    assert restore_snap.requires_idle_engine is True
    assert dispatcher.tools["delete_glossary_entries"].requires_confirmation is True
    assert dispatcher.tools["delete_preserve_entries"].requires_confirmation is True
    assert dispatcher.tools["delete_character_card"].requires_confirmation is True
    assert dispatcher.tools["upsert_glossary_entries"].requires_confirmation is True
    assert dispatcher.tools["upsert_preserve_entries"].requires_confirmation is True
    assert dispatcher.tools["upsert_character_card"].requires_confirmation is True
    assert dispatcher.tools["update_worldbook"].requires_confirmation is True
    assert dispatcher.tools["edit_tl_file"].requires_confirmation is True
    assert dispatcher.tools["write_translation_batch"].requires_confirmation is False
    assert dispatcher.tools["read_translation_batch"].requires_confirmation is False
    assert dispatcher.tools["scan_preserve_variables"].requires_confirmation is False


def test_dispatcher_tool_descriptions_follow_localizer() -> None:
    original = Localizer.get_app_language()
    try:
        Localizer.set_app_language(BaseLanguage.Enum.ZH)
        zh = ToolDispatcher().tools["list_rpa_files"].description
        Localizer.set_app_language(BaseLanguage.Enum.EN)
        en = ToolDispatcher().tools["list_rpa_files"].description
    finally:
        Localizer.set_app_language(original)

    assert zh == "列出当前项目 game 目录中的 RPA 文件。目录由服务端配置注入。"
    assert en == "List RPA files in the current project game folder. The server injects the path."


def test_agent_system_prompt_follows_localizer() -> None:
    original = Localizer.get_app_language()
    try:
        Localizer.set_app_language(BaseLanguage.Enum.ZH)
        zh = AgentPromptBuilder.build_system_prompt(Config())
        Localizer.set_app_language(BaseLanguage.Enum.EN)
        en = AgentPromptBuilder.build_system_prompt(Config())
    finally:
        Localizer.set_app_language(original)

    assert "项目助手" in zh
    assert "project assistant" in en
    assert "不要使用 Emoji" in zh
    assert "Do not use Emoji" in en
    assert "确认/取消按钮" in zh
    assert "Confirm and Cancel buttons" in en
    assert "看图规则" in zh
    assert "一次最多看两张" in zh
    assert "View at most two images at a time" in en


def test_unpack_tool_cannot_run_without_confirmation(tmp_path, monkeypatch) -> None:
    root = tmp_path / "MyGame"
    game = root / "game"
    game.mkdir(parents=True)
    (game / "archive.rpa").write_bytes(b"rpa")
    config = _config_for(root)
    called = []
    dispatcher = ToolDispatcher(config_loader=lambda: config, engine=_FakeEngine())
    tool = dispatcher.tools["unpack_rpa_files"]
    dispatcher._tools["unpack_rpa_files"] = replace(
        tool,
        handler=lambda: called.append(True) or ToolResult(True, "ok"),
    )

    result = dispatcher.execute("unpack_rpa_files")

    assert result.code == "CONFIRMATION_REQUIRED"
    assert called == []


def test_old_new_tool_requires_confirmation_and_trusted_context() -> None:
    dispatcher = ToolDispatcher(engine=_FakeEngine())
    tool = dispatcher.tools["optimize_old_new_translations"]
    dispatcher._tools["optimize_old_new_translations"] = replace(
        tool,
        handler=lambda confirmed_context: ToolResult(
            True,
            "ok",
            {"context": confirmed_context},
        ),
    )

    assert dispatcher.execute("optimize_old_new_translations").code == "CONFIRMATION_REQUIRED"
    assert dispatcher.execute(
        "optimize_old_new_translations",
        confirmed=True,
    ).code == "CONFIRMATION_STALE"

    context = {"game_dir": "E:/Game/game", "signature": "stable"}
    result = dispatcher.execute(
        "optimize_old_new_translations",
        confirmed=True,
        trusted_context=context,
    )
    assert result.success is True
    assert result.data["context"] == context


def test_dispatcher_passes_confirmed_archive_context_to_real_tool(monkeypatch, tmp_path) -> None:
    root = tmp_path / "MyGame"
    game = root / "game"
    game.mkdir(parents=True)
    config = _config_for(root)
    captured = {}

    def fake_unpack(*, config_loader, confirmed_game_dir):
        captured["config_loader"] = config_loader
        captured["game_dir"] = confirmed_game_dir
        return ToolResult(True, "ok")

    import module.Agent.tools.archive_tools as archive_tools

    monkeypatch.setattr(archive_tools, "unpack_rpa_files", fake_unpack)
    dispatcher = ToolDispatcher(config_loader=lambda: config, engine=_FakeEngine())
    result = dispatcher.execute(
        "unpack_rpa_files",
        confirmed=True,
        trusted_context={"game_dir": str(game.resolve())},
    )

    assert result.success is True
    assert captured["config_loader"] is not None
    assert captured["game_dir"] == str(game.resolve())


def test_unpack_tool_uses_configured_game_dir_and_keeps_archives(tmp_path) -> None:
    root = tmp_path / "MyGame"
    game = root / "game"
    game.mkdir(parents=True)
    (game / "archive.rpa").write_bytes(b"rpa")
    config = _config_for(root)
    calls = []

    class PackerStub:
        def unpack_rpa_files(self, game_dir, **kwargs):
            calls.append((game_dir, kwargs))
            return {"success": True, "method": "direct", "count": 1}

    result = unpack_rpa_files(
        config_loader=lambda: config,
        packer_factory=PackerStub,
        confirmed_game_dir=str(game.resolve()),
    )

    assert result.success is True
    assert calls == [(
        str(game.resolve()),
        {"direct": True, "script_only": False, "remove_archives": False},
    )]
    assert result.data["archives_removed"] is False


def test_old_new_optimization_uses_confirmed_project_and_writes_hook(tmp_path) -> None:
    root = tmp_path / "MyGame"
    tl_dir = root / "game" / "tl" / "chinese"
    tl_dir.mkdir(parents=True)
    tl_dir.joinpath("strings.rpy").write_text(
        'translate chinese strings:\n\n'
        '    # renpybox: replace-only\n'
        '    old "Choice"\n'
        '    new "选项"\n',
        encoding="utf-8",
    )
    config = _config_for(root)
    context = old_new_replace_confirmation_context(config_loader=lambda: config)

    result = optimize_old_new_translations(
        config_loader=lambda: config,
        confirmed_context=context,
    )

    assert result.success is True
    assert result.data["old_new_count"] == 1
    output = tl_dir / "replace_text_auto.rpy"
    assert output.is_file()
    from module.Extract.ReplaceGenerator import read_generated_replace_pairs
    assert read_generated_replace_pairs(output, {"Choice"}) == [("Choice", "选项")]

    second_context = old_new_replace_confirmation_context(config_loader=lambda: config)
    second = optimize_old_new_translations(
        config_loader=lambda: config,
        confirmed_context=second_context,
    )
    assert second.success is True
    assert Path(second.data["backup_path"]).is_file()


def test_old_new_optimization_rejects_stale_confirmation(tmp_path) -> None:
    root = tmp_path / "MyGame"
    tl_dir = root / "game" / "tl" / "chinese"
    tl_dir.mkdir(parents=True)
    tl_dir.joinpath("strings.rpy").write_text(
        'translate chinese strings:\n\n'
        '    old "Choice"\n'
        '    new "选项"\n',
        encoding="utf-8",
    )
    config = _config_for(root)
    context = old_new_replace_confirmation_context(config_loader=lambda: config)
    context["signature"] = "stale"

    result = optimize_old_new_translations(
        config_loader=lambda: config,
        confirmed_context=context,
    )

    assert result.success is False
    assert result.code == "CONFIRMATION_STALE"
    assert not (tl_dir / "replace_text_auto.rpy").exists()


def test_old_new_optimization_removes_stale_hook_after_confirmation(tmp_path) -> None:
    root = tmp_path / "MyGame"
    tl_dir = root / "game" / "tl" / "chinese"
    tl_dir.mkdir(parents=True)
    hook = tl_dir / "replace_text_auto.rpy"
    hook.write_text("stale", encoding="utf-8")
    hook.with_suffix(".rpyc").write_bytes(b"stale")
    config = _config_for(root)
    context = old_new_replace_confirmation_context(config_loader=lambda: config)

    result = optimize_old_new_translations(
        config_loader=lambda: config,
        confirmed_context=context,
    )

    assert result.success is True
    assert not hook.exists()
    assert not hook.with_suffix(".rpyc").exists()
    assert Path(result.data["backup_path"]).is_file()


def test_old_new_optimization_rejects_changed_compiled_hook(tmp_path) -> None:
    root = tmp_path / "MyGame"
    tl_dir = root / "game" / "tl" / "chinese"
    tl_dir.mkdir(parents=True)
    compiled = tl_dir / "replace_text_auto.rpyc"
    compiled.write_bytes(b"old")
    config = _config_for(root)
    context = old_new_replace_confirmation_context(config_loader=lambda: config)
    compiled.write_bytes(b"changed-content")

    result = optimize_old_new_translations(
        config_loader=lambda: config,
        confirmed_context=context,
    )

    assert result.success is False
    assert result.code == "CONFIRMATION_STALE"
    assert compiled.exists()


def test_unpack_tool_rejects_changed_project_after_confirmation(tmp_path) -> None:
    confirmed_root = tmp_path / "ConfirmedGame"
    current_root = tmp_path / "CurrentGame"
    confirmed_game = confirmed_root / "game"
    current_game = current_root / "game"
    confirmed_game.mkdir(parents=True)
    current_game.mkdir(parents=True)
    (confirmed_game / "archive.rpa").write_bytes(b"rpa")
    (current_game / "archive.rpa").write_bytes(b"rpa")
    config = _config_for(current_root)
    called = []

    class PackerStub:
        def unpack_rpa_files(self, *_args, **_kwargs):
            called.append(True)
            return {"success": True, "method": "direct", "count": 1}

    result = unpack_rpa_files(
        config_loader=lambda: config,
        packer_factory=PackerStub,
        confirmed_game_dir=str(confirmed_game.resolve()),
    )

    assert result.success is False
    assert result.code == "CONFIRMATION_STALE"
    assert called == []


def test_confirmed_unpack_tool_requires_trusted_context(tmp_path) -> None:
    root = tmp_path / "MyGame"
    (root / "game").mkdir(parents=True)
    dispatcher = ToolDispatcher(
        config_loader=lambda: _config_for(root),
        engine=_FakeEngine(),
    )

    result = dispatcher.execute("unpack_rpa_files", confirmed=True)

    assert result.success is False
    assert result.code == "CONFIRMATION_STALE"


def test_confirmed_unpack_tool_holds_exclusive_engine_status(tmp_path) -> None:
    root = tmp_path / "MyGame"
    game = root / "game"
    game.mkdir(parents=True)
    (game / "archive.rpa").write_bytes(b"rpa")
    config = _config_for(root)
    engine = _FakeEngine()
    dispatcher = ToolDispatcher(config_loader=lambda: config, engine=engine)
    tool = dispatcher.tools["unpack_rpa_files"]
    dispatcher._tools["unpack_rpa_files"] = replace(
        tool,
        handler=lambda confirmed_game_dir: ToolResult(
            True,
            "ok",
            {"game_dir": confirmed_game_dir},
        ),
    )

    result = dispatcher.execute(
        "unpack_rpa_files",
        confirmed=True,
        trusted_context={"game_dir": str(game.resolve())},
    )

    assert result.success is True
    assert result.data["game_dir"] == str(game.resolve())
    assert engine.calls[0] == (Engine.Status.IDLE, Engine.Status.AGENT)
    assert engine.calls[-1] == (Engine.Status.AGENT, Engine.Status.IDLE)


def test_set_project_rejects_non_renpy_directory_without_saving(tmp_path) -> None:
    config = Config()
    saved = False

    def save() -> Config:
        nonlocal saved
        saved = True
        return config

    config.save = save
    result = set_project(str(tmp_path), config=config)

    assert result.success is False
    assert result.code == "INVALID_PROJECT_PATH"
    assert saved is False


def test_set_project_reports_normalized_project_and_language(tmp_path) -> None:
    root = tmp_path / "MyGame"
    (root / "game" / "tl" / "chinese").mkdir(parents=True)
    config = Config()
    config.save = lambda: config

    result = set_project(str(root), config=config)

    assert result.success is True
    assert result.data["project_root"] == str(root.resolve())
    assert result.data["game_dir"] == str((root / "game").resolve())
    assert result.data["language"] == "chinese"
    assert config.renpy_project_path == str(root.resolve())


def test_config_injected_tools_report_project_not_set_and_reject_extra_path() -> None:
    config = Config()
    config.platforms = []
    dispatcher = ToolDispatcher(config_loader=lambda: config)

    result = dispatcher.execute("list_rpa_files")
    assert result.code == "PROJECT_NOT_SET"

    result = dispatcher.execute("list_rpa_files", {"game_dir": "C:/Windows"})
    assert result.code == "INVALID_TOOL_ARGUMENTS"


def test_list_rpa_reports_whether_scripts_are_already_available(tmp_path) -> None:
    root = tmp_path / "Game"
    game = root / "game"
    game.mkdir(parents=True)
    (game / "archive.rpa").write_bytes(b"rpa")
    config = _config_for(root)

    archive_only = list_rpa_files(config_loader=lambda: config)

    assert archive_only.data["unpack_required"] is True
    assert archive_only.data["rpa_state"] == "required"
    assert archive_only.data["rpy_count"] == 0
    assert archive_only.data["rpyc_count"] == 0

    (game / "script.rpy").write_text("label start:\n    return\n", encoding="utf-8")
    scripts_available = list_rpa_files(config_loader=lambda: config)

    assert scripts_available.data["unpack_required"] is False
    assert scripts_available.data["rpa_state"] == "scripts_present"
    assert scripts_available.data["rpy_count"] == 1


def test_scan_script_errors_only_checks_current_translation_folder(tmp_path) -> None:
    root = tmp_path / "Game"
    game = root / "game"
    translation_dir = game / "tl" / "chinese"
    translation_dir.mkdir(parents=True)
    (game / "script.rpy").write_text('new "Broken "source""\n', encoding="utf-8")
    generated = translation_dir / "script.rpy"
    generated.write_text(
        'translate chinese strings:\n'
        '    old "Hello [name]"\n'
        '    new "你好"\n',
        encoding="utf-8",
    )
    config = _config_for(root)

    result = scan_script_errors(config_loader=lambda: config)

    assert result.success is True
    assert result.data["translation_dir"] == str(translation_dir.resolve())
    assert str(game / "script.rpy") not in result.data["errors"]
    assert str(generated) in result.data["errors"]


def test_scan_script_errors_stops_when_cancelled(tmp_path, monkeypatch) -> None:
    root = tmp_path / "Game"
    game = root / "game"
    translation_dir = game / "tl" / "chinese"
    translation_dir.mkdir(parents=True)
    script = translation_dir / "script.rpy"
    original = '\tnew "文本"\n'.encode("utf-8")
    script.write_bytes(original)
    config = _config_for(root)

    def unexpected_enumeration(*args, **kwargs):
        pytest.fail("Agent cancellation must not enumerate the translation directory")

    monkeypatch.setattr(project_tools.ErrorRepairer, "get_rpy_files", unexpected_enumeration)
    result = scan_script_errors(
        config_loader=lambda: config,
        should_cancel=lambda: True,
    )

    assert result.success is True
    assert result.data["budget_exhausted"] is True
    assert result.data["scanned_files"] == 0
    assert result.data["total_files"] == 0
    assert result.data["total_files_known"] is False
    assert result.data["scan_complete"] is False
    assert result.data["errors"] == {}
    assert result.data["error_count"] == result.data["file_count"] == 0
    assert result.message == Localizer.get().agent_scan_incomplete
    assert result.message != Localizer.get().agent_scan_no_errors
    assert script.read_bytes() == original


@pytest.mark.parametrize("language", [BaseLanguage.Enum.ZH, BaseLanguage.Enum.EN])
@pytest.mark.parametrize("with_errors", [False, True])
def test_scan_script_errors_reports_partial_results_on_budget(tmp_path, monkeypatch, language, with_errors) -> None:
    root = tmp_path / "Game"
    translation_dir = root / "game" / "tl" / "chinese"
    translation_dir.mkdir(parents=True)
    content = '\tnew "text"\n' if with_errors else 'translate chinese strings:\n    old "Hello"\n    new "Hi"\n'
    for name in ("first.rpy", "second.rpy"):
        (translation_dir / name).write_text(content, encoding="utf-8")
    config = _config_for(root)
    monkeypatch.setattr(project_tools, "SCAN_MAX_FILES", 1)
    original_language = Localizer.get_app_language()
    Localizer.set_app_language(language)
    try:
        result = scan_script_errors(config=config)

        assert result.success is True
        assert result.data["budget_exhausted"] is True
        assert result.data["scanned_files"] == 1
        assert result.data["total_files"] == 2
        assert result.data["total_files_known"] is True
        assert result.data["scan_complete"] is False
        assert bool(result.data["error_count"]) is with_errors
        assert result.message == Localizer.get().agent_scan_incomplete
        assert result.message != Localizer.get().agent_scan_no_errors
        # The warning remains first even when the model's result payload is truncated.
        assert result.model_message().startswith(result.message)
    finally:
        Localizer.set_app_language(original_language)


def test_scan_script_errors_empty_folder_is_a_complete_clean_scan(tmp_path) -> None:
    root = tmp_path / "Game"
    (root / "game" / "tl" / "chinese").mkdir(parents=True)

    result = scan_script_errors(config=_config_for(root))

    assert result.success is True
    assert result.data["budget_exhausted"] is False
    assert result.data["scanned_files"] == result.data["total_files"] == 0
    assert result.data["error_count"] == 0
    assert result.data["total_files_known"] is True
    assert result.data["scan_complete"] is True
    assert result.message == Localizer.get().agent_scan_no_errors


def test_scan_script_errors_dispatcher_reports_read_failure(tmp_path, monkeypatch) -> None:
    import builtins

    root = tmp_path / "Game"
    translation_dir = root / "game" / "tl" / "chinese"
    translation_dir.mkdir(parents=True)
    script = translation_dir / "script.rpy"
    original = b'\tnew "text"\n'
    script.write_bytes(original)
    original_open = builtins.open

    def opening(file, *args, **kwargs):
        if file == script:
            raise PermissionError("simulated permission failure")
        return original_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", opening)
    result = ToolDispatcher(config_loader=lambda: _config_for(root)).execute("scan_script_errors")

    assert result.success is False
    assert result.code == "TOOL_FAILED"
    assert result.message != Localizer.get().agent_scan_no_errors
    assert script.read_bytes() == original


class _FakeEngine:
    def __init__(self, busy: bool = False) -> None:
        self.busy = busy
        self.calls: list[tuple[object, object]] = []

    def try_set_status(self, expected, status) -> bool:
        self.calls.append((expected, status))
        return not self.busy

    def release_status(self, expected) -> bool:
        self.calls.append((expected, Engine.Status.IDLE))
        return True


def test_set_project_uses_exclusive_engine_status(tmp_path) -> None:
    root = tmp_path / "MyGame"
    (root / "game").mkdir(parents=True)
    config = Config()
    config.save = lambda: config
    engine = _FakeEngine()
    dispatcher = ToolDispatcher(config_loader=lambda: config, engine=engine)

    result = dispatcher.execute("set_project", {"path": str(root)})

    assert result.success is True
    assert engine.calls[0] == (Engine.Status.IDLE, Engine.Status.AGENT)
    assert engine.calls[-1] == (Engine.Status.AGENT, Engine.Status.IDLE)


def test_set_project_is_rejected_when_engine_is_busy(tmp_path) -> None:
    root = tmp_path / "MyGame"
    (root / "game").mkdir(parents=True)
    config = Config()
    engine = _FakeEngine(busy=True)
    dispatcher = ToolDispatcher(config_loader=lambda: config, engine=engine)

    result = dispatcher.execute("set_project", {"path": str(root)})

    assert result.success is False
    assert result.code == "ENGINE_BUSY"


def test_image_tools_are_read_only_and_hide_extra_arguments() -> None:
    dispatcher = ToolDispatcher()
    for name in ("list_project_images", "view_image", "view_scene"):
        tool = dispatcher.tools[name]
        assert tool.requires_confirmation is False
        assert tool.requires_idle_engine is False
        assert tool.parameters_schema["additionalProperties"] is False
    assert dispatcher.tools["view_image"].parameters_schema["required"] == ["path"]
    assert dispatcher.tools["view_scene"].parameters_schema["required"] == ["text", "file"]
    assert "path" not in dispatcher.tools["list_project_images"].parameters_schema["properties"]
    assert "game_dir" not in dispatcher.tools["view_scene"].parameters_schema["properties"]


def test_view_image_rejects_unsafe_paths_and_view_scene_requires_both_inputs(tmp_path: Path) -> None:
    root = tmp_path / "Game"
    game = root / "game"
    (game / "tl" / "chinese").mkdir(parents=True)
    (game / "script.rpy").write_text('label start:\n    "Hello there"\n', encoding="utf-8")
    config = _config_for(root)
    dispatcher = ToolDispatcher(config_loader=lambda: config)

    assert dispatcher.execute("view_image", {"path": "../secret.png"}).code == "INVALID_PATH"
    assert dispatcher.execute("view_image", {"path": str(tmp_path / "abs.png")}).code == "INVALID_PATH"
    assert dispatcher.execute("view_image", {"path": "gui/notes.txt"}).code == "UNSUPPORTED_IMAGE"
    assert ToolDispatcher(config_loader=lambda: Config()).execute(
        "view_image",
        {"path": "gui/a.png"},
    ).code == "PROJECT_NOT_SET"
    assert dispatcher.execute("list_project_images", {"folder": ".."}).code == "INVALID_PATH"
    # 索引不能按原文反查文件，所以 text 与 file 缺一不可，不是只填其中一个。
    assert dispatcher.execute("view_scene", {"text": "Hello there", "file": ""}).code == "FILE_REQUIRED"
    assert dispatcher.execute("view_scene", {"text": "", "file": "script.rpy"}).code == "TEXT_REQUIRED"
    assert dispatcher.execute("view_scene", {"text": "Hello there", "file": "../x.rpy"}).code == "INVALID_PATH"
    staged = dispatcher.execute("view_scene", {"text": "Hello there", "file": "script.rpy"})
    assert staged.code == "STAGE_UNAVAILABLE"
    assert staged.data["source"]["line"] > 0
    assert "stage" in staged.data


def test_list_project_images_reports_alpha_and_truncates(tmp_path: Path) -> None:
    from PIL import Image

    root = tmp_path / "Game"
    gui = root / "game" / "gui"
    (root / "game" / "tl" / "chinese").mkdir(parents=True)
    gui.mkdir(parents=True)
    rgba = Image.new("RGBA", (2, 3), (1, 2, 3, 0))
    rgb = Image.new("RGB", (4, 5), (9, 9, 9))
    rgba.save(gui / "a_rgba.png")
    rgb.save(gui / "b_rgb.png")
    rgb_bytes = (gui / "b_rgb.png").read_bytes()
    for index in range(199):
        (gui / f"z_{index:03d}.png").write_bytes(rgb_bytes)
    dispatcher = ToolDispatcher(config_loader=lambda: _config_for(root))

    result = dispatcher.execute("list_project_images", {})

    assert result.success is True
    assert result.data["folder"] == "gui"
    assert result.data["total"] == 201
    assert result.data["truncated"] is True
    assert len(result.data["images"]) == 200
    listed = {item["path"]: item for item in result.data["images"]}
    assert listed["gui/a_rgba.png"] == {"path": "gui/a_rgba.png", "width": 2, "height": 3, "alpha": True}
    assert listed["gui/b_rgb.png"]["alpha"] is False
    assert ToolDispatcher(config_loader=lambda: Config()).execute("list_project_images", {}).code == "PROJECT_NOT_SET"


def test_ask_user_is_registered_and_cannot_run_directly() -> None:
    dispatcher = ToolDispatcher()
    tool = dispatcher.tools["ask_user"]
    assert tool.requires_confirmation is False
    assert tool.requires_idle_engine is False
    assert tool.parameters_schema["required"] == ["question"]
    assert tool.parameters_schema["additionalProperties"] is False
    assert "options" in tool.parameters_schema["properties"]

    result = dispatcher.execute("ask_user", {"question": "要继续翻译吗？"})
    assert result.success is False
    assert result.code == "ASK_USER_REQUIRES_SESSION"
