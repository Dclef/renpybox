import io
from types import SimpleNamespace

from PIL import Image

from base.Base import Base
from module.Agent import AgentRequester as AgentRequesterModule
from module.Agent.AgentImage import prepare_image
from module.Agent.AgentRequester import AgentRequester
from module.Agent.AgentService import AgentService
from module.Agent.ToolDispatcher import ToolDispatcher
from module.Agent.types import AgentToolCall
from module.Config import Config
from module.Engine.LlmTrace import get_llm_trace_store
from module.Engine.TaskRequester import TaskRequester


def _requester() -> AgentRequester:
    config = Config()
    platform = {
        "api_key": ["test-key"],
        "api_url": "https://example.invalid/v1",
        "api_format": Base.APIFormat.OPENAI,
        "model": "test-model",
    }
    return AgentRequester(config, platform)


def test_openai_tool_payload_and_response_are_non_streaming(monkeypatch) -> None:
    requester = _requester()
    observed = {}
    function_call = SimpleNamespace(
        id="call-1",
        function=SimpleNamespace(name="get_project_info", arguments="{}"),
    )
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **kwargs: (
                    observed.update(kwargs)
                    or SimpleNamespace(
                        choices=[SimpleNamespace(
                            message=SimpleNamespace(
                                content="已读取",
                                reasoning_content="",
                                tool_calls=[function_call],
                            ),
                        )],
                        usage=SimpleNamespace(prompt_tokens=3, completion_tokens=4),
                    )
                ),
            ),
        ),
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)
    tools = list(ToolDispatcher().tools.values())

    result = requester.request_tools([{"role": "user", "content": "查看项目"}], tools)

    assert result.success is True
    assert result.text == "已读取"
    assert result.tool_calls == [AgentToolCall("call-1", "get_project_info", {})]
    assert observed["tools"][1]["function"]["name"] == "get_project_info"
    assert "game_dir" not in observed["tools"][1]["function"]["parameters"].get("properties", {})
    assert "stream" not in observed


def test_openai_official_o_series_uses_completion_token_field(monkeypatch) -> None:
    requester = _requester()
    requester.platform["api_url"] = "https://api.openai.com/v1"
    requester.platform["model"] = "o4-mini"
    observed = {}
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **kwargs: (
                    observed.update(kwargs)
                    or SimpleNamespace(
                        choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=[]))],
                        usage=None,
                    )
                ),
            ),
        ),
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    requester.request_tools([{"role": "user", "content": "hi"}], list(ToolDispatcher().tools.values()))

    assert "max_completion_tokens" in observed
    assert "max_tokens" not in observed


def test_unsupported_platform_is_explicit_and_cancel_isolated() -> None:
    requester = AgentRequester(
        Config(),
        {
            "api_key": ["test-key"],
            "api_url": "http://localhost",
            "api_format": Base.APIFormat.GOOGLEFREE,
            "model": "free",
        },
    )
    result = requester.request_tools([], list(ToolDispatcher().tools.values()))

    assert result.success is False
    assert result.error_code == "UNSUPPORTED_AGENT_PLATFORM"
    requester.cancel()
    assert requester.cancel_event.is_set()
    assert not TaskRequester.CANCEL_EVENT.is_set()


def test_cancelling_requester_does_not_close_another_agent_client(monkeypatch) -> None:
    first = _requester()
    second = _requester()
    closed = []

    class Client:
        def __init__(self, name):
            self.name = name

        def close(self):
            closed.append(self.name)

    monkeypatch.setattr("module.Agent.AgentRequester.openai.OpenAI", lambda **_kwargs: Client("first"))
    first_client = first._get_client()
    monkeypatch.setattr("module.Agent.AgentRequester.openai.OpenAI", lambda **_kwargs: Client("second"))
    second_client = second._get_client()

    assert first_client is not second_client
    first.cancel()
    assert closed == ["first"]
    assert second._get_client() is second_client
    second.cancel()


