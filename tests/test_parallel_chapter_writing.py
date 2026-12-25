#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐章写作可选并行开关：默认开启（可关闭回退串行）、并发边界、等价性与异常语义。"""

import re
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for path in (ROOT, RESEARCH_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import config as config_module  # noqa: E402
import engine as engine_module  # noqa: E402
from engine import FusionResearchBot, ResearchState  # noqa: E402
from shared.search.models import SearchResult  # noqa: E402

MAIN_THREAD_NAME = threading.main_thread().name
FILLER = "行业渠道持续扩张，品牌布局不断深化。"


def _title_from_messages(messages):
    content = messages[-1]["content"]
    match = re.search(r"【章节标题】【(.*?)】", content)
    return match.group(1) if match else ""


def _valid_draft(title, lead=""):
    text = f"### {title}\n\n{lead}"
    while engine_module.count_words(text) < 600:
        text += FILLER
    return text


def _material(title, content):
    return SearchResult(
        title=title,
        url=f"https://example.com/{abs(hash(title))}",
        content=content,
        source_type="report",
        claim_nature="第三方数据",
    )


def _make_bot(agent_call, materials=None, chapters=None, cfg=None, **overrides):
    materials = list(materials or [])
    evidence_by_id = {
        m.material_id: {"meta": m.to_dict(), "text": getattr(m, "content", ""), "score": 1.0}
        for m in materials
    }
    bot = object.__new__(FusionResearchBot)
    bot.cfg = {
        "enable_expand_gap_fill": False,
        "expand_min_materials": 1,
        "original_library_enabled": False,
        "original_library_retrieval_enabled": False,
        "enable_self_check_writing": False,
        "enable_ai_knowledge_fallback": False,
        "gptr_resource_report_enabled": False,
        "chapter_min_length_ratio": 0.9,
        "chapter_max_length_ratio": 1.15,
    }
    if cfg:
        bot.cfg.update(cfg)
    bot.outline = {
        "title": "测试报告",
        "chapters": chapters or [
            {"title": "市场规模", "pages": 1, "material_idxs": []},
        ],
    }
    bot._state_store = None
    bot.all_materials = materials
    bot._cluster_reports = []
    bot.refined_task = "无糖茶市场"
    bot.state = ResearchState(search_budget=0)
    bot.llm = SimpleNamespace(available=False)
    bot.global_context = SimpleNamespace(update_from_chapter=lambda *a, **k: None)
    bot.chapters_md = []
    bot._agent_call = agent_call
    bot.memory = SimpleNamespace(
        get_by_ids=lambda refs: [evidence_by_id[r] for r in refs if r in evidence_by_id],
        search=lambda *a, **k: list(evidence_by_id.values()),
    )
    bot._extract_section_from_draft = lambda *a: "骨架"
    bot._sanitize_chapter_output = lambda text: text
    bot._factcheck_chapter = lambda text, title, idx: text
    bot.critic_and_rewrite = lambda text, title: text
    bot._persist_chapter = lambda idx, text: None
    bot._editorial_review = lambda chs: chs
    bot._rewrite_chapter_queries = lambda *a, **k: []
    bot._append_materials = lambda items: items
    bot._material_relevant = lambda material, task=None: True
    bot.searcher = SimpleNamespace(multi_search=lambda *a, **k: [])
    for key, value in overrides.items():
        setattr(bot, key, value)
    return bot


def test_parallel_chapter_writing_defaults_on_in_config():
    assert config_module.DEFAULT_CONFIG["enable_parallel_chapter_writing"] is True
    assert config_module.DEFAULT_CONFIG["chapter_write_workers"] == 3


def test_disabled_switch_runs_serial_writer_calls_in_chapter_order():
    materials = [_material("来源一", "市场规模100亿元。"), _material("来源二", "渠道规模200亿元。")]
    chapters = [
        {"title": "市场规模", "pages": 1, "material_idxs": [materials[0].material_id]},
        {"title": "渠道格局", "pages": 1, "material_idxs": [materials[1].material_id]},
    ]
    calls = []

    def agent_call(role, messages, **kwargs):
        title = _title_from_messages(messages)
        calls.append((title, threading.current_thread().name))
        return _valid_draft(title)

    bot = _make_bot(
        agent_call,
        materials=materials,
        chapters=chapters,
        cfg={"enable_parallel_chapter_writing": False},
    )
    bot.write_chapters("")

    assert [title for title, _ in calls] == ["市场规模", "渠道格局"]
    assert [name for _, name in calls] == [MAIN_THREAD_NAME, MAIN_THREAD_NAME]
    assert len(bot.chapters_md) == 2


def test_parallel_writing_runs_writers_concurrently_and_keeps_workers_pure():
    materials = [
        _material("来源一", "市场规模100亿元。"),
        _material("来源二", "渠道规模200亿元。"),
        _material("来源三", "价格带布局完善。"),
    ]
    chapters = [
        {"title": "第一章", "pages": 1, "material_idxs": [materials[0].material_id]},
        {"title": "第二章", "pages": 1, "material_idxs": [materials[1].material_id]},
        {"title": "第三章", "pages": 1, "material_idxs": [materials[2].material_id]},
    ]
    lock = threading.Lock()
    state = {"active": 0, "max_active": 0}
    observed_indices = []
    worker_snapshots = []
    index_var = getattr(engine_module, "_current_chapter_index", None)
    bot_holder = {}

    def agent_call(role, messages, **kwargs):
        title = _title_from_messages(messages)
        bot = bot_holder["bot"]
        with lock:
            state["active"] += 1
            state["max_active"] = max(state["max_active"], state["active"])
            observed_indices.append((
                title,
                index_var.get() if index_var is not None else None,
                threading.current_thread().name,
            ))
            worker_snapshots.append((
                list(bot.chapters_md),
                dict(bot._chapter_tm_map),
                dict(bot._cited_value_refs),
            ))
        time.sleep(0.12)
        with lock:
            state["active"] -= 1
        return _valid_draft(title)

    bot = _make_bot(
        agent_call,
        materials=materials,
        chapters=chapters,
        cfg={
            "enable_parallel_chapter_writing": True,
            "chapter_write_workers": 3,
        },
    )
    bot_holder["bot"] = bot

    forbidden = []
    persist_calls = []
    global_calls = []

    def guard(name, fn):
        def wrapper(*args, **kwargs):
            forbidden.append((name, threading.current_thread().name))
            if threading.current_thread().name.startswith("chapter-writer"):
                raise AssertionError(f"worker 线程禁止调用 {name}")
            return fn(*args, **kwargs)
        return wrapper

    original_get_by_ids = bot.memory.get_by_ids
    original_search = bot.memory.search
    bot.memory.get_by_ids = guard("memory.get_by_ids", original_get_by_ids)
    bot.memory.search = guard("memory.search", original_search)
    bot._append_materials = guard("_append_materials", bot._append_materials)
    bot.searcher.multi_search = guard("searcher.multi_search", bot.searcher.multi_search)
    bot.state.has_budget = guard("state.has_budget", bot.state.has_budget)
    bot._persist_chapter = guard(
        "_persist_chapter",
        lambda idx, text: persist_calls.append((idx, text)),
    )
    bot.global_context = SimpleNamespace(update_from_chapter=guard(
        "global_context.update_from_chapter",
        lambda *args, **kwargs: global_calls.append(args[0][:12] if args else ""),
    ))

    bot.write_chapters("")

    assert state["max_active"] >= 2
    assert sorted((index, title) for title, index, _ in observed_indices) == [
        (1, "第一章"),
        (2, "第二章"),
        (3, "第三章"),
    ]
    assert all(name.startswith("chapter-writer") for _, _, name in observed_indices)
    assert all(not chapters and not tm_map and not cited
               for chapters, tm_map, cited in worker_snapshots)
    assert all(not name.startswith("chapter-writer") for _, name in forbidden)
    assert any(name == "_persist_chapter" and thread == MAIN_THREAD_NAME
               for name, thread in forbidden)
    assert any(name == "global_context.update_from_chapter" and thread == MAIN_THREAD_NAME
               for name, thread in forbidden)
    assert [idx for idx, _ in persist_calls] == [0, 1, 2]
    assert len(bot.chapters_md) == 3
    assert index_var is not None
    assert index_var.get() is None


def test_parallel_equivalence_with_serial_including_cross_chapter_citation_inheritance():
    m1 = _material("市场规模来源", "无糖茶市场规模368亿元，同比增长25.6%。")
    m2 = _material("渠道调研", "渠道调研显示，样本门店数量500家。")
    materials = [m1, m2]
    chapters = [
        {"title": "市场规模", "pages": 1, "material_idxs": [m1.material_id]},
        {"title": "渠道趋势", "pages": 1, "material_idxs": [m2.material_id]},
    ]

    def run(parallel):
        events = []
        persist_calls = []

        def agent_call(role, messages, **kwargs):
            title = _title_from_messages(messages)
            if title == "市场规模":
                return _valid_draft(
                    title, lead="无糖茶市场规模368亿元[1]，同比增长25.6%。\n\n")
            return _valid_draft(
                title, lead="无糖茶市场规模368亿元，同比增长25.6%，样本门店500家。\n\n")

        bot = _make_bot(
            agent_call,
            materials=materials,
            chapters=chapters,
            cfg={
                "enable_parallel_chapter_writing": parallel,
                "chapter_write_workers": 2,
                "enable_self_check_writing": True,
            },
        )

        def factcheck(text, title, idx):
            assert idx in bot._chapter_tm_map
            events.append(("factcheck", idx))
            return text

        def critic(text, title):
            events.append(("critic", title))
            return text

        bot._factcheck_chapter = factcheck
        bot.critic_and_rewrite = critic
        bot._persist_chapter = lambda idx, text: persist_calls.append((idx, text))
        bot.global_context = SimpleNamespace(
            update_from_chapter=lambda *a, **k: events.append(("global", k.get("title", a[1] if len(a) > 1 else ""))),
        )
        bot.write_chapters("")
        return {
            "chapters_md": list(bot.chapters_md),
            "persist": persist_calls,
            "tm_map": bot._chapter_tm_map,
            "cited": bot._cited_value_refs,
            "events": events,
        }

    serial = run(False)
    parallel = run(True)

    assert parallel["chapters_md"] == serial["chapters_md"]
    assert parallel["persist"] == serial["persist"]
    assert [idx for idx, _ in parallel["persist"]] == [0, 1]
    assert parallel["tm_map"] == serial["tm_map"]
    assert set(parallel["tm_map"].keys()) == {0, 1}
    assert parallel["cited"] == serial["cited"]
    assert parallel["events"] == serial["events"]
    assert "368亿元[1]" in parallel["chapters_md"][1]
    assert "25.6%[1]" in parallel["chapters_md"][1]
    assert "500家[2]" in parallel["chapters_md"][1]


def test_parallel_reuses_existing_chapter_without_llm_or_persist():
    m0 = _material("来源零", "市场规模100亿元。")
    m2 = _material("来源二", "价格带300元。")
    existing_text = _valid_draft("渠道趋势", lead="已有渠道正文。\n\n")
    chapters = [
        {"title": "市场规模", "pages": 1, "material_idxs": [m0.material_id]},
        {"title": "渠道趋势", "pages": 1, "material_idxs": [m0.material_id]},
        {"title": "价格带", "pages": 1, "material_idxs": [m2.material_id]},
    ]
    called_titles = []
    persist_calls = []

    def agent_call(role, messages, **kwargs):
        title = _title_from_messages(messages)
        called_titles.append(title)
        return _valid_draft(title)

    bot = _make_bot(
        agent_call,
        materials=[m0, m2],
        chapters=chapters,
        cfg={"enable_parallel_chapter_writing": True, "chapter_write_workers": 2},
        _state_store=object(),
        _load_reusable_chapters=lambda chs: {1: existing_text},
    )
    bot._persist_chapter = lambda idx, text: persist_calls.append((idx, text))

    bot.write_chapters("")

    assert called_titles == ["市场规模", "价格带"]
    assert bot.chapters_md[1] == existing_text
    assert [idx for idx, _ in persist_calls] == [0, 2]
    assert set(bot._chapter_tm_map.keys()) == {0, 2}


def test_parallel_worker_errors_raise_first_by_chapter_index_and_keep_state_clean():
    materials = [
        _material("来源一", "规模100亿元。"),
        _material("来源二", "规模200亿元。"),
        _material("来源三", "规模300亿元。"),
    ]
    chapters = [
        {"title": "第一章", "pages": 1, "material_idxs": [materials[0].material_id]},
        {"title": "第二章", "pages": 1, "material_idxs": [materials[1].material_id]},
        {"title": "第三章", "pages": 1, "material_idxs": [materials[2].material_id]},
    ]
    persist_calls = []

    def agent_call(role, messages, **kwargs):
        title = _title_from_messages(messages)
        if title == "第一章":
            time.sleep(0.2)
            raise RuntimeError("chapter-1-boom")
        if title == "第二章":
            time.sleep(0.02)
            raise RuntimeError("chapter-2-boom")
        return _valid_draft(title)

    bot = _make_bot(
        agent_call,
        materials=materials,
        chapters=chapters,
        cfg={"enable_parallel_chapter_writing": True, "chapter_write_workers": 3},
    )
    bot._persist_chapter = lambda idx, text: persist_calls.append((idx, text))

    with pytest.raises(RuntimeError, match="chapter-1-boom"):
        bot.write_chapters("")

    assert bot.chapters_md == []
    assert bot._chapter_tm_map == {}
    assert bot._cited_value_refs == {}
    assert persist_calls == []


def test_chapter_write_workers_one_falls_back_to_serial():
    materials = [_material("来源一", "规模100亿元。"), _material("来源二", "规模200亿元。")]
    chapters = [
        {"title": "第一章", "pages": 1, "material_idxs": [materials[0].material_id]},
        {"title": "第二章", "pages": 1, "material_idxs": [materials[1].material_id]},
    ]
    lock = threading.Lock()
    state = {"active": 0, "max_active": 0}
    calls = []

    def agent_call(role, messages, **kwargs):
        title = _title_from_messages(messages)
        with lock:
            state["active"] += 1
            state["max_active"] = max(state["max_active"], state["active"])
            calls.append((title, threading.current_thread().name))
        time.sleep(0.05)
        with lock:
            state["active"] -= 1
        return _valid_draft(title)

    bot = _make_bot(
        agent_call,
        materials=materials,
        chapters=chapters,
        cfg={"enable_parallel_chapter_writing": True, "chapter_write_workers": 1},
    )
    bot.write_chapters("")

    assert state["max_active"] == 1
    assert [title for title, _ in calls] == ["第一章", "第二章"]
    assert all(name == MAIN_THREAD_NAME for _, name in calls)
