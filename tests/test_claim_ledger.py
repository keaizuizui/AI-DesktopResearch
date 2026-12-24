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
    _citation_indices_for_claim,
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


def test_single_sentence_end_citation_group_covers_earlier_parallel_metrics():
    sentence = (
        "据Euromonitor数据，2025年国内无糖茶市场规模达368.47亿元，"
        "同比增长31.49%，2019-2025年复合增速达28.77%[60]。"
    )

    assert _citation_indices_for_claim(sentence, "368.47亿元") == [60]
    assert _citation_indices_for_claim(sentence, "31.49%") == [60]
    assert _citation_indices_for_claim(sentence, "28.77%") == [60]


def test_sentence_end_fallback_accepts_adjacent_group_and_trailing_delimiters():
    sentence = "市场规模为100亿元，同比增长20%[58][50]）。 |"

    assert _citation_indices_for_claim(sentence, "100亿元") == [58, 50]
    assert _citation_indices_for_claim(sentence, "20%") == [58, 50]


def test_sentence_end_fallback_is_not_used_for_multiple_citation_groups():
    sentence = "甲为100亿元[1]，乙为20亿元[2]。"

    assert _citation_indices_for_claim(sentence, "20亿元") == [2]
    # 前一事实仍只使用自己的 [1]，不能因整句末尾存在 [2] 而改绑。
    assert _citation_indices_for_claim(sentence, "100亿元") == [1]


def test_sentence_end_fallback_requires_citation_at_actual_sentence_end():
    sentence = "甲为100亿元[1]，随后还有实际说明文字。"

    assert _citation_indices_for_claim(sentence, "100亿元") == [1]
    # 当前值位于引用之后，不允许反向借用前面的引用组。
    later_value = "20家"
    later_sentence = "前文[1]之后，乙门店达到20家。"
    assert _citation_indices_for_claim(later_sentence, later_value) == []


def test_sentence_end_fallback_does_not_merge_separate_clause_citations():
    sentence = "甲为100亿元[1]；乙为20家。[2]"

    assert _citation_indices_for_claim(sentence, "100亿元") == [1]
    assert _citation_indices_for_claim(sentence, "20家") == [2]


def test_sentence_end_fallback_does_not_cross_terminal_sentence_boundary():
    first = "甲为100亿元。乙为20家[2]。"

    assert _citation_indices_for_claim(first, "100亿元") == []
    assert _citation_indices_for_claim(first, "20家") == [2]

    second = "甲为100亿元！\n乙为20家[2]。"
    assert _citation_indices_for_claim(second, "100亿元") == []
    assert _citation_indices_for_claim(second, "20家") == [2]

    assert _citation_indices_for_claim("甲为100亿元。\n[1]", "100亿元") == []
    assert _citation_indices_for_claim("甲为100亿元。\r\n[1]", "100亿元") == []


def test_sentence_end_group_does_not_cross_semicolon_between_facts():
    sentence = "甲为100亿元；乙为20家[2]。"

    assert _citation_indices_for_claim(sentence, "100亿元") == []
    assert _citation_indices_for_claim(sentence, "20家") == [2]


def test_new_fallback_does_not_cross_ascii_or_fullwidth_period_after_local_miss():
    # 值后的逗号让 HEAD 局部片段先结束；这里只约束新增回退，不修改
    # HEAD 在没有该逗号时跨过“. ”的既有行为。
    for sentence in (
        "甲为100亿元，. 乙为20家[2]。",
        "甲为100亿元，． 乙为20家[2]。",
        "甲为100亿元，详情见前文.乙为20家[2]。",
        "甲为100亿元，详情见前文．乙为20家[2]。",
    ):
        assert _citation_indices_for_claim(sentence, "100亿元") == []


def test_existing_table_citation_binding_is_not_cleared_by_end_guard():
    sentence = "| 大众低价带 | 鸣鸣很忙乌龙茶 | 1.9元 | [11] |"

    # HEAD 的旧局部逻辑本来就能绑定 [11]，新回退不得清空它。
    assert _citation_indices_for_claim(sentence, "1.9元") == [11]


def test_existing_parenthetical_citation_binding_is_not_cleared_by_end_guard():
    sentence = "生产高纯度儿茶素（≥98%）并开展后续研究[38]。"

    # HEAD 旧局部逻辑已绑定 [38]；新增回退的括号边界不得清空它。
    assert _citation_indices_for_claim(sentence, "98%") == [38]


