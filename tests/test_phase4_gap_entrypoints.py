#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 4 Step 3/4 离线测试：四补搜入口记账 + need_id 透传 + gap_ledger artifact。

覆盖：
- search.py::_trace_search 透传 need_id（缺省空串）；
- auto_supplement_for_gaps（plan_gap_supplement）/ EXPAND（chapter_expand）/
  chapter_level_denoise（denoise）/ final_gap_check（final_gap）生成 GapNeed，
  且 _trace_ctx 带 need_id、SearchCallRecord.need_id 落盘正确；
- 预算耗尽记 deferred(budget_exhausted)，不静默丢弃；
- gap_ledger artifact 落盘，可与 search_calls artifact 按 need_id/material_ids join；
- 默认搜索行为（调用次数/参数/预算扣减）与基线一致。

全部离线：fake adapter / monkeypatch / tmp_path；无真实 socket、无真实 API。
"""

import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(RESEARCH_DIR))

import engine  # noqa: E402
import search as search_module  # noqa: E402
from config import SearchResult  # noqa: E402
from search import SearchManager  # noqa: E402
from shared.gap_ledger import GapLedger  # noqa: E402
from shared.observability.search_trace import SearchCallTracer  # noqa: E402


class FakeAdapter:
    def __init__(self, results=True):
        self.results = results
        self.calls = []
        self.lock = threading.Lock()

    def search(self, query, max_results=5):
        with self.lock:
            self.calls.append((query, max_results))
            n = len(self.calls)
        if not self.results:
            return []
        return [SearchResult(
            title=f"结果 {query}",
            url=f"https://example.com/phase4/{n}",
            content=f"{query} 的离线正文，用于 Phase4 缺口账本测试",
        )]


class FakeMemory:
    def __init__(self):
        self.added = []

    def add_fast(self, items):
        self.added.extend(items)

    def search(self, *args, **kwargs):
        return [{
            "meta": {
                "material_id": getattr(m, "material_id", ""),
                "title": getattr(m, "title", ""),
                "url": getattr(m, "url", ""),
                "content": getattr(m, "content", ""),
                "claim_nature": getattr(m, "claim_nature", ""),
            }
        } for m in self.added]


def make_manager(state, adapter=None, tracer=None):
    llm = SimpleNamespace(available=False)
    manager = SearchManager(
        {"enable_search_cache": False, "output_dir": "",
         "enable_browser_enhance": False},
        llm,
        budget=state,
        tracer=tracer,
    )
    manager.adapters = [adapter or FakeAdapter(results=True)]
    manager.parallel_search = False
    return manager


def make_bot(state, manager, cfg=None):
    bot = object.__new__(engine.FusionResearchBot)
    bot.state = state
    bot.searcher = manager
    bot.cfg = cfg or {}
    bot.refined_task = "无糖茶市场"
    bot.all_materials = []
    bot._materials_lock = threading.RLock()
    bot.memory = FakeMemory()
    bot._state_store = None
    bot._material_relevant = lambda m, reference="": True
    return bot


@pytest.fixture(autouse=True)
def allow_search_queries(monkeypatch):
    class AllowGuard:
        def govern_search(self, query, agent_id="research"):
            return True, "", {}

    monkeypatch.setattr(search_module, "_SECURITY_AVAILABLE", True)
    monkeypatch.setattr(search_module, "get_security_guard", lambda: AllowGuard())


# ---------------------------------------------------------------------------
# 1. search.py::_trace_search 透传 need_id
# ---------------------------------------------------------------------------

def test_trace_search_passes_need_id_and_defaults_empty():
    tracer = SearchCallTracer()
    manager = make_manager(None, tracer=tracer)
    need_id = "need_0123456789ab"

    results = manager.search("带 need_id 的查询 2026", _trace_ctx={
        "call_site": "chapter_expand", "phase": "chapter_expand",
        "need_id": need_id,
    })
    assert results
    manager.search("默认无 need_id 的查询 2026")

    records = tracer.records()
    assert len(records) == 2
    assert records[0].need_id == need_id
    assert records[0].call_site == "chapter_expand"
    assert records[1].need_id == ""


# ---------------------------------------------------------------------------
# 2. auto_supplement_for_gaps（plan_gap_supplement）
# ---------------------------------------------------------------------------

def test_auto_supplement_records_need_and_trace_ctx_without_behavior_change():
    tracer = SearchCallTracer()
    state = engine.ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter, tracer=tracer)
    bot = make_bot(state, manager, {"auto_supplement": True})
    bot._auto_assign_chapter_materials = lambda: None
    coverage = {"方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"}}

    bot.auto_supplement_for_gaps(coverage)

    # 默认搜索行为不变：1 次外部查询、预算 5 -> 4
    assert len(adapter.calls) == 1
    assert state.search_budget == 4
    ledger = bot._gap_ledger
    needs = ledger.needs_by_stage("plan_gap_supplement")
    assert len(needs) == 1
    need = needs[0]
    assert need.suggested_query == "无糖茶 渠道 库存 2026"
    assert need.gap == "渠道库存"
    assert need.material_ids and len(need.material_ids) == 1
    assert need.status == "deferred" and need.reason == "not_consumed"
    assert need.consumed is False
    # trace ctx 带 need_id 且落盘正确
    recs = [r for r in tracer.records() if r.call_site == "plan_gap_supplement"]
    assert len(recs) == 1
    assert recs[0].need_id == need.need_id
    assert recs[0].material_ids == need.material_ids


def test_auto_supplement_zero_budget_records_deferred_needs():
    state = engine.ResearchState(search_budget=0)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_bot(state, manager, {"auto_supplement": True})
    coverage = {
        "方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"},
        "方向2": {"status": "空缺", "name": "价格带", "query": "无糖茶 价格带 2026"},
    }

    bot.auto_supplement_for_gaps(coverage)

    assert adapter.calls == []
    assert state.search_budget == 0
    needs = bot._gap_ledger.needs_by_stage("plan_gap_supplement")
    assert len(needs) == 2
    assert all(n.status == "deferred" and n.reason == "budget_exhausted" for n in needs)
    assert {n.suggested_query for n in needs} == {
        "无糖茶 渠道 库存 2026", "无糖茶 价格带 2026"}


def test_auto_supplement_density_path_records_needs_and_keeps_budget_behavior():
    class DensityLLM:
        available = True

        def plan(self, *args, **kwargs):
            return json.dumps([{"query": f"无糖茶细分查询{i} 2026"} for i in range(6)],
                              ensure_ascii=False)

        def fast(self, *args, **kwargs):
            return "8"

    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    manager.llm = DensityLLM()
    tracer = SearchCallTracer()
    manager.tracer = tracer
    bot = make_bot(state, manager, {"auto_supplement": True, "search_density_top_k": 3})
    bot._auto_assign_chapter_materials = lambda: None
    coverage = {
        f"方向{i}": {"status": "空缺", "name": f"缺口{i}", "query": f"无糖茶 缺口{i} 2026"}
        for i in range(3)
    }

    bot.auto_supplement_for_gaps(coverage)

    assert len(adapter.calls) == 3
    assert state.search_budget == 0
    needs = bot._gap_ledger.needs_by_stage("plan_gap_supplement")
    assert len(needs) == 3
    assert all(n.material_ids for n in needs)
    assert all(n.status == "deferred" and n.reason == "not_consumed" for n in needs)
    # 密度路径仍以 plan_gap_supplement 归因
    assert any(r.call_site == "plan_gap_supplement" for r in tracer.records())


# ---------------------------------------------------------------------------
# 3. EXPAND（chapter_expand）
# ---------------------------------------------------------------------------

def _make_write_bot(tmp_path, state, manager):
    bot = make_bot(state, manager, {
        "enable_expand_gap_fill": True,
        "expand_min_materials": 3,
        "enable_self_check_writing": False,
        "enable_ai_knowledge_fallback": False,
        "output_dir": str(tmp_path),
    })
    bot.outline = {"chapters": [{"title": "市场规模", "pages": 2, "material_idxs": []}]}
    bot._cluster_reports = []
    bot.global_context = SimpleNamespace(update_from_chapter=lambda *args: None)
    bot.llm = SimpleNamespace(available=False)
    bot._agent_call = lambda role, messages, **kwargs: "正文" * 550
    bot._extract_section_from_draft = lambda *args: "骨架"
    bot._sanitize_chapter_output = lambda text: text
    bot.critic_and_rewrite = lambda text, title: text
    bot._persist_chapter = lambda *args: None
    bot._editorial_review = lambda chapters: chapters
    return bot


def test_expand_records_chapter_expand_need_deferred_until_consumed(tmp_path):
    tracer = SearchCallTracer()
    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter, tracer=tracer)
    bot = _make_write_bot(tmp_path, state, manager)

    bot.write_chapters("骨架")

    assert len(adapter.calls) == 1
    assert state.search_budget == 2
    needs = bot._gap_ledger.needs_by_stage("chapter_expand")
    assert len(needs) == 1
    need = needs[0]
    assert need.chapter_id == "chapter_0"
    assert need.gap == "市场规模"
    assert "市场规模" in need.suggested_query
    assert need.status == "deferred" and need.reason == "not_consumed"
    assert need.consumed is False
    assert len(need.material_ids) == 1
    recs = [r for r in tracer.records() if r.call_site == "chapter_expand"]
    assert len(recs) == 1
    assert recs[0].need_id == need.need_id
    assert recs[0].material_ids == need.material_ids


def test_expand_zero_budget_records_deferred_budget_exhausted(tmp_path):
    tracer = SearchCallTracer()
    state = engine.ResearchState(search_budget=0)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter, tracer=tracer)
    bot = _make_write_bot(tmp_path, state, manager)

    bot.write_chapters("骨架")

    assert adapter.calls == []
    needs = bot._gap_ledger.needs_by_stage("chapter_expand")
    assert len(needs) == 1
    assert needs[0].status == "deferred" and needs[0].reason == "budget_exhausted"
    assert needs[0].chapter_id == "chapter_0"


# ---------------------------------------------------------------------------
# 4. chapter_level_denoise（denoise）
# ---------------------------------------------------------------------------

def _make_denoise_bot(state, manager):
    bot = make_bot(state, manager, {})
    calls = {"roles": [], "prompts": []}

    def agent_call(role, messages, **kwargs):
        calls["roles"].append(role)
        calls["prompts"].append(messages[-1]["content"])
        if role == "factcheck":
            return json.dumps([{
                "claim": "无糖茶市场规模增长迅速",
                "missing": "2026年市场规模数据",
                "query": "无糖茶 市场规模 2026",
            }], ensure_ascii=False)
        return "补充后的章节正文[1]。" * 20

    bot._agent_call = agent_call
    return bot, calls


def test_denoise_records_need_deferred_until_consumed():
    tracer = SearchCallTracer()
    state = engine.ResearchState(search_budget=2)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter, tracer=tracer)
    bot, calls = _make_denoise_bot(state, manager)

    out = bot.chapter_level_denoise("有效章节正文", "市场规模")

    assert out.startswith("补充后的章节正文")
    assert len(adapter.calls) == 1
    assert state.search_budget == 1
    needs = bot._gap_ledger.needs_by_stage("denoise")
    assert len(needs) == 1
    need = needs[0]
    assert need.suggested_query == "无糖茶 市场规模 2026"
    assert "无糖茶市场规模增长迅速" in need.claim_ref or "2026年市场规模数据" in need.gap
    assert need.status == "deferred" and need.reason == "not_consumed"
    assert need.consumed is False
    assert len(need.material_ids) == 1
    recs = [r for r in tracer.records() if r.call_site == "denoise"]
    assert len(recs) == 1
    assert recs[0].need_id == need.need_id


def test_denoise_zero_budget_records_deferred_without_llm_call():
    state = engine.ResearchState(search_budget=0)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot, calls = _make_denoise_bot(state, manager)

    out = bot.chapter_level_denoise("有效章节正文", "市场规模")

    assert out == "有效章节正文"
    assert calls["roles"] == []
    assert adapter.calls == []
    needs = bot._gap_ledger.needs_by_stage("denoise")
    assert len(needs) == 1
    assert needs[0].status == "deferred"
    assert needs[0].reason == "budget_exhausted"


def test_denoise_no_results_marks_deferred_no_results():
    state = engine.ResearchState(search_budget=2)
    adapter = FakeAdapter(results=False)
    manager = make_manager(state, adapter=adapter)
    bot, _calls = _make_denoise_bot(state, manager)

    out = bot.chapter_level_denoise("有效章节正文", "市场规模")

    assert out == "有效章节正文"
    needs = bot._gap_ledger.needs_by_stage("denoise")
    assert len(needs) == 1
    assert needs[0].status == "deferred"
    assert needs[0].reason == "no_results"
    assert needs[0].material_ids == []


# ---------------------------------------------------------------------------
# 5. final_gap_check（final_gap）
# ---------------------------------------------------------------------------

def _make_final_gap_bot(state, manager, cfg=None):
    bot = make_bot(state, manager, cfg or {
        "auto_fill_final_gaps": True,
        "auto_fill_max_gaps": 1,
        "auto_fill_rounds": 1,
        "auto_fill_sources_per_round": 1,
    })
    bot.final_draft = "报告正文" * 300
    bot._agent_call = lambda *args, **kwargs: "无糖茶渠道库存变化\n无糖茶价格带结构"
    return bot


def test_final_gap_records_needs_and_trace_ctx():
    tracer = SearchCallTracer()
    state = engine.ResearchState(search_budget=2)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter, tracer=tracer)
    bot = _make_final_gap_bot(state, manager)

    gaps = bot.final_gap_check()

    assert gaps == ["无糖茶渠道库存变化", "无糖茶价格带结构"]
    assert len(adapter.calls) == 1
    assert state.search_budget == 1
    needs = bot._gap_ledger.needs_by_stage("final_gap")
    assert len(needs) == 2
    by_query = {n.suggested_query: n for n in needs}
    searched = by_query["无糖茶渠道库存变化"]
    skipped = by_query["无糖茶价格带结构"]
    assert searched.material_ids and len(searched.material_ids) == 1
    assert searched.status == "deferred" and searched.reason == "not_consumed"
    assert skipped.status == "deferred" and skipped.reason == "not_selected"
    recs = [r for r in tracer.records() if r.call_site == "final_gap"]
    assert len(recs) == 1
    assert recs[0].need_id == searched.need_id
    assert recs[0].material_ids == searched.material_ids


def test_final_gap_zero_budget_records_deferred_without_llm_call():
    state = engine.ResearchState(search_budget=0)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = _make_final_gap_bot(state, manager)
    calls = []
    bot._agent_call = lambda *args, **kwargs: calls.append(args) or "不应调用"

    assert bot.final_gap_check() == []
    assert calls == []
    needs = bot._gap_ledger.needs_by_stage("final_gap")
    assert len(needs) == 1
    assert needs[0].status == "deferred" and needs[0].reason == "budget_exhausted"


# ---------------------------------------------------------------------------
# 6. artifact 落盘与跨产物 join
# ---------------------------------------------------------------------------

def test_gap_ledger_artifact_joins_with_search_calls(tmp_path):
    from task_state import TaskStateStore

    store = TaskStateStore(str(tmp_path / "out"), "t-join")
    tracer = SearchCallTracer()
    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter, tracer=tracer)
    bot = make_bot(state, manager, {"auto_supplement": True})
    bot._auto_assign_chapter_materials = lambda: None
    bot._state_store = store
    bot._search_tracer = tracer
    bot._gap_ledger = GapLedger(task_id="t-join")
    coverage = {"方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"}}

    bot.auto_supplement_for_gaps(coverage)
    engine.FusionResearchBot._flush_search_tracer(bot)

    ledger_art = store.load_artifact("gap_ledger")
    calls_art = store.load_artifact("search_calls")
    assert ledger_art is not None and ledger_art["schema"] == "gap_ledger.v1"
    assert ledger_art["need_count"] == 1
    assert calls_art is not None
    need = ledger_art["needs"][0]
    call = [r for r in calls_art["records"] if r["call_site"] == "plan_gap_supplement"][0]
    assert call["need_id"] == need["need_id"]
    assert set(call["material_ids"]) == set(need["material_ids"])


def test_snapshot_pipeline_flushes_gap_ledger_artifact(tmp_path):
    from task_state import TaskStateStore

    store = TaskStateStore(str(tmp_path / "out"), "t-snap")
    tracer = SearchCallTracer(task_id="t-snap")
    ledger = GapLedger(task_id="t-snap")
    ledger.add_need(source_stage="denoise", gap="缺口甲", suggested_query="q")

    bot = object.__new__(engine.FusionResearchBot)
    bot._state_store = store
    bot._search_tracer = tracer
    bot._gap_ledger = ledger
    bot.raw_task = "raw-task"
    bot.refined_task = "refined-task"
    bot.plan_text = "plan-text"
    bot.plan_directions = []
    bot.plan_core_questions = []
    bot.plan_coverage = {}
    bot.search_batches = []
    bot.outline = ""
    bot.zero_draft = ""
    bot.chapters_md = ""
    bot._material_assessment = {}
    bot.state = SimpleNamespace(search_budget=20, search_spent=1)
    bot._outline_version = lambda: "h"

    engine.FusionResearchBot._snapshot_pipeline(bot)

    artifact = store.load_artifact("gap_ledger")
    assert artifact is not None
    assert artifact["schema"] == "gap_ledger.v1"
    assert artifact["need_count"] == 1
    assert artifact["needs"][0]["gap"] == "缺口甲"


def test_seed_gap_ledger_from_store_is_idempotent(tmp_path):
    from task_state import TaskStateStore

    store = TaskStateStore(str(tmp_path / "out"), "t-seed")
    saved = GapLedger(task_id="t-seed")
    saved.add_need(source_stage="final_gap", gap="恢复前缺口", suggested_query="q")
    store.save_artifact("gap_ledger", saved.to_dict())

    bot = object.__new__(engine.FusionResearchBot)
    bot._state_store = store
    bot._gap_ledger = GapLedger(task_id="t-seed")

    assert bot._seed_gap_ledger() == 1
    assert bot._seed_gap_ledger() == 0
    assert len(bot._gap_ledger.needs()) == 1


# ---------------------------------------------------------------------------
# 7. Step 4：素材消费判定 / 终态收口 / coverage_notes 可见性
# ---------------------------------------------------------------------------

def test_unconsumed_supplement_is_marked_in_coverage_notes():
    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_bot(state, manager, {"auto_supplement": True})
    bot._auto_assign_chapter_materials = lambda: None
    bot.outline = {"chapters": [{"title": "市场规模", "material_idxs": []}]}
    bot.chapters_md = []
    coverage = {"方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"}}

    bot.auto_supplement_for_gaps(coverage)
    notes = bot._gap_ledger_coverage_notes()

    need = bot._gap_ledger.needs()[0]
    assert need.status == "deferred" and need.reason == "not_consumed"
    assert len(notes) == 1
    assert "1 条补搜素材未入正文" in notes[0]
    assert "gap_ledger" in notes[0]


def test_consumed_supplement_resolves_via_outline_material_idxs():
    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_bot(state, manager, {"auto_supplement": True})
    bot._auto_assign_chapter_materials = lambda: None
    coverage = {"方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"}}

    bot.auto_supplement_for_gaps(coverage)
    need = bot._gap_ledger.needs()[0]
    material_id = need.material_ids[0]
    # 模拟大纲阶段把该素材分配给章节 -> 视为被消费
    bot.outline = {"chapters": [{"title": "渠道库存", "material_idxs": [material_id]}]}
    bot.chapters_md = ["### 渠道库存\n\n引用正文[1]。"]

    notes = bot._gap_ledger_coverage_notes()

    assert need.status == "resolved" and need.consumed is True
    assert notes == []


def test_consumed_supplement_resolves_via_chapter_citation_number():
    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_bot(state, manager, {"auto_supplement": True})
    bot._auto_assign_chapter_materials = lambda: None
    coverage = {"方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"}}

    bot.auto_supplement_for_gaps(coverage)
    need = bot._gap_ledger.needs()[0]
    assert bot.all_materials[0].material_id == need.material_ids[0]
    # 无大纲分配，仅正文出现 [1] 引用全局第 1 条素材 -> 视为被消费
    bot.outline = {"chapters": [{"title": "渠道库存", "material_idxs": []}]}
    bot.chapters_md = ["### 渠道库存\n\n该数据见[1]。"]

    bot._finalize_gap_ledger()

    assert need.status == "resolved" and need.consumed is True


def test_duplicate_gap_in_same_coverage_merges_into_single_need():
    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_bot(state, manager, {"auto_supplement": True})
    bot._auto_assign_chapter_materials = lambda: None
    coverage = {
        "方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"},
        "方向2": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"},
    }

    bot.auto_supplement_for_gaps(coverage)

    needs = bot._gap_ledger.needs_by_stage("plan_gap_supplement")
    assert len(needs) == 1
    assert needs[0].status == "deferred" and needs[0].reason == "not_consumed"
    assert len(needs[0].material_ids) == 1
    assert len(adapter.calls) == 1


def test_expand_duplicate_materials_marked_rejected(tmp_path):
    tracer = SearchCallTracer()
    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter, tracer=tracer)
    bot = _make_write_bot(tmp_path, state, manager)
    # 预置与 adapter 返回完全相同的 URL/标题素材 -> _append_materials 去重后为空
    gap_query = "市场规模  最新数据 案例"
    bot.all_materials = [SearchResult(
        title=f"结果 {gap_query}",
        url="https://example.com/phase4/1",
        content="重复素材正文",
    )]
    bot._rewrite_chapter_queries = lambda ch, max_queries=3: []

    bot.write_chapters("骨架")

    needs = bot._gap_ledger.needs_by_stage("chapter_expand")
    assert len(needs) == 1
    assert needs[0].status == "rejected"
    assert needs[0].reason == "duplicate"


def test_step_quality_check_includes_gap_ledger_note_in_coverage_notes(tmp_path):
    from shared.claim_ledger import GateResult
    from task_state import TaskStateStore

    bot = object.__new__(engine.FusionResearchBot)
    bot.cfg = {}
    bot._state_store = TaskStateStore(str(tmp_path / "out"), "t-q-note")
    bot._quality_gate = SimpleNamespace(
        run_gate=lambda **kwargs: GateResult(passed=True, summary="通过"))
    bot._report_claim_count = 1
    bot._report_eligible_chapters = 1
    bot.chapters_md = ["### 第一章\n\n有效正文无引用。"]
    bot._coverage_notes = []
    bot._batch_budget_skipped = False
    bot.event_log = None
    bot._gap_ledger = GapLedger(task_id="t-q-note")
    need = bot._gap_ledger.add_need(
        source_stage="final_gap", gap="缺口甲", suggested_query="缺口甲")
    bot._gap_ledger.attach_materials(need.need_id, ["mat_x"])
    bot._gap_ledger.mark_deferred(
        need.need_id, reason="not_consumed", material_ids=["mat_x"])
    bot.all_materials = [SimpleNamespace(material_id="mat_x")]
    bot.outline = {"chapters": []}
    bot.chapter_materials = {}
    bot._search_tracer = None
    bot._usage_ledger = None
    notice_calls = []
    bot._post_generation_self_check = lambda: None
    bot._fabrication_check_all = lambda: {"status": "checked", "flagged": []}
    bot._citation_audit = lambda: {"ok": True}
    bot._data_trap_check = lambda: {}
    bot._fix_cross_chapter_conflicts = lambda items: []
    bot._check_source_diversity = lambda: {}
    bot._insert_coverage_notice = lambda notes: notice_calls.append(list(notes))
    bot._quality_scorer = lambda: {"status": "disabled"}
    bot._recover_report_claims_if_needed = lambda force=False: None
    bot._save_claim_ledger_snapshot = lambda: None
    bot._insert_quality_gate_notice = lambda gate: None
    bot._persist_chapters = lambda: None

    bot._step_quality_check()

    assert any("1 条补搜素材未入正文" in n for n in bot._coverage_notes)
    assert notice_calls
    assert any("1 条补搜素材未入正文" in n for n in notice_calls[0])


# ---------------------------------------------------------------------------
# 8. 修复轮 r1：评审 P1-1 / P2-1 / P2-3 / P2-4 / P2-5 / P3-1 回归锁定
# ---------------------------------------------------------------------------

def test_reference_chapter_citation_does_not_count_as_consumed():
    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_bot(state, manager, {"auto_supplement": True})
    bot._auto_assign_chapter_materials = lambda: None
    coverage = {"方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"}}

    bot.auto_supplement_for_gaps(coverage)
    need = bot._gap_ledger.needs()[0]
    assert need.status == "deferred" and need.reason == "not_consumed"
    # 仅参考文献结构章出现 [1]，正文没有任何引用 -> 不得判定为已消费
    bot.outline = {"chapters": [{"title": "渠道库存", "material_idxs": []}]}
    bot.chapters_md = [
        "### 渠道库存\n\n正文没有引用任何来源。",
        "## 参考文献与数据来源\n\n[1] **结果 无糖茶 渠道 库存 2026**\n"
        "    https://example.com/phase4/1\n    来源: 测试 | 评分: 80",
    ]

    notes = bot._gap_ledger_coverage_notes()

    assert need.status == "deferred" and need.reason == "not_consumed"
    assert need.consumed is False
    assert bot._gap_ledger.unconsumed_with_materials() == [need]
    assert len(notes) == 1
    assert "1 条补搜素材未入正文" in notes[0]


def test_body_citation_still_resolves_with_reference_chapter_present():
    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_bot(state, manager, {"auto_supplement": True})
    bot._auto_assign_chapter_materials = lambda: None
    coverage = {"方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"}}

    bot.auto_supplement_for_gaps(coverage)
    need = bot._gap_ledger.needs()[0]
    bot.outline = {"chapters": [{"title": "渠道库存", "material_idxs": []}]}
    bot.chapters_md = [
        "### 渠道库存\n\n该数据见[1]。",
        "## 参考文献与数据来源\n\n[1] **结果 无糖茶 渠道 库存 2026**\n"
        "    https://example.com/phase4/1",
    ]

    bot._finalize_gap_ledger()

    assert need.status == "resolved" and need.consumed is True


def test_run_binds_effective_task_id_to_gap_and_usage_ledgers(tmp_path, monkeypatch):
    import asyncio
    from shared.observability.usage_ledger import UsageLedger
    from task_state import TaskStateStore

    out_root = tmp_path / "out"
    resume_id = "resume-ledger-1"
    prep = TaskStateStore(str(out_root), resume_id)
    prep.data["status"] = "completed"
    prep.data["current_stage"] = ""
    prep._save()

    bot = object.__new__(engine.FusionResearchBot)
    bot.cfg = {
        "task_id": "fresh-task-id",
        "resume_task_id": resume_id,
        "output_dir": str(out_root),
    }
    bot.gui = None
    bot._task_id = ""
    bot._search_tracer = None
    bot._state_store = None
    bot._gap_ledger = GapLedger()
    bot._usage_ledger = UsageLedger()
    bot.raw_task = "原始任务文本"
    bot._restore_from_state = lambda: None
    bot._restore_delivery_context = lambda: None
    bot._saved_business_chapters_valid = lambda: True
    bot.delivery_required = False
    bot.chapters_md = "# 已完成章节\n\n足够长的已保存正文内容。"
    bot.event_log = None
    monkeypatch.setattr(engine, "_HAS_CLAIM_LEDGER", False)

    asyncio.run(bot.run("新传入的任务文本"))

    assert bot._effective_task_id == resume_id
    assert bot._gap_ledger.task_id == resume_id
    assert bot._usage_ledger.task_id == resume_id


def test_lazy_ledger_refs_use_effective_task_id_with_task_id_fallback():
    from shared.observability.usage_ledger import UsageLedger

    bot = object.__new__(engine.FusionResearchBot)
    bot._gap_ledger = None
    bot._usage_ledger = None
    bot._effective_task_id = "eff-9"
    bot._task_id = "raw-9"
    assert bot._gap_ledger_ref().task_id == "eff-9"
    assert bot._usage_ledger_ref().task_id == "eff-9"
    need = bot._record_gap_need("final_gap", gap="g", suggested_query="q")
    assert need.task_id == "eff-9"

    bot2 = object.__new__(engine.FusionResearchBot)
    bot2._gap_ledger = None
    bot2._usage_ledger = None
    bot2._task_id = "raw-only"
    assert bot2._gap_ledger_ref().task_id == "raw-only"
    assert bot2._usage_ledger_ref().task_id == "raw-only"


def test_default_append_only_shows_coverage_note_for_unconsumed_supplement():
    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    # 默认配置（未设 final_gap_strategy -> append_only）
    bot = make_bot(state, manager, {"auto_supplement": True})
    bot._auto_assign_chapter_materials = lambda: None
    bot.outline = {"chapters": [{"title": "市场规模", "material_idxs": []}]}
    bot.chapters_md = ["### 市场规模\n\n正文无引用。"]
    coverage = {"方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"}}

    bot.auto_supplement_for_gaps(coverage)
    notes = bot._gap_ledger_coverage_notes()

    assert len(notes) == 1
    assert "1 条补搜素材未入正文" in notes[0]
    bot._insert_coverage_notice(notes)
    assert "> ⚠️ **素材覆盖说明**" in bot.chapters_md[0]
    assert "1 条补搜素材未入正文" in bot.chapters_md[0]


def test_no_unconsumed_supplement_means_no_coverage_note():
    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_bot(state, manager, {"auto_supplement": True})
    bot._auto_assign_chapter_materials = lambda: None
    coverage = {"方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"}}

    bot.auto_supplement_for_gaps(coverage)
    need = bot._gap_ledger.needs()[0]
    bot.outline = {"chapters": [{"title": "渠道库存", "material_idxs": [need.material_ids[0]]}]}
    bot.chapters_md = ["### 渠道库存\n\n正文。"]
    assert bot._gap_ledger_coverage_notes() == []
    bot.chapters_md = ["### 渠道库存\n\n正文无引用。"]
    bot._insert_coverage_notice([])
    assert "素材覆盖说明" not in bot.chapters_md[0]


def test_density_path_attributes_materials_by_gap_indices():
    class DensityLLM:
        available = True

        def plan(self, *args, **kwargs):
            return json.dumps([
                {"query": f"无糖茶细分查询{i} 2026", "gaps": [i]} for i in range(3)
            ], ensure_ascii=False)

        def fast(self, *args, **kwargs):
            return "8"

    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    manager.llm = DensityLLM()
    bot = make_bot(state, manager, {"auto_supplement": True, "search_density_top_k": 3})
    bot._auto_assign_chapter_materials = lambda: None
    coverage = {
        f"方向{i}": {"status": "空缺", "name": f"缺口{i}", "query": f"无糖茶 缺口{i} 2026"}
        for i in range(3)
    }

    bot.auto_supplement_for_gaps(coverage)

    needs = bot._gap_ledger.needs_by_stage("plan_gap_supplement")
    assert len(needs) == 3
    assert all(len(n.material_ids) == 1 for n in needs)
    assert len({n.material_ids[0] for n in needs}) == 3
    assert all(n.status == "deferred" and n.reason == "not_consumed" for n in needs)


def test_density_path_coverage_note_counts_unique_materials():
    class DensityLLM:
        available = True

        def plan(self, *args, **kwargs):
            return json.dumps([{"query": f"无糖茶细分查询{i} 2026"} for i in range(6)],
                              ensure_ascii=False)

        def fast(self, *args, **kwargs):
            return "8"

    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    manager.llm = DensityLLM()
    bot = make_bot(state, manager, {"auto_supplement": True, "search_density_top_k": 3})
    bot._auto_assign_chapter_materials = lambda: None
    bot.outline = {"chapters": [{"title": "市场规模", "material_idxs": []}]}
    bot.chapters_md = ["### 市场规模\n\n正文无引用。"]
    coverage = {
        f"方向{i}": {"status": "空缺", "name": f"缺口{i}", "query": f"无糖茶 缺口{i} 2026"}
        for i in range(3)
    }

    bot.auto_supplement_for_gaps(coverage)

    needs = bot._gap_ledger.needs_by_stage("plan_gap_supplement")
    assert len(needs) == 3
    unique_ids = {mid for n in needs for mid in n.material_ids}
    assert len(unique_ids) == 3
    notes = bot._gap_ledger_coverage_notes()
    assert notes == ["3 条补搜素材未入正文（缺口 3 个，见 gap_ledger）"]


def test_density_path_all_duplicate_materials_marked_rejected():
    class DensityLLM:
        available = True

        def plan(self, *args, **kwargs):
            return json.dumps([{"query": f"无糖茶细分查询{i} 2026"} for i in range(6)],
                              ensure_ascii=False)

        def fast(self, *args, **kwargs):
            return "8"

    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    manager.llm = DensityLLM()
    bot = make_bot(state, manager, {"auto_supplement": True, "search_density_top_k": 3})
    bot._auto_assign_chapter_materials = lambda: None
    # 预置与 adapter 返回完全相同的 URL/标题素材 -> _append_materials 去重后为空
    bot.all_materials = [
        SearchResult(title=f"结果 无糖茶细分查询{i} 2026",
                     url=f"https://example.com/phase4/{i + 1}", content="重复素材")
        for i in range(3)
    ]
    coverage = {
        f"方向{i}": {"status": "空缺", "name": f"缺口{i}", "query": f"无糖茶 缺口{i} 2026"}
        for i in range(3)
    }

    bot.auto_supplement_for_gaps(coverage)

    needs = bot._gap_ledger.needs_by_stage("plan_gap_supplement")
    assert len(needs) == 3
    assert all(n.status == "rejected" and n.reason == "duplicate" for n in needs)
    assert bot._gap_ledger_coverage_notes() == []


def test_seeded_deferred_budget_exhausted_upgrades_to_not_consumed_on_expand_hit(tmp_path):
    tracer = SearchCallTracer()
    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter, tracer=tracer)
    bot = _make_write_bot(tmp_path, state, manager)
    ledger = GapLedger(task_id="t-expand-upgrade")
    seeded = ledger.add_need(
        source_stage="chapter_expand", chapter_id="chapter_0", gap="市场规模",
        suggested_query="市场规模  最新数据 案例")
    ledger.mark_deferred(seeded.need_id, reason="budget_exhausted")
    bot._gap_ledger = ledger

    bot.write_chapters("骨架")

    assert len(adapter.calls) == 1
    needs = bot._gap_ledger.needs_by_stage("chapter_expand")
    assert len(needs) == 1
    need = needs[0]
    assert need.need_id == seeded.need_id
    assert need.status == "deferred" and need.reason == "not_consumed"
    assert need.consumed is False
    assert len(need.material_ids) == 1
    assert "budget_exhausted" in need.note


def test_final_gap_invalid_query_marked_invalid_query():
    tracer = SearchCallTracer()
    state = engine.ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter, tracer=tracer)
    bot = _make_final_gap_bot(state, manager, cfg={
        "auto_fill_final_gaps": True,
        "auto_fill_max_gaps": 2,
        "auto_fill_rounds": 1,
        "auto_fill_sources_per_round": 2,
    })
    bot._agent_call = lambda *args, **kwargs: "ab\n无糖茶渠道库存变化"

    gaps = bot.final_gap_check()

    assert gaps == ["ab", "无糖茶渠道库存变化"]
    needs = {n.suggested_query: n for n in bot._gap_ledger.needs_by_stage("final_gap")}
    assert needs["ab"].status == "deferred"
    assert needs["ab"].reason == "invalid_query"
    assert needs["无糖茶渠道库存变化"].status == "deferred"
    assert needs["无糖茶渠道库存变化"].reason == "not_consumed"
    assert needs["无糖茶渠道库存变化"].material_ids
