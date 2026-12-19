# -*- coding: utf-8 -*-
"""Phase 3 Step 8：三层超深度研究编排核心（全依赖注入、离线可测）。

ResearchOrchestrator 按 micro → meso → macro 执行序驱动三层子研究（plan.layers
本身保持 macro/meso/micro 展示序，不重排）。每层依次：

1. 层边界取消检查（CancelToken / is_cancelled 回调）；
2. resume 决策（skip_completed / rerun_failed / fresh，决策来自 LayerStore）；
3. SpendGuard 逐层授权（拒绝抛 :class:`SpendGateBlocked` → 全局 blocked 熔断）；
4. GPTR 子研究端口（layer 粒度每层 1 次；batch 粒度每批 1 次；none 不调），
   受 ``max_gptr_runs`` 硬顶约束（超顶记 budget_skip，不算层失败）；
5. 本地批量端口每层 1 次 ``run(batches, rounds, ctx)``，受 ``max_local_calls``
   逻辑轮次（B*R）预扣硬顶约束；
6. 成功写回 LayerRunPlan（gptr 身份/usage/费用 stats）、发 sink 事件、内存
   tracer 记录与 LayerStore 分片；失败按受控分类隔离并应用失败/熔断策略。

硬约束（计划 §3.8、Step 8 action）：
- 本模块只依赖标准库、``shared.observability.search_trace`` 与同包模块，
  不 import 桌面 ``调研工具``（桌面端口在 Step 10 适配并注入）；
- 所有事件（含 lifecycle）的 ``call_id`` 由稳定身份经 sha1 派生，不含时间/
  uuid/随机，保证跨 run 重放与 store seed 合并按 call_id 幂等去重；
- 错误事件只放 ``classify_error`` 的类别名，绝不放 ``str(exc)``（防消息泄密）；
- 缺失费用/usage 写字符串 ``not_recorded``，禁止用 0 冒充。
"""

from __future__ import annotations

import dataclasses
import hashlib
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Protocol, runtime_checkable

from shared.observability.search_trace import SearchCallRecord, SearchCallTracer

from .failures import (
    DEFAULT_FAIL_POLICY,
    FAIL_POLICY_CONTINUE_ISOLATED,
    FAIL_POLICY_FAIL_FAST,
    SpendGateBlocked,
    classify_error,
    normalize_fail_policy,
)
from .model import (
    GRANULARITY_BATCH,
    GRANULARITY_LAYER,
    GRANULARITY_NONE,
    LAYER_EXECUTION_ORDER,
    LAYER_STATUS_COMPLETED,
    LAYER_STATUS_FAILED,
    LAYER_STATUS_RUNNING,
    LAYER_STATUS_SKIPPED,
)

__all__ = [
    "CancelToken",
    "LayerGptrResult",
    "OrchestratorResult",
    "ResearchOrchestrator",
    "LayerOrchestrator",
    "GptrSubResearchPort",
    "LocalBatchPort",
    "TraceSinkPort",
    "LayerStorePort",
    "SpendGuardPort",
]


# ---- 端口协议（鸭子类型；测试用 fake，Step 10 提供桌面适配器） --------------

@runtime_checkable
class GptrSubResearchPort(Protocol):
    """GPTR 子研究端口：每层/每批一次 submit，返回 LayerGptrResult。"""

    async def submit(self, layer_run: Any, ctx: Dict[str, Any]) -> "LayerGptrResult":
        ...


@runtime_checkable
class LocalBatchPort(Protocol):
    """本地批次矩阵端口：每层一次 run，收到该层完整 B 批与 R 轮数。"""

    async def run(
        self, batches: List[Dict[str, Any]], rounds: int, ctx: Dict[str, Any]
    ) -> Any:
        ...


@runtime_checkable
class TraceSinkPort(Protocol):
    """完整事件 sink（负载允许 SearchCallRecord 字段之外的加法键）。"""

    def record(self, event: Dict[str, Any]) -> None:
        ...


