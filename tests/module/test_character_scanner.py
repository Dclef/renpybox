"""CharacterScanner 动态角色/字面量说话人/强制重扫、世界观回流与多源导入单元测试。"""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from module.Config import Config
from module.Engine.LlmTrace import get_llm_trace_store
from module.Engine.TaskRequester import TaskRequester
from module.Workbench.AnalysisService import WorkbenchAnalysisService
from module.Workbench.CharacterImportService import (
    apply_character_import,
    build_cards_from_glossary,
    build_cards_from_tabular,
    parse_tabular_file,
    preview_tabular_import,
    suggest_column_mapping,
)
from module.Workbench.CharacterScanner import CharacterScanner
from module.Workbench.WorkbenchData import create_default_character_card


def test_scanner_captures_dynamic_keyword_unresolved_and_literal_speakers(tmp_path):
    project = tmp_path / "demo_vn"
    game_dir = project / "game"
    game_dir.mkdir(parents=True)

    # 故意把 default mc 放在后一个文件，验证两遍解析不受文件顺序影响
    (game_dir / "01_chars.rpy").write_text(
        """
define -1 a = Character("[mc]", color="#ffffff")
define 10 e = Character(color="#ffaa00", name="Elena")
default h = Character("[hero]")
define d = DynamicCharacter("mentor_name")

label start:
    a "I am awake."
    a "Where is everyone?"
    a "Let's head out."
    e "Good morning, [mc]!"
    e "We should inspect the gate."
    e "Stay close to me."
    h "Hold on, let me check the map."
    h "The road splits ahead."
    h "We take the north path."
    h "Watch your step."
    h "Almost there."
    d "Remember your training."
    d "Keep your guard up."
    d "Strike with precision."
    "Guard Captain" "Stop right there!"
    "Guard Captain" "State your business at the gate."
    "Guard Captain" "Move along, citizen."
    "Guard" "Generic guard should still be skipped."
    return
""",
        encoding="utf-8",
    )
    (game_dir / "02_vars.rpy").write_text(
        """
default mc = "Alex"
default mentor_name = "Soren"
""",
        encoding="utf-8",
    )

    scanner = CharacterScanner()
    candidates = scanner.build_candidates(Config(), [], project, force_rescan=True)
    by_name = {c.name: c for c in candidates}

    # 1. default mc = "Alex" + define -1 a = Character("[mc]") -> Alex，带 [mc] 别名与保留词
    assert "Alex" in by_name
    assert "[mc]" in by_name["Alex"].aliases
    assert "[mc]" in by_name["Alex"].match_keywords
    assert by_name["Alex"].line_count == 3

    # 2. 关键字参数 Character(name="Elena")
    assert "Elena" in by_name
    assert by_name["Elena"].line_count == 3

    # 3. DynamicCharacter("mentor_name") -> Soren
    assert "Soren" in by_name
    assert "[mentor_name]" in by_name["Soren"].aliases

    # 4. 无默认值但有台词的 Character("[hero]") -> 保留为低置信度候选并收集台词样本
    assert "[hero]" in by_name
    assert by_name["[hero]"].low_confidence is True
    assert by_name["[hero]"].line_count == 5
    assert any("map" in line for line in by_name["[hero]"].sample_lines)

    # 5. 直接字面量说话人 "Guard Captain" "Stop right there!"
    assert "Guard Captain" in by_name
    assert by_name["Guard Captain"].line_count == 3
    # 通用标签 "Guard" 仍被过滤
    assert "Guard" not in by_name


def test_scanner_matches_literal_speaker_with_apostrophe(tmp_path):
    project = tmp_path / "obrien_vn"
    game_dir = project / "game"
    game_dir.mkdir(parents=True)
    (game_dir / "script.rpy").write_text(
        """
label start:
    "O'Brien" "Hello there."
    "O'Brien" "Keep your voice down."
    "O'Brien" "We leave at dawn."
    return
""",
        encoding="utf-8",
    )

    candidates = CharacterScanner().build_candidates(Config(), [], project, force_rescan=True)
    by_name = {c.name: c for c in candidates}
    assert "O'Brien" in by_name
    assert by_name["O'Brien"].line_count == 3


