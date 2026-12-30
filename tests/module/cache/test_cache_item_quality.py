import json

import pytest

from base.Base import Base
from module.Cache.CacheItem import CacheItem


def test_polished_is_an_item_only_completed_status() -> None:
    status = Base.TranslationStatus.POLISHED

    assert Base.is_item_status(status)
    assert Base.is_item_completed(status)
    assert Base.is_item_proofreadable(status)
    assert not Base.is_item_polishable(status)
    assert not Base.is_project_status(status)

    with pytest.raises(ValueError, match="Invalid cache item status"):
        CacheItem(status=Base.TranslationStatus.TRANSLATING)


def test_quality_result_round_trips_through_cache_serialization() -> None:
    item = CacheItem(
        src="source",
        dst="translation",
        status=Base.TranslationStatus.TRANSLATED,
        metadata={"trace_id": "kept"},
    )

    item.set_quality_result("polished", CacheItem.QualityOrigin.POLISHER)
    payload = json.loads(json.dumps(item.asdict(), ensure_ascii=False))
    restored = CacheItem.from_dict(payload)

    assert restored.get_dst() == "polished"
    assert restored.get_status() == Base.TranslationStatus.POLISHED
    assert restored.get_quality_origin() == CacheItem.QualityOrigin.POLISHER
    assert restored.get_metadata()["trace_id"] == "kept"


def test_reset_translation_clears_quality_metadata_only() -> None:
    item = CacheItem(
        dst="polished",
        status=Base.TranslationStatus.POLISHED,
        retry_count=2,
        metadata={
            "quality_origin": CacheItem.QualityOrigin.PROOFREADER.value,
            "translation_retry": {"schema_version": 1, "attempt": 2},
            "trace_id": "kept",
        },
    )

    item.reset_translation()

    assert item.get_dst() == ""
    assert item.get_status() == Base.TranslationStatus.UNTRANSLATED
    assert item.get_retry_count() == 0
    assert item.get_quality_origin() is None
    assert item.get_metadata() == {"trace_id": "kept"}



def test_translation_copy_commits_only_when_original_state_is_unchanged() -> None:
    item = CacheItem(dst="old", status=Base.TranslationStatus.POLISHED)
    item.set_quality_origin(CacheItem.QualityOrigin.POLISHER)
    expected = item.get_translation_state()
    working = CacheItem.from_dict(item.asdict())
    working.reset_translation(clear_dst=False)
    working.set_dst("new")
    working.set_status(Base.TranslationStatus.TRANSLATED)

    assert item.commit_translation_from(working, expected)
    assert item.get_dst() == "new"
    assert item.get_status() == Base.TranslationStatus.TRANSLATED
    assert item.get_quality_origin() is None

    stale_expected = item.get_translation_state()
    stale_working = CacheItem.from_dict(item.asdict())
    stale_working.set_dst("model result")
    item.set_dst("user edit")

    assert not item.commit_translation_from(stale_working, stale_expected)
    assert item.get_dst() == "user edit"


def test_legacy_non_renpy_file_and_text_types_deserialize_safely() -> None:
    legacy_kv = CacheItem.from_dict({
        "src": "Hello [player]",
        "dst": "你好 [player]",
        "file_type": "KVJSON",
        "text_type": "NONE",
    })
    assert legacy_kv.get_file_type() == CacheItem.FileType.RENPYTRANSLATIONSJSON
    assert legacy_kv.get_text_type() == CacheItem.TextType.RENPY

    legacy_other = CacheItem.from_dict({
        "src": "plain text",
        "dst": "纯文本",
        "file_type": "EPUB",
        "text_type": "RPGMAKER",
    })
    assert legacy_other.get_file_type() == CacheItem.FileType.NONE
    assert legacy_other.get_text_type() == CacheItem.TextType.NONE