def test_google_cumulative_stream_emits_only_new_text() -> None:
    requester = _requester()
    received = []

    def chunk(text: str):
        return SimpleNamespace(
            usage_metadata=None,
            candidates=[
                SimpleNamespace(
                    content=SimpleNamespace(
                        parts=[SimpleNamespace(text=text, thought=False)]
                    )
                )
            ],
        )

    class Stream:
        def __init__(self) -> None:
            self.closed = False

        def __iter__(self):
            return iter((chunk("你"), chunk("你好"), chunk("你好")))

        def close(self) -> None:
            self.closed = True

    stream = Stream()
    client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content_stream=lambda **_kwargs: stream,
        )
    )

    result = requester._request_google_stream(
        client,
        [],
        {},
        received.append,
        None,
    )

    assert result.success is True
    assert result.text == "你好"
    assert received == ["你", "好"]
    assert stream.closed is True


def test_output_token_limit_ignores_translation_row_threshold() -> None:
    """token_threshold 是每次翻译的行数上限，不能拿来当 Agent 的输出上限。"""
    requester = _requester()
    requester.config.token_threshold = 20

    assert requester._output_token_limit() >= AgentRequesterModule.AGENT_MIN_OUTPUT_TOKENS


def test_output_token_limit_follows_platform_max_output() -> None:
    """平台里显式配的 max_output_tokens 优先于模型兜底。"""
    requester = _requester()
    requester.platform["max_output_tokens"] = 32_000

    assert requester._output_token_limit() == 32_000


def test_truncated_tool_arguments_are_reported_not_swallowed(monkeypatch) -> None:
    """参数被截断时不能退化成空 dict，否则界面只会显示「缺少必填参数」。"""
    requester = _requester()
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **_kwargs: SimpleNamespace(
                    choices=[SimpleNamespace(
                        finish_reason="length",
                        message=SimpleNamespace(
                            content="",
                            reasoning_content="",
                            tool_calls=[SimpleNamespace(
                                id="call-1",
                                function=SimpleNamespace(
                                    name="write_translation_batch",
                                    arguments='{"translations": [{"src": "a", "dst": "b"',
                                ),
                            )],
                        ),
                    )],
                    usage=None,
                ),
            ),
        ),
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    result = requester.request_tools(
        [{"role": "user", "content": "继续"}],
        list(ToolDispatcher().tools.values()),
    )

    assert result.success is False
    assert result.error_code == "TOOL_ARGUMENTS_TRUNCATED"
    assert str(requester._output_token_limit()) in result.error_message


def test_truncated_stream_arguments_are_reported(monkeypatch) -> None:
    """流式路径同样要识别半截 JSON，不能把它当成空参数。"""
    requester = _requester()

    class Chunk:
        def __init__(self, arguments: str) -> None:
            self.choices = [SimpleNamespace(
                delta=SimpleNamespace(
                    content="",
                    reasoning_content="",
                    tool_calls=[SimpleNamespace(
                        index=0,
                        id="call-1",
                        function=SimpleNamespace(
                            name="write_translation_batch",
                            arguments=arguments,
                        ),
                    )],
                ),
            )]

    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **_kwargs: iter([Chunk('{"translations": [{"src": "a"')]),
            ),
        ),
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    result = requester.request_tools(
        [{"role": "user", "content": "继续"}],
        list(ToolDispatcher().tools.values()),
        on_text_delta=lambda _text: None,
    )

    assert result.success is False
    assert result.error_code == "TOOL_ARGUMENTS_TRUNCATED"


def test_bad_request_on_max_tokens_shrinks_budget_and_retries(monkeypatch) -> None:
    """端点嫌输出上限太大时应当自动减半重试，而不是直接报请求失败。"""
    import httpx

    requester = _requester()
    observed = []

    def bad_request() -> Exception:
        request = httpx.Request("POST", "https://example.invalid/v1/chat/completions")
        return AgentRequesterModule.openai.BadRequestError(
            "max_tokens is too large",
            response=httpx.Response(400, request=request),
            body=None,
        )

    def create(**kwargs):
        observed.append(kwargs)
        if len(observed) == 1:
            raise bad_request()
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=[]))],
            usage=None,
        )

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)
    original = requester._output_token_limit()

    result = requester.request_tools(
        [{"role": "user", "content": "hi"}],
        list(ToolDispatcher().tools.values()),
    )

    assert result.success is True
    assert len(observed) == 2
    assert observed[1]["max_tokens"] < observed[0]["max_tokens"]
    assert requester._output_token_limit() == max(
        AgentRequesterModule.AGENT_MIN_OUTPUT_TOKENS, original // 2
    )


