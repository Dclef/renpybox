import json
import os
import re
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from scripts.renpybox_mcp import server as mcp_server


ROOT = Path(__file__).resolve().parents[2]
SERVER_PATH = ROOT / "scripts" / "renpybox_mcp" / "server.py"
README_PATH = ROOT / "scripts" / "renpybox_mcp" / "README.md"


def _rpc(method, params=None, request_id=1):
    message = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    return message


def _make_server(handler):
    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport, base_url="http://renpybox.test")
    return mcp_server.RenpyBoxMcpServer(client=client, base_url="http://renpybox.test")


def _readme_tool_names():
    names = []
    for line in README_PATH.read_text(encoding="utf-8").splitlines():
        match = re.match(r"\| `(renpybox_[a-z0-9_]+)` \|", line)
        if match:
            names.append(match.group(1))
    return names


def _repo_version():
    raw = (ROOT / "version.txt").read_text(encoding="utf-8").strip().lstrip("\ufeff")
    if raw[:1] in {"v", "V"}:
        raw = raw[1:]
    return raw.strip()


def test_initialize_echoes_protocol_and_capabilities():
    server = mcp_server.RenpyBoxMcpServer(
        client=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(500))),
        base_url="http://renpybox.test",
    )
    try:
        echoed = server.handle_message(
            _rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t"}})
        )
        assert echoed["result"]["protocolVersion"] == "2024-11-05"
        assert echoed["result"]["capabilities"] == {"tools": {"listChanged": False}}
        assert echoed["result"]["serverInfo"]["name"] == "renpybox"
        expected_version = _repo_version()
        assert expected_version
        assert echoed["result"]["serverInfo"]["version"] == expected_version
        assert echoed["result"]["serverInfo"]["version"] != "0.9.18"

        defaulted = server.handle_message(_rpc("initialize", {"capabilities": {}}))
        assert defaulted["result"]["protocolVersion"] == "2025-06-18"
    finally:
        server.client.close()


def test_initialized_notification_is_silent_and_ping_returns_empty():
    server = mcp_server.RenpyBoxMcpServer(
        client=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(500))),
        base_url="http://renpybox.test",
    )
    try:
        assert server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
        assert server.handle_line('{"jsonrpc":"2.0","method":"notifications/initialized"}') is None
        pong = server.handle_message(_rpc("ping"))
        assert pong["result"] == {}
    finally:
        server.client.close()


def test_tools_list_matches_readme_and_json_schema():
    server = mcp_server.RenpyBoxMcpServer(
        client=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(500))),
        base_url="http://renpybox.test",
    )
    try:
        listed = server.handle_message(_rpc("tools/list"))
        tools = listed["result"]["tools"]
        names = [tool["name"] for tool in tools]
        assert names == _readme_tool_names()
        assert names == [spec["name"] for spec in mcp_server.TOOL_SPECS]
        for tool in tools:
            assert tool["name"]
            assert tool["description"]
            schema = tool["inputSchema"]
            assert schema["type"] == "object"
            assert isinstance(schema["properties"], dict)
            assert isinstance(schema["required"], list)
            assert schema["additionalProperties"] is False
            for key in schema["required"]:
                assert key in schema["properties"]
    finally:
        server.client.close()


def test_forwards_get_query_post_body_and_path_params(monkeypatch):
    captured = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = None
        if request.content:
            payload = json.loads(request.content.decode("utf-8"))
        captured.append(
            {
                "method": request.method,
                "path": request.url.path,
                "params": dict(request.url.params),
                "json": payload,
            }
        )
        return httpx.Response(200, json={"ok": True, "path": request.url.path})

    monkeypatch.delenv("RENPYBOX_PROJECT_KEY", raising=False)
    monkeypatch.delenv("RENPYBOX_OUTPUT_FOLDER", raising=False)
    server = _make_server(handler)
    try:
        traces = server.handle_message(
            _rpc(
                "tools/call",
                {
                    "name": "renpybox_list_llm_traces",
                    "arguments": {"limit": 7, "caller": "extractor", "status": "error"},
                },
            )
        )
        assert traces["result"]["isError"] is False

        extracted = server.handle_message(
            _rpc(
                "tools/call",
                {
                    "name": "renpybox_extract_glossary",
                    "arguments": {
                        "project_key": "demo-key",
                        "output_folder": "D:/out",
                        "confirm": True,
                        "resume": False,
                        "force": True,
                    },
                },
            )
        )
        assert extracted["result"]["isError"] is False

        job = server.handle_message(
            _rpc("tools/call", {"name": "renpybox_job_status", "arguments": {"job_id": "job-42"}})
        )
        assert job["result"]["isError"] is False
    finally:
        server.client.close()

    assert captured[0] == {
        "method": "GET",
        "path": "/api/system/llm-traces",
        "params": {"limit": "7", "caller": "extractor", "status": "error"},
        "json": None,
    }
    assert captured[1]["method"] == "POST"
    assert captured[1]["path"] == "/api/lexicon/glossary/scan-candidates"
    assert captured[1]["json"] == {
        "project_key": "demo-key",
        "output_folder": "D:/out",
        "confirm": True,
        "resume": False,
        "force": True,
    }
    assert captured[2]["method"] == "GET"
    assert captured[2]["path"] == "/api/jobs/job-42"
    assert captured[2]["json"] is None


