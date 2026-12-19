"""Agent 自带翻译能力：按批读取待译条目、把译文写回项目缓存与输出文件。

这里不另造一套翻译流水线，而是复用项目既有实现：

- 缓存：``module.Cache.CacheManager``（与翻译引擎同一份 cache.db / project.json）
- 质量闸（两道）：``module.Response.ResponseChecker`` 管标记保留与相似度；
  ``module.ResultChecker.ResultChecker`` 管术语一致性（只读，不改写条目）
- 译后替换：``module.TextProcessor.replace_post_translation``
- 写回：``module.File.FileManager.write_to_path``（行级更新，可只写本批条目）

因此 Agent 译出来的内容与引擎译出来的内容落在同一个位置，
**且经过同一套质量规则**，后续的 ``apply_translation`` / ``refresh_replace_fallback``
无需区分来源。
"""

from __future__ import annotations

import hashlib
import re
import threading
from typing import Any

from base.Base import Base
from module.Localizer.Localizer import Localizer

from ..types import ToolResult


ID_SEPARATOR = "｜"
# 现代大窗口模型（200k～1M token）可以一次吞下更多条目，批次给足能显著减少轮数；
# 同时给输出侧留余量：一批 200 条约需 12k～16k 输出 token，仍在常见上限内。
DEFAULT_BATCH_SIZE = 80
MAX_BATCH_SIZE = 400
DEFAULT_BATCH_CHARS = 40_000
MAX_BATCH_CHARS = 200_000

# 资产注入（术语表 / 禁翻表）的字符上限。
# ``ToolResult.data`` 会整段进模型上下文（AgentService 只截 message，不截 data），
# 500 条术语全灌进去会把小窗口模型撑爆，也会稀释本批正文。
MAX_ASSET_CHARS = 6_000

# 读批的取数口径：待译、已译待润色、只读审阅。
MODE_TRANSLATE = "translate"
MODE_POLISH = "polish"
MODE_REVIEW = "review"

# 同一进程里读批与写批不能交错，否则两份 CacheManager 会互相覆盖缓存文件。
_WRITE_LOCK = threading.Lock()


def _item_id(item: Any) -> str:
    """条目对外标识：文件相对路径 + 行号，够稳定也够短。"""

    return f"{item.get_file_path()}{ID_SEPARATOR}{item.get_row()}"


# 原文指纹长度：sha1 十六进制前 16 位，够短也够模型原样回传。
SRC_FP_LENGTH = 16


def _src_fp(text: Any) -> str:
    """原文的确定性短指纹。按缓存里的原始 src 计算，不含占位符替换。"""

    payload = str(text or "").encode("utf-8")
    return hashlib.sha1(payload).hexdigest()[:SRC_FP_LENGTH]


def _load_cache(config: Any) -> Any:
    """按当前配置加载翻译缓存；项目未抽取时抛 RuntimeError。"""

    from module.Cache.CacheManager import CacheManager

    output_folder = str(getattr(config, "output_folder", "") or "").strip()
    if not output_folder:
        raise RuntimeError("translation_output_dir_missing")

    manager = CacheManager(service = False)
    manager.load_from_file(output_folder)
    return manager


def _is_pending(item: Any) -> bool:
    """待译条目：真正还没译的，排除已排除/重复/已完成。"""

    status = item.get_status()
    if Base.is_item_completed(status):
        return False
    if status in (Base.TranslationStatus.EXCLUDED, Base.TranslationStatus.DUPLICATED):
        return False
    return True


