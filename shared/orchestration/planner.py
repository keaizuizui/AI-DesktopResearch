# -*- coding: utf-8 -*-
"""Phase 3 Step 4：三层超深度计划确定性编译器（计划 §3.4）。

职责（纯编排逻辑，不发请求、不读文件、不 import 桌面具体类）：

1. 把 Phase 2 :class:`shared.planning.model.DecompositionPlan` 的同一
   ``B`` 批 × ``R`` 轮矩阵**完整复制**给 macro/meso/micro 三层，各持深拷贝；
2. 生成稳定 ID（``ud_``/``ss_``）与 ``plan_``/``pb_``/``sc_`` 外键血缘；
3. 确定性合成每层 ``gptr_query`` 研究简报（无时钟/随机）；
4. 应用白名单层覆盖（rounds/iterations/granularity/enabled）并留审计；
5. 镜像桌面 ``engine._build_search_batches_from_framework`` 的实体分组，
   离线编译 ent 模板；hybrid 本期仅保留枚举并显式返回未启用结果；
6. 40 页软门关闭时保留三层预览但标记 ``gate_blocked``/不可执行。
"""

import copy
import uuid
from typing import Any, Dict, List, Optional

from shared.planning.model import DecompositionPlan

from .gate import GateDecision
from .model import (
    GRANULARITY_BATCH,
    GRANULARITY_LAYER,
    GRANULARITY_NONE,
    LAYER_CN_NAMES,
    LAYER_DISPLAY_ORDER,
    LAYER_EXECUTION_ORDER,
    LAYER_STATUS_SKIPPED,
    TEMPLATE_ENT,
    TEMPLATE_HYBRID,
    TEMPLATE_PANO,
    VALID_GRANULARITY,
    VALID_TEMPLATES,
    BatchMapping,  # re-exported for callers that import from planner
    LayerRunPlan,
    MatrixSpec,
    UltraDepthPlan,
)

PLANNER_VERSION = "1.0.0"

#: 层覆盖允许键白名单（计划 Step4 action 4）；其它键记录错误并拒绝。
_ALLOWED_OVERRIDE_KEYS = {"rounds", "iterations", "granularity", "enabled"}

#: 各层简报的固定综合要求（确定性文本，三层两两不同）。
_LAYER_BRIEF_INSTRUCTIONS = {
    "macro": "从宏观总量、政策与监管、市场规模与大盘趋势、外部环境情景的视角综合；"
             "区分已证实事实、推断与待补证据。",
    "meso": "从中观产业链结构、上下游议价、竞争格局、品牌与价格带、渠道结构的视角综合；"
            "标注各批次证据之间的交叉与冲突。",
    "micro": "从微观消费者画像与需求、动销与复购、成本与供应链、渠道终端执行的视角综合；"
             "保留可回溯到具体批次/查询的证据点。",
    "entity": "逐企业/实体做广度覆盖：主体身份、主营业务、区域与渠道、关键事实与来源；"
              "每个实体查询独立成组，避免组内丢企业。",
}


# ---- ID/视图辅助 -----------------------------------------------------------

def _new_ultra_plan_id() -> str:
    return "ud_" + uuid.uuid4().hex[:10]


def default_substudy_id(layer: str, ultra_plan_id: str) -> str:
    """确定性 substudy id：``ss_<layer>_<ultra_plan_short>``（resume 稳定）。"""
    short = ultra_plan_id[3:] if ultra_plan_id.startswith("ud_") else ultra_plan_id
    return f"ss_{layer}_{short}"


def _query_text(q: Any) -> str:
    if isinstance(q, str):
        return q
    if isinstance(q, dict):
        return str(q.get("text") or q.get("query") or "")
    return str(getattr(q, "text", "") or "")


def _query_id(q: Any) -> str:
    if isinstance(q, dict):
        return str(q.get("query_id") or "")
    return str(getattr(q, "query_id", "") or "")


