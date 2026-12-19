#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 3 Step 4（2/2）：三层矩阵完整复制、ID/外键、层序、覆盖审计、
gate 预览、ent 分组与 hybrid 未启用的 TDD。

口径（计划 §2.1/§3.4/Step4）：
- 三层（macro/meso/micro）各持有同一 B 批 × R 轮矩阵的独立深拷贝；
- B=2/R=3/G=3 时 total_local_rounds = 3*B*R = 18；layer 粒度 GPTR run=3；
- ID：ud_/ss_ 新前缀，plan_/pb_/sc_ 外键原样保留；
- 纯函数确定性：同输入两次 build_layer_brief 逐字节相同，无时间/随机。
"""

import sys
from pathlib import Path

import pytest  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.orchestration.gate import evaluate_ultra_gate  # noqa: E402
from shared.orchestration.model import (  # noqa: E402
    GRANULARITY_BATCH,
    GRANULARITY_NONE,
    TEMPLATE_ENT,
    TEMPLATE_HYBRID,
    TEMPLATE_PANO,
    UltraDepthPlan,
)
from shared.orchestration.planner import (  # noqa: E402
    _batch_view,
    build_layer_brief,
    compile_ultra_plan,
    compute_totals,
    group_entities,
    iter_gptr_targets,
)
from shared.planning.model import (  # noqa: E402
    DecompositionPlan,
    PlanBatch,
    PlanQuery,
)


def _q(prefix, n=3):
    return [PlanQuery(text=f"{prefix}-查询词-{i}", ordinal=i) for i in range(1, n + 1)]


def _plan(n_batches=2, rounds=3, gptr_iters=3, batch_queries=3):
    layers = ["macro", "meso", "micro", "cross", "entity"]
    batches = []
    for i in range(n_batches):
        batches.append(PlanBatch(
            index=i + 1,
            title=f"【批次{i + 1}】{layers[i % len(layers)]}层标题{i + 1}",
            layer=layers[i % len(layers)],
            queries=_q(f"b{i + 1}", batch_queries),
            batch_id=f"pb_{i + 1:04d}",
        ))
    return DecompositionPlan(
        plan_id="plan_test0001", task_id="demo-task", batches=batches,
        local_query_rounds=rounds, gptr_iterations=gptr_iters,
        substudy_ids=["ss_main_01"],
    )


# ---- 三层结构/顺序 ---------------------------------------------------------

def test_compile_pano_has_three_layers_in_display_order():
    plan = compile_ultra_plan(_plan(), ultra_plan_id="ud_demo0001")
    assert isinstance(plan, UltraDepthPlan)
    assert plan.template == TEMPLATE_PANO
    assert [lr.layer for lr in plan.layers] == ["macro", "meso", "micro"]
    assert [lr.substudy_id for lr in plan.layers] == [
        "ss_macro_demo0001", "ss_meso_demo0001", "ss_micro_demo0001"]
    assert all(lr.status == "planned" for lr in plan.layers)


def test_execution_order_and_bottom_up_depends_on_wiring():
    plan = compile_ultra_plan(_plan(), ultra_plan_id="ud_demo0001")
    by_layer = {lr.layer: lr for lr in plan.layers}
    assert by_layer["micro"].execution_order == 1
    assert by_layer["meso"].execution_order == 2
    assert by_layer["macro"].execution_order == 3
    assert by_layer["micro"].depends_on == []
    assert by_layer["meso"].depends_on == ["ss_micro_demo0001"]
    assert by_layer["macro"].depends_on == ["ss_meso_demo0001"]


# ---- 矩阵完整复制与隔离 ----------------------------------------------------

def test_each_layer_copies_same_b_batches_and_r_rounds():
    dp = _plan(n_batches=2, rounds=3, gptr_iters=3)
    plan = compile_ultra_plan(dp, ultra_plan_id="ud_demo0001")
    for lr in plan.layers:
        m = lr.matrix
        assert m is not None
        assert m.local_query_rounds == 3
        assert m.gptr_iterations == 3
        assert [b["batch_id"] for b in m.batches] == ["pb_0001", "pb_0002"]
        assert [b["index"] for b in m.batches] == [1, 2]
        # 查询文本完整复制（每批 3 条）。
        assert [len(b["queries"]) for b in m.batches] == [3, 3]
        assert m.batches[0]["queries"][0] == "b1-查询词-1"


def test_matrix_copies_are_deep_independent():
    plan = compile_ultra_plan(_plan(), ultra_plan_id="ud_iso0001")
    macro = plan.layers[0]
    meso = plan.layers[1]
    # 修改 macro 层矩阵不得影响 meso/micro 与 plan.matrix_defaults。
    macro.matrix.batches[0]["queries"].append("INJECTED")
    macro.matrix.batches[0]["batch_id"] = "pb_TAMPERED"
    assert "INJECTED" not in meso.matrix.batches[0]["queries"]
    assert meso.matrix.batches[0]["batch_id"] == "pb_0001"
    assert plan.matrix_defaults.batches[0]["batch_id"] == "pb_0001"
    micro = next(lr for lr in plan.layers if lr.layer == "micro")
    assert micro.matrix.batches[0]["batch_id"] == "pb_0001"


# ---- 统计口径 18 / 3 -------------------------------------------------------

def test_totals_B2_R3_G3_local_18_gptr_layer_3():
    plan = compile_ultra_plan(_plan(2, 3, 3), ultra_plan_id="ud_cnt0001")
    totals = compute_totals(plan)
    assert totals["total_layer_runs"] == 3
    assert totals["total_matrix_batches"] == 6  # 3 层 × B=2
    assert totals["total_local_rounds"] == 18  # 3 × B × R = 3*2*3
    assert totals["total_gptr_runs"] == 3      # granularity=layer：每层 1 run
    assert plan.totals["total_local_rounds"] == 18
    targets = iter_gptr_targets(plan)
    assert [t["substudy_id"] for t in targets] == [
        "ss_macro_cnt0001", "ss_meso_cnt0001", "ss_micro_cnt0001"]
    assert all(t["batch_id"] == "" for t in targets)


@pytest.mark.parametrize("rounds,expected_local", [(2, 12), (3, 18)])
def test_local_round_counts_parametrized(rounds, expected_local):
    plan = compile_ultra_plan(_plan(2, rounds, None), ultra_plan_id="ud_rnd0001")
    assert compute_totals(plan)["total_local_rounds"] == expected_local


def test_granularity_batch_binds_unique_substudy_batch_pairs():
    plan = compile_ultra_plan(
        _plan(2, 3, 3), ultra_plan_id="ud_batch01", granularity=GRANULARITY_BATCH)
    totals = compute_totals(plan)
    assert totals["total_gptr_runs"] == 6  # 3 层 × B=2
    targets = iter_gptr_targets(plan)
    pairs = [(t["substudy_id"], t["batch_id"]) for t in targets]
    assert len(pairs) == 6 and len(set(pairs)) == 6
    # 每个 pb_ 在三层各出现一次（同一批被三层完整复制）。
    for bid in ("pb_0001", "pb_0002"):
        bound_layers = sorted(t["layer"] for t in targets if t["batch_id"] == bid)
        assert bound_layers == ["macro", "meso", "micro"]


def test_granularity_none_zero_gptr_but_matrix_intact():
    plan = compile_ultra_plan(
        _plan(2, 3, 3), ultra_plan_id="ud_none001", granularity=GRANULARITY_NONE)
    assert compute_totals(plan)["total_gptr_runs"] == 0
    # 本地矩阵仍完整（R 轮本地扩展不依赖 GPTR 粒度）。
    assert compute_totals(plan)["total_local_rounds"] == 18
    assert iter_gptr_targets(plan) == []


# ---- gptr_query 确定性合成 -------------------------------------------------

def test_build_layer_brief_is_deterministic():
    dp = _plan()
    views = [_batch_view(x) for x in dp.batches]
    a = build_layer_brief("micro", views, template_role="pano.micro")
    b = build_layer_brief("micro", views, template_role="pano.micro")
    assert a == b
    assert "微观" in a and "pano.micro" in a


def test_three_layer_briefs_pairwise_distinct_and_contain_queries():
    plan = compile_ultra_plan(_plan(), ultra_plan_id="ud_brief01")
    briefs = {lr.layer: lr.gptr_query for lr in plan.layers}
    assert len(set(briefs.values())) == 3
    assert "宏观" in briefs["macro"] and "中观" in briefs["meso"] and "微观" in briefs["micro"]
    for lr in plan.layers:
        # 每层简报都包含同一 B 批的 batch_id 与查询要素。
        assert "pb_0001" in lr.gptr_query and "pb_0002" in lr.gptr_query
        assert "b1-查询词-1" in lr.gptr_query
        assert "b2-查询词-3" in lr.gptr_query


def test_compiled_gptr_query_present_on_every_layer():
    plan = compile_ultra_plan(_plan(), ultra_plan_id="ud_q000001")
    for lr in plan.layers:
        assert lr.gptr_query.strip()
        assert lr.template_role == f"pano.{lr.layer}"


# ---- 外键/血缘 -------------------------------------------------------------

def test_foreign_keys_preserved_plan_and_parent_substudy():
    dp = _plan()
    plan = compile_ultra_plan(dp, ultra_plan_id="ud_fk00001")
    assert plan.plan_id == "plan_test0001"
    assert plan.task_id == "demo-task"
    assert plan.parent_substudy_id == "ss_main_01"
    assert plan.lineage["parent_substudy_id"] == "ss_main_01"
    assert plan.matrix_defaults.batches[0]["batch_id"] == "pb_0001"


def test_compile_accepts_plan_dict_like_json_fixture():
    dp = _plan()
    plan = compile_ultra_plan(dp.to_dict(), ultra_plan_id="ud_dict001")
    assert plan.plan_id == "plan_test0001"
    assert len(plan.layers) == 3
    assert plan.matrix_defaults.batches[1]["batch_id"] == "pb_0002"


# ---- 层覆盖：白名单/隔离/审计 ----------------------------------------------

def test_layer_override_rounds_only_affects_target_layer():
    plan = compile_ultra_plan(
        _plan(2, 3, 3), ultra_plan_id="ud_ovr0001",
        layer_overrides={"micro": {"rounds": 5}})
    by = {lr.layer: lr for lr in plan.layers}
    assert by["micro"].matrix.local_query_rounds == 5
    assert by["macro"].matrix.local_query_rounds == 3
    assert by["meso"].matrix.local_query_rounds == 3
    # 审计留痕。
    audit = [a for a in plan.layer_overrides_audit if a["layer"] == "micro"][0]
    assert audit["applied"]["rounds"] == 5
    assert audit["rejected"] == []


def test_layer_override_illegal_key_recorded_without_raising():
    plan = compile_ultra_plan(
        _plan(), ultra_plan_id="ud_badovr1",
        layer_overrides={"macro": {"rounds": 4, "hack": True}})
    audit = [a for a in plan.layer_overrides_audit if a["layer"] == "macro"][0]
    assert "hack" in audit["rejected"]
    assert any("illegal_layer_override_key" in e and "hack" in e for e in plan.errors)
    # 合法键仍应用，非法键不影响其它值。
    macro = next(lr for lr in plan.layers if lr.layer == "macro")
    assert macro.matrix.local_query_rounds == 4


def test_layer_override_enabled_false_marks_skipped_and_audited():
    plan = compile_ultra_plan(
        _plan(), ultra_plan_id="ud_skip001",
        layer_overrides={"meso": {"enabled": False}})
    meso = next(lr for lr in plan.layers if lr.layer == "meso")
    assert meso.status == "skipped"
    assert meso.stats.get("enabled") is False
    # 其它层仍 planned。
    assert [lr.status for lr in plan.layers if lr.layer != "meso"] == ["planned", "planned"]
    assert any(a["layer"] == "meso" and a["applied"].get("enabled") is False
               for a in plan.layer_overrides_audit)


# ---- gate 集成：关闭时保留预览但不可执行 ------------------------------------

def test_gate_disabled_produces_blocked_preview_not_executable():
    gate = evaluate_ultra_gate(mode="off", target_pages=100)
    plan = compile_ultra_plan(_plan(), ultra_plan_id="ud_gate001", gate=gate)
    assert plan.executable is False
    assert plan.status == "gate_blocked"
    # 推荐固定策略：仍编译三层预览，供用户改参后 resume，不静默丢矩阵。
    assert len(plan.layers) == 3
    assert plan.gate.outcome == "disabled_off"


def test_gate_eligible_or_none_is_executable():
    gate = evaluate_ultra_gate(mode="auto", target_pages=40)
    p1 = compile_ultra_plan(_plan(), ultra_plan_id="ud_gate002", gate=gate)
    assert p1.executable is True and p1.status == "compiled"
    p2 = compile_ultra_plan(_plan(), ultra_plan_id="ud_gate003", gate=None)
    assert p2.executable is True and p2.status == "compiled"


# ---- ent 模板分组（镜像 engine L6579-6591） --------------------------------

def test_ent_grouping_12_entities_7_5_and_query_format():
    names = [f"企业{i:02d}" for i in range(1, 13)]
    groups = group_entities(names, industry="调味品")
    assert [g["size"] for g in groups] == [7, 5]
    assert groups[0]["description"] == "企业组1(7家)"
    assert groups[1]["description"] == "企业组2(5家)"
    # 每组 query 形如 "<企业> <行业>"。
    assert groups[0]["queries"][0] == "企业01 调味品"
    assert all(q.endswith(" 调味品") for g in groups for q in g["queries"])
    # 编译为 2 个 entity LayerRun。
    plan = compile_ultra_plan(
        None, template=TEMPLATE_ENT, entities=names, industry="调味品",
        ultra_plan_id="ud_ent0001", plan_id="plan_ent01", task_id="demo-task")
    assert [lr.layer for lr in plan.layers] == ["entity", "entity"]
    assert [lr.substudy_id for lr in plan.layers] == [
        "ss_ent_g1_ent0001", "ss_ent_g2_ent0001"]
    assert "企业01 调味品" in plan.layers[0].gptr_query
    assert plan.totals["total_layer_runs"] == 2


def test_ent_grouping_boundaries_8_single_and_31_large():
    g8 = group_entities([f"E{i}" for i in range(8)], industry="酒")
    assert len(g8) == 1 and g8[0]["description"] == "全部企业" and g8[0]["size"] == 8
    g31 = group_entities([f"E{i}" for i in range(31)], industry="酒")
    assert [g["size"] for g in g31] == [5, 5, 5, 5, 5, 5, 1]
    # >30 分支 query 追加「商业模式」（镜像 engine L6591）。
    assert g31[0]["queries"][0].endswith("酒 商业模式")


# ---- hybrid：枚举保留但本期未启用 ------------------------------------------

def test_hybrid_template_explicit_not_enabled():
    plan = compile_ultra_plan(
        _plan(), template=TEMPLATE_HYBRID, ultra_plan_id="ud_hyb0001")
    assert plan.template == "hybrid"
    assert plan.executable is False
    assert plan.status == "template_not_enabled"
    assert plan.layers == []
    assert any("template_not_enabled" in e and "hybrid" in e for e in plan.errors)


def test_ent_template_empty_entities_not_executable():
    """F6: ent 模板零实体不得编译为可执行空层计划。"""
    plan = compile_ultra_plan(
        None, template=TEMPLATE_ENT, entities=[], industry="调味品",
        ultra_plan_id="ud_ent_empty1")
    assert plan.executable is False
    assert plan.status == "template_not_enabled"
    assert plan.layers == []
    assert any("ent_template_requires_entities" in e for e in plan.errors)
