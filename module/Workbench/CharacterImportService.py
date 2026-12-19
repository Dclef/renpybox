"""角色卡导入服务：支持从术语表、CSV 与 Excel (XLSX) 预览与导入角色卡。"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from module.Cache.CacheItem import CacheItem
from module.Workbench.CharacterScanner import CharacterScanner
from module.Workbench.WorkbenchData import (
    CHARACTER_FIELDS,
    merge_imported_character_cards,
    normalize_character_card,
    normalize_character_cards,
    normalize_text,
    normalize_text_list,
)

ConflictStrategy = Literal["merge", "skip", "overwrite"]

SUPPORTED_IMPORT_FIELDS: tuple[str, ...] = (
    "name",
    "name_translation",
    "aliases",
    "identity",
    "personality",
    "speech_style",
    "faction",
    "relationship_notes",
    "prompt_notes",
)

_HEADER_SUGGESTIONS: dict[str, tuple[str, ...]] = {
    "name": (
        "name", "src", "source", "original", "character", "character_name",
        "role_name", "char_name", "char",
        "角色名", "角色", "原文", "原名", "姓名", "名字", "名称",
    ),
    "name_translation": (
        "name_translation", "dst", "target", "translation", "translated", "zh", "cn", "chinese",
        "name_cn", "name_zh", "cn_name", "zh_name", "character_name_translation",
        "translated_name", "name_translated",
        "译名", "译文", "中文名", "翻译", "名称翻译", "角色译名", "中文译名",
    ),
    "aliases": (
        "aliases", "alias", "nickname", "nicknames", "aka",
        "别名", "绰号", "称呼", "外号", "别称",
    ),
    "identity": (
        "identity", "role", "occupation", "title", "job", "position",
        "身份", "定位", "职业", "角色定位", "头衔",
    ),
    "personality": (
        "personality", "trait", "traits", "temperament",
        "性格", "性格特点", "个性",
    ),
    "speech_style": (
        "speech_style", "speech", "tone", "voice", "manner",
        "语气", "说话风格", "口癖", "表达方式", "台词风格",
    ),
    "faction": (
        "faction", "group", "organization", "org", "affiliation", "camp", "side",
        "阵营", "势力", "组织", "所属", "派系",
    ),
    "relationship_notes": (
        "relationship_notes", "relationships", "relationship", "relations", "relation",
        "关系", "人物关系", "关系备注",
    ),
    "prompt_notes": (
        "prompt_notes", "notes", "note", "comment", "comments", "info", "summary", "description", "desc", "remark",
        "备注", "说明", "注释", "简介", "补充说明", "提示备注",
    ),
}

_SPLIT_ALIAS_RE = re.compile(r"[,，、;|/]+")
# 项目术语类型枚举为 角色|地名|组织|物品|术语；角色类别名按抽取侧 TYPE_HINTS 做精确匹配。
_CHARACTER_TYPE_WHITELIST = frozenset({
    "角色", "人名", "人物", "姓名",
    "character", "person", "npc", "hero",
    "male", "female",
})
_IMPORT_PROTECTED_FIELDS = frozenset({"id", "name", "enabled", "is_primary", "co_occurrence"})
_SCALAR_CARD_FIELDS = (
    "name_translation",
    "identity",
    "personality",
    "speech_style",
    "relationship_notes",
    "prompt_notes",
    "faction",
)
_LIST_CARD_FIELDS = ("aliases", "match_keywords", "sample_lines")


def _normalize_header_token(value: str) -> str:
    return re.sub(r"[\s\-]+", "_", normalize_text(value).casefold()).strip("_")


_TRANSLATION_HEADER_MARKERS: tuple[str, ...] = (
    "translation", "translated", "translate",
    "译名", "译文", "翻译", "中文名", "中文译", "角色译",
)
_TRANSLATION_HEADER_PARTS = frozenset({"cn", "zh", "chs", "cht", "chinese"})
_EXCLUSIVE_IMPORT_FIELDS = frozenset(SUPPORTED_IMPORT_FIELDS)


def _header_looks_like_translation(token: str) -> bool:
    if any(marker in token for marker in _TRANSLATION_HEADER_MARKERS):
        return True
    parts = [part for part in token.split("_") if part]
    return any(part in _TRANSLATION_HEADER_PARTS for part in parts)


def _candidate_in_token(token: str, candidate: str) -> bool:
    cand = _normalize_header_token(candidate)
    if not cand or not token:
        return False
    if token == cand:
        return True
    if cand.isascii():
        if len(cand) <= 2:
            return cand in token.split("_")
        return (
            token.startswith(cand + "_")
            or token.endswith("_" + cand)
            or f"_{cand}_" in token
        )
    return len(cand) >= 2 and cand in token


def _score_header_field(token: str) -> tuple[str, int, bool]:
    """返回 (field, score, exact)。无把握时 field 为空。"""
    exact_hits: list[tuple[int, str]] = []
    for field, candidates in _HEADER_SUGGESTIONS.items():
        norms = {_normalize_header_token(c) for c in candidates}
        norms.add(field)
        if token in norms:
            exact_hits.append((len(token), field))
    if exact_hits:
        fields = {field for _, field in exact_hits}
        if len(fields) == 1:
            field = next(iter(fields))
            if field == "name" and _header_looks_like_translation(token):
                return "name_translation", 1000 + len(token), True
            return field, 1000 + len(token), True
        if "name_translation" in fields and _header_looks_like_translation(token):
            return "name_translation", 1000 + len(token), True
        if "name" in fields and not _header_looks_like_translation(token):
            return "name", 1000 + len(token), True
        return "", 0, False

    hits: list[tuple[int, str]] = []
    for field, candidates in _HEADER_SUGGESTIONS.items():
        best = 0
        for candidate in candidates:
            if _candidate_in_token(token, candidate):
                best = max(best, len(_normalize_header_token(candidate)))
        if best:
            hits.append((best, field))
    if not hits:
        return "", 0, False

    best_len = max(length for length, _ in hits)
    tied = [field for length, field in hits if length == best_len]
    unique_fields = list(dict.fromkeys(tied))
    if len(unique_fields) == 1:
        field = unique_fields[0]
        if field == "name" and _header_looks_like_translation(token):
            return "name_translation", best_len, False
        return field, best_len, False
    if "name_translation" in unique_fields and _header_looks_like_translation(token):
        return "name_translation", best_len, False
    if set(unique_fields) <= {"name", "name_translation"}:
        if _header_looks_like_translation(token):
            return "name_translation", best_len, False
        return "name", best_len, False
    return "", 0, False


def resolve_column_mapping(
    headers: Sequence[str],
    mapping: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """``mapping is None`` 表示未提供，回退自动建议；显式空映射保持为空。"""
    if mapping is None:
        return suggest_column_mapping(headers)
    return {str(key): str(value) for key, value in mapping.items()}


def suggest_column_mapping(headers: Sequence[str]) -> dict[str, str]:
    """根据表头名称自动建议列映射（header -> character field）。

    精确匹配优先；其余按最长候选做子串/别名匹配。名称与译名互斥，
    同一字段只分配给一列。无把握的列不自动映射，留给前端手动选择。
    """
    scored: list[tuple[int, int, str, str]] = []
    for index, raw_header in enumerate(headers):
        header = normalize_text(raw_header)
        if not header:
            continue
        token = _normalize_header_token(header)
        field, score, exact = _score_header_field(token)
        if not field:
            continue
        scored.append((1 if exact else 0, score, header, field))

    scored.sort(key = lambda item: (-item[0], -item[1], item[2].casefold()))
    mapping: dict[str, str] = {}
    used_fields: set[str] = set()
    assigned_headers: set[str] = set()
    for _, _, header, field in scored:
        if header in assigned_headers or field in used_fields:
            continue
        if field not in _EXCLUSIVE_IMPORT_FIELDS:
            continue
        mapping[header] = field
        used_fields.add(field)
        assigned_headers.add(header)
    return mapping


def parse_tabular_file(filename: str, content: bytes) -> tuple[list[str], list[list[str]]]:
    """解析 CSV 或 XLSX 文件字节，返回 (headers, rows)。"""
    suffix = Path(str(filename or "")).suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        return _parse_xlsx_bytes(content)
    if suffix == ".csv" or suffix == ".tsv" or suffix == ".txt":
        delimiter = "\t" if suffix == ".tsv" else ","
        return _parse_csv_bytes(content, delimiter=delimiter)
    # 魔数兜底：PK 开头按 xlsx 尝试，否则按 CSV
    if content[:2] == b"PK":
        return _parse_xlsx_bytes(content)
    return _parse_csv_bytes(content, delimiter=",")


def _decode_csv_bytes(content: bytes) -> str:
    """按 BOM 识别 UTF-16，再回退到 utf-8 / gb18030 / latin-1。无法识别时抛错。"""
    if not content:
        return ""

    encodings: list[str] = []
    if content.startswith(b"\xff\xfe\x00\x00") or content.startswith(b"\x00\x00\xfe\xff"):
        encodings.extend(("utf-8-sig", "utf-8", "gb18030", "latin-1"))
    elif content.startswith(b"\xff\xfe"):
        encodings.extend(("utf-16", "utf-16-le", "utf-16-be"))
    elif content.startswith(b"\xfe\xff"):
        encodings.extend(("utf-16", "utf-16-be", "utf-16-le"))
    encodings.extend(("utf-8-sig", "utf-8", "gb18030", "latin-1"))

    seen: set[str] = set()
    for encoding in encodings:
        if encoding in seen:
            continue
        seen.add(encoding)
        try:
            text = content.decode(encoding)
        except UnicodeDecodeError:
            continue
        if "\x00" in text:
            continue
        if text.startswith("\ufeff"):
            text = text.lstrip("\ufeff")
        return text
    raise ValueError("无法识别表格文件编码，请另存为 UTF-8 或带 BOM 的 UTF-16")


def _parse_csv_bytes(content: bytes, *, delimiter: str = ",") -> tuple[list[str], list[list[str]]]:
    text = _decode_csv_bytes(content)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    raw_rows = [
        [normalize_text(cell) for cell in row]
        for row in reader
        if any(normalize_text(cell) for cell in row)
    ]
    if not raw_rows:
        return [], []
    headers = _dedupe_headers(raw_rows[0])
    width = len(headers)
    rows = [_pad_row(row, width) for row in raw_rows[1:]]
    return headers, rows


def _parse_xlsx_bytes(content: bytes) -> tuple[list[str], list[list[str]]]:
    try:
        from openpyxl import load_workbook
    except Exception as exc:
        raise RuntimeError("当前环境缺少 openpyxl，无法解析 Excel 文件") from exc

    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        sheet = workbook.active
        if sheet is None:
            return [], []
        raw_rows: list[list[str]] = []
        for row in sheet.iter_rows(values_only=True):
            cells = [normalize_text("" if cell is None else str(cell)) for cell in row]
            if any(cells):
                raw_rows.append(cells)
    finally:
        workbook.close()

    if not raw_rows:
        return [], []
    headers = _dedupe_headers(raw_rows[0])
    width = len(headers)
    rows = [_pad_row(row, width) for row in raw_rows[1:]]
    return headers, rows


def _dedupe_headers(raw_headers: Sequence[str]) -> list[str]:
    result: list[str] = []
    seen: dict[str, int] = {}
    for index, raw in enumerate(raw_headers, start=1):
        base = normalize_text(raw) or f"列{index}"
        count = seen.get(base, 0) + 1
        seen[base] = count
        result.append(base if count == 1 else f"{base}_{count}")
    return result


def _pad_row(row: Sequence[str], width: int) -> list[str]:
    values = list(row[:width])
    if len(values) < width:
        values.extend([""] * (width - len(values)))
    return values


def _split_aliases(raw: Any) -> list[str]:
    if isinstance(raw, (list, tuple, set)):
        out: list[str] = []
        for item in raw:
            out.extend(_split_aliases(item))
        return normalize_text_list(out)
    text = normalize_text(raw)
    if not text:
        return []
    return normalize_text_list([part.strip() for part in _SPLIT_ALIAS_RE.split(text) if part.strip()])


def collect_sample_lines_for_names(
    names: Sequence[str],
    *,
    items: Sequence[CacheItem] | None = None,
    project_root: str | Path | None = None,
    limit: int = 6,
) -> dict[str, list[str]]:
    """从缓存条目与项目源码为指定角色名回抓样本台词或提及句。"""
    cleaned_targets = [normalize_text(name) for name in names if normalize_text(name)]
    if not cleaned_targets:
        return {}

    samples: dict[str, list[str]] = {name: [] for name in cleaned_targets}
    seen_map: dict[str, set[str]] = {name: set() for name in cleaned_targets}

    def add_sample(target: str, line: str) -> None:
        cleaned = CharacterScanner.normalize_sample_line(line)
        if not cleaned or len(samples[target]) >= limit:
            return
        key = cleaned.casefold()
        if key not in seen_map[target]:
            seen_map[target].add(key)
            samples[target].append(cleaned)

    # 1. 优先复用项目源码扫描器的说话人台词样本
    if project_root:
        try:
            scan = CharacterScanner().scan_project(project_root)
            folded_scan = {k.casefold(): v for k, v in scan.speaker_samples.items()}
            for target in cleaned_targets:
                for line in folded_scan.get(target.casefold(), ()):
                    add_sample(target, line)
        except Exception:
            pass

    # 2. 从 items 匹配说话人或文本提及
    if items:
        patterns = {
            target: re.compile(
                rf"(?<![A-Za-z0-9_]){re.escape(target)}(?![A-Za-z0-9_])"
                if target.isascii()
                else re.escape(target),
                re.IGNORECASE,
            )
            for target in cleaned_targets
        }
        for item in items:
            if all(len(samples[target]) >= limit for target in cleaned_targets):
                break
            speaker = CharacterScanner.clean_character_name(item.get_first_name_src())
            src = normalize_text(item.get_src())
            if not src:
                continue
            for target in cleaned_targets:
                if len(samples[target]) >= limit:
                    continue
                if speaker and speaker.casefold() == target.casefold():
                    add_sample(target, src)
                elif patterns[target].search(src):
                    add_sample(target, src)

    # 3. 仍缺样本且有项目路径时，直接扫 game/*.rpy 的提及句（轻量限制）
    missing = [target for target in cleaned_targets if not samples[target]]
    if missing and project_root:
        root = Path(project_root)
        if root.name.lower() == "game":
            root = root.parent
        game_dir = root / "game"
        if game_dir.is_dir():
            patterns = {
                target: re.compile(
                    rf"(?<![A-Za-z0-9_]){re.escape(target)}(?![A-Za-z0-9_])"
                    if target.isascii()
                    else re.escape(target),
                    re.IGNORECASE,
                )
                for target in missing
            }
            quote_re = re.compile(r'"((?:\\.|[^"\n])*)"')
            for rpy_path in sorted(CharacterScanner._iter_source_files(game_dir)):
                if all(len(samples[t]) >= limit for t in missing):
                    break
                try:
                    text = rpy_path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for line in text.splitlines():
                    stripped = line.strip()
                    if not stripped or stripped.startswith("#"):
                        continue
                    for target in missing:
                        if len(samples[target]) >= limit:
                            continue
                        if patterns[target].search(stripped):
                            quoted = quote_re.findall(stripped)
                            candidate_line = quoted[-1] if quoted else stripped
                            add_sample(target, candidate_line)

    return {k: v for k, v in samples.items() if v}


def _header_to_field_map(
    headers: Sequence[str],
    mapping: Mapping[str, str],
) -> dict[int, str]:
    valid_fields = set(SUPPORTED_IMPORT_FIELDS)
    header_to_field: dict[int, str] = {}
    used_fields: set[str] = set()
    for idx, header in enumerate(headers):
        target = normalize_text(mapping.get(header, ""))
        if target not in valid_fields or target in used_fields:
            continue
        header_to_field[idx] = target
        used_fields.add(target)
    return header_to_field


def _card_from_tabular_row(
    headers: Sequence[str],
    row: Sequence[str],
    header_to_field: Mapping[int, str],
) -> dict[str, Any] | None:
    card: dict[str, Any] = {}
    extra_notes: list[str] = []
    for idx, header in enumerate(headers):
        val = normalize_text(row[idx]) if idx < len(row) else ""
        if not val:
            continue
        field = header_to_field.get(idx, "")
        if not field:
            extra_notes.append(f"{header}: {val}")
        elif field == "aliases":
            card["aliases"] = _split_aliases(val)
        elif field == "prompt_notes":
            existing_note = normalize_text(card.get("prompt_notes", ""))
            card["prompt_notes"] = f"{existing_note}\n{val}".strip() if existing_note else val
        else:
            card[field] = val

    name = normalize_text(card.get("name", ""))
    # 没有列映射到 name、但恰好有译名列时，用译名充当姓名，避免整表被跳过。
    if not name and "name" not in header_to_field.values():
        name = normalize_text(card.get("name_translation", ""))
        if name:
            card["name"] = name
    if not name:
        return None
    if extra_notes:
        note_tail = " | ".join(extra_notes)
        existing_note = normalize_text(card.get("prompt_notes", ""))
        card["prompt_notes"] = f"{existing_note}\n{note_tail}".strip() if existing_note else note_tail
    aliases = _split_aliases(card.get("aliases", []))
    card["aliases"] = aliases
    card["match_keywords"] = normalize_text_list([name] + aliases)
    return normalize_character_card(card)


def count_skipped_no_name_rows(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    mapping: Mapping[str, str] | None = None,
) -> int:
    """统计按当前映射无法得到角色名、因而不会生成角色卡的行数。"""
    header_to_field = _header_to_field_map(headers, resolve_column_mapping(headers, mapping))
    skipped = 0
    for row in rows:
        if _card_from_tabular_row(headers, row, header_to_field) is None:
            skipped += 1
    return skipped


def build_cards_from_tabular(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    mapping: Mapping[str, str] | None = None,
    *,
    items: Sequence[CacheItem] | None = None,
    project_root: str | Path | None = None,
    stats: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """根据列映射将表格行转换为标准化角色卡列表；未映射非空列自动拼进 prompt_notes。"""
    effective_mapping = resolve_column_mapping(headers, mapping)
    header_to_field = _header_to_field_map(headers, effective_mapping)

    raw_cards: list[dict[str, Any]] = []
    skipped_no_name = 0
    for row in rows:
        card = _card_from_tabular_row(headers, row, header_to_field)
        if card is None:
            skipped_no_name += 1
            continue
        raw_cards.append(card)

    if stats is not None:
        stats["skipped_no_name"] = skipped_no_name

    # 尝试补充 sample_lines
    if raw_cards and (items or project_root):
        samples_map = collect_sample_lines_for_names(
            [card["name"] for card in raw_cards],
            items=items,
            project_root=project_root,
        )
        for card in raw_cards:
            found = samples_map.get(card["name"], [])
            if found:
                card["sample_lines"] = normalize_text_list(list(card.get("sample_lines", [])) + found)[:12]
    return raw_cards


def preview_tabular_import(
    filename: str,
    content: bytes,
    mapping: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """解析表格文件并返回表头、自动映射建议、前 10 行原始预览和角色卡预览。"""
    headers, rows = parse_tabular_file(filename, content)
    suggested = suggest_column_mapping(headers)
    effective = resolve_column_mapping(headers, mapping)
    preview_slice = rows[:10]
    preview_rows = [
        {header: (row[idx] if idx < len(row) else "") for idx, header in enumerate(headers)}
        for row in preview_slice
    ]
    cards_preview = build_cards_from_tabular(headers, preview_slice, effective)
    return {
        "filename": str(filename or ""),
        "headers": headers,
        "supported_fields": list(SUPPORTED_IMPORT_FIELDS),
        "suggested_mapping": suggested,
        "mapping": effective,
        "total_rows": len(rows),
        "preview_rows": preview_rows,
        "cards_preview": cards_preview,
        "skipped_no_name": count_skipped_no_name_rows(headers, rows, effective),
    }


def _is_character_glossary_entry(entry: Mapping[str, Any]) -> bool:
    item_type = normalize_text(entry.get("type", "")).casefold()
    return item_type in _CHARACTER_TYPE_WHITELIST


def _card_identity_keys(card: Mapping[str, Any]) -> set[str]:
    keys: set[str] = set()
    cid = normalize_text(card.get("id", ""))
    if cid:
        keys.add(f"id:{cid.casefold()}")
    name = normalize_text(card.get("name", ""))
    if name:
        keys.add(f"name:{name.casefold()}")
    for alias in card.get("aliases", []) or []:
        text = normalize_text(alias)
        if text:
            keys.add(f"name:{text.casefold()}")
    return keys


def build_cards_from_glossary(
    glossary_entries: Sequence[Mapping[str, Any]],
    *,
    selected_srcs: Sequence[str] | None = None,
    existing_cards: Sequence[Mapping[str, Any]] | None = None,
    items: Sequence[CacheItem] | None = None,
    project_root: str | Path | None = None,
) -> dict[str, Any]:
    """从术语表条目生成角色卡草稿，支持按选中项或自动筛选 type == '角色'。"""
    selected_set = (
        {normalize_text(s).casefold() for s in selected_srcs if normalize_text(s)}
        if selected_srcs is not None
        else None
    )

    existing_keys: set[str] = set()
    for card in existing_cards or ():
        existing_keys.update(_card_identity_keys(card))

    deduped: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    skipped_existing: list[str] = []
    non_character_selected = 0
    counted_selected: set[str] = set()

    for entry in glossary_entries or ():
        if not isinstance(entry, Mapping):
            continue
        src = normalize_text(entry.get("src", ""))
        if not src:
            continue
        if selected_set is not None:
            folded_src = src.casefold()
            if folded_src not in selected_set:
                continue
            if folded_src not in counted_selected:
                counted_selected.add(folded_src)
                if not _is_character_glossary_entry(entry):
                    non_character_selected += 1
        else:
            if not _is_character_glossary_entry(entry):
                continue

        folded = src.casefold()
        if folded in seen_names:
            continue
        seen_names.add(folded)

        dst = normalize_text(entry.get("dst", ""))
        aliases = _split_aliases(entry.get("aliases", []))
        note_parts = [
            normalize_text(entry.get("comment", "")),
            normalize_text(entry.get("info", "")),
        ]
        note_parts = [p for p in note_parts if p and p.casefold() not in ("角色", "角色名")]
        prompt_notes = "；".join(dict.fromkeys(note_parts))

        card = normalize_character_card({
            "name": src,
            "name_translation": dst,
            "aliases": aliases,
            "match_keywords": normalize_text_list([src] + aliases),
            "prompt_notes": prompt_notes,
            "enabled": True,
        })
        if f"name:{folded}" in existing_keys or any(f"name:{a.casefold()}" in existing_keys for a in aliases):
            skipped_existing.append(src)
        deduped.append(card)

    if deduped and (items or project_root):
        samples_map = collect_sample_lines_for_names(
            [card["name"] for card in deduped],
            items=items,
            project_root=project_root,
        )
        for card in deduped:
            found = samples_map.get(card["name"], [])
            if found:
                card["sample_lines"] = found[:12]

    return {
        "drafts": deduped,
        "skipped_existing": skipped_existing,
        "non_character_selected": non_character_selected,
        "total": len(deduped),
    }


def apply_character_import(
    existing_cards: Any,
    incoming_cards: Sequence[Mapping[str, Any]],
    *,
    strategy: ConflictStrategy = "merge",
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """按冲突策略将导入角色卡合并进正式角色卡列表。

    - merge：同名/同别名存在时，仅补全已有卡的空字段并并集列表字段，不覆盖已有非空字段；不存在则新增。
    - skip：同名/同别名存在时跳过，仅新增不存在的角色卡。
    - overwrite：同名/同别名存在时只覆盖导入卡原始出现过的内容字段；保留旧卡的 name、enabled、is_primary、co_occurrence。
    """
    base = normalize_character_cards(existing_cards)
    if not incoming_cards:
        return base, {"added": 0, "updated": 0, "skipped": 0}

    def find_match_index(cards: list[dict[str, Any]], candidate: dict[str, Any]) -> int | None:
        cand_id = candidate["id"].casefold()
        cand_names = {candidate["name"].casefold()} | {a.casefold() for a in candidate.get("aliases", []) if a}
        for idx, card in enumerate(cards):
            if card["id"].casefold() == cand_id:
                return idx
            existing_names = {card["name"].casefold()} | {a.casefold() for a in card.get("aliases", []) if a}
            if cand_names & existing_names:
                return idx
        return None

    added = 0
    updated = 0
    skipped = 0
    result = [dict(card) for card in base]

    for raw in incoming_cards:
        if not isinstance(raw, Mapping):
            continue
        incoming = normalize_character_card(dict(raw))
        if not incoming["name"]:
            continue
        match_idx = find_match_index(result, incoming)
        if match_idx is None:
            result.append(incoming)
            added += 1
            continue

        if strategy == "skip":
            skipped += 1
            continue

        current = dict(result[match_idx])
        if strategy == "merge":
            changed = False
            for field in _SCALAR_CARD_FIELDS:
                if not normalize_text(current.get(field, "")) and normalize_text(incoming.get(field, "")):
                    current[field] = incoming[field]
                    changed = True
            for field in _LIST_CARD_FIELDS:
                merged_list = normalize_text_list(list(current.get(field, [])) + list(incoming.get(field, [])))
                if merged_list != list(current.get(field, [])):
                    current[field] = merged_list
                    changed = True
            if incoming.get("line_count", 0) > current.get("line_count", 0):
                current["line_count"] = incoming["line_count"]
                changed = True
            if changed:
                result[match_idx] = normalize_character_card(current)
                updated += 1
            else:
                skipped += 1
        else:
            # overwrite：只覆盖导入卡原始出现过的内容字段，运行态字段与既有名字保持不变。
            overlay = {"id": current["id"], "name": current["name"]}
            for field in CHARACTER_FIELDS:
                if field in _IMPORT_PROTECTED_FIELDS:
                    continue
                if field in raw:
                    val = incoming.get(field)
                    if isinstance(val, str) and not val.strip():
                        continue
                    if isinstance(val, list) and not val:
                        continue
                    if val is None:
                        continue
                    overlay[field] = val
            merged_single = merge_imported_character_cards([current], [overlay])
            if merged_single:
                restored = dict(merged_single[0])
                restored["id"] = current["id"]
                restored["name"] = current["name"]
                restored["enabled"] = current.get("enabled", True)
                restored["is_primary"] = current.get("is_primary", False)
                restored["co_occurrence"] = dict(current.get("co_occurrence") or {})
                result[match_idx] = normalize_character_card(restored)
            updated += 1

    return normalize_character_cards(result), {"added": added, "updated": updated, "skipped": skipped}