def test_rate_limit_backs_off_between_retries(monkeypatch) -> None:
    """限流时要退避再重试，不能背靠背打两次。"""

    requester = _requester()
    sleeps: list[float] = []
    attempts: list[int] = []

    def create(**kwargs):
        attempts.append(len(attempts) + 1)
        raise RuntimeError("429 Too Many Requests")

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)
    monkeypatch.setattr(
        AgentRequesterModule.time,
        "sleep",
        lambda seconds: sleeps.append(seconds),
    )

    result = requester.request_tools(
        [{"role": "user", "content": "hi"}],
        list(ToolDispatcher().tools.values()),
        record_trace=False,
    )

    assert len(attempts) == 2
    # 退避应当被切成小片，好让停止请求能立刻生效
    assert len(sleeps) > 1
    assert all(step <= requester.BACKOFF_SLICE_SECONDS for step in sleeps)
    assert sum(sleeps) >= requester.RETRY_BACKOFF_SECONDS[0] * 0.9
    assert result.success is False
    assert result.error_code == "RATE_LIMITED"


def test_rate_limit_backoff_stops_immediately_on_cancel(monkeypatch) -> None:
    """退避期间用户点停止，必须立刻返回取消而不是睡完再报错。"""

    requester = _requester()
    sleeps: list[float] = []

    def create(**kwargs):
        # 第一次就限流，模拟一撞上就被用户停掉
        raise RuntimeError("rate limit exceeded")

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        requester.cancel_event.set()

    monkeypatch.setattr(AgentRequesterModule.time, "sleep", fake_sleep)

    result = requester.request_tools(
        [{"role": "user", "content": "hi"}],
        list(ToolDispatcher().tools.values()),
        record_trace=False,
    )

    assert result.success is False
    assert result.error_code == "CANCELLED"
    # 只睡了开头一小片就退出，没有把整段退避睡完
    assert len(sleeps) == 1


def test_context_length_error_is_classified_without_retry(monkeypatch) -> None:
    """上下文超长要立刻返回明确错误码，不能当成限流或普通失败去重试。"""

    requester = _requester()
    attempts: list[int] = []

    def create(**kwargs):
        attempts.append(len(attempts) + 1)
        raise RuntimeError(
            "This model's maximum context length is 8192 tokens. "
            "However, you requested 9000 tokens. Please reduce the length of the messages."
        )

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    result = requester.request_tools(
        [{"role": "user", "content": "hi"}],
        list(ToolDispatcher().tools.values()),
        record_trace=False,
    )

    assert len(attempts) == 1
    assert result.success is False
    assert result.error_code == "CONTEXT_LENGTH_EXCEEDED"
    assert result.error_code != "RATE_LIMITED"
    assert result.error_message


def test_too_many_tokens_is_not_treated_as_rate_limit(monkeypatch) -> None:
    requester = _requester()

    def create(**kwargs):
        raise RuntimeError("prompt is too long: too many tokens in the request")

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    result = requester.request_tools(
        [{"role": "user", "content": "hi"}],
        list(ToolDispatcher().tools.values()),
        record_trace=False,
    )

    assert result.error_code == "CONTEXT_LENGTH_EXCEEDED"


def test_non_rate_limit_error_retries_without_sleep(monkeypatch) -> None:
    """普通异常维持既有行为：立即重试，不引入等待。"""

    requester = _requester()
    sleeps: list[float] = []
    attempts: list[int] = []

    def create(**kwargs):
        attempts.append(len(attempts) + 1)
        raise RuntimeError("temporary network failure")

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)
    monkeypatch.setattr(
        AgentRequesterModule.time,
        "sleep",
        lambda seconds: sleeps.append(seconds),
    )

    result = requester.request_tools(
        [{"role": "user", "content": "hi"}],
        list(ToolDispatcher().tools.values()),
        record_trace=False,
    )

    assert len(attempts) == 2
    assert sleeps == []
    assert result.success is False
    assert result.error_code == "REQUEST_FAILED"


def test_cancelled_request_warns_as_user_cancel() -> None:
    """取消要留下一条 WARNING，原因固定为「用户取消」，不能和空响应混在一起。"""

    requester = _requester()
    requester.cancel_event.set()
    get_llm_trace_store().clear()

    result = requester.request_tools(
        [{"role": "user", "content": "hi"}],
        list(ToolDispatcher().tools.values()),
    )

    assert result.success is False
    assert result.error_code == "CANCELLED"
    traces = get_llm_trace_store().list_recent(caller="agent")
    assert traces
    assert traces[0].status == "warning"
    assert traces[0].warning_reason == "用户取消"
    get_llm_trace_store().clear()


