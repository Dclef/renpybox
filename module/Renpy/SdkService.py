"""统一的 Ren'Py SDK 与项目运行时服务。

收口原先分散在 AndroidBuilder / ErrorRepairer / call_game_python 中的
SDK 定位、版本识别、子进程环境、Lint 执行、项目试玩启动与新建工程脚手架，
为本地化工具链与后续 Ren'Py 游戏制作提供统一底座。
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Literal, Mapping

from base.LogManager import LogManager
from module.Tool.androidProcessOutput import decode_process_output
from utils.call_game_python import (
    get_game_path_from_game_dir,
    get_py_path,
    get_python_path_from_game_dir,
    get_python_path_from_game_path,
)

# 跨平台 SDK 内嵌 Python 候选相对路径（优先 64 位 Python 3）
SDK_PYTHON_CANDIDATES: tuple[str, ...] = (
    "lib/py3-windows-x86_64/python.exe",
    "lib/windows-x86_64/python.exe",
    "lib/py3-windows-i686/python.exe",
    "lib/windows-i686/python.exe",
    "lib/py2-windows-x86_64/python.exe",
    "lib/py2-windows-i686/python.exe",
    "lib/py3-linux-x86_64/python",
    "lib/linux-x86_64/python",
    "lib/py3-linux-aarch64/python",
    "lib/py3-mac-universal/python",
    "lib/mac-universal/python",
)

SDK_LAUNCHER_CANDIDATES: tuple[str, ...] = (
    "renpy.exe",
    "renpy.sh",
    "renpy.app/Contents/MacOS/renpy",
)

_RE_VERSION_TUPLE = re.compile(
    r"version_tuple\s*=\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*(\d+))?"
)
_RE_VERSION_STR = re.compile(r'version\s*=\s*["\']([0-9]+\.[0-9]+(?:\.[0-9]+)*)["\']')
_RE_SAFE_WARP = re.compile(r"^[A-Za-z0-9_./\\-]+(?::\d+)?$")
_RE_SAFE_LANG = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_RE_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


@dataclass(frozen=True)
class RenpySdkInfo:
    """解析后的 Ren'Py SDK 描述信息。"""

    sdk_root: Path
    launcher_exe: Path | None
    python_exe: Path | None
    renpy_py: Path | None
    rapt_root: Path | None
    version: str
    valid: bool
    errors: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "sdk_root": str(self.sdk_root),
            "launcher_exe": str(self.launcher_exe) if self.launcher_exe else "",
            "python_exe": str(self.python_exe) if self.python_exe else "",
            "renpy_py": str(self.renpy_py) if self.renpy_py else "",
            "rapt_root": str(self.rapt_root) if self.rapt_root else "",
            "has_rapt": bool(self.rapt_root and self.rapt_root.is_dir()),
            "version": self.version,
            "valid": self.valid,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class ProjectRuntimeInfo:
    """用于运行或体检某个 Ren'Py 项目的可用运行时。"""

    source: Literal["game", "sdk", "none"]
    project_root: Path
    python_exe: Path | None
    entry_script: Path | None
    launcher_exe: Path | None
    sdk_info: RenpySdkInfo | None = None
    error: str = ""

    @property
    def runnable(self) -> bool:
        return self.source != "none" and (
            (self.python_exe is not None and self.entry_script is not None)
            or self.launcher_exe is not None
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "project_root": str(self.project_root),
            "python_exe": str(self.python_exe) if self.python_exe else "",
            "entry_script": str(self.entry_script) if self.entry_script else "",
            "launcher_exe": str(self.launcher_exe) if self.launcher_exe else "",
            "runnable": self.runnable,
            "error": self.error,
        }


@dataclass(frozen=True)
class SdkCommandResult:
    """Ren'Py SDK / 运行时命令执行结果。"""

    ok: bool
    returncode: int
    stdout: str
    stderr: str
    output: str
    error: str = ""
    timed_out: bool = False
    command: tuple[str, ...] = ()
    runtime_source: str = "none"


