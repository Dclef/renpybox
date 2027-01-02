"""StudioService 单元测试：路径沙箱、脚本读写增删、角色声明、素材导入与解析。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from module.Renpy.StudioService import (
    StudioConflictError,
    StudioPathError,
    StudioService,
    parse_characters_in_text,
    parse_script_labels,
    resolve_safe_game_path,
)


def _make_game_dir(tmp_path: Path) -> Path:
    game_dir = tmp_path / "MyGame" / "game"
    game_dir.mkdir(parents=True)
    (game_dir / "script.rpy").write_text(
        'define e = Character("艾琳", color="#ff8800", image="eileen")\n\n'
        "label start:\n"
        '    e "你好，世界！"\n'
        "    jump chapter1\n",
        encoding="utf-8",
    )
    (game_dir / "options.rpy").write_text(
        'define config.name = "MyGame"\n',
        encoding="utf-8",
    )
    (game_dir / "tl" / "chinese").mkdir(parents=True)
    (game_dir / "tl" / "chinese" / "script.rpy").write_text(
        "# translation file should be ignored\n",
        encoding="utf-8",
    )
    return game_dir


def test_resolve_safe_game_path_rejects_traversal_protected_and_symlinks(tmp_path: Path) -> None:
    game_dir = _make_game_dir(tmp_path)

    resolved, rel = resolve_safe_game_path(game_dir, r"scenes\chapter1.rpy")
    assert rel == "scenes/chapter1.rpy"
    assert resolved == (game_dir / "scenes" / "chapter1.rpy").resolve()

    for bad in [
        "",
        "../outside.rpy",
        "scenes/../../outside.rpy",
        "/etc/passwd",
        r"C:\Windows\win.ini",
        "script.rpy\x00.txt",
        "tl/chinese/script.rpy",
        "cache/bytecode.rpyb",
        "saves/auto.save",
        "__pycache__/foo.py",
        ".git/config",
    ]:
        with pytest.raises(StudioPathError):
            resolve_safe_game_path(game_dir, bad)

    # 符号链接逃逸拦截
    outside = tmp_path / "secret.rpy"
    outside.write_text("# secret\n", encoding="utf-8")
    link = game_dir / "link.rpy"
    try:
        os.symlink(outside, link)
    except OSError:
        pytest.skip("symlink not permitted in this environment")
    with pytest.raises(StudioPathError):
        resolve_safe_game_path(game_dir, "link.rpy")


def test_list_scripts_and_characters_priority_and_skip_tl(tmp_path: Path) -> None:
    game_dir = _make_game_dir(tmp_path)
    (game_dir / "chapter2.rpy").write_text(
        "label ch2_intro(flag=True):\n    return\n",
        encoding="utf-8",
    )
    (game_dir / "characters.rpy").write_text(
        'define guide = Character("向导", color="#6ea8fe")\n',
        encoding="utf-8",
    )

    scripts = StudioService.list_scripts(game_dir)
    paths = [item["path"] for item in scripts]
    assert paths == ["script.rpy", "characters.rpy", "options.rpy", "chapter2.rpy"]
    assert scripts[0]["labels"] == [{"id": "start", "line": 3}]
    assert scripts[3]["labels"] == [{"id": "ch2_intro", "line": 1}]

    characters = StudioService.list_characters(game_dir)
    assert [c["var"] for c in characters] == ["e", "guide"]
    assert characters[0]["name"] == "艾琳"
    assert characters[0]["color"] == "#ff8800"
    assert characters[0]["image"] == "eileen"


def test_parse_helpers() -> None:
    content = (
        'define 10 hero = Character(_("勇者"), color="#112233")\n'
        "label prologue:\n"
        "    label .inner:\n"
        "        return\n"
    )
    labels = parse_script_labels(content)
    assert labels == [{"id": "prologue", "line": 2}]
    chars = parse_characters_in_text(content, "story.rpy")
    assert len(chars) == 1
    assert chars[0]["var"] == "hero"
    assert chars[0]["name"] == "勇者"
    assert chars[0]["color"] == "#112233"


def test_script_read_save_conflict_create_and_delete_protection(tmp_path: Path) -> None:
    game_dir = _make_game_dir(tmp_path)

    # 创建章节脚本（自动补 .rpy）
    created = StudioService.create_script(game_dir, "scenes/chapter1", template="chapter", label_name="ch1")
    assert created["path"] == "scenes/chapter1.rpy"
    assert "label ch1:" in created["content"]
    assert created["labels"] == [{"id": "ch1", "line": 3}]

    # 重名拒绝
    with pytest.raises(StudioConflictError):
        StudioService.create_script(game_dir, "scenes/chapter1.rpy")

    # 读取并保存（带 mtime 乐观锁）
    detail = StudioService.read_script(game_dir, "scenes/chapter1.rpy")
    saved = StudioService.save_script(
        game_dir,
        "scenes/chapter1.rpy",
        detail["content"] + "\nlabel ch1_end:\n    return\n",
        expected_mtime=detail["mtime"],
    )
    assert saved["ok"] is True
    assert len(saved["labels"]) == 2

    # 过期 mtime 触发冲突
    with pytest.raises(StudioConflictError):
        StudioService.save_script(
            game_dir,
            "scenes/chapter1.rpy",
            "# stale overwrite\n",
            expected_mtime=detail["mtime"] - 10.0,
        )

    # 不带 expected_mtime 可强制覆盖
    forced = StudioService.save_script(game_dir, "scenes/chapter1.rpy", "# forced\n", expected_mtime=None)
    assert forced["ok"] is True

    # 核心脚本受保护不可删除
    for protected in ("script.rpy", "options.rpy"):
        with pytest.raises(StudioPathError):
            StudioService.delete_script(game_dir, protected)

    # 普通脚本可删除
    deleted = StudioService.delete_script(game_dir, "scenes/chapter1.rpy")
    assert deleted == {"ok": True, "deleted": "scenes/chapter1.rpy"}
    assert not (game_dir / "scenes" / "chapter1.rpy").exists()


def test_upsert_character_updates_in_place_and_validates_inputs(tmp_path: Path) -> None:
    game_dir = _make_game_dir(tmp_path)

    res1 = StudioService.upsert_character(
        game_dir,
        var_name="alice",
        display_name="爱丽丝",
        color="#33aaff",
        image_tag="alice",
    )
    assert res1["ok"] is True
    assert res1["updated"] is False
    assert (game_dir / "characters.rpy").is_file()

    # 同变量原地更新，不重复追加
    res2 = StudioService.upsert_character(
        game_dir,
        var_name="alice",
        display_name="爱丽丝·新",
        color="#ff33aa",
    )
    assert res2["updated"] is True
    text = (game_dir / "characters.rpy").read_text(encoding="utf-8")
    assert text.count("define alice = Character(") == 1
    assert "爱丽丝·新" in text

    # 保留字与非法颜色拦截
    with pytest.raises(StudioPathError):
        StudioService.upsert_character(game_dir, var_name="jump", display_name="非法")
    with pytest.raises(StudioPathError):
        StudioService.upsert_character(game_dir, var_name="class", display_name="非法")
    with pytest.raises(StudioPathError):
        StudioService.upsert_character(game_dir, var_name="bob", display_name="鲍勃", color="red")


def test_import_asset_and_list_assets(tmp_path: Path) -> None:
    game_dir = _make_game_dir(tmp_path)
    src_bg = tmp_path / "bg classroom!!.png"
    src_bg.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    src_bgm = tmp_path / "theme.ogg"
    src_bgm.write_bytes(b"OggSfake")
    src_bad = tmp_path / "malware.exe"
    src_bad.write_bytes(b"MZ")

    imported_bg = StudioService.import_asset(game_dir, source_path=src_bg, category="images")
    assert imported_bg["path"].startswith("images/")
    assert imported_bg["snippet"].startswith("scene bg")

    imported_bgm = StudioService.import_asset(game_dir, source_path=src_bgm, category="audio")
    assert imported_bgm["path"] == "audio/theme.ogg"
    assert 'play music "audio/theme.ogg"' in imported_bgm["snippet"]

    # 重名不覆盖返回冲突
    with pytest.raises(StudioConflictError):
        StudioService.import_asset(game_dir, source_path=src_bgm, category="audio", overwrite=False)

    # 非法后缀拒绝
    with pytest.raises(StudioPathError):
        StudioService.import_asset(game_dir, source_path=src_bad, category="images")

    assets = StudioService.list_assets(game_dir)
    assert len(assets["images"]) == 1
    assert len(assets["audio"]) == 1
    assert assets["fonts"] == []


def test_build_blueprint_extracts_nodes_edges_orphans_and_backgrounds(tmp_path: Path) -> None:
    game_dir = tmp_path / "BpVN" / "game"
    (game_dir / "images").mkdir(parents=True)
    (game_dir / "images" / "bg_hall.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (game_dir / "script.rpy").write_text(
        'define a = Character("爱丽丝")\n\n'
        "label start:\n"
        "    scene bg hall with fade\n"
        '    a "请选择路线"\n'
        "    menu:\n"
        '        "去图书馆":\n'
        "            jump library\n"
        '        "回教室":\n'
        "            call classroom\n\n"
        "label library:\n"
        '    a "好安静。"\n'
        "    return\n\n"
        "label classroom:\n"
        '    "回到教室。"\n'
        "    return\n\n"
        "label unused_secret:\n"
        '    "未连接的彩蛋"\n',
        encoding="utf-8",
    )

    bp = StudioService.build_blueprint(game_dir)
    node_map = {n["id"]: n for n in bp["nodes"]}
    assert set(node_map) == {"start", "library", "classroom", "unused_secret"}
    assert node_map["start"]["is_entry"] is True
    assert node_map["start"]["is_orphan"] is False
    assert node_map["start"]["background_image"] == "images/bg_hall.png"
    assert node_map["start"]["dialogue_count"] == 1
    assert node_map["start"]["choice_count"] == 2
    assert node_map["library"]["has_return"] is True
    assert node_map["library"]["is_orphan"] is False
    assert node_map["classroom"]["is_orphan"] is False
    assert node_map["unused_secret"]["is_orphan"] is True

    edge_pairs = {(e["from"], e["to"], e["kind"], e["label"]) for e in bp["edges"]}
    assert ("start", "library", "choice", "去图书馆") in edge_pairs
    assert ("start", "classroom", "call", "回教室") in edge_pairs
    assert bp["stats"]["orphan_count"] == 1
    assert bp["stats"]["ending_count"] == 2