def _batch_view(batch: Any) -> Dict[str, Any]:
    """把 PlanBatch 对象或其 dict 形态归一为可 JSON 化的批视图（不丢查询）。"""
    if isinstance(batch, dict):
        queries = batch.get("queries") or []
        return {
            "batch_id": batch.get("batch_id") or "",
            "index": batch.get("index") or 0,
            "title": batch.get("title") or "",
            "layer": batch.get("layer") or "",
            "queries": [_query_text(q) for q in queries],
            "query_ids": [_query_id(q) for q in queries],
        }
    queries = list(getattr(batch, "queries", []) or [])
    return {
        "batch_id": getattr(batch, "batch_id", "") or "",
        "index": getattr(batch, "index", 0) or 0,
        "title": getattr(batch, "title", "") or "",
        "layer": getattr(batch, "layer", "") or "",
        "queries": [_query_text(q) for q in queries],
        "query_ids": [_query_id(q) for q in queries],
    }


# ---- 确定性简报合成 ---------------------------------------------------------

def build_layer_brief(
    layer: str,
    batches: List[Dict[str, Any]],
    *,
    template_role: str = "",
    template: str = TEMPLATE_PANO,
) -> str:
    """把一层的批视图矩阵合成为稳定的 GPTR/离线研究简报字符串。

    纯字符串拼接：无时间戳、无随机、无 IO；同输入逐字节一致。
    """
    cn = LAYER_CN_NAMES.get(layer, layer)
    role = template_role or f"{template}.{layer}"
    lines: List[str] = []
    lines.append(f"【超深度子研究简报】层级={cn}（{layer}）；模板角色={role}")
    lines.append("一、子研究定位")
    lines.append(
        "本简报由 Phase 3 planner 从同一父分解计划矩阵确定性合成，完整覆盖本层承担的"
        "全部批次与查询要素；文本不含运行时时间戳或随机标识，可用于 resume 比对。"
    )
    lines.append(f"二、完整复制的批次×查询矩阵（B={len(batches)}）")
    for pos, batch in enumerate(batches, start=1):
        bid = batch.get("batch_id") or ""
        title = batch.get("title") or ""
        blayer = batch.get("layer") or ""
        lines.append(f"批次 {pos}/{len(batches)}：{bid}｜{title}（批层级：{blayer}）")
        for qi, query in enumerate(batch.get("queries") or [], start=1):
            lines.append(f"  {qi}. {query}")
    lines.append(f"三、{cn}层综合要求")
    lines.append(_LAYER_BRIEF_INSTRUCTIONS.get(layer, "按父分解计划批次完成本层综合。"))
    lines.append(
        "四、关联纪律：跨产物 join 必须使用 batch_id（pb_）/substudy_id/plan_id，"
        "禁止使用 0/1 基位置裸 join；证据需可回溯到具体批次与查询。"
    )
    return "\n".join(lines)


# ---- ent 分组（镜像 engine._build_search_batches_from_framework） -----------

def _entity_name(entity: Any) -> str:
    if isinstance(entity, str):
        return entity
    if isinstance(entity, dict):
        return str(entity.get("name") or entity.get("entity_name") or "").strip()
    return str(getattr(entity, "name", "") or "").strip()


def group_entities(
    entities: List[Any],
    *,
    industry: str = "",
    small_max: int = 8,
    mid_max: int = 30,
    mid_size: int = 7,
    large_size: int = 5,
) -> List[Dict[str, Any]]:
    """按 engine L6579-6591 同规则把实体清单切成搜索批/实体组。

    - 0 家：``[]``（engine 走预设批，不属于实体广度编译）；
    - 1–8 家：单批「全部企业」，query=``<企业> <行业>``；
    - 9–30 家：每组 7 家，描述 ``企业组N(k家)``；
    - >30 家：每组 5 家，query 追加 ``商业模式``（engine 另截 [:8]，组内≤5 不触发）。
    """
    names = [n for n in (_entity_name(e) for e in (entities or [])) if n]
    total = len(names)
    if total == 0:
        return []

    def q(name: str, suffix: str = "") -> str:
        return " ".join(part for part in (name, industry, suffix) if part)

    groups: List[Dict[str, Any]] = []
    if total <= small_max:
        queries = [q(n) for n in names]
        groups.append({
            "index": 1, "description": "全部企业", "size": total,
            "members": names, "queries": queries, "strategy": "single_batch",
        })
    elif total <= mid_max:
        for i in range(0, total, mid_size):
            grp = names[i:i + mid_size]
            idx = i // mid_size + 1
            groups.append({
                "index": idx,
                "description": f"企业组{idx}({len(grp)}家)",
                "size": len(grp), "members": grp,
                "queries": [q(n) for n in grp], "strategy": "group7",
            })
    else:
        for i in range(0, total, large_size):
            grp = names[i:i + large_size]
            idx = i // large_size + 1
            queries = [q(n, "商业模式") for n in grp][:8]
            groups.append({
                "index": idx,
                "description": f"企业组{idx}({len(grp)}家)",
                "size": len(grp), "members": grp,
                "queries": queries, "strategy": "group5",
            })
    return groups


