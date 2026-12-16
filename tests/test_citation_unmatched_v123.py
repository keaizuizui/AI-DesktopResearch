#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""无法可靠归位的引用不得集中堆到统稿全文末尾。"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "调研工具"))

import report_contract as rc  # noqa: E402


def _unrelated_sources(count=24, start=1):
    return "".join(
        f"量子材料实验编号{index}的相干观测值为{7300 + index}，"
        f"对应独立结论{index}。[{start + index}]"
        for index in range(count)
    )


def test_many_unmatched_citations_are_not_appended_to_report_end():
    source = _unrelated_sources()
    rewritten = "本章转向组织管理与渠道协同，讨论如何提升经销商协作效率。"

    restored = rc.preserve_citation_markers(source, rewritten)

    assert isinstance(restored, str)
    assert restored == rewritten
    assert re.findall(r"\[\d+\]", restored) == []


def test_matched_citation_stays_on_its_target_sentence():
    matched_source = "2024年华东营收100亿元[1]。"
    source = matched_source + _unrelated_sources(start=2)
    rewritten = (
        "2024年华东营收100亿元。"
        "本章转向组织管理与渠道协同，讨论如何提升经销商协作效率。"
    )

    restored = rc.preserve_citation_markers(source, rewritten)

    second_sentence = restored.index("本章转向")
    assert "[1]" in restored[:second_sentence]
    assert restored.count("[1]") == 1
    assert all(f"[{number}]" not in restored for number in range(2, 26))


def test_detailed_api_reports_occurrences_left_unplaced():
    detailed = getattr(rc, "preserve_citation_markers_with_stats", None)
    assert callable(detailed), "需要返回正文与未归位统计的详细 API"

    source = _unrelated_sources()
    rewritten = "本章转向组织管理与渠道协同，讨论如何提升经销商协作效率。"

    restored, stats = detailed(source, rewritten)

    assert restored == rewritten
    assert stats["unmatched_count"] == 24
    assert stats["dropped_count"] == 24
    assert stats["unmatched_markers"] == [f"[{number}]" for number in range(1, 25)]


def test_detailed_api_without_source_citations_has_zero_unmatched():
    detailed = getattr(rc, "preserve_citation_markers_with_stats", None)
    assert callable(detailed), "需要返回正文与未归位统计的详细 API"

    restored, stats = detailed("没有引用的源句。", "统稿后的句子。")

    assert restored == "统稿后的句子。"
    assert stats["unmatched_count"] == 0
    assert stats["dropped_count"] == 0
    assert stats["unmatched_markers"] == []
