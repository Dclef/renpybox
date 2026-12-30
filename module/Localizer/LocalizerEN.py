from module.Localizer.LocalizerZH import LocalizerZH

_PACK_UNPACK_ERROR_EN = {
    "UNSAFE_PATH": "The RPA archive contains unsafe paths. Unpacking was refused.",
    "UNSAFE_INDEX": "The RPA archive index could not be read safely; unpacking was refused.",
    "VALIDATION_FAILED": "RPA archive path validation failed.",
    "NO_GAME_PYTHON": "The game's bundled Python runtime was not found.",
    "MISSING_RESOURCE": "A required unpacking resource is missing.",
    "INVALID_DIR": "The game folder does not exist or is invalid.",
    "EXTRACTOR_FAILED": "The game's Ren'Py unpacker exited with an error.",
    "UNAVAILABLE": "No unpackable RPA files were found, or every unpacking method failed.",
    "UNREN_SKIPPED": "Direct and external unpacking both failed, and the UnRen fallback is disabled because the archives could not be validated safely.",
    "NO_RPA": "The selected game folder contains no .rpa files; nothing to unpack.",
    "SCRIPT_ONLY_UNSUPPORTED": "Scripts-only unpacking failed with both direct and external tools. The UnRen fallback extracts every resource, so it was skipped. Uncheck \"scripts only\" and try again.",
}

