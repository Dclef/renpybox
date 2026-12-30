"""Hand-written MCP stdio server that forwards tools to the local RenpyBox API.

The process speaks newline-delimited JSON-RPC 2.0 on stdin/stdout. Logs go to
stderr only. Business logic stays in the running FastAPI sidecar; this module
only maps MCP tools onto existing HTTP routes.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

import httpx

DEFAULT_API_URL = "http://127.0.0.1:9712"
DEFAULT_PROTOCOL_VERSION = "2025-06-18"
SERVER_NAME = "renpybox"
DEFAULT_SERVER_VERSION = "0.0.0"
HTTP_TIMEOUT_S = 120.0

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

JsonDict = dict[str, Any]
ToolHandler = Callable[["RenpyBoxMcpServer", JsonDict], JsonDict]


def _log(message: str) -> None:
    sys.stderr.write(message + "\n")
    sys.stderr.flush()


def _configure_stdio() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


def api_base_url() -> str:
    return str(os.environ.get("RENPYBOX_API_URL") or DEFAULT_API_URL).rstrip("/")


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _normalize_version(value: str) -> str:
    text = str(value or "").strip().lstrip("\ufeff")
    if text[:1] in {"v", "V"}:
        text = text[1:]
    return text.strip()


def _version_from_file(path: Path) -> str:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return ""
    first = next((line.strip() for line in raw.splitlines() if line.strip()), "")
    return _normalize_version(first)


def _version_from_module() -> str:
    root = str(_repo_root())
    if root not in sys.path:
        sys.path.insert(0, root)
    try:
        from base.Version import Version
    except Exception:  # noqa: BLE001 - version fallback must not break initialize
        return ""
    return _normalize_version(getattr(Version, "CURRENT", ""))


def read_server_version() -> str:
    version = _version_from_file(_repo_root() / "version.txt")
    if version:
        return version
    version = _version_from_module()
    return version or DEFAULT_SERVER_VERSION


def _env_default(name: str) -> str:
    return str(os.environ.get(name) or "").strip()


def _schema(
    properties: JsonDict | None = None,
    required: list[str] | None = None,
) -> JsonDict:
    return {
        "type": "object",
        "properties": properties or {},
        "required": list(required or []),
        "additionalProperties": False,
    }


def _text_result(payload: Any, *, is_error: bool) -> JsonDict:
    if isinstance(payload, str):
        text = payload
    else:
        text = json.dumps(payload, ensure_ascii=False)
    return {
        "content": [{"type": "text", "text": text}],
        "isError": is_error,
    }


def _error_result(message: str) -> JsonDict:
    return _text_result(message, is_error=True)


def _rpc_result(request_id: Any, result: Any) -> JsonDict:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _rpc_error(request_id: Any, code: int, message: str) -> JsonDict:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def _as_dict(value: Any) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _pick(arguments: JsonDict, keys: tuple[str, ...]) -> JsonDict:
    picked: JsonDict = {}
    for key in keys:
        if key in arguments and arguments[key] is not None:
            picked[key] = arguments[key]
    return picked


def _apply_project_defaults(
    body: JsonDict,
    arguments: JsonDict,
    *,
    project_key: bool = False,
    output_folder: bool = False,
) -> JsonDict:
    if project_key and "project_key" not in body:
        value = str(arguments.get("project_key") or _env_default("RENPYBOX_PROJECT_KEY")).strip()
        if value:
            body["project_key"] = value
    if output_folder and "output_folder" not in body:
        value = str(arguments.get("output_folder") or _env_default("RENPYBOX_OUTPUT_FOLDER")).strip()
        if value:
            body["output_folder"] = value
    return body


def _query_params(arguments: JsonDict, keys: tuple[str, ...]) -> JsonDict:
    params: JsonDict = {}
    for key in keys:
        if key not in arguments or arguments[key] is None:
            continue
        params[key] = arguments[key]
    return params


def _sidecar_token_candidates() -> list[Path]:
    candidates: list[Path] = []
    app_root_env = str(os.environ.get("RENPYBOX_APP_ROOT") or "").strip()
    if app_root_env:
        candidates.append(Path(app_root_env) / ".sidecar_token")
    appdata = str(os.environ.get("APPDATA") or "").strip()
    if appdata:
        candidates.append(Path(appdata) / "RenpyBox" / ".sidecar_token")
    candidates.append(_repo_root() / ".sidecar_token")
    return candidates


def api_token() -> str:
    """读取 sidecar 访问令牌：环境变量优先，其次读取桌面端落盘的 .sidecar_token。"""
    for env_name in ("RENPYBOX_API_TOKEN", "RENPYBOX_SIDECAR_TOKEN"):
        value = str(os.environ.get(env_name) or "").strip()
        if value:
            return value
    for path in _sidecar_token_candidates():
        try:
            if path.is_file():
                token = path.read_text(encoding="utf-8").strip()
                if token:
                    return token
        except OSError:
            continue
    return ""


class RenpyBoxMcpServer:
    """JSON-RPC dispatcher plus HTTP forwarding for the first-batch tools."""

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        base_url: str | None = None,
        token: str | None = None,
    ) -> None:
        self.base_url = (base_url or api_base_url()).rstrip("/")
        self._explicit_token = token
        self._owns_client = client is None
        self.client = client or httpx.Client(base_url=self.base_url, timeout=HTTP_TIMEOUT_S)

    def _auth_headers(self) -> dict[str, str]:
        resolved = self._explicit_token if self._explicit_token is not None else api_token()
        return {"X-RenpyBox-Token": resolved} if resolved else {}

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def list_tools(self) -> list[JsonDict]:
        return [
            {
                "name": spec["name"],
                "description": spec["description"],
                "inputSchema": spec["inputSchema"],
            }
            for spec in TOOL_SPECS
        ]

    def handle_line(self, line: str) -> str | None:
        text = line.strip().lstrip("\ufeff")
        if not text:
            return None
        try:
            message = json.loads(text)
        except json.JSONDecodeError:
            return json.dumps(_rpc_error(None, PARSE_ERROR, "Parse error"), ensure_ascii=False)
        try:
            response = self.handle_message(message)
        except Exception as exc:  # noqa: BLE001 - a bad message must not kill the process
            _log(f"[renpybox-mcp] handler failed: {exc}")
            request_id = message.get("id") if isinstance(message, dict) else None
            response = _rpc_error(request_id, INTERNAL_ERROR, f"Internal error: {exc}")
        if response is None:
            return None
        return json.dumps(response, ensure_ascii=False)

    def handle_message(self, message: Any) -> JsonDict | None:
        if not isinstance(message, dict):
            return _rpc_error(None, INVALID_REQUEST, "Invalid Request")
        method = message.get("method")
        request_id = message.get("id", None)
        is_notification = "id" not in message
        if not isinstance(method, str) or not method:
            if is_notification:
                return None
            return _rpc_error(request_id, INVALID_REQUEST, "Invalid Request")
        if is_notification or method.startswith("notifications/"):
            return None
        params = message.get("params")
        if method == "initialize":
            return _rpc_result(request_id, self._initialize(params))
        if method == "ping":
            return _rpc_result(request_id, {})
        if method == "tools/list":
            return _rpc_result(request_id, {"tools": self.list_tools()})
        if method == "tools/call":
            return _rpc_result(request_id, self._call_tool(params))
        return _rpc_error(request_id, METHOD_NOT_FOUND, f"Method not found: {method}")

    def _initialize(self, params: Any) -> JsonDict:
        payload = _as_dict(params)
        version = payload.get("protocolVersion")
        protocol = str(version).strip() if version else DEFAULT_PROTOCOL_VERSION
        return {
            "protocolVersion": protocol or DEFAULT_PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": read_server_version()},
            "instructions": (
                "这是 RenpyBox 本地 FastAPI 的薄转发层。先启动 RenpyBox 桌面端"
                "（默认 http://127.0.0.1:9712），再用 tools/list 查看工具。"
                "长任务会返回 job 句柄，请用 renpybox_job_status 轮询。"
            ),
        }

    def _call_tool(self, params: Any) -> JsonDict:
        payload = _as_dict(params)
        name = payload.get("name")
        arguments = payload.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(name, str) or not name:
            return _error_result("tools/call 缺少工具名")
        if not isinstance(arguments, dict):
            return _error_result("tools/call arguments 必须是对象")
        spec = TOOL_BY_NAME.get(name)
        if spec is None:
            return _error_result(f"未知工具: {name}")
        try:
            return spec["handler"](self, arguments)
        except Exception as exc:  # noqa: BLE001 - tool failures stay in-band
            _log(f"[renpybox-mcp] tool {name} failed: {exc}")
            return _error_result(f"工具执行失败: {exc}")

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: JsonDict | None = None,
        params: JsonDict | None = None,
    ) -> JsonDict:
        headers = self._auth_headers()
        try:
            response = self.client.request(
                method,
                path,
                json=json_body,
                params=params,
                headers=headers or None,
            )
        except httpx.ConnectError as exc:
            return _error_result(f"连接失败: {exc}")
        except httpx.TimeoutException as exc:
            return _error_result(f"请求超时: {exc}")
        except httpx.HTTPError as exc:
            return _error_result(f"HTTP 请求失败: {exc}")

        body_text = response.text
        if response.status_code >= 400:
            return _error_result(f"HTTP {response.status_code}: {body_text}")
        try:
            payload = response.json()
        except ValueError:
            payload = body_text
        return _text_result(payload, is_error=False)


def _get(server: RenpyBoxMcpServer, path: str, params: JsonDict | None = None) -> JsonDict:
    return server.request("GET", path, params=params or None)


def _send(
    server: RenpyBoxMcpServer,
    method: str,
    path: str,
    body: JsonDict,
) -> JsonDict:
    return server.request(method, path, json_body=body)


def _tool_project_info(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    del arguments
    return _get(server, "/api/project")


def _tool_list_snapshots(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    return _get(server, "/api/extract/snapshots", _query_params(arguments, ("language",)))


def _tool_restore_snapshot(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    body = _pick(arguments, ("snapshot_id", "language"))
    return _send(server, "POST", "/api/extract/snapshots/restore", body)


def _tool_extract_tl(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    body = _pick(
        arguments,
        (
            "project_key",
            "game_dir",
            "exe_path",
            "language",
            "use_official",
            "use_custom",
            "supplement_mode",
            "skip_hook_files",
            "filter_suspicious_bool_expr",
            "auto_merge_cleanup",
        ),
    )
    _apply_project_defaults(body, arguments, project_key=True)
    return _send(server, "POST", "/api/extract-to-tl/extract", body)


def _tool_scan_preserve(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    body = _pick(arguments, ("project_key", "output_folder", "confirm", "rows"))
    _apply_project_defaults(body, arguments, project_key=True, output_folder=True)
    return _send(server, "POST", "/api/lexicon/preserve/rescan-variables", body)


def _tool_estimate_glossary(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    body = _pick(
        arguments,
        (
            "project_key",
            "output_folder",
            "confirm",
            "rows",
            "character_only",
            "resume",
            "force",
        ),
    )
    _apply_project_defaults(body, arguments, project_key=True, output_folder=True)
    return _send(server, "POST", "/api/lexicon/glossary/estimate-candidates", body)


def _tool_extract_glossary(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    body = _pick(
        arguments,
        ("project_key", "output_folder", "confirm", "rows", "resume", "force"),
    )
    _apply_project_defaults(body, arguments, project_key=True, output_folder=True)
    return _send(server, "POST", "/api/lexicon/glossary/scan-candidates", body)


def _tool_get_glossary(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    del arguments
    return _get(server, "/api/workbench/glossary")


def _tool_upsert_glossary(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    body = _pick(arguments, ("storage_key", "revision", "rows", "enabled", "candidate_ids"))
    return _send(server, "PATCH", "/api/workbench/glossary", body)


def _tool_get_workbench(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    del arguments
    return _get(server, "/api/workbench")


def _tool_upsert_characters(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    body = _pick(arguments, ("storage_key", "revision", "card", "cards", "strategy"))
    return _send(server, "POST", "/api/workbench/characters/upsert", body)


def _tool_characters_from_worldbook(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    body = _pick(
        arguments,
        (
            "storage_key",
            "revision",
            "preview",
            "strategy",
            "refine",
            "worldbook",
            "cards",
        ),
    )
    return _send(server, "POST", "/api/workbench/characters/from-worldbook", body)


def _tool_update_worldbook(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    body = _pick(arguments, ("storage_key", "revision", "worldbook", "worldbook_enabled"))
    return _send(server, "PATCH", "/api/workbench/worldbook", body)


def _tool_job_status(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    job_id = str(arguments.get("job_id") or "").strip()
    if not job_id:
        return _error_result("缺少 job_id")
    return _get(server, f"/api/jobs/{quote(job_id, safe='')}")


def _tool_list_llm_traces(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    return _get(
        server,
        "/api/system/llm-traces",
        _query_params(arguments, ("limit", "caller", "status")),
    )


def _tool_get_llm_trace(server: RenpyBoxMcpServer, arguments: JsonDict) -> JsonDict:
    trace_id = str(arguments.get("trace_id") or "").strip()
    if not trace_id:
        return _error_result("缺少 trace_id")
    return _get(server, f"/api/system/llm-traces/{quote(trace_id, safe='')}")


_PROJECT_KEY_PROP = {
    "type": "string",
    "description": "项目键。省略时使用环境变量 RENPYBOX_PROJECT_KEY；都空则由后端按当前绑定项目处理。",
}
_OUTPUT_FOLDER_PROP = {
    "type": "string",
    "description": "输出目录。省略时使用环境变量 RENPYBOX_OUTPUT_FOLDER。",
}
_STORAGE_KEY_PROP = {
    "type": "string",
    "description": "工作台 storage_key，来自 renpybox_get_workbench / renpybox_get_glossary。",
}
_REVISION_PROP = {
    "type": "integer",
    "minimum": 0,
    "description": "工作台 revision。写入时建议带上，避免覆盖并发修改。",
}

TOOL_SPECS: list[JsonDict] = [
    {
        "name": "renpybox_project_info",
        "description": "读取当前绑定的 Ren'Py 项目路径信息。对应 GET /api/project，返回最终结果而非任务句柄。",
        "inputSchema": _schema(),
        "handler": _tool_project_info,
        "route": "GET /api/project",
    },
    {
        "name": "renpybox_list_snapshots",
        "description": "列出当前项目的 tl 快照，按创建时间倒序。对应 GET /api/extract/snapshots。返回最终结果。",
        "inputSchema": _schema(
            {
                "language": {
                    "type": "string",
                    "description": "语言目录名。省略则返回全部语言的快照。",
                }
            }
        ),
        "handler": _tool_list_snapshots,
        "route": "GET /api/extract/snapshots",
    },
    {
        "name": "renpybox_restore_snapshot",
        "description": (
            "回档指定 tl 快照。对应 POST /api/extract/snapshots/restore。"
            "会改写 game/tl 下的译文文件；回档前会自动再打一份 pre_restore 快照。"
            "同步接口，返回最终结果而非任务句柄。"
        ),
        "inputSchema": _schema(
            {
                "snapshot_id": {"type": "string", "description": "要回档的快照 id。"},
                "language": {"type": "string", "description": "语言目录名。省略则由后端按快照处理。"},
            },
            ["snapshot_id"],
        ),
        "handler": _tool_restore_snapshot,
        "route": "POST /api/extract/snapshots/restore",
    },
    {
        "name": "renpybox_extract_tl",
        "description": (
            "启动抽取到 TL 的后台任务。对应 POST /api/extract-to-tl/extract。"
            "若目标语言已有有效译文则走增量抽取；配置 renpy_incremental_in_place 为真时原地写回 tl/<lang>。"
            "会改写 game/tl 目录，成功前会打快照。返回任务句柄 {job: ...}，需用 renpybox_job_status 查询进度。"
        ),
        "inputSchema": _schema(
            {
                "project_key": _PROJECT_KEY_PROP,
                "game_dir": {"type": "string", "description": "游戏目录、项目根或 EXE 路径。省略则用当前绑定项目。"},
                "exe_path": {"type": "string", "description": "官方抽取用的游戏可执行文件。"},
                "language": {"type": "string", "description": "语言目录名，默认 chinese。"},
                "use_official": {"type": "boolean"},
                "use_custom": {"type": "boolean"},
                "supplement_mode": {"type": "string", "description": "precise 或 aggressive。"},
                "skip_hook_files": {"type": "boolean"},
                "filter_suspicious_bool_expr": {"type": "boolean"},
                "auto_merge_cleanup": {"type": "boolean"},
            }
        ),
        "handler": _tool_extract_tl,
        "route": "POST /api/extract-to-tl/extract",
    },
    {
        "name": "renpybox_scan_preserve",
        "description": (
            "扫描禁翻变量并合并进禁翻表后保存。对应 POST /api/lexicon/preserve/rescan-variables。"
            "会改写 text_preserve_data；后端要求 confirm=true，本工具不会代为确认。"
            "返回任务句柄 {job: ...}，需用 renpybox_job_status 查询。"
        ),
        "inputSchema": _schema(
            {
                "project_key": _PROJECT_KEY_PROP,
                "output_folder": _OUTPUT_FOLDER_PROP,
                "confirm": {
                    "type": "boolean",
                    "description": "必须显式传 true，否则后端返回 400。",
                },
                "rows": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "可选的当前禁翻表草稿。",
                },
            }
        ),
        "handler": _tool_scan_preserve,
        "route": "POST /api/lexicon/preserve/rescan-variables",
    },
    {
        "name": "renpybox_estimate_glossary",
        "description": (
            "术语提取前的 dry-run 预估：只统计分块与请求量，不发起模型请求、不改词库。"
            "对应 POST /api/lexicon/glossary/estimate-candidates。同步返回最终结果。"
        ),
        "inputSchema": _schema(
            {
                "project_key": _PROJECT_KEY_PROP,
                "output_folder": _OUTPUT_FOLDER_PROP,
                "character_only": {"type": "boolean"},
                "resume": {"type": "boolean"},
                "force": {"type": "boolean"},
                "confirm": {"type": "boolean"},
                "rows": {"type": "array", "items": {"type": "object"}},
            }
        ),
        "handler": _tool_estimate_glossary,
        "route": "POST /api/lexicon/glossary/estimate-candidates",
    },
    {
        "name": "renpybox_extract_glossary",
        "description": (
            "用 Agent 扫描术语候选并写入项目词库。对应 POST /api/lexicon/glossary/scan-candidates。"
            "会改写术语候选，并可能产生模型费用。后端要求 confirm=true，本工具不会代为确认。"
            "返回任务句柄 {job: ...}，需用 renpybox_job_status 查询。"
        ),
        "inputSchema": _schema(
            {
                "project_key": _PROJECT_KEY_PROP,
                "output_folder": _OUTPUT_FOLDER_PROP,
                "confirm": {
                    "type": "boolean",
                    "description": "必须显式传 true，否则后端返回 400。",
                },
                "rows": {"type": "array", "items": {"type": "object"}},
                "resume": {"type": "boolean"},
                "force": {"type": "boolean"},
            }
        ),
        "handler": _tool_extract_glossary,
        "route": "POST /api/lexicon/glossary/scan-candidates",
    },
    {
        "name": "renpybox_get_glossary",
        "description": "读取当前项目的正式术语和未确认候选。对应 GET /api/workbench/glossary。返回最终结果。",
        "inputSchema": _schema(),
        "handler": _tool_get_glossary,
        "route": "GET /api/workbench/glossary",
    },
    {
        "name": "renpybox_upsert_glossary",
        "description": (
            "按提交的 rows 替换用户见过的词条。对应 PATCH /api/workbench/glossary。"
            "会改写项目术语表。需要 storage_key、revision、rows、enabled；"
            "请先调用 renpybox_get_glossary 取得版本字段。同步返回最终结果。"
        ),
        "inputSchema": _schema(
            {
                "storage_key": {**_STORAGE_KEY_PROP, "description": "来自 GET /api/workbench/glossary 的 storage_key。"},
                "revision": _REVISION_PROP,
                "rows": {"type": "array", "items": {"type": "object"}},
                "enabled": {"type": "boolean"},
                "candidate_ids": {"type": "array", "items": {"type": "string"}},
            },
            ["storage_key", "revision", "rows", "enabled"],
        ),
        "handler": _tool_upsert_glossary,
        "route": "PATCH /api/workbench/glossary",
    },
    {
        "name": "renpybox_get_workbench",
        "description": "读取当前项目的世界观、角色卡与未应用草稿。对应 GET /api/workbench。返回最终结果。",
        "inputSchema": _schema(),
        "handler": _tool_get_workbench,
        "route": "GET /api/workbench",
    },
    {
        "name": "renpybox_upsert_characters",
        "description": (
            "新增或更新一张或多张角色卡。对应 POST /api/workbench/characters/upsert。"
            "会改写正式角色卡。提供 card 或 cards；strategy 为 merge / skip / overwrite。"
            "同步返回最终结果。"
        ),
        "inputSchema": _schema(
            {
                "storage_key": _STORAGE_KEY_PROP,
                "revision": _REVISION_PROP,
                "card": {"type": "object", "description": "单张角色卡，必须含非空 name。"},
                "cards": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "多张角色卡。",
                },
                "strategy": {
                    "type": "string",
                    "enum": ["merge", "skip", "overwrite"],
                    "description": "冲突策略，默认 overwrite。",
                },
            }
        ),
        "handler": _tool_upsert_characters,
        "route": "POST /api/workbench/characters/upsert",
    },
    {
        "name": "renpybox_characters_from_worldbook",
        "description": (
            "从世界观补建缺失角色卡。对应 POST /api/workbench/characters/from-worldbook。"
            "preview 默认为 true，只返回预览；preview=false 会写入角色卡。"
            "未提供已预览 cards 时可能调用模型并产生费用。同步返回最终结果。"
        ),
        "inputSchema": _schema(
            {
                "storage_key": _STORAGE_KEY_PROP,
                "revision": _REVISION_PROP,
                "preview": {"type": "boolean", "description": "默认 true，仅预览不落盘。"},
                "strategy": {"type": "string", "enum": ["merge", "skip", "overwrite"]},
                "refine": {"type": "boolean", "description": "为 true 时可能追加模型润色，产生费用。"},
                "worldbook": {"type": "object", "additionalProperties": {"type": "string"}},
                "cards": {"type": "array", "items": {"type": "object"}},
            }
        ),
        "handler": _tool_characters_from_worldbook,
        "route": "POST /api/workbench/characters/from-worldbook",
    },
    {
        "name": "renpybox_update_worldbook",
        "description": (
            "局部更新世界观字段和启用开关，不覆盖角色卡。对应 PATCH /api/workbench/worldbook。"
            "会改写世界观资料。同步返回最终结果。"
        ),
        "inputSchema": _schema(
            {
                "storage_key": _STORAGE_KEY_PROP,
                "revision": _REVISION_PROP,
                "worldbook": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "要更新的世界观字段。",
                },
                "worldbook_enabled": {"type": "boolean"},
            }
        ),
        "handler": _tool_update_worldbook,
        "route": "PATCH /api/workbench/worldbook",
    },
    {
        "name": "renpybox_job_status",
        "description": "按任务 id 查询后台任务状态与结果。对应 GET /api/jobs/{job_id}。返回最终快照。",
        "inputSchema": _schema(
            {"job_id": {"type": "string", "description": "启动长任务时返回的 job.id。"}},
            ["job_id"],
        ),
        "handler": _tool_job_status,
        "route": "GET /api/jobs/{job_id}",
    },
    {
        "name": "renpybox_list_llm_traces",
        "description": (
            "列出最近的 LLM 调用摘要，不含思考过程和返回正文。"
            "对应 GET /api/system/llm-traces。返回最终结果。"
        ),
        "inputSchema": _schema(
            {
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "description": "默认 50。"},
                "caller": {"type": "string"},
                "status": {"type": "string", "description": "running / ok / warning / error。"},
            }
        ),
        "handler": _tool_list_llm_traces,
        "route": "GET /api/system/llm-traces",
    },
    {
        "name": "renpybox_get_llm_trace",
        "description": (
            "读取单条 LLM 调用的完整记录，含输入预览、思考和返回正文。"
            "对应 GET /api/system/llm-traces/{trace_id}。返回最终结果。"
        ),
        "inputSchema": _schema(
            {"trace_id": {"type": "string", "description": "trace 摘要里的 trace_id。"}},
            ["trace_id"],
        ),
        "handler": _tool_get_llm_trace,
        "route": "GET /api/system/llm-traces/{trace_id}",
    },
]

TOOL_BY_NAME = {spec["name"]: spec for spec in TOOL_SPECS}


def serve(stdin=None, stdout=None) -> None:
    _configure_stdio()
    reader = stdin or sys.stdin
    writer = stdout or sys.stdout
    server = RenpyBoxMcpServer()
    _log(f"[renpybox-mcp] forwarding to {server.base_url}")
    try:
        for raw in reader:
            response = server.handle_line(raw)
            if response is None:
                continue
            writer.write(response + "\n")
            writer.flush()
    finally:
        server.close()


def main() -> None:
    serve()


if __name__ == "__main__":
    main()
