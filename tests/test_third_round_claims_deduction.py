# -*- coding: utf-8 -*-
"""第三轮复核：数值维度、混合引用与推演覆盖的确定性回归。"""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.claim_ledger import (  # noqa: E402
    ClaimLedger,
    ClaimStatus,
    QualityGate,
    _numbers_match,
    _numbers_match_tokens,
    extract_claims_from_llm,
)
from shared.deduction_engine import (  # noqa: E402
    DeductionEngine,
    filter_questions_async,
)


def _material(content, url="https://example.com/source"):
    return SimpleNamespace(url=url, title="素材", content=content)


def _single_claim(claim_text, material_text):
    ledger = ClaimLedger()
    claims = extract_claims_from_llm(
        f"指标为{claim_text}[1]。",
        writer="test.numeric_dimension",
        ledger=ledger,
        materials=[_material(material_text)],
    )
    assert len(claims) == 1, (claim_text, claims)
    return claims[0]


@pytest.mark.parametrize(
    ("claim_text", "material_text"),
    [
        ("100元", "100%"),
        ("20家", "20%"),
        ("100美元", "100元"),
        ("20家", "20人"),
        ("100港元", "100元"),
        ("3个月", "3个"),
    ],
)
def test_numeric_units_from_different_dimensions_do_not_support(claim_text, material_text):
    claim = _single_claim(claim_text, material_text)

    assert claim.status != ClaimStatus.SUPPORTED
    assert claim.status == ClaimStatus.INFERRED
    assert claim.meta["number_miss"] is True


@pytest.mark.parametrize(
    ("claim_text", "material_text"),
    [
        ("100亿元", "100亿元"),
        ("100亿元", "1000000万元"),
        ("20家", "20家"),
        ("100美元", "100美元"),
        ("100元", "100人民币"),
        ("20%", "20.5%"),
        ("3个月", "3个月"),
        ("5家门店", "5家门店"),
    ],
)
def test_numeric_same_units_scale_conversion_and_tolerance_still_match(
    claim_text, material_text
):
    claim = _single_claim(claim_text, material_text)

    assert claim.status == ClaimStatus.SUPPORTED, claim.meta
    assert claim.meta["number_miss"] is False


def test_unrecognised_or_missing_unit_is_not_definitely_verified():
    assert _numbers_match("100帕", "100帕") is False
    assert _numbers_match("100", "100") is False


def test_legacy_manual_quantity_token_keeps_its_dimension():
    # 兼容直接传入旧二元 token 的内部调用；第二元素的“家”不是货币量级。
    assert _numbers_match_tokens("20家", [(20.0, "家")]) is True
    assert _numbers_match_tokens("20家", [(20.0, "人")]) is False


def test_unknown_unit_with_blank_source_is_still_not_definitely_supported():
    ledger = ClaimLedger()
    claims = extract_claims_from_llm(
        '{"metric":"100帕[1]"}',
        writer="test.unknown_blank_unit",
        ledger=ledger,
        materials=[_material("   ")],
    )

    assert len(claims) == 1
    assert claims[0].status == ClaimStatus.INFERRED
    assert claims[0].meta["number_miss"] is True
    assert _numbers_match("100帕", "   ") is False
    # 已识别单位的空白素材仍沿用旧的“不可机械比对，不算 miss”策略。
    assert _numbers_match("100元", "   ") is True


def test_percentage_and_percentage_points_are_not_interchangeable():
    assert _numbers_match("20%", "20个百分点") is False
    assert _numbers_match("20个百分点", "20个百分点") is True


def test_non_numeric_claim_with_blank_source_keeps_legacy_compatibility():
    # 无数值声明不进入机械数值比对，避免误杀定性结论。
    assert _numbers_match("行业领先", "   ") is True
    assert _numbers_match_tokens("行业领先", []) is True


def test_json_citation_marker_is_not_a_bare_claim_number():
    ledger = ClaimLedger()
    claims = extract_claims_from_llm(
        '{"market":"100亿元[1]"}',
        writer="test.json_citation_number",
        ledger=ledger,
        materials=[_material("市场规模100亿元。")],
    )

    assert len(claims) == 1
    assert claims[0].status == ClaimStatus.SUPPORTED, claims[0].meta
    assert claims[0].meta["number_miss"] is False


