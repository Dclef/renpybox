"""SQLite 缓存行级增量 UPDATE 正确性、摘要一致性与外部写入回退测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from base.Base import Base
from module.Cache.CacheDB import CacheDB
from module.Cache.CacheItem import CacheItem
from module.Cache.CacheManager import CacheManager
from module.Cache.CacheProject import CacheProject


def _make_items(count: int) -> list[CacheItem]:
    return [
        CacheItem(
            src=f"Line {i}",
            dst="",
            row=i + 1,
            file_type=CacheItem.FileType.RENPY,
            file_path="script.rpy",
            text_type=CacheItem.TextType.RENPY,
            status=Base.TranslationStatus.UNTRANSLATED,
        )
        for i in range(count)
    ]


def test_incremental_save_updates_only_dirty_rows_and_preserves_exact_digest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = CacheManager(service=False)
    manager.cache_use_sqlite = True
    project = CacheProject(id="inc-demo")
    items = _make_items(20)

    full_calls: list[int] = []
    inc_calls: list[list[int]] = []
    orig_full = CacheDB.set_translation_cache_with_state
    orig_inc = CacheDB.update_translation_cache_incremental

    def spy_full(self, proj, item_list):
        full_calls.append(len(item_list))
        return orig_full(self, proj, item_list)

    def spy_inc(self, proj, row_updates, *, expected_digest, new_digest):
        inc_calls.append([row_id for row_id, _ in row_updates])
        return orig_inc(
            self,
            proj,
            row_updates,
            expected_digest=expected_digest,
            new_digest=new_digest,
        )

    monkeypatch.setattr(CacheDB, "set_translation_cache_with_state", spy_full)
    monkeypatch.setattr(CacheDB, "update_translation_cache_incremental", spy_inc)

    # 首次保存：走全量写入并建立行级快照
    assert manager.save_to_file(project, items, str(tmp_path), strict=True) is True
    assert full_calls == [20]
    assert inc_calls == []

    # 仅改第 3 条与第 15 条：第二次保存必须只 UPDATE 这 2 行
    items[2].set_dst("第三行译文")
    items[2].set_status(Base.TranslationStatus.TRANSLATED)
    items[14].set_manual_confirm(["check"])
    assert manager.save_to_file(project, items, str(tmp_path), strict=True) is True
    assert full_calls == [20]
    assert inc_calls == [[3, 15]]

    # 零脏行仅改项目进度：第三次保存传 0 行 UPDATE
    project.set_progress({"line": 2, "total_line": 20})
    assert manager.save_to_file(project, items, str(tmp_path), strict=True) is True
    assert inc_calls == [[3, 15], []]

    # 重新从磁盘读取：内容与 items_digest 必须与全量计算逐字节一致
    db = CacheDB(str(tmp_path / "cache" / CacheManager.CACHE_DB_NAME))
    reloaded = db.get_items()
    assert len(reloaded) == 20
    assert reloaded[2].get_dst() == "第三行译文"
    assert reloaded[2].get_status() == Base.TranslationStatus.TRANSLATED
    assert reloaded[14].get_manual_confirm() is not None
    assert db.get_items_digest() == CacheDB.items_digest(reloaded)
    reloaded_project = db.get_project()
    assert reloaded_project is not None
    assert reloaded_project.get_progress()["line"] == 2


def test_incremental_save_falls_back_to_full_write_after_external_db_modification(
    tmp_path: Path,
) -> None:
    manager = CacheManager(service=False)
    manager.cache_use_sqlite = True
    project = CacheProject(id="fallback-demo")
    items = _make_items(5)

    assert manager.save_to_file(project, items, str(tmp_path), strict=True) is True

    # 模拟外部进程/另一个实例改写了数据库导致 items_digest 漂移
    db = CacheDB(str(tmp_path / "cache" / CacheManager.CACHE_DB_NAME))
    db.set_translation_cache(project, [CacheItem(src="external")])

    items[1].set_dst("本地恢复译文")
    assert manager.save_to_file(project, items, str(tmp_path), strict=True) is True

    reloaded = db.get_items()
    assert len(reloaded) == 5
    assert reloaded[1].get_dst() == "本地恢复译文"
    assert db.get_items_digest() == CacheDB.items_digest(reloaded)


def test_compute_digest_from_chunks_matches_items_digest_across_chunk_boundaries() -> None:
    # 超过 2048 分块边界，确认拼接逗号与完整流式哈希逐字节一致
    items = _make_items(2100)
    chunks = [CacheDB._serialize_item(item)[1] for item in items]
    assert CacheDB.compute_digest_from_chunks(chunks) == CacheDB.items_digest(items)
