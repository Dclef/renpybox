"""LexiconOps：Excel 往返、去重合并、分类、禁翻扫描、公式注入防护。"""
from __future__ import annotations

import pytest
from openpyxl import load_workbook

from module.Tool.LexiconOps import (
    LexiconOpsError,
    apply_translate_results,
    auto_categorize_entries,
    build_glossary_header_map,
    build_preserve_header_map,
    categorize_term,
    collect_glossary_translate_tasks,
    decode_llm_jsonline,
    extract_context_from_info,
    translate_glossary_llm,
    dedupe_glossary_entries,
    dedupe_preserve_entries,
    export_glossary_excel_bytes,
    export_preserve_excel_bytes,
    import_glossary_excel_bytes,
    import_preserve_excel_bytes,
    merge_candidate_entries,
    merge_glossary_entries,
    normalize_glossary_src,
    normalize_preserve_rows,
    scan_preserve_variables,
)


def test_glossary_excel_roundtrip_and_header_aliases():
    rows = [
        {"src": "Alice", "dst": "爱丽丝", "type": "角色", "comment": "主角"},
        {"src": "Sword", "dst": "剑", "type": "物品", "comment": ""},
    ]
    data = export_glossary_excel_bytes(rows)
    imported = import_glossary_excel_bytes(data)
    assert len(imported) == 2
    assert imported[0]["src"] == "Alice"
    assert imported[0]["dst"] == "爱丽丝"

    # 英文表头别名
    from openpyxl import Workbook
    import io

    wb = Workbook()
    sheet = wb.active
    sheet.append(["source", "target", "category", "note"])
    sheet.append(["Bob", "鲍勃", "角色", "x"])
    buf = io.BytesIO()
    wb.save(buf)
    alias_rows = import_glossary_excel_bytes(buf.getvalue())
    assert alias_rows[0]["src"] == "Bob"
    assert build_glossary_header_map(["原文", "译文"]) == {"src": 0, "dst": 1}


def test_formula_injection_export_prefixes_tab():
    import io

    data = export_glossary_excel_bytes(
        [{"src": "=1+1", "dst": "+cmd", "type": "@x", "comment": "-y"}]
    )
    wb = load_workbook(io.BytesIO(data))
    sheet = wb.active
    assert str(sheet.cell(2, 1).value).startswith("\t=")
    assert sheet.cell(2, 1).number_format == "@"
    assert sheet.cell(2, 1).data_type == "s"


def test_excel_size_limit_reject():
    with pytest.raises(LexiconOpsError):
        import_glossary_excel_bytes(b"x" * (5 * 1024 * 1024 + 1))


def test_dedupe_merge_and_candidates():
    assert normalize_glossary_src('  "Alice"  ') == "alice"
    merged = merge_glossary_entries(
        {"src": "Alice", "dst": "", "type": "", "comment": "a"},
        {"src": "Alice", "dst": "爱丽丝", "type": "角色", "comment": "longer note here"},
    )
    assert merged["dst"] == "爱丽丝"
    assert merged["type"] == "角色"

    deduped = dedupe_glossary_entries(
        [
            {"src": "Alice", "dst": "", "type": "", "comment": ""},
            {"src": "alice", "dst": "爱丽丝", "type": "角色", "comment": "n"},
        ]
    )
    assert len(deduped) == 1
    assert deduped[0]["dst"] == "爱丽丝"

    result_rows, added, updated, count_map = merge_candidate_entries(
        [{"src": "Old", "dst": "旧", "type": "", "comment": "", "candidate": False}],
        [{"source": "New", "target": "", "type": "术语", "count": 3}],
    )
    assert added == 1
    assert updated == 0
    assert any(r["src"] == "New" and r["candidate"] is True for r in result_rows)
    assert count_map[normalize_glossary_src("New")] == 3


