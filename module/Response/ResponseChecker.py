import re
from base.compat import StrEnum

from base.Base import Base
from base.BaseLanguage import BaseLanguage
from module.Text.TextHelper import TextHelper
from module.Text.TextBase import TextBase
from module.Text.SkipRules import (
    KEEP_AS_IS_UPPERCASE,
    RE_UPPERCASE_ACRONYM_CANDIDATE,
)
from module.Cache.CacheItem import CacheItem
from module.Config import Config
from module.Filter.RuleFilter import RuleFilter
from module.Filter.LanguageFilter import LanguageFilter
from module.TextProcessor import TextProcessor

class ResponseChecker(Base):

    class Error(StrEnum):

        NONE = "NONE"
        UNKNOWN = "UNKNOWN"
        FAIL_DATA = "FAIL_DATA"
        FAIL_LINE_COUNT = "FAIL_LINE_COUNT"
        LINE_ERROR_KANA = "LINE_ERROR_KANA"
        LINE_ERROR_HANGEUL = "LINE_ERROR_HANGEUL"
        LINE_ERROR_FAKE_REPLY = "LINE_ERROR_FAKE_REPLY"
        LINE_ERROR_EMPTY_LINE = "LINE_ERROR_EMPTY_LINE"
        LINE_ERROR_MIXED_LANGUAGE = "LINE_ERROR_MIXED_LANGUAGE"
        LINE_ERROR_SIMILARITY = "LINE_ERROR_SIMILARITY"
        LINE_ERROR_DEGRADATION = "LINE_ERROR_DEGRADATION"

    LINE_ERROR: tuple[StrEnum] = (
        Error.LINE_ERROR_KANA,
        Error.LINE_ERROR_HANGEUL,
        Error.LINE_ERROR_FAKE_REPLY,
        Error.LINE_ERROR_EMPTY_LINE,
        Error.LINE_ERROR_MIXED_LANGUAGE,
        Error.LINE_ERROR_SIMILARITY,
        Error.LINE_ERROR_DEGRADATION,
    )

    # 重试次数阈值
    RETRY_COUNT_THRESHOLD: int = 2

    # 退化检测规则
    RE_DEGRADATION = re.compile(r"(.{1,3})\1{16,}", flags = re.IGNORECASE)
    # 任意长度的重复段，单位 1~3 字符。用来量原文/译文各自最长重复了多少字符。
    RE_REPEAT_RUN = re.compile(r"(.{1,3}?)\1+", flags = re.IGNORECASE)
    # 行级余量必须比流式检测的 SOURCE_REPEAT_MARGIN（16）小，
    # 否则流式放过去、行级也放过去，失控输出会直接写回文件。
    REPEAT_SOURCE_SCALE: int = 2
    REPEAT_SOURCE_MARGIN: int = 4
    # 拟声/纯重复：可选 1 个前缀 + 1~3 字符单元至少再重复 2 次 + 可选 1 个后缀。
    RE_ONOMATOPOEIA = re.compile(r"^.?(?P<u>.{1,3})(?P=u){2,}.?$", flags = re.IGNORECASE)
    # 代码/条件表达式（不应要求“必须翻译”）。只认真正的比较/逻辑运算符：
    # 自然语言里的 and/or/not 是常见单词（如 “not ugly”、“and then”），
    # 不能据此把整句判成结构文本而跳过翻译。
    RE_LOGIC_EXPRESSION = re.compile(
        r"(==|!=|<=|>=|&&|\|\|)",
        flags = re.IGNORECASE,
    )
    # 标识符/版本号/资源键：必须含数字或下划线，避免把 “Dance.”、
    # “Annoyed.” 这类“单词+句号”的自然语言误判成标识符而跳过翻译。
    RE_IDENTIFIER_WITH_SYMBOL = re.compile(
        r"^[A-Za-z_][A-Za-z0-9_.:-]*[0-9_][A-Za-z0-9_.:-]*$",
        flags = re.IGNORECASE,
    )
    # 常见按键名与组合键（Shift+A / Ctrl+Alt+Delete / F5）
    RE_KEY_NAME = re.compile(
        r"^(?:"
        r"(?:Ctrl|Alt|Shift|Win|Cmd|Meta)(?:\+(?:Ctrl|Alt|Shift|Win|Cmd|Meta))*(?:\+[A-Za-z0-9]+)?"
        r"|Esc|Enter|Tab|Space|Backspace|Delete|Insert|Home|End|PageUp|PageDown|Up|Down|Left|Right|F\d{1,2}"
        r")$",
        flags = re.IGNORECASE,
    )
    # 模型按提示词输出的翻译失败标记。这不是“相似度高”，应优先归类为异常回复。
    RE_TRANSLATION_ERROR_MARKER = re.compile(
        r"\[!!!\s*TRANSLATION ERROR\b.*?!!!\]",
        flags = re.IGNORECASE,
    )
    # 模型把系统提示词的段落当成译文填回来（多个连续 request_index 各拿一段）。
    # 段落标题取自 resource/prompt/<语言>/*.txt 的首行与控制字符示例前缀，
    # 改动那些文件的标题时要同步这里。译文一旦命中就是异常回复，必须重试，
    # 否则提示词会被写进游戏翻译文件。
    RE_PROMPT_ECHO = re.compile(
        r"(?:^|\n)\s*(?:#{1,4}\s*)?(?:"
        r"基础模式\s*[：:]"
        r"|不可覆盖的工程协议"
        r"|输出协议\s*[：:]"
        r"|写作风格\s*[：:]"
        r"|控制字符示例\s*[：:]"
        r"|需要原样保留的控制字符示例\s*[：:]"
        r"|Base\s+Mode\s*[：:]"
        r"|Non-Overridable\s+Engineering\s+Protocol"
        r"|Output\s+Protocol\s*[：:]"
        r"|Writing\s+Style\s*[：:]"
        r"|Control\s+Characters\s+Samples\s*[：:]"
        r"|Control\s+character\s+examples\s+that\s+must\s+be\s+preserved\s*[：:]"
        r")",
        flags = re.IGNORECASE,
    )
    # 只有来源明确的姓名/角色名才允许原样保留，避免按单词形态误放行 UI 文本。
    EXPLICIT_PROPER_NOUN_MARKERS: tuple[str, ...] = (
        "角色",
        "人名",
        "姓名",
        "character",
        "person",
        "name",
        "npc",
    )
    # 行内占位符一致性检查
    RE_PRESERVE_TOKEN = re.compile(r"_RENPYBOX_\d+_\d+_|<v\d+/>", flags = re.IGNORECASE)
    RE_MULTI_SPACE = re.compile(r"\s+")
    RE_IGNORE_SEGMENTS = re.compile(r"\[[^\]\n]*\]|\{[^}\n]*\}")
    RE_LATIN_FRAGMENT = re.compile(r"[A-Za-z]{2,}")
    RE_CAMEL_CASE_TOKEN = re.compile(r"^[a-z]+[A-Z][A-Za-z]*$")
    RE_CAPITALIZED_LATIN_TOKEN = re.compile(r"^[A-Z][A-Za-z'\-]{2,}$")

    def __init__(self, config: Config, items: list[CacheItem]) -> None:
        super().__init__()

        # 初始化
        self.items = items
        self.config = config

    # 检查
    def check(
        self,
        srcs: list[str],
        dsts: list[str],
        text_type: CacheItem.TextType,
        line_items: list[CacheItem | None] | None = None,
    ) -> list[str]:
        # 数据解析失败
        if len(dsts) == 0 or all(v == "" or v == None for v in dsts):
            return [__class__.Error.FAIL_DATA] * len(srcs)

        # 单条目达到重试阈值后，允许放宽部分容易误判的行级检查，
        # 但“原文照抄 / 空译文 / 明显退化”等硬错误仍然保留，避免直接写回未翻译内容。
        threshold_reached = (
            len(self.items) == 1
            and self.items[0].get_retry_count() >= __class__.RETRY_COUNT_THRESHOLD
        )

        # 行数检查
        if len(srcs) != len(dsts):
            return [__class__.Error.FAIL_LINE_COUNT] * len(srcs)

        # 逐行检查
        checks = self.check_lines(srcs, dsts, text_type, line_items = line_items)
        if threshold_reached:
            checks = self.relax_checks_after_retry_threshold(srcs, dsts, checks)
        if any(v != __class__.Error.NONE for v in checks):
            return checks

        # 默认无错误
        return [__class__.Error.NONE] * len(srcs)

    # 逐行检查错误
    def check_lines(
        self,
        srcs: list[str],
        dsts: list[str],
        text_type: CacheItem.TextType,
        line_items: list[CacheItem | None] | None = None,
    ) -> list[Error]:
        checks: list[__class__.Error] = []
        line_items = self.resolve_line_items(srcs, line_items)
        for src, dst, item in zip(srcs, dsts, line_items):
            src = src.strip()
            dst = dst.strip()

            # 原文不为空而译文为空时，判断为错误翻译
            if src != "" and dst == "":
                checks.append(__class__.Error.LINE_ERROR_EMPTY_LINE)
                continue

            # 提示词回显必须在规则/语言过滤之前判定：那两个过滤器命中就直接
            # 放行，会让被填进提示词段落的条目当成“正确翻译”写进游戏文件。
            # 原文本身若是提示词标题，则允许它的正常翻译，不把标题误判为回显。
            if self.has_prompt_echo(dst) and not self.has_prompt_echo(src):
                checks.append(__class__.Error.LINE_ERROR_FAKE_REPLY)
                continue

            # 原文内容符合规则过滤条件时，判断为正确翻译
            if RuleFilter.filter(src) == True:
                checks.append(__class__.Error.NONE)
                continue

            # 原文内容符合语言过滤条件时，判断为正确翻译
            if LanguageFilter.filter(src, self.config.source_language) == True:
                checks.append(__class__.Error.NONE)
                continue

            # 行内占位符必须成对且一一对应，避免半截占位符写回文件。
            src_preserves = __class__.RE_PRESERVE_TOKEN.findall(src)
            dst_preserves = __class__.RE_PRESERVE_TOKEN.findall(dst)
            if src_preserves != []:
                if sorted(src_preserves) != sorted(dst_preserves):
                    checks.append(__class__.Error.LINE_ERROR_FAKE_REPLY)
                    continue
            elif __class__.RE_PRESERVE_TOKEN.search(dst) is not None:
                checks.append(__class__.Error.LINE_ERROR_FAKE_REPLY)
                continue

            if self.has_translation_error_marker(dst):
                checks.append(__class__.Error.LINE_ERROR_FAKE_REPLY)
                continue

            # 相似度与退化判断前先去掉保护占位符，避免被大段占位符误判。
            src_compare = self.normalize_for_compare(src)
            dst_compare = self.normalize_for_compare(dst)
            src_nontranslatable_hint = src_compare

            # 译文仍须达到 RE_DEGRADATION（≥17 次重复）才可能是退化；
            # 若该重复能被原文解释（复现或扩写到 2 倍 +4 字符），则不算退化。
            if (
                __class__.RE_DEGRADATION.search(dst_compare) != None
                and self.is_repeat_explained_by_source(src_compare, dst_compare) == False
            ):
                checks.append(__class__.Error.LINE_ERROR_DEGRADATION)
                continue

            # 排除代码保护规则覆盖的文本以后再继续进行检查
            rule: re.Pattern = TextProcessor(self.config, None).get_re_sample(
                custom = self.config.text_preserve_enable,
                text_type = text_type,
            )
            if rule is not None:
                src_compare = rule.sub("", src_compare)
                dst_compare = rule.sub("", dst_compare)

            # 如果排除代码段后没有有效文本，则无需做相似度判断
            src_compare = self.normalize_for_compare(src_compare)
            dst_compare = self.normalize_for_compare(dst_compare)
            if src_compare == "" or dst_compare == "":
                checks.append(__class__.Error.NONE)
                continue

            if self.has_mixed_language_leakage(src, dst):
                checks.append(__class__.Error.LINE_ERROR_MIXED_LANGUAGE)
                continue

            # 当原文语言为日语，且译文中包含平假名或片假名字符时，判断为 假名残留
            if self.config.source_language == BaseLanguage.Enum.JA and (TextHelper.JA.any_hiragana(dst_compare) or TextHelper.JA.any_katakana(dst_compare)):
                checks.append(__class__.Error.LINE_ERROR_KANA)
                continue

            # 当原文语言为韩语，且译文中包含谚文字符时，判断为 谚文残留
            if self.config.source_language == BaseLanguage.Enum.KO and TextHelper.KO.any_hangeul(dst_compare):
                checks.append(__class__.Error.LINE_ERROR_HANGEUL)
                continue

            # 判断是否包含或相似
            is_similar = self.has_high_similarity(src_compare, dst_compare)

            # 只有结构性文本或有明确来源的专有名才允许原样保留。
            if is_similar and self.is_preserve_allowed(src_nontranslatable_hint, dst, item):
                checks.append(__class__.Error.NONE)
                continue

            if is_similar:
                # 日翻中时，只有译文至少包含一个平假名或片假名字符时，才判断为 相似
                if self.config.source_language == BaseLanguage.Enum.JA and self.config.target_language == BaseLanguage.Enum.ZH:
                    if TextHelper.JA.any_hiragana(dst_compare) or TextHelper.JA.any_katakana(dst_compare):
                        checks.append(__class__.Error.LINE_ERROR_SIMILARITY)
                        continue
                # 韩翻中时，只有译文至少包含一个谚文字符时，才判断为 相似
                elif self.config.source_language == BaseLanguage.Enum.KO and self.config.target_language == BaseLanguage.Enum.ZH:
                    if TextHelper.KO.any_hangeul(dst_compare):
                        checks.append(__class__.Error.LINE_ERROR_SIMILARITY)
                        continue
                # 其他情况，只要原文译文相同或相似就可以判断为 相似
                else:
                    checks.append(__class__.Error.LINE_ERROR_SIMILARITY)
                    continue

            # 默认为无错误
            checks.append(__class__.Error.NONE)

        # 返回结果
        return checks

    def resolve_line_items(
        self,
        srcs: list[str],
        line_items: list[CacheItem | None] | None,
    ) -> list[CacheItem | None]:
        """为每条预处理后的原文补充来源条目，用于显式姓名/术语判断。"""
        if line_items is not None and len(line_items) == len(srcs):
            return line_items
        if len(self.items) == len(srcs):
            return list(self.items)
        if len(self.items) == 1:
            return [self.items[0]] * len(srcs)
        return [None] * len(srcs)

    @classmethod
    def normalize_for_compare(cls, text: str) -> str:
        if not isinstance(text, str):
            return ""

        # 去掉保护占位符，并压缩多余空白，避免影响后续相似度判断。
        text = cls.RE_PRESERVE_TOKEN.sub("", text)
        text = cls.RE_MULTI_SPACE.sub(" ", text)
        return text.strip()

    @classmethod
    def has_translation_error_marker(cls, text: str) -> bool:
        if not isinstance(text, str):
            return False
        return cls.RE_TRANSLATION_ERROR_MARKER.search(text) is not None

    @classmethod
    def has_prompt_echo(cls, text: str) -> bool:
        """译文里出现系统提示词段落标题时判为回显。

        模型偶尔会把提示词各段当成待填内容，按 request_index 逐条填回来。
        这类响应长度远超原文，相似度检查因长度比越界而提前放行，必须单独拦。
        """
        if not isinstance(text, str) or text.strip() == "":
            return False
        return cls.RE_PROMPT_ECHO.search(text) is not None

    @classmethod
    def has_high_similarity(cls, src: str, dst: str) -> bool:
        if not isinstance(src, str) or not isinstance(dst, str):
            return False

        # 先剥离 Ren'Py 占位符 [name] 与标签 {b} 等再比较，
        # 否则译文中保留的占位符/变量会让相似度虚高，把正常译文误判为“原文照抄”。
        src = cls.RE_IGNORE_SEGMENTS.sub("", src).strip()
        dst = cls.RE_IGNORE_SEGMENTS.sub("", dst).strip()
        if src == "" or dst == "":
            return False

        if src == dst:
            return True

        len_ratio = len(dst) / max(1, len(src))
        if len_ratio < 0.3 or len_ratio > 3.0:
            return False

        # 两串连一个字符都不共有时，后面三步必然全 False，可以直接收口：
        #   · 子串包含 `src in dst`：非空的 src 是 dst 的子串就必然共用字符；
        #   · SequenceMatcher.ratio()：匹配块长度至少为 1，没有公共字符就没有匹配块；
        #   · 2-gram Jaccard：公共 2-gram 蕴含公共字符。
        # 实测真实项目 57564 对里 62% 落在这里（中日文与英文互不相交），
        # 整轮从 3.9s 降到 2.0s，真值集合逐项完全一致。
        if not (set(src) & set(dst)):
            return False

        src_has_cjk = any(c in TextBase.CJK_SET for c in src)
        dst_has_cjk = any(c in TextBase.CJK_SET for c in dst)
        if src_has_cjk and dst_has_cjk:
            if src in dst and len(src) / max(1, len(dst)) > 0.85:
                return True
            if dst in src and len(dst) / max(1, len(src)) > 0.85:
                return True
        else:
            # 非 CJK 文本同样需要长度门槛，否则 "v1" ⊂ "版本 v1.0" 之类会被误判为相似。
            if src in dst and len(src) / max(1, len(dst)) > 0.85:
                return True
            if dst in src and len(dst) / max(1, len(src)) > 0.85:
                return True

        if TextHelper.check_similarity_by_sequence(src, dst) > 0.90:
            return True

        if TextHelper.check_similarity_by_ngram_jaccard(src, dst) > 0.85:
            return True

        return False

    @classmethod
    def normalize_preserve_key(cls, text: str) -> str:
        """标准化用于“是否允许原样保留”的精确匹配文本。"""
        if not isinstance(text, str):
            return ""
        text = cls.normalize_for_compare(text)
        text = text.strip().strip("\"'“”‘’")
        return text.casefold()

    @classmethod
    def _strip_for_mixed_language_check(cls, text: str) -> str:
        if not isinstance(text, str):
            return ""

        text = cls.RE_PRESERVE_TOKEN.sub("", text)
        text = cls.RE_IGNORE_SEGMENTS.sub("", text)
        text = cls.RE_MULTI_SPACE.sub(" ", text)
        return text.strip()

    @classmethod
    def _is_suspicious_latin_fragment(cls, fragment: str) -> bool:
        if not isinstance(fragment, str):
            return False
        if len(fragment) < 2:
            return False
        if fragment.isupper():
            return False
        if cls.RE_CAPITALIZED_LATIN_TOKEN.fullmatch(fragment) is not None:
            return False
        if cls.RE_CAMEL_CASE_TOKEN.fullmatch(fragment) is not None:
            return False
        return any(ch.islower() for ch in fragment)

    @classmethod
    def has_mixed_language_leakage(cls, src: str, dst: str) -> bool:
        clean_src = cls._strip_for_mixed_language_check(src)
        clean_dst = cls._strip_for_mixed_language_check(dst)

        if clean_src == "" or clean_dst == "":
            return False
        if TextHelper.CJK.any(clean_dst) == False or TextHelper.Latin.any(clean_dst) == False:
            return False

        source_tokens = [
            token.lower()
            for token in cls.RE_LATIN_FRAGMENT.findall(clean_src)
            if len(token) >= 2
        ]
        if source_tokens == []:
            return False

        suspicious_count = 0
        suspicious_chars = 0

        for match in cls.RE_LATIN_FRAGMENT.finditer(clean_dst):
            fragment = match.group(0)
            if cls._is_suspicious_latin_fragment(fragment) == False:
                continue

            prev_char = clean_dst[match.start() - 1] if match.start() > 0 else ""
            next_char = clean_dst[match.end()] if match.end() < len(clean_dst) else ""
            touches_cjk = (
                (prev_char != "" and TextHelper.CJK.char(prev_char))
                or (next_char != "" and TextHelper.CJK.char(next_char))
            )
            if touches_cjk == False:
                continue

            fragment_lower = fragment.lower()
            overlaps_source = any(
                fragment_lower in token or token in fragment_lower
                for token in source_tokens
            )
            if overlaps_source == False and len(fragment) < 4:
                continue

            suspicious_count += 1
            suspicious_chars += len(fragment)

        return suspicious_count >= 2 or suspicious_chars >= 4

    @classmethod
    def relax_checks_after_retry_threshold(
        cls,
        srcs: list[str],
        dsts: list[str],
        checks: list[Error],
    ) -> list[Error]:
        """达到重试阈值后，仅放宽部分可能的误判，不放行明显未翻译结果。"""
        relaxed: list[ResponseChecker.Error] = []
        for src, dst, error in zip(srcs, dsts, checks):
            if error in cls.LINE_ERROR and cls.should_keep_line_error_after_retry_threshold(src, dst, error) == False:
                relaxed.append(cls.Error.NONE)
            else:
                relaxed.append(error)
        return relaxed

    @classmethod
    def should_keep_line_error_after_retry_threshold(cls, src: str, dst: str, error: Error) -> bool:
        """达到重试阈值后，判断哪些行级错误仍必须保留。"""
        if error in (
            cls.Error.LINE_ERROR_EMPTY_LINE,
            cls.Error.LINE_ERROR_KANA,
            cls.Error.LINE_ERROR_HANGEUL,
            cls.Error.LINE_ERROR_DEGRADATION,
            cls.Error.LINE_ERROR_FAKE_REPLY,
            cls.Error.LINE_ERROR_MIXED_LANGUAGE,
        ):
            return True

        if error != cls.Error.LINE_ERROR_SIMILARITY:
            return False

        src_compare = cls.normalize_for_compare(src).casefold()
        dst_compare = cls.normalize_for_compare(dst).casefold()
        if src_compare == "" or dst_compare == "":
            return True

        # 对于”完全照抄 / 明显包含原文”的情况，仍视为未翻译。
        if src_compare == dst_compare:
            return True
        if TextHelper.check_similarity_by_sequence(src_compare, dst_compare) > 0.92:
            return True
        return False

    def is_preserve_allowed(
        self,
        src: str,
        dst: str,
        item: CacheItem | None = None,
    ) -> bool:
        """判断相似文本是否可接受为原样保留。"""
        if self.is_structural_text(src):
            return True
        # 拟声/纯重复条目没有可翻译语义，模型原样返回应视为保留而不是漏翻。
        if self.is_onomatopoeia_text(src):
            return True
        return self.is_explicit_proper_noun(src, dst, item)

    @classmethod
    def longest_repeat_chars(cls, text) -> int:
        """返回 RE_REPEAT_RUN 在 text 里最长匹配的字符数；非 str 或没有匹配返回 0。"""
        if not isinstance(text, str):
            return 0

        longest = 0
        for matched in cls.RE_REPEAT_RUN.finditer(text):
            length = len(matched.group(0))
            if length > longest:
                longest = length
        return longest

    @classmethod
    def is_repeat_explained_by_source(cls, src, dst) -> bool:
        """译文最长重复是否能被原文解释（允许扩写到 2 倍 +4 字符）。"""
        return cls.longest_repeat_chars(dst) <= (
            cls.longest_repeat_chars(src) * cls.REPEAT_SOURCE_SCALE + cls.REPEAT_SOURCE_MARGIN
        )

    @classmethod
    def is_onomatopoeia_text(cls, text) -> bool:
        """判断是否为拟声/纯重复条目，允许原样保留。"""
        if not isinstance(text, str):
            return False

        cleaned = cls.RE_PRESERVE_TOKEN.sub("", text)
        cleaned = cls.RE_IGNORE_SEGMENTS.sub("", cleaned)
        cleaned = cleaned.strip()
        if cleaned == "":
            return False
        if any(ch.isspace() for ch in cleaned):
            return False

        core = "".join(ch for ch in cleaned if ch.isalpha())
        if core == "":
            return False
        return cls.RE_ONOMATOPOEIA.fullmatch(core) is not None

    @classmethod
    def is_structural_text(cls, text: str) -> bool:
        """代码、按键、标识符等结构性文本允许原样保留。"""
        s = text.strip()
        if s == "":
            return True

        # 纯数字/标点/符号没有可翻译内容（如 “123”“...”“!!!”）。
        if not any(ch.isalpha() for ch in s):
            return True

        # 单个大写字母是游戏里的按键提示（如 H / S / V）；I、A 可能是自然语言，排除。
        if len(s) == 1 and s.isascii() and s.isalpha() and s.isupper() and s not in {"I", "A"}:
            return True

        # 逻辑表达式（含变量、比较符、布尔运算）
        if cls.RE_LOGIC_EXPRESSION.search(s) is not None and re.search(r"[A-Za-z_]\w*", s) is not None:
            return True

        # 标识符、版本号、资源键（如 DesertStalkerEA-100001）
        if cls.RE_IDENTIFIER_WITH_SYMBOL.fullmatch(s) is not None:
            return True

        # 常见按键名
        if cls.RE_KEY_NAME.fullmatch(s) is not None:
            return True

        if (
            RE_UPPERCASE_ACRONYM_CANDIDATE.fullmatch(s) is not None
            and s in KEEP_AS_IS_UPPERCASE
        ):
            return True

        # 邮箱/句柄类文本（如 Karl Casey @ White Bat Audio）
        if "@" in s and not s.startswith("@"):
            return True

        return False

    def is_explicit_proper_noun(
        self,
        src: str,
        dst: str,
        item: CacheItem | None = None,
    ) -> bool:
        """只根据姓名字段或术语表类别放行人名/角色名。"""
        src_key = self.normalize_preserve_key(src)
        if src_key == "":
            return False

        if item is not None:
            for name in self.iter_item_name_sources(item):
                if src_key == self.normalize_preserve_key(name):
                    return True

        for glossary_item in self.config.glossary_data or []:
            if self.is_glossary_proper_noun_entry(glossary_item) == False:
                continue
            glossary_src = str(glossary_item.get("src", "") or "")
            if src_key != self.normalize_preserve_key(glossary_src):
                continue

            glossary_dst = str(glossary_item.get("dst", "") or "").strip()
            if glossary_dst == "":
                return True
            dst_key = self.normalize_preserve_key(dst)
            return dst_key == src_key or self.normalize_preserve_key(glossary_dst) in dst_key

        return False

    @classmethod
    def iter_item_name_sources(cls, item: CacheItem) -> list[str]:
        names: list[str] = []
        raw = item.get_name_src()
        if isinstance(raw, str):
            names.append(raw)
        elif isinstance(raw, list):
            names.extend([str(v) for v in raw if v is not None])
        return names

    @classmethod
    def is_glossary_proper_noun_entry(cls, item: dict) -> bool:
        text = " ".join([
            str(item.get("type", "") or ""),
            str(item.get("info", "") or ""),
            str(item.get("comment", "") or ""),
        ]).casefold()
        return any(marker.casefold() in text for marker in cls.EXPLICIT_PROPER_NOUN_MARKERS)
