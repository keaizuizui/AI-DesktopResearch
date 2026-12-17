#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""独立章节质量契约：零 LLM、可离线回放的 v123 故障回归。"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for path in (ROOT, RESEARCH_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import chapter_guard as cg


def test_real_empty_input_polish_reply_is_invalid_meta_and_truncated():
    # 样本改写自 gui_25p_20261216 的真实 02.md。
    text = (
        "### 第2章\n\n你的消息中「【本章内容】」下方是空的，我没有取得需要润色的"
        "第2章正文。请把完整章节内容粘贴过来，我会按你的要求直接输出润色后的完整正文："
        "从「### 第2章」开头，保留全部数据、引用标注、表格结构和专业术语，"
        "删除套话、元叙述前缀、内部标记与转义符，并且不做解释。"
    )
    result = cg.analyze_chapter(text, expected_title="增长驱动", index=1)

    assert result["valid"] is False
    assert result["likely_meta_reply"] is True
    assert result["effective_chars"] == 0
    assert any("meta" in issue for issue in result["issues"])


def test_real_cannot_polish_without_source_reply_is_invalid():
    # 样本改写自真实 07.md。
    text = (
        "### 第7章\n\n请提供第7章的完整正文内容。当前消息中「【本章内容】」后为空，"
        "我无法在缺少原文的情况下进行润色。\n\n"
        "收到正文后，我将按要求直接输出润色后的章节正文，不会改变结构。"
    )
    result = cg.analyze_chapter(text)

    assert result["valid"] is False
    assert result["likely_meta_reply"] is True
    assert result["effective_chars"] == 0
    assert "empty_body" in result["issues"]


@pytest.mark.parametrize("text", [
    "",
    "   \n### 市场规模与增速\n\n> [1][2][3]\n",
    "### 竞争格局\n\n|---|---|\n| 指标 | 数值 |\n|---|---:|\n",
])
def test_empty_heading_only_and_table_skeleton_are_invalid(text):
    result = cg.analyze_chapter(text)

    assert result["valid"] is False
    assert result["effective_chars"] == 0
    assert any(issue in {"empty_body", "table_without_data"} for issue in result["issues"])


def test_unclosed_code_fence_is_truncated_even_with_other_text():
    text = "### 技术路径\n\n正文先给出完整判断。\n\n```python\nprint('未闭合')"
    result = cg.analyze_chapter(text)

    assert result["valid"] is False
    assert result["truncated"] is True
    assert "unclosed_code_fence" in result["issues"]


def test_real_unfinished_heading_is_truncated():
    # 真实 01.md 的末行；前面允许存在完整摘要。
    text = (
        "### 核心发现摘要\n\n" + "行业总量收缩而品类扩张，头部份额继续提升。" * 8
        + "\n\n#### 规模与增速：增速换挡，"
    )
    result = cg.analyze_chapter(text, expected_title="核心发现摘要")

    assert result["valid"] is False
    assert result["truncated"] is True
    assert "unfinished_heading" in result["issues"]


def test_real_dangling_heading_without_trailing_comma_is_invalid():
    # 真实 01.md 的最后一行实际没有逗号；标题后没有任何正文。
    text = (
        "### 核心发现摘要\n\n" + "行业总量收缩而品类扩张，头部份额继续提升。" * 8
        + "\n\n#### 规模与增速：增速换挡"
    )
    result = cg.analyze_chapter(text)

    assert result["valid"] is False
    assert result["truncated"] is True
    assert "empty_trailing_heading" in result["issues"]


def test_very_short_normal_summary_is_not_rejected_by_minimum_length():
    result = cg.analyze_chapter("### 摘要\n\n增速放缓。")

    assert result["valid"] is True, result["issues"]
    assert result["issues"] == []


def test_real_truncated_table_row_is_invalid():
    # 真实 04.md 最后一行在“升至”处中断，且没有收尾竖线。
    text = (
        "### 集中度\n\n" + "三条数据链共同指向集中度提升。" * 6
        + "\n\n| 指标 | 数值 | 时点 | 来源 |\n|---|---|---|---|\n"
        "| CR5 | 96.79% | 2026年 | [35] |\n"
        "| 无糖茶占即饮茶销售额比重 | 28.2%（2024年旺季）升至"
    )
    result = cg.analyze_chapter(text)

    assert result["valid"] is False
    assert result["truncated"] is True
    assert "truncated_table" in result["issues"]