def test_scanner_force_rescan_bypasses_cache(tmp_path, monkeypatch):
    project = tmp_path / "cache_test"
    game_dir = project / "game"
    game_dir.mkdir(parents=True)
    script = game_dir / "script.rpy"
    script.write_text(
        'define a = Character("Aria")\nlabel start:\n    a "One"\n    a "Two"\n    a "Three"\n',
        encoding="utf-8",
    )

    scanner = CharacterScanner()
    first = scanner.scan_project(project)
    assert "Aria" in first.names

    read_calls = 0
    orig_read = Path.read_text

    def counted_read(self, *args, **kwargs):
        nonlocal read_calls
        if self.suffix == ".rpy":
            read_calls += 1
        return orig_read(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", counted_read)
    scanner.scan_project(project, force_rescan=False)
    assert read_calls == 0

    scanner.scan_project(project, force_rescan=True)
    assert read_calls == 1


def test_extract_characters_from_worldbook_dedupes_and_records_trace(tmp_path, monkeypatch):
    project = tmp_path / "wb_test"
    game_dir = project / "game"
    game_dir.mkdir(parents=True)
    (game_dir / "story.rpy").write_text(
        'label start:\n    "Kael" "The tower is falling!"\n    "Mira" "Hold the barrier!"\n',
        encoding="utf-8",
    )

    config = Config()
    config.renpy_project_path = str(project)
    config.renpy_game_folder = str(game_dir)

    fake_response = (
        '{"characters": ['
        '{"name": "Kael", "name_translation": "凯尔", "aliases": ["Commander"], "identity": "骑士团长", "personality": "冷静", "faction": "王城"},'
        '{"name": "Mira", "name_translation": "米拉", "aliases": [], "identity": "宫廷法师", "personality": "果断", "summary": "擅长结界术"},'
        '{"name": "Lyra", "name_translation": "莱拉", "aliases": ["影刃"], "identity": "刺客", "personality": "寡言"}'
        "]}"
    )

    def fake_request(self, messages, *, response_shape="none"):
        return False, "思考：世界观提到 Kael、Mira、Lyra 三位主要人物。", fake_response, 120, 80

    monkeypatch.setattr(TaskRequester, "request", fake_request)

    service = WorkbenchAnalysisService()
    platform = {"api_format": "OpenAI", "api_url": "http://localhost", "model": "test-model", "api_key": "k"}
    worldbook = {
        "setting_summary": "王城骑士团长 Kael、宫廷法师 Mira 与刺客 Lyra 共同守护高塔。",
    }

    res_all = service.extract_characters_from_worldbook(config, platform, worldbook, [])
    assert len(res_all["drafts"]) == 3
    assert {c["name"] for c in res_all["drafts"]} == {"Kael", "Mira", "Lyra"}
    assert res_all["trace_id"]
    trace = get_llm_trace_store().get(res_all["trace_id"])
    assert trace is not None and trace.caller == "workbench_character"
    assert "Kael" in trace.think

    existing = [create_default_character_card("Kael")]
    res_dedup = service.extract_characters_from_worldbook(config, platform, worldbook, existing)
    assert {c["name"] for c in res_dedup["drafts"]} == {"Mira", "Lyra"}
    assert "Kael" in res_dedup["skipped_existing"]


def test_tabular_xlsx_import_and_conflict_strategies():
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["角色名", "中文名", "别名", "身份", "阵营", "年龄"])
    ws.append(["Alice", "爱丽丝", "小爱, Ali", "主角", "学院", "18"])
    ws.append(["Bob", "鲍勃", "老鲍", "铁匠", "工坊", "35"])
    ws.append(["Carol", "卡萝尔", "", "导师", "学院", "29"])
    ws.append(["Dave", "戴夫", "", "商贩", "集市", "40"])
    ws.append(["Eve", "伊芙", "夜莺", "侦探", "警局", "24"])

    buf = io.BytesIO()
    wb.save(buf)
    raw_xlsx = buf.getvalue()

    preview = preview_tabular_import("chars.xlsx", raw_xlsx)
    assert preview["total_rows"] == 5
    assert preview["suggested_mapping"]["角色名"] == "name"
    assert preview["suggested_mapping"]["中文名"] == "name_translation"
    assert preview["supported_fields"][0] == "name"
    assert preview["skipped_no_name"] == 0
    assert len(preview["cards_preview"]) == 5
    assert "年龄: 18" in preview["cards_preview"][0]["prompt_notes"]

    headers, rows = parse_tabular_file("chars.xlsx", raw_xlsx)
    incoming = build_cards_from_tabular(headers, rows)
    assert len(incoming) == 5

    base_alice = create_default_character_card("Alice")
    base_alice["identity"] = "已有身份"
    base_alice["name_translation"] = ""
    base_alice["enabled"] = False
    base_alice["is_primary"] = True
    base_alice["co_occurrence"] = {"Bob": 3}
    base_alice["aliases"] = ["Ali"]

    merged, m_stats = apply_character_import([base_alice], incoming, strategy="merge")
    assert len(merged) == 5
    assert m_stats == {"added": 4, "updated": 1, "skipped": 0}
    alice_m = next(c for c in merged if c["name"] == "Alice")
    assert alice_m["identity"] == "已有身份"
    assert alice_m["name_translation"] == "爱丽丝"

    skipped, s_stats = apply_character_import([base_alice], incoming, strategy="skip")
    assert len(skipped) == 5
    assert s_stats == {"added": 4, "updated": 0, "skipped": 1}
    alice_s = next(c for c in skipped if c["name"] == "Alice")
    assert alice_s["name_translation"] == ""

    overwritten, o_stats = apply_character_import([base_alice], incoming, strategy="overwrite")
    assert len(overwritten) == 5
    assert o_stats == {"added": 4, "updated": 1, "skipped": 0}
    alice_o = next(c for c in overwritten if c["name"] == "Alice")
    assert alice_o["identity"] == "主角"
    assert alice_o["name_translation"] == "爱丽丝"
    assert alice_o["enabled"] is False
    assert alice_o["is_primary"] is True
    assert alice_o["co_occurrence"] == {"Bob": 3}

    renamed, _ = apply_character_import(
        [base_alice],
        [{"name": "Ali", "identity": "新身份", "enabled": True, "is_primary": False}],
        strategy="overwrite",
    )
    kept = next(c for c in renamed if c["id"] == base_alice["id"])
    assert kept["name"] == "Alice"
    assert kept["identity"] == "新身份"
    assert kept["enabled"] is False
    assert kept["is_primary"] is True


