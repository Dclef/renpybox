"""内置 Agent 角色卡与世界观工具单测（通过 ToolDispatcher 全链路调用）。"""

from __future__ import annotations

from pathlib import Path

from module.Agent.ToolDispatcher import ToolDispatcher
from module.Config import Config
from module.Engine.Engine import Engine
from module.Engine.TaskRequester import TaskRequester
from module.Engine.Translator.ProjectAssetsRepository import ProjectAssetsRepository


def _setup_project(tmp_path: Path, monkeypatch) -> tuple[Config, ProjectAssetsRepository]:
    monkeypatch.setattr(ProjectAssetsRepository, "_resolve_active_project", lambda self: None)
    project = tmp_path / "vn_game"
    (project / "game" / "tl" / "chinese").mkdir(parents=True)
    (project / "game" / "script.rpy").write_text(
        'define a = Character("Alice")\nlabel start:\n    a "Welcome to Avalon!"\n',
        encoding="utf-8",
    )
    config = Config()
    config.renpy_project_path = str(project)
    config.renpy_game_folder = str(project / "game")
    config.renpy_tl_folder = str(project / "game" / "tl" / "chinese")
    config.input_folder = config.renpy_tl_folder
    config.output_folder = str(project / "RenpyBox_Translation" / "chinese")
    config.cache_use_sqlite = False
    config.activate_platform = 1
    config.platforms = [
        {"id": 1, "name": "Mock", "api_format": "OpenAI", "api_url": "http://localhost", "model": "mock-m", "api_key": "k"}
    ]
    repo = ProjectAssetsRepository.from_config(config)
    repo.load(config)
    return config, repo


def test_character_card_crud_and_worldbook_tools(tmp_path, monkeypatch):
    config, repo = _setup_project(tmp_path, monkeypatch)
    dispatcher = ToolDispatcher(config_loader=lambda: config)

    unconfirmed = dispatcher.execute(
        "upsert_character_card",
        {"card": {"name": "Alice"}},
    )
    assert not unconfirmed.success and unconfirmed.code == "CONFIRMATION_REQUIRED"
    up = dispatcher.execute(
        "upsert_character_card",
        {
            "cards": [
                {"name": "Alice", "name_translation": "爱丽丝", "aliases": ["Ali"], "identity": "主角"},
                {"name": "Bob", "name_translation": "鲍勃", "identity": "工匠"},
            ],
            "strategy": "overwrite",
        },
        confirmed=True,
    )
    assert up.success, up.message
    assert up.data["added"] == 2

    listed = dispatcher.execute("list_character_cards", {"include_drafts": False})
    assert listed.success and listed.data["count"] == 2

    detail = dispatcher.execute("get_character_card", {"identifier": "Ali"})
    assert detail.success and detail.data["card"]["name"] == "Alice"

    wb_upd = dispatcher.execute(
        "update_worldbook",
        {"fields": {"genre": "奇幻冒险", "setting_summary": "Alice 与导师 Soren 探索失落高塔。"}, "enabled": True},
        confirmed=True,
    )
    assert wb_upd.success and wb_upd.data["worldbook"]["genre"] == "奇幻冒险"

    wb_get = dispatcher.execute("get_worldbook", {})
    assert wb_get.success and wb_get.data["worldbook_enabled"] is True
    assert "Soren" in wb_get.data["worldbook"]["setting_summary"]

    blocked = dispatcher.execute("delete_character_card", {"identifier": "Bob"})
    assert not blocked.success and blocked.code == "CONFIRMATION_REQUIRED"
    deleted = dispatcher.execute("delete_character_card", {"identifier": "Bob"}, confirmed=True)
    assert deleted.success and deleted.data["deleted_name"] == "Bob"
    assert len(repo.load().assets.character_cards) == 1


def test_worldbook_backfill_and_glossary_import_agent_tools(tmp_path, monkeypatch):
    config, repo = _setup_project(tmp_path, monkeypatch)
    dispatcher = ToolDispatcher(config_loader=lambda: config)

    dispatcher.execute(
        "update_worldbook",
        {"fields": {"setting_summary": "骑士团长 Kael 与炼金术士 Mira 守护边境。"}},
        confirmed=True,
    )
    monkeypatch.setattr(
        TaskRequester,
        "request",
        lambda self, messages, *, response_shape="none": (
            False,
            "分析世界观角色",
            '{"characters": [{"name": "Kael", "name_translation": "凯尔", "identity": "骑士团长"}, {"name": "Mira", "name_translation": "米拉", "identity": "炼金术士"}]}',
            60,
            50,
        ),
    )

    wb_ext = dispatcher.execute("extract_characters_from_worldbook", {"preview": False})
    assert wb_ext.success, wb_ext.message
    assert wb_ext.data["added"] == 2
    assert Engine.get().get_status() == Engine.Status.IDLE

    dispatcher.execute(
        "upsert_glossary_entries",
        {
            "entries": [
                {"src": "Sera", "dst": "塞拉", "type": "角色", "info": "旅店老板娘"},
                {"src": "Aether", "dst": "以太", "type": "术语", "info": "能源"},
            ]
        },
        confirmed=True,
    )
    gl_imp = dispatcher.execute("import_characters_from_glossary", {"preview": False})
    assert gl_imp.success, gl_imp.message
    assert gl_imp.data["added"] == 1
    persisted_names = {c["name"] for c in repo.load().assets.character_cards}
    assert {"Kael", "Mira", "Sera"}.issubset(persisted_names)
    assert "Aether" not in persisted_names
