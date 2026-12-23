# -*- coding: utf-8 -*-
"""[Phase4] 统一缺口账本（GapLedger）纯模型与状态机。

设计约束（计划 §5.1）：
- 仅标准库（dataclasses/uuid/datetime），不做文件 IO；
- 不 import ``调研工具`` 桌面模块，保持 shared 包零桌面依赖；
- 状态机只允许 ``open -> resolved / deferred / rejected``；终态默认不可回退
  （仅显式 ``force=True`` 可纠正，测试锁定）；
- 同一 (source_stage, chapter_id, gap, suggested_query) 的重复缺口默认合并到既有
  ``open`` 记录，不重复占用 need_id；
- 落盘由 engine 经 ``TaskStateStore.save_artifact("gap_ledger", ledger.to_dict())``
  完成；恢复时 ``GapLedger.from_dict`` / ``seed_from_dict`` 幂等重建。
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields as dataclass_fields
from datetime import datetime
from typing import Any, Dict, List, Optional
import re
import threading
import uuid

from shared.observability.search_trace import scrub_secret_text

#: 账本信封 schema 版本。
GAP_SCHEMA_VERSION = "gap_ledger.v1"

#: 受控缺口状态。
GAP_STATUSES = ("open", "resolved", "deferred", "rejected")
#: 终态集合（默认不可回退）。
GAP_TERMINAL_STATUSES = frozenset(("resolved", "deferred", "rejected"))

#: 受控来源阶段（与 SearchCallRecord.call_site 对齐）。
GAP_SOURCE_STAGES = (
    "plan_gap_supplement",
    "chapter_expand",
    "denoise",
    "final_gap",
    "storm_review",
)

#: 受控 deferred/rejected 原因（加法；调用方也可传自定义短串）。
GAP_REASONS = (
    "budget_exhausted",
    "not_consumed",
    "no_results",
    "duplicate",
    "advise_only",
    "staged_rewrite_not_enabled",
)

#: 文本字段上限（防止 artifact 膨胀）。
_GAP_MAX_LEN = 200
_CLAIM_REF_MAX_LEN = 120
_QUERY_MAX_LEN = 500


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _new_need_id() -> str:
    return "need_" + uuid.uuid4().hex[:12]


def _normalize_text(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def _normalize_material_ids(values: Any) -> List[str]:
    if not isinstance(values, (list, tuple, set)):
        return []
    out: List[str] = []
    for mid in values:
        if mid is None:
            continue
        mid_str = str(mid).strip()
        if mid_str and mid_str not in out:
            out.append(mid_str)
    return out


@dataclass
class GapNeed:
    """单条缺口需求（纯数据对象）。"""

    need_id: str = ""
    task_id: str = ""
    source_stage: str = ""
    chapter_id: str = ""
    claim_ref: str = ""
    gap: str = ""
    suggested_query: str = ""
    status: str = "open"
    reason: str = ""
    # [Phase4 r1 P2-5] 备注（如 force 升级时保留原 deferred/rejected 原因）
    note: str = ""
    material_ids: List[str] = field(default_factory=list)
    consumed: bool = False
    created_at: str = ""
    updated_at: str = ""

    def __post_init__(self):
        if not self.need_id:
            self.need_id = _new_need_id()
        self.material_ids = _normalize_material_ids(self.material_ids)
        if not self.created_at:
            self.created_at = _now_iso()
        if not self.updated_at:
            self.updated_at = self.created_at

    def to_dict(self) -> Dict[str, Any]:
        return {
            "need_id": self.need_id,
            "task_id": self.task_id,
            "source_stage": self.source_stage,
            "chapter_id": self.chapter_id,
            "claim_ref": self.claim_ref,
            "gap": scrub_secret_text(str(self.gap or "")),
            "suggested_query": scrub_secret_text(str(self.suggested_query or "")),
            "status": self.status,
            "reason": scrub_secret_text(str(self.reason or "")),
            "note": scrub_secret_text(str(self.note or "")),
            "material_ids": list(self.material_ids),
            "consumed": bool(self.consumed),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Any) -> Optional["GapNeed"]:
        """容错反序列化；非 dict 返回 None，未知键忽略。"""
        if not isinstance(data, dict):
            return None
        known = {f.name for f in dataclass_fields(cls)}
        kwargs = {k: v for k, v in data.items() if k in known}
        status = kwargs.get("status")
        if status not in GAP_STATUSES:
            kwargs["status"] = "open"
        for key in ("need_id", "task_id", "source_stage", "chapter_id",
                    "claim_ref", "gap", "suggested_query", "reason", "note",
                    "created_at", "updated_at"):
            if key in kwargs and not isinstance(kwargs[key], str):
                kwargs[key] = str(kwargs[key]) if kwargs[key] is not None else ""
        try:
            return cls(**kwargs)
        except Exception:
            return None


class GapLedger:
    """单任务缺口账本（纯内存、有序、线程安全）。

    [Phase4 r1 P2-2] 默认并行去噪线程会并发调用 add_need / to_dict / needs，
    所有读写统一由可重入锁 ``RLock`` 保护，避免字典迭代期间变更导致缺口静默丢失。
    """

    def __init__(self, task_id: str = ""):
        self.task_id = str(task_id or "")
        self._needs: Dict[str, GapNeed] = {}
        self._lock = threading.RLock()

    # ---- 读 ----
    def needs(self) -> List[GapNeed]:
        with self._lock:
            return list(self._needs.values())

    def get(self, need_id: str) -> GapNeed:
        with self._lock:
            return self._needs[need_id]

    def needs_by_status(self, status: str) -> List[GapNeed]:
        with self._lock:
            return [n for n in self._needs.values() if n.status == status]

    def needs_by_stage(self, source_stage: str) -> List[GapNeed]:
        with self._lock:
            return [n for n in self._needs.values() if n.source_stage == source_stage]

    def status_counts(self) -> Dict[str, int]:
        with self._lock:
            counts = {s: 0 for s in GAP_STATUSES}
            for n in self._needs.values():
                counts[n.status] = counts.get(n.status, 0) + 1
            return counts

    def unconsumed_with_materials(self) -> List[GapNeed]:
        """有补到的素材但未被消费的缺口（用于 coverage_notes 显式提示）。"""
        with self._lock:
            return [
                n for n in self._needs.values()
                if n.material_ids and not n.consumed
            ]

    # ---- 写 ----
    def add_need(
        self,
        source_stage: str,
        gap: str = "",
        suggested_query: str = "",
        chapter_id: str = "",
        claim_ref: str = "",
        task_id: str = "",
        dedupe: bool = True,
    ) -> GapNeed:
        """新增缺口；重复缺口默认合并到既有（非 rejected）记录并返回既有对象。"""
        if source_stage not in GAP_SOURCE_STAGES:
            raise ValueError(f"未知缺口来源阶段: {source_stage!r}")
        gap_text = _normalize_text(gap)[:_GAP_MAX_LEN]
        query_text = _normalize_text(suggested_query)[:_QUERY_MAX_LEN]
        claim_text = _normalize_text(claim_ref)[:_CLAIM_REF_MAX_LEN]
        chapter_text = _normalize_text(chapter_id)

        with self._lock:
            if dedupe:
                existing = self._find_duplicate(
                    source_stage, chapter_text, gap_text, query_text)
                if existing is not None:
                    if claim_text and not existing.claim_ref:
                        existing.claim_ref = claim_text
                    existing.updated_at = _now_iso()
                    return existing

            need = GapNeed(
                task_id=str(task_id or self.task_id or ""),
                source_stage=source_stage,
                chapter_id=chapter_text,
                claim_ref=claim_text,
                gap=gap_text,
                suggested_query=query_text,
            )
            self._needs[need.need_id] = need
            return need

    def _find_duplicate(
        self, source_stage: str, chapter_id: str, gap: str, query: str
    ) -> Optional[GapNeed]:
        norm_gap = gap.lower()
        norm_query = query.lower()
        for need in self._needs.values():
            if need.status == "rejected":
                continue
            if (
                need.source_stage == source_stage
                and need.chapter_id == chapter_id
                and need.gap.lower() == norm_gap
                and need.suggested_query.lower() == norm_query
            ):
                return need
        return None

    def attach_materials(self, need_id: str, material_ids: Any) -> GapNeed:
        with self._lock:
            need = self._needs[need_id]
            for mid in _normalize_material_ids(material_ids):
                if mid not in need.material_ids:
                    need.material_ids.append(mid)
            need.updated_at = _now_iso()
            return need

    def transition(
        self,
        need_id: str,
        new_status: str,
        reason: str = "",
        material_ids: Any = None,
        consumed: Optional[bool] = None,
        force: bool = False,
    ) -> GapNeed:
        """状态迁移；终态默认不可回退（仅 force=True 允许纠正）。

        [Phase4 r1 P2-5] force 从终态升级为 resolved 时，把原 reason 保留到
        ``note``（如 ``upgraded_from_deferred:budget_exhausted``），避免信息丢失。
        """
        if new_status not in GAP_STATUSES:
            raise ValueError(f"非法缺口状态: {new_status!r}")
        with self._lock:
            if need_id not in self._needs:
                raise KeyError(need_id)
            need = self._needs[need_id]
            if need.status != new_status:
                if need.status in GAP_TERMINAL_STATUSES and not force:
                    raise ValueError(
                        f"缺口 {need_id} 已是终态 {need.status}，拒绝迁移到 {new_status}"
                    )
                if need.status == "open" and new_status not in GAP_TERMINAL_STATUSES:
                    raise ValueError(f"缺口 {need_id} 只能从 open 迁移到终态")
            if (force and need.status in GAP_TERMINAL_STATUSES
                    and new_status == "resolved" and need.reason):
                preserved = f"upgraded_from_{need.status}:{need.reason}"
                need.note = f"{need.note};{preserved}" if need.note else preserved
            need.status = new_status
            if reason is not None:
                need.reason = _normalize_text(reason)
            if material_ids is not None:
                for mid in _normalize_material_ids(material_ids):
                    if mid not in need.material_ids:
                        need.material_ids.append(mid)
            if consumed is None:
                if new_status == "resolved":
                    need.consumed = True
            else:
                need.consumed = bool(consumed)
            need.updated_at = _now_iso()
            return need

    def mark_resolved(self, need_id: str, material_ids: Any = None, force: bool = False) -> GapNeed:
        return self.transition(
            need_id, "resolved", reason="", material_ids=material_ids,
            consumed=True, force=force,
        )

    def mark_deferred(
        self, need_id: str, reason: str = "not_consumed",
        material_ids: Any = None, force: bool = False,
    ) -> GapNeed:
        return self.transition(
            need_id, "deferred", reason=reason, material_ids=material_ids,
            consumed=False, force=force,
        )

    def mark_rejected(
        self, need_id: str, reason: str = "duplicate",
        material_ids: Any = None, force: bool = False,
    ) -> GapNeed:
        return self.transition(
            need_id, "rejected", reason=reason, material_ids=material_ids,
            consumed=False, force=force,
        )

    def set_consumed(self, need_id: str, consumed: bool) -> GapNeed:
        with self._lock:
            if need_id not in self._needs:
                raise KeyError(need_id)
            need = self._needs[need_id]
            need.consumed = bool(consumed)
            need.updated_at = _now_iso()
            return need

    # ---- 序列化 ----
    def to_dict(self) -> Dict[str, Any]:
        with self._lock:
            items = [n.to_dict() for n in self._needs.values()]
            task_id = self.task_id
        return {
            "schema": GAP_SCHEMA_VERSION,
            "task_id": task_id,
            "generated_at": _now_iso(),
            "need_count": len(items),
            "needs": items,
        }

    @classmethod
    def from_dict(cls, data: Any, task_id: str = "") -> "GapLedger":
        """从 artifact 信封重建；损坏/缺字段输入安全降级为空账本。"""
        ledger = cls(task_id=task_id)
        if not isinstance(data, dict):
            return ledger
        if not ledger.task_id and isinstance(data.get("task_id"), str):
            ledger.task_id = data["task_id"]
        raw_needs = data.get("needs")
        if not isinstance(raw_needs, list):
            return ledger
        with ledger._lock:
            for item in raw_needs:
                need = GapNeed.from_dict(item)
                if need is None:
                    continue
                if not need.task_id:
                    need.task_id = ledger.task_id
                ledger._needs[need.need_id] = need
        return ledger

    def seed_from_dict(self, data: Any) -> int:
        """把磁盘信封按 need_id 幂等合并进当前账本，返回新并入条数。"""
        if not isinstance(data, dict):
            return 0
        raw_needs = data.get("needs")
        if not isinstance(raw_needs, list):
            return 0
        added = 0
        with self._lock:
            for item in raw_needs:
                need = GapNeed.from_dict(item)
                if need is None or need.need_id in self._needs:
                    continue
                if not need.task_id:
                    need.task_id = self.task_id
                self._needs[need.need_id] = need
                added += 1
        return added