def test_new_fallback_does_not_cross_table_columns_after_local_miss():
    sentence = "| 甲为100亿元， | 乙为20家[2] |"

    # 只验证旧局部逻辑未绑定时，新回退不得跨列新增绑定。
    assert _citation_indices_for_claim(sentence, "100亿元") == []


def test_sentence_end_group_still_covers_same_markdown_table_cell():
    sentence = "| 规模 | 368.47亿元，同比31.49%[60] |"

    assert _citation_indices_for_claim(sentence, "368.47亿元") == [60]
    assert _citation_indices_for_claim(sentence, "31.49%") == [60]


def test_new_fallback_does_not_cross_parentheses_after_local_miss():
    cases = (
        "甲为100亿元，（乙为20家[2]）。",
        "甲为100亿元，(乙为20家[2])。",
        "甲为100亿元，〔乙为20家[2]〕。",
        "甲为100亿元，【乙为20家[2]】。",
        "甲为100亿元，「乙为20家[2]」。",
    )
    for sentence in cases:
        # 逗号使旧局部片段先结束；此处只测试新增回退的嵌套边界。
        assert _citation_indices_for_claim(sentence, "100亿元") == []


def test_decimal_points_are_not_sentence_boundaries_for_end_group():
    sentence = "规模为368.47亿元，同比增长31.49%[60]。"

    assert _citation_indices_for_claim(sentence, "368.47亿元") == [60]
    assert _citation_indices_for_claim(sentence, "31.49%") == [60]


def test_legacy_citation_immediately_after_terminal_period_is_preserved():
    assert _citation_indices_for_claim("甲为100亿元。[1]", "100亿元") == [1]
    assert _citation_indices_for_claim("甲为100亿元；[1]", "100亿元") == []


def test_sentence_end_citation_rebinds_earlier_metric_only_after_local_miss():
    materials = [_material("市场规模为368.47亿元，同比增长31.49%。",
                          url="https://example.com/60")]
    ledger = ClaimLedger()

    claims = extract_claims_from_llm(
        "2025年市场规模达368.47亿元，同比增长31.49%[1]。",
        writer="test.sentence_end_parallel",
        ledger=ledger,
        materials=materials,
    )

    by_value = _claims_by_value(claims)
    assert by_value["368.47亿元"].meta["citation_indices"] == [1]
    assert by_value["31.49%"].meta["citation_indices"] == [1]
    assert by_value["368.47亿元"].status == ClaimStatus.SUPPORTED
    assert by_value["31.49%"].status == ClaimStatus.SUPPORTED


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


def test_sentence_end_single_group_covers_parallel_metrics_with_enumeration_comma():
    sentence = (
        "据Euromonitor数据，2025年国内无糖茶市场规模达368.47亿元、"
        "同比增长31.49%、2019—2025年复合增速高达28.77%[49]。"
    )

    assert _citation_indices_for_claim(sentence, "368.47亿元") == [49]
    assert _citation_indices_for_claim(sentence, "31.49%") == [49]
    assert _citation_indices_for_claim(sentence, "28.77%") == [49]


def test_multiple_citation_groups_still_bind_nearest_group():
    sentence = "甲为100亿元，乙为20亿元[2]，丙为30亿元[3]。"

    assert _citation_indices_for_claim(sentence, "100亿元") == []
    assert _citation_indices_for_claim(sentence, "20亿元") == [2]
    assert _citation_indices_for_claim(sentence, "30亿元") == [3]


def test_meta_commentary_sentence_numbers_are_not_extracted_as_claims():
    meta_sentences = (
        "需要说明的是，原稿中“农夫山泉市占率79.36%、与三得利合计87.3%”的表述"
        "存在口径疑点，公开素材中未见该组数据的原始出处，故本稿不再引用该组数值。",
        "原稿引用的市占率数据（79.36%、87.3%、12.7%）在公开素材中未见原始出处与"
        "口径说明，本稿已予剔除。",
        "需特别提示，1058亿元口径存在数学张力，该组数据内部一致性存疑，"
        "建议以368.47亿元口径为主。",
    )
    for meta_sentence in meta_sentences:
        ledger = ClaimLedger()
        claims = extract_claims_from_llm(
            meta_sentence + "2025年市场规模达368.47亿元[1]。",
            writer="report.chapter_0",
            ledger=ledger,
            materials=[_material("2025年市场规模达368.47亿元。")],
        )
        assert [claim.value for claim in claims] == ["368.47亿元"]
        assert claims[0].status == ClaimStatus.SUPPORTED