class _PlaceholderGuard:
    """把 Ren'Py 里的 `[变量]` / `{标签}` 换成 `<vN/>` 占位符，写回时再还原。

    动机：引擎侧靠 `TextProcessor.pre_process` 产出占位符，再由
    `ResponseChecker.RE_PRESERVE_TOKEN` 做成对校验；Agent 路径不经过
    `TextProcessor`，那段强校验一直是空转。模型改坏 `[player_name]`
    会直接导致游戏 `NameError`，而程序完全没拦。

    形态选 `<vN/>` 是因为 `ResponseChecker.RE_PRESERVE_TOKEN` 已经认它，
    这样既有校验能真正生效，不必再改校验器。
    """

    # 复用引擎侧的 Ren'Py 行内保护规则，不自己写正则（写法一歪就和引擎分叉）。
    PLACEHOLDER_RE = re.compile(r"<v(\d+)/>", re.IGNORECASE)

    def __init__(self) -> None:
        self.codes: dict[str, str] = {}
        self._next = 0

    def protect(self, text: str) -> str:
        """把一段原文里的受保护片段替换成占位符；编号在整批内全局递增。"""

        from module.Cache.CacheItem import CacheItem

        rules = CacheItem.REGEX_RENPY
        value = str(text or "")
        if not value or not rules:
            return value

        def repl(match: re.Match) -> str:
            original = match.group(0)
            placeholder = f"<v{self._next}/>"
            self._next += 1
            self.codes[placeholder] = original
            return placeholder

        for rule in rules:
            value = rule.sub(repl, value)
        return value

    def restore(self, text: str) -> tuple[str, list[str]]:
        """还原占位符，返回 (还原后文本, 缺失或多余的占位符列表)。

        缺失与多余都算失败：模型可能整段重写丢掉占位符，也可能编造一个
        占位表里没有的 `<vN/>`，两种都会让游戏拿到坏文本。
        """

        value = str(text or "")
        found = self.PLACEHOLDER_RE.findall(value)
        expected = [
            self.PLACEHOLDER_RE.match(key).group(1)
            for key in self.codes
        ]
        problems: list[str] = []

        # 缺失：占位表里有，但模型没输出
        for key in self.codes:
            number = self.PLACEHOLDER_RE.match(key).group(1)
            if number not in found:
                problems.append(f"missing {key}")
        # 多余：模型输出了表里没有的编号
        for number in found:
            if number not in expected:
                problems.append(f"unexpected <v{number}/>")

        for placehold, original in self.codes.items():
            value = re.sub(
                re.escape(placehold),
                lambda _match, origin = original: origin,
                value,
                flags = re.IGNORECASE,
            )
        return value, problems


def _render_item(item: Any, guard: "_PlaceholderGuard | None" = None) -> dict[str, Any]:
    """把缓存条目压缩成模型易读的最小字段集。"""

    original_src = item.get_src()
    src = original_src
    if guard is not None:
        src = guard.protect(src)
    payload: dict[str, Any] = {
        "id": _item_id(item),
        "src": src,
        # 指纹按缓存原文计算，写回时与当前原文比对，防止写错行。
        "src_fp": _src_fp(original_src),
    }
    name_src = item.get_name_src()
    if isinstance(name_src, str) and name_src.strip():
        payload["name_src"] = name_src
    elif isinstance(name_src, list) and name_src:
        payload["name_src"] = name_src
    text_type = str(getattr(item.get_text_type(), "value", item.get_text_type() or ""))
    if text_type and text_type != "NONE":
        payload["text_type"] = text_type
    return payload


def _render_polish_item(item: Any, guard: "_PlaceholderGuard | None" = None) -> dict[str, Any]:
    """润色批次额外带上现有译文：没有 dst 就只能重译，看不了「要改哪里」。"""

    payload = _render_item(item, guard)
    payload["dst"] = str(item.get_dst() or "")
    name_dst = item.get_name_dst()
    if isinstance(name_dst, str) and name_dst.strip():
        payload["name_dst"] = name_dst
    elif isinstance(name_dst, list) and name_dst:
        payload["name_dst"] = name_dst
    return payload


def _platform_of(config: Any) -> Any:
    """取当前 Agent 平台配置，用于按模型容量推导批次大小。"""

    try:
        platform_id = int(getattr(config, "agent_platform", -1))
    except (TypeError, ValueError):
        return None
    if platform_id < 0:
        return None
    try:
        platform = config.get_platform(platform_id)
    except Exception:  # noqa: BLE001 - 平台配置脏时退回兜底容量
        return None
    return platform if isinstance(platform, dict) else None