def test_csv_utf16_bom_and_unknown_encoding():
    text = "角色名,中文名\nAlice,爱丽丝\n"
    headers, rows = parse_tabular_file("chars.csv", text.encode("utf-16"))
    assert headers == ["角色名", "中文名"]
    assert rows == [["Alice", "爱丽丝"]]

    be_bom = b"\xfe\xff" + text.encode("utf-16-be")
    headers_be, rows_be = parse_tabular_file("chars.csv", be_bom)
    assert headers_be == ["角色名", "中文名"]
    assert rows_be == [["Alice", "爱丽丝"]]

    with pytest.raises(ValueError, match="编码"):
        parse_tabular_file("chars.csv", text.encode("utf-16-le"))


def test_build_cards_from_glossary_filters_and_backfills():
    entries = [
        {"src": "Eileen", "dst": "艾琳", "type": "角色", "info": "图书管理员"},
        {"src": "Mana", "dst": "魔力", "type": "术语", "info": "设定词"},
        {"src": "Soren", "dst": "索伦", "type": "角色", "comment": "老骑士"},
        {"src": "Personal", "dst": "个人", "type": "术语", "info": "personal note"},
        {"src": "Heroic", "dst": "英勇", "type": "术语", "comment": "heroic deed"},
        {"src": "Play", "dst": "扮演", "type": "术语", "info": "角色扮演"},
        {"src": "AliasType", "dst": "别名类型", "type": "person", "info": "配角"},
    ]
    res = build_cards_from_glossary(entries)
    assert res["total"] == 3
    assert {c["name"] for c in res["drafts"]} == {"Eileen", "Soren", "AliasType"}
    assert res["skipped_existing"] == []
    assert res["non_character_selected"] == 0
    eileen = next(c for c in res["drafts"] if c["name"] == "Eileen")
    assert eileen["name_translation"] == "艾琳"
    assert "图书管理员" in eileen["prompt_notes"]

    res_sel = build_cards_from_glossary(entries, selected_srcs=["Mana", "Eileen"])
    assert {c["name"] for c in res_sel["drafts"]} == {"Mana", "Eileen"}
    assert res_sel["non_character_selected"] == 1


