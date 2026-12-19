import io
import json
import threading
import time
from dataclasses import replace

from PIL import Image

from base.Base import Base
from module.Agent.AgentImage import IMAGE_CHARS_FOR_BUDGET, prepare_image
from module.Agent.AgentService import AgentService
from module.Agent.types import AgentRequestResult, AgentToolCall, ToolDef, ToolResult
from module.Config import Config
from module.Engine.TaskRequester import TaskRequester


class _Dispatcher:
    def __init__(self) -> None:
        self.calls = []
        self.tools = {
            "get_project_info": ToolDef(
                "get_project_info",
                "读取项目",
                {"type": "object", "properties": {}, "additionalProperties": False},
                lambda: ToolResult(True, "项目正常"),
            )
        }

    def execute(self, name, arguments, *, confirmed=False, trusted_context=None, cancel_check=None, progress_callback=None):
        self.calls.append((name, arguments))
        return ToolResult(True, "项目正常", {"project_root": "E:/game"})


class _ConfirmDispatcher(_Dispatcher):
    def __init__(self) -> None:
        super().__init__()
        self.tools = {
            "unpack_rpa_files": ToolDef(
                "unpack_rpa_files",
                "解包",
                {"type": "object", "properties": {}, "additionalProperties": False},
                lambda: ToolResult(True, "完成"),
                requires_confirmation=True,
            )
        }

    def execute(
        self,
        name,
        arguments,
        *,
        confirmed=False,
        trusted_context=None,
        cancel_check=None,
        progress_callback=None,
    ):
        self.calls.append((name, arguments, confirmed, trusted_context))
        return ToolResult(True, "完成")


def _agent_config() -> Config:
    config = Config(agent_platform=0)
    config.platforms = [{
        "id": 0,
        "api_format": Base.APIFormat.OPENAI,
        "api_key": ["test"],
        "api_url": "https://example.invalid",
        "model": "test-model",
    }]
    return config


def test_service_executes_tool_calls_serially_and_returns_final_reply(monkeypatch) -> None:
    config = Config(agent_platform=1)
    config.platforms = [{
        "id": 1,
        "api_format": Base.APIFormat.OPENAI,
        "api_key": ["test"],
        "api_url": "https://example.invalid",
        "model": "test-model",
    }]
    dispatcher = _Dispatcher()
    responses = iter([
        AgentRequestResult(
            True,
            tool_calls=[AgentToolCall("call-1", "get_project_info", {})],
        ),
        AgentRequestResult(True, text="已经读取项目。"),
    ])
    observed_messages = []

    def request_tools(self, messages, tools):
        observed_messages.append(list(messages))
        return next(responses)

    monkeypatch.setattr(TaskRequester, "request_tools", request_tools)
    service = AgentService(config_loader=lambda: config, dispatcher=dispatcher)

    result = service.run("查看项目")

    assert result.success is True
    assert result.message == "已经读取项目。"
    assert dispatcher.calls == [("get_project_info", {})]
    assert len(observed_messages) == 2
    assert observed_messages[1][-1]["role"] == "tool"


def test_service_runs_confirmed_tool_and_rejects_unapproved_tool(monkeypatch) -> None:
    responses = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "unpack_rpa_files", {})]),
        AgentRequestResult(True, text="完成"),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(responses))
    approved_dispatcher = _ConfirmDispatcher()
    service = AgentService(config_loader=_agent_config, dispatcher=approved_dispatcher)
    monkeypatch.setattr(service, "confirmation_context", lambda _name: {"count": 1})

    result = service.run("解包", confirmation_callback=lambda _name, _payload: True)

    assert result.success is True
    assert approved_dispatcher.calls == [(
        "unpack_rpa_files",
        {},
        True,
        {"count": 1},
    )]

    responses = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-2", "unpack_rpa_files", {})]),
    ])
    rejected_dispatcher = _ConfirmDispatcher()
    service = AgentService(config_loader=_agent_config, dispatcher=rejected_dispatcher)
    monkeypatch.setattr(service, "confirmation_context", lambda _name: {"count": 1})
    result = service.run("解包", confirmation_callback=lambda _name, _payload: False)

    assert result.success is False
    assert result.code == "USER_CANCELLED"
    assert rejected_dispatcher.calls == []
    assert result.data["events"][0]["code"] == "USER_CANCELLED"