def _is_polish_candidate(item: Any) -> bool:
    """润色候选：状态是 TRANSLATED 且已有译文。

    刻意用 ``is_item_polishable`` 而不是 ``is_item_completed``：已经 POLISHED
    的条目必须退出候选集，否则 Agent 的长任务每轮都会读到同一批内容，永远
    在原地打转。这也是引擎润色任务的口径（``PolisherTask`` 只消费 TRANSLATED）。
    """

    if not Base.is_item_polishable(item.get_status()):
        return False
    return bool(str(item.get_dst() or "").strip())


def _clip_asset_text(text: str) -> tuple[str, bool]:
    """把注入文本截到上限内，返回 (文本, 是否截断过)。"""

    value = str(text or "")
    if not value:
        return "", False
    if len(value) <= MAX_ASSET_CHARS:
        return value, False
    return value[: max(0, MAX_ASSET_CHARS - 32)], True


def _batch_assets(config: Any, batch: list[dict[str, Any]]) -> dict[str, str]:
    """按本批原文取出需要注入的术语表、禁翻项与角色卡。

    复用引擎侧的 ``PromptBuilder.build_dynamic_asset_contexts`` —— 它已经做了
    开关判定、同源去重、优先级排序与 token 预算裁剪，并与引擎提示词口径一致。
    在这里另写一套匹配规则必然分叉（大小写、``[]{}`` 占位、纯拉丁词边界都容易写错）。

    返回顺序固定为 (术语表, 禁翻表, 角色卡)，缺失的一路是空串。
    命中为空时**不返回该键**：让模型明确读到「本批没有这类约束」，
    比收到一个空标题更不容易误判。
    """

    srcs = [str(entry.get("src") or "") for entry in batch]
    srcs = [src for src in srcs if src]
    if not srcs:
        return {}

    try:
        from module.PromptBuilder import PromptBuilder

        builder = PromptBuilder(config)
        glossary, do_not_translate, characters = builder.build_dynamic_asset_contexts(
            srcs, None
        )
    except Exception:  # noqa: BLE001 - 资产表损坏不能阻断取批
        return {}

    localizer = Localizer.get()
    assets: dict[str, str] = {}
    for key, value in (
        ("glossary", glossary),
        ("do_not_translate", do_not_translate),
        ("character", characters),
    ):
        text = str(value or "")
        if not text:
            continue
        text, truncated = _clip_asset_text(text)
        if truncated:
            text = f"{text}\n{localizer.agent_translate_glossary_truncated}"
        assets[key] = text

    return assets


