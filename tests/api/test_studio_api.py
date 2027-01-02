"""/api/studio 创作工作台 API 集成测试。"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.jobs import JobManager
from api.routes import story_blueprint
from api.routes.studio import router as studio_router
from base.Base import Base
from module.Config import Config
from module.Renpy.SdkService import RenpySdkService, SdkCommandResult
from module.Renpy.StudioAiService import StudioAiService


@pytest.fixture
def studio_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    tl_proj = tmp_path / "ExistingTranslationGame"
    (tl_proj / "game").mkdir(parents=True)
    config = Config()
    config.renpy_project_path = str(tl_proj)
    config.renpy_game_folder = str(tl_proj / "game")
    config.renpy_tl_folder = str(tl_proj / "game" / "tl" / "chinese")
    config.studio_project_path = ""
    config.studio_recent_projects = []
    config.renpy_sdk_path = ""
    config.platforms = [
        {"id": 1, "name": "Bing", "api_format": str(Base.APIFormat.BING), "model": ""},
        {"id": 2, "name": "OpenAI", "api_format": str(Base.APIFormat.OPENAI), "model": "gpt-4o-mini"},
    ]
    config.activate_platform = 2
    config.agent_platform = 2
    monkeypatch.setattr(Config, "save", lambda self, *a, **k: self)

    app = FastAPI()
    app.state.config = config
    app.state.jobs = JobManager()
    app.include_router(studio_router)
    with TestClient(app) as client:
        yield client, config, tmp_path, app


def test_studio_isolated_project_lifecycle_blueprint_asset_play_and_lint(
    studio_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, config, tmp_path, _app = studio_client
    orig_tl_project = config.renpy_project_path

    # 即使汉化模式已绑定项目，创作工作台仍独立未绑定
    unbound = client.get("/api/studio/overview")
    assert unbound.status_code == 200
    assert unbound.json()["bound"] is False
    assert unbound.json()["scripts"] == []

    # 未绑定工程时读取脚本返回 409
    assert client.get("/api/studio/script", params={"path": "script.rpy"}).status_code == 409

    # 创建脚手架只绑定 studio_project_path，绝不覆盖 renpy_project_path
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
    assert config.studio_project_path == str(proj_dir.resolve())
    assert config.renpy_project_path == orig_tl_project
    assert str(proj_dir.resolve()) in config.studio_recent_projects

    overview = client.get("/api/studio/overview").json()
    assert overview["bound"] is True
    assert overview["project"]["name"] == "MyVN"
    assert any(s["path"] == "script.rpy" for s in overview["scripts"])
    assert any(c["var"] == "guide" for c in overview["characters"])
    assert len(overview["recent_projects"]) == 1

    # 独立蓝图端点
    bp = client.get("/api/studio/blueprint")
    assert bp.status_code == 200
    bp_body = bp.json()
    assert bp_body["ok"] is True
    assert any(n["id"] == "start" for n in bp_body["nodes"])
    assert any(n["id"] == "chapter_1" for n in bp_body["nodes"])

    # 独立素材回源 + 越界与非素材拦截
    bg = proj_dir / "game" / "images" / "bg_test.png"
    bg.write_bytes(b"\x89PNG\r\n\x1a\n123")
    asset_ok = client.get("/api/studio/asset", params={"path": "images/bg_test.png"})
    assert asset_ok.status_code == 200
    assert asset_ok.content.startswith(b"\x89PNG")
    assert client.get("/api/studio/asset", params={"path": "../options.rpy"}).status_code == 400
    assert client.get("/api/studio/asset", params={"path": "script.rpy"}).status_code == 403

    # 蓝图支持显式 image 声明与子目录背景图匹配
    sub_bg = proj_dir / "game" / "images" / "bg" / "study.png"
    sub_bg.parent.mkdir(parents=True, exist_ok=True)
    sub_bg.write_bytes(b"\x89PNG\r\n\x1a\n456")
    (proj_dir / "game" / "images_def.rpy").write_text(
        'image bg study_room = "images/bg/study.png"\n'
        'label study_scene:\n'
        '    scene bg study_room\n'
        '    "在书房里。"\n'
        '    return\n',
        encoding="utf-8",
    )
    bp_sub = client.get("/api/studio/blueprint").json()
    study_node = next(n for n in bp_sub["nodes"] if n["id"] == "study_scene")
    assert study_node["background_image"] == "images/bg/study.png"

    # 独立试玩与 Lint 路由只针对 studio_project_path
    seen_targets = []
    monkeypatch.setattr(
        RenpySdkService,
        "launch_project",
        classmethod(lambda cls, project, **kw: (seen_targets.append(Path(project)), {"ok": True, "pid": 4321, "runtime_source": "sdk", "command": [], "project_root": str(project)})[1]),
    )
    play_res = client.post("/api/studio/play", json={"warp": "script.rpy:4"})
    assert play_res.status_code == 200
    assert seen_targets[-1] == proj_dir.resolve()

    monkeypatch.setattr(
        RenpySdkService,
        "run_lint",
        classmethod(lambda cls, project, **kw: (seen_targets.append(Path(project)), SdkCommandResult(ok=True, returncode=0, stdout="", stderr="", output="", runtime_source="sdk"))[1]),
    )
    lint_res = client.post("/api/studio/lint", json={"prefer_sdk": True})
    assert lint_res.status_code == 200
    assert lint_res.json()["ok"] is True
    assert seen_targets[-1] == proj_dir.resolve()

    # 关闭 & 重新打开均不影响汉化工程
    closed = client.post("/api/studio/project/close").json()
    assert closed["bound"] is False
    assert config.studio_project_path == ""
    assert config.renpy_project_path == orig_tl_project
    assert len(closed["recent_projects"]) == 1

    reopened = client.post("/api/studio/project/open", json={"project_path": str(proj_dir)}).json()
    assert reopened["bound"] is True
    assert config.studio_project_path == str(proj_dir.resolve())
    assert config.renpy_project_path == orig_tl_project

    assert client.post("/api/studio/project/open", json={"project_path": str(tmp_path / "missing")}).status_code == 400


def test_studio_script_character_asset_crud_and_cache_invalidation(
    studio_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _config, tmp_path, _app = studio_client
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


def _make_fake_sdk(root: Path) -> Path:
    sdk = root / "renpy-8.3.4-sdk"
    (sdk / "lib" / "py3-windows-x86_64").mkdir(parents=True)
    (sdk / "renpy").mkdir(parents=True)
    (sdk / "launcher").mkdir(parents=True)
    (sdk / "renpy.exe").write_bytes(b"MZ")
    (sdk / "renpy.py").write_text("# stub\n", encoding="utf-8")
    (sdk / "lib" / "py3-windows-x86_64" / "python.exe").write_bytes(b"MZ")
    (sdk / "renpy" / "vc_version.py").write_text("version_tuple = (8, 3, 4, 0)\n", encoding="utf-8")
    return sdk


def test_studio_phase2_ai_prepare_tl_and_distribute_endpoints(
    studio_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, config, tmp_path, app = studio_client
    proj_dir = tmp_path / "Phase2VN"
    assert client.post(
        "/api/studio/scaffold",
        json={"target_dir": str(proj_dir), "title": "Phase 2 作品"},
    ).status_code == 200

    # 1. AI 可用接口列表（已剔除机翻 Bing）
    plat_res = client.get("/api/studio/ai/platforms")
    assert plat_res.status_code == 200
    platforms = plat_res.json()["platforms"]
    assert [p["id"] for p in platforms] == [2]

    # 2. AI 剧本助手路由
    monkeypatch.setattr(
        StudioAiService,
        "run_assist",
        classmethod(
            lambda cls, cfg, **kwargs: {
                "ok": True,
                "mode": kwargs["mode"],
                "code": '    guide "AI 续写的台词。"',
                "raw": '    guide "AI 续写的台词。"',
                "thinking": "",
                "model": "gpt-4o-mini",
                "platform_id": 2,
                "platform_name": "OpenAI",
                "elapsed_s": 0.25,
                "input_tokens": 50,
                "output_tokens": 18,
            }
        ),
    )
    ai_res = client.post(
        "/api/studio/ai/assist",
        json={
            "mode": "continue",
            "script_path": "script.rpy",
            "script_content": 'label start:\n    guide "开场"\n',
            "cursor_line": 2,
            "instruction": "保持悬疑氛围",
        },
    )
    assert ai_res.status_code == 200
    assert ai_res.json()["code"] == '    guide "AI 续写的台词。"'

    # 3. 多语言 tl/ 抽取与路径绑定（无 SDK 时自动回退内置 UnifiedExtractor）
    bad_lang = client.post("/api/studio/pipeline/prepare-tl", json={"language": "../evil"})
    assert bad_lang.status_code == 400

    tl_res = client.post(
        "/api/studio/pipeline/prepare-tl",
        json={"language": "english", "use_official": False, "bind_for_translation": True},
    )
    assert tl_res.status_code == 200
    tl_body = tl_res.json()
    assert tl_body["ok"] is True
    assert tl_body["language"] == "english"
    assert Path(tl_body["tl_dir"]).is_dir()
    assert tl_body["file_count"] >= 1
    assert Path(config.renpy_tl_folder).name == "english"

    # 4. SDK 分发打包（无 SDK 时返回 400；配置有效 SDK 后启动后台 Job 并产出结果）
    no_sdk = client.post("/api/studio/distribute", json={"packages": ["pc"]})
    assert no_sdk.status_code == 400

    sdk = _make_fake_sdk(tmp_path)
    config.renpy_sdk_path = str(sdk)
    dist_dest = tmp_path / "out-dists"

    def _fake_distribute(cls, project_root, *, sdk_root, packages=("pc",), destination=None, checkpoint=None, on_line=None, **kwargs):
        dest = Path(destination)
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "Phase2VN-0.1.0-pc.zip").write_bytes(b"PK\x03\x04demo")
        if on_line:
            on_line("Building pc package...")
        return SdkCommandResult(
            ok=True,
            returncode=0,
            stdout="Building pc package...",
            stderr="",
            output="Building pc package...",
            runtime_source="sdk",
        )

    monkeypatch.setattr(RenpySdkService, "run_distribute", classmethod(_fake_distribute))
    dist_res = client.post(
        "/api/studio/distribute",
        json={"packages": ["pc"], "destination": str(dist_dest)},
    )
    assert dist_res.status_code == 200
    job_id = dist_res.json()["job"]["id"]

    # 等待后台任务完成
    deadline = time.monotonic() + 3.0
    snap = None
    while time.monotonic() < deadline:
        snap = app.state.jobs.snapshot(job_id)
        if snap and snap["status"] in {"done", "failed", "cancelled"}:
            break
        time.sleep(0.05)
    assert snap is not None
    assert snap["status"] == "done"
    assert "Phase2VN-0.1.0-pc.zip" in snap["result"]["artifacts"]