def test_service_full_access_auto_approves_confirmation_tools(monkeypatch) -> None:
    responses = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "unpack_rpa_files", {})]),
        AgentRequestResult(True, text="完成"),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(responses))
    dispatcher = _ConfirmDispatcher()
    config = _agent_config()
    config.agent_full_access = True
    service = AgentService(config_loader=lambda: config, dispatcher=dispatcher)
    monkeypatch.setattr(service, "confirmation_context", lambda _name: {"count": 1})
    seen = []

    result = service.run("解包", confirmation_callback=lambda name, payload: seen.append((name, payload)) or True)

    assert result.success is True
    assert seen == []
    assert dispatcher.calls == [(
        "unpack_rpa_files",
        {},
        True,
        {"count": 1},
    )]


def test_service_full_access_executes_without_confirmation_callback(monkeypatch) -> None:
    responses = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "unpack_rpa_files", {})]),
        AgentRequestResult(True, text="完成"),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(responses))
    dispatcher = _ConfirmDispatcher()
    config = _agent_config()
    config.agent_full_access = True
    service = AgentService(config_loader=lambda: config, dispatcher=dispatcher)
    monkeypatch.setattr(service, "confirmation_context", lambda _name: {"count": 1})

    result = service.run("解包")

    assert result.success is True
    assert dispatcher.calls == [(
        "unpack_rpa_files",
        {},
        True,
        {"count": 1},
    )]


def test_service_full_access_toggle_applies_to_next_tool(monkeypatch) -> None:
    responses = iter([
        AgentRequestResult(True, tool_calls=[
            AgentToolCall("call-1", "unpack_rpa_files", {}),
            AgentToolCall("call-2", "unpack_rpa_files", {}),
        ]),
        AgentRequestResult(True, text="完成"),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(responses))
    dispatcher = _ConfirmDispatcher()
    config = _agent_config()
    service = AgentService(config_loader=lambda: config, dispatcher=dispatcher)
    monkeypatch.setattr(service, "confirmation_context", lambda _name: {"count": 1})
    seen = []

    def confirm(name, payload):
        seen.append(name)
        config.agent_full_access = True
        return True

    result = service.run("解包", confirmation_callback=confirm)

    assert result.success is True
    assert seen == ["unpack_rpa_files"]
    assert dispatcher.calls == [
        ("unpack_rpa_files", {}, True, {"count": 1}),
        ("unpack_rpa_files", {}, True, {"count": 1}),
    ]


def test_agent_full_access_defaults_off() -> None:
    assert Config().agent_full_access is False


def test_service_full_access_off_still_requires_confirmation(monkeypatch) -> None:
    responses = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "unpack_rpa_files", {})]),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(responses))
    dispatcher = _ConfirmDispatcher()
    config = _agent_config()
    assert config.agent_full_access is False
    service = AgentService(config_loader=lambda: config, dispatcher=dispatcher)
    monkeypatch.setattr(service, "confirmation_context", lambda _name: {"count": 1})
    seen = []

    result = service.run("解包", confirmation_callback=lambda name, payload: seen.append(name) or False)

    assert seen == ["unpack_rpa_files"]
    assert dispatcher.calls == []
    assert result.success is False
    assert result.code == "USER_CANCELLED"


def test_service_confirmation_timeout_does_not_execute_tool(monkeypatch) -> None:
    responses = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "unpack_rpa_files", {})]),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(responses))
    dispatcher = _ConfirmDispatcher()
    service = AgentService(config_loader=_agent_config, dispatcher=dispatcher)
    monkeypatch.setattr(service, "confirmation_context", lambda _name: {"count": 1})

    result = service.run("解包", confirmation_callback=lambda _name, _payload: None)

    assert dispatcher.calls == []
    assert result.success is False
    assert result.code == "CONFIRMATION_TIMEOUT"
    assert result.data["events"][0]["code"] == "CONFIRMATION_TIMEOUT"


def test_service_runs_ui_confirmed_tool_once_without_model_request(monkeypatch) -> None:
    """界面确认的快捷工具直接执行一次，不再请求模型决定是否调用。"""
    monkeypatch.setattr(
        TaskRequester,
        "request_tools",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("快捷工具不应请求模型")
        ),
    )
    dispatcher = _ConfirmDispatcher()
    service = AgentService(config_loader=_agent_config, dispatcher=dispatcher)
    snapshot = {"game_dir": "E:/game/game", "count": 1}
    monkeypatch.setattr(service, "confirmation_context", lambda _name: dict(snapshot))
    events = []

    result = service.run_confirmed_tool(
        "unpack_rpa_files",
        trusted_context=snapshot,
        callback=lambda name, payload: events.append((name, payload)),
    )

    assert result.success is True
    assert dispatcher.calls == [
        ("unpack_rpa_files", {}, True, snapshot)
    ]
    assert [name for name, _payload in events] == ["tool_start", "tool_done"]