def test_business_negation_clause_does_not_drop_positive_fact_metric():
    materials = [_material("公司直营门店增至500家。")]
    cases = (
        ("公司不再使用加盟模式，直营门店增至500家。", ClaimStatus.UNSUPPORTED),
        ("公司不再使用加盟模式，直营门店增至500家[1]。", ClaimStatus.SUPPORTED),
    )
    for sentence, expected_status in cases:
        ledger = ClaimLedger()
        claims = extract_claims_from_llm(
            sentence,
            writer="report.chapter_0",
            ledger=ledger,
            materials=materials,
        )
        assert [claim.value for claim in claims] == ["500家"]
        assert claims[0].status == expected_status


def test_meta_commentary_clause_only_skips_metrics_in_that_clause():
    materials = [_material("2025年市场规模达368.47亿元，公司直营门店增至500家。")]
    cases = (
        (
            "原稿中“市占率79.36%、与三得利合计87.3%”的说法存在口径疑点，"
            "本稿已予剔除，2025年市场规模达368.47亿元[1]。",
            "368.47亿元",
        ),
        (
            "本稿已予剔除市占率79.36%、87.3%等数据，"
            "2025年市场规模达368.47亿元[1]。",
            "368.47亿元",
        ),
        (
            "公司不再使用该组数据（79.36%、87.3%），直营门店增至500家[1]。",
            "500家",
        ),
        (
            "原稿中“市占率79.36%，两家合计87.3%”的数据，本稿已予剔除，"
            "2025年市场规模达368.47亿元[1]。",
            "368.47亿元",
        ),
        (
            "本稿不再使用79.36%和87.3%这组数据，"
            "2025年市场规模达368.47亿元[1]。",
            "368.47亿元",
        ),
        (
            "本稿已予剔除旧指标，公司采用“直营模式”，门店增至500家[1]，"
            "定位为“社区门店”。",
            "500家",
        ),
        (
            "本稿已予剔除旧指标，公司公告称“直营门店增至500家[1]”。",
            "500家",
        ),
        (
            "公司不再使用旧系统处理数据且直营门店增至500家[1]。",
            "500家",
        ),
    )
    for sentence, expected_value in cases:
        ledger = ClaimLedger()
        claims = extract_claims_from_llm(
            sentence,
            writer="report.chapter_0",
            ledger=ledger,
            materials=materials,
        )
        assert [claim.value for claim in claims] == [expected_value]
        assert claims[0].status == ClaimStatus.SUPPORTED


def test_gate_statistics_only_count_report_claims():
    ledger = ClaimLedger()
    ledger.register_claim(
        "素材合成摘要:无糖茶", "推断摘要", status=ClaimStatus.INFERRED,
        writer="material_synthesizer",
    )
    ledger.register_claim(
        "搜索结果标题_0", "行业报告", source="https://example.com",
        writer="search_engine",
    )
    ledger.register_claim(
        "report_metric:report.chapter_0:0", "368.47亿元",
        status=ClaimStatus.UNSUPPORTED, writer="report.chapter_0",
    )
    ledger.register_claim(
        "report_metric:report.chapter_0:1", "31.49%",
        source="https://example.com/2", writer="report.chapter_0",
    )
    ledger.register_claim(
        "report_metric:report.chapter_0:2", "100亿元",
        status=ClaimStatus.INFERRED, writer="report.chapter_0",
        meta={"number_miss": True},
    )
    ledger.register_claim(
        "report_metric:report.chapter_0:3", "推断结论",
        status=ClaimStatus.INFERRED, writer="report.chapter_0",
    )

    result = QualityGate(ledger).run_gate()

    assert result.claim_count == 4
    assert len(result.number_miss_claims) == 1
    assert len(result.unsupported_claims) == 2
    assert {claim.writer for claim in result.unsupported_claims} == {"report.chapter_0"}
    assert result.unsupported_reason_counts == {
        "no_citation": 1,
        "invalid_citation": 0,
        "other_inferred": 1,
    }