def test_citation_only_chapter_and_real_reference_pileup_are_invalid():
    citation_only = "### 文献摘录\n\n[1] [2][3][4][5][6][7][8][9]"
    only = cg.analyze_chapter(citation_only)
    assert only["valid"] is False
    assert only["citation_spam"] is True
    assert only["effective_chars"] == 0

    # 真实 08.md 段末引用堆积，保留少量事实以区分“引用太多”与空章。
    pileup = (
        "### 策略含义\n\n**渠道层面：竞争单位是体系而非单品。** "
        "截至2025年末，农夫有效控制的网点数量"
        + "[23] [23][23][23][11][23][23][23][25][19][23][21][23][23][26][3]"
    )
    result = cg.analyze_chapter(pileup)
    assert result["valid"] is False
    assert result["citation_spam"] is True
    assert "citation_spam" in result["issues"]


def test_normal_short_summary_list_table_and_citations_pass():
    cases = [
        "### 核心结论\n\n市场仍在增长，但增速放缓。",
        "### 渠道变化\n\n- 线上占比提升。\n- 即时零售扩张。\n- 区域下沉加速。",
        (
            "### 市场规模\n\n| 指标 | 数值 |\n|---|---:|\n"
            "| 规模 | 100亿元 |\n\n数据来自公开资料[1]。"
        ),
        "### 竞争格局\n\n头部份额提升[1][2]，第二梯队仍有区域机会[3]。",
        "### 方法说明\n\n> 本报告仅使用公开资料。\n\n结论仅供参考。",
    ]
    for text in cases:
        result = cg.analyze_chapter(text)
        assert result["valid"] is True, (text, result["issues"])
        assert result["issues"] == []
        assert result["effective_chars"] > 0


def test_sentence_without_final_punctuation_is_not_always_truncated():
    # 普通短结论、标题和列表项经常没有句号，不能按“缺标点”误杀。
    text = "### 区域观察\n\n华东规模领先，华南增速较快\n\n- 下沉市场仍有空间"
    result = cg.analyze_chapter(text)
    assert result["valid"] is True
    assert result["truncated"] is False


def test_obviously_cut_off_body_without_punctuation_is_truncated():
    text = "### 市场规模\n\n" + "公开数据显示市场规模持续扩张，头部企业加速布局渠道。" * 4 + "\n\n2024年占比由28.2%升至"
    result = cg.analyze_chapter(text)
    assert result["valid"] is False
    assert result["truncated"] is True
    assert "sudden_cutoff" in result["issues"]


def test_validate_chapters_reports_indices_count_order_and_title_similarity():
    expected = ["市场规模与增速", "竞争格局", "渠道变革"]
    chapters = [
        "### 竞争格局\n\n" + "竞争分析正文。" * 12,
        "### 市场规模\n\n" + "规模分析正文。" * 12,
        "### 完全无关的附录\n\n" + "其他内容正文。" * 12,
    ]
    result = cg.validate_chapters(chapters, expected)

    assert result["valid"] is False
    assert result["invalid_indices"] == [0, 1, 2]
    assert len(result["chapters"]) == 3
    assert result["chapters"][0]["index"] == 0
    assert any(issue.startswith("order_mismatch") for issue in result["issues"])
    assert any(issue.startswith("title_mismatch:2") for issue in result["issues"])


def test_validate_chapters_detects_missing_and_extra_count():
    expected = ["市场规模", "竞争格局", "渠道变革"]
    chapters = [
        "### 市场规模\n\n" + "规模分析正文。" * 12,
        "### 竞争格局\n\n" + "竞争分析正文。" * 12,
    ]
    result = cg.validate_chapters(chapters, expected)

    assert result["valid"] is False
    assert any(issue.startswith("chapter_count_mismatch") for issue in result["issues"])
    assert any(issue.startswith("missing_chapter") for issue in result["issues"])