def test_service_rejects_stale_ui_confirmation_snapshot() -> None:
    """确认后项目发生变化时不得在新项目上执行解包。"""
    dispatcher = _ConfirmDispatcher()
    service = AgentService(config_loader=_agent_config, dispatcher=dispatcher)
    service.confirmation_context = lambda _name: {
        "game_dir": "E:/other/game",
        "count": 2,
    }

    result = service.run_confirmed_tool(
        "unpack_rpa_files",
        trusted_context={"game_dir": "E:/game/game", "count": 1},
    )

    assert result.success is False
    assert result.code == "CONFIRMATION_STALE"
    assert dispatcher.calls == []


def test_service_cancel_before_run_does_not_send_request(monkeypatch) -> None:
    cancel_event = threading.Event()
    cancel_event.set()
    monkeypatch.setattr(
        TaskRequester,
        "request_tools",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("不应发送请求")),
    )
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())

    result = service.run("查看项目", cancel_event=cancel_event)

    assert result.success is False
    assert result.code == "CANCELLED"


def test_service_cancel_after_confirmation_does_not_execute_tool(monkeypatch) -> None:
    cancel_event = threading.Event()
    monkeypatch.setattr(
        TaskRequester,
        "request_tools",
        lambda *_args, **_kwargs: AgentRequestResult(
            True,
            tool_calls=[AgentToolCall("call-1", "unpack_rpa_files", {})],
        ),
    )
    dispatcher = _ConfirmDispatcher()
    service = AgentService(config_loader=_agent_config, dispatcher=dispatcher)
    monkeypatch.setattr(service, "confirmation_context", lambda _name: {"count": 1})

    def confirm(_name, _payload):
        cancel_event.set()
        return True

    result = service.run("解包", confirmation_callback=confirm, cancel_event=cancel_event)

    assert result.code == "USER_CANCELLED"
    assert dispatcher.calls == []


def test_service_rejection_completes_all_tool_call_history(monkeypatch) -> None:
    monkeypatch.setattr(
        TaskRequester,
        "request_tools",
        lambda *_args, **_kwargs: AgentRequestResult(
            True,
            tool_calls=[
                AgentToolCall("call-1", "unpack_rpa_files", {}),
                AgentToolCall("call-2", "unpack_rpa_files", {}),
            ],
        ),
    )
    service = AgentService(config_loader=_agent_config, dispatcher=_ConfirmDispatcher())
    monkeypatch.setattr(service, "confirmation_context", lambda _name: {"count": 1})

    result = service.run("解包", confirmation_callback=lambda _name, _payload: False)

    assert result.code == "USER_CANCELLED"
    tool_messages = [item for item in service.messages if item.get("role") == "tool"]
    assert [item["tool_call_id"] for item in tool_messages] == ["call-1", "call-2"]


def test_service_closes_agent_client_after_run(monkeypatch) -> None:
    closed = []
    monkeypatch.setattr(
        TaskRequester,
        "request_tools",
        lambda *_args, **_kwargs: AgentRequestResult(True, text="完成"),
    )
    monkeypatch.setattr(TaskRequester, "close_tools", lambda self: closed.append(self))
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())

    result = service.run("查看项目")

    assert result.success is True
    assert len(closed) == 1


def test_service_reset_clears_conversation() -> None:
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())
    service.messages = [{"role": "user", "content": "旧任务"}]
    service._project_key = "old"
    service._metrics.update({"iterations": 9, "steps": 40, "input_tokens": 1000})

    service.reset()

    assert service.messages == []
    assert service._project_key == ""
    # 新建任务必须连用量一起清零，否则状态栏会停在上一个任务的数字上。
    assert service.metrics_summary()["iterations"] == 0
    assert service.metrics_summary()["steps"] == 0
    assert service.metrics_summary()["total_tokens"] == 0
    assert service.metrics_summary()["cache_hit_rate"] is None


