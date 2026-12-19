# -*- coding: utf-8 -*-
"""Phase 3 Step 5：Q-MAP 确定性批次映射（计划 §2.2/§3.6）。

本模块是 Q-MAP 的 planning 域规范位置（§3.2 模块布局），只依赖标准库与
:mod:`shared.planning.model`，**无文件 IO、无网络、无随机**。

映射对象：旧执行批 dict 列表（``engine._parse_search_batches`` 产物同构：
``queries/max_results/description``，可能带加法 ``batch_id``）→
:class:`shared.planning.model.DecompositionPlan` 的稳定 ``pb_`` 身份。

四级优先级（§2.2）：

1. ``plan_sourced``：旧批自带合法且唯一匹配的 ``batch_id``（pb_），1:1；
2. ``query_exact``：NFKC/全半角/大小写/空白/标点归一后的 query 集合完全相等，
   且该签名在 plan 侧与 legacy 侧均唯一；
3. ``layer_ordinal``：按 :func:`shared.planning.model.infer_layer` 层级分桶，
   同层桶数量相等时桶内按保序对齐；
4. ``ambiguous``：显式身份无法匹配、同层桶数量不等或无法唯一确定时，
   该 legacy 批返回空 ``batch_id`` 与稳定 ``ambiguous_reason``。

硬约束：**禁止**用 legacy dict 内的 0/1 基数字 ``index``/``batch_index`` 与
``PlanBatch.index`` 直接 join（见
``shared/observability/search_trace.py`` 批次身份契约注释）。
"""

from collections import Counter
from dataclasses import asdict, dataclass, fields
import unicodedata
from typing import Any, Dict, List, Optional, Sequence

from shared.planning.model import infer_layer

# ---- match_basis 受控字面量（与计划 §2.2 四级优先级同源） ------------------

MATCH_PLAN_SOURCED = "plan_sourced"
MATCH_QUERY_EXACT = "query_exact"
MATCH_LAYER_ORDINAL = "layer_ordinal"
MATCH_AMBIGUOUS = "ambiguous"

#: 各级别确定性分数（仅记录用；ambiguous 恒为 0.0）。
CONFIDENCE_PLAN_SOURCED = 1.0
CONFIDENCE_QUERY_EXACT = 0.95
CONFIDENCE_LAYER_ORDINAL = 0.6


# ---- 映射结果（§2.2 冻结六元组；Step5 起规范定义位于本模块） ----------------

@dataclass
class BatchMapping:
    """legacy 批（列表 0 基位置）↔ Phase2 ``pb_`` 批 ↔ 层 的确定性映射行。

    ``legacy_index`` 是传入 ``legacy_batches`` 列表的 **Python 0 基位置**，
    不信任 dict 内自带的 1 基 ``index``（两坐标系禁止裸 join）。
    """

    legacy_index: int = -1
    batch_id: str = ""
    layer: str = ""
    match_basis: str = ""          # plan_sourced|query_exact|layer_ordinal|ambiguous
    confidence: float = 0.0
    ambiguous_reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> "BatchMapping":
        """宽容反序列化：非 dict/坏类型回落默认值，未知键忽略（向前兼容）。"""
        if not isinstance(data, dict):
            return cls()
        known = {f.name for f in fields(cls)}
        kwargs = {k: v for k, v in data.items() if k in known}
        if not isinstance(kwargs.get("legacy_index"), int) or isinstance(
                kwargs.get("legacy_index"), bool):
            kwargs["legacy_index"] = -1
        try:
            kwargs["confidence"] = float(kwargs.get("confidence", 0.0) or 0.0)
        except (TypeError, ValueError):
            kwargs["confidence"] = 0.0
        return cls(**kwargs)


# ---- 归一化 ----------------------------------------------------------------

def normalize_query_text(text: Any) -> str:
    """单条 query 的比较归一：NFKC（全/半角）→ casefold（大小写）→
    移除所有空白与 Unicode 标点；保留 CJK 与字母数字。

    归一仅用于匹配，绝不修改实际搜索/落盘的原始 query。
    """
    if text is None:
        return ""
    normalized = unicodedata.normalize("NFKC", str(text)).casefold()
    return "".join(
        ch for ch in normalized
        if not ch.isspace() and not unicodedata.category(ch).startswith("P")
    )


def normalized_query_set(queries: Optional[Sequence[Any]]) -> frozenset:
    """query 列表 → 归一化非空字符串集合（顺序/重复不影响签名）。"""
    signature = set()
    for query in queries or []:
        token = normalize_query_text(query)
        if token:
            signature.add(token)
    return frozenset(signature)


