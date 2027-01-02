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

<img width="1600" height="1000" alt="RenpyBox desktop Translation Task page (dark)" src="./docs/screenshots/desktop-translation-en.png" />

<p align="center">Historical desktop UI demo screenshot (0.9.1 UI); project paths, translations, and progress are demo data</p>

<details>
<summary>More screenshots</summary>

**Ren'Py Toolbox** (light; English UI)

<img width="1600" height="1120" alt="RenpyBox desktop Toolbox (light, English)" src="./docs/screenshots/desktop-toolbox-en.png" />

**Proofreading** (Chinese UI, optional)

<img width="1600" height="1000" alt="RenpyBox desktop Proofreading (dark, Chinese UI)" src="./docs/screenshots/desktop-proofreading-zh.png" />

**Character / Worldbook Workbench** (Chinese UI, optional; includes prompt preview)

<img width="1600" height="1000" alt="RenpyBox desktop Character and Worldbook Workbench (light, Chinese UI)" src="./docs/screenshots/desktop-workbench-zh.png" />

</details>

## Special Notice ⚠️

- This tool is for lawful use only. Any use of this tool for unlawful, infringing, or illegal profit-making activities is neither endorsed nor supported by the project; the person engaging in such conduct bears the relevant legal responsibility under applicable law.

## Feature Advantages 📌

- Desktop UI: Translation Task, Proofreading, Ren'Py Toolbox, Character / Worldbook Workbench, Agent Assistant, and **Ren'Py Game Studio**; light / dark themes and Chinese / English UI (some strings may still appear in Chinese).
- Dual-mode isolation (Translation / Game Studio): switch directly from the top bar; Studio projects (`studio_project_path`) and recent lists are completely isolated from translation projects.
- One-click translation wizard: automatically detects `game/tl/<lang>` and supports incremental or full extraction and resume from checkpoints. On the task page you can Stop, Continue Task, Write translation files, and Retry failed items.
- Glossary and do-not-translate management: extract character names, manage local glossaries and preserved-text lists, protect text, apply replacements, and clean mixed-language text. The workbench maintains character cards and worldbook entries, with prompt preview and editing.
- Free translation: built-in Microsoft Bing, Google, and Bilibili interfaces require no API key. Bing and Google also work with the local glossary.
- Concurrent engines: built-in templates for OpenAI, DeepSeek, Anthropic, Google, Volcano Engine, and more; custom endpoints can be added under API. Adjust concurrent-task and RPM limits in Basic Settings.
- High-fidelity formatting: AST completion, missing-text scanning, and `miss_patch` support generate `replace_text*.rpy` patches while preserving existing translations.
- Ren'Py toolbox: RPY formatting, indentation and quote checks and repairs, trailing-space cleanup, batch font replacement, RPA unpacking and packing, RPYC decompilation, language entry and default-language settings, and Android packaging through the Android wrapper workflow.
- Progress visibility: the Translation Task page shows tokens, progress, and task status.
- Story blueprint (Translation mode): lays out every story segment by chapter with its file and line number, line count, and translation progress, draws where each choice / jump goes and where it comes from, and shows the scene image for the moment. Use it to learn the structure before translating and to find untranslated segments while translating.
- Character relationship graph: mines relationships from `.rpy` files using the honorific words in the source text, so it does not require translating or generating a worldbook first; when there is no data it tells you the next step based on a project check (no bound project, not unpacked, or not scanned yet).

![Story blueprint: story segments and jump targets by chapter](./docs/screenshots/desktop-story-blueprint-zh.png)

## Game Studio Mode (Ren'Py Studio) 🎮

Switch to **Game Studio** from the top bar to build your own Ren'Py 8 visual novel visually without touching Translation mode:

1. **Create or open a project**: scaffold a minimal runnable Ren'Py 8 project in one click (or open an existing folder containing `game/`).
2. **Blueprint wiring (story structure)**: UE5-inspired node cards with color-coded headers, background thumbnails, and left/right execution pins. Drag a wire from an output pin to another node's input pin to create a jump or player choice branch automatically, or hover a wire and click `×` to disconnect.
3. **Puzzle blocks (scenes & dialogue)**: Scratch/Blockly-inspired color-coded block palette on the left — click or drag interlocking blocks (background, character sprite, dialogue, music, C-shaped choice container, jump, ending) into the stack, synced live with the 16:9 stage preview and raw `.rpy` code view.
4. **Playtest / Lint / Distribute**: run Lint checks, launch `--warp` playtests from any node, invoke the AI writing assistant, prepare `tl/` translation folders, and package builds via the Ren'Py SDK.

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