def test_gate_keeps_legacy_claim_without_writer_in_statistics():
    ledger = ClaimLedger()
    claim = ledger.register_claim(
        "legacy_metric", "100亿元", status=ClaimStatus.UNSUPPORTED
    )

    result = QualityGate(ledger).run_gate()

    assert result.claim_count == 1
    assert result.unsupported_claims == [claim]
    assert result.unsupported_reason_counts["no_citation"] == 1


def test_gate_treats_non_report_only_ledger_as_no_report_claims():
    ledger = ClaimLedger()
    ledger.register_claim(
        "素材合成摘要:无糖茶", "推断摘要", status=ClaimStatus.INFERRED,
        writer="material_synthesizer",
    )

    result = QualityGate(ledger).run_gate(require_claims=True)

    assert result.claim_count == 0
    assert result.no_claims is True
    assert result.missing_claims is True
    assert result.passed is False


def test_table_row_binds_via_source_column():
    row = "| 国标项目周期 | 15个月 | 工信部提出并归口，中国电子技术标准化研究院起草 | [7] |"
    assert _citation_indices_for_claim(row, "15个月") == [7]
    row2 = (
        "| 中国固态电池市场规模 | 约197亿元，同比增长107.4% | "
        "市场规模（差异164.6个百分点） | 共研网[2] |"
    )
    assert _citation_indices_for_claim(row2, "197亿元") == [2]
    assert _citation_indices_for_claim(row2, "107.4%") == [2]
    row3 = "| 联赢激光全固态中试线设备客户数 | 2家行业头部客户 | 客户数口径 | [58] |"
    assert _citation_indices_for_claim(row3, "2家") == [58]
    row4 = "| 甲为100亿元， | 乙为20家[2] |"
    assert _citation_indices_for_claim(row4, "100亿元") == []


def test_citation_fallback_allows_trailing_note_and_semicolon():
    s1 = "该路线成本约200万元/吨[87]，但仍远高于氧化物路线主要原料成本。"
    assert _citation_indices_for_claim(s1, "200万元") == [87]
    s2 = "从区域格局看，亚太贡献全球73%产能，中国、日本、韩国主导[52]；"
    assert _citation_indices_for_claim(s2, "73%") == [52]


def test_citation_fallback_strips_explanatory_parenthetical_only():
    s = "Li₂S占硫化物电解质材料成本约70%—88%（该来源为未评级信源，仅作选材参考）[7]。"
    assert _citation_indices_for_claim(s, "70%—88%") == [7]
    assert _citation_indices_for_claim("甲为100亿元，（乙为20家[2]）。", "100亿元") == []


def test_citation_fallback_binds_adjacent_group_but_not_other_facts():
    s = "液态电解质质量占比5%已远低于国家标准规定的判定阈值[77][78]。"
    assert _citation_indices_for_claim(s, "5%") == [77, 78]
    assert _citation_indices_for_claim(
        "甲为100亿元，乙为20亿元[2]，丙为30亿元[3]。", "100亿元") == []


def test_percentage_point_claim_not_truncated_to_quantity():
    claims = extract_claims_from_llm(
        "两者增速差异达164.6个百分点，口径差异明显。",
        writer="test.pp",
        ledger=ClaimLedger(),
        materials=[],
        max_claims=10,
    )
    values = [claim.value for claim in claims]
    assert "164.6个百分点" in values
    assert "164.6个" not in values


def test_citation_fallback_rejects_intervening_numeric_fact_with_trailing_note():
    sentence = "甲为100亿元，乙为20亿元[2]，口径待核。"
    assert _citation_indices_for_claim(sentence, "100亿元") == []
    assert _citation_indices_for_claim(sentence, "20亿元") == [2]


def test_table_row_does_not_bind_short_fact_cell_as_source_label():
    assert _citation_indices_for_claim("| 甲为100亿元， | 乙为龙头[2] |", "100亿元") == []
    assert _citation_indices_for_claim("| 甲为100亿元， | 来源：共研网[2] |", "100亿元") == [2]


def test_energy_and_ton_units_are_recognized():
    from shared.claim_ledger import _numbers_match
    assert _numbers_match("80吨", "2025年产量为80吨。") is True
    assert _numbers_match("31.7吉瓦时", "装车31.7吉瓦时。") is True
    assert _numbers_match("31.7GWh", "装车31.7吉瓦时。") is True
    assert _numbers_match("90吨", "2025年产量为80吨。") is False


