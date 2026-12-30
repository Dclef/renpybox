"""/api/sdk 路由单元测试：状态、探测、脚手架、Lint 与试玩启动。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes.sdk import router as sdk_router
from module.Config import Config
from module.Renpy.SdkService import RenpySdkService, SdkCommandResult


def _make_sdk(root: Path) -> Path:
    sdk = root / "renpy-8.3.4-sdk"
    (sdk / "lib" / "py3-windows-x86_64").mkdir(parents=True)
    (sdk / "renpy").mkdir(parents=True)
    (sdk / "renpy.exe").write_bytes(b"MZ")
    (sdk / "renpy.py").write_text("# stub\n", encoding="utf-8")
    (sdk / "lib" / "py3-windows-x86_64" / "python.exe").write_bytes(b"MZ")
    (sdk / "renpy" / "vc_version.py").write_text("version_tuple = (8, 3, 4, 0)\n", encoding="utf-8")
    return sdk


@pytest.fixture
def sdk_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    config = Config()
    config.renpy_sdk_path = ""
    monkeypatch.setattr(Config, "save", lambda self, *a, **k: self)
    app = FastAPI()
    app.state.config = config
    app.include_router(sdk_router)
    with TestClient(app) as client:
        yield client, config, tmp_path


def test_sdk_detect_and_status_persist_path(sdk_client) -> None:
    client, config, tmp_path = sdk_client
    sdk = _make_sdk(tmp_path)

    res = client.post("/api/sdk/detect", json={"sdk_path": str(sdk), "save_to_config": True})
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["sdk"]["version"] == "8.3.4"
    assert config.renpy_sdk_path == str(sdk.resolve())

    status = client.get("/api/sdk/status").json()
    assert status["ok"] is True
    assert status["sdk"]["valid"] is True
    assert status["sdk_path"] == str(sdk.resolve())


def test_sdk_scaffold_lint_and_launch_endpoints(sdk_client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, config, tmp_path = sdk_client
    sdk = _make_sdk(tmp_path)
    config.renpy_sdk_path = str(sdk)
    target = tmp_path / "GameScaffold"

    created = client.post(
        "/api/sdk/scaffold",
        json={"target_dir": str(target), "title": "测试视觉小说", "language": "chinese"},
    )
    assert created.status_code == 200
    assert created.json()["ok"] is True
    assert (target / "game" / "script.rpy").is_file()

    # 重复创建不带 overwrite 返回 409
    dup = client.post(
        "/api/sdk/scaffold",
        json={"target_dir": str(target), "title": "测试视觉小说"},
    )
    assert dup.status_code == 409

    monkeypatch.setattr(
        RenpySdkService,
        "run_lint",
        classmethod(
            lambda cls, *_a, **_k: SdkCommandResult(
                ok=True,
                returncode=0,
                stdout="",
                stderr="",
                output="game/script.rpy:5 Example warning\n",
                runtime_source="sdk",
            )
        ),
    )
    lint_res = client.post("/api/sdk/lint", json={"project_path": str(target)})
    assert lint_res.status_code == 200
    lint_data = lint_res.json()
    assert lint_data["ok"] is True
    assert lint_data["runtime_source"] == "sdk"
    assert lint_data["issue_count"] >= 1

    monkeypatch.setattr(
        RenpySdkService,
        "launch_project",
        classmethod(
            lambda cls, project, **kwargs: {
                "ok": True,
                "pid": 9999,
                "command": ["renpy.exe", str(project)],
                "runtime_source": "sdk",
                "project_root": str(project),
            }
        ),
    )
    launch_res = client.post(
        "/api/sdk/launch",
        json={"project_path": str(target), "warp": "game/script.rpy:1"},
    )
    assert launch_res.status_code == 200
    assert launch_res.json()["pid"] == 9999
