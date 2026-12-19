#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 3 Step 5：Q-MAP 确定性批次映射 + 身份视图 + 生产 ctx 透传。

覆盖计划 §2.2/§3.6 action 1 的七类 RED 用例：
1. plan_sourced（with_batch_id 视图与 plan 1:1）；
2. query_exact（批内 query 乱序/批次重排，集合一致即正确对齐 pb_）；
3. layer_ordinal（description 层级分桶 + 桶内保序）；
4. ambiguous（桶数量不等/显式未知 batch_id → 空串 + reason，不猜 index）；
5. 0/1 基错位夹具（tests/fixtures/phase3_qmap/mismatched_index_batches.json）；
6. 归一化（NFKC/全半角/空白/标点/大小写）；
7. 映射结果 JSON 序列化与六字段稳定键集合。

另含 action 2 入库合成夹具的跨产物 join 硬门、action 4 身份视图与
search.py ctx 的 substudy_id 透传测试。

全部离线：仅标准库/pytest/本地 JSON 夹具/合成 adapter，不联网、不读
research_config.json/.env/*.key，也不依赖 C:\\deepsearch\\experiment_runs
机器目录（真实 P2EVD 目录的只读对账由独立证据脚本完成）。
"""

import copy
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(RESEARCH_DIR))

import engine  # noqa: E402
import search as search_module  # noqa: E402
from config import SearchResult  # noqa: E402
from search import SearchManager  # noqa: E402

from shared.observability.search_trace import SearchCallTracer  # noqa: E402
from shared.planning.model import DecompositionPlan  # noqa: E402
from shared.planning.parser import to_legacy_search_batches  # noqa: E402
from shared.planning.qmap import (  # noqa: E402
    MATCH_AMBIGUOUS,
    MATCH_LAYER_ORDINAL,
    MATCH_PLAN_SOURCED,
    MATCH_QUERY_EXACT,
    BatchMapping,
    build_identity_batch_view,
    map_plan_batches_to_legacy,
    normalize_query_text,
    normalized_query_set,
)

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "phase3_qmap"


def _load_json(name):
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _fixture_plan():
    return DecompositionPlan.from_dict(_load_json("demo_decomposition_plan.json"))


def _plain_legacy(batch, *, queries=None, description=None):
    """构造旧执行批三键 dict（无 batch_id，模拟 engine._parse_search_batches 产物）。"""
    if queries is None:
        queries = [q.text for q in batch.queries]
    if description is None:
        description = batch.title
    return {"queries": list(queries), "max_results": 5, "description": description}


# ---------------------------------------------------------------------------
# 合成搜索协作者（镜像 tests/test_phase2_search_trace.py 的最小离线模式）
# ---------------------------------------------------------------------------

class _FakeAdapter:
    def __init__(self):
        self.calls = []
        self.lock = threading.Lock()

    def search(self, query, max_results=5):
        with self.lock:
            self.calls.append(query)
        return [SearchResult(
            title=f"结果 {query}",
            url=f"https://example.com/phase3-qmap/{len(self.calls)}",
            content=f"{query} 的离线正文",
        )]


def _make_manager(tracer):
    llm = SimpleNamespace(available=False)
    manager = SearchManager(
        {"enable_search_cache": True, "output_dir": "",
         "enable_browser_enhance": False},
        llm,
        tracer=tracer,
    )
    adapter = _FakeAdapter()
    manager.adapters = [adapter]
    manager.parallel_search = False
    return manager, adapter


@pytest.fixture(autouse=True)
def _allow_search_queries(monkeypatch):
    class AllowGuard:
        def govern_search(self, query, agent_id="research"):
            return True, "", {}

    monkeypatch.setattr(search_module, "_SECURITY_AVAILABLE", True)
    monkeypatch.setattr(search_module, "get_security_guard", lambda: AllowGuard())
    monkeypatch.setattr(search_module.time, "sleep", lambda *_a, **_k: None)


# ---- 1：归一化 -------------------------------------------------------------

def test_normalize_query_text_nfkc_case_whitespace_punctuation():
    # 全角字母/标点 NFKC 归一、大小写折叠、空白与 Unicode 标点全部移除。
    assert normalize_query_text("ＡＢＣ，  foo-Bar！") == "abcfoobar"
    assert normalize_query_text("abc foobar") == "abcfoobar"
    assert normalize_query_text("无糖茶，2025！") == "无糖茶2025"
    assert normalize_query_text(None) == ""
    assert normalize_query_text("   ") == ""


def test_normalized_query_set_is_order_and_duplicate_independent():
    first = normalized_query_set(["甲 乙，丙", "Second Query"])
    second = normalized_query_set(["secondquery", "甲乙丙", "甲乙丙"])
    assert first == second
    assert len(first) == 2


# ---- 2：plan_sourced -------------------------------------------------------

def test_plan_sourced_mapping_from_with_batch_id_view_is_one_to_one():
    plan = _fixture_plan()
    identified = to_legacy_search_batches(plan, with_batch_id=True)
    mappings = map_plan_batches_to_legacy(plan, identified)

    assert len(mappings) == 4
    assert [m.legacy_index for m in mappings] == [0, 1, 2, 3]
    assert [m.batch_id for m in mappings] == ["pb_0001", "pb_0002", "pb_0003", "pb_0004"]
    assert [m.layer for m in mappings] == ["macro", "meso", "micro", "cross"]
    assert all(m.match_basis == MATCH_PLAN_SOURCED for m in mappings)
    assert all(m.confidence == 1.0 for m in mappings)
    assert all(m.ambiguous_reason == "" for m in mappings)


# ---- 3：query_exact --------------------------------------------------------

def test_query_exact_handles_shuffled_queries_and_reordered_batches():
    plan = _fixture_plan()
    # 批内 query 顺序反转 + 批次列表整体倒序，且不带任何 batch_id。
    legacy = [
        _plain_legacy(b, queries=list(reversed([q.text for q in b.queries])))
        for b in reversed(plan.batches)
    ]
    mappings = map_plan_batches_to_legacy(plan, legacy)

    assert [m.legacy_index for m in mappings] == [0, 1, 2, 3]
    # legacy 位置 0 对应倒序后的第一个 plan 批 pb_0004，依此类推。
    assert [m.batch_id for m in mappings] == ["pb_0004", "pb_0003", "pb_0002", "pb_0001"]
    assert all(m.match_basis == MATCH_QUERY_EXACT for m in mappings)
    assert all(m.confidence == 0.95 for m in mappings)


def test_query_exact_not_used_when_signature_not_unique_on_legacy_side():
    from shared.planning.model import PlanBatch, PlanQuery

    plan = DecompositionPlan(plan_id="plan_dup_sig", batches=[
        PlanBatch(index=1, title="宏观层：唯一宏观批", layer="macro", queries=[
            PlanQuery(text="重复签名查询阿尔法", ordinal=1),
            PlanQuery(text="重复签名查询贝塔", ordinal=2),
        ]),
    ])
    # 两个旧批query集合完全相同 → 旧批侧不唯一，query_exact 禁用；
    # 宏观桶 2(legacy) vs 1(plan) 数量不等 → 双双 ambiguous，不贪心猜一个。
    legacy = [
        {"queries": ["重复签名查询阿尔法", "重复签名查询贝塔"], "max_results": 5,
         "description": "宏观层：旧批甲"},
        {"queries": ["重复签名查询阿尔法", "重复签名查询贝塔"], "max_results": 5,
         "description": "宏观层：旧批乙"},
    ]
    mappings = map_plan_batches_to_legacy(plan, legacy)
    assert len(mappings) == 2
    for m in mappings:
        assert m.match_basis == MATCH_AMBIGUOUS
        assert m.batch_id == ""
        assert m.confidence == 0.0
        assert m.ambiguous_reason.startswith("layer_bucket_count_mismatch:layer=macro")


# ---- 4：layer_ordinal ------------------------------------------------------

def test_layer_ordinal_regroups_buckets_and_preserves_in_bucket_order():
    from shared.planning.model import PlanBatch, PlanQuery

    plan = DecompositionPlan(plan_id="plan_ordinal", batches=[
        PlanBatch(index=1, title="宏观层：宏观第一批", layer="macro", queries=[
            PlanQuery(text="计划侧宏观独有词一", ordinal=1)]),
        PlanBatch(index=2, title="宏观层：宏观第二批", layer="macro", queries=[
            PlanQuery(text="计划侧宏观独有词二", ordinal=1)]),
        PlanBatch(index=3, title="中观层：中观一批", layer="meso", queries=[
            PlanQuery(text="计划侧中观独有词", ordinal=1)]),
    ])
    pb_macro1, pb_macro2, pb_meso = plan.batches
    # legacy 列表顺序被打乱（meso 在前），且 query 与计划完全不同 → 只能走桶对齐。
    legacy = [
        {"queries": ["旧执行批中观查询ZZ"], "max_results": 5, "description": "中观层：旧中观"},
        {"queries": ["旧执行批宏观查询甲"], "max_results": 5, "description": "宏观层：旧宏观甲"},
        {"queries": ["旧执行批宏观查询乙"], "max_results": 5, "description": "宏观层：旧宏观乙"},
    ]
    mappings = map_plan_batches_to_legacy(plan, legacy)

    assert mappings[0].batch_id == pb_meso.batch_id
    assert mappings[0].layer == "meso"
    assert mappings[1].batch_id == pb_macro1.batch_id  # 桶内保序：甲→第一个宏观批
    assert mappings[2].batch_id == pb_macro2.batch_id  # 乙→第二个宏观批
    assert all(m.match_basis == MATCH_LAYER_ORDINAL for m in mappings)
    assert all(m.confidence == 0.6 for m in mappings)


def test_layer_bucket_count_mismatch_marks_ambiguous_without_index_guess():
    from shared.planning.model import PlanBatch, PlanQuery

    plan = DecompositionPlan(plan_id="plan_count_mismatch", batches=[
        PlanBatch(index=1, title="宏观层：宏观甲", layer="macro", queries=[
            PlanQuery(text="计划宏观甲", ordinal=1)]),
        PlanBatch(index=2, title="宏观层：宏观乙", layer="macro", queries=[
            PlanQuery(text="计划宏观乙", ordinal=1)]),
        PlanBatch(index=3, title="微观层：微观", layer="micro", queries=[
            PlanQuery(text="计划微观", ordinal=1)]),
    ])
    legacy = [
        # 1 个旧宏观 vs 2 个计划宏观，query 又不精确 → 无法唯一确定，必须 ambiguous。
        {"queries": ["旧宏观杂项查询"], "max_results": 5, "description": "宏观层：旧宏观"},
    ]
    mappings = map_plan_batches_to_legacy(plan, legacy)
    assert len(mappings) == 1
    m = mappings[0]
    assert m.match_basis == MATCH_AMBIGUOUS
    assert m.batch_id == ""
    assert m.layer == "macro"
    assert "legacy=1" in m.ambiguous_reason and "plan=2" in m.ambiguous_reason


def test_explicit_unknown_batch_id_is_ambiguous_not_silently_remapped():
    plan = _fixture_plan()
    legacy = [
        {"queries": ["任意 query"], "max_results": 5, "description": "宏观层：某批",
         "batch_id": "pb_ghost_not_in_plan"},
    ]
    mappings = map_plan_batches_to_legacy(plan, legacy)
    assert len(mappings) == 1
    m = mappings[0]
    assert m.match_basis == MATCH_AMBIGUOUS
    assert m.batch_id == ""
    assert m.ambiguous_reason == "unknown_batch_id:pb_ghost_not_in_plan"


# ---- 5：0/1 基错位夹具 -----------------------------------------------------

def test_mismatched_index_fixture_ignores_numeric_index_join():
    plan = _fixture_plan()
    mismatched = _load_json("mismatched_index_batches.json")
    legacy = mismatched["legacy_batches"]

    mappings = map_plan_batches_to_legacy(plan, legacy)

    # 夹具内 index=2/3/4/5 若被信任会错配 pb_0002.. 且最后一批无 index=5 对应；
    # 正确实现忽略裸数字，按归一化 query 集合走 query_exact 对齐 pb_0001..0004。
    assert [m.batch_id for m in mappings] == ["pb_0001", "pb_0002", "pb_0003", "pb_0004"]
    assert all(m.match_basis == MATCH_QUERY_EXACT for m in mappings)
    assert [m.legacy_index for m in mappings] == [0, 1, 2, 3]


# ---- 6：序列化稳定契约 + orchestration re-export ---------------------------

def test_mapping_rows_have_stable_six_key_json_contract_and_reexport():
    plan = _fixture_plan()
    mappings = map_plan_batches_to_legacy(
        plan, to_legacy_search_batches(plan, with_batch_id=True))

    row = json.loads(json.dumps(mappings[0].to_dict(), ensure_ascii=False))
    assert set(row.keys()) == {
        "legacy_index", "batch_id", "layer", "match_basis",
        "confidence", "ambiguous_reason",
    }
    assert BatchMapping.from_dict(row) == mappings[0]

    # Step4 冻结的导入路径必须继续可用：规范类已迁至 qmap，orchestration re-export。
    from shared.orchestration.model import BatchMapping as OrchBatchMapping
    import shared.orchestration as orch
    assert OrchBatchMapping is BatchMapping
    assert orch.BatchMapping is BatchMapping


def test_one_mapping_per_legacy_batch_including_ambiguous_rows():
    plan = _fixture_plan()
    legacy = [
        # 显式合法身份 → plan_sourced。
        {"queries": ["x"], "max_results": 5, "description": "中观层",
         "batch_id": "pb_0002"},
        # 无层级线索、query 不匹配 → unknown 桶数量不等 → ambiguous。
        {"queries": ["完全对不上的杂项查询QQ"], "max_results": 5,
         "description": "一些没有任何层级线索的杂项标题"},
    ]
    mappings = map_plan_batches_to_legacy(plan, legacy)
    assert len(mappings) == len(legacy) == 2
    assert [m.legacy_index for m in mappings] == [0, 1]
    assert mappings[0].match_basis == MATCH_PLAN_SOURCED
    assert mappings[0].batch_id == "pb_0002"
    assert mappings[1].match_basis == MATCH_AMBIGUOUS
    assert mappings[1].batch_id == ""
    assert mappings[1].ambiguous_reason.startswith("layer_bucket_count_mismatch:layer=unknown")


# ---- 7：入库合成夹具跨产物 join 硬门（§2.2 末段） --------------------------

def test_demo_fixture_cross_artifact_join_hard_gate():
    plan_env = _load_json("demo_decomposition_plan.json")
    calls_env = _load_json("demo_search_calls.json")
    plan = DecompositionPlan.from_dict(plan_env)

    # 夹具身份与计划 §2.2 点名 ID 一致。
    assert plan.plan_id == "plan_58ad7f490d1c"
    assert plan.substudy_ids == ["ss_main_01"]
    assert plan.local_query_rounds == 2
    assert plan.gptr_iterations is None
    assert [b.batch_id for b in plan.batches] == [
        "pb_0001", "pb_0002", "pb_0003", "pb_0004"]

    pb_to_batch = {b.batch_id: b for b in plan.batches}
    joinable = 0
    empty_batch_records = []
    for rec in calls_env["records"]:
        assert rec["plan_id"] == plan.plan_id
        assert rec["task_id"] == "demo-task"
        bid = rec["batch_id"]
        if bid:
            # 每条带 batch_id 的 record 必须 join 到唯一 plan 批，且 query 属于该批。
            assert bid in pb_to_batch
            joined = pb_to_batch[bid]
            assert rec["query"] in {q.text for q in joined.queries}
            assert rec["substudy_id"] == "ss_main_01"
            joinable += 1
        else:
            # ambiguous 记录允许空外键，但不得携带任何伪造 pb_ id。
            assert rec["batch_id"] == ""
            empty_batch_records.append(rec["call_id"])

    assert joinable == 4
    assert empty_batch_records == ["sc_fix_0005_ambiguous"]
    assert calls_env["record_count"] == len(calls_env["records"]) == 5

    # qmap 对 with_batch_id 视图的映射层与 join 所得 batch.layer 完全一致。
    mappings = map_plan_batches_to_legacy(
        plan, to_legacy_search_batches(plan, with_batch_id=True))
    layer_by_bid = {m.batch_id: m.layer for m in mappings}
    for bid, batch in pb_to_batch.items():
        assert layer_by_bid[bid] == batch.layer


# ---- 8：身份视图纯函数 -----------------------------------------------------

def test_identity_view_adds_identity_keys_without_mutating_source_batches():
    plan = _fixture_plan()
    raw = [{
        "queries": ["一条普通旧批查询"],
        "max_results": 5,
        "description": "宏观层：身份视图测试",
    }]
    raw_snapshot = copy.deepcopy(raw)

    view = build_identity_batch_view(raw, plan=plan, substudy_id="ss_main_01")

    # 源 list/dict 零突变（§3.9：self.search_batches 内容/键不被注入）。
    assert raw == raw_snapshot
    assert "batch_id" not in raw[0]
    assert "layer" not in raw[0]
    # 返回浅拷贝视图：queries 内容/顺序不变，加法键齐全。
    assert view is not raw
    assert view[0] is not raw[0]
    assert view[0]["queries"] == ["一条普通旧批查询"]
    assert view[0]["max_results"] == 5
    assert view[0]["description"] == "宏观层：身份视图测试"
    assert view[0]["batch_id"] == "pb_0001"  # macro 桶 1==1 走 layer_ordinal
    assert view[0]["layer"] == "macro"
    assert view[0]["substudy_id"] == "ss_main_01"


def test_identity_view_without_plan_returns_same_list_object_zero_change():
    raw = [{"queries": ["q"], "max_results": 5, "description": "宏观层"}]
    # 无 plan、无显式 mappings、无 substudy：连浅拷贝都不做，默认路径零变化。
    assert build_identity_batch_view(raw) is raw
    assert build_identity_batch_view(raw, plan=None) is raw


# ---- 9：engine 薄接线 ------------------------------------------------------

def test_engine_identity_view_thin_wrapper_missing_plan_then_with_plan():
    plan = _fixture_plan()
    raw = [{"queries": ["q"], "max_results": 5, "description": "宏观层：薄接线"}]

    # object.__new__ 构造的 bot 可能没有 decomposition_plan 属性：getattr 兜底 None。
    bot = object.__new__(engine.FusionResearchBot)
    assert not hasattr(bot, "decomposition_plan")
    assert engine.FusionResearchBot._identity_view_for_batches(bot, raw) is raw

    # 有 plan 时经 qmap 产出加法视图（不改源）。
    bot.decomposition_plan = plan
    view = engine.FusionResearchBot._identity_view_for_batches(bot, raw)
    assert view is not raw
    assert "batch_id" not in raw[0]
    assert view[0]["batch_id"] == "pb_0001"
    assert view[0]["layer"] == "macro"


# ---- 10：search.py ctx 透传 substudy_id ------------------------------------

def test_execute_batches_ctx_forwards_substudy_id_to_trace_record():
    tracer = SearchCallTracer(task_id="t-qmap", plan_id="plan_58ad7f490d1c")
    manager, _adapter = _make_manager(tracer)

    batches = [{
        "queries": ["子研究身份透传离线查询"],
        "max_results": 5,
        "description": "微观层：ctx 透传",
        "batch_id": "pb_0003",
        "substudy_id": "ss_main_01",
    }]
    manager.execute_search_batches(batches, max_iterations=1)

    records = tracer.records()
    assert len(records) == 1
    rec = records[0]
    assert rec.call_site == "execute_search_batches"
    assert rec.batch_id == "pb_0003"
    assert rec.substudy_id == "ss_main_01"
    assert rec.plan_id == "plan_58ad7f490d1c"
    assert rec.batch_index == 0
    assert rec.iteration == 0