def test_fact_card_numbers_are_verified_when_content_is_polluted():
    material = SearchResult(
        title="华泰无糖茶研报",
        url="https://example.com/fact-card",
        content="无关英文论文摘要 Migraine beyond attacks。",
        fact_card="据马上赢，东方树叶以超80%的份额稳居无糖茶龙头，市场规模将达500亿元。",
    )
    ledger = ClaimLedger()

    claims = extract_claims_from_llm(
        "东方树叶份额超80%[1]，无糖茶规模达500亿元[1]。",
        writer="test.fact_card",
        ledger=ledger,
        materials=[material],
    )

    by_value = _claims_by_value(claims)
    assert by_value["80%"].status == ClaimStatus.SUPPORTED
    assert by_value["80%"].meta["number_miss"] is False
    assert by_value["500亿元"].status == ClaimStatus.SUPPORTED
    assert by_value["500亿元"].meta["number_miss"] is False


def test_composite_unit_shares_unit_across_slash_and_keeps_dates_unknown():
    from shared.claim_ledger import (
        _extract_number_tokens,
        _numbers_match_tokens,
        _unit_signature,
    )

    tokens = _extract_number_tokens(
        "农夫山泉26H1收入/归母净利润297.2/88.9亿元，同比+16.0%/+16.6%。")
    assert _numbers_match_tokens("297.2亿元", tokens) is True
    assert _numbers_match_tokens("88.9亿元", tokens) is True
    assert _numbers_match_tokens("297.2%", tokens) is False

    year_tokens = _extract_number_tokens("2024/2025年行业规模持续扩容。")
    assert _numbers_match_tokens("2024亿元", year_tokens) is False
    assert _numbers_match_tokens("2025年", year_tokens) is True
    assert not any(
        _unit_signature(unit) == ("currency", "CNY")
        for _, unit in year_tokens
    )

    plain_tokens = _extract_number_tokens("抽样比例1/2。")
    assert all(_unit_signature(unit)[0] == "unknown"
               for _, unit in plain_tokens)


def test_citation_priority_for_attribution_prefix_and_parenthetical_note():
    from shared.claim_ledger import _citation_indices_for_claim

    sentence = (
        "[5]所载“26H1份额超80%”与[1]所载“2026年Q3份额88.7%”"
        "分属不同时间口径。"
    )
    assert _citation_indices_for_claim(sentence, "80%") == [5]
    assert _citation_indices_for_claim(sentence, "88.7%") == [1]

    annotated = (
        "80%以上（上半年口径）[5]与87.8%（Q2口径）[16]、"
        "88.7%（Q3线下零售口径）[1]之间差异源于统计口径不同。"
    )
    assert _citation_indices_for_claim(annotated, "80%") == [5]
    assert _citation_indices_for_claim(annotated, "87.8%") == [16]
    assert _citation_indices_for_claim(annotated, "88.7%") == [1]

    assert _citation_indices_for_claim(
        "据[5]披露，26H1份额超80%，其余品牌低于20%[1]。", "80%") == [5]
    # 反向：跨事实/多引用组仍保持原安全边界，不误借后一事实引用。
    assert _citation_indices_for_claim(
        "甲为100亿元，乙为20亿元[2]，丙为30亿元[3]。", "100亿元") == []


def test_extraction_prefers_attribution_and_parenthetical_citation_groups():
    materials = [
        _material("2026年Q3份额88.7%。", url="https://example.com/1"),
        _material("无关来源。", url="https://example.com/2"),
        _material("无关来源二。", url="https://example.com/3"),
        _material("无关来源三。", url="https://example.com/4"),
        _material("26H1份额超80%。", url="https://example.com/5"),
    ]
    claims = extract_claims_from_llm(
        "[5]所载“26H1份额超80%”与[1]所载“2026年Q3份额88.7%”"
        "分属不同时间口径。",
        writer="test.attribution.priority",
        ledger=ClaimLedger(),
        materials=materials,
    )
    by_value = _claims_by_value(claims)
    assert by_value["80%"].status == ClaimStatus.SUPPORTED
    assert by_value["80%"].meta["citation_indices"] == [5]
    assert by_value["80%"].meta["number_miss"] is False
    assert by_value["88.7%"].status == ClaimStatus.SUPPORTED
    assert by_value["88.7%"].meta["citation_indices"] == [1]
    assert by_value["88.7%"].meta["number_miss"] is False