@runtime_checkable
class LayerStorePort(Protocol):
    """层分片/事件/计划持久化端口（Step 6 JsonlLayerStore 实现）。"""

    def write_plan(self, plan: Any) -> Any:
        ...

    def write_layer(self, layer: Dict[str, Any]) -> Any:
        ...

    def append_event(self, substudy_id: str, record: Dict[str, Any]) -> None:
        ...


@runtime_checkable
class SpendGuardPort(Protocol):
    """逐层花费授权；不通过时抛 SpendGateBlocked（自身零网络）。"""

    def authorize(self, ctx: Dict[str, Any]) -> None:
        ...


# ---- 取消令牌 ---------------------------------------------------------------

class CancelToken:
    """编排器自带的协作式取消令牌（层边界检查；线程/协程内仅布尔翻转）。"""

    def __init__(self) -> None:
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def is_cancelled(self) -> bool:
        return self._cancelled


# ---- 端口返回与编排结果 ------------------------------------------------------

@dataclass
class LayerGptrResult:
    """GPTR 端口一次子研究的受控结果（全部带默认，fake 可用关键字构造）。"""

    report: str = ""
    gptr_task_id: str = ""
    gptr_session_id: str = ""
    result_count: int = 0
    bytes_count: int = 0
    usage: Optional[Dict[str, Any]] = None
    estimated_cost: Any = None


@dataclass
class OrchestratorResult:
    """一次 run_all 的汇总终态（全部字段带默认）。"""

    status: str = "pending"
    plan: Any = None
    layer_statuses: Dict[str, str] = field(default_factory=dict)
    decisions: Dict[str, str] = field(default_factory=dict)

    gptr_calls: int = 0
    local_port_calls: int = 0
    local_rounds: int = 0

    completed_count: int = 0
    failed_count: int = 0
    skipped_count: int = 0
    consecutive_failures: int = 0

    budget_blocks: List[Dict[str, Any]] = field(default_factory=list)

    spend_blocked: bool = False
    spend_reason: str = ""
    circuit_open: bool = False
    cancelled: bool = False
    halt_reason: str = ""

    totals: Dict[str, Any] = field(default_factory=dict)


# ---- 编排器 -----------------------------------------------------------------

