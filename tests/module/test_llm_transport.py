"""共用 LLMTransport 底座与 AgentRequester 代理转发回归测试。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from base.Base import Base
from module.Agent.AgentRequester import AgentRequester
from module.Config import Config
from module.Engine.LLMTransport import (
    ANTHROPIC_AGENT_THINKING_BUDGETS,
    build_anthropic_thinking_payload,
    build_google_thinking_config,
    build_user_agent,
    close_client_safely,
    is_client_closed,
    normalize_thinking_level,
)


def test_user_agent_is_well_formed() -> None:
    ua = build_user_agent("0.10.2")
    assert ua == "RenpyBox/0.10.2 (https://github.com/dclef/RenpyBox)"
    assert ua.count("(") == ua.count(")") == 1


def test_normalize_thinking_level_handles_legacy_shapes() -> None:
    assert normalize_thinking_level(True) == "HIGH"
    assert normalize_thinking_level(False) == "OFF"
    assert normalize_thinking_level({"level": "medium"}) == "MEDIUM"
    assert normalize_thinking_level("invalid") == "OFF"


def test_google_and_anthropic_thinking_helpers() -> None:
    class _ThinkingLevel:
        MINIMAL = "MINIMAL"
        LOW = "LOW"
        MEDIUM = "MEDIUM"
        HIGH = "HIGH"

    class _ThinkingConfig:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    fake_types = SimpleNamespace(ThinkingLevel=_ThinkingLevel, ThinkingConfig=_ThinkingConfig)

    g3 = build_google_thinking_config(fake_types, "gemini-3.1-pro", "MEDIUM", mode="translation")
    assert g3.kwargs == {"thinking_level": "MEDIUM", "include_thoughts": True}

    g25 = build_google_thinking_config(fake_types, "gemini-2.5-flash", "LOW", mode="translation")
    assert g25.kwargs == {"thinking_budget": 384, "include_thoughts": True}

    g_agent = build_google_thinking_config(fake_types, "gemini-2.5-pro", "MAX", mode="agent")
    assert g_agent.kwargs == {"thinking_level": "HIGH", "include_thoughts": True}

    assert build_google_thinking_config(fake_types, "gemini-1.5-pro", "HIGH", mode="agent") is None

    claude_off = build_anthropic_thinking_payload("claude-3-7-sonnet", "OFF")
    assert claude_off == {"type": "disabled"}
    claude_high = build_anthropic_thinking_payload(
        "claude-sonnet-4-0",
        "HIGH",
        budgets=ANTHROPIC_AGENT_THINKING_BUDGETS,
    )
    assert claude_high == {"type": "enabled", "budget_tokens": 4096}
    assert build_anthropic_thinking_payload("claude-3-5-haiku", "HIGH") is None


def test_client_closed_and_close_helpers() -> None:
    closed_flag = {"closed": False}

    class _Inner:
        is_closed = True

    class _Wrapped:
        _client = _Inner()

        def close(self):
            closed_flag["closed"] = True

    wrapped = _Wrapped()
    assert is_client_closed(None) is True
    assert is_client_closed(wrapped) is True
    close_client_safely(wrapped)
    assert closed_flag["closed"] is True


def test_agent_requester_forwards_proxy_and_invalidates_pool_on_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    AgentRequester.close_all_clients()
    AgentRequester._last_proxy_url = ""

    created_proxies: list[str | None] = []
    closed_clients: list[str] = []

    def fake_create_httpx(proxy_url, timeout, *, verify=True):
        created_proxies.append(proxy_url)
        return SimpleNamespace(proxy_url=proxy_url, timeout=timeout, verify=verify)

    class _FakeOpenAI:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.is_closed = False

        def close(self):
            self.is_closed = True
            closed_clients.append(str(self.kwargs["http_client"].proxy_url))

    monkeypatch.setattr("module.Agent.AgentRequester.create_observed_httpx_client", fake_create_httpx)
    monkeypatch.setattr("module.Agent.AgentRequester.openai.OpenAI", _FakeOpenAI)

    config = Config()
    config.proxy_enable = True
    config.proxy_url = "http://127.0.0.1:7890"
    platform = {
        "api_url": "https://api.example.invalid/v1",
        "api_key": ["sk-test"],
        "api_format": Base.APIFormat.OPENAI,
        "model": "gpt-4o",
    }

    requester = AgentRequester(config, platform)
    c1 = requester._get_client()
    assert created_proxies == ["http://127.0.0.1:7890"]
    assert c1.kwargs["http_client"].proxy_url == "http://127.0.0.1:7890"
    assert requester._get_client() is c1

    # 切换代理地址后必须作废旧连接池并重建新代理客户端
    config.proxy_url = "http://127.0.0.1:7891"
    c2 = requester._get_client()
    assert c2 is not c1
    assert closed_clients == ["http://127.0.0.1:7890"]
    assert c2.kwargs["http_client"].proxy_url == "http://127.0.0.1:7891"

    AgentRequester.close_all_clients()
    AgentRequester._last_proxy_url = ""