def read_translation_batch(
    *,
    config_loader: Any = None,
    batch_size: int | None = None,
    max_chars: int | None = None,
    mode: str = MODE_TRANSLATE,
    batch_ceiling: int | None = None,
) -> ToolResult:
    """返回一批条目供 Agent 自行翻译、润色或只读审阅。

    两个容量参数都省略时，按当前模型容量自动决定：条目数由单次**输出**预算反推
    （输出小的时候给太多条只会在半路截断），字符数由**输入**预算的四分之一。

    ``mode="polish"`` 改取「已经译好」的条目并附带现有译文：用户完全可能先让
    引擎译完，再让 Agent 按原文润色（2026-10-18 反馈「我汉化完了，你能不能直接
    按照原文和译文优化和润色我的翻译」）。以前这里只筛待译条目，Agent 于是没有
    任何入口碰得到已译内容。

    ``mode="review"`` 与 polish 取同一批已译条目，但只读：不标记、不写回，
    也不把本回合标成长任务推进。
    """

    localizer = Localizer.get()
    from module.Agent.ModelBudget import batch_capacity
    from module.Config import Config

    normalized_mode = str(mode or "").strip().lower()
    reviewing = normalized_mode == MODE_REVIEW
    polishing = normalized_mode == MODE_POLISH
    using_translated = polishing or reviewing
    config = config_loader() if config_loader is not None else Config().load()
    platform = _platform_of(config)
    try:
        from module.Agent.ModelCatalog import get as get_catalog

        catalog = get_catalog(platform)
    except Exception:  # noqa: BLE001 - 目录缺失时用离线兜底
        catalog = None
    capacity = batch_capacity(platform, catalog)
    try:
        manager = _load_cache(config)
    except RuntimeError:
        return ToolResult(
            False,
            localizer.agent_translate_output_missing,
            code = "TRANSLATION_TARGET_MISSING",
        )
    except Exception as exc:  # noqa: BLE001 - 缓存损坏要变成可读结果
        return ToolResult(
            False,
            localizer.agent_translate_cache_failed.format(detail = exc),
            code = "CACHE_LOAD_FAILED",
        )

    picker = _is_polish_candidate if using_translated else _is_pending
    items = [item for item in manager.get_items() if picker(item) and str(item.get_src() or "").strip()]
    result_mode = MODE_REVIEW if reviewing else (MODE_POLISH if polishing else MODE_TRANSLATE)
    if not items:
        empty_data = {
            "remaining": 0,
            "returned": 0,
            "mode": result_mode,
            "items": [],
        }
        if reviewing:
            empty_data["read_only"] = True
        empty_message = (
            localizer.agent_review_batch_empty
            if reviewing
            else (localizer.agent_polish_batch_empty if polishing else localizer.agent_translate_batch_empty)
        )
        return ToolResult(True, empty_message, data = empty_data)

    size = max(1, min(int(batch_size or capacity["max_entries"]), MAX_BATCH_SIZE))
    # 会话内硬上限：上一批被输出截断时会把条目数压小，模型不来就由程序压住。
    if batch_ceiling is not None and int(batch_ceiling) > 0:
        size = min(size, int(batch_ceiling))
    budget = max(500, min(int(max_chars or capacity["max_chars"]), MAX_BATCH_CHARS))

    batch: list[dict[str, Any]] = []
    used = 0
    current_file = ""
    # 占位符表按批生成，随批次一起给模型、随写回一起传回来：
    # 跨批复用会张冠李戴（每批 src 不同，占位符内容也不同）。
    guard = _PlaceholderGuard()
    for item in items[:size]:
        file_path = str(item.get_file_path() or "")
        # 同一批只喂一个文件的条目：跨文件的上下文彼此无关，混在一批里
        # 既稀释语境，也让失败重试牵连整批（照 LinguaGacha 的断批规则）。
        if batch and file_path != current_file:
            break
        entry = (
            _render_polish_item(item, guard) if using_translated else _render_item(item, guard)
        )
        cost = len(str(entry.get("src") or "")) + len(str(entry.get("name_src") or ""))
        if using_translated:
            cost += len(str(entry.get("dst") or ""))
        if batch and used + cost > budget:
            break
        batch.append(entry)
        current_file = file_path
        used += cost

    if reviewing:
        message = localizer.agent_review_batch_ready.format(count = len(batch), remaining = len(items))
    elif polishing:
        message = localizer.agent_polish_batch_ready.format(count = len(batch), remaining = len(items))
    else:
        message = localizer.agent_translate_batch_ready.format(count = len(batch), remaining = len(items))
    data = {
        "remaining": len(items),
        "returned": len(batch),
        "mode": result_mode,
        "items": batch,
    }
    if reviewing:
        data["read_only"] = True
    # 资产只注入本批命中的条目，作为独立键给模型当约束读，不塞进每条 item：
    # 否则同一份术语会在几十条条目里重复几十次，白烧上下文。
    data.update(_batch_assets(config, batch))
    # 占位表只在真有受保护片段时才给，避免每批都塞一个空对象。
    if guard.codes:
        data["protected_placeholders"] = dict(guard.codes)
    return ToolResult(
        True,
        message,
        data = data,
        # 审阅只是查看，不能标成长任务，否则会反复读同一批。
        # 翻译/润色还有条目可处理时，本回合视为长任务在推进。
        continues = False if reviewing else bool(batch),
    )