# ---- 输入适配（同时接受 DecompositionPlan 对象与反序列化 dict） --------------

def _plan_batch_attr(batch: Any, key: str, default: Any = "") -> Any:
    if isinstance(batch, dict):
        return batch.get(key, default)
    return getattr(batch, key, default)


def _query_texts(queries: Any) -> List[str]:
    texts: List[str] = []
    for query in queries or []:
        if isinstance(query, str):
            texts.append(query)
        elif isinstance(query, dict):
            texts.append(query.get("text", "") or "")
        else:
            texts.append(getattr(query, "text", "") or "")
    return texts


def _plan_batches(plan: Any) -> List[Any]:
    if plan is None:
        return []
    batches = getattr(plan, "batches", None)
    if batches is None and isinstance(plan, dict):
        batches = plan.get("batches")
    return list(batches) if isinstance(batches, list) else []


def _legacy_queries(legacy_batch: Any) -> List[str]:
    if isinstance(legacy_batch, dict):
        raw = legacy_batch.get("queries", [])
    else:
        raw = getattr(legacy_batch, "queries", [])
    return _query_texts(raw if isinstance(raw, list) else [])


def _legacy_layer_hint(legacy_batch: Any) -> str:
    """从旧批 description/title 推断层；不读可被伪造的数字 index。"""
    if isinstance(legacy_batch, dict):
        text = legacy_batch.get("description") or legacy_batch.get("title") or ""
    else:
        text = (getattr(legacy_batch, "description", "")
                or getattr(legacy_batch, "title", "") or "")
    return infer_layer(str(text))


# ---- 主映射器 --------------------------------------------------------------

def map_plan_batches_to_legacy(plan: Any, legacy_batches: Any) -> List[BatchMapping]:
    """为每个旧执行批位置返回且仅返回一条 :class:`BatchMapping`（含 ambiguous）。

    纯函数：相同输入必得相同输出，不读写文件、不使用随机数。
    """
    plan_batches = _plan_batches(plan)
    legacy: List[Any] = list(legacy_batches or [])
    total = len(legacy)
    mappings: List[Optional[BatchMapping]] = [None] * total

    # plan 侧 pb_ 稳定 id → plan 位置（pb_ 由模型保证唯一；首个胜出）。
    plan_index_by_bid: Dict[str, int] = {}
    for pi, plan_batch in enumerate(plan_batches):
        bid = _plan_batch_attr(plan_batch, "batch_id", "") or ""
        if bid and bid not in plan_index_by_bid:
            plan_index_by_bid[bid] = pi

    claimed_plan: Dict[int, int] = {}  # plan 位置 → 占用它的 legacy 位置

    def claim(li: int, pi: int, basis: str, confidence: float) -> None:
        plan_batch = plan_batches[pi]
        mappings[li] = BatchMapping(
            legacy_index=li,
            batch_id=_plan_batch_attr(plan_batch, "batch_id", "") or "",
            layer=_plan_batch_attr(plan_batch, "layer", "") or "",
            match_basis=basis,
            confidence=confidence,
        )
        claimed_plan[pi] = li

    # ---- 级别 1：plan_sourced（显式合法 pb_，1:1 占用） --------------------
    for li, legacy_batch in enumerate(legacy):
        bid = (legacy_batch.get("batch_id", "") or ""
               if isinstance(legacy_batch, dict) else "")
        if not bid:
            continue
        pi = plan_index_by_bid.get(bid)
        if pi is None:
            # 显式外键在计划中不存在：不静默改配，直接 ambiguous。
            mappings[li] = BatchMapping(
                legacy_index=li, layer=_legacy_layer_hint(legacy_batch),
                match_basis=MATCH_AMBIGUOUS, confidence=0.0,
                ambiguous_reason=f"unknown_batch_id:{bid}",
            )
            continue
        if pi in claimed_plan:
            mappings[li] = BatchMapping(
                legacy_index=li, layer=_legacy_layer_hint(legacy_batch),
                match_basis=MATCH_AMBIGUOUS, confidence=0.0,
                ambiguous_reason=f"duplicate_plan_sourced_batch_id:{bid}",
            )
            continue
        claim(li, pi, MATCH_PLAN_SOURCED, CONFIDENCE_PLAN_SOURCED)

    # ---- 级别 2：query_exact（双侧唯一的归一化集合签名） --------------------
    remaining_li = [i for i in range(total) if mappings[i] is None]
    remaining_pi = [pi for pi in range(len(plan_batches)) if pi not in claimed_plan]

    legacy_signature = {
        li: normalized_query_set(_legacy_queries(legacy[li])) for li in remaining_li
    }
    plan_signature = {
        pi: normalized_query_set(
            _query_texts(_plan_batch_attr(plan_batches[pi], "queries", [])))
        for pi in remaining_pi
    }
    legacy_sig_counts = Counter(legacy_signature.values())
    plan_sig_counts = Counter(plan_signature.values())

    for li in remaining_li:
        if mappings[li] is not None:
            continue
        signature = legacy_signature[li]
        if not signature:
            continue
        if legacy_sig_counts[signature] != 1 or plan_sig_counts.get(signature, 0) != 1:
            continue
        for pi in remaining_pi:
            if pi in claimed_plan:
                continue
            if plan_signature[pi] == signature:
                claim(li, pi, MATCH_QUERY_EXACT, CONFIDENCE_QUERY_EXACT)
                break

    # ---- 级别 3：layer_ordinal（层级分桶，桶内保序对齐） -------------------
    remaining_li = [i for i in range(total) if mappings[i] is None]
    remaining_pi = [pi for pi in range(len(plan_batches)) if pi not in claimed_plan]

    legacy_buckets: Dict[str, List[int]] = {}
    for li in remaining_li:
        layer = _legacy_layer_hint(legacy[li])
        legacy_buckets.setdefault(layer, []).append(li)  # 列表位置升序=保序

    plan_buckets: Dict[str, List[int]] = {}
    for pi in remaining_pi:
        plan_batch = plan_batches[pi]
        layer = _plan_batch_attr(plan_batch, "layer", "") or infer_layer(
            _plan_batch_attr(plan_batch, "title", ""))
        plan_buckets.setdefault(layer, []).append(pi)

    for layer, li_list in legacy_buckets.items():
        pi_list = plan_buckets.get(layer, [])
        if len(li_list) == len(pi_list):
            for li, pi in zip(li_list, pi_list):
                claim(li, pi, MATCH_LAYER_ORDINAL, CONFIDENCE_LAYER_ORDINAL)
        else:
            # 桶数量不等：无法唯一确定，整桶 ambiguous，稳定 reason 供证据/审计。
            for li in li_list:
                mappings[li] = BatchMapping(
                    legacy_index=li,
                    layer=layer,
                    match_basis=MATCH_AMBIGUOUS,
                    confidence=0.0,
                    ambiguous_reason=(
                        "layer_bucket_count_mismatch:"
                        f"layer={layer}:legacy={len(li_list)}:plan={len(pi_list)}"
                    ),
                )

    # 级别 3 的分桶循环覆盖所有剩余 legacy 位置（每项必属一个 layer 桶），
    # 因此 mappings 此刻已无 None；返回类型保持 List[BatchMapping]。
    return [m for m in mappings if m is not None]  # type: ignore[misc]