def test_is_rate_limited_recognizes_common_signals() -> None:
    requester = _requester()

    assert requester._is_rate_limited(RuntimeError("429 Too Many Requests")) is True
    assert requester._is_rate_limited(RuntimeError("rate limit exceeded")) is True
    assert requester._is_rate_limited(RuntimeError("resource_exhausted")) is True
    assert requester._is_rate_limited(RuntimeError("connection reset")) is False

    class _RateLimitError(Exception):
        pass

    assert requester._is_rate_limited(_RateLimitError("boom")) is True


def _sample_image():
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), (8, 8, 8)).save(buffer, format="PNG")
    return prepare_image(buffer.getvalue(), name="sample.png")


def _image_message(text: str = "看这张图") -> dict:
    return {
        "role": "user",
        "content": [
            {"type": "text", "text": text},
            {"type": "agent_image", "image": _sample_image()},
        ],
    }


def test_openai_image_message_becomes_image_url_and_string_content_stays(monkeypatch) -> None:
    requester = _requester()
    observed = {}
    image_message = _image_message()
    messages = [
        {"role": "user", "content": "纯文本"},
        image_message,
    ]
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **kwargs: (
                    observed.update(kwargs)
                    or SimpleNamespace(
                        choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=[]))],
                        usage=None,
                    )
                ),
            ),
        ),
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    requester.request_tools(messages, [])

    assert observed["messages"][0]["content"] == "纯文本"
    parts = observed["messages"][1]["content"]
    assert parts[0] == {"type": "text", "text": "看这张图"}
    assert parts[1]["type"] == "image_url"
    assert parts[1]["image_url"]["url"].startswith("data:image/webp;base64,")
    assert image_message["content"][1]["type"] == "agent_image"


def test_anthropic_list_content_becomes_image_block() -> None:
    image_message = _image_message()
    _system, converted = AgentRequester._anthropic_messages([
        {"role": "system", "content": "系统"},
        {"role": "user", "content": "纯文本"},
        image_message,
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{
                "id": "call-1",
                "function": {"name": "get_project_info", "arguments": "{}"},
            }],
        },
    ])

    assert _system == "系统"
    assert converted[0]["content"] == "纯文本"
    assert converted[1]["content"][0] == {"type": "text", "text": "看这张图"}
    assert converted[1]["content"][1]["type"] == "image"
    assert converted[1]["content"][1]["source"]["type"] == "base64"
    assert converted[1]["content"][1]["source"]["media_type"] == "image/webp"
    assert [block["type"] for block in converted[2]["content"]] == ["tool_use"]


def test_anthropic_assistant_list_content_keeps_text_only() -> None:
    image = _sample_image()
    _system, converted = AgentRequester._anthropic_messages([{
        "role": "assistant",
        "content": [
            {"type": "text", "text": "先看"},
            {"type": "agent_image", "image": image},
        ],
        "tool_calls": [{
            "id": "call-1",
            "function": {"name": "view_image", "arguments": "{}"},
        }],
    }])

    texts = [block for block in converted[0]["content"] if block["type"] == "text"]
    assert texts == [{"type": "text", "text": "先看"}]
    assert image.data not in str(texts)


def test_google_list_content_includes_image_part() -> None:
    requester = _requester()
    _system, contents = requester._google_contents([
        {"role": "user", "content": "纯文本"},
        _image_message(),
    ])

    assert _system == ""
    text_only = contents[0]
    text_parts = text_only["parts"] if isinstance(text_only, dict) else text_only.parts
    first = text_parts[0]
    first_text = first["text"] if isinstance(first, dict) else first.text
    assert first_text == "纯文本"

    imaged = contents[1]
    parts = imaged["parts"] if isinstance(imaged, dict) else imaged.parts
    assert len(parts) == 2
    image_part = parts[1]
    if isinstance(image_part, dict):
        assert "inline_data" in image_part
    else:
        assert getattr(image_part, "inline_data", None) is not None


