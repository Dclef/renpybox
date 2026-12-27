# -*- coding: utf-8 -*-
"""ResponseChecker：原文自带重复/拟声时，不再误判退化和相似度。"""

from base.Base import Base
from module.Cache.CacheItem import CacheItem
from module.Config import Config
from module.Response.ResponseChecker import ResponseChecker


def _item(src: str) -> CacheItem:
    return CacheItem(
        file_path="scene.rpy",
        row=1,
        src=src,
        dst=src,
        tag="string",
        status=Base.TranslationStatus.UNTRANSLATED,
        file_type=CacheItem.FileType.RENPY,
        text_type=CacheItem.TextType.RENPY,
    )


def _check(src: str, dst: str) -> list:
    item = _item(src)
    checker = ResponseChecker(Config(), [item])
    return checker.check([src], [dst], CacheItem.TextType.RENPY, [item])


ONOMATOPOEIA_TRUE = (
    "ZZZZZZZZZZZ!",
    "HAHAHAHA...!",
    "AAAA",
    "hahaha",
    "Shhh",
    "Grrr!",
    "Hmmm...",
    "Mmm",
    "Zzz",
    "Aaaah",
    "哈哈哈",
    "ふふふ",
)

ONOMATOPOEIA_FALSE = (
    "See",
    "Too",
    "Off",
    "All",
    "Ill",
    "Add",
    "Odd",
    "Hmm",
    "Ahh",
    "Shh",
    "Kyaaa",
    "go go go",
    "Ha ha ha",
    "Dance.",
    "not ugly",
    "Hello",
    "Stop!",
)


def test_onomatopoeia_src_equal_dst_is_accepted():
    for text in ("ZZZZZZZZZZZ!", "HA" * 30 + "...!", "Shhh!", "Grrr!", "Hmmm..."):
        assert _check(text, text) == [ResponseChecker.Error.NONE], text


def test_onomatopoeia_translated_differently_is_accepted():
    src = "ZZZZZZZZZZZ!"
    dst = "呼噜噜噜噜噜噜噜噜噜噜！"
    assert _check(src, dst) == [ResponseChecker.Error.NONE]


def test_real_text_src_equal_dst_still_similarity_error():
    for text in ("Dance.", "not ugly", "Hello", "Stop!", "go go go", "See", "Too", "Hmm"):
        assert _check(text, text) == [ResponseChecker.Error.LINE_ERROR_SIMILARITY], text


def test_is_onomatopoeia_text_matches_expected_table():
    for text in ONOMATOPOEIA_TRUE:
        assert ResponseChecker.is_onomatopoeia_text(text) is True, text
    for text in ONOMATOPOEIA_FALSE:
        assert ResponseChecker.is_onomatopoeia_text(text) is False, text


def test_onomatopoeia_is_not_structural_so_extraction_keeps_it():
    for text in ("ZZZZZZZZZZZ!", "HAHAHAHA...!", "Shhh!", "Grrr!", "Hmmm...", "哈哈哈"):
        assert ResponseChecker.is_structural_text(text) is False, text


def test_degradation_is_relative_to_source_repeat():
    # 行级阈值保持 2×run+4：HA×12 最长重复 24 字符，哈×24 仍可被原文解释。
    assert _check("HA" * 12, "哈" * 24) == [ResponseChecker.Error.NONE]
    assert _check("HA" * 16, "哈" * 20) == [ResponseChecker.Error.NONE]
    assert _check("Hello world.", "哈" * 40) == [ResponseChecker.Error.LINE_ERROR_DEGRADATION]
    assert _check("A" * 20, "A" * 200) == [ResponseChecker.Error.LINE_ERROR_DEGRADATION]
