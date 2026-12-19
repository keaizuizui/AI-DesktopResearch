#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 3 Step 8：ResearchOrchestrator 编排核心 TDD。

覆盖计划 Step 8 action 1-4 与 §3.8：
- 调用矩阵：pano + B=2/R=3/G=3，layer 粒度 ⇒ 3 GPTR + 18 本地轮次；
  batch 粒度 ⇒ 6 GPTR 绑定唯一 pb_；none 粒度 ⇒ 0 GPTR、本地仍 18 轮；
- 外键贯穿：plan_id/ultra_plan_id/task_id/parent_substudy_id/substudy_id/
  layer/batch_id/gptr_task_id 经端口 ctx、sink 事件、内存 tracer 与 tmp_path
  store（ultra_depth_plan.json + layer_runs/lr_*.json + events JSONL 合并信封）；
- 层顺序 micro→meso→macro 与层间隔离（continue_isolated/fail_fast）；
- 熔断：max_gptr_runs、max_local_calls、连续 2 层失败、SpendGuard/deny port
  抛 SpendGateBlocked 且零网络；
- resume：skip_completed（崩溃后不重跑已完成层/不重复 GPTR）、rerun_failed、fresh；
- 确定性 call_id 幂等 + store seed 合并去重；层边界 cancel；
- stats/estimated_cost：缺失写 "not_recorded"，禁填 0；数值标 estimate-only。

