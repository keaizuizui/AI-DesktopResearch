# -*- coding: utf-8 -*-
"""第四轮复核：声明事实锚点、推演显式结论与记忆墓碑召回的离线回归。"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for path in (ROOT, RESEARCH_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from shared.claim_ledger import (  # noqa: E402
    ClaimLedger,
    QualityGate,
    _extract_number_tokens,
    _unit_signature,
    extract_claims_from_llm,
)
from shared.deduction_engine import DeductionEngine  # noqa: E402
from memory import HybridMemoryStore  # noqa: E402


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    """这些测试只使用内存假实现，禁止误触 Ollama 或其他网络服务。"""
    import requests

    def _forbidden(*args, **kwargs):
        raise AssertionError("测试期间禁止网络请求")

    monkeypatch.setattr(requests, "post", _forbidden)


def _material(content):
    return SimpleNamespace(
        url="https://example.com/source",
        title="素材",
        content=content,
    )


@pytest.mark.parametrize(
    "text",
    [
        "甲营收100亿元[1]。乙营收100亿元[99]。",
        "甲营收100亿元[1]，乙营收100亿元[99]。",
    ],
)
def test_same_value_in_different_facts_keeps_separate_citations_and_invalid_index(text):
    ledger = ClaimLedger()

    claims = extract_claims_from_llm(
        text,
        writer="test.fact_anchor_dedup",
        ledger=ledger,
        materials=[_material("甲营收100亿元。")],
    )

    assert [claim.value for claim in claims] == ["100亿元", "100亿元"]
    assert [claim.meta["citation_indices"] for claim in claims] == [[1], [99]]
    assert claims[1].meta["invalid_citation_indices"] == [99]
    gate = QualityGate(ledger).run_gate()
    assert gate.invalid_citation_indices == [99]
    assert gate.invalid_citation_claims == [claims[1]]


def test_identical_sentence_repeated_extraction_is_still_deduplicated():
    ledger = ClaimLedger()

    claims = extract_claims_from_llm(
        "甲营收100亿元[1]。甲营收100亿元[1]。",
        writer="test.duplicate_sentence",
        ledger=ledger,
        materials=[_material("甲营收100亿元。")],
    )

    assert len(claims) == 1


def test_max_claims_still_limits_same_value_across_facts():
    claims = extract_claims_from_llm(
        "甲营收100亿元[1]。乙营收100亿元[99]。",
        writer="test.max_claims",
        ledger=ClaimLedger(),
        materials=[_material("甲营收100亿元。")],
        max_claims=1,
    )

    assert len(claims) == 1


def test_body_value_still_suppresses_identical_json_value_as_before():
    claims = extract_claims_from_llm(
        '营收100亿元。{"metric":"100亿元"}',
        writer="test.json_legacy_dedup",
        ledger=ClaimLedger(),
        materials=[_material("营收100亿元。")],
    )

    assert len(claims) == 1
    assert claims[0].meta["extracted_from"] == "text"


@pytest.mark.parametrize("unit", ["欧元", "港币", "辆", "名", "套"])
def test_generic_metric_extraction_and_invalid_citations_cover_supported_units(unit):
    ledger = ClaimLedger()
    claim_value = f"20{unit}"

    claims = extract_claims_from_llm(
        f"营收100亿元[1]，数量为{claim_value}[99]。",
        writer=f"test.unit.{unit}",
        ledger=ledger,
        materials=[_material("营收100亿元。")],
    )

    assert len(claims) == 2, [(c.value, c.meta) for c in claims]
    claim = next(c for c in claims if c.value == claim_value)
    assert claim.meta["citation_indices"] == [99]
    assert claim.meta["invalid_citation_indices"] == [99]
    assert QualityGate(ledger).run_gate().invalid_citation_indices == [99]


def test_rmb_is_not_reextracted_as_shorter_person_quantity():
    claims = extract_claims_from_llm(
        "营收20人民币[1]。",
        writer="test.rmb_not_people",
        ledger=ClaimLedger(),
        materials=[_material("")],
    )

    assert [claim.value for claim in claims] == ["20人民币"]


@pytest.mark.parametrize("text", ["行业排名第20名[1]。", "行业排名第 20 名[1]。"])
def test_rank_is_not_double_extracted_as_quantity(text):
    claims = extract_claims_from_llm(
        text,
        writer="test.rank_not_quantity",
        ledger=ClaimLedger(),
        materials=[_material("")],
    )

    assert [claim.value for claim in claims] == [text.split("[")[0].removeprefix("行业排名")]


@pytest.mark.parametrize("unit", ["欧元", "港币", "辆", "名", "套"])
def test_unit_signature_recognizes_the_same_supported_units(unit):
    tokens = _extract_number_tokens(f"20{unit}")

    assert len(tokens) == 1
    assert _unit_signature(tokens[0][1])[0] != "unknown"
    assert _unit_signature(unit)[0] != "unknown"


QUESTION = {"id": "q1", "question": "预算范围？", "explanation": "e", "impact": "i"}


def _raw(analyses):
    return json.dumps({
        "deduction_summary": "离线推演",
        "analyses": analyses,
        "dominant_perspectives": [],
    }, ensure_ascii=False)


def _analysis(**overrides):
    item = {
        "question_id": "q1",
        "original_question": QUESTION["question"],
        "can_infer": True,
        "must_ask": False,
        "gain_level": "low",
        "reason": "可检索",
        "infer_method": "联网搜索",
    }
    item.update(overrides)
    return item


def _deduce(analyses, questions=None):
    return DeductionEngine(lambda prompt: _raw(analyses)).filter_questions(
        "离线任务", questions or [QUESTION]
    )


def test_empty_paired_analysis_is_unresolved_but_coverage_remains_complete():
    result = _deduce([{}])

    assert result["coverage_complete"] is True
    assert result["uncovered_questions"] == []
    assert result["analyzed_count"] == 1
    assert result["inferable"] == []
    assert result["all_could_infer"] is False
    assert [q["question"] for q in result["must_ask"]] == [QUESTION["question"]]
    assert result["requires_clarification"] is True
    assert result["headless_unclarified"] is True


@pytest.mark.parametrize("gain_level", ["high", "medium"])
def test_non_low_gain_not_explicitly_inferable_is_not_silently_dropped(gain_level):
    result = _deduce([
        _analysis(can_infer=False, must_ask=False, gain_level=gain_level)
    ])

    assert result["coverage_complete"] is True
    assert result["uncovered_questions"] == []
    assert result["inferable"] == []
    assert result["all_could_infer"] is False
    assert [q["question"] for q in result["must_ask"]] == [QUESTION["question"]]
    assert result["requires_clarification"] is True
    assert result["headless_unclarified"] is True


def test_high_gain_missing_can_infer_is_unresolved_even_when_must_ask_false():
    item = _analysis(must_ask=False, gain_level="high")
    item.pop("can_infer")

    result = _deduce([item])

    assert result["inferable"] == []
    assert result["all_could_infer"] is False
    assert [q["question"] for q in result["must_ask"]] == [QUESTION["question"]]
    assert result["requires_clarification"] is True
    assert result["headless_unclarified"] is True


def test_low_gain_explicitly_not_inferable_and_not_must_ask_keeps_drop_contract():
    result = _deduce([
        _analysis(can_infer=False, must_ask=False, gain_level="low")
    ])

    assert result["coverage_complete"] is True
    assert result["inferable"] == []
    assert result["must_ask"] == []
    assert result["all_could_infer"] is True
    assert result["requires_clarification"] is False
    assert result["headless_unclarified"] is False


def _memory_item(material_id, score, text):
    return {
        "score": score,
        "text": text,
        "meta": {
            "material_id": material_id,
            "url": f"https://example.com/{material_id}",
            "title": material_id,
        },
    }


def _memory_with_vector_rank(items):
    store = object.__new__(HybridMemoryStore)
    store.cfg = {}
    store.llm = None
    store._all_metas = [item["meta"] for item in items]
    store._tombstoned_ids = set()
    calls = []

    def vector_search(query, top_k=10):
        calls.append(top_k)
        return items[:top_k]

    store.vector_store = SimpleNamespace(search=vector_search)
    store.bm25_store = SimpleNamespace(search=lambda query, top_k=10: [])
    return store, calls


def test_search_expands_recall_past_leading_tombstones_and_get_by_ids_still_filters():
    items = [
        _memory_item("mat_dead_1", 3.0, "dead one"),
        _memory_item("mat_dead_2", 2.0, "dead two"),
        _memory_item("mat_active", 1.0, "active"),
    ]
    store, _ = _memory_with_vector_rank(items)
    assert store.remove(material_ids=["mat_dead_1", "mat_dead_2"]) == 2

    assert store.search("离线查询", top_k=0) == []
    results = store.search("离线查询", top_k=1)

    assert [item["meta"]["material_id"] for item in results] == ["mat_active"]
    assert results[0]["score"] == 1.0
    assert [item["meta"]["material_id"] for item in store.get_by_ids([
        "mat_dead_1", "mat_dead_2", "mat_active"
    ])] == ["mat_active"]
