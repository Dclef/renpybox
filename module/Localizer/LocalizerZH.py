
_PACK_UNPACK_ERROR_ZH = {
    "UNSAFE_PATH": "RPA 归档包含不安全路径，已拒绝解包。",
    "UNSAFE_INDEX": "无法安全读取 RPA 索引，已拒绝解包。",
    "VALIDATION_FAILED": "RPA 路径安全校验失败。",
    "NO_GAME_PYTHON": "未找到游戏自带的 Python 运行时，无法直接解包。",
    "MISSING_RESOURCE": "缺少解包所需的资源文件。",
    "INVALID_DIR": "游戏目录不存在或路径无效。",
    "EXTRACTOR_FAILED": "游戏自带的 Ren'Py 解包器执行失败。",
    "UNAVAILABLE": "未找到可解包的 RPA 文件，或所有解包方式均失败。",
    "UNREN_SKIPPED": "前两种解包方式失败，UnRen 兜底因安全校验不可用而跳过。",
    "NO_RPA": "所选 game 目录中没有 .rpa 文件，无需解包。",
    "SCRIPT_ONLY_UNSUPPORTED": "仅脚本模式下直接解包和外部工具均未成功；UnRen 兜底会解出全部资源，已跳过。可取消“仅脚本”后重试。",
}