def _extract_with_citations(citation_text, claim_value="100亿元"):
    ledger = ClaimLedger()
    claims = extract_claims_from_llm(
        f"市场规模为{claim_value}{citation_text}。",
        writer="test.invalid_citations",
        ledger=ledger,
        materials=[_material(f"市场规模为{claim_value}。")],
    )
    assert len(claims) == 1
    return ledger, claims[0]


def test_valid_plus_invalid_citation_stays_supported_but_warns():
    ledger, claim = _extract_with_citations("[1][99]")

    assert claim.status == ClaimStatus.SUPPORTED
    assert claim.meta["invalid_citation_indices"] == [99]
    gate = QualityGate(ledger).run_gate()

    assert gate.passed is True
    assert gate.unsupported_claims == []
    assert any("非法引用" in warning and "99" in warning for warning in gate.warnings), (
        gate.warnings
    )
    assert gate.invalid_citation_claims == [claim]
    assert gate.invalid_citation_indices == [99]


def test_all_invalid_citations_remain_unsupported_and_gate_fails():
    ledger, claim = _extract_with_citations("[99]")

    assert claim.status == ClaimStatus.UNSUPPORTED
    gate = QualityGate(ledger).run_gate()

    assert gate.passed is False
    assert gate.unsupported_claims == [claim]
    assert any("99" in warning for warning in gate.warnings)


QUESTIONS = [
    {"id": "q1", "question": "市场规模？", "explanation": "e1", "impact": "i1"},
    {"id": "q2", "question": "预算范围？", "explanation": "e2", "impact": "i2"},
    {"id": "q3", "question": "目标区域？", "explanation": "e3", "impact": "i3"},
]


def _raw(analyses, summary="ok"):
    import json

    return json.dumps({
        "deduction_summary": summary,
        "analyses": analyses,
        "dominant_perspectives": [],
    }, ensure_ascii=False)


def _analysis(question, **overrides):
    item = {
        "original_question": question,
        "can_infer": True,
        "must_ask": False,
        "gain_level": "low",
        "reason": "可公开检索",
        "infer_method": "联网搜索",
    }
    item.update(overrides)
    return item


def test_sync_partial_analysis_does_not_claim_all_inferred_and_keeps_missing_questions():
    llm = lambda prompt: _raw([_analysis("市场规模？")])
    result = DeductionEngine(llm).filter_questions("调研任务", QUESTIONS)

    assert result["all_could_infer"] is False
    assert [q["question"] for q in result["must_ask"]] == ["预算范围？", "目标区域？"]
    assert result["uncovered_questions"] == ["预算范围？", "目标区域？"]
    assert result["coverage_complete"] is False
    assert result["requires_clarification"] is True
    assert result["headless_unclarified"] is True
    assert result["inferable"] == [{
        "original_question": "市场规模？",
        "method": "联网搜索",
        "reason": "可公开检索",
    }]


@pytest.mark.parametrize("analyses", [[], None])
def test_sync_empty_analyses_keep_every_question(analyses):
    payload = {"deduction_summary": "空", "dominant_perspectives": []}
    if analyses is not None:
        payload["analyses"] = analyses
    import json

    result = DeductionEngine(lambda prompt: json.dumps(payload)).filter_questions(
        "任务", QUESTIONS
    )

    assert result["all_could_infer"] is False
    assert [q["question"] for q in result["must_ask"]] == [q["question"] for q in QUESTIONS]
    assert len(result["uncovered_questions"]) == 3


def test_sync_question_id_and_question_field_matching_supports_complete_analysis():
    analyses = [
        {"question_id": "q1", **_analysis("市场规模？")},
        {"id": "q2", **_analysis("预算范围？", can_infer=False, must_ask=True,
                                  gain_level="high", refined_question="预算范围？")},
        {"question": "目标区域？", **_analysis("目标区域？")},
    ]
    result = DeductionEngine(lambda prompt: _raw(analyses)).filter_questions(
        "任务", QUESTIONS
    )

    assert result["coverage_complete"] is True
    assert result["uncovered_questions"] == []
    assert result["all_could_infer"] is False
    assert [q["question"] for q in result["must_ask"]] == ["预算范围？"]
    assert result["requires_clarification"] is True