def test_classify_keywords():
    assert categorize_term("Dark Forest") == "地名"
    assert categorize_term("magic sword") == "物品"
    changed, rows = auto_categorize_entries(
        [
            {"src": "school campus", "type": ""},
            {"src": "Alice", "type": "角色"},
        ]
    )
    assert changed == 1
    assert rows[0]["type"] == "地名"
    assert rows[1]["type"] == "角色"


def test_preserve_excel_and_variable_scan(tmp_path, monkeypatch):
    game = tmp_path / "game"
    game.mkdir()
    (game / "script.rpy").write_text(
        'label start:\n    "Hello [player_name] and [mom]."\n',
        encoding="utf-8",
    )
    (game / "tl" / "chinese").mkdir(parents=True)
    (game / "tl" / "chinese" / "old.rpy").write_text('"[player_name]"\n', encoding="utf-8")

    class FakeConfig:
        input_folder = str(game)
        output_folder = ""
        renpy_game_folder = ""

    result = scan_preserve_variables(FakeConfig())
    srcs = {item["src"] for item in result["entries"]}
    assert "[player_name]" in srcs
    assert "[mom]" in srcs
    # tl 内不应污染（扫描会跳过 tl 路径下的文件）
    assert result["cleared"] is False

    data = export_preserve_excel_bytes([{"src": "[x]", "comment": "c"}])
    imported = import_preserve_excel_bytes(data)
    assert imported[0]["src"] == "[x]"
    assert build_preserve_header_map(["text", "note"]) == {"src": 0, "comment": 1}
    assert normalize_preserve_rows(["[a]", {"src": "[b]", "info": "i"}])[1]["comment"] == "i"

    deduped = dedupe_preserve_entries(
        [{"src": "[a]", "comment": ""}, {"src": "[A]", "comment": "keep"}]
    )
    assert len(deduped) == 1
    assert deduped[0]["comment"] == "keep"


def test_translate_helpers():
    tasks = collect_glossary_translate_tasks(
        [
            {"src": "a", "dst": ""},
            {"src": "b", "dst": "b"},
            {"src": "c", "dst": "已译"},
        ]
    )
    assert tasks == [(0, "a"), (1, "b")]
    rows, applied = apply_translate_results(
        [{"src": "a", "dst": ""}, {"src": "c", "dst": "已译"}],
        [(0, "甲"), (1, "不应覆盖")],
    )
    assert applied == 1
    assert rows[0]["dst"] == "甲"
    assert rows[1]["dst"] == "已译"
    assert decode_llm_jsonline('{"0": "甲"}\n{"1": "乙"}', 2) == ["甲", "乙"]


def test_decode_llm_jsonline_structured_translations():
    payload = '{"translations":[{"request_index":0,"text":"甲"},{"request_index":1,"text":"乙"}],"new_glossary":[]}'
    assert decode_llm_jsonline(payload, 2) == ["甲", "乙"]
    inputs = '{"inputs":[{"request_index":1,"text":"乙"},{"request_index":0,"text":"甲"}]}'
    assert decode_llm_jsonline(inputs, 2) == ["甲", "乙"]


def test_decode_llm_jsonline_jsonline_out_of_order():
    payload = '{"request_index":1,"text":"乙"}\n{"request_index":0,"text":"甲"}'
    assert decode_llm_jsonline(payload, 2) == ["甲", "乙"]


def test_decode_llm_jsonline_legacy_digit_keys():
    assert decode_llm_jsonline('{"0": "甲"}\n{"1": "乙"}', 2) == ["甲", "乙"]
    assert decode_llm_jsonline('{"1": "乙", "0": "甲"}', 2) == ["甲", "乙"]


def test_decode_llm_jsonline_rejects_bad_indexes():
    assert decode_llm_jsonline('{"request_index":0,"text":"甲"}\n{"request_index":2,"text":"越界"}', 2) == ["", ""]
    assert decode_llm_jsonline('{"request_index":0,"text":"甲"}\n{"request_index":0,"text":"重复"}', 1) == [""]
    assert decode_llm_jsonline('{"request_index":0,"text":"甲"}', 2) == ["", ""]


