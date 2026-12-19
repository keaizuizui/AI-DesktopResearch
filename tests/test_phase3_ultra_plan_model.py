#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 3 Step 4（1/2）：UltraDepthPlan/LayerRunPlan/MatrixSpec/BatchMapping
数据模型构造、默认值、JSON 往返与宽容解析 TDD。

契约：计划 §3.3；全部离线、tmp_path 落快照（不新增 tracked fixture）。
"""

import json
import sys
from dataclasses import fields
from pathlib import Path

import pytest  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.orchestration.gate import GateDecision, evaluate_ultra_gate  # noqa: E402
from shared.orchestration.model import (  # noqa: E402
    GRANULARITY_BATCH,
    GRANULARITY_LAYER,
    GRANULARITY_NONE,
    LAYER_DISPLAY_ORDER,
    LAYER_EXECUTION_ORDER,
    LAYER_STATUS_PLANNED,
    TEMPLATE_PANO,
    ULTRA_SCHEMA_VERSION,
    BatchMapping,
    LayerRunPlan,
    MatrixSpec,
    UltraDepthPlan,
)
from shared.planning.model import (  # noqa: E402
    DecompositionPlan,
    PlanBatch,
    PlanQuery,
)


def _matrix():
    return MatrixSpec(
        batches=[{"batch_id": "pb_0001", "layer": "macro", "queries": ["q1"]}],
        local_query_rounds=3,
        gptr_iterations=3,
        granularity=GRANULARITY_LAYER,
    )


# ---- 常量/导出 -------------------------------------------------------------

def test_schema_version_literal_and_package_export():
    assert ULTRA_SCHEMA_VERSION == "ultra_depth_plan.v1"
    import shared.orchestration as orch
    assert orch.SCHEMA_VERSION == "ultra_depth_plan.v1"
    assert orch.ULTRA_SCHEMA_VERSION == "ultra_depth_plan.v1"


def test_layer_order_constants_distinguish_display_and_execution():
    # §2.2：展示/默认层序列 macro,meso,micro；§3.8 执行序 micro→meso→macro。
    assert tuple(LAYER_DISPLAY_ORDER) == ("macro", "meso", "micro")
    assert tuple(LAYER_EXECUTION_ORDER) == ("micro", "meso", "macro")
    assert GRANULARITY_LAYER == "layer"
    assert GRANULARITY_BATCH == "batch"
    assert GRANULARITY_NONE == "none"
    assert TEMPLATE_PANO == "pano_three_layer"


# ---- MatrixSpec ------------------------------------------------------------

def test_matrix_spec_defaults_and_roundtrip():
    m = MatrixSpec(batches=[])
    assert m.local_query_rounds == 2
    assert m.gptr_iterations is None
    assert m.granularity == "layer"
    m2 = MatrixSpec.from_dict(json.loads(json.dumps(m.to_dict())))
    assert m2 == m


def test_matrix_spec_from_dict_tolerates_missing_and_unknown():
    m = MatrixSpec.from_dict({"local_query_rounds": 5, "future": "x"})
    assert m.local_query_rounds == 5
    assert m.batches == []
    assert m.gptr_iterations is None
    assert m.granularity == "layer"


# ---- BatchMapping ----------------------------------------------------------

def test_batch_mapping_defaults_and_six_field_contract():
    bm = BatchMapping()
    assert bm.legacy_index == -1
    assert bm.batch_id == ""
    assert bm.layer == ""
    assert bm.match_basis == ""
    assert bm.confidence == 0.0
    assert bm.ambiguous_reason == ""
    names = {f.name for f in fields(BatchMapping)}
    # §2.2 冻结六元组（允许加法字段，但这六个必须存在）。
    assert {
        "legacy_index", "batch_id", "layer", "match_basis",
        "confidence", "ambiguous_reason",
    } <= names


def test_batch_mapping_roundtrip_and_tolerant_from_dict():
    bm = BatchMapping(2, "pb_0003", "micro", "query_exact", 1.0, "")
    again = BatchMapping.from_dict(json.loads(json.dumps(bm.to_dict())))
    assert again == bm
    loose = BatchMapping.from_dict({"batch_id": "pb_x", "unknown": 1})
    assert loose.batch_id == "pb_x"
    assert loose.legacy_index == -1


# ---- LayerRunPlan ----------------------------------------------------------

def test_layer_run_plan_defaults_and_id_prefix_contract():
    lr = LayerRunPlan(substudy_id="ss_micro_demo0001", layer="micro")
    assert lr.substudy_id.startswith("ss_")
    assert lr.status == LAYER_STATUS_PLANNED
    assert lr.matrix is None
    assert lr.depends_on == []
    assert lr.artifact_paths == []
    assert lr.stats == {}
    assert lr.error_type is None
    assert lr.gptr_task_id == "" and lr.gptr_session_id == ""


def test_layer_run_plan_roundtrip_with_nested_matrix():
    lr = LayerRunPlan(
        substudy_id="ss_macro_demo0001", layer="macro", title="宏观",
        template_role="pano.macro", gptr_query="brief", matrix=_matrix(),
        depends_on=["ss_meso_demo0001"], execution_order=3,
        stats={"calls": 0},
    )
    payload = json.loads(json.dumps(lr.to_dict(), ensure_ascii=False))
    again = LayerRunPlan.from_dict(payload)
    assert again == lr
    assert isinstance(again.matrix, MatrixSpec)
    assert again.matrix.batches[0]["batch_id"] == "pb_0001"


# ---- UltraDepthPlan --------------------------------------------------------

def test_ultra_plan_generates_ud_prefix_and_keeps_explicit_id():
    p = UltraDepthPlan()
    assert p.ultra_plan_id.startswith("ud_")
    fixed = UltraDepthPlan(ultra_plan_id="ud_demo0001")
    assert fixed.ultra_plan_id == "ud_demo0001"


def test_ultra_plan_defaults_and_foreign_keys():
    p = UltraDepthPlan(plan_id="plan_58ad7f490d1c", task_id="demo-task")
    assert p.schema_version == ULTRA_SCHEMA_VERSION
    assert p.plan_id.startswith("plan_")
    assert p.task_id == "demo-task"
    assert p.layers == [] and p.batch_mapping == []
    assert p.executable is True
    assert p.status == "planned"


def test_ultra_plan_full_roundtrip_with_gate_layers_mappings():
    gate = evaluate_ultra_gate(mode="auto", target_pages=40)
    plan = UltraDepthPlan(
        ultra_plan_id="ud_demo0001", plan_id="plan_58ad7f490d1c",
        task_id="demo-task", template=TEMPLATE_PANO, gate=gate,
        matrix_defaults=_matrix(),
        layers=[LayerRunPlan("ss_micro_demo0001", "micro", matrix=_matrix())],
        batch_mapping=[BatchMapping(0, "pb_0001", "macro", "plan_sourced", 1.0)],
        budget={"max_gptr_runs": 3}, resume={"strategy": "skip_completed"},
        created_at="2026-12-18T15:30:00", parser_versions={"phase3": "1.0.0"},
        parent_substudy_id="ss_main_01",
    )
    blob = json.dumps(plan.to_dict(), ensure_ascii=False)
    again = UltraDepthPlan.from_dict(json.loads(blob))
    assert again == plan
    assert isinstance(again.gate, GateDecision)
    assert again.gate.outcome == "eligible_confirm"
    assert isinstance(again.matrix_defaults, MatrixSpec)
    assert isinstance(again.layers[0], LayerRunPlan)
    assert isinstance(again.batch_mapping[0], BatchMapping)
    assert again.parent_substudy_id == "ss_main_01"


def test_ultra_plan_from_dict_tolerates_bad_types_and_unknown_keys():
    p = UltraDepthPlan.from_dict({
        "ultra_plan_id": "ud_x", "plan_id": "plan_y",
        "gate": {"enabled": False, "outcome": "disabled_off"},
        "matrix_defaults": {"granularity": "batch"},
        "layers": [{"substudy_id": "ss_m_x", "layer": "micro", "matrix": None}],
        "batch_mapping": [{"batch_id": "pb_1"}],
        "future_top": [1, 2],
    })
    assert p.ultra_plan_id == "ud_x"
    assert p.gate.enabled is False
    assert p.matrix_defaults.granularity == "batch"
    assert p.layers[0].substudy_id == "ss_m_x"
    assert p.batch_mapping[0].batch_id == "pb_1"
    # 完全非 dict 输入不抛。
    fallback = UltraDepthPlan.from_dict(None)
    assert fallback.schema_version == ULTRA_SCHEMA_VERSION


def test_ultra_plan_snapshot_writable_to_tmp_path(tmp_path):
    plan = UltraDepthPlan(
        ultra_plan_id="ud_snap01", plan_id="plan_snap",
        layers=[LayerRunPlan("ss_micro_snap01", "micro", gptr_query="q")],
    )
    out = tmp_path / "ultra_depth_plan.json"
    out.write_text(json.dumps(plan.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    loaded = UltraDepthPlan.from_dict(json.loads(out.read_text(encoding="utf-8")))
    assert loaded.ultra_plan_id == "ud_snap01"
    assert loaded.layers[0].gptr_query == "q"
    # 无 .tmp 残留由 Step6 原子写测试覆盖；这里仅确认快照可重复解析。
    assert out.exists()


def test_phase2_decomposition_plan_foreign_key_fixture_shape():
    # 与 demo-task 真实产物同形：4 批 pb_0001..pb_0004、substudy_ids=['ss_main_01']。
    batches = [
        PlanBatch(index=i + 1, title=f"批次{i+1}", layer="micro",
                  queries=[PlanQuery(text=f"q{i}", ordinal=1)],
                  batch_id=f"pb_{i+1:04d}")
        for i in range(4)
    ]
    dp = DecompositionPlan(
        plan_id="plan_58ad7f490d1c", task_id="demo-task", batches=batches,
        local_query_rounds=2, substudy_ids=["ss_main_01"],
    )
    assert [b.batch_id for b in dp.batches] == [
        "pb_0001", "pb_0002", "pb_0003", "pb_0004"]
    assert dp.plan_id == "plan_58ad7f490d1c"
    assert dp.substudy_ids == ["ss_main_01"]
    # 序列化后仍可恢复（Step5 夹具将走 JSON）。
    restored = DecompositionPlan.from_dict(dp.to_dict())
    assert restored.batches[2].batch_id == "pb_0003"
