"""统一 RenpySdkService 单元测试：SDK 识别、运行时解析、Lint、试玩启动与脚手架。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from module.Renpy.SdkService import RenpySdkService
from module.Story.BlueprintScanner import scan as scan_blueprint
from module.Tool.ErrorRepairer import ErrorRepairer


def _make_fake_sdk(root: Path, *, version: str = "8.3.4", with_rapt: bool = True) -> Path:
    sdk = root / f"renpy-{version}-sdk"
    (sdk / "lib" / "py3-windows-x86_64").mkdir(parents=True)
    (sdk / "lib" / "py3-linux-x86_64").mkdir(parents=True)
    (sdk / "renpy").mkdir(parents=True)
    (sdk / "renpy.exe").write_bytes(b"MZ")
    (sdk / "renpy.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    (sdk / "renpy.py").write_text("# stub\n", encoding="utf-8")
    (sdk / "lib" / "py3-windows-x86_64" / "python.exe").write_bytes(b"MZ")
    (sdk / "lib" / "py3-linux-x86_64" / "python").write_text("#!/bin/sh\n", encoding="utf-8")
    parts = ", ".join(version.split("."))
    (sdk / "renpy" / "vc_version.py").write_text(
        f"version_tuple = ({parts}, 1234)\n",
        encoding="utf-8",
    )
    if with_rapt:
        (sdk / "rapt" / "bin").mkdir(parents=True)
    return sdk


def test_inspect_sdk_detects_version_and_binaries(tmp_path: Path) -> None:
    sdk = _make_fake_sdk(tmp_path, version="8.3.7")
    info = RenpySdkService.inspect_sdk(sdk)

    assert info.valid is True
    assert info.version == "8.3.7"
    assert info.launcher_exe is not None
    assert info.python_exe is not None
    assert info.renpy_py == sdk / "renpy.py"
    assert info.rapt_root == sdk / "rapt"
    assert info.errors == ()


def test_inspect_sdk_reports_missing_paths(tmp_path: Path) -> None:
    empty = tmp_path / "empty-sdk"
    empty.mkdir()
    info = RenpySdkService.inspect_sdk(empty)

    assert info.valid is False
    assert len(info.errors) == 2

    missing = RenpySdkService.inspect_sdk(tmp_path / "does-not-exist")
    assert missing.valid is False
    assert "不存在" in missing.errors[0]


def test_auto_detect_sdk_reads_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sdk = _make_fake_sdk(tmp_path, version="8.2.1")
    monkeypatch.setenv("RENPYBOX_SDK_PATH", str(sdk))

    detected = RenpySdkService.auto_detect_sdk()
    assert detected is not None
    assert detected.valid is True
    assert detected.sdk_root == sdk.resolve()
    assert detected.version == "8.2.1"


def test_resolve_runtime_falls_back_to_sdk_for_source_project(tmp_path: Path) -> None:
    sdk = _make_fake_sdk(tmp_path)
    project = tmp_path / "MyNovel"
    (project / "game").mkdir(parents=True)
    (project / "game" / "script.rpy").write_text("label start:\n    return\n", encoding="utf-8")

    no_sdk = RenpySdkService.resolve_runtime(project)
    assert no_sdk.runnable is False
    assert no_sdk.source == "none"

    with_sdk = RenpySdkService.resolve_runtime(project, sdk_root=sdk)
    assert with_sdk.runnable is True
    assert with_sdk.source == "sdk"
    assert with_sdk.project_root == project.resolve()


def test_run_lint_and_error_repairer_sdk_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sdk = _make_fake_sdk(tmp_path)
    # 写入真实可执行的 Python stub，模拟 Ren'Py lint 把报告写入 report_path
    runner = sdk / "renpy.py"
    runner.write_text(
        "import sys, pathlib\n"
        "if len(sys.argv) >= 4 and sys.argv[2] == 'lint':\n"
        "    pathlib.Path(sys.argv[3]).write_text('game/script.rpy:2 Sample lint warning\\n', encoding='utf-8')\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    project = tmp_path / "AuthoredGame"
    (project / "game").mkdir(parents=True)
    (project / "game" / "script.rpy").write_text('label start:\n    "Hi"\n', encoding="utf-8")

    real_info = RenpySdkService.inspect_sdk(sdk)
    patched_info = type(real_info)(
        sdk_root=real_info.sdk_root,
        launcher_exe=real_info.launcher_exe,
        python_exe=Path(sys.executable),
        renpy_py=runner,
        rapt_root=real_info.rapt_root,
        version=real_info.version,
        valid=True,
        errors=(),
    )
    monkeypatch.setattr(RenpySdkService, "inspect_sdk", classmethod(lambda cls, _p: patched_info))

    result = RenpySdkService.run_lint(project, sdk_root=sdk)
    assert result.ok is True
    assert result.runtime_source == "sdk"
    assert "game/script.rpy:2 Sample lint warning" in result.output

    # ErrorRepairer 在无 .exe 时携带 sdk_root 自动回退到 SDK 运行 lint
    repairer = ErrorRepairer()
    lint_text = repairer.exec_renpy_lint(str(project), sdk_root=str(sdk))
    assert lint_text is not None
    assert "game/script.rpy:2" in lint_text
    assert (project / "lint_errors.txt").is_file()


def test_launch_project_validates_warp_and_language(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sdk = _make_fake_sdk(tmp_path)
    project = tmp_path / "PlayDemo"
    (project / "game").mkdir(parents=True)

    captured: list[tuple[list[str], dict[str, str]]] = []

    class _FakeProc:
        pid = 43210

    def fake_popen(cmd, **kwargs):
        captured.append((list(cmd), dict(kwargs.get("env") or {})))
        return _FakeProc()

    monkeypatch.setattr("module.Renpy.SdkService.subprocess.Popen", fake_popen)

    launched = RenpySdkService.launch_project(
        project,
        sdk_root=sdk,
        warp="game/script.rpy:12",
        language="chinese",
    )
    assert launched["ok"] is True
    assert launched["pid"] == 43210
    assert launched["runtime_source"] == "sdk"
    assert captured[0][0][-2:] == ["--warp", "game/script.rpy:12"]
    assert captured[0][1]["RENPY_LANGUAGE"] == "chinese"

    with pytest.raises(ValueError, match="warp"):
        RenpySdkService.launch_project(project, sdk_root=sdk, warp="bad;rm -rf /")

    with pytest.raises(ValueError, match="语言"):
        RenpySdkService.launch_project(project, sdk_root=sdk, language="chinese;whoami")


def test_create_project_scaffold_is_valid_renpy_and_blueprint_scannable(tmp_path: Path) -> None:
    target = tmp_path / "NewGame"
    created = RenpySdkService.create_project_scaffold(
        target,
        title='Demo [v1] {Test} "Quotes"',
        language="chinese",
        width=1280,
        height=720,
        accent_color="#ff8800",
    )

    assert created["ok"] is True
    assert (target / "game" / "options.rpy").is_file()
    assert (target / "game" / "script.rpy").is_file()
    assert (target / "game" / "tl" / "chinese").is_dir()

    script_text = (target / "game" / "script.rpy").read_text(encoding="utf-8")
    assert "[[v1]" in script_text
    assert "{{Test}" in script_text

    # 生成的骨架可以直接被剧情蓝图扫描器识别出 start -> chapter_1 控制流
    blueprint = scan_blueprint(target / "game", target / "game" / "tl" / "chinese", "chinese", None)
    label_ids = {node["id"] for node in blueprint["nodes"]}
    assert {"start", "chapter_1"}.issubset(label_ids)
    assert any(edge["from"] == "start" and edge["to"] == "chapter_1" for edge in blueprint["edges"])

    # 默认禁止覆盖已有剧本
    with pytest.raises(FileExistsError):
        RenpySdkService.create_project_scaffold(target, title="Overwrite Blocked")


def test_build_translate_and_distribute_commands(tmp_path: Path) -> None:
    sdk = _make_fake_sdk(tmp_path)
    (sdk / "launcher").mkdir(exist_ok=True)
    project = tmp_path / "DistGame"
    (project / "game").mkdir(parents=True)

    sdk_info = RenpySdkService.inspect_sdk(sdk)
    runtime = RenpySdkService.resolve_runtime(project, sdk_root=sdk, prefer_sdk=True)

    # 官方 translate 命令
    tr_cmd = RenpySdkService.build_translate_command(runtime, "english")
    assert tr_cmd[-2:] == ["translate", "english"]
    assert str(project.resolve()) in tr_cmd

    with pytest.raises(ValueError):
        RenpySdkService.build_translate_command(runtime, "../bad")

    # 官方 distribute 命令（指定包类型 & 默认目录）
    dist_cmd, dest = RenpySdkService.build_distribute_command(
        sdk_info,
        project,
        packages=("pc", "web", "pc"),
    )
    assert "distribute" in dist_cmd
    assert dist_cmd.count("--package") == 2
    assert "pc" in dist_cmd and "web" in dist_cmd
    assert dest == (project.parent / "DistGame-dists").resolve()

    # all 不重复传 --package
    all_cmd, _ = RenpySdkService.build_distribute_command(
        sdk_info,
        project,
        packages=("all",),
        destination=tmp_path / "custom-out",
    )
    assert "--package" not in all_cmd
    assert str((tmp_path / "custom-out").resolve()) in all_cmd

    # 非法包类型拦截
    with pytest.raises(ValueError):
        RenpySdkService.build_distribute_command(sdk_info, project, packages=("invalid_pkg",))

