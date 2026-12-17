---
name: harness-workflow
description: 内置 Agent 作为 RenpyBox 本地化工程 Harness 的标准排查、规划、批量维护角色卡/世界观/词库、受保护改写 tl 与核验工作流
---

# RenpyBox 本地化工程 Harness 工作流

## 1. 先观测，再动手
遇到任何复杂需求或问题排查，先按需调用只读观测工具拿一手事实，不要凭空猜测：
- 查看全局状态与开关：`get_app_workspace_state`
- 查看源码文件与台词：`list_project_files` → `grep_project_files` → `read_project_file`（单次上限 300 行，按需分页）
- 排查 AI 漏提、空结果、截断或报错：`list_llm_traces(status="warning")` / `list_llm_traces(caller="glossary")` → `get_llm_trace(trace_id)` 直看发送给 AI 的 `chunk_preview`、完整 `think` 思考过程与原始返回
- 排查运行日志：`read_recent_logs(lines=120, level="WARNING")` 或 `level="THINK"` / `level="LLM"`

## 2. 多步任务先立计划
超过 2 步的复杂任务（例如补全整批角色卡、清理术语并修复译文）先调用 `update_agent_plan(steps)` 列出步骤并标明 `in_progress`，每完成一步及时更新状态。

## 3. 角色卡、世界观与词库维护闭环
- 发现角色卡缺漏主要人物时：
  1. 先用 `get_worldbook` 和 `list_character_cards` 核对已有资料；
  2. 世界观已有描述但缺卡时，直接调用 `extract_characters_from_worldbook` 补建；
  3. 术语表里已有角色词条时，用 `import_characters_from_glossary` 批量转卡；
  4. 需要精细调整人设/别名/译名/语气时，先 `grep_project_files` 核对原台词，再用 `upsert_character_card` 落盘，错误卡片用 `delete_character_card` 清理。
- 维护术语与禁翻表：
  - `list_glossary` / `upsert_glossary_entries` / `delete_glossary_entries`
  - `list_preserve` / `upsert_preserve_entries` / `delete_preserve_entries`
  - 发现游戏变量 `[var]` 缺失保护时调用 `scan_preserve_variables(merge=True)`（保留手工与已禁用项）。

## 4. 受自动快照保护的 tl 修改与回档
- 修改译文仅允许通过 `edit_tl_file` 操作 `game/tl/<语言>/` 下的文本文件；绝不直接修改 `game/` 源码；`RenpyBox_Translation/` 下的翻译缓存与输出请用 `write_translation_batch` 修改。
- `edit_tl_file` 每次写入前会自动通过 `TlBackupService` 打快照；如发现改错，立即用 `list_tl_snapshots` 和 `restore_tl_snapshot` 回档（回档前也会自动生成 `pre_restore` 快照）。
- 改完后用 `read_project_file` 或 `scan_script_errors` 复核语法与占位符无误，再汇报最终结论。
