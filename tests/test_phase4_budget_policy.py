# -*- coding: utf-8 -*-
"""预算语义测试：搜索预算仅约束补搜/事实核查环节。

主搜索（GPTR、批次搜索、实体预处理、STORM、深爬、超深度端口）不消耗补搜预算；
补搜（auto_supplement/gap fill/事实核查等）仍受 ``search_budget`` 约束。
"""

import asyncio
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
from engine import ResearchState, compute_depth_search_budget  # noqa: E402
from search import SearchManager  # noqa: E402
from task_state import TaskStateStore  # noqa: E402


class FakeAdapter:
    def __init__(self, results=True):
        self.results = results
        self.calls = []
        self.lock = threading.Lock()

    def search(self, query, max_results=5):
        with self.lock:
            self.calls.append(query)
            n = len(self.calls)
        if not self.results:
            return []
        return [SearchResult(
            title=f"结果 {query}",
            url=f"https://example.com/budget/{n}",
            content=f"{query} 的离线正文，用于预算策略测试",
        )]


class FakeMemory:
    def __init__(self):
        self.added = []

    def add_fast(self, items):
        self.added.extend(items)

    def search(self, *args, **kwargs):
        return []


@pytest.fixture(autouse=True)
def offline_search_guard(monkeypatch):
    class AllowGuard:
        def govern_search(self, query, agent_id="research"):
            return True, "", {}

    monkeypatch.setattr(search_module, "_SECURITY_AVAILABLE", True)
    monkeypatch.setattr(search_module, "get_security_guard", lambda: AllowGuard())
    monkeypatch.setattr(search_module.time, "sleep", lambda *_a, **_k: None)


def make_manager(state, adapter=None):
    manager = SearchManager(
        {"enable_search_cache": False, "output_dir": "", "enable_browser_enhance": False},
        SimpleNamespace(available=False),
        budget=state,
    )
    manager.adapters = [adapter or FakeAdapter(results=True)]
    manager.parallel_search = False
    return manager


def make_depth_bot(tmp_path, state, manager, cfg_extra=None):
    bot = object.__new__(engine.FusionResearchBot)
    cfg = {
        "output_dir": str(tmp_path),
        "max_iterations": 1,
        "enable_storm_debate": False,
        "enable_deep_scrape": False,
        "enable_browser_enhance": False,
        "auto_supplement": True,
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
    bot._batch_budget_skipped = False
    bot.plan_text = ""
    bot.plan_directions = []
    bot.search_batches = []
    bot.cost_tracker = None
    bot.llm = SimpleNamespace(available=False)
    bot.on_first_batch_done = None
    bot._register_search_claims = lambda: None
    bot._material_relevant = lambda m, reference="": True
    bot._auto_assign_chapter_materials = lambda: None

    async def fake_deep_research(plan_text, refined_task):
        return ""

    manager.deep_research = fake_deep_research
    manager.search_failure = False
    return bot


# ---------------------------------------------------------------------------
# 1. 配置默认与纯函数
# ---------------------------------------------------------------------------

def test_default_config_supplement_reserve_budget_is_zero():
    assert DEFAULT_CONFIG["supplement_reserve_budget"] == 0


def test_example_json_contains_supplement_reserve_budget():
    data = json.loads((RESEARCH_DIR / "research_config.example.json").read_text(encoding="utf-8"))
    assert data.get("supplement_reserve_budget") == 0


def test_compute_depth_search_budget_pure_function():
    assert compute_depth_search_budget(20, 0) == 20
    assert compute_depth_search_budget(20, 5) == 15
    assert compute_depth_search_budget(3, 5) == 0
    assert compute_depth_search_budget(5, 5) == 0
    assert compute_depth_search_budget(-2, 1) == 0
    assert compute_depth_search_budget(10, -3) == 10
    assert compute_depth_search_budget("bad", 2) == 0
    assert compute_depth_search_budget(10, "bad") == 10


# ---------------------------------------------------------------------------
# 2. 主搜索（批次/GPTR/STORM/深爬/超深度端口）不消耗补搜预算
# ---------------------------------------------------------------------------

def test_batch_search_does_not_consume_supplement_budget(tmp_path):
    state = ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager)
    bot.search_batches = [
        {"queries": [f"批次一查询{i} 2026" for i in range(2)]},
        {"queries": [f"批次二查询{i} 2026" for i in range(2)]},
    ]

    asyncio.run(bot.depth_search())

    assert len(adapter.calls) == 4, "主搜索批次不占用补搜预算，应完整执行全部批次查询"
    assert state.search_budget == 3
    assert state.search_spent == 0
    assert bot._batch_budget_skipped is False