def test_service_trims_old_history_by_complete_user_round(monkeypatch) -> None:
    observed_messages = []
    monkeypatch.setattr(
        TaskRequester,
        "request_tools",
        lambda _self, messages, _tools: (
            observed_messages.append(list(messages))
            or AgentRequestResult(True, text="完成")
        ),
    )
    service = AgentService(
        config_loader=_agent_config,
        dispatcher=_Dispatcher(),
        max_context_chars=4096,
    )
    service.messages = [
        {"role": "system", "content": "系统提示"},
        {"role": "user", "content": "旧问题"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"id": "old-call", "function": {"name": "old"}}],
        },
        {
            "role": "tool",
            "tool_call_id": "old-call",
            "name": "old",
            "content": "x" * 5000,
        },
        {"role": "user", "content": "最近问题"},
        {"role": "assistant", "content": "最近回答"},
    ]

    result = service.run("当前问题")

    assert result.success is True
    sent = observed_messages[0]
    assert [item["content"] for item in sent if item["role"] == "user"] == [
        "最近问题",
        "当前问题",
    ]
    assert all(item.get("tool_call_id") != "old-call" for item in sent)


def test_service_invalid_agent_platform_is_treated_as_unset() -> None:
    config = _agent_config()
    config.agent_platform = "invalid"
    service = AgentService(config_loader=lambda: config, dispatcher=_Dispatcher())

    result = service.run("查看项目")

    assert result.success is False
    assert result.code == "AGENT_PLATFORM_NOT_SET"


def test_service_recovers_from_truncated_tool_arguments(monkeypatch) -> None:
    """截断是可自愈错误：把原因回灌给模型后，下一轮正常写回应当成功。"""
    observed_messages = []
    responses = iter([
        AgentRequestResult.failure("TOOL_ARGUMENTS_TRUNCATED", "参数被截断，请降低单次条目数。"),
        AgentRequestResult(
            True,
            tool_calls=[AgentToolCall("call-1", "get_project_info", {})],
        ),
        AgentRequestResult(True, text="已经读取项目。"),
    ])

    def request_tools(_self, messages, _tools):
        observed_messages.append(list(messages))
        return next(responses)

    monkeypatch.setattr(TaskRequester, "request_tools", request_tools)
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())

    result = service.run("继续写回")

    assert result.success is True
    assert result.message == "已经读取项目。"
    # 第二次请求必须能看到「截断原因」，否则模型无从修正。
    assert observed_messages[1][-1]["role"] == "user"
    assert "参数被截断" in observed_messages[1][-1]["content"]


def test_service_gives_up_after_repeated_truncation(monkeypatch) -> None:
    responses = iter([
        AgentRequestResult.failure("TOOL_ARGUMENTS_TRUNCATED", "参数被截断。")
        for _ in range(AgentService.MAX_TRUNCATION_RETRIES + 1)
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(responses))
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())

    result = service.run("继续写回")

    assert result.success is False
    assert result.code == "TOOL_ARGUMENTS_TRUNCATED"


def test_metrics_accumulate_usage_and_steps(monkeypatch) -> None:
    """状态栏数据：两轮请求、一次工具步，token 与缓存命中都要累加。"""
    responses = iter([
        AgentRequestResult(
            True,
            tool_calls=[AgentToolCall("call-1", "get_project_info", {})],
            usage={"input_tokens": 1000, "output_tokens": 200, "cached_tokens": 768},
        ),
        AgentRequestResult(
            True,
            text="完成。",
            usage={"input_tokens": 500, "output_tokens": 100, "cached_tokens": 0},
        ),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(responses))
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())

    service.run("查看项目")
    metrics = service.metrics_summary()

    assert metrics["iterations"] == 2
    assert metrics["steps"] == 1
    assert metrics["requests"] == 2
    assert metrics["input_tokens"] == 1500
    assert metrics["output_tokens"] == 300
    assert metrics["cached_tokens"] == 768
    assert metrics["total_tokens"] == 1800
    # 命中率按「缓存命中 / 输入」算，供应商不回缓存字段时是 None。
    assert metrics["cache_hit_rate"] == round(768 / 1500, 4)
    assert metrics["context_percent"] > 0
    assert metrics["context_limit_chars"] > 0


