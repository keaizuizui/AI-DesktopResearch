#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LLM 写作/统稿调用的结构化观测测试；全部使用假响应，不访问网络。"""

import json
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(RESEARCH_DIR))

import config as config_module
import engine as engine_module
from config import LLMClient
from engine import FusionResearchBot


PROMPT_SENTINEL = "SECRET_PROMPT_MUST_NOT_BE_LOGGED"
OUTPUT_SENTINEL = "SECRET_OUTPUT_MUST_NOT_BE_LOGGED"
ERROR_SENTINEL = "SECRET_ERROR_WITH_AUTHORIZATION_MUST_NOT_BE_LOGGED"


class FakeCompletions:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def make_response(content="正文内容", finish_reason="stop", usage=...):
    if usage is ...:
        usage = SimpleNamespace(
            prompt_tokens=11,
            completion_tokens=7,
            total_tokens=18,
            completion_tokens_details=SimpleNamespace(reasoning_tokens=3),
        )
    return SimpleNamespace(
        choices=[SimpleNamespace(
            finish_reason=finish_reason,
            message=SimpleNamespace(content=content),
        )],
        usage=usage,
    )


def make_client(outcomes):
    if not isinstance(outcomes, (list, tuple)):
        outcomes = [outcomes]
    completions = FakeCompletions(outcomes)
    client = object.__new__(LLMClient)
    client.cfg = {
        "write_model": "write-model",
        "plan_model": "plan-model",
        "llm_api_key": "sk-test-key-must-not-be-logged",
    }
    client._client = SimpleNamespace(
        chat=SimpleNamespace(completions=completions),
    )
    client._prompt_builder = SimpleNamespace(
        build=lambda *_args, **_kwargs: None,
        get_stats=lambda: {"total_builds": 0},
    )
    client._token_callback = None
    return client, completions


def llm_events(caplog):
    events = []
    prefix = "[LLMCall] "
    for record in caplog.records:
        message = record.getMessage()
        if message.startswith(prefix):
            events.append(json.loads(message[len(prefix):]))
    return events


@pytest.fixture(autouse=True)
def capture_llm_logs(caplog):
    caplog.set_level(logging.DEBUG, logger="xiaozui")


def test_response_meta_exposes_finish_reason_without_changing_return_type():
    content = "完整候选正文"
    client, _ = make_client(make_response(content=content, finish_reason="length"))
    meta = {}

    result = client.chat(
        [{"role": "user", "content": "test"}],
        model="model-x",
        role="editor",
        response_meta=meta,
    )

    assert result == content
    assert meta["finish_reason"] == "length"


def test_success_logs_finish_reason_token_categories_and_raw_length(caplog):
    content = OUTPUT_SENTINEL + "一二三四五" * 2
    client, completions = make_client(make_response(
        content=content,
        finish_reason="length",
    ))
    messages = [{"role": "user", "content": PROMPT_SENTINEL}]

    result = client.chat(
        messages,
        model="model-x",
        role="writer",
        model_role="writer",
        route="deepseek_exhaustive",
    )

    assert result == content
    assert len(completions.calls) == 1
    sent = completions.calls[0]
    assert sent["messages"] == messages
    for field in ("role", "model_role", "route"):
        assert field not in sent

    events = llm_events(caplog)
    assert len(events) == 1
    event = events[0]
    assert event["event"] == "llm_call"
    assert event["status"] == "success"
    assert event["role"] == "writer"
    assert event["model_role"] == "writer"
    assert event["route"] == "deepseek_exhaustive"
    assert event["model"] == "model-x"
    assert event["attempt"] == 1
    assert event["max_attempts"] == 3
    assert isinstance(event["elapsed_ms"], int)
    assert event["elapsed_ms"] >= 0
    assert event["finish_reason"] == "length"
    assert event["input_tokens"] == 11
    assert event["output_tokens"] == 7
    assert event["reasoning_tokens"] == 3
    assert event["total_tokens"] == 18
    assert event["raw_output_chars"] == len(content)

    rendered = caplog.text
    assert PROMPT_SENTINEL not in rendered
    assert OUTPUT_SENTINEL not in rendered
    assert "sk-test-key-must-not-be-logged" not in rendered


