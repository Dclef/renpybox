"""StudioAiService 单元测试：LLM 接口解析、提示词构造、代码围栏剥离与调用流程。"""

from __future__ import annotations

import pytest

from base.Base import Base
from module.Config import Config
from module.Engine.TaskRequester import TaskRequester
from module.Renpy.StudioAiService import (
    StudioAiError,
    StudioAiService,
    build_assist_messages,
    extract_renpy_code_block,
    list_llm_platforms,
    resolve_studio_llm_platform,
)


def _make_config() -> Config:
    cfg = Config()
    cfg.platforms = [
        {"id": 1, "name": "Bing 机翻", "api_format": str(Base.APIFormat.BING), "model": ""},
        {"id": 2, "name": "OpenAI 主接口", "api_format": str(Base.APIFormat.OPENAI), "model": "gpt-4o-mini"},
        {"id": 3, "name": "Claude 编剧", "api_format": str(Base.APIFormat.ANTHROPIC), "model": "claude-sonnet-4-0"},
    ]
    cfg.activate_platform = 2
    cfg.agent_platform = 3
    return cfg


def test_list_and_resolve_llm_platforms_filters_machine_translators() -> None:
    cfg = _make_config()

    listed = list_llm_platforms(cfg)
    assert [p["id"] for p in listed] == [2, 3]
    assert listed[1]["active"] is True

    # 默认优先 agent_platform (3)
    resolved = resolve_studio_llm_platform(cfg)
    assert resolved["id"] == 3

    # 指定合法 id
    assert resolve_studio_llm_platform(cfg, platform_id=2)["id"] == 2

    # 指定机翻接口返回 400
    with pytest.raises(StudioAiError) as exc_mt:
        resolve_studio_llm_platform(cfg, platform_id=1)
    assert exc_mt.value.status_code == 400

    # 指定不存在 id 返回 404
    with pytest.raises(StudioAiError) as exc_404:
        resolve_studio_llm_platform(cfg, platform_id=999)
    assert exc_404.value.status_code == 404

    # 没有任何 LLM 平台返回 409
    empty_cfg = Config()
    empty_cfg.platforms = [{"id": 1, "name": "Bing", "api_format": str(Base.APIFormat.BING), "model": ""}]
    empty_cfg.activate_platform = 1
    empty_cfg.agent_platform = 0
    with pytest.raises(StudioAiError) as exc_409:
        resolve_studio_llm_platform(empty_cfg)
    assert exc_409.value.status_code == 409


def test_extract_renpy_code_block_strips_markdown_fences() -> None:
    fenced = 'Here is the scene:\n```renpy\nlabel ch2:\n    e "你好"\n    return\n```\n'
    assert extract_renpy_code_block(fenced) == 'label ch2:\n    e "你好"\n    return'
    plain = 'e "直接返回的对白"'
    assert extract_renpy_code_block(plain) == plain
    assert extract_renpy_code_block("") == ""


def test_build_assist_messages_injects_context_for_all_modes() -> None:
    chars = [{"var": "alice", "name": "爱丽丝", "image": "alice"}]
    assets = {
        "images": [{"tag": "bg classroom", "path": "images/bg_classroom.png"}],
        "audio": [{"path": "audio/bgm.ogg"}],
        "fonts": [],
    }
    for mode in ("continue", "branch", "polish", "fix_lint"):
        msgs = build_assist_messages(
            mode=mode,  # type: ignore[arg-type]
            script_path="script.rpy",
            script_content='label start:\n    alice "嗨"\n',
            cursor_line=2,
            selection='    alice "嗨"',
            instruction="语气活泼一点",
            characters=chars,
            assets=assets,
            lint_issues=[{"file": "game/script.rpy", "line": 2, "message": "Syntax error"}],
        )
        assert len(msgs) == 2
        assert msgs[0]["role"] == "system"
        user_text = msgs[1]["content"]
        assert "alice" in user_text
        assert "bg classroom" in user_text
        assert "audio/bgm.ogg" in user_text
        assert "语气活泼一点" in user_text
        if mode == "fix_lint":
            assert "Syntax error" in user_text


def test_run_assist_delegates_to_task_requester_and_handles_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _make_config()

    def _fake_ok(self, messages, *, response_shape="none"):
        return False, "思考片段", '```renpy\n    e "续写一句。"\n```', 120, 35

    monkeypatch.setattr(TaskRequester, "request", _fake_ok)
    res = StudioAiService.run_assist(
        cfg,
        mode="continue",
        script_path="script.rpy",
        script_content='label start:\n    e "开场"\n',
        cursor_line=2,
    )
    assert res["ok"] is True
    assert res["code"] == '    e "续写一句。"'
    assert res["model"] == "claude-sonnet-4-0"
    assert res["input_tokens"] == 120
    assert res["output_tokens"] == 35

    def _fake_fail(self, messages, *, response_shape="none"):
        self.last_error_message = "API 401 Unauthorized"
        return True, "", "", 0, 0

    monkeypatch.setattr(TaskRequester, "request", _fake_fail)
    with pytest.raises(StudioAiError) as exc:
        StudioAiService.run_assist(
            cfg,
            mode="branch",
            script_path="script.rpy",
            script_content="label start:\n    return\n",
        )
    assert exc.value.status_code == 502
    assert "401" in str(exc.value)
