# -*- coding: utf-8 -*-
"""流式退化检测：不带原文时行为不变，带原文时按重复长度放宽阈值。"""

from module.Engine.DegradationDetector import DegradationDetector
from module.Engine.TaskRequester import TaskRequester


def test_default_detector_keeps_legacy_threshold():
    assert DegradationDetector().feed("A" * 23) is False
    assert DegradationDetector().feed("A" * 24) is True
    assert DegradationDetector().feed("AB" * 24) is True
    assert DegradationDetector().feed("ABC" * 24) is True
    # 空白不计入连续重复
    assert DegradationDetector().feed("A " * 24) is True
    assert DegradationDetector().check_window("A" * 30) is True


def test_source_repeat_raises_threshold():
    # 原文 HA×30 是周期 2，译文 哈×30 是周期 1；共用阈值后不应误判。
    assert DegradationDetector(source_text = "HA" * 30).feed("哈" * 30) is False

    # 阈值 = 11×2+16 = 38；两次判定必须用独立实例，避免第二次 feed 接在 37 个 Z 后面。
    assert DegradationDetector(source_text = "Z" * 11).feed("Z" * 37) is False
    assert DegradationDetector(source_text = "Z" * 11).feed("Z" * 39) is True


def test_degraded_state_sticks():
    detector = DegradationDetector()
    assert detector.feed("A" * 24) is True
    assert detector.feed("b") is True
    assert detector.is_degraded is True


def test_measure_runs_reports_longest_period_counts():
    period_1, period_2, period_3 = DegradationDetector.measure_runs("A" * 5)
    assert period_1 == 5

    period_1, period_2, period_3 = DegradationDetector.measure_runs("AB" * 5)
    assert period_2 == 8

    for value in DegradationDetector.measure_runs("abc"):
        assert value <= 1


def test_source_text_from_messages_uses_only_user_content():
    messages = [
        {"role": "system", "content": "-----"},
        {"role": "user", "content": "HAHAHA"},
        {"role": "assistant", "content": "ignored"},
        {"role": "user", "content": "ZZZZ"},
    ]
    assert TaskRequester._source_text_from_messages(messages) == "HAHAHA\nZZZZ"
    assert TaskRequester._source_text_from_messages([
        {"role": "system", "content": "-----"},
    ]) == ""
    assert TaskRequester._source_text_from_messages("not-a-list") == ""
    assert TaskRequester._source_text_from_messages(None) == ""
