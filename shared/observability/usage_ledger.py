# -*- coding: utf-8 -*-
"""[Phase4] 费用 / Token 台账（usage_ledger）纯逻辑与聚合。

设计约束（计划 §5.5 / G4-LEDGER 保守默认）：
- 仅标准库（dataclasses/threading/datetime），不做文件 IO；
- 不 import ``调研工具`` 桌面模块，保持 shared 包零桌面依赖；
- 缺失字段一律写 ``"not_recorded"``，禁止用 0 冒充（Phase 0 纪律）；
- 费用字段全部标 ``estimated`` / ``not_recorded``，不臆造单价与币种；
- 落盘由 engine 经 ``TaskStateStore.save_artifact("usage_ledger", ...)`` 完成，
  且仅在 ``usage_ledger_enabled=True`` 时落盘（默认关闭，不新增 artifact）。
"""

from __future__ import annotations

from dataclasses import dataclass, fields as dataclass_fields
from datetime import datetime
from typing import Any, Dict, List, Optional
import hashlib
import json
import threading

#: 台账信封 schema 版本。
USAGE_SCHEMA_VERSION = "usage_ledger.v1"

#: 缺失字段统一占位（禁止 0 冒充）。
NOT_RECORDED = "not_recorded"

#: LLMCall 事件中与台账相关的受控字段。
_LLM_EVENT_FIELDS = (
    "ts", "role", "model_role", "route", "model", "attempt", "max_attempts",
    "status", "elapsed_ms", "finish_reason", "input_tokens", "output_tokens",
    "reasoning_tokens", "prompt_cache_hit_tokens", "prompt_cache_miss_tokens",
    "total_tokens", "error_type", "chapter_index", "chunk_index",
)


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _nr(value: Any) -> Any:
    """None / 空串 -> not_recorded；数字/字符串原样保留。"""
    if value is None:
        return NOT_RECORDED
    if isinstance(value, str) and not value.strip():
        return NOT_RECORDED
    return value


@dataclass
class LlmCallRecord:
    """单次 LLM 调用（一次 attempt）台账记录。"""

    ts: str = ""
    role: str = ""
    model_role: str = ""
    route: str = ""
    model: str = ""
    attempt: Any = None
    max_attempts: Any = None
    status: str = ""
    elapsed_ms: Any = None
    finish_reason: Any = None
    input_tokens: Any = None
    output_tokens: Any = None
    reasoning_tokens: Any = None
    prompt_cache_hit_tokens: Any = None
    prompt_cache_miss_tokens: Any = None
    total_tokens: Any = None
    error_type: Any = None
    chapter_index: Any = None
    chunk_index: Any = None

    def __post_init__(self):
        if not self.ts:
            self.ts = _now_iso()

    @classmethod
    def from_event(cls, event: Any) -> Optional["LlmCallRecord"]:
        if isinstance(event, LlmCallRecord):
            return event
        if not isinstance(event, dict):
            return None
        known = {f.name for f in dataclass_fields(cls)}
        kwargs = {k: v for k, v in event.items() if k in known and k != "event"}
        try:
            return cls(**kwargs)
        except Exception:
            return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ts": self.ts or _now_iso(),
            "role": _nr(self.role),
            "model_role": _nr(self.model_role),
            "route": _nr(self.route),
            "model": _nr(self.model),
            "attempt": _nr(self.attempt),
            "max_attempts": _nr(self.max_attempts),
            "status": _nr(self.status),
            "elapsed_ms": _nr(self.elapsed_ms),
            "finish_reason": _nr(self.finish_reason),
            "input_tokens": _nr(self.input_tokens),
            "output_tokens": _nr(self.output_tokens),
            "reasoning_tokens": _nr(self.reasoning_tokens),
            "prompt_cache_hit_tokens": _nr(self.prompt_cache_hit_tokens),
            "prompt_cache_miss_tokens": _nr(self.prompt_cache_miss_tokens),
            "total_tokens": _nr(self.total_tokens),
            "error_type": _nr(self.error_type),
            "chapter_index": _nr(self.chapter_index),
            "chunk_index": _nr(self.chunk_index),
        }


def _sum_recorded(records: List[LlmCallRecord], field: str) -> Any:
    values = [getattr(r, field) for r in records if _is_number(getattr(r, field, None))]
    if not values:
        return NOT_RECORDED
    total = sum(values)
    return round(total, 3) if isinstance(total, float) else total


