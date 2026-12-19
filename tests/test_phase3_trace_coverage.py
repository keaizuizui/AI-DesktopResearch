#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 3 Step 7 离线测试：九调用点追溯覆盖（C1–C9）+ 三盲区。

范围（计划 Step 7 / 附录 A）：
- search_reserved / search_external 四出口（success/empty/error/blocked）各恰好一条；
- GPTR fallback 以 call_site="gptr_fallback" 透传上游 ctx；GPTR 主 run 以
  call_site="gptr_main" 记录 requested/effective provider、latency、outcome、session；
- 九调用点 phase/call_site 加法 ctx（可离线驱动的实体预取/缺口补搜做行为断言，
  重型 LLM 链路由 AST 契约锁定，Step12/15 或人工评审做全链验证）；
- 深爬第二套 shared.search.SearchManager 经加法 trace_sink 桥接最小事件
  （call_site="deep_scraper_external"，默认 None 零变化），本期不合并两套管理器；
- 受控词表只做加法（blocked/gptr_main/gptr_fallback/reserved/external/...）。

全部离线：fake adapter / monkeypatch / asyncio.run；无真实 socket、无 sleep>0.2s、
不读 research_config.json/.env/*.key。合成身份（plan_syn/ss_*_syn/pb_syn_*）
不代表任何真实 Phase2 产物 join 率。
"""

import ast
import asyncio
import dataclasses
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(RESEARCH_DIR))

import deep_scraper as deep_scraper_module  # noqa: E402
import engine  # noqa: E402
import search as search_module  # noqa: E402
from config import SearchResult  # noqa: E402
from search import SearchManager  # noqa: E402
from shared.observability.search_trace import SearchCallTracer  # noqa: E402


# ---------------------------------------------------------------------------
# 合成协作者（镜像 tests/test_phase2_search_trace.py 的离线构造）
# ---------------------------------------------------------------------------

class FakeAdapter:
    def __init__(self, results=None, fail=None):
        self._results = results if results is not None else [
            SearchResult(
                title="合成标题",
                url="https://example.com/phase3/synthetic",
                content="合成离线正文，用于 Phase3 Step7 追溯覆盖测试" * 4,
            )
        ]
        self._fail = fail
        self.calls = []

    def search(self, query, max_results=5):
        self.calls.append((query, max_results))
        if self._fail is not None:
            raise self._fail
        return list(self._results)


def _make_manager(tracer=None, adapter=None, cfg=None):
    llm = SimpleNamespace(available=False)
    manager = SearchManager(
        cfg or {
            "enable_search_cache": False,
            "output_dir": "",
            "enable_browser_enhance": False,
        },
        llm,
        tracer=tracer,
    )
    manager.adapters = [adapter or FakeAdapter()]
    manager.parallel_search = False
    return manager


@pytest.fixture(autouse=True)
def allow_search_queries(monkeypatch):
    """离线放行查询安全治理（与 Phase2 trace 测试同款）。"""

    class AllowGuard:
        def govern_search(self, query, agent_id="research"):
            return True, "", {}

    monkeypatch.setattr(search_module, "_SECURITY_AVAILABLE", True)
    monkeypatch.setattr(search_module, "get_security_guard", lambda: AllowGuard())


# ---------------------------------------------------------------------------
# 1–5：search_reserved 四出口 + 安全擦洗
# ---------------------------------------------------------------------------

def test_reserved_success_emits_exactly_one_record_with_ctx():
    tracer = SearchCallTracer(plan_id="plan_syn")
    manager = _make_manager(tracer=tracer)
    query = "预留成功合成查询2026"
    assert manager.reserve_external_query(query) is True

    out = manager.search_reserved(
        query,
        _trace_ctx={
            "substudy_id": "ss_micro_syn",
            "batch_id": "pb_syn_1",
            "layer": "micro",
        },
    )

    assert out, "预留成功路径应返回 fake adapter 结果"
    records = tracer.records()
    assert len(records) == 1
    rec = records[0]
    assert rec.call_site == "reserved"
    assert rec.outcome == "success"
    assert rec.plan_id == "plan_syn"
    assert rec.substudy_id == "ss_micro_syn"
    assert rec.batch_id == "pb_syn_1"
    assert rec.result_count >= 1
    assert rec.ts_started and rec.ts_ended


def test_reserved_empty_results_emits_one_empty_record():
    tracer = SearchCallTracer()
    manager = _make_manager(tracer=tracer, adapter=FakeAdapter(results=[]))
    query = "预留空结果合成查询2026"
    assert manager.reserve_external_query(query) is True

    out = manager.search_reserved(query)

    assert out == []
    records = tracer.records()
    assert len(records) == 1
    assert records[0].outcome == "empty_results"
    assert records[0].call_site == "reserved"
    assert records[0].result_count == 0


def test_reserved_adapter_error_emits_one_error_record_with_class_name():
    class SyntheticRateLimitError(RuntimeError):
        pass

    tracer = SearchCallTracer()
    manager = _make_manager(
        tracer=tracer, adapter=FakeAdapter(fail=SyntheticRateLimitError("synthetic"))
    )
    query = "预留异常合成查询2026"
    assert manager.reserve_external_query(query) is True

    out = manager.search_reserved(query)

    assert out == []  # 异常不传播、不重试（保持既有语义）
    records = tracer.records()
    assert len(records) == 1
    rec = records[0]
    assert rec.outcome == "error"
    # P2-2：error_type 暂存异常类名（受控归类由 failures.classify_error 补充）。
    assert rec.error_type == "SyntheticRateLimitError"


@pytest.mark.parametrize("mode", ["unclaimed", "invalid"])
def test_reserved_blocked_emits_one_blocked_record(mode):
    tracer = SearchCallTracer()
    manager = _make_manager(tracer=tracer)

    if mode == "unclaimed":
        out = manager.search_reserved("从未预留的合成查询2026")
    else:
        out = manager.search_reserved("   ")

    assert out == []
    records = tracer.records()
    assert len(records) == 1
    rec = records[0]
    assert rec.outcome == "blocked"
    assert rec.call_site == "reserved"
    assert rec.guard_reason


def test_reserved_record_scrubs_secret_and_has_no_reservation_token_field():
    secret = "sk-" + "a1b2c3d4e5f6a1b2c3d4e5f6"
    tracer = SearchCallTracer()
    manager = _make_manager(tracer=tracer)
    query = f"合成查询带密钥 {secret} 2026"
    assert manager.reserve_external_query(query) is True
    manager.search_reserved(query)

    envelope = tracer.to_dict()
    blob = json.dumps(envelope, ensure_ascii=False)
    assert secret not in blob
    assert "***REDACTED***" in blob

    rec = tracer.records()[0]
    field_names = {f.name for f in dataclasses.fields(type(rec))}
    # 预留令牌集合是管理器内部状态，绝不作为 record 字段落盘。
    assert "reserve_token" not in field_names
    assert "pending_reservations" not in field_names
    assert not hasattr(rec, "_pending_reservations")


# ---------------------------------------------------------------------------
# 6–7：search_external 一步预留+执行
# ---------------------------------------------------------------------------

def test_external_success_emits_one_record_with_external_site():
    tracer = SearchCallTracer()
    manager = _make_manager(tracer=tracer)

    out = manager.search_external(
        "外部一步合成查询2026",
        _trace_ctx={"plan_id": "plan_syn", "substudy_id": "ss_meso_syn"},
    )

    assert out
    records = tracer.records()
    assert len(records) == 1
    rec = records[0]
    assert rec.call_site == "external"
    assert rec.outcome == "success"
    assert rec.plan_id == "plan_syn"
    assert rec.substudy_id == "ss_meso_syn"


def test_external_blocked_when_reserve_denied_emits_one_record():
    tracer = SearchCallTracer()
    manager = _make_manager(tracer=tracer)
    query = "外部拒绝合成查询2026"
    # 预先标记为已搜索 -> 预留原子拒绝（不产生真实请求）。
    manager.mark_searched(query)

    out = manager.search_external(query)

    assert out == []
    records = tracer.records()
    assert len(records) == 1
    rec = records[0]
    assert rec.call_site == "external"
    assert rec.outcome == "blocked"


# ---------------------------------------------------------------------------
# 8：受控错误分类纯函数（P2-1 盲区补充；不改异常传播/重试）
# ---------------------------------------------------------------------------

def test_classify_error_taxonomy_is_controlled():
    from shared.orchestration.failures import classify_error

    cases = [
        ("SyntheticRateLimitError", "rate_limit"),
        ("SyntheticAuthError", "auth"),
        ("SyntheticAPITimeoutError", "timeout"),
        ("SyntheticConnectError", "network"),
        ("SyntheticJSONDecodeError", "parse"),
        ("SyntheticProviderError", "provider"),
        ("SyntheticWeirdThing", "unknown"),
    ]
    for class_name, expected in cases:
        exc_type = type(class_name, (RuntimeError,), {})
        assert classify_error(exc_type("synthetic")) == expected, class_name

    # 内置异常同样可归类，且优先级稳定（timeout 先于 network 泛类）。
    assert classify_error(TimeoutError("slow")) == "timeout"
    assert classify_error(ConnectionError("refused")) == "network"
    assert classify_error(ValueError("bad json token")) == "parse"


# ---------------------------------------------------------------------------
# 9：GPTR fallback（gptr_fallback + 上游 ctx）
# ---------------------------------------------------------------------------

def test_gptr_fallback_uses_call_site_and_upstream_ctx(monkeypatch):
    tracer = SearchCallTracer(plan_id="plan_syn")
    manager = _make_manager(tracer=tracer)
    adapter = manager.gptr

    async def fake_ensure():
        return False  # 强制走 _GPTRServiceUnavailable -> DeepSeek 托管回退

    monkeypatch.setattr(adapter, "_ensure_gptr_available", fake_ensure)

    class FakeDeepSeekAdapter:
        def __init__(self, *args, **kwargs):
            pass

        def search(self, query, max_results=3):
            return [
                SearchResult(
                    title="回退来源",
                    url="https://fallback.example/syn",
                    content="GPTR 不可用时的托管回退正文" * 20,
                )
            ]

    monkeypatch.setattr(search_module, "DeepSeekAdapter", FakeDeepSeekAdapter)
    manager.cfg["gptr_fallback_to_deepseek"] = True

    upstream_ctx = {
        "plan_id": "plan_syn",
        "ultra_plan_id": "up_syn",
        "substudy_id": "ss_micro_syn",
        "batch_id": "pb_syn_9",
        "layer": "micro",
    }
    report = asyncio.run(
        adapter.conduct_research(
            "", "白酒 品牌 渠道 竞争格局", _trace_ctx=upstream_ctx
        )
    )

    assert "托管回退正文" in report
    fallback_records = [
        r for r in tracer.records() if r.call_site == "gptr_fallback"
    ]
    assert fallback_records, [r.call_site for r in tracer.records()]
    for rec in fallback_records:
        assert rec.substudy_id == "ss_micro_syn"
        assert rec.batch_id == "pb_syn_9"
        assert rec.plan_id == "plan_syn"
        assert rec.outcome in {"success", "empty_results", "error"}


# ---------------------------------------------------------------------------
# 10：GPTR 主 run 前后显式 gptr_main 记录（fake meta 注入）
# ---------------------------------------------------------------------------

def test_gptr_main_emits_single_record_with_meta_and_empty_outcome():
    # --- 成功 + meta ---
    tracer = SearchCallTracer(plan_id="plan_syn")
    manager = _make_manager(tracer=tracer)

    async def fake_conduct(plan_text, refined_task, _trace_ctx=None):
        manager.gptr.last_meta = {
            "gptr_task_id": "task_fake_1",
            "gptr_session_id": "sess_fake_1",
        }
        return "GPTR 完整合成报告 " * 40

    manager.gptr.conduct_research = fake_conduct

    report = asyncio.run(
        manager.deep_research(
            "plan",
            "白酒 市场",
            _trace_ctx={"substudy_id": "ss_meso_syn", "layer": "meso"},
        )
    )
    assert "GPTR 完整合成报告" in report

    main_records = [r for r in tracer.records() if r.call_site == "gptr_main"]
    assert len(main_records) == 1
    rec = main_records[0]
    assert rec.outcome == "success"
    assert rec.gptr_session_id == "sess_fake_1"
    assert rec.substudy_id == "ss_meso_syn"
    assert rec.requested_provider
    assert rec.effective_provider
    assert rec.latency_ms >= 0.0

    # --- 空报告 -> empty_results，仍恰好一条 ---
    tracer2 = SearchCallTracer()
    manager2 = _make_manager(tracer=tracer2)

    async def fake_conduct_empty(plan_text, refined_task, _trace_ctx=None):
        manager2.gptr.last_meta = {"gptr_session_id": "sess_fake_2"}
        return "   "

    manager2.gptr.conduct_research = fake_conduct_empty
    out2 = asyncio.run(manager2.deep_research("p", "t"))
    assert out2.strip() == ""
    main2 = [r for r in tracer2.records() if r.call_site == "gptr_main"]
    assert len(main2) == 1
    assert main2[0].outcome == "empty_results"
    assert main2[0].gptr_session_id == "sess_fake_2"


# ---------------------------------------------------------------------------
# 11–12：深爬第二套 SearchManager 的 trace_sink 桥接（不合并管理器）
# ---------------------------------------------------------------------------

def test_deep_scraper_managed_trace_sink_bridge_and_default_none():
    events = []

    def good_executor(query, max_results=3):
        return [{"content": "合法转载正文" * 60, "url": "https://legal.example/r"}]

    scraper = deep_scraper_module.DeepScraper(
        cfg={},
        reserve_search=lambda q: True,
        search_fallback=good_executor,
        trace_sink=events.append,
    )
    scraper._extract_title_from_url = lambda url: "合成报告标题"

    content = scraper._search_legal_source("https://x.example.com/a.html")
    assert content
    assert events
    assert all(e.get("call_site") == "deep_scraper_external" for e in events)
    assert any(e.get("outcome") == "success" for e in events)

    # 异常出口：sink 收到 error 事件，异常仍被既有循环吞掉、不传播。
    error_events = []

    def boom_executor(query, max_results=3):
        raise RuntimeError("synthetic deep scraper boom")

    scraper_err = deep_scraper_module.DeepScraper(
        cfg={},
        reserve_search=lambda q: True,
        search_fallback=boom_executor,
        trace_sink=error_events.append,
    )
    scraper_err._extract_title_from_url = lambda url: "合成报告标题"
    assert scraper_err._search_legal_source("https://x.example.com/b.html") is None
    assert any(
        e.get("outcome") == "error" and e.get("error_type") == "RuntimeError"
        for e in error_events
    )

    # 默认 trace_sink=None：零变化，不产生事件、不报错。
    scraper_default = deep_scraper_module.DeepScraper(
        cfg={},
        reserve_search=lambda q: True,
        search_fallback=good_executor,
    )
    scraper_default._extract_title_from_url = lambda url: "合成报告标题"
    assert scraper_default._search_legal_source("https://x.example.com/c.html")


def test_deep_scraper_independent_second_manager_bridge(monkeypatch):
    import shared.search as shared_search_pkg

    class FakeSharedResult:
        content = "独立第二管理器正文" * 80
        url = "https://ind.example/r"
        title = "独立来源"

    class FakeSharedManager:
        def __init__(self, cfg):
            self.cfg = cfg

        def search(self, query, max_results=3):
            return [FakeSharedResult()]

    monkeypatch.setattr(shared_search_pkg, "SearchManager", FakeSharedManager)
    monkeypatch.setattr(
        shared_search_pkg, "SearchConfig", lambda **kw: SimpleNamespace(**kw)
    )

    events = []
    scraper = deep_scraper_module.DeepScraper(
        cfg={"search_api_key": "synthetic-key-not-a-real-secret"},
        allow_independent_fallback=True,
        trace_sink=events.append,
    )
    scraper._extract_title_from_url = lambda url: "合成报告标题"

    out = scraper._independent_legal_search("https://x.example.com/report.html")
    assert out and "独立第二管理器正文" in out
    independent_events = [
        e for e in events if e.get("phase") == "legal_source_independent"
    ]
    assert independent_events
    assert all(
        e.get("call_site") == "deep_scraper_external" for e in independent_events
    )
    assert any(e.get("outcome") == "success" for e in independent_events)


# ---------------------------------------------------------------------------
# 13–14：可离线驱动的 engine 调用点行为（实体预取 / 缺口补搜）
# ---------------------------------------------------------------------------

def test_entity_prefetch_records_entity_prefetch_call_site(monkeypatch):
    tracer = SearchCallTracer()
    manager = _make_manager(tracer=tracer)

    bot = object.__new__(engine.FusionResearchBot)
    bot.searcher = manager
    bot.llm = SimpleNamespace(fast=lambda *a, **k: "[]")
    monkeypatch.setattr(
        engine.FusionResearchBot,
        "_detect_entity_type",
        lambda self, task: "brand",
    )
    monkeypatch.setattr(
        engine.FusionResearchBot,
        "_get_search_keyword_for_entity_type",
        lambda self, entity_type: "白酒",
    )
    monkeypatch.setattr(
        engine.FusionResearchBot,
        "_get_extract_prompt_for_entity_type",
        lambda self, entity_type: "extract-prompt",
    )

    out = bot._prefetch_entity_list("2026 白酒品牌 渠道调研", 2)

    assert out == ""  # fake LLM 返回空列表 -> 降级空串
    sites = [r.call_site for r in tracer.records()]
    assert "entity_prefetch" in sites


def test_auto_supplement_gap_records_plan_gap_call_site(monkeypatch):
    tracer = SearchCallTracer()
    manager = _make_manager(tracer=tracer)

    bot = object.__new__(engine.FusionResearchBot)
    bot.searcher = manager
    bot.cfg = {"auto_supplement": True, "search_density_top_k": 10}
    bot.state = SimpleNamespace(search_budget=10)
    bot.refined_task = "白酒行业渠道库存"
    appended = []
    monkeypatch.setattr(
        engine.FusionResearchBot,
        "_material_relevant",
        lambda self, m, reference="": True,
    )
    monkeypatch.setattr(
        engine.FusionResearchBot,
        "_append_materials",
        lambda self, results: appended.extend(results),
    )
    monkeypatch.setattr(
        engine.FusionResearchBot,
        "_auto_assign_chapter_materials",
        lambda self: None,
    )

    coverage = {
        "渠道方向甲": {"status": "空缺", "query": "白酒 渠道 库存 2026"}
    }
    bot.auto_supplement_for_gaps(coverage)

    sites = [r.call_site for r in tracer.records()]
    assert "plan_gap_supplement" in sites


# ---------------------------------------------------------------------------
# 15：重型 engine 调用点的加法 ctx 由 AST 契约锁定（全链验证归 Step12/15/人工）
# ---------------------------------------------------------------------------

def test_engine_heavy_call_sites_have_phase_trace_ctx():
    source = (ROOT / "调研工具" / "engine.py").read_text(encoding="utf-8")
    tree = ast.parse(source)

    traced_sites = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for keyword in node.keywords:
            if keyword.arg != "_trace_ctx" or not isinstance(keyword.value, ast.Dict):
                continue
            for key, value in zip(keyword.value.keys, keyword.value.values):
                if (
                    isinstance(key, ast.Constant)
                    and key.value == "call_site"
                    and isinstance(value, ast.Constant)
                    and isinstance(value.value, str)
                ):
                    traced_sites.add(value.value)

    required = {
        "entity_prefetch",
        "plan_gap_supplement",
        "chapter_expand",
        "chapter_rewrite",
        "denoise",
        "final_gap",
        "storm",
        "manual_supplement",
    }
    missing = required - traced_sites
    assert not missing, (
        f"engine.py 缺少 Phase3 调用点 _trace_ctx: {sorted(missing)}; "
        f"已发现: {sorted(traced_sites)}"
    )


# ---------------------------------------------------------------------------
# 16：受控词表只做加法（同步枚举/契约）
# ---------------------------------------------------------------------------

def test_controlled_vocabulary_is_additive():
    from shared.observability.search_trace import TRACE_CALL_SITES, TRACE_OUTCOMES

    for outcome in (
        "success",
        "empty_results",
        "error",
        "blocked",  # Phase3 新增
        "cache_hit",
        "dedup_skip",
        "budget_skip",
        "guard_blocked",
        "invalid_query",
    ):
        assert outcome in TRACE_OUTCOMES

    for site in (
        "SearchManager.search",
        "execute_search_batches",
        "gptr_main",
        "gptr_fallback",
        "reserved",
        "external",
        "deep_scraper_external",
        "entity_prefetch",
        "plan_gap_supplement",
        "chapter_expand",
        "chapter_rewrite",
        "denoise",
        "final_gap",
        "storm",
        "manual_supplement",
    ):
        assert site in TRACE_CALL_SITES


def test_deep_scrape_results_forwards_trace_sink(monkeypatch):
    """[Phase3 F5] deep_scrape_results 便捷函数把 trace_sink 透传给 DeepScraper。"""
    captured = {}

    class _FakeDeepScraper:
        def __init__(self, cfg, **kwargs):
            captured.update(kwargs)

        def scrape_batch(self, results):
            return []

    monkeypatch.setattr(deep_scraper_module, "DeepScraper", _FakeDeepScraper)
    sink = lambda event: None  # noqa: E731
    out = deep_scraper_module.deep_scrape_results([], {}, trace_sink=sink)
    assert out == []
    assert captured.get("trace_sink") is sink
