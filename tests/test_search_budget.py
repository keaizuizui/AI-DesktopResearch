#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""搜索预算缺陷的离线回归测试。

计费边界：SearchManager 中真正发往适配器的查询在调用前计费；空串、
重复查询和缓存命中不计费。引擎各阶段共享 ResearchState，不再在命中后补扣。
"""

import asyncio
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(RESEARCH_DIR))

import search as search_module
from config import SearchResult
from engine import FusionResearchBot, ResearchState
from search import SearchManager


class FakeAdapter:
    def __init__(self, results=True, fail=False):
        self.results = results
        self.fail = fail
        self.calls = []
        self.lock = threading.Lock()

    def search(self, query, max_results=5):
        with self.lock:
            self.calls.append(query)
        if self.fail:
            raise RuntimeError("offline adapter failure")
        if not self.results:
            return []
        return [SearchResult(
            title=f"结果 {query}",
            url=f"https://example.com/search/{len(self.calls)}",
            content=f"{query} 的离线正文",
        )]


class FakeMemory:
    def __init__(self):
        self.added = []

    def add_fast(self, items):
        self.added.extend(items)

    def search(self, *args, **kwargs):
        return []


class DensityLLM:
    available = True

    def plan(self, *args, **kwargs):
        return json.dumps([
            {"query": f"新能源汽车细分查询{i} 2026"} for i in range(10)
        ], ensure_ascii=False)

    def fast(self, *args, **kwargs):
        return "8"


def make_manager(state=None, adapter=None, llm=None):
    llm = llm or SimpleNamespace(available=False)
    manager = SearchManager(
        {"enable_search_cache": True, "output_dir": "", "enable_browser_enhance": False},
        llm,
        budget=state,
    )
    adapter = adapter or FakeAdapter(results=False)
    manager.adapters = [adapter]
    manager.parallel_search = False
    return manager, adapter


def make_bot(state, manager, cfg=None):
    bot = object.__new__(FusionResearchBot)
    bot.state = state
    bot.searcher = manager
    bot.cfg = cfg or {}
    bot.refined_task = "新能源汽车行业"
    bot.all_materials = []
    bot.memory = FakeMemory()
    bot.on_first_batch_done = None
    bot._batch_budget_skipped = False
    return bot


@pytest.fixture(autouse=True)
def allow_search_queries(monkeypatch):
    class AllowGuard:
        def govern_search(self, query, agent_id="research"):
            return True, "", {}

    monkeypatch.setattr(search_module, "_SECURITY_AVAILABLE", True)
    monkeypatch.setattr(search_module, "get_security_guard", lambda: AllowGuard())


def test_search_fails_closed_when_security_module_unavailable(monkeypatch):
    state = ResearchState(search_budget=2)
    manager, adapter = make_manager(state, FakeAdapter(results=True))
    monkeypatch.setattr(search_module, "_SECURITY_AVAILABLE", False)

    assert manager.search("安全模块缺失时不得外发") == []
    assert adapter.calls == []
    assert state.search_budget == 2


def test_search_fails_closed_when_security_guard_raises(monkeypatch):
    state = ResearchState(search_budget=2)
    manager, adapter = make_manager(state, FakeAdapter(results=True))

    def broken_guard():
        raise RuntimeError("guard unavailable")

    monkeypatch.setattr(search_module, "get_security_guard", broken_guard)

    assert manager.search("安全检查异常时不得外发") == []
    assert adapter.calls == []
    assert state.search_budget == 2


def test_blocked_query_cannot_be_served_from_cache(monkeypatch):
    state = ResearchState(search_budget=2)
    manager, adapter = make_manager(state, FakeAdapter(results=True))
    assert len(manager.search("先缓存的查询")) == 1

    class DenyGuard:
        def govern_search(self, query, agent_id="research"):
            return False, "测试阻断", {}

    monkeypatch.setattr(search_module, "get_security_guard", lambda: DenyGuard())

    assert manager.search("先缓存的查询") == []
    assert len(adapter.calls) == 1


def test_external_query_reservation_fails_closed(monkeypatch):
    state = ResearchState(search_budget=2)
    manager, _ = make_manager(state, FakeAdapter(results=True))
    monkeypatch.setattr(search_module, "_SECURITY_AVAILABLE", False)

    assert manager.reserve_external_query("外部回退查询") is False
    assert manager._pending_reservations == set()
    assert state.search_budget == 2


def test_consume_budget_rejects_non_positive_and_partially_consumes():
    state = ResearchState(search_budget=2)

    assert state.consume_budget(0) is False
    assert state.search_budget == 2
    assert state.consume_budget(-1) is False
    assert state.search_budget == 2

    # 大额请求不再因余额不足而整笔失败：消费剩余额度并报告发生了扣减。
    assert state.consume_budget(3) is True
    assert state.search_budget == 0
    assert state.consume_budget(1) is False
    assert state.search_budget == 0


def test_optional_constructor_budget_reference():
    state = ResearchState(search_budget=1)
    try:
        manager = SearchManager(
            {"enable_search_cache": False, "output_dir": ""},
            SimpleNamespace(available=False),
            budget=state,
        )
    except TypeError as exc:
        pytest.fail(f"SearchManager 应接受可选 budget 引用: {exc}")
    assert manager.budget is state


def test_multi_query_batch_charges_every_actual_query():
    state = ResearchState(search_budget=10)
    manager, adapter = make_manager(state, FakeAdapter(results=False))

    manager.multi_search(
        ["新能源汽车市场 2026", "动力电池格局 2026", "充电设施趋势 2026"],
        workers=3,
    )

    assert len(adapter.calls) == 3
    assert state.search_budget == 7


def test_empty_result_and_adapter_exception_still_charge():
    empty_state = ResearchState(search_budget=2)
    empty_manager, empty_adapter = make_manager(empty_state, FakeAdapter(results=False))
    assert empty_manager.multi_search(["空结果查询 2026"]) == []
    assert len(empty_adapter.calls) == 1
    assert empty_state.search_budget == 1

    error_state = ResearchState(search_budget=2)
    error_manager, error_adapter = make_manager(error_state, FakeAdapter(fail=True))
    assert error_manager.multi_search(["异常查询 2026"]) == []
    assert len(error_adapter.calls) == 1
    assert error_state.search_budget == 1


def test_short_budget_only_dispatches_reserved_queries():
    state = ResearchState(search_budget=2)
    manager, adapter = make_manager(state, FakeAdapter(results=False))
    queries = [f"预算查询{i} 2026" for i in range(4)]

    manager.multi_search(queries, workers=1)

    assert len(adapter.calls) == 2
    assert adapter.calls == queries[:2]
    assert state.search_budget == 0


def test_concurrent_reservations_never_overspend():
    state = ResearchState(search_budget=5)

    class SlowAdapter(FakeAdapter):
        def search(self, query, max_results=5):
            import time
            time.sleep(0.01)
            return super().search(query, max_results)

    manager, adapter = make_manager(state, SlowAdapter(results=False))
    queries = [f"并发查询{i} 2026" for i in range(40)]

    manager.multi_search(queries, workers=12)

    assert len(adapter.calls) == 5
    assert state.search_budget == 0


def test_empty_and_duplicate_queries_do_not_charge():
    state = ResearchState(search_budget=3)
    manager, adapter = make_manager(state, FakeAdapter(results=False))

    manager.multi_search(["", "   ", None], workers=2)
    assert adapter.calls == []
    assert state.search_budget == 3

    manager.multi_search(["重复查询 2026", "重复查询 2026"], workers=2)
    assert len(adapter.calls) == 1
    assert state.search_budget == 2


def test_cache_hit_does_not_charge_or_report_api_call():
    state = ResearchState(search_budget=1)
    manager, adapter = make_manager(state, FakeAdapter(results=True))
    first_results = manager.search("缓存查询")
    assert len(first_results) == 1
    assert len(adapter.calls) == 1
    assert state.search_budget == 0

    # 第一次真实调用已扣费；第二次必须命中同一上下文，不再访问适配器。
    results = manager.search("缓存查询")

    assert len(results) == 1
    assert len(adapter.calls) == 1
    assert state.search_budget == 0
    assert manager._search_count == 1


def test_unconfigured_budget_keeps_legacy_unlimited_calls():
    manager, adapter = make_manager(None, FakeAdapter(results=False))

    manager.multi_search([f"兼容查询{i} 2026" for i in range(3)], workers=1)

    assert len(adapter.calls) == 3
    assert manager._search_count == 3


def test_gptr_deepseek_fallback_does_not_consume_supplement_budget(monkeypatch):
    state = ResearchState(search_budget=1)
    manager, adapter = make_manager(state, FakeAdapter(results=False))
    manager.gptr.cfg["gptr_fallback_to_deepseek"] = True
    manager.gptr._ensure_gptr_available = AsyncMock(return_value=False)
    manager.gptr._trip_circuit = lambda *a, **k: None
    monkeypatch.setattr(search_module, "DeepSeekAdapter", lambda *a, **k: adapter)

    report = asyncio.run(manager.gptr.conduct_research("", "新能源汽车行业"))

    assert report == ""
    assert len(adapter.calls) >= 1
    assert state.search_budget == 1
    assert state.search_spent == 0


def test_engine_batch_does_not_precharge_by_batch_count(monkeypatch, tmp_path):
    state = ResearchState(search_budget=3)
    manager, adapter = make_manager(state, FakeAdapter(results=False))
    bot = make_bot(state, manager, {
        "output_dir": str(tmp_path),
        "max_iterations": 1,
        "enable_storm_debate": False,
        "enable_deep_scrape": False,
        "enable_browser_enhance": False,
    })
    bot.cost_tracker = None
    bot.llm = SimpleNamespace(available=False)
    bot.plan_text = ""
    bot.plan_directions = []
    bot.search_batches = [
        {"queries": [f"批次一查询{i} 2026" for i in range(2)]},
        {"queries": [f"批次二查询{i} 2026" for i in range(2)]},
    ]

    async def fake_deep_research(plan_text, refined_task):
        return ""

    manager.deep_research = fake_deep_research
    manager.search_failure = False
    monkeypatch.setattr(engine_module(), "parse_research_to_materials", lambda *a, **k: [])
    monkeypatch.setattr(search_module.time, "sleep", lambda _: None)
    bot._register_search_claims = lambda: None

    asyncio.run(bot.depth_search())

    assert len(adapter.calls) == 4, "主搜索批次不占用补搜预算，应完整执行4条查询"
    assert state.search_budget == 3
    assert state.search_spent == 0


def test_density_path_uses_query_reservation_without_fixed_three_charge():
    llm = DensityLLM()
    state = ResearchState(search_budget=5)
    manager, adapter = make_manager(state, FakeAdapter(results=True), llm=llm)
    bot = make_bot(state, manager, {
        "auto_supplement": True,
        "search_density_top_k": 10,
    })
    bot._material_relevant = lambda *a, **k: True
    bot._auto_assign_chapter_materials = lambda: None
    coverage = {
        f"方向{i}": {"status": "空缺", "query": f"空缺方向{i}"}
        for i in range(3)
    }

    bot.auto_supplement_for_gaps(coverage)

    assert len(adapter.calls) == 5
    assert state.search_budget == 0, "密度路径不得再额外固定扣3或按命中补扣"


def test_final_gap_empty_query_cannot_repeat_after_budget_exhausted():
    state = ResearchState(search_budget=1)
    manager, adapter = make_manager(state, FakeAdapter(results=False))
    bot = make_bot(state, manager, {
        "auto_fill_final_gaps": True,
        "auto_fill_max_gaps": 1,
        "auto_fill_rounds": 3,
        "auto_fill_sources_per_round": 1,
    })
    bot.final_draft = "报告正文" * 300
    bot._agent_call = lambda *a, **k: "新能源汽车市场规模"
    bot._material_relevant = lambda *a, **k: True

    bot.final_gap_check()

    assert len(adapter.calls) == 1
    assert state.search_budget == 0


def test_zero_budget_skips_search_dependent_chapter_gap_llm_calls():
    state = ResearchState(search_budget=0)
    manager, _ = make_manager(state, FakeAdapter(results=False))
    bot = make_bot(state, manager)
    calls = []
    bot._agent_call = lambda *args, **kwargs: calls.append(args) or "[]"

    assert bot.chapter_level_denoise("有效章节正文", "市场规模") == "有效章节正文"
    assert bot._factcheck_chapter("有效章节正文", "市场规模", 0) == "有效章节正文"
    assert calls == []


def test_positive_budget_keeps_chapter_gap_llm_calls():
    state = ResearchState(search_budget=1)
    manager, _ = make_manager(state, FakeAdapter(results=False))
    bot = make_bot(state, manager)
    calls = []

    def agent_call(role, messages, **kwargs):
        calls.append(messages)
        if role == "factcheck":
            return json.dumps({"need_search": False, "issues": [], "queries": []})
        return "[]"

    bot._agent_call = agent_call

    bot.chapter_level_denoise("有效章节正文", "市场规模")
    bot._factcheck_chapter("有效章节正文", "市场规模", 0)

    assert len(calls) == 2


def test_zero_budget_skips_final_gap_llm_check():
    state = ResearchState(search_budget=0)
    manager, _ = make_manager(state, FakeAdapter(results=False))
    bot = make_bot(state, manager)
    bot.final_draft = "报告正文" * 300
    calls = []
    bot._agent_call = lambda *args, **kwargs: calls.append(args) or "不应调用"

    assert bot.final_gap_check() == []
    assert calls == []


def test_factcheck_prompt_contains_current_chapter_text():
    state = ResearchState(search_budget=1)
    manager, _ = make_manager(state, FakeAdapter(results=False))
    bot = make_bot(state, manager)
    prompts = []

    def agent_call(role, messages, **kwargs):
        prompts.append(messages[-1]["content"])
        return json.dumps({"need_search": False, "issues": [], "queries": []})

    bot._agent_call = agent_call
    chapter = "本章独有证据句：2025年市场规模达到368.47亿元[1]。"

    bot._factcheck_chapter(chapter, "市场规模", 0)

    assert len(prompts) == 1
    assert chapter in prompts[0]


def test_manual_supplement_empty_and_hit_accounting():
    empty_state = ResearchState(search_budget=1)
    empty_manager, empty_adapter = make_manager(empty_state, FakeAdapter(results=False))
    empty_bot = make_bot(empty_state, empty_manager)
    empty_bot.outline = {"chapters": [{"title": "新能源汽车", "material_idxs": []}]}
    empty_bot.report_title = "新能源汽车报告"
    empty_bot._material_relevant = lambda *a, **k: True

    assert empty_bot.supplement_search(0, "新能源汽车,动力电池") is False
    assert len(empty_adapter.calls) == 1, "空结果已扣费，第二个关键词不得继续超发"
    assert empty_state.search_budget == 0

    hit_state = ResearchState(search_budget=2)
    hit_manager, _ = make_manager(hit_state, FakeAdapter(results=True))
    hit_bot = make_bot(hit_state, hit_manager)
    hit_bot.outline = {"chapters": [{"title": "新能源汽车", "material_idxs": []}]}
    hit_bot.report_title = "新能源汽车报告"
    hit_bot._material_relevant = lambda *a, **k: True

    assert hit_bot.supplement_search(0, "新能源汽车") is True
    assert hit_state.search_budget == 1, "底层已预留，命中后不得再扣一次"


def engine_module():
    """延迟取得 engine 模块，保持测试导入路径集中。"""
    return sys.modules["engine"]
