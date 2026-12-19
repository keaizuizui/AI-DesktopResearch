#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 4 Step 7 离线测试：费用/Token 台账（usage_ledger）。

保守默认（G4-LEDGER 未签字）：``usage_ledger_enabled`` 默认 False（关闭），默认不新增 artifact；
缺失字段一律写 ``"not_recorded"``，禁止用 0 冒充；``cost_basis`` 标 ``estimated``/``not_recorded``；
不改既有 ``cost_estimated`` 语义；不动旧 ``_token_callback``。

全部离线：fake LLM 响应 / fake searcher / tmp_path；无真实 API。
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

import config as config_module  # noqa: E402
import engine  # noqa: E402
import search as search_module  # noqa: E402
from config import DEFAULT_CONFIG, LLMClient, SearchResult  # noqa: E402
from search import SearchManager  # noqa: E402
from shared.observability.search_trace import SearchCallTracer  # noqa: E402
from task_state import TaskStateStore  # noqa: E402


def _mod():
    import shared.observability.usage_ledger as usage_ledger
    return usage_ledger


@pytest.fixture(autouse=True)
def offline_search_guard(monkeypatch):
    class AllowGuard:
        def govern_search(self, query, agent_id="research"):
            return True, "", {}

    monkeypatch.setattr(search_module, "_SECURITY_AVAILABLE", True)
    monkeypatch.setattr(search_module, "get_security_guard", lambda: AllowGuard())
    monkeypatch.setattr(search_module.time, "sleep", lambda *_a, **_k: None)


# ---------------------------------------------------------------------------
# 1. LlmCallRecord / 聚合 / not_recorded 纪律
# ---------------------------------------------------------------------------

def test_llm_call_record_serializes_missing_fields_as_not_recorded():
    ul = _mod()
    rec = ul.LlmCallRecord.from_event({
        "event": "llm_call", "role": "writer", "model_role": "writer",
        "route": "deepseek_standard", "model": "deepseek-flash", "attempt": 1,
        "max_attempts": 3, "status": "final_failure", "elapsed_ms": 120,
        "finish_reason": None, "input_tokens": None, "output_tokens": None,
        "reasoning_tokens": None, "total_tokens": None, "error_type": "RuntimeError",
    })
    payload = rec.to_dict()
    assert payload["role"] == "writer"
    assert payload["model"] == "deepseek-flash"
    assert payload["status"] == "final_failure"
    assert payload["elapsed_ms"] == 120
    assert payload["input_tokens"] == "not_recorded"
    assert payload["output_tokens"] == "not_recorded"
    assert payload["reasoning_tokens"] == "not_recorded"
    assert payload["total_tokens"] == "not_recorded"
    assert payload["finish_reason"] == "not_recorded"
    assert payload["error_type"] == "RuntimeError"


def test_llm_aggregation_by_role_and_model():
    ul = _mod()
    ledger = ul.UsageLedger(task_id="t-llm")
    ledger.add_llm_call({
        "role": "writer", "model_role": "writer", "model": "deepseek-flash",
        "attempt": 1, "status": "success", "elapsed_ms": 100,
        "input_tokens": 10, "output_tokens": 20, "reasoning_tokens": 3,
        "total_tokens": 30, "finish_reason": "stop", "error_type": None,
    })
    ledger.add_llm_call({
        "role": "writer", "model_role": "writer", "model": "deepseek-flash",
        "attempt": 2, "status": "success", "elapsed_ms": 150,
        "input_tokens": 5, "output_tokens": 7, "reasoning_tokens": None,
        "total_tokens": 12, "finish_reason": "stop", "error_type": None,
    })
    ledger.add_llm_call({
        "role": "planner", "model_role": "planner", "model": "deepseek-flash",
        "attempt": 1, "status": "retry", "elapsed_ms": 50,
        "input_tokens": None, "output_tokens": None, "reasoning_tokens": None,
        "total_tokens": None, "finish_reason": None, "error_type": "TimeoutError",
    })

    payload = ledger.to_dict()
    llm = payload["llm"]
    assert llm["call_count"] == 3
    assert llm["status_counts"] == {"success": 2, "retry": 1}
    writer = llm["by_role"]["writer"]
    assert writer["call_count"] == 2
    assert writer["success_count"] == 2
    assert writer["retry_count"] == 0
    assert writer["final_failure_count"] == 0
    assert writer["elapsed_ms_total"] == 250
    assert writer["input_tokens_total"] == 15
    assert writer["output_tokens_total"] == 27
    assert writer["reasoning_tokens_total"] == 3
    assert writer["total_tokens_total"] == 42
    planner = llm["by_role"]["planner"]
    assert planner["call_count"] == 1
    assert planner["retry_count"] == 1
    assert planner["input_tokens_total"] == "not_recorded"
    assert planner["total_tokens_total"] == "not_recorded"
    assert planner["elapsed_ms_total"] == 50
    by_model = llm["by_model"]["deepseek-flash"]
    assert by_model["call_count"] == 3
    assert by_model["total_tokens_total"] == 42
    assert by_model["retry_count"] == 1
    assert llm["totals"]["total_tokens_total"] == 42
    assert llm["totals"]["elapsed_ms_total"] == 300