def test_request_text_keeps_string_content(monkeypatch) -> None:
    requester = _requester()
    observed = {}
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **kwargs: (
                    observed.update(kwargs)
                    or SimpleNamespace(
                        choices=[SimpleNamespace(message=SimpleNamespace(content="摘要", tool_calls=[]))],
                        usage=None,
                    )
                ),
            ),
        ),
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    result = requester.request_text([{"role": "user", "content": "摘要这段"}])

    assert result.success is True
    assert result.text == "摘要"
    assert observed["messages"][0]["content"] == "摘要这段"


def test_qwen3_no_think_skips_list_content() -> None:
    requester = _requester()
    requester.platform["model"] = "qwen3-8b"
    requester.thinking_level = "OFF"
    image_message = _image_message("看图")
    payload: dict = {}

    requester._apply_openai_thinking(payload, [image_message])

    assert image_message["content"][0]["text"] == "看图"
    text_messages = [{"role": "user", "content": "你好"}]
    requester._apply_openai_thinking(payload, text_messages)
    assert text_messages[0]["content"].endswith("/no_think")


def _claude_requester(thinking_level: str) -> AgentRequester:
    platform = {
        "api_key": ["test-key"],
        "api_url": "https://example.invalid",
        "api_format": Base.APIFormat.ANTHROPIC,
        "model": "claude-sonnet-4-0",
    }
    return AgentRequester(Config(), platform, thinking_level=thinking_level)


def test_claude_thinking_blocks_go_back_before_tool_use(monkeypatch) -> None:
    # 开思考调工具后，下一次请求要把带签名的思考块原样放回 tool_use 前面，否则会被 400 拒绝。
    requester = _claude_requester("HIGH")
    response = SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking="先看项目", signature="sig-1"),
            SimpleNamespace(type="redacted_thinking", data="opaque"),
            SimpleNamespace(type="tool_use", id="toolu_1", name="get_project_info", input={}),
        ],
        usage=SimpleNamespace(input_tokens=3, output_tokens=4),
        stop_reason="tool_use",
    )
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: response))
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    result = requester.request_tools([{"role": "user", "content": "查看项目"}], [])
    assistant = AgentService._assistant_message(result)
    _system, converted = AgentRequester._anthropic_messages([
        {"role": "user", "content": "查看项目"},
        assistant,
        {"role": "tool", "tool_call_id": "toolu_1", "content": "ok"},
    ])

    assert result.reasoning == "先看项目"
    assert [block["type"] for block in converted[1]["content"]] == ["thinking", "redacted_thinking", "tool_use"]
    assert converted[1]["content"][0]["signature"] == "sig-1"
    assert converted[1]["content"][1]["data"] == "opaque"


def test_thinking_blocks_do_not_leak_to_openai_payload() -> None:
    message = {"role": "assistant", "content": "", "tool_calls": [], "thinking_blocks": [{"type": "thinking"}]}

    converted = AgentRequesterModule._openai_message(message)

    assert "thinking_blocks" not in converted
    assert "thinking_blocks" in message


def test_claude_thinking_budget_meets_api_minimum(monkeypatch) -> None:
    # Anthropic 要求 budget_tokens ≥ 1024 且小于 max_tokens；低档以前给 384 会直接 400。
    for level in ("LOW", "MEDIUM", "HIGH", "MAX"):
        requester = _claude_requester(level)
        requester.platform["max_output_tokens"] = 1024
        observed = {}
        client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: (
            observed.update(kwargs) or SimpleNamespace(content=[], usage=None, stop_reason="end_turn")
        )))
        monkeypatch.setattr(requester, "_get_client", lambda: client)

        requester.request_tools([{"role": "user", "content": "hi"}], [])

        budget = observed["thinking"]["budget_tokens"]
        assert budget >= 1024, level
        assert observed["max_tokens"] > budget, level


def test_agent_trace_records_attempt_ttft_and_http_status(monkeypatch) -> None:
    requester = _requester()
    get_llm_trace_store().clear()
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **_kwargs: SimpleNamespace(
                    status_code=200,
                    choices=[SimpleNamespace(
                        message=SimpleNamespace(content="已读取", reasoning_content="想", tool_calls=[]),
                    )],
                    usage=SimpleNamespace(prompt_tokens=3, completion_tokens=4),
                ),
            ),
        ),
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    result = requester.request_tools([{"role": "user", "content": "查看项目"}], [])
    assert result.success is True
    trace = get_llm_trace_store().list_recent(caller="agent")[0]
    assert trace.attempt == 1
    assert trace.http_status == 200
    assert trace.ttft_ms is not None and trace.ttft_ms >= 0
    get_llm_trace_store().clear()