def test_decode_llm_jsonline_fence_and_bad_fields():
    assert decode_llm_jsonline('{"request_index":0,"text":1}', 1) == [""]
    assert decode_llm_jsonline('{"text":"甲"}', 1) == [""]
    fenced = '```json\n{"translations":[{"request_index":0,"text":"甲"},{"request_index":1,"text":"乙"}]}\n```'
    assert decode_llm_jsonline(fenced, 2) == ["甲", "乙"]


def test_decode_llm_jsonline_empty_or_prose():
    assert decode_llm_jsonline("", 2) == ["", ""]
    assert decode_llm_jsonline("这是解释，不是译文。", 2) == ["", ""]


def test_decode_llm_jsonline_single_record():
    payload = '{\n  "request_index": 0,\n  "text": "甲"\n}'
    assert decode_llm_jsonline(payload, 1) == ["甲"]


def test_extract_context_from_info_strips_location_and_caps_length():
    assert extract_context_from_info("script.rpy:2079\nMeow-Meow Supreme™. Open happiness.") == "Meow-Meow Supreme™. Open happiness."
    assert extract_context_from_info("script.rpy:2079") == ""
    assert extract_context_from_info("script.rpy:2079\n") == ""
    assert extract_context_from_info("Open happiness.") == "Open happiness."
    assert extract_context_from_info("") == ""
    long = "句" * 250
    assert extract_context_from_info(long) == "句" * 200


def test_translate_glossary_llm_appends_context_without_changing_srcs(monkeypatch):
    from module.Config import Config

    seen: dict = {}

    class Builder:
        def __init__(self, config):
            seen["config"] = config

        def generate_prompt(self, srcs, samples, precedings, local_flag):
            seen["srcs"] = list(srcs)
            lines = "\n".join('{"request_index":%d,"text":"%s"}' % (index, src) for index, src in enumerate(srcs))
            return [{"role": "system", "content": "sys"}, {"role": "user", "content": lines}], []

        def generate_prompt_sakura(self, srcs, items=None):
            return self.generate_prompt(srcs, [], [], False)

    class Requester:
        def __init__(self, config, platform, batch_index):
            pass

        def request(self, messages, response_shape="none"):
            seen["messages"] = messages
            body = "\n".join('{"request_index":%d,"text":"译%d"}' % (index, index) for index in range(len(seen["srcs"])))
            return False, "", body, 0, 0

    monkeypatch.setattr("module.PromptBuilder.PromptBuilder", Builder)
    monkeypatch.setattr("module.Engine.TaskRequester.TaskRequester", Requester)
    tasks = [(4, "Shi Fu"), (9, "Luma")]
    contexts = {"Shi Fu": "Shi Fu bowed.", "Other": "nope"}
    result = translate_glossary_llm(tasks, Config(), {"api_format": "openai"}, use_context=True, contexts=contexts)
    assert seen["srcs"] == ["Shi Fu", "Luma"]
    user = seen["messages"][1]["content"]
    assert "以下词条的原始出处语境，仅供判断含义，不要翻译这些句子：" in user
    assert "- Shi Fu :: Shi Fu bowed." in user
    assert "nope" not in user
    assert user.count("request_index") == 2
    assert result == [(4, "译0"), (9, "译1")]

    translate_glossary_llm(tasks, Config(), {"api_format": "openai"}, use_context=False, contexts=contexts)
    assert "bowed" not in seen["messages"][1]["content"]
    assert seen["srcs"] == ["Shi Fu", "Luma"]

    translate_glossary_llm(tasks, Config(), {"api_format": "openai"}, use_context=True, contexts={"Luma": "Luma waved."})
    user = seen["messages"][1]["content"]
    assert "Shi Fu bowed" not in user
    assert "- Luma :: Luma waved." in user
    assert seen["srcs"] == ["Shi Fu", "Luma"]
    assert user.count("request_index") == 2
