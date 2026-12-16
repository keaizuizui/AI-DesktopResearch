#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.2.3 写作验收：坏章不得作为成功正文进入恢复和交付。"""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(RESEARCH_DIR))

from engine import FusionResearchBot


def bare_bot(**attrs):
    bot = object.__new__(FusionResearchBot)
    bot.cfg = {}
    for key, value in attrs.items():
        setattr(bot, key, value)
    return bot


def test_editorial_review_rejects_meta_reply_and_keeps_source():
    source = "### 市场规模\n\n2025 年市场规模为 100 亿元[1]。"
    meta = "### 第2章\n\n你的消息中【本章内容】为空，请提供完整正文，我无法润色。"
    calls = []

    def agent_call(role, messages, **kwargs):
        calls.append(role)
        return meta

    bot = bare_bot(_agent_call=agent_call)
    out = bot._editorial_review_chapters([source])

    assert out == [source]
    assert len(calls) == 1


def test_editorial_review_accepts_substantive_rewrite():
    source = "### 市场规模\n\n2025 年市场规模为 100 亿元[1]。"
    rewritten = "### 市场规模\n\n据公开资料，2025 年市场规模为 100 亿元[1]。"

    bot = bare_bot(_agent_call=lambda *a, **k: rewritten)
    out = bot._editorial_review_chapters([source])

    assert len(out) == 1
    assert "100 亿元" in out[0]
    assert "[1]" in out[0]


def test_ensure_chapter_integrity_rebuilds_outline_order_and_excludes_appendix():
    outline = {"chapters": [
        {"title": "市场规模", "points": []},
        {"title": "竞争格局", "points": []},
        {"title": "渠道变革", "points": []},
    ]}
    good_market = "### 市场规模\n\n市场规模正文包含足够的事实与数据分析。" * 4
    good_competition = "### 竞争格局\n\n竞争格局正文包含品牌份额与渠道分析。" * 4
    appendix = "### 参考文献与数据来源\n\n[1] https://example.com"
    bot = bare_bot(
        outline=outline,
        chapters_md=[good_competition, appendix, good_market],
        cfg={"enable_ai_knowledge_fallback": False},
        _write_ai_knowledge_chapter=lambda ch: "",
        _persist_chapter=lambda *a: None,
    )

    bot._ensure_chapter_integrity()

    titles = []
    for text in bot.chapters_md:
        line = next((x for x in text.splitlines() if x.startswith("#")), "")
        titles.append(line)
    assert "市场规模" in titles[0]
    assert "竞争格局" in titles[1]
    assert not any("参考文献" in title for title in titles[:2])
    assert len(bot.chapters_md) == 4
    assert "参考文献" in titles[3]


def test_summary_page_budget_is_capped_and_pages_reallocated_to_body():
    bot = bare_bot()
    chapters = [{"title": "核心发现摘要", "pages": 4}]
    chapters += [{"title": f"第{i}章 分析", "pages": 3} for i in range(2, 9)]

    result = bot._enforce_page_budget(chapters, 25)

    assert sum(ch["pages"] for ch in result) == 25
    assert result[0]["pages"] <= 2
    assert min(ch["pages"] for ch in result[1:]) >= 3


def test_search_step_sets_research_year_from_original_task():
    calls = []

    class Searcher:
        def set_research_context(self, task):
            calls.append(task)
            return 2025

    async def depth_search():
        calls.append("searched")

    bot = bare_bot(raw_task="分析 2025 年中国无糖茶市场", refined_task="",
                   searcher=Searcher(), depth_search=depth_search)
    import asyncio
    asyncio.run(bot._step_deep_search())

    assert calls == ["分析 2025 年中国无糖茶市场", "searched"]


