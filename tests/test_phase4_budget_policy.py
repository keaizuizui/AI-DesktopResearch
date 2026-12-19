#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 4 Step 6 离线测试：supplement_reserve_budget（补搜保留额度，默认 0 关闭）。

保守默认（G4-BUDGET 未签字）：默认 0，与 HEAD 行为完全一致（预算仍可能被深度搜索耗尽）；
显式开启后，深度搜索批次 / 超深度本地批次只能消耗 (余额 - reserve)，写作期补搜保留额度可用。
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
# 2. 默认 0：与基线行为一致（批次可耗尽全部预算）
# ---------------------------------------------------------------------------

def test_default_zero_reserve_keeps_batch_exhausting_budget(tmp_path):
    state = ResearchState(search_budget=3)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager)
    bot.search_batches = [
        {"queries": [f"批次一查询{i} 2026" for i in range(2)]},
        {"queries": [f"批次二查询{i} 2026" for i in range(2)]},
    ]

    asyncio.run(bot.depth_search())

    assert len(adapter.calls) == 3
    assert state.search_budget == 0


# ---------------------------------------------------------------------------
# 3. 开启保留额度：批次不越过 limit-reserve，写作期补搜仍可执行
# ---------------------------------------------------------------------------

def test_reserve_prevents_batch_from_exhausting_supplement_budget(tmp_path):
    state = ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {"supplement_reserve_budget": 2})
    bot.search_batches = [
        {"queries": [f"批次一查询{i} 2026" for i in range(3)]},
        {"queries": [f"批次二查询{i} 2026" for i in range(3)]},
    ]

    asyncio.run(bot.depth_search())

    assert len(adapter.calls) == 3, "批次阶段只能消耗 5-2=3 次"
    assert state.search_budget == 2, "保留额度 2 必须在批次后仍可用"
    assert state.search_spent == 3

    # 写作期补搜仍可用保留额度
    coverage = {"方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"}}
    bot.auto_supplement_for_gaps(coverage)
    assert len(adapter.calls) == 4
    assert state.search_budget == 1


def test_reserve_skips_batch_when_only_reserve_left(tmp_path):
    state = ResearchState(search_budget=2)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {"supplement_reserve_budget": 2})
    bot.search_batches = [{"queries": ["批次查询甲 2026", "批次查询乙 2026"]}]

    asyncio.run(bot.depth_search())

    assert adapter.calls == []
    assert bot._batch_budget_skipped is True
    assert state.search_budget == 2

    coverage = {"方向1": {"status": "空缺", "name": "渠道库存", "query": "无糖茶 渠道 库存 2026"}}
    bot.auto_supplement_for_gaps(coverage)
    assert len(adapter.calls) == 1
    assert state.search_budget == 1


def test_reserve_budget_snapshot_limit_not_corrupted(tmp_path):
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

    snapshot = bot._state_store.load_artifact("budget")
    assert snapshot is not None
    assert snapshot["limit"] == 5, "暂存保留额度不得污染持久化 limit"
    assert snapshot["spent"] == 3
    # 恢复口径：_restore_budget_state 用 limit - spent 计算余额 -> 保留额度不丢失
    assert snapshot["limit"] - snapshot["spent"] == 2
    assert state.search_budget == 2


# ---------------------------------------------------------------------------
# 4. 超深度本地批次端口同样受限
# ---------------------------------------------------------------------------

def test_ultra_local_batch_port_respects_reserve(tmp_path):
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

    assert out["result_count"] == 3
    assert len(adapter.calls) == 3
    assert state.search_budget == 2


def test_ultra_local_batch_port_without_guard_keeps_old_behavior(tmp_path):
    state = ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    port = engine._EngineLocalBatchPort(manager)

    batches = [{"queries": [f"旧端口查询{i} 2026" for i in range(6)]}]
    asyncio.run(port.run(batches, 1, {}))

    assert len(adapter.calls) == 5
    assert state.search_budget == 0


def test_reserve_budget_snapshot_restores_reserve_via_restore_budget_state(tmp_path):
    """[Phase4 r1 P2-6] 真正调用 _restore_budget_state 验证恢复语义。"""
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
    assert state.search_budget == 2

    restored_state = ResearchState(search_budget=0)
    restored_bot = object.__new__(engine.FusionResearchBot)
    restored_bot.state = restored_state
    restored_bot._state_store = bot._state_store
    restored_bot._restore_budget_state(None)

    assert restored_state.search_spent == 3
    assert restored_state.search_budget == 2, "resume 后保留额度 2 必须可恢复"


def test_reserve_skip_log_message_distinguishes_reserve_from_exhausted(tmp_path, caplog):
    import logging

    state = ResearchState(search_budget=2)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {"supplement_reserve_budget": 2})
    bot.search_batches = [{"queries": ["批次查询甲 2026"]}]

    with caplog.at_level(logging.INFO, logger="xiaozui"):
        asyncio.run(bot.depth_search())

    assert "剩余预算已全部保留给写作期补搜，跳过1个批次" in caplog.text
    assert "搜索预算已耗尽" not in caplog.text


def test_zero_reserve_skip_log_keeps_old_message(tmp_path, caplog):
    import logging

    state = ResearchState(search_budget=0)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager)
    bot.search_batches = [{"queries": ["批次查询甲 2026"]}]

    with caplog.at_level(logging.INFO, logger="xiaozui"):
        asyncio.run(bot.depth_search())

    assert "搜索预算已耗尽，跳过1个批次" in caplog.text


def test_reserve_guards_regular_gptr_fallback_search(tmp_path):
    state = ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {"supplement_reserve_budget": 2})

    async def fake_gptr_fallback(plan_text, refined_task):
        while state.reserve_budget(1) > 0:
            pass
        return ""

    manager.deep_research = fake_gptr_fallback
    asyncio.run(bot.depth_search())

    assert state.search_budget == 2
    assert state.search_spent == 3


def test_reserve_guards_storm_search(tmp_path):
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
        for _ in qs:
            state.reserve_budget(1)
        return []

    manager.multi_search = fake_multi
    asyncio.run(bot.depth_search())

    assert state.search_budget == 2
    assert state.search_spent == 3


def test_enable_batch_search_false_skips_batches(tmp_path):
    state = ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {"enable_batch_search": False})
    bot.search_batches = [{"queries": ["批次查询甲 2026"]}]

    asyncio.run(bot.depth_search())

    assert adapter.calls == []
    assert state.search_budget == 5


def test_reserve_guards_deep_scrape(tmp_path, monkeypatch):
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
        while state.reserve_budget(1) > 0:
            pass
        return []

    monkeypatch.setitem(
        sys.modules, "deep_scraper",
        SimpleNamespace(deep_scrape_results=fake_deep_scrape))
    asyncio.run(bot.depth_search())

    assert state.search_budget == 2
    assert state.search_spent == 3


def test_ultra_gptr_port_guards_fallback_budget(tmp_path):
    state = ResearchState(search_budget=5)
    adapter = FakeAdapter(results=True)
    manager = make_manager(state, adapter=adapter)
    bot = make_depth_bot(tmp_path, state, manager, {"supplement_reserve_budget": 2})

    class FakeSearcher:
        last_meta = {}

        async def deep_research(self, *args, **kwargs):
            while state.reserve_budget(1) > 0:
                pass
            return "Source: https://a.example/x\nTitle: A\nContent: 内容A"

    port = engine._EngineGptrPort(
        FakeSearcher(), cfg={}, budget_guard=bot._hold_supplement_reserve)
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

    assert state.search_budget == 2
    assert state.search_spent == 3