def test_agent_stream_records_first_token_ttft(monkeypatch) -> None:
    requester = _requester()
    get_llm_trace_store().clear()

    class Chunk:
        def __init__(self) -> None:
            self.choices = [SimpleNamespace(
                delta=SimpleNamespace(content="你好", reasoning_content="", tool_calls=[]),
            )]
            self.usage = None

    class Stream:
        status_code = 200

        def __iter__(self):
            return iter((Chunk(),))

        def close(self) -> None:
            return None

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **_kwargs: Stream())),
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    result = requester.request_tools(
        [{"role": "user", "content": "hi"}],
        [],
        on_text_delta=lambda _text: None,
    )
    assert result.success is True
    assert result.text == "你好"
    trace = get_llm_trace_store().list_recent(caller="agent")[0]
    assert trace.http_status == 200
    assert trace.attempt == 1
    assert trace.ttft_ms is not None and trace.ttft_ms >= 0
    get_llm_trace_store().clear()


def test_agent_retry_records_second_attempt_and_error_status(monkeypatch) -> None:
    requester = _requester()
    get_llm_trace_store().clear()
    calls = {"n": 0}

    def create(**_kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            error = RuntimeError("temporary network failure")
            error.status_code = 503
            raise error
        return SimpleNamespace(
            status_code=200,
            choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=[]))],
            usage=None,
        )

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    result = requester.request_tools([{"role": "user", "content": "hi"}], [])
    assert result.success is True
    trace = get_llm_trace_store().list_recent(caller="agent")[0]
    assert trace.attempt == 2
    assert trace.http_status == 200
    get_llm_trace_store().clear()


def test_agent_nonstream_records_nested_status_and_header_ttft(monkeypatch) -> None:
    import time

    from module.Engine.LlmTrace import note_http_observation

    requester = _requester()
    get_llm_trace_store().clear()

    def create(**_kwargs):
        note_http_observation(200)
        time.sleep(0.06)
        return SimpleNamespace(
            response=SimpleNamespace(status_code=200),
            choices=[SimpleNamespace(
                message=SimpleNamespace(content="已读取", reasoning_content="", tool_calls=[]),
            )],
            usage=None,
        )

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    result = requester.request_tools([{"role": "user", "content": "hi"}], [])
    assert result.success is True
    trace = get_llm_trace_store().list_recent(caller="agent")[0]
    assert trace.http_status == 200
    assert trace.ttft_ms is not None
    assert trace.ttft_ms < 40
    get_llm_trace_store().clear()


def test_agent_nonstream_falls_back_to_elapsed_ttft_without_headers(monkeypatch) -> None:
    requester = _requester()
    get_llm_trace_store().clear()
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **_kwargs: SimpleNamespace(
                    choices=[SimpleNamespace(
                        message=SimpleNamespace(content="ok", tool_calls=[]),
                    )],
                    usage=None,
                ),
            ),
        ),
    )
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    result = requester.request_tools([{"role": "user", "content": "hi"}], [])
    assert result.success is True
    trace = get_llm_trace_store().list_recent(caller="agent")[0]
    assert trace.http_status is None
    assert trace.ttft_ms is not None and trace.ttft_ms >= 0
    get_llm_trace_store().clear()


def test_agent_request_continues_when_httpx_observer_cannot_attach(monkeypatch) -> None:
    from module.Engine.LlmTrace import attach_sdk_http_observer

    requester = _requester()
    get_llm_trace_store().clear()
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **_kwargs: SimpleNamespace(
                    choices=[SimpleNamespace(
                        message=SimpleNamespace(content="ok", tool_calls=[]),
                    )],
                    usage=None,
                ),
            ),
        ),
    )
    assert attach_sdk_http_observer(client) is False
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    result = requester.request_tools([{"role": "user", "content": "hi"}], [])
    assert result.success is True
    trace = get_llm_trace_store().list_recent(caller="agent")[0]
    assert trace.http_status is None
    get_llm_trace_store().clear()