def _aggregate_llm(records: List[LlmCallRecord]) -> Dict[str, Any]:
    hit_total = _sum_recorded(records, "prompt_cache_hit_tokens")
    miss_total = _sum_recorded(records, "prompt_cache_miss_tokens")
    hit_ratio = NOT_RECORDED
    if _is_number(hit_total) and _is_number(miss_total) and (hit_total + miss_total) > 0:
        hit_ratio = round(hit_total / (hit_total + miss_total), 4)
    return {
        "call_count": len(records),
        "success_count": sum(1 for r in records if r.status == "success"),
        "retry_count": sum(1 for r in records if r.status == "retry"),
        "final_failure_count": sum(1 for r in records if r.status == "final_failure"),
        "elapsed_ms_total": _sum_recorded(records, "elapsed_ms"),
        "input_tokens_total": _sum_recorded(records, "input_tokens"),
        "output_tokens_total": _sum_recorded(records, "output_tokens"),
        "reasoning_tokens_total": _sum_recorded(records, "reasoning_tokens"),
        "prompt_cache_hit_tokens_total": hit_total,
        "prompt_cache_miss_tokens_total": miss_total,
        "prompt_cache_hit_ratio": hit_ratio,
        "total_tokens_total": _sum_recorded(records, "total_tokens"),
        "error_types": sorted({
            r.error_type for r in records
            if isinstance(r.error_type, str) and r.error_type
            and r.error_type != NOT_RECORDED
        }),
    }


