#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 2 Stage B 离线测试：search_call_id 最小追溯 + SearchManager 加法埋点
+ engine 绑定 tracer 与 artifacts/search_calls.json 落盘。

TDD 节奏（计划 Step 6–9）：
- Step 6：本文件 20 个固定名称测试先跑出 RED（shared.observability 尚不存在、
  SearchManager 尚无 tracer/_trace_ctx、engine 尚无 _flush_search_tracer）；
- Step 7：实现 shared/observability/search_trace.py，测试 1–7 转绿；
- Step 8：search.py SearchManager [Phase2] 加法埋点与 ctx 贯穿，测试 8–18 转绿；
- Step 9：engine.py 绑定 tracer 并经 TaskStateStore 落 search_calls artifact，
  测试 19–20 转绿。

全部离线：仅标准库/pytest/真实 TaskStateStore(tmp_path)/合成 FakeAdapter，
不联网、不读 research_config.json/.env/*.key、不发起任何真实搜索。
"""

import dataclasses
import json
import sys
import threading
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest  # noqa: F401  # 与 tests/test_phase2_decomposition_plan.py 一致保留

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(RESEARCH_DIR))

import engine  # noqa: E402  测试 19/20：_flush_search_tracer/_snapshot_pipeline
import search as search_module  # noqa: E402  安全守卫 monkeypatch 目标
from config import SearchResult  # noqa: E402  桌面再导出的统一搜索结果
from search import SearchManager  # noqa: E402


def _trace_mod():
    # 延迟导入：Step 6 RED 时 shared.observability 尚不存在。
    import shared.observability.search_trace as trace_mod
    return trace_mod


def _new_tracer(task_id="", plan_id=""):
    return _trace_mod().SearchCallTracer(task_id=task_id, plan_id=plan_id)


# ---------------------------------------------------------------------------
# 合成协作者（构造方式镜像 tests/test_search_budget.py 的 make_manager）
# ---------------------------------------------------------------------------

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
            raise RuntimeError("offline phase2 trace adapter failure")
        if not self.results:
            return []
        return [SearchResult(
            title=f"结果 {query}",
            url=f"https://example.com/phase2/{len(self.calls)}",
            content=f"{query} 的离线正文，用于 Phase2 追溯测试",
        )]


def _make_manager(state=None, adapter=None, tracer=None):
    """与 test_search_budget.make_manager 同 cfg；tracer 仅在传入时追加，
    保证 Step 7（search.py 尚未加 tracer 形参）测试 7 仍可构造默认 manager。"""
    llm = SimpleNamespace(available=False)
    kwargs = dict(budget=state)
    if tracer is not None:
        kwargs["tracer"] = tracer
    manager = SearchManager(
        {"enable_search_cache": True, "output_dir": "",
         "enable_browser_enhance": False},
        llm,
        **kwargs,
    )
    adapter = adapter or FakeAdapter(results=False)
    manager.adapters = [adapter]
    manager.parallel_search = False
    return manager, adapter


@pytest.fixture(autouse=True)
def allow_search_queries(monkeypatch):
    """与 tests/test_search_budget.py 同款：离线放行查询安全治理。"""
    class AllowGuard:
        def govern_search(self, query, agent_id="research"):
            return True, "", {}

    monkeypatch.setattr(search_module, "_SECURITY_AVAILABLE", True)
    monkeypatch.setattr(search_module, "get_security_guard", lambda: AllowGuard())


# ---------------------------------------------------------------------------
# 1–7：shared.observability SearchCallRecord / SearchCallTracer
# ---------------------------------------------------------------------------

def test_call_id_format_and_uniqueness():
    trace = _trace_mod()
    tracer = trace.SearchCallTracer()
    ids = [tracer.record().call_id for _ in range(100)]
    assert all(cid.startswith("sc_") for cid in ids)
    assert len(set(ids)) == 100
    direct = trace.SearchCallRecord()
    assert direct.call_id.startswith("sc_")
    assert direct.call_id not in set(ids)


def test_record_carries_nullable_foreign_keys():
    trace = _trace_mod()
    rec = trace.SearchCallRecord(query="q")
    for key in ("task_id", "plan_id", "substudy_id", "need_id",
                "batch_id", "gptr_session_id"):
        assert getattr(rec, key) == ""
    # 记录本身必须 JSON 安全（空外键序列化为空串而非 None 也可，但默认值锁定为 ""）。
    json.dumps(dataclasses.asdict(rec), ensure_ascii=False)

    tracer = trace.SearchCallTracer()
    stored = tracer.record(query="q2")
    assert stored.task_id == ""
    assert stored.plan_id == ""


def test_tracer_concurrent_records_are_thread_safe():
    trace = _trace_mod()
    tracer = trace.SearchCallTracer()

    def worker():
        for _ in range(25):
            tracer.record(query="concurrent-q")

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    records = tracer.records()
    assert len(records) == 500
    assert len({r.call_id for r in records}) == 500


def test_bind_task_and_plan_propagate_to_new_records():
    trace = _trace_mod()
    tracer = trace.SearchCallTracer()
    before = tracer.record(query="before-bind")
    tracer.bind_task("task-42")
    tracer.bind_plan("plan-42")
    after = tracer.record(query="after-bind")

    # 已生成记录不回填。
    assert before.task_id == ""
    assert before.plan_id == ""
    # 后续新记录携带绑定的默认外键。
    assert after.task_id == "task-42"
    assert after.plan_id == "plan-42"

    envelope = tracer.to_dict()
    assert envelope["task_id"] == "task-42"
    assert envelope["plan_id"] == "plan-42"


def test_to_dict_schema_is_json_serializable():
    trace = _trace_mod()
    tracer = trace.SearchCallTracer(task_id="t5", plan_id="p5")
    tracer.record(query="q5", outcome="success")

    envelope = tracer.to_dict()
    assert envelope["schema"] == "search_calls.v1"
    assert envelope["record_count"] == 1
    assert envelope["task_id"] == "t5"
    assert envelope["plan_id"] == "p5"
    assert isinstance(envelope["generated_at"], str) and envelope["generated_at"]
    assert len(envelope["records"]) == 1

    text = json.dumps(envelope, ensure_ascii=False)
    assert "search_calls.v1" in text
    assert "sc_" in text


def test_record_timestamps_and_nonnegative_latency():
    trace = _trace_mod()
    tracer = trace.SearchCallTracer()

    started = datetime.now().isoformat()
    rec = tracer.record(query="q6", ts_started=started, latency_ms=3.5)
    datetime.fromisoformat(rec.ts_started)
    datetime.fromisoformat(rec.ts_ended)
    assert rec.latency_ms >= 0

    default_rec = tracer.record(query="q6-default")
    datetime.fromisoformat(default_rec.ts_started)
    datetime.fromisoformat(default_rec.ts_ended)
    assert default_rec.latency_ms >= 0.0


def test_tracer_records_provider_fields():
    trace = _trace_mod()
    # 默认 SearchManager 在离线合成 cfg 下解析出的 requested provider 为 deepseek。
    manager, _adapter = _make_manager()
    assert manager.search_provider == "deepseek"

    tracer = trace.SearchCallTracer(task_id="t7")
    rec = tracer.record(
        requested_provider=manager.search_provider,
        effective_provider=manager.search_provider,
    )
    payload = dataclasses.asdict(rec)
    assert "requested_provider" in payload
    assert "effective_provider" in payload
    assert payload["requested_provider"] == "deepseek"
    assert payload["effective_provider"] == "deepseek"


# ---------------------------------------------------------------------------
# 8–18：SearchManager [Phase2] 加法埋点与 ctx 贯穿
# ---------------------------------------------------------------------------

def test_manager_default_tracer_none_behavior_unchanged():
    manager, adapter = _make_manager(adapter=FakeAdapter(results=True))
    # 未注入 tracer 时属性缺省为 None（helper 立即 return，行为逐字不变）。
    assert manager.tracer is None
    results = manager.search("默认无追踪器查询 2026")
    assert len(results) == 1
    assert len(adapter.calls) == 1


def test_success_records_call_with_material_ids():
    tracer = _new_tracer(task_id="t9")
    manager, adapter = _make_manager(adapter=FakeAdapter(results=True), tracer=tracer)

    results = manager.search("成功路径查询 2026")
    assert len(results) == 1
    expected_mid = results[0].material_id
    assert expected_mid.startswith("mat_")

    assert len(adapter.calls) == 1
    success = [r for r in tracer.records() if r.outcome == "success"]
    assert len(success) == 1
    rec = success[0]
    assert rec.material_ids == [expected_mid]
    assert rec.result_count == 1
    assert rec.call_id.startswith("sc_")
    assert rec.requested_provider == "deepseek"


def test_invalid_query_records_outcome_and_reason():
    tracer = _new_tracer()
    manager, _adapter = _make_manager(tracer=tracer)

    assert manager.search("") == []

    invalid = [r for r in tracer.records() if r.outcome == "invalid_query"]
    assert len(invalid) == 1
    assert invalid[0].guard_reason
    assert invalid[0].query == ""


def test_guard_blocked_records_outcome(monkeypatch):
    tracer = _new_tracer()
    manager, _adapter = _make_manager(tracer=tracer)
    monkeypatch.setattr(manager, "_allow_external_query", lambda query: False)

    assert manager.search("被守卫拦截的查询 2026") == []

    blocked = [r for r in tracer.records() if r.outcome == "guard_blocked"]
    assert len(blocked) == 1
    assert blocked[0].query


def test_cache_hit_records_outcome_without_adapter_call(monkeypatch):
    tracer = _new_tracer()
    manager, adapter = _make_manager(adapter=FakeAdapter(results=True), tracer=tracer)
    cached = [SearchResult(
        title="缓存结果",
        url="https://example.com/cached/1",
        content="缓存正文",
    ).to_dict()]
    monkeypatch.setattr(manager.cache, "get", lambda *a, **k: cached)

    results = manager.search("缓存命中查询")
    assert len(results) == 1
    assert adapter.calls == []

    hits = [r for r in tracer.records() if r.outcome == "cache_hit"]
    assert len(hits) == 1
    assert hits[0].effective_provider == "cache"
    assert hits[0].result_count == 1


def test_dedup_skip_records_outcome(monkeypatch):
    tracer = _new_tracer()
    manager, _adapter = _make_manager(tracer=tracer)
    monkeypatch.setattr(manager, "should_skip", lambda query: True)

    assert manager.search("去重跳过查询 2026") == []

    records = tracer.records()
    assert [r.outcome for r in records] == ["dedup_skip"]


def test_budget_skip_records_outcome(monkeypatch):
    tracer = _new_tracer()
    manager, _adapter = _make_manager(tracer=tracer)
    monkeypatch.setattr(
        manager, "reserve_external_query", lambda *a, **k: False)

    assert manager.search("预算不足跳过查询 2026") == []

    records = tracer.records()
    assert [r.outcome for r in records] == ["budget_skip"]


def test_empty_results_records_outcome():
    tracer = _new_tracer()
    manager, adapter = _make_manager(
        adapter=FakeAdapter(results=False), tracer=tracer)

    assert manager.search("空结果查询 2026") == []
    assert len(adapter.calls) == 1

    records = tracer.records()
    assert [r.outcome for r in records] == ["empty_results"]
    assert records[0].result_count == 0
    assert records[0].material_ids == []


def test_tracer_exception_never_breaks_search(monkeypatch):
    tracer = _new_tracer()
    manager, adapter = _make_manager(
        adapter=FakeAdapter(results=True), tracer=tracer)

    def _boom(*args, **kwargs):
        raise RuntimeError("synthetic tracer failure")

    monkeypatch.setattr(tracer, "record", _boom)

    # tracer 自身抛异常时，搜索主流程与返回结果必须完全不受影响。
    results = manager.search("追踪器异常查询 2026")
    assert len(results) == 1
    assert len(adapter.calls) == 1


def test_batch_iteration_context_propagates_through_workers(monkeypatch):
    tracer = _new_tracer()
    manager, _adapter = _make_manager(
        adapter=FakeAdapter(results=True), tracer=tracer)
    monkeypatch.setattr(
        manager, "_generate_refined_queries",
        lambda *a, **k: ["q-refined"])

    batches = [
        {"queries": ["q-batch-zero"], "max_results": 5, "description": "批次0"},
        {"queries": ["q-batch-one"], "max_results": 5, "description": "批次1"},
    ]
    manager.execute_search_batches(batches, max_iterations=2)

    pairs = {(r.batch_index, r.iteration) for r in tracer.records()}
    assert {(0, 0), (0, 1), (1, 0), (1, 1)} <= pairs
    # ctx 贯穿时调用点归因到批次执行器；所有出口记录都应携带该 ctx 键。
    for rec in tracer.records():
        assert rec.call_site == "execute_search_batches"
        assert rec.batch_index in (0, 1)
        assert rec.iteration in (0, 1)


def test_multi_search_without_ctx_keeps_legacy_call_shape():
    # 不传 _trace_ctx：旧 multi_search 调用形态（含旧位置参数）必须原样可用。
    manager, adapter = _make_manager(adapter=FakeAdapter(results=False))
    assert manager.multi_search(["legacy-shape-query"]) == []
    assert manager.multi_search(["legacy-positional-query"], 3, 1, False) == []
    assert len(adapter.calls) == 2


# ---------------------------------------------------------------------------
# 19–20：engine 绑定 tracer 与 artifacts/search_calls.json 落盘
# ---------------------------------------------------------------------------

def test_flush_search_tracer_writes_search_calls_artifact(tmp_path):
    from task_state import TaskStateStore

    store = TaskStateStore(str(tmp_path / "out"), "t2")
    tracer = _new_tracer(task_id="t2")
    tracer.record(query="预放的一条搜索记录")

    bot = object.__new__(engine.FusionResearchBot)
    bot._state_store = store
    bot._search_tracer = tracer

    engine.FusionResearchBot._flush_search_tracer(bot)

    artifact = store.load_artifact("search_calls")
    assert artifact is not None
    assert artifact["schema"] == "search_calls.v1"
    assert artifact["record_count"] == 1
    assert artifact["task_id"] == "t2"
    assert artifact["records"][0]["query"] == "预放的一条搜索记录"


def test_snapshot_pipeline_flushes_search_calls(tmp_path):
    from task_state import TaskStateStore

    store = TaskStateStore(str(tmp_path / "out"), "t3")
    tracer = _new_tracer(task_id="t3")

    bot = object.__new__(engine.FusionResearchBot)
    bot._state_store = store
    bot._search_tracer = tracer
    # 按计划 §3.6 / 第 1.4 节 _snapshot_pipeline 字典键赋齐轻量 stub。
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

    assert store.load_artifact("pipeline") is not None
    search_calls = store.load_artifact("search_calls")
    assert search_calls is not None
    assert search_calls["schema"] == "search_calls.v1"
    assert search_calls["record_count"] == 0


# ---------------------------------------------------------------------------
# 评审修复轮（2026-12-18）
# P1-1 seed-merge resume / P1-2 批次身份契约与跨产物 join /
# P2-2 error 分类 / P3-6 query 擦洗与 material_ids 归一
# 全部离线、合成数据；合成密钥以运行时拼接构造，避免明文命中卫生密钥扫描。
# ---------------------------------------------------------------------------

def _old_calls_envelope(call_ids, task_id="resume-old-task", plan_id="plan_old"):
    """构造上一进程落盘形态的 search_calls.v1 信封（记录为真实 dataclass asdict）。"""
    trace = _trace_mod()
    records = [
        trace.SearchCallRecord(
            call_id=cid, task_id=task_id, plan_id=plan_id,
            query=f"旧进程查询 {cid}", outcome="success",
        )
        for cid in call_ids
    ]
    return {
        "schema": "search_calls.v1",
        "task_id": task_id,
        "plan_id": plan_id,
        "generated_at": "2026-12-17T08:00:00",
        "record_count": len(records),
        "records": [dataclasses.asdict(r) for r in records],
    }


# ---- P1-1：seed_from_dict 合并语义（纯 tracer 单测） ----------------------

def test_seed_from_dict_merges_dedupes_by_call_id_and_keeps_order():
    tracer = _new_tracer()
    envelope = _old_calls_envelope(["sc_seed_old_1", "sc_seed_old_2"])
    # 信封内混入一条同 call_id 重复记录，必须按 call_id 去重。
    envelope["records"].append(dict(envelope["records"][0]))

    assert tracer.seed_from_dict(envelope) == 2
    # 同一信封重复 seed：全部已存在，0 新增（幂等）。
    assert tracer.seed_from_dict(envelope) == 0

    tracer.record(call_id="sc_seed_new_1", query="新进程产生的记录")
    ids = [r.call_id for r in tracer.records()]
    assert ids == ["sc_seed_old_1", "sc_seed_old_2", "sc_seed_new_1"]
    payload = tracer.to_dict()
    assert payload["record_count"] == 3

    # 旧记录自带的 task_id/plan_id 外键原样保留，不被空值或后续 bind 覆盖。
    by_id = {r.call_id: r for r in tracer.records()}
    assert by_id["sc_seed_old_1"].task_id == "resume-old-task"
    assert by_id["sc_seed_old_1"].plan_id == "plan_old"
    assert by_id["sc_seed_new_1"].task_id == ""


def test_seed_from_dict_fills_missing_record_fks_from_envelope_only():
    envelope = {
        "schema": "search_calls.v1",
        "task_id": "env-task",
        "plan_id": "env-plan",
        "records": [
            {"call_id": "sc_fk_missing", "query": "缺记录级外键"},
            {"call_id": "sc_fk_present", "task_id": "record-task",
             "plan_id": "record-plan"},
        ],
    }
    tracer = _new_tracer()
    assert tracer.seed_from_dict(envelope) == 2
    by_id = {r.call_id: r for r in tracer.records()}
    # 记录级缺外键 -> 用信封级值补；已有非空记录级值不得被覆盖。
    assert by_id["sc_fk_missing"].task_id == "env-task"
    assert by_id["sc_fk_missing"].plan_id == "env-plan"
    assert by_id["sc_fk_present"].task_id == "record-task"
    assert by_id["sc_fk_present"].plan_id == "record-plan"


@pytest.mark.parametrize("bad_envelope", [
    None, "", "not-a-dict", [], 42, {},
    {"records": None}, {"records": "not-a-list"},
    {"records": [None, 1, "x", {}, {"call_id": ""}, {"call_id": 123}]},
])
def test_seed_from_dict_safe_noop_on_corrupt_inputs(bad_envelope):
    tracer = _new_tracer()
    # 损坏/缺字段/非 dict 输入一律安全 no-op：返回 0 且不抛异常、不污染记录。
    assert tracer.seed_from_dict(bad_envelope) == 0
    assert tracer.records() == []


# ---- P1-1：engine 级 resume 保留（真实 store + 真实 flush 落盘） -----------

def _stub_snapshot_attrs(bot):
    """与 test_snapshot_pipeline_flushes_search_calls 同款轻量属性集。"""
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


def test_snapshot_after_resume_seed_merges_old_calls_and_new_records(tmp_path):
    from task_state import TaskStateStore

    store = TaskStateStore(str(tmp_path / "out"), "resume-compose-1")
    # 预置上一进程落盘的 2 条旧记录。
    store.save_artifact(
        "search_calls",
        _old_calls_envelope(
            ["sc_compose_old_1", "sc_compose_old_2"],
            task_id="resume-compose-1",
        ),
    )

    # 复刻 run() 中「store 创建 → load 旧信封 → seed → bind_task」真实组合。
    tracer = _new_tracer()
    saved = store.load_artifact("search_calls")
    assert tracer.seed_from_dict(saved) == 2
    tracer.bind_task("resume-compose-1")
    # 恢复后研究阶段追加一条新记录。
    tracer.record(query="恢复后新增的搜索", outcome="success")

    bot = object.__new__(engine.FusionResearchBot)
    bot._state_store = store
    bot._search_tracer = tracer
    _stub_snapshot_attrs(bot)

    # 经过真实 _snapshot_pipeline → _flush_search_tracer 整文件落盘。
    engine.FusionResearchBot._snapshot_pipeline(bot)

    reloaded = store.load_artifact("search_calls")
    assert reloaded is not None
    assert reloaded["record_count"] == 3
    ids = [r["call_id"] for r in reloaded["records"]]
    assert "sc_compose_old_1" in ids
    assert "sc_compose_old_2" in ids
    new_ids = [cid for cid in ids if cid not in {"sc_compose_old_1", "sc_compose_old_2"}]
    assert len(new_ids) == 1 and new_ids[0].startswith("sc_")
    # 旧记录在前、新记录追加在后；信封 task_id 为当前 effective id。
    assert ids[:2] == ["sc_compose_old_1", "sc_compose_old_2"]
    assert reloaded["task_id"] == "resume-compose-1"
    assert reloaded["records"][0]["task_id"] == "resume-compose-1"


def test_run_resume_completed_early_return_seeds_and_does_not_overwrite(
        tmp_path, monkeypatch):
    """真实 await run() 走 completed 早返回分支：seed 必须已发生，且早返回不 flush
    因而磁盘旧信封保持 2 条（锁定评审 P1-1 对 7738-7754 分支的期望）。"""
    import asyncio
    from task_state import TaskStateStore

    out_root = tmp_path / "out"
    resume_id = "resume-run-1"
    prep = TaskStateStore(str(out_root), resume_id)
    prep.save_artifact(
        "search_calls",
        _old_calls_envelope(["sc_run_old_1", "sc_run_old_2"], task_id=resume_id),
    )
    prep.data["status"] = "completed"
    prep.data["current_stage"] = ""
    prep._save()

    bot = object.__new__(engine.FusionResearchBot)
    bot.cfg = {
        "task_id": "fresh-process-task",
        "resume_task_id": resume_id,
        "output_dir": str(out_root),
    }
    bot.gui = None
    bot._task_id = ""
    tracer = _new_tracer()
    bot._search_tracer = tracer
    bot._state_store = None
    bot.raw_task = "原始任务文本"
    # 重型恢复/交付/验收方法全部 stub：本用例只验证 run() 恢复前段的 seed+bind 接线。
    bot._restore_from_state = lambda: None
    bot._restore_delivery_context = lambda: None
    bot._saved_business_chapters_valid = lambda: True
    bot.delivery_required = False
    bot.chapters_md = "# 已完成章节\n\n足够长的已保存正文内容。"
    bot.event_log = None
    monkeypatch.setattr(engine, "_HAS_CLAIM_LEDGER", False)

    asyncio.run(bot.run("新传入的任务文本"))

    # seed 在 run() 内真实发生：旧 call_id 进入当前 tracer。
    ids = [r.call_id for r in tracer.records()]
    assert "sc_run_old_1" in ids and "sc_run_old_2" in ids
    # seed 后再 bind：tracer 默认外键切换为 effective resume id（仅影响后续新记录）。
    assert tracer._task_id == resume_id
    # completed 早返回分支在首次 _snapshot_pipeline 之前 return，不触发 flush：
    # 磁盘信封仍是上一进程的 2 条，未被空 tracer 覆盖。
    disk = prep.load_artifact("search_calls")
    assert disk["record_count"] == 2
    assert [r["call_id"] for r in disk["records"]] == ["sc_run_old_1", "sc_run_old_2"]


# ---- P1-2：批次身份契约、batch_id 透传与跨产物 join ------------------------

def test_execute_batches_forwards_optional_batch_id_from_batch_dict(monkeypatch):
    monkeypatch.setattr(search_module.time, "sleep", lambda *_a, **_k: None)
    tracer = _new_tracer(task_id="t-bid", plan_id="plan_bid")
    manager, _adapter = _make_manager(adapter=FakeAdapter(results=True), tracer=tracer)

    batches = [
        {"queries": ["第一批显式身份查询"], "max_results": 5,
         "description": "第一批", "batch_id": "pb_alpha_0001"},
        {"queries": ["第二批显式身份查询"], "max_results": 5,
         "description": "第二批", "batch_id": "pb_beta_0002"},
    ]
    manager.execute_search_batches(batches, max_iterations=1)

    index_to_bids = {}
    for rec in tracer.records():
        assert rec.call_site == "execute_search_batches"
        assert rec.batch_id in {"pb_alpha_0001", "pb_beta_0002"}
        index_to_bids.setdefault(rec.batch_index, set()).add(rec.batch_id)
    # 0 基执行序号与显式 batch_id 同时落记录。
    assert index_to_bids == {0: {"pb_alpha_0001"}, 1: {"pb_beta_0002"}}


def test_execute_batches_without_batch_id_keeps_empty_default(monkeypatch):
    monkeypatch.setattr(search_module.time, "sleep", lambda *_a, **_k: None)
    tracer = _new_tracer()
    manager, _adapter = _make_manager(adapter=FakeAdapter(results=False), tracer=tracer)
    # 旧形态批次 dict（无 batch_id 键）：行为不变，记录 batch_id 恒空串。
    manager.execute_search_batches(
        [{"queries": ["无身份批次查询"], "max_results": 5}], max_iterations=1)
    assert tracer.records()
    assert all(r.batch_id == "" for r in tracer.records())


def test_cross_artifact_join_plan_batches_to_search_calls(tmp_path, monkeypatch):
    from task_state import TaskStateStore
    from shared.planning import DecompositionPlan, PlanBatch, PlanQuery

    monkeypatch.setattr(search_module.time, "sleep", lambda *_a, **_k: None)

    plan = DecompositionPlan(
        plan_id="plan_join_fixed",
        task_id="join-task",
        batches=[
            PlanBatch(index=1, title="宏观层：合成第一批", layer="macro", queries=[
                PlanQuery(text="2026年宏观第一批合成查询词甲甲", ordinal=1),
                PlanQuery(text="2026年宏观第一批合成查询词乙乙", ordinal=2),
            ]),
            PlanBatch(index=2, title="微观层：合成第二批", layer="micro", queries=[
                PlanQuery(text="2026年微观第二批合成查询词子丑", ordinal=1),
            ]),
        ],
    )

    tracer = _new_tracer()
    tracer.bind_task("join-task")
    tracer.bind_plan(plan.plan_id)
    manager, _adapter = _make_manager(adapter=FakeAdapter(results=True), tracer=tracer)

    # 测试内显式建立 plan batch(pb_) -> 执行旧批 dict 的稳定键对应；
    # 生产代码在 Phase 3 Q-MAP 前不做该映射（执行批次来源不切换）。
    exec_batches = [{
        "queries": [q.text for q in b.queries],
        "max_results": 5,
        "description": b.title,
        "batch_id": b.batch_id,
    } for b in plan.batches]

    all_results = manager.execute_search_batches(exec_batches, max_iterations=1)
    mid_by_query = {getattr(r, "query", ""): r.material_id for r in all_results}

    success_records = [r for r in tracer.records() if r.outcome == "success"]
    assert len(success_records) == 3
    plan_by_batch_id = {b.batch_id: b for b in plan.batches}
    for rec in success_records:
        # 跨产物对账外键：task_id + plan_id + 稳定 batch_id。
        assert rec.task_id == "join-task"
        assert rec.plan_id == "plan_join_fixed"
        joined_batch = plan_by_batch_id[rec.batch_id]  # 缺映射会 KeyError
        assert rec.query in {q.text for q in joined_batch.queries}
        # query 与结果 material_ids 归属正确（同一查询出口的同一结果对象）。
        assert rec.material_ids == [mid_by_query[rec.query]]

    # 0 基约定显式锁定：trace batch_index=0 对应执行第 1 批；
    # 而 PlanBatch.index 是 1 基标题批次号（plan.batches[0].index == 1），
    # 两者不得在无映射时直接 join。
    first_pb, second_pb = plan.batches
    assert first_pb.index == 1 and second_pb.index == 2
    first_idx = {r.batch_index for r in success_records
                 if r.batch_id == first_pb.batch_id}
    second_idx = {r.batch_index for r in success_records
                  if r.batch_id == second_pb.batch_id}
    assert first_idx == {0}
    assert second_idx == {1}

    # 经真实 flush 落盘后，从磁盘信封仍可完成同一 join。
    store = TaskStateStore(str(tmp_path / "out"), "join-task")
    bot = object.__new__(engine.FusionResearchBot)
    bot._state_store = store
    bot._search_tracer = tracer
    engine.FusionResearchBot._flush_search_tracer(bot)
    envelope = store.load_artifact("search_calls")
    assert envelope["record_count"] == 3
    for item in envelope["records"]:
        assert item["task_id"] == "join-task"
        assert item["plan_id"] == "plan_join_fixed"
        assert item["batch_id"] in plan_by_batch_id


# ---- P2-2：适配器异常 -> outcome=error + error_type（不含异常文本） --------

class _BoomAdapter:
    def __init__(self, exc):
        self._exc = exc
        self.calls = []

    def search(self, query, max_results=5):
        self.calls.append(query)
        raise self._exc


class SyntheticAdapterFailure(RuntimeError):
    """测试专用异常类型：error_type 必须落该类名。"""


def test_serial_adapter_exception_recorded_as_error_type_without_message():
    marker = "UNIQUE_FAILURE_DETAIL_甲甲乙乙_9f3"
    tracer = _new_tracer()
    manager, _adapter = _make_manager(
        adapter=_BoomAdapter(SyntheticAdapterFailure(marker)), tracer=tracer)
    # _make_manager 固定 parallel_search=False -> 串行 except 分支。
    assert manager.search("串行适配器异常合成查询") == []

    errors = [r for r in tracer.records() if r.outcome == "error"]
    assert len(errors) == 1
    assert errors[0].error_type == "SyntheticAdapterFailure"
    assert errors[0].result_count == 0
    # 异常消息文本（可能含 URL/key 片段）严禁进入 trace 信封。
    blob = json.dumps(tracer.to_dict(), ensure_ascii=False)
    assert marker not in blob
    assert "甲甲乙乙" not in blob


def test_parallel_adapter_exceptions_record_last_error_type():
    marker = "PARALLEL_UNIQUE_DETAIL_丙丁丁丁_7c1"
    tracer = _new_tracer()
    boom = _BoomAdapter(SyntheticAdapterFailure(marker))
    manager, _adapter = _make_manager(adapter=boom, tracer=tracer)
    manager.adapters = [boom, _BoomAdapter(SyntheticAdapterFailure(marker))]
    manager.parallel_search = True  # 走并行 as_completed except 分支

    assert manager.search("并行适配器异常合成查询") == []
    errors = [r for r in tracer.records() if r.outcome == "error"]
    assert len(errors) == 1
    assert errors[0].error_type == "SyntheticAdapterFailure"
    blob = json.dumps(tracer.to_dict(), ensure_ascii=False)
    assert marker not in blob and "丙丁丁丁" not in blob


def test_legal_empty_results_remain_empty_results_without_error_type():
    # 回归保护：无异常的合法空结果不得被改判为 error。
    tracer = _new_tracer()
    manager, _adapter = _make_manager(
        adapter=FakeAdapter(results=False), tracer=tracer)
    assert manager.search("合法空结果合成查询") == []
    records = tracer.records()
    assert [r.outcome for r in records] == ["empty_results"]
    assert records[0].error_type == ""


# ---- P3-6：落盘前密钥擦洗 + material_ids 运行时归一 ------------------------

def test_to_dict_scrubs_query_secrets_and_normalizes_material_ids():
    trace = _trace_mod()
    tracer = trace.SearchCallTracer()
    # 运行时拼接合成密钥，保证测试源码本身不出现完整密钥形态（卫生扫描干净）。
    sk_secret = "sk-" + "test1234567890" + "abcdef"
    bearer_token = "Bearer " + "bearertoken0123456789abcdef"
    tracer.record(
        query=f"前缀内容 {sk_secret} 中间内容 {bearer_token} 后缀内容",
        material_ids=["mat_ok", 5, True, None, ""],
    )

    # material_ids 在记录构造期即统一 str 并过滤 None/空串。
    rec = tracer.records()[0]
    assert rec.material_ids == ["mat_ok", "5", "True"]

    envelope = tracer.to_dict()
    blob = json.dumps(envelope, ensure_ascii=False)
    assert sk_secret not in blob
    assert "bearertoken0123456789abcdef" not in blob
    assert "***REDACTED***" in blob
    assert blob.count("***REDACTED***") == 2
    # 落盘 query 已擦洗且仍满足 500 截断约束。
    stored_query = envelope["records"][0]["query"]
    assert len(stored_query) <= 500
    assert "***REDACTED***" in stored_query


def test_seed_records_also_scrubbed_at_to_dict(tmp_path):
    # seed 进来的旧记录在 to_dict 落盘时同样经过擦洗（统一出口）。
    tracer = _new_tracer()
    sk_secret = "sk-" + "seedoldkey0123456789abcd"
    envelope = {"records": [{"call_id": "sc_seed_secret", "query": f"旧 {sk_secret}"}]}
    tracer.seed_from_dict(envelope)
    payload = tracer.to_dict()
    blob = json.dumps(payload, ensure_ascii=False)
    assert sk_secret not in blob
    assert "***REDACTED***" in blob


# ---- Phase 3 Step 2 / R1：scrub_secret_text 大小写不敏感变体 ---------------
# 计划 Step 2 action 1：SK-/Sk-/sK- 与 Bearer/BEARER/bearer 等混合大小写形态
# 均必须替换；合成串一律运行时拼接，测试源码不出现完整密钥形态（卫生扫描干净）。

def _phase3_r1_secret(prefix: str, char: str, count: int = 24) -> str:
    return prefix + char * count


def test_phase3_r1_scrub_uppercase_and_mixed_case_sk_prefixes():
    trace = _trace_mod()
    for prefix in ("SK-", "Sk-", "sK-"):
        secret = _phase3_r1_secret(prefix, "A")
        cleaned = trace.scrub_secret_text(f"token={secret};tail")
        assert secret not in cleaned
        assert "***REDACTED***" in cleaned
        # 密钥前后的普通文本保留，避免过度替换。
        assert "token=" in cleaned and ";tail" in cleaned


def test_phase3_r1_scrub_bearer_scheme_case_variants():
    trace = _trace_mod()
    for scheme in ("Bearer", "BEARER", "bearer", "BeArEr"):
        token = scheme + " " + "b" * 24
        cleaned = trace.scrub_secret_text(f"Authorization: {token}")
        assert token not in cleaned
        assert "b" * 24 not in cleaned
        assert "***REDACTED***" in cleaned


def test_phase3_r1_scrub_authorization_header_mixed_case():
    trace = _trace_mod()
    # 混合大小写 authorization 头 + 混合大小写 sk- 前缀，一行内两个密钥形态。
    sk_secret = _phase3_r1_secret("sK-", "z")
    bearer_token = "Bearer " + "c" * 24
    cleaned = trace.scrub_secret_text(f"authorization: {bearer_token} and {sk_secret}")
    assert "c" * 24 not in cleaned
    assert sk_secret not in cleaned
    assert cleaned.count("***REDACTED***") == 2


def test_phase3_r1_redacted_output_keeps_no_original_token_substring():
    trace = _trace_mod()
    sk_secret = _phase3_r1_secret("SK-", "Q", 28)
    bearer_token = "BEARER " + "T" * 28
    cleaned = trace.scrub_secret_text(f"{sk_secret} | {bearer_token}")
    # 脱敏后不得残留原 token 的足够长连续子串（首尾各取 12 字符）。
    assert sk_secret[:12] not in cleaned
    assert sk_secret[-12:] not in cleaned
    assert "Q" * 12 not in cleaned
    assert "T" * 12 not in cleaned


def test_phase3_r1_lowercase_baseline_and_normal_text_not_over_redacted():
    trace = _trace_mod()
    # Phase 2 既有小写形态继续被擦洗（不回归）。
    sk_lower = "sk-" + "test1234567890" + "abcdef"
    assert "***REDACTED***" in trace.scrub_secret_text(sk_lower)
    # 正常文本（短 sk- 样词、bear 市场等非 Bearer 方案词）不得被误伤。
    normal = "a normal query about SKU planning, bear market and sk-short note"
    assert trace.scrub_secret_text(normal) == normal


def test_tracer_record_dedups_call_id():
    """[Phase3 F2] 同一 call_id 重复写入幂等（sink+tracer 双路不产生重复记录）。"""
    tracer = _trace_mod().SearchCallTracer(task_id="t", plan_id="p")
    first = tracer.record(call_id="sc_dup_0001", query="q", outcome="success")
    again = tracer.record(call_id="sc_dup_0001", query="q", outcome="success")
    assert again is first
    assert [r.call_id for r in tracer.records()] == ["sc_dup_0001"]
    tracer.record(call_id="sc_dup_0002", query="q2")
    assert len(tracer.records()) == 2