def test_suggest_column_mapping_prefers_translation_and_longest_alias():
    assert suggest_column_mapping(["name_cn"]) == {"name_cn": "name_translation"}
    assert suggest_column_mapping(["name_zh"]) == {"name_zh": "name_translation"}
    assert suggest_column_mapping(["character_name_translation"]) == {
        "character_name_translation": "name_translation",
    }
    assert suggest_column_mapping(["role_name"]) == {"role_name": "name"}
    mapping = suggest_column_mapping(["name", "name_cn", "alias_2", "notes"])
    assert mapping["name"] == "name"
    assert mapping["name_cn"] == "name_translation"
    assert mapping["alias_2"] == "aliases"
    assert mapping["notes"] == "prompt_notes"
    assert list(mapping.values()).count("name") == 1
    assert "filename" not in suggest_column_mapping(["filename", "notes"])
    assert suggest_column_mapping(["name", "角色名"]) == {"name": "name"}


def test_tabular_missing_mapping_falls_back_and_counts_skipped_no_name():
    csv_bytes = "name_cn,alias_2,角色名\n爱丽丝,Ali,Alice\n,Bob,\n卡萝尔,Carol,Carol\n".encode("utf-8")
    preview = preview_tabular_import("chars.csv", csv_bytes)
    assert preview["mapping"]["角色名"] == "name"
    assert preview["mapping"]["name_cn"] == "name_translation"
    assert preview["skipped_no_name"] == 1
    assert [card["name"] for card in preview["cards_preview"]] == ["Alice", "Carol"]

    headers, rows = parse_tabular_file("chars.csv", csv_bytes)
    stats: dict[str, int] = {}
    cards = build_cards_from_tabular(headers, rows, stats=stats)
    assert [card["name"] for card in cards] == ["Alice", "Carol"]
    assert stats["skipped_no_name"] == 1
    assert cards[0]["name_translation"] == "爱丽丝"

    manual = preview_tabular_import("chars.csv", csv_bytes, {"name_cn": "name", "角色名": ""})
    assert manual["mapping"]["name_cn"] == "name"
    assert [card["name"] for card in manual["cards_preview"]] == ["爱丽丝", "卡萝尔"]


def test_tabular_explicit_empty_mapping_skips_all_rows():
    csv_bytes = "name_cn,alias_2,角色名\n爱丽丝,Ali,Alice\n卡萝尔,Carol,Carol\n".encode("utf-8")
    preview = preview_tabular_import("chars.csv", csv_bytes, {})
    assert preview["mapping"] == {}
    assert preview["suggested_mapping"]["角色名"] == "name"
    assert preview["cards_preview"] == []
    assert preview["skipped_no_name"] == 2

    headers, rows = parse_tabular_file("chars.csv", csv_bytes)
    stats: dict[str, int] = {}
    cards = build_cards_from_tabular(headers, rows, {"name_cn": "", "角色名": ""}, stats=stats)
    assert cards == []
    assert stats["skipped_no_name"] == 2