def test_metrics_report_no_cache_hit_rate_without_provider_support(monkeypatch) -> None:
    monkeypatch.setattr(
        TaskRequester,
        "request_tools",
        lambda *_args, **_kwargs: AgentRequestResult(
            True,
            text="完成。",
            usage={"input_tokens": 100, "output_tokens": 50},
        ),
    )
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())

    service.run("查看项目")
    metrics = service.metrics_summary()

    assert metrics["cached_tokens"] == 0
    assert metrics["cache_hit_rate"] is None


def test_metrics_freeze_after_run_finishes(monkeypatch) -> None:
    monkeypatch.setattr(
        TaskRequester,
        "request_tools",
        lambda *_args, **_kwargs: AgentRequestResult(
            True,
            text="完成。",
            usage={"input_tokens": 100, "output_tokens": 50},
        ),
    )
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())

    service.run("查看项目")
    first = service.metrics_summary()
    second = service.metrics_summary()

    assert first["elapsed_seconds"] == second["elapsed_seconds"]
    assert first["tokens_per_second"] == second["tokens_per_second"]


def test_metrics_accumulate_across_messages_in_one_task(monkeypatch) -> None:
    """同一任务里追问要接着累计，而不是把「25 轮」打回「1 轮」。"""
    responses = iter([
        AgentRequestResult(True, text="第一次完成。", usage={"input_tokens": 100, "output_tokens": 40}),
        AgentRequestResult(
            True,
            tool_calls=[AgentToolCall("call-1", "get_project_info", {})],
            usage={"input_tokens": 200, "output_tokens": 60, "cached_tokens": 150},
        ),
        AgentRequestResult(True, text="第二次完成。", usage={"input_tokens": 300, "output_tokens": 80}),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(responses))
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())

    service.run("查看项目")
    after_first = service.metrics_summary()
    service.run("继续")
    after_second = service.metrics_summary()

    assert after_first["iterations"] == 1
    assert after_second["iterations"] == 3  # 1 + 2 轮
    assert after_second["steps"] == 1
    assert after_second["input_tokens"] == 600
    assert after_second["output_tokens"] == 180
    assert after_second["cached_tokens"] == 150
    assert after_second["total_tokens"] == 780
    # 活跃时长跨轮累计，空闲时间不计入。
    assert after_second["elapsed_seconds"] >= after_first["elapsed_seconds"]


def _tiny_image():
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), (3, 3, 3)).save(buffer, format="PNG")
    return prepare_image(buffer.getvalue(), name="tiny.png")


def test_run_without_images_keeps_string_content(monkeypatch) -> None:
    monkeypatch.setattr(
        TaskRequester,
        "request_tools",
        lambda *_args, **_kwargs: AgentRequestResult(True, text="好"),
    )
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())

    service.run("查看项目")
    assert isinstance(service.messages[1]["content"], str)
    assert service.messages[1]["content"] == "查看项目"

    service.messages = []
    service.run("查看项目", images=[])
    assert isinstance(service.messages[1]["content"], str)
    assert service.messages[1]["content"] == "查看项目"


def test_run_with_image_uses_two_part_content(monkeypatch) -> None:
    monkeypatch.setattr(
        TaskRequester,
        "request_tools",
        lambda *_args, **_kwargs: AgentRequestResult(True, text="看到了"),
    )
    image = _tiny_image()
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())

    service.run("看图", images=[image])

    content = service.messages[1]["content"]
    assert isinstance(content, list)
    assert len(content) == 2
    assert content[0] == {"type": "text", "text": "看图"}
    assert content[1] == {"type": "agent_image", "image": image}


def test_tool_result_images_stay_out_of_model_message_and_dict() -> None:
    image = _tiny_image()
    result = ToolResult(True, "看到了", {"path": "gui/a.png"}, images=[image])

    assert result.images == [image]
    assert "images" not in result.as_dict()
    assert image.data_url not in result.model_message()
    assert image.data not in result.model_message()


def test_estimate_tokens_counts_each_image_as_fixed_budget() -> None:
    image = replace(
        _tiny_image(),
        data="A" * 80_000,
        data_url="data:image/webp;base64," + ("A" * 80_000),
    )
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())
    messages = [{
        "role": "user",
        "content": [
            {"type": "text", "text": "hi"},
            {"type": "agent_image", "image": image},
            {"type": "agent_image", "image": image},
        ],
    }]

    tokens = service._estimate_tokens(messages)
    service.messages = messages

    assert tokens < 5_000
    assert service._context_size() < 20_000
    assert service._context_size() >= len("hi") + IMAGE_CHARS_FOR_BUDGET * 2


