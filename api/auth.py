"""本地 sidecar 访问令牌校验与 CORS 白名单配置。

桌面端启动 sidecar 时通过环境变量 ``RENPYBOX_SIDECAR_TOKEN`` 注入一次性随机令牌：
- 未配置该环境变量时（例如本地单元测试、直接运行 sidecar），放行以保持兼容；
- 已配置时，所有 ``/api/*`` HTTP 请求与 ``/ws`` WebSocket 连接必须携带一致令牌，
  阻止浏览器中任意第三方网页跨源探测或操纵本地后端。
"""

from __future__ import annotations

import hmac
import os
from typing import Iterable

from fastapi import WebSocket
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers, QueryParams
from starlette.types import ASGIApp, Receive, Scope, Send

SIDECAR_TOKEN_ENV = "RENPYBOX_SIDECAR_TOKEN"
SIDECAR_TOKEN_HEADER = "X-RenpyBox-Token"
SIDECAR_TOKEN_QUERY = "token"
SIDECAR_TOKEN_FILENAME = ".sidecar_token"

# 浏览器 <img> / <video> 等媒体标签无法附加自定义请求头，仅对这些只读资源 GET 路由允许 query 令牌。
QUERY_TOKEN_GET_PATHS = frozenset({
    "/api/proofreading/asset",
    "/api/story-blueprint/asset",
    "/api/studio/asset",
    "/api/agent/uploads",
})


def configured_sidecar_token() -> str:
    return str(os.environ.get(SIDECAR_TOKEN_ENV) or "").strip()


def verify_sidecar_token(provided: str | None, expected: str) -> bool:
    if not expected:
        return True
    if not provided or not isinstance(provided, str):
        return False
    return hmac.compare_digest(provided.strip().encode("utf-8"), expected.encode("utf-8"))


def allowed_cors_origins(extra_origins: Iterable[str] = ()) -> list[str]:
    """返回允许跨域访问 sidecar 的本地源白名单（不再使用通配符 ``*``）。"""
    configured = str(os.environ.get("RENPYBOX_ALLOWED_ORIGINS") or "").strip()
    if configured:
        origins = [item.strip() for item in configured.split(",") if item.strip()]
    else:
        web_port = str(os.environ.get("RENPYBOX_WEB_PORT") or "5173").strip() or "5173"
        origins = [
            f"http://127.0.0.1:{web_port}",
            f"http://localhost:{web_port}",
            # Electron 打包后以 file:// 加载渲染进程，Chromium 发送 Origin: null；
            # 配合一次性随机 X-RenpyBox-Token，第三方 sandboxed iframe 依然无法通过鉴权。
            "null",
        ]
    for item in extra_origins:
        text = str(item or "").strip()
        if text and text not in origins:
            origins.append(text)
    return origins


def is_protected_http_path(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


class SidecarAuthMiddleware:
    """纯 ASGI 鉴权中间件，避免 BaseHTTPMiddleware 额外的任务组与事件循环让出。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        expected = configured_sidecar_token()
        method = str(scope.get("method") or "")
        path = str(scope.get("path") or "")
        if not expected or method == "OPTIONS" or not is_protected_http_path(path):
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        provided = headers.get(SIDECAR_TOKEN_HEADER)
        if not provided and method == "GET" and path in QUERY_TOKEN_GET_PATHS:
            query = QueryParams(scope.get("query_string", b""))
            provided = query.get(SIDECAR_TOKEN_QUERY)

        if not verify_sidecar_token(provided, expected):
            response = JSONResponse(
                status_code=401,
                content={"detail": "缺少或无效的本地访问令牌"},
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)


def verify_sidecar_websocket(websocket: WebSocket) -> bool:
    expected = configured_sidecar_token()
    if not expected:
        return True
    provided = websocket.headers.get(SIDECAR_TOKEN_HEADER) or websocket.query_params.get(SIDECAR_TOKEN_QUERY)
    return verify_sidecar_token(provided, expected)
