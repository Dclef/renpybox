import copy
import dataclasses
import json
import os
import re
import threading
from typing import Any
from typing import ClassVar
from typing import Optional
from base.compat import Self

from base.BaseLanguage import BaseLanguage
from base.LogManager import LogManager
from base.AppPaths import get_app_paths
from base.PathHelper import get_resource_path
from module.File.AtomicWrite import atomic_write_text
from base.EventTelemetry import record_latency
from module.Localizer.Localizer import Localizer

# 表外整数字段中「负值一定非法」的命名模式：计数、并发、超时、行数、
# 长度、上限、预算、token 数与轮次。字段名是 snake_case 小写，模式同步小写。
_NEGATIVE_INT_SETTING_PATTERN = re.compile(
    r"(?:count|concurrency|workers?|timeout|seconds?|lines?|length|limit|"
    r"budget|tokens?|rounds?|items?|max|min)"
)

@dataclasses.dataclass
class Config():

    CURRENT_CONFIG_VERSION: ClassVar[int] = 2
    PROJECT_SCOPED_WORKBENCH_DEFAULTS: ClassVar[dict[str, Any]] = {
        "renpy_workbench_worldbook_enable": False,
        "renpy_workbench_worldbook_data": {},
        "renpy_workbench_character_cards_enable": False,
        "renpy_workbench_character_cards": [],
        "renpy_workbench_generated_worldbook_draft": {},
        "renpy_workbench_generated_character_drafts": [],
    }

    PROMPT_MODE_COMMON: ClassVar[str] = "COMMON"
    PROMPT_MODE_COT: ClassVar[str] = "COT"
    PROMPT_MODE_THINK: ClassVar[str] = "THINK"
    PROMPT_MODE_LOCAL: ClassVar[str] = "LOCAL"
    PROMPT_MODE_CUSTOM: ClassVar[str] = "CUSTOM"

    STYLE_NONE: ClassVar[str] = "NONE"
    STYLE_LITERARY: ClassVar[str] = "LITERARY"
    STYLE_CLASSICAL: ClassVar[str] = "CLASSICAL"
    STYLE_R18: ClassVar[str] = "R18"
    STYLE_CUSTOM: ClassVar[str] = "CUSTOM"

    OUTPUT_PROTOCOL_STRUCTURED: ClassVar[str] = "STRUCTURED"
    OUTPUT_PROTOCOL_JSONLINE: ClassVar[str] = "JSONLINE"
    OUTPUT_PROTOCOL_SINGLE_TEXT: ClassVar[str] = "SINGLE_TEXT"

    PROMPT_MODES: ClassVar[frozenset[str]] = frozenset({
        PROMPT_MODE_COMMON,
        PROMPT_MODE_COT,
        PROMPT_MODE_THINK,
        PROMPT_MODE_LOCAL,
        PROMPT_MODE_CUSTOM,
    })
    STYLE_IDS: ClassVar[frozenset[str]] = frozenset({
        STYLE_NONE,
        STYLE_LITERARY,
        STYLE_CLASSICAL,
        STYLE_R18,
        STYLE_CUSTOM,
    })
    OUTPUT_PROTOCOLS: ClassVar[frozenset[str]] = frozenset({
        OUTPUT_PROTOCOL_STRUCTURED,
        OUTPUT_PROTOCOL_JSONLINE,
        OUTPUT_PROTOCOL_SINGLE_TEXT,
    })

    DEFAULT_ASSET_PROMPT_TOKEN_BUDGET: ClassVar[int] = 2048
    DEFAULT_ASSET_PROMPT_MAX_ITEMS: ClassVar[int] = 64
    # Qt5 的数值输入全部是 QSpinBox，上限统一 9999999；0 表示关闭/自动
    # （asset_prompt_* 下限是 1）。API 写入必须遵守同一范围。
    SETTING_VALUE_MAX: ClassVar[int] = 9999999
    # 字段 → (下限, 上限)。表内一律显式给出下限；表外兜底见
    # ``integer_setting_bounds``（命中命名模式时下限为 0）。
    # 未声明且未命中模式的整数不下发范围限制（例如 activate_platform 允许 -1）。
    INTEGER_SETTING_BOUNDS: ClassVar[dict[str, tuple[int, int]]] = {
        # BasicSettingsPage（QSpinBox setRange(0, 9999999)）
        "token_threshold": (0, SETTING_VALUE_MAX),
        "max_batch_source_tokens": (0, SETTING_VALUE_MAX),
        "max_output_tokens": (0, SETTING_VALUE_MAX),
        "max_workers": (0, SETTING_VALUE_MAX),
        "rpm_threshold": (0, SETTING_VALUE_MAX),
        "request_timeout": (0, SETTING_VALUE_MAX),
        "max_round": (0, SETTING_VALUE_MAX),
        # ExpertSettingsPage
        "preceding_lines_threshold": (0, SETTING_VALUE_MAX),
        # QSpinBox setRange(1, 9999999)：0 会让资产批次预算失效
        "asset_prompt_token_budget": (1, SETTING_VALUE_MAX),
        "asset_prompt_max_items": (1, SETTING_VALUE_MAX),
        # 无显式 UI 范围但有下限的计数/长度（缩进/行宽不允许负数）
        "startup_sound_volume": (0, 100),
        "renpy_format_indent": (0, SETTING_VALUE_MAX),
        "renpy_format_line_width": (0, SETTING_VALUE_MAX),
        "llm_trace_log_think_chars": (0, SETTING_VALUE_MAX),
        "llm_trace_think_bytes": (1, SETTING_VALUE_MAX),
        "llm_trace_chunk_preview_bytes": (1, SETTING_VALUE_MAX),
        "llm_trace_response_bytes": (1, SETTING_VALUE_MAX),
        "llm_trace_translate_preview_bytes": (1, SETTING_VALUE_MAX),
        "llm_trace_save_full_keep_days": (0, SETTING_VALUE_MAX),
        "agent_ask_user_timeout": (1, SETTING_VALUE_MAX),
    }

    # Qt5 在设备像素比小于 1 时会错误绘制 QWidget 后备缓冲，因此只提供放大比例。
    UI_SCALE_FACTORS: ClassVar[dict[str, str]] = {
        "125%": "1.25",
        "150%": "1.50",
        "175%": "1.75",
        "200%": "2.00",
    }

    # 主题枚举
    THEME_DARK = "DARK"
    THEME_LIGHT = "LIGHT"

    # Config schema
    config_version: int = CURRENT_CONFIG_VERSION

    # Application
    theme: str = THEME_LIGHT
    app_language: BaseLanguage.Enum = BaseLanguage.Enum.ZH
    startup_sound_enable: bool = False
    startup_sound_path: str = "resource/Ciallo.mp3"
    startup_sound_volume: int = 80
    cache_use_sqlite: bool = True
    last_seen_version: str = ""

    # PlatformPage
    activate_platform: int = 0
    # Agent 使用的独立 LLM 接口；-1 表示尚未设置，0 是有效接口 ID。
    agent_platform: int = -1
    # Agent 专用思考等级；不改动平台页面保存的翻译思考设置。
    agent_thinking_level: str = "OFF"
    # 用户在解包确认框勾选「不再询问」后，Agent 解包跳过确认对话框。
    # 服务端仍会核对确认上下文快照，项目变化时照样拒绝执行。
    agent_unpack_auto_confirm: bool = False
    # 开启后，所有 requires_confirmation 工具自动放行，不再弹确认卡。
    # ask_user 问答不受影响。默认关闭，保持现有确认流程。
    agent_full_access: bool = False
    # ask_user 等待用户回答的秒数；与工具确认超时相互独立。
    agent_ask_user_timeout: int = 300
    platforms: list[dict[str, Any]] = None

    # AppSettingsPage
    expert_mode: bool = False
    proxy_url: str = ""
    proxy_enable: bool = False
    # 更新下载镜像列表（每行一个前缀，按顺序尝试；留空表示只用默认内置镜像）。
    # 用户在设置页「更新镜像」里自行增删；主进程每次更新前重读 config.json。
    update_mirror_urls: list = None
    font_hinting: bool = True
    scale_factor: str = ""

    # BasicSettingsPage
    token_threshold: int = 20
    # 独立的每批原文 token 上限；0 表示不额外按原文 token 切分。
    max_batch_source_tokens: int = 0
    # 0 使用后端默认输出预算，不随任务行数或重试批次收缩。
    max_output_tokens: int = 0
    # 校对/润色的思考等级；不跟随平台里给人工翻译配的档位。
    # 润色是改写已有译文，把平台上的 MAX 档带进来会让每批 8 条也跑 1~3 分钟。
    quality_thinking_level: str = "OFF"
    # 默认使用固定并发；用户仍可手动设置 0，表示按接口槽位自动探测。
    max_workers: int = 16
    rpm_threshold: int = 0
    request_timeout: int = 60
    max_round: int = 16

    # ExpertSettingsPage
    preceding_lines_threshold: int = 0
    enable_preceding_on_local: bool = False
    single_line_translation_enable: bool = False
    clean_ruby: bool = True
    deduplication_in_trans: bool = True
    deduplication_in_bilingual: bool = True
    write_translated_name_fields_to_file: bool = True
    result_checker_retry_count_threshold: bool = False
    auto_process_prefix_suffix_preserved_text: bool = False
    sakura_jsonline_retry_enable: bool = True
    token_estimation_output_ratio: float = 1.2
    honorific_placeholder_bridge_enable: bool = True
    # 兼容 legacy 纯字符串与带备注的 {src, comment} 字典
    honorific_placeholder_titles: list[str | dict[str, str]] = dataclasses.field(default_factory = lambda: [
        "mr",
        "mrs",
        "ms",
        "miss",
        "dr",
        "doctor",
        "prof",
        "professor",
        "sir",
        "madam",
        "lady",
        "master",
    ])
    # ProjectPage
    # 默认原文语言改为英文，避免误将非日文项目设为日文
    source_language: BaseLanguage.Enum = BaseLanguage.Enum.EN
    target_language: BaseLanguage.Enum = BaseLanguage.Enum.ZH
    input_folder: str = dataclasses.field(
        default_factory = lambda: str(get_app_paths().input_path),
    )
    output_folder: str = dataclasses.field(
        default_factory = lambda: str(get_app_paths().output_path),
    )
    output_folder_open_on_finish: bool = False
    traditional_chinese_enable: bool = False
    # 工程文件绑定（单文件工程）：project_file_path 非空时，绑定输出目录的
    # 翻译缓存直接读写该 .rbox，不再落 <输出目录>/cache/ 副本。
    # project_file_output 是绑定作用域（导入时的输出目录）：只有该目录的缓存
    # 存取走 .rbox，增量 *_new / 源码 *_source_out 等其它作用域照旧用目录缓存。
    project_file_path: str = ""
    project_file_output: str = ""
    # 绑定工程时自动创建工程文件：绑定动作（/api/project/resolve 改变项目身份）
    # 成功后，若 project_file_path 为空，就在输出目录默认位置创建并绑定 .rbox；
    # 已有目录缓存时把现有内容迁移进文件（复用导入的备份+安装事务）。
    # 只发生在绑定动作里，不做后台迁移；创建失败不影响绑定本身。
    project_file_auto_create: bool = True

    # GlossaryPage
    glossary_enable: bool = True
    glossary_data: list[Any] = dataclasses.field(default_factory = list)
    glossary_auto_scan_cache: dict[str, float] = dataclasses.field(default_factory = dict)

    # TextPreservePage
    text_preserve_enable: bool = False
    text_preserve_data: list[Any] = dataclasses.field(default_factory = list)

    # PreTranslationReplacementPage
    pre_translation_replacement_enable: bool = True
    pre_translation_replacement_data: list[Any] = dataclasses.field(default_factory = list)

    # PostTranslationReplacementPage
    post_translation_replacement_enable: bool = True
    post_translation_replacement_data: list[Any] = dataclasses.field(default_factory = list)

    # Mixed language cleanup helpers
    mixed_language_cleanup_enable: bool = False
    mixed_language_replacements: dict[str, str] = dataclasses.field(default_factory = dict)
    mixed_language_sentence_overrides: dict[str, str] = dataclasses.field(default_factory = dict)

    # Translation pipeline
    translation_prompt_mode: str = PROMPT_MODE_COMMON
    translation_custom_prompts: dict[str, str] = dataclasses.field(default_factory = dict)
    # None means the current CUSTOM mode applies to every prompt language. A list
    # is only needed to preserve the independent legacy ZH/EN enable switches.
    translation_custom_prompt_enabled_languages: Optional[list[str]] = None
    translation_style_id: str = STYLE_NONE
    translation_custom_style: str = ""
    translation_output_protocol: str = OUTPUT_PROTOCOL_STRUCTURED
    asset_regex_enable: bool = False
    asset_prompt_token_budget: int = DEFAULT_ASSET_PROMPT_TOKEN_BUDGET
    asset_prompt_max_items: int = DEFAULT_ASSET_PROMPT_MAX_ITEMS

    # LaboratoryPage
    auto_glossary_enable: bool = False
    mtool_optimizer_enable: bool = False

    # RenpyProjectPage
    renpy_project_path: str = ""
    renpy_game_folder: str = ""
    renpy_tl_folder: str = ""
    extract_use_official: bool = True
    extract_use_custom: bool = True
    # 补充抽取模式：off=仅官方抽取（不跑补充抽取）；
    # precise=projz 式定向精准扫（默认，低误报）；
    # aggressive=旧宽扫描（任意引号+宽松英文行，覆盖广但易误抽）。
    extract_supplement_mode: str = "precise"
    extract_skip_hook_files: bool = True
    extract_export_excel: bool = False
    extract_split_names: bool = True
    renpy_extract_dialogs: bool = True
    renpy_extract_strings: bool = True
    renpy_extract_screens: bool = True
    renpy_backup_original: bool = True
    # 翻译完成后是否自动写回原文件（关闭后译文仅保留在缓存，需手动写回）
    auto_write_back: bool = True
    # 源码翻译：引擎读取 .rpy 源码
    renpy_source_translate: bool = False
    renpy_hook_translate: bool = False  # replace_text 补全模式
    # 运行 EXE 的运行时 HOOK 提取：默认增量补全（仅追加缺失项，保留已有翻译）
    renpy_hook_incremental: bool = True
    # 对首次未翻译的大写缩写再请求一次确认；关闭可避免额外消耗额度。
    renpy_verify_uppercase_candidates: bool = True
    renpy_auto_detect_encoding: bool = True
    renpy_default_encoding: str = "utf-8"
    # 兼容旧配置；strings 与编号块作用域不同，不能按原文互相去重。
    renpy_remove_string_duplicates: bool = False
    # strings 内重复 old 的处置方式：comment 保留审计记录，delete 兼容旧行为
    renpy_duplicate_string_action: str = "comment"
    # 过滤疑似被误提取的布尔表达式（例如 "foo == True"、"bar = false"），并备份到 tl/<lang>/_filtered_suspicious
    renpy_filter_suspicious_bool_expr: bool = True
    # 增量抽取时，把 old/new 中未翻译（new==old 或 new==""）的条目也纳入“待翻译新增包”。
    # 解决：tl 目录存在但某些文件没翻译过/只抽到占位时，增量抽取输出过少的问题。
    renpy_incremental_include_untranslated: bool = True
    # 增量抽取后自动合并并清理重复（把 tl/<lang>_new 合并回 tl/<lang>）
    renpy_incremental_auto_merge_cleanup: bool = True
    # 增量抽取默认原地合并：先对 tl/<lang> 打轻量快照，再把新增/未翻译条目直接安全并入 tl/<lang>，
    # 避免残留 tl/<lang>_new 目录；关闭时退回旧版独立 _new 目录行为。
    renpy_incremental_in_place: bool = True

    # LLM 调用追踪与日志观测：默认在 INFO 日志里输出思考过程前 2000 字（0 表示全量输出不截断）
    llm_trace_log_think_chars: int = 2000
    # 开启后把每条完成的 LLM 调用完整 JSON（chunk/messages、think、response、error）写入 log/llm/<YYYY-MM-DD>/<trace_id>.json
    llm_trace_save_full: bool = False
    # 内存中思考文本上限（UTF-8 字节）；默认 64KB。
    llm_trace_think_bytes: int = 64 * 1024
    # 请求预览上限（UTF-8 字节）；默认 32KB。
    llm_trace_chunk_preview_bytes: int = 32 * 1024
    # 内存中返回正文上限（UTF-8 字节）；默认 32KB。
    llm_trace_response_bytes: int = 32 * 1024
    # 翻译调用写入 trace 的输入预览上限（UTF-8 字节）；默认 8KB。
    llm_trace_translate_preview_bytes: int = 8 * 1024
    # llm_trace_save_full 落盘目录保留天数；0 表示不清理。
    llm_trace_save_full_keep_days: int = 7

    # 一键翻译选项
    onekey_inject_base_box: bool = False
    # 一键翻译完成后，是否自动执行 replace_text 补全漏翻
    onekey_auto_hook_supplement: bool = False
    # 抽取后顺手准备禁翻表：扫描 [variable] 抓进禁翻表。默认开着。
    # 注意：该字段今后只控制禁翻表，不再触发任何术语/人名抽取。
    onekey_prepare_lexicon: bool = True
    # 抽取后用 Agent 提取术语与人名候选。默认关闭：这一步会调用付费模型，
    # 旧配置里的 onekey_prepare_lexicon=True 不会被当成同意。
    onekey_prepare_glossary: bool = False

    # 角色 / 世界观工作台
    renpy_workbench_worldbook_enable: bool = False
    renpy_workbench_worldbook_data: dict[str, Any] = dataclasses.field(default_factory = dict)
    renpy_workbench_character_cards_enable: bool = False
    renpy_workbench_character_cards: list[dict[str, Any]] = dataclasses.field(default_factory = list)
    renpy_workbench_last_analysis_scope: str = "current"
    renpy_workbench_generated_worldbook_draft: dict[str, Any] = dataclasses.field(default_factory = dict)
    renpy_workbench_generated_character_drafts: list[dict[str, Any]] = dataclasses.field(default_factory = list)

    # AndroidBuildPage & Ren'Py Studio（创作工作台独立工程配置，与汉化项目完全隔离）
    renpy_sdk_path: str = ""
    studio_project_path: str = ""
    studio_recent_projects: list[str] = dataclasses.field(default_factory = list)
    android_app_name: str = ""
    android_package_name: str = ""
    android_version: str = ""
    android_archive_source_dir: str = ""
    android_shell_backup_enable: bool = True
    android_shell_remove_dirs: str = "images,image,audio,video,videos,movies,script"
    android_dname: str = ""
    android_update_always: bool = True
    android_update_icons: bool = True

    # RenpyToolboxPage
    renpy_font_replace_enable: bool = False
    renpy_font_original: str = ""
    renpy_font_target: str = ""
    renpy_format_indent: int = 4
    renpy_format_line_width: int = 80
    renpy_format_preserve_comments: bool = True
    renpy_error_check_syntax: bool = True
    renpy_error_check_indent: bool = True
    renpy_error_check_quotes: bool = True

    # 类属性
    # 用户配置（运行时生成，避免写回 resource 打包资源）
    # 用户配置固定到应用目录，避免从快捷方式、终端或其他工作目录启动时
    # 读写到不同的 ``./config.json``。
    CONFIG_PATH: ClassVar[str] = str(get_app_paths().config_path)
    CONFIG_LOCK: ClassVar[threading.Lock] = threading.Lock()
    # 工程文件绑定镜像 (project_file_path, project_file_output)：save/load 时
    # 刷新，供缓存路径解析直接读取。路径解析不能自己 Config.load()——翻译启动
    # 受理路径有「禁止重读全局配置」的硬约束（快照必须来自请求级候选）。
    BOUND_PROJECT_FILE: ClassVar[tuple[str, str]] = ("", "")
    # 安装/恢复目录缓存期间由调用方冻结绑定镜像：期间任何 Config().load()
    # （例如 CacheManager 构造时读 cache_use_sqlite）都不得改写它。
    BOUND_PROJECT_FILE_FROZEN: ClassVar[bool] = False

    @classmethod
    def migrate_dict(cls, raw: dict[str, Any] | None) -> dict[str, Any]:
        config = copy.deepcopy(raw) if isinstance(raw, dict) else {}
        version_value = config.get("config_version", 0)
        version = (
            version_value
            if isinstance(version_value, int)
            and not isinstance(version_value, bool)
            and version_value >= 0
            else 0
        )

        while version < cls.CURRENT_CONFIG_VERSION:
            if version == 0:
                cls._migrate_v0_to_v1(config)
            elif version == 1:
                cls._migrate_v1_to_v2(config)
            else:
                raise ValueError(f"Unsupported config migration version: {version}")

            version += 1
            config["config_version"] = version

        cls._apply_current_defaults(config)
        return config

    @classmethod
    def _migrate_v0_to_v1(cls, config: dict[str, Any]) -> None:
        prompts_value = config.get("translation_custom_prompts")
        prompts = dict(prompts_value) if isinstance(prompts_value, dict) else {}

        legacy_prompts = (
            (BaseLanguage.Enum.ZH.value, "custom_prompt_zh_data"),
            (BaseLanguage.Enum.EN.value, "custom_prompt_en_data"),
        )
        for language, legacy_key in legacy_prompts:
            legacy_value = config.get(legacy_key)
            if language not in prompts and isinstance(legacy_value, str):
                prompts[language] = legacy_value

        config["translation_custom_prompts"] = prompts
        enabled_languages = []
        if config.get("custom_prompt_zh_enable") is True:
            enabled_languages.append(BaseLanguage.Enum.ZH.value)
        if config.get("custom_prompt_en_enable") is True:
            enabled_languages.append(BaseLanguage.Enum.EN.value)
        if enabled_languages:
            config.setdefault(
                "translation_custom_prompt_enabled_languages",
                enabled_languages,
            )
        config.setdefault(
            "translation_prompt_mode",
            cls.PROMPT_MODE_CUSTOM
            if enabled_languages
            else cls.PROMPT_MODE_COMMON,
        )
        config.setdefault(
            "translation_output_protocol",
            cls.OUTPUT_PROTOCOL_STRUCTURED
            if config.get("structured_output_enable", True) is True
            else cls.OUTPUT_PROTOCOL_JSONLINE,
        )

    @classmethod
    def _migrate_v1_to_v2(cls, config: dict[str, Any]) -> None:
        """把旧版的默认自动并发迁移为 16；用户以后仍可手动选 0。"""
        if "max_workers" not in config or config.get("max_workers") == 0:
            config["max_workers"] = 16

    @classmethod
    def _apply_current_defaults(cls, config: dict[str, Any]) -> None:
        config.setdefault("config_version", cls.CURRENT_CONFIG_VERSION)
        config.setdefault("translation_prompt_mode", cls.PROMPT_MODE_COMMON)
        config.setdefault("translation_custom_prompts", {})
        config.setdefault("translation_custom_prompt_enabled_languages", None)
        config.setdefault("translation_style_id", cls.STYLE_NONE)
        config.setdefault("translation_custom_style", "")
        config.setdefault("translation_output_protocol", cls.OUTPUT_PROTOCOL_STRUCTURED)
        config.setdefault("asset_regex_enable", False)
        config.setdefault("last_seen_version", "")
        config.setdefault("agent_platform", -1)
        config.setdefault("max_workers", 16)
        config.setdefault("max_batch_source_tokens", 0)
        config.setdefault("max_output_tokens", 0)

        for budget_key in ("max_batch_source_tokens", "max_output_tokens"):
            budget_value = config.get(budget_key)
            if (
                not isinstance(budget_value, int)
                or isinstance(budget_value, bool)
                or budget_value < 0
            ):
                config[budget_key] = 0

        if not isinstance(config.get("last_seen_version"), str):
            config["last_seen_version"] = ""

        # 已移除的缩放档位（如 50% / 75%）刷成自动，避免配置里留下无效值。
        if config.get("scale_factor") not in cls.UI_SCALE_FACTORS:
            config["scale_factor"] = ""

        config["translation_prompt_mode"] = cls._normalize_choice(
            config.get("translation_prompt_mode"),
            cls.PROMPT_MODES,
            cls.PROMPT_MODE_COMMON,
        )
        config["translation_style_id"] = cls._normalize_choice(
            config.get("translation_style_id"),
            cls.STYLE_IDS,
            cls.STYLE_NONE,
        )
        config["translation_output_protocol"] = cls._normalize_choice(
            config.get("translation_output_protocol"),
            cls.OUTPUT_PROTOCOLS,
            cls.OUTPUT_PROTOCOL_STRUCTURED,
        )

        prompts = config.get("translation_custom_prompts")
        if not isinstance(prompts, dict):
            config["translation_custom_prompts"] = {}

        scope = config.get("translation_custom_prompt_enabled_languages")
        if scope is not None:
            if not isinstance(scope, (list, tuple, set, frozenset)):
                scope = []
            allowed_languages = (
                BaseLanguage.Enum.ZH.value,
                BaseLanguage.Enum.EN.value,
            )
            config["translation_custom_prompt_enabled_languages"] = [
                language
                for language in allowed_languages
                if language in {
                    str(value).strip().upper()
                    for value in scope
                }
            ]

        token_budget = config.get("asset_prompt_token_budget")
        if (
            not isinstance(token_budget, int)
            or isinstance(token_budget, bool)
            or token_budget <= 0
        ):
            config["asset_prompt_token_budget"] = cls.DEFAULT_ASSET_PROMPT_TOKEN_BUDGET

        max_items = config.get("asset_prompt_max_items")
        if not isinstance(max_items, int) or isinstance(max_items, bool) or max_items <= 0:
            config["asset_prompt_max_items"] = cls.DEFAULT_ASSET_PROMPT_MAX_ITEMS

    @staticmethod
    def _normalize_choice(value: Any, allowed: frozenset[str], default: str) -> str:
        normalized = str(value).strip().upper() if isinstance(value, str) else ""
        return normalized if normalized in allowed else default

    @classmethod
    def integer_setting_bounds(cls, field: str) -> tuple[int, int] | None:
        """返回整数字段的合法范围；未声明范围的字段返回 ``None``。

        已声明范围以 ``INTEGER_SETTING_BOUNDS`` 为准；表外的计数/预算/超时/
        上限类字段（名字命中 ``count/concurrency/timeout/seconds/lines/
        length/limit/budget/tokens/rounds/items`` 等小写模式）默认下限 0。
        ``activate_platform`` / ``agent_platform`` 这类允许 -1 的索引字段不在
        模式内，仍按原行为放行。
        """
        declared = cls.INTEGER_SETTING_BOUNDS.get(field)
        if declared is not None:
            return declared
        if _NEGATIVE_INT_SETTING_PATTERN.search(field):
            return (0, cls.SETTING_VALUE_MAX)
        return None

    @classmethod
    def validate_integer_setting(cls, field: str, value: object) -> None:
        """校验整数设置：拒绝 bool/非 int，再按声明范围检查越界。"""
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{field} 期望整数")
        bounds = cls.integer_setting_bounds(field)
        if bounds is None:
            return
        minimum, maximum = bounds
        if value < minimum:
            raise ValueError(f"{field} 不能小于 {minimum}")
        if value > maximum:
            raise ValueError(f"{field} 不能大于 {maximum}")

    def is_custom_prompt_enabled_for(self, language: BaseLanguage.Enum | str) -> bool:
        if self.translation_prompt_mode != self.PROMPT_MODE_CUSTOM:
            return False
        scope = self.translation_custom_prompt_enabled_languages
        if scope is None:
            return True
        language_value = language.value if isinstance(language, BaseLanguage.Enum) else str(language)
        return language_value.strip().upper() in {
            str(value).strip().upper()
            for value in scope
        }

    @property
    def custom_prompt_zh_enable(self) -> bool:
        return self.is_custom_prompt_enabled_for(BaseLanguage.Enum.ZH)

    @custom_prompt_zh_enable.setter
    def custom_prompt_zh_enable(self, value: bool) -> None:
        self._set_legacy_custom_prompt_enabled(BaseLanguage.Enum.ZH, value)

    @property
    def custom_prompt_en_enable(self) -> bool:
        return self.is_custom_prompt_enabled_for(BaseLanguage.Enum.EN)

    @custom_prompt_en_enable.setter
    def custom_prompt_en_enable(self, value: bool) -> None:
        self._set_legacy_custom_prompt_enabled(BaseLanguage.Enum.EN, value)

    def _set_legacy_custom_prompt_enabled(
        self,
        language: BaseLanguage.Enum,
        value: bool,
    ) -> None:
        supported = {
            BaseLanguage.Enum.ZH.value,
            BaseLanguage.Enum.EN.value,
        }
        if self.translation_custom_prompt_enabled_languages is None:
            enabled = supported if self.translation_prompt_mode == self.PROMPT_MODE_CUSTOM else set()
        else:
            enabled = {
                str(item).strip().upper()
                for item in self.translation_custom_prompt_enabled_languages
                if str(item).strip().upper() in supported
            }

        if value:
            enabled.add(language.value)
        else:
            enabled.discard(language.value)

        self.translation_custom_prompt_enabled_languages = sorted(enabled)
        self.translation_prompt_mode = (
            self.PROMPT_MODE_CUSTOM if enabled else self.PROMPT_MODE_COMMON
        )

    def _get_legacy_custom_prompt(self, language: BaseLanguage.Enum) -> Optional[str]:
        if not isinstance(self.translation_custom_prompts, dict):
            return None
        return self.translation_custom_prompts.get(language.value)

    def _set_legacy_custom_prompt(
        self,
        language: BaseLanguage.Enum,
        value: Optional[str],
    ) -> None:
        prompts = (
            dict(self.translation_custom_prompts)
            if isinstance(self.translation_custom_prompts, dict)
            else {}
        )
        if value is None:
            prompts.pop(language.value, None)
        else:
            prompts[language.value] = value
        self.translation_custom_prompts = prompts

    @property
    def custom_prompt_zh_data(self) -> Optional[str]:
        return self._get_legacy_custom_prompt(BaseLanguage.Enum.ZH)

    @custom_prompt_zh_data.setter
    def custom_prompt_zh_data(self, value: Optional[str]) -> None:
        self._set_legacy_custom_prompt(BaseLanguage.Enum.ZH, value)

    @property
    def custom_prompt_en_data(self) -> Optional[str]:
        return self._get_legacy_custom_prompt(BaseLanguage.Enum.EN)

    @custom_prompt_en_data.setter
    def custom_prompt_en_data(self, value: Optional[str]) -> None:
        self._set_legacy_custom_prompt(BaseLanguage.Enum.EN, value)

    @property
    def structured_output_enable(self) -> bool:
        return self.translation_output_protocol == self.OUTPUT_PROTOCOL_STRUCTURED

    @structured_output_enable.setter
    def structured_output_enable(self, value: bool) -> None:
        self.translation_output_protocol = (
            self.OUTPUT_PROTOCOL_STRUCTURED
            if value
            else self.OUTPUT_PROTOCOL_JSONLINE
        )

    @classmethod
    def get_bound_project_file(cls) -> tuple[str, str]:
        """返回工程文件绑定镜像 (project_file_path, project_file_output)。"""
        return cls.BOUND_PROJECT_FILE

    @classmethod
    def _refresh_bound_project_file(cls, config: "Config") -> None:
        if cls.BOUND_PROJECT_FILE_FROZEN:
            return
        cls.BOUND_PROJECT_FILE = (
            str(getattr(config, "project_file_path", "") or "").strip(),
            str(getattr(config, "project_file_output", "") or "").strip(),
        )

    @classmethod
    def set_bound_project_file(cls, path: Any = "", output: Any = "") -> tuple[str, str]:
        """绑定/解绑后立即刷新镜像，不等下一次 save/load。

        缓存路径解析只看 BOUND_PROJECT_FILE（CacheManager.bound_project_file）。
        自动创建、导入、解绑之后如果只改 config 字段，镜像会停在旧路径上：
        解绑后紧接着导入同一个 .rbox 会用到过期的绑定作用域，表现成找不到工程文件。
        所以这三处写配置时必须同时刷新镜像；目录缓存安装事务里镜像被冻结，
        此时忽略写入，由恢复方决定最终值。
        """
        if not cls.BOUND_PROJECT_FILE_FROZEN:
            cls.BOUND_PROJECT_FILE = (
                str(path or "").strip(),
                str(output or "").strip(),
            )
        return cls.BOUND_PROJECT_FILE

    def load(self, path: str = None) -> Self:
        # UI 主线程读盘计数（锁外打点；摘要可能触发 LogManager 初始化再进 load，锁外才安全）
        if threading.current_thread() is threading.main_thread():
            record_latency("__ui_config_read__", 0.0)

        if path is None:
            user_path = __class__.CONFIG_PATH
            path = user_path if os.path.isfile(user_path) else get_resource_path("resource", "config.json")

        failure: Exception | None = None
        with __class__.CONFIG_LOCK:
            try:
                if os.path.isfile(path):
                    with open(path, "r", encoding = "utf-8-sig") as reader:
                        config = __class__.migrate_dict(json.load(reader))
                        field_names = {field.name for field in dataclasses.fields(self)}
                        for k, v in config.items():
                            if k in field_names:
                                setattr(self, k, v)
                        self._normalise_runtime_paths()
                        __class__._refresh_bound_project_file(self)
            except Exception as e:
                failure = e

        if failure is not None:
            # 配置读取失败不能把异常对象交回依赖 Config.load() 的日志路径，
            # 否则 LogManager 初始化专家模式时会递归读取同一个坏文件。
            LogManager.get().error(
                f"{Localizer.get().log_read_file_fail}: {failure}"
            )

        return self

    def _normalise_runtime_paths(self) -> None:
        """把旧配置中的相对运行目录固定到应用根目录。"""
        paths = get_app_paths()
        for field_name in (
            "input_folder",
            "output_folder",
            "renpy_project_path",
            "renpy_game_folder",
            "renpy_tl_folder",
        ):
            value = getattr(self, field_name, "")
            if not isinstance(value, str) or not value.strip():
                continue
            candidate = os.path.expanduser(value)
            if not os.path.isabs(candidate):
                setattr(self, field_name, str(paths.app(candidate)))

    def save(self, path: str = None, *, strict: bool = False) -> Self:
        if path is None:
            path = __class__.CONFIG_PATH

        # 日志在锁外记录：LogManager 初始化会触发 Config().load()，
        # 在锁内调用会在 load 请求同一把锁时死锁（threading.Lock 不可重入）
        failure: Exception | None = None
        with __class__.CONFIG_LOCK:
            try:
                parent = os.path.dirname(os.path.abspath(path))
                os.makedirs(parent, exist_ok = True)
                payload = dataclasses.asdict(self)
                # 工作台资产由项目缓存持久化，不能写回全局配置后污染下一个项目。
                for key, value in __class__.PROJECT_SCOPED_WORKBENCH_DEFAULTS.items():
                    payload[key] = copy.deepcopy(value)
                # 原子替换：临时文件 + os.replace，写中断不会留下半个 config.json
                atomic_write_text(
                    path,
                    json.dumps(payload, indent = 4, ensure_ascii = False),
                )
                __class__._refresh_bound_project_file(self)
            except Exception as e:
                failure = e

        if failure is not None:
            LogManager.get().error(
                f"{Localizer.get().log_write_file_fail}: {failure}"
            )
            if strict:
                raise failure

        return self

    # 重置专家模式
    def reset_expert_settings(self) -> None:
        # ExpertSettingsPage
        self.preceding_lines_threshold: int = 0
        self.enable_preceding_on_local: bool = False
        self.single_line_translation_enable: bool = False
        self.clean_ruby: bool = True
        self.deduplication_in_trans: bool = True
        self.deduplication_in_bilingual: bool = True
        self.write_translated_name_fields_to_file: bool = True
        self.result_checker_retry_count_threshold: bool = False
        self.auto_process_prefix_suffix_preserved_text: bool = False
        self.sakura_jsonline_retry_enable: bool = True
        self.honorific_placeholder_bridge_enable: bool = True
        self.honorific_placeholder_titles: list[str | dict[str, str]] = [
            "mr",
            "mrs",
            "ms",
            "miss",
            "dr",
            "doctor",
            "prof",
            "professor",
            "sir",
            "madam",
            "lady",
            "master",
        ]
        # TextPreservePage
        self.text_preserve_enable: bool = False
        self.text_preserve_data: list[Any] = []

    # 获取平台配置
    def get_platform(self, id: int) -> Optional[dict[str, Any]]:
        if isinstance(self.platforms, list) is False:
            return None

        item: dict[str, str | bool | int | float | list[str]] = None
        for item in self.platforms:
            if item.get("id", 0) == id:
                return item
        return None

    # 更新平台配置
    def set_platform(self, platform: dict[str, Any]) -> None:
        if isinstance(self.platforms, list) is False:
            self.platforms = []
        for i, item in enumerate(self.platforms):
            if item.get("id", 0) == platform.get("id", 0):
                self.platforms[i] = platform
                break