@pytest.mark.parametrize("usage, expected_total", [
    (SimpleNamespace(total_tokens=18), 18),
    (None, None),
])
def test_missing_usage_fields_are_safe_and_legacy_callback_is_kept(
    caplog, usage, expected_total,
):
    response = make_response(content="旧客户端响应", usage=usage)
    client, _ = make_client(response)
    callback_tokens = []
    client._token_callback = callback_tokens.append

    assert client.chat([{"role": "user", "content": "prompt"}]) == "旧客户端响应"

    event = llm_events(caplog)[0]
    assert event["input_tokens"] is None
    assert event["output_tokens"] is None
    assert event["reasoning_tokens"] is None
    assert event["total_tokens"] == expected_total
    assert callback_tokens == ([expected_total] if expected_total is not None else [])


def test_retry_then_success_records_each_attempt_and_error_type(caplog, monkeypatch):
    monkeypatch.setattr(config_module.time, "sleep", lambda _seconds: None)
    client, completions = make_client([
        RuntimeError(ERROR_SENTINEL),
        TimeoutError("timeout"),
        make_response(content=" recovered "),
    ])

    result = client.chat(
        [{"role": "user", "content": "prompt"}],
        role="editor",
        route="deepseek_standard",
    )

    assert result == " recovered "
    assert len(completions.calls) == 3
    events = llm_events(caplog)
    assert [event["status"] for event in events] == [
        "retry", "retry", "success",
    ]
    assert [event["attempt"] for event in events] == [1, 2, 3]
    assert [event["error_type"] for event in events[:2]] == [
        "RuntimeError", "TimeoutError",
    ]
    assert events[2]["error_type"] is None
    assert all(event["role"] == "editor" for event in events)
    assert all(event["route"] == "deepseek_standard" for event in events)


def test_final_failure_is_marked_without_logging_exception_body(caplog, monkeypatch):
    monkeypatch.setattr(config_module.time, "sleep", lambda _seconds: None)
    client, completions = make_client([
        ValueError(ERROR_SENTINEL),
        ValueError(ERROR_SENTINEL),
        ValueError(ERROR_SENTINEL),
    ])

    with pytest.raises(RuntimeError, match="大模型 API 连续失败"):
        client.chat([{"role": "user", "content": "prompt"}], role="writer")

    assert len(completions.calls) == 3
    events = llm_events(caplog)
    assert [event["status"] for event in events] == [
        "retry", "retry", "final_failure",
    ]
    assert [event["attempt"] for event in events] == [1, 2, 3]
    assert all(event["error_type"] == "ValueError" for event in events)
    assert all("elapsed_ms" in event for event in events)
    assert ERROR_SENTINEL not in caplog.text
    assert "Authorization" not in caplog.text
    assert "Bearer" not in caplog.text


def test_agent_call_preserves_original_role_and_adds_research_route(caplog):
    client, completions = make_client(make_response(
        content="### 第一章\n\n统稿后的正文。",
        finish_reason="stop",
    ))
    bot = object.__new__(FusionResearchBot)
    bot.cfg = {"agent_mapping": {"editor": "planner"}}
    bot.route = "deepseek_standard"
    bot.llm = client
    messages = [{"role": "user", "content": PROMPT_SENTINEL}]

    result = bot._agent_call("editor", messages, max_tokens=123)

    assert result.startswith("### 第一章")
    event = llm_events(caplog)[0]
    assert event["role"] == "editor"
    assert event["model_role"] == "planner"
    assert event["route"] == "deepseek_standard"
    assert event["model"] == "plan-model"
    assert completions.calls[0]["max_tokens"] == 123
    assert messages == [{"role": "user", "content": PROMPT_SENTINEL}]


def test_chat_logs_chapter_and_chunk_indices_without_sending_them(caplog):
    client, completions = make_client(make_response(content="正文"))

    client.chat(
        [{"role": "user", "content": "prompt"}],
        role="editor",
        chapter_index=4,
        chunk_index=2,
    )

    event = llm_events(caplog)[0]
    assert event["chapter_index"] == 4
    assert event["chunk_index"] == 2
    sent = completions.calls[0]
    assert "chapter_index" not in sent
    assert "chunk_index" not in sent


def make_routing_bot(client):
    bot = object.__new__(FusionResearchBot)
    bot.cfg = {}
    bot.route = "deepseek_standard"
    bot.llm = client
    return bot