def test_all_failed_calls_never_report_zero_tokens():
    ul = _mod()
    ledger = ul.UsageLedger()
    for _ in range(2):
        ledger.add_llm_call({
            "role": "writer", "model": "deepseek-flash", "status": "final_failure",
            "elapsed_ms": 10, "input_tokens": None, "output_tokens": None,
            "reasoning_tokens": None, "total_tokens": None, "error_type": "RuntimeError",
        })
    totals = ledger.to_dict()["llm"]["totals"]
    assert totals["total_tokens_total"] == "not_recorded"
    assert totals["input_tokens_total"] == "not_recorded"
    assert totals["final_failure_count"] == 2
    assert totals["success_count"] == 0  # 真实计数 0 是已记录事实，允许出现


# ---------------------------------------------------------------------------
# 2. GPTR 会话与搜索汇总
# ---------------------------------------------------------------------------

def test_gptr_sessions_regular_and_three_layers():
    ul = _mod()
    ledger = ul.UsageLedger(task_id="t-gptr")
    ledger.add_gptr_session(substudy_id="ss_main", layer="main", mode="regular",
                            gptr_session_id="sess_main", elapsed_ms=1200.5,
                            result_count=1, bytes_count=8000)
    for layer in ("macro", "meso", "micro"):
        ledger.add_gptr_session(substudy_id=f"ss_{layer}", layer=layer, mode="ultra_layer",
                                gptr_task_id=f"task_{layer}", gptr_session_id=f"sess_{layer}",
                                elapsed_ms=600.0, result_count=1, bytes_count=4000)
    payload = ledger.to_dict()
    gptr = payload["gptr"]
    assert gptr["session_count"] == 4
    assert gptr["regular_count"] == 1
    assert gptr["ultra_layer_count"] == 3
    assert gptr["layer_counts"] == {"main": 1, "macro": 1, "meso": 1, "micro": 1}
    assert gptr["elapsed_ms_total"] == 1200.5 + 1800.0
    assert len(gptr["sessions"]) == 4
    for session in gptr["sessions"]:
        assert session["usage"] == "not_recorded"
        assert session["estimated_cost"] == "not_recorded"
    assert payload["cost_summary"]["cost_basis"] == "not_recorded"
    assert payload["cost_summary"]["gptr_cost"] == "not_recorded"
    assert payload["cost_summary"]["llm_cost"] == "not_recorded"
    assert payload["cost_summary"]["search_cost"] == "not_recorded"


def test_gptr_session_without_recorded_fields_uses_not_recorded():
    ul = _mod()
    ledger = ul.UsageLedger()
    ledger.add_gptr_session(layer="macro")
    session = ledger.to_dict()["gptr"]["sessions"][0]
    assert session["substudy_id"] == "not_recorded"
    assert session["gptr_task_id"] == "not_recorded"
    assert session["gptr_session_id"] == "not_recorded"
    assert session["elapsed_ms"] == "not_recorded"
    assert session["result_count"] == "not_recorded"
    assert session["bytes_count"] == "not_recorded"