# ---- 统计/目标枚举 ---------------------------------------------------------

def compute_totals(plan: UltraDepthPlan) -> Dict[str, int]:
    """计算层运行数、矩阵批数、本地轮次总数与 GPTR run 总数（§3.4 口径）。"""
    total_layer_runs = len(plan.layers)
    total_matrix_batches = 0
    total_local_rounds = 0
    total_gptr_runs = 0
    for lr in plan.layers:
        matrix = lr.matrix
        if matrix is None:
            continue
        b_count = len(matrix.batches)
        total_matrix_batches += b_count
        total_local_rounds += b_count * max(int(matrix.local_query_rounds or 0), 0)
        # 被 enabled=False 跳过的层不产生 GPTR run（矩阵仍保留为预览）。
        if lr.status == LAYER_STATUS_SKIPPED:
            continue
        if matrix.granularity == GRANULARITY_LAYER:
            total_gptr_runs += 1
        elif matrix.granularity == GRANULARITY_BATCH:
            total_gptr_runs += b_count
        elif matrix.granularity == GRANULARITY_NONE:
            total_gptr_runs += 0
    return {
        "total_layer_runs": total_layer_runs,
        "total_matrix_batches": total_matrix_batches,
        "total_local_rounds": total_local_rounds,
        "total_gptr_runs": total_gptr_runs,
    }


def iter_gptr_targets(plan: UltraDepthPlan) -> List[Dict[str, Any]]:
    """枚举实际 GPTR 目标（Step 8 runner 消费；离线测试用）。

    - layer 粒度：每层 1 个目标（``batch_id=""``）；
    - batch 粒度：每个 (层, pb_ 批) 1 个目标，保证唯一 (substudy_id, batch_id)；
    - none 粒度/skipped 层：不枚举。
    """
    targets: List[Dict[str, Any]] = []
    for lr in plan.layers:
        if lr.status == LAYER_STATUS_SKIPPED or lr.matrix is None:
            continue
        if lr.matrix.granularity == GRANULARITY_LAYER:
            targets.append({
                "substudy_id": lr.substudy_id, "layer": lr.layer,
                "batch_id": "", "template_role": lr.template_role,
                "gptr_query": lr.gptr_query,
            })
        elif lr.matrix.granularity == GRANULARITY_BATCH:
            for batch in lr.matrix.batches:
                targets.append({
                    "substudy_id": lr.substudy_id, "layer": lr.layer,
                    "batch_id": batch.get("batch_id", ""),
                    "template_role": lr.template_role,
                    "gptr_query": lr.gptr_query,
                })
    return targets


# ---- 主编译入口 ------------------------------------------------------------

def _coerce_plan(decomp_plan: Any) -> Optional[DecompositionPlan]:
    if decomp_plan is None:
        return None
    if isinstance(decomp_plan, DecompositionPlan):
        return decomp_plan
    if isinstance(decomp_plan, dict):
        return DecompositionPlan.from_dict(decomp_plan)
    raise TypeError("compile_ultra_plan expects DecompositionPlan/dict/None")


