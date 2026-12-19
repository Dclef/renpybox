from __future__ import annotations

import bisect
import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from base.Base import Base
from module.Cache.CacheItem import CacheItem
from module.Config import Config
from module.Text.SkipRules import should_skip_text
from module.Workbench import AvatarResolver, RelationMiner
from module.Workbench.WorkbenchData import (
    RELATION_CHAPTER_LIMIT,
    RELATION_CHAPTER_SAMPLE_LIMIT,
    RELATION_SAMPLE_LIMIT,
    RELATION_SOURCE_RULE,
    build_character_id,
    normalize_text,
    normalize_text_list,
    normalize_worldbook,
)

ScanProgress = Callable[[str], None]


@dataclass
class CharacterCandidate:
    """角色候选数据。"""

    name: str
    aliases: list[str] = field(default_factory = list)
    match_keywords: list[str] = field(default_factory = list)
    sample_lines: list[str] = field(default_factory = list)
    related_names: list[str] = field(default_factory = list)
    # 同场证据：同场角色名 -> 同场 label 数，图谱连线粗细用它。
    related_weights: dict[str, int] = field(default_factory = dict)
    name_translation: str = ""
    # 扫描统计的台词句数：图谱节点大小、名册排序都按它，和 sample_lines 的抽样条数不是一回事。
    line_count: int = 0
    sample_count: int = 0
    low_confidence: bool = False
    # 规则挖出的关系边（source = "rule"），扫描时写入草稿；AI 分析可以覆盖它们。
    relations: list[dict[str, Any]] = field(default_factory = list)
    # 头像：目录约定命中的图片，None 时前端画首字色块兜底。
    avatar: dict[str, Any] | None = None

    def as_card_seed(self) -> dict[str, Any]:
        """转换为角色卡草稿。"""
        if self.name.startswith("[") and self.name.endswith("]"):
            prompt_notes = "动态变量角色候选：源码未找到默认名称，请结合台词补全真实姓名。"
        elif self.low_confidence:
            prompt_notes = "低置信度候选：样本文本较少，请手动核对。"
        else:
            prompt_notes = ""
        return {
            "id": build_character_id(self.name),
            "name": self.name,
            "aliases": self.aliases,
            "name_translation": self.name_translation,
            "match_keywords": normalize_text_list([self.name] + self.match_keywords),
            "identity": "",
            "personality": "",
            "speech_style": "",
            "relationship_notes": "",
            "prompt_notes": prompt_notes,
            "sample_lines": self.sample_lines[:12],
            "enabled": True,
            "is_primary": False,
            "faction": "",
            "relations": [dict(item) for item in self.relations],
            "co_occurrence": dict(self.related_weights),
            "avatar": dict(self.avatar) if self.avatar else None,
            "line_count": self.line_count,
        }


@dataclass
class ProjectCharacterScanResult:
    """项目角色扫描结果。"""

    names: set[str] = field(default_factory = set)
    preserves: set[str] = field(default_factory = set)
    speaker_samples: dict[str, list[str]] = field(default_factory = dict)
    # 角色名 -> {同场角色名: 同场 label 数}；按 label（场景块）统计，
    # 文件级共现会把整份脚本压成「人人相连」，边就没有意义了。
    co_occurrence: dict[str, dict[str, int]] = field(default_factory = dict)
    speaker_counts: dict[str, int] = field(default_factory = dict)
    # 参与过同场判定的场景数（label 内至少两人开口）
    scene_count: int = 0
    # 角色名 -> 源码文本里真实出现过的 `[var]` 插值（var 是该角色的 Character 变量）
    speaker_variables: dict[str, list[str]] = field(default_factory = dict)
    # 角色名 -> 动态变量插值别名（如 default mc = "Alex" + Character("[mc]") 对应的 "[mc]"）
    dynamic_aliases: dict[str, list[str]] = field(default_factory = dict)
    # 未找到默认值的动态变量说话人（如 "[hero]"），保留为低置信度候选交给 AI 推断真实姓名
    unresolved_dynamic_names: set[str] = field(default_factory = set)
    file_count: int = 0
    line_count: int = 0