def test_cost_basis_estimated_only_when_estimated_cost_supplied():
    ul = _mod()
    ledger = ul.UsageLedger()
    ledger.add_gptr_session(layer="main", estimated_cost=0.8)
    cost = ledger.to_dict()["cost_summary"]
    assert cost["cost_basis"] == "estimated"
    assert cost["gptr_cost"] == 0.8


def test_search_summary_counts_and_not_recorded():
    ul = _mod()
    ledger = ul.UsageLedger()
    records = [
        {"outcome": "success", "call_site": "chapter_expand"},
        {"outcome": "success", "call_site": "chapter_expand"},
        {"outcome": "budget_skip", "call_site": "final_gap"},
    ]
    ledger.set_search_summary(records=records, budget={"limit": 20, "spent": 20, "remaining": 0})
    search = ledger.to_dict()["search"]
    assert search["total_calls"] == 3
    assert search["outcome_counts"] == {"success": 2, "budget_skip": 1}
    assert search["call_site_counts"] == {"chapter_expand": 2, "final_gap": 1}
    assert search["budget"] == {"limit": 20, "spent": 20, "remaining": 0}

    empty = ul.UsageLedger()
    empty.set_search_summary(records=None, budget=None)
    search2 = empty.to_dict()["search"]
    assert search2["total_calls"] == "not_recorded"
    assert search2["outcome_counts"] == "not_recorded"
    assert search2["call_site_counts"] == "not_recorded"
    assert search2["budget"] == {
        "limit": "not_recorded", "spent": "not_recorded", "remaining": "not_recorded"}


def test_usage_ledger_to_dict_is_json_safe_and_has_schema():
    ul = _mod()
    ledger = ul.UsageLedger(task_id="t-schema")
    payload = ledger.to_dict()
    assert payload["schema"] == ul.USAGE_SCHEMA_VERSION == "usage_ledger.v1"
    assert payload["task_id"] == "t-schema"
    assert json.loads(json.dumps(payload, ensure_ascii=False)) == payload


def test_usage_ledger_module_has_no_desktop_imports():
    import ast
    source = (ROOT / "shared" / "observability" / "usage_ledger.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert "调研工具" not in imported
    assert not any(name in {"engine", "search", "config", "task_state"} for name in imported)


# ---------------------------------------------------------------------------
# 3. config 默认关闭 + LLMClient 回调钩子（旧 _token_callback 不动）
# ---------------------------------------------------------------------------

def test_default_config_usage_ledger_disabled():
    assert DEFAULT_CONFIG["usage_ledger_enabled"] is False
    data = json.loads((RESEARCH_DIR / "research_config.example.json").read_text(encoding="utf-8"))
    assert data.get("usage_ledger_enabled") is False


class FakeCompletions:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)

    def create(self, **kwargs):
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _make_response(content="正文", total_tokens=18):
    usage = SimpleNamespace(
        prompt_tokens=11, completion_tokens=7, total_tokens=total_tokens,
        completion_tokens_details=SimpleNamespace(reasoning_tokens=3),
    )
    return SimpleNamespace(
        choices=[SimpleNamespace(
            finish_reason="stop", message=SimpleNamespace(content=content))],
        usage=usage,
    )


def _make_client(outcomes):
    completions = FakeCompletions(outcomes)
    client = object.__new__(LLMClient)
    client.cfg = {"write_model": "write-model", "plan_model": "plan-model", "llm_api_key": ""}
    client._client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    client._prompt_builder = SimpleNamespace(
        build=lambda *_a, **_k: None, get_stats=lambda: {"total_builds": 0})
    client._token_callback = None
    return client