Get installers or portable archives for Windows, macOS, and Linux from [GitHub Releases](https://github.com/dclef/RenpyBox/releases). The desktop app bundles its Python 3.12 runtime, so a separate Python installation is not required. See the [desktop guide](./desktop/README.md) for details.

Release assets (example: `v0.11.1`):

| Platform | File | Purpose |
| --- | --- | --- |
| **Windows x64** | `RenpyBox-0.11.1-x64.exe` | Inno Setup 6 installer (recommended; live per-file extraction progress & automatic legacy NSIS migration) |
| **Windows x64** | `RenpyBox-0.11.1-x64.zip` | Portable ZIP; extract fully, then run the app inside |
| **macOS arm64** | `RenpyBox-0.11.1-mac-arm64.dmg` | Apple Silicon disk image (for unsigned builds, right-click → Open or run `xattr -cr /Applications/RenpyBox.app`) |
| **macOS arm64** | `RenpyBox-0.11.1-mac-arm64.zip` | Apple Silicon portable ZIP |
| **Linux x64** | `RenpyBox-0.11.1-linux-x64.AppImage` | Portable AppImage (`chmod +x` and run) |
| **Linux x64** | `RenpyBox-0.11.1-linux-x64.tar.gz` | Portable tar.gz archive |

Desktop packaged builds check GitHub Releases and download the full installer matching your platform (`.exe` / `.dmg` / `.AppImage`) with byte-size and SHA-256 verification before launch; incremental/differential patches are not used. The app keeps its config in `%APPDATA%\RenpyBox` (the legacy `RenpyBox-newUI` folder is migrated automatically on first launch). To migrate from the older Python app, open **Platforms** and choose **Add Platform → Import from older version**, then select the old app's `config.json`; keys live in Windows Credential Manager and are picked up automatically.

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

- 2027-01-02 v0.11.1:
  - Fixed Studio asset previews returning HTTP 401 in desktop mode (allowed query tokens on `/api/studio/asset` with a media extension whitelist), added `image` definition and subfolder asset matching, and added broken-image fallbacks.
  - Redesigned Studio into a 3-step workflow bar, a UE5-style Blueprint canvas (color-coded role headers, aligned exec pins, drag-to-connect rubber-band wiring, and hover `×` disconnect), and a Scratch/Blockly-style puzzle block editor (left color-coded drag/click palette, rounded Hat block, C-shaped choice container, flat Ending cap, and collapsed advanced code pill).
  - Improved the in-app updater dialog with a live download progress modal (background / cancel) and a platform-aware install-ready confirmation modal.

- 2027-01-02 v0.11.0:
  - Isolated Ren'Py Studio mode: added a top-bar Translation / Game Studio switcher with fully isolated Studio project state and recent projects; includes project scaffolding, AI script assistant with Lint fix, live stage preview, `tl/` bridge, and headless SDK distribution.
  - Visual Blueprint Canvas & Block Editor: Studio now opens to an interactive story blueprint canvas with background thumbnails, Bezier branch edges, drag/pan/zoom, and auto-linked node creation; double-click any node for zero-code card-based editing losslessly synced with raw Ren'Py code.
  - Cross-platform & cleanup: added macOS (Apple Silicon DMG/ZIP) and Linux (x64 AppImage/tar.gz) desktop releases alongside Windows; fixed the proofreading cancel race (#36) and Studio block editor issues; decluttered repo root and organized renderer modules into `lib/`, `components/`, and `pages/studio/`.

- 2026-12-30 v0.10.3:
  - Thinking control & Agent proxy: added Ollama thinking control and per-platform thinking parameter formats (#31); fixed Agent requests ignoring the app's Network Proxy setting and unified the shared `LLMTransport` layer across translation and Agent channels.
  - Slimming & performance: upgraded the bundled backend runtime to Python 3.12; focused strictly on Ren'Py by removing 105MB of unused NER models, non-Ren'Py format handlers, and `pandas`/`numpy` dependencies (all Ren'Py JSON and Excel import/export features remain intact); upgraded SQLite cache persistence to row-level incremental `UPDATE`, speeding up autosaves and proofreading writes by ~22x on large projects.
  - Security & SDK foundation: added a per-launch 256-bit `X-RenpyBox-Token` ASGI auth middleware, WebSocket token check, and strict local CORS allowlist (with automatic Electron & MCP token wiring); introduced unified `RenpySdkService` and `/api/sdk` endpoints for SDK detection, source-project lint fallback, playtest launch, and Ren'Py 8 project scaffolding.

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

- The module design was inspired by [renpy-translator](https://github.com/anonymousException/renpy-translator).
- See the [RenpyBox user tutorial](https://www.bilibili.com/video/BV1KPBoBhEMD) for a walkthrough.
- See the [Ren'Py translation documentation](https://docs.dclef.com/) for more information.