class ResearchOrchestrator:
    """依赖注入的三层编排内核；不做任何真实网络/睡眠/桌面 IO。"""

    def __init__(
        self,
        *,
        gptr_port: Optional[GptrSubResearchPort] = None,
        local_port: Optional[LocalBatchPort] = None,
        sink: Optional[TraceSinkPort] = None,
        tracer: Optional[SearchCallTracer] = None,
        store: Optional[LayerStorePort] = None,
        spend_guard: Optional[SpendGuardPort] = None,
        fail_policy: str = DEFAULT_FAIL_POLICY,
        resume_strategy: str = "skip_completed",
        max_gptr_runs: Optional[int] = None,
        max_local_calls: Optional[int] = None,
        max_consecutive_layer_failures: Optional[int] = 2,
        cancel_token: Optional[CancelToken] = None,
        is_cancelled: Optional[Callable[[], bool]] = None,
    ) -> None:
        self.gptr_port = gptr_port
        self.local_port = local_port
        self.sink = sink
        self.tracer = tracer
        self.store = store
        self.spend_guard = spend_guard
        self.fail_policy = normalize_fail_policy(fail_policy)
        self.resume_strategy = resume_strategy
        self.max_gptr_runs = max_gptr_runs
        self.max_local_calls = max_local_calls
        # None/0/非法值表示不启用连续失败熔断；正整数为阈值（连续达阈即停后续层）。
        self.max_consecutive_layer_failures = max_consecutive_layer_failures
        self.cancel_token = cancel_token
        self.is_cancelled_cb = is_cancelled

    # ---- 确定性 id 与基础事件 ---------------------------------------------

    @staticmethod
    def _stable_call_id(
        ultra_plan_id: str,
        substudy_id: str,
        layer: str,
        kind: str,
        target: str = "",
        outcome: str = "",
    ) -> str:
        raw = "|".join([
            str(ultra_plan_id or ""), str(substudy_id or ""), str(layer or ""),
            str(kind or ""), str(target or ""), str(outcome or ""),
        ])
        return "sc_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()

    def _cid(self, plan: Any, lr: Any, kind: str, target: str = "",
             outcome: str = "") -> str:
        return self._stable_call_id(
            getattr(plan, "ultra_plan_id", ""), lr.substudy_id, lr.layer,
            kind, target, outcome)

    @staticmethod
    def _base_event(plan: Any, lr: Any) -> Dict[str, Any]:
        # test_08 强断言：sink 中每条事件都必须带齐五个外键。
        return {
            "plan_id": plan.plan_id,
            "ultra_plan_id": plan.ultra_plan_id,
            "task_id": plan.task_id,
            "substudy_id": lr.substudy_id,
            "layer": lr.layer,
        }

    def _emit(self, plan: Any, lr: Any, event: Dict[str, Any]) -> Dict[str, Any]:
        full = self._base_event(plan, lr)
        full.update(event)
        if self.sink is not None:
            try:
                self.sink.record(full)
            except Exception:
                # sink 故障必须被隔离（test_31），不影响编排与 store 落盘。
                pass
        if self.store is not None:
            try:
                self.store.append_event(lr.substudy_id, full)
            except Exception:
                pass
        return full

    def _trace(self, **fields: Any) -> Any:
        if self.tracer is None:
            return None
        allowed = {f.name for f in dataclasses.fields(SearchCallRecord)}
        payload = {k: v for k, v in fields.items() if k in allowed}
        try:
            return self.tracer.record(**payload)
        except Exception:
            return None

    def _safe_write_plan(self, plan: Any) -> None:
        if self.store is None:
            return
        try:
            self.store.write_plan(plan)
        except Exception:
            pass

    def _write_layer(self, lr: Any) -> None:
        if self.store is None:
            return
        try:
            data = {"layer_run_id": lr.substudy_id}
            data.update(lr.to_dict())
            self.store.write_layer(data)
        except Exception:
            pass

    # ---- 取消/决策 ---------------------------------------------------------

    def _is_cancelled(self) -> bool:
        if self.cancel_token is not None:
            try:
                if self.cancel_token.is_cancelled():
                    return True
            except Exception:
                pass
        if callable(self.is_cancelled_cb):
            try:
                if self.is_cancelled_cb():
                    return True
            except Exception:
                pass
        return False

    def _decisions(self, plan: Any) -> Dict[str, str]:
        ssids = [lr.substudy_id for lr in plan.layers]
        if self.store is not None:
            try:
                return dict(self.store.resume_decisions(ssids, self.resume_strategy))
            except Exception:
                pass
        return {ssid: "rerun" for ssid in ssids}

    @staticmethod
    def _base_ctx(plan: Any, lr: Any) -> Dict[str, Any]:
        return {
            "task_id": plan.task_id,
            "plan_id": plan.plan_id,
            "ultra_plan_id": plan.ultra_plan_id,
            "parent_substudy_id": plan.parent_substudy_id,
            "substudy_id": lr.substudy_id,
            "layer": lr.layer,
            "template_role": lr.template_role,
            "batch_id": "",
        }

    # ---- 主入口 ------------------------------------------------------------

    async def run_all(self, plan: Any) -> OrchestratorResult:
        result = OrchestratorResult(plan=plan)
        if self.tracer is None:
            self.tracer = SearchCallTracer(
                task_id=getattr(plan, "task_id", ""),
                plan_id=getattr(plan, "plan_id", ""))

        # 任何分支（含 gate_blocked）都先留一份计划盘（test_21）。
        self._safe_write_plan(plan)

        # 软门/不可执行：零端口调用，直接 blocked；不得覆写 plan.status
        # （磁盘必须保留 planner 写入的 gate_blocked，test_21）。
        if getattr(plan, "status", "") == "gate_blocked" or not getattr(
                plan, "executable", True):
            result.status = "blocked"
            result.halt_reason = "gate_blocked"
            for lr in plan.layers:
                result.layer_statuses[lr.substudy_id] = getattr(
                    lr, "status", "planned")
            return result

        decisions = self._decisions(plan)
        result.decisions = dict(decisions)

        by_layer = {lr.layer: lr for lr in plan.layers}
        ordered = [by_layer[key] for key in LAYER_EXECUTION_ORDER if key in by_layer]
        known_ids = {id(lr) for lr in ordered}
        ordered.extend(lr for lr in plan.layers if id(lr) not in known_ids)

        # [Phase3 F6 修复] 零层计划不得被判为 completed（防御空计划静默接管）。
        if not ordered:
            result.status = "failed"
            result.halt_reason = "no_layers"
            plan.status = result.status
            self._safe_write_plan(plan)
            return result

        # 预置取消（test_27/28）：零端口，全部 skipped。
        if self._is_cancelled():
            self._skip_layers(plan, ordered, result)
            result.cancelled = True
            result.status = "cancelled"
            result.halt_reason = "cancelled"
            plan.status = result.status
            self._safe_write_plan(plan)
            return result

        for index, lr in enumerate(ordered):
            ssid = lr.substudy_id

            # 层边界取消：上一层（含其本地回调里的 cancel）完成后，在这里生效
            # （test_22：meso 本地调用回调取消 → meso 仍 completed，macro skipped）。
            if self._is_cancelled():
                self._skip_layers(plan, ordered[index:], result)
                result.cancelled = True
                result.status = "cancelled"
                result.halt_reason = "cancelled"
                break

            decision = decisions.get(ssid, "rerun")
            if decision == "skip":
                # resume skip 只可能来自磁盘 completed 层（store 决策契约）。
                # decisions 记录 "skip" 决策；layer_statuses 与内存层状态对齐
                # 恢复后的 completed 终态（test_22 第二次 run 三层均 completed），
                # 不重跑任何端口，也不计运行时 skipped_count。
                result.layer_statuses[ssid] = LAYER_STATUS_COMPLETED
                lr.status = LAYER_STATUS_COMPLETED
                result.completed_count += 1
                continue

            outcome = await self._run_layer(plan, lr, result)
            if outcome == "completed":
                continue

            # ---- 层失败后的全局策略 ----------------------------------------
            if result.spend_blocked:
                result.halt_reason = "spend_gate"
                result.status = "blocked"
                self._skip_layers(plan, ordered[index + 1:], result)
                break

            if self.fail_policy == FAIL_POLICY_FAIL_FAST:
                result.halt_reason = FAIL_POLICY_FAIL_FAST
                result.status = "failed"
                self._skip_layers(plan, ordered[index + 1:], result)
                break

            threshold = self.max_consecutive_layer_failures
            if (isinstance(threshold, int) and not isinstance(threshold, bool)
                    and threshold > 0
                    and result.consecutive_failures >= threshold):
                result.circuit_open = True
                result.halt_reason = "consecutive_failures"
                result.status = "failed"
                self._skip_layers(plan, ordered[index + 1:], result)
                break
        else:
            # 全部层自然结束（未被熔断/取消打断）时按计数汇总终态。
            if result.failed_count == 0:
                result.status = "completed"
            elif result.completed_count > 0:
                result.status = "partial_success"
            else:
                result.status = "failed"

        # 费用汇总（缺失全程无任何数值才写 not_recorded；禁止 0 填缺）。
        if result.totals.get("_cost_seen"):
            total_cost = result.totals.get("_cost_sum", 0.0)
            result.totals["estimated_cost"] = total_cost
            result.totals["cost_basis"] = "estimate_only_not_bill"
        else:
            result.totals["estimated_cost"] = "not_recorded"
            result.totals["cost_basis"] = "not_recorded"
        result.totals.pop("_cost_seen", None)
        result.totals.pop("_cost_sum", None)

        plan.status = result.status
        self._safe_write_plan(plan)
        return result

    # ---- 跳过层统一处理 -----------------------------------------------------

    def _skip_layers(self, plan: Any, layers: List[Any],
                     result: OrchestratorResult) -> None:
        for lr in layers:
            ssid = lr.substudy_id
            if result.layer_statuses.get(ssid) in ("completed", "failed"):
                continue
            lr.status = LAYER_STATUS_SKIPPED
            result.layer_statuses[ssid] = "skipped"
            result.skipped_count += 1
            self._emit(plan, lr, {
                "event": "layer_skipped",
                "outcome": "skipped",
                "call_id": self._cid(plan, lr, "lifecycle", "skipped"),
            })
            self._write_layer(lr)

    # ---- 单层执行 ----------------------------------------------------------

    async def _run_layer(self, plan: Any, lr: Any,
                         result: OrchestratorResult) -> str:
        """执行一层；返回 ``completed`` 或 ``failed``（失败计数已更新）。"""
        ssid = lr.substudy_id
        lr.status = LAYER_STATUS_RUNNING
        self._emit(plan, lr, {
            "event": "layer_started",
            "outcome": "started",
            "call_id": self._cid(plan, lr, "lifecycle", "started"),
        })

        ctx = self._base_ctx(plan, lr)

        # 1) 逐层花费授权（test_19：首层前拒绝一次即熔断，零端口调用）。
        if self.spend_guard is not None:
            try:
                self.spend_guard.authorize(dict(ctx))
            except SpendGateBlocked as exc:
                self._fail_layer(plan, lr, result, exc, spend=True)
                return "failed"
            except Exception as exc:  # noqa: BLE001 - 守卫异常按受控失败隔离
                self._fail_layer(plan, lr, result, exc)
                return "failed"

        # 2) GPTR 阶段（none 粒度整段跳过；预算硬顶按目标计数）。
        matrix = lr.matrix
        granularity = getattr(matrix, "granularity", GRANULARITY_LAYER) or GRANULARITY_LAYER
        if granularity != GRANULARITY_NONE:
            if granularity == GRANULARITY_BATCH and matrix is not None:
                targets = [
                    (str(b.get("batch_id", "")) if isinstance(b, dict) else "", b)
                    for b in (matrix.batches or [])
                ]
            else:
                targets = [("", None)]

            for batch_id, _batch in targets:
                if (self.max_gptr_runs is not None
                        and result.gptr_calls >= self.max_gptr_runs):
                    lr.stats["gptr_budget_blocked"] = True
                    result.budget_blocks.append({"scope": "gptr", "layer": lr.layer})
                    self._emit(plan, lr, {
                        "event": "gptr_budget_skip",
                        "call_site": "gptr_main",
                        "phase": "gptr_layer",
                        "outcome": "budget_skip",
                        "batch_id": batch_id,
                        "call_id": self._cid(
                            plan, lr, "gptr_main", batch_id or "-", "budget_skip"),
                    })
                    continue

                gctx = dict(ctx)
                gctx["batch_id"] = batch_id
                try:
                    gr = await self.gptr_port.submit(lr, gctx)
                except SpendGateBlocked as exc:
                    self._emit_gptr_error(plan, lr, batch_id, "SpendGateBlocked")
                    self._fail_layer(plan, lr, result, exc, spend=True)
                    return "failed"
                except Exception as exc:  # noqa: BLE001 - 受控分类，不传播消息
                    category = classify_error(exc) or "unknown"
                    self._emit_gptr_error(plan, lr, batch_id, category)
                    self._fail_layer(plan, lr, result, exc, category=category)
                    return "failed"

                result.gptr_calls += 1
                self._apply_gptr_success(plan, lr, result, gr, batch_id)

        # 3) 本地批量阶段（整层一次端口调用；B*R 逻辑轮次预扣硬顶）。
        batches = list(matrix.batches or []) if matrix is not None else []
        rounds = int(getattr(matrix, "local_query_rounds", 0) or 0)
        cost = len(batches) * rounds
        if self.max_local_calls is not None and result.local_rounds + cost > self.max_local_calls:
            lr.stats["local_budget_blocked"] = True
            result.budget_blocks.append({"scope": "local", "layer": lr.layer})
            self._emit(plan, lr, {
                "event": "local_budget_skip",
                "call_site": "execute_search_batches",
                "phase": "local_batch",
                "outcome": "budget_skip",
                "call_id": self._cid(plan, lr, "local_batch", "layer", "budget_skip"),
            })
        else:
            local_ctx = dict(ctx)
            local_ctx["call_site"] = "execute_search_batches"
            local_ctx["phase"] = "local_batch"
            try:
                local_result = await self.local_port.run(batches, rounds, local_ctx)
            except Exception as exc:  # noqa: BLE001 - 本地批次失败同样隔离
                category = classify_error(exc) or "unknown"
                self._emit(plan, lr, {
                    "event": "local_call_error",
                    "call_site": "execute_search_batches",
                    "phase": "local_batch",
                    "outcome": "error",
                    "error_type": category,
                    "call_id": self._cid(
                        plan, lr, "local_batch", "layer", f"error:{category}"),
                })
                self._trace(
                    call_id=self._cid(
                        plan, lr, "local_batch", "layer", f"error:{category}"),
                    task_id=plan.task_id, plan_id=plan.plan_id,
                    substudy_id=ssid, call_site="execute_search_batches",
                    phase="local_batch", outcome="error", error_type=category)
                self._fail_layer(plan, lr, result, exc, category=category)
                return "failed"

            result.local_port_calls += 1
            result.local_rounds += cost
            self._emit_local_batch_records(
                plan, lr, batches, rounds, local_result)

        # 4) 层成功终态。
        lr.status = LAYER_STATUS_COMPLETED
        lr.error_type = None
        result.layer_statuses[ssid] = "completed"
        result.completed_count += 1
        result.consecutive_failures = 0

        # stats 保证非空且费用/usage 缺失显式 not_recorded（test_29）。
        lr.stats.setdefault("gptr_calls", 0)
        lr.stats.setdefault("local_batch_count", len(batches))
        lr.stats.setdefault("local_rounds", rounds)
        if "usage" not in lr.stats:
            lr.stats["usage"] = "not_recorded"
        if "estimated_cost" not in lr.stats:
            lr.stats["estimated_cost"] = "not_recorded"

        self._emit(plan, lr, {
            "event": "layer_completed",
            "outcome": "completed",
            "call_id": self._cid(plan, lr, "lifecycle", "completed"),
            "gptr_task_id": lr.gptr_task_id,
            "gptr_session_id": lr.gptr_session_id,
        })
        self._write_layer(lr)
        return "completed"

    # ---- GPTR 成功/错误辅助 -------------------------------------------------

    def _apply_gptr_success(self, plan: Any, lr: Any, result: OrchestratorResult,
                            gr: Any, batch_id: str) -> None:
        task_id = getattr(gr, "gptr_task_id", "") or ""
        session_id = getattr(gr, "gptr_session_id", "") or ""
        if task_id:
            lr.gptr_task_id = task_id
        if session_id:
            lr.gptr_session_id = session_id

        lr.stats["gptr_calls"] = int(lr.stats.get("gptr_calls", 0)) + 1
        usage = getattr(gr, "usage", None)
        if isinstance(usage, dict):
            lr.stats["usage"] = dict(usage)
        cost = getattr(gr, "estimated_cost", None)
        if isinstance(cost, (int, float)) and not isinstance(cost, bool):
            cost_value = float(cost)
            lr.stats["estimated_cost"] = cost_value
            lr.stats["cost_is_estimate"] = True
            result.totals["_cost_seen"] = True
            result.totals["_cost_sum"] = float(result.totals.get("_cost_sum", 0.0)) + cost_value

        call_id = self._cid(plan, lr, "gptr_main", batch_id or "-", "success")
        event = {
            "event": "gptr_call_completed",
            "call_site": "gptr_main",
            "phase": "gptr_batch" if batch_id else "gptr_layer",
            "outcome": "success",
            "batch_id": batch_id,
            "call_id": call_id,
            "query": lr.gptr_query,
            "gptr_task_id": lr.gptr_task_id,
            "gptr_session_id": lr.gptr_session_id,
            "result_count": int(getattr(gr, "result_count", 0) or 0),
        }
        self._emit(plan, lr, event)
        self._trace(
            call_id=call_id,
            task_id=plan.task_id,
            plan_id=plan.plan_id,
            substudy_id=lr.substudy_id,
            batch_id=batch_id,
            call_site="gptr_main",
            phase=event["phase"],
            query=lr.gptr_query,
            outcome="success",
            result_count=event["result_count"],
            gptr_session_id=lr.gptr_session_id,
        )

    def _emit_gptr_error(self, plan: Any, lr: Any, batch_id: str,
                         category: str) -> None:
        call_id = self._cid(
            plan, lr, "gptr_main", batch_id or "-", f"error:{category}")
        self._emit(plan, lr, {
            "event": "gptr_call_error",
            "call_site": "gptr_main",
            "phase": "gptr_batch" if batch_id else "gptr_layer",
            "outcome": "error",
            "error_type": category,
            "batch_id": batch_id,
            "call_id": call_id,
        })
        self._trace(
            call_id=call_id,
            task_id=plan.task_id,
            plan_id=plan.plan_id,
            substudy_id=lr.substudy_id,
            batch_id=batch_id,
            call_site="gptr_main",
            phase="gptr_layer",
            outcome="error",
            error_type=category,
        )

    # ---- 本地批次事件（每批一条 tracer/sink 记录） --------------------------

    def _emit_local_batch_records(
        self,
        plan: Any,
        lr: Any,
        batches: List[Dict[str, Any]],
        rounds: int,
        local_result: Any,
    ) -> None:
        result_count = 0
        if isinstance(local_result, dict):
            result_count = int(local_result.get("result_count", 0) or 0)
        for index, batch in enumerate(batches):
            if isinstance(batch, dict):
                batch_id = str(batch.get("batch_id", "") or "")
                queries = batch.get("queries") or []
                query = str(queries[0]) if queries else ""
            else:
                batch_id = ""
                query = ""
            call_id = self._cid(
                plan, lr, "local_batch", batch_id or f"idx{index}", "success")
            self._emit(plan, lr, {
                "event": "local_batch_completed",
                "call_site": "execute_search_batches",
                "phase": "local_batch",
                "outcome": "success",
                "batch_id": batch_id,
                "batch_index": index,
                "iteration": rounds,
                "call_id": call_id,
                "query": query,
                "result_count": result_count,
            })
            self._trace(
                call_id=call_id,
                task_id=plan.task_id,
                plan_id=plan.plan_id,
                substudy_id=lr.substudy_id,
                batch_id=batch_id,
                batch_index=index,
                iteration=rounds,
                call_site="execute_search_batches",
                phase="local_batch",
                query=query,
                outcome="success",
                result_count=result_count,
            )

    # ---- 层失败统一终态 -----------------------------------------------------

    def _fail_layer(self, plan: Any, lr: Any, result: OrchestratorResult,
                    exc: BaseException, *, spend: bool = False,
                    category: Optional[str] = None) -> None:
        ssid = lr.substudy_id
        if spend or isinstance(exc, SpendGateBlocked):
            error_type = "SpendGateBlocked"
            result.spend_blocked = True
            result.spend_reason = "spend_gate"
        else:
            error_type = category or classify_error(exc) or "unknown"

        lr.status = LAYER_STATUS_FAILED
        lr.error_type = error_type
        result.layer_statuses[ssid] = "failed"
        result.failed_count += 1
        result.consecutive_failures += 1

        # lifecycle 失败事件同样只带受控类别，不带异常消息（test_15）。
        self._emit(plan, lr, {
            "event": "layer_failed",
            "outcome": "failed",
            "error_type": error_type,
            "call_id": self._cid(plan, lr, "lifecycle", f"failed:{error_type}"),
        })
        self._write_layer(lr)


#: 计划/测试使用的语义别名（test_01 断言 ``ResearchOrchestrator is LayerOrchestrator``）。
LayerOrchestrator = ResearchOrchestrator
