"""Sidecar 本地令牌鉴权、CORS 白名单与 MCP 自动取令牌测试。"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from api.app import create_app
from api.auth import (
    SIDECAR_TOKEN_ENV,
    SIDECAR_TOKEN_HEADER,
    allowed_cors_origins,
)
from scripts.renpybox_mcp import server as mcp_server


def _build_sidecar_client(monkeypatch: pytest.MonkeyPatch, token: str | None) -> TestClient:
    if token is None:
        monkeypatch.delenv(SIDECAR_TOKEN_ENV, raising=False)
    else:
        monkeypatch.setenv(SIDECAR_TOKEN_ENV, token)
    app = create_app()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_cors_origins(),
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", SIDECAR_TOKEN_HEADER],
    )
    return TestClient(app)


def test_http_auth_enforced_when_token_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    token = "test-secret-token-123456"
    with _build_sidecar_client(monkeypatch, token) as client:
        # /health 保持可探活
        assert client.get("/health").status_code == 200
        # 缺少或错误令牌均拒绝
        assert client.get("/api/version").status_code == 401
        assert client.get("/api/version", headers={SIDECAR_TOKEN_HEADER: "wrong"}).status_code == 401
        # 非媒体只读接口不得通过 query 参数绕过
        assert client.get(f"/api/version?token={token}").status_code == 401
        # 携带正确请求头放行
        ok = client.get("/api/version", headers={SIDECAR_TOKEN_HEADER: token})
        assert ok.status_code == 200
        assert "app_version" in ok.json()


def test_media_asset_endpoint_accepts_query_token(monkeypatch: pytest.MonkeyPatch) -> None:
    token = "media-secret-token"
    with _build_sidecar_client(monkeypatch, token) as client:
        # 无令牌 -> 401；带 query 令牌后通过鉴权进入路由校验（400/404/409 而非 401）
        for route in (
            "/api/proofreading/asset?path=images/a.png",
            "/api/story-blueprint/asset?path=images/a.png",
            "/api/studio/asset?path=images/a.png",
        ):
            assert client.get(route).status_code == 401
            res = client.get(f"{route}&token={token}")
            assert res.status_code != 401, f"{route} should allow query token"


def test_websocket_auth_enforced_when_token_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    token = "ws-secret-token"
    with _build_sidecar_client(monkeypatch, token) as client:
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws"):
                pass
        assert exc_info.value.code == 4401

        with pytest.raises(WebSocketDisconnect) as bad_info:
            with client.websocket_connect("/ws?token=wrong"):
                pass
        assert bad_info.value.code == 4401

        with client.websocket_connect(f"/ws?token={token}") as ws:
            hello = ws.receive_json()
            assert hello["type"] == "hello"

        with client.websocket_connect("/ws", headers={SIDECAR_TOKEN_HEADER: token}) as ws:
            hello = ws.receive_json()
            assert hello["type"] == "hello"


def test_cors_blocks_untrusted_external_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RENPYBOX_ALLOWED_ORIGINS", raising=False)
    monkeypatch.delenv("RENPYBOX_WEB_PORT", raising=False)
    with _build_sidecar_client(monkeypatch, "cors-token") as client:
        evil = client.options(
            "/api/version",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert evil.headers.get("access-control-allow-origin") is None

        local = client.options(
            "/api/version",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": SIDECAR_TOKEN_HEADER,
            },
        )
        assert local.status_code == 200
        assert local.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"


def test_mcp_server_reads_token_file_and_forwards_header(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("RENPYBOX_API_TOKEN", raising=False)
    monkeypatch.delenv("RENPYBOX_SIDECAR_TOKEN", raising=False)
    monkeypatch.setenv("RENPYBOX_APP_ROOT", str(tmp_path))
    (tmp_path / ".sidecar_token").write_text("file-token-xyz\n", encoding="utf-8")

    seen_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://renpybox.test")
    server = mcp_server.RenpyBoxMcpServer(client=client, base_url="http://renpybox.test")
    try:
        res = server.request("GET", "/api/project")
        assert res["isError"] is False
        assert seen_headers[0].get("x-renpybox-token") == "file-token-xyz"
    finally:
        client.close()