def _apply_translations(
    manager: Any,
    translations: list[dict[str, Any]],
    *,
    mode: str = MODE_TRANSLATE,
) -> tuple[list[Any], list[str]]:
    """把译文写进缓存条目；返回成功条目与被拒原因。

    润色模式下条目本来就有译文，写回后的状态是 ``POLISHED``（与引擎的润色
    任务一致），这样才能和「新翻译」区分开。
    """

    polishing = str(mode or "").strip().lower() == MODE_POLISH
    by_id = {_item_id(item): item for item in manager.get_items()}
    written: list[Any] = []
    rejected: list[str] = []
    seen: set[str] = set()

    for entry in translations:
        if not isinstance(entry, dict):
            rejected.append("entry_not_object")
            continue
        item_id = str(entry.get("id") or "").strip()
        dst = entry.get("dst")
        if not item_id or not isinstance(dst, str) or not dst.strip():
            rejected.append(f"{item_id or '?'}:empty_translation")
            continue
        if item_id in seen:
            rejected.append(f"{item_id}:duplicated")
            continue
        item = by_id.get(item_id)
        if item is None:
            rejected.append(f"{item_id}:unknown_id")
            continue
        raw_fp = entry.get("src_fp")
        if raw_fp is not None and str(raw_fp).strip():
            expected = _src_fp(item.get_src())
            if str(raw_fp).strip().casefold() != expected:
                rejected.append(f"{item_id}:src_fp_mismatch")
                continue
        seen.add(item_id)

        item.set_dst(dst)
        name_dst = entry.get("name_dst")
        name_src = item.get_name_src()
        if isinstance(name_dst, str) and name_dst.strip() and name_src:
            # name_src 可能是列表（多名字条目），此时按位置补齐成同形结构。
            if isinstance(name_src, list):
                item.set_name_dst(
                    [name_dst] + [str(value) for value in name_src[1:]]
                )
            else:
                item.set_name_dst(name_dst)
        item.set_status(
            Base.TranslationStatus.POLISHED if polishing else Base.TranslationStatus.TRANSLATED
        )
        written.append(item)

    return written, rejected


def _post_process(text: str, processor: Any) -> str:
    """译后替换：与引擎侧同一份规则，纯函数、无状态。"""

    if processor is None:
        return text
    try:
        return processor.replace_post_translation(text)
    except Exception:  # noqa: BLE001 - 替换规则异常不能阻断写回
        return text


def _check_glossary(config: Any, items: list[Any]) -> dict[str, list[str]]:
    """术语一致性校验，返回 {条目 id: [缺失的术语对]}。

    **只用 ``get_failed_glossary_terms``（只读），不用 ``check_glossary``**：
    后者会 ``item.set_dst()`` 就地改写、往输出目录写术语报告、还打日志 ——
    在 Agent 写回路径里用它会提前污染条目状态。

    另外它内部会按 ``post_translation_replacement`` **反向还原** dst
    （``ResultChecker._get_repl_texts``），这是引擎侧口径，正好与
    「先做译后替换、再校验术语」的顺序吻合，不要调换这两步。
    """

    if not items:
        return {}
    try:
        from module.ResultChecker import ResultChecker
    except Exception:  # noqa: BLE001 - 缺少校验器时按全部通过处理
        return {}

    try:
        checker = ResultChecker(config, items)
    except Exception:  # noqa: BLE001
        return {}

    failures: dict[str, list[str]] = {}
    for item in items:
        try:
            failed = checker.get_failed_glossary_terms(item)
        except Exception:  # noqa: BLE001 - 单条异常不阻断其余条目
            continue
        if failed:
            failures[_item_id(item)] = [f"{src} -> {dst}" for src, dst in failed]
    return failures