def test_validate_chapters_without_outline_does_not_enforce_order():
    chapters = [
        "### 竞争格局\n\n" + "竞争分析正文，包含份额与品牌动作。" * 8,
        "### 市场规模\n\n" + "规模分析正文，包含销量与金额数据。" * 8,
    ]
    result = cg.validate_chapters(chapters)

    assert result["valid"] is True, result["issues"]
    assert result["invalid_indices"] == []


def test_validate_chapters_accepts_matching_titles_and_returns_details():
    expected = ["市场规模与增速", "竞争格局"]
    chapters = [
        "### 市场规模\n\n" + "规模分析正文。" * 12,
        "### 竞争格局与品牌梯队\n\n" + "竞争分析正文。" * 12,
    ]
    result = cg.validate_chapters(chapters, expected)

    assert result["valid"] is True, result["issues"]
    assert result["issues"] == []
    assert result["invalid_indices"] == []
    assert all(item["valid"] for item in result["chapters"])


def test_non_string_inputs_fail_closed_without_raising():
    result = cg.analyze_chapter(None)
    assert result["valid"] is False
    assert "empty_body" in result["issues"]

    batch = cg.validate_chapters(["### 正常章节\n\n这是一段足够长的正常正文。" * 4, None])
    assert batch["valid"] is False
    assert batch["invalid_indices"] == [1]


def test_analyze_chapter_exposes_requested_index():
    result = cg.analyze_chapter("### 正常章节\n\n" + "正常正文内容。" * 10, index=4)
    assert result["index"] == 4


def test_ai_knowledge_marker_does_not_invalidate_substantive_chapter():
    text = (
        "### 【AI训练知识】增长驱动与渗透路径\n\n"
        + "日本市场的可比经验显示，供给丰富度与渠道渗透是品类扩张的重要条件。" * 5
    )
    result = cg.analyze_chapter(text, expected_title="完全不同的标题")

    assert result["valid"] is True, result["issues"]
    assert result["likely_meta_reply"] is False


@pytest.mark.parametrize("text", [
    "### 市场规模\n\n本章生成失败，请稍后重试。",
    (
        "### 市场规模\n\n> 本章补搜3次仍无素材，AI 知识填充未产出有效正文。"
        "请在【控制面修改】输入关键词后点击【补搜本章】重试。"
    ),
])
def test_failed_or_retry_placeholder_is_invalid(text):
    result = cg.analyze_chapter(text)

    assert result["valid"] is False
    assert "placeholder" in result["issues"]


def test_single_chapter_expected_title_is_reference_only():
    text = "### 实际标题已经改写\n\n" + "这是完整且正常的章节正文，包含充分事实与分析。" * 4
    result = cg.analyze_chapter(text, expected_title="大纲中的旧标题")

    assert result["valid"] is True
    assert result["issues"] == []


def test_seven_consecutive_citations_are_below_conservative_spam_threshold():
    text = "### 数据引用\n\n公开资料给出了相近的市场规模判断[1][2][3][4][5][6][7]。"
    result = cg.analyze_chapter(text)

    assert result["valid"] is True, result["issues"]
    assert result["citation_spam"] is False


def test_chapter_ending_with_normal_table_row_is_not_cut_off():
    text = (
        "### 区域观察\n\n" + "各区域渠道基础存在明显差异。" * 5
        + "\n\n| 区域 | 渗透率 |\n|---|---:|\n| 华东 | 55% |\n| 华南 | 48% |"
    )
    result = cg.analyze_chapter(text)

    assert result["valid"] is True, result["issues"]
    assert result["truncated"] is False


def test_long_meta_reply_is_not_hidden_by_length():
    text = (
        "### 第2章\n\n【本章内容】为空，请提供完整正文，否则我无法润色。"
        + "收到原文后会保留全部数据、引用和表格，并按要求输出润色结果。" * 12
    )
    result = cg.analyze_chapter(text)

    assert result["valid"] is False
    assert result["likely_meta_reply"] is True
    assert result["effective_chars"] == 0