class _SummaryRequester:
    def __init__(self) -> None:
        self.calls = []

    def request_text(self, messages, **_kwargs):
        self.calls.append(messages)
        return AgentRequestResult(True, text="摘要完毕")


def test_summarize_replaces_images_before_request() -> None:
    image = _tiny_image()
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())
    requester = _SummaryRequester()
    service._requester = requester
    chunk = [{
        "role": "user",
        "content": [
            {"type": "text", "text": "看"},
            {"type": "agent_image", "image": image},
        ],
    }]

    assert service._summarize(chunk) == "摘要完毕"

    sent_user = requester.calls[0][1]
    assert sent_user["content"][1] == {"type": "text", "text": "[image]"}
    assert image.data not in str(requester.calls[0])
    assert chunk[0]["content"][1]["image"] is image


def test_tool_images_are_appended_as_the_next_user_message(monkeypatch) -> None:
    from module.Localizer.Localizer import Localizer

    image = _tiny_image()

    class _ImageDispatcher:
        def __init__(self) -> None:
            self.tools = {
                "view_image": ToolDef(
                    "view_image",
                    "view",
                    {"type": "object", "properties": {"path": {"type": "string"}}, "additionalProperties": False},
                    lambda **_kwargs: ToolResult(True, "ok"),
                )
            }

        def execute(self, name, arguments, **_options):
            return ToolResult(True, "看到了", {"path": "gui/a.png"}, images=[image])

    responses = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("c1", "view_image", {"path": "gui/a.png"})]),
        AgentRequestResult(True, text="看到了"),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(responses))
    events = []
    service = AgentService(config_loader=_agent_config, dispatcher=_ImageDispatcher())

    result = service.run("看图", callback=lambda event, payload: events.append((event, payload)))

    assert result.success is True
    image_messages = [
        message for message in service.messages
        if message.get("role") == "user" and isinstance(message.get("content"), list)
    ]
    assert len(image_messages) == 1
    assert image_messages[0]["content"][0]["text"] == f"[view_image] {Localizer.get().agent_tool_image_attached}"
    assert image_messages[0]["content"][1]["image"] is image
    assert ("tool_images", {
        "name": "view_image",
        "images": [{
            "name": image.name,
            "width": image.width,
            "height": image.height,
            "data_url": image.data_url,
        }],
    }) in events
    tool_images = next(payload for event, payload in events if event == "tool_images")
    assert tool_images["images"][0]["data_url"].startswith("data:image/webp;base64,")
    tool_message = next(message for message in service.messages if message.get("role") == "tool")
    assert image.data_url not in tool_message["content"]


def test_tool_result_truncation_appends_output_truncated_marker() -> None:
    result = ToolResult(True, "x" * 3000)

    message = result.model_message(200)

    assert result.truncated is True
    assert result.as_dict()["truncated"] is True
    assert len(message) <= 200
    assert message.startswith("x")
    marker = json.loads(message.strip().split("\n")[-1])
    assert marker == {
        "code": "OUTPUT_TRUNCATED",
        "truncated": True,
        "limit": 200,
        "original_chars": 3000,
    }


def test_service_compacts_and_retries_after_context_length_exceeded(monkeypatch) -> None:
    responses = iter([
        AgentRequestResult.failure(
            "CONTEXT_LENGTH_EXCEEDED",
            "对话上下文超过模型上限，需要压缩后再试。",
        ),
        AgentRequestResult(True, text="压缩后完成。"),
    ])
    observed_messages = []

    def request_tools(_self, messages, _tools, **_kwargs):
        observed_messages.append(list(messages))
        return next(responses)

    monkeypatch.setattr(TaskRequester, "request_tools", request_tools)
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())
    service.messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "旧请求"},
        {"role": "assistant", "content": "旧回复"},
    ]
    events = []

    result = service.run("新请求", callback=lambda event, payload: events.append((event, payload)))

    assert result.success is True
    assert result.message == "压缩后完成。"
    assert len(observed_messages) == 2
    assert any(event == "context_compacted" for event, _payload in events)
    second_users = [
        item.get("content")
        for item in observed_messages[1]
        if item.get("role") == "user" and not item.get("summary")
    ]
    assert "旧请求" not in second_users
    assert "新请求" in second_users


