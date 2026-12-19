# -*- coding: utf-8 -*-
"""Phase 2 Stage B：搜索调用追溯最小模型与线程安全内存记录器。

设计约束（计划 §3.4）：
- 仅标准库（dataclasses/threading/uuid/datetime），不做文件 IO；
- 字段全部带默认值，旧消费方友好；record(**fields) 的键必须与
  SearchCallRecord 已定义字段严格一致；
- 不引入 contextvars 跨线程魔法：批次/迭代上下文由调用参数显式传递；
- 本模块不 import ``调研工具``，保持 shared 包零桌面依赖。

落盘由 engine.SearchCallTracer.to_dict() 序列化后经
``TaskStateStore.save_artifact("search_calls", ...)`` 完成（Step 9）。
"""

from __future__ import annotations

import re
import threading
import uuid
from dataclasses import asdict, dataclass, field, fields as dataclass_fields
from datetime import datetime
from typing import Any, List, Optional

#: 单条搜索调用记录的 schema 版本。
SEARCH_CALL_SCHEMA_VERSION = "search_call.v1"

#: search_calls.json 信封 schema 名（复数，区别于单记录版本）。
SEARCH_CALLS_ENVELOPE_SCHEMA = "search_calls.v1"

#: query 落盘序列化时的最大保留长度（先密钥擦洗、后截断，与采集侧 500 对齐）。
TRACE_QUERY_MAX_LEN = 500

#: [Phase3 Step7] outcome 受控词表（只做加法；旧字面量保持不变）。
#: blocked = 预留拒绝/未获令牌/开关或门控拦截（区别于 guard_blocked 安全守卫）。
TRACE_OUTCOMES = frozenset({
    "success",
    "empty_results",
    "cache_hit",
    "dedup_skip",
    "budget_skip",
    "guard_blocked",
    "invalid_query",
    "error",
    "blocked",
})

#: [Phase3 Step7] call_site 受控词表（只做加法）。
#: Phase2 仅 SearchManager.search / execute_search_batches 两个默认点；
#: Phase3 增加 GPTR 主/回退、预留/外部一步、深爬桥接与 engine 九调用点阶段标签。
TRACE_CALL_SITES = frozenset({
    "SearchManager.search",
    "execute_search_batches",
    # ---- Phase 3 新增（加法，不修改任何既有默认值） ----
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
})

#: [P3-6] 落盘前密钥擦洗模式（最小私有实现；只覆盖明确的密钥/令牌形态）。
#: 与实验卫生脚本的 sk-/Bearer 检测同量级，避免 trace 本身成为泄密面。
#: 替换串统一为 ***REDACTED***；严禁把异常消息文本送入 query/error 字段（P2-2）。
_SECRET_REDACTION = "***REDACTED***"
_SECRET_PATTERNS = (
    # [Phase3 Step2 / R1] 前缀/方案名大小写不敏感：SK-/Sk-/sK-、BEARER/bearer 均覆盖。
    re.compile(r"sk-[A-Za-z0-9]{20,}", re.IGNORECASE),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{20,}", re.IGNORECASE),
)


def scrub_secret_text(value: Any) -> str:
    """把文本中的已知密钥/令牌形态替换为 ``***REDACTED***``。

    非字符串入参先安全转字符串（None -> ""）；本函数纯字符串处理、不抛异常。
    """
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(_SECRET_REDACTION, text)
    return text


