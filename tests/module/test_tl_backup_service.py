"""tl 快照、原地增量与禁翻表合并。"""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from module.OneKey import flow
from module.Renpy.ProjectPaths import RenpyProjectPaths
from module.Tool import LexiconOps, TlBackupService
from module.Tool.TlBackupService import TlBackupError


def _project(tmp_path: Path, language: str = "chinese") -> tuple[Path, Path]:
    root = tmp_path / "Story"
    tl = root / "game" / "tl" / language
    tl.mkdir(parents=True)
    return root, tl


def _sha256_tree(root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        relative = path.relative_to(root).as_posix()
        hashes[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def test_missing_or_empty_tl_returns_none(tmp_path):
    root, tl = _project(tmp_path)
    assert TlBackupService.create_snapshot(root, "chinese", "manual") is None
    tl.rmdir()
    assert TlBackupService.create_snapshot(root, "chinese", "manual") is None
    assert TlBackupService.list_snapshots(root) == []


def test_create_list_and_restore_round_trip_hashes(tmp_path):
    root, tl = _project(tmp_path)
    nested = tl / "script" / "plot"
    nested.mkdir(parents=True)
    (nested / "a.rpy").write_text('old "Hello [hero]"\n', encoding="utf-8")
    (tl / "b.rpy").write_bytes(b"\xff\xfe binary-ish")
    before = _sha256_tree(tl)

    created = TlBackupService.create_snapshot(root, "chinese", "incremental_merge")
    assert created is not None
    assert created["language"] == "chinese"
    assert created["reason"] == "incremental_merge"
    assert created["file_count"] == 2
    assert created["total_bytes"] == sum(path.stat().st_size for path in tl.rglob("*") if path.is_file())
    zip_path = Path(created["path"])
    with zipfile.ZipFile(zip_path) as archive:
        names = set(archive.namelist())
        assert "script/plot/a.rpy" in names
        assert "b.rpy" in names
        assert ".renpybox_snapshot.json" in names
        meta = json.loads(archive.read(".renpybox_snapshot.json"))
    assert meta["snapshot_id"] == created["snapshot_id"]
    assert meta["file_count"] == 2

    (nested / "a.rpy").write_text("changed\n", encoding="utf-8", newline="\n")
    (tl / "b.rpy").write_text("changed\n", encoding="utf-8", newline="\n")
    (tl / "extra.rpy").write_text("extra\n", encoding="utf-8", newline="\n")
    changed = _sha256_tree(tl)
    assert changed != before

    restored = TlBackupService.restore_snapshot(root, "chinese", created["snapshot_id"])
    assert restored["restored_id"] == created["snapshot_id"]
    assert restored["file_count"] == 2
    assert restored["pre_restore_snapshot"]["reason"] == "pre_restore"
    assert _sha256_tree(tl) == before

    listed = TlBackupService.list_snapshots(root, "chinese")
    assert listed[0]["snapshot_id"] == restored["pre_restore_snapshot"]["snapshot_id"]
    assert any(item["snapshot_id"] == created["snapshot_id"] for item in listed)
    assert TlBackupService.list_snapshots(root, "japanese") == []

    pre_zip = Path(restored["pre_restore_snapshot"]["path"])
    with zipfile.ZipFile(pre_zip) as archive:
        assert archive.read("script/plot/a.rpy") == b"changed\n"
        assert archive.read("extra.rpy") == b"extra\n"


def test_same_second_names_do_not_overwrite(tmp_path, monkeypatch):
    root, tl = _project(tmp_path)
    (tl / "a.rpy").write_text("v1\n", encoding="utf-8", newline="\n")
    fixed = TlBackupService.datetime(2026, 12, 7, 1, 0, 0, 123000, tzinfo=TlBackupService.timezone.utc)

    class FrozenDateTime:
        @classmethod
        def now(cls, tz=None):
            return fixed

    monkeypatch.setattr(TlBackupService, "datetime", FrozenDateTime)
    first = TlBackupService.create_snapshot(root, "chinese", "manual")
    (tl / "a.rpy").write_text("v2\n", encoding="utf-8", newline="\n")
    second = TlBackupService.create_snapshot(root, "chinese", "manual")
    assert first is not None and second is not None
    assert first["snapshot_id"] != second["snapshot_id"]
    assert Path(first["path"]).is_file() and Path(second["path"]).is_file()
    with zipfile.ZipFile(first["path"]) as archive:
        assert archive.read("a.rpy") == b"v1\n"
    with zipfile.ZipFile(second["path"]) as archive:
        assert archive.read("a.rpy") == b"v2\n"


def test_prune_keeps_ten_newest_per_language(tmp_path):
    root, tl = _project(tmp_path)
    (tl / "a.rpy").write_text("one\n", encoding="utf-8")
    japanese = root / "game" / "tl" / "japanese"
    japanese.mkdir()
    (japanese / "a.rpy").write_text("jp\n", encoding="utf-8")
    ids = []
    for index in range(12):
        (tl / "a.rpy").write_text(f"rev-{index}\n", encoding="utf-8")
        created = TlBackupService.create_snapshot(root, "chinese", "incremental_extract", keep=10)
        assert created is not None
        ids.append(created["snapshot_id"])
    kept = TlBackupService.create_snapshot(root, "japanese", "manual", keep=10)
    chinese = TlBackupService.list_snapshots(root, "chinese")
    assert len(chinese) == 10
    kept_ids = {item["snapshot_id"] for item in chinese}
    assert ids[0] not in kept_ids and ids[1] not in kept_ids
    assert ids[-1] in kept_ids
    assert kept is not None
    assert any(item["snapshot_id"] == kept["snapshot_id"] for item in TlBackupService.list_snapshots(root, "japanese"))


def test_agent_edit_snapshots_are_pruned_separately(tmp_path):
    root, tl = _project(tmp_path)
    (tl / "a.rpy").write_text("base\n", encoding="utf-8")
    extract = TlBackupService.create_snapshot(root, "chinese", "incremental_extract", keep=10)
    assert extract is not None
    agent_ids = []
    for index in range(6):
        (tl / "a.rpy").write_text(f"agent-{index}\n", encoding="utf-8")
        created = TlBackupService.create_snapshot(root, "chinese", "agent_edit", keep=5)
        assert created is not None
        agent_ids.append(created["snapshot_id"])

    listed = TlBackupService.list_snapshots(root, "chinese")
    agent_kept = [item["snapshot_id"] for item in listed if item["reason"] == "agent_edit"]
    assert len(agent_kept) == 5
    assert agent_ids[0] not in agent_kept
    assert any(item["snapshot_id"] == extract["snapshot_id"] for item in listed)

    # 非 Agent 快照照常按 10 份裁剪，且不把 Agent 快照算进去
    for index in range(10):
        (tl / "a.rpy").write_text(f"merge-{index}\n", encoding="utf-8")
        TlBackupService.create_snapshot(root, "chinese", "incremental_merge", keep=10)
    listed = TlBackupService.list_snapshots(root, "chinese")
    assert len([item for item in listed if item["reason"] != "agent_edit"]) == 10
    assert len([item for item in listed if item["reason"] == "agent_edit"]) == 5
    assert all(item["snapshot_id"] != extract["snapshot_id"] for item in listed)


def test_keep_zero_still_returns_new_snapshot(tmp_path):
    root, tl = _project(tmp_path)
    (tl / "a.rpy").write_text("one\n", encoding="utf-8")
    created = TlBackupService.create_snapshot(root, "chinese", "manual", keep=0)
    assert created is not None
    assert Path(created["path"]).is_file()


def test_restore_rename_failure_rolls_back_and_reports_pre_snapshot(tmp_path, monkeypatch):
    root, tl = _project(tmp_path)
    original = tl / "keep.rpy"
    original.write_text("safe\n", encoding="utf-8")
    created = TlBackupService.create_snapshot(root, "chinese", "manual")
    assert created is not None
    original.write_text("changed\n", encoding="utf-8")

    real_rename = Path.rename

    def boom(self, target):
        target_path = Path(target)
        if self.name.endswith("restore-staging") and target_path == tl:
            raise OSError("simulated rename failure")
        return real_rename(self, target)

    monkeypatch.setattr(Path, "rename", boom)
    with pytest.raises(TlBackupError, match="pre_restore 快照") as excinfo:
        TlBackupService.restore_snapshot(root, "chinese", created["snapshot_id"])

    listed = TlBackupService.list_snapshots(root, "chinese")
    pre_ids = [item["snapshot_id"] for item in listed if item.get("reason") == "pre_restore"]
    assert pre_ids
    assert pre_ids[0] in str(excinfo.value)
    assert original.read_text(encoding="utf-8") == "changed\n"
    assert tl.is_dir()
    assert not (tl.parent / ".chinese.restore-staging").exists()


def test_scan_preserve_reads_only_text_preserve_data(tmp_path):
    game = tmp_path / "game"
    game.mkdir()
    (game / "script.rpy").write_text('"Hi [player_name]"\n', encoding="utf-8")
    config = SimpleNamespace(
        input_folder=str(game),
        output_folder="",
        renpy_game_folder=str(game),
        text_preserve_data=[{"src": "[keep]", "comment": "禁翻表"}],
        do_not_translate_data=[{"src": "[asset_only]", "comment": "项目资产"}],
    )
    merged = LexiconOps.scan_preserve_variables(config, merge=True)
    srcs = {item["src"] for item in merged["entries"]}
    assert "[keep]" in srcs
    assert "[player_name]" in srcs
    assert "[asset_only]" not in srcs


def test_restore_rejects_path_traversal_and_keeps_files(tmp_path):
    root, tl = _project(tmp_path)
    original = tl / "keep.rpy"
    original.write_text("safe\n", encoding="utf-8")
    created = TlBackupService.create_snapshot(root, "chinese", "manual")
    assert created is not None
    backup = Path(created["path"]).parent
    malicious = backup / "chinese-20990101-000000-evil.zip"
    with zipfile.ZipFile(malicious, "w") as archive:
        archive.writestr(
            ".renpybox_snapshot.json",
            json.dumps({
                "snapshot_id": malicious.stem,
                "language": "chinese",
                "reason": "evil",
                "created_at": "2099-01-01T00:00:00+00:00",
                "file_count": 1,
                "total_bytes": 4,
            }),
        )
        archive.writestr("../escaped.rpy", "pwn\n")
        archive.writestr("foo/../../outside.rpy", "pwn\n")
        archive.writestr("/abs.rpy", "pwn\n")
        archive.writestr("C:/windows.rpy", "pwn\n")

    with pytest.raises(TlBackupError, match="非法路径|越界"):
        TlBackupService.restore_snapshot(root, "chinese", malicious.stem)
    assert original.read_text(encoding="utf-8") == "safe\n"
    assert not (root / "escaped.rpy").exists()
    assert not (tl.parent / "outside.rpy").exists()
    assert not (root / "outside.rpy").exists()


def test_language_and_snapshot_id_cannot_escape(tmp_path):
    root, tl = _project(tmp_path)
    (tl / "a.rpy").write_text("x\n", encoding="utf-8")
    with pytest.raises(TlBackupError):
        TlBackupService.create_snapshot(root, "../evil", "manual")
    with pytest.raises(TlBackupError):
        TlBackupService.create_snapshot(root, "chinese/evil", "manual")
    created = TlBackupService.create_snapshot(root, "chinese", "manual")
    assert created is not None
    with pytest.raises(TlBackupError):
        TlBackupService.restore_snapshot(root, "chinese", "../" + created["snapshot_id"])
    assert list(root.rglob("*.zip"))
    assert all(path.parent == root / "RenpyBox_Translation" / ".backups" for path in root.rglob("*.zip"))


def test_pre_restore_failure_does_not_replace_tl(tmp_path, monkeypatch):
    root, tl = _project(tmp_path)
    target = tl / "a.rpy"
    target.write_text("current\n", encoding="utf-8")
    created = TlBackupService.create_snapshot(root, "chinese", "manual")
    assert created is not None
    target.write_text("edited\n", encoding="utf-8")
    real = TlBackupService.create_snapshot

    def fail_pre_restore(*args, **kwargs):
        reason = kwargs.get("reason", args[2] if len(args) > 2 else "")
        if reason == "pre_restore":
            raise TlBackupError("磁盘已满")
        return real(*args, **kwargs)

    monkeypatch.setattr(TlBackupService, "create_snapshot", fail_pre_restore)
    with pytest.raises(TlBackupError, match="磁盘已满"):
        TlBackupService.restore_snapshot(root, "chinese", created["snapshot_id"])
    assert target.read_text(encoding="utf-8") == "edited\n"


def test_snapshot_failure_aborts_incremental_apply(tmp_path, monkeypatch):
    root, tl = _project(tmp_path)
    (tl / "keep.rpy").write_text("原译文\n", encoding="utf-8")
    paths = RenpyProjectPaths.from_path(root, "chinese")
    assert paths is not None
    paths_output = paths.translation_output_dir.parent / f"{paths.language}_new"
    paths_output.mkdir(parents=True)
    called = {"merge": 0}

    class Extractor:
        def set_progress_callback(self, callback):
            pass

        def merge_incremental_folder(self, *args, **kwargs):
            called["merge"] += 1
            return SimpleNamespace(success=True, message="merged")

    def explode(*args, **kwargs):
        raise TlBackupError("快照磁盘失败")

    monkeypatch.setattr(TlBackupService, "create_snapshot", explode)
    with pytest.raises(RuntimeError, match="快照失败，已中止写入"):
        flow.apply_incremental_translation(
            extractor=Extractor(),
            config=SimpleNamespace(),
            game_dir=str(paths.project_root),
            tl_name=paths.language,
            output_dir=paths_output,
            main_output=paths.translation_output_dir,
            incremental_dir=paths.tl_root / f"{paths.language}_new",
        )
    assert called["merge"] == 0
    assert (tl / "keep.rpy").read_text(encoding="utf-8") == "原译文\n"


def test_in_place_extract_snapshots_and_removes_empty_new_dir(tmp_path):
    root, tl = _project(tmp_path)
    (tl / "a.rpy").write_text("keep\n", encoding="utf-8")
    seen: dict[str, object] = {}

    class Fake:
        def set_progress_callback(self, callback):
            pass

        def set_cancel_callback(self, callback):
            pass

        def extract_incremental(self, game_dir, tl_name, exe_path=None, use_official=True, output_to_separate_folder=True, config_snapshot=None):
            seen["separate"] = output_to_separate_folder
            new_dir = Path(game_dir) / "game" / "tl" / f"{tl_name}_new"
            new_dir.mkdir(parents=True, exist_ok=True)
            return SimpleNamespace(success=True, message="ok", cancelled=False, incremental_dir=None, tl_dir=tl)

    ok, _message, result = flow.extract_project_text(
        str(root), "chinese", incremental=True, in_place=True, extractor=Fake(),
    )
    assert ok is True
    assert seen["separate"] is False
    assert result.snapshot["reason"] == "incremental_extract"
    assert not (root / "game" / "tl" / "chinese_new").exists()


def test_merged_cleanup_keeps_unapplied_output_new_dir(tmp_path):
    """合并后清理 tl 侧 _new，输出侧 _new 里没应用的译文不能跟着删。"""
    root, tl = _project(tmp_path)
    (tl / "a.rpy").write_text("keep\n", encoding="utf-8")
    paths = RenpyProjectPaths.from_path(root, "chinese")
    assert paths is not None
    staging = paths.tl_root / "chinese_new"
    staging.mkdir()
    (staging / "delta.rpy").write_text("merged\n", encoding="utf-8")
    output_new = paths.translation_output_dir.parent / "chinese_new"
    output_new.mkdir(parents=True)
    (output_new / "delta.rpy").write_text("translated, not applied\n", encoding="utf-8")
    empty_root = tmp_path / "Empty"
    (empty_root / "game" / "tl" / "chinese").mkdir(parents=True)
    empty_paths = RenpyProjectPaths.from_path(empty_root, "chinese")
    assert empty_paths is not None
    empty_output_new = empty_paths.translation_output_dir.parent / "chinese_new"
    empty_output_new.mkdir(parents=True)

    flow.remove_incremental_work_dirs(root, "chinese", only_if_empty=False)
    flow.remove_incremental_work_dirs(empty_root, "chinese", only_if_empty=False)

    assert not staging.exists()
    assert (output_new / "delta.rpy").read_text(encoding="utf-8") == "translated, not applied\n"
    assert not empty_output_new.exists()


def test_separate_folder_mode_keeps_new_dir(tmp_path):
    root, tl = _project(tmp_path)
    (tl / "a.rpy").write_text("keep\n", encoding="utf-8")
    seen: dict[str, object] = {}

    class Fake:
        def set_progress_callback(self, callback):
            pass

        def set_cancel_callback(self, callback):
            pass

        def extract_incremental(self, game_dir, tl_name, exe_path=None, use_official=True, output_to_separate_folder=True, config_snapshot=None):
            seen["separate"] = output_to_separate_folder
            new_dir = Path(game_dir) / "game" / "tl" / f"{tl_name}_new"
            new_dir.mkdir(parents=True)
            (new_dir / "delta.rpy").write_text("new\n", encoding="utf-8")
            return SimpleNamespace(success=True, message="ok", cancelled=False, incremental_dir=new_dir, tl_dir=tl)

    ok, _message, result = flow.extract_project_text(
        str(root),
        "chinese",
        incremental=True,
        output_to_separate_folder=True,
        in_place=False,
        extractor=Fake(),
    )
    assert ok is True
    assert seen["separate"] is True
    assert (root / "game" / "tl" / "chinese_new" / "delta.rpy").is_file()
    assert not hasattr(result, "snapshot")


def test_scan_preserve_merges_manual_rows_and_reads_tl_when_source_is_packaged(tmp_path):
    game = tmp_path / "game"
    game.mkdir()
    (game / "script.rpyc").write_bytes(b"packed")
    tl = game / "tl" / "chinese"
    tl.mkdir(parents=True)
    (tl / "script.rpy").write_text(
        'translate chinese strings:\n    old "Hi [hero_name]"\n    new "你好 [hero_name]"\n',
        encoding="utf-8",
    )
    (tl / "other.rpy").write_text(
        'translate chinese strings:\n    old "[side_quest]"\n    new "支线"\n',
        encoding="utf-8",
    )
    config = SimpleNamespace(
        input_folder=str(game),
        output_folder="",
        renpy_game_folder=str(game),
        renpy_tl_folder=str(tl),
        renpy_project_path=str(tmp_path),
        text_preserve_enable=True,
        text_preserve_data=[
            {"src": "[manual]", "comment": "手工", "enabled": False, "regex": True, "metadata": {"owner": "user"}},
            {"src": "[hero_name]", "comment": "已有"},
        ],
    )
    merged = LexiconOps.scan_preserve_variables(config, merge=True)
    rows = {item["src"]: item for item in merged["entries"]}
    assert merged["cleared"] is False
    assert rows["[manual]"]["enabled"] is False
    assert rows["[manual]"]["comment"] == "手工"
    assert rows["[manual]"]["metadata"]["owner"] == "user"
    assert rows["[hero_name]"]["comment"] == "已有"
    assert "[side_quest]" in rows
    assert merged["entries"][0]["src"] == "[manual]"

    overwritten = LexiconOps.scan_preserve_variables(config, merge=False)
    overwritten_srcs = [item["src"] for item in overwritten["entries"]]
    assert "[manual]" not in overwritten_srcs
    assert "[hero_name]" in overwritten_srcs
    assert "[side_quest]" in overwritten_srcs


def test_scan_preserve_tl_fallback_reads_current_language_full_files(tmp_path):
    game = tmp_path / "game"
    game.mkdir()
    (game / "script.rpyc").write_bytes(b"packed")
    chinese = game / "tl" / "chinese"
    english = game / "tl" / "english"
    chinese_new = game / "tl" / "chinese_new"
    english_new = game / "tl" / "english_new"
    chinese.mkdir(parents=True)
    english.mkdir(parents=True)
    chinese_new.mkdir(parents=True)
    english_new.mkdir(parents=True)
    (chinese / "script.rpy").write_text(
        "\n".join(
            [
                "translate chinese strings:",
                '    old "Hi [from_old]"',
                '    new "你好 [from_new]"',
                "",
                "translate chinese start_1:",
                '    # e "Keep [from_comment]"',
                '    e "留下 [from_dialogue_new]"',
                "",
                "translate chinese python:",
                '    tip = "提示 [from_python]"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    (english / "script.rpy").write_text(
        'translate english strings:\n    old "Hi [from_english]"\n    new "Hi"\n',
        encoding="utf-8",
    )
    (chinese_new / "delta.rpy").write_text(
        'translate chinese strings:\n    old "Hi [from_new_dir]"\n    new "你好 [from_new_dir_new]"\n',
        encoding="utf-8",
    )
    (english_new / "delta.rpy").write_text(
        'translate english strings:\n    old "Hi [from_english_new]"\n    new "Hi"\n',
        encoding="utf-8",
    )
    config = SimpleNamespace(
        input_folder=str(game),
        output_folder="",
        renpy_game_folder=str(game),
        renpy_tl_folder=str(chinese),
        renpy_project_path=str(tmp_path),
        text_preserve_data=[],
    )
    srcs = {item["src"] for item in LexiconOps.scan_preserve_variables(config, merge=False)["entries"]}
    assert "[from_old]" in srcs
    assert "[from_comment]" in srcs
    assert "[from_new]" in srcs
    assert "[from_dialogue_new]" in srcs
    assert "[from_python]" in srcs
    assert "[from_new_dir]" in srcs
    assert "[from_new_dir_new]" in srcs
    assert "[from_english]" not in srcs
    assert "[from_english_new]" not in srcs


def test_restore_progress_callback_reports_pre_snapshot_and_files(tmp_path):
    root, tl = _project(tmp_path)
    (tl / "a.rpy").write_text("one\n", encoding="utf-8")
    (tl / "b.rpy").write_text("two\n", encoding="utf-8")
    created = TlBackupService.create_snapshot(root, "chinese", "manual")
    assert created is not None
    (tl / "a.rpy").write_text("changed\n", encoding="utf-8")
    events: list[tuple[str, int, int]] = []

    restored = TlBackupService.restore_snapshot(
        root,
        "chinese",
        created["snapshot_id"],
        progress=lambda message, done, total: events.append((message, done, total)),
    )
    assert restored["file_count"] == 2
    assert events
    assert events[0][0] == "正在创建回档前快照"
    assert any(message.startswith("正在恢复 ") and total == 2 for message, _done, total in events)
    assert events[-1] == ("正在恢复 2/2 个文件", 2, 2)
    with zipfile.ZipFile(created["path"]) as archive:
        assert archive.getinfo("a.rpy").compress_type == zipfile.ZIP_DEFLATED
        assert ".renpybox_snapshot.json" in archive.namelist()
    listed = TlBackupService.list_snapshots(root, "chinese")
    assert any(item["snapshot_id"] == created["snapshot_id"] for item in listed)