def test_service_gives_up_after_repeated_context_length_errors(monkeypatch) -> None:
    calls = {"n": 0}

    def request_tools(_self, _messages, _tools, **_kwargs):
        calls["n"] += 1
        return AgentRequestResult.failure(
            "CONTEXT_LENGTH_EXCEEDED",
            "对话上下文超过模型上限，需要压缩后再试。",
        )

    monkeypatch.setattr(TaskRequester, "request_tools", request_tools)
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())
    service.messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "第一轮"},
        {"role": "assistant", "content": "第一轮回复"},
        {"role": "user", "content": "第二轮"},
        {"role": "assistant", "content": "第二轮回复"},
    ]

    result = service.run("第三轮")

    assert result.success is False
    assert result.code == "CONTEXT_LENGTH_EXCEEDED"
    assert calls["n"] >= 2


def test_tool_done_and_metrics_include_timing(monkeypatch) -> None:
    responses = iter([
        AgentRequestResult(
            True,
            tool_calls=[AgentToolCall("call-1", "get_project_info", {})],
            usage={"input_tokens": 40, "output_tokens": 20},
        ),
        AgentRequestResult(
            True,
            text="完成。",
            usage={"input_tokens": 50, "output_tokens": 10},
        ),
    ])

    def request_tools(_self, _messages, _tools, **_kwargs):
        time.sleep(0.02)
        return next(responses)

    monkeypatch.setattr(TaskRequester, "request_tools", request_tools)
    service = AgentService(config_loader=_agent_config, dispatcher=_Dispatcher())
    events = []

    result = service.run("查看项目", callback=lambda event, payload: events.append((event, payload)))

    assert result.success is True
    tool_done = next(payload for event, payload in events if event == "tool_done")
    assert tool_done["seconds"] >= 0
    assert tool_done["truncated"] is False
    metrics = service.metrics_summary()
    assert metrics["generation_seconds"] > 0
    assert len(metrics["rounds"]) == 2
    assert metrics["rounds"][0]["input_tokens"] == 40
    assert metrics["rounds"][0]["output_tokens"] == 20
    assert metrics["tokens_per_second"] == round(
        metrics["output_tokens"] / metrics["generation_seconds"],
        2,
    )


def _ask_user_service(monkeypatch, replies):
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(replies))
    dispatcher = _Dispatcher()
    service = AgentService(config_loader=_agent_config, dispatcher=dispatcher)
    return service, dispatcher


def test_service_full_access_does_not_skip_ask_user(monkeypatch) -> None:
    replies = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "ask_user", {
            "question": "还要继续吗？",
        })]),
        AgentRequestResult(True, text="按用户回答继续。"),
    ])
    monkeypatch.setattr(TaskRequester, "request_tools", lambda *_args, **_kwargs: next(replies))
    dispatcher = _Dispatcher()
    config = _agent_config()
    config.agent_full_access = True
    service = AgentService(config_loader=lambda: config, dispatcher=dispatcher)
    seen = []

    result = service.run("翻译", confirmation_callback=lambda name, payload: seen.append((name, payload)) or "继续")

    assert result.success is True
    assert seen[0][0] == "ask_user"
    assert seen[0][1]["kind"] == "ask_user"
    assert dispatcher.calls == []


def test_service_ask_user_answer_continues_with_user_reply(monkeypatch) -> None:
    replies = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "ask_user", {
            "question": "目标语言用中文还是英文？",
            "options": ["中文", "  ", "英文", "日文", "韩文", "法文", "德文"],
        })]),
        AgentRequestResult(True, text="按中文继续。"),
    ])
    service, dispatcher = _ask_user_service(monkeypatch, replies)
    seen = []

    def confirm(name, payload):
        seen.append((name, payload))
        return "中文"

    result = service.run("翻译", confirmation_callback=confirm)

    assert result.success is True
    assert result.message == "按中文继续。"
    assert dispatcher.calls == []
    assert seen[0][0] == "ask_user"
    assert seen[0][1]["kind"] == "ask_user"
    assert seen[0][1]["question"] == "目标语言用中文还是英文？"
    assert seen[0][1]["options"] == ["中文", "英文", "日文", "韩文", "法文"]
    event = result.data["events"][0]
    assert event["success"] is True
    assert event["data"] == {"answer": "中文"}
    assert "中文" in event["message"]
    assert "seconds" in event
    assert service.messages[-2]["role"] == "tool"
    assert "中文" in service.messages[-2]["content"]


