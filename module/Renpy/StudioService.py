"""Ren'Py 游戏创作工作台后端服务（Phase 1）。

提供受路径沙箱保护的 Ren'Py 源码工程读写、Label 大纲提取、角色声明管理、
媒体素材浏览/导入与脚手架创建，复用 ``RenpySdkService`` 实现一键试玩与 Lint。
"""

from __future__ import annotations

import json
import keyword
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Literal

MAX_SCRIPT_BYTES = 2 * 1024 * 1024
MAX_ASSET_BYTES = 50 * 1024 * 1024
MAX_ASSETS_PER_BUCKET = 500

SKIP_DIRS = frozenset({"tl", "cache", "saves", "__pycache__", ".git"})

ASSET_EXTENSIONS: dict[str, frozenset[str]] = {
    "images": frozenset({".png", ".jpg", ".jpeg", ".webp", ".avif", ".gif"}),
    "audio": frozenset({".ogg", ".mp3", ".wav", ".opus", ".flac"}),
    "fonts": frozenset({".ttf", ".otf", ".ttc", ".woff", ".woff2"}),
}

_RESERVED_RENPY_IDS = frozenset({
    "label", "jump", "call", "menu", "scene", "show", "hide", "with", "at",
    "define", "default", "init", "python", "screen", "style", "transform",
    "image", "play", "stop", "queue", "pause", "return", "translate", "old", "new",
    "narrator", "centered", "extend", "config", "gui", "build", "renpy",
})

_RE_LABEL = re.compile(r"^[ \t]*label[ \t]+([A-Za-z_][A-Za-z0-9_.]*)\b(?:\([^)]*\))?[ \t]*:")
_RE_CHARACTER_DEFINE = re.compile(
    r"^[ \t]*define[ \t]+(?:\d+[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)[ \t]*=[ \t]*Character\((.*)\)[ \t]*$"
)
_RE_CHAR_NAME = re.compile(r"""^\s*(?:_\(\s*)?(["'])(.*?)\1""")
_RE_CHAR_COLOR = re.compile(r"""\bcolor\s*=\s*(["'])(#[0-9a-fA-F]{3,8})\1""")
_RE_CHAR_IMAGE = re.compile(r"""\bimage\s*=\s*(["'])([^"']+)\1""")
_RE_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
_RE_SAFE_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_RE_SAFE_IMAGE_TAG = re.compile(r"^[A-Za-z0-9_ -]{1,64}$")

_PRIORITY_SCRIPTS = {
    "script.rpy": 0,
    "characters.rpy": 1,
    "options.rpy": 2,
    "gui.rpy": 3,
    "gui_renpybox.rpy": 4,
    "screens.rpy": 5,
}


class StudioPathError(ValueError):
    """非法或越界的工作台路径错误。"""


class StudioConflictError(RuntimeError):
    """写入冲突（文件已存在或磁盘版本已变更）。"""


def _ensure_game_dir(game_dir: str | Path) -> Path:
    root = Path(game_dir).expanduser().resolve()
    if not root.is_dir():
        raise StudioPathError(f"game 目录不存在: {root}")
    return root


def _has_symlink_component(root: Path, target: Path) -> bool:
    """检查从 root 到 target 的每一层是否存在符号链接，防止软链逃逸。"""
    current = root
    try:
        rel_parts = target.relative_to(root).parts
    except ValueError:
        return True
    for part in rel_parts:
        current = current / part
        if current.is_symlink():
            return True
    return False


