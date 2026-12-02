"""Agent 工具注册与服务端参数校验。"""

from __future__ import annotations

import importlib
import inspect
from copy import deepcopy
from typing import Any, Callable

from base.LogManager import LogManager
from module.Config import Config
from module.Engine.Engine import Engine
from module.Localizer.Localizer import Localizer

from .types import ToolDef, ToolResult


ConfigLoader = Callable[[], Config]


def _lazy_tool_handler(
    module_name: str,
    function_name: str,
    config_loader: ConfigLoader,
    cancel_check: Callable[[], bool] | None = None,
    pipeline_callbacks: dict[str, Callable[..., dict]] | None = None,
    batch_ceiling: Callable[[], int] | None = None,
) -> Callable[..., ToolResult]:
    """延迟加载工具实现，避免打开 Agent 页面时初始化整套翻译依赖。"""

    def handler(**arguments: Any) -> ToolResult:
        module = importlib.import_module(f"module.Agent.tools.{module_name}")
        function = getattr(module, function_name)
        # 局部变量不能叫 cancel_check，否则会遮蔽闭包参数，导致声明了
        # ``__cancel_check__`` 的工具永远拿到 None。
        injected_cancel = arguments.pop("__cancel_check__", None)
        injected_progress = arguments.pop("__progress__", None)
        parameters = inspect.signature(function).parameters
        if injected_cancel is not None and "should_cancel" in parameters:
            arguments["should_cancel"] = injected_cancel
        if injected_cancel is not None and "__cancel_check__" in parameters:
            arguments["__cancel_check__"] = injected_cancel
        if injected_progress is not None and "progress_callback" in parameters:
            arguments["progress_callback"] = injected_progress
        # 只有声明了 ``pipeline_callbacks`` 的工具才拿到启停桥；Qt5 侧不传，
        # 工具会明确返回 AGENT_APP_CONTEXT_MISSING。
        if pipeline_callbacks is not None and "pipeline_callbacks" in parameters:
            arguments["pipeline_callbacks"] = pipeline_callbacks
        # 会话内批次上限：只有声明了 batch_ceiling 的取批工具才拿到它，
        # 由 AgentService 在参数被截断后压低、成功批次后放宽。
        if batch_ceiling is not None and "batch_ceiling" in parameters:
            arguments["batch_ceiling"] = batch_ceiling()
        # 不是每个工具都要配置：list_skills 这类纯静态工具既不声明参数也不
        # 收 **kwargs，无条件传 config_loader 会抛 TypeError（2026-10-18 反馈
        # 「Agent 工具 list_skills 执行失败」）。按签名决定是否注入。
        if "config_loader" in parameters:
            arguments["config_loader"] = config_loader
        return function(**arguments)

    return handler


