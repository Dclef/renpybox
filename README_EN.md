# RenpyBox

<div align="center">
  <img src="./resource/icon.ico" width="196px" />
</div>
<div align="center">
  <img src="https://img.shields.io/github/v/release/dclef/RenpyBox" />
  <img src="https://img.shields.io/github/license/dclef/RenpyBox" />
  <img src="https://img.shields.io/github/stars/dclef/RenpyBox" />
</div>
<p align="center">An AI-powered toolbox for one-click translation of Ren'Py and visual novel text</p>

## README 🌍

- [中文](./README.md)
- English (this page)
- Please avoid Chinese characters in file paths

## Overview 📢

- RenpyBox combines text extraction, translation, proofreading, repair, and packaging in one Ren'Py localization toolbox. The desktop app (Electron + web UI) is the only frontend; the old Python / Qt5 interface and packaging pipeline were removed, leaving a headless Python backend and the desktop shell.
- Intended users: visual novel developers, fan translation teams, and Ren'Py translators.
- **[SiliconFlow](https://cloud.siliconflow.cn/i/Cvmvkm5d) is recommended for translation.**

<img width="1600" height="1000" alt="RenpyBox 0.9.1 desktop Translation Task page (dark)" src="./docs/screenshots/desktop-translation-en.png" />

<p align="center">Desktop 0.9.1; project paths, translations, and progress are demo data</p>

<details>
<summary>More screenshots</summary>

**Ren'Py Toolbox** (light; English UI)

<img width="1600" height="1120" alt="RenpyBox 0.9.1 desktop Toolbox (light, English)" src="./docs/screenshots/desktop-toolbox-en.png" />

**Proofreading** (Chinese UI, optional)

<img width="1600" height="1000" alt="RenpyBox 0.9.1 desktop Proofreading (dark, Chinese UI)" src="./docs/screenshots/desktop-proofreading-zh.png" />

**Character / Worldbook Workbench** (Chinese UI, optional; includes prompt preview)

<img width="1600" height="1000" alt="RenpyBox 0.9.1 desktop Character and Worldbook Workbench (light, Chinese UI)" src="./docs/screenshots/desktop-workbench-zh.png" />

</details>

## Special Notice ⚠️

- This tool is for lawful use only. Any use of this tool for unlawful, infringing, or illegal profit-making activities is neither endorsed nor supported by the project; the person engaging in such conduct bears the relevant legal responsibility under applicable law.

## Feature Advantages 📌

- Desktop UI: Translation Task, Proofreading, Ren'Py Toolbox, Character / Worldbook Workbench, and Agent Assistant; light / dark themes and Chinese / English UI (some strings may still appear in Chinese).
- One-click translation wizard: automatically detects `game/tl/<lang>` and supports incremental or full extraction and resume from checkpoints. On the task page you can Stop, Continue Task, Write translation files, and Retry failed items.
- Glossary and do-not-translate management: extract character names, manage local glossaries and preserved-text lists, protect text, apply replacements, and clean mixed-language text. The workbench maintains character cards and worldbook entries, with prompt preview and editing.
- Free translation: built-in Microsoft Bing, Google, and Bilibili interfaces require no API key. Bing and Google also work with the local glossary.
- Concurrent engines: built-in templates for OpenAI, DeepSeek, Anthropic, Google, Volcano Engine, and more; custom endpoints can be added under API. Adjust concurrent-task and RPM limits in Basic Settings.
- High-fidelity formatting: AST completion, missing-text scanning, and `miss_patch` support generate `replace_text*.rpy` patches while preserving existing translations.
- Ren'Py toolbox: RPY formatting, indentation and quote checks and repairs, trailing-space cleanup, batch font replacement, RPA unpacking and packing, RPYC decompilation, language entry and default-language settings, and Android packaging through the Android wrapper workflow.
- Progress visibility: the Translation Task page shows tokens, progress, and task status.
- Story blueprint: lays out every story segment by chapter with its file and line number, line count, and translation progress, draws where each choice / jump goes and where it comes from, and shows the scene image for the moment. Use it to learn the structure before translating and to find untranslated segments while translating.
- Character relationship graph: mines relationships from `.rpy` files using the honorific words in the source text, so it does not require translating or generating a worldbook first; when there is no data it tells you the next step based on a project check (no bound project, not unpacked, or not scanned yet).

![Story blueprint: story segments and jump targets by chapter](./docs/screenshots/desktop-story-blueprint-zh.png)

## Toolbox Modules 🧰

The desktop Ren'Py Toolbox has 26 tools in four groups:

- **Recommended (9)**: Resume translation, One-click translation, Review & polish, Apply translations, Install fonts, Add language switch, Default language, Glossary, Preserved text
- **Translation (7)**: RPY extraction rules, Extract to TL, Translate RPY, HOOK translation, Translate source, Fill missing text, Text extract JSON
- **Text & assets (4)**: Honorific bridge, Structure export, Batch correction, Name extraction
- **Engineering (6)**: Unpack / pack, Script repair, Translation reuse, Android packaging, Web / AI translation wizard, Game mod injection

Open proofreading from Toolbox **Review & polish**, or from Translation Task via **Open Proofreading**. Edits save to the translation cache; writing back to the game uses **Write translation files** or **Apply translations**. Editing in proofreading does not automatically rewrite game files.

## Supported Text Formats 🏷️

- Ren'Py exports: `.rpy`
- Local glossaries and replacement rules
- More formats will be added over time. Feature requests are welcome in Issues.

## Download and Migration

Get the Windows x64 installer or ZIP from [GitHub Releases](https://github.com/dclef/RenpyBox/releases). The desktop app includes its runtime, so a separate Python installation is not required. See the [desktop guide](./desktop/README.md) for details.

Release assets:

| File | Purpose |
| --- | --- |
| `RenpyBox-0.9.4-x64.exe` | Windows installer (recommended) |
| `RenpyBox-0.9.4-x64.zip` | Portable ZIP; extract fully, then run the app inside |

Desktop packaged builds prefer an incremental update from the previous version and fall back to the full installer for other versions or if the incremental update fails (with size and SHA-256 verification). The app keeps its config in `%APPDATA%\RenpyBox` (the legacy `RenpyBox-newUI` folder is migrated automatically on first launch). To migrate from the older Python app, open **Platforms** and choose **Add Platform → Import from older version**, then select the old app's `config.json`; keys live in Windows Credential Manager and are picked up automatically.

Older SQLite and JSON translation caches remain usable; upgrading does not force a conversion. For backup or continuing on another machine, open **Project Settings → Project File (.rbox)**:

1. Bind the matching game, choose **Create Project File from Older Data**, and select the old output folder or its `cache` folder. Older data outside the game folder is supported.
2. Check the source, format, item count, and current game in the preview, then choose where to save. This only creates an `.rbox` file: older data stays unchanged and the current cache is not replaced. Project settings come from this app; the older program's configuration is not read automatically.
3. Bind the same game at the destination, choose **Import Project File**, and confirm the preview. Import backs up the existing cache first and restores it if import fails.

An `.rbox` file is a manual snapshot: save it again after further translation or setting changes. It contains the translation cache and allowed project settings, without game source files, API platforms, or credentials. Keep the game files separately and use **Import from older version** above to migrate API platforms.

## Quick Start

1. In **API**, select or add a translation interface and test it. New setups default to **Microsoft Bing Translate (Free)**. Google Translate (Free) typically needs a proxy in mainland China. **Bilibili (Free)** uses `Index-Translate-35B-A3B` without an API key. If a free service reports a rate limit or quota error, wait and try again or change your public IP or proxy endpoint. If an older version fails a Bing interface test with a `NoneType` / `xpath` error, update RenpyBox. The updated adapter calls `www.bing.com` directly to avoid the empty response caused by the old China hostname redirect.
2. In **Project Settings**, choose the input folder and languages, or open Toolbox **One-click translation** and select a game folder to prepare text.
3. Open **Translation Task**, confirm the active API and input / output folders, then start. Use **Stop** and **Continue Task**; failed items can be retried with **Retry failed items**.
4. Review via Toolbox **Review & polish** or **Open Proofreading** on the task page; when ready, use **Write translation files**. Proofreading does not write game files by itself.
5. If needed, use **Apply translations**, install fonts, add a language switch, or set the default language.

## Recent Updates 📅

- 2027-01-02 v0.11.0:
  - Isolated Ren'Py Studio mode: added a top-bar Translation / Game Studio switcher with fully isolated Studio project state and recent projects; includes project scaffolding, AI script assistant with Lint fix, live stage preview, `tl/` bridge, and headless SDK distribution.
  - Visual Blueprint Canvas & Block Editor: Studio now opens to an interactive story blueprint canvas with background thumbnails, Bezier branch edges, drag/pan/zoom, and auto-linked node creation; double-click any node for zero-code card-based editing losslessly synced with raw Ren'Py code.
  - Fixes & directory cleanup: fixed the proofreading cancel state/lock race (#36) and `prepare-tl` nested `game/game/tl` path; removed dead files and organized renderer modules into `lib/`, `components/`, and `pages/studio/` (86 → 24 top-level entries).

- 2026-12-30 v0.10.3:
  - Thinking control & Agent proxy: added Ollama thinking control and per-platform thinking parameter formats (#31); fixed Agent requests ignoring the app's Network Proxy setting and unified the shared `LLMTransport` layer across translation and Agent channels.
  - Slimming & performance: upgraded the bundled backend runtime to Python 3.12; focused strictly on Ren'Py by removing 105MB of unused NER models, non-Ren'Py format handlers, and `pandas`/`numpy` dependencies (all Ren'Py JSON and Excel import/export features remain intact); upgraded SQLite cache persistence to row-level incremental `UPDATE`, speeding up autosaves and proofreading writes by ~22x on large projects.
  - Security & SDK foundation: added a per-launch 256-bit `X-RenpyBox-Token` ASGI auth middleware, WebSocket token check, and strict local CORS allowlist (with automatic Electron & MCP token wiring); introduced unified `RenpySdkService` and `/api/sdk` endpoints for SDK detection, source-project lint fallback, playtest launch, and Ren'Py 8 project scaffolding.

- 2026-12-27 v0.10.2:
  - Fixed false stream-degradation detection when source lines contain long repeated characters or onomatopoeia; pure onomatopoeia lines no longer fail similarity checks and retry indefinitely.

- 2026-12-20 v0.10.1:
  - External harness support: a zero-dependency stdio MCP server (`scripts/renpybox_mcp/`) exposes 16 tools for project info, snapshots, extraction, do-not-translate lists, glossary, character cards and worldbook, job status and LLM traces to DSH, Claude Code and Cursor.
  - Agent experience: the `ask_user` question tool, Continue after hitting the iteration limit, input queueing while running, task-plan checklist saved with the session, tool card durations and key arguments, live expanded thinking, current plan step in the stage strip, per-round seconds and generation-time tok/s, context-compression notices, and a Full access setting (off by default; when enabled, confirmation-gated tools run without prompts).
  - Translation and workbench: glossary chunking speedup with identical output (about 3.0s to 0.4s), CJK-calibrated token estimates, read-only `read_translation_batch` review mode, `translation_status` `wait_seconds`, per-column import mapping and selectable worldbook backfill, worldbook names as candidates, job-based snapshot restore with progress and faster snapshot compression, and engine reservation before `/reinject`.
  - Tracing and logs: larger default trace limits (thinking 64KB, chunk/response 32KB, translate preview 8KB), TTFT / HTTP status / attempt count, usage-calibrated context estimation with auto-compress retry, `app.log` rotation and disk log redaction, and checkpoint cleanup.
  - Many fixes: bilingual tool texts, do-not-translate tl fallback scanning only the current language (including `<lang>_new` and new/translate-python lines), import mapping edge cases, Agent file-tool sandbox and grep ReDoS hardening, atomic snapshot restore, and cross-session plan isolation.

- 2026-12-17 v0.9.18:
  - Full LLM observability: glossary extraction, worldbook/character analysis, translation, and Agent calls now log requests, responses, and thinking traces; Runtime Logs adds level, LLM-only, and THINK filters, and extraction / workbench pages can inspect chunk inputs, full thinking, and raw responses.
  - Glossary extraction now builds sequential file-order chunks with a read-only pre-run estimate dialog; incremental extraction merges directly into `tl/<language>` by default with automatic zip snapshots and reversible one-click restore.
  - Character scanning now catches prioritized `define`, `default`, `DynamicCharacter`, and `[variable]` speakers, and Workbench adds previewed Backfill from Worldbook, Import from Glossary, and Excel/CSV import; do-not-translate Rescan now merges non-destructively and falls back to existing tl files when source scripts are packaged.
  - Agent Assistant adds image input and scene restoration, plus localization harness tools for read-only source search, character/worldbook/lexicon editing, snapshot-protected tl edits and rollback, and log/LLM trace inspection; also fixes Claude thinking 400 errors and one-click apply errors under in-place incremental mode.

- 2026-12-16 v0.9.17:
  - Fixed missing glyphs on custom buttons and combat text. Run **One-click replace** under **Font Injection** > **Advanced** to update hard-coded `style` and `text` fonts.
  - Font scans report the number of compiled scripts without sources. Decompile those `.rpyc` or `.rpymc` files before replacing their fonts.

See [CHANGELOG.md](./CHANGELOG.md) for the complete change history.

## FAQ 📥

- Packaged desktop app config and shell logs default to `%APPDATA%\RenpyBox` (legacy `%APPDATA%\RenpyBox-newUI` is migrated automatically). When reporting an issue, prefer **Runtime Logs** to export or open the relevant files.
- Translation caches live in the `cache` subdirectory of the **current output folder** (not a fixed app `output/cache`). After pausing a task, you can continue it directly or export the completed portion.
- If an external API times out or is rate-limited, adjust concurrent-task and RPM limits in **Basic Settings**, not under **API**.

## Feedback and Support 💬

- Issues and pull requests are welcome for bug reports, suggestions, and contributions.
- Please attach relevant logs: use **Runtime Logs** to export or open files.
- QQ group: 821152470

## Acknowledgements 🙏

- Early versions referenced the former Python version of [LinguaGacha](https://github.com/neavo/LinguaGacha); the related code has since been reimplemented. Some code and architecture were adapted from [AiNiee](https://github.com/NEKOparapa/AiNiee).
- The module design was inspired by [renpy-translator](https://github.com/anonymousException/renpy-translator).
- See the [RenpyBox user tutorial](https://www.bilibili.com/video/BV1KPBoBhEMD) for a walkthrough.
- See the [Ren'Py translation documentation](https://docs.dclef.com/) for more information.