def test_chapter_scope_inherited_by_agent_calls_and_reset_afterward(caplog):
    client, _ = make_client([
        make_response(content="writer"),
        make_response(content="factcheck"),
        make_response(content="reviewer"),
        make_response(content="outside"),
    ])
    bot = make_routing_bot(client)

    with engine_module.chapter_call_index(2):
        bot._agent_call("writer", [{"role": "user", "content": "write"}])
        bot._agent_call("factcheck", [{"role": "user", "content": "check"}])
        bot._agent_call("reviewer", [{"role": "user", "content": "review"}])
    bot._agent_call("planner", [{"role": "user", "content": "plan"}])

    events = llm_events(caplog)
    assert [event["role"] for event in events] == [
        "writer", "factcheck", "reviewer", "planner",
    ]
    assert [event.get("chapter_index") for event in events] == [2, 2, 2, None]
    assert all("chapter_title" not in event for event in events)


def test_chapter_scope_restores_previous_index_after_exception(caplog):
    client, _ = make_client([
        RuntimeError("boom"),
        make_response(content="outside"),
    ])
    bot = make_routing_bot(client)

    with pytest.raises(RuntimeError, match="boom"):
        with engine_module.chapter_call_index(3):
            # 直接验证上下文管理器的复位；不经过会吞掉 API 异常的 chat 重试。
            raise RuntimeError("boom")
    bot._agent_call("planner", [{"role": "user", "content": "plan"}])

    event = llm_events(caplog)[0]
    assert event.get("chapter_index") is None


def test_chapter_editorial_review_explicit_indices():
    calls = []
    source_one = "### 第一章\n\n" + "第一章有效正文与数据[1]。" * 12
    source_two = "### 第二章\n\n" + "第二章有效正文与数据[1]。" * 12

    def agent_call(role, messages, **kwargs):
        calls.append((role, kwargs.get("chapter_index"), kwargs.get("chunk_index")))
        index = kwargs["chapter_index"]
        if index == 1:
            return "### 第一章\n\n" + "第一章统稿正文与数据[1]。" * 12
        return ""

    bot = object.__new__(FusionResearchBot)
    bot._agent_call = agent_call
    bot._coverage_notes = []
    bot._editorial_review_chapters([source_one, source_two])

    assert calls == [("editor", 1, None), ("editor", 2, None)]


def test_write_chapters_wraps_each_w1_scope_and_resets_afterward():
    observed = []
    draft = "正文" * 550
    evidence = [{"meta": {
        "title": "来源",
        "url": "https://example.com/source",
        "content": "市场规模100亿元",
        "claim_nature": "第三方数据",
    }}]
    index_var = getattr(engine_module, "_current_chapter_index", None)

    def agent_call(role, messages, **kwargs):
        observed.append(index_var.get() if index_var is not None else None)
        return draft

    bot = object.__new__(FusionResearchBot)
    bot.cfg = {
        "enable_expand_gap_fill": False,
        "enable_self_check_writing": False,
        "enable_ai_knowledge_fallback": True,
    }
    bot.outline = {"chapters": [
        {"title": "第一章", "pages": 2, "material_idxs": []},
        {"title": "第二章", "pages": 2, "material_idxs": []},
    ]}
    bot._state_store = None
    bot.memory = SimpleNamespace(search=lambda *args, **kwargs: evidence)
    bot._cluster_reports = []
    bot.global_context = SimpleNamespace(update_from_chapter=lambda *args: None)
    bot.llm = None
    bot.refined_task = "测试任务"
    bot._agent_call = agent_call
    bot._extract_section_from_draft = lambda *args: "骨架"
    bot._sanitize_chapter_output = lambda text: text
    bot.critic_and_rewrite = lambda text, title: text
    bot._persist_chapter = lambda *args: None
    bot._editorial_review = lambda chapters: chapters

    bot.write_chapters("骨架")

    assert observed == [1, 2]
    assert index_var is not None
    assert index_var.get() is None


def test_chunk_editorial_review_passes_one_based_chunk_index():
    calls = []
    chapter = "### 第一章\n\n" + "有效正文与数据[1]。" * 800

    def agent_call(role, messages, **kwargs):
        calls.append(kwargs.get("chunk_index"))
        return chapter

    bot = object.__new__(FusionResearchBot)
    bot.cfg = {"editor_chunk_words": 5000, "editor_overlap_words": 500}
    bot._agent_call = agent_call

    # 分片结果无需成功合并；本测试只检查调用归因，不让章节匹配分支影响断言。
    bot._editorial_review_chapters = lambda chapters: chapters
    bot._editorial_review([chapter])

    assert len(calls) == 3
    assert calls == [1, 2, 3]