def _resolve_gate(gate: Any) -> Optional[GateDecision]:
    if gate is None or isinstance(gate, GateDecision):
        return gate
    if isinstance(gate, dict):
        return GateDecision.from_dict(gate)
    return None


def _apply_layer_overrides(
    plan: UltraDepthPlan,
    layers: List[LayerRunPlan],
    overrides: Optional[Dict[str, Dict[str, Any]]],
) -> None:
    if not overrides:
        return
    by_layer = {lr.layer: lr for lr in layers}
    for target, raw_override in overrides.items():
        audit: Dict[str, Any] = {"layer": target, "applied": {}, "rejected": []}
        lr = by_layer.get(target)
        if lr is None or lr.matrix is None:
            plan.errors.append(f"unknown_layer_override_target: layer={target}")
            audit["rejected"].append("target_layer_missing")
            plan.layer_overrides_audit.append(audit)
            continue
        if not isinstance(raw_override, dict):
            plan.errors.append(f"invalid_layer_override_value: layer={target} value={raw_override!r}")
            audit["rejected"].append("override_not_mapping")
            plan.layer_overrides_audit.append(audit)
            continue
        for key, value in raw_override.items():
            if key not in _ALLOWED_OVERRIDE_KEYS:
                audit["rejected"].append(key)
                plan.errors.append(
                    f"illegal_layer_override_key: layer={target} key={key!r} "
                    f"allowed={sorted(_ALLOWED_OVERRIDE_KEYS)}")
                continue
            if key == "rounds":
                lr.matrix.local_query_rounds = int(value)
                audit["applied"]["rounds"] = int(value)
            elif key == "iterations":
                lr.matrix.gptr_iterations = value if value is None else int(value)
                audit["applied"]["iterations"] = lr.matrix.gptr_iterations
            elif key == "granularity":
                if value not in VALID_GRANULARITY:
                    audit["rejected"].append("granularity:%r" % (value,))
                    plan.errors.append(
                        f"invalid_layer_override_granularity: layer={target} value={value!r}")
                    continue
                lr.matrix.granularity = value
                audit["applied"]["granularity"] = value
            elif key == "enabled":
                enabled = bool(value)
                if enabled:
                    lr.status = "planned"
                    lr.stats["enabled"] = True
                else:
                    lr.status = LAYER_STATUS_SKIPPED
                    lr.stats["enabled"] = False
                audit["applied"]["enabled"] = enabled
        plan.layer_overrides_audit.append(audit)