class LocalizerZH():

    # 目标行预览

    # 保留

    # 通用
    add: str = "新增"
    edit: str = "修改"
    none: str = "无"
    back: str = "返回"
    next: str = "下一个"
    stop: str = "停止"
    start: str = "开始"
    timer: str = "定时器"
    close: str = "关闭"
    alert: str = "提醒"
    warning: str = "警告"
    confirm: str = "确认"
    cancel: str = "取消"
    later: str = "稍后"
    auto: str = "自动"
    open: str = "打开"
    select: str = "选择"
    inject: str = "注入"
    filter: str = "过滤"
    search: str = "搜索"
    generate: str = "生成"
    placeholder: str = "请输入关键词 …"
    search_regex_invalid: str = "正则表达式无效"
    current_status: str = "当前状态："

    # 主页面
    app_new_version_toast: str = "发现新版本 {VERSION}"
    app_new_version_failure: str = "下载更新失败："
    app_new_version_success: str = "更新已下载"
    app_new_version_waiting_restart: str = "正在重启并安装"
    app_new_version_apply_failure: str = "应用更新失败："
    app_settings_page: str = "应用设置"
    app_platform_page: str = "接口管理"
    app_project_page: str = "项目设置"
    app_renpy_toolbox_page: str = "Ren'Py 工具箱"
    app_workbench_page: str = "角色 / 世界观工作台"
    app_translation_page: str = "翻译任务"
    app_agent_page: str = "Agent 助手"
    app_proofreading_page: str = "校对任务"
    translation_page_progress_empty: str = "0.0%\n0 / 0"
    project_page_header_description: str = "绑定 Ren'Py 项目并设置翻译输入与输出目录"
    app_settings_page_header_description: str = "管理语言、更新、声音和应用级显示选项"
    basic_settings_page_header_description: str = "调整翻译任务的并发、超时和重试阈值"
    expert_settings_page_header_description: str = "控制提示词、资产分析和结果检查等高级行为"
    custom_prompt_page_header_description: str = "配置翻译提示词模式、风格和预览内容"
    app_basic_settings_page: str = "基础设置"
    app_expert_settings_page: str = "专家设置"
    app_glossary_page: str = "术语表"
    app_text_preserve_page: str = "文本保护"
    app_custom_prompt_navigation_item: str = "翻译提示"

    # 路径
    path_result_check_kana: str = "结果检查_假名残留.json"
    path_result_check_hangeul: str = "结果检查_谚文残留.json"
    path_result_check_text_preserve: str = "结果检查_文本保护.json"
    path_result_check_similarity: str = "结果检查_相似度较高.json"
    path_result_check_glossary: str = "结果检查_术语表未生效.json"
    path_result_check_mixed_translation: str = "结果检查_混合翻译错误.json"
    path_result_check_untranslated: str = "结果检查_未翻译的条目.json"
    path_result_check_retry_count_threshold: str = "结果检查_重试次数达到阈值.json"

    # 日志
    log_api_test_fail: str = "接口测试失败 … "
    log_task_fail: str = "翻译任务失败 …"
    free_translation_quota_hint: str = "免费翻译请求触发限流或额度限制。请稍后重试；若仍失败，可切换网络出口 IP 或代理节点后再试。"
    log_read_file_fail: str = "文件读取失败 …"
    log_write_file_fail: str = "文件写入失败 …"
    log_read_cache_file_fail: str = "从文件读取缓存数据失败 …"
    log_write_cache_file_fail: str = "向文件写入缓存数据失败 …"
    cache_bound_store_missing: str = "绑定的工程文件已不存在：{path}"
    translator_max_round: str = "最大重试轮次"
    translator_current_round: str = "当前重试轮次"
    translator_api_url: str = "接口地址"
    translator_name: str = "接口名称"
    translator_model: str = "模型名称"
    translator_writing: str = "正在写入翻译数据，等稍候 …"
    translator_done: str = "所有文本均已翻译，翻译任务已结束 …"
    translator_fail: str = "已到最大翻译轮次，仍有部分文本未翻译，请检查翻译结果 …"
    translator_stop: str = "翻译任务已停止 …"
    translator_write: str = "翻译结果已保存至 {PATH} 目录 …"
    translator_rule_filter_log: str = "规则过滤已完成，共过滤 {COUNT} 个无需翻译的条目 …"
    translator_language_filter_log: str = "语言过滤已完成，共过滤 {COUNT} 个不包含目标语言的条目 …"
    translator_task_response_think: str = "模型思考内容：\n"
    translator_task_response_result: str = "模型回复内容：\n"
    translator_response_check_fail: str = "译文文本未通过检查，将在下一轮次的翻译中自动重试"
    translator_response_check_fail_all: str = "全部译文文本未通过检查，将在下一轮次的翻译中自动重试"
    translator_response_check_fail_part: str = "部分译文文本未通过检查，将在下一轮次的翻译中自动重试"
    translator_response_check_fail_line_stats: str = "失败行数 {FAILED}/{TOTAL}"
    translator_single_line_mode_summary: str = "单行模式：请求 {REQUESTED} 行，纯文本兜底 {FALLBACK} 行，失败 {FAILED} 行，解析失败 {MISMATCH} 行"
    translator_task_success: str = "任务耗时 {TIME} 秒，文本行数 {LINES} 行，输入消耗 {PT} Tokens，输出消耗 {CT} Tokens"
    translator_too_many_task: str = "实时任务数较多，暂时停止显示详细结果以提升性能 …"
    translator_no_items: str = "没有找到需要翻译的数据，请确认输入文件与项目设置是否正确 …"
    translator_running: str = "任务正在执行中，请稍后再试 …"
    file_checker_kana: str = "已完成假名残留检查，未发现异常条目 …"
    file_checker_kana_full: str = "已完成假名残留检查，发现 {COUNT} 个异常条目，占比为 {PERCENT} %，结果已写入 [green]{TARGET}[/] …"
    file_checker_hangeul: str = "已完成谚文残留检查，未发现异常条目 …"
    file_checker_hangeul_full: str = "已完成谚文残留检查，发现 {COUNT} 个异常条目，占比为 {PERCENT} %，结果已写入 [green]{TARGET}[/] …"
    file_checker_text_preserve: str = "已完成文本保护检查，未发现异常条目 …"
    file_checker_text_preserve_full: str = "已完成文本保护检查，发现 {COUNT} 个异常条目，占比为 {PERCENT} %，结果已写入 [green]{TARGET}[/] …"
    file_checker_text_preserve_alert_key: str = "____提醒____"
    file_checker_text_preserve_alert_value: str = "本文件内列出的是文本保护 **可能** 未生效的条目，请结合上下文语境进行实际判断！"
    file_checker_similarity: str = "已完成相似度异常检查，未发现异常条目 …"
    file_checker_similarity_full: str = "已完成相似度异常检查，发现 {COUNT} 个异常条目，占比为 {PERCENT} %，结果已写入 [green]{TARGET}[/] …"
    file_checker_similarity_alert_key: str = "____提醒____"
    file_checker_similarity_alert_value: str = "本文件内列出的是 **可能** 存在相似度较高情况的条目，请结合上下文语境进行实际判断！"
    file_checker_glossary: str = "已完成未生效术语检查，未发现异常条目 …"
    file_checker_glossary_full: str = "已完成未生效术语检查，发现 {COUNT} 个异常条目，占比为 {PERCENT} %，结果已写入 [green]{TARGET}[/] …"
    file_checker_mixed_translation: str = "已完成混合翻译检查，未发现异常条目 …"
    file_checker_mixed_translation_full: str = "已完成混合翻译检查，发现 {COUNT} 个异常条目，占比为 {PERCENT} %，结果已写入 [green]{TARGET}[/] …"
    platofrm_tester_key: str = "正在测试密钥"
    platofrm_tester_messages: str = "任务提示词："
    platofrm_tester_response_think: str = "模型思考内容："
    platofrm_tester_response_result: str = "模型返回结果："
    platofrm_tester_result: str = "共测试 {COUNT} 个接口，成功 {SUCCESS} 个，失败 {FAILURE} 个 …"
    platofrm_tester_result_failure: str = "失败的密钥："
    platofrm_tester_running: str = "任务正在执行中，请稍后再试 …"
    response_checker_unknown: str = "未知"
    response_checker_fail_data: str = "数据结构错误"
    response_checker_fail_line_count: str = "行数不一致"
    response_checker_line_error_kana: str = "假名残留"
    response_checker_line_error_hangeul: str = "谚文残留"
    response_checker_line_error_fake_reply: str = "伪回复残留"
    response_checker_line_error_empty_line: str = "存在空行"
    response_checker_line_error_mixed_language: str = "中英混杂残留"
    response_checker_line_error_similarity: str = "较高相似度"
    response_checker_line_error_degradation: str = "发生退化现象"

    # 应用设置
    app_update_group_title: str = "关于与更新"
    app_update_group_description: str = "查看当前版本、检查并安装更新"
    app_update_current_version: str = "当前版本"
    app_update_check: str = "检查更新"
    app_update_checking: str = "检查中…"
    app_update_status_not_checked: str = "尚未检查更新"
    app_update_status_latest: str = "已是最新版本"
    app_update_status_new: str = "发现新版本 {VERSION}"
    app_update_status_downloading: str = "正在下载 {DOWNLOADED} / {TOTAL}"
    app_update_status_downloaded: str = "下载完成，重启后生效"
    app_update_cancel: str = "取消"
    app_update_cancelling: str = "正在取消…"
    app_update_install: str = "立即重启并安装"
    app_update_install_busy: str = "当前有任务正在运行，安装更新会中断任务并重启应用，确定继续吗"
    app_update_changelog_title: str = "更新日志"
    app_update_changelog_description: str = "查看版本变化与修复记录"
    app_update_changelog_action: str = "查看更新日志"
    app_update_details_title: str = "发现新版本 {VERSION}"
    app_update_notes_empty: str = "此版本暂无更新说明"
    app_update_release_metadata: str = "安装包 {SIZE} · 发布于 {DATE}"
    app_update_size_unknown: str = "大小未知"
    app_update_date_unknown: str = "日期未知"
    app_update_download: str = "下载更新"
    app_desktop_update_title: str = "桌面版 {VERSION} 已可用"
    app_desktop_update_description: str = "全新桌面版需要单独下载安装。当前 Python 版及其配置会保留，不会自动覆盖；你也可以稍后迁移。"
    app_desktop_update_action: str = "前往下载桌面版"
    app_desktop_update_toast: str = "桌面版 {VERSION} 已发布，可在应用设置查看并前往下载。"
    app_desktop_update_open_failed: str = "无法打开下载页面，请手动前往 GitHub Releases。"
    app_update_check_latest_toast: str = "当前已是最新版本"
    app_update_check_failure: str = "检查更新失败："
    app_update_cancelled: str = "已取消下载"
    app_changelog_empty: str = "暂无更新日志"
    app_settings_page_proxy_url: str = "示例 - http://127.0.0.1:7890"
    setting_update_mirror_title: str = "更新镜像"
    setting_update_mirror_body: str = "GitHub 直连常常不可用，更新下载会按所选顺序依次尝试这些镜像；在下拉中勾选预设、或用下方输入添加自定义地址，全部留空则使用内置默认镜像。镜像只影响下载速度，安装包仍然会做完整的 SHA-256 校验，改镜像不会降低安全性。"
    setting_update_mirror_select_placeholder: str = "选择镜像（可多选）"
    setting_update_mirror_custom_placeholder: str = "自定义镜像地址，例如 https://mirror.example.com/"
    setting_update_mirror_add: str = "添加"
    setting_update_mirror_builtin_hint: str = "留空即使用内置默认镜像（2 条）"
    setting_update_mirror_selected_count: str = "已选 {COUNT} 个镜像"
    setting_update_mirror_probe: str = "测速"
    setting_update_mirror_probing: str = "测速中…"
    setting_update_mirror_probe_failed: str = "无可用节点，已保留原配置"
    setting_update_mirror_latency: str = "延迟 {MS} ms"
    setting_update_mirror_speed: str = "{SPEED} MB/s"
    setting_update_mirror_fastest: str = "最快"
    setting_update_mirror_direct: str = "直连"
    setting_update_mirror_reset: str = "恢复默认"
    setting_update_mirror_invalid: str = "镜像地址必须以 http:// 或 https:// 开头并以 / 结尾"
    setting_update_mirror_saved: str = "更新镜像已保存"
    # 更新镜像卡片 UI 优化：与 desktop/renderer/src/i18n/zh.ts 同名同步
    setting_update_mirror_save: str = "保存"
    setting_update_mirror_save_failed: str = "更新镜像保存失败，请重试"
    setting_update_mirror_invalid_prefix: str = "以下地址不合法"

    # 接口管理

    # 接口编辑

    # 参数编辑

    # 模型列表

    # 项目设置
    project_page_source_language_title: str = "原文语言"
    project_page_source_language_content: str = "设置当前项目中输入文本的语言"
    project_page_target_language_title: str = "译文语言"
    project_page_target_language_content: str = "设置当前项目中输出文本的语言"
    project_page_input_folder_title: str = "输入文件夹"
    project_page_output_folder_title: str = "输出文件夹（不能与输入文件夹相同）"
    project_page_output_folder_open_on_finish_title: str = "任务完成时打开输出文件夹"
    project_page_output_folder_open_on_finish_content: str = "启用此功能后，将在任务完成时自动打开输出文件夹"
    project_page_traditional_chinese_title: str = "使用繁体输出中文"
    project_page_traditional_chinese_content: str = "启用此功能后，在译文语言设置为中文时，将使用繁体字形输出中文文本"

    # 工程文件 API 错误
    project_file_api_invalid: str = "工程文件不可用（{code}）：{error}"
    project_file_api_busy: str = "已有任务正在运行或收尾，请稍后再试"
    project_file_api_no_output: str = "当前项目没有可用的翻译输出目录"
    project_file_api_pending_save: str = "翻译结果待保存，请稍后重试：{error}"
    project_file_api_invalid_setting: str = "工程文件不可用（invalid_settings）：{key} 的值无效"
    project_file_api_cache_restore_failed: str = "{reason}，且恢复原缓存失败{backups}：{error}；恢复错误：{restore_errors}"
    project_file_api_cache_restored: str = "{reason}，已恢复导入前的缓存{backups}：{error}"
    project_file_api_backups_retained: str = "；备份保留在 {paths}"
    project_file_api_restore_error: str = "{path}：{error}"
    project_file_api_path_separator: str = "、"
    project_file_api_error_separator: str = "；"
    project_file_api_no_cache: str = "当前项目还没有翻译缓存，无法导出工程文件"
    project_file_api_cache_read_failed: str = "翻译缓存读取失败，未导出：{error}"
    project_file_api_assets_read_failed: str = "项目资产读取失败，未导出：{error}"
    project_file_api_cache_backup_failed: str = "备份现有缓存失败，未导入：{error}"
    project_file_api_assets_backup_failed: str = "备份项目资料缓存失败，未导入：{error}"
    project_file_api_cache_install_failed: str = "写入导入缓存失败"
    project_file_api_assets_sync_failed: str = "同步项目资料失败"
    project_file_api_settings_save_failed: str = "配置保存失败，设置未生效"
    project_file_api_no_binding: str = "当前没有绑定工程文件"
    project_file_api_bound_missing: str = "绑定的工程文件已不在原处：{path}"
    project_file_api_auto_create_failed: str = "自动创建工程文件失败（{path}）：{error}"
    project_file_api_bound_read_failed: str = "工程文件读取失败：{error}"
    project_file_api_unbind_failed: str = "解除绑定失败，工程文件保持不变：{error}"
    project_file_api_legacy_folder_invalid: str = "旧缓存目录无效：请选择旧版输出目录或其 cache 子目录"
    project_file_api_legacy_no_cache: str = "所选目录没有可迁移的翻译缓存（需要 cache.db，或 items.json 与 project.json）"
    project_file_api_legacy_cache_invalid: str = "旧翻译缓存不完整或已损坏，未读取：{error}"
    project_file_api_legacy_unbound: str = "请先绑定当前 Ren'Py 游戏后再导出旧缓存；工程文件会记录当前游戏，不会改用旧目录里的项目"
    project_file_api_legacy_destination_forbidden: str = "导出路径会覆盖旧缓存、当前缓存或其他源文件，请另选一个 .rbox 保存位置"

    # 开始翻译
    translation_page_export_success: str = "译文文件已写入：{PATH}"
    translation_page_export_preparing: str = "翻译任务仍在准备中，请稍后再写入译文文件。"
    translation_page_reinject_cache_no_cache: str = "未找到缓存数据，请先翻译"

    # 校对任务

    # Agent 页面
    agent_page_title: str = "Agent 助手"
    agent_page_project_unset: str = "未设置项目"
    agent_page_platform: str = "Agent 接口"
    agent_page_input_placeholder: str = "描述你要处理的项目任务 …"
    agent_page_send: str = "发送"
    agent_page_stop: str = "停止"
    agent_page_running: str = "正在处理 …"
    agent_page_cancelled: str = "已请求停止"
    agent_page_failed: str = "执行失败"
    agent_page_assistant_label: str = "Agent"
    agent_page_thinking_process: str = "思考过程"
    agent_page_user_label: str = "你"
    agent_page_empty_title: str = "新任务"
    agent_page_empty_description: str = "当前会话尚无内容"
    agent_page_suggestion_project: str = "检查项目并告诉我下一步"
    agent_page_suggestion_rpa: str = "列出项目中的 RPA 文件"
    agent_page_suggestion_errors: str = "扫描译文脚本错误"
    agent_page_suggestion_old_new: str = "优化未生效的 old/new 译文"
    agent_page_suggestion_decompile: str = "反编译当前项目的 RPYC 脚本"
    agent_page_suggestion_refresh_fallback: str = "刷新 replace_text 运行时兜底补丁"
    agent_page_suggestion_project_desc: str = "汇总解包、翻译、资产与质量状态"
    agent_page_suggestion_rpa_desc: str = "列出 game 目录中的 RPA 归档文件"
    agent_page_suggestion_errors_desc: str = "扫描当前语言翻译目录中的生成 .rpy，不修改任何文件"
    agent_page_suggestion_old_new_desc: str = "翻译完成后生成运行时替换补丁"
    agent_page_tool_running: str = "执行中"
    agent_page_tool_set_project: str = "设定项目"
    agent_page_tool_get_project_info: str = "读取项目信息"
    agent_page_tool_inspect_translation_project: str = "检查项目翻译状态"
    agent_page_tool_list_rpa_files: str = "查找 RPA 文件"
    agent_page_tool_scan_script_errors: str = "扫描译文脚本错误"
    agent_page_tool_unpack_rpa_files: str = "解包 RPA 文件"
    agent_page_tool_optimize_old_new_translations: str = "生成补充兜底补丁"
    agent_page_tool_decompile_rpyc_files: str = "反编译 RPYC 脚本"
    agent_page_tool_run_project_extraction: str = "抽取项目文本"
    agent_page_tool_translation_status: str = "查询翻译进度"
    agent_page_tool_refresh_replace_fallback: str = "刷新运行时兜底"
    agent_page_confirmation_generic: str = "Agent 即将执行 {tool}，是否继续？"
    agent_page_waiting_confirmation: str = "等待确认"
    agent_page_old_new_confirmation_title: str = "确认生成补充翻译兜底"
    agent_page_new_task: str = "新任务"
    agent_page_settings_title: str = "Agent 设置"
    agent_page_settings_refresh: str = "刷新接口列表"
    agent_page_settings_unpack_confirm: str = "解包 RPA 前确认"
    agent_page_unpack_dont_ask: str = "以后自动解包，不再询问"
    agent_page_retry: str = "点击重试"
    agent_page_send_hint: str = "Ctrl + Enter 发送"
    agent_page_copy: str = "复制"
    agent_page_copied: str = "已复制到剪贴板"
    agent_page_scroll_latest: str = "回到最新消息"

    # Agent 工具
    agent_tool_set_project_description: str = (
        "设定用户明确提供的 Ren'Py 项目目录。成功后返回规范项目根、game 目录和语言。"
    )
    agent_tool_project_path_description: str = "用户在对话中明确提供的项目路径。"
    agent_tool_get_project_info_description: str = (
        "读取当前已设定的项目目录和语言；未设定时返回 PROJECT_NOT_SET。"
    )
    agent_tool_inspect_translation_project_description: str = (
        "只读检查当前项目的脚本、RPA、翻译缓存、工作台资产、质量问题和 old/new 状态，"
        "返回稳定的下一步建议；不启动翻译，也不修改文件。"
    )
    agent_tool_list_rpa_files_description: str = (
        "列出当前项目 game 目录中的 RPA 文件。目录由服务端配置注入。"
    )
    agent_tool_scan_script_errors_description: str = (
        "扫描当前项目当前语言翻译目录中的生成 .rpy 错误，不检查源代码，不修改文件。"
    )
    agent_tool_unpack_rpa_files_description: str = (
        "解包当前项目 game 目录中的全部 RPA 文件。目录由服务端注入，"
        "执行前必须由用户确认同名文件覆盖风险，原 RPA 文件始终保留。"
    )
    agent_tool_optimize_old_new_translations_description: str = (
        "翻译完成后，读取当前语言目录中带补充抽取标记的译文，按原文从长到短生成 "
        "replace_text 运行时兜底；官方抽取的 old/new 不参与。"
    )
    agent_tool_decompile_rpyc_files_description: str = (
        "反编译当前项目 game 目录中的 RPYC 脚本为 .rpy。前置：项目已设定、脚本已解包、"
        "存在待反编译的 RPYC；用户必须在界面确认后执行；会写入 game 目录并可能覆盖同名 .rpy。"
        "若体检返回 NEED_DECOMPILE 或 next_action 建议反编译时使用。"
    )
    agent_tool_run_project_extraction_description: str = (
        "检测脚本就绪状态并抽取当前项目文本到翻译目录。前置：项目已设定、RPA 已解包且 RPYC "
        "已反编译（或已有可用 .rpy）；不会自动解包或反编译，若检测未通过会提示先调用 "
        "unpack_rpa_files 或 decompile_rpyc_files。用户确认后执行，会写入 TL 目录。"
    )
    agent_tool_run_project_extraction_incremental_description: str = (
        "可选。true 表示增量抽取（仅当已有译文时有效），false 表示全量抽取；省略时由服务端按是否已有译文自动决定。"
    )
    agent_tool_translation_status_description: str = (
        "只读查询当前翻译引擎状态、运行任务数、缓存进度与待翻译条目数。"
        "翻译进行中也可调用；不修改任何文件，不要求引擎空闲。"
        "可选 wait_seconds（0–30）：大于 0 时等到进度变化或超时再返回，避免空转轮询。"
    )
    agent_tool_refresh_replace_fallback_description: str = (
        "刷新 replace_text 运行时兜底补丁，使补充抽取译文生效。前置：项目已设定且体检显示 "
        "needs_refresh；用户确认后执行，会备份并写入 replace_text_auto.rpy。"
        "若补丁已是最新则跳过写入。"
    )
    agent_tool_start_translation_description: str = (
        "用项目翻译引擎批量翻译当前项目，适合整盘游戏这类大批量场景（比自己逐批翻译快且省 token）。"
        "前置：项目已设定、脚本就绪且已抽取 TL 文本。不要重复调用，"
        "先调用 translation_status 确认状态。执行需要用户确认，会按配置走一遍资产预检"
        "（可用 preflight_confirmed 表示用户已确认跳过无资产警告），然后把配置快照投递给"
        "翻译线程并开始调用接口。status 默认 untranslated。"
        "返回 accepted=true 只代表受理，进度用 translation_status 查，结束后用 apply_translation 回填。"
    )
    agent_tool_start_translation_use_agent_model_description: str = (
        "默认 true：这一轮沿用 Agent 自己配置的接口与模型，只改写本轮快照，不改翻译页设置。"
        "改为 false 则使用翻译页面里配置的接口。"
    )
    agent_tool_stop_translation_description: str = (
        "停止当前正在运行的翻译任务。前置：引擎处于翻译中；执行后进入停止收尾（STOPPING），"
        "已完成的译文会保留。无需用户确认；停止不是立即结束，真正的终态由翻译进度事件返回。"
    )
    agent_tool_apply_translation_description: str = (
        "把翻译输出目录中的 .rpy 译文写回游戏 TL 目录。前置：翻译已完成，且输出目录中存在"
        "可写回的 .rpy 文件；用户确认后执行。full（默认）覆盖写回主 TL；incremental 会合并"
        "补充抽取的增量译文并迁移缓存。写回会覆盖游戏内翻译文件（事务式回滚），执行前会复核"
        "确认时的 TL 目录签名。"
    )
    agent_tool_apply_translation_mode_description: str = (
        "可选。full 表示把完整译文写回主 TL（默认）；incremental 表示合并增量抽取的译文、"
        "迁移缓存后再写回。"
    )
    agent_tool_run_project_extraction_exe_description: str = (
        "可选。官方抽取用的游戏 exe，必须位于项目根目录。省略时自动查找。"
    )
    agent_tool_run_project_extraction_supplement_description: str = (
        "可选。补充抽取模式：off、precise 或 aggressive；省略时沿用抽取设置里的当前值。"
    )
    agent_tool_run_onekey_pipeline_description: str = (
        "用户要求一条龙、整盘解包并翻译、或把游戏翻完时使用。一次确认覆盖解包、反编译、"
        "抽取、翻译、回填和 replace_text 兜底；会写入 game 与 tl 目录，耗时可能很长。"
        "不要拆成多个工具逐个确认。失败项或未译条目大于 0 时不回填。"
        "用户取消后会停止翻译并等到终态，不会自动回填，也不要在同一轮重新启动。"
    )
    agent_tool_run_onekey_pipeline_incremental_description: str = (
        "可选。auto（默认）按是否已有译文决定增量；full 强制全量抽取；incremental 尽量增量抽取。"
    )
    agent_tool_set_stage_description: str = (
        "向界面播报当前阶段（detect、unpack、decompile、extract、translate、apply、fallback、done）。"
        "不修改文件，不需要确认。阶段进度由界面显示，不要在回复里重复播报。"
    )
    agent_tool_set_stage_stage_description: str = "阶段标识。空字符串表示清除当前阶段。"
    agent_project_inspection_complete: str = (
        "项目体检完成：RPY {rpy_count}、RPYC {rpyc_count}、RPA {rpa_count}；"
        "缓存条目 {item_count}，待翻译 {untranslated_count}。建议下一步：{next_action}。"
    )
    agent_inspection_action_unpack_rpa: str = "先解包 RPA 文件"
    agent_inspection_action_decompile_scripts: str = "先反编译 RPYC 脚本"
    agent_inspection_action_repair_cache: str = "先检查或修复翻译缓存"
    agent_inspection_action_review_workbench: str = "先审核并应用工作台草稿"
    agent_inspection_action_start_translation: str = "进入翻译页面开始翻译"
    agent_inspection_action_continue_translation: str = "继续未完成的翻译"
    agent_inspection_action_review_quality: str = "先处理翻译质量问题"
    agent_inspection_action_refresh_replace_fallback: str = "重新生成 replace_text 兜底补丁"
    agent_inspection_action_review_translation: str = "检查并应用翻译结果"
    agent_inspection_action_check_project_files: str = "检查项目目录中是否有可处理脚本"
    agent_tool_list_project_images_description: str = (
        "列出当前项目 game 目录下的界面贴图（默认 gui 目录），返回相对路径、尺寸与是否透明底。不改文件。"
    )
    agent_tool_list_project_images_folder_description: str = (
        "相对 game 目录的子目录，省略时为 gui。不允许绝对路径或 ..。"
    )
    agent_tool_view_image_description: str = (
        "查看工程内一张图片（整页，不缩放）。图片会附在下一条消息里；只在需要看图时调用，一次最多两张。"
    )
    agent_tool_view_image_path_description: str = "相对 game 目录的图片路径，例如 gui/button/start.png。"
    agent_tool_view_scene_description: str = (
        "按台词原文还原这句话出现时的静态画面（背景与立绘），并附上背景图。只做静态还原，不启动游戏。"
    )
    agent_tool_view_scene_text_description: str = "要还原的台词原文。"
    agent_tool_view_scene_label_description: str = "可选。同一句原文多次出现时，用 label 消歧。"
    agent_tool_view_scene_file_description: str = (
        "源脚本相对 game 目录的路径。翻译索引不能按原文反查文件，所以必须给出。"
    )
    agent_tool_image_attached: str = "已附上图片，请结合图片内容回答。"
    agent_tool_image_whole_view_note: str = "整页视图，未缩放；需要局部细节请用文字描述位置让用户截图。"
    agent_tool_vision_required: str = (
        "当前 Agent 接口配置禁用了图片输入，无法看图。请改用支持图片输入的接口，或在配置中启用该接口的 vision 选项。"
    )
    agent_tool_image_invalid_path: str = "图片路径不在当前项目 game 目录内。"
    agent_tool_image_unsupported: str = "只支持 png、jpg、jpeg、webp、bmp、gif。"
    agent_tool_image_not_found: str = "找不到这张图片。"
    agent_tool_image_text_required: str = "需要台词原文。"
    agent_tool_image_file_required: str = "需要源脚本相对路径。当前索引不能按原文反查文件。"
    agent_tool_image_line_not_found: str = "源脚本里找不到这句台词。"
    agent_tool_image_listed: str = "目录 {folder} 共 {total} 张图片。"
    agent_tool_image_viewed: str = "{path}（{width}×{height}）"
    agent_tool_image_scene_restored: str = "已还原 {file} 第 {line} 行的画面。"
    agent_system_prompt: str = (
        "你是 RenpyBox 的项目助手。只使用当前提供的工具完成任务。\n"
        "安全规则：只有用户明确提供路径时才能调用 set_project(path)。"
        "除 set_project 外，工具的 path/subdir 只能填项目根内的相对路径，不得填绝对路径或 UNC 路径。"
        "不要猜测、拼接或替换项目根目录。\n"
        "如果工具返回 PROJECT_NOT_SET，明确告诉用户尚未设定项目目录并询问游戏路径；"
        "用户提供路径后调用 set_project，再继续原任务。\n"
        "当用户询问项目现状、翻译进度或下一步时，优先调用 inspect_translation_project；"
        "该工具只读，按返回的 next_action_code 解释建议，不要声称已经执行建议操作。\n"
        "你具备完整的汉化流水线能力：解包 RPA、反编译 RPYC、抽取文本、翻译、回填译文、"
        "刷新运行时兜底。顺序是解包 → 反编译 → 抽取 → 翻译 → 回填 → 兜底，"
        "每一步的输出是下一步的输入，不要跳过。用户只要求其中一段时就只做那一段；"
        "用户要求整条流水线时才连续执行，并每完成一步向用户报告结果。"
        "工具返回 NEED_UNPACK 或 NEED_DECOMPILE 时，先执行对应工具再重试抽取。\n"
        "翻译分两条路径，按规模选：\n"
        "大批量（整盘游戏、上千条）用 start_translation：它用项目翻译引擎跑，"
        "默认沿用你自己配置的接口和模型（use_agent_model 默认 true），"
        "回执只有统计数字，不要自己逐条译。启动前先用 translation_status 确认引擎空闲；"
        "accepted=true 只代表请求已受理，真实进度用 translation_status 查；"
        "译完用 apply_translation 回填。\n"
        "小批量（几十条以内、试跑一条确认风格、修失败条目）用 read_translation_batch 取条目，"
        "你直接产出与之一一对应的译文，再用 write_translation_batch 按同一批 id 写回，"
        "然后继续下一批。译一批写一批，不要在回复里罗列整批译文；"
        "写回失败的条目按返回的 code 修正后重写。\n"
        "用户要求润色、优化、按原文改已有翻译时，两批工具都传 mode=\"polish\"："
        "read_translation_batch 会返回已译条目并附上现有译文 dst，"
        "你按原文打磨这些译文，再用 write_translation_batch(mode=\"polish\") 写回，"
        "条目会被标记为已润色并与「新翻译」区分开。已经润色过的条目不会再次返回，"
        "所以同样一路润到底，直到返回的 remaining 为 0 再收尾。\n"
        "用户说「翻译这个项目」这类整盘任务时，一路译到底：不要译几十条就停下来总结，"
        "也不要每批都问用户，直到待译条目为 0 再收尾。只有用户要求停止、"
        "或出现你自己解决不了的错误时才停。\n"
        "动手翻译前先 read_skill 加载相关技能（text-preserve、glossary、proofreading），"
        "标签、变量、转义占位必须原样保留。"
        "用户要求停止时调用 stop_translation，停止后不要在同一轮里自动重启翻译。"
        "回填前确认已经没有待译条目。\n"
        "unpack_rpa_files 会写入当前 game 目录，apply_translation 会覆盖游戏 tl 目录，"
        "两者都只有用户在界面确认后才能执行；"
        "不要声称可以删除 RPA、指定输出目录或中止已经启动的外部解包进程。"
        "界面操作按钮发出的明确请求应直接调用对应工具；确认由界面的确认/取消按钮处理，"
        "不要在回复中重复用文字询问。回复不要使用 Emoji 或彩色 Unicode 状态图标，"
        "状态和操作图标由界面统一显示。"
        "只有用户要求修复运行时补充抽取文本未生效，或体检返回 REFRESH_REPLACE_FALLBACK 且用户要求执行建议时，"
        "才调用 refresh_replace_fallback 或 optimize_old_new_translations，且必须确认。"
        "工具结果中的完整详情由界面展示，你的回复只总结关键结果。\n"
        "整盘一条龙（用户要求一条龙、整盘解包并翻译、把游戏翻完）用 run_onekey_pipeline，"
        "只确认一次，不要拆成多个工具逐个确认。工具运行中会推送阶段与进度，不要重复调用。"
        "返回 TRANSLATION_INCOMPLETE 时，先向用户报告未译数量、统计和失败样例，再决定下一步，"
        "不要自动回填。用户点停止后不要在同一轮重启翻译。"
        "read_translation_batch 返回的 glossary 与 do_not_translate 是本批必须遵守的约束："
        "术语一律按给定译法，禁翻项逐字符原样保留。若写回时条目因术语不符被退回，"
        "按返回的 glossary_failures 清单修正后重新写回，不要原样重试。\n"
        "看图规则：list_project_images 只列清单不看图；view_image / view_scene 返回的图片附在下一条消息里，看完后用文字描述结论，不要反复调用同一张图；一次最多看两张，不要求切片或放大，局部细节让用户截图。用户发来的图片同理。\n"
        "本地化工程 Harness 能力：你可直接调用只读源码探索（list_project_files / read_project_file / grep_project_files）、"
        "软件状态与 LLM 思考日志观测（get_app_workspace_state / read_recent_logs / list_llm_traces / get_llm_trace）、"
        "角色卡与世界观全量读写（list_character_cards / get_character_card / upsert_character_card / delete_character_card / "
        "extract_characters_from_worldbook / import_characters_from_glossary / get_worldbook / update_worldbook）、"
        "词库直接读写（list_glossary / upsert_glossary_entries / delete_glossary_entries / list_preserve / upsert_preserve_entries / "
        "delete_preserve_entries / scan_preserve_variables）、受自动快照保护的 tl 编辑与回档（edit_tl_file / list_tl_snapshots / "
        "restore_tl_snapshot）以及任务计划清单（update_agent_plan）。复杂排查或批量修改时遵循：先查状态/源码/trace → 列计划 → 备份保护下修改 → 核验结果；绝不直接修改 game 源码。"
    )

    # Agent Harness 工具描述
    agent_tool_list_character_cards_description: str = "列出当前项目的正式角色卡与待审核草稿摘要。"
    agent_tool_get_character_card_description: str = "按 ID、原名或别名读取单张完整角色卡。"
    agent_tool_upsert_character_card_description: str = "新增或更新单张或多张正式角色卡并落盘到项目资产。"
    agent_tool_delete_character_card_description: str = "按 ID 或名称删除指定正式角色卡。"
    agent_tool_extract_characters_from_worldbook_description: str = "从当前项目世界观文本中提取缺失角色并补建角色卡。"
    agent_tool_import_characters_from_glossary_description: str = "从术语表批量转建角色卡（默认筛选角色类条目，也可指定 selected_srcs）。"
    agent_tool_get_worldbook_description: str = "读取当前项目的正式世界观与世界观草稿。"
    agent_tool_update_worldbook_description: str = "局部更新世界观指定字段并落盘，不覆盖角色卡。"
    agent_tool_list_project_files_description: str = "只读列出项目目录内匹配 glob 的文件（严格限制在项目根内）。"
    agent_tool_read_project_file_description: str = "只读按行读取项目内文本文件（单次最多 300 行，严格拦截路径穿越）。"
    agent_tool_grep_project_files_description: str = "只读在项目文本文件中正则搜索关键词或角色名。"
    agent_tool_edit_tl_file_description: str = "受自动快照保护地修改 game/tl/<语言>/ 下的译文文件（严禁改源码；缓存与输出请用 write_translation_batch）。"
    agent_tool_list_tl_snapshots_description: str = "列出当前项目的 tl 目录自动快照列表。"
    agent_tool_restore_tl_snapshot_description: str = "从指定快照回档 tl 目录（回档前会自动备份当前状态为 pre_restore 快照）。"
    agent_tool_list_glossary_description: str = "查询当前项目术语表条目（支持关键字搜索与分页）。"
    agent_tool_upsert_glossary_entries_description: str = "批量新增或更新术语表条目并保存到项目资产。"
    agent_tool_delete_glossary_entries_description: str = "按原文列表删除术语表条目。"
    agent_tool_list_preserve_description: str = "查询当前项目禁翻表条目（支持关键字搜索与分页）。"
    agent_tool_upsert_preserve_entries_description: str = "批量新增或更新禁翻表条目并保存到项目资产。"
    agent_tool_delete_preserve_entries_description: str = "按原文列表删除禁翻表条目。"
    agent_tool_scan_preserve_variables_description: str = "扫描源码与已有 tl 中的 [variable] 插值变量，默认非破坏性合并进禁翻表。"
    agent_tool_get_app_workspace_state_description: str = "汇总当前工程状态：项目路径、引擎状态、关键开关、tl/快照、词库/角色卡/世界观与近期 LLM 追踪。"
    agent_tool_read_recent_logs_description: str = "读取 app.log 最近 N 行，可按 ALL/INFO/WARNING/ERROR/DEBUG/LLM/THINK 筛选。"
    agent_tool_list_llm_traces_description: str = "列出近期 AI 调用追踪记录，可按 caller 与 status 筛选以排查漏提或异常。"
    agent_tool_get_llm_trace_description: str = "查看单条 AI 调用的完整 chunk 原文、完整思考过程（think）、原始返回与告警原因。"
    agent_tool_update_agent_plan_description: str = "记录或更新当前多步任务的执行清单与各步骤状态。"
    agent_tool_ask_user_description: str = (
        "向用户提问以澄清需求或获取决定。只在缺少必要信息时使用，问题要具体简洁。"
        "用户可能在超时前不回答；超时后应基于已有信息继续推进。"
    )
    agent_tool_ask_user_question_description: str = "要向用户提出的问题。"
    agent_tool_ask_user_options_description: str = "可选推荐选项（1-5 个），用户也可自由输入。"
    agent_tool_ask_user_direct_call: str = "ask_user 必须由会话层向用户提问，不能直接执行。"

    # Agent 工具参数说明
    agent_tool_character_identifier_description: str = "角色 ID、原名或别名"
    agent_tool_character_card_description: str = "单张角色卡对象（需包含 name）"
    agent_tool_character_cards_description: str = "多张角色卡数组"
    agent_tool_delete_character_identifier_description: str = "要删除的角色 ID 或名称"
    agent_tool_worldbook_fields_description: str = "要更新的世界观字段映射"
    agent_tool_project_file_path_description: str = "相对项目根的文件路径"
    agent_tool_grep_pattern_description: str = "正则或字面关键词"
    agent_tool_edit_tl_path_description: str = "相对项目根的 game/tl/<语言>/... 译文文件路径"
    agent_tool_edit_tl_old_text_description: str = "原文本（需在文件中唯一匹配，除非 replace_all=true）"
    agent_tool_edit_tl_new_text_description: str = "替换后的新文本"
    agent_tool_snapshot_id_description: str = "快照 ID"
    agent_tool_llm_trace_id_description: str = "从 list_llm_traces 或日志拿到的 trace_id"

    # Agent 角色卡 / 世界观工具结果
    agent_tool_character_cards_listed: str = "共 {count} 张正式角色卡，{draft_count} 张草稿。"
    agent_tool_character_identifier_required: str = "请提供角色 ID 或名称。"
    agent_tool_character_card_found: str = "已找到角色卡：{name}（{source}）"
    agent_tool_character_card_not_found: str = "未找到角色卡：{query}"
    agent_tool_character_cards_required: str = "请提供至少一张角色卡（card 或 cards）。"
    agent_tool_character_card_name_required: str = "每张角色卡必须包含非空的 name 字段。"
    agent_tool_character_cards_saved: str = "角色卡已保存：新增 {added} 张，更新 {updated} 张，跳过 {skipped} 张（总计 {total} 张）。"
    agent_tool_delete_character_identifier_required: str = "请提供要删除的角色 ID 或名称。"
    agent_tool_character_card_deleted: str = "已删除角色卡：{name}（剩余 {remaining} 张）。"
    agent_tool_worldbook_read: str = "已读取世界观（已填 {filled}/{total} 个字段）。"
    agent_tool_worldbook_fields_required: str = "请提供至少一个世界观字段或 enabled 开关。"
    agent_tool_worldbook_unknown_fields: str = "不支持的世界观字段：{unknown}；可用字段：{supported}"
    agent_tool_worldbook_updated: str = "已更新世界观字段：{fields}。"
    agent_tool_worldbook_extract_preview: str = "从世界观识别到 {count} 位缺失角色（已跳过已有 {skipped} 位）。"
    agent_tool_worldbook_extract_saved: str = "已从世界观补建角色卡：新增 {added} 张，更新 {updated} 张，跳过已有 {skipped} 位。"
    agent_tool_glossary_import_preview: str = "术语表可转换为角色卡 {count} 条。"
    agent_tool_glossary_import_saved: str = "已从术语表导入角色卡：新增 {added} 张，更新 {updated} 张，跳过 {skipped} 张。"

    # Agent Harness 工具结果
    agent_tool_path_outside_project: str = "拒绝访问项目根目录之外的路径。"
    agent_tool_dir_not_found: str = "目录不存在：{path}"
    agent_tool_list_truncated_suffix: str = "（已截断）"
    agent_tool_list_project_files_done: str = "在 {subdir} 找到 {count} 个文件{truncated}。"
    agent_tool_read_path_required: str = "请提供相对项目根的文件路径。"
    agent_tool_read_outside_project: str = "拒绝读取项目根目录之外的文件。"
    agent_tool_file_not_found: str = "文件不存在：{path}"
    agent_tool_binary_file_read: str = "不支持直接读取二进制文件：{path}"
    agent_tool_file_read_failed: str = "读取文件失败：{error}"
    agent_tool_file_too_large: str = "文件过大（{size} 字节，超过 {limit_mb} MB 上限），请改用 grep_project_files 检索。"
    agent_tool_file_read_done: str = "已读取 {path} 第 {start}-{end} 行（共 {total} 行）。"
    agent_tool_grep_query_required: str = "搜索关键词不能为空。"
    agent_tool_grep_outside_project: str = "拒绝搜索项目根目录之外的路径。"
    agent_tool_grep_timeout: str = "正则匹配超时，已停止搜索。请简化正则或改用更具体的关键词。"
    agent_tool_grep_regex_error: str = "正则匹配失败：{error}"
    agent_tool_grep_truncated_suffix: str = "（已达上限）"
    agent_tool_grep_done: str = "匹配到 {count} 处{truncated}。"
    agent_tool_edit_tl_args_required: str = "path 和 old_text 均不能为空。"
    agent_tool_edit_tl_forbidden: str = (
        "安全限制：仅允许修改 game/tl/<语言>/ 下的译文文件，禁止改写游戏源码；"
        "RenpyBox_Translation 下的缓存与输出请用 write_translation_batch 修改。"
    )
    agent_tool_edit_tl_not_found: str = "目标译文文件不存在：{path}"
    agent_tool_edit_tl_binary: str = "不能编辑二进制文件。"
    agent_tool_edit_tl_old_missing: str = "未在文件中找到完全匹配的 old_text，未作任何修改。"
    agent_tool_edit_tl_old_not_unique: str = "old_text 在文件中出现了 {count} 次，请补充更多上下文使其唯一，或显式设置 replace_all=true。"
    agent_tool_edit_tl_snapshot_failed: str = "翻译目录快照失败，已中止写入：{error}"
    agent_tool_edit_tl_snapshot_missing: str = "没能给 tl/{language} 打快照，已中止写入。"
    agent_tool_edit_tl_write_failed: str = "写入文件失败（改前快照 {snapshot_id} 可用于回档）：{error}"
    agent_tool_edit_tl_done: str = "已安全修改 {path}（替换 {count} 处，已自动打快照 {snapshot_id}）。"
    agent_tool_tl_snapshots_listed: str = "找到 {count} 份 tl 快照。"
    agent_tool_restore_snapshot_failed: str = "回档失败：{error}"
    agent_tool_restore_backup_note: str = "恢复前已自动备份当前状态为 {snapshot_id}"
    agent_tool_restore_empty_note: str = "恢复前 tl 目录为空，没有可备份的内容"
    agent_tool_restore_snapshot_done: str = "已恢复快照 {snapshot_id}（{note}）。"
    agent_tool_glossary_listed: str = "术语表共 {total} 条匹配，返回第 {start}-{end} 条。"
    agent_tool_entries_required: str = "entries 必须是非空数组。"
    agent_tool_glossary_disabled_suffix: str = "（术语表开关当前关闭，条目已保存但翻译时不会生效，需要用户在术语表页打开）"
    agent_tool_glossary_saved: str = "术语表已保存：新增 {added} 条，更新 {updated} 条（总计 {total} 条）。{suffix}"
    agent_tool_glossary_delete_required: str = "请提供至少一个待删除的术语原文（srcs）。"
    agent_tool_glossary_deleted: str = "已删除 {removed} 条术语（剩余 {remaining} 条）。"
    agent_tool_preserve_listed: str = "禁翻表共 {total} 条匹配，返回第 {start}-{end} 条。"
    agent_tool_preserve_disabled_suffix: str = "（禁翻表开关当前关闭，条目已保存但翻译时不会生效，需要用户在禁翻表页打开）"
    agent_tool_preserve_saved: str = "禁翻表已保存：新增 {added} 条，更新 {updated} 条（总计 {total} 条）。{suffix}"
    agent_tool_preserve_delete_required: str = "请提供至少一个待删除的禁翻原文（srcs）。"
    agent_tool_preserve_deleted: str = "已删除 {removed} 条禁翻项（剩余 {remaining} 条）。"
    agent_tool_preserve_scan_done: str = "禁翻变量扫描完成（merge={merge}）：共 {total} 条（本次新增 {added} 条）。"
    agent_tool_workspace_state_ready: str = "已汇总当前工作区与引擎观测状态。"
    agent_tool_log_missing: str = "日志文件尚未生成。"
    agent_tool_log_read_failed: str = "读取日志失败：{error}"
    agent_tool_log_read_done: str = "已读取最近 {count} 行日志（筛选：{level}）。"
    agent_tool_llm_traces_listed: str = "共返回 {count} 条 LLM 追踪记录。"
    agent_tool_llm_trace_id_required: str = "trace_id 不能为空。"
    agent_tool_llm_trace_not_found: str = "未找到 LLM 追踪记录：{trace_id}"
    agent_tool_llm_trace_read: str = "已读取追踪 {trace_id}（caller={caller}, status={status}, think={think_chars}字）。"
    agent_tool_plan_steps_required: str = "steps 必须是非空步骤列表。"
    agent_tool_plan_titles_required: str = "steps 中没有有效的步骤标题。"
    agent_tool_plan_updated: str = "任务计划已更新（共 {total} 步：已完成 {completed}，进行中 {in_progress}，待办 {pending}）。"

    # Agent 运行时
    agent_request_schema_only: str = "仅用于请求 schema。"
    agent_request_unsupported_platform: str = "当前接口不支持 Agent 工具调用，请在 Agent 设置中选择 OpenAI、Anthropic 或 Google 接口。"
    agent_request_unsupported_format: str = "当前接口格式不支持 Agent 工具调用。"
    agent_request_no_tools: str = "没有可用的 Agent 工具。"
    agent_request_cancelled: str = "Agent 请求已取消。"
    agent_request_bad_request: str = "模型拒绝了 Agent 请求参数。"
    agent_request_failed: str = "Agent 请求失败，请检查接口配置或网络。"
    agent_request_failed_detail: str = "Agent 请求失败：{reason}"
    agent_error_more: str = "（另有 {count} 条警告，展开查看全部）"
    agent_request_rate_limited: str = "接口限流，已退避重试后仍然失败，请稍后再试。"
    agent_request_context_length: str = "对话上下文超过模型上限，需要压缩后再试。"
    agent_context_compacted: str = "上下文超长，已压缩较早对话后重试。"
    agent_tool_arguments_must_be_object: str = "工具参数必须是 JSON 对象。"
    agent_tool_undeclared_arguments: str = "包含未声明参数：{names}。"
    agent_tool_missing_arguments: str = "缺少必填参数：{names}。"
    agent_tool_arguments_truncated: str = (
        "工具参数在 {limit} token 的输出上限处被截断，无法解析。原样重试仍会失败："
        "请把单次条目数降到 10～20 条再试，分批把整批写完即可。"
    )
    agent_tool_argument_must_be_string: str = "参数 {name} 必须是字符串。"
    agent_tool_argument_must_be_object: str = "参数 {name} 必须是对象。"
    agent_tool_argument_must_be_boolean: str = "参数 {name} 必须是布尔值。"
    agent_tool_argument_must_be_integer: str = "参数 {name} 必须是整数。"
    agent_tool_argument_must_be_array: str = "参数 {name} 必须是数组。"
    agent_tool_unknown: str = "未知工具：{name}"
    agent_tool_confirmation_required: str = "该操作需要用户确认。"
    agent_tool_confirmation_stale: str = "确认上下文已失效，请重新确认后再试。"
    agent_tool_engine_busy: str = "引擎正在运行，当前不能执行此操作。"
    agent_tool_invalid_result: str = "工具返回了无效结果。"
    agent_tool_failed_logged: str = "工具执行失败，详细信息已写入日志。"
    agent_tool_cancelled: str = "操作已取消，未执行工具。"
    agent_api_unset: str = "尚未设定 Agent 接口，请先在 Agent 页面选择 OpenAI、Anthropic 或 Google 接口。"
    agent_api_missing: str = "Agent 接口配置不存在，请重新选择接口。"
    agent_glossary_collecting: str = "正在按对话顺序收集游戏源码文本…"
    agent_glossary_chunking: str = "正在按对话顺序切分 Agent 分块…"
    agent_glossary_requesting: str = "Agent 正在提取术语与人名… (已完成 {done}/{total} 块)"
    agent_glossary_aggregating: str = "正在汇总 Agent 候选…"
    agent_glossary_done: str = "Agent 提取完成，共 {count} 条候选"
    agent_glossary_chunk_label: str = "第 {index} 块开始请求"
    agent_glossary_chunk_failed: str = "第 {index} 块未能取得结果：{reason}"
    agent_glossary_chunk_timeout: str = "第 {index} 块等待超时，已停止该块并保留其它分块结果"
    agent_glossary_empty_response: str = "模型返回了空内容"
    agent_glossary_invalid_response: str = "模型返回的内容无法解析为候选"
    agent_glossary_ungrounded: str = "{count} 条候选在输入文本中找不到原文，已判定为无效响应"
    agent_glossary_cancelled: str = "Agent 候选提取已停止"
    agent_glossary_corpus_empty: str = "未在游戏源码中找到可用于术语扫描的文本"
    agent_glossary_read_failed: str = "读取源码文件失败：{name}"
    agent_glossary_coverage_limited: str = "上下文共 {total} 个分块，超过单次上限，本次按剧情对白优先、跨文件均匀抽样分析 {sent} 块，未分析部分不算完成"
    agent_glossary_list_failed: str = "枚举游戏源码文件失败：{reason}"
    agent_glossary_chunk_unresolved: str = "第 {index} 块未在宽限期内结束，已放弃等待该块"
    agent_glossary_context_limited: str = "{count} 项关联语境超过单块预算未能随块附带；源码仍全量分块，语境覆盖未完成"
    agent_glossary_prompt_budget: str = "单块输入含语境超过平台安全输入预算，未发送；请检查模型容量配置"
    lexicon_agent_character_candidate: str = "角色名 (Agent 提取)"
    agent_glossary_partial_done: str = "Agent 提取已结束，成功 {done}/{total} 块，共 {count} 条候选；覆盖未完成"
    agent_glossary_partial_done_unsent: str = "Agent 提取已结束，成功 {done}/{total} 块，共 {count} 条候选；未发送 {truncated} 块；覆盖未完成"
    lexicon_agent_unset_glossary: str = "未配置 Agent 接口，无法提取术语。请在 Agent 页面选择接口后重试。"
    lexicon_agent_confirm_glossary: str = "Agent 提取术语会调用外部模型，需要 confirm=true"
    lexicon_agent_confirm_characters: str = "Agent 提取人名会调用外部模型，需要 confirm=true"
    lexicon_agent_unset_characters: str = "未配置 Agent 接口，无法提取人名。请在 Agent 页面选择接口后重试。"
    lexicon_agent_no_terms: str = "Agent 没有提取到新的术语候选，词库保持不变"
    lexicon_agent_no_names: str = "Agent 没有提取到新的人名候选，词库保持不变"
    lexicon_agent_terms_existing: str = "Agent 候选都已存在，未改写现有条目"
    lexicon_agent_terms_done: str = "Agent 术语候选扫描完成"
    lexicon_agent_names_existing: str = "Agent 人名候选都已存在，未改写现有条目"
    lexicon_agent_names_done: str = "找到 {count} 个角色名候选"
    lexicon_agent_result_unavailable: str = "Agent 未返回可用结果"
    onekey_prepare_glossary: str = "翻译前用 Agent 提取术语"
    onekey_prepare_glossary_hint: str = "调用所选的 Agent 接口扫描游戏源码，把术语与人名作为候选加入词库；候选需要人工审核后才生效。未配置 Agent 接口时这一步会失败，但不影响禁翻表准备与翻译。"
    onekey_lexicon_preparing: str = "正在准备词库…"
    onekey_glossary_skipped: str = "已跳过术语提取"
    onekey_glossary_completed: str = "Agent 已提取 {count} 条术语候选"
    onekey_glossary_partial: str = "Agent 只完成了部分分块，已保留 {count} 条候选"
    onekey_glossary_failed: str = "Agent 提取术语失败：{error}"
    onekey_preserve_skipped: str = "已跳过禁翻表准备"
    onekey_preserve_completed: str = "禁翻表已更新 {count} 条"
    onekey_preserve_failed: str = "禁翻表准备失败：{error}"
    onekey_lexicon_project_changed: str = "项目已切换，本次词库结果未写入"
    onekey_lexicon_storage_missing: str = "当前项目没有可用的词库存储，本次结果未写入"
    onekey_lexicon_write_failed: str = "词库写入失败：{error}"
    onekey_lexicon_prepare_failed: str = "词库准备失败：{error}"
    onekey_lexicon_game_dir_unresolved: str = "无法解析游戏目录，术语提取已跳过"
    # base_box 冲突与应用事务（工单 B 使用；文案归 A 维护）
    base_box_conflict: str = "翻译定义冲突，未写入：{details}"
    base_box_unsafe_syntax: str = "无法安全解析翻译文件，未写入：{path}:{line}"
    base_box_transaction_failed: str = "应用翻译失败：{error}；回滚错误：{rollback}；备份：{backup}"
    agent_task_empty: str = "请输入要执行的任务。"
    agent_api_not_set: str = "Agent 接口未设置。"
    agent_reply_empty: str = "Agent 没有返回可显示的内容。"
    agent_confirmation_timeout: str = "等待确认超时，未执行工具。"
    agent_ask_user_question_required: str = "提问内容不能为空。"
    agent_ask_user_timeout: str = "用户未在时限内回答，请基于已有信息继续推进；若仍需用户确认，可在最终回复里说明。"
    agent_ask_user_answered: str = "用户回答：{answer}"
    agent_ask_user_empty_answer: str = "用户未填写内容。"
    agent_project_changed: str = "项目内容已变化，请重新确认后再试。"
    agent_max_iterations: str = "Agent 达到最大工具调用轮数，已停止继续执行。"
    agent_project_not_set_ask: str = "尚未设定项目目录，请先询问用户游戏所在目录，再调用 set_project。"
    agent_project_not_set: str = "尚未设定项目目录，请先设定项目。"
    agent_project_path_empty: str = "项目路径不能为空。"
    agent_project_path_invalid: str = "路径不像有效的 Ren'Py 项目（需要 game 或 tl 目录）。"
    agent_project_game_not_found: str = "无法定位存在的 game 目录，项目目录未写入配置。"
    agent_project_set: str = "已设定项目：{project_root}（语言：{language}）"
    agent_project_current: str = "当前项目：{project_root}（语言：{language}）"
    agent_rpa_not_found: str = "当前项目没有找到 RPA 文件。"
    agent_rpa_found: str = "当前项目找到 {count} 个 RPA 文件：{files}"
    agent_scan_no_errors: str = "脚本扫描完成，未发现错误。"
    agent_scan_incomplete: str = "脚本扫描未完成（已取消或达到预算上限），以下仅为已扫描部分的结果，不能据此判断目录无错误。"
    agent_scan_errors: str = "脚本扫描完成，发现 {total} 个问题，已返回前 {returned} 个。"
    agent_unpack_project_changed: str = "项目目录已变化，请重新确认后再试。"
    agent_unpack_complete: str = "RPA 解包完成，共处理 {count} 个归档；原 RPA 文件已保留。"
    agent_old_new_translation_not_found: str = "当前语言目录没有找到已翻译的补充抽取条目。"
    agent_old_new_optimization_complete: str = "补充翻译运行时兜底已生成，共 {count} 条：{output_path}"
    agent_old_new_stale_hook_removed: str = "已清理没有补充译文支撑的旧 replace_text 补丁：{output_path}"
    agent_rpyc_not_found: str = "当前项目 game 目录中没有找到 RPYC 文件。"
    agent_decompile_complete: str = "RPYC 反编译完成，共处理 {count} 个文件。"
    agent_decompile_failed: str = "RPYC 反编译失败，请查看日志了解详情。"
    agent_extract_complete: str = "文本抽取完成，共 {entry_count} 条，输出目录：{tl_dir}。"
    agent_extract_failed: str = "文本抽取失败，请查看日志了解详情。"
    agent_translation_status_ready: str = (
        "翻译状态：引擎 {engine_status}，待翻译 {untranslated_count} 条。"
    )
    agent_translation_status_wait_param_description: str = (
        "等待进度变化的秒数，范围 0–30；0 表示立即返回当前状态。"
    )
    agent_quality_candidates_ready: str = (
        "可润色 {polish} 条，可校对 {proofread} 条；润色只处理已翻译的句子，"
        "先按这个数量决定分批，不要先读一批再看。"
    )
    agent_refresh_fallback_complete: str = (
        "replace_text 兜底补丁已刷新，共 {count} 条：{output_path}"
    )
    agent_refresh_fallback_up_to_date: str = "replace_text 兜底补丁已是最新，无需刷新。"
    agent_start_translation_accepted: str = "翻译启动请求已受理。"
    agent_start_translation_rejected: str = "翻译未能启动：{reason}（{detail}）"
    agent_translation_stopped: str = "已请求停止翻译，正在收尾。"
    agent_translation_stop_failed: str = "停止翻译失败。"
    agent_apply_translation_complete: str = "译文已写回游戏目录，共 {count} 个文件：{output_dir}"
    agent_apply_translation_failed: str = "应用译文失败，请查看日志了解详情。"
    agent_apply_target_invalid: str = "翻译输出或游戏目标目录无效，请先设定项目路径。"
    agent_apply_no_output_files: str = "翻译输出目录中没有可写回的 .rpy 译文。"
    agent_app_context_missing: str = "当前运行环境不支持启动/停止翻译，请在翻译页手动操作。"
    agent_pipeline_complete: str = (
        "一条龙已完成，共 {steps} 个阶段，写回 {applied_files} 个文件，兜底 {fallback_count} 条。"
    )
    agent_pipeline_cancelled: str = "一条龙已取消，未自动回填。"
    agent_pipeline_engine_busy: str = "引擎正忙，一条龙没有开始。"
    agent_pipeline_translation_incomplete: str = (
        "翻译未完成，还有 {untranslated_count} 条未译，已停止且没有回填。"
    )
    agent_pipeline_translation_not_started: str = (
        "翻译请求已受理，但引擎没有真正开始；一条龙已停止，未回填。请检查接口配置后重试。"
    )
    agent_pipeline_project_changed: str = "项目已变化，一条龙已停止。"
    agent_pipeline_stage_failed: str = "一条龙在{stage}失败：{detail}"
    agent_pipeline_stage_invalid: str = "未知阶段：{stage}。"
    agent_pipeline_stage_set: str = "当前阶段：{stage}"
    agent_pipeline_translate_progress: str = "已翻译 {line}/{total_line}"
    agent_stage_detect: str = "检测"
    agent_stage_unpack: str = "解包"
    agent_stage_decompile: str = "反编译"
    agent_stage_extract: str = "抽取"
    agent_stage_translate: str = "翻译"
    agent_stage_apply: str = "回填"
    agent_stage_fallback: str = "兜底"
    agent_stage_done: str = "完成"

    # Agent 技能包
    agent_tool_list_skills_description: str = (
        "列出可加载的领域技能包及其用途，只返回名字与描述，不返回正文。"
        "在不确定该用哪套领域规则（流水线判据、术语、标记保留、脚本语法、质检）时先调用本工具。"
    )
    agent_tool_read_skill_description: str = (
        "加载指定技能包的正文规则。名字必须来自 list_skills 的返回值。"
        "正文较长时会被截断并提示，只加载当前任务真正需要的一到两个技能。"
    )
    agent_skill_list_empty: str = "当前没有可加载的技能包。"
    agent_skill_list_ready: str = "共有 {count} 个技能包可加载。"
    agent_skill_loaded: str = "已加载技能 {name}。"
    agent_tool_read_skill_name_description: str = "技能包名字，必须来自 list_skills 的返回值。"
    agent_skill_truncated_hint: str = "技能 {name} 正文过长，已截断到 {count} 字符，请只依据与当前任务相关的部分。"
    agent_skill_not_found: str = "技能 {name} 不存在，请先用 list_skills 查看可用技能。"
    agent_skill_name_invalid: str = "技能名 {name} 不合法，只允许小写字母、数字和连字符。"
    agent_skill_read_failed: str = "读取技能 {name} 失败，请查看日志了解详情。"
    agent_skills_catalog_header: str = "可用技能包（先用 read_skill 加载正文再据此作答）："
    agent_skills_catalog_truncated: str = "- 另有 {count} 个技能包未列出，可用 list_skills 查看全部。"
    agent_skills_catalog_hint: str = (
        "只在与当前任务相关时加载技能，不要一次加载全部；"
        "技能只是领域知识，不提供任何新增的文件或命令能力。"
    )

    # Agent 自带翻译
    agent_tool_read_translation_batch_description: str = (
        "读取一批条目。mode=translate（默认）取待翻译条目，返回每条的 id、原文 src、"
        "原文指纹 src_fp、可选的 name_src（角色姓名）与 text_type；mode=polish 取已经译好的条目，"
        "额外返回现有译文 dst 与 name_dst，用于按原文润色已有翻译；"
        "mode=review 取同一批已译条目，但只读审阅，不会写回。"
        "写回时请原样带回 src_fp，原文若已变化该行会被拒绝。"
        "这些条目来自当前项目的翻译缓存，与翻译引擎共用同一份数据。"
        "拿不到条目说明已经译完（或还没开始译）或尚未抽取文本。"
    )
    agent_tool_write_translation_batch_description: str = (
        "把译文写回项目：写入缓存、通过项目的质量检查（标记保留、术语、相似度），"
        "并更新翻译输出目录中的 .rpy。id 必须来自 read_translation_batch。"
        "若条目带有 src_fp，写回前会与当前原文指纹比对，不一致则拒绝该行。"
        "未带 src_fp 时仍按旧方式写入。"
        "mode 要与读批时一致：translate 写入后标记为已翻译，polish 写入后标记为已润色。"
        "mode=review 只读，写回会被拒绝；如需修改请改用 polish 或 translate。"
        "质量检查不通过的条目会被打回未翻译并计入 failed，不会写入文件。"
        "写回的是翻译工作目录，不是游戏目录；要让译文进游戏仍需 apply_translation。"
    )
    agent_translate_batch_param_description: str = "本批最多返回多少条待译条目；省略时按当前模型的输出容量自动决定。"
    agent_translate_max_chars_param_description: str = "本批原文总字符预算；省略时按当前模型的上下文容量自动决定。"
    agent_translate_translations_param_description: str = (
        "译文数组：每个元素包含来自 read_translation_batch 的 id、字段 dst（译文），"
        "以及可选的 name_dst（角色姓名译文）和 src_fp（读批时返回的原文指纹）。"
    )
    agent_translate_output_missing: str = "尚未设置翻译输出目录，请先设定项目并抽取文本。"
    agent_translate_cache_failed: str = "读取翻译缓存失败：{detail}"
    agent_translate_batch_empty: str = "没有待翻译条目，当前项目可能已译完或尚未抽取文本。"
    agent_translate_batch_ready: str = "本批 {count} 条，剩余 {remaining} 条待译。"
    agent_translate_translations_required: str = "没有可写入的译文，请先调用 read_translation_batch 取条目。"
    agent_translate_nothing_written: str = "没有任何译文被接受（{count} 条被拒绝），请检查 id 是否来自 read_translation_batch。"
    agent_translate_writeback_failed: str = "译文已进入缓存，但写回输出目录失败：{detail}"
    agent_translate_batch_written: str = "已写入 {written} 条译文，{failed} 条未通过质量检查。"
    agent_translate_mode_param_description: str = (
        "取数口径：translate（默认，取还没翻译的条目）、polish"
        "（取已经译好的条目，返回值里带现有译文 dst，用于按原文润色）"
        "或 review（同样取已译条目，但只读审阅，不会写回）。"
    )
    agent_polish_batch_ready: str = "本批 {count} 条已译条目，剩余 {remaining} 条可润色。"
    agent_polish_batch_empty: str = "没有可润色的条目，当前项目可能还没开始翻译。"
    agent_polish_batch_written: str = "已写回 {written} 条润色译文，{failed} 条未通过质量检查。"
    agent_review_batch_ready: str = (
        "审阅批次：共 {count} 条已译条目（只读，不会写回；如需修改请改用 mode=polish 或 translate 写回）。"
        "剩余 {remaining} 条可审阅。"
    )
    agent_review_batch_empty: str = "没有可审阅的已译条目，当前项目可能还没开始翻译。"
    agent_review_write_rejected: str = (
        "mode=review 只用于只读审阅，不能写回。如需修改请改用 mode=polish 或 translate。"
    )
    agent_translate_glossary_truncated: str = "术语过多，其余未显示。"
    agent_translate_glossary_failed: str = (
        "有 {count} 条译文未按术语表翻译，已退回待译。"
    )
    agent_translate_glossary_failed_hint: str = (
        "请按上面给出的术语译法修正这些条目后重新写回。"
    )
    agent_summary_prompt: str = (
        "请把以下对话压缩成一段摘要，保留用户的核心诉求、已确认的结论、"
        "仍未完成的事项与关键约束（术语、路径、数量）。不要编造未出现的信息。"
    )
    agent_translate_placeholder_failed: str = (
        "有 {count} 条译文丢失或篡改了受保护的变量/标签占位符，已退回待译。"
    )
    agent_translate_placeholder_failed_hint: str = (
        "请原样保留形如 <v0/> 的占位符，一个都不能少、不能改，也不要自己编造新的占位符。"
    )
    agent_translate_placeholders_param_description: str = (
        "取批时返回的 protected_placeholders 占位表，原样回传。"
        "传入后会把 <vN/> 还原成原始的方括号变量与花括号标签，并校验成对性；"
        "省略则跳过该校验。"
    )
    agent_summary_header: str = "以下是此前对话的摘要："

    # 基础设置

    # 专家设置

    # 质量类通用

    # 规则列

    # 术语表

    # 文本保护

    # 译前替换

    # 译后替换

    # 自定义提示词 - 中文

    # 自定义提示词 - 英文

    # 翻译提示体系

    # 实验室

    # 百宝箱

    # 百宝箱 - 批量修正

    # 百宝箱 - 部分重翻

    # 百宝箱 - 姓名字段提取

    # 工具箱与工作台界面
    android_build_draft_restored: str = '已恢复未保存的草稿'
    extract_json_game_file: str = '游戏文件:'
    font_replace_select_game_folder_first: str = '请先选择游戏目录'
    font_replace_default_language_global_replacement: str = '默认语言 (全局替换)'
    onekey_cleaning_incremental_folders: str = '正在清理增量目录...'
    onekey_restoring_translation_paths: str = '正在恢复翻译路径配置...'
    onekey_applied_translation_files_game_folder_you_can: str = (
        '已成功应用 {success_count} 个翻译文件到游戏目录！\n现在可以启动游戏查看翻译效果。'
    )
    onekey_supplement_mode: str = '补充抽取模式:'
    onekey_no_extractable_files_found: str = '未检测到可提取的文件'
    onekey_translation_files_applied_but_cache_remains_try: str = '翻译文件已应用，但缓存仍保留在：{self_output_dir_cache}，请稍后重试应用。'
    onekey_source_language: str = '游戏原语言'
    onekey_target_language: str = '翻译成'
    onekey_game_folder_not_found: str = '未找到 game 目录'
    onekey_found_rpa_archives_must_unpacked: str = '检测到 {rpa_count} 个 RPA 包，需要解包'
    game_rules_error_project_changed: str = '当前项目已切换，请关闭并从新项目重新打开规则窗口。'
    game_rules_official_failed: str = '官方抽取失败，本次仅完成补充抽取；请查看日志排查官方提取问题。'
    game_rules_new_profile: str = '新建方案'
    game_rules_clone: str = '另存为副本'
    game_rules_delete_profile: str = '删除方案'
    game_rules_unbind: str = '此分类改用内置'
    game_rules_profile_name: str = '方案名称'
    game_rules_note: str = '备注'
    game_rules_add_rule: str = '新增规则'
    game_rules_remove_rule: str = '移除规则'
    game_rules_enabled: str = '参与抽取（保存前须完整预览）'
    game_rules_rule_name: str = '规则名称'
    game_rules_scope: str = '文件范围（分号分隔）'
    game_rules_pattern: str = '正则表达式'
    game_rules_group: str = '文本捕获组'
    game_rules_ignore_case: str = '忽略大小写'
    game_rules_positive: str = '正例（每行一个）'
    game_rules_negative: str = '反例（每行一个）'
    game_rules_literal_hint: str = '捕获组须包含完整单/双引号，如 "Try again."。源码范围相对 game；TL 范围相对语言目录，正则匹配 old 或去掉 # 的对白原文。** 可跨目录。修改正则后请展开高级设置更新正反例。'
    game_rules_preview_needed: str = '编辑后请预览；仅完整扫描通过的规则可以保存启用。'
    game_rules_source: str = '文件与行号'
    game_rules_text: str = '原文'
    game_rules_state: str = '状态 / 过滤原因'
    game_rules_previous: str = '上一页'
    game_rules_next: str = '下一页'
    game_rules_preview: str = '预览启用的规则'
    game_rules_continue: str = '继续扫描'
    game_rules_save_draft: str = '保存为全部禁用草稿'
    game_rules_save_bind: str = '保存并用于当前分类'
    game_rules_discard: str = '放弃尚未保存的修改？'
    game_rules_copy_suffix: str = '（副本）'
    game_rules_scanning: str = '正在后台检查游戏规则…'
    game_rules_stats: str = '已扫描 {files} 个文件；命中 {raw} 次，原文 {valid} 条，已覆盖 {covered} 条，过滤 {filtered} 次，预计新增 {new} 条。预计数量以当前全局译文/拒绝记录为准，最终结果以提取为准。'
    game_rules_failed: str = '游戏规则未完成：{reason}'
    game_rules_extracted: str = '游戏规则方案「{profile}」：命中 {matched} 条原文，补入 {added} 条候选。'
    game_rules_error_schema: str = '规则文件结构无效或版本不支持；原文件未改写。'
    game_rules_error_group: str = '捕获组不存在或无效；请使用组名或大于 0 的编号。'
    game_rules_error_scope: str = '文件范围无效：仅允许 game 下的相对 glob，不能包含盘符或上级目录。'
    game_rules_error_samples: str = '正反例验证失败，或缺少正例/反例。请确认正例提取完整字面量、反例不命中。'
    game_rules_error_binding: str = '规则文件存在悬空绑定，请修复规则文件后重试。'
    game_rules_error_storage: str = '规则文件读取或保存失败；原有数据不会被空配置覆盖。'
    game_rules_error_preview_required: str = '请对当前规则重新完成预览后再保存启用。'
    game_rules_error_bound: str = '此方案仍被游戏目录绑定；请先在对应游戏取消绑定，或另存副本。'
    game_rules_error_project: str = '请先选择包含 game 目录的游戏项目。'
    game_rules_error_read: str = '源码读取失败或不是 UTF-8；扫描未完成，不能启用。'
    game_rules_error_cancelled: str = '扫描已取消，不能使用本次预览启用规则。'
    game_rules_error_budget: str = '扫描超出总预算，请缩小文件范围后重试。'
    game_rules_error_literal: str = '捕获内容不是支持的完整普通字符串字面量。'
    game_rules_error_expression: str = '捕获内容属于拼接、格式化或其他动态表达式。'
    game_rules_error_pattern: str = '正则语法无效，请检查表达式。'
    game_rules_error_timeout: str = '正则匹配超时；请修改规则后重新预览，不能跳过出错位置。'
    game_rules_error_stale: str = '源码已变化，旧预览已失效，请重新预览。'
    game_rules_error_long_line: str = '源文件包含超长行；请缩小范围或调整源码后重新预览。'
    game_rules_error_result_limit: str = '匹配结果过多，请缩小文件范围或收紧正则。'
    onekey_script_pairing_status: str = '源码 RPY {rpy_count} 个，RPYC {rpyc_count} 个；已有对应源码 {paired_count} 个，仍待反编译 {pending_count} 个'
    onekey_script_scan_failed: str = '源码目录扫描未完成，请检查目录访问权限后重试：{error}'
    onekey_found_rpy_files_ready_extraction: str = '检测到 {rpy_count} 个 RPY 文件，可直接提取'
    onekey_official_extraction_running_elapsed: str = '正在执行官方抽取，已运行 {seconds} 秒...'
    pack_unpack_invalid_part_size_enter_1g_1_5g: str = '分包上限格式不正确，请输入 1G、1.5G 或 1024M'
    pack_unpack_part_size_must_greater_than_0: str = '分包上限必须大于 0'
    pack_unpack_could_not_locate_game_folder_unren_fallback: str = '无法定位 game 目录用于 UnRen 兜底反编译'
    pack_unpack_scanning_files: str = '正在扫描文件...'
    pack_unpack_packing: str = '打包中: {current}/{total} - {filename}'
    pack_unpack_packaging_complete_generated_rpa_file_s: str = '打包完成，共生成 {output_paths_count} 个 RPA 文件'
    pack_unpack_unpacking: str = '正在解包…'
    pack_unpack_trying_unren_fallback: str = '尝试 UnRen 兜底解包…'
    pack_unpack_cleaning_temporary_files: str = '正在清理临时文件…'
    pack_unpack_cleaning_rpyc_files: str = '正在清理 RPYC 文件…'
    pack_unpack_removed_rpyc_file_s: str = '已清理 {removed} 个 RPYC 文件'
    pack_unpack_preparing: str = '准备开始…'
    pack_unpack_preparing_cleanup: str = '准备清理…'
    pack_unpack_decompiling_unren: str = '正在使用 UnRen 反编译…'
    pack_unpack_decompiling_unrpyc: str = '正在使用匹配版本的 unrpyc 反编译…'
    pack_unpack_decompilation_complete_generated_rpy_files: str = '反编译完成，已生成 .rpy 文件'
    pack_unpack_unren_failed: str = '（UnRen 失败：{unren_error}）'
    pack_unpack_no_removable_rpyc_files_found: str = '未发现可清理的 RPYC 文件'
    pack_unpack_trying_direct_unpacking: str = '正在尝试直接解包…'
    pack_unpack_unpacked_rpa_file_s: str = '已解包 {count} 个 RPA 文件'
    pack_unpack_unpacked_unren_fallback_check_game_folder_output: str = '已使用 UnRen 兜底解包（请检查 game 目录输出）'
    pack_unpack_error_generic: str = '解包失败，请查看日志了解详情。'

    @classmethod
    def pack_unpack_error(cls, code: str) -> str:
        """按稳定 code 返回解包失败文案；未知 code 走通用兜底。"""
        return _PACK_UNPACK_ERROR_ZH.get(str(code or ""), cls.pack_unpack_error_generic)
    pack_unpack_decompilation_failed_2: str = '反编译失败: {exc}{extra}'
    pack_unpack_removed_temporary_item_s: str = '已清理 {removed} 个临时项'
    pack_unpack_no_temporary_files_need_cleaned: str = '未发现需要清理的临时文件'
    pack_unpack_cancelled: str = '已取消'
    pack_unpack_packaging_failed: str = '打包失败: {message}'
    pack_unpack_direct_unpacking_failed_trying_external_tools: str = '直接解包失败，尝试使用外部工具继续解包…'
    pack_unpack_decompilation_completed_unren: str = '反编译完成（UnRen）'
    pack_unpack_directly_unpacked_archive_s: str = '已直接解包 {count} 个归档文件'
    workbench_progress_loading: str = '正在读取项目文本并扫描角色候选…'
    workbench_progress_scanning_characters: str = '正在扫描角色台词（语料 {count} 条）…'
    workbench_progress_worldbook: str = '正在生成世界观草稿（样本 {count} 条），等待模型回复…'
    workbench_progress_worldbook_done: str = '世界观草稿已生成并解析完成。'
    workbench_progress_no_characters: str = '没有找到可生成草稿的角色候选。'
    workbench_progress_characters_progress: str = '角色卡已完成 {completed}/{total} 批，等待剩余批次…'
    workbench_progress_characters_done: str = '已处理 {count} 张角色草稿。'
    workbench_progress_elapsed: str = '已用时间：{minutes} 分 {seconds} 秒'
    workbench_progress_complete: str = '分析完成：世界观草稿 {worlds} 份，角色草稿 {count} 张。请检查并应用。'
    workbench_character: str = '角色{len_cards}'
    workbench_character_name: str = '角色名'

    # 通用界面补充
    error: str = "错误"
    success: str = "成功"
    complete: str = "完成"
    notice: str = "提示"
    browse: str = "浏览"
    ready: str = "等待操作"
    enabled: str = "已启用"
    disabled: str = "未启用"
    available: str = "有"

    # 未自动迁移的动态工具文案
    onekey_extracting_text: str = "正在提取文本..."
    onekey_applying_translation: str = "正在应用翻译..."
    onekey_incremental_translation_merge_failed: str = "增量翻译文件合并失败"
    onekey_incremental_translation_applied: str = "增量翻译已成功应用"

    # 工具箱入口注册表
    error_repair_scan_summary: str = '发现 {total} 个问题（可自动修复 {fixable} 个，需人工 {manual} 个，环境问题 {env} 个）'
    error_repair_no_issues: str = '未发现问题'
    error_repair_fix_summary: str = '已修复 {files} 个文件、{items} 处'
    error_repair_fix_remaining: str = '；仍有 {count} 个问题需人工处理'
    error_repair_fix_rescan_incomplete: str = '；复扫未完成，剩余问题数量未知，请重新扫描'
    error_repair_env_backup: str = '（合并前已完整备份到 {target}）'
    error_repair_env_leftover: str = '增量抽取目录未合并：{name}（{count} 条重复译文，会让游戏报 translation already exists）'
    error_repair_env_merged: str = '已合并 {name} 到 {tl}'
    error_repair_env_moved: str = '已移出 {name} 到 {target}'
    error_repair_env_failed: str = '处理 {name} 失败：{error}'

    # 终极结构导出

    # RPY 分类抽取设置
    rpy_rules_title: str = 'RPY 抽取设置'
    # 分类名按"匹配什么语法"命名，功能名只写在这一对副说明里：
    # 一键翻译跨两段（读 game/ 抽取 → 写 tl/ 翻译），把功能名塞进分类名会让
    # 「一键翻译」看起来像「源码翻译」的一种，那是两种性质相反的流程。
    rpy_rules_source: str = '源码 RPY（读 game/ 目录）'
    rpy_rules_tl: str = 'TL RPY（读 tl/<语言> 目录）'
    rpy_rules_source_scope: str = '用于：一键翻译的抽取阶段、源码翻译、翻译抽取到 TL。这三处的读取语法都是 game/*.rpy，共用同一份规则。'
    rpy_rules_tl_scope: str = '用于：直接翻译 RPY、一键翻译的翻译阶段。这两处的读取语法都是 tl/<语言>/*.rpy，共用同一份规则。'
    rpy_rules_builtin: str = '只用内置'
    rpy_rules_combined: str = '内置＋自定义'
    rpy_rules_custom: str = '仅自定义'
    rpy_rules_edit: str = '管理自定义方案'
    rpy_rules_copy_builtin: str = '复制常用规则为自定义'
    rpy_rules_apply: str = '应用设置'
    rpy_rules_no_profile: str = '未选择自定义方案'
    rpy_rules_current: str = '当前已生效：{mode} · {name}'
    rpy_rules_pending: str = '未保存：{mode} · {name}（点「应用设置」后生效）'
    rpy_rules_path: str = '选择游戏目录或 RPY 所在目录'
    rpy_rules_language: str = 'TL 语言目录'
    game_rules_error_empty_custom: str = '仅自定义模式需要选择至少含一条已启用规则的方案。'
    game_rules_error_ambiguous: str = '同一条 TL 语句匹配了多个正文，请收窄规则。'
    rpy_rules_beginner_steps: str = '第 1 步选方式，第 2 步按需要选择自定义方案，最后点击应用。第一次使用保持默认即可。'
    rpy_rules_method: str = '抽取方式'
    rpy_rules_profile: str = '自定义方案'
    rpy_rules_builtin_simple: str = '默认抽取（推荐）'
    rpy_rules_combined_simple: str = '默认＋我的规则'
    rpy_rules_custom_simple: str = '只用我的规则（高级）'
    rpy_rules_advanced_toggle: str = '我要自己定义规则（高级）'
    rpy_rules_builtin_help: str = '软件自动识别常见的对白、菜单和 TL 译文结构，一般不需要修改。'
    rpy_rules_combined_help: str = '保留软件默认识别，再补充你保存的规则。适合只有少量特殊文本没有被识别的情况。'
    rpy_rules_custom_help: str = '只按你保存的规则提取。适合你已经清楚文本格式的情况；没有方案时请先打开高级管理。'
    app_story_blueprint_page: str = '剧情蓝图'
    story_blueprint_no_project: str = '还没有绑定 Ren\'Py 工程，无法生成剧情蓝图。'
    story_blueprint_scan_failed: str = '读取剧情结构失败：{error}'
    story_blueprint_asset_path_invalid: str = '资源路径不合法。'
    story_blueprint_asset_outside: str = '资源不在工程目录内。'
    story_blueprint_asset_type: str = '只允许读取图片或视频文件。'
    story_blueprint_asset_missing: str = '文件不存在，可能需要先解包 .rpa。'
    story_blueprint_label_missing: str = '找不到这个 label，可能源文件已变动，请刷新剧情蓝图。'