def test_data_cleaning_and_competition_wording_are_not_meta_replies():
    cases = [
        "### 数据清洗\n\n当单元格内容为空时以零值处理，缺失值不做线性插补。",
        "### 竞争格局\n\n头部企业的渠道壁垒深厚，新进入者无法改写既有竞争格局。",
    ]
    for text in cases:
        result = cg.analyze_chapter(text)
        assert result["valid"] is True, (text, result["issues"])
        assert result["likely_meta_reply"] is False


def test_outline_title_rewritten_as_short_topic_is_tolerated():
    result = cg.validate_chapters(
        ["### 渠道变革\n\n" + "渠道结构正在变化，即时零售与内容电商各自增长。" * 5],
        ["渠道结构与消费场景变迁"],
    )

    assert result["valid"] is True, result["issues"]
    assert result["chapters"][0]["title_similarity"] >= 0.40


def test_long_complete_paragraph_without_full_stop_is_not_truncated():
    text = (
        "### 渠道观察\n\n"
        "渠道调研显示线上渠道仍在增长，即时零售与内容电商改变了品牌触达消费者的方式，"
        "但不同区域的基础设施和消费习惯差异明显，企业需要根据本地情况调整经销体系，"
        "并在投入产出可验证之后逐步扩大覆盖范围，避免用统一模板替代区域运营"
    )
    result = cg.analyze_chapter(text)

    assert len(text) > 100
    assert result["valid"] is True, result["issues"]
    assert result["truncated"] is False


def test_nested_trailing_heading_detection_uses_chapter_heading_level():
    text = "## 市场分析\n\n" + "正文内容完整，渠道与需求均有数据支撑。" * 6 + "\n### 区域格局"
    result = cg.analyze_chapter(text)

    assert result["valid"] is False
    assert "empty_trailing_heading" in result["issues"]


def test_intransitive_comparison_ending_with_jiejin_is_not_cut_off():
    text = "### 规模对比\n\n两种统计口径下的绝对规模较为接近"
    result = cg.analyze_chapter(text)

    assert result["valid"] is True, result["issues"]
    assert result["truncated"] is False


def test_short_nominal_fragment_after_complete_body_is_truncated():
    # 真实第8章尾部：前面已有完整正文，最后突然只剩无标点的名词性片段。
    text = (
        "### 竞争格局\n\n"
        "头部企业凭借品牌、渠道和供应链优势持续提升份额，行业集中度进一步提高。"
        "\n\n头部企业的规格"
    )
    result = cg.analyze_chapter(text)

    assert result["valid"] is False
    assert result["truncated"] is True
    assert "trailing_noun_fragment" in result["issues"]


@pytest.mark.parametrize("tail", [
    "- 头部企业的规格",
    "| 头部企业 | 头部企业的规格 |",
    "### 头部企业的规格",
    "[1] 头部企业的规格",
    "头部企业的规格、价格与渠道政策",
    "头部企业的规格与定价策略",
    "头部企业的规格优势",
    "绿茶、红茶、乌龙茶、黑茶、凉茶[5]",
    "下一章将分析头部企业的规格",
])
def test_short_nominal_fragment_detection_avoids_common_valid_tails(tail):
    if tail.startswith("|"):
        previous = (
            "| 企业 | 主要规格 |\n|---|---|\n"
            "| 其他企业 | 标准容量 |"
        )
        heading = "### 产品对比\n\n各家企业持续调整产品矩阵。\n\n"
    elif tail.startswith("[1]"):
        previous = "竞争格局分析基于公开资料。"
        heading = "### 参考文献\n\n"
    elif tail.startswith("###"):
        previous = "头部企业持续完善产品矩阵并强化渠道管控。"
        heading = "### 竞争格局\n\n"
    else:
        previous = "头部企业持续完善产品矩阵并强化渠道管控。"
        heading = "### 竞争格局\n\n"
    text = heading + previous + "\n\n" + tail

    result = cg.analyze_chapter(text)

    assert result["valid"] is True, (tail, result["issues"])
    assert result["truncated"] is False
    assert "trailing_noun_fragment" not in result["issues"]


def test_short_nominal_fragment_without_preceding_body_is_not_enough_evidence():
    result = cg.analyze_chapter("### 核心结论\n\n头部企业的规格")

    assert result["valid"] is True, result["issues"]
    assert result["truncated"] is False