def test_reserve_budget_remains_for_supplement_after_batch(tmp_path):
    state = ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {"supplement_reserve_budget": 2})
    bot.search_batches = [
        {"queries": [f"批次一查询{i} 2026" for i in range(3)]},
        {"queries": [f"批次二查询{i} 2026" for i in range(3)]},
    ]

    asyncio.run(bot.depth_search())

    assert len(adapter.calls) == 6
    assert state.search_budget == 5
    assert state.search_spent == 0

    coverage = {"方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"}}
    bot.auto_supplement_for_gaps(coverage)
    assert len(adapter.calls) == 7
    assert state.search_budget == 4
    assert state.search_spent == 1


def test_batch_runs_when_budget_equals_reserve(tmp_path):
    state = ResearchState(search_budget=2)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {"supplement_reserve_budget": 2})
    bot.search_batches = [{"queries": ["批次查询甲 2026", "批次查询乙 2026"]}]

    asyncio.run(bot.depth_search())

    assert len(adapter.calls) == 2
    assert bot._batch_budget_skipped is False
    assert state.search_budget == 2

    coverage = {"方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"}}
    bot.auto_supplement_for_gaps(coverage)
    assert len(adapter.calls) == 3
    assert state.search_budget == 1


def test_budget_snapshot_only_counts_supplement_searches(tmp_path):
    state = ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {"supplement_reserve_budget": 2})
    bot._state_store = TaskStateStore(str(tmp_path / "out"), "t-reserve")
    manager.on_reserve = bot._on_search_reserved
    bot.search_batches = [
        {"queries": [f"批次一查询{i} 2026" for i in range(2)]},
        {"queries": [f"批次二查询{i} 2026" for i in range(2)]},
    ]

    asyncio.run(bot.depth_search())
    assert bot._state_store.load_artifact("budget") is None, "主搜索不写预算快照"

    coverage = {"方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"}}
    bot.auto_supplement_for_gaps(coverage)
    snapshot = bot._state_store.load_artifact("budget")
    assert snapshot is not None
    assert snapshot["limit"] == 5
    assert snapshot["spent"] == 1
    assert snapshot["remaining"] == 4
    assert state.search_budget == 4


def test_ultra_local_batch_port_does_not_consume_budget(tmp_path):
    state = ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {"supplement_reserve_budget": 2})
    port = engine._EngineLocalBatchPort(manager, budget_guard=bot._hold_supplement_reserve)

    batches = [
        {"queries": [f"超深度批一查询{i} 2026" for i in range(3)]},
        {"queries": [f"超深度批二查询{i} 2026" for i in range(3)]},
    ]
    out = asyncio.run(port.run(batches, 1, {"substudy_id": "ss_test", "layer": "micro"}))

    assert out["result_count"] == 6
    assert len(adapter.calls) == 6
    assert state.search_budget == 5
    assert state.search_spent == 0


def test_ultra_local_batch_port_without_guard_also_exempt(tmp_path):
    state = ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    port = engine._EngineLocalBatchPort(manager)

    batches = [{"queries": [f"旧端口查询{i} 2026" for i in range(6)]}]
    asyncio.run(port.run(batches, 1, {}))

    assert len(adapter.calls) == 6
    assert state.search_budget == 5


def test_budget_snapshot_restores_supplement_spent(tmp_path):
    state = ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {"supplement_reserve_budget": 2})
    bot._state_store = TaskStateStore(str(tmp_path / "out"), "t-restore")
    manager.on_reserve = bot._on_search_reserved
    bot.search_batches = [
        {"queries": [f"批次一查询{i} 2026" for i in range(2)]},
        {"queries": [f"批次二查询{i} 2026" for i in range(2)]},
    ]

    asyncio.run(bot.depth_search())
    coverage = {"方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"}}
    bot.auto_supplement_for_gaps(coverage)
    assert state.search_budget == 4
    assert state.search_spent == 1

    restored_state = ResearchState(search_budget=0)
    restored_bot = object.__new__(engine.FusionResearchBot)
    restored_bot.state = restored_state
    restored_bot._state_store = bot._state_store
    restored_bot._restore_budget_state(None)

    assert restored_state.search_spent == 1
    assert restored_state.search_budget == 4