class CharacterScanner(Base):
    """角色名、样本台词与共现关系扫描器。

    关键点：Ren'Py 里 `x = Character("Name")` 的定义常常集中写在
    characters.rpy，而台词散落在各个 events/*.rpy 文件里。早期实现按文件
    建立 var→name 映射，导致绝大多数台词找不到说话人、样本数恒为 0；
    这里改为**全局建立映射**后再逐文件抽台词。
    """

    RE_CHARACTER_CALL = re.compile(
        r"(?:(?:define(?:\s+[+-]?\d+)?|default)\s+)?(?P<var>[A-Za-z_]\w*)\s*=\s*(?P<func>DynamicCharacter|Character)\s*\(",
        re.MULTILINE,
    )
    # 收集 default / define 的字符串变量表，用于解析 Character("[alice_name]") / Character(alice_name)。
    RE_STRING_VAR_DEF = re.compile(
        r"^[ \t]*(?:default|define(?:[ \t]+[+-]?\d+)?)[ \t]+(?P<var>[A-Za-z_]\w*)[ \t]*=[ \t]*"
        r"(?:_\([ \t]*)?(?P<quote>['\"])(?P<val>(?:\\.|[^'\"\n])*)(?P=quote)",
        re.MULTILINE,
    )
    RE_DIALOGUE_LINE = re.compile(
        r"^[ \t]*(?P<speaker>[A-Za-z_]\w*)"
        r"(?:[ \t]+(?:@|[A-Za-z_]\w*|-[A-Za-z_]\w*))*[ \t]+"
        r"(?P<quote>\"(?:\\.|[^\"\n])*\"|'(?:\\.|[^'\n])*')",
        re.MULTILINE,
    )
    # 直接字面量说话人："Alice" "Hello!" / "O'Brien" "Hello"
    # 说话人字符类只排除当前定界符，避免把撇号名字截断。
    RE_LITERAL_DIALOGUE_LINE = re.compile(
        r"^[ \t]*(?:"
        r"\"(?P<speaker_dq>(?:\\.|[^\"\n])+)\""
        r"|"
        r"'(?P<speaker_sq>(?:\\.|[^'\n])+)'"
        r")"
        r"(?:[ \t]+(?:@|[A-Za-z_]\w*|-[A-Za-z_]\w*))*[ \t]+"
        r"(?P<quote>\"(?:\\.|[^\"\n])*\"|'(?:\\.|[^'\n])*')",
        re.MULTILINE,
    )
    # `define airi = mom` / `define -1 airi = mom` / `default airi = mom`：把已有 Character 变量换个名字引用。
    RE_CHARACTER_ALIAS = re.compile(
        r"^\s*(?:define(?:\s+[+-]?\d+)?|default)\s+(?P<var>[A-Za-z_]\w*)\s*=\s*(?P<target>[A-Za-z_]\w*)\s*(?:#.*)?$",
        re.MULTILINE,
    )
    RE_VARIABLE_IN_TEXT = re.compile(r"\[(\w+)\]")
    RE_PURE_INTERPOLATION = re.compile(r"^\[([A-Za-z_]\w*)\]$")
    RE_IDENT = re.compile(r"^[A-Za-z_]\w*$")
    RE_LITERAL_SPEAKER_PUNCT = re.compile(r"[.?!,;:\n\r]")
    # label 是 Ren'Py 的场景块边界；同 label 内开口的角色才算同场。
    RE_LABEL = re.compile(r"^label\s+([\w.]+)", re.MULTILINE)
    RE_DIGITS = re.compile(r"\d")
    # 世界观正文里的拉丁人名：首字母大写，允许 O'Brien / Jean-Luc 这类写法。
    RE_WORLDBOOK_LATIN_NAME = re.compile(
        r"\b([A-Z][A-Za-z'’\-]{1,30}(?:[ \t]+[A-Z][A-Za-z'’\-]{1,30}){0,2})\b"
    )
    RE_WORLDBOOK_QUOTED_NAME = re.compile(r"[「『\"“]([^」』\"”]{1,16})[」』\"”]")
    RE_WORLDBOOK_NAMED = re.compile(
        r"(?:名叫|名为|叫做|角色|人物)[是为:：\s]*"
        r"([A-Za-z][A-Za-z'’\-]*(?:[ \t]+[A-Za-z][A-Za-z'’\-]*){0,2}|[\u4e00-\u9fff]{2,4})"
    )
    RE_WORLDBOOK_SPEECH = re.compile(
        r"([\u4e00-\u9fff]{2,4}|[A-Z][A-Za-z'’\-]{1,30})"
        r"(?:说道|问道|笑道|作答|喊道|怒道|答道|喝道)"
    )
    RE_WORLDBOOK_LABELED = re.compile(
        r"(?:角色|人物|姓名|名字)[:：]\s*"
        r"([A-Za-z][A-Za-z'’\-]*(?:[ \t]+[A-Za-z][A-Za-z'’\-]*){0,2}|[\u4e00-\u9fff]{2,4})"
    )
    RE_WORLDBOOK_IS_A = re.compile(
        r"([\u4e00-\u9fff]{2,4}|[A-Z][A-Za-z'’\-]{1,30})是一[名位]"
    )
    RE_WORLDBOOK_LIST_NAME = re.compile(
        r"(?m)^\s*(?:[-*•]|\d+[\.、])\s*"
        r"([A-Z][A-Za-z'’\-]{1,30}|[\u4e00-\u9fff]{2,4})"
        r"(?=\s|$|[，,。；;：:])"
    )
    RE_WORLDBOOK_COLON_NAME = re.compile(
        r"(?m)^\s*"
        r"([A-Z][A-Za-z'’\-]{1,30}|[\u4e00-\u9fff]{2,4})"
        r"[:：]"
    )
    # 只从可能写人物的叙述字段取名；标题/类型/文风/格式规则不当成人名来源。
    WORLDBOOK_NAME_FIELDS: tuple[str, ...] = (
        "setting_summary",
        "era_background",
        "narrative_rules",
        "spoiler_notes",
        "reference_notes",
    )
    _WORLDBOOK_NAME_STOPWORDS = frozenset(
        {
            "the", "a", "an", "this", "that", "these", "those", "when", "after",
            "before", "during", "while", "if", "in", "on", "at", "for", "from",
            "with", "without", "and", "but", "or", "his", "her", "their", "they",
            "them", "he", "she", "it", "we", "you", "i", "chapter", "scene",
            "game", "story", "world", "kingdom", "city", "tower", "then", "there",
            "here", "once", "meanwhile", "however", "therefore", "because",
            "although", "though", "until", "since", "into", "over", "under",
            "about", "against", "between", "through", "english", "chinese",
            "japanese", "true", "false", "none", "null", "project", "name",
            "世界观", "前言", "简介", "背景", "设定", "概要", "概述", "目录",
            "附录", "说明", "注意", "提示", "规则", "角色", "人物", "姓名",
            "名字", "介绍", "摘要", "正文", "标题",
            "他们", "我们", "你们", "大家", "自己", "对方",
            "今天", "昨天", "明天", "现在",
        }
    )
    # 未查到默认值的动态变量说话人，至少说过这么多句台词时保留为低置信度候选
    DYNAMIC_MIN_LINES = 3

    # 扫描结果缓存：路径 -> (指纹, 结果)。指纹取所有 rpy 的 mtime+size，
    # 项目没改动时重复分析（世界观/角色卡多次生成）不再重扫源码。
    _CACHE: dict[str, tuple[tuple, ProjectCharacterScanResult]] = {}
    _CACHE_LIMIT = 8

    # 单人角色最多保留多少条台词样本（从全部去重台词里按源码位置均匀抽取）
    MAX_SAMPLES_PER_NAME = 24
    # 每个角色最多记住多少个同场角色（按同场次数降序）
    CO_OCCURRENCE_LIMIT = 16
    # 角色候选携带的样本数
    CANDIDATE_SAMPLE_LIMIT = 12
    # 低于该台词数视为低置信度
    LOW_CONFIDENCE_LINES = 3
    # 通用身份标签：它们确实是「说话人」，但做成角色卡没有意义。
    # 注意保留 Mom / Mama 这类在这两款游戏里真的是具体角色的称呼。
    _GENERIC_SPEAKER_LABELS = frozenset(
        {
            "soldier",
            "soldiers",
            "woman",
            "women",
            "man",
            "men",
            "villager",
            "villagers",
            "unknown",
            "nun",
            "hunter",
            "fatty",
            "master",
            "everyone",
            "narrator",
            "voice",
            "crowd",
            "guard",
            "maid",
            "shopkeeper",
            "stranger",
            "passerby",
            "school girls",
            "tv",
            "television",
            "radio",
            "phone",
            "computer",
            "screen",
        }
    )

    def __init__(self) -> None:
        super().__init__()

    # Ren'Py 富文本标签（{b}Airi{/b} / {color=#fff}Airi{/color}）与转义花括号
    RE_FORMAT_TAG = re.compile(r"\{[^{}]*\}")
    RE_ESCAPED_BRACE = re.compile(r"\{\{|\}\}")

    @classmethod
    def strip_format_tags(cls, value: str) -> str:
        """剥离 Ren'Py 富文本标签，保留可读文本。"""
        if not value or "{" not in value:
            return value
        text = cls.RE_ESCAPED_BRACE.sub("", value)
        text = cls.RE_FORMAT_TAG.sub("", text)
        return text.strip()

    @classmethod
    def clean_character_name(cls, value: str) -> str:
        """清洗角色名。"""
        text = normalize_text(value)
        if text == "":
            return ""
        text = text.replace('\\"', '"').replace("\\'", "'").replace("\\\\", "\\")
        text = cls.strip_format_tags(text).strip()
        return text

    @staticmethod
    def looks_like_character_name(name: str) -> bool:
        """粗略判断是否像角色名。"""
        if not name:
            return False
        if any(char.isupper() for char in name):
            return True
        if any(ord(char) > 127 and char.isalpha() for char in name):
            return True
        return False

    @staticmethod
    def normalize_sample_line(text: str) -> str:
        """清洗样本台词。"""
        value = normalize_text(text)
        if value == "":
            return ""
        value = value.replace("\\n", " ").replace("\n", " ").strip()
        value = re.sub(r"\s+", " ", value)
        return value[:200]

    @staticmethod
    def select_evenly(values: list[str], limit: int) -> list[str]:
        """按位置均匀抽取 limit 条并保持原顺序，覆盖开头、中段和结尾。"""
        if limit <= 0:
            return []
        if len(values) <= limit:
            return list(values)
        if limit == 1:
            return [values[0]]
        last = len(values) - 1
        indexes = sorted({round(index * last / (limit - 1)) for index in range(limit)})
        return [values[index] for index in indexes]

    # ------------------------------------------------------------------ scan
    @classmethod
    def _iter_source_files(cls, game_dir: Path):
        """遍历源码文件，排除 game 内部的 tl / cache 等运行时目录（不看祖先目录名）。"""
        excluded = {"tl", "cache", "__pycache__"}
        for path in game_dir.rglob("*.rpy"):
            parts = {part.casefold() for part in path.relative_to(game_dir).parts[:-1]}
            if parts & excluded:
                continue
            yield path

    @classmethod
    def _fingerprint(cls, files: list[Path]) -> tuple:
        """文件指纹：数量 + 每个文件路径/纳秒修改时间/大小的有序快照。"""
        entries: list[tuple[str, int, int]] = []
        for path in files:
            try:
                stat = path.stat()
            except OSError:
                continue
            entries.append((path.as_posix(), stat.st_mtime_ns, stat.st_size))
        entries.sort()
        return (len(files), tuple(entries))

    @staticmethod
    def _extract_balanced_parens(content: str, open_end: int, max_chars: int = 2000) -> str:
        """从左括号后的位置提取匹配的括号内参数文本。"""
        depth = 1
        quote: str | None = None
        escaped = False
        limit = min(len(content), open_end + max_chars)
        index = open_end
        while index < limit:
            ch = content[index]
            if quote is not None:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == quote:
                    quote = None
            else:
                if ch in ("'", '"'):
                    quote = ch
                elif ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                    if depth == 0:
                        return content[open_end:index]
            index += 1
        return content[open_end:limit]

    @staticmethod
    def _split_top_level_args(args_text: str) -> list[str]:
        """按顶层逗号拆分函数调用参数，忽略嵌套括号和引号内的逗号。"""
        parts: list[str] = []
        buf: list[str] = []
        depth = 0
        quote: str | None = None
        escaped = False
        for ch in args_text:
            if quote is not None:
                buf.append(ch)
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == quote:
                    quote = None
                continue
            if ch in ("'", '"'):
                quote = ch
                buf.append(ch)
            elif ch in "([{":
                depth += 1
                buf.append(ch)
            elif ch in ")]}":
                depth = max(0, depth - 1)
                buf.append(ch)
            elif ch == "," and depth == 0:
                parts.append("".join(buf).strip())
                buf = []
            else:
                buf.append(ch)
        tail = "".join(buf).strip()
        if tail:
            parts.append(tail)
        return parts

    @staticmethod
    def _find_top_level_equals(arg: str) -> int:
        depth = 0
        quote: str | None = None
        escaped = False
        for idx, ch in enumerate(arg):
            if quote is not None:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == quote:
                    quote = None
                continue
            if ch in ("'", '"'):
                quote = ch
            elif ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth = max(0, depth - 1)
            elif ch == "=" and depth == 0:
                if idx + 1 < len(arg) and arg[idx + 1] == "=":
                    continue
                if idx > 0 and arg[idx - 1] in ("!", "<", ">", "="):
                    continue
                return idx
        return -1

    @classmethod
    def _parse_name_expr(cls, expr: str) -> tuple[str, str] | None:
        """解析 Character 名称表达式：返回 ('string', raw) 或 ('var', ident)。"""
        text = expr.strip()
        if not text:
            return None
        # 解包 _("...") / __("...")
        for prefix in ("_(", "__("):
            if text.startswith(prefix) and text.endswith(")"):
                text = text[len(prefix):-1].strip()
                break
        if len(text) >= 2 and text[0] in ("'", '"') and text[-1] == text[0]:
            return ("string", text[1:-1])
        # 支持 u"..." / r"..." 等前缀字面量
        if len(text) >= 3 and text[0] in ("u", "U", "r", "R") and text[1] in ("'", '"') and text[-1] == text[1]:
            return ("string", text[2:-1])
        if cls.RE_IDENT.match(text) and text not in ("None", "True", "False"):
            return ("var", text)
        return None

    @classmethod
    def _parse_character_call_name(cls, func_name: str, args_text: str) -> tuple[str, str, bool] | None:
        """解析 Character(...) / DynamicCharacter(...) 的名称参数。"""
        args = cls._split_top_level_args(args_text)
        if not args:
            return None
        name_expr: str | None = None
        first_positional: str | None = None
        for index, arg in enumerate(args):
            eq_pos = cls._find_top_level_equals(arg)
            if eq_pos > 0:
                key = arg[:eq_pos].strip()
                if key == "name":
                    name_expr = arg[eq_pos + 1:].strip()
                    break
            elif index == 0:
                first_positional = arg
        chosen = name_expr if name_expr is not None else first_positional
        if not chosen:
            return None
        parsed = cls._parse_name_expr(chosen)
        if parsed is None:
            return None
        kind, value = parsed
        return (kind, value, func_name == "DynamicCharacter")

    def _valid_static_character_name(self, name: str) -> bool:
        if not name:
            return False
        if should_skip_text(name) or self.looks_like_character_name(name) is False:
            return False
        if self._is_low_value_name(name):
            return False
        return True

    def _valid_literal_speaker_name(self, name: str) -> bool:
        if not name or len(name) > 40:
            return False
        if self.RE_LITERAL_SPEAKER_PUNCT.search(name):
            return False
        return self._valid_static_character_name(name)

    def scan_project(
        self,
        project_root: str | Path,
        progress: ScanProgress | None = None,
        *,
        force_rescan: bool = False,
    ) -> ProjectCharacterScanResult:
        """扫描项目根目录，返回角色名、样本台词与共现关系。"""
        root = Path(project_root)
        if root.name.lower() == "game":
            root = root.parent

        game_dir = root / "game"
        result = ProjectCharacterScanResult()
        if game_dir.exists() is False:
            return result

        files = sorted(self._iter_source_files(game_dir))
        result.file_count = len(files)
        cache_key = str(game_dir.resolve())
        fingerprint = self._fingerprint(files)

        cached = None if force_rescan else self._CACHE.get(cache_key)
        if cached is not None and cached[0] == fingerprint:
            if progress is not None:
                progress("已复用上次的角色扫描结果")
            self.info(f"[CharacterScanner] 复用缓存：{len(cached[1].names)} 个角色名")
            return cached[1]

        if progress is not None:
            progress(f"正在读取 {len(files)} 个脚本文件…")

        # 第一遍：读取全部源码，收集字符串默认变量表 + Character/DynamicCharacter 原始定义。
        contents: dict[Path, str] = {}
        string_vars: dict[str, str] = {}
        raw_char_defs: list[tuple[str, str, str, bool]] = []
        alias_pairs: list[tuple[str, str]] = []
        report_step = max(1, len(files) // 8)
        for position, path in enumerate(files, start = 1):
            try:
                content = path.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            contents[path] = content
            for vmatch in self.RE_STRING_VAR_DEF.finditer(content):
                var_name = vmatch.group("var") or ""
                cleaned_val = self.clean_character_name(vmatch.group("val") or "")
                if var_name and cleaned_val:
                    string_vars.setdefault(var_name, cleaned_val)
            for match in self.RE_CHARACTER_CALL.finditer(content):
                var_name = match.group("var") or ""
                func_name = match.group("func") or "Character"
                args_text = self._extract_balanced_parens(content, match.end())
                parsed = self._parse_character_call_name(func_name, args_text)
                if parsed is None:
                    continue
                kind, value, is_dynamic_call = parsed
                raw_char_defs.append((var_name, kind, value, is_dynamic_call))
            alias_pairs.extend(
                (match.group("var"), match.group("target"))
                for match in self.RE_CHARACTER_ALIAS.finditer(content)
            )
            if progress is not None and (position % report_step == 0 or position == len(files)):
                progress(f"正在读取脚本 {position}/{len(files)}，已采集 {len(raw_char_defs)} 条角色定义")

        # 解析全局 var -> 角色名映射（含动态插值与变量名默认解析，不再直接 continue 丢弃）。
        speaker_map: dict[str, str] = {}
        dynamic_aliases_map: dict[str, set[str]] = defaultdict(set)
        pending_dynamic_names: set[str] = set()

        def register_dynamic_var(char_var: str, dyn_var: str) -> None:
            tag = f"[{dyn_var}]"
            result.preserves.add(tag)
            default_val = string_vars.get(dyn_var, "")
            if default_val and self._valid_static_character_name(default_val):
                speaker_map.setdefault(char_var, default_val)
                result.names.add(default_val)
                dynamic_aliases_map[default_val].add(tag)
            else:
                speaker_map.setdefault(char_var, tag)
                pending_dynamic_names.add(tag)
                dynamic_aliases_map[tag].add(tag)

        for var_name, kind, value, is_dynamic_call in raw_char_defs:
            if not var_name:
                continue
            if kind == "var":
                register_dynamic_var(var_name, value)
                continue

            cleaned = self.clean_character_name(value)
            if cleaned == "":
                continue

            if is_dynamic_call and self.RE_IDENT.match(cleaned):
                register_dynamic_var(var_name, cleaned)
                continue

            pure_match = self.RE_PURE_INTERPOLATION.match(cleaned)
            if pure_match is not None:
                register_dynamic_var(var_name, pure_match.group(1))
                continue

            # 混合文本内插值（例如 "Captain [last_name]"）尝试用默认值展开并记录插值标签
            found_vars = self.RE_VARIABLE_IN_TEXT.findall(cleaned)
            if found_vars:
                resolved_text = cleaned
                for inner_var in found_vars:
                    tag = f"[{inner_var}]"
                    result.preserves.add(tag)
                    if inner_var in string_vars:
                        resolved_text = resolved_text.replace(tag, string_vars[inner_var])
                resolved_text = self.clean_character_name(resolved_text)
                if "[" not in resolved_text and self._valid_static_character_name(resolved_text):
                    speaker_map.setdefault(var_name, resolved_text)
                    result.names.add(resolved_text)
                    for inner_var in found_vars:
                        dynamic_aliases_map[resolved_text].add(f"[{inner_var}]")
                else:
                    tag = f"[{found_vars[0]}]"
                    speaker_map.setdefault(var_name, tag)
                    pending_dynamic_names.add(tag)
                    dynamic_aliases_map[tag].add(tag)
                continue

            if not self._valid_static_character_name(cleaned):
                continue
            speaker_map.setdefault(var_name, cleaned)
            result.names.add(cleaned)

        # 别名可能先于目标定义或成链（a = b, b = mom），多轮解析到稳定为止。
        for _ in range(4):
            resolved = False
            for var, target in alias_pairs:
                if var not in speaker_map and target in speaker_map:
                    speaker_map[var] = speaker_map[target]
                    resolved = True
            if not resolved:
                break

        if progress is not None:
            progress(f"已建立 {len(speaker_map)} 个角色映射，正在抽取台词…")

        # 第二遍：全局映射抽取台词与共现关系（含变量说话人与直接字面量说话人）。
        speaker_samples: dict[str, dict[str, str]] = defaultdict(dict)
        speaker_counts: Counter[str] = Counter()
        co_counters: dict[str, Counter] = defaultdict(Counter)
        text_variables: set[str] = set()
        total_files = max(1, len(contents))
        step = max(1, total_files // 8)

        scene_total = 0
        for position, (path, content) in enumerate(contents.items(), start = 1):
            for var_name in self.RE_VARIABLE_IN_TEXT.findall(content):
                result.preserves.add(f"[{var_name}]")
                text_variables.add(var_name)

            label_marks = [(match.start(), match.group(1)) for match in self.RE_LABEL.finditer(content)]
            label_starts = [item[0] for item in label_marks]
            scene_speakers: dict[str, list[str]] = defaultdict(list)
            scene_order: list[str] = []

            def record_line(speaker_name: str, quoted: str, start_pos: int) -> None:
                result.line_count += 1
                speaker_counts[speaker_name] += 1
                scene = self._scene_at(label_marks, label_starts, start_pos)
                if speaker_name not in scene_speakers[scene]:
                    scene_speakers[scene].append(speaker_name)
                if scene not in scene_order:
                    scene_order.append(scene)
                text = quoted[1:-1] if len(quoted) >= 2 else quoted
                sample = self.normalize_sample_line(text)
                if sample == "" or should_skip_text(sample):
                    return
                speaker_samples[speaker_name].setdefault(sample.casefold(), sample)

            for match in self.RE_DIALOGUE_LINE.finditer(content):
                speaker_var = match.group("speaker") or ""
                speaker_name = speaker_map.get(speaker_var, "")
                if speaker_name == "":
                    continue
                record_line(speaker_name, match.group("quote") or "", match.start())

            # 直接字面量说话人："Alice" "Hello!"
            for match in self.RE_LITERAL_DIALOGUE_LINE.finditer(content):
                raw_speaker = match.group("speaker_dq") or match.group("speaker_sq") or ""
                cleaned_speaker = self.clean_character_name(raw_speaker)
                if not cleaned_speaker:
                    continue
                pure_match = self.RE_PURE_INTERPOLATION.match(cleaned_speaker)
                if pure_match is not None:
                    dyn_var = pure_match.group(1)
                    tag = f"[{dyn_var}]"
                    result.preserves.add(tag)
                    default_val = string_vars.get(dyn_var, "")
                    if default_val and self._valid_literal_speaker_name(default_val):
                        result.names.add(default_val)
                        dynamic_aliases_map[default_val].add(tag)
                        record_line(default_val, match.group("quote") or "", match.start())
                    else:
                        pending_dynamic_names.add(tag)
                        dynamic_aliases_map[tag].add(tag)
                        record_line(tag, match.group("quote") or "", match.start())
                    continue
                if not self._valid_literal_speaker_name(cleaned_speaker):
                    continue
                result.names.add(cleaned_speaker)
                record_line(cleaned_speaker, match.group("quote") or "", match.start())

            for scene in scene_order:
                names = scene_speakers[scene]
                if len(names) < 2:
                    continue
                scene_total += 1
                for index, speaker in enumerate(names):
                    for other in names[index + 1:]:
                        co_counters[speaker][other] += 1
                        co_counters[other][speaker] += 1
            if progress is not None and (position % step == 0 or position == total_files):
                progress(
                    f"正在抽取台词 {position}/{total_files}，"
                    f"已累计 {result.line_count} 行、{len(speaker_counts)} 个角色"
                )

        # 有台词的说话人才是角色；只在 Character() 里出现、从未开口的多半是
        # 地名/界面标签（Dark Forest / The Unity / Time Recorder）。
        result.names &= set(speaker_counts)

        # 未查到默认值的动态变量说话人：若实际说满阈值台词，则保留为低置信度候选供 AI 推断真名。
        for dyn_name in sorted(pending_dynamic_names):
            if speaker_counts.get(dyn_name, 0) >= self.DYNAMIC_MIN_LINES:
                result.names.add(dyn_name)
                result.unresolved_dynamic_names.add(dyn_name)

        result.speaker_samples = {
            key: self.select_evenly(list(values.values()), self.MAX_SAMPLES_PER_NAME)
            for key, values in speaker_samples.items()
            if key
        }
        variables: dict[str, list[str]] = defaultdict(list)
        for var_name, speaker_name in speaker_map.items():
            if var_name in text_variables and speaker_name in result.names:
                variables[speaker_name].append(f"[{var_name}]")
        for speaker_name, tags in dynamic_aliases_map.items():
            if speaker_name in result.names:
                for tag in tags:
                    if tag not in variables[speaker_name]:
                        variables[speaker_name].append(tag)
        result.speaker_variables = {key: sorted(values) for key, values in variables.items()}
        result.dynamic_aliases = {
            key: sorted(tags)
            for key, tags in dynamic_aliases_map.items()
            if key in result.names and tags
        }
        result.co_occurrence = {
            key: dict(counter.most_common(self.CO_OCCURRENCE_LIMIT))
            for key, counter in co_counters.items()
            if key
        }
        result.scene_count = scene_total
        result.speaker_counts = dict(speaker_counts)

        if progress is not None:
            progress(f"已抽取 {result.line_count} 行台词，识别 {len(result.names)} 个角色")

        self.info(
            f"[CharacterScanner] 扫描完成：{result.file_count} 个文件 / "
            f"{result.line_count} 行台词 / {len(result.names)} 个角色"
        )
        self._remember(cache_key, fingerprint, result)
        return result

    @staticmethod
    def _scene_at(marks: list[tuple[int, str]], starts: list[int], position: int) -> str:
        """返回该位置所属的 label；位于文件开头等 label 之外时返回空串。"""
        index = bisect.bisect_right(starts, position) - 1
        return marks[index][1] if index >= 0 else ""

    def _remember(
        self,
        cache_key: str,
        fingerprint: tuple,
        result: ProjectCharacterScanResult,
    ) -> None:
        """写入扫描缓存，超出上限时淘汰最早写入的项。"""
        self._CACHE[cache_key] = (fingerprint, result)
        while len(self._CACHE) > self._CACHE_LIMIT:
            oldest = next(iter(self._CACHE))
            if oldest == cache_key:
                break
            self._CACHE.pop(oldest, None)

    @classmethod
    def _is_low_value_name(cls, name: str) -> bool:
        """过滤明显不是角色名的标签（界面文案、语气词、带编号的群众演员）。

        注意：这里**不**套用通用停用词表。Mom / Mama / Fatty 这类称呼在
        Ren'Py 游戏里常常是具体角色的固定标签，被停用词误杀会让角色卡缺人；
        真正要挡的是 Soldier / Woman / Unknown 这种「群体或占位」标签。
        """
        cleaned = name.strip()
        if cleaned == "":
            return True
        if cls.RE_DIGITS.search(cleaned):
            return True
        if any(char in cleaned for char in "#[]{}<>"):
            return True
        folded = cleaned.casefold()
        if folded in cls._GENERIC_SPEAKER_LABELS:
            return True
        # 群体编号标签（School Girls #1 已在数字规则里被挡，这里兜底 "School Girls"）。
        if folded.startswith("school girl"):
            return True
        return False

    @classmethod
    def worldbook_from_config(cls, config: Any) -> dict[str, str]:
        """正式世界观优先，空字段再用生成草稿补齐。"""
        official = normalize_worldbook(getattr(config, "renpy_workbench_worldbook_data", {}) or {})
        draft = normalize_worldbook(getattr(config, "renpy_workbench_generated_worldbook_draft", {}) or {})
        return {
            key: official.get(key, "") or draft.get(key, "")
            for key in official
        }

    @classmethod
    def _accept_worldbook_name(cls, raw: str) -> str:
        name = cls.clean_character_name(raw)
        if not name or cls._is_low_value_name(name):
            return ""
        if name.casefold() in cls._WORLDBOOK_NAME_STOPWORDS:
            return ""
        if name.casefold() in {world_field.casefold() for world_field in cls.WORLDBOOK_NAME_FIELDS}:
            return ""
        if not cls.looks_like_character_name(name) and not any("\u4e00" <= ch <= "\u9fff" for ch in name):
            # 引号/「名叫」抽出的全小写拉丁名仍可能是人名。
            if not re.fullmatch(r"[A-Za-z][A-Za-z'’\-]*(?:[ \t]+[A-Za-z][A-Za-z'’\-]*){0,2}", name):
                return ""
        if len(name) > 40:
            return ""
        return name

    @classmethod
    def collect_worldbook_character_names(cls, worldbook: Any) -> list[str]:
        """从世界观叙述字段抽取人名，供低置信度候选使用。"""
        normalized = normalize_worldbook(worldbook)
        found: list[str] = []
        seen: set[str] = set()

        def add(raw: str) -> None:
            name = cls._accept_worldbook_name(raw)
            if not name:
                return
            key = name.casefold()
            if key in seen:
                return
            seen.add(key)
            found.append(name)

        for world_field in cls.WORLDBOOK_NAME_FIELDS:
            text = normalized.get(world_field, "")
            if not text:
                continue
            for match in cls.RE_WORLDBOOK_QUOTED_NAME.finditer(text):
                add(match.group(1))
            for match in cls.RE_WORLDBOOK_NAMED.finditer(text):
                add(match.group(1))
            for match in cls.RE_WORLDBOOK_LABELED.finditer(text):
                add(match.group(1))
            for match in cls.RE_WORLDBOOK_SPEECH.finditer(text):
                add(match.group(1))
            for match in cls.RE_WORLDBOOK_IS_A.finditer(text):
                add(match.group(1))
            for match in cls.RE_WORLDBOOK_LIST_NAME.finditer(text):
                add(match.group(1))
            for match in cls.RE_WORLDBOOK_COLON_NAME.finditer(text):
                add(match.group(1))
            for match in cls.RE_WORLDBOOK_LATIN_NAME.finditer(text):
                add(match.group(1))
        return found

    def collect_glossary_character_names(self, config: Config) -> dict[str, str]:
        """从术语表中提取角色类条目。"""
        result: dict[str, str] = {}
        for item in getattr(config, "glossary_data", []) or []:
            if not isinstance(item, dict):
                continue

            src = self.clean_character_name(item.get("src", ""))
            if src == "":
                continue

            item_type = normalize_text(item.get("type", ""))
            item_info = normalize_text(item.get("info", ""))
            if "角色" not in item_type and "角色" not in item_info and "角色名" not in item_info:
                continue

            result[src] = normalize_text(item.get("dst", ""))
        return result

    def build_candidates(
        self,
        config: Config,
        items: list[CacheItem],
        project_root: str | Path | None,
        progress: ScanProgress | None = None,
        *,
        force_rescan: bool = False,
        worldbook: Any = None,
    ) -> list[CharacterCandidate]:
        """基于配置、缓存条目、项目源码和世界观构建角色候选。"""
        scan = (
            self.scan_project(project_root, progress = progress, force_rescan = force_rescan)
            if project_root
            else ProjectCharacterScanResult()
        )
        glossary_names = self.collect_glossary_character_names(config)
        resolved_worldbook = (
            worldbook
            if worldbook is not None
            else self.worldbook_from_config(config)
        )
        worldbook_names = self.collect_worldbook_character_names(resolved_worldbook)

        item_samples: dict[str, list[str]] = defaultdict(list)
        item_counts: Counter[str] = Counter()
        item_co: dict[str, Counter[str]] = defaultdict(Counter)
        file_speakers: dict[str, list[str]] = defaultdict(list)

        for item in items:
            name = self.clean_character_name(item.get_first_name_src())
            if name == "" or should_skip_text(name):
                continue

            src = self.normalize_sample_line(item.get_src())
            item_counts[name] += 1
            file_speakers[item.get_file_path()].append(name)
            if src != "":
                item_samples[name].append(src)

        for names in file_speakers.values():
            unique_names = list(dict.fromkeys(names))
            for name in unique_names:
                for other in unique_names:
                    if other != name:
                        item_co[name][other] += 1

        names: set[str] = set(glossary_names.keys())
        names.update(scan.names)
        names.update({name for name in item_counts if name})
        names = {
            self.clean_character_name(name)
            for name in names
            if self.clean_character_name(name) != ""
        }
        existing_folded = {name.casefold() for name in names}
        worldbook_only: set[str] = set()
        for worldbook_name in worldbook_names:
            folded = worldbook_name.casefold()
            if folded in existing_folded:
                continue
            names.add(worldbook_name)
            existing_folded.add(folded)
            worldbook_only.add(folded)

        # 源码模式解析出的条目没有 name_src（item_counts 全为 0），排序必须以
        # 源码扫描的真实台词行数为准，否则世界观拿到的「高频角色」只是字母序。
        def line_count(value: str) -> int:
            return max(scan.speaker_counts.get(value, 0), item_counts.get(value, 0))

        limit = self.CANDIDATE_SAMPLE_LIMIT
        relation_edges = self.mine_relations(scan, project_root, progress = progress)
        avatar_index = self.avatar_index(project_root)
        candidates: list[CharacterCandidate] = []
        for name in sorted(names, key = lambda value: (-line_count(value), value.casefold())):
            sample_lines = self.select_evenly(normalize_text_list(scan.speaker_samples.get(name, [])), limit)
            if len(sample_lines) < limit:
                seen = {line.casefold() for line in sample_lines}
                extra = [line for line in normalize_text_list(item_samples.get(name, [])) if line.casefold() not in seen]
                sample_lines += self.select_evenly(extra, limit - len(sample_lines))

            # 同场证据以 label 级共现为准；缓存条目的文件级共现只补进提示词名单，
            # 不计权重——同文件不等于同场，拿来连边会把图谱糊成毛线团。
            weights = {
                other: hits
                for other, hits in scan.co_occurrence.get(name, {}).items()
                if other != name and hits > 0
            }
            co_names = normalize_text_list(
                list(weights) + [other for other, _ in item_co.get(name, Counter()).most_common(8)]
            )
            count = line_count(name)

            dyn_aliases = list(scan.dynamic_aliases.get(name, []))
            candidate = CharacterCandidate(
                name = name,
                aliases = [tag for tag in dyn_aliases if tag != name],
                match_keywords = normalize_text_list([name] + dyn_aliases + scan.speaker_variables.get(name, [])),
                sample_lines = sample_lines,
                related_names = co_names[:8],
                related_weights = dict(list(weights.items())[:self.CO_OCCURRENCE_LIMIT]),
                name_translation = glossary_names.get(name, ""),
                line_count = count,
                sample_count = count,
                low_confidence = (
                    (name in scan.unresolved_dynamic_names)
                    or (max(count, len(sample_lines)) < self.LOW_CONFIDENCE_LINES)
                    or (name.casefold() in worldbook_only)
                ),
                relations = relation_edges.get(name, []),
                avatar = self.resolve_avatar(avatar_index, name, scan.speaker_variables.get(name, [])),
            )
            candidates.append(candidate)

        return candidates

    # ------------------------------------------------------- 关系与头像（纯本地）
    @classmethod
    def mine_relations(
        cls,
        scan: ProjectCharacterScanResult,
        project_root: str | Path | None,
        progress: ScanProgress | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        """用规则挖关系边，按 from 角色分组返回；不调 AI、不联网。

        规则只在源码里找「称谓词 + 同场景同名变量」，所以对不上任何角色时
        返回空字典即可，不影响扫描主流程。
        """
        if project_root is None or not scan.names:
            return {}
        game_dir = cls._game_dir(project_root)
        if game_dir is None:
            return {}
        if progress is not None:
            progress("正在按称谓规则挖掘人物关系…")
        try:
            rows = RelationMiner.mine(game_dir, set(scan.names))
        except Exception as exc:  # 规则挖掘失败不能拖垮角色扫描
            cls().warning("[CharacterScanner] 关系挖掘失败，跳过", exc)
            return {}

        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            samples = [str(item) for item in list(row.samples or []) if str(item).strip()]
            grouped[row.from_name].append({
                "target": row.to_name,
                "relation": row.relation,
                "category": row.category,
                # note 保留首条证据，兼容旧前端只读 note 的显示方式；
                # samples/count 才是模型复核真正用得上的完整证据。
                "note": "证据：" + (samples[0] if samples else ""),
                "source": RELATION_SOURCE_RULE,
                "count": max(int(getattr(row, "count", 1) or 1), 1),
                "samples": samples[:RELATION_SAMPLE_LIMIT],
                # 章节证据原样透传：时间线按它画「这条关系出现在哪几章」。
                "chapters": [
                    {
                        "file": str(chapter.get("file", "")),
                        "line": max(int(chapter.get("line") or 1), 1),
                        "count": max(int(chapter.get("count") or 1), 1),
                        "samples": [
                            str(text)
                            for text in list(chapter.get("samples") or [])[:RELATION_CHAPTER_SAMPLE_LIMIT]
                            if str(text).strip()
                        ],
                    }
                    for chapter in list(getattr(row, "chapters", []) or [])[:RELATION_CHAPTER_LIMIT]
                    if str(chapter.get("file", "")).strip() != ""
                ],
            })
        cls().info(f"[CharacterScanner] 规则关系 {len(rows)} 条 / {len(grouped)} 个角色")
        return dict(grouped)

    @classmethod
    def avatar_index(cls, project_root: str | Path | None) -> AvatarResolver.AvatarIndex | None:
        """取头像索引（按 game 目录缓存）；工程不可读时返回 None。"""
        if project_root is None:
            return None
        game_dir = cls._game_dir(project_root)
        if game_dir is None:
            return None
        try:
            return AvatarResolver.resolve(game_dir)
        except Exception as exc:
            cls().warning("[CharacterScanner] 头像索引建立失败，跳过", exc)
            return None

    @classmethod
    def resolve_avatar(
        cls,
        index: AvatarResolver.AvatarIndex | None,
        name: str,
        aliases: Sequence[str] = (),
    ) -> dict[str, Any] | None:
        """按名字取头像；没有合适图片时返回 None，由前端画首字色块。

        aliases 传该角色的 Ren'Py 变量名：美术文件常按变量名命名
        （`Flower Fairy` 的图叫 `face_ffairy.webp`），变量名来自 Character 定义，
        是确定的对应关系。
        """
        if index is None:
            return None
        try:
            avatar = index.lookup(name, aliases)
        except Exception as exc:
            cls().warning(f"[CharacterScanner] 头像解析失败：{name}", exc)
            return None
        return avatar.as_dict() if avatar is not None else None

    @staticmethod
    def _game_dir(project_root: str | Path) -> Path | None:
        """工程根目录或 game 目录都能接受，返回真实的 game 目录。"""
        try:
            root = Path(project_root)
        except (TypeError, ValueError):
            return None
        game_dir = root if root.name.lower() == "game" else root / "game"
        return game_dir if game_dir.is_dir() else None
