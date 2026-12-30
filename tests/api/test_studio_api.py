"""/api/studio 创作工作台 API 集成测试。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes import story_blueprint
from api.routes.studio import router as studio_router
from module.Config import Config


@pytest.fixture
def studio_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    config = Config()
    config.renpy_project_path = ""
    config.renpy_game_folder = ""
    config.renpy_tl_folder = ""
    config.renpy_sdk_path = ""
    monkeypatch.setattr(Config, "save", lambda self, *a, **k: self)

    app = FastAPI()
    app.state.config = config
    app.include_router(studio_router)
    with TestClient(app) as client:
        yield client, config, tmp_path


def test_studio_unbound_overview_and_scaffold_binds_project(studio_client) -> None:
    client, config, tmp_path = studio_client

    unbound = client.get("/api/studio/overview")
    assert unbound.status_code == 200
    assert unbound.json()["bound"] is False
    assert unbound.json()["scripts"] == []

    # 未绑定工程时读取脚本返回 409
    assert client.get("/api/studio/script", params={"path": "script.rpy"}).status_code == 409

    # 创建脚手架并自动绑定
    proj_dir = tmp_path / "MyVN"
    res = client.post(
        "/api/studio/scaffold",
        json={
            "target_dir": str(proj_dir),
            "title": "星光物语",
            "language": "chinese",
            "width": 1920,
            "height": 1080,
            "accent_color": "#6ea8fe",
            "bind_project": True,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["bound"] is True
    assert (proj_dir / "game" / "script.rpy").is_file()
    assert (proj_dir / "game" / "characters.rpy").is_file()
    assert config.renpy_project_path == str(proj_dir.resolve())

    overview = client.get("/api/studio/overview").json()
    assert overview["bound"] is True
    assert overview["project"]["name"] == "MyVN"
    assert any(s["path"] == "script.rpy" for s in overview["scripts"])
    assert any(c["var"] == "guide" for c in overview["characters"])


def test_studio_script_character_asset_crud_and_cache_invalidation(
    studio_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _config, tmp_path = studio_client
    proj_dir = tmp_path / "CrudVN"
    assert client.post(
        "/api/studio/scaffold",
        json={"target_dir": str(proj_dir), "title": "CRUD 测试"},
    ).status_code == 200

    # 跟踪剧情蓝图扫描缓存失效
    invalidations = []
    orig_invalidate = story_blueprint.invalidate_scan_cache

    def _spy_invalidate() -> None:
        invalidations.append(True)
        orig_invalidate()

    monkeypatch.setattr("api.routes.studio.invalidate_scan_cache", _spy_invalidate)

    # 创建章节脚本
    created = client.post(
        "/api/studio/script",
        json={"path": "chapter1.rpy", "template": "chapter", "label_name": "chap_one"},
    )
    assert created.status_code == 200
    assert created.json()["path"] == "chapter1.rpy"
    assert len(invalidations) == 1

    # 读取并保存脚本
    read_res = client.get("/api/studio/script", params={"path": "chapter1.rpy"})
    assert read_res.status_code == 200
    mtime = read_res.json()["mtime"]

    save_res = client.put(
        "/api/studio/script",
        json={
            "path": "chapter1.rpy",
            "content": 'label chap_one:\n    guide "欢迎来到第一章！"\n    return\n',
            "expected_mtime": mtime,
        },
    )
    assert save_res.status_code == 200
    assert len(invalidations) == 2

    # 过期 mtime 返回 409
    conflict = client.put(
        "/api/studio/script",
        json={"path": "chapter1.rpy", "content": "# stale\n", "expected_mtime": mtime - 5.0},
    )
    assert conflict.status_code == 409

    # 路径越界返回 400
    assert client.get("/api/studio/script", params={"path": "../secret.rpy"}).status_code == 400
    assert client.post("/api/studio/script/delete", json={"path": "script.rpy"}).status_code == 400

    # 新增角色
    char_res = client.post(
        "/api/studio/characters",
        json={"var_name": "sora", "display_name": "空", "color": "#44cc88", "image_tag": "sora"},
    )
    assert char_res.status_code == 200
    assert char_res.json()["character"]["var"] == "sora"

    # 非法角色变量名返回 400
    assert client.post(
        "/api/studio/characters",
        json={"var_name": "label", "display_name": "Bad"},
    ).status_code == 400

    # 导入图片素材
    src_img = tmp_path / "bg_school.png"
    src_img.write_bytes(b"\x89PNG\r\n\x1a\n1234")
    asset_res = client.post(
        "/api/studio/assets/import",
        json={"source_path": str(src_img), "category": "images"},
    )
    assert asset_res.status_code == 200
    assert asset_res.json()["path"] == "images/bg_school.png"
    assert asset_res.json()["snippet"] == "scene bg_school with fade"

    # 重复导入不覆盖返回 409
    assert client.post(
        "/api/studio/assets/import",
        json={"source_path": str(src_img), "category": "images", "overwrite": False},
    ).status_code == 409

    # 删除新建脚本
    del_res = client.post("/api/studio/script/delete", json={"path": "chapter1.rpy"})
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] == "chapter1.rpy"