def test_llm_client_usage_callback_receives_events_and_keeps_token_callback(monkeypatch):
    monkeypatch.setattr(config_module.time, "sleep", lambda *_a, **_k: None)
    client = _make_client([RuntimeError("boom"), _make_response()])
    usage_events = []
    token_calls = []
    client._usage_callback = usage_events.append
    client._token_callback = token_calls.append

    out = client.chat([{"role": "user", "content": "hi"}], role="writer")

    assert out == "正文"
    assert len(usage_events) == 2
    assert [e["status"] for e in usage_events] == ["retry", "success"]
    assert usage_events[0]["total_tokens"] is None
    assert usage_events[0]["error_type"] == "RuntimeError"
    assert usage_events[1]["total_tokens"] == 18
    assert usage_events[1]["role"] == "writer"
    # 旧 token 回调语义不变：只在成功拿到 total_tokens 时回调单整数
    assert token_calls == [18]


def test_llm_client_usage_callback_records_final_failure(monkeypatch):
    monkeypatch.setattr(config_module.time, "sleep", lambda *_a, **_k: None)
    client = _make_client([RuntimeError("a"), RuntimeError("b"), RuntimeError("c")])
    usage_events = []
    token_calls = []
    client._usage_callback = usage_events.append
    client._token_callback = token_calls.append

    with pytest.raises(RuntimeError):
        client.chat([{"role": "user", "content": "hi"}], role="writer")

    assert [e["status"] for e in usage_events] == ["retry", "retry", "final_failure"]
    assert all(e["total_tokens"] is None for e in usage_events)
    assert token_calls == []


def test_llm_client_without_usage_callback_keeps_old_behavior():
    client = _make_client([_make_response()])
    # 未设置 _usage_callback 属性（旧测试替身形态）也不得报错
    assert not hasattr(client, "_usage_callback")
    assert client.chat([{"role": "user", "content": "hi"}]) == "正文"


# ---------------------------------------------------------------------------
# 4. engine 接线：LLM 事件 / GPTR 会话 / artifact 开关
# ---------------------------------------------------------------------------

class FakeAdapter:
    def __init__(self, results=True):
        self.results = results
        self.calls = []

    def search(self, query, max_results=5):
        self.calls.append(query)
        if not self.results:
            return []
        return [SearchResult(title=f"结果 {query}", url=f"https://example.com/u/{len(self.calls)}",
                             content=f"{query} 的离线正文")]


class FakeMemory:
    def __init__(self):
        self.added = []

    def add_fast(self, items):
        self.added.extend(items)

    def search(self, *args, **kwargs):
        return []


def _make_manager(state, adapter=None, tracer=None):
    manager = SearchManager(
        {"enable_search_cache": False, "output_dir": "", "enable_browser_enhance": False},
        SimpleNamespace(available=False),
        budget=state,
        tracer=tracer,
    )
    manager.adapters = [adapter or FakeAdapter()]
    manager.parallel_search = False
    return manager


def _stub_snapshot_attrs(bot):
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


def test_engine_snapshot_writes_usage_ledger_only_when_enabled(tmp_path):
    from shared.observability.usage_ledger import UsageLedger

    store = TaskStateStore(str(tmp_path / "out"), "t-usage")
    tracer = SearchCallTracer(task_id="t-usage")
    tracer.record(query="q1", outcome="success", call_site="chapter_expand")

    disabled = object.__new__(engine.FusionResearchBot)
    disabled._state_store = store
    disabled._search_tracer = tracer
    disabled._usage_ledger = UsageLedger(task_id="t-usage")
    disabled.cfg = {}
    _stub_snapshot_attrs(disabled)
    engine.FusionResearchBot._snapshot_pipeline(disabled)
    assert store.load_artifact("usage_ledger") is None, "默认关闭时不新增 artifact"

    enabled = object.__new__(engine.FusionResearchBot)
    enabled._state_store = store
    enabled._search_tracer = tracer
    enabled._usage_ledger = UsageLedger(task_id="t-usage")
    enabled.cfg = {"usage_ledger_enabled": True}
    _stub_snapshot_attrs(enabled)
    enabled._on_llm_usage_event({
        "role": "writer", "model_role": "writer", "model": "deepseek-flash",
        "attempt": 1, "status": "success", "elapsed_ms": 100,
        "input_tokens": 10, "output_tokens": 20, "reasoning_tokens": 3,
        "total_tokens": 30, "finish_reason": "stop", "error_type": None,
    })
    enabled._record_gptr_session({
        "substudy_id": "ss_main", "layer": "main", "mode": "regular",
        "gptr_session_id": "sess_main", "elapsed_ms": 500.0,
        "result_count": 1, "bytes_count": 2000,
    })
    engine.FusionResearchBot._snapshot_pipeline(enabled)

    artifact = store.load_artifact("usage_ledger")
    assert artifact is not None
    assert artifact["schema"] == "usage_ledger.v1"
    assert artifact["llm"]["call_count"] == 1
    assert artifact["llm"]["totals"]["total_tokens_total"] == 30
    assert artifact["gptr"]["session_count"] == 1
    assert artifact["gptr"]["sessions"][0]["usage"] == "not_recorded"
    assert artifact["search"]["total_calls"] == 1
    assert artifact["search"]["outcome_counts"] == {"success": 1}
    assert artifact["search"]["budget"] == {"limit": 21, "spent": 1, "remaining": 20}
    assert artifact["cost_summary"]["cost_basis"] == "not_recorded"