@dataclass
class SearchCallRecord:
    """一次 SearchManager.search 出口的追溯记录。

    所有字段均带默认值；``call_id`` 在 ``__post_init__`` 中缺省生成
    ``sc_<uuid4().hex>``（与素材 ``mat_`` 同风格）。
    """

    # ---- 身份/时间 ----
    call_id: str = ""
    schema_version: str = SEARCH_CALL_SCHEMA_VERSION
    ts_started: str = ""
    ts_ended: str = ""
    latency_ms: float = 0.0

    # ---- 任务/计划外键（Phase 3/4 预留可空） ----
    task_id: str = ""
    plan_id: str = ""
    substudy_id: str = ""
    need_id: str = ""
    # 稳定批次身份（P1-2 契约）：调用方在批次 dict/ctx 中显式提供的计划侧批次 id
    # （PlanBatch.batch_id，形如 pb_xxxxxxxx）。Phase 2 执行链仍用旧解析器兜底批、
    # 不做 pb_↔旧执行批映射，故生产路径通常为 ""；仅当 execute_search_batches
    # 收到显式 batch_id 时原样透传落盘。禁止用 batch_index 反推本字段。
    batch_id: str = ""

    # ---- 批次/调用点归因（合同 §5.5；P1-2 批次身份契约冻结） ----
    # 【批次身份契约】本字段是「执行矩阵」的 0 基序号，即
    # SearchManager.execute_search_batches 内 enumerate(batches) 的 batch_idx
    # （0 = 实际执行的第 1 批）。它与 shared.planning.PlanBatch.index（标题批次号，
    # 1 基，且 PlanBatch 另有稳定 pb_ batch_id）处于不同坐标系，在没有显式映射时
    # 严禁直接 join（例如 trace batch_index=0 ≠ PlanBatch.index=0，而对应 index=1）。
    # 跨产物对账以 (task_id, plan_id) + batch_id（pb_ 稳定键）为准；pb_↔旧执行批
    # 的确定性映射（Q-MAP）是 Phase 3 交付项，Phase 2 不切换执行批次来源。
    batch_index: Optional[int] = None
    iteration: Optional[int] = None
    call_site: str = "SearchManager.search"
    # 本阶段允许空/粗粒度；禁止臆造 final_gap 等精确阶段标签。
    phase: str = ""

    # ---- 查询（安全归一后实际搜索的 query；query 本身不含密钥） ----
    query: str = ""
    guard_reason: str = ""

    # ---- provider（P2-1：请求 provider 与实际生效 provider 双字段） ----
    requested_provider: str = ""
    effective_provider: str = ""

    # ---- 结果 ----
    # 受控字面量：success/empty_results/cache_hit/dedup_skip/budget_skip/
    # guard_blocked/invalid_query/error/blocked（blocked 为 Phase3 Step7 加法）。
    outcome: str = ""
    result_count: int = 0
    material_ids: List[str] = field(default_factory=list)
    error_type: str = ""

    # ---- GPTR 预留：D-SERVER-TRACE=不做，本阶段恒空串 ----
    gptr_session_id: str = ""

    def __post_init__(self):
        if not self.call_id:
            self.call_id = f"sc_{uuid.uuid4().hex}"
        # [P3-6] material_ids 统一为非空字符串列表：str(x) 归一，过滤 None/空串，
        # 避免落盘 JSON 出现混合类型或 null/"" 噪声。
        normalized_material_ids: List[str] = []
        for mid in self.material_ids or []:
            if mid is None:
                continue
            mid_str = str(mid)
            if mid_str:
                normalized_material_ids.append(mid_str)
        self.material_ids = normalized_material_ids