def _normalize_project_root(project_or_exe: str | Path) -> tuple[Path, Path | None]:
    """将项目根目录、game 目录或可执行文件路径规整为 ``(project_root, exe_path)``。"""
    raw = Path(str(project_or_exe or "").strip()).expanduser()
    if not str(project_or_exe or "").strip():
        return Path("."), None
    resolved = raw.resolve()
    if resolved.is_file() or resolved.suffix.lower() in {".exe", ".py", ".sh"}:
        return resolved.parent, resolved
    if resolved.name.casefold() == "game" and not (resolved / "game").is_dir():
        return resolved.parent, None
    return resolved, None


def _parse_sdk_version(sdk_root: Path) -> str:
    """静态解析 SDK 版本号，避免执行外部 Python 代码。"""
    for rel in ("renpy/vc_version.py", "renpy/__init__.py"):
        candidate = sdk_root / rel
        if not candidate.is_file():
            continue
        try:
            text = candidate.read_text(encoding="utf-8", errors="ignore")[:8192]
        except OSError:
            continue
        match = _RE_VERSION_TUPLE.search(text)
        if match:
            parts = [g for g in match.groups() if g is not None]
            return ".".join(parts[:3])
        str_match = _RE_VERSION_STR.search(text)
        if str_match:
            return str_match.group(1)
    return ""


def _preferred_launcher_candidates() -> tuple[str, ...]:
    if os.name == "nt":
        return SDK_LAUNCHER_CANDIDATES
    if sys.platform == "darwin":
        return ("renpy.sh", "renpy.app/Contents/MacOS/renpy", "renpy.exe")
    return ("renpy.sh", "renpy.exe", "renpy.app/Contents/MacOS/renpy")


def _preferred_python_candidates() -> tuple[str, ...]:
    if os.name == "nt":
        return SDK_PYTHON_CANDIDATES
    non_win = tuple(p for p in SDK_PYTHON_CANDIDATES if not p.endswith(".exe"))
    win = tuple(p for p in SDK_PYTHON_CANDIDATES if p.endswith(".exe"))
    return non_win + win


