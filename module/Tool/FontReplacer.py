"""
Ren'Py 字体替换工具
替换游戏中的字体引用，生成翻译语言的 GUI 字体
"""

import io
import json
import os
import re
import secrets
import shutil
import stat
import time
from typing import Callable, List, Tuple, Optional, Dict
from pathlib import Path

from base.LogManager import LogManager
from base.PathHelper import get_resource_path
from module.File.AtomicWrite import atomic_write_text


class FontReplacer:
    """字体替换器"""

    FONT_SUFFIXES = (".ttf", ".otf", ".ttc", ".otc")
    BACKUP_DIR_NAME = "fonts_backup"
    MAX_BACKUPS = 3  # 保留的最大备份数量
    INLINE_FONT_TAG_PATTERN = re.compile(
        r'(?<!\{)\{font[ \t]*=[ \t]*(?:"([^"\r\n]+)"|\'([^\'\r\n]+)\'|([^}\r\n]+?))[ \t]*\}'
    )
    _SCRIPT_TOKEN = re.compile(
        r'''\#[^\n]*|\bFontGroup\s*\(|[()\[\]]|'''
        r'''"""(?:\\.|(?!""")[^\\])*"""|'''
        r"'''(?:\\.|(?!''')[^\\])*'''|"
        r'''"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*' ''',
        re.DOTALL | re.VERBOSE,
    )
    _FONT_PREFIX = re.compile(
        r'''(?:\b\w*font(?:_name)?|\[\s*["']font(?:_name)?["']\s*\])\s*=\s*\Z'''
        r'''|(?<![\w.])font(?:_name)?[ \t]+\Z''',
        re.IGNORECASE,
    )
    _SOURCE_SCRIPT_SUFFIXES = {".rpy", ".rpym"}
    _COMPILED_SCRIPT_SUFFIXES = {".rpyc", ".rpymc"}

    def __init__(self):
        self.logger = LogManager.get()
        # 模板文件路径
        self.template_path = self._get_template_path()

    def _get_template_path(self) -> str:
        """获取字体样式模板路径"""
        # 尝试多个可能的位置
        candidates = [
            get_resource_path("resource", "templates", "font_style_template.txt"),
            get_resource_path("dist", "font_style_template.txt"),
            get_resource_path("font_style_template.txt"),
        ]
        for path in candidates:
            if os.path.isfile(path):
                return os.path.abspath(path)
        return candidates[0]  # 默认返回第一个

    def _resolve_game_dir(self, game_dir: str) -> Path:
        """解析并返回实际的 game 目录路径（允许传入项目根目录或直接传入 game 目录）。

        如果传入的是项目根目录（包含 game 子目录），函数会返回 project_root/game。
        如果传入的路径本身就是 game 目录，会直接返回该路径。
        否则，按原样返回 Path(game_dir)。
        """
        try:
            p = Path(game_dir)
            if p.is_file():
                p = p.parent

            # 如果已经是 game 目录
            if p.name.lower() == "game" and p.is_dir():
                return p

            # 如果有 game 子目录
            candidate = p / "game"
            if candidate.exists() and candidate.is_dir():
                return candidate

            # 在父路径中寻找 game 目录
            for parent in p.parents:
                cand = parent / "game"
                if cand.exists() and cand.is_dir():
                    return cand

            # 未找到，返回传入路径（可能是 game 目录的别名）
            return p
        except Exception:
            return Path(game_dir)

    def _normalize_font_reference(self, font_ref: str) -> str:
        """规范化脚本中提取到的字体引用。"""
        normalized = font_ref.strip()
        if len(normalized) >= 2 and normalized[0] == normalized[-1] and normalized[0] in ('"', "'"):
            normalized = normalized[1:-1].strip()
        return normalized

    def _iter_game_files(
        self,
        base_path: Path,
        extensions: List[str],
        *,
        check_cancel: Optional[Callable[[], None]] = None,
    ) -> List[Path]:
        """单次遍历游戏目录；直接剪掉备份与链接子树，并响应取消。"""
        files: List[Path] = []
        suffixes = {extension.casefold() for extension in extensions}
        for directory, dirnames, filenames in os.walk(base_path, followlinks=False):
            if check_cancel:
                check_cancel()
            base = Path(directory)
            descend = []
            for name in dirnames:
                if check_cancel:
                    check_cancel()
                if name.casefold() == self.BACKUP_DIR_NAME.casefold():
                    continue
                try:
                    info = (base / name).lstat()
                except OSError:
                    continue
                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                    continue
                descend.append(name)
            dirnames[:] = descend
            for name in filenames:
                if check_cancel:
                    check_cancel()
                if Path(name).suffix.casefold() in suffixes:
                    files.append(base / name)
        return files

    def _iter_font_references(self, content: str):
        """扫描和写回共用同一组字体值区间，保留原有引号、注释与普通台词。"""
        groups = []
        for token in self._SCRIPT_TOKEN.finditer(content):
            literal = token.group()
            if literal.startswith("#"):
                continue
            if literal.endswith("(") or literal == "[":
                groups.append(literal)
                continue
            if literal in (")", "]"):
                if groups:
                    groups.pop()
                continue

            start, end = token.span()
            quote = literal[0]
            width = 3 if literal.startswith(quote * 3) else 1
            value = literal[width:-width]
            line_start = content.rfind("\n", 0, start) + 1
            prefix = content[line_start:start].rstrip()
            in_group = groups and groups[-1].startswith("FontGroup")
            # 字体文件也可能通过常量、列表或 FontGroup().add(...) 间接引用。
            indirect = value.casefold().endswith(self.FONT_SUFFIXES) and (
                prefix.endswith(("=", ".add(")) or (groups and groups[-1] == "[")
            )
            if value.strip() and (
                in_group or indirect or self._FONT_PREFIX.search(content, line_start, start)
            ):
                yield start + width, end - width, value, quote
                continue
            for tag in self.INLINE_FONT_TAG_PATTERN.finditer(value):
                left, right = tag.span(tag.lastindex)
                yield start + width + left, start + width + right, value[left:right], quote

    def _extract_font_references(self, content: str) -> List[str]:
        return [
            self._normalize_font_reference(value)
            for _, _, value, _ in self._iter_font_references(content)
        ]

    def _replace_font_references(
        self,
        content: str,
        original_font: str,
        target_font: str,
    ) -> Tuple[str, int]:
        """仅修改扫描到的字体值，匹配规则与备份和去重保持一致。"""
        original = self._normalize_font_reference(original_font).replace("\\", "/").casefold()
        output = []
        cursor = 0
        count = 0
        for start, end, value, quote in self._iter_font_references(content):
            if self._normalize_font_reference(value).replace("\\", "/").casefold() != original:
                continue
            output.append(content[cursor:start])
            output.append(target_font.replace(quote, "\\" + quote))
            cursor = end
            count += 1
        output.append(content[cursor:])
        return "".join(output), count

    # ========== 备份与恢复功能 ==========

    # Ren'Py 可加载的脚本扩展名；备份时一律加 .bak，避免备份树被执行
    _BACKUP_SCRIPT_SUFFIXES = {".rpy", ".rpym", ".rpyc", ".rpymc"}

    @classmethod
    def _backup_storage_rel(cls, rel_path: str) -> str:
        """脚本备份一开始就带 .bak，避免 Ren'Py 加载 fonts_backup 下的源码/编译脚本。"""
        suffix = Path(rel_path).suffix.lower()
        if suffix in cls._BACKUP_SCRIPT_SUFFIXES:
            return f"{rel_path}.bak"
        return rel_path

    def _unique_backup_dir(self, backup_root: Path, prefix: str = "backup") -> tuple[Path, str]:
        """生成唯一备份目录名，避免同一秒多次操作互相覆盖。"""
        stamp = time.strftime("%Y%m%d_%H%M%S")
        name = f"{prefix}_{stamp}"
        candidate = backup_root / name
        counter = 1
        while candidate.exists() or candidate.is_symlink():
            name = f"{prefix}_{stamp}_{counter}"
            candidate = backup_root / name
            counter += 1
        return candidate, name

    def create_backup(
        self,
        game_dir: str,
        source_font: str = None,
        original_fonts: List[str] = None,
    ) -> Tuple[bool, str, str]:
        """
        创建字体备份
        
        Args:
            game_dir: game 目录路径
            source_font: 替换源字体名（用于备份清单）
            
        Returns:
            (是否成功, 消息, 备份目录名)
        """
        backup_name = ""
        backup_dir: Optional[Path] = None
        try:
            game_path = self._resolve_game_dir(game_dir)
            backup_root = game_path / self.BACKUP_DIR_NAME
            backup_dir, backup_name = self._unique_backup_dir(backup_root, "backup")
            timestamp = backup_name.removeprefix("backup_")
            
            # 创建备份目录
            backup_dir.mkdir(parents=True, exist_ok=True)
            
            # 同时备份字体文件和即将修改的脚本，确保替换可恢复。
            files_to_backup = self.discover_font_files(game_path)
            original_keys = {
                self._normalize_font_reference(font).replace("\\", "/").casefold()
                for font in (original_fonts or [])
                if self._normalize_font_reference(font)
            }
            if original_keys:
                for script_path in self._iter_game_files(game_path, [".rpy", ".rpym"]):
                    try:
                        content = script_path.read_text(encoding="utf-8", errors="ignore")
                        references = {
                            self._normalize_font_reference(font).replace("\\", "/").casefold()
                            for font in self._extract_font_references(content)
                        }
                        if references.isdisjoint(original_keys):
                            continue
                        rel_path = str(script_path.relative_to(game_path)).replace("\\", "/")
                        files_to_backup.append((rel_path, str(script_path)))
                    except Exception as e:
                        # 探测读失败绝不能当「无待备份」继续；禁止随后复制字体/改源码
                        self.logger.error(f"检查待备份脚本失败 {script_path}: {e}")
                        return (
                            False,
                            f"检查待备份脚本失败 {script_path}: {e}；"
                            f"可恢复路径: {backup_dir}",
                            backup_name,
                        )

            deduplicated_files = {
                rel_path: abs_path
                for rel_path, abs_path in files_to_backup
            }
            if not deduplicated_files:
                self.logger.warning("未发现需要备份的字体或脚本")
                return True, "未发现需要备份的文件", ""
            
            # 备份字体文件；脚本一开始就以 .bak 落盘，防止被 Ren'Py 执行
            backed_up_files = []
            copy_errors: List[str] = []
            for rel_path, abs_path in deduplicated_files.items():
                try:
                    storage_rel = self._backup_storage_rel(rel_path)
                    dest = backup_dir / "original" / storage_rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(abs_path, dest)
                    backed_up_files.append({
                        "rel_path": rel_path,
                        "storage_rel": storage_rel,
                        "original_path": abs_path,
                        "backup_path": str(dest),
                        "size": os.path.getsize(abs_path),
                    })
                except Exception as e:
                    self.logger.warning(f"备份文件失败 {rel_path}: {e}")
                    copy_errors.append(f"{rel_path}: {e}")

            manifest_status = "failed" if copy_errors else "success"
            manifest = {
                "timestamp": timestamp,
                "source_font": source_font,
                "game_dir": str(game_path),
                "files": backed_up_files,
                "status": manifest_status,
                "errors": copy_errors,
                "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }

            manifest_path = backup_dir / "fonts_manifest.json"
            try:
                with open(manifest_path, "w", encoding="utf-8") as f:
                    json.dump(manifest, f, ensure_ascii=False, indent=2)
            except Exception as e:
                # .bak 已落盘：必须保留可恢复路径，绝不能丢 backup_name
                self.logger.error(f"写入备份清单失败（备份文件已保留）: {e}")
                return (
                    False,
                    f"备份清单写入失败，可恢复路径: {backup_dir}",
                    backup_name,
                )

            if copy_errors:
                self.logger.error(
                    f"字体备份不完整，已拒绝继续修改: {backup_dir} "
                    f"({len(backed_up_files)}/{len(deduplicated_files)}；可恢复路径保留)"
                )
                return (
                    False,
                    f"备份失败（{len(copy_errors)} 个文件），可恢复路径: {backup_dir}",
                    backup_name,
                )

            self.logger.info(f"字体替换备份完成: {backup_dir} ({len(backed_up_files)} 个文件)")

            # 仅完整成功时清理旧备份，避免误删可恢复副本
            self._cleanup_old_backups(backup_root)

            return True, f"备份完成，共 {len(backed_up_files)} 个文件", backup_name

        except Exception as e:
            self.logger.error(f"创建字体备份失败: {e}")
            if backup_name and backup_dir is not None:
                return False, f"{e}；可恢复路径: {backup_dir}", backup_name
            return False, str(e), ""
    def list_backups(self, game_dir: str) -> List[Dict]:
        """
        列出所有可用备份
        
        Args:
            game_dir: game 目录路径
            
        Returns:
            备份信息列表 [{timestamp, file_count, created_at}, ...]
        """
        backups = []
        try:
            game_path = self._resolve_game_dir(game_dir)
            backup_root = game_path / self.BACKUP_DIR_NAME
            if not backup_root.exists():
                return backups
            
            for backup_dir in sorted(backup_root.iterdir(), reverse=True):
                if not backup_dir.is_dir() or not backup_dir.name.startswith("backup_"):
                    continue
                
                manifest_path = backup_dir / "fonts_manifest.json"
                if manifest_path.exists():
                    try:
                        with open(manifest_path, "r", encoding="utf-8") as f:
                            manifest = json.load(f)
                        backups.append({
                            "name": backup_dir.name,
                            "timestamp": manifest.get("timestamp", ""),
                            "file_count": len(manifest.get("files", [])),
                            "created_at": manifest.get("created_at", ""),
                            "source_font": manifest.get("source_font", ""),
                        })
                    except Exception:
                        backups.append({
                            "name": backup_dir.name,
                            "timestamp": backup_dir.name.replace("backup_", ""),
                            "file_count": 0,
                            "created_at": "",
                            "source_font": "",
                        })
        except Exception as e:
            self.logger.error(f"列出备份失败: {e}")
        
        return backups

    def restore_backup(self, game_dir: str, backup_name: str) -> Tuple[bool, str]:
        """
        从备份恢复字体
        
        Args:
            game_dir: game 目录路径
            backup_name: 备份目录名 (如 "backup_20251210_100000")
            
        Returns:
            (是否成功, 消息)
        """
        try:
            game_path = self._resolve_game_dir(game_dir)
            backup_dir = game_path / self.BACKUP_DIR_NAME / backup_name
            
            if not backup_dir.exists():
                return False, f"备份目录不存在: {backup_name}"
            
            manifest_path = backup_dir / "fonts_manifest.json"
            if not manifest_path.exists():
                return False, "备份清单不存在"
            
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest = json.load(f)
            
            files = manifest.get("files", [])
            if not files:
                return False, "备份清单为空，无法恢复"
            restored_count = 0
            restore_errors: List[str] = []
            manifest_incomplete = (
                str(manifest.get("status") or "").lower() == "failed"
                or bool(manifest.get("errors"))
            )

            for file_info in files:
                rel_path = file_info.get("rel_path")
                if not rel_path:
                    restore_errors.append("清单项缺少 rel_path")
                    continue
                storage_rel = file_info.get("storage_rel") or self._backup_storage_rel(rel_path)
                backup_path = Path(file_info["backup_path"]) if file_info.get("backup_path") else backup_dir / "original" / storage_rel
                # 兼容旧清单：脚本曾按原扩展名落盘
                if not backup_path.exists():
                    legacy = backup_dir / "original" / rel_path
                    if legacy.exists():
                        backup_path = legacy
                target_path = game_path / rel_path

                if not backup_path.exists():
                    self.logger.warning(f"备份文件不存在: {backup_path}")
                    restore_errors.append(f"缺失: {rel_path}")
                    continue

                try:
                    target_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(backup_path, target_path)
                    restored_count += 1
                except Exception as e:
                    self.logger.warning(f"恢复文件失败 {rel_path}: {e}")
                    restore_errors.append(f"{rel_path}: {e}")

            self.logger.info(f"字体恢复完成: {restored_count}/{len(files)} 个文件")
            # 备份本身不完整或恢复有失败：可恢复可用部分，但绝不能宣称完整恢复
            if restore_errors or manifest_incomplete:
                reason = restore_errors[0] if restore_errors else "备份清单标记为不完整"
                return (
                    False,
                    f"部分恢复（{restored_count}/{len(files)}）：{reason}；"
                    f"备份路径保留: {backup_dir}",
                )
            return True, f"恢复完成，共 {restored_count} 个文件"

        except Exception as e:
            self.logger.error(f"恢复备份失败: {e}")
            return False, str(e)

    def _cleanup_old_backups(self, backup_root: Path) -> None:
        """清理过期备份，只保留最近 MAX_BACKUPS 个"""
        try:
            if not backup_root.exists():
                return
            
            backup_dirs = sorted(
                [d for d in backup_root.iterdir() if d.is_dir() and d.name.startswith("backup_")],
                key=lambda x: x.name,
                reverse=True
            )
            
            # 删除超出数量的备份
            for old_backup in backup_dirs[self.MAX_BACKUPS:]:
                try:
                    shutil.rmtree(old_backup)
                    self.logger.info(f"清理旧备份: {old_backup.name}")
                except Exception as e:
                    self.logger.warning(f"清理旧备份失败 {old_backup}: {e}")
        except Exception as e:
            self.logger.warning(f"清理旧备份失败: {e}")

    def safe_replace_font(
        self,
        game_dir: str,
        source_font_path: str,
        original_fonts: List[str] = None,
        create_backup: bool = True,
    ) -> Tuple[bool, str, Dict]:
        """
        安全地替换字体（带备份功能）
        
        Args:
            game_dir: game 目录路径
            source_font_path: 新字体文件路径
            original_fonts: 要替换的原字体名列表（如果为空则替换所有）
            create_backup: 是否创建备份
            
        Returns:
            (是否成功, 消息, 详情 {backup_name, replaced_count, ...})
        """
        details: Dict = {
            "backup_name": "",
            "replaced_files": 0,
            "replaced_count": 0,
            "failed_files": [],
            "font_copied": False,
            "font_created": False,
            "font_dest": "",
            "scripts_written": False,
            "partial": False,
            "font_residue": "",
        }
        
        try:
            # 1. 创建备份（解析 game 目录）
            game_path = self._resolve_game_dir(game_dir)
            raw_fonts = original_fonts or self.scan_fonts(str(game_path))
            target_key = self._normalize_font_reference(
                f"fonts/{Path(source_font_path).name}"
            ).replace("\\", "/").casefold()
            fonts_to_replace = []
            seen_fonts = set()
            for font in raw_fonts:
                key = self._normalize_font_reference(font).replace("\\", "/").casefold()
                if not key or key == target_key or key in seen_fonts:
                    continue
                seen_fonts.add(key)
                fonts_to_replace.append(font)

            if not fonts_to_replace:
                return True, "没有需要替换的字体引用", details

            if create_backup:
                success, msg, backup_name = self.create_backup(
                    str(game_path),
                    source_font_path,
                    fonts_to_replace,
                )
                details["backup_name"] = backup_name or ""
                if not success:
                    # 不完整备份也带上可恢复路径，且绝不继续改源码
                    return False, f"备份失败: {msg}", details

            # 2. 复制新字体到 game/fonts（先记录是否新建，供失败清理）
            font_name = Path(source_font_path).name
            dest_probe = Path(game_path) / "fonts" / font_name
            existed_before = dest_probe.is_file()
            source_resolved = Path(source_font_path)
            already_in_place = False
            if existed_before:
                try:
                    already_in_place = source_resolved.resolve() == dest_probe.resolve()
                except OSError:
                    already_in_place = False
            dest_path = self.ensure_font_in_game(str(game_path), source_font_path, font_name)
            if not dest_path:
                return False, self._failure_after_backup(
                    "复制字体文件失败",
                    game_dir,
                    details,
                    create_backup=create_backup,
                ), details
            details["font_dest"] = dest_path
            if not already_in_place:
                details["font_copied"] = True
                details["font_created"] = not existed_before

            new_font_ref = f"fonts/{font_name}"

            # 3. 每个脚本只读取和写入一次，避免按字体数量重复扫描目录。
            total_files, total_replacements, failed_files = self.replace_fonts_in_folder(
                str(game_path),
                fonts_to_replace,
                new_font_ref,
                encoding="utf-8",
            )

            details["replaced_files"] = total_files
            details["replaced_count"] = total_replacements
            details["failed_files"] = list(failed_files)
            details["scripts_written"] = total_files > 0

            if failed_files:
                details["partial"] = True
                fail_msg = (
                    f"部分替换失败：成功 {total_files} 个文件/{total_replacements} 处，"
                    f"失败 {len(failed_files)} 个（{failed_files[0]}）"
                )
                self.logger.error(fail_msg)
                return False, self._failure_after_backup(
                    fail_msg,
                    game_dir,
                    details,
                    create_backup=create_backup,
                ), details

            self.logger.info(
                f"字体替换完成: {total_files} 个文件, {total_replacements} 处替换"
            )

            return True, f"替换完成，共 {total_replacements} 处", details

        except Exception as e:
            self.logger.error(f"安全替换字体失败: {e}")
            details["partial"] = bool(
                details.get("font_copied")
                or details.get("scripts_written")
                or details.get("replaced_files")
                or details.get("failed_files")
            )
            return False, self._failure_after_backup(
                str(e),
                game_dir,
                details,
                create_backup=create_backup,
            ), details

    def _remove_created_font(self, details: Dict) -> bool:
        """尝试移除本次新建的字体文件；成功返回 True，残留则写入 details。"""
        if not details.get("font_created"):
            return True
        font_dest = str(details.get("font_dest") or "")
        if not font_dest:
            return True
        path = Path(font_dest)
        if not path.is_file():
            return True
        try:
            path.unlink()
            details["font_copied"] = False
            details["font_created"] = False
            return True
        except Exception as e:
            self.logger.warning(f"清理新建字体失败 {font_dest}: {e}")
            details["font_residue"] = font_dest
            return False

    def _failure_after_backup(
        self,
        message: str,
        game_dir: str,
        details: Dict,
        *,
        create_backup: bool,
    ) -> str:
        """失败消息：仅在脚本与新建字体都回到原状时声明完整恢复。"""
        backup_name = str(details.get("backup_name") or "")
        restored = False
        restore_msg = ""
        if create_backup and backup_name:
            restored, restore_msg = self.restore_backup(game_dir, backup_name)
            details["restore_message"] = restore_msg
        else:
            details["restored"] = False

        # 恢复成功：去掉本次新建字体；无备份且尚未改脚本时也尽量撤回复制
        scripts_touched = bool(
            details.get("scripts_written")
            or int(details.get("replaced_files") or 0) > 0
        )
        should_drop_font = restored or (not scripts_touched and bool(details.get("font_created")))
        font_clean = True
        if should_drop_font:
            font_clean = self._remove_created_font(details)

        if restored and font_clean:
            details["restored"] = True
            details["partial"] = False
            return f"{message}；已从备份完整恢复：{restore_msg}"
        if restored and not font_clean:
            details["restored"] = False
            details["partial"] = True
            residue = details.get("font_residue") or details.get("font_dest") or ""
            return (
                f"{message}；脚本已从备份恢复，但新字体仍残留: {residue}；"
                f"备份路径: fonts_backup/{backup_name}"
            )
        details["restored"] = False
        if create_backup and backup_name:
            return (
                f"{message}；自动恢复未成功（{restore_msg}），"
                f"请手动从 fonts_backup/{backup_name} 恢复"
            )
        if details.get("font_residue") or (details.get("font_copied") and not font_clean):
            residue = details.get("font_residue") or details.get("font_dest") or ""
            return f"{message}；新字体可能残留: {residue}"
        return message

    def replace_in_file(
        self,
        file_path: str,
        original_font: str,
        target_font: str,
        encoding: str = "utf-8"
    ) -> Tuple[bool, int]:
        """
        在单个文件中替换字体

        Args:
            file_path: 文件路径
            original_font: 原字体名
            target_font: 目标字体名
            encoding: 文件编码

        Returns:
            (是否成功, 替换次数)
        """
        return self._replace_fonts_in_file(
            file_path,
            [original_font],
            target_font,
            encoding,
        )

    def _replace_fonts_in_file(
        self,
        file_path: str,
        original_fonts: List[str],
        target_font: str,
        encoding: str = "utf-8",
    ) -> Tuple[bool, int]:
        """一次性替换单个脚本中的多个字体引用。写回使用同目录临时文件替换，避免先 truncate。"""
        try:
            with open(file_path, "r", encoding=encoding, errors="ignore") as f:
                content = f.read()

            new_content = content
            total_replacements = 0
            for original_font in original_fonts:
                new_content, count = self._replace_font_references(
                    new_content,
                    original_font,
                    target_font,
                )
                total_replacements += count

            if total_replacements > 0:
                atomic_write_text(file_path, new_content, encoding=encoding)
                self.logger.info(f"替换字体: {file_path} ({total_replacements} 处)")

            return True, total_replacements

        except Exception as e:
            self.logger.error(f"替换字体失败 {file_path}: {e}")
            return False, 0

    def replace_in_folder(
        self,
        folder_path: str,
        original_font: str,
        target_font: str,
        encoding: str = "utf-8",
        file_extensions: List[str] = None
    ) -> Tuple[int, int]:
        """
        批量替换文件夹中的字体

        Args:
            folder_path: 文件夹路径
            original_font: 原字体名
            target_font: 目标字体名
            encoding: 文件编码
            file_extensions: 文件扩展名列表 (默认 [".rpy", ".rpym"])

        Returns:
            (成功文件数, 总替换次数)
        """
        if file_extensions is None:
            file_extensions = [".rpy", ".rpym"]

        success_count = 0
        total_replacements = 0

        base_dir = Path(self._resolve_game_dir(folder_path))
        for ext in file_extensions:
            files = self._iter_game_files(base_dir, [ext])
            self.logger.info(f"找到 {len(files)} 个 {ext} 文件")

            for file_path in files:
                success, count = self.replace_in_file(
                    str(file_path),
                    original_font,
                    target_font,
                    encoding
                )
                if success and count > 0:
                    success_count += 1
                    total_replacements += count

        self.logger.info(f"字体替换完成: {success_count} 个文件, {total_replacements} 处替换")
        return success_count, total_replacements

    def replace_fonts_in_folder(
        self,
        folder_path: str,
        original_fonts: List[str],
        target_font: str,
        encoding: str = "utf-8",
        file_extensions: List[str] = None,
    ) -> Tuple[int, int, List[str]]:
        """遍历目录一次并替换所有指定字体。

        Returns:
            (成功写入的文件数, 总替换次数, 失败文件相对路径列表)
        """
        if file_extensions is None:
            file_extensions = [".rpy", ".rpym"]

        success_count = 0
        total_replacements = 0
        failed_files: List[str] = []
        base_dir = Path(self._resolve_game_dir(folder_path))
        files = self._iter_game_files(base_dir, file_extensions)
        self.logger.info(f"找到 {len(files)} 个脚本文件")

        for file_path in files:
            success, count = self._replace_fonts_in_file(
                str(file_path),
                original_fonts,
                target_font,
                encoding,
            )
            if not success:
                try:
                    rel = str(file_path.relative_to(base_dir)).replace("\\", "/")
                except ValueError:
                    rel = str(file_path)
                failed_files.append(rel)
                continue
            if count > 0:
                success_count += 1
                total_replacements += count

        self.logger.info(
            f"字体替换完成: {success_count} 个文件, {total_replacements} 处替换"
            + (f", {len(failed_files)} 个失败" if failed_files else "")
        )
        return success_count, total_replacements, failed_files

    def scan_fonts(
        self, folder_path: str, *, check_cancel: Optional[Callable[[], None]] = None,
    ) -> List[str]:
        """只扫描 .rpy/.rpym 源码中的字体引用；目录遍历和文件处理均可取消。"""
        fonts = set()
        game_path = Path(self._resolve_game_dir(folder_path))
        script_files = self._iter_game_files(
            game_path, [".rpy", ".rpym"], check_cancel=check_cancel,
        )
        self.logger.info(f"字体扫描: 找到 {len(script_files)} 个源码脚本文件")
        for file_path in script_files:
            if check_cancel:
                check_cancel()
            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if check_cancel:
                check_cancel()
            fonts.update(self._extract_font_references(content))
        if check_cancel:
            check_cancel()
        self.logger.info(f"字体扫描完成: {len(fonts)} 个字体引用")
        return sorted(fonts)

    def summarize_script_sources(
        self,
        folder_path: str,
        *,
        check_cancel: Optional[Callable[[], None]] = None,
    ) -> Dict[str, int]:
        """仅按文件名统计源码与仅编译脚本，不读取任何脚本内容。"""
        game_path = Path(self._resolve_game_dir(folder_path))
        script_files = self._iter_game_files(
            game_path,
            [*self._SOURCE_SCRIPT_SUFFIXES, *self._COMPILED_SCRIPT_SUFFIXES],
            check_cancel=check_cancel,
        )

        source_count = 0
        compiled_count = 0
        source_stems: Dict[str, Dict[Path, set[str]]] = {
            ".rpy": {},
            ".rpym": {},
        }
        compiled_files: List[Path] = []
        for file_path in script_files:
            if check_cancel:
                check_cancel()
            suffix = file_path.suffix.casefold()
            if suffix in self._SOURCE_SCRIPT_SUFFIXES:
                source_count += 1
                source_stems[suffix].setdefault(file_path.parent, set()).add(
                    os.path.normcase(file_path.stem)
                )
            elif suffix in self._COMPILED_SCRIPT_SUFFIXES:
                compiled_count += 1
                compiled_files.append(file_path)

        compiled_only_count = 0
        for file_path in compiled_files:
            if check_cancel:
                check_cancel()
            source_suffix = (
                ".rpy"
                if file_path.suffix.casefold() == ".rpyc"
                else ".rpym"
            )
            paired_stems = source_stems[source_suffix].get(file_path.parent, set())
            if os.path.normcase(file_path.stem) not in paired_stems:
                compiled_only_count += 1

        return {
            "source_script_count": source_count,
            "compiled_script_count": compiled_count,
            "compiled_only_script_count": compiled_only_count,
        }

    def discover_font_files(
        self, folder_path: str, *, check_cancel: Optional[Callable[[], None]] = None,
    ) -> List[Tuple[str, str]]:
        """单次遍历 game 目录，枚举字体文件并响应取消。"""
        results: List[Tuple[str, str]] = []
        base_path = Path(self._resolve_game_dir(folder_path))
        for file_path in self._iter_game_files(
            base_path, list(self.FONT_SUFFIXES), check_cancel=check_cancel,
        ):
            if check_cancel:
                check_cancel()
            if file_path.is_file():
                rel_key = file_path.relative_to(base_path).as_posix()
                results.append((rel_key, str(file_path)))
        results.sort(key=lambda item: item[0].lower())
        return results

    def get_translation_languages(self, game_dir: str) -> List[str]:
        """
        获取所有翻译语言列表
        
        Args:
            game_dir: game 目录路径
            
        Returns:
            语言代码列表 (如 ['schinese', 'english'])
        """
        languages = []
        tl_dir = Path(self._resolve_game_dir(game_dir)) / "tl"
        if tl_dir.exists():
            for item in tl_dir.iterdir():
                if item.is_dir() and not item.name.startswith('.'):
                    languages.append(item.name)
        return sorted(languages)

    def get_builtin_font_path(self) -> Optional[str]:
        """返回内置字体 SourceHanSansLite.ttf 的路径（若存在）"""
        candidates = [
            Path(get_resource_path("resource", "SourceHanSansLite.ttf")),
            Path(get_resource_path("dist", "SourceHanSansLite.ttf")),
        ]

        for path in candidates:
            if path and path.is_file():
                return str(path)

        return None

    def _unlink_font_temp(self, temp_path: Path) -> bool:
        """删除字体临时文件。

        Windows 上 shutil.copy 会复制源只读属性，直接 unlink 会 PermissionError。
        先清只读再删；清理失败必须如实记录，不得静默吞掉后假装完成。
        """
        try:
            if not temp_path.exists():
                return True
            try:
                # 去掉只读位，保留可读，避免 Windows 拒绝删除
                os.chmod(temp_path, stat.S_IWRITE | stat.S_IREAD)
            except OSError as chmod_err:
                self.logger.warning(
                    f"清除字体临时文件只读属性失败 {temp_path}: {chmod_err}"
                )
            temp_path.unlink(missing_ok=True)
            return True
        except Exception as e:
            self.logger.error(f"清理字体临时文件失败 {temp_path}: {e}")
            return False

    def ensure_font_in_game(
        self,
        game_dir: str,
        source_path: Optional[str],
        dest_filename: Optional[str] = None,
    ) -> Optional[str]:
        """确保字体文件复制到 game/fonts 目录，返回目标路径。

        同目录临时文件复制成功后再 os.replace，避免中途失败留下 partial 目标。
        """
        if not source_path:
            return None

        temp_path: Optional[Path] = None
        try:
            game_path = self._resolve_game_dir(game_dir)
            fonts_dir = Path(game_path) / "fonts"
            fonts_dir.mkdir(parents=True, exist_ok=True)

            source = Path(source_path)
            if not source.is_file():
                self.logger.warning(f"字体源文件不存在: {source_path}")
                return None

            dest_name = dest_filename or source.name
            dest = fonts_dir / dest_name

            # 如果源文件已在目标位置则无需复制
            if source.resolve() == dest.resolve() and dest.exists():
                self.logger.info(f"字体文件已在目标目录: {dest}")
                return str(dest)

            # 同目录临时文件 + 原子替换（与 AtomicWrite 惯例一致）
            for _attempt in range(100):
                candidate = fonts_dir / f".{dest_name}.{secrets.token_hex(8)}.tmp"
                try:
                    fd = os.open(
                        str(candidate),
                        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                        0o666,
                    )
                    os.close(fd)
                    temp_path = candidate
                    break
                except FileExistsError:
                    continue
            if temp_path is None:
                self.logger.error(f"无法创建字体临时文件: {dest}")
                return None

            shutil.copy(source, temp_path)
            os.replace(str(temp_path), str(dest))
            temp_path = None
            self.logger.info(f"复制字体文件: {source} -> {dest}")
            return str(dest)

        except Exception as e:
            self.logger.error(f"复制字体文件失败: {e}")
            return None
        finally:
            if temp_path is not None:
                # 失败路径：清只读后删除；清理失败记 error，绝不静默吞掉
                if not self._unlink_font_temp(temp_path):
                    self.logger.error(f"字体复制失败后仍残留临时文件: {temp_path}")

    # ========== 预置字体包部署 ==========

    def deploy_builtin_font_pack(self, game_dir: str, tl_name: str = "base_box") -> tuple[bool, str]:
        """
        将仓库内置的字体与 GUI 方案复制到目标 game 目录下的 tl/{tl_name}/base_box，
        并将字体复制到 tl/{tl_name}/fonts。

        Args:
            game_dir: 项目根目录或 game 目录
            tl_name: 目标翻译目录名（默认 base_box）
        """
        try:
            game_path = self._resolve_game_dir(game_dir)

            # 定位内置资源，优先 resource，再回退 dist
            def _find_root(start: Path) -> Path | None:
                for parent in [start] + list(start.parents):
                    if (parent / "resource").exists():
                        return parent
                return None

            root = _find_root(Path(__file__).resolve())
            if root is None:
                return False, "未找到 resource 目录，无法部署内置字体包"

            base_src_candidates = [
                root / "resource" / "base_box",
                root / "dist" / "base_box",
                root / "dist" / "base_ma",
            ]
            fonts_src_candidates = [
                root / "resource" / "fonts",
                root / "dist" / "fonts",
            ]

            base_src = next((p for p in base_src_candidates if p.exists()), None)
            fonts_src = next((p for p in fonts_src_candidates if p.exists()), None)
            if base_src is None or fonts_src is None:
                missing = "base_box/base_ma" if base_src is None else "fonts"
                return False, f"资源缺失: {missing}"

            from module.Renpy.base_box_conflicts import inject_base_box
            tl_dir = game_path / "tl" / tl_name
            dest_base_dir = tl_dir / "base_box"
            extra_files = {
                Path("fonts") / font.name: font.read_bytes()
                for font in fonts_src.iterdir()
                if font.is_file() and font.suffix.lower() in self.FONT_SUFFIXES
            }
            self.last_deploy_error = None
            inject_base_box(tl_dir, tl_name, base_src, extra_files=extra_files)
            copied = len(extra_files)
            return True, f"字体包部署完成: base_box({dest_base_dir}), fonts({copied} 个)"
        except Exception as e:
            self.last_deploy_error = e
            self.logger.error(f"部署内置字体包失败: {e}")
            return False, str(e)

    # ========== GUI 字体生成 ==========
    
    def gen_gui_fonts(
        self,
        game_path: str,
        tl_name: str,
        font_path: str,
        is_rtl: bool = False
    ) -> bool:
        """
        为翻译语言生成 GUI 字体文件
        
        通过 Hook 方式替换字体，无需修改原始文件
        
        Args:
            game_path: game 目录路径
            tl_name: 翻译语言名 (如 "schinese", "tchinese")
            font_path: 字体文件路径
            is_rtl: 是否启用 RTL (从右到左) 布局
            
        Returns:
            是否成功
        """
        try:
            # 解析传入路径，支持项目根或 game 目录
            game_path_resolved = str(self._resolve_game_dir(game_path))
            # 目标 gui.rpy 路径
            tl_dir = os.path.join(game_path_resolved, 'tl', tl_name)
            gui_path = os.path.join(tl_dir, 'gui.rpy')
            
            # 确保 tl 目录存在
            os.makedirs(tl_dir, exist_ok=True)
            
            python_begin_line = f'translate {tl_name} python:'
            
            # 检查是否已存在 gui.rpy
            append_mode = False
            if os.path.isfile(gui_path):
                with io.open(gui_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                if python_begin_line in content:
                    append_mode = True
            
            result = False
            if append_mode:
                # 更新现有文件中的字体配置
                result = self._update_gui_font(gui_path, tl_name, font_path, is_rtl)
            else:
                # 创建新的 gui.rpy
                result = self._create_gui_font(game_path_resolved, tl_name, font_path, is_rtl, gui_path)
            
            # 同时替换该语言目录下的 {font} 标签
            if result:
                font_filename = os.path.basename(font_path)
                self.replace_font_in_translation(tl_dir, font_filename)
                
            return result
                
        except Exception as e:
            self.logger.error(f"生成 GUI 字体失败: {e}")
            return False
    
    def _update_gui_font(
        self, 
        gui_path: str, 
        tl_name: str, 
        font_path: str, 
        is_rtl: bool
    ) -> bool:
        """更新现有 gui.rpy 中的字体配置"""
        try:
            with io.open(gui_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            
            updated = False
            font_filename = os.path.basename(font_path)
            new_font_line = f'    tl_font_dic["{tl_name}"] = "fonts/{font_filename}", {str(is_rtl)}\n'
            
            for idx, line in enumerate(lines):
                if 'tl_font_dic[' in line and tl_name in line:
                    lines[idx] = new_font_line
                    updated = True
                    break
            
            if not updated:
                # 找到合适位置插入
                for idx, line in enumerate(lines):
                    if 'tl_font_dic[' in line:
                        lines.insert(idx + 1, new_font_line)
                        updated = True
                        break
            
            if updated:
                with io.open(gui_path, 'w', encoding='utf-8') as f:
                    f.writelines(lines)
                self.logger.info(f"更新 GUI 字体配置: {gui_path}")
                return True
            else:
                self.logger.warning(f"未找到字体配置位置: {gui_path}")
                return False
                
        except Exception as e:
            self.logger.error(f"更新 GUI 字体配置失败: {e}")
            return False
    
    def _create_gui_font(
        self, 
        game_path: str, 
        tl_name: str, 
        font_path: str, 
        is_rtl: bool,
        gui_path: str
    ) -> bool:
        """创建新的 gui.rpy"""
        try:
            # 确保 fonts 目录存在
            fonts_dir = os.path.join(game_path, 'fonts')
            os.makedirs(fonts_dir, exist_ok=True)
            
            # 复制字体文件
            font_filename = os.path.basename(font_path)
            dest_font_path = os.path.join(fonts_dir, font_filename)
            
            if os.path.isfile(font_path):
                try:
                    shutil.copy(font_path, dest_font_path)
                    self.logger.info(f"复制字体文件: {font_path} -> {dest_font_path}")
                except Exception as e:
                    self.logger.warning(f"复制字体文件失败: {e}")
            else:
                self.logger.warning(f"字体文件不存在: {font_path}")
            
            # 读取模板
            if not os.path.isfile(self.template_path):
                self.logger.error(f"模板文件不存在: {self.template_path}")
                return False
                
            with io.open(self.template_path, 'r', encoding='utf-8') as f:
                template = f.read()
            
            # 替换占位符
            template = template.replace('{tl_name}', tl_name)
            template = template.replace('{font_path}', 'fonts/' + font_filename)
            template = template.replace('{is_rtl_enabled}', 'True' if is_rtl else 'False')
            
            # 写入 gui.rpy
            with io.open(gui_path, 'w', encoding='utf-8') as f:
                f.write(template)
                f.write('\n')
            
            self.logger.info(f"GUI 字体文件已生成: {gui_path}")
            return True
            
        except Exception as e:
            self.logger.error(f"创建 GUI 字体文件失败: {e}")
            return False
    
    def gen_gui_fonts_from_tl_path(
        self,
        tl_path: str,
        font_path: str,
        is_rtl: bool = False
    ) -> bool:
        """
        从 tl 子目录路径生成 GUI 字体
        
        Args:
            tl_path: tl 目录下的子目录路径 (如 game/tl/schinese)
            font_path: 字体文件路径
            is_rtl: 是否启用 RTL
            
        Returns:
            是否成功
        """
        try:
            # 解析路径获取 game 目录和 tl_name
            path = tl_path.replace('\\', '/')
            
            # 查找 tl 目录位置
            tl_idx = path.rfind('/tl/')
            if tl_idx == -1:
                tl_idx = path.find('tl/')
                if tl_idx == -1:
                    self.logger.error(f"无法解析 tl 路径: {tl_path}")
                    return False
            
            # 获取 game 路径
            game_path = path[:tl_idx] if tl_idx > 0 else './'
            
            # 获取 tl_name
            rest = path[tl_idx + 3:]  # 跳过 'tl/'
            if '/' in rest:
                tl_name = rest[:rest.index('/')]
            else:
                tl_name = rest
            
            if not tl_name:
                self.logger.error(f"无法解析翻译语言名: {tl_path}")
                return False
            
            # 解析实际 game 目录
            game_path = str(self._resolve_game_dir(game_path))
            self.logger.info(f"解析路径: game={game_path}, tl_name={tl_name}")
            return self.gen_gui_fonts(game_path, tl_name, font_path, is_rtl)
            
        except Exception as e:
            self.logger.error(f"从 tl 路径生成 GUI 字体失败: {e}")
            return False
    
    def replace_font_in_translation(
        self,
        tl_folder: str,
        font_name: str
    ) -> int:
        """
        替换翻译文件中的 {font} 标签内容
        
        Args:
            tl_folder: tl 语言目录路径
            font_name: 新字体文件名
            
        Returns:
            替换的文件数
        """
        replaced_count = 0
        
        # 兼容性处理：如果 tl_folder 是 Path 对象，转换为字符串
        tl_folder_path = Path(tl_folder)
        if not tl_folder_path.exists():
            self.logger.warning(f"翻译目录不存在: {tl_folder}")
            return 0

        for rpy_file in tl_folder_path.rglob("*.rpy"):
            try:
                # 跳过 gui.rpy (因为这是我们生成的 Hook 文件)
                if rpy_file.name == 'gui.rpy':
                    continue

                with io.open(rpy_file, 'r', encoding='utf-8') as f:
                    lines = f.readlines()
                
                modified = False
                is_multiline = False
                
                for idx, line in enumerate(lines):
                    # 跳过多行字符串 (简单的状态机处理，可能不完美但够用)
                    stripped = line.strip()
                    if stripped.startswith('old _p("""'):
                        is_multiline = True
                    if is_multiline:
                        if stripped.endswith('""")'):
                            is_multiline = False
                        continue
                    
                    # 检查 {font} 标签
                    if '{font' not in line:
                        continue
                    
                    # 跳过注释和 old 行 (这是关键，防止修改原文备份)
                    if stripped.startswith('#') or stripped.startswith('old '):
                        continue
                    
                    # 替换 {font=xxx} 中的字体
                    new_line = self._replace_font_content(line, f'fonts/{font_name}')
                    if new_line != line:
                        lines[idx] = new_line
                        modified = True
                
                if modified:
                    with io.open(rpy_file, 'w', encoding='utf-8') as f:
                        f.writelines(lines)
                    replaced_count += 1
                    self.logger.info(f"替换字体标签: {rpy_file.name}")
                    
            except Exception as e:
                self.logger.error(f"处理文件失败 {rpy_file}: {e}")
        
        if replaced_count > 0:
            self.logger.info(f"替换字体标签完成，共 {replaced_count} 个文件")
        return replaced_count
    
    def _replace_font_content(self, text: str, new_font: str) -> str:
        """替换 {font=xxx} 标签中的字体路径"""
        # 使用非贪婪匹配来查找 {font=...} ... {/font}
        # 注意：这里假设嵌套的 font 标签可能不被完美支持，但对于大多数 Ren'Py 文本是足够的
        
        # 1. 替换 {font=...} 标签本身
        # pattern = r'\{font\s*=\s*.*?\}'
        # return re.sub(pattern, f'{{font={new_font}}}', text)
        
        # 为了更精确，只替换成对出现的标签中的定义部分
        # 逻辑：找到所有 {font=xxx}...{/font} 结构，替换其中的 font=xxx 为 font=new_font
        
        def replacer(m):
            # m.group(0) 是整个 {font=...}...{/font}
            # 我们只替换开头的 {font=...}
            return re.sub(r'\{font\s*=\s*.*?\}', f'{{font={new_font}}}', m.group(0))
            
        pattern = r'\{font\s*=\s*.*?\}.*?\{/font\}'
        return re.sub(pattern, replacer, text)