def test_sync_complete_all_inferable_has_no_uncovered_and_no_headless_blocker():
    analyses = [_analysis(q["question"]) for q in QUESTIONS]
    result = DeductionEngine(lambda prompt: _raw(analyses)).filter_questions(
        "任务", QUESTIONS
    )

    assert result["coverage_complete"] is True
    assert result["uncovered_questions"] == []
    assert result["must_ask"] == []
    assert result["all_could_infer"] is True
    assert result["requires_clarification"] is False
    assert result["headless_unclarified"] is False


def test_async_partial_analysis_has_same_coverage_fallback():
    async def llm(prompt):
        return _raw([
            _analysis("市场规模？"),
            _analysis("预算范围？", can_infer=False, must_ask=True,
                      gain_level="high", refined_question="预算范围？"),
        ])

    result = asyncio.run(filter_questions_async(llm, "任务", QUESTIONS))

    assert result["all_could_infer"] is False
    assert [q["question"] for q in result["must_ask"]] == ["预算范围？", "目标区域？"]
    assert result["uncovered_questions"] == ["目标区域？"]
    assert result["coverage_complete"] is False
    assert result["headless_unclarified"] is True


def test_engine_headless_clarification_decision_helper():
    engine = DeductionEngine(lambda prompt: "")
    result = {
        "all_could_infer": False,
        "must_ask": [{"question": "预算？"}],
        "uncovered_questions": [],
    }

    assert engine.should_collect_clarification(result) is True
    assert engine.has_unresolved_questions(result) is True
    assert engine.should_collect_clarification({
        "all_could_infer": True, "must_ask": [], "uncovered_questions": []
    }) is False
    # 旧调用方保存的结果没有新增字段，也应安全识别必问。
    assert engine.should_collect_clarification({"must_ask": [{"question": "预算？"}]}) is True
    assert engine.should_collect_clarification({
        "all_could_infer": True, "must_ask": []
    }) is False
    assert engine.should_collect_clarification({
        "all_could_infer": False, "must_ask": []
    }) is True
    assert engine.has_unresolved_questions({
        "uncovered_questions": [], "uncovered_question_ids": ["q-empty"],
        "must_ask": [],
    }) is True


def test_sync_llm_failure_keeps_all_original_questions():
    def broken(prompt):
        raise RuntimeError("offline")

    result = DeductionEngine(broken).filter_questions("任务", QUESTIONS, max_keep=1)

    assert result["all_could_infer"] is False
    assert result["coverage_complete"] is False
    assert result["requires_clarification"] is True
    assert [q["question"] for q in result["must_ask"]] == [q["question"] for q in QUESTIONS]


def test_report_claim_inherits_stable_material_id_and_published_date():
    material = SimpleNamespace(
        material_id="mat_stable_1",
        url="https://example.com/report",
        title="年度报告",
        content="营收100亿元",
        published_date="2026-12-01",
    )
    ledger = ClaimLedger()
    claims = extract_claims_from_llm(
        "营收100亿元[1]。", writer="test.identity_date",
        ledger=ledger, materials=[material],
    )
    assert claims[0].source_id == "material:mat_stable_1"
    assert claims[0].source_date == "2026-12-01"


def test_legacy_material_without_id_keeps_position_source_id():
    ledger = ClaimLedger()
    claims = extract_claims_from_llm(
        "营收100亿元[1]。", writer="test.legacy_identity",
        ledger=ledger, materials=[_material("营收100亿元")],
    )
    assert claims[0].source_id == "material:1"


def test_legacy_analysis_without_ids_or_question_fields_uses_positional_compatibility():
    analyses = [
        {"can_infer": True, "must_ask": False, "gain_level": "low",
         "infer_method": "联网搜索", "reason": "r"},
        {"can_infer": True, "must_ask": False, "gain_level": "low",
         "infer_method": "联网搜索", "reason": "r"},
        {"can_infer": True, "must_ask": False, "gain_level": "low",
         "infer_method": "联网搜索", "reason": "r"},
    ]
    result = DeductionEngine(lambda prompt: _raw(analyses)).filter_questions(
        "任务", QUESTIONS
    )

    assert result["coverage_complete"] is True
    assert result["all_could_infer"] is True
    assert [item["original_question"] for item in result["inferable"]] == [
        q["question"] for q in QUESTIONS
    ]
