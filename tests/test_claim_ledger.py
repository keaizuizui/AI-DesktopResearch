# -*- coding: utf-8 -*-
"""ClaimLedger 引用绑定与空账本门禁的确定性回归测试。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.claim_ledger import (  # noqa: E402
    ClaimLedger,
    ClaimStatus,
    QualityGate,
    _claim_source_from_citation,
    extract_claims_from_llm,
)
from shared.search.models import SearchResult  # noqa: E402


def _material(content, url="https://example.com/source", title="素材"):
    return SearchResult(title=title, url=url, content=content)


def _claims_by_value(claims):
    return {claim.value: claim for claim in claims}


def test_same_sentence_two_values_bind_to_their_adjacent_citations():
    materials = [
        _material("甲为100亿元。", url="https://example.com/1"),
        _material("乙为20家。", url="https://example.com/2"),
    ]
    ledger = ClaimLedger()

    claims = extract_claims_from_llm(
        "甲为100亿元[1]，乙为20家[2]。",
        writer="test.chapter",
        ledger=ledger,
        materials=materials,
    )

    by_value = _claims_by_value(claims)
    assert set(by_value) == {"100亿元", "20家"}
    assert by_value["100亿元"].status == ClaimStatus.SUPPORTED
    assert by_value["20家"].status == ClaimStatus.SUPPORTED
    assert by_value["100亿元"].meta["citation_index"] == 1
    assert by_value["20家"].meta["citation_index"] == 2
    assert by_value["100亿元"].meta["number_miss"] is False
    assert by_value["20家"].meta["number_miss"] is False


def test_sentence_level_attribution_before_comma_remains_valid():
    materials = [_material("甲为100亿元。", url="https://example.com/1")]
    ledger = ClaimLedger()

    claims = extract_claims_from_llm(
        "据[1]，甲为100亿元。",
        writer="test.attribution",
        ledger=ledger,
        materials=materials,
    )

    assert len(claims) == 1
    assert claims[0].status == ClaimStatus.SUPPORTED
    assert claims[0].meta["citation_indices"] == [1]


def test_uncited_later_clause_does_not_inherit_previous_fact_citation():
    materials = [_material("甲为100亿元，乙为20家。", url="https://example.com/1")]
    ledger = ClaimLedger()

    claims = extract_claims_from_llm(
        "甲为100亿元[1]，乙为20家。",
        writer="test.uncited_later_clause",
        ledger=ledger,
        materials=materials,
    )

    by_value = _claims_by_value(claims)
    assert by_value["100亿元"].status == ClaimStatus.SUPPORTED
    assert by_value["20家"].status == ClaimStatus.UNSUPPORTED
    assert by_value["20家"].meta["citation_indices"] == []


def test_ledger_normalizes_adjacent_duplicate_citation_indices():
    materials = [_material("甲营收100亿元。")]
    ledger = ClaimLedger()

    claims = extract_claims_from_llm(
        "甲营收100亿元[1][1][1]。",
        writer="test.duplicate_indices",
        ledger=ledger,
        materials=materials,
    )

    assert claims[0].meta["citation_indices"] == [1]
    assert claims[0].meta["verified_citation_indices"] == [1]
    assert claims[0].meta["duplicate_citation_count"] == 2


def test_adjacent_multiple_citations_are_checked_until_support_is_found():
    materials = [
        _material("第一篇没有提到目标数值。", url="https://example.com/1"),
        _material("第二篇明确记载市场规模为100亿元。", url="https://example.com/2"),
    ]
    ledger = ClaimLedger()

    claims = extract_claims_from_llm(
        "市场规模为100亿元[1][2]。",
        writer="test.multi_citation",
        ledger=ledger,
        materials=materials,
    )

    assert len(claims) == 1
    claim = claims[0]
    assert claim.status == ClaimStatus.SUPPORTED
    assert claim.meta["number_miss"] is False
    assert claim.meta["citation_index"] == 2
    assert claim.source_id == f"material:{materials[1].material_id}"
    assert claim.meta["citation_indices"] == [1, 2]
    assert claim.meta["verified_citation_indices"] == [2]


def test_multiple_citations_are_all_checked_when_none_supports_the_number():
    materials = [
        _material("第一篇只有20家。", url="https://example.com/1"),
        _material("第二篇只有30家。", url="https://example.com/2"),
    ]
    ledger = ClaimLedger()

    claims = extract_claims_from_llm(
        "市场规模为100亿元[1][2]。",
        writer="test.multi_citation_miss",
        ledger=ledger,
        materials=materials,
    )

    assert len(claims) == 1
    claim = claims[0]
    assert claim.status == ClaimStatus.INFERRED
    assert claim.meta["number_miss"] is True
    assert claim.meta["citation_indices"] == [1, 2]
    assert claim.meta["number_miss_citation_indices"] == [1, 2]
    assert claim.meta["verified_citation_indices"] == []


def test_source_helper_keeps_legacy_first_citation_without_claim_value():
    materials = [
        _material("甲为100亿元。"),
        _material("乙为20家。"),
    ]

    resolved = _claim_source_from_citation(
        "甲为100亿元[1]，乙为20家[2]。", materials
    )

    assert len(resolved) == 6
    assert resolved[0] == 1
    assert resolved[1] == "https://example.com/source"
    assert resolved[5] == "甲为100亿元。"


def test_source_helper_can_use_claim_value_for_local_citation():
    materials = [
        _material("甲为100亿元。", url="https://example.com/1"),
        _material("乙为20家。", url="https://example.com/2"),
    ]

    idx, url, tier, nature, title, content = _claim_source_from_citation(
        "甲为100亿元[1]，乙为20家[2]。",
        materials,
        claim_value="20家",
    )

    assert (idx, url, content) == (2, "https://example.com/2", "乙为20家。")
    assert isinstance(tier, str)
    assert isinstance(nature, str)
    assert isinstance(title, str)


def test_out_of_range_citation_is_unsupported_and_visible_to_gate():
    materials = [_material("营收为30亿元。")]
    ledger = ClaimLedger()

    claims = extract_claims_from_llm(
        "营收为30亿元[9]。",
        writer="test.out_of_range",
        ledger=ledger,
        materials=materials,
    )

    assert len(claims) == 1
    claim = claims[0]
    assert claim.status == ClaimStatus.UNSUPPORTED
    assert claim.source_id == ""
    assert claim.meta["citation_index"] == 9
    assert "越界" in claim.source
    result = QualityGate(ledger).run_gate()
    assert result.passed is False
    assert result.unsupported_claims == [claim]


def test_gate_summarizes_no_citation_and_invalid_citation_reasons_separately():
    ledger = ClaimLedger()
    extract_claims_from_llm(
        "甲营收100亿元。", writer="test.reason.no_citation", ledger=ledger,
        materials=[_material("甲营收100亿元。")],
    )
    extract_claims_from_llm(
        "乙门店20家[99]。", writer="test.reason.invalid", ledger=ledger,
        materials=[_material("乙门店20家。")],
    )
    ledger.register_claim(
        "推断", "行业可能集中", status=ClaimStatus.INFERRED,
        writer="test.reason.inferred",
    )

    result = QualityGate(ledger).run_gate()

    assert len(result.unsupported_claims) == 3
    assert getattr(result, "unsupported_reason_counts", None) == {
        "no_citation": 1,
        "invalid_citation": 1,
        "other_inferred": 1,
    }
    assert result.passed is False


def test_empty_text_and_unloaded_materials_do_not_crash():
    ledger = ClaimLedger()
    assert extract_claims_from_llm(
        "", writer="test.empty", ledger=ledger, materials=[]
    ) == []
    assert _claim_source_from_citation("", []) == (0, "", "", "", "", "")

    claims = extract_claims_from_llm(
        "营收为30亿元[1]。",
        writer="test.no_materials",
        ledger=ledger,
        materials=[],
    )
    assert len(claims) == 1
    assert claims[0].status == ClaimStatus.UNSUPPORTED
    assert "素材表未加载" in claims[0].source


def test_blank_material_content_keeps_legacy_unverifiable_not_miss():
    ledger = ClaimLedger()
    material = _material("   ")

    claims = extract_claims_from_llm(
        "营收为30亿元[1]。",
        writer="test.blank_content",
        ledger=ledger,
        materials=[material],
    )

    assert len(claims) == 1
    assert claims[0].status == ClaimStatus.SUPPORTED
    assert claims[0].meta["number_miss"] is False


def test_empty_ledger_default_gate_behavior_remains_compatible():
    gate = QualityGate(ClaimLedger())

    result = gate.run_gate()
    positional_result = gate.run_gate(30)

    assert result.passed is True
    assert result.summary == "通过"
    assert result.warnings == []
    assert positional_result.passed is True
    assert positional_result.summary == "通过"


def test_require_claims_fails_empty_ledger_with_explicit_summary():
    gate = QualityGate(ClaimLedger())

    result = gate.run_gate(require_claims=True)

    assert result.passed is False
    assert result.no_claims is True
    assert result.missing_claims is True
    assert result.claim_count == 0
    assert "未提取到声明" in result.summary
    assert "未验证" in result.summary
    assert any("未提取到声明" in warning for warning in result.warnings)


def test_expected_content_present_implies_require_claims():
    gate = QualityGate(ClaimLedger())

    result = gate.run_gate(expected_content_present=True)

    assert result.passed is False
    assert result.no_claims is True
    assert result.missing_claims is True
    assert "未提取到声明" in result.summary


def test_expected_content_absent_does_not_require_claims():
    gate = QualityGate(ClaimLedger())

    result = gate.run_gate(expected_content_present=False)

    assert result.passed is True
    assert result.no_claims is True
    assert result.missing_claims is False
    assert result.claim_count == 0


def test_require_claims_passes_when_ledger_has_a_supported_claim():
    ledger = ClaimLedger()
    ledger.register_claim(
        "营收", "30亿元", source="https://example.com", source_id="material:1"
    )

    result = QualityGate(ledger).run_gate(require_claims=True)

    assert result.passed is True
    assert result.no_claims is False
    assert result.claim_count == 1


def test_zero_report_extraction_fails_even_when_search_claims_exist():
    ledger = ClaimLedger()
    ledger.register_claim(
        "搜索结果标题_0", "行业报告", source="https://example.com"
    )

    result = QualityGate(ledger).run_gate(
        require_claims=True, extracted_claim_count=0
    )

    assert result.passed is False
    assert result.claim_count == 1
    assert result.extracted_claim_count == 0
    assert result.no_claims is False
    assert result.missing_claims is True
    assert "未提取到声明" in result.summary


def test_nonzero_report_extraction_passes_with_search_claims():
    ledger = ClaimLedger()
    ledger.register_claim(
        "搜索结果标题_0", "行业报告", source="https://example.com"
    )
    ledger.register_claim(
        "report_metric:chapter:0", "30亿元", source="https://example.com/2"
    )

    result = QualityGate(ledger).run_gate(
        require_claims=True, extracted_claim_count=1
    )

    assert result.passed is True
    assert result.missing_claims is False
    assert result.extracted_claim_count == 1
