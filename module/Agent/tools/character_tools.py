"""内置 Agent 的角色卡与世界观全量读写工具（复用 ProjectAssetsRepository 与 Workbench 服务）。"""

from __future__ import annotations

from typing import Any

from module.Agent.tools.project_tools import ConfigLoader, _config, _not_set, _resolve_paths
from module.Agent.types import ToolResult
from module.Cache.CacheManager import CacheManager
from module.Config import Config
from module.Engine.Engine import Engine
from module.Engine.Translator.ProjectAssetsRepository import ProjectAssetsRepository
from module.Localizer.Localizer import Localizer
from module.Workbench.AnalysisService import AnalysisServiceError, WorkbenchAnalysisService
from module.Workbench.CharacterImportService import (
    apply_character_import,
    build_cards_from_glossary,
)
from module.Workbench.WorkbenchData import (
    WORLD_FIELDS,
    normalize_character_cards,
    normalize_text,
    normalize_worldbook,
)


def _load_repo(config: Config) -> tuple[ProjectAssetsRepository, Any]:
    repository = ProjectAssetsRepository.from_config(config)
    state = repository.load_into_config(config)
    return repository, state


def list_character_cards(
    *,
    include_drafts: bool = True,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """列出当前项目的正式角色卡与待审核草稿摘要。"""
    current = _config(config, config_loader)
    if _resolve_paths(current) is None:
        return _not_set()
    with CacheManager.LOCK:
        _load_repo(current)
        cards = normalize_character_cards(getattr(current, "renpy_workbench_character_cards", []))
        drafts = (
            normalize_character_cards(getattr(current, "renpy_workbench_generated_character_drafts", []))
            if include_drafts
            else []
        )

    def summarize(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "id": c["id"],
                "name": c["name"],
                "name_translation": c.get("name_translation", ""),
                "aliases": c.get("aliases", []),
                "identity": c.get("identity", ""),
                "faction": c.get("faction", ""),
                "enabled": bool(c.get("enabled", True)),
                "line_count": int(c.get("line_count", 0) or 0),
            }
            for c in items
        ]

    return ToolResult(
        True,
        f"共 {len(cards)} 张正式角色卡，{len(drafts)} 张草稿。",
        data={
            "characters_enabled": bool(getattr(current, "renpy_workbench_character_cards_enable", False)),
            "count": len(cards),
            "draft_count": len(drafts),
            "characters": summarize(cards),
            "drafts": summarize(drafts),
        },
    )


