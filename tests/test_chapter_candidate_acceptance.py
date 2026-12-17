#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""章节候选验收：坏稿停止无效往返，失败重写不得覆盖有效正文。"""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for path in (ROOT, RESEARCH_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from engine import FusionResearchBot, ResearchState


VALID_SENTENCE = "公开数据显示市场规模持续扩张，头部企业加速布局渠道。"
VALID_CHAPTER = "### 市场规模\n\n" + VALID_SENTENCE * 40
TRUNCATED_CHAPTER = VALID_CHAPTER + "\n\n2024年占比由28.2%升至"


def make_writing_bot(agent_call, **overrides):
    evidence = [{"meta": {
        "title": "来源",
        "url": "https://example.com/source",
        "content": "市场规模100亿元",
        "claim_nature": "第三方数据",
    }}]
    persist_calls = []
    critic_calls = []
    factcheck_calls = []

    def critic(text, title):
        critic_calls.append(text)
        return overrides.pop("critic_result", text)

    def factcheck(text, title, index):
        factcheck_calls.append(text)
        return overrides.pop("factcheck_result", text)

    bot = object.__new__(FusionResearchBot)
    bot.cfg = {
        "enable_expand_gap_fill": False,
        "enable_self_check_writing": False,
        "enable_ai_knowledge_fallback": False,
    }
    bot.outline = {"chapters": [
        {"title": "市场规模", "pages": 2, "material_idxs": []},
    ]}
    bot._state_store = None
    bot.memory = SimpleNamespace(search=lambda *args, **kwargs: evidence)
    bot.state = ResearchState(search_budget=1)
    bot._cluster_reports = []
    bot.global_context = SimpleNamespace(update_from_chapter=lambda *args: None)
    bot.llm = None
    bot.all_materials = []
    bot.refined_task = "无糖茶市场"
    bot._agent_call = agent_call
    bot._extract_section_from_draft = lambda *args: "骨架"
    bot._sanitize_chapter_output = lambda text: text
    bot.critic_and_rewrite = critic
    bot._factcheck_chapter = factcheck
    bot._persist_chapter = lambda idx, text: persist_calls.append((idx, text))
    bot._editorial_review = lambda chapters: chapters
    bot._rewrite_chapter_queries = lambda *args, **kwargs: []
    bot._append_materials = lambda items: None
    bot._material_relevant = lambda material, task: True
    bot.searcher = SimpleNamespace(multi_search=lambda *args, **kwargs: [])
    bot._test_persist_calls = persist_calls
    bot._test_critic_calls = critic_calls
    bot._test_factcheck_calls = factcheck_calls
    for key, value in overrides.items():
        setattr(bot, key, value)
    return bot


def test_truncated_initial_draft_does_not_enter_expansion_factcheck_or_review():
    writer_calls = []

    def agent_call(role, messages, **kwargs):
        if role == "writer":
            writer_calls.append(messages[-1]["content"])
        return TRUNCATED_CHAPTER

    bot = make_writing_bot(
        agent_call,
        cfg={
            "enable_expand_gap_fill": False,
            "enable_self_check_writing": True,
            "enable_ai_knowledge_fallback": False,
        },
    )

    with pytest.raises(RuntimeError, match="正文生成失败"):
        bot.write_chapters("骨架")

    assert len(writer_calls) == 2  # 只允许首次生成后的一次同路径重试
    assert bot._test_factcheck_calls == []
    assert bot._test_critic_calls == []
    assert bot._test_persist_calls == []


def test_structurally_valid_short_summary_is_not_placeholder():
    short = "### 核心结论\n\n增速放缓，结构升级仍在继续。"

    assert FusionResearchBot._is_placeholder_chapter(short) is False


def test_invalid_review_rewrite_keeps_previous_valid_chapter():
    bot = make_writing_bot(
        lambda *args, **kwargs: VALID_CHAPTER,
        critic_result=TRUNCATED_CHAPTER,
    )

    bot.write_chapters("骨架")

    assert bot.chapters_md == [VALID_CHAPTER]
    assert bot._test_persist_calls == [(0, VALID_CHAPTER)]


def test_invalid_expansion_candidate_keeps_previous_valid_chapter():
    def agent_call(role, messages, **kwargs):
        prompt = messages[-1]["content"]
        if "篇幅不足" in prompt:
            return TRUNCATED_CHAPTER
        return VALID_CHAPTER

    bot = make_writing_bot(agent_call)

    bot.write_chapters("骨架")

    assert bot.chapters_md == [VALID_CHAPTER]
    assert bot._test_persist_calls == [(0, VALID_CHAPTER)]


def test_invalid_trim_candidate_keeps_previous_valid_chapter():
    long_chapter = "### 市场规模\n\n" + VALID_SENTENCE * 60
    truncated_long = long_chapter + "\n\n2024年占比由28.2%升至"

    def agent_call(role, messages, **kwargs):
        prompt = messages[-1]["content"]
        if prompt.startswith("请把下面这一章从约"):
            return truncated_long
        return long_chapter

    bot = make_writing_bot(agent_call)

    bot.write_chapters("骨架")

    assert bot.chapters_md == [long_chapter]
    assert bot._test_persist_calls == [(0, long_chapter)]


def test_invalid_factcheck_rewrite_keeps_previous_valid_chapter():
    bot = make_writing_bot(
        lambda *args, **kwargs: VALID_CHAPTER,
        cfg={
            "enable_expand_gap_fill": False,
            "enable_self_check_writing": True,
            "enable_ai_knowledge_fallback": False,
        },
        factcheck_result=TRUNCATED_CHAPTER,
    )

    bot.write_chapters("骨架")

    assert bot.chapters_md == [VALID_CHAPTER]
    assert bot._test_persist_calls == [(0, VALID_CHAPTER)]


REAL_BROKEN_TABLE = """
| 指标 | 数值 | 来源 |
| --- | --- | --- |
| 东方树叶营收 | 约85亿元 | [10] |
| 前两大品牌市占率合计（2026年旺季） | 91[11][11][11]

> 规模扩张与增速换挡的背后是需求端结构变化。
"""


def test_real_incomplete_table_followed_by_transition_stops_chapter():
    broken = VALID_CHAPTER + REAL_BROKEN_TABLE
    critic_calls = []

    def critic(text, title):
        critic_calls.append(text)
        return text

    bot = make_writing_bot(lambda *args, **kwargs: broken)
    bot.critic_and_rewrite = critic

    with pytest.raises(RuntimeError, match="正文生成失败"):
        bot.write_chapters("骨架")

    assert critic_calls == []
    assert bot._test_persist_calls == []


def test_legal_ragged_table_without_abnormal_citation_tail_is_accepted():
    # GFM 允许省略尾部空单元格；只有列数差异，不能据此误杀正常表格。
    ragged_table = """
| 指标 | 数值 | 来源 |
| --- | --- | --- |
| 东方树叶营收 | 约85亿元 | [10] |
| 区域增速 | 25%

> 下一段继续讨论渠道变化。
"""
    chapter = VALID_CHAPTER + ragged_table
    bot = make_writing_bot(lambda *args, **kwargs: chapter)

    bot.write_chapters("骨架")

    assert bot.chapters_md == [chapter]
    assert bot._test_persist_calls == [(0, chapter)]