class LocalizerEN(LocalizerZH):

    # 目标行预览

    # 保留

    # 通用
    add: str = "Add"
    edit: str = "Edit"
    none: str = "None"
    back: str = "Back"
    next: str = "Next"
    stop: str = "Stop"
    start: str = "Start"
    timer: str = "Timer"
    close: str = "Close"
    alert: str = "Alert"
    warning: str = "Warning"
    confirm: str = "Confirm"
    cancel: str = "Cancel"
    later: str = "Later"
    auto: str = "Auto"
    open: str = "Open"
    select: str = "Select"
    inject: str = "Inject"
    filter: str = "Filter"
    search: str = "Search"
    generate: str = "Generate"
    placeholder: str = "Please enter keywords …"
    search_regex_invalid: str = "Invalid regular expression"
    current_status: str = "Current Status: "

    # 主页面
    app_new_version_toast: str = "New version available: {VERSION}"
    app_new_version_failure: str = "Update download failed: "
    app_new_version_success: str = "Update downloaded"
    app_new_version_waiting_restart: str = "Restarting to install update"
    app_new_version_apply_failure: str = "Failed to apply update: "
    app_settings_page: str = "App Settings"
    app_platform_page: str = "API"
    app_project_page: str = "Project Settings"
    app_renpy_toolbox_page: str = "Ren'Py Toolbox"
    app_workbench_page: str = "Character / Worldbook Workbench"
    app_translation_page: str = "Translation Task"
    app_agent_page: str = "Agent Assistant"
    app_proofreading_page: str = "Proofreading"
    translation_page_progress_empty: str = "0.0%\n0 / 0"
    translation_page_export_preparing: str = "The translation is still preparing. Try writing the translation files again shortly."
    project_page_header_description: str = "Bind a Ren'Py project and configure translation input and output folders"
    app_settings_page_header_description: str = "Manage language, updates, sound, and application display options"
    basic_settings_page_header_description: str = "Adjust concurrency, timeout, and retry thresholds for translation tasks"
    expert_settings_page_header_description: str = "Control prompts, asset analysis, and result checking behavior"
    custom_prompt_page_header_description: str = "Configure translation prompt modes, styles, and preview content"
    app_basic_settings_page: str = "Basic Settings"
    app_expert_settings_page: str = "Expert Settings"
    app_glossary_page: str = "Glossary"
    app_text_preserve_page: str = "Text Preserve"
    app_custom_prompt_navigation_item: str = "Translation Prompts"

    # 路径
    path_result_check_kana: str = "result_check_residual_kana.json"
    path_result_check_hangeul: str = "result_check_residual_hangeul.json"
    path_result_check_text_preserve: str = "result_check_text_preserve.json"
    path_result_check_similarity: str = "result_check_high_similarity.json"
    path_result_check_glossary: str = "result_check_incorrect_glossary.json"
    path_result_check_mixed_translation: str = "result_check_mixed_translation.json"
    path_result_check_untranslated: str = "result_check_untranslated_entries.json"
    path_result_check_retry_count_threshold: str = "result_check_retry_count_reach_threshold.json"

    # 日志
    log_api_test_fail: str = "API test failed … "
    log_task_fail: str = "Translation task failed …"
    free_translation_quota_hint: str = "The free translation service hit a rate or quota limit. Try again later, or change your public IP or proxy endpoint and retry."
    log_read_file_fail: str = "File reading failed …"
    log_write_file_fail: str = "File writing failed …"
    log_read_cache_file_fail: str = "Failed to read cached data from file …"
    log_write_cache_file_fail: str = "Failed to write cached data to file …"
    cache_bound_store_missing: str = "The bound project file no longer exists: {path}"
    translator_max_round: str = "Max rounds"
    translator_current_round: str = "Current round"
    translator_api_url: str = "API URL"
    translator_name: str = "API Name"
    translator_model: str = "Model Name"
    translator_writing: str = "Writing translation data, please wait …"
    translator_done: str = "All texts are translated, translation task finished …"
    translator_fail: str = "Maximum translation rounds reached, some texts are still untranslated. Please check the translation results …"
    translator_stop: str = "Translation task stopped …"
    translator_write: str = "Translation result saved to {PATH} directory …"
    translator_rule_filter_log: str = "Rule filtering completed, {COUNT} entries that do not require translation were filtered in total …"
    translator_language_filter_log: str = "Language filtering completed, {COUNT} entries not containing the target language were filtered in total …"
    translator_task_response_think: str = "Model thinking:\n"
    translator_task_response_result: str = "Model response:\n"
    translator_response_check_fail: str = "Translated text failed check, will automatically retry in the next round of translation"
    translator_response_check_fail_all: str = "All translated text failed check, will automatically retry in the next round of translation"
    translator_response_check_fail_part: str = "Partial translated text failed check, will automatically retry in the next round of translation"
    translator_response_check_fail_line_stats: str = "failed lines {FAILED}/{TOTAL}"
    translator_single_line_mode_summary: str = "Single-line mode: requested {REQUESTED} lines, plain-text fallback {FALLBACK} lines, failed {FAILED} lines, parse failures {MISMATCH} lines"
    translator_task_success: str = "Task time {TIME} seconds, {LINES} lines of text, input tokens {PT}, output tokens {CT}"
    translator_too_many_task: str = "Too many real-time tasks. Details hidden for performance …"
    translator_no_items: str = "No translatable data was found. Please check that the input file and project settings are correct …"
    translator_running: str = "Task is running, please try again later …"
    file_checker_kana: str = "Kana residue check complete, no issues found …"
    file_checker_kana_full: str = "Kana residue check complete, {COUNT} issues found, {PERCENT}%, results written to [green]{TARGET}[/] …"
    file_checker_hangeul: str = "Hangeul residue check complete, no issues found …"
    file_checker_hangeul_full: str = "Hangeul residue check complete, {COUNT} issues found, {PERCENT}%, results written to [green]{TARGET}[/] …"
    file_checker_text_preserve: str = "Text preservation check completed, no issues found …."
    file_checker_text_preserve_full: str = "Text preservation check completed, found {COUNT} potential issues ({PERCENT}%), results written to [green]{TARGET}[/] …."
    file_checker_text_preserve_alert_key: str = "____ALERT____"
    file_checker_text_preserve_alert_value: str = "This file lists entries where text preservation **might** not have worked correctly. Please verify in context!!"
    file_checker_similarity: str = "Similarity check complete, no issues found …"
    file_checker_similarity_full: str = "Similarity check complete, {COUNT} potential issues found, {PERCENT}%, results written to [green]{TARGET}[/] …"
    file_checker_similarity_alert_key: str = "____ALERT____"
    file_checker_similarity_alert_value: str = "This file lists entries with *potentially* high similarity. Please verify in context!"
    file_checker_glossary: str = "Glossary check complete, no issues found …"
    file_checker_glossary_full: str = "Glossary check complete, {COUNT} issues found, {PERCENT}%, results written to [green]{TARGET}[/] …"
    file_checker_mixed_translation: str = "Mixed-language check complete, no issues found …"
    file_checker_mixed_translation_full: str = "Mixed-language check complete, {COUNT} issues found, {PERCENT}%, results written to [green]{TARGET}[/] …"
    platofrm_tester_key: str = "Testing API Key"
    platofrm_tester_messages: str = "Task prompts:"
    platofrm_tester_response_think: str = "Model thinking:"
    platofrm_tester_response_result: str = "Model response:"
    platofrm_tester_result: str = "Tested {COUNT} APIs in total, {SUCCESS} successful, {FAILURE} failed …"
    platofrm_tester_result_failure: str = "Failed Keys:"
    platofrm_tester_running: str = "Task is running, please try again later …"
    response_checker_unknown: str = "Unknown"
    response_checker_fail_data: str = "Data Structure Error"
    response_checker_fail_line_count: str = "Line Count Mismatch"
    response_checker_line_error_kana: str = "Kana Residue"
    response_checker_line_error_hangeul: str = "Hangeul Residue"
    response_checker_line_error_fake_reply: str = "Fake-Reply Residue"
    response_checker_line_error_empty_line: str = "Empty Line"
    response_checker_line_error_mixed_language: str = "Mixed-Language Leakage"
    response_checker_line_error_similarity: str = "High Similarity"
    response_checker_line_error_degradation: str = "Degradation Occurred"

    # 应用设置
    app_update_group_title: str = "About and Updates"
    app_update_group_description: str = "View the current version and check for updates"
    app_update_current_version: str = "Current Version"
    app_update_check: str = "Check for Updates"
    app_update_checking: str = "Checking…"
    app_update_status_not_checked: str = "Updates have not been checked"
    app_update_status_latest: str = "You're up to date"
    app_update_status_new: str = "New version available: {VERSION}"
    app_update_status_downloading: str = "Downloading {DOWNLOADED} / {TOTAL}"
    app_update_status_downloaded: str = "Download complete, restart to apply"
    app_update_cancel: str = "Cancel"
    app_update_cancelling: str = "Cancelling…"
    app_update_install: str = "Restart and Install"
    app_update_install_busy: str = "A task is running. Installing the update will interrupt it and restart the app. Continue?"
    app_update_changelog_title: str = "Changelog"
    app_update_changelog_description: str = "Review changes and fixes by version"
    app_update_changelog_action: str = "View Changelog"
    app_update_details_title: str = "New Version {VERSION}"
    app_update_notes_empty: str = "No release notes are available for this version"
    app_update_release_metadata: str = "Package {SIZE} · Published {DATE}"
    app_update_size_unknown: str = "Size unknown"
    app_update_date_unknown: str = "Date unknown"
    app_update_download: str = "Download Update"
    app_desktop_update_title: str = "Desktop {VERSION} Is Available"
    app_desktop_update_description: str = "The new desktop app needs a separate download and installation. Your Python app and its settings will be kept, without automatic replacement. You can migrate later."
    app_desktop_update_action: str = "Download Desktop App"
    app_desktop_update_toast: str = "Desktop {VERSION} is available. Open Application Settings to view details and download it."
    app_desktop_update_open_failed: str = "Could not open the download page. Please visit GitHub Releases manually."
    app_update_check_latest_toast: str = "You're using the latest version"
    app_update_check_failure: str = "Update check failed: "
    app_update_cancelled: str = "Download cancelled"
    app_changelog_empty: str = "No changelog is available"
    app_settings_page_proxy_url: str = "Example - http://127.0.0.1:7890"
    setting_update_mirror_title: str = "Update Mirrors"
    setting_update_mirror_body: str = "Direct GitHub access is often unavailable, so update downloads try mirrors in the order you select below. Pick presets from the dropdown or add custom URLs underneath; leave the list empty to use the built-in defaults. Mirrors only affect download speed: the installer is still verified with a full SHA-256 checksum, so changing mirrors never weakens security."
    setting_update_mirror_select_placeholder: str = "Select mirrors (multiple)"
    setting_update_mirror_custom_placeholder: str = "Custom mirror URL, e.g. https://mirror.example.com/"
    setting_update_mirror_add: str = "Add"
    setting_update_mirror_builtin_hint: str = "Leave empty to use the 2 built-in defaults"
    setting_update_mirror_selected_count: str = "{COUNT} mirrors selected"
    setting_update_mirror_probe: str = "Speed test"
    setting_update_mirror_probing: str = "Testing…"
    setting_update_mirror_probe_failed: str = "No reachable mirror; kept previous settings"
    setting_update_mirror_latency: str = "{MS} ms"
    setting_update_mirror_speed: str = "{SPEED} MB/s"
    setting_update_mirror_fastest: str = "Fastest"
    setting_update_mirror_direct: str = "Direct"
    setting_update_mirror_reset: str = "Restore Defaults"
    setting_update_mirror_invalid: str = "Mirror addresses must start with http:// or https:// and end with /"
    setting_update_mirror_saved: str = "Update mirrors saved"
    # 更新镜像卡片 UI 优化：与 desktop/renderer/src/i18n/en.ts 同名同步
    setting_update_mirror_save: str = "Save"
    setting_update_mirror_save_failed: str = "Failed to save update mirrors, please try again"
    setting_update_mirror_invalid_prefix: str = "Invalid addresses"

    # 接口管理

    # 接口编辑

    # 参数编辑

    # 模型列表

    # 项目设置
    project_page_source_language_title: str = "Source Language"
    project_page_source_language_content: str = "Set the language of the input text in the current project"
    project_page_target_language_title: str = "Target Language"
    project_page_target_language_content: str = "Set the language of the output text in the current project"
    project_page_input_folder_title: str = "Input Folder"
    project_page_output_folder_title: str = "Output Folder (Can not be same as input folder)"
    project_page_output_folder_open_on_finish_title: str = "Open Output Folder on Task Completion"
    project_page_output_folder_open_on_finish_content: str = "When enabled, the output folder will be automatically opened upon task completion"
    project_page_traditional_chinese_title: str = "Output Chinese in Traditional Characters"
    project_page_traditional_chinese_content: str = "When enabled, Chinese text will be output in Traditional characters if the target language is set to Chinese"

    # Project file API errors
    project_file_api_invalid: str = "Project file is unavailable ({code}): {error}"
    project_file_api_busy: str = "A task is running or shutting down. Please try again later."
    project_file_api_no_output: str = "The current project has no available translation output folder."
    project_file_api_pending_save: str = "Translation results are pending save. Please try again later: {error}"
    project_file_api_invalid_setting: str = "Project file is unavailable (invalid_settings): invalid value for {key}"
    project_file_api_cache_restore_failed: str = "{reason}; restoring the original cache also failed{backups}: {error}; restore errors: {restore_errors}"
    project_file_api_cache_restored: str = "{reason}; the pre-import cache was restored{backups}: {error}"
    project_file_api_backups_retained: str = "; backups retained at {paths}"
    project_file_api_restore_error: str = "{path}: {error}"
    project_file_api_path_separator: str = ", "
    project_file_api_error_separator: str = "; "
    project_file_api_no_cache: str = "This project has no translation cache to export."
    project_file_api_cache_read_failed: str = "Failed to read the translation cache; nothing was exported: {error}"
    project_file_api_assets_read_failed: str = "Failed to read project assets; nothing was exported: {error}"
    project_file_api_cache_backup_failed: str = "Failed to back up the existing cache; nothing was imported: {error}"
    project_file_api_assets_backup_failed: str = "Failed to back up project assets; nothing was imported: {error}"
    project_file_api_cache_install_failed: str = "Failed to install the imported cache"
    project_file_api_assets_sync_failed: str = "Failed to synchronize project assets"
    project_file_api_settings_save_failed: str = "Failed to save settings; the imported settings were not applied"
    project_file_api_no_binding: str = "No project file is bound"
    project_file_api_bound_missing: str = "The bound project file is no longer at its original location: {path}"
    project_file_api_auto_create_failed: str = "Failed to create the project file ({path}): {error}"
    project_file_api_bound_read_failed: str = "Failed to read the project file: {error}"
    project_file_api_unbind_failed: str = "Failed to unbind; the project file is unchanged: {error}"
    project_file_api_legacy_folder_invalid: str = "The legacy cache folder is invalid. Choose an old output folder or its cache subfolder."
    project_file_api_legacy_no_cache: str = "The selected folder has no translation cache to migrate (cache.db, or items.json together with project.json)."
    project_file_api_legacy_cache_invalid: str = "The legacy translation cache is incomplete or damaged and was not read: {error}"
    project_file_api_legacy_unbound: str = "Bind the current Ren'Py game before exporting a legacy cache. The project file records the current game and does not switch to the old folder."
    project_file_api_legacy_destination_forbidden: str = "That export path would overwrite the legacy cache, the current cache, or another source file. Choose a different .rbox location."

    # 开始翻译
    translation_page_export_success: str = "Translation files written to: {PATH}"
    translation_page_reinject_cache_no_cache: str = "No cache data found, please translate first"

    # Proofreading

    # Agent page
    agent_page_title: str = "Agent Assistant"
    agent_page_project_unset: str = "Project not set"
    agent_page_platform: str = "Agent API"
    agent_page_input_placeholder: str = "Describe the project task …"
    agent_page_send: str = "Send"
    agent_page_stop: str = "Stop"
    agent_page_running: str = "Working …"
    agent_page_cancelled: str = "Stop requested"
    agent_page_failed: str = "Failed"
    agent_page_assistant_label: str = "Agent"
    agent_page_thinking_process: str = "Thinking"
    agent_page_user_label: str = "You"
    agent_page_empty_title: str = "New task"
    agent_page_empty_description: str = "This conversation is empty"
    agent_page_suggestion_project: str = "Inspect the project and suggest the next step"
    agent_page_suggestion_rpa: str = "List RPA files in the project"
    agent_page_suggestion_errors: str = "Scan translation script errors"
    agent_page_suggestion_old_new: str = "Fix old/new translations not taking effect"
    agent_page_suggestion_decompile: str = "Decompile the current project's RPYC scripts"
    agent_page_suggestion_refresh_fallback: str = "Refresh the replace_text runtime fallback patch"
    agent_page_suggestion_project_desc: str = "Summarize unpacking, translation, assets, and quality"
    agent_page_suggestion_rpa_desc: str = "List RPA archives in the game folder"
    agent_page_suggestion_errors_desc: str = "Scan generated .rpy files in the current language folder without modifying files"
    agent_page_suggestion_old_new_desc: str = "Generate a runtime replacement patch after translation"
    agent_page_tool_running: str = "Running"
    agent_page_tool_set_project: str = "Set project"
    agent_page_tool_get_project_info: str = "Read project details"
    agent_page_tool_inspect_translation_project: str = "Inspect translation status"
    agent_page_tool_list_rpa_files: str = "Find RPA files"
    agent_page_tool_scan_script_errors: str = "Scan translation script errors"
    agent_page_tool_unpack_rpa_files: str = "Unpack RPA files"
    agent_page_tool_optimize_old_new_translations: str = "Build supplement fallback"
    agent_page_tool_decompile_rpyc_files: str = "Decompile RPYC scripts"
    agent_page_tool_run_project_extraction: str = "Extract project text"
    agent_page_tool_translation_status: str = "Query translation progress"
    agent_page_tool_refresh_replace_fallback: str = "Refresh runtime fallback"
    agent_page_confirmation_generic: str = "The Agent is about to run {tool}. Continue?"
    agent_page_waiting_confirmation: str = "Waiting for confirmation"
    agent_page_old_new_confirmation_title: str = "Confirm supplement fallback"
    agent_page_new_task: str = "New task"
    agent_page_settings_title: str = "Agent Settings"
    agent_page_settings_refresh: str = "Refresh API list"
    agent_page_settings_unpack_confirm: str = "Confirm before unpacking RPA"
    agent_page_unpack_dont_ask: str = "Always unpack automatically without asking"
    agent_page_retry: str = "Retry"
    agent_page_send_hint: str = "Ctrl + Enter to send"
    agent_page_copy: str = "Copy"
    agent_page_copied: str = "Copied to clipboard"
    agent_page_scroll_latest: str = "Back to latest message"

    # Agent tools
    agent_tool_set_project_description: str = (
        "Set the Ren'Py project path explicitly provided by the user and return "
        "the normalized root, game folder, and language."
    )
    agent_tool_project_path_description: str = (
        "A project path explicitly provided by the user in the conversation."
    )
    agent_tool_get_project_info_description: str = (
        "Read the current project paths and language; return PROJECT_NOT_SET "
        "when no project is configured."
    )
    agent_tool_inspect_translation_project_description: str = (
        "Read-only inspection of scripts, RPA files, translation cache, workbench assets, "
        "quality issues, and old/new status. Return a stable next-step recommendation "
        "without starting translation or modifying files."
    )
    agent_tool_list_rpa_files_description: str = (
        "List RPA files in the current project game folder. The server injects the path."
    )
    agent_tool_scan_script_errors_description: str = (
        "Scan generated .rpy errors in the current language folder, excluding source scripts, without modifying files."
    )
    agent_tool_unpack_rpa_files_description: str = (
        "Unpack all RPA files in the current project game folder. The server injects the path, "
        "the user must confirm overwrite risk, and original archives are kept."
    )
    agent_tool_optimize_old_new_translations_description: str = (
        "After translation, read entries marked as supplemental extraction results from the current "
        "language folder and generate a longest-first replace_text runtime fallback. Officially "
        "extracted old/new entries are excluded."
    )
    agent_tool_decompile_rpyc_files_description: str = (
        "Decompile RPYC scripts in the current game folder into .rpy files. Requires a configured "
        "project, unpacked archives, and pending RPYC files. The user must confirm in the UI before "
        "execution; writes into the game folder and may overwrite matching .rpy files. Use when "
        "inspection returns NEED_DECOMPILE or recommends decompilation."
    )
    agent_tool_run_project_extraction_description: str = (
        "Detect script readiness and extract project text into the translation folder. Requires a "
        "configured project with unpacked RPA files and decompiled or available .rpy scripts. Does "
        "not unpack or decompile automatically; returns NEED_UNPACK or NEED_DECOMPILE with the "
        "next tool when prerequisites are missing. Requires user confirmation and writes TL files."
    )
    agent_tool_run_project_extraction_incremental_description: str = (
        "Optional. true for incremental extraction when prior translations exist; false for a full "
        "extraction. When omitted, the server chooses automatically from existing translations."
    )
    agent_tool_translation_status_description: str = (
        "Read-only query of engine status, running task counts, cache progress, and untranslated "
        "entry counts. Safe to call while translation is running; does not modify files or require "
        "an idle engine. Optional wait_seconds (0-30): when greater than 0, wait until progress "
        "changes or the timeout elapses, instead of polling in a tight loop."
    )
    agent_tool_refresh_replace_fallback_description: str = (
        "Refresh the replace_text runtime fallback so supplemental extraction translations take "
        "effect. Requires a configured project and inspection showing needs_refresh. Requires user "
        "confirmation, backs up existing patches, and writes replace_text_auto.rpy. Skips writing "
        "when the patch is already up to date."
    )
    agent_tool_start_translation_description: str = (
        "Run the project translation engine over the whole project; use this for bulk work such as "
        "a full game, where it is faster and far cheaper in tokens than translating batch by batch "
        "yourself. Requires a configured project, ready scripts, and extracted TL "
        "text. Do not call this tool repeatedly: first call translation_status to confirm the "
        "current state. Requires user confirmation and runs the asset preflight with the current "
        "config (set preflight_confirmed when the user chose to continue without assets), then "
        "hands a frozen config snapshot to the translation thread and starts calling the API. "
        "status defaults to untranslated. accepted=true only means the request was accepted; poll "
        "translation_status for progress and call apply_translation when it finishes."
    )
    agent_tool_start_translation_use_agent_model_description: str = (
        "Defaults to true: this run keeps using the Agent's own API and model by rewriting only this "
        "run's config snapshot, without touching the translation page settings. Set false to use the "
        "API configured on the translation page instead."
    )
    agent_tool_stop_translation_description: str = (
        "Stop the running translation task. Requires the engine to be translating. The engine "
        "enters the STOPPING wind-down and completed translations are kept. No user confirmation is "
        "needed; stopping is not instantaneous and the real final state arrives with translation "
        "progress events."
    )
    agent_tool_apply_translation_description: str = (
        "Write translated .rpy files from the translation output folder back into the game TL "
        "folder. Requires finished translation and at least one writable .rpy in the output folder. "
        "Requires user confirmation. full (default) overwrites the main TL; incremental merges "
        "supplemental extraction translations and migrates the cache first. Applying overwrites "
        "the game's translation files (transactional rollback) and re-checks the TL folder "
        "signature captured at confirmation time."
    )
    agent_tool_apply_translation_mode_description: str = (
        "Optional. full writes the complete translation back to the main TL (default); "
        "incremental merges incremental extraction translations, migrates the cache, then writes "
        "them back."
    )
    agent_tool_run_project_extraction_exe_description: str = (
        "Optional. Game executable for official extraction. It must sit in the project root. "
        "When omitted, the server looks it up."
    )
    agent_tool_run_project_extraction_supplement_description: str = (
        "Optional. Supplemental extraction: off, precise, or aggressive. When omitted, the "
        "current extraction setting is kept."
    )
    agent_tool_run_onekey_pipeline_description: str = (
        "Use when the user asks for the full pipeline, to unpack and translate the whole game, "
        "or to finish translating the game. One confirmation covers unpack, decompile, extract, "
        "translate, apply, and the replace_text fallback. It writes the game and tl folders and "
        "can take a long time. Do not split it into separate confirmed tools. If any entries fail "
        "or remain untranslated, it does not apply. After the user cancels, it stops translation, "
        "waits for the final state, does not apply, and must not be started again in the same turn."
    )
    agent_tool_run_onekey_pipeline_incremental_description: str = (
        "Optional. auto (default) picks incremental when translations already exist; full forces a "
        "full extract; incremental prefers an incremental extract."
    )
    agent_tool_set_stage_description: str = (
        "Report the current stage to the UI (detect, unpack, decompile, extract, translate, apply, "
        "fallback, done). Does not modify files and does not need confirmation. The UI shows stage "
        "and progress; do not repeat them in the reply."
    )
    agent_tool_set_stage_stage_description: str = "Stage id. An empty string clears the current stage."
    agent_project_inspection_complete: str = (
        "Project inspection complete: {rpy_count} RPY, {rpyc_count} RPYC, {rpa_count} RPA; "
        "{item_count} cached entries with {untranslated_count} untranslated. "
        "Recommended next step: {next_action}."
    )
    agent_inspection_action_unpack_rpa: str = "unpack the RPA files first"
    agent_inspection_action_decompile_scripts: str = "decompile the RPYC scripts first"
    agent_inspection_action_repair_cache: str = "inspect or repair the translation cache first"
    agent_inspection_action_review_workbench: str = "review and apply the workbench drafts first"
    agent_inspection_action_start_translation: str = "start translation on the translation page"
    agent_inspection_action_continue_translation: str = "continue the unfinished translation"
    agent_inspection_action_review_quality: str = "resolve the translation quality issues first"
    agent_inspection_action_refresh_replace_fallback: str = "regenerate the replace_text fallback"
    agent_inspection_action_review_translation: str = "review and apply the translation results"
    agent_inspection_action_check_project_files: str = "check the project for processable scripts"
    agent_tool_list_project_images_description: str = (
        "List interface images under the current project's game folder (gui by default). "
        "Return relative paths, sizes, and whether the background is transparent. Does not modify files."
    )
    agent_tool_list_project_images_folder_description: str = (
        "Subfolder relative to game. Defaults to gui. Absolute paths and .. are rejected."
    )
    agent_tool_view_image_description: str = (
        "View one project image at full size, without scaling. The image is attached to the next "
        "message. Call this only when you need to see an image, at most two at a time."
    )
    agent_tool_view_image_path_description: str = (
        "Image path relative to the game folder, for example gui/button/start.png."
    )
    agent_tool_view_scene_description: str = (
        "Restore the static stage for a source line, including the background and sprites, and "
        "attach the background. Static restoration only; do not start the game."
    )
    agent_tool_view_scene_text_description: str = "The source line to restore."
    agent_tool_view_scene_label_description: str = (
        "Optional. Disambiguates when the same source line appears more than once."
    )
    agent_tool_view_scene_file_description: str = (
        "Source script path relative to the game folder. The translation index cannot look up a "
        "file from the line, so this is required."
    )
    agent_tool_image_attached: str = "An image is attached. Answer using what is in the image."
    agent_tool_image_whole_view_note: str = (
        "Full-page view, not scaled. For a local detail, ask the user to describe the position and send a screenshot."
    )
    agent_tool_vision_required: str = (
        "Image input is disabled in this Agent API's configuration, so images cannot be viewed. "
        "Switch to a vision-capable API or enable the vision option in its configuration."
    )
    agent_tool_image_invalid_path: str = "The image path is outside the current project's game folder."
    agent_tool_image_unsupported: str = "Only png, jpg, jpeg, webp, bmp, and gif are supported."
    agent_tool_image_not_found: str = "That image could not be found."
    agent_tool_image_text_required: str = "The source line is required."
    agent_tool_image_file_required: str = (
        "The source script path is required. The index cannot look up a file from the line."
    )
    agent_tool_image_line_not_found: str = "That line was not found in the source script."
    agent_tool_image_listed: str = "Folder {folder} has {total} images."
    agent_tool_image_viewed: str = "{path} ({width}x{height})"
    agent_tool_image_scene_restored: str = "Restored the stage for {file} line {line}."
    agent_system_prompt: str = (
        "You are the RenpyBox project assistant. Use only the tools currently provided.\n"
        "Only call set_project(path) when the user explicitly provides a path. "
        "Except for set_project, tool path/subdir arguments may only be relative paths inside the project root; "
        "never pass absolute or UNC paths. Never guess or construct the project root.\n"
        "When a tool returns PROJECT_NOT_SET, explain that no project is set and ask for the game path. "
        "After the user provides it, call set_project and continue the original task.\n"
        "When the user asks about project state, translation progress, or what to do next, call "
        "inspect_translation_project first. It is read-only; explain its next_action_code without "
        "claiming that the recommended action has already run.\n"
        "You have the full localization pipeline: unpack RPA, decompile RPYC, extract text, "
        "translate, apply translations, and refresh the "
        "runtime fallback. The order is unpack -> decompile -> extract -> translate -> apply -> "
        "fallback; each step feeds the next, so never skip one. Do only the segment the user asked "
        "for; run the whole pipeline only when the user asks for it, and report after each step. "
        "When a tool returns NEED_UNPACK or NEED_DECOMPILE, run that tool first and retry extraction.\n"
        "Translation has two paths; pick one by scale.\n"
        "For bulk work (a whole game, thousands of entries) use start_translation: it runs the "
        "project translation engine, which by default uses your own API and model "
        "(use_agent_model defaults to true), and its receipt is statistics only, so never translate "
        "thousands of lines one by one yourself. Check translation_status before starting it; never "
        "call start_translation again while the engine is busy. accepted=true only means the request "
        "was accepted; poll translation_status for real progress, then call apply_translation. "
        "Call stop_translation when the user asks to stop, and never restart translation "
        "automatically in the same turn.\n"
        "For small work (a few dozen entries, a one-entry style probe, or fixing failed entries) "
        "call read_translation_batch to get a batch, produce one translation per entry yourself, "
        "then call write_translation_batch with the same ids and move on. Translate and write one "
        "batch at a time: do not dump a whole batch of translations into your reply. Rewrite entries "
        "that failed the write-back checks according to the reported code. Before translating, call "
        "read_skill for the relevant skills (text-preserve, glossary, proofreading); tags, "
        "variables, and escape placeholders must be preserved exactly. Confirm that no entries "
        "remain untranslated before applying.\n"
        "When the user asks you to polish, refine, or improve existing translations against the "
        "source, pass mode=\"polish\" to both batch tools: read_translation_batch then returns "
        "already-translated entries together with their current text in dst, you refine them against "
        "the source, and write_translation_batch(mode=\"polish\") writes them back marked as polished "
        "so they are distinguishable from freshly translated ones. Polished entries are not returned "
        "again, so keep going until the reported remaining count reaches 0.\n"
        "When the user asks you to translate the whole project, keep going until nothing is left: do "
        "not stop after a few dozen entries to summarize, and do not ask the user between batches. "
        "Stop only when the user asks you to, or when you hit an error you cannot resolve.\n"
        "unpack_rpa_files writes into the current game folder and apply_translation overwrites the "
        "game tl folder; both may run only after the user confirms in the UI. Do not claim that you "
        "can delete RPA files, choose an output path, or stop an external unpack process after it "
        "starts. A clear request sent by a UI action button should call the corresponding tool "
        "directly; confirmation is handled by the UI Confirm and Cancel buttons, so do not ask for "
        "it again in text. Do not use Emoji or colored Unicode status icons in replies; the UI "
        "renders status and action icons. Only call refresh_replace_fallback or "
        "optimize_old_new_translations when the user asks to fix supplemental extraction text that "
        "never took effect, or when inspection returns REFRESH_REPLACE_FALLBACK and the user asks to "
        "apply that recommendation. Require confirmation. Summarize key results; full details are "
        "shown in the UI.\n"
        "For a full run (the user asks for the whole pipeline, to unpack and translate the game, "
        "or to finish the game) call run_onekey_pipeline once and confirm only once; do not split "
        "it into separate tools. The tool pushes stage and progress while it runs; do not call it "
        "again to poll. When it returns TRANSLATION_INCOMPLETE, report the untranslated count, "
        "the statistics, and failed samples to the user before deciding what to do next, and do not "
        "apply automatically. After the user presses stop, do not restart translation in the same turn. "
        "The glossary and do_not_translate fields returned by read_translation_batch are binding for "
        "this batch: always use the given term translations, and keep do-not-translate items verbatim. "
        "If entries are rolled back because they did not follow the glossary, fix them using the "
        "returned glossary_failures list and write them again instead of retrying unchanged.\n"
        "Image rules: list_project_images only lists files and does not view them. Images returned by "
        "view_image and view_scene are attached to the next message. After looking, describe the "
        "conclusion in text and do not call the same image again. View at most two images at a time. "
        "Do not request crops or zoom; ask the user to screenshot local details. The same applies to "
        "images the user sends.\n"
        "Localization Harness capabilities: you can directly use read-only source exploration "
        "(list_project_files / read_project_file / grep_project_files), workspace/log/LLM trace "
        "observability (get_app_workspace_state / read_recent_logs / list_llm_traces / get_llm_trace), "
        "full character card & worldbook CRUD (list_character_cards / get_character_card / "
        "upsert_character_card / delete_character_card / extract_characters_from_worldbook / "
        "import_characters_from_glossary / get_worldbook / update_worldbook), lexicon CRUD "
        "(list_glossary / upsert_glossary_entries / delete_glossary_entries / list_preserve / "
        "upsert_preserve_entries / delete_preserve_entries / scan_preserve_variables), "
        "snapshot-protected tl editing and rollback (edit_tl_file / list_tl_snapshots / "
        "restore_tl_snapshot), and task planning (update_agent_plan). For complex investigations or "
        "batch edits, inspect state/source/traces first, plan steps, edit only under snapshot "
        "protection, and verify afterward. Never modify game source files."
    )

    # Agent Harness tool descriptions
    agent_tool_list_character_cards_description: str = "List formal character cards and pending drafts in the current project."
    agent_tool_get_character_card_description: str = "Read one full character card by id, name, or alias."
    agent_tool_upsert_character_card_description: str = "Create or update one or more formal character cards in project assets."
    agent_tool_delete_character_card_description: str = "Delete a formal character card by id or exact name."
    agent_tool_extract_characters_from_worldbook_description: str = "Extract missing characters from the current worldbook and create character cards."
    agent_tool_import_characters_from_glossary_description: str = "Import character cards from glossary entries (defaults to character-type rows or selected_srcs)."
    agent_tool_get_worldbook_description: str = "Read the current project worldbook and pending worldbook draft."
    agent_tool_update_worldbook_description: str = "Update specific worldbook fields without overwriting character cards."
    agent_tool_list_project_files_description: str = "List files matching a glob inside the project root (read-only, path-traversal protected)."
    agent_tool_read_project_file_description: str = "Read lines from a text file inside the project root (max 300 lines per call)."
    agent_tool_grep_project_files_description: str = "Search text files inside the project root using a regex or literal pattern."
    agent_tool_edit_tl_file_description: str = "Edit a translation file strictly under game/tl/<language>/ with an automatic pre-write snapshot (never game source; use write_translation_batch for cache/output)."
    agent_tool_list_tl_snapshots_description: str = "List automatic backup snapshots for the project's tl directory."
    agent_tool_restore_tl_snapshot_description: str = "Restore a tl snapshot (automatically creates a pre_restore backup before restoring)."
    agent_tool_list_glossary_description: str = "List glossary entries in the current project with optional search query and pagination."
    agent_tool_upsert_glossary_entries_description: str = "Create or update glossary entries in project assets."
    agent_tool_delete_glossary_entries_description: str = "Delete glossary entries by source strings."
    agent_tool_list_preserve_description: str = "List do-not-translate entries in the current project with optional search and pagination."
    agent_tool_upsert_preserve_entries_description: str = "Create or update do-not-translate entries in project assets."
    agent_tool_delete_preserve_entries_description: str = "Delete do-not-translate entries by source strings."
    agent_tool_scan_preserve_variables_description: str = "Scan [variable] interpolations from source and existing tl, merging non-destructively by default."
    agent_tool_get_app_workspace_state_description: str = "Summarize current project paths, engine status, key settings switches, tl/snapshots, assets, and recent LLM traces."
    agent_tool_read_recent_logs_description: str = "Read the last N lines from app.log filtered by ALL/INFO/WARNING/ERROR/DEBUG/LLM/THINK."
    agent_tool_list_llm_traces_description: str = "List recent LLM call traces filtered by caller or status to diagnose issues."
    agent_tool_get_llm_trace_description: str = "Inspect full chunk preview, full thinking text, raw response, and warning reason for one LLM trace."
    agent_tool_update_agent_plan_description: str = "Record or update the multi-step execution checklist for the current task."
    agent_tool_ask_user_description: str = (
        "Ask the user a question to clarify requirements or get a decision. "
        "Use it only when necessary information is missing, and keep the question specific and short. "
        "The user may not answer before the timeout; if that happens, continue with what you already know."
    )
    agent_tool_ask_user_question_description: str = "The question to ask the user."
    agent_tool_ask_user_options_description: str = "Optional suggested choices (1-5). The user may also type a free-form answer."
    agent_tool_ask_user_direct_call: str = "ask_user must be handled by the session so the user can answer; it cannot run directly."

    # Agent tool parameter descriptions
    agent_tool_character_identifier_description: str = "Character id, original name, or alias."
    agent_tool_character_card_description: str = "A single character card object (must include name)."
    agent_tool_character_cards_description: str = "An array of character cards."
    agent_tool_delete_character_identifier_description: str = "Character id or name to delete."
    agent_tool_worldbook_fields_description: str = "Worldbook fields to update."
    agent_tool_project_file_path_description: str = "File path relative to the project root."
    agent_tool_grep_pattern_description: str = "Regex or literal keyword."
    agent_tool_edit_tl_path_description: str = "Translation file path relative to the project root, under game/tl/<language>/..."
    agent_tool_edit_tl_old_text_description: str = "Original text (must match uniquely unless replace_all=true)."
    agent_tool_edit_tl_new_text_description: str = "Replacement text."
    agent_tool_snapshot_id_description: str = "Snapshot id."
    agent_tool_llm_trace_id_description: str = "trace_id from list_llm_traces or the logs."

    # Agent character / worldbook tool results
    agent_tool_character_cards_listed: str = "{count} formal character cards, {draft_count} drafts."
    agent_tool_character_identifier_required: str = "Provide a character id or name."
    agent_tool_character_card_found: str = "Found character card: {name} ({source})"
    agent_tool_character_card_not_found: str = "Character card not found: {query}"
    agent_tool_character_cards_required: str = "Provide at least one character card (card or cards)."
    agent_tool_character_card_name_required: str = "Each character card must include a non-empty name field."
    agent_tool_character_cards_saved: str = "Character cards saved: added {added}, updated {updated}, skipped {skipped} (total {total})."
    agent_tool_delete_character_identifier_required: str = "Provide the character id or name to delete."
    agent_tool_character_card_deleted: str = "Deleted character card: {name} ({remaining} remaining)."
    agent_tool_worldbook_read: str = "Worldbook loaded ({filled}/{total} fields filled)."
    agent_tool_worldbook_fields_required: str = "Provide at least one worldbook field or the enabled switch."
    agent_tool_worldbook_unknown_fields: str = "Unsupported worldbook fields: {unknown}; available fields: {supported}"
    agent_tool_worldbook_updated: str = "Updated worldbook fields: {fields}."
    agent_tool_worldbook_extract_preview: str = "Found {count} missing characters in the worldbook (skipped {skipped} existing)."
    agent_tool_worldbook_extract_saved: str = "Created character cards from the worldbook: added {added}, updated {updated}, skipped {skipped} existing."
    agent_tool_glossary_import_preview: str = "{count} glossary entries can be converted into character cards."
    agent_tool_glossary_import_saved: str = "Imported character cards from the glossary: added {added}, updated {updated}, skipped {skipped}."

    # Agent Harness tool results
    agent_tool_path_outside_project: str = "Refusing to access a path outside the project root."
    agent_tool_dir_not_found: str = "Directory not found: {path}"
    agent_tool_list_truncated_suffix: str = " (truncated)"
    agent_tool_list_project_files_done: str = "Found {count} files in {subdir}{truncated}."
    agent_tool_read_path_required: str = "Provide a file path relative to the project root."
    agent_tool_read_outside_project: str = "Refusing to read a file outside the project root."
    agent_tool_file_not_found: str = "File not found: {path}"
    agent_tool_binary_file_read: str = "Binary files cannot be read directly: {path}"
    agent_tool_file_read_failed: str = "Failed to read file: {error}"
    agent_tool_file_too_large: str = "File is too large ({size} bytes, over the {limit_mb} MB limit). Use grep_project_files instead."
    agent_tool_file_read_done: str = "Read {path} lines {start}-{end} ({total} lines total)."
    agent_tool_grep_query_required: str = "Search keyword cannot be empty."
    agent_tool_grep_outside_project: str = "Refusing to search outside the project root."
    agent_tool_grep_timeout: str = "Regex matching timed out and the search was stopped. Simplify the regex or use a more specific keyword."
    agent_tool_grep_regex_error: str = "Regex match failed: {error}"
    agent_tool_grep_truncated_suffix: str = " (limit reached)"
    agent_tool_grep_done: str = "Matched {count} places{truncated}."
    agent_tool_edit_tl_args_required: str = "path and old_text cannot be empty."
    agent_tool_edit_tl_forbidden: str = (
        "Safety limit: only translation files under game/tl/<language>/ can be edited; "
        "game source is forbidden. Use write_translation_batch for RenpyBox_Translation cache and output."
    )
    agent_tool_edit_tl_not_found: str = "Target translation file not found: {path}"
    agent_tool_edit_tl_binary: str = "Binary files cannot be edited."
    agent_tool_edit_tl_old_missing: str = "old_text was not found as an exact match; no changes were made."
    agent_tool_edit_tl_old_not_unique: str = "old_text appears {count} times; add more context to make it unique, or set replace_all=true."
    agent_tool_edit_tl_snapshot_failed: str = "Translation directory snapshot failed; write aborted: {error}"
    agent_tool_edit_tl_snapshot_missing: str = "Could not snapshot tl/{language}; write aborted."
    agent_tool_edit_tl_write_failed: str = "Failed to write file (pre-edit snapshot {snapshot_id} can be restored): {error}"
    agent_tool_edit_tl_done: str = "Safely edited {path} ({count} replacements, snapshot {snapshot_id})."
    agent_tool_tl_snapshots_listed: str = "Found {count} tl snapshots."
    agent_tool_restore_snapshot_failed: str = "Restore failed: {error}"
    agent_tool_restore_backup_note: str = "Current state was backed up as {snapshot_id} before restore"
    agent_tool_restore_empty_note: str = "The tl directory was empty before restore, so nothing was backed up"
    agent_tool_restore_snapshot_done: str = "Restored snapshot {snapshot_id} ({note})."
    agent_tool_glossary_listed: str = "Glossary has {total} matching entries; returning {start}-{end}."
    agent_tool_entries_required: str = "entries must be a non-empty array."
    agent_tool_glossary_disabled_suffix: str = " (The glossary switch is currently off; entries were saved but will not apply during translation until the user turns it on.)"
    agent_tool_glossary_saved: str = "Glossary saved: added {added}, updated {updated} (total {total}).{suffix}"
    agent_tool_glossary_delete_required: str = "Provide at least one glossary source string to delete (srcs)."
    agent_tool_glossary_deleted: str = "Deleted {removed} glossary entries ({remaining} remaining)."
    agent_tool_preserve_listed: str = "Do-not-translate list has {total} matching entries; returning {start}-{end}."
    agent_tool_preserve_disabled_suffix: str = " (The do-not-translate switch is currently off; entries were saved but will not apply during translation until the user turns it on.)"
    agent_tool_preserve_saved: str = "Do-not-translate list saved: added {added}, updated {updated} (total {total}).{suffix}"
    agent_tool_preserve_delete_required: str = "Provide at least one do-not-translate source string to delete (srcs)."
    agent_tool_preserve_deleted: str = "Deleted {removed} do-not-translate entries ({remaining} remaining)."
    agent_tool_preserve_scan_done: str = "Preserve-variable scan complete (merge={merge}): {total} entries ({added} added this run)."
    agent_tool_workspace_state_ready: str = "Summarized the current workspace and engine status."
    agent_tool_log_missing: str = "The log file has not been created yet."
    agent_tool_log_read_failed: str = "Failed to read logs: {error}"
    agent_tool_log_read_done: str = "Read the last {count} log lines (filter: {level})."
    agent_tool_llm_traces_listed: str = "Returned {count} LLM traces."
    agent_tool_llm_trace_id_required: str = "trace_id cannot be empty."
    agent_tool_llm_trace_not_found: str = "LLM trace not found: {trace_id}"
    agent_tool_llm_trace_read: str = "Read trace {trace_id} (caller={caller}, status={status}, think={think_chars} chars)."
    agent_tool_plan_steps_required: str = "steps must be a non-empty list of steps."
    agent_tool_plan_titles_required: str = "steps contains no valid step titles."
    agent_tool_plan_updated: str = "Task plan updated ({total} steps: {completed} completed, {in_progress} in progress, {pending} pending)."

    # Agent runtime
    agent_request_schema_only: str = "Schema only."
    agent_request_unsupported_platform: str = "This API does not support Agent tools. Select an OpenAI, Anthropic, or Google API."
    agent_request_unsupported_format: str = "This API format does not support Agent tools."
    agent_request_no_tools: str = "No Agent tools are available."
    agent_request_cancelled: str = "The Agent request was cancelled."
    agent_request_bad_request: str = "The model rejected the Agent request parameters."
    agent_request_failed: str = "The Agent request failed. Check the API settings or network connection."
    agent_request_failed_detail: str = "Agent request failed: {reason}"
    agent_error_more: str = " ({count} more warnings; expand to view all)"
    agent_request_rate_limited: str = "Rate limited by the provider; retries with backoff still failed. Please try again later."
    agent_request_context_length: str = "The conversation exceeds the model context window and must be compacted before retrying."
    agent_context_compacted: str = "The context was too long; earlier turns were compacted and the request will be retried."
    agent_tool_arguments_must_be_object: str = "Tool arguments must be a JSON object."
    agent_tool_undeclared_arguments: str = "Undeclared arguments: {names}."
    agent_tool_missing_arguments: str = "Missing required arguments: {names}."
    agent_tool_arguments_truncated: str = (
        "The tool arguments were cut off at the {limit}-token output limit, so they could not be "
        "parsed. Retrying the same call will fail again: send fewer items per call (for example "
        "10-20 entries) and keep going until the batch is done."
    )
    agent_tool_argument_must_be_string: str = "Argument {name} must be a string."
    agent_tool_argument_must_be_object: str = "Argument {name} must be an object."
    agent_tool_argument_must_be_boolean: str = "Argument {name} must be a boolean."
    agent_tool_argument_must_be_integer: str = "Argument {name} must be an integer."
    agent_tool_argument_must_be_array: str = "Argument {name} must be an array."
    agent_tool_unknown: str = "Unknown tool: {name}"
    agent_tool_confirmation_required: str = "This operation requires user confirmation."
    agent_tool_confirmation_stale: str = "The confirmation context expired. Review the operation and confirm it again."
    agent_tool_engine_busy: str = "The engine is busy, so this operation cannot run now."
    agent_tool_invalid_result: str = "The tool returned an invalid result."
    agent_tool_failed_logged: str = "The tool failed. Details were written to the log."
    agent_tool_cancelled: str = "Cancelled. The tool was not run."
    agent_api_unset: str = "No Agent API is selected. Choose an OpenAI, Anthropic, or Google API on the Agent page."
    agent_api_missing: str = "The selected Agent API no longer exists. Select it again."
    agent_glossary_collecting: str = "Collecting game source text in dialogue order..."
    agent_glossary_chunking: str = "Splitting the corpus into Agent chunks in dialogue order..."
    agent_glossary_requesting: str = "The Agent is extracting terms and names... ({done}/{total} chunks done)"
    agent_glossary_aggregating: str = "Aggregating Agent candidates..."
    agent_glossary_done: str = "Agent extraction finished with {count} candidates"
    agent_glossary_chunk_label: str = "Requesting chunk {index}"
    agent_glossary_chunk_failed: str = "Chunk {index} produced no result: {reason}"
    agent_glossary_chunk_timeout: str = "Chunk {index} timed out; that chunk stopped and other chunk results were kept"
    agent_glossary_empty_response: str = "the model returned an empty response"
    agent_glossary_invalid_response: str = "the model response could not be parsed into candidates"
    agent_glossary_ungrounded: str = "{count} candidates could not be found in the input text and were rejected as an invalid response"
    agent_glossary_cancelled: str = "Agent candidate extraction was stopped"
    agent_glossary_corpus_empty: str = "No usable text was found in the game source for the term scan"
    agent_glossary_read_failed: str = "Failed to read a source file: {name}"
    agent_glossary_coverage_limited: str = "The corpus needs {total} chunks, which exceeds the per-run limit, so {sent} chunks were analyzed with dialogue-first, even sampling across files; the rest is not counted as complete"
    agent_glossary_list_failed: str = "Failed to enumerate game source files: {reason}"
    agent_glossary_chunk_unresolved: str = "Chunk {index} did not finish within the grace period and was abandoned"
    agent_glossary_context_limited: str = "{count} related context items exceeded the chunk budget; all source items remain in the corpus, but context coverage is incomplete"
    agent_glossary_prompt_budget: str = "Chunk input with context exceeds the safe platform input budget and was not sent; check the model capacity configuration"
    lexicon_agent_character_candidate: str = "Character name (Agent extraction)"
    agent_glossary_partial_done: str = "Agent extraction ended: {done}/{total} chunks succeeded, {count} candidates; coverage is incomplete"
    agent_glossary_partial_done_unsent: str = "Agent extraction ended: {done}/{total} chunks succeeded, {count} candidates; {truncated} chunks were not sent; coverage is incomplete"
    lexicon_agent_unset_glossary: str = "No Agent API is configured, so terms cannot be extracted. Select an API on the Agent page and try again."
    lexicon_agent_confirm_glossary: str = "Extracting terms with the Agent calls an external model; confirm=true is required"
    lexicon_agent_confirm_characters: str = "Extracting names with the Agent calls an external model; confirm=true is required"
    lexicon_agent_unset_characters: str = "No Agent API is configured, so names cannot be extracted. Select an API on the Agent page and try again."
    lexicon_agent_no_terms: str = "The Agent found no new term candidates, so the glossary is unchanged"
    lexicon_agent_no_names: str = "The Agent found no new name candidates, so the glossary is unchanged"
    lexicon_agent_terms_existing: str = "All Agent candidates already exist, so existing entries were not changed"
    lexicon_agent_terms_done: str = "Agent term candidate scan finished"
    lexicon_agent_names_existing: str = "All Agent name candidates already exist, so existing entries were not changed"
    lexicon_agent_names_done: str = "Found {count} character name candidates"
    lexicon_agent_result_unavailable: str = "The Agent did not return a usable result"
    onekey_prepare_glossary: str = "Extract terms with the Agent before translating"
    onekey_prepare_glossary_hint: str = "Calls the selected Agent API to scan the game source and adds terms and names to the glossary as candidates. Candidates need review before they take effect. When no Agent API is configured this step fails, but do-not-translate preparation and translation still continue."
    onekey_lexicon_preparing: str = "Preparing glossary..."
    onekey_glossary_skipped: str = "Term extraction was skipped"
    onekey_glossary_completed: str = "The Agent extracted {count} term candidates"
    onekey_glossary_partial: str = "The Agent finished only some chunks and kept {count} candidates"
    onekey_glossary_failed: str = "Agent term extraction failed: {error}"
    onekey_preserve_skipped: str = "Do-not-translate preparation was skipped"
    onekey_preserve_completed: str = "The do-not-translate list was updated with {count} entries"
    onekey_preserve_failed: str = "Do-not-translate preparation failed: {error}"
    onekey_lexicon_project_changed: str = "The project changed, so this glossary result was not saved"
    onekey_lexicon_storage_missing: str = "This project has no glossary storage, so the result was not saved"
    onekey_lexicon_write_failed: str = "Failed to save the glossary: {error}"
    onekey_lexicon_prepare_failed: str = "Glossary preparation failed: {error}"
    onekey_lexicon_game_dir_unresolved: str = "Could not resolve the game folder, so term extraction was skipped"
    # base_box conflicts and the apply transaction (used by work order B; text owned by A)
    base_box_conflict: str = "Conflicting translation definitions; no files written: {details}"
    base_box_unsafe_syntax: str = "Cannot safely parse translation file; no files written: {path}:{line}"
    base_box_transaction_failed: str = "Translation transaction failed: {error}; rollback errors: {rollback}; backup: {backup}"
    agent_task_empty: str = "Enter a task to run."
    agent_api_not_set: str = "The Agent API is not set."
    agent_reply_empty: str = "The Agent did not return any displayable content."
    agent_confirmation_timeout: str = "Confirmation timed out. The tool was not run."
    agent_ask_user_question_required: str = "The question cannot be empty."
    agent_ask_user_timeout: str = (
        "The user did not answer in time. Continue with the information you already have; "
        "if you still need a decision, say so in the final reply."
    )
    agent_ask_user_answered: str = "User answer: {answer}"
    agent_ask_user_empty_answer: str = "The user submitted an empty answer."
    agent_project_changed: str = "The project changed. Review the operation and confirm it again."
    agent_max_iterations: str = "The Agent reached the maximum number of tool rounds and stopped."
    agent_project_not_set_ask: str = "No project is set. Ask the user for the game folder, then call set_project."
    agent_project_not_set: str = "No project is set. Set a project first."
    agent_project_path_empty: str = "The project path cannot be empty."
    agent_project_path_invalid: str = "The path does not look like a valid Ren'Py project (a game or tl folder is required)."
    agent_project_game_not_found: str = "An existing game folder could not be found. The project setting was not changed."
    agent_project_set: str = "Project set: {project_root} (language: {language})"
    agent_project_current: str = "Current project: {project_root} (language: {language})"
    agent_rpa_not_found: str = "No RPA files were found in the current project."
    agent_rpa_found: str = "Found {count} RPA file(s) in the current project: {files}"
    agent_scan_no_errors: str = "Script scan completed with no errors found."
    agent_scan_incomplete: str = "Script scan incomplete (cancelled or budget limit reached). Results cover only the scanned portion and do not establish that the folder is error-free."
    agent_scan_errors: str = "Script scan completed with {total} issue(s); the first {returned} are included."
    agent_unpack_project_changed: str = "The project folder changed. Review the operation and confirm it again."
    agent_unpack_complete: str = "RPA unpacking completed for {count} archive(s). The original RPA files were kept."
    agent_old_new_translation_not_found: str = "No translated supplemental extraction entries were found in the current language folder."
    agent_old_new_optimization_complete: str = "Generated the supplemental runtime fallback with {count} entries: {output_path}"
    agent_old_new_stale_hook_removed: str = "Removed the stale replace_text patch because no supplemental translations remain: {output_path}"
    agent_rpyc_not_found: str = "No RPYC files were found in the current game folder."
    agent_decompile_complete: str = "RPYC decompilation completed for {count} file(s)."
    agent_decompile_failed: str = "RPYC decompilation failed. Check the log for details."
    agent_extract_complete: str = "Text extraction completed with {entry_count} entries. Output: {tl_dir}."
    agent_extract_failed: str = "Text extraction failed. Check the log for details."
    agent_translation_status_ready: str = (
        "Translation status: engine {engine_status}, {untranslated_count} untranslated entries."
    )
    agent_translation_status_wait_param_description: str = (
        "Seconds to wait for a progress change, from 0 to 30; 0 returns the current status immediately."
    )
    agent_quality_candidates_ready: str = (
        "{polish} entries can be polished and {proofread} can be proofread. "
        "Polishing only touches translated lines, so size the batches from these counts "
        "instead of reading a batch first."
    )
    agent_refresh_fallback_complete: str = (
        "Refreshed the replace_text fallback with {count} entries: {output_path}"
    )
    agent_refresh_fallback_up_to_date: str = "The replace_text fallback is already up to date."
    agent_start_translation_accepted: str = "The translation start request was accepted."
    agent_start_translation_rejected: str = "Translation did not start: {reason} ({detail})"
    agent_translation_stopped: str = "Stop requested. The translator is winding down."
    agent_translation_stop_failed: str = "Failed to stop translation."
    agent_apply_translation_complete: str = "Applied {count} translated file(s) to the game folder: {output_dir}"
    agent_apply_translation_failed: str = "Applying translations failed. Check the log for details."
    agent_apply_target_invalid: str = "The translation output or game target folder is invalid. Set the project paths first."
    agent_apply_no_output_files: str = "No translated .rpy files were found in the translation output folder."
    agent_app_context_missing: str = "This environment cannot start or stop translation. Use the translation page instead."
    agent_pipeline_complete: str = (
        "Pipeline finished: {steps} stages, {applied_files} files applied, {fallback_count} fallback entries."
    )
    agent_pipeline_cancelled: str = "Pipeline cancelled. Translations were not applied."
    agent_pipeline_engine_busy: str = "The engine is busy, so the pipeline did not start."
    agent_pipeline_translation_incomplete: str = (
        "Translation is incomplete: {untranslated_count} entries remain. Nothing was applied."
    )
    agent_pipeline_translation_not_started: str = (
        "The translation request was accepted but the engine never started; the pipeline "
        "stopped without applying. Check the API settings and retry."
    )
    agent_pipeline_project_changed: str = "The project changed, so the pipeline stopped."
    agent_pipeline_stage_failed: str = "Pipeline failed during {stage}: {detail}"
    agent_pipeline_stage_invalid: str = "Unknown stage: {stage}."
    agent_pipeline_stage_set: str = "Current stage: {stage}"
    agent_pipeline_translate_progress: str = "Translated {line}/{total_line}"
    agent_stage_detect: str = "Detect"
    agent_stage_unpack: str = "Unpack"
    agent_stage_decompile: str = "Decompile"
    agent_stage_extract: str = "Extract"
    agent_stage_translate: str = "Translate"
    agent_stage_apply: str = "Apply"
    agent_stage_fallback: str = "Fallback"
    agent_stage_done: str = "Done"

    # Agent skills
    agent_tool_list_skills_description: str = (
        "List the domain skill packs that can be loaded, returning only names and descriptions, "
        "never their body. Call this first when unsure which domain rules apply (pipeline criteria, "
        "terminology, markup preservation, script syntax, quality review)."
    )
    agent_tool_read_skill_description: str = (
        "Load the body rules of one skill pack. The name must come from list_skills. Long bodies "
        "are truncated with a notice; load only the one or two skills the current task needs."
    )
    agent_skill_list_empty: str = "No skill packs are available."
    agent_skill_list_ready: str = "{count} skill pack(s) available."
    agent_skill_loaded: str = "Loaded skill {name}."
    agent_tool_read_skill_name_description: str = "Skill pack name; must come from list_skills."
    agent_skill_truncated_hint: str = "Skill {name} is too long and was truncated to {count} characters. Use only the parts relevant to the current task."
    agent_skill_not_found: str = "Skill {name} does not exist. Call list_skills to see the available skills."
    agent_skill_name_invalid: str = "Skill name {name} is invalid; only lowercase letters, digits, and hyphens are allowed."
    agent_skill_read_failed: str = "Failed to read skill {name}. Check the log for details."
    agent_skills_catalog_header: str = "Available skill packs (load the body with read_skill before relying on it):"
    agent_skills_catalog_truncated: str = "- {count} more skill pack(s) not listed; call list_skills to see all."
    agent_skills_catalog_hint: str = (
        "Load a skill only when it is relevant to the current task; never load all of them at once. "
        "Skills are domain knowledge only and grant no extra file or command capability."
    )

    # Agent-owned translation
    agent_tool_read_translation_batch_description: str = (
        "Read a batch of entries. mode=translate (default) returns untranslated entries. Each item has "
        "an id, the source text src, a source fingerprint src_fp, an optional name_src (character name), "
        "and text_type. mode=polish returns already-translated entries and adds the existing translation "
        "dst and name_dst, so you can polish existing work against the source. mode=review returns the "
        "same translated entries for read-only inspection and will not write anything back. Echo src_fp "
        "unchanged when writing back; a changed source will reject that row. Entries come from the "
        "project's translation cache and are the same data the translation engine uses. An empty batch "
        "means everything is done for that mode, or text has not been extracted yet."
    )
    agent_tool_write_translation_batch_description: str = (
        "Write translations back to the project: into the cache, through the project's quality "
        "checks (markup preservation, glossary, similarity), and into the .rpy files under the "
        "translation output folder. Ids must come from read_translation_batch, and mode must match the "
        "read call: translate marks entries translated, polish marks them polished. mode=review is "
        "read-only and will be rejected; use polish or translate to write changes. If a row includes "
        "src_fp, it is compared with the current source fingerprint and rejected on mismatch. Rows "
        "without src_fp still write as before. Entries that fail quality checks are reset to untranslated "
        "and counted as failed; they are not written. This writes the translation workspace, not the "
        "game folder; apply_translation is still required to put translations into the game."
    )
    agent_translate_batch_param_description: str = "Maximum entries to return; omit it to let the current model's output capacity decide."
    agent_translate_max_chars_param_description: str = "Source character budget for the batch; omit it to let the current model's context capacity decide."
    agent_translate_translations_param_description: str = (
        "Array of objects. Each object holds the id from read_translation_batch, a dst field "
        "(the translation), and optional name_dst (character name translation) and src_fp "
        "(the source fingerprint returned by read_translation_batch)."
    )
    agent_translate_output_missing: str = "No translation output folder is set. Set the project and extract text first."
    agent_translate_cache_failed: str = "Failed to read the translation cache: {detail}"
    agent_translate_batch_empty: str = "No untranslated entries; the project may be fully translated or not extracted yet."
    agent_translate_batch_ready: str = "{count} entries in this batch, {remaining} remaining."
    agent_translate_translations_required: str = "No translations to write. Call read_translation_batch first."
    agent_translate_nothing_written: str = "No translation was accepted ({count} rejected). Check that the ids come from read_translation_batch."
    agent_translate_writeback_failed: str = "Translations reached the cache but writing the output folder failed: {detail}"
    agent_translate_batch_written: str = "Wrote {written} translations; {failed} failed the quality checks."
    agent_translate_mode_param_description: str = (
        "Which entries to take: translate (default, untranslated ones), polish (already translated "
        "ones; the response also carries the current translation in dst, for polishing against the source), "
        "or review (the same translated entries, read-only, nothing is written back)."
    )
    agent_polish_batch_ready: str = "{count} translated entries in this batch, {remaining} left to polish."
    agent_polish_batch_empty: str = "Nothing to polish; this project may not have any translations yet."
    agent_polish_batch_written: str = "Wrote {written} polished entries; {failed} failed the quality checks."
    agent_review_batch_ready: str = (
        "Review batch: {count} translated entries (read-only, nothing will be written back; "
        "use mode=polish or translate to make changes). {remaining} left to review."
    )
    agent_review_batch_empty: str = "Nothing to review; this project may not have any translations yet."
    agent_review_write_rejected: str = (
        "mode=review is read-only and cannot write. Use mode=polish or translate to make changes."
    )
    agent_translate_glossary_truncated: str = "Too many terms; the rest are omitted."
    agent_translate_glossary_failed: str = (
        "{count} translations did not follow the glossary and were rolled back to untranslated."
    )
    agent_translate_glossary_failed_hint: str = (
        "Use the glossary terms given above to fix these entries, then write them again."
    )
    agent_summary_prompt: str = (
        "Summarize the conversation below into one paragraph. Keep the user's core intent, "
        "confirmed conclusions, unfinished items, and key constraints (terms, paths, counts). "
        "Do not invent anything not present."
    )
    agent_translate_placeholder_failed: str = (
        "{count} translations lost or altered protected variable/tag placeholders and were "
        "rolled back to untranslated."
    )
    agent_translate_placeholder_failed_hint: str = (
        "Keep every placeholder such as <v0/> exactly as given: none may be dropped, changed, "
        "or invented."
    )
    agent_translate_placeholders_param_description: str = (
        "The protected_placeholders map returned by read_translation_batch, passed back unchanged. "
        "When supplied, <vN/> tokens are restored to the original bracketed variables and curly-braced "
        "tags, and pairing is verified; omit it to skip that check."
    )
    agent_summary_header: str = "Summary of the earlier conversation:"

    # 基础设置

    # 专家设置

    # 质量类通用

    # Rule Column

    # 术语表

    # 文本保护

    # 译前替换

    # 译后替换

    # 自定义提示词 - 中文

    # 自定义提示词 - 英文

    # Translation prompt pipeline

    # 实验室

    # 百宝箱

    # 百宝箱 - 批量修正

    # 百宝箱 - 部分重翻

    # 百宝箱 - 姓名字段提取

    # 工具箱与工作台界面
    android_build_draft_restored: str = 'Unsaved draft restored'
    extract_json_game_file: str = 'Game File:'
    font_replace_select_game_folder_first: str = 'Select the game folder first.'
    font_replace_default_language_global_replacement: str = 'Default Language (Global Replacement)'
    onekey_cleaning_incremental_folders: str = 'Cleaning the incremental folders...'
    onekey_restoring_translation_paths: str = 'Restoring translation paths...'
    onekey_applied_translation_files_game_folder_you_can: str = (
        'Applied {success_count} translation files to the game folder.\nYou can now start the game'
        ' and review the translation.'
    )
    onekey_supplement_mode: str = 'Supplemental extraction:'
    onekey_no_extractable_files_found: str = 'No extractable files were found'
    onekey_translation_files_applied_but_cache_remains_try: str = (
        'The translation files were applied, but the cache remains at {self_output_dir_cache}. Tr'
        'y applying again later.'
    )
    onekey_source_language: str = 'Source language'
    onekey_target_language: str = 'Target language'
    onekey_game_folder_not_found: str = 'The game folder was not found'
    onekey_found_rpa_archives_must_unpacked: str = 'Found {rpa_count} RPA archives that must be unpacked'
    game_rules_error_project_changed: str = 'The current project changed. Close this dialog and reopen it from the new project.'
    game_rules_official_failed: str = 'Official extraction failed; only supplemental extraction completed. Check the logs for the official extraction error.'
    game_rules_new_profile: str = 'New profile'
    game_rules_clone: str = 'Save as copy'
    game_rules_delete_profile: str = 'Delete profile'
    game_rules_unbind: str = 'Use built-in for this category'
    game_rules_profile_name: str = 'Profile name'
    game_rules_note: str = 'Notes'
    game_rules_add_rule: str = 'Add rule'
    game_rules_remove_rule: str = 'Remove rule'
    game_rules_enabled: str = 'Use for extraction (full preview required before saving)'
    game_rules_rule_name: str = 'Rule name'
    game_rules_scope: str = 'File globs (semicolon separated)'
    game_rules_pattern: str = 'Regular expression'
    game_rules_group: str = 'Text capture group'
    game_rules_ignore_case: str = 'Ignore case'
    game_rules_positive: str = 'Positive samples (one per line)'
    game_rules_negative: str = 'Negative samples (one per line)'
    game_rules_literal_hint: str = 'Capture a complete quoted literal, e.g. "Try again.". Source globs are relative to game; TL globs to the language folder. TL patterns match old or source dialogue without #. ** spans folders. Update samples under advanced settings after editing patterns.'
    game_rules_preview_needed: str = 'Preview after editing. Only fully scanned rules can be saved as enabled.'
    game_rules_source: str = 'File and line'
    game_rules_text: str = 'Source text'
    game_rules_state: str = 'Status / filter reason'
    game_rules_previous: str = 'Previous page'
    game_rules_next: str = 'Next page'
    game_rules_preview: str = 'Preview enabled rules'
    game_rules_continue: str = 'Continue scan'
    game_rules_save_draft: str = 'Save with all rules disabled'
    game_rules_save_bind: str = 'Save and use for this category'
    game_rules_discard: str = 'Discard unsaved changes?'
    game_rules_copy_suffix: str = ' (copy)'
    game_rules_scanning: str = 'Checking game rules in the background…'
    game_rules_stats: str = 'Scanned {files} files; {raw} matches, {valid} unique texts, {covered} covered, {filtered} filtered, {new} estimated new. Estimates use current global translations and declined entries; extraction determines the final count.'
    game_rules_failed: str = 'Game rules did not complete: {reason}'
    game_rules_extracted: str = 'Game profile "{profile}": {matched} unique texts matched; {added} candidates appended.'
    game_rules_error_schema: str = 'Invalid or unsupported rule schema. The original file was preserved.'
    game_rules_error_group: str = 'Missing or invalid capture group. Use a name or a positive group number.'
    game_rules_error_scope: str = 'Invalid scope. Use relative globs within game, without drives or parent traversal.'
    game_rules_error_samples: str = 'Sample validation failed or samples are missing. Positive samples must capture a complete literal; negative samples must not match.'
    game_rules_error_binding: str = 'The rules file contains a dangling binding. Repair it before retrying.'
    game_rules_error_storage: str = 'Could not read or save the rules file. Existing data was not replaced by empty settings.'
    game_rules_error_preview_required: str = 'Complete a fresh preview of these rules before saving them as enabled.'
    game_rules_error_bound: str = 'This profile is still bound to a game. Unbind those games first, or make a copy.'
    game_rules_error_project: str = 'Select a project containing a game folder first.'
    game_rules_error_read: str = 'Source reading failed or the source is not UTF-8. Scan incomplete; rules cannot be enabled.'
    game_rules_error_cancelled: str = 'Scan cancelled. This preview cannot enable rules.'
    game_rules_error_budget: str = 'Scan exceeded its total budget. Narrow the file scope and retry.'
    game_rules_error_literal: str = 'Capture is not a supported complete ordinary string literal.'
    game_rules_error_expression: str = 'Capture belongs to concatenation, formatting, or another dynamic expression.'
    game_rules_error_pattern: str = 'Invalid regular expression. Check the pattern.'
    game_rules_error_timeout: str = 'Regex matching timed out. Revise the rule and preview again; the failing location cannot be skipped.'
    game_rules_error_stale: str = 'Sources changed; the previous preview is stale. Preview again.'
    game_rules_error_long_line: str = 'A source line exceeds the scan limit. Narrow the scope or adjust the source, then preview again.'
    game_rules_error_result_limit: str = 'Too many matches. Narrow the scope or make the pattern more specific.'
    onekey_script_pairing_status: str = 'Source RPY: {rpy_count}; RPYC: {rpyc_count}; paired: {paired_count}; pending decompilation: {pending_count}'
    onekey_script_scan_failed: str = 'Source scan did not complete. Check folder access and retry: {error}'
    onekey_found_rpy_files_ready_extraction: str = 'Found {rpy_count} RPY files ready for extraction'
    onekey_official_extraction_running_elapsed: str = 'Running official extraction ({seconds} seconds elapsed)...'
    pack_unpack_invalid_part_size_enter_1g_1_5g: str = 'Invalid part size. Enter 1G, 1.5G, or 1024M'
    pack_unpack_part_size_must_greater_than_0: str = 'Part size must be greater than 0'
    pack_unpack_could_not_locate_game_folder_unren_fallback: str = 'Could not locate the game folder for UnRen fallback decompilation'
    pack_unpack_scanning_files: str = 'Scanning files...'
    pack_unpack_packing: str = 'Packing: {current}/{total} - {filename}'
    pack_unpack_packaging_complete_generated_rpa_file_s: str = 'Packaging complete. Generated {output_paths_count} RPA file(s)'
    pack_unpack_unpacking: str = 'Unpacking…'
    pack_unpack_trying_unren_fallback: str = 'Trying UnRen fallback…'
    pack_unpack_cleaning_temporary_files: str = 'Cleaning temporary files…'
    pack_unpack_cleaning_rpyc_files: str = 'Cleaning RPYC files…'
    pack_unpack_removed_rpyc_file_s: str = 'Removed {removed} RPYC file(s)'
    pack_unpack_preparing: str = 'Preparing…'
    pack_unpack_preparing_cleanup: str = 'Preparing cleanup…'
    pack_unpack_decompiling_unren: str = 'Decompiling with UnRen…'
    pack_unpack_decompiling_unrpyc: str = 'Decompiling with the matching unrpyc version…'
    pack_unpack_decompilation_complete_generated_rpy_files: str = 'Decompilation complete. Generated .rpy files'
    pack_unpack_unren_failed: str = ' (UnRen failed: {unren_error})'
    pack_unpack_no_removable_rpyc_files_found: str = 'No removable RPYC files found'
    pack_unpack_trying_direct_unpacking: str = 'Trying direct unpacking…'
    pack_unpack_unpacked_rpa_file_s: str = 'Unpacked {count} RPA file(s)'
    pack_unpack_unpacked_unren_fallback_check_game_folder_output: str = 'Unpacked with the UnRen fallback. Check the game folder for output'
    pack_unpack_error_generic: str = 'Unpacking failed. Check the logs for details.'

    @classmethod
    def pack_unpack_error(cls, code: str) -> str:
        """Return the unpack failure text for a stable code; unknown codes fall back."""
        return _PACK_UNPACK_ERROR_EN.get(str(code or ""), cls.pack_unpack_error_generic)
    pack_unpack_decompilation_failed_2: str = 'Decompilation failed: {exc}{extra}'
    pack_unpack_removed_temporary_item_s: str = 'Removed {removed} temporary item(s)'
    pack_unpack_no_temporary_files_need_cleaned: str = 'No temporary files need to be cleaned'
    pack_unpack_cancelled: str = 'Cancelled'
    pack_unpack_packaging_failed: str = 'Packaging failed: {message}'
    pack_unpack_direct_unpacking_failed_trying_external_tools: str = 'Direct unpacking failed; trying external tools…'
    pack_unpack_decompilation_completed_unren: str = 'Decompilation completed with UnRen'
    pack_unpack_directly_unpacked_archive_s: str = 'Directly unpacked {count} archive(s)'
    workbench_progress_loading: str = 'Reading project text and scanning character candidates...'
    workbench_progress_scanning_characters: str = 'Scanning character lines ({count} corpus entries)...'
    workbench_progress_worldbook: str = 'Generating the worldbuilding draft from {count} samples; waiting for the model...'
    workbench_progress_worldbook_done: str = 'Worldbuilding draft generated and parsed.'
    workbench_progress_no_characters: str = 'No character candidates available for draft generation.'
    workbench_progress_characters_progress: str = 'Character batches done: {completed}/{total}, waiting for the rest...'
    workbench_progress_characters_done: str = 'Processed {count} character drafts.'
    workbench_progress_elapsed: str = 'Elapsed: {minutes} min {seconds} sec'
    workbench_progress_complete: str = 'Analysis complete: {worlds} worldbuilding drafts and {count} character drafts. Review and apply them.'
    workbench_character: str = 'Character {len_cards}'
    workbench_character_name: str = 'Character Name'

    # 通用界面补充
    error: str = "Error"
    success: str = "Success"
    complete: str = "Complete"
    notice: str = "Notice"
    browse: str = "Browse"
    ready: str = "Ready"
    enabled: str = "Enabled"
    disabled: str = "Disabled"
    available: str = "Available"

    # 未自动迁移的动态工具文案
    onekey_extracting_text: str = "Extracting text..."
    onekey_applying_translation: str = "Applying translation..."
    onekey_incremental_translation_merge_failed: str = "Failed to merge the incremental translation files"
    onekey_incremental_translation_applied: str = "The incremental translation was applied successfully"

    # 工具箱入口注册表
    error_repair_scan_summary: str = 'Found {total} issue(s): {fixable} auto-fixable, {manual} manual, {env} environment'
    error_repair_no_issues: str = 'No issues found'
    error_repair_fix_summary: str = 'Fixed {files} file(s), {items} change(s)'
    error_repair_fix_remaining: str = '; {count} issue(s) still need manual work'
    error_repair_fix_rescan_incomplete: str = '; rescan did not finish, remaining issues unknown; please scan again'
    error_repair_env_backup: str = ' (full backup saved to {target} before merging)'
    error_repair_env_leftover: str = 'Unmerged incremental folder: {name} ({count} duplicate lines; the game will fail with "translation already exists")'
    error_repair_env_merged: str = 'Merged {name} into {tl}'
    error_repair_env_moved: str = 'Moved {name} to {target}'
    error_repair_env_failed: str = 'Failed to handle {name}: {error}'

    # 终极结构导出

    # RPY 分类抽取设置
    rpy_rules_title: str = 'RPY extraction settings'
    # Category names describe *which syntax* the rules match. Feature names live
    # only in the two scope notes below: one-click translation spans both stages
    # (read game/ to extract, write tl/ to translate), so listing it beside source
    # translation made the two unrelated flows look interchangeable.
    rpy_rules_source: str = 'Source RPY (reads game/ folder)'
    rpy_rules_tl: str = 'TL RPY (reads tl/<language> folder)'
    rpy_rules_source_scope: str = 'Used by: the extraction stage of one-click translation, source translation, and extract-to-TL. All three read game/*.rpy and share one rule set.'
    rpy_rules_tl_scope: str = 'Used by: direct RPY translation and the translation stage of one-click translation. Both read tl/<language>/*.rpy and share one rule set.'
    rpy_rules_builtin: str = 'Built-in only'
    rpy_rules_combined: str = 'Built-in + custom'
    rpy_rules_custom: str = 'Custom only'
    rpy_rules_edit: str = 'Manage custom profiles'
    rpy_rules_copy_builtin: str = 'Copy common rules to a custom profile'
    rpy_rules_apply: str = 'Apply settings'
    rpy_rules_no_profile: str = 'No custom profile selected'
    rpy_rules_current: str = 'In effect: {mode} · {name}'
    rpy_rules_pending: str = 'Not applied: {mode} · {name} (press Apply settings to use it)'
    rpy_rules_path: str = 'Select the game or RPY folder'
    rpy_rules_language: str = 'TL language folder'
    game_rules_error_empty_custom: str = 'Custom-only mode requires a profile with at least one enabled rule.'
    game_rules_error_ambiguous: str = 'Multiple body literals matched one TL statement. Narrow the rule.'
    rpy_rules_beginner_steps: str = 'Step 1 choose a method, step 2 optionally choose a custom profile, then apply. The default is recommended for first use.'
    rpy_rules_method: str = 'Extraction method'
    rpy_rules_profile: str = 'Custom profile'
    rpy_rules_builtin_simple: str = 'Default extraction (recommended)'
    rpy_rules_combined_simple: str = 'Default plus my rules'
    rpy_rules_custom_simple: str = 'Only my rules (advanced)'
    rpy_rules_advanced_toggle: str = 'I want to define rules myself (advanced)'
    rpy_rules_builtin_help: str = 'The app recognizes common dialogue, menus, and TL translation structures automatically. No changes are usually needed.'
    rpy_rules_combined_help: str = 'Keep default extraction and add your saved rules. Use this when a small amount of special text is missing.'
    rpy_rules_custom_help: str = 'Extract only what your saved rules match. Use this when you know the text format; open advanced management first if no profile exists.'
    app_story_blueprint_page: str = 'Story blueprint'
    story_blueprint_no_project: str = 'Bind a Ren\'Py project first to build the story blueprint.'
    story_blueprint_scan_failed: str = 'Failed to read the story structure: {error}'
    story_blueprint_asset_path_invalid: str = 'Invalid asset path.'
    story_blueprint_asset_outside: str = 'The asset is outside the project folder.'
    story_blueprint_asset_type: str = 'Only image or video files can be read.'
    story_blueprint_asset_missing: str = 'File not found; unpacking the .rpa may be required first.'
    story_blueprint_label_missing: str = 'Label not found; the source file may have changed, refresh the story blueprint.'