class ToolDispatcher:
    """注册受控 Agent 工具，不向模型暴露任意 Python 调用能力。"""

    MAX_RESULT_CHARS = 2000

    def __init__(
        self,
        *,
        config_loader: ConfigLoader | None = None,
        engine: Engine | None = None,
        cancel_check: Callable[[], bool] | None = None,
        pipeline_callbacks: dict[str, Callable[..., dict]] | None = None,
        batch_ceiling: Callable[[], int] | None = None,
    ) -> None:
        self.config_loader = config_loader or (lambda: Config().load())
        self.engine = engine or Engine.get()
        self._cancel_check = cancel_check
        self.pipeline_callbacks = pipeline_callbacks
        self.batch_ceiling = batch_ceiling
        self._tools = self._build_tools()

    def _build_tools(self) -> dict[str, ToolDef]:
        empty_schema = {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        }
        localizer = Localizer.get()
        return {
            "set_project": ToolDef(
                name="set_project",
                description=localizer.agent_tool_set_project_description,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": localizer.agent_tool_project_path_description,
                        },
                    },
                    "required": ["path"],
                    "additionalProperties": False,
                },
                handler=_lazy_tool_handler(
                    "project_tools",
                    "set_project",
                    self.config_loader,
                ),
                requires_idle_engine=True,
            ),
            "get_project_info": ToolDef(
                name="get_project_info",
                description=localizer.agent_tool_get_project_info_description,
                parameters_schema=deepcopy(empty_schema),
                handler=_lazy_tool_handler(
                    "project_tools",
                    "get_project_info",
                    self.config_loader,
                ),
            ),
            "inspect_translation_project": ToolDef(
                name="inspect_translation_project",
                description=localizer.agent_tool_inspect_translation_project_description,
                parameters_schema=deepcopy(empty_schema),
                handler=_lazy_tool_handler(
                    "inspection_tools",
                    "inspect_translation_project",
                    self.config_loader,
                ),
            ),
            "list_rpa_files": ToolDef(
                name="list_rpa_files",
                description=localizer.agent_tool_list_rpa_files_description,
                parameters_schema=deepcopy(empty_schema),
                handler=_lazy_tool_handler(
                    "project_tools",
                    "list_rpa_files",
                    self.config_loader,
                ),
            ),
            "scan_script_errors": ToolDef(
                name="scan_script_errors",
                description=localizer.agent_tool_scan_script_errors_description,
                parameters_schema=deepcopy(empty_schema),
                handler=_lazy_tool_handler(
                    "project_tools",
                    "scan_script_errors",
                    self.config_loader,
                ),
            ),
            "unpack_rpa_files": ToolDef(
                name="unpack_rpa_files",
                description=localizer.agent_tool_unpack_rpa_files_description,
                parameters_schema=deepcopy(empty_schema),
                handler=_lazy_tool_handler(
                    "archive_tools",
                    "unpack_rpa_files",
                    self.config_loader,
                ),
                requires_confirmation=True,
                requires_idle_engine=True,
            ),
            "optimize_old_new_translations": ToolDef(
                name="optimize_old_new_translations",
                description=localizer.agent_tool_optimize_old_new_translations_description,
                parameters_schema=deepcopy(empty_schema),
                handler=_lazy_tool_handler(
                    "translation_tools",
                    "optimize_old_new_translations",
                    self.config_loader,
                ),
                requires_confirmation=True,
                requires_idle_engine=True,
            ),
            "decompile_rpyc_files": ToolDef(
                name="decompile_rpyc_files",
                description=localizer.agent_tool_decompile_rpyc_files_description,
                parameters_schema=deepcopy(empty_schema),
                handler=_lazy_tool_handler(
                    "pipeline_tools",
                    "decompile_rpyc_files",
                    self.config_loader,
                ),
                requires_confirmation=True,
                requires_idle_engine=True,
            ),
            "run_project_extraction": ToolDef(
                name="run_project_extraction",
                description=localizer.agent_tool_run_project_extraction_description,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "incremental": {
                            "type": "boolean",
                            "description": localizer.agent_tool_run_project_extraction_incremental_description,
                        },
                        "exe_path": {
                            "type": "string",
                            "description": localizer.agent_tool_run_project_extraction_exe_description,
                        },
                        "supplement_mode": {
                            "type": "string",
                            "enum": ["off", "precise", "aggressive"],
                            "description": localizer.agent_tool_run_project_extraction_supplement_description,
                        },
                    },
                    "additionalProperties": False,
                },
                handler=_lazy_tool_handler(
                    "pipeline_tools",
                    "run_project_extraction",
                    self.config_loader,
                ),
                requires_confirmation=True,
                requires_idle_engine=True,
            ),
            "run_onekey_pipeline": ToolDef(
                name="run_onekey_pipeline",
                description=localizer.agent_tool_run_onekey_pipeline_description,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "incremental": {
                            "type": "string",
                            "enum": ["auto", "full", "incremental"],
                            "default": "auto",
                            "description": localizer.agent_tool_run_onekey_pipeline_incremental_description,
                        },
                        "auto_apply": {"type": "boolean", "default": True},
                        "auto_fallback": {"type": "boolean", "default": True},
                        "preflight_confirmed": {"type": "boolean", "default": False},
                        "use_agent_model": {
                            "type": "boolean",
                            "default": True,
                            "description": localizer.agent_tool_start_translation_use_agent_model_description,
                        },
                    },
                    "additionalProperties": False,
                },
                handler=_lazy_tool_handler(
                    "pipeline_tools",
                    "run_onekey_pipeline",
                    self.config_loader,
                    pipeline_callbacks=self.pipeline_callbacks,
                ),
                # 流水线自己检查引擎空闲。若这里占住 AGENT，内部 start_translation
                # 会被判成 ENGINE_BUSY。
                requires_confirmation=True,
                requires_idle_engine=False,
            ),
            "set_stage": ToolDef(
                name="set_stage",
                description=localizer.agent_tool_set_stage_description,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "stage": {
                            "type": "string",
                            "description": localizer.agent_tool_set_stage_stage_description,
                        },
                    },
                    "required": ["stage"],
                    "additionalProperties": False,
                },
                handler=_lazy_tool_handler(
                    "stage_tools",
                    "set_stage",
                    self.config_loader,
                ),
                requires_confirmation=False,
                requires_idle_engine=False,
            ),
            "translation_status": ToolDef(
                name="translation_status",
                description=localizer.agent_tool_translation_status_description,
                parameters_schema=deepcopy(empty_schema),
                handler=_lazy_tool_handler(
                    "pipeline_tools",
                    "translation_status",
                    self.config_loader,
                ),
            ),
            "refresh_replace_fallback": ToolDef(
                name="refresh_replace_fallback",
                description=localizer.agent_tool_refresh_replace_fallback_description,
                parameters_schema=deepcopy(empty_schema),
                handler=_lazy_tool_handler(
                    "pipeline_tools",
                    "refresh_replace_fallback",
                    self.config_loader,
                ),
                requires_confirmation=True,
                requires_idle_engine=True,
            ),
            "start_translation": ToolDef(
                name="start_translation",
                description=localizer.agent_tool_start_translation_description,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "status": {"type": "string", "default": "untranslated"},
                        "preflight_confirmed": {"type": "boolean", "default": False},
                        "use_agent_model": {
                            "type": "boolean",
                            "default": True,
                            "description": localizer.agent_tool_start_translation_use_agent_model_description,
                        },
                    },
                    "additionalProperties": False,
                },
                handler=_lazy_tool_handler(
                    "pipeline_tools",
                    "start_translation",
                    self.config_loader,
                    pipeline_callbacks=self.pipeline_callbacks,
                ),
                requires_confirmation=True,
                requires_idle_engine=False,
            ),
            "stop_translation": ToolDef(
                name="stop_translation",
                description=localizer.agent_tool_stop_translation_description,
                parameters_schema=deepcopy(empty_schema),
                handler=_lazy_tool_handler(
                    "pipeline_tools",
                    "stop_translation",
                    self.config_loader,
                    pipeline_callbacks=self.pipeline_callbacks,
                ),
                requires_confirmation=False,
                requires_idle_engine=False,
            ),
            "apply_translation": ToolDef(
                name="apply_translation",
                description=localizer.agent_tool_apply_translation_description,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "mode": {
                            "type": "string",
                            "enum": ["full", "incremental"],
                            "default": "full",
                            "description": localizer.agent_tool_apply_translation_mode_description,
                        },
                    },
                    "additionalProperties": False,
                },
                handler=_lazy_tool_handler(
                    "pipeline_tools",
                    "apply_translation",
                    self.config_loader,
                ),
                requires_confirmation=True,
                requires_idle_engine=True,
            ),
            "list_skills": ToolDef(
                name="list_skills",
                description=localizer.agent_tool_list_skills_description,
                parameters_schema=deepcopy(empty_schema),
                handler=_lazy_tool_handler(
                    "skill_tools",
                    "list_skills",
                    self.config_loader,
                ),
                requires_confirmation=False,
                requires_idle_engine=False,
            ),
            "read_skill": ToolDef(
                name="read_skill",
                description=localizer.agent_tool_read_skill_description,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": localizer.agent_tool_read_skill_name_description,
                        },
                    },
                    "required": ["name"],
                    "additionalProperties": False,
                },
                handler=_lazy_tool_handler(
                    "skill_tools",
                    "read_skill",
                    self.config_loader,
                ),
                requires_confirmation=False,
                requires_idle_engine=False,
            ),
            "read_translation_batch": ToolDef(
                name="read_translation_batch",
                description=localizer.agent_tool_read_translation_batch_description,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "mode": {
                            "type": "string",
                            "enum": ["translate", "polish"],
                            "description": localizer.agent_translate_mode_param_description,
                        },
                        "batch_size": {
                            "type": "integer",
                            "description": localizer.agent_translate_batch_param_description,
                        },
                        "max_chars": {
                            "type": "integer",
                            "description": localizer.agent_translate_max_chars_param_description,
                        },
                    },
                    "additionalProperties": False,
                },
                handler=_lazy_tool_handler(
                    "agent_translation_tools",
                    "read_translation_batch",
                    self.config_loader,
                    batch_ceiling=self.batch_ceiling,
                ),
                requires_confirmation=False,
                requires_idle_engine=True,
                result_limit=140_000,
            ),
            "write_translation_batch": ToolDef(
                name="write_translation_batch",
                description=localizer.agent_tool_write_translation_batch_description,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "mode": {
                            "type": "string",
                            "enum": ["translate", "polish"],
                            "description": localizer.agent_translate_mode_param_description,
                        },
                        "translations": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "id": {"type": "string"},
                                    "dst": {"type": "string"},
                                    "name_dst": {"type": "string"},
                                },
                                "required": ["id", "dst"],
                                "additionalProperties": False,
                            },
                            "description": localizer.agent_translate_translations_param_description,
                        },
                        "protected_placeholders": {
                            "type": "object",
                            "description": localizer.agent_translate_placeholders_param_description,
                        },
                    },
                    "required": ["translations"],
                    "additionalProperties": False,
                },
                handler=_lazy_tool_handler(
                    "agent_translation_tools",
                    "write_translation_batch",
                    self.config_loader,
                ),
                requires_confirmation=False,
                requires_idle_engine=True,
            ),
            "list_project_images": ToolDef(
                name="list_project_images",
                description=localizer.agent_tool_list_project_images_description,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "folder": {
                            "type": "string",
                            "description": localizer.agent_tool_list_project_images_folder_description,
                        },
                    },
                    "additionalProperties": False,
                },
                handler=_lazy_tool_handler(
                    "image_tools",
                    "list_project_images",
                    self.config_loader,
                ),
                requires_confirmation=False,
                requires_idle_engine=False,
            ),
            "view_image": ToolDef(
                name="view_image",
                description=localizer.agent_tool_view_image_description,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": localizer.agent_tool_view_image_path_description,
                        },
                    },
                    "required": ["path"],
                    "additionalProperties": False,
                },
                handler=_lazy_tool_handler(
                    "image_tools",
                    "view_image",
                    self.config_loader,
                ),
                requires_confirmation=False,
                requires_idle_engine=False,
            ),
            "view_scene": ToolDef(
                name="view_scene",
                description=localizer.agent_tool_view_scene_description,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "text": {
                            "type": "string",
                            "description": localizer.agent_tool_view_scene_text_description,
                        },
                        "label": {
                            "type": "string",
                            "description": localizer.agent_tool_view_scene_label_description,
                        },
                        "file": {
                            "type": "string",
                            "description": localizer.agent_tool_view_scene_file_description,
                        },
                    },
                    "required": ["text", "file"],
                    "additionalProperties": False,
                },
                handler=_lazy_tool_handler(
                    "image_tools",
                    "view_scene",
                    self.config_loader,
                ),
                requires_confirmation=False,
                requires_idle_engine=False,
            ),
        }

    @property
    def tools(self) -> dict[str, ToolDef]:
        return self._tools

    def get_tool_definitions(self, provider: str = "openai") -> list[dict[str, Any]]:
        """按供应商返回工具 schema。"""
        if provider == "anthropic":
            return [tool.anthropic_schema() for tool in self._tools.values()]
        if provider == "google":
            return [tool.google_schema() for tool in self._tools.values()]
        return [tool.openai_schema() for tool in self._tools.values()]

    def get_openai_tools(self) -> list[dict[str, Any]]:
        return self.get_tool_definitions("openai")

    def get_anthropic_tools(self) -> list[dict[str, Any]]:
        return self.get_tool_definitions("anthropic")

    def get_google_tools(self) -> list[dict[str, Any]]:
        return self.get_tool_definitions("google")

    @staticmethod
    def _validate_arguments(tool: ToolDef, arguments: Any) -> str | None:
        localizer = Localizer.get()
        if not isinstance(arguments, dict):
            return localizer.agent_tool_arguments_must_be_object
        schema = tool.parameters_schema
        properties = schema.get("properties", {})
        unknown = set(arguments) - set(properties)
        if unknown:
            names = ", ".join(sorted(str(item) for item in unknown))
            return localizer.agent_tool_undeclared_arguments.format(names=names)
        missing = [name for name in schema.get("required", []) if name not in arguments]
        if missing:
            names = ", ".join(missing)
            return localizer.agent_tool_missing_arguments.format(names=names)
        for name, value in arguments.items():
            expected = properties.get(name, {}).get("type")
            if expected == "string" and not isinstance(value, str):
                return localizer.agent_tool_argument_must_be_string.format(name=name)
            if expected == "object" and not isinstance(value, dict):
                return localizer.agent_tool_argument_must_be_object.format(name=name)
            if expected == "boolean" and not isinstance(value, bool):
                return localizer.agent_tool_argument_must_be_boolean.format(name=name)
            if expected == "integer" and (
                isinstance(value, bool) or not isinstance(value, int)
            ):
                return localizer.agent_tool_argument_must_be_integer.format(name=name)
            if expected == "array" and not isinstance(value, list):
                return localizer.agent_tool_argument_must_be_array.format(name=name)
        return None

    @staticmethod
    def _apply_schema_defaults(tool: ToolDef, arguments: dict[str, Any]) -> None:
        """补齐模型没传、但 schema 声明了 default 的可选参数。

        只填缺省，不覆盖显式传值，避免函数默认值和 schema 默认值各说各话。
        """
        properties = tool.parameters_schema.get("properties", {})
        if not isinstance(properties, dict):
            return
        for name, spec in properties.items():
            if name in arguments or not isinstance(spec, dict) or "default" not in spec:
                continue
            arguments[name] = deepcopy(spec["default"])

    def execute(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        confirmed: bool = False,
        trusted_context: dict[str, Any] | None = None,
        cancel_check: Callable[[], bool] | None = None,
        progress_callback: Callable[..., Any] | None = None,
    ) -> ToolResult:
        localizer = Localizer.get()
        tool = self._tools.get(str(name or ""))
        if tool is None:
            return ToolResult(
                False,
                localizer.agent_tool_unknown.format(name=name),
                code="UNKNOWN_TOOL",
            )

        payload = arguments if arguments is not None else {}
        invalid = self._validate_arguments(tool, payload)
        if invalid is not None:
            return ToolResult(False, invalid, code="INVALID_TOOL_ARGUMENTS")
        if tool.requires_confirmation and not confirmed:
            return ToolResult(
                False,
                localizer.agent_tool_confirmation_required,
                code="CONFIRMATION_REQUIRED",
            )

        handler_arguments = dict(payload)
        self._apply_schema_defaults(tool, handler_arguments)
        if cancel_check is not None:
            handler_arguments["__cancel_check__"] = cancel_check
        if progress_callback is not None:
            handler_arguments["__progress__"] = progress_callback
        if tool.name == "unpack_rpa_files":
            confirmed_game_dir = str((trusted_context or {}).get("game_dir", "")).strip()
            if not confirmed_game_dir:
                return ToolResult(
                    False,
                    localizer.agent_tool_confirmation_stale,
                    code="CONFIRMATION_STALE",
                )
            handler_arguments["confirmed_game_dir"] = confirmed_game_dir
        elif tool.name == "optimize_old_new_translations":
            if not trusted_context:
                return ToolResult(
                    False,
                    localizer.agent_tool_confirmation_stale,
                    code="CONFIRMATION_STALE",
                )
            handler_arguments["confirmed_context"] = dict(trusted_context)
        elif tool.name == "decompile_rpyc_files":
            confirmed_game_dir = str((trusted_context or {}).get("game_dir", "")).strip()
            if not confirmed_game_dir:
                return ToolResult(
                    False,
                    localizer.agent_tool_confirmation_stale,
                    code="CONFIRMATION_STALE",
                )
            handler_arguments["confirmed_game_dir"] = confirmed_game_dir
        elif tool.name == "run_project_extraction":
            confirmed_project_root = str(
                (trusted_context or {}).get("project_root", "")
            ).strip()
            if not confirmed_project_root:
                return ToolResult(
                    False,
                    localizer.agent_tool_confirmation_stale,
                    code="CONFIRMATION_STALE",
                )
            handler_arguments["confirmed_project_root"] = confirmed_project_root
        elif tool.name == "refresh_replace_fallback":
            if not trusted_context:
                return ToolResult(
                    False,
                    localizer.agent_tool_confirmation_stale,
                    code="CONFIRMATION_STALE",
                )
            handler_arguments["confirmed_context"] = dict(trusted_context)
        elif tool.name == "apply_translation":
            if not trusted_context:
                return ToolResult(
                    False,
                    localizer.agent_tool_confirmation_stale,
                    code="CONFIRMATION_STALE",
                )
            handler_arguments["confirmed_context"] = dict(trusted_context)
        elif tool.name == "run_onekey_pipeline":
            handler_arguments["confirmed_context"] = dict(trusted_context or {})

        acquired = False
        if tool.requires_idle_engine:
            acquired = self.engine.try_set_status(Engine.Status.IDLE, Engine.Status.AGENT)
            if not acquired:
                return ToolResult(
                    False,
                    localizer.agent_tool_engine_busy,
                    code="ENGINE_BUSY",
                )
        try:
            result = tool.handler(**handler_arguments)
            if not isinstance(result, ToolResult):
                return ToolResult(
                    False,
                    localizer.agent_tool_invalid_result,
                    code="INVALID_TOOL_RESULT",
                )
            return result
        except Exception as exc:
            LogManager.get().error(f"Agent 工具 {tool.name} 执行失败: {exc}")
            return ToolResult(
                False,
                localizer.agent_tool_failed_logged,
                code="TOOL_FAILED",
            )
        finally:
            if acquired:
                self.engine.release_status(Engine.Status.AGENT)
