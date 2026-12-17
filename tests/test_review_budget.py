#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""双向审稿输出预算与问题长度约束；全部使用假 LLM，不访问网络。"""

import json
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for path in (ROOT, RESEARCH_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import config as config_module
from engine import FusionResearchBot


CHAPTER = "第一段内容，包含市场规模100亿元。\n\n第二段内容，包含增速20%。"


def make_bot(reviews, cfg=None):
    calls = []

    def agent_call(role, messages, **kwargs):
        calls.append({"role": role, "messages": messages, **kwargs})
        direction = len(calls) - 1
        response = reviews[min(direction, len(reviews) - 1)]
        return response if isinstance(response, str) else json.dumps(
            response, ensure_ascii=False,
        )

    bot = object.__new__(FusionResearchBot)
    bot.cfg = {"enable_parallel_review": False, **(cfg or {})}
    bot._agent_call = agent_call
    return bot, calls


def review_payload(issues, rewrite_needed=True):
    return {
        "issues": issues,
        "rewrite_needed": rewrite_needed,
        "overall_comment": "需修正",
    }


def issue(query, severity, description, location="原句"):
    return {
        "type": "fact_error",
        "location": location,
        "description": description,
        "query": query,
        "severity": severity,
    }


def make_directional_bot(outcomes, cfg=None):
    """按调用顺序返回响应，并允许测试显式模拟 legacy。"""
    calls = []

    def agent_call(role, messages, **kwargs):
        call = {"role": role, "messages": messages, **kwargs}
        calls.append(call)
        assert len(calls) <= len(outcomes), f"意外的第 {len(calls)} 次审稿调用"
        response = outcomes[len(calls) - 1]
        if isinstance(response, Exception):
            raise response
        return response if isinstance(response, str) else json.dumps(
            response, ensure_ascii=False,
        )

    bot = object.__new__(FusionResearchBot)
    bot.cfg = {"enable_parallel_review": False, **(cfg or {})}
    bot._agent_call = agent_call
    return bot, calls


def assert_single_recovery(calls, failed_index):
    failed = calls[failed_index]
    recovery = calls[failed_index + 1]
    assert recovery["reasoning_effort"] == "none"
    assert recovery["max_tokens"] == 1500
    assert recovery["json_mode"] is True
    assert recovery["messages"] == failed["messages"]
    assert "reasoning_effort" not in failed


def test_review_defaults_keep_existing_token_budget_and_bound_json_rows():
    assert config_module.DEFAULT_CONFIG["review_max_tokens"] == 1500
    assert config_module.DEFAULT_CONFIG["review_max_issues"] == 3
    assert config_module.DEFAULT_CONFIG["review_max_description_chars"] == 120
    assert config_module.DEFAULT_CONFIG["review_max_location_chars"] == 160


def test_bidirectional_review_uses_bounded_prompt_and_existing_token_budget():
    bot, calls = make_bot([
        review_payload([], rewrite_needed=False),
        review_payload([], rewrite_needed=False),
    ])

    assert bot.critic_and_rewrite(CHAPTER, "市场规模") == CHAPTER

    assert len(calls) == 2
    for call in calls:
        assert call["role"] == "factcheck"
        assert call["max_tokens"] == 1500
        assert call["json_mode"] is True
        prompt = call["messages"][0]["content"]
        assert "最多输出 3 条 issues" in prompt
        assert "description 不超过 120 字" in prompt
        assert "location 不超过 160 字" in prompt
        assert "overall_comment 不超过 50 字" in prompt


def test_bidirectional_review_prioritizes_high_severity_and_truncates_issue_fields():
    long_description = "问题描述" * 80
    long_location = "涉及原句" * 80
    issues = [
        issue("q-medium-1", "medium", long_description, long_location),
        issue("q-high-1", "high", "高严重度一"),
        issue("q-low-1", "low", "低严重度一"),
        issue("q-high-2", "high", "高严重度二"),
        issue("q-medium-2", "medium", "中严重度二"),
        issue("q-low-2", "low", "低严重度二"),
    ]
    bot, calls = make_bot([
        review_payload(issues),
        review_payload(issues),
    ])
    rewritten = "### 重写后的章节\n\n有效正文。"
    captured = {}

    def do_rewrite(chapter_text, chapter_title, serious):
        captured["serious"] = serious
        return rewritten

    bot._do_rewrite = do_rewrite

    assert bot.critic_and_rewrite(CHAPTER, "市场规模") == rewritten

    serious = captured["serious"]
    assert [row["query"] for row in serious] == [
        "q-high-1", "q-high-2", "q-medium-1",
    ]
    assert len(serious) == 3
    assert all(len(row["description"]) <= 120 for row in serious)
    assert all(len(row["location"]) <= 160 for row in serious)
    assert len(serious[2]["description"]) == 120
    assert len(serious[2]["location"]) == 160


def test_bidirectional_merge_is_capped_before_rewrite_without_changing_intersection():
    fwd = [issue(f"q-f{i}", "high", f"正向问题{i}") for i in range(1, 4)]
    rev = [issue(f"q-r{i}", "high", f"反向问题{i}") for i in range(1, 4)]
    bot, _ = make_bot([review_payload(fwd), review_payload(rev)])
    captured = {}

    def do_rewrite(chapter_text, chapter_title, serious):
        captured["serious"] = serious
        return "重写正文"

    bot._do_rewrite = do_rewrite

    assert bot.critic_and_rewrite(CHAPTER, "市场规模") == "重写正文"
    assert [row["query"] for row in captured["serious"]] == [
        "q-f1", "q-f2", "q-f3",
    ]


def test_bidirectional_intersection_uses_full_lists_before_final_cap():
    fwd = [
        issue("f1", "medium", "正向独有一"),
        issue("f2", "medium", "正向独有二"),
        issue("f3", "medium", "正向独有三"),
        issue("shared", "medium", "双方共同问题"),
    ]
    rev = [
        issue("r1", "medium", "反向独有一"),
        issue("r2", "medium", "反向独有二"),
        issue("r3", "medium", "反向独有三"),
        issue("shared", "medium", "双方共同问题"),
    ]
    bot, _ = make_bot([review_payload(fwd), review_payload(rev)])
    captured = {}

    def do_rewrite(chapter_text, chapter_title, serious):
        captured["serious"] = serious
        return "有效重写正文"

    bot._do_rewrite = do_rewrite

    assert bot.critic_and_rewrite(CHAPTER, "市场规模") == "有效重写正文"
    assert [row["query"] for row in captured["serious"]] == ["shared"]


def test_legacy_review_uses_same_budget_and_priority():
    issues = [
        issue("q-legacy-medium", "medium", "中严重度"),
        issue("q-legacy-high", "high", "高严重度"),
    ]
    bot, calls = make_bot([review_payload(issues)])
    captured = {}

    def do_rewrite(chapter_text, chapter_title, serious):
        captured["serious"] = serious
        return "legacy重写正文"

    bot._do_rewrite = do_rewrite

    assert bot.critic_and_rewrite_legacy(CHAPTER, "市场规模") == "legacy重写正文"
    assert calls[0]["max_tokens"] == 1500
    assert [row["query"] for row in captured["serious"]] == [
        "q-legacy-high", "q-legacy-medium",
    ]


def test_review_budget_config_can_be_tuned_without_changing_models_or_algorithm():
    bot, calls = make_bot(
        [review_payload([], rewrite_needed=False)] * 2,
        cfg={
            "review_max_tokens": 1700,
            "review_max_issues": 2,
            "review_max_description_chars": 40,
            "review_max_location_chars": 60,
        },
    )

    assert bot.critic_and_rewrite(CHAPTER, "市场规模") == CHAPTER

    for call in calls:
        assert call["max_tokens"] == 1700
        prompt = call["messages"][0]["content"]
        assert "最多输出 2 条 issues" in prompt
        assert "description 不超过 40 字" in prompt
        assert "location 不超过 60 字" in prompt


@pytest.mark.parametrize("invalid_review", [
    "",
    "not-json",
    [],
    {},
    {"issues": "not-a-list", "rewrite_needed": False},
    {"issues": [None], "rewrite_needed": False},
    {"issues": [], "rewrite_needed": True},
], ids=[
    "empty",
    "invalid-json",
    "non-object",
    "missing-issues",
    "non-list-issues",
    "no-usable-issue-rows",
    "empty-issues-but-rewrite-needed",
])
def test_invalid_forward_review_gets_one_low_effort_recovery_without_legacy(
    invalid_review,
):
    valid_no_rewrite = review_payload([], rewrite_needed=False)
    bot, calls = make_directional_bot([
        invalid_review,
        valid_no_rewrite,
        valid_no_rewrite,
    ])
    legacy_calls = []
    bot.critic_and_rewrite_legacy = (
        lambda *args: legacy_calls.append(args) or CHAPTER
    )

    assert bot.critic_and_rewrite(CHAPTER, "市场规模") == CHAPTER

    assert len(calls) == 3
    assert_single_recovery(calls, 0)
    assert calls[2]["messages"] != calls[0]["messages"]
    assert "reasoning_effort" not in calls[2]
    assert legacy_calls == []


def test_review_api_exception_is_not_retried_at_review_layer():
    bot, calls = make_directional_bot([
        RuntimeError("AuthenticationError"),
        review_payload([], rewrite_needed=False),
        review_payload([], rewrite_needed=False),
    ])

    assert bot.critic_and_rewrite(CHAPTER, "市场规模") == CHAPTER

    # 首次异常后，反向仍执行；正向不追加 none，legacy 作为第三方 fallback。
    assert len(calls) == 3
    assert [call["messages"] == calls[0]["messages"] for call in calls] == [True, False, True]
    assert all("reasoning_effort" not in call for call in calls)


def test_invalid_reverse_review_recovers_once_without_retrying_valid_forward():
    valid_no_rewrite = review_payload([], rewrite_needed=False)
    bot, calls = make_directional_bot([
        valid_no_rewrite,
        "",
        valid_no_rewrite,
    ])
    legacy_calls = []
    bot.critic_and_rewrite_legacy = (
        lambda *args: legacy_calls.append(args) or CHAPTER
    )

    assert bot.critic_and_rewrite(CHAPTER, "市场规模") == CHAPTER

    assert len(calls) == 3
    assert "reasoning_effort" not in calls[0]
    assert_single_recovery(calls, 1)
    assert legacy_calls == []


def test_both_failed_reviews_get_at_most_two_calls_and_legacy_gets_no_retry():
    bot, calls = make_directional_bot([""] * 5)

    assert bot.critic_and_rewrite(CHAPTER, "市场规模") == CHAPTER

    assert len(calls) == 5
    assert [call.get("reasoning_effort") for call in calls] == [
        None, "none", None, "none", None,
    ]
    assert calls[1]["messages"] == calls[0]["messages"]
    assert calls[3]["messages"] == calls[2]["messages"]
    assert calls[0]["messages"] != calls[2]["messages"]
    # 第 5 次是现有 legacy 单审；它保持原预算且不再做空结果恢复。
    assert calls[4]["messages"] == calls[0]["messages"]
    assert all(call["max_tokens"] == 1500 for call in calls)
    assert all(call["role"] == "factcheck" for call in calls)


def test_legal_empty_issues_without_rewrite_are_not_retried():
    bot, calls = make_directional_bot([
        review_payload([], rewrite_needed=False),
        review_payload([], rewrite_needed=False),
    ])

    assert bot.critic_and_rewrite(CHAPTER, "市场规模") == CHAPTER

    assert len(calls) == 2
    assert all("reasoning_effort" not in call for call in calls)


def test_valid_issue_rows_keep_existing_merge_and_are_not_retried():
    fwd_issue = issue("shared", "high", "共同问题")
    rev_issue = issue("shared", "high", "共同问题")
    bot, calls = make_directional_bot([
        review_payload([fwd_issue]),
        review_payload([rev_issue]),
    ])
    rewrites = []
    bot._do_rewrite = lambda text, title, serious: rewrites.append(serious) or "重写正文"

    assert bot.critic_and_rewrite(CHAPTER, "市场规模") == "重写正文"

    assert len(calls) == 2
    assert all("reasoning_effort" not in call for call in calls)
    assert [row["query"] for row in rewrites[0]] == ["shared"]


def test_parallel_recovery_is_scoped_to_failed_direction_and_prompt():
    valid_no_rewrite = review_payload([], rewrite_needed=False)
    lock = threading.Lock()
    attempts = {"正向": 0, "反向": 0}
    initial_prompts = {}
    recovered_prompts = {}

    def agent_call(role, messages, **kwargs):
        prompt = messages[0]["content"]
        direction = "正向" if "段落顺序已随机打乱" not in prompt else "反向"
        with lock:
            attempt = attempts[direction]
            attempts[direction] += 1
            if attempt == 0:
                initial_prompts[direction] = messages
            else:
                recovered_prompts[direction] = messages
        if direction == "正向" and attempt == 0:
            return ""
        assert messages == initial_prompts[direction]
        assert kwargs["max_tokens"] == 1500
        if attempt == 1:
            assert kwargs["reasoning_effort"] == "none"
        else:
            assert "reasoning_effort" not in kwargs
        return json.dumps(valid_no_rewrite, ensure_ascii=False)

    bot = object.__new__(FusionResearchBot)
    bot.cfg = {"enable_parallel_review": True}
    bot._agent_call = agent_call
    bot.critic_and_rewrite_legacy = lambda *args: pytest.fail("恢复成功后不应进入legacy")

    assert bot.critic_and_rewrite(CHAPTER, "市场规模") == CHAPTER
    assert attempts == {"正向": 2, "反向": 1}
    assert recovered_prompts == {"正向": initial_prompts["正向"]}