def test_agent_google_stream_records_status_after_lazy_iteration(monkeypatch) -> None:
    from module.Engine.LlmTrace import note_http_observation

    requester = AgentRequester(
        Config(),
        {
            "api_key": ["test-key"],
            "api_url": "https://example.invalid",
            "api_format": Base.APIFormat.GOOGLE,
            "model": "gemini-2.5-flash",
        },
    )
    get_llm_trace_store().clear()

    class Stream:
        def __iter__(self):
            note_http_observation(200)
            yield SimpleNamespace(
                usage_metadata=None,
                candidates=[SimpleNamespace(
                    content=SimpleNamespace(
                        parts=[SimpleNamespace(text="你好", thought=False, function_call=None)],
                    ),
                )],
            )

        def close(self) -> None:
            return None

    client = SimpleNamespace(models=SimpleNamespace(generate_content_stream=lambda **_kwargs: Stream()))
    monkeypatch.setattr(requester, "_get_client", lambda: client)

    result = requester.request_tools(
        [{"role": "user", "content": "hi"}],
        [],
        on_text_delta=lambda _text: None,
    )
    assert result.success is True
    assert result.text == "你好"
    trace = get_llm_trace_store().list_recent(caller="agent")[0]
    assert trace.http_status == 200
    assert trace.ttft_ms is not None and trace.ttft_ms >= 0
    get_llm_trace_store().clear()


def test_agent_ollama_qwen35_uses_reasoning_effort() -> None:
    requester = _requester()
    requester.platform["api_url"] = "http://127.0.0.1:11434/v1"
    requester.platform["model"] = "qwen3.5:9b"

    requester.thinking_level = "OFF"
    off_payload: dict = {}
    requester._apply_openai_thinking(off_payload, [{"role": "user", "content": "hi"}])
    assert off_payload["extra_body"] == {"reasoning_effort": "none"}

    requester.thinking_level = "HIGH"
    on_payload: dict = {}
    requester._apply_openai_thinking(on_payload, [{"role": "user", "content": "hi"}])
    assert on_payload["extra_body"] == {"reasoning_effort": "high"}


def test_agent_openai_thinking_param_override() -> None:
    requester = _requester()
    requester.platform["model"] = "custom-local-model"
    requester.platform["thinking_param"] = "reasoning"
    requester.thinking_level = "OFF"
    payload: dict = {}

    requester._apply_openai_thinking(payload, [{"role": "user", "content": "hi"}])
    assert payload["extra_body"] == {"reasoning": {"effort": "none"}}

    requester.platform["thinking_param"] = "none"
    requester.platform["api_url"] = "http://127.0.0.1:11434/v1"
    none_payload: dict = {}
    requester._apply_openai_thinking(none_payload, [{"role": "user", "content": "hi"}])
    assert "extra_body" not in none_payload


def test_agent_openai_reads_reasoning_field_nonstream_and_stream(monkeypatch) -> None:
    requester = _requester()
    nonstream_client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **_kwargs: SimpleNamespace(
                    choices=[SimpleNamespace(
                        message=SimpleNamespace(content="完成", reasoning="思考内容", tool_calls=[]),
                    )],
                    usage=None,
                ),
            ),
        ),
    )
    monkeypatch.setattr(requester, "_get_client", lambda: nonstream_client)

    nonstream_result = requester.request_tools([{"role": "user", "content": "hi"}], [])
    assert nonstream_result.success is True
    assert nonstream_result.reasoning == "思考内容"

    stream_chunks = (
        SimpleNamespace(
            choices=[SimpleNamespace(delta=SimpleNamespace(content="", reasoning="流式思考", tool_calls=[]))],
            usage=None,
        ),
        SimpleNamespace(
            choices=[SimpleNamespace(delta=SimpleNamespace(content="回复", reasoning="", tool_calls=[]))],
            usage=None,
        ),
    )

    class Stream:
        def __iter__(self):
            return iter(stream_chunks)

        def close(self) -> None:
            return None

    stream_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **_kwargs: Stream())),
    )
    monkeypatch.setattr(requester, "_get_client", lambda: stream_client)
    seen_reasoning: list[str] = []

    stream_result = requester.request_tools(
        [{"role": "user", "content": "hi"}],
        [],
        on_reasoning_delta=seen_reasoning.append,
    )
    assert stream_result.success is True
    assert stream_result.text == "回复"
    assert stream_result.reasoning == "流式思考"
    assert seen_reasoning == ["流式思考"]
