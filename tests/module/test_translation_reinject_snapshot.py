"""手动重新注入写盘前打 tl 快照，失败则中止写入。"""
from __future__ import annotations

import types

import pytest

from base.Base import Base
import module.Engine.Translator.Translator as translator_module
import module.File.FileManager as file_manager_module
from module.Engine.Engine import Engine
from module.Engine.Translator.Translator import Translator


def _make_reinject_translator(monkeypatch, *, snapshot_error: Exception | None = None):
    toasts: list[dict] = []
    calls: list[str] = []

    class FakeFileManager:
        def __init__(self, _config):
            pass

        def write_to_path(self, _items):
            calls.append("write")

    monkeypatch.setattr(file_manager_module, "FileManager", FakeFileManager)
    monkeypatch.setattr(
        translator_module.Config,
        "load",
        lambda self, path=None: types.SimpleNamespace(output_folder="fictional_output"),
    )

    class FakeCacheManager:
        def __init__(self, *_args, **_kwargs):
            pass

        def load_items_from_file(self, *_args, **_kwargs):
            return None

        def get_items(self):
            return [object()]

    monkeypatch.setattr(translator_module, "CacheManager", FakeCacheManager)
    monkeypatch.setattr(
        translator_module,
        "restore_resumable_translation_paths",
        lambda config, _output: config,
    )

    def fake_snapshot(self, output_folder):
        calls.append(f"snapshot:{output_folder}")
        if snapshot_error is not None:
            raise snapshot_error

    monkeypatch.setattr(Translator, "_snapshot_tl_before_reinject", fake_snapshot)

    class RecordingThread:
        def __init__(self, target=None, args=(), **kwargs):
            self._target = target
            self._args = args

        def start(self):
            self._target(*self._args)

    monkeypatch.setattr(translator_module.threading, "Thread", RecordingThread)

    engine = Engine()
    monkeypatch.setattr(Engine, "get", classmethod(lambda cls: engine))

    translator = Translator.__new__(Translator)
    translator.config = types.SimpleNamespace(
        output_folder="fictional_output",
        output_folder_open_on_finish=False,
    )
    translator.info = lambda *_args, **_kwargs: None
    translator.warning = lambda *_args, **_kwargs: None
    translator.error = lambda *_args, **_kwargs: None
    translator.emit = lambda _event, data: toasts.append(data)
    return translator, calls, toasts, engine


def test_reinject_snapshots_before_write(monkeypatch):
    translator, calls, toasts, engine = _make_reinject_translator(monkeypatch)
    translator.translation_cache_reinject("event", {"output_folder": "fictional_output"})
    assert calls == ["snapshot:fictional_output", "write"]
    assert [toast["type"] for toast in toasts] == [Base.ToastType.SUCCESS]
    assert engine.get_status() == Engine.Status.IDLE


def test_reinject_snapshot_failure_aborts_write(monkeypatch):
    translator, calls, toasts, engine = _make_reinject_translator(
        monkeypatch,
        snapshot_error=RuntimeError("翻译目录快照失败，已中止写入：disk full"),
    )
    translator.translation_cache_reinject("event", {"output_folder": "fictional_output"})
    assert calls == ["snapshot:fictional_output"]
    assert "write" not in calls
    assert [toast["type"] for toast in toasts] == [Base.ToastType.ERROR]
    assert "快照失败" in toasts[0]["message"]
    assert engine.get_status() == Engine.Status.IDLE


def test_reinject_honors_route_reservation_and_releases(monkeypatch):
    translator, calls, toasts, engine = _make_reinject_translator(monkeypatch)
    assert engine.try_set_status(Engine.Status.IDLE, Engine.Status.TESTING)
    translator.translation_cache_reinject(
        "event",
        {"output_folder": "fictional_output", "engine_reserved": True},
    )
    assert calls == ["snapshot:fictional_output", "write"]
    assert [toast["type"] for toast in toasts] == [Base.ToastType.SUCCESS]
    assert engine.get_status() == Engine.Status.IDLE


def test_reinject_busy_without_reservation_does_not_write(monkeypatch):
    translator, calls, toasts, engine = _make_reinject_translator(monkeypatch)
    assert engine.try_set_status(Engine.Status.IDLE, Engine.Status.TESTING)
    translator.translation_cache_reinject("event", {"output_folder": "fictional_output"})
    assert calls == []
    assert [toast["type"] for toast in toasts] == [Base.ToastType.WARNING]
    assert engine.get_status() == Engine.Status.TESTING
    engine.release_status(Engine.Status.TESTING)


def test_reinject_releases_reservation_when_thread_start_fails(monkeypatch):
    translator, calls, _toasts, engine = _make_reinject_translator(monkeypatch)
    assert engine.try_set_status(Engine.Status.IDLE, Engine.Status.TESTING)

    class BoomThread:
        def __init__(self, target=None, args=(), **kwargs):
            pass

        def start(self):
            raise RuntimeError("thread start failed")

    monkeypatch.setattr(translator_module.threading, "Thread", BoomThread)
    with pytest.raises(RuntimeError, match="thread start failed"):
        translator.translation_cache_reinject(
            "event",
            {"output_folder": "fictional_output", "engine_reserved": True},
        )
    assert calls == []
    assert engine.get_status() == Engine.Status.IDLE
