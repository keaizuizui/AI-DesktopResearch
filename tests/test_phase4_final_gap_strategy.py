#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 4 Step 5 离线测试：final_gap_strategy（D5 保守默认）。

保守默认（G4-D5 未签字）：默认 ``append_only``，与 HEAD 行为一致；
``advise_only`` 显式配置才生效（不搜索、不扣预算，仍产出缺口清单+建议 query 并落 artifact）；
``staged_rewrite`` 仅枚举拒绝（not_enabled，不自动回写正文）。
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
from config import DEFAULT_CONFIG, SearchResult  # noqa: E402
from search import SearchManager  # noqa: E402
from shared.gap_ledger import GapLedger  # noqa: E402
from shared.observability.search_trace import SearchCallTracer  # noqa: E402


class FakeAdapter:
    def __init__(self, results=True):
        self.results = results
        self.calls = []

    def search(self, query, max_results=5):
        self.calls.append(query)
        if not self.results:
            return []
        return [SearchResult(
            title=f"结果 {query}",
            url=f"https://example.com/final/{len(self.calls)}",
            content=f"{query} 的离线正文",
        )]


class FakeMemory:
    def __init__(self):
        self.added = []

    def add_fast(self, items):
        self.added.extend(items)

    def search(self, *args, **kwargs):
        return []


@pytest.fixture(autouse=True)
def allow_search_queries(monkeypatch):
    class AllowGuard:
        def govern_search(self, query, agent_id="research"):
            return True, "", {}

    monkeypatch.setattr(search_module, "_SECURITY_AVAILABLE", True)
    monkeypatch.setattr(search_module, "get_security_guard", lambda: AllowGuard())


def _make_bot(tmp_path, budget=5, cfg_extra=None, agent_reply="无糖茶渠道库存变化\n无糖茶价格带结构"):
    state = engine.ResearchState(search_budget=budget)
    adapter = FakeAdapter(results=True)
    tracer = SearchCallTracer()
    manager = SearchManager(
        {"enable_search_cache": False, "output_dir": "", "enable_browser_enhance": False},
        SimpleNamespace(available=False),
        budget=state,
        tracer=tracer,
    )
    manager.adapters = [adapter]
    manager.parallel_search = False
    bot = object.__new__(engine.FusionResearchBot)
    cfg = {
        "auto_fill_final_gaps": True,
        "auto_fill_max_gaps": 1,
        "auto_fill_rounds": 1,
        "auto_fill_sources_per_round": 1,
    }
    if cfg_extra:
        cfg.update(cfg_extra)
    bot.cfg = cfg
    bot.state = state
    bot.searcher = manager
    bot.refined_task = "无糖茶市场"
    bot.all_materials = []
    bot._materials_lock = threading.RLock()
    bot.memory = FakeMemory()
    bot._state_store = None
    bot._material_relevant = lambda m, reference="": True
    bot.final_draft = "报告正文" * 300
    calls = []
    bot._agent_call = lambda *args, **kwargs: calls.append(args) or agent_reply
    return bot, adapter, tracer, calls


def test_default_config_final_gap_strategy_is_append_only():
    assert DEFAULT_CONFIG["final_gap_strategy"] == "append_only"


def test_append_only_default_keeps_head_behavior(tmp_path):
    bot, adapter, tracer, _calls = _make_bot(tmp_path, budget=5)

    gaps = bot.final_gap_check()

    assert gaps == ["无糖茶渠道库存变化", "无糖茶价格带结构"]
    assert len(adapter.calls) == 1
    assert bot.state.search_budget == 4
    needs = bot._gap_ledger.needs_by_stage("final_gap")
    by_query = {n.suggested_query: n for n in needs}
    assert by_query["无糖茶渠道库存变化"].status == "deferred"
    assert by_query["无糖茶渠道库存变化"].reason == "not_consumed"
    assert by_query["无糖茶价格带结构"].reason == "not_selected"
    recs = [r for r in tracer.records() if r.call_site == "final_gap"]
    assert len(recs) == 1