def test_tabular_name_cn_only_uses_translation_as_name():
    csv_bytes = "name_cn,alias_2\n爱丽丝,Ali\n卡萝尔,\n".encode("utf-8")
    preview = preview_tabular_import("chars.csv", csv_bytes)
    assert preview["suggested_mapping"]["name_cn"] == "name_translation"
    assert preview["skipped_no_name"] == 0
    assert [card["name"] for card in preview["cards_preview"]] == ["爱丽丝", "卡萝尔"]
    assert preview["cards_preview"][0]["name_translation"] == "爱丽丝"

    explicit = preview_tabular_import(
        "chars.csv",
        csv_bytes,
        {"name_cn": "name_translation", "alias_2": "aliases"},
    )
    assert [card["name"] for card in explicit["cards_preview"]] == ["爱丽丝", "卡萝尔"]
    assert explicit["cards_preview"][0]["aliases"] == ["Ali"]

    mapped_elsewhere = preview_tabular_import(
        "chars.csv",
        csv_bytes,
        {"name_cn": "identity", "alias_2": "aliases"},
    )
    assert mapped_elsewhere["cards_preview"] == []
    assert mapped_elsewhere["skipped_no_name"] == 2


def test_worldbook_names_become_low_confidence_candidates(tmp_path):
    CharacterScanner._CACHE.clear()
    project = tmp_path / "wb_candidates"
    game_dir = project / "game"
    game_dir.mkdir(parents=True)
    (game_dir / "script.rpy").write_text(
        'define a = Character("Alice")\n'
        "label start:\n"
        '    a "Hello."\n'
        '    a "We should go."\n'
        '    a "Stay close."\n',
        encoding="utf-8",
    )

    worldbook = {
        "project_name": "Kael Adventure",
        "genre": "Guard Story",
        "setting_summary": "骑士 Alice 与宫廷法师 Kael 以及「林晓」共同守塔。Unknown 只是路人。",
        "tone_style": "Mira speaks softly",
    }
    candidates = CharacterScanner().build_candidates(
        Config(),
        [],
        project,
        force_rescan=True,
        worldbook=worldbook,
    )
    by_name = {candidate.name: candidate for candidate in candidates}

    assert "Alice" in by_name
    assert by_name["Alice"].low_confidence is False
    assert "Kael" in by_name
    assert by_name["Kael"].low_confidence is True
    assert "林晓" in by_name
    assert by_name["林晓"].low_confidence is True
    assert "Kael Adventure" not in by_name
    assert "Guard" not in by_name
    assert "Mira" not in by_name
    assert "Unknown" not in by_name
    assert sum(1 for candidate in candidates if candidate.name.casefold() == "alice") == 1

    names = CharacterScanner.collect_worldbook_character_names(worldbook)
    assert "Kael" in names
    assert "Alice" in names
    assert "林晓" in names


def test_worldbook_extracts_unquoted_chinese_names_without_common_noise():
    worldbook = {
        "setting_summary": "林晓说道今晚出发。苏晚是一名医师。角色：沈青。",
        "era_background": "- 顾衡\n姓名：白川\n世界观\n前言\n简介",
        "narrative_rules": "沈青问道该走哪条路。他们说道先等等。",
        "reference_notes": "世界观：先看前言和简介。",
    }
    names = CharacterScanner.collect_worldbook_character_names(worldbook)
    assert "林晓" in names
    assert "苏晚" in names
    assert "沈青" in names
    assert "顾衡" in names
    assert "白川" in names
    assert "世界观" not in names
    assert "前言" not in names
    assert "简介" not in names
    assert "他们" not in names