def test_final_outline_validation_rejects_missing_chapter_even_if_order_is_valid():
    from chapter_guard import validate_chapters

    titles = ["市场规模", "竞争格局", "渠道变革"]
    chapters = [
        "### 市场规模\n\n" + "市场数据与分析正文。" * 12,
        "### 竞争格局\n\n" + "品牌份额与竞争分析正文。" * 12,
    ]
    result = validate_chapters(chapters, titles)

    assert result["valid"] is False
    assert any(issue.startswith("chapter_count_mismatch") for issue in result["issues"])
    assert any(issue.startswith("missing_chapter:2") for issue in result["issues"])


def test_structural_appendix_before_business_chapters_does_not_cause_missing(tmp_path):
    from task_state import TaskStateStore

    store = TaskStateStore(str(tmp_path / "out"), "research_20261216_120000")
    bot = bare_bot(
        _state_store=store,
        outline={"chapters": [{"title": "市场规模", "material_idxs": []}]},
        chapters_md=[
            "### 参考文献与数据来源\n\n[1] https://example.com",
            "### 市场规模\n\n" + "市场数据与分析正文。" * 12,
        ],
    )

    assert bot._saved_business_chapters_valid() is True


def test_extra_front_draft_and_generic_appendix_do_not_displace_real_chapter(tmp_path):
    from task_state import TaskStateStore

    store = TaskStateStore(str(tmp_path / "out"), "research_20261216_120000")
    bot = bare_bot(
        _state_store=store,
        outline={"chapters": [{"title": "市场规模", "material_idxs": []}]},
        chapters_md=[
            "### 重复残稿\n\n这是未登记的额外内容。" * 10,
            "### 附录\n\n未登记的通用附录内容。",
            "### 市场规模\n\n" + "市场数据与分析正文。" * 12,
        ],
    )

    assert bot._saved_business_chapters_valid() is True


def test_delivery_resume_rejects_invalid_saved_chapters(tmp_path):
    from task_state import TaskStateStore

    store = TaskStateStore(str(tmp_path / "out"), "research_20261216_120000")
    bot = bare_bot(
        _state_store=store,
        outline={"chapters": [{"title": "市场规模", "material_idxs": []}]},
        chapters_md=["### 市场规模\n\n请提供完整正文，当前内容为空，我无法润色。"],
    )

    assert bot._saved_business_chapters_valid() is False


def test_persist_chapters_archives_stale_slots_and_clears_empty_current_slot(tmp_path):
    from task_state import TaskStateStore

    store = TaskStateStore(str(tmp_path / "out"), "research_20261216_120000")
    for name, text in [
        ("chapters/01.md", "旧第一章"),
        ("chapters/02.md", "当前范围内应清空的旧稿"),
        ("chapters/03.md", "已失效的旧附录"),
        ("chapters/11.md", "更旧的残留来源表"),
    ]:
        store.save_text(name, text)
    bot = bare_bot(
        _state_store=store,
        outline={"chapters": [{"title": "市场规模", "material_idxs": []}]},
        chapters_md=["### 市场规模\n\n" + "有效正文内容。" * 20, ""],
    )

    bot._persist_chapters()

    assert "有效正文内容" in store.read_text("chapters/01.md")
    assert store.read_text("chapters/02.md") == ""
    assert store.read_text("chapters/11.md") == ""
    stale = list((Path(store.task_dir) / "chapters_stale").glob("*.md"))
    assert len(stale) == 2


def test_placeholders_are_not_reused_as_completed_chapters(tmp_path):
    from task_state import TaskStateStore

    store = TaskStateStore(str(tmp_path / "out"), "research_20261216_120000")
    outline = {"chapters": [{"title": "市场规模", "material_idxs": []}]}
    bot = bare_bot(_state_store=store, outline=outline)
    store.save_text("chapters/01.md", "### 市场规模\n\n请提供完整正文，当前内容为空，我无法润色。")
    store.save_artifact("chapter_manifest", {
        "outline_hash": bot._outline_version(),
        "chapters": [],
    })

    reusable = bot._load_reusable_chapters(outline["chapters"])
    assert reusable == {}
