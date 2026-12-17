#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""双向审稿输出预算与问题长度约束；全部使用假 LLM，不访问网络。"""

import json
import sys
from pathlib import Path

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