def compile_ultra_plan(
    decomp_plan: Any = None,
    *,
    task_id: str = "",
    plan_id: str = "",
    ultra_plan_id: str = "",
    template: str = TEMPLATE_PANO,
    granularity: str = GRANULARITY_LAYER,
    local_query_rounds: Optional[int] = None,
    gptr_iterations: Optional[int] = None,
    gate: Any = None,
    layer_overrides: Optional[Dict[str, Dict[str, Any]]] = None,
    entities: Optional[List[Any]] = None,
    industry: str = "",
    budget: Optional[Dict[str, Any]] = None,
    resume_strategy: str = "skip_completed",
    created_at: str = "",
    parent_substudy_id: Optional[str] = None,
) -> UltraDepthPlan:
    """确定性编译三层超深度计划；任何分支都返回 :class:`UltraDepthPlan`。"""
    dp = _coerce_plan(decomp_plan)
    gate_decision = _resolve_gate(gate)

    if not ultra_plan_id:
        ultra_plan_id = _new_ultra_plan_id()
    if not plan_id and dp is not None:
        plan_id = dp.plan_id
    if not task_id and dp is not None:
        task_id = dp.task_id

    # R 轮解析：显式参数 > Phase2 plan.local_query_rounds > 保守默认 2。
    if local_query_rounds is not None:
        rounds = int(local_query_rounds)
    elif dp is not None and dp.local_query_rounds is not None:
        rounds = int(dp.local_query_rounds)
    else:
        rounds = 2
    if gptr_iterations is not None:
        gptr_iters: Optional[int] = int(gptr_iterations)
    elif dp is not None:
        gptr_iters = dp.gptr_iterations
    else:
        gptr_iters = None

    errors: List[str] = []
    if template not in VALID_TEMPLATES:
        errors.append(f"invalid_template_fallback_pano: {template!r}")
        template = TEMPLATE_PANO
    if granularity not in VALID_GRANULARITY:
        errors.append(f"invalid_granularity_fallback_layer: {granularity!r}")
        granularity = GRANULARITY_LAYER

    parent = parent_substudy_id
    if parent is None:
        parent = dp.substudy_ids[0] if (dp is not None and dp.substudy_ids) else ""

    parser_versions = {
        "phase3_orchestration_planner": PLANNER_VERSION,
        "phase2_heading_parser": getattr(dp, "parser_version", "") or "1.0.0",
    }
    base_resume = {
        "strategy": resume_strategy,
        "completed_substudy_ids": [],
        "seed_sources": [],
    }

    # ---- hybrid：本期显式未启用（G3-MODE=M2），不静默编译 3+N 层 ----------
    if template == TEMPLATE_HYBRID:
        errors.append(
            "template_not_enabled: hybrid 模板本期仅保留枚举（G3-MODE=M2），"
            "planner 不编译 3+N 层；待 ent 离线验证后另行启用")
        return UltraDepthPlan(
            ultra_plan_id=ultra_plan_id, plan_id=plan_id, task_id=task_id,
            template=TEMPLATE_HYBRID, gate=gate_decision,
            matrix_defaults=None, layers=[], batch_mapping=[],
            budget=dict(budget or {}), resume=base_resume, created_at=created_at,
            parser_versions=parser_versions,
            parent_substudy_id=parent,
            lineage={"parent_substudy_id": parent, "template": TEMPLATE_HYBRID},
            totals={"total_layer_runs": 0, "total_matrix_batches": 0,
                    "total_local_rounds": 0, "total_gptr_runs": 0},
            layer_overrides_audit=[], errors=errors,
            status="template_not_enabled", executable=False,
        )

    # ---- ent：实体广度分组编译（离线；每组成一个 entity 子研究） -----------
    layers: List[LayerRunPlan] = []
    matrix_defaults: Optional[MatrixSpec] = None
    if template == TEMPLATE_ENT:
        groups = group_entities(entities or [], industry=industry)
        if not groups:
            # [Phase3 F6 修复] 零实体不得静默编译为可执行空层计划。
            errors.append("ent_template_requires_entities")
            return UltraDepthPlan(
                ultra_plan_id=ultra_plan_id, plan_id=plan_id, task_id=task_id,
                template=TEMPLATE_ENT, gate=gate_decision,
                matrix_defaults=None, layers=[], batch_mapping=[],
                budget=dict(budget or {}), resume=base_resume,
                created_at=created_at, parser_versions=parser_versions,
                parent_substudy_id=parent,
                lineage={"parent_substudy_id": parent, "template": TEMPLATE_ENT},
                totals={"total_layer_runs": 0, "total_matrix_batches": 0,
                        "total_local_rounds": 0, "total_gptr_runs": 0},
                layer_overrides_audit=[], errors=errors,
                status="template_not_enabled", executable=False,
            )
        matrix_defaults = MatrixSpec(
            batches=[], local_query_rounds=rounds,
            gptr_iterations=gptr_iters, granularity=granularity)
        short = ultra_plan_id[3:] if ultra_plan_id.startswith("ud_") else ultra_plan_id
        for group in groups:
            view = {
                "batch_id": f"pb_ent_g{group['index']:02d}",
                "index": 1,
                "title": group["description"],
                "layer": "entity",
                "queries": list(group["queries"]),
                "query_ids": [],
            }
            matrix = MatrixSpec(
                batches=[copy.deepcopy(view)], local_query_rounds=rounds,
                gptr_iterations=gptr_iters, granularity=granularity)
            ssid = f"ss_ent_g{group['index']}_{short}"
            role = f"ent.group.{group['index']}"
            layers.append(LayerRunPlan(
                substudy_id=ssid, layer="entity",
                title=f"实体广度·{group['description']}",
                template_role=role,
                gptr_query=build_layer_brief("entity", [view], template_role=role),
                matrix=matrix, depends_on=[], status="planned",
                execution_order=group["index"],
                stats={
                    "entity_count": group["size"],
                    "strategy": group["strategy"],
                    "members": list(group["members"]),
                },
            ))
    else:
        # ---- pano：三层各完整复制同一 B 批 × R 轮矩阵 ---------------------
        if dp is None or not dp.batches:
            errors.append("pano_template_requires_decomposition_plan_with_batches")
            return UltraDepthPlan(
                ultra_plan_id=ultra_plan_id, plan_id=plan_id, task_id=task_id,
                template=TEMPLATE_PANO, gate=gate_decision,
                matrix_defaults=None, layers=[], batch_mapping=[],
                budget=dict(budget or {}), resume=base_resume, created_at=created_at,
                parser_versions=parser_versions, parent_substudy_id=parent,
                lineage={"parent_substudy_id": parent},
                totals={"total_layer_runs": 0, "total_matrix_batches": 0,
                        "total_local_rounds": 0, "total_gptr_runs": 0},
                errors=errors, status="draft", executable=False,
            )

        views = [_batch_view(b) for b in dp.batches]
        matrix_defaults = MatrixSpec(
            batches=copy.deepcopy(views), local_query_rounds=rounds,
            gptr_iterations=gptr_iters, granularity=granularity)

        exec_order = {layer: i + 1 for i, layer in enumerate(LAYER_EXECUTION_ORDER)}
        for layer in LAYER_DISPLAY_ORDER:  # macro, meso, micro（展示序存储）
            ssid = default_substudy_id(layer, ultra_plan_id)
            role = f"pano.{layer}"
            layers.append(LayerRunPlan(
                substudy_id=ssid, layer=layer,
                title=f"{LAYER_CN_NAMES[layer]}层超深度子研究",
                template_role=role,
                gptr_query=build_layer_brief(layer, views, template_role=role),
                matrix=MatrixSpec(
                    batches=copy.deepcopy(views), local_query_rounds=rounds,
                    gptr_iterations=gptr_iters, granularity=granularity),
                depends_on=[], status="planned",
                execution_order=exec_order[layer],
            ))

        # 自底向上依赖：meso 依赖 micro，macro 依赖 meso（§3.8）。
        ss_by_layer = {lr.layer: lr.substudy_id for lr in layers}
        for lr in layers:
            if lr.layer == "meso":
                lr.depends_on = [ss_by_layer["micro"]]
            elif lr.layer == "macro":
                lr.depends_on = [ss_by_layer["meso"]]

    plan = UltraDepthPlan(
        ultra_plan_id=ultra_plan_id, plan_id=plan_id, task_id=task_id,
        template=template, gate=gate_decision,
        matrix_defaults=matrix_defaults, layers=layers, batch_mapping=[],
        budget=dict(budget or {}), resume=base_resume, created_at=created_at,
        parser_versions=parser_versions, parent_substudy_id=parent,
        lineage={"parent_substudy_id": parent, "template": template},
        errors=errors, status="compiled", executable=True,
    )

    _apply_layer_overrides(plan, layers, layer_overrides)

    totals = compute_totals(plan)
    plan.totals = totals
    if budget is None:
        plan.budget = {
            "planned_layer_runs": totals["total_layer_runs"],
            "planned_gptr_runs": totals["total_gptr_runs"],
            "planned_local_rounds": totals["total_local_rounds"],
            "real_spend_authorized": False,
            "spend_note": "G3-SPEND=CONDITIONAL；A/B 段仅 fake/离线，无真实 DeepSeek/博查/GPTR 请求",
        }

    # 软门关闭：保留三层预览，但整计划不可执行（Step 8 runner 必须停）。
    if gate_decision is not None and not gate_decision.enabled:
        plan.status = "gate_blocked"
        plan.executable = False
    else:
        plan.status = "compiled"
        plan.executable = True

    return plan