def test_default_reasoning_effort_mapping_only_enables_writer_none():
    mapping = config_module.DEFAULT_CONFIG["reasoning_effort_by_role"]

    assert mapping == {"writer": "none"}


def test_writer_default_effort_applies_when_config_key_is_missing():
    client, completions = make_client(make_response(content="正文"))

    client.chat([{"role": "user", "content": "prompt"}], role="writer")

    assert completions.calls[0]["reasoning_effort"] == "none"


def test_empty_role_effort_mapping_explicitly_disables_parameter():
    client, completions = make_client(make_response(content="正文"))
    client.cfg["reasoning_effort_by_role"] = {}

    client.chat([{"role": "user", "content": "prompt"}], role="writer")

    assert "reasoning_effort" not in completions.calls[0]


def test_agent_role_mapping_sends_writer_effort_only_for_configured_role():
    client, completions = make_client([
        make_response(content="writer"),
        make_response(content="factcheck"),
        make_response(content="editor"),
        make_response(content="planner"),
    ])
    client.cfg["reasoning_effort_by_role"] = {"writer": "none"}
    bot = make_routing_bot(client)

    for role in ("writer", "factcheck", "editor", "planner"):
        bot._agent_call(role, [{"role": "user", "content": "prompt"}])

    calls = completions.calls
    assert calls[0]["reasoning_effort"] == "none"
    for call in calls[1:]:
        assert "reasoning_effort" not in call


def test_role_mapping_and_explicit_chat_argument_can_enable_other_roles():
    client, completions = make_client([
        make_response(content="factcheck"),
        make_response(content="explicit"),
    ])
    client.cfg["reasoning_effort_by_role"] = {"factcheck": "low"}
    bot = make_routing_bot(client)

    bot._agent_call("factcheck", [{"role": "user", "content": "prompt"}])
    client.chat(
        [{"role": "user", "content": "prompt"}],
        role="factcheck",
        reasoning_effort="high",
    )

    assert [call["reasoning_effort"] for call in completions.calls] == [
        "low", "high",
    ]


@pytest.mark.parametrize("mapping", [
    ["not", "a", "mapping"],
    {"writer": "unsupported-effort"},
    {"writer": 7},
])
def test_invalid_reasoning_effort_config_does_not_override_explicit_argument(mapping):
    client, completions = make_client(make_response(content="正文"))
    client.cfg["reasoning_effort_by_role"] = mapping

    assert client.chat(
        [{"role": "user", "content": "prompt"}],
        role="writer",
        reasoning_effort="low",
    ) == "正文"

    assert completions.calls[0]["reasoning_effort"] == "low"


def test_server_rejecting_reasoning_effort_retries_without_parameter(
    caplog, monkeypatch,
):
    monkeypatch.setattr(config_module.time, "sleep", lambda _seconds: None)
    client, completions = make_client([
        RuntimeError("Unsupported parameter: reasoning_effort"),
        make_response(content=" recovered "),
    ])
    client.cfg["reasoning_effort_by_role"] = {"writer": "none"}

    result = client.chat(
        [{"role": "user", "content": "prompt"}],
        role="writer",
        max_tokens=777,
    )

    assert result == " recovered "
    assert len(completions.calls) == 2
    assert completions.calls[0]["reasoning_effort"] == "none"
    assert "reasoning_effort" not in completions.calls[1]
    events = llm_events(caplog)
    assert [event["status"] for event in events] == ["retry", "success"]
    assert all(event["max_tokens"] == 777 for event in events)


def test_success_event_records_max_tokens_and_effective_reasoning_effort(caplog):
    client, _ = make_client(make_response(content="正文"))
    client.cfg["reasoning_effort_by_role"] = {"writer": "none"}

    client.chat(
        [{"role": "user", "content": "prompt"}],
        role="writer",
        max_tokens=321,
    )

    event = llm_events(caplog)[0]
    assert event["max_tokens"] == 321
    assert event["reasoning_effort"] == "none"
    assert event["raw_output_chars"] == len("正文")
