#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 4 Step 2 离线测试：GapLedger 纯模型 + 状态机 + 序列化 + 幂等重建。

约束：
- 仅标准库/ pytest；不联网；不读 research_config.json/.env/*.key；
- shared.gap_ledger 不 import 桌面 ``调研工具`` 模块（AST 断言锁定）。
"""

import ast
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _mod():
    import shared.gap_ledger as gap_ledger
    return gap_ledger


# ---------------------------------------------------------------------------
# 1. 模型与 need_id 生成
# ---------------------------------------------------------------------------

def test_need_id_format_and_uniqueness():
    gl = _mod()
    ids = [gl.GapNeed().need_id for _ in range(50)]
    assert all(nid.startswith("need_") for nid in ids)
    assert all(len(nid) == len("need_") + 12 for nid in ids)
    assert len(set(ids)) == 50


def test_add_need_defaults_and_fields():
    gl = _mod()
    ledger = gl.GapLedger(task_id="task_demo")
    need = ledger.add_need(
        source_stage="plan_gap_supplement",
        gap="方向甲 覆盖不足",
        suggested_query="方向甲 2026 数据",
        chapter_id="",
        claim_ref="缺口原文",
    )
    assert need.need_id.startswith("need_")
    assert need.task_id == "task_demo"
    assert need.source_stage == "plan_gap_supplement"
    assert need.status == "open"
    assert need.consumed is False
    assert need.material_ids == []
    assert need.created_at and need.updated_at
    assert ledger.get(need.need_id) is need
    assert [n.need_id for n in ledger.needs()] == [need.need_id]


def test_add_need_requires_known_source_stage():
    gl = _mod()
    ledger = gl.GapLedger()
    with pytest.raises(ValueError):
        ledger.add_need(source_stage="unknown_stage", gap="x")
    # 四个受控来源阶段均可接受
    for stage in gl.GAP_SOURCE_STAGES:
        assert ledger.add_need(source_stage=stage, gap=f"g-{stage}").status == "open"


def test_add_need_truncates_long_text():
    gl = _mod()
    ledger = gl.GapLedger()
    need = ledger.add_need(
        source_stage="denoise",
        gap="缺" * 500,
        suggested_query="q" * 500,
        claim_ref="c" * 500,
    )
    assert len(need.gap) <= 200
    assert len(need.claim_ref) <= 120
    assert len(need.suggested_query) <= 500


# ---------------------------------------------------------------------------
# 2. 状态机：open -> resolved / deferred / rejected，终态不可回退
# ---------------------------------------------------------------------------

def test_state_machine_allows_open_to_terminal_only():
    gl = _mod()
    ledger = gl.GapLedger()
    for target, reason in (("resolved", ""), ("deferred", "not_consumed"), ("rejected", "duplicate")):
        need = ledger.add_need(source_stage="chapter_expand", gap=f"g-{target}")
        out = ledger.transition(need.need_id, target, reason=reason)
        assert out.status == target
        assert out.reason == reason
    with pytest.raises(ValueError):
        ledger.transition(ledger.needs()[0].need_id, "open")


def test_terminal_state_rollback_rejected_unless_force():
    gl = _mod()
    ledger = gl.GapLedger()
    need = ledger.add_need(source_stage="final_gap", gap="最终缺口")
    ledger.transition(need.need_id, "deferred", reason="budget_exhausted")
    # 终态 -> 其他终态/回退 open 默认拒绝
    with pytest.raises(ValueError):
        ledger.transition(need.need_id, "resolved")
    with pytest.raises(ValueError):
        ledger.transition(need.need_id, "open")
    # 显式 force 才允许纠正（测试锁定该后门存在）
    fixed = ledger.transition(need.need_id, "resolved", consumed=True, force=True)
    assert fixed.status == "resolved" and fixed.consumed is True


def test_unknown_need_id_raises_key_error():
    gl = _mod()
    ledger = gl.GapLedger()
    with pytest.raises(KeyError):
        ledger.transition("need_missing", "resolved")
    with pytest.raises(KeyError):
        ledger.attach_materials("need_missing", ["mat_1"])


def test_attach_materials_dedupes_and_mark_resolved_sets_consumed():
    gl = _mod()
    ledger = gl.GapLedger()
    need = ledger.add_need(source_stage="chapter_expand", gap="章节缺口", suggested_query="q")
    ledger.attach_materials(need.need_id, ["mat_a", "mat_b", "mat_a", "", None])
    assert need.material_ids == ["mat_a", "mat_b"]
    resolved = ledger.mark_resolved(need.need_id)
    assert resolved.status == "resolved"
    assert resolved.consumed is True
    assert resolved.reason == ""


def test_mark_deferred_keeps_unconsumed_and_reason():
    gl = _mod()
    ledger = gl.GapLedger()
    need = ledger.add_need(source_stage="final_gap", gap="最终缺口")
    ledger.attach_materials(need.need_id, ["mat_x"])
    out = ledger.mark_deferred(need.need_id, reason="not_consumed")
    assert out.status == "deferred"
    assert out.reason == "not_consumed"
    assert out.consumed is False


def test_mark_rejected_and_set_consumed():
    gl = _mod()
    ledger = gl.GapLedger()
    need = ledger.add_need(source_stage="denoise", gap="缺口")
    assert ledger.mark_rejected(need.need_id, reason="duplicate").status == "rejected"
    need2 = ledger.add_need(source_stage="denoise", gap="另一缺口")
    assert ledger.set_consumed(need2.need_id, True).consumed is True
    assert need2.status == "open"


# ---------------------------------------------------------------------------
# 3. 去重合并
# ---------------------------------------------------------------------------

def test_duplicate_need_merges_into_existing_and_keeps_order():
    gl = _mod()
    ledger = gl.GapLedger()
    first = ledger.add_need(
        source_stage="chapter_expand", chapter_id="chapter_1",
        gap="市场规模", suggested_query="市场规模 2026 数据 案例",
    )
    ledger.attach_materials(first.need_id, ["mat_1"])
    dup = ledger.add_need(
        source_stage="chapter_expand", chapter_id="chapter_1",
        gap=" 市场规模 ", suggested_query="市场规模 2026 数据 案例",
    )
    assert dup.need_id == first.need_id
    assert len(ledger.needs()) == 1
    assert dup.material_ids == ["mat_1"]


def test_duplicate_with_different_stage_or_chapter_is_not_merged():
    gl = _mod()
    ledger = gl.GapLedger()
    a = ledger.add_need(source_stage="denoise", chapter_id="chapter_0", gap="g", suggested_query="q")
    b = ledger.add_need(source_stage="denoise", chapter_id="chapter_1", gap="g", suggested_query="q")
    c = ledger.add_need(source_stage="final_gap", chapter_id="chapter_0", gap="g", suggested_query="q")
    assert len({a.need_id, b.need_id, c.need_id}) == 3


def test_rejected_need_does_not_absorb_new_duplicate():
    gl = _mod()
    ledger = gl.GapLedger()
    first = ledger.add_need(source_stage="final_gap", gap="同一缺口", suggested_query="q")
    ledger.mark_rejected(first.need_id, reason="duplicate")
    again = ledger.add_need(source_stage="final_gap", gap="同一缺口", suggested_query="q")
    assert again.need_id != first.need_id
    assert len(ledger.needs()) == 2


# ---------------------------------------------------------------------------
# 4. 序列化往返、容错与幂等重建
# ---------------------------------------------------------------------------

def test_to_dict_from_dict_round_trip():
    gl = _mod()
    ledger = gl.GapLedger(task_id="t_round")
    n1 = ledger.add_need(source_stage="plan_gap_supplement", gap="缺口一", suggested_query="q1")
    ledger.attach_materials(n1.need_id, ["mat_1", "mat_2"])
    ledger.mark_resolved(n1.need_id)
    n2 = ledger.add_need(source_stage="final_gap", gap="缺口二", suggested_query="q2")
    ledger.mark_deferred(n2.need_id, reason="budget_exhausted")

    payload = ledger.to_dict()
    assert payload["schema"] == gl.GAP_SCHEMA_VERSION == "gap_ledger.v1"
    assert payload["task_id"] == "t_round"
    assert payload["need_count"] == 2
    assert len(payload["needs"]) == 2
    assert json.loads(json.dumps(payload, ensure_ascii=False)) == payload

    rebuilt = gl.GapLedger.from_dict(payload)
    assert rebuilt.task_id == "t_round"
    assert rebuilt.to_dict()["needs"] == payload["needs"]
    by_id = {n.need_id: n for n in rebuilt.needs()}
    assert by_id[n1.need_id].status == "resolved"
    assert by_id[n1.need_id].material_ids == ["mat_1", "mat_2"]
    assert by_id[n2.need_id].reason == "budget_exhausted"


@pytest.mark.parametrize("bad", [None, "", "str", [], 42, {}, {"needs": "not-a-list"}])
def test_from_dict_tolerates_corrupt_inputs(bad):
    gl = _mod()
    ledger = gl.GapLedger.from_dict(bad)
    assert ledger.needs() == []


def test_from_dict_ignores_unknown_keys_and_invalid_status():
    gl = _mod()
    payload = {
        "schema": "gap_ledger.v1",
        "task_id": "t",
        "future_field": {"x": 1},
        "needs": [
            {"need_id": "need_aaaaaaaaaaaa", "source_stage": "denoise", "gap": "g",
             "status": "open", "unknown_key": 123, "material_ids": ["mat_1", 5, None]},
            {"need_id": "need_bbbbbbbbbbbb", "source_stage": "denoise", "gap": "g2",
             "status": "bogus_status"},
            "not-a-dict",
        ],
    }
    ledger = gl.GapLedger.from_dict(payload)
    needs = {n.need_id: n for n in ledger.needs()}
    assert set(needs) == {"need_aaaaaaaaaaaa", "need_bbbbbbbbbbbb"}
    assert needs["need_aaaaaaaaaaaa"].material_ids == ["mat_1", "5"]
    assert needs["need_bbbbbbbbbbbb"].status == "open"


def test_seed_from_dict_is_idempotent_and_merges_materials():
    gl = _mod()
    ledger = gl.GapLedger()
    n = ledger.add_need(source_stage="denoise", gap="g", suggested_query="q")
    ledger.attach_materials(n.need_id, ["mat_1"])
    payload = ledger.to_dict()

    assert ledger.seed_from_dict(payload) == 0
    assert len(ledger.needs()) == 1

    other = gl.GapLedger()
    assert other.seed_from_dict(payload) == 1
    assert other.seed_from_dict(payload) == 0
    assert other.seed_from_dict(None) == 0
    assert other.get(n.need_id).material_ids == ["mat_1"]


def test_status_counts_and_helpers():
    gl = _mod()
    ledger = gl.GapLedger()
    a = ledger.add_need(source_stage="plan_gap_supplement", gap="a")
    b = ledger.add_need(source_stage="chapter_expand", chapter_id="chapter_2", gap="b")
    ledger.attach_materials(a.need_id, ["mat_a"])
    ledger.attach_materials(b.need_id, ["mat_b"])
    ledger.mark_resolved(a.need_id)
    ledger.mark_deferred(b.need_id, reason="budget_exhausted")
    assert ledger.status_counts() == {"open": 0, "resolved": 1, "deferred": 1, "rejected": 0}
    assert [n.need_id for n in ledger.needs_by_status("deferred")] == [b.need_id]
    assert [n.need_id for n in ledger.needs_by_stage("chapter_expand")] == [b.need_id]
    assert [n.need_id for n in ledger.unconsumed_with_materials()] == [b.need_id]


def test_concurrent_add_need_is_thread_safe():
    import threading

    gl = _mod()
    ledger = gl.GapLedger()
    errors = []

    def worker(t):
        try:
            for i in range(25):
                ledger.add_need(source_stage="denoise", gap=f"g-{t}-{i}",
                                suggested_query=f"q-{t}-{i}")
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    assert len(ledger.needs()) == 200
    assert ledger.status_counts()["open"] == 200


def test_concurrent_to_dict_during_add_need_does_not_raise():
    import threading

    gl = _mod()
    ledger = gl.GapLedger()
    errors = []
    stop = threading.Event()

    def adder():
        try:
            for i in range(100):
                ledger.add_need(source_stage="denoise", gap=f"g{i}", suggested_query=f"q{i}")
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            stop.set()

    def reader():
        try:
            while not stop.is_set():
                ledger.to_dict()
                ledger.needs()
                ledger.unconsumed_with_materials()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    t1 = threading.Thread(target=adder)
    t2 = threading.Thread(target=reader)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert errors == []
    assert len(ledger.needs()) == 100


def test_force_upgrade_from_deferred_preserves_reason_in_note():
    gl = _mod()
    ledger = gl.GapLedger()
    need = ledger.add_need(source_stage="chapter_expand", chapter_id="chapter_0",
                           gap="市场规模", suggested_query="q")
    ledger.mark_deferred(need.need_id, reason="budget_exhausted")

    upgraded = ledger.transition(
        need.need_id, "resolved", reason="", material_ids=["mat_9"],
        consumed=True, force=True)

    assert upgraded.status == "resolved" and upgraded.consumed is True
    assert upgraded.reason == ""
    assert "budget_exhausted" in upgraded.note
    assert upgraded.material_ids == ["mat_9"]
    rebuilt = gl.GapLedger.from_dict(ledger.to_dict())
    assert rebuilt.get(need.need_id).note == upgraded.note


def test_gap_ledger_module_has_no_desktop_imports():
    source = (ROOT / "shared" / "gap_ledger.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert "调研工具" not in imported
    assert not any(name in {"engine", "search", "config", "task_state"} for name in imported)