def _check_batch(config: Any, items: list[Any]) -> dict[str, str]:
    """用引擎自己的响应校验器逐条判定，返回 {条目 id: 错误码}。"""

    if not items:
        return {}
    try:
        from module.Response.ResponseChecker import ResponseChecker
    except Exception:  # noqa: BLE001 - 缺少校验器时按全部通过处理
        return {}

    checker = ResponseChecker(config, items)
    none = ResponseChecker.Error.NONE
    groups: dict[Any, list[Any]] = {}
    for item in items:
        groups.setdefault(item.get_text_type(), []).append(item)

    failures: dict[str, str] = {}
    for text_type, group in groups.items():
        try:
            codes = checker.check(
                [str(item.get_src() or "") for item in group],
                [str(item.get_dst() or "") for item in group],
                text_type,
                line_items = group,
            )
        except Exception:  # noqa: BLE001 - 校验异常不阻断写回，与引擎一致
            continue
        for item, code in zip(group, codes):
            if code != none:
                failures[_item_id(item)] = str(code)
    return failures


def write_translation_batch(
    *,
    config_loader: Any = None,
    translations: list[dict[str, Any]] | None = None,
    mode: str = MODE_TRANSLATE,
    protected_placeholders: dict[str, str] | None = None,
) -> ToolResult:
    """把 Agent 给出的译文写回缓存与输出文件。

    ``mode="polish"`` 时条目本来是已译内容，写回后标记为 ``POLISHED``。

    ``protected_placeholders`` 是取批时给出的占位表，模型原样回传。传入时会把
    ``<vN/>`` 还原成 ``[变量]`` / ``{标签}`` 并做成对校验；不传则跳过校验
    （模型自己编造的调用、或旧会话都没有这份表）。
    """

    localizer = Localizer.get()
    from module.Config import Config

    normalized_mode = str(mode or "").strip().lower()
    if normalized_mode == MODE_REVIEW:
        return ToolResult(
            False,
            localizer.agent_review_write_rejected,
            code = "REVIEW_READ_ONLY",
        )

    polishing = normalized_mode == MODE_POLISH
    config = config_loader() if config_loader is not None else Config().load()
    payload = translations if isinstance(translations, list) else []
    if not payload:
        return ToolResult(
            False,
            localizer.agent_translate_translations_required,
            code = "TRANSLATIONS_REQUIRED",
        )

    guard: _PlaceholderGuard | None = None
    if isinstance(protected_placeholders, dict) and protected_placeholders:
        guard = _PlaceholderGuard()
        guard.codes = {
            str(key): str(value)
            for key, value in protected_placeholders.items()
        }

    with _WRITE_LOCK:
        try:
            manager = _load_cache(config)
        except RuntimeError:
            return ToolResult(
                False,
                localizer.agent_translate_output_missing,
                code = "TRANSLATION_TARGET_MISSING",
            )
        except Exception as exc:  # noqa: BLE001
            return ToolResult(
                False,
                localizer.agent_translate_cache_failed.format(detail = exc),
                code = "CACHE_LOAD_FAILED",
            )

        written, rejected = _apply_translations(manager, payload, mode = mode)
        if not written:
            return ToolResult(
                False,
                localizer.agent_translate_nothing_written.format(count = len(rejected)),
                code = "NOTHING_WRITTEN",
                data = {"rejected": rejected[:20]},
            )

        # 顺序严格如下，调换会产生假误报：
        # ① 译后替换 → ② ResponseChecker（标记/相似度）→ ③ 术语校验（只读）→ ④ 落盘
        # 占位符还原必须在译后替换之前：否则替换规则会作用在 `<v0/>` 这种
        # 占位符上，产生错乱，而且还原后的 `[变量]` 才是最终要落盘的文本。
        # 成对校验失败就退回待译 —— 模型改坏 `[player_name]` 会让游戏 NameError，
        # 以前程序完全不拦。
        placeholder_failures: dict[str, list[str]] = {}
        if guard is not None:
            for item in written:
                restored, problems = guard.restore(str(item.get_dst() or ""))
                if problems:
                    placeholder_failures[_item_id(item)] = problems
                else:
                    item.set_dst(restored)

        processor = None
        try:
            from module.TextProcessor import TextProcessor

            processor = TextProcessor(config, None)
        except Exception:  # noqa: BLE001 - 缺少处理器时跳过译后替换
            processor = None
        for item in written:
            # 占位符没还原成功的条目保持原样，交给下面统一退回，不再做替换。
            if _item_id(item) in placeholder_failures:
                continue
            item.set_dst(_post_process(str(item.get_dst() or ""), processor))

        # 与引擎一致的顺序：先说引擎自己的校验器过一遍（占位符、空译文、
        # 提示词回显、退化、混排等），不合格的条目打回未翻译让模型重译，再写回文件。
        failures = _check_batch(config, written)
        checked = []
        for item in written:
            if _item_id(item) in failures or _item_id(item) in placeholder_failures:
                item.set_status(Base.TranslationStatus.UNTRANSLATED)
            else:
                checked.append(item)

        # 术语校验只在通过上一道闸的条目上做：已经被打回的条目不必重复报告。
        glossary_failures = _check_glossary(config, checked)
        if glossary_failures:
            kept = []
            for item in checked:
                if _item_id(item) in glossary_failures:
                    # 不自动替换：Agent 是对话路径，静默改写会让模型以为译对了，
                    # 反而固化错误译法。退回待译并回给模型清单，让它下一批自纠。
                    item.set_status(Base.TranslationStatus.UNTRANSLATED)
                else:
                    kept.append(item)
            checked = kept

        writeback_error = ""
        if checked:
            try:
                from module.File.FileManager import FileManager

                FileManager(config).write_to_path(checked)
            except Exception as exc:  # noqa: BLE001 - 写回失败要如实报告
                writeback_error = str(exc)

        try:
            manager.save_to_file(
                manager.get_project(),
                manager.get_items(),
                str(config.output_folder),
            )
        except Exception as exc:  # noqa: BLE001
            writeback_error = writeback_error or str(exc)

    failed = len(written) - len(checked)
    failed_items = [
        {"id": item_id, "code": code}
        for item_id, code in list(failures.items())[:10]
    ]
    written_message = (
        localizer.agent_polish_batch_written.format(written = len(checked), failed = failed)
        if polishing
        else localizer.agent_translate_batch_written.format(written = len(checked), failed = failed)
    )
    if glossary_failures:
        # 术语退回不是「写回失败」：它和磁盘/权限问题是两类事，混在一起
        # 会让用户以为是文件出错了。
        written_message = (
            f"{written_message}\n"
            f"{localizer.agent_translate_glossary_failed.format(count = len(glossary_failures))}"
            f"\n{localizer.agent_translate_glossary_failed_hint}"
        )
    result_data = {
        "written": len(checked),
        "failed": failed,
        "failed_items": failed_items,
        "rejected": rejected[:20],
    }
    if glossary_failures:
        result_data["glossary_failures"] = {
            item_id: terms for item_id, terms in list(glossary_failures.items())[:10]
        }
    if placeholder_failures:
        # 占位符丢失同样不是「写回失败」，但比术语更危险（会让游戏直接报错），
        # 所以给出独立键与失败码，让模型知道必须原样保留 `<vN/>`。
        result_data["placeholder_failures"] = {
            item_id: problems
            for item_id, problems in list(placeholder_failures.items())[:10]
        }
        written_message = (
            f"{written_message}\n"
            f"{localizer.agent_translate_placeholder_failed.format(count = len(placeholder_failures))}"
            f"\n{localizer.agent_translate_placeholder_failed_hint}"
        )
    if writeback_error:
        return ToolResult(
            False,
            localizer.agent_translate_writeback_failed.format(detail = writeback_error),
            code = "WRITEBACK_FAILED",
            data = result_data,
        )

    if placeholder_failures:
        return ToolResult(
            False,
            written_message,
            code = "PLACEHOLDER_MISMATCH",
            data = result_data,
            continues = True,
        )

    return ToolResult(
        True,
        written_message,
        data = result_data,
        # 有失败条目时模型还要继续改，同样算长任务在推进。
        continues = bool(checked) or bool(failures) or bool(glossary_failures),
    )


__all__ = [
    "read_translation_batch",
    "write_translation_batch",
    "MODE_POLISH",
    "MODE_REVIEW",
    "MODE_TRANSLATE",
    "DEFAULT_BATCH_SIZE",
    "MAX_BATCH_SIZE",
]