def test_batch_log_reports_supplement_budget_untouched(tmp_path, caplog):
    import logging

    state = ResearchState(search_budget=2)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {"supplement_reserve_budget": 2})
    bot.search_batches = [{"queries": ["批次查询甲 2026"]}]

    with caplog.at_level(logging.INFO, logger="xiaozui"):
        asyncio.run(bot.depth_search())

    assert "主搜索不占用补搜预算" in caplog.text
    assert "跳过1个批次" not in caplog.text
    assert "搜索预算已耗尽" not in caplog.text
    assert len(adapter.calls) == 1
    assert state.search_budget == 2


def test_zero_budget_still_runs_batch(tmp_path, caplog):
    import logging

    state = ResearchState(search_budget=0)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager)
    bot.search_batches = [{"queries": ["批次查询甲 2026"]}]

    with caplog.at_level(logging.INFO, logger="xiaozui"):
        asyncio.run(bot.depth_search())

    assert "主搜索不占用补搜预算" in caplog.text
    assert "搜索预算已耗尽，跳过1个批次" not in caplog.text
    assert len(adapter.calls) == 1
    assert state.search_budget == 0


def test_regular_gptr_fallback_does_not_consume_supplement_budget(tmp_path):
    state = ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {"supplement_reserve_budget": 2})

    async def fake_gptr_fallback(plan_text, refined_task):
        for i in range(5):
            manager.reserve_external_query(
                f"gptr fallback query {i} 2026", require_token=False)
        return ""

    manager.deep_research = fake_gptr_fallback
    asyncio.run(bot.depth_search())

    assert state.search_budget == 5
    assert state.search_spent == 0


def test_storm_search_does_not_consume_supplement_budget(tmp_path):
    state = ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {
        "supplement_reserve_budget": 2,
        "enable_storm_debate": True,
    })
    manager.storm_debate_queries = lambda topic: [
        f"风暴查询{i} 2026" for i in range(4)]

    def fake_multi(qs, **kwargs):
        for q in qs:
            manager.reserve_external_query(q, require_token=False)
        return []

    manager.multi_search = fake_multi
    asyncio.run(bot.depth_search())

    assert state.search_budget == 5
    assert state.search_spent == 0


def test_enable_batch_search_false_skips_batches(tmp_path):
    state = ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {"enable_batch_search": False})
    bot.search_batches = [{"queries": ["批次查询甲 2026"]}]

    asyncio.run(bot.depth_search())

    assert adapter.calls == []
    assert state.search_budget == 5


def test_deep_scrape_does_not_consume_supplement_budget(tmp_path, monkeypatch):
    state = ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {
        "supplement_reserve_budget": 2,
        "enable_deep_scrape": True,
    })
    bot.all_materials.append(SearchResult(
        title="A", url="https://a.example/x", content="内容"))

    def fake_deep_scrape(scrape_input, cfg, **kwargs):
        for i in range(5):
            manager.reserve_external_query(
                f"deep scrape query {i} 2026", require_token=False)
        return []

    monkeypatch.setitem(
        sys.modules, "deep_scraper",
        SimpleNamespace(deep_scrape_results=fake_deep_scrape))
    asyncio.run(bot.depth_search())

    assert state.search_budget == 5
    assert state.search_spent == 0


def test_ultra_gptr_port_does_not_consume_supplement_budget(tmp_path):
    state = ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {"supplement_reserve_budget": 2})

    async def fake_deep_research(*args, **kwargs):
        for i in range(5):
            manager.reserve_external_query(
                f"ultra gptr fallback {i} 2026", require_token=False)
        return "Source: https://a.example/x\nTitle: A\nContent: 内容A"

    manager.deep_research = fake_deep_research
    port = engine._EngineGptrPort(
        manager, cfg={}, budget_guard=bot._hold_supplement_reserve)
    layer = SimpleNamespace(
        substudy_id="ss_test",
        layer="micro",
        title="微观层",
        template_role="pano.micro",
        gptr_query="旧简报",
        matrix=SimpleNamespace(batches=[]),
        stats={},
    )
    asyncio.run(port.submit(layer, {"task_id": "t1"}))

    assert state.search_budget == 5
    assert state.search_spent == 0