class SearchCallTracer:
    """线程安全的纯内存搜索调用记录器。

    SearchManager.multi_search 的 ThreadPoolExecutor 会并发调用 record，
    因此 append/bind/快照均在同一把锁内完成。
    """

    def __init__(self, task_id: str = "", plan_id: str = ""):
        self._records: List[SearchCallRecord] = []
        self._lock = threading.Lock()
        self._task_id = task_id
        self._plan_id = plan_id

    def bind_task(self, task_id: str) -> None:
        """绑定后续记录的默认 task_id；已生成记录不回填。"""
        with self._lock:
            self._task_id = task_id or ""

    def bind_plan(self, plan_id: str) -> None:
        """绑定后续记录的默认 plan_id；已生成记录不回填。"""
        with self._lock:
            self._plan_id = plan_id or ""

    def record(self, **fields) -> SearchCallRecord:
        """补全 call_id/时间戳/默认外键后加锁 append 并返回记录。

        未显式提供 ``task_id``/``plan_id`` 时使用 tracer 当前绑定值；
        显式传入（含空串）以调用方为准。不做任何文件 IO。
        """
        if not fields.get("call_id"):
            fields["call_id"] = f"sc_{uuid.uuid4().hex}"
        if not fields.get("ts_started"):
            fields["ts_started"] = datetime.now().isoformat()
        if not fields.get("ts_ended"):
            fields["ts_ended"] = datetime.now().isoformat()

        with self._lock:
            fields.setdefault("task_id", self._task_id)
            fields.setdefault("plan_id", self._plan_id)
            # [Phase3 F2 修复] 同一 call_id 幂等：sink+tracer 双路写入不追加重复记录。
            call_id = fields.get("call_id", "")
            if call_id:
                for existing in self._records:
                    if existing.call_id == call_id:
                        return existing
            record = SearchCallRecord(**fields)
            self._records.append(record)
        return record

    def records(self) -> List[SearchCallRecord]:
        """返回记录列表的浅拷贝快照（记录对象本身不复制）。"""
        with self._lock:
            return list(self._records)

    def seed_from_dict(self, envelope: Any) -> int:
        """[P1-1] resume 跨进程：把磁盘旧 ``search_calls.v1`` 信封按 ``call_id``
        去重合并进当前 tracer，返回**新并入**的记录数。

        语义与安全保证：
        - 以 ``call_id`` 为唯一键：当前 tracer 已存在（含同次 seed 信封内重复）的
          call_id 一律跳过；旧记录保持其在旧信封中的相对顺序，新记录后续 append。
        - 旧记录自带的 task_id/plan_id 等外键原样保留，**不**被当前 tracer 的绑定
          值或空值覆盖；仅当旧记录缺字段级外键时，才用信封顶层 task_id/plan_id 补。
        - 对非 dict 信封、缺/错类型的 ``records``、非 dict/缺 call_id/未知字段/
          构造异常的单条记录全部安全跳过（整体 no-op 或部分合并），绝不抛异常，
          以免影响 engine 启动恢复段。
        """
        if not isinstance(envelope, dict):
            return 0
        raw_records = envelope.get("records")
        if not isinstance(raw_records, list):
            return 0

        known_fields = {f.name for f in dataclass_fields(SearchCallRecord)}
        envelope_task_id = envelope.get("task_id")
        envelope_plan_id = envelope.get("plan_id")
        if not isinstance(envelope_task_id, str):
            envelope_task_id = ""
        if not isinstance(envelope_plan_id, str):
            envelope_plan_id = ""

        added = 0
        with self._lock:
            known_call_ids = {r.call_id for r in self._records}
            for item in raw_records:
                if not isinstance(item, dict):
                    continue
                call_id = item.get("call_id")
                if not isinstance(call_id, str) or not call_id:
                    continue
                if call_id in known_call_ids:
                    continue
                kwargs = {k: v for k, v in item.items() if k in known_fields}
                # 仅在记录级外键缺失/空时用信封级值补；已有非空值绝不覆盖。
                if not kwargs.get("task_id") and envelope_task_id:
                    kwargs["task_id"] = envelope_task_id
                if not kwargs.get("plan_id") and envelope_plan_id:
                    kwargs["plan_id"] = envelope_plan_id
                try:
                    record = SearchCallRecord(**kwargs)
                except Exception:
                    # 损坏的单条旧记录不影响其余记录合并与 engine 启动。
                    continue
                self._records.append(record)
                known_call_ids.add(call_id)
                added += 1
        return added

    def to_dict(self) -> dict:
        """序列化为 search_calls.v1 信封；全部内容 JSON 安全。

        [P3-6] 序列化是落盘统一出口：每条 query 先做密钥擦洗、再截断到
        ``TRACE_QUERY_MAX_LEN``；material_ids 已在记录构造期归一。seed 进来的
        旧记录同样经过本出口擦洗，避免历史信封中的敏感片段被原样重写。
        """
        with self._lock:
            task_id = self._task_id
            plan_id = self._plan_id
            record_dicts = []
            for r in self._records:
                item = asdict(r)
                item["query"] = scrub_secret_text(item.get("query", ""))[:TRACE_QUERY_MAX_LEN]
                record_dicts.append(item)
            count = len(record_dicts)
        return {
            "schema": SEARCH_CALLS_ENVELOPE_SCHEMA,
            "task_id": task_id,
            "plan_id": plan_id,
            "generated_at": datetime.now().isoformat(),
            "record_count": count,
            "records": record_dicts,
        }
