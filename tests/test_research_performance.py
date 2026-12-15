#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""调研链路提速但不牺牲证据与恢复契约的离线回归。"""

import asyncio
import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for path in (ROOT, RESEARCH_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from config import SearchResult
from engine import FusionResearchBot, GlobalContext, ResearchState
from search import SearchScorer


class RecordingLLM:
    def __init__(self, response=None):
        self.available = True
        self.response = response
        self.calls = []

    def fast(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        return self.response


def material(title="素材", url="https://example.com/a", content="公开数据100亿元"):
    return SearchResult(title=title, url=url, content=content, llm_score=8)


def bare_bot(**attrs):
    bot = object.__new__(FusionResearchBot)
    bot.cfg = {}
    for key, value in attrs.items():
        setattr(bot, key, value)
    return bot


def test_search_scorer_batch_scores_five_results_in_one_llm_call():
    response = json.dumps({
        "results": [
            {"index": i, "score": 6 + i, "facts": [f"事实{i}"],
             "reliability": "high", "reason": "相关"}
            for i in range(1, 6)
        ]
    }, ensure_ascii=False)
    llm = RecordingLLM(response)
    scorer = SearchScorer(llm, {})
    results = [material(f"结果{i}", f"https://example.com/{i}") for i in range(5)]

    scored = scorer.score_batch(results, "无糖茶市场")

    assert len(llm.calls) == 1
    assert [r.llm_score for r in scored[:5]] == [7, 8, 9, 10, 10]
    assert scored[0].facts == ["事实1"]
    assert scored[0].reliability == "high"


def test_batch_scoring_failure_keeps_relevance_and_source_order():
    llm = RecordingLLM("not-json")
    scorer = SearchScorer(llm, {})
    high = material("高相关", "https://example.com/high")
    high.llm_score = 0
    high.relevance_score = 0.9
    high.grade = "A"
    low = material("低相关", "https://example.com/low")
    low.llm_score = 0
    low.relevance_score = 0.1
    low.grade = "C"

    scorer.score_batch([low, high], "无糖茶")

    assert high.llm_score > low.llm_score
    assert 1 <= low.llm_score <= 10


def test_enhanced_url_is_not_fetched_again_by_deep_scrape(monkeypatch, tmp_path):
    import deep_scraper

    url = "https://example.com/high-value"
    item = material(url=url)
    enhancer = SimpleNamespace(extract_article=lambda target: "全文" + "内容" * 300)
    bot = bare_bot(
        cfg={"enable_browser_enhance": True, "enable_deep_scrape": True,
             "deep_scrape_top_n": 5, "output_dir": str(tmp_path),
             "enable_storm_debate": False},
        all_materials=[item],
        searcher=SimpleNamespace(enhancer=enhancer),
    )

    bot._enhance_high_score_materials()
    captured = {}

    def fake_deep_scrape(results, cfg, **kwargs):
        captured["results"] = results
        return []

    monkeypatch.setattr(deep_scraper, "deep_scrape_results", fake_deep_scrape)

    depth_bot = bare_bot(
        cfg=bot.cfg,
        all_materials=[item],
        refined_task="无糖茶",
        raw_task="无糖茶",
        plan_text="",
        plan_directions=[],
        search_batches=[],
        state=ResearchState(search_budget=3),
        searcher=SimpleNamespace(
            search_failure=False,
            deep_research=AsyncMock(return_value=""),
            searched_queries=set(),
        ),
        llm=SimpleNamespace(),
        cost_tracker=None,
        raw_report_path="",
        on_first_batch_done=None,
        _batch_budget_skipped=False,
        _material_relevant=lambda m, task: True,
        _append_materials=lambda items: None,
        _register_search_claims=lambda: None,
        _deduplicate_materials=lambda: None,
        _enhance_high_score_materials=lambda: None,
        _fetched_urls=bot._fetched_urls,
    )
    monkeypatch.setattr("engine.parse_research_to_materials", lambda *a, **k: [])

    asyncio.run(depth_bot.depth_search())

    assert url in bot._fetched_urls
    assert captured["results"] == []


def test_chapter_within_length_tolerance_does_not_trigger_expansion():
    target_words = 1200
    draft = "正文" * 550  # 1100 字，达到目标 1200 字的 90% 以上
    writer_calls = []

    def agent_call(role, messages, **kwargs):
        if role == "writer":
            writer_calls.append(messages)
        return draft

    chapter = {"title": "市场规模", "pages": 2, "material_idxs": []}
    evidence = [{"meta": {
        "title": "来源", "url": "https://example.com/source",
        "content": "市场规模100亿元", "claim_nature": "第三方数据",
    }}]
    memory = SimpleNamespace(search=lambda *a, **k: evidence)
    context = GlobalContext(enabled=False)
    bot = bare_bot(
        cfg={"enable_expand_gap_fill": False, "enable_self_check_writing": False,
             "enable_ai_knowledge_fallback": True},
        outline={"chapters": [chapter]},
        _state_store=None,
        memory=memory,
        state=ResearchState(search_budget=0),
        refined_task="无糖茶",
        all_materials=[],
        llm=SimpleNamespace(available=False),
        _cluster_reports=[],
        global_context=context,
        _agent_call=agent_call,
        _extract_section_from_draft=lambda *a: "骨架",
        _sanitize_chapter_output=lambda text: text,
        critic_and_rewrite=lambda text, title: text,
        _persist_chapter=lambda *a: None,
    )

    bot.write_chapters("骨架")

    assert target_words * 0.9 <= FusionResearchBot._chapter_char_count(draft) < target_words
    assert len(writer_calls) == 1
    assert bot.chapters_md[0] == draft


def test_chapter_integrity_never_replaces_substantive_table_with_ai_fallback():
    chapter = (
        "### 数据表章节\n\n"
        "| 指标 | 2024 | 2025 |\n|---|---:|---:|\n"
        + "".join(f"| 企业{i} | {100+i}亿元 | {120+i}亿元 |\n" for i in range(5))
    )
    bot = bare_bot(
        cfg={"enable_ai_knowledge_fallback": True},
        outline={"chapters": [{"title": "数据表章节"}]},
        chapters_md=[chapter],
    )
    replaced = []
    bot._write_ai_knowledge_chapter = lambda ch: (
        replaced.append(ch["title"]) or "### 数据表章节\n\n【AI训练知识】替代"
    )
    bot._persist_chapter = lambda *args: None

    bot._ensure_chapter_integrity()

    assert replaced == []
    assert "|---|" in bot.chapters_md[0]
    assert "【AI训练知识】替代" not in bot.chapters_md[0]


def test_global_context_is_disabled_by_default_to_avoid_unconsumed_llm_calls():
    llm = RecordingLLM('{"core_facts":["事实"],"key_conclusions":["结论"]}')
    context = GlobalContext()

    context.update_from_chapter("章节" * 1000, "第一章", llm)

    assert llm.calls == []
    assert context.core_facts == []


def test_bidirectional_reviews_run_concurrently():
    active = 0
    max_active = 0
    lock = threading.Lock()

    def agent_call(role, messages, **kwargs):
        nonlocal active, max_active
        with lock:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.08)
        with lock:
            active -= 1
        return json.dumps({"issues": [], "rewrite_needed": False})

    bot = bare_bot(cfg={}, _agent_call=agent_call)
    text = "第一段内容，包含市场规模100亿元。\n\n第二段内容，包含增速20%。"

    assert bot.critic_and_rewrite(text, "市场规模") == text
    assert max_active == 2