def test_advise_only_does_not_search_or_spend_budget(tmp_path):
    from task_state import TaskStateStore

    bot, adapter, tracer, calls = _make_bot(
        tmp_path, budget=5, cfg_extra={"final_gap_strategy": "advise_only"})
    store = TaskStateStore(str(tmp_path / "out"), "t-advise")
    bot._state_store = store
    bot._search_tracer = tracer
    bot._gap_ledger = GapLedger(task_id="t-advise")

    gaps = bot.final_gap_check()

    assert gaps == ["无糖茶渠道库存变化", "无糖茶价格带结构"]
    assert len(calls) == 1, "advise_only 仍允许一次缺口生成 LLM 调用"
    assert adapter.calls == []
    assert bot.state.search_budget == 5
    assert bot.state.search_spent == 0
    assert tracer.records() == []
    needs = bot._gap_ledger.needs_by_stage("final_gap")
    assert len(needs) == 2
    assert all(n.status == "deferred" and n.reason == "advise_only" for n in needs)
    assert {n.suggested_query for n in needs} == {"无糖茶渠道库存变化", "无糖茶价格带结构"}
    artifact = store.load_artifact("gap_ledger")
    assert artifact is not None
    assert artifact["need_count"] == 2
    assert all(n["suggested_query"] for n in artifact["needs"])


def test_advise_only_with_zero_budget_still_outputs_gaps(tmp_path):
    bot, adapter, tracer, calls = _make_bot(
        tmp_path, budget=0, cfg_extra={"final_gap_strategy": "advise_only"})

    gaps = bot.final_gap_check()

    assert gaps == ["无糖茶渠道库存变化", "无糖茶价格带结构"]
    assert len(calls) == 1
    assert adapter.calls == []
    assert bot.state.search_budget == 0
    needs = bot._gap_ledger.needs_by_stage("final_gap")
    assert len(needs) == 2
    assert all(n.status == "deferred" and n.reason == "advise_only" for n in needs)


def test_advise_only_overrides_auto_fill_final_gaps_true(tmp_path):
    bot, adapter, _tracer, _calls = _make_bot(
        tmp_path, budget=5,
        cfg_extra={"final_gap_strategy": "advise_only", "auto_fill_final_gaps": True})

    bot.final_gap_check()

    assert adapter.calls == []
    assert bot.state.search_budget == 5


def test_append_only_zero_budget_keeps_old_skip_behavior(tmp_path):
    bot, adapter, _tracer, calls = _make_bot(tmp_path, budget=0)

    assert bot.final_gap_check() == []
    assert calls == []
    assert adapter.calls == []
    needs = bot._gap_ledger.needs_by_stage("final_gap")
    assert len(needs) == 1
    assert needs[0].status == "deferred" and needs[0].reason == "budget_exhausted"


def test_staged_rewrite_is_rejected_not_enabled(tmp_path):
    bot, adapter, tracer, calls = _make_bot(
        tmp_path, budget=5, cfg_extra={"final_gap_strategy": "staged_rewrite"})

    gaps = bot.final_gap_check()

    assert gaps == ["无糖茶渠道库存变化", "无糖茶价格带结构"]
    assert len(calls) == 1
    assert adapter.calls == []
    assert bot.state.search_budget == 5
    needs = bot._gap_ledger.needs_by_stage("final_gap")
    assert len(needs) == 2
    assert all(n.status == "deferred" for n in needs)
    assert all(n.reason == "staged_rewrite_not_enabled" for n in needs)


def test_unknown_strategy_falls_back_to_append_only(tmp_path):
    bot, adapter, _tracer, _calls = _make_bot(
        tmp_path, budget=5, cfg_extra={"final_gap_strategy": "bogus_value"})

    bot.final_gap_check()

    assert len(adapter.calls) == 1
    assert bot.state.search_budget == 4


def test_auto_fill_disabled_records_gaps_without_search(tmp_path):
    bot, adapter, _tracer, calls = _make_bot(
        tmp_path, budget=5, cfg_extra={"auto_fill_final_gaps": False})

    gaps = bot.final_gap_check()

    assert gaps == ["无糖茶渠道库存变化", "无糖茶价格带结构"]
    assert len(calls) == 1
    assert adapter.calls == []
    assert bot.state.search_budget == 5
    needs = bot._gap_ledger.needs_by_stage("final_gap")
    assert len(needs) == 2
    assert all(n.status == "deferred" and n.reason == "auto_fill_disabled" for n in needs)


def test_example_json_contains_final_gap_strategy():
    data = json.loads((RESEARCH_DIR / "research_config.example.json").read_text(encoding="utf-8"))
    assert data.get("final_gap_strategy") == "append_only"