class UsageLedger:
    """单任务用量台账（线程安全、纯内存）。"""

    def __init__(self, task_id: str = ""):
        self.task_id = str(task_id or "")
        self._lock = threading.RLock()
        self._llm_calls: List[LlmCallRecord] = []
        self._gptr_sessions: List[Dict[str, Any]] = []
        self._search_summary: Dict[str, Any] = self._empty_search_summary()
        self._seeded_identities: set = set()

    @staticmethod
    def _empty_search_summary() -> Dict[str, Any]:
        return {
            "total_calls": NOT_RECORDED,
            "outcome_counts": NOT_RECORDED,
            "call_site_counts": NOT_RECORDED,
            "budget": {
                "limit": NOT_RECORDED,
                "spent": NOT_RECORDED,
                "remaining": NOT_RECORDED,
            },
        }

    # ---- LLM ----
    def add_llm_call(self, event: Any) -> Optional[LlmCallRecord]:
        record = LlmCallRecord.from_event(event)
        if record is None:
            return None
        with self._lock:
            self._llm_calls.append(record)
        return record

    def llm_summary(self) -> Dict[str, Any]:
        with self._lock:
            records = list(self._llm_calls)
        by_role: Dict[str, List[LlmCallRecord]] = {}
        by_model: Dict[str, List[LlmCallRecord]] = {}
        status_counts: Dict[str, int] = {}
        for r in records:
            by_role.setdefault(r.role or NOT_RECORDED, []).append(r)
            by_model.setdefault(r.model or NOT_RECORDED, []).append(r)
            key = r.status or NOT_RECORDED
            status_counts[key] = status_counts.get(key, 0) + 1
        totals = _aggregate_llm(records)
        summary = dict(totals)
        summary.update({
            "totals": totals,
            "status_counts": status_counts,
            "by_role": {k: _aggregate_llm(v) for k, v in by_role.items()},
            "by_model": {k: _aggregate_llm(v) for k, v in by_model.items()},
            "calls": [r.to_dict() for r in records],
        })
        return summary

    # ---- GPTR 会话 ----
    def add_gptr_session(
        self,
        substudy_id: str = "",
        layer: str = "",
        gptr_task_id: str = "",
        gptr_session_id: str = "",
        elapsed_ms: Any = None,
        result_count: Any = None,
        bytes_count: Any = None,
        usage: Any = NOT_RECORDED,
        estimated_cost: Any = NOT_RECORDED,
        mode: str = "",
        phase: str = "",
    ) -> Dict[str, Any]:
        session = {
            "substudy_id": _nr(substudy_id),
            "layer": _nr(layer),
            "mode": _nr(mode),
            "phase": _nr(phase),
            "gptr_task_id": _nr(gptr_task_id),
            "gptr_session_id": _nr(gptr_session_id),
            "elapsed_ms": elapsed_ms if _is_number(elapsed_ms) else NOT_RECORDED,
            "result_count": result_count if _is_number(result_count) else NOT_RECORDED,
            "bytes_count": bytes_count if _is_number(bytes_count) else NOT_RECORDED,
            "usage": _nr(usage),
            "estimated_cost": (
                estimated_cost if _is_number(estimated_cost) else _nr(estimated_cost)
            ),
        }
        with self._lock:
            self._gptr_sessions.append(session)
        return dict(session)

    def gptr_summary(self) -> Dict[str, Any]:
        with self._lock:
            sessions = [dict(s) for s in self._gptr_sessions]
        layer_counts: Dict[str, int] = {}
        for s in sessions:
            key = s.get("layer", NOT_RECORDED)
            layer_counts[key] = layer_counts.get(key, 0) + 1
        elapsed_values = [
            s.get("elapsed_ms") for s in sessions if _is_number(s.get("elapsed_ms"))
        ]
        return {
            "session_count": len(sessions),
            "regular_count": sum(1 for s in sessions if s.get("mode") == "regular"),
            "ultra_layer_count": sum(1 for s in sessions if s.get("mode") == "ultra_layer"),
            "layer_counts": layer_counts,
            "elapsed_ms_total": (
                round(sum(elapsed_values), 3) if elapsed_values else NOT_RECORDED
            ),
            "sessions": sessions,
        }

    # ---- 搜索汇总 ----
    def set_search_summary(self, records: Any = None, budget: Any = None) -> Dict[str, Any]:
        summary = self._empty_search_summary()
        if records is not None:
            recs = list(records)
            outcomes: Dict[str, int] = {}
            sites: Dict[str, int] = {}
            for r in recs:
                if isinstance(r, dict):
                    outcome = r.get("outcome", "")
                    site = r.get("call_site", "")
                else:
                    outcome = getattr(r, "outcome", "")
                    site = getattr(r, "call_site", "")
                outcome_key = outcome or NOT_RECORDED
                site_key = site or NOT_RECORDED
                outcomes[outcome_key] = outcomes.get(outcome_key, 0) + 1
                sites[site_key] = sites.get(site_key, 0) + 1
            summary["total_calls"] = len(recs)
            summary["outcome_counts"] = outcomes
            summary["call_site_counts"] = sites
        if isinstance(budget, dict):
            for key in ("limit", "spent", "remaining"):
                value = budget.get(key)
                summary["budget"][key] = value if _is_number(value) else NOT_RECORDED
        with self._lock:
            self._search_summary = summary
        return summary

    # ---- 费用（只标 estimated / not_recorded，不臆造单价） ----
    def _cost_summary(self) -> Dict[str, Any]:
        with self._lock:
            sessions = list(self._gptr_sessions)
        costs = [
            s.get("estimated_cost") for s in sessions
            if _is_number(s.get("estimated_cost"))
        ]
        return {
            "llm_cost": NOT_RECORDED,
            "gptr_cost": round(sum(costs), 6) if costs else NOT_RECORDED,
            "search_cost": NOT_RECORDED,
            "currency": NOT_RECORDED,
            "cost_basis": "estimated" if costs else NOT_RECORDED,
        }

    def seed_from_dict(self, data: Any) -> int:
        """[DayReview] resume 恢复：把已落盘台账的 LLM/GPTR 记录幂等合并进当前内存台账。"""
        if not isinstance(data, dict):
            return 0
        added = 0
        occurrences: Dict[Any, int] = {}

        def _identity(section: str, item: Any):
            try:
                raw = json.dumps(item, sort_keys=True, ensure_ascii=False, default=str)
            except Exception:
                raw = repr(item)
            digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()
            occurrence = occurrences.get((section, digest), 0)
            occurrences[(section, digest)] = occurrence + 1
            return section, digest, occurrence

        llm = data.get("llm")
        calls = llm.get("calls") if isinstance(llm, dict) else None
        if isinstance(calls, list):
            with self._lock:
                for item in calls:
                    identity = _identity("llm", item)
                    if identity in self._seeded_identities:
                        continue
                    record = LlmCallRecord.from_event(item)
                    if record is not None:
                        self._llm_calls.append(record)
                        self._seeded_identities.add(identity)
                        added += 1
        gptr = data.get("gptr")
        sessions = gptr.get("sessions") if isinstance(gptr, dict) else None
        if isinstance(sessions, list):
            with self._lock:
                for item in sessions:
                    if not isinstance(item, dict):
                        continue
                    identity = _identity("gptr", item)
                    if identity in self._seeded_identities:
                        continue
                    self.add_gptr_session(
                        substudy_id=item.get("substudy_id", ""),
                        layer=item.get("layer", ""),
                        gptr_task_id=item.get("gptr_task_id", ""),
                        gptr_session_id=item.get("gptr_session_id", ""),
                        elapsed_ms=item.get("elapsed_ms"),
                        result_count=item.get("result_count"),
                        bytes_count=item.get("bytes_count"),
                        usage=item.get("usage"),
                        estimated_cost=item.get("estimated_cost"),
                        mode=item.get("mode", ""),
                        phase=item.get("phase", ""),
                    )
                    self._seeded_identities.add(identity)
                    added += 1
        return added

    def to_dict(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "schema": USAGE_SCHEMA_VERSION,
                "task_id": self.task_id,
                "generated_at": _now_iso(),
                "llm": self.llm_summary(),
                "gptr": self.gptr_summary(),
                "search": dict(self._search_summary),
                "cost_summary": self._cost_summary(),
                "notes": [
                    "缺失字段写 not_recorded，禁止 0 冒充",
                    "费用字段仅 estimated / not_recorded，不改既有 cost_estimated 语义",
                ],
            }
