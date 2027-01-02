"""RenpyBox desktop sidecar —— Electron 的 Python 侧进程。

挂载仓库里的 api/ 契约层，暴露真实业务逻辑（配置、项目、术语表、
翻译主流程、任务、WebSocket 事件流）。

开发模式使用项目解释器；安装包使用 PyInstaller 自带的 Python 和依赖。
module/ 与 base/ 已解除 Qt 依赖，sidecar 不需要 QApplication。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Frozen Python may keep the Windows locale encoding even with PYTHONUTF8=1.
# Electron decodes these pipes as UTF-8, so configure them before business logs.
for stream in (sys.stdout, sys.stderr):
    if callable(getattr(stream, "reconfigure", None)):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")

if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()

if getattr(sys, "frozen", False):
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(Path(sys._MEIPASS) / "tiktoken_cache"))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# 把仓库根目录加进 sys.path 后挂载真实契约层
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if not getattr(sys, "frozen", False) and REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from api.app import create_app  # noqa: E402
from api.auth import SIDECAR_TOKEN_HEADER, allowed_cors_origins  # noqa: E402

app: FastAPI = create_app()
app.add_middleware(
    CORSMiddleware,
    allow_origins = allowed_cors_origins(),
    allow_methods = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers = ["Content-Type", SIDECAR_TOKEN_HEADER],
)


def self_test() -> None:
    """Exercise frozen imports, presets and native dependencies without the UI."""
    import importlib
    import json
    from base.AppPaths import get_app_paths
    from module.Cache.CacheItem import CacheItem
    from module.Agent.ToolDispatcher import ToolDispatcher
    from module.OpenCCHelper import OpenCCHelper
    from buildtools.update_integrity import validate_installed_files
    from buildtools.update_path_policy import validate_manifest_paths

    for module in ("openai", "anthropic", "google.genai", "google.genai.types",
                   "httpx", "pygtrans", "translators", "openpyxl", "unrpa",
                   "uvicorn.protocols.http.h11_impl", "uvicorn.protocols.websockets.websockets_impl"):
        importlib.import_module(module)
    paths = get_app_paths()
    for asset in ("icon.ico", "prompt", "text_preserve_preset", "platforms", "mods"):
        if not paths.resource(asset).exists():
            raise RuntimeError(f"Missing bundled resource: {asset}")
    if paths.resource("config.json").exists():
        raise RuntimeError("A developer config.json was included in the runtime")
    if CacheItem._get_token_encoder() is None:
        raise RuntimeError("Bundled token dictionary could not be loaded")
    if OpenCCHelper.get_converter("s2t") is None:
        raise RuntimeError("Bundled OpenCC dictionary could not be loaded")
    import module.Agent.tools as tools
    for name in tools.__all__:
        getattr(tools, name)
    # 技能包是纯文本数据，import 扫描发现不了；漏打包时 list_skills 会静默返回空，
    # 模型只能反复猜技能名。这里显式断言，让构建在自检阶段就失败。
    from module.Agent.tools.skill_tools import _iter_skill_metas
    if not _iter_skill_metas():
        raise RuntimeError("Bundled Agent skills are missing")
    # Render through the real log manager: Rich dynamically imports Unicode width
    # tables only on non-ASCII output, which plain import checks never exercise.
    import io
    from rich.console import Console
    from base.LogManager import LogManager

    log_manager = LogManager.get()
    capture = io.StringIO()
    previous_console = log_manager.console_handler.console
    try:
        log_manager.console_handler.console = Console(file=capture, width=100, color_system=None)
        log_manager.info("字体扫描 ✓ 中文日志", file=False)
    finally:
        log_manager.console_handler.console = previous_console
    if "字体扫描" not in capture.getvalue():
        raise RuntimeError("Bundled Rich Unicode log rendering failed")
    assert ToolDispatcher and validate_installed_files and validate_manifest_paths
    print(json.dumps({"ok": True, "frozen": bool(getattr(sys, "frozen", False)),
                      "python": sys.version.split()[0], "resource_root": str(paths.resource())}))


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        self_test()
        raise SystemExit(0)
    import uvicorn

    uvicorn.run(app, host = "127.0.0.1", port = int(os.environ.get("RENPYBOX_SIDECAR_PORT", "9712")),
                access_log=False)