硬约束：不 import 桌面 engine/search；无真实 socket；无 sleep；全部端口 fake。
"""

import ast
import asyncio
import json
import sys
from pathlib import Path

import pytest  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.observability.search_trace import SearchCallTracer  # noqa: E402
from shared.orchestration.failures import (  # noqa: E402
    FAIL_POLICY_CONTINUE_ISOLATED,
    FAIL_POLICY_FAIL_FAST,
    SpendGateBlocked,
    classify_error,
    normalize_fail_policy,
)
from shared.orchestration.gate import evaluate_ultra_gate  # noqa: E402
from shared.orchestration.model import (  # noqa: E402
    GRANULARITY_BATCH,
    GRANULARITY_LAYER,
    GRANULARITY_NONE,
)
from shared.orchestration.planner import compile_ultra_plan  # noqa: E402
from shared.orchestration.runner import (  # noqa: E402
    CancelToken,
    LayerGptrResult,
    LayerOrchestrator,
    OrchestratorResult,
    ResearchOrchestrator,
)
from shared.orchestration.store import JsonlLayerStore  # noqa: E402
from shared.planning.model import (  # noqa: E402
    DecompositionPlan,
    PlanBatch,
    PlanQuery,
)

UD = "ud_demo0001"
PLAN_ID = "plan_test0001"
TASK_ID = "demo-task"
SS = {
    "micro": "ss_micro_demo0001",
    "meso": "ss_meso_demo0001",
    "macro": "ss_macro_demo0001",
}
LAYER_ORDER = ["micro", "meso", "macro"]


# ---- 合成契约夹具（与 test_phase3_ultra_planner_matrix 同构；非真实 run） ----

def _q(prefix, n=3):
    return [PlanQuery(text=f"{prefix}-查询词-{i}", ordinal=i) for i in range(1, n + 1)]


def _decomp_plan(n_batches=2, rounds=3, gptr_iters=3):
    batches = []
    for i in range(n_batches):
        batches.append(PlanBatch(
            index=i + 1,
            title=f"【批次{i + 1}】测试层标题{i + 1}",
            layer=["macro", "meso", "micro"][i % 3],
            queries=_q(f"b{i + 1}", 3),
            batch_id=f"pb_{i + 1:04d}",
        ))
    return DecompositionPlan(
        plan_id=PLAN_ID, task_id=TASK_ID, batches=batches,
        local_query_rounds=rounds, gptr_iterations=gptr_iters,
        substudy_ids=["ss_main_01"],
    )


def _compile(granularity=GRANULARITY_LAYER, *, gate=None, ultra_plan_id=UD,
             resume_strategy="skip_completed", decomp=None):
    return compile_ultra_plan(
        decomp if decomp is not None else _decomp_plan(),
        ultra_plan_id=ultra_plan_id,
        granularity=granularity,
        gate=gate,
        resume_strategy=resume_strategy,
    )


def _run(coro):
    return asyncio.run(coro)


# ---- 受控合成异常（类名即分类线索；消息不进产物） ----

class SyntheticRateLimitError(RuntimeError):
    pass


class SyntheticAuthError(RuntimeError):
    pass


# ---- 依赖注入 fakes ---------------------------------------------------------

class FakeGptrPort:
    """记录每次 submit；可按层注入异常/固定 usage/cost；不发任何网络。"""

    def __init__(self, *, fail_layers=(), raise_exc=None, usage=None, cost=None,
                 session="gs_demo"):
        self.calls = []
        self.successes = []
        self._fail_layers = set(fail_layers)
        self._raise_exc = raise_exc
        self._usage = usage
        self._cost = cost
        self._session = session

    async def submit(self, layer_run, ctx):
        # 先留调用证据再决定抛错（失败尝试也可被断言）。
        self.calls.append({
            "substudy_id": layer_run.substudy_id,
            "layer": layer_run.layer,
            "batch_id": ctx.get("batch_id", ""),
            "ctx": dict(ctx),
            "query": layer_run.gptr_query,
        })
        if self._raise_exc is not None:
            raise self._raise_exc
        if layer_run.layer in self._fail_layers:
            raise SyntheticRateLimitError(f"injected failure: {layer_run.layer}")
        result = LayerGptrResult(
            report=f"# {layer_run.layer} report\n" + layer_run.gptr_query[:64],
            gptr_task_id=f"gt_{layer_run.layer}_demo0001",
            gptr_session_id=self._session,
            result_count=2,
            bytes_count=128,
            usage=dict(self._usage) if self._usage else None,
            estimated_cost=self._cost,
        )
        self.successes.append(result)
        return result


class FakeLocalPort:
    """每层一次批量 run(batches, rounds, ctx)；记录展开后的批/轮上下文。"""

    def __init__(self, *, fail_layers=(), on_after_call=None, payload_count=6):
        self.calls = []
        self._fail_layers = set(fail_layers)
        self._on_after_call = on_after_call
        self._payload_count = payload_count

    async def run(self, batches, rounds, ctx):
        self.calls.append({
            "batches": list(batches),
            "rounds": rounds,
            "ctx": dict(ctx),
            "batch_ids": [b.get("batch_id", "") for b in batches],
        })
        if self._on_after_call is not None:
            self._on_after_call(ctx)
        if ctx.get("layer") in self._fail_layers:
            raise SyntheticRateLimitError(f"injected local failure: {ctx.get('layer')}")
        return {"result_count": self._payload_count, "bytes": 64}


class ListSink:
    def __init__(self):
        self.events = []

    def record(self, event):
        self.events.append(dict(event))


class DenySpendGuard:
    def __init__(self, reason="synthetic deny"):
        self.calls = []
        self._reason = reason

    def authorize(self, ctx):
        self.calls.append(dict(ctx))
        raise SpendGateBlocked(self._reason)


def _orch(*, gptr=None, local=None, sink=None, tracer=None, store=None, guard=None,
          policy=FAIL_POLICY_CONTINUE_ISOLATED, resume="skip_completed",
          max_gptr=None, max_local=None, max_failures=2, token=None,
          is_cancelled=None):
    return ResearchOrchestrator(
        gptr_port=gptr if gptr is not None else FakeGptrPort(),
        local_port=local if local is not None else FakeLocalPort(),
        sink=sink, tracer=tracer, store=store, spend_guard=guard,
        fail_policy=policy, resume_strategy=resume,
        max_gptr_runs=max_gptr, max_local_calls=max_local,
        max_consecutive_layer_failures=max_failures,
        cancel_token=token, is_cancelled=is_cancelled,
    )


# ==== 1. 导出/别名 ===========================================================

def test_01_exports_and_layer_alias():
    assert ResearchOrchestrator is LayerOrchestrator
    assert issubclass(OrchestratorResult, object)
    assert CancelToken is not None
    assert callable(normalize_fail_policy)
    assert FAIL_POLICY_CONTINUE_ISOLATED == "continue_isolated"
    assert FAIL_POLICY_FAIL_FAST == "fail_fast"
    assert classify_error(SyntheticRateLimitError()) == "rate_limit"
    assert classify_error(None) == ""


# ==== 2. 层执行顺序 micro→meso→macro ========================================

def test_02_execution_order_micro_meso_macro():
    gptr, local = FakeGptrPort(), FakeLocalPort()
    result = _run(_orch(gptr=gptr, local=local).run_all(_compile()))
    assert isinstance(result, OrchestratorResult)
    assert [c["layer"] for c in gptr.calls] == LAYER_ORDER
    assert [c["ctx"]["layer"] for c in local.calls] == LAYER_ORDER
    assert [result.layer_statuses[SS[l]] for l in LAYER_ORDER] == [
        "completed", "completed", "completed"]


# ==== 3. 调用矩阵：layer 粒度 3 GPTR + 18 本地轮次 ============================

def test_03_layer_granularity_3_gptr_18_local_rounds():
    gptr, local = FakeGptrPort(), FakeLocalPort()
    result = _run(_orch(gptr=gptr, local=local).run_all(_compile(GRANULARITY_LAYER)))
    assert result.status == "completed"
    assert result.gptr_calls == 3
    assert len(gptr.calls) == 3
    # 每层一次批量 run，收到 B=2 批、R=3 轮。
    assert len(local.calls) == 3
    assert all(c["batch_ids"] == ["pb_0001", "pb_0002"] for c in local.calls)
    assert all(c["rounds"] == 3 for c in local.calls)
    assert result.local_rounds == 18
    assert sum(len(c["batch_ids"]) * c["rounds"] for c in local.calls) == 18
    assert result.local_port_calls == 3


# ==== 4. batch 粒度：6 GPTR 绑定唯一 (substudy, pb_) =========================

def test_04_batch_granularity_6_gptr_unique_pb():
    gptr, local = FakeGptrPort(), FakeLocalPort()
    result = _run(_orch(gptr=gptr, local=local).run_all(_compile(GRANULARITY_BATCH)))
    assert result.gptr_calls == 6
    pairs = [(c["substudy_id"], c["batch_id"]) for c in gptr.calls]
    assert len(pairs) == len(set(pairs)) == 6
    by_layer = {}
    for c in gptr.calls:
        by_layer.setdefault(c["layer"], []).append(c["batch_id"])
    assert by_layer == {
        "micro": ["pb_0001", "pb_0002"],
        "meso": ["pb_0001", "pb_0002"],
        "macro": ["pb_0001", "pb_0002"],
    }
    # 本地矩阵不随 GPTR 粒度变化：仍 3×(2×3)=18。
    assert result.local_rounds == 18
    assert len(local.calls) == 3


# ==== 5. none 粒度：0 GPTR，本地 18 轮不变 ===================================

def test_05_none_granularity_zero_gptr_but_local_18():
    gptr, local = FakeGptrPort(), FakeLocalPort()
    result = _run(_orch(gptr=gptr, local=local).run_all(_compile(GRANULARITY_NONE)))
    assert result.gptr_calls == 0
    assert gptr.calls == []
    assert result.local_rounds == 18
    assert len(local.calls) == 3
    assert result.status == "completed"


# ==== 6. 每层 GPTR query 非空、互不相同、含层标记 =============================

def test_06_gptr_queries_distinct_and_layer_marker():
    gptr = FakeGptrPort()
    _run(_orch(gptr=gptr, local=FakeLocalPort()).run_all(_compile()))
    queries = [c["query"] for c in gptr.calls]
    assert all(isinstance(q, str) and len(q) > 50 for q in queries)
    assert len(set(queries)) == 3
    for call in gptr.calls:
        assert call["layer"] in call["query"]
        assert ("微观" if call["layer"] == "micro" else
                "中观" if call["layer"] == "meso" else "宏观") in call["query"]


# ==== 7. 端口 ctx 全外键 =====================================================

def test_07_port_ctx_carries_full_foreign_keys():
    gptr, local = FakeGptrPort(), FakeLocalPort()
    _run(_orch(gptr=gptr, local=local).run_all(_compile()))
    required = ("task_id", "plan_id", "ultra_plan_id", "parent_substudy_id",
                "substudy_id", "layer", "template_role")
    for call in gptr.calls + [{"ctx": c["ctx"]} for c in local.calls]:
        ctx = call["ctx"]
        for key in required:
            assert ctx.get(key), (key, ctx)
        assert ctx["plan_id"] == PLAN_ID
        assert ctx["ultra_plan_id"] == UD
        assert ctx["task_id"] == TASK_ID
        assert ctx["parent_substudy_id"] == "ss_main_01"
        assert ctx["substudy_id"] == SS[ctx["layer"]]
    # GPTR layer 粒度 batch_id 为空串；本地批量调用携带批 id 列表。
    assert all(c["ctx"]["batch_id"] == "" for c in gptr.calls)
    for call in local.calls:
        assert call["ctx"]["phase"] == "local_batch"
        assert call["ctx"]["call_site"] == "execute_search_batches"
        assert call["batch_ids"] == ["pb_0001", "pb_0002"]


# ==== 8. sink 事件全外键 =====================================================

def test_08_sink_events_carry_full_foreign_keys():
    sink = ListSink()
    _run(_orch(sink=sink).run_all(_compile()))
    assert sink.events
    lifecycle = [e for e in sink.events if e.get("event", "").startswith("layer_")]
    call_events = [e for e in sink.events if "call_site" in e]
    assert len(lifecycle) >= 6  # 每层 started/completed
    assert len(call_events) >= 6  # 3 gptr + 3*2 本地批次
    for event in sink.events:
        assert event["plan_id"] == PLAN_ID
        assert event["ultra_plan_id"] == UD
        assert event["task_id"] == TASK_ID
        assert event["substudy_id"] in SS.values()
        assert event["layer"] in LAYER_ORDER


# ==== 9. 内存 tracer 记录外键与受控 call_site ================================

def test_09_tracer_records_carry_foreign_keys_and_sites():
    tracer = SearchCallTracer(task_id=TASK_ID, plan_id=PLAN_ID)
    _run(_orch(tracer=tracer).run_all(_compile()))
    records = tracer.records()
    assert records
    sites = {r.call_site for r in records}
    assert "gptr_main" in sites
    assert "execute_search_batches" in sites
    gptr_records = [r for r in records if r.call_site == "gptr_main"]
    local_records = [r for r in records if r.call_site == "execute_search_batches"]
    assert len(gptr_records) == 3
    assert len(local_records) == 6  # 每层 2 批一条
    for r in records:
        assert r.plan_id == PLAN_ID
        assert r.task_id == TASK_ID
        assert r.substudy_id in SS.values()
        assert r.call_id.startswith("sc_")
    for r in gptr_records:
        assert r.gptr_session_id == "gs_demo"
        assert r.outcome == "success"
    assert {r.batch_id for r in local_records} == {"pb_0001", "pb_0002"}


# ==== 10. tmp_path 三产物端到端 join =========================================

def test_10_tmp_store_artifacts_three_way_join(tmp_path):
    root = tmp_path / "artifacts"
    store = JsonlLayerStore(root, task_id=TASK_ID, plan_id=PLAN_ID)
    plan = _compile()
    result = _run(_orch(store=store).run_all(plan))
    store.flush()
    assert result.status == "completed"

    # 产物 1：ultra_depth_plan.json
    plan_path = root / "ultra_depth_plan.json"
    assert plan_path.exists()
    disk_plan = json.loads(plan_path.read_text(encoding="utf-8"))
    assert disk_plan["ultra_plan_id"] == UD
    assert disk_plan["plan_id"] == PLAN_ID
    assert disk_plan["status"] == "completed"
    assert [l["layer"] for l in disk_plan["layers"]] == ["macro", "meso", "micro"]

    # 产物 2：三个 layer_runs/lr_<ssid>.json 分片
    for layer in LAYER_ORDER:
        lp = root / "layer_runs" / f"lr_{SS[layer]}.json"
        assert lp.exists(), lp
        data = json.loads(lp.read_text(encoding="utf-8"))
        assert data["layer_run_id"] == SS[layer]
        assert data["substudy_id"] == SS[layer]
        assert data["status"] == "completed"
        assert data["gptr_task_id"] == f"gt_{layer}_demo0001"
        assert data["stats"]

    state = json.loads((root / "layer_runs" / "resume_state.json").read_text("utf-8"))
    assert set(state["layers"]) == set(SS.values())
    assert all(v["status"] == "completed" for v in state["layers"].values())

    # 产物 3：合并 search_calls 信封（events JSONL → 兼容信封）
    outcome = store.merge_search_calls(
        ultra_plan_id=plan.ultra_plan_id,
        layer_runs=[lr.to_dict() for lr in plan.layers],
        batch_mapping=[],
    )
    env = outcome.envelope
    assert env["schema"] == "search_calls.v1"
    assert env["plan_id"] == PLAN_ID
    assert env["ultra_plan_id"] == UD
    records = env["records"]
    assert env["record_count"] == len(records) == outcome.report.record_count
    assert records
    ids = [r["call_id"] for r in records]
    assert len(ids) == len(set(ids))  # call_id 唯一

    ssids_seen = {r["substudy_id"] for r in records}
    assert set(SS.values()).issubset(ssids_seen)
    for r in records:
        assert r["plan_id"] == PLAN_ID
        assert r["ultra_plan_id"] == UD
        assert r["substudy_id"] in SS.values()
        assert r["layer"] in LAYER_ORDER
    # 每个层分片都能 join 到至少一条事件。
    for layer in LAYER_ORDER:
        assert any(r["substudy_id"] == SS[layer] for r in records)
    # 本地批次事件带 pb_ 外键；GPTR 事件带服务端 id。
    local_rows = [r for r in records if r.get("call_site") == "execute_search_batches"]
    assert {r["batch_id"] for r in local_rows} == {"pb_0001", "pb_0002"}
    gptr_rows = [r for r in records if r.get("call_site") == "gptr_main"]
    assert {r["gptr_task_id"] for r in gptr_rows} == {
        f"gt_{l}_demo0001" for l in LAYER_ORDER}


# ==== 11. GPTR id/usage/cost 写回 LayerRunPlan ===============================

def test_11_gptr_ids_and_usage_written_to_layer():
    usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    gptr = FakeGptrPort(usage=usage, cost=0.0123)
    plan = _compile()
    result = _run(_orch(gptr=gptr).run_all(plan))
    for lr in plan.layers:
        assert lr.gptr_task_id == f"gt_{lr.layer}_demo0001"
        assert lr.gptr_session_id == "gs_demo"
        assert lr.stats["gptr_calls"] == 1
        assert lr.stats["usage"]["total_tokens"] == 15
        assert lr.stats["estimated_cost"] == pytest.approx(0.0123)
        assert lr.stats["cost_is_estimate"] is True
    assert result.totals["estimated_cost"] == pytest.approx(0.0369)


# ==== 12. continue_isolated：中层失败 → partial_success ======================

def test_12_continue_isolated_mid_failure_partial_success():
    gptr = FakeGptrPort(fail_layers={"meso"})
    local = FakeLocalPort()
    result = _run(_orch(gptr=gptr, local=local).run_all(_compile()))
    assert result.status == "partial_success"
    assert result.completed_count == 2
    assert result.failed_count == 1
    by = {lr.layer: lr for lr in result.plan.layers}
    assert by["micro"].status == "completed"
    assert by["macro"].status == "completed"
    assert by["meso"].status == "failed"
    assert by["meso"].error_type == "rate_limit"
    # meso GPTR 尝试发生（失败调用留证），但本地批次因层失败不执行。
    assert [c["layer"] for c in gptr.calls] == ["micro", "meso", "macro"]
    assert [c["ctx"]["layer"] for c in local.calls] == ["micro", "macro"]


# ==== 13. 全部层失败 → failed =================================================

def test_13_all_layers_fail_status_failed():
    gptr = FakeGptrPort(fail_layers=set(LAYER_ORDER))
    # 本用例只验证「三层全部失败→failed」聚合，显式关闭连续失败熔断；
    # 熔断（连续 2 层失败跳过后续层）由 test_16 以 max_failures=2 独立锁定。
    result = _run(_orch(gptr=gptr, local=FakeLocalPort(), max_failures=None)
                  .run_all(_compile()))
    assert result.status == "failed"
    assert result.failed_count == 3
    assert all(lr.status == "failed" for lr in result.plan.layers)
    assert all(lr.error_type == "rate_limit" for lr in result.plan.layers)


# ==== 14. fail_fast：首层失败后未启动层全部 skip ==============================

def test_14_fail_fast_skips_not_started_layers():
    gptr = FakeGptrPort(fail_layers={"micro"})
    local = FakeLocalPort()
    result = _run(_orch(
        gptr=gptr, local=local, policy=FAIL_POLICY_FAIL_FAST).run_all(_compile()))
    assert result.status == "failed"
    assert result.halt_reason == "fail_fast"
    by = {lr.layer: lr for lr in result.plan.layers}
    assert by["micro"].status == "failed"
    assert by["meso"].status == "skipped"
    assert by["macro"].status == "skipped"
    assert [c["layer"] for c in gptr.calls] == ["micro"]
    assert local.calls == []


# ==== 15. 层失败受控分类 + 一条 error 调用事件 ===============================

def test_15_layer_failure_emits_controlled_error_record():
    sink = ListSink()
    gptr = FakeGptrPort(fail_layers={"meso"})
    result = _run(_orch(gptr=gptr, sink=sink).run_all(_compile()))
    assert result.status == "partial_success"
    error_calls = [
        e for e in sink.events
        if e.get("call_site") == "gptr_main" and e.get("outcome") == "error"
    ]
    assert len(error_calls) == 1
    err = error_calls[0]
    assert err["layer"] == "meso"
    assert err["error_type"] == "rate_limit"
    assert err["substudy_id"] == SS["meso"]
    # 错误事件不得携带异常消息文本（只允许类型分类）。
    assert "injected failure" not in json.dumps(err, ensure_ascii=False)


# ==== 16. 连续 2 层失败触发熔断 ==============================================

def test_16_consecutive_two_failures_open_circuit():
    gptr = FakeGptrPort(fail_layers={"micro", "meso"})
    result = _run(_orch(gptr=gptr, max_failures=2).run_all(_compile()))
    assert result.circuit_open is True
    assert result.halt_reason == "consecutive_failures"
    by = {lr.layer: lr for lr in result.plan.layers}
    assert by["micro"].status == "failed"
    assert by["meso"].status == "failed"
    assert by["macro"].status == "skipped"
    assert len(gptr.calls) == 2  # macro 未启动


# ==== 17. max_gptr_runs 硬顶 → budget_skip 事件，本地矩阵仍执行 ===============

def test_17_max_gptr_runs_blocks_extra_calls():
    gptr, local = FakeGptrPort(), FakeLocalPort()
    sink = ListSink()
    result = _run(_orch(
        gptr=gptr, local=local, sink=sink, max_gptr=2).run_all(_compile()))
    assert result.gptr_calls == 2
    assert len(gptr.calls) == 2
    assert result.budget_blocks
    gptr_blocks = [b for b in result.budget_blocks if b["scope"] == "gptr"]
    assert len(gptr_blocks) >= 1
    blocked_layers = {b["layer"] for b in gptr_blocks}
    assert "macro" in blocked_layers
    # macro 的 GPTR 被预算跳过，但本地批次照常，层仍 completed。
    macro = next(lr for lr in result.plan.layers if lr.layer == "macro")
    assert macro.status == "completed"
    assert macro.stats.get("gptr_budget_blocked") is True
    assert len(local.calls) == 3
    budget_events = [e for e in sink.events if e.get("outcome") == "budget_skip"]
    assert any(e.get("call_site") == "gptr_main" for e in budget_events)


# ==== 18. max_local_calls 硬顶（按 B*R 逻辑轮次预扣） ========================

def test_18_max_local_calls_stops_local_rounds():
    gptr, local = FakeGptrPort(), FakeLocalPort()
    sink = ListSink()
    result = _run(_orch(
        gptr=gptr, local=local, sink=sink, max_local=6).run_all(_compile()))
    # 第一层成本 B*R=6 恰好放行；第二、三层预扣超限被阻止。
    assert len(local.calls) == 1
    assert result.local_rounds == 6
    assert [c["ctx"]["layer"] for c in local.calls] == ["micro"]
    local_blocks = [b for b in result.budget_blocks if b["scope"] == "local"]
    assert {b["layer"] for b in local_blocks} == {"meso", "macro"}
    # GPTR 不受本地预算影响。
    assert result.gptr_calls == 3
    assert result.status == "completed"
    assert any(e.get("call_site") == "execute_search_batches"
               and e.get("outcome") == "budget_skip" for e in sink.events)


# ==== 19. SpendGuard 拒绝：所有端口零调用 =====================================

def test_19_spend_guard_deny_blocks_all_ports():
    gptr, local = FakeGptrPort(), FakeLocalPort()
    guard = DenySpendGuard()
    result = _run(_orch(gptr=gptr, local=local, guard=guard).run_all(_compile()))
    assert result.spend_blocked is True
    assert result.status == "blocked"
    assert result.halt_reason == "spend_gate"
    assert gptr.calls == []
    assert local.calls == []
    assert len(guard.calls) == 1  # 仅第一层前询问一次即熔断
    assert guard.calls[0]["substudy_id"] == SS["micro"]
    by = {lr.layer: lr for lr in result.plan.layers}
    assert by["micro"].status == "failed"
    assert by["micro"].error_type == "SpendGateBlocked"
    assert by["meso"].status == "skipped"
    assert by["macro"].status == "skipped"


# ==== 20. deny 型 GPTR port 直接抛 SpendGateBlocked：保留已完成层 ============

def test_20_deny_gptr_port_raises_spend_block_preserves_completed():
    # micro 成功；meso 的 submit 抛 SpendGateBlocked（模拟生产 deny 绑定）。
    class _DenyOnMeso(FakeGptrPort):
        async def submit(self, layer_run, ctx):
            self.calls.append({"substudy_id": layer_run.substudy_id,
                               "layer": layer_run.layer, "batch_id": "",
                               "ctx": dict(ctx), "query": layer_run.gptr_query})
            if layer_run.layer == "meso":
                raise SpendGateBlocked("deny real gptr")
            return LayerGptrResult(gptr_task_id=f"gt_{layer_run.layer}",
                                   gptr_session_id="gs_demo")

    gptr = _DenyOnMeso()
    local = FakeLocalPort()
    result = _run(_orch(gptr=gptr, local=local).run_all(_compile()))
    assert result.spend_blocked is True
    assert result.status == "blocked"
    assert [c["layer"] for c in gptr.calls] == ["micro", "meso"]
    # micro 完整执行（含本地批次），成果保留；macro 不再启动。
    assert [c["ctx"]["layer"] for c in local.calls] == ["micro"]
    by = {lr.layer: lr for lr in result.plan.layers}
    assert by["micro"].status == "completed"
    assert by["meso"].status == "failed"
    assert by["meso"].error_type == "SpendGateBlocked"
    assert by["macro"].status == "skipped"


# ==== 21. gate 不可执行：零端口但仍写门控 plan ===============================

def test_21_gate_blocked_plan_runs_nothing_but_writes_plan(tmp_path):
    gate = evaluate_ultra_gate(mode="auto", target_pages=25)
    assert gate.enabled is False
    plan = _compile(gate=gate)
    assert plan.executable is False
    store = JsonlLayerStore(tmp_path / "artifacts", task_id=TASK_ID, plan_id=PLAN_ID)
    gptr, local = FakeGptrPort(), FakeLocalPort()
    result = _run(_orch(gptr=gptr, local=local, store=store).run_all(plan))
    assert result.status == "blocked"
    assert gptr.calls == [] and local.calls == []
    assert (tmp_path / "artifacts" / "ultra_depth_plan.json").exists()
    disk = json.loads(
        (tmp_path / "artifacts" / "ultra_depth_plan.json").read_text("utf-8"))
    assert disk["executable"] is False
    assert disk["status"] == "gate_blocked"


# ==== 22. resume：第 2 层后崩溃（cancel 模拟），skip_completed 只跑 macro ====

def test_22_resume_skip_completed_after_cancel_crash(tmp_path):
    store = JsonlLayerStore(tmp_path / "artifacts", task_id=TASK_ID, plan_id=PLAN_ID)
    token = CancelToken()

    def _cancel_after_meso(ctx):
        if ctx.get("layer") == "meso" and ctx.get("call_site") == "execute_search_batches":
            token.cancel()

    gptr1 = FakeGptrPort()
    local1 = FakeLocalPort(on_after_call=_cancel_after_meso)
    r1 = _run(_orch(gptr=gptr1, local=local1, store=store, token=token)
              .run_all(_compile()))
    assert r1.cancelled is True
    assert [c["layer"] for c in gptr1.calls] == ["micro", "meso"]
    assert r1.layer_statuses[SS["micro"]] == "completed"
    assert r1.layer_statuses[SS["meso"]] == "completed"
    assert r1.layer_statuses[SS["macro"]] == "skipped"

    # 新进程模拟：新 orchestrator/fake，同一 store 与稳定 ultra_plan_id。
    gptr2, local2 = FakeGptrPort(), FakeLocalPort()
    r2 = _run(_orch(gptr=gptr2, local=local2, store=store, resume="skip_completed")
              .run_all(_compile()))
    assert r2.decisions[SS["micro"]] == "skip"
    assert r2.decisions[SS["meso"]] == "skip"
    assert r2.decisions[SS["macro"]] == "rerun"
    assert [c["layer"] for c in gptr2.calls] == ["macro"]
    assert [c["ctx"]["layer"] for c in local2.calls] == ["macro"]
    # 不重复 GPTR 花费：第二次仅 macro 的 1 次。
    assert r2.gptr_calls == 1
    assert all(r2.layer_statuses[SS[l]] == "completed" for l in LAYER_ORDER)
    assert r2.status == "completed"


# ==== 23. resume：rerun_failed 仅重跑失败层 ==================================

def test_23_resume_rerun_failed_only_failed_layer(tmp_path):
    store = JsonlLayerStore(tmp_path / "artifacts", task_id=TASK_ID, plan_id=PLAN_ID)
    gptr1 = FakeGptrPort(fail_layers={"meso"})
    r1 = _run(_orch(gptr=gptr1, store=store).run_all(_compile()))
    assert r1.status == "partial_success"

    gptr2, local2 = FakeGptrPort(), FakeLocalPort()
    r2 = _run(_orch(gptr=gptr2, local=local2, store=store, resume="rerun_failed")
              .run_all(_compile(resume_strategy="rerun_failed")))
    assert r2.decisions[SS["micro"]] == "skip"
    assert r2.decisions[SS["meso"]] == "rerun"
    assert r2.decisions[SS["macro"]] == "skip"
    assert [c["layer"] for c in gptr2.calls] == ["meso"]
    assert [c["ctx"]["layer"] for c in local2.calls] == ["meso"]
    assert r2.status == "completed"
    meso = next(lr for lr in r2.plan.layers if lr.layer == "meso")
    assert meso.status == "completed"
    assert meso.error_type is None


# ==== 24. resume：fresh 全部重跑 =============================================

def test_24_resume_fresh_reruns_all_layers(tmp_path):
    store = JsonlLayerStore(tmp_path / "artifacts", task_id=TASK_ID, plan_id=PLAN_ID)
    _run(_orch(store=store).run_all(_compile()))
    gptr2, local2 = FakeGptrPort(), FakeLocalPort()
    r2 = _run(_orch(gptr=gptr2, local=local2, store=store, resume="fresh")
              .run_all(_compile(resume_strategy="fresh")))
    assert all(d == "rerun" for d in r2.decisions.values())
    assert len(gptr2.calls) == 3
    assert len(local2.calls) == 3


# ==== 25. 确定性 call_id 跨运行稳定 ==========================================

def test_25_deterministic_call_ids_stable_across_runs():
    sink1, sink2 = ListSink(), ListSink()
    _run(_orch(sink=sink1).run_all(_compile()))
    _run(_orch(sink=sink2).run_all(_compile()))
    ids1 = [e["call_id"] for e in sink1.events if e.get("call_site")]
    ids2 = [e["call_id"] for e in sink2.events if e.get("call_site")]
    assert ids1 and ids1 == ids2
    assert all(cid.startswith("sc_") for cid in ids1)
    # 不同类型事件 id 不碰撞。
    assert len(set(ids1)) == len(ids1)


# ==== 26. 同 call_id 重放 + seed 合并端到端去重 ==============================

def test_26_replay_seed_merge_dedup_end_to_end(tmp_path):
    root_a = tmp_path / "a"
    store_a = JsonlLayerStore(root_a, task_id=TASK_ID, plan_id=PLAN_ID)
    plan_a = _compile()
    _run(_orch(store=store_a).run_all(plan_a))
    store_a.flush()
    out_a = store_a.merge_search_calls(ultra_plan_id=UD)
    count_a = out_a.report.record_count
    assert count_a > 0
    seed_path = root_a / "merged_search_calls.json"
    seed_path.write_text(
        json.dumps(out_a.envelope, ensure_ascii=False), encoding="utf-8")

    # 新 store 以 A 的信封为 seed，再跑同 ultra_plan_id（产生同 call_id 事件）。
    root_b = tmp_path / "b"
    store_b = JsonlLayerStore(root_b, task_id=TASK_ID, plan_id=PLAN_ID)
    plan_b = _compile()
    _run(_orch(store=store_b).run_all(plan_b))
    store_b.flush()
    out_b = store_b.merge_search_calls(
        seed_paths=[seed_path], ultra_plan_id=UD,
        layer_runs=[lr.to_dict() for lr in plan_b.layers])
    # 同一批确定性 call_id：seed 与新 JSONL 不产生重复行。
    assert out_b.report.record_count == count_a
    ids = [r["call_id"] for r in out_b.envelope["records"]]
    assert len(ids) == len(set(ids))


# ==== 27. cancel token 层边界（预置取消） =====================================

def test_27_cancel_token_stops_at_boundary():
    token = CancelToken()
    token.cancel()
    gptr, local = FakeGptrPort(), FakeLocalPort()
    result = _run(_orch(gptr=gptr, local=local, token=token).run_all(_compile()))
    assert result.cancelled is True
    assert result.status == "cancelled"
    assert gptr.calls == [] and local.calls == []
    assert all(s == "skipped" for s in result.layer_statuses.values())


# ==== 28. is_cancelled 回调形态 ==============================================

def test_28_cancel_callback_form_supported():
    gptr, local = FakeGptrPort(), FakeLocalPort()
    result = _run(_orch(gptr=gptr, local=local, is_cancelled=lambda: True)
                  .run_all(_compile()))
    assert result.cancelled is True
    assert result.status == "cancelled"
    assert gptr.calls == []


# ==== 29. 缺失 cost/usage 写 not_recorded，禁止填 0 ==========================

def test_29_missing_cost_is_not_recorded_not_zero():
    plan = _compile()
    result = _run(_orch(gptr=FakeGptrPort(usage=None, cost=None)).run_all(plan))
    for lr in plan.layers:
        assert lr.stats["estimated_cost"] == "not_recorded"
        assert lr.stats["usage"] == "not_recorded"
    assert result.totals["estimated_cost"] == "not_recorded"
    assert result.totals["cost_basis"] == "not_recorded"
    # 明确不得用 0 冒充缺失。
    assert result.totals["estimated_cost"] != 0


# ==== 30. 数值 cost 标记 estimate-only 并汇总 =================================

def test_30_numeric_cost_marked_estimate_only():
    plan = _compile()
    result = _run(_orch(
        gptr=FakeGptrPort(usage={"total_tokens": 9}, cost=0.01)).run_all(plan))
    assert result.totals["estimated_cost"] == pytest.approx(0.03)
    assert result.totals["cost_basis"] == "estimate_only_not_bill"
    for lr in plan.layers:
        assert lr.stats["cost_is_estimate"] is True
        assert "not_recorded" not in str(lr.stats["estimated_cost"])


# ==== 31. sink 异常被隔离，不影响编排 =========================================

def test_31_sink_exception_does_not_break_run():
    class _BoomSink:
        def record(self, event):
            raise RuntimeError("sink unavailable")

    result = _run(_orch(sink=_BoomSink()).run_all(_compile()))
    assert result.status == "completed"
    assert result.gptr_calls == 3


# ==== 32. fail policy 归一 ====================================================

def test_32_normalize_fail_policy():
    assert normalize_fail_policy("fail_fast") == "fail_fast"
    assert normalize_fail_policy("continue_isolated") == "continue_isolated"
    assert normalize_fail_policy("bogus") == "continue_isolated"
    assert normalize_fail_policy(None) == "continue_isolated"
    assert normalize_fail_policy(123) == "continue_isolated"
    # classify 对未知异常安全兜底。
    assert classify_error(RuntimeError("plain")) == "unknown"
    assert classify_error(SyntheticAuthError()) == "auth"


# ==== 33. 测试模块静态自检：无真实网络/睡眠调用 ================================

def test_33_test_module_ast_has_no_network_or_sleep():
    source = Path(__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    forbidden = {"requests", "httpx", "socket", "urllib", "aiohttp", "http"}
    assert not (imported & forbidden), imported & forbidden
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            # 禁止 time.sleep / asyncio.sleep（测试不得真实等待）。
            if isinstance(func, ast.Attribute) and func.attr == "sleep":
                raise AssertionError("sleep call forbidden in orchestrator tests")


# ==== [Phase3 Step14 修复轮 F2/F6] 回归测试 =================================

def test_zero_layer_plan_is_not_completed():
    """F6: 可执行但零层的计划不得被 runner 判为 completed。"""
    from shared.orchestration.model import UltraDepthPlan
    plan = UltraDepthPlan(
        ultra_plan_id="ud_zero0001", plan_id="plan_zero0001",
        task_id=TASK_ID, template="pano_three_layer",
        layers=[], executable=True, status="compiled")
    orch = ResearchOrchestrator()
    res = _run(orch.run_all(plan))
    assert res.status == "failed"
    assert res.halt_reason == "no_layers"
    assert res.completed_count == 0


def test_sink_and_tracer_do_not_duplicate_call_ids(tmp_path):
    """F2: 同时传 sink 与 tracer 时同一 call_id 不得重复写入。"""
    tracer = SearchCallTracer(task_id=TASK_ID, plan_id=PLAN_ID)
    plan = _compile(gate=evaluate_ultra_gate(mode="on", target_pages=40))
    orch = ResearchOrchestrator(
        gptr_port=FakeGptrPort(), local_port=FakeLocalPort(),
        sink=ListSink(), tracer=tracer,
        store=JsonlLayerStore(str(tmp_path), task_id=TASK_ID, plan_id=PLAN_ID),
        max_consecutive_layer_failures=None,
    )
    _run(orch.run_all(plan))
    ids = [r.call_id for r in tracer.records()]
    assert ids
    assert len(ids) == len(set(ids))