def resolve_safe_game_path(
    game_dir: str | Path,
    relative_path: str,
    *,
    allow_tl: bool = False,
) -> tuple[Path, str]:
    """将相对 ``game/`` 的路径安全解析到沙箱内，返回 ``(abs_path, posix_rel)``。"""
    root = _ensure_game_dir(game_dir)
    raw = str(relative_path or "").strip().replace("\\", "/")
    if not raw or "\x00" in raw:
        raise StudioPathError("路径不能为空")
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise StudioPathError("只允许使用相对 game/ 的路径")

    parts = [part for part in raw.split("/") if part and part != "."]
    if not parts or any(part == ".." for part in parts):
        raise StudioPathError("路径不允许包含上级目录跳转")

    first = parts[0].casefold()
    blocked = {"cache", "saves", "__pycache__", ".git"}
    if not allow_tl:
        blocked.add("tl")
    if first in blocked:
        raise StudioPathError(f"不允许直接操作受保护目录: {parts[0]}")

    lexical = root.joinpath(*parts)
    if _has_symlink_component(root, lexical):
        raise StudioPathError("拒绝访问符号链接路径")
    resolved = lexical.resolve()
    try:
        rel = resolved.relative_to(root)
    except ValueError as exc:
        raise StudioPathError("目标路径越出 game 目录") from exc
    return resolved, rel.as_posix()


def parse_script_labels(content: str) -> list[dict[str, Any]]:
    """提取 ``.rpy`` 文本中的 ``label`` 及其 1-based 行号。"""
    labels: list[dict[str, Any]] = []
    for line_no, line in enumerate(content.splitlines(), 1):
        match = _RE_LABEL.match(line)
        if match:
            labels.append({"id": match.group(1), "line": line_no})
    return labels


def parse_characters_in_text(content: str, relative_path: str) -> list[dict[str, Any]]:
    """从单个 ``.rpy`` 文本解析 ``define x = Character(...)`` 声明。"""
    found: list[dict[str, Any]] = []
    for line_no, line in enumerate(content.splitlines(), 1):
        match = _RE_CHARACTER_DEFINE.match(line)
        if not match:
            continue
        var_name = match.group(1)
        args_text = match.group(2)
        name_match = _RE_CHAR_NAME.match(args_text)
        display_name = name_match.group(2) if name_match else var_name
        color_match = _RE_CHAR_COLOR.search(args_text)
        image_match = _RE_CHAR_IMAGE.search(args_text)
        found.append({
            "var": var_name,
            "name": display_name,
            "color": color_match.group(2) if color_match else "",
            "image": image_match.group(2) if image_match else "",
            "file": relative_path,
            "line": line_no,
        })
    return found