def test_service_ask_user_timeout_continues_without_failing(monkeypatch) -> None:
    replies = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "ask_user", {"question": "还要继续吗？"})]),
        AgentRequestResult(True, text="先按已有信息继续。"),
    ])
    service, dispatcher = _ask_user_service(monkeypatch, replies)

    result = service.run("翻译", confirmation_callback=lambda _name, _payload: None)

    assert result.success is True
    assert result.message == "先按已有信息继续。"
    assert dispatcher.calls == []
    event = result.data["events"][0]
    assert event["success"] is True
    assert event["code"] == "ASK_USER_TIMEOUT"
    assert event["data"] == {"answer": None, "timed_out": True}


def test_service_ask_user_without_callback_is_treated_as_timeout(monkeypatch) -> None:
    replies = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "ask_user", {"question": "还要继续吗？"})]),
        AgentRequestResult(True, text="继续。"),
    ])
    service, _dispatcher = _ask_user_service(monkeypatch, replies)

    result = service.run("翻译")

    assert result.success is True
    assert result.data["events"][0]["code"] == "ASK_USER_TIMEOUT"


def test_service_ask_user_cancel_aborts_run(monkeypatch) -> None:
    replies = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "ask_user", {"question": "还要继续吗？"})]),
    ])
    service, dispatcher = _ask_user_service(monkeypatch, replies)

    result = service.run("翻译", confirmation_callback=lambda _name, _payload: False)

    assert result.success is False
    assert result.code == "USER_CANCELLED"
    assert dispatcher.calls == []
    assert result.data["events"][0]["code"] == "USER_CANCELLED"


def test_service_ask_user_rejects_empty_question(monkeypatch) -> None:
    replies = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "ask_user", {"question": "   "})]),
        AgentRequestResult(True, text="问题无效。"),
    ])
    service, _dispatcher = _ask_user_service(monkeypatch, replies)
    called = []

    result = service.run("翻译", confirmation_callback=lambda name, payload: called.append((name, payload)) or "x")

    assert result.success is True
    assert called == []
    assert result.data["events"][0]["code"] == "INVALID_TOOL_ARGUMENTS"
    assert result.data["events"][0]["success"] is False


def test_service_ask_user_empty_answer_is_success(monkeypatch) -> None:
    replies = iter([
        AgentRequestResult(True, tool_calls=[AgentToolCall("call-1", "ask_user", {"question": "还有补充吗？"})]),
        AgentRequestResult(True, text="按无补充继续。"),
    ])
    service, _dispatcher = _ask_user_service(monkeypatch, replies)

    result = service.run("翻译", confirmation_callback=lambda _name, _payload: "")

    assert result.success is True
    event = result.data["events"][0]
    assert event["success"] is True
    assert event["data"] == {"answer": ""}


def test_ask_user_timeout_defaults_and_config_override() -> None:
    config = Config(agent_platform=0, agent_ask_user_timeout=180)
    service = AgentService(config_loader=lambda: config, dispatcher=_Dispatcher())
    assert service.confirmation_timeout == 120.0
    assert service.ask_user_timeout == 180.0
    assert service.confirmation_timeout_for("ask_user", {"kind": "ask_user"}) == 180.0
    assert service.confirmation_timeout_for("unpack_rpa_files", {}) == 120.0

    default_service = AgentService(config_loader=lambda: Config(agent_platform=0), dispatcher=_Dispatcher())
    assert default_service.ask_user_timeout == 300.0
    assert Config().agent_ask_user_timeout == 300


def test_ask_user_timeout_reads_config_at_runtime() -> None:
    config = Config(agent_platform=0, agent_ask_user_timeout=180)
    service = AgentService(config_loader=lambda: config, dispatcher=_Dispatcher())
    assert service.confirmation_timeout_for("ask_user", {"kind": "ask_user"}) == 180.0

    config.agent_ask_user_timeout = 1
    assert service.ask_user_timeout == 1.0
    assert service.confirmation_timeout_for("ask_user", {"kind": "ask_user"}) == 1.0
    assert service.confirmation_timeout_for("unpack_rpa_files", {}) == 120.0

    config.agent_ask_user_timeout = "bad"
    assert service.confirmation_timeout_for("ask_user", {"kind": "ask_user"}) == 300.0
    config.agent_ask_user_timeout = None
    assert service.confirmation_timeout_for("ask_user", {"kind": "ask_user"}) == 300.0