def test_engine_gptr_port_records_each_layer_session():
    sessions = []

    class FakeSearcher:
        def __init__(self):
            self.last_meta = {"gptr_task_id": "task_x", "gptr_session_id": "sess_x"}

        async def deep_research(self, plan_text, refined_task, _trace_ctx=None):
            self.last_meta = {
                "gptr_task_id": f"task_{_trace_ctx.get('layer')}",
                "gptr_session_id": f"sess_{_trace_ctx.get('layer')}",
            }
            return f"{_trace_ctx.get('layer')} 层报告内容"

    port = engine._EngineGptrPort(FakeSearcher(), usage_sink=sessions.append)
    for layer in ("macro", "meso", "micro"):
        layer_run = SimpleNamespace(substudy_id=f"ss_{layer}", layer=layer, gptr_query=f"q_{layer}")
        result = asyncio.run(port.submit(layer_run, {"task_id": "t", "plan_id": "p"}))
        assert result.gptr_session_id == f"sess_{layer}"

    assert len(sessions) == 3
    assert [s["layer"] for s in sessions] == ["macro", "meso", "micro"]
    assert [s["substudy_id"] for s in sessions] == ["ss_macro", "ss_meso", "ss_micro"]
    for s in sessions:
        assert s["mode"] == "ultra_layer"
        assert s["elapsed_ms"] >= 0
        assert s["bytes_count"] > 0
        assert s["result_count"] == 1


def test_engine_regular_depth_search_records_gptr_session(tmp_path, monkeypatch):
    from shared.observability.usage_ledger import UsageLedger

    state = engine.ResearchState(search_budget=3)
    adapter = FakeAdapter(results=False)
    manager = _make_manager(state, adapter=adapter)

    async def fake_deep_research(plan_text, refined_task):
        manager.gptr.last_meta = {"gptr_task_id": "task_reg", "gptr_session_id": "sess_reg"}
        return "GPTR 常规报告正文"

    manager.deep_research = fake_deep_research
    manager.search_failure = False

    bot = object.__new__(engine.FusionResearchBot)
    bot.cfg = {"output_dir": str(tmp_path), "max_iterations": 1,
               "enable_storm_debate": False, "enable_deep_scrape": False,
               "enable_browser_enhance": False}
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
    bot._usage_ledger = UsageLedger(task_id="t-reg")
    monkeypatch.setattr(engine, "parse_research_to_materials", lambda *a, **k: [])

    asyncio.run(bot.depth_search())

    sessions = bot._usage_ledger.to_dict()["gptr"]["sessions"]
    assert len(sessions) == 1
    assert sessions[0]["mode"] == "regular"
    assert sessions[0]["layer"] == "main"
    assert sessions[0]["gptr_task_id"] == "task_reg"
    assert sessions[0]["gptr_session_id"] == "sess_reg"
    assert sessions[0]["bytes_count"] == len("GPTR 常规报告正文")
    assert sessions[0]["usage"] == "not_recorded"