def _atomic_write_text(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".renpybox-studio-", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _sanitize_asset_filename(name: str, expected_ext: str) -> str:
    stem = Path(name).stem.strip()
    cleaned = re.sub(r"[^A-Za-z0-9_\u4e00-\u9fff -]+", "_", stem).strip(" ._")
    if not cleaned:
        cleaned = "asset"
    return f"{cleaned}{expected_ext.lower()}"


def _image_tag_from_rel(rel_posix: str) -> str:
    stem = Path(rel_posix).stem.strip().lower()
    return re.sub(r"\s+", " ", stem)


class StudioService:
    """Ren'Py 游戏创作工作台后端服务。"""

    @classmethod
    def list_scripts(cls, game_dir: str | Path) -> list[dict[str, Any]]:
        """列出 ``game/`` 下所有可编辑源码 ``.rpy`` 及其 label 大纲。"""
        root = _ensure_game_dir(game_dir)
        scripts: list[dict[str, Any]] = []
        for dirpath, dirnames, filenames in os.walk(root, topdown=True):
            dirnames[:] = sorted(
                d for d in dirnames
                if d.casefold() not in SKIP_DIRS and not (Path(dirpath) / d).is_symlink()
            )
            for fname in sorted(filenames):
                if not fname.casefold().endswith(".rpy"):
                    continue
                full = Path(dirpath) / fname
                if full.is_symlink() or not full.is_file():
                    continue
                try:
                    stat = full.stat()
                    rel = full.relative_to(root).as_posix()
                except OSError:
                    continue
                labels: list[dict[str, Any]] = []
                line_count = 0
                if stat.st_size <= MAX_SCRIPT_BYTES:
                    try:
                        text = full.read_text(encoding="utf-8-sig", errors="replace")
                        line_count = len(text.splitlines())
                        labels = parse_script_labels(text)
                    except OSError:
                        pass
                scripts.append({
                    "path": rel,
                    "name": fname,
                    "size": stat.st_size,
                    "mtime": stat.st_mtime,
                    "line_count": line_count,
                    "labels": labels,
                })

        scripts.sort(
            key=lambda item: (
                _PRIORITY_SCRIPTS.get(item["path"].casefold(), 100),
                item["path"].casefold(),
            )
        )
        return scripts

    @classmethod
    def list_characters(cls, game_dir: str | Path) -> list[dict[str, Any]]:
        """汇总工程源码中的角色定义（按首次出现顺序去重）。"""
        root = _ensure_game_dir(game_dir)
        results: list[dict[str, Any]] = []
        seen: set[str] = set()
        for script in cls.list_scripts(root):
            full = root / script["path"]
            if script["size"] > MAX_SCRIPT_BYTES:
                continue
            try:
                text = full.read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                continue
            for item in parse_characters_in_text(text, script["path"]):
                key = item["var"]
                if key in seen:
                    continue
                seen.add(key)
                results.append(item)
        return results

    @classmethod
    def list_assets(cls, game_dir: str | Path) -> dict[str, list[dict[str, Any]]]:
        """扫描 ``game/images``、``game/audio``、``game/fonts`` 媒体资源。"""
        root = _ensure_game_dir(game_dir)
        buckets: dict[str, list[dict[str, Any]]] = {"images": [], "audio": [], "fonts": []}
        for category, allowed_exts in ASSET_EXTENSIONS.items():
            folder = root / category
            if not folder.is_dir() or folder.is_symlink():
                continue
            items: list[dict[str, Any]] = []
            for dirpath, dirnames, filenames in os.walk(folder, topdown=True):
                dirnames[:] = sorted(
                    d for d in dirnames
                    if d.casefold() not in SKIP_DIRS and not (Path(dirpath) / d).is_symlink()
                )
                for fname in sorted(filenames):
                    ext = Path(fname).suffix.casefold()
                    if ext not in allowed_exts:
                        continue
                    full = Path(dirpath) / fname
                    if full.is_symlink() or not full.is_file():
                        continue
                    try:
                        rel = full.relative_to(root).as_posix()
                        size = full.stat().st_size
                    except OSError:
                        continue
                    entry: dict[str, Any] = {
                        "path": rel,
                        "name": fname,
                        "size": size,
                        "ext": ext,
                    }
                    if category == "images":
                        entry["tag"] = _image_tag_from_rel(rel)
                    items.append(entry)
                    if len(items) >= MAX_ASSETS_PER_BUCKET:
                        break
                if len(items) >= MAX_ASSETS_PER_BUCKET:
                    break
            buckets[category] = items
        return buckets

    @classmethod
    def read_script(cls, game_dir: str | Path, relative_path: str) -> dict[str, Any]:
        """读取单个源码 ``.rpy`` 文件。"""
        target, rel = resolve_safe_game_path(game_dir, relative_path)
        if target.suffix.casefold() != ".rpy":
            raise StudioPathError("仅支持读取 .rpy 脚本文件")
        if not target.is_file():
            raise FileNotFoundError(f"脚本不存在: {rel}")
        stat = target.stat()
        if stat.st_size > MAX_SCRIPT_BYTES:
            raise StudioPathError("脚本文件超过 2MB 编辑上限")
        content = target.read_text(encoding="utf-8-sig", errors="replace")
        return {
            "path": rel,
            "content": content,
            "mtime": stat.st_mtime,
            "line_count": len(content.splitlines()),
            "labels": parse_script_labels(content),
        }

    @classmethod
    def save_script(
        cls,
        game_dir: str | Path,
        relative_path: str,
        content: str,
        *,
        expected_mtime: float | None = None,
    ) -> dict[str, Any]:
        """原子保存单个 ``.rpy`` 源码文件，支持可选 mtime 乐观锁防覆盖。"""
        target, rel = resolve_safe_game_path(game_dir, relative_path)
        if target.suffix.casefold() != ".rpy":
            raise StudioPathError("仅支持保存 .rpy 脚本文件")
        if not isinstance(content, str):
            raise StudioPathError("脚本内容必须为字符串")
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_SCRIPT_BYTES:
            raise StudioPathError("脚本内容超过 2MB 限制")

        if expected_mtime is not None and target.is_file():
            actual_mtime = target.stat().st_mtime
            if abs(actual_mtime - float(expected_mtime)) > 0.05:
                raise StudioConflictError(f"文件 {rel} 在磁盘上已被其它程序修改，请重新加载后再保存")

        _atomic_write_text(target, content)
        stat = target.stat()
        return {
            "ok": True,
            "path": rel,
            "mtime": stat.st_mtime,
            "line_count": len(content.splitlines()),
            "labels": parse_script_labels(content),
        }

    @classmethod
    def create_script(
        cls,
        game_dir: str | Path,
        relative_path: str,
        *,
        template: Literal["chapter", "characters", "blank"] = "chapter",
        label_name: str = "",
    ) -> dict[str, Any]:
        """新建源码 ``.rpy`` 脚本（拒绝覆盖已有文件）。"""
        raw = str(relative_path or "").strip()
        if raw and not raw.casefold().endswith(".rpy"):
            raw = f"{raw}.rpy"
        target, rel = resolve_safe_game_path(game_dir, raw)
        if target.exists():
            raise StudioConflictError(f"脚本已存在: {rel}")

        if template == "characters":
            content = (
                "# 角色定义文件（由 RenpyBox 创作工作台生成）\n"
                'define protagonist = Character("主角", color="#6ea8fe")\n'
            )
        elif template == "blank":
            content = "# 新建 Ren'Py 脚本\n"
        else:
            slug = re.sub(r"[^A-Za-z0-9_]+", "_", (label_name or Path(rel).stem)).strip("_")
            if not slug or slug[0].isdigit():
                slug = f"scene_{slug or 'new'}"
            content = (
                f"# 章节脚本：{rel}\n\n"
                f"label {slug}:\n"
                '    "在这里编写你的剧情对白。"\n'
                "    return\n"
            )

        _atomic_write_text(target, content)
        stat = target.stat()
        return {
            "ok": True,
            "path": rel,
            "content": content,
            "mtime": stat.st_mtime,
            "line_count": len(content.splitlines()),
            "labels": parse_script_labels(content),
        }

    @classmethod
    def delete_script(cls, game_dir: str | Path, relative_path: str) -> dict[str, Any]:
        """删除非核心源码 ``.rpy`` 文件（保护 ``script.rpy`` 与 ``options.rpy``）。"""
        target, rel = resolve_safe_game_path(game_dir, relative_path)
        if target.suffix.casefold() != ".rpy":
            raise StudioPathError("仅支持删除 .rpy 脚本文件")
        if rel.casefold() in {"script.rpy", "options.rpy"}:
            raise StudioPathError(f"受保护的核心脚本不可删除: {rel}")
        if not target.is_file():
            raise FileNotFoundError(f"脚本不存在: {rel}")
        target.unlink()
        return {"ok": True, "deleted": rel}

    @classmethod
    def upsert_character(
        cls,
        game_dir: str | Path,
        *,
        var_name: str,
        display_name: str,
        color: str = "#6ea8fe",
        image_tag: str = "",
        file_path: str = "characters.rpy",
    ) -> dict[str, Any]:
        """在指定脚本（默认 ``game/characters.rpy``）新增或更新一条 ``Character`` 声明。"""
        clean_var = str(var_name or "").strip()
        if (
            not _RE_SAFE_IDENT.match(clean_var)
            or keyword.iskeyword(clean_var)
            or clean_var.casefold() in _RESERVED_RENPY_IDS
        ):
            raise StudioPathError(f"非法的角色变量名（需为合法标识符且不能为保留字）: {clean_var!r}")

        clean_name = str(display_name or "").strip()
        if not clean_name:
            raise StudioPathError("角色显示名称不能为空")

        clean_color = str(color or "#6ea8fe").strip()
        if not _RE_HEX_COLOR.match(clean_color):
            raise StudioPathError("角色名称颜色必须为 #RRGGBB 格式")

        clean_image = str(image_tag or "").strip()
        if clean_image and not _RE_SAFE_IMAGE_TAG.match(clean_image):
            raise StudioPathError(f"非法的立绘 image tag: {clean_image!r}")

        target, rel = resolve_safe_game_path(game_dir, file_path or "characters.rpy")
        if target.suffix.casefold() != ".rpy":
            raise StudioPathError("角色文件必须为 .rpy 后缀")

        args_parts = [json.dumps(clean_name, ensure_ascii=False), f'color={json.dumps(clean_color)}']
        if clean_image:
            args_parts.append(f"image={json.dumps(clean_image, ensure_ascii=False)}")
        new_line = f"define {clean_var} = Character({', '.join(args_parts)})"

        if target.is_file():
            existing = target.read_text(encoding="utf-8-sig", errors="replace")
            lines = existing.splitlines()
        else:
            lines = ["# 角色定义文件（由 RenpyBox 创作工作台维护）"]

        replaced = False
        pattern = re.compile(rf"^[ \t]*define[ \t]+(?:\d+[ \t]+)?{re.escape(clean_var)}[ \t]*=[ \t]*Character\(")
        for idx, line in enumerate(lines):
            if pattern.match(line):
                lines[idx] = new_line
                replaced = True
                break
        if not replaced:
            lines.append(new_line)

        updated_text = "\n".join(lines).rstrip("\n") + "\n"
        _atomic_write_text(target, updated_text)
        return {
            "ok": True,
            "updated": replaced,
            "file": rel,
            "line_text": new_line,
            "character": {
                "var": clean_var,
                "name": clean_name,
                "color": clean_color,
                "image": clean_image,
                "file": rel,
            },
        }

    @classmethod
    def import_asset(
        cls,
        game_dir: str | Path,
        *,
        source_path: str | Path,
        category: Literal["images", "audio", "fonts"],
        target_name: str = "",
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """将本机图片/音频/字体文件安全复制到 ``game/<category>/``。"""
        if category not in ASSET_EXTENSIONS:
            raise StudioPathError(f"不支持的素材分类: {category}")
        src = Path(str(source_path or "").strip()).expanduser().resolve()
        if not src.is_file():
            raise FileNotFoundError(f"源文件不存在: {src}")
        ext = src.suffix.casefold()
        if ext not in ASSET_EXTENSIONS[category]:
            raise StudioPathError(f"不支持的 {category} 文件类型: {ext}")
        if src.stat().st_size > MAX_ASSET_BYTES:
            raise StudioPathError("单个素材文件不能超过 50MB")

        filename = _sanitize_asset_filename(target_name or src.name, ext)
        dest, rel = resolve_safe_game_path(game_dir, f"{category}/{filename}")
        if dest.exists() and not overwrite:
            raise StudioConflictError(f"素材已存在: {rel}")

        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)

        result: dict[str, Any] = {
            "ok": True,
            "category": category,
            "path": rel,
            "name": dest.name,
            "size": dest.stat().st_size,
            "ext": ext,
        }
        if category == "images":
            tag = _image_tag_from_rel(rel)
            result["tag"] = tag
            result["snippet"] = (
                f"scene {tag} with fade" if tag.startswith("bg") else f"show {tag} at center"
            )
        elif category == "audio":
            result["snippet"] = f'play music {json.dumps(rel, ensure_ascii=False)} fadein 1.0'
        else:
            result["snippet"] = f'define gui.text_font = {json.dumps(rel, ensure_ascii=False)}'
        return result

    @classmethod
    def build_blueprint(cls, game_dir: str | Path) -> dict[str, Any]:
        """扫描创作工程源码，生成用于可视化剧情蓝图画布的节点与分支连线。"""
        root = _ensure_game_dir(game_dir)
        scripts = cls.list_scripts(root)
        assets = cls.list_assets(root)
        images = assets.get("images", [])

        # 收集显式 `image bg room = "images/bg/room.png"` 声明，补齐按文件名无法匹配的场景图
        re_image_def = re.compile(
            r"""^[ \t]*image[ \t]+([A-Za-z0-9_ -]+?)[ \t]*=[ \t]*["']([^"']+)["']"""
        )
        explicit_images: dict[str, str] = {}
        image_by_path = {str(img.get("path") or "").casefold(): str(img.get("path") or "") for img in images}
        for script in scripts:
            if script["size"] > MAX_SCRIPT_BYTES:
                continue
            try:
                script_text = (root / script["path"]).read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                continue
            for line in script_text.splitlines():
                im = re_image_def.match(line)
                if not im:
                    continue
                def_tag = re.sub(r"[\s_-]+", " ", im.group(1).strip().lower())
                def_raw = im.group(2).strip().replace("\\", "/").lstrip("/")
                if not def_tag or not def_raw:
                    continue
                matched_path = image_by_path.get(def_raw.casefold())
                if not matched_path:
                    try:
                        cand, rel_path = resolve_safe_game_path(root, def_raw)
                        if cand.is_file() and cand.suffix.casefold() in ASSET_EXTENSIONS["images"]:
                            matched_path = rel_path
                    except StudioPathError:
                        matched_path = None
                if matched_path:
                    explicit_images.setdefault(def_tag, matched_path)

        def _match_image(tag: str) -> str:
            norm = re.sub(r"[\s_-]+", " ", tag.strip().lower())
            if not norm:
                return ""
            if norm in explicit_images:
                return explicit_images[norm]
            for img in images:
                itag = re.sub(r"[\s_-]+", " ", str(img.get("tag") or "").strip().lower())
                if itag == norm:
                    return str(img.get("path") or "")
            # 兼容 game/images/bg/room.png 这类子目录命名的素材
            for img in images:
                rel_no_ext = str(img.get("path") or "")
                if rel_no_ext.lower().startswith("images/"):
                    rel_no_ext = rel_no_ext[len("images/"):]
                rel_no_ext = str(Path(rel_no_ext).with_suffix("").as_posix())
                rtag = re.sub(r"[/\s_-]+", " ", rel_no_ext.strip().lower())
                if rtag == norm:
                    return str(img.get("path") or "")
            first = norm.split(" ")[0]
            if first in explicit_images:
                return explicit_images[first]
            for def_tag, def_path in explicit_images.items():
                if def_tag.startswith(f"{first} "):
                    return def_path
            for img in images:
                itag = re.sub(r"[\s_-]+", " ", str(img.get("tag") or "").strip().lower())
                if itag == first or itag.startswith(f"{first} "):
                    return str(img.get("path") or "")
            return ""

        re_scene = re.compile(r"^[ \t]*scene[ \t]+(.+?)(?:[ \t]+with\b.*)?[ \t]*:?[ \t]*$")
        re_jump = re.compile(r"^[ \t]*jump[ \t]+([A-Za-z_][A-Za-z0-9_.]*)\b")
        re_call = re.compile(r"^[ \t]*call[ \t]+([A-Za-z_][A-Za-z0-9_.]*)\b")
        re_menu = re.compile(r"^([ \t]*)menu(?:\s+[A-Za-z0-9_]+)?[ \t]*:")
        re_choice = re.compile(r"""^([ \t]*)["']((?:\\.|[^"'\\])*)["'](?:\s+if\b[^:]*)?[ \t]*:""")
        re_return = re.compile(r"^[ \t]*return\b")
        re_say_speaker = re.compile(r"""^[ \t]*([A-Za-z_][A-Za-z0-9_]*)[ \t]+"((?:\\.|[^"\\])*)"$""")
        re_say_narrator = re.compile(r"""^[ \t]*"((?:\\.|[^"\\])*)"$""")
        non_say = {
            "label", "jump", "call", "return", "menu", "scene", "show", "hide",
            "play", "stop", "queue", "pause", "with", "if", "elif", "else",
            "pass", "define", "default", "init", "python", "screen", "image",
        }

        nodes: list[dict[str, Any]] = []
        raw_edges: list[dict[str, Any]] = []

        for script in scripts:
            rel = script["path"]
            if script["size"] > MAX_SCRIPT_BYTES:
                continue
            full = root / rel
            try:
                content = full.read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                continue
            lines = content.splitlines()
            label_entries = parse_script_labels(content)
            for idx, entry in enumerate(label_entries):
                label_id = entry["id"]
                start_line = entry["line"]
                end_line = (
                    label_entries[idx + 1]["line"] - 1
                    if idx + 1 < len(label_entries)
                    else len(lines)
                )
                bg_tag = ""
                bg_image = ""
                first_text = ""
                first_speaker = ""
                dialogue_count = 0
                choice_count = 0
                has_return = False
                menu_indent: int | None = None
                choice_indent: int | None = None
                active_choice_label = ""
                active_choice_indent: int | None = None
                seen_edge_keys: set[tuple[str, str, str]] = set()

                for line_no in range(start_line + 1, end_line + 1):
                    raw_line = lines[line_no - 1]
                    trimmed = raw_line.strip()
                    if not trimmed or trimmed.startswith("#"):
                        continue
                    indent = len(raw_line) - len(raw_line.lstrip(" \t"))

                    if menu_indent is not None and indent <= menu_indent:
                        menu_indent = None
                        choice_indent = None
                        active_choice_label = ""
                        active_choice_indent = None
                    elif active_choice_indent is not None and indent <= active_choice_indent:
                        active_choice_label = ""
                        active_choice_indent = None

                    if re_menu.match(raw_line):
                        menu_indent = indent
                        choice_indent = None
                        continue

                    if menu_indent is not None:
                        cm = re_choice.match(raw_line)
                        if cm:
                            c_ind = len(cm.group(1))
                            if choice_indent is None:
                                choice_indent = c_ind
                            if c_ind == choice_indent:
                                active_choice_label = cm.group(2).replace('\\"', '"')
                                active_choice_indent = c_ind
                                choice_count += 1
                                continue

                    sm = re_scene.match(raw_line)
                    if sm and not bg_tag:
                        raw_clause = sm.group(1)
                        bg_tag = re.split(r"\s+(?:at|as|behind|onlayer|zorder|with)\b", raw_clause, maxsplit=1)[0].strip()
                        bg_image = _match_image(bg_tag)
                        continue

                    jm = re_jump.match(raw_line)
                    if jm:
                        target = jm.group(1)
                        ek = (label_id, target, active_choice_label)
                        if ek not in seen_edge_keys:
                            seen_edge_keys.add(ek)
                            raw_edges.append({
                                "from": label_id,
                                "to": target,
                                "kind": "choice" if active_choice_label else "jump",
                                "label": active_choice_label,
                            })
                        continue

                    clm = re_call.match(raw_line)
                    if clm:
                        target = clm.group(1)
                        ek = (label_id, target, active_choice_label)
                        if ek not in seen_edge_keys:
                            seen_edge_keys.add(ek)
                            raw_edges.append({
                                "from": label_id,
                                "to": target,
                                "kind": "call",
                                "label": active_choice_label,
                            })
                        continue

                    if re_return.match(raw_line):
                        has_return = True
                        continue

                    sp = re_say_speaker.match(raw_line.rstrip())
                    if sp and sp.group(1).lower() not in non_say:
                        dialogue_count += 1
                        if not first_text:
                            first_speaker = sp.group(1)
                            first_text = sp.group(2).replace('\\"', '"')
                        continue

                    ns = re_say_narrator.match(raw_line.rstrip())
                    if ns:
                        dialogue_count += 1
                        if not first_text:
                            first_text = ns.group(1).replace('\\"', '"')

                nodes.append({
                    "id": label_id,
                    "file": rel,
                    "line": start_line,
                    "end_line": end_line,
                    "background_tag": bg_tag,
                    "background_image": bg_image,
                    "preview_speaker": first_speaker,
                    "preview_text": first_text[:80],
                    "dialogue_count": dialogue_count,
                    "choice_count": choice_count,
                    "has_return": has_return,
                    "is_entry": label_id == "start",
                    "is_orphan": False,
                })

        node_ids = {n["id"] for n in nodes}
        valid_edges = [e for e in raw_edges if e["to"] in node_ids]
        incoming = {e["to"] for e in valid_edges}
        for node in nodes:
            node["is_orphan"] = node["id"] != "start" and node["id"] not in incoming

        return {
            "nodes": nodes,
            "edges": valid_edges,
            "stats": {
                "node_count": len(nodes),
                "edge_count": len(valid_edges),
                "orphan_count": sum(1 for n in nodes if n["is_orphan"]),
                "ending_count": sum(1 for n in nodes if n["has_return"]),
            },
        }