def test_env_defaults_fill_project_key_and_output_folder(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["json"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setenv("RENPYBOX_PROJECT_KEY", "from-env")
    monkeypatch.setenv("RENPYBOX_OUTPUT_FOLDER", "E:/from-env")
    server = _make_server(handler)
    try:
        result = server.handle_message(
            _rpc("tools/call", {"name": "renpybox_estimate_glossary", "arguments": {"resume": True}})
        )
        assert result["result"]["isError"] is False
    finally:
        server.client.close()
    assert captured["json"]["project_key"] == "from-env"
    assert captured["json"]["output_folder"] == "E:/from-env"
    assert captured["json"]["resume"] is True


@pytest.mark.parametrize("status", [400, 500])
def test_http_error_is_returned_as_tool_error(status):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text='{"detail":"backend-said-no"}')

    server = _make_server(handler)
    try:
        result = server.handle_message(
            _rpc("tools/call", {"name": "renpybox_project_info", "arguments": {}})
        )
    finally:
        server.client.close()
    payload = result["result"]
    assert payload["isError"] is True
    text = payload["content"][0]["text"]
    assert str(status) in text
    assert "backend-said-no" in text


def test_connect_error_and_unknown_tool_do_not_raise():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    server = _make_server(handler)
    try:
        failed = server.handle_message(
            _rpc("tools/call", {"name": "renpybox_project_info", "arguments": {}})
        )
        unknown = server.handle_message(
            _rpc("tools/call", {"name": "renpybox_not_a_tool", "arguments": {}})
        )
    finally:
        server.client.close()
    assert failed["result"]["isError"] is True
    assert "连接失败" in failed["result"]["content"][0]["text"]
    assert unknown["result"]["isError"] is True
    assert "renpybox_not_a_tool" in unknown["result"]["content"][0]["text"]


def test_unknown_method_and_parse_error():
    server = mcp_server.RenpyBoxMcpServer(
        client=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(500))),
        base_url="http://renpybox.test",
    )
    try:
        missing = server.handle_message(_rpc("no/such"))
        assert missing["error"]["code"] == -32601
        parsed = json.loads(server.handle_line("{not-json"))
        assert parsed["error"]["code"] == -32700
        assert parsed["id"] is None
    finally:
        server.client.close()


def test_stdio_subprocess_initialize_and_tools_list():
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.Popen(
        [sys.executable, str(SERVER_PATH)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=str(ROOT),
        env=env,
        text=True,
        encoding="utf-8",
    )
    assert proc.stdin is not None
    assert proc.stdout is not None
    try:
        proc.stdin.write(json.dumps(_rpc("initialize", {"protocolVersion": "2025-06-18"}), ensure_ascii=False) + "\n")
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        proc.stdin.write(json.dumps(_rpc("tools/list", request_id=2), ensure_ascii=False) + "\n")
        proc.stdin.flush()
        init_line = proc.stdout.readline()
        list_line = proc.stdout.readline()
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)

    init = json.loads(init_line)
    listed = json.loads(list_line)
    assert init["jsonrpc"] == "2.0"
    assert init["id"] == 1
    assert init["result"]["protocolVersion"] == "2025-06-18"
    assert init["result"]["serverInfo"]["version"] == _repo_version()
    assert listed["jsonrpc"] == "2.0"
    assert listed["id"] == 2
    assert [tool["name"] for tool in listed["result"]["tools"]] == _readme_tool_names()