class RenpySdkService:
    """统一的 Ren'Py SDK 检测、Lint、试玩启动与脚手架创建服务。"""

    DEFAULT_LINT_TIMEOUT: float = 1800.0

    @staticmethod
    def creationflags_no_window() -> int:
        if os.name != "nt":
            return 0
        return int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))

    @staticmethod
    def subprocess_env(extra_env: Mapping[str, str] | None = None) -> dict[str, str]:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        if extra_env:
            env.update({str(k): str(v) for k, v in extra_env.items()})
        return env

    @classmethod
    def inspect_sdk(cls, sdk_root: str | Path) -> RenpySdkInfo:
        """校验并解析 Ren'Py SDK 目录。"""
        text = str(sdk_root or "").strip()
        if not text:
            return RenpySdkInfo(
                sdk_root=Path(""),
                launcher_exe=None,
                python_exe=None,
                renpy_py=None,
                rapt_root=None,
                version="",
                valid=False,
                errors=("未配置 Ren'Py SDK 目录",),
            )
        root = Path(text).expanduser().resolve()
        errors: list[str] = []
        if not root.is_dir():
            errors.append(f"SDK 目录不存在: {root}")
            return RenpySdkInfo(
                sdk_root=root,
                launcher_exe=None,
                python_exe=None,
                renpy_py=None,
                rapt_root=None,
                version="",
                valid=False,
                errors=tuple(errors),
            )

        launcher_exe: Path | None = None
        for rel in _preferred_launcher_candidates():
            candidate = root / rel
            if candidate.is_file():
                launcher_exe = candidate
                break

        python_exe: Path | None = None
        for rel in _preferred_python_candidates():
            candidate = root / rel
            if candidate.is_file():
                python_exe = candidate
                break

        renpy_py = root / "renpy.py"
        renpy_py_found = renpy_py if renpy_py.is_file() else None
        rapt_candidate = root / "rapt"
        rapt_root = rapt_candidate if rapt_candidate.is_dir() else None
        version = _parse_sdk_version(root)

        if launcher_exe is None:
            errors.append(f"未找到 Ren'Py 启动器（renpy.exe / renpy.sh）: {root}")
        if python_exe is None:
            errors.append(f"未找到 SDK 内嵌 Python 运行时: {root}")

        valid = launcher_exe is not None and python_exe is not None
        return RenpySdkInfo(
            sdk_root=root,
            launcher_exe=launcher_exe,
            python_exe=python_exe,
            renpy_py=renpy_py_found,
            rapt_root=rapt_root,
            version=version,
            valid=valid,
            errors=tuple(errors),
        )

    @classmethod
    def auto_detect_sdk(
        cls,
        extra_candidates: Iterable[str | Path] = (),
    ) -> RenpySdkInfo | None:
        """按优先级自动扫描本机可用的 Ren'Py SDK（仅浅层扫描，不递归全盘）。"""
        candidates: list[Path] = []
        seen: set[str] = set()

        def _add(path_value: str | Path) -> None:
            text = str(path_value or "").strip()
            if not text:
                return
            try:
                p = Path(text).expanduser().resolve()
            except OSError:
                return
            key = os.path.normcase(str(p))
            if key not in seen:
                seen.add(key)
                candidates.append(p)

        for item in extra_candidates:
            _add(item)
        for env_key in ("RENPYBOX_SDK_PATH", "RENPY_SDK_PATH", "RENPY_SDK"):
            if os.environ.get(env_key):
                _add(os.environ[env_key])

        scan_roots: list[Path] = [Path.home()]
        if os.name == "nt":
            for drive in ("C:/", "D:/", "E:/"):
                scan_roots.append(Path(drive))
                scan_roots.append(Path(drive) / "RenPy")
        else:
            scan_roots.extend([Path("/opt"), Path.home() / "Applications", Path.home() / "tools"])

        for parent in scan_roots:
            if not parent.is_dir():
                continue
            try:
                entries = sorted(parent.iterdir(), key=lambda p: p.name.casefold(), reverse=True)
            except OSError:
                continue
            for entry in entries:
                if entry.is_dir() and "renpy" in entry.name.casefold():
                    _add(entry)

        for candidate in candidates:
            info = cls.inspect_sdk(candidate)
            if info.valid:
                return info
        return None

    @classmethod
    def resolve_runtime(
        cls,
        project_or_exe: str | Path,
        *,
        sdk_root: str | Path | None = None,
        prefer_sdk: bool = False,
    ) -> ProjectRuntimeInfo:
        """为 Ren'Py 项目解析可用运行时：支持已打包游戏自带运行时或配置 SDK。"""
        project_root, explicit_exe = _normalize_project_root(project_or_exe)
        sdk_info = cls.inspect_sdk(sdk_root) if sdk_root else None

        def _resolve_game_runtime() -> ProjectRuntimeInfo | None:
            exe_path: Path | None = explicit_exe
            if exe_path is None and project_root.is_dir():
                found_exe = get_game_path_from_game_dir(str(project_root))
                if found_exe:
                    exe_path = Path(found_exe)

            py_exe_str: str | None = None
            entry_script: Path | None = None
            if exe_path is not None:
                py_exe_str = get_python_path_from_game_path(str(exe_path))
                py_candidate = Path(get_py_path(str(exe_path)))
                if py_candidate.is_file():
                    entry_script = py_candidate
            elif project_root.is_dir():
                py_exe_str = get_python_path_from_game_dir(str(project_root))
                for py_file in sorted(project_root.glob("*.py")):
                    entry_script = py_file
                    break

            python_path = Path(py_exe_str) if py_exe_str and os.path.isfile(py_exe_str) else None
            if python_path is not None and entry_script is not None:
                return ProjectRuntimeInfo(
                    source="game",
                    project_root=project_root,
                    python_exe=python_path,
                    entry_script=entry_script,
                    launcher_exe=exe_path if exe_path and exe_path.is_file() else None,
                    sdk_info=sdk_info,
                )
            return None

        def _resolve_sdk_runtime() -> ProjectRuntimeInfo | None:
            if sdk_info is None or not sdk_info.valid:
                return None
            return ProjectRuntimeInfo(
                source="sdk",
                project_root=project_root,
                python_exe=sdk_info.python_exe,
                entry_script=sdk_info.renpy_py,
                launcher_exe=sdk_info.launcher_exe,
                sdk_info=sdk_info,
            )

        ordered = (
            (_resolve_sdk_runtime, _resolve_game_runtime)
            if prefer_sdk
            else (_resolve_game_runtime, _resolve_sdk_runtime)
        )
        for resolver in ordered:
            found = resolver()
            if found is not None:
                return found

        reason = "找不到游戏自带的 Python 运行时或可用的 Ren'Py SDK"
        if sdk_info is not None and sdk_info.errors:
            reason = f"{reason}（{'; '.join(sdk_info.errors)}）"
        return ProjectRuntimeInfo(
            source="none",
            project_root=project_root,
            python_exe=None,
            entry_script=None,
            launcher_exe=None,
            sdk_info=sdk_info,
            error=reason,
        )

    @staticmethod
    def build_lint_command(
        runtime: ProjectRuntimeInfo,
        *,
        report_path: str | Path | None = None,
    ) -> list[str]:
        """构造 Ren'Py lint 命令参数列表（无 shell 注入）。"""
        if not runtime.runnable:
            raise ValueError(runtime.error or "无可用 Ren'Py 运行时")

        if runtime.python_exe is not None and runtime.entry_script is not None:
            cmd = [
                str(runtime.python_exe),
                "-O",
                str(runtime.entry_script),
                str(runtime.project_root),
                "lint",
            ]
        elif runtime.launcher_exe is not None:
            cmd = [str(runtime.launcher_exe), str(runtime.project_root), "lint"]
        else:
            raise ValueError("运行时缺少可执行入口")

        if report_path:
            cmd.append(str(report_path))
        return cmd

    @classmethod
    def run_lint(
        cls,
        project_or_exe: str | Path,
        *,
        sdk_root: str | Path | None = None,
        prefer_sdk: bool = False,
        timeout: float = DEFAULT_LINT_TIMEOUT,
        checkpoint: Callable[[], None] | None = None,
        on_tick: Callable[[float], None] | None = None,
    ) -> SdkCommandResult:
        """执行 Ren'Py 内置 lint 检查，自动支持游戏运行时与 SDK 回退。"""
        logger = LogManager.get()
        runtime = cls.resolve_runtime(project_or_exe, sdk_root=sdk_root, prefer_sdk=prefer_sdk)
        if not runtime.runnable:
            return SdkCommandResult(
                ok=False,
                returncode=-1,
                stdout="",
                stderr="",
                output="",
                error=runtime.error,
                runtime_source="none",
            )

        report_path = ""
        try:
            try:
                handle, report_path = tempfile.mkstemp(prefix="renpybox-lint-", suffix=".txt")
                os.close(handle)
            except OSError:
                report_path = ""

            command = cls.build_lint_command(runtime, report_path=report_path or None)
            cwd = str(
                runtime.sdk_info.sdk_root
                if runtime.source == "sdk" and runtime.sdk_info is not None
                else runtime.project_root
            )
            logger.info(f"执行 Ren'Py Lint ({runtime.source}): {command}")

            options: dict[str, Any] = {
                "shell": False,
                "stdin": subprocess.DEVNULL,
                "creationflags": cls.creationflags_no_window(),
                "cwd": cwd,
                "env": cls.subprocess_env(),
            }
            if checkpoint is None:
                proc = subprocess.run(
                    command,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=timeout,
                    **options,
                )
                stdout_bytes = proc.stdout or b""
                stderr_bytes = proc.stderr or b""
                returncode = int(proc.returncode or 0)
            else:
                checkpoint()
                started = time.monotonic()
                deadline = started + timeout
                next_tick = 0.0
                with subprocess.Popen(
                    command,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    **options,
                ) as process:
                    try:
                        while True:
                            checkpoint()
                            now = time.monotonic()
                            elapsed = now - started
                            if on_tick is not None and elapsed >= next_tick:
                                next_tick = elapsed + 1.0
                                with contextlib.suppress(Exception):
                                    on_tick(elapsed)
                            remaining = deadline - now
                            if remaining <= 0:
                                raise subprocess.TimeoutExpired(command, timeout)
                            try:
                                stdout_bytes, stderr_bytes = process.communicate(
                                    timeout=min(0.2, remaining)
                                )
                                returncode = int(process.returncode or 0)
                                break
                            except subprocess.TimeoutExpired:
                                continue
                    finally:
                        if process.poll() is None:
                            process.kill()
                            process.wait()
                checkpoint()

            stdout = decode_process_output(stdout_bytes)
            stderr = decode_process_output(stderr_bytes)
            output = ""
            if report_path and os.path.isfile(report_path):
                with contextlib.suppress(OSError):
                    output = Path(report_path).read_text(encoding="utf-8-sig", errors="replace")
            if not output.strip():
                output = stdout + stderr

            error_msg = "" if returncode == 0 else f"Ren'Py 以退出码 {returncode} 结束"
            return SdkCommandResult(
                ok=returncode == 0,
                returncode=returncode,
                stdout=stdout,
                stderr=stderr,
                output=output,
                error=error_msg,
                command=tuple(command),
                runtime_source=runtime.source,
            )
        except subprocess.TimeoutExpired:
            msg = f"超过 {timeout:.0f} 秒上限仍未结束，已中止"
            return SdkCommandResult(
                ok=False,
                returncode=-1,
                stdout="",
                stderr="",
                output="",
                error=msg,
                timed_out=True,
                runtime_source=runtime.source,
            )
        except Exception as exc:
            # 取消异常必须穿透给调用方，不能吞成普通失败
            if exc.__class__.__name__ == "CancelledError":
                raise
            return SdkCommandResult(
                ok=False,
                returncode=-1,
                stdout="",
                stderr="",
                output="",
                error=f"{type(exc).__name__}: {exc}",
                runtime_source=runtime.source,
            )
        finally:
            if report_path:
                with contextlib.suppress(OSError):
                    os.unlink(report_path)

    @staticmethod
    def build_launch_command(
        runtime: ProjectRuntimeInfo,
        *,
        warp: str | None = None,
    ) -> list[str]:
        """构造 Ren'Py 项目试玩命令，支持可选 ``--warp file:line`` 跳转。"""
        if not runtime.runnable:
            raise ValueError(runtime.error or "无可用 Ren'Py 运行时")

        warp_text = str(warp or "").strip()
        if warp_text and not _RE_SAFE_WARP.match(warp_text):
            raise ValueError(f"非法的 warp 跳转参数: {warp_text!r}")

        if runtime.source == "sdk" and runtime.launcher_exe is not None:
            cmd = [str(runtime.launcher_exe), str(runtime.project_root)]
        elif runtime.python_exe is not None and runtime.entry_script is not None:
            cmd = [str(runtime.python_exe), "-O", str(runtime.entry_script), str(runtime.project_root)]
        elif runtime.launcher_exe is not None:
            cmd = [str(runtime.launcher_exe)]
        else:
            raise ValueError("运行时缺少可启动入口")

        if warp_text:
            cmd.extend(["--warp", warp_text])
        return cmd

    @classmethod
    def launch_project(
        cls,
        project_or_exe: str | Path,
        *,
        sdk_root: str | Path | None = None,
        prefer_sdk: bool = True,
        warp: str | None = None,
        language: str | None = None,
    ) -> dict[str, Any]:
        """非阻塞启动 Ren'Py 项目试玩（支持指定跳转位置与语言）。"""
        runtime = cls.resolve_runtime(project_or_exe, sdk_root=sdk_root, prefer_sdk=prefer_sdk)
        if not runtime.runnable:
            raise RuntimeError(runtime.error or "无法找到可用的 Ren'Py 运行时")

        extra_env: dict[str, str] = {}
        lang_text = str(language or "").strip()
        if lang_text:
            if not _RE_SAFE_LANG.match(lang_text):
                raise ValueError(f"非法的语言标识: {lang_text!r}")
            extra_env["RENPY_LANGUAGE"] = lang_text

        command = cls.build_launch_command(runtime, warp=warp)
        cwd = str(
            runtime.sdk_info.sdk_root
            if runtime.source == "sdk" and runtime.sdk_info is not None
            else runtime.project_root
        )
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=cls.subprocess_env(extra_env),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        LogManager.get().info(f"启动 Ren'Py 项目试玩 (pid={process.pid}, source={runtime.source}): {command}")
        return {
            "ok": True,
            "pid": process.pid,
            "command": command,
            "runtime_source": runtime.source,
            "project_root": str(runtime.project_root),
        }

    DISTRIBUTE_PACKAGES: frozenset[str] = frozenset({"pc", "win", "mac", "market", "web", "all"})
    DEFAULT_DISTRIBUTE_TIMEOUT: float = 1800.0

    @staticmethod
    def build_translate_command(
        runtime: ProjectRuntimeInfo,
        language: str,
    ) -> list[str]:
        """构造 Ren'Py 官方 ``translate <language>`` 生成命令（无 shell 注入）。"""
        if not runtime.runnable:
            raise ValueError(runtime.error or "无可用 Ren'Py 运行时")
        lang = str(language or "").strip()
        if not lang or not _RE_SAFE_LANG.match(lang):
            raise ValueError(f"非法的语言标识: {lang!r}")
        if runtime.python_exe is not None and runtime.entry_script is not None:
            return [
                str(runtime.python_exe),
                "-O",
                str(runtime.entry_script),
                str(runtime.project_root),
                "translate",
                lang,
            ]
        if runtime.launcher_exe is not None:
            return [
                str(runtime.launcher_exe),
                str(runtime.project_root),
                "translate",
                lang,
            ]
        raise ValueError("运行时缺少可执行入口")

    @classmethod
    def run_translate(
        cls,
        project_or_exe: str | Path,
        language: str,
        *,
        sdk_root: str | Path | None = None,
        prefer_sdk: bool = True,
        timeout: float = DEFAULT_LINT_TIMEOUT,
    ) -> SdkCommandResult:
        """调用 Ren'Py 官方 ``translate`` 命令生成 ``game/tl/<language>/`` 模板。"""
        runtime = cls.resolve_runtime(project_or_exe, sdk_root=sdk_root, prefer_sdk=prefer_sdk)
        if not runtime.runnable:
            return SdkCommandResult(
                ok=False,
                returncode=-1,
                stdout="",
                stderr="",
                output="",
                error=runtime.error,
                runtime_source="none",
            )
        command = cls.build_translate_command(runtime, language)
        cwd = str(
            runtime.sdk_info.sdk_root
            if runtime.source == "sdk" and runtime.sdk_info is not None
            else runtime.project_root
        )
        LogManager.get().info(f"执行 Ren'Py Translate ({runtime.source}): {command}")
        try:
            proc = subprocess.run(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                shell=False,
                cwd=cwd,
                env=cls.subprocess_env(),
                creationflags=cls.creationflags_no_window(),
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return SdkCommandResult(
                ok=False,
                returncode=-1,
                stdout="",
                stderr="",
                output="",
                error=f"Ren'Py 抽取超时（>{int(timeout)}s）",
                timed_out=True,
                command=tuple(command),
                runtime_source=runtime.source,
            )
        except OSError as exc:
            return SdkCommandResult(
                ok=False,
                returncode=-1,
                stdout="",
                stderr="",
                output="",
                error=f"执行 Ren'Py Translate 失败: {exc}",
                command=tuple(command),
                runtime_source=runtime.source,
            )

        stdout = decode_process_output(proc.stdout or b"")
        stderr = decode_process_output(proc.stderr or b"")
        output = "\n".join(part for part in (stdout.strip(), stderr.strip()) if part)
        rc = int(proc.returncode or 0)
        return SdkCommandResult(
            ok=rc == 0,
            returncode=rc,
            stdout=stdout,
            stderr=stderr,
            output=output,
            error="" if rc == 0 else (stderr.strip() or f"Ren'Py Translate 退出码 {rc}"),
            command=tuple(command),
            runtime_source=runtime.source,
        )

    @classmethod
    def build_distribute_command(
        cls,
        sdk_info: RenpySdkInfo,
        project_root: str | Path,
        *,
        packages: Iterable[str] = ("pc",),
        destination: str | Path | None = None,
    ) -> tuple[list[str], Path]:
        """构造 Ren'Py SDK 无头打包分发命令（``launcher distribute``）。"""
        if not sdk_info.valid:
            detail = "; ".join(sdk_info.errors) if sdk_info.errors else "Ren'Py SDK 无效"
            raise ValueError(f"打包分发需要配置有效的 Ren'Py SDK（{detail}）")
        project = Path(project_root).expanduser().resolve()
        if not (project / "game").is_dir():
            raise ValueError(f"无效的 Ren'Py 项目目录（缺少 game/）: {project}")

        clean_pkgs: list[str] = []
        for raw_pkg in packages:
            pkg = str(raw_pkg or "").strip().lower()
            if not pkg:
                continue
            if pkg not in cls.DISTRIBUTE_PACKAGES:
                raise ValueError(f"不支持的分发包类型: {pkg!r}")
            if pkg not in clean_pkgs:
                clean_pkgs.append(pkg)
        if not clean_pkgs:
            clean_pkgs = ["pc"]

        dest = (
            Path(str(destination).strip()).expanduser().resolve()
            if destination and str(destination).strip()
            else (project.parent / f"{project.name}-dists").resolve()
        )
        launcher_dir = sdk_info.sdk_root / "launcher"

        if sdk_info.python_exe is not None and sdk_info.renpy_py is not None:
            cmd = [
                str(sdk_info.python_exe),
                "-O",
                str(sdk_info.renpy_py),
                str(launcher_dir),
                "distribute",
                str(project),
                "--destination",
                str(dest),
            ]
        elif sdk_info.launcher_exe is not None:
            cmd = [
                str(sdk_info.launcher_exe),
                str(launcher_dir),
                "distribute",
                str(project),
                "--destination",
                str(dest),
            ]
        else:
            raise ValueError("Ren'Py SDK 缺少可执行入口")

        if "all" not in clean_pkgs:
            for pkg in clean_pkgs:
                cmd.extend(["--package", pkg])
        return cmd, dest

    @classmethod
    def run_distribute(
        cls,
        project_root: str | Path,
        *,
        sdk_root: str | Path,
        packages: Iterable[str] = ("pc",),
        destination: str | Path | None = None,
        timeout: float = DEFAULT_DISTRIBUTE_TIMEOUT,
        checkpoint: Callable[[], None] | None = None,
        on_line: Callable[[str], None] | None = None,
    ) -> SdkCommandResult:
        """执行 Ren'Py SDK 分发打包（PC / Win / Mac / Web 等），支持日志回调与取消。"""
        sdk_info = cls.inspect_sdk(sdk_root)
        command, dest = cls.build_distribute_command(
            sdk_info,
            project_root,
            packages=packages,
            destination=destination,
        )
        dest.mkdir(parents=True, exist_ok=True)
        LogManager.get().info(f"执行 Ren'Py Distribute: {command}")

        collected: list[str] = []
        started = time.monotonic()
        deadline = started + timeout
        try:
            with subprocess.Popen(
                command,
                cwd=str(sdk_info.sdk_root),
                env=cls.subprocess_env(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                shell=False,
                creationflags=cls.creationflags_no_window(),
            ) as process:
                try:
                    assert process.stdout is not None
                    while True:
                        if checkpoint is not None:
                            checkpoint()
                        if time.monotonic() > deadline:
                            raise subprocess.TimeoutExpired(command, timeout)
                        raw_line = process.stdout.readline()
                        if raw_line:
                            line = decode_process_output(raw_line).rstrip("\r\n")
                            collected.append(line)
                            if on_line is not None and line:
                                with contextlib.suppress(Exception):
                                    on_line(line)
                            continue
                        if process.poll() is not None:
                            break
                        time.sleep(0.05)
                    returncode = int(process.wait(timeout=5) or 0)
                finally:
                    if process.poll() is None:
                        with contextlib.suppress(Exception):
                            process.terminate()
                        with contextlib.suppress(Exception):
                            process.wait(timeout=2)
                    if process.poll() is None:
                        with contextlib.suppress(Exception):
                            process.kill()
        except subprocess.TimeoutExpired:
            output = "\n".join(collected)
            return SdkCommandResult(
                ok=False,
                returncode=-1,
                stdout=output,
                stderr="",
                output=output,
                error=f"打包分发超时（>{int(timeout)}s）",
                timed_out=True,
                command=tuple(command),
                runtime_source="sdk",
            )
        except OSError as exc:
            return SdkCommandResult(
                ok=False,
                returncode=-1,
                stdout="",
                stderr="",
                output="",
                error=f"启动打包分发失败: {exc}",
                command=tuple(command),
                runtime_source="sdk",
            )

        output = "\n".join(collected)
        return SdkCommandResult(
            ok=returncode == 0,
            returncode=returncode,
            stdout=output,
            stderr="",
            output=output,
            error="" if returncode == 0 else (collected[-1] if collected else f"打包退出码 {returncode}"),
            command=tuple(command),
            runtime_source="sdk",
        )

    @classmethod
    def create_project_scaffold(
        cls,
        target_dir: str | Path,
        *,
        title: str,
        language: str = "chinese",
        width: int = 1920,
        height: int = 1080,
        accent_color: str = "#6ea8fe",
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """创建一个开箱即用的 Ren'Py 8 最小可运行项目骨架。"""
        clean_title = str(title or "").strip()
        if not clean_title:
            raise ValueError("项目标题不能为空")

        clean_lang = str(language or "chinese").strip() or "chinese"
        if not _RE_SAFE_LANG.match(clean_lang):
            raise ValueError(f"非法的默认语言目录名: {clean_lang!r}")

        if not (320 <= int(width) <= 7680 and 240 <= int(height) <= 4320):
            raise ValueError("分辨率超出合理范围")

        clean_accent = str(accent_color or "#6ea8fe").strip()
        if not _RE_HEX_COLOR.match(clean_accent):
            raise ValueError("主题色必须为 #RRGGBB 十六进制格式")

        root = Path(str(target_dir or "").strip()).expanduser().resolve()
        game_dir = root / "game"
        script_file = game_dir / "script.rpy"
        if script_file.exists() and not overwrite:
            raise FileExistsError(f"目标目录已存在 Ren'Py 脚本: {script_file}")

        for sub in ("images", "audio", "fonts", f"tl/{clean_lang}"):
            (game_dir / sub).mkdir(parents=True, exist_ok=True)

        # 生成安全标识符作为 build.name / save_directory
        slug = re.sub(r"[^A-Za-z0-9]+", "_", clean_title).strip("_") or "RenpyBoxProject"
        title_literal = json.dumps(clean_title, ensure_ascii=False)
        slug_literal = json.dumps(slug, ensure_ascii=False)
        accent_literal = json.dumps(clean_accent, ensure_ascii=False)

        options_content = (
            "# 由 RenpyBox 生成的项目基础配置\n"
            f"define config.name = _({title_literal})\n"
            'define config.version = "0.1.0"\n'
            f"define build.name = {slug_literal}\n"
            f"define config.save_directory = {slug_literal} + \"-save\"\n"
            f"define config.screen_width = {int(width)}\n"
            f"define config.screen_height = {int(height)}\n"
            "define config.has_sound = True\n"
            "define config.has_music = True\n"
            "define config.has_voice = True\n"
        )

        gui_content = (
            "# 由 RenpyBox 生成的基础视觉变量\n"
            f"init python:\n"
            f"    renpybox_accent_color = {accent_literal}\n"
            f"define gui.accent_color = {accent_literal}\n"
        )

        safe_greeting_title = (
            " ".join(clean_title.splitlines())
            .replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("[", "[[")
            .replace("{", "{{")
        )
        script_content = (
            "# 由 RenpyBox 生成的初始剧本\n"
            'define narrator_guide = Character("向导", color=' + accent_literal + ")\n\n"
            "label start:\n"
            f'    narrator_guide "欢迎来到 {safe_greeting_title}！"\n'
            '    narrator_guide "你可以在 game/script.rpy 中继续编写剧情，或直接用 RenpyBox 启动试玩与语法体检。"\n\n'
            "    menu:\n"
            '        "继续体验示例分支":\n'
            "            jump chapter_1\n"
            '        "结束演示":\n'
            "            return\n\n"
            "label chapter_1:\n"
            '    narrator_guide "第一章开始。"\n'
            "    return\n"
        )

        options_file = game_dir / "options.rpy"
        gui_file = game_dir / "gui_renpybox.rpy"
        options_file.write_text(options_content, encoding="utf-8")
        gui_file.write_text(gui_content, encoding="utf-8")
        script_file.write_text(script_content, encoding="utf-8")

        created = [
            str(options_file.relative_to(root).as_posix()),
            str(gui_file.relative_to(root).as_posix()),
            str(script_file.relative_to(root).as_posix()),
        ]
        return {
            "ok": True,
            "project_root": str(root),
            "game_dir": str(game_dir),
            "tl_dir": str(game_dir / "tl" / clean_lang),
            "created_files": created,
            "title": clean_title,
            "language": clean_lang,
        }