# ---- engine 侧身份化批视图（§3.6/§3.9 最小加法） ---------------------------

def build_identity_batch_view(
    batches: Any,
    plan: Any = None,
    mappings: Optional[Sequence[BatchMapping]] = None,
    *,
    substudy_id: str = "",
) -> List[Dict[str, Any]]:
    """返回带加法身份键的**浅拷贝**批 dict 视图，不修改源批、不改 queries。

    - ``plan is None`` 且未显式给 ``mappings``/``substudy_id`` 时，原样返回
      传入的 ``batches`` 对象（默认路径零变化，连拷贝都不做）；
    - 否则按映射为每批加法 ``batch_id``/``layer``/``substudy_id``：
      ambiguous 行的 ``batch_id`` 为空串（不伪造外键），``layer`` 取映射层
      （无法判定时为空串）。
    """
    if plan is None and mappings is None and not substudy_id:
        return batches

    source: List[Any] = list(batches or [])
    if mappings is None:
        mappings = map_plan_batches_to_legacy(plan, source)
    mapping_by_index = {m.legacy_index: m for m in mappings}

    view: List[Dict[str, Any]] = []
    for li, legacy_batch in enumerate(source):
        # 执行批契约恒为 dict（engine._parse_search_batches 产物）；非 mapping
        # 输入让 dict() 自然抛错，不新增不可能场景的防御分支。
        item = dict(legacy_batch)
        mapping = mapping_by_index.get(li)
        if mapping is not None:
            item["batch_id"] = mapping.batch_id
            item["layer"] = mapping.layer
        else:
            item.setdefault("batch_id", "")
            item.setdefault("layer", "")
        item["substudy_id"] = substudy_id or ""
        view.append(item)
    return view