def get_character_card(
    identifier: str,
    *,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """按 id、原名或别名读取单张完整角色卡。"""
    current = _config(config, config_loader)
    if _resolve_paths(current) is None:
        return _not_set()
    query = normalize_text(identifier)
    if not query:
        return ToolResult(False, "请提供角色 ID 或名称。", code="INVALID_ARGUMENT")
    folded = query.casefold()
    with CacheManager.LOCK:
        _load_repo(current)
        cards = normalize_character_cards(getattr(current, "renpy_workbench_character_cards", []))
        drafts = normalize_character_cards(getattr(current, "renpy_workbench_generated_character_drafts", []))

    for source_name, pool in (("formal", cards), ("draft", drafts)):
        for card in pool:
            tokens = [
                card.get("id", ""),
                card.get("name", ""),
                card.get("name_translation", ""),
                *(card.get("aliases", []) or []),
            ]
            if any(normalize_text(tok).casefold() == folded for tok in tokens):
                return ToolResult(
                    True,
                    f"已找到角色卡：{card['name']}（{source_name}）",
                    data={"source": source_name, "card": card},
                )
    return ToolResult(False, f"未找到角色卡：{query}", code="CHARACTER_NOT_FOUND")


def upsert_character_card(
    *,
    card: dict[str, Any] | None = None,
    cards: list[dict[str, Any]] | None = None,
    strategy: str = "overwrite",
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """新增或更新单张/多张正式角色卡并落盘到 ProjectAssetsRepository。"""
    current = _config(config, config_loader)
    if _resolve_paths(current) is None:
        return _not_set()
    incoming: list[dict[str, Any]] = []
    if isinstance(card, dict):
        incoming.append(card)
    if isinstance(cards, list):
        incoming.extend(item for item in cards if isinstance(item, dict))
    if not incoming:
        return ToolResult(False, "请提供至少一张角色卡（card 或 cards）。", code="INVALID_ARGUMENT")
    for item in incoming:
        if not normalize_text(item.get("name", "")):
            return ToolResult(False, "每张角色卡必须包含非空的 name 字段。", code="INVALID_ARGUMENT")
    mode = strategy if strategy in ("merge", "skip", "overwrite") else "overwrite"

    with CacheManager.LOCK:
        repository, _ = _load_repo(current)
        updated, stats = apply_character_import(
            getattr(current, "renpy_workbench_character_cards", []),
            incoming,
            strategy=mode,
        )
        current.renpy_workbench_character_cards = updated
        repository.save_workbench_view(current)

    return ToolResult(
        True,
        f"角色卡已保存：新增 {stats['added']} 张，更新 {stats['updated']} 张，跳过 {stats['skipped']} 张（总计 {len(updated)} 张）。",
        data={
            **stats,
            "total": len(updated),
            "names": [c["name"] for c in incoming],
        },
    )


def delete_character_card(
    identifier: str,
    *,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """按 id 或精确名称删除正式角色卡。"""
    current = _config(config, config_loader)
    if _resolve_paths(current) is None:
        return _not_set()
    query = normalize_text(identifier)
    if not query:
        return ToolResult(False, "请提供要删除的角色 ID 或名称。", code="INVALID_ARGUMENT")
    folded = query.casefold()

    with CacheManager.LOCK:
        repository, _ = _load_repo(current)
        cards = normalize_character_cards(getattr(current, "renpy_workbench_character_cards", []))
        kept: list[dict[str, Any]] = []
        removed: dict[str, Any] | None = None
        for card in cards:
            if removed is None and (
                card["id"].casefold() == folded or card["name"].casefold() == folded
            ):
                removed = card
                continue
            kept.append(card)
        if removed is None:
            return ToolResult(False, f"未找到角色卡：{query}", code="CHARACTER_NOT_FOUND")
        current.renpy_workbench_character_cards = kept
        repository.save_workbench_view(current)

    return ToolResult(
        True,
        f"已删除角色卡：{removed['name']}（剩余 {len(kept)} 张）。",
        data={"deleted_id": removed["id"], "deleted_name": removed["name"], "remaining": len(kept)},
    )


def get_worldbook(
    *,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """读取当前项目的正式世界观与世界观草稿。"""
    current = _config(config, config_loader)
    if _resolve_paths(current) is None:
        return _not_set()
    with CacheManager.LOCK:
        _load_repo(current)
        worldbook = normalize_worldbook(getattr(current, "renpy_workbench_worldbook_data", {}))
        draft = normalize_worldbook(getattr(current, "renpy_workbench_generated_worldbook_draft", {}))
    filled = sum(1 for v in worldbook.values() if v)
    return ToolResult(
        True,
        f"已读取世界观（已填 {filled}/{len(WORLD_FIELDS)} 个字段）。",
        data={
            "worldbook_enabled": bool(getattr(current, "renpy_workbench_worldbook_enable", False)),
            "worldbook": worldbook,
            "worldbook_draft": draft,
            "supported_fields": list(WORLD_FIELDS),
        },
    )


def update_worldbook(
    fields: dict[str, Any],
    *,
    enabled: bool | None = None,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """更新世界观指定字段并落盘，不覆盖角色卡。"""
    current = _config(config, config_loader)
    if _resolve_paths(current) is None:
        return _not_set()
    if not isinstance(fields, dict) or (not fields and enabled is None):
        return ToolResult(False, "请提供至少一个世界观字段或 enabled 开关。", code="INVALID_ARGUMENT")
    unknown = set(fields) - set(WORLD_FIELDS)
    if unknown:
        return ToolResult(
            False,
            f"不支持的世界观字段：{', '.join(sorted(unknown))}；可用字段：{', '.join(WORLD_FIELDS)}",
            code="INVALID_WORLD_FIELD",
        )

    with CacheManager.LOCK:
        repository, _ = _load_repo(current)
        merged = normalize_worldbook(getattr(current, "renpy_workbench_worldbook_data", {}))
        for key, value in fields.items():
            merged[key] = normalize_text(value)
        current.renpy_workbench_worldbook_data = merged
        if enabled is not None:
            current.renpy_workbench_worldbook_enable = bool(enabled)
        repository.save_workbench_view(current)

    return ToolResult(
        True,
        f"已更新世界观字段：{', '.join(sorted(fields.keys())) or 'worldbook_enabled'}。",
        data={
            "updated_fields": sorted(fields.keys()),
            "worldbook_enabled": bool(current.renpy_workbench_worldbook_enable),
            "worldbook": merged,
        },
    )


def extract_characters_from_worldbook(
    *,
    preview: bool = False,
    strategy: str = "merge",
    refine: bool = False,
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """从当前世界观提取缺失角色卡；默认直接按 merge 策略写入正式角色卡。"""
    current = _config(config, config_loader)
    if _resolve_paths(current) is None:
        return _not_set()
    with CacheManager.LOCK:
        _load_repo(current)
        existing = normalize_character_cards(getattr(current, "renpy_workbench_character_cards", []))
        worldbook = normalize_worldbook(getattr(current, "renpy_workbench_worldbook_data", {}))
        if not any(worldbook.values()):
            worldbook = normalize_worldbook(getattr(current, "renpy_workbench_generated_worldbook_draft", {}))

    # 本工具直接调 AnalysisService，不经过工作台路由；必须自己占住引擎，
    # 否则 engine_reserved=True 在 IDLE 下不会生效，分析期间翻译任务仍可抢入。
    engine = Engine.get()
    if not engine.try_set_status(Engine.Status.IDLE, Engine.Status.TESTING):
        return ToolResult(False, Localizer.get().agent_tool_engine_busy, code="ENGINE_BUSY")

    service = WorkbenchAnalysisService()
    try:
        try:
            platform = service.ensure_analysis_ready(current, engine_reserved=True)
            extracted = service.extract_characters_from_worldbook(
                current,
                platform,
                worldbook,
                existing,
                refine=refine,
            )
        except AnalysisServiceError as exc:
            return ToolResult(
                False,
                str(exc),
                code="WORLDBOOK_EXTRACT_FAILED",
                data={"trace_id": getattr(exc, "trace_id", "")},
            )

        drafts = extracted.get("drafts", [])
        if preview or not drafts:
            return ToolResult(
                True,
                f"从世界观识别到 {len(drafts)} 位缺失角色（已跳过已有 {len(extracted.get('skipped_existing', []))} 位）。",
                data={"preview": True, **extracted},
            )

        mode = strategy if strategy in ("merge", "skip", "overwrite") else "merge"
        with CacheManager.LOCK:
            repository, _ = _load_repo(current)
            updated, stats = apply_character_import(
                getattr(current, "renpy_workbench_character_cards", []),
                drafts,
                strategy=mode,
            )
            current.renpy_workbench_character_cards = updated
            repository.save_workbench_view(current)

        return ToolResult(
            True,
            f"已从世界观补建角色卡：新增 {stats['added']} 张，更新 {stats['updated']} 张，跳过已有 {len(extracted.get('skipped_existing', []))} 位。",
            data={"preview": False, **extracted, **stats, "total": len(updated)},
        )
    finally:
        engine.release_status(Engine.Status.TESTING)


def import_characters_from_glossary(
    *,
    selected_srcs: list[str] | None = None,
    preview: bool = False,
    strategy: str = "merge",
    config: Config | None = None,
    config_loader: ConfigLoader | None = None,
) -> ToolResult:
    """从当前项目术语表批量导入角色卡（默认自动筛选 type == '角色'）。"""
    current = _config(config, config_loader)
    paths = _resolve_paths(current)
    if paths is None:
        return _not_set()

    with CacheManager.LOCK:
        repository, state = _load_repo(current)
        existing = normalize_character_cards(getattr(current, "renpy_workbench_character_cards", []))
        metadata = state.analysis_candidates.get("glossary_metadata", {})
        entries: list[dict[str, Any]] = []
        for item in state.assets.glossary:
            data = item.to_dict() if hasattr(item, "to_dict") else dict(item)
            meta = metadata.get(data.get("record_id", ""), {})
            entries.append({
                "src": data.get("source", ""),
                "dst": data.get("target", ""),
                "info": data.get("note", ""),
                "type": str(meta.get("type", "")),
            })
        if not entries:
            entries = list(getattr(current, "glossary_data", []) or [])

    built = build_cards_from_glossary(
        entries,
        selected_srcs=selected_srcs,
        existing_cards=existing,
        project_root=paths.project_root,
    )
    if preview or not built["drafts"]:
        return ToolResult(
            True,
            f"术语表可转换为角色卡 {built['total']} 条。",
            data={"preview": True, **built},
        )

    mode = strategy if strategy in ("merge", "skip", "overwrite") else "merge"
    with CacheManager.LOCK:
        repository, _ = _load_repo(current)
        updated, stats = apply_character_import(
            getattr(current, "renpy_workbench_character_cards", []),
            built["drafts"],
            strategy=mode,
        )
        current.renpy_workbench_character_cards = updated
        repository.save_workbench_view(current)

    return ToolResult(
        True,
        f"已从术语表导入角色卡：新增 {stats['added']} 张，更新 {stats['updated']} 张，跳过 {stats['skipped']} 张。",
        data={"preview": False, **built, **stats, "total": len(updated)},
    )
