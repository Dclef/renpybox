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

- 2026-12-20 v0.10.2:
  - Agent settings gain a "Full access" toggle (`agent_full_access`, off by default): when enabled, write/delete/rollback/unpack and other confirmation-gated tools run without confirmation cards; `ask_user` questions still wait for an answer.
  - Do-not-translate tl fallback again scans the full text of the current language (`tl/<lang>` and `<lang>_new`, including `old`, `new` and `translate python`); `ask_user` timeout is read live from config; the HTTP status / TTFT httpx hook is now fault-tolerant; the name extraction page notes that Agent extraction uses the saved glossary.

- 2026-12-20 v0.10.1:
  - `read_translation_batch` adds a read-only review mode (`mode="review"`), and `translation_status` accepts `wait_seconds` to wait for progress changes instead of polling with extra model requests.
  - Agent messages now show how many times the context was auto-compressed; the record survives reopening a history session.
  - Name extraction page gains an Agent name-extraction entry (estimate → confirm → progress → result); tool texts and parameter descriptions are now localized in English; write tools such as `upsert_*`, worldbook updates and `edit_tl_file` ask for confirmation first.
  - Larger default trace limits (thinking 64KB, chunk/response 32KB, translate preview 8KB); HTTP status is also captured on success and non-streaming TTFT uses the response-header arrival time; `ask_user` has its own 300s configurable timeout.
  - Do-not-translate tl fallback scans only the current language's original lines; import mapping edge cases fixed (explicit all-skip no longer falls back to auto-suggest, a lone name_cn column can supply names); worldbook name extraction improved; `/reinject` reserves the engine up front; Agent plans are isolated per session context.

- 2026-12-20 v0.9.21:
  - Agent gains the `ask_user` tool: the model can ask the user a question with optional choices, and the turn continues after a skip or timeout (default 120s). Also new: a Continue button after hitting the iteration limit, input queueing while running, tool card durations and key arguments, live expanded thinking, the current plan step in the stage strip, per-round seconds, and generation-time tok/s.
  - Context estimation is calibrated from actual usage, and context-length errors trigger automatic compression and retry. Summary compaction now really works on the live path, and truncated tool results carry a structured OUTPUT_TRUNCATED marker.
  - `write_translation_batch` accepts a source fingerprint (`src_fp`) to prevent writing to the wrong row; the glossary flags case-conflict entries; LLM traces show TTFT, HTTP status and attempt number.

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
