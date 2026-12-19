#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 4 Step 8 离线测试：质量门禁结构化观测落盘 quality_gate.json。

G4-GATE 保守默认：不改门禁 passed 公式/阈值/summary 文案，仅加法落盘
``passed/summary/unsupported/number_miss/disputed/stale/claim_count/
unsupported_reason_counts`` 结构化字段。
"""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(RESEARCH_DIR))

import engine  # noqa: E402
from shared.claim_ledger import GateResult  # noqa: E402
from task_state import TaskStateStore  # noqa: E402


def _fake_gate_result(passed=False):
    return GateResult(
        passed=passed,
        unsupported_claims=[SimpleNamespace(claim_id="c1"), SimpleNamespace(claim_id="c2")],
        number_miss_claims=[SimpleNamespace(claim_id="c3")],
        stale_claims=[],
        disputed_claims=[SimpleNamespace(claim_id="c4")],
        warnings=["有 2 个声明无来源"],
        summary="不通过（2 无来源, 1 数值未命中, 1 被质疑）",
        claim_count=7,
        extracted_claim_count=7,
        claims_required=True,
        no_claims=False,
        missing_claims=False,
        unsupported_reason_counts={
            "no_citation": 1, "invalid_citation": 1, "other_inferred": 0},
    )


def _make_quality_bot(tmp_path, gate_result=None):
    bot = object.__new__(engine.FusionResearchBot)
    bot.cfg = {}
    bot._state_store = TaskStateStore(str(tmp_path / "out"), "t-gate")
    bot._quality_gate = SimpleNamespace(
        run_gate=lambda **kwargs: gate_result or _fake_gate_result())
    bot._report_claim_count = 7
    bot._report_eligible_chapters = 3
    bot.chapters_md = ["### 第一章\n\n有效正文[1]。"]
    bot._coverage_notes = []
    bot._batch_budget_skipped = False
    bot.event_log = None
    bot._gap_ledger = None
    bot._search_tracer = None
    bot._usage_ledger = None
    bot.notice_calls = []
    bot.persist_calls = []
    bot._post_generation_self_check = lambda: None
    bot._fabrication_check_all = lambda: {"status": "checked", "flagged": []}
    bot._citation_audit = lambda: {"ok": True}
    bot._data_trap_check = lambda: {}
    bot._fix_cross_chapter_conflicts = lambda items: []
    bot._check_source_diversity = lambda: {}
    bot._insert_coverage_notice = lambda notes: None
    bot._quality_scorer = lambda: {"status": "disabled"}
    bot._recover_report_claims_if_needed = lambda force=False: None
    bot._save_claim_ledger_snapshot = lambda: None
    bot._insert_quality_gate_notice = lambda gate: bot.notice_calls.append(gate)
    bot._persist_chapters = lambda: bot.persist_calls.append(True)
    return bot


def test_quality_gate_artifact_payload_matches_gate_result_fields():
    payload = engine.FusionResearchBot._quality_gate_artifact_payload(_fake_gate_result())

    assert set(payload) == {
        "passed", "summary", "unsupported", "number_miss", "disputed",
        "stale", "claim_count", "unsupported_reason_counts",
    }
    assert payload["passed"] is False
    assert payload["summary"] == "不通过（2 无来源, 1 数值未命中, 1 被质疑）"
    assert payload["unsupported"] == 2
    assert payload["number_miss"] == 1
    assert payload["disputed"] == 1
    assert payload["stale"] == 0
    assert payload["claim_count"] == 7
    assert payload["unsupported_reason_counts"] == {
        "no_citation": 1, "invalid_citation": 1, "other_inferred": 0}


def test_step_quality_check_writes_quality_gate_artifact(tmp_path):
    bot = _make_quality_bot(tmp_path)

    bot._step_quality_check()

    artifact = bot._state_store.load_artifact("quality_gate")
    assert artifact is not None
    assert artifact["passed"] is False
    assert artifact["summary"] == "不通过（2 无来源, 1 数值未命中, 1 被质疑）"
    assert artifact["unsupported"] == 2
    assert artifact["number_miss"] == 1
    assert artifact["disputed"] == 1
    assert artifact["stale"] == 0
    assert artifact["claim_count"] == 7
    assert artifact["unsupported_reason_counts"]["no_citation"] == 1
    # 既有行为保持：不通过仍插入门禁提示，质量阶段末尾仍落盘章节
    assert len(bot.notice_calls) == 1
    assert bot.persist_calls == [True]


def test_step_quality_check_passed_gate_artifact(tmp_path):
    bot = _make_quality_bot(tmp_path, gate_result=GateResult(
        passed=True, summary="通过", claim_count=3, unsupported_reason_counts={}))

    bot._step_quality_check()

    artifact = bot._state_store.load_artifact("quality_gate")
    assert artifact["passed"] is True
    assert artifact["summary"] == "通过"
    assert artifact["unsupported"] == 0
    assert artifact["claim_count"] == 3
    assert bot.notice_calls == []


def test_step_quality_check_without_store_does_not_crash(tmp_path):
    bot = _make_quality_bot(tmp_path)
    bot._state_store = None

    bot._step_quality_check()

    assert bot._last_gate_result is not None
    assert len(bot.notice_calls) == 1


def test_quality_gate_artifact_save_failure_does_not_break_gate(tmp_path):
    bot = _make_quality_bot(tmp_path)

    def boom(name, data):
        raise OSError("disk full (synthetic)")

    bot._state_store.save_artifact = boom

    bot._step_quality_check()

    assert bot._last_gate_result is not None
    assert len(bot.notice_calls) == 1
    assert bot.persist_calls == [True]


def test_quality_gate_passed_formula_unchanged():
    source = (ROOT / "shared" / "claim_ledger.py").read_text(encoding="utf-8")
    assert "passed = not missing_claims and not no_source and not number_miss and not disputed" in source
