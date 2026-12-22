#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""写作稳定性修复：空章验收、统稿截断重试、跨章矛盾处理与正文声明口径。"""

import json
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for path in (ROOT, RESEARCH_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from engine import FusionResearchBot


VALID_SENTENCE = "公开数据显示市场规模持续扩张，头部企业加速布局渠道。"


def bare_bot(**attrs):
    bot = object.__new__(FusionResearchBot)
    bot.cfg = {}
    for key, value in attrs.items():
        setattr(bot, key, value)
    return bot


def evidence_material():
    return [{"meta": {
        "material_id": "mat_a",
        "title": "来源A",
        "url": "https://example.com/a",
        "content": "2025年市场规模为100亿元。",
        "claim_nature": "第三方数据",
    }}]


# ---------------------------------------------------------------------------
# 1) empty_body 稳定性
# ---------------------------------------------------------------------------

def test_bracket_wrapped_heading_matches_outline_title_for_acceptance():
    bot = bare_bot(
        outline={"chapters": [{"title": "核心发现", "points": []}]},
        chapters_md=["### 【核心发现】\n\n" + VALID_SENTENCE * 20],
    )

    result = bot._chapter_acceptance_issues()

    assert result["valid"] is True


def test_empty_chapter_acceptance_repair_retries_with_materials():
    writer_calls = []

    def agent_call(role, messages, **kwargs):
        writer_calls.append(role)
        return "### 核心发现\n\n" + VALID_SENTENCE * 20

    bot = bare_bot(
        outline={"chapters": [{"title": "核心发现", "pages": 1, "material_idxs": []}]},
        chapters_md=[""],
        zero_draft="",
        all_materials=[],
        memory=SimpleNamespace(search=lambda *args, **kwargs: evidence_material()),
        _agent_call=agent_call,
        _persist_chapter=lambda *args: None,
    )
    validation = bot._chapter_acceptance_issues()
    assert validation["valid"] is False
    assert validation["chapters"][0]["issues"] == ["empty_body"]

    repaired = bot._repair_empty_chapters_for_acceptance(validation)

    assert repaired
    assert writer_calls == ["writer"]
    assert bot._chapter_acceptance_issues()["valid"] is True
    assert "核心发现" in bot.chapters_md[0]


def test_empty_chapter_acceptance_repair_falls_back_to_existing_draft():
    bot = bare_bot(
        outline={"chapters": [{"title": "核心发现", "pages": 1, "material_idxs": []}]},
        chapters_md=[""],
        zero_draft="### 核心发现\n\n" + "已有骨架草稿中的事实陈述。" * 10,
        all_materials=[],
        memory=None,
        _agent_call=lambda *args, **kwargs: "",
        _persist_chapter=lambda *args: None,
    )
    validation = bot._chapter_acceptance_issues()

    repaired = bot._repair_empty_chapters_for_acceptance(validation)

    assert repaired
    assert bot._chapter_acceptance_issues()["valid"] is True
    assert "已有骨架草稿中的事实陈述" in bot.chapters_md[0]


def test_empty_chapter_acceptance_repair_falls_back_to_material_excerpts():
    material = SimpleNamespace(
        material_id="mat_a",
        title="来源A",
        url="https://example.com/a",
    )
    bot = bare_bot(
        outline={"chapters": [{"title": "核心发现", "pages": 1, "material_idxs": []}]},
        chapters_md=[""],
        zero_draft="",
        all_materials=[material],
        memory=SimpleNamespace(search=lambda *args, **kwargs: evidence_material()),
        _agent_call=lambda *args, **kwargs: "",
        _persist_chapter=lambda *args: None,
    )
    validation = bot._chapter_acceptance_issues()

    repaired = bot._repair_empty_chapters_for_acceptance(validation)

    assert repaired
    assert bot._chapter_acceptance_issues()["valid"] is True
    assert "2025年市场规模为100亿元" in bot.chapters_md[0]
    assert "[1]" in bot.chapters_md[0]


def test_step_write_and_polish_continues_after_empty_chapter_repair():
    def agent_call(role, messages, **kwargs):
        return "### 核心发现\n\n" + VALID_SENTENCE * 20

    bot = bare_bot(
        outline={"chapters": [{"title": "核心发现", "pages": 1, "material_idxs": []}]},
        chapters_md=[],
        zero_draft="",
        final_draft="",
        all_materials=[],
        memory=SimpleNamespace(search=lambda *args, **kwargs: evidence_material()),
        _agent_call=agent_call,
        _persist_chapter=lambda *args: None,
    )
    bot.write_chapters = lambda draft: setattr(bot, "chapters_md", [""])
    bot._denoise_chapters_parallel = lambda chapters, titles: list(chapters)
    bot.final_gap_check = lambda: []
    bot._structure_review = lambda: None
    bot._ensure_chapter_integrity = lambda: None
    bot._synthesize_patterns = lambda: ""
    bot._generate_reference_list = lambda: ""
    bot._extract_report_claims = lambda: None
    bot._persist_chapters = lambda: None

    bot._step_write_and_polish()

    assert bot._chapter_validation["valid"] is True
    assert "核心发现" in bot.chapters_md[0]


def test_denoise_rewrite_placeholder_keeps_original_chapter():
    original = "### 市场规模\n\n" + VALID_SENTENCE * 10
    writer_calls = []

    def agent_call(role, messages, **kwargs):
        if role == "factcheck":
            return json.dumps([{
                "claim": "市场规模持续扩张",
                "missing": "最新市场规模数据",
                "query": "2025 市场规模 数据",
            }], ensure_ascii=False)
        if role == "writer":
            writer_calls.append(role)
            return ""
        return ""

    bot = bare_bot(
        cfg={"enable_expand_gap_fill": True},
        state=SimpleNamespace(search_budget=5),
        refined_task="测试任务",
        all_materials=[],
        _material_relevant=lambda material, task: True,
        _append_materials=lambda items: [],
        _record_gap_need=lambda *args, **kwargs: SimpleNamespace(need_id="n1"),
        _mark_gap_need=lambda *args, **kwargs: None,
        _save_gap_ledger=lambda: None,
        _is_valid_search_query=lambda q: True,
        _search_within_budget=lambda *args, **kwargs: (
            [SimpleNamespace(title="新素材", content="补充事实100亿元", query="q")], ["q"]),
        _agent_call=agent_call,
    )

    result = bot.chapter_level_denoise(original, "市场规模")

    assert result == original
    assert writer_calls == ["writer"]


# ---------------------------------------------------------------------------
# 2) 统稿 token 上限：提高预算重试 + 分片合并，失败保留原文
# ---------------------------------------------------------------------------

def test_editorial_review_retries_full_text_after_length_and_uses_retry():
    source = "### 市场规模\n\n" + "2025 年市场规模为 100 亿元[1]。" * 80
    calls = []

    def agent_call(role, messages, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            kwargs["response_meta"]["finish_reason"] = "length"
            return "### 市场规模\n\n被截断的统稿"
        kwargs["response_meta"]["finish_reason"] = "stop"
        return source.replace("2025 年市场规模为 100 亿元", "据公开资料，2025 年市场规模为 100 亿元")

    bot = bare_bot(
        cfg={"editor_chunk_words": 100000},
        _agent_call=agent_call,
        _coverage_notes=[],
    )

    out = bot._editorial_review([source])

    assert len(calls) == 2
    assert calls[0]["reasoning_effort"] == "none"
    assert calls[1]["reasoning_effort"] == "none"
    assert calls[1]["max_tokens"] > calls[0]["max_tokens"]
    assert out != [source]
    assert "据公开资料" in out[0]
    assert "被截断的统稿" not in out[0]


def test_editorial_review_chunk_retry_and_merge_after_length():
    chapter_one = "### 市场规模\n\n" + "2025 年市场规模为 100 亿元[1]。" * 200
    chapter_two = "### 竞争格局\n\n" + "2025 年头部品牌份额为 30%[1]。" * 200
    calls = []

    def _report_content(prompt: str) -> str:
        return prompt.rsplit("】\n", 1)[-1]

    def agent_call(role, messages, **kwargs):
        calls.append(kwargs)
        content = _report_content(messages[0]["content"])
        edited = content.replace("2025 年", "据公开资料，2025 年")
        if kwargs.get("chunk_index") == 1 and len(calls) == 1:
            kwargs["response_meta"]["finish_reason"] = "length"
            return "### 市场规模\n\n被截断的统稿"
        kwargs["response_meta"]["finish_reason"] = "stop"
        return edited

    bot = bare_bot(
        cfg={"editor_chunk_words": 3000, "editor_overlap_words": 0},
        _agent_call=agent_call,
        _coverage_notes=[],
    )

    out = bot._editorial_review([chapter_one, chapter_two])

    assert len(out) == 2
    assert all("据公开资料" in text for text in out)
    assert all("被截断的统稿" not in text for text in out)
    assert len(calls) >= 3
    assert calls[1]["max_tokens"] > calls[0]["max_tokens"]


def test_editorial_review_splits_retry_when_length_persists():
    source = "### 市场规模\n\n" + "2025 年市场规模为 100 亿元[1]。" * 80
    calls = []
    prompts = []

    def _report_content(prompt: str) -> str:
        return prompt.rsplit("】\n", 1)[-1]

    def agent_call(role, messages, **kwargs):
        calls.append(kwargs)
        prompt = messages[0]["content"]
        prompts.append(prompt)
        content = _report_content(prompt)
        if "子片" in prompt:
            kwargs["response_meta"]["finish_reason"] = "stop"
            return content.replace("2025 年", "据公开资料，2025 年")
        kwargs["response_meta"]["finish_reason"] = "length"
        return "### 市场规模\n\n被截断的统稿"

    bot = bare_bot(
        cfg={"editor_chunk_words": 100000},
        _agent_call=agent_call,
        _coverage_notes=[],
    )

    out = bot._editorial_review([source])

    assert len(calls) >= 4
    assert any("子片" in prompt for prompt in prompts)
    assert out != [source]
    assert "据公开资料" in out[0]
    assert "被截断的统稿" not in out[0]


def test_editorial_review_retry_timeout_falls_back_to_original():
    source = "### 市场规模\n\n" + "2025 年市场规模为 100 亿元[1]。" * 80
    calls = []

    def agent_call(role, messages, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            kwargs["response_meta"]["finish_reason"] = "length"
            return "### 市场规模\n\n被截断的统稿"
        raise TimeoutError("editor retry timeout")

    bot = bare_bot(
        cfg={"editor_chunk_words": 100000},
        _agent_call=agent_call,
        _coverage_notes=[],
    )

    out = bot._editorial_review([source])

    assert len(calls) == 2
    assert out == [source]
    assert "被截断的统稿" not in out[0]
    assert any("token 上限" in note for note in bot._coverage_notes)


def test_editorial_review_subchunk_timeout_keeps_original_subchunk():
    source = "### 市场规模\n\n" + "2025 年市场规模为 100 亿元[1]。" * 80
    prompts = []

    def agent_call(role, messages, **kwargs):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        if "子片" in prompt:
            raise TimeoutError("subchunk timeout")
        kwargs["response_meta"]["finish_reason"] = "length"
        return "### 市场规模\n\n被截断的统稿"

    bot = bare_bot(
        cfg={"editor_chunk_words": 100000},
        _agent_call=agent_call,
        _coverage_notes=[],
    )

    out = bot._editorial_review([source])

    assert any("子片" in prompt for prompt in prompts)
    assert out == [source]
    assert "被截断的统稿" not in out[0]


def test_editorial_review_chapters_retries_length_truncated_candidate():
    source = "### 市场规模\n\n" + "2025 年市场规模为 100 亿元[1]。" * 30
    calls = []

    def agent_call(role, messages, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            kwargs["response_meta"]["finish_reason"] = "length"
            return "### 市场规模\n\n被截断的统稿"
        kwargs["response_meta"]["finish_reason"] = "stop"
        return source.replace("2025 年", "据公开资料，2025 年")

    bot = bare_bot(_agent_call=agent_call, _coverage_notes=[])

    out = bot._editorial_review_chapters([source])

    assert len(calls) == 2
    assert calls[1]["max_tokens"] > calls[0]["max_tokens"]
    assert "据公开资料" in out[0]
    record = bot._editorial_citation_audit["chapters"][0]
    assert record["reason"] == "accepted"
    assert record["finish_reason"] == "stop"


# ---------------------------------------------------------------------------
# 3) 跨章矛盾：显式修正并记录未解决项
# ---------------------------------------------------------------------------

def test_cross_chapter_conflict_fix_is_applied_and_recorded():
    padding = "公开资料显示行业结构持续调整，企业合规投入稳步增加。"
    chapters = [
        "### 第一章\n\n2025 年行业规模增速为 10.0%[1]，头部企业保持领先。" + padding * 3,
        "### 第二章\n\n2025 年行业规模增速为 80.0%，区域差异明显。" + padding * 3,
    ]
    issue = {
        "chapter": 1,
        "type": "增速大幅波动",
        "detail": "增速范围 10.0% ~ 80.0%，差异70.0个百分点",
    }
    prompts = []

    def agent_call(role, messages, **kwargs):
        prompts.append(messages[0]["content"])
        return json.dumps({"fixes": [{
            "old": "2025 年行业规模增速为 10.0%[1]，头部企业保持领先。",
            "new": "2025 年行业规模增速在 10.0%–80.0% 区间[1]，头部企业保持领先。",
        }]}, ensure_ascii=False)

    bot = bare_bot(
        chapters_md=list(chapters),
        all_materials=[{"content": "2025年行业规模增速为10.0%至80.0%。"}],
        llm=SimpleNamespace(available=True),
        _agent_call=agent_call,
    )

    fixed = bot._fix_cross_chapter_conflicts([issue])

    assert fixed == 1
    assert "10.0%–80.0%" in bot.chapters_md[0]
    assert "增速范围 10.0% ~ 80.0%" in prompts[0]
    assert bot._last_cross_chapter_fix["fixed"] == 1
    assert bot._last_cross_chapter_fix["unresolved"] == []


def test_cross_chapter_conflict_fix_keeps_remaining_issue_unresolved():
    padding = "公开资料显示行业结构持续调整，企业合规投入稳步增加。"
    chapters = [
        "### 第一章\n\n2025 年行业规模增速为 10.0%[1]，头部企业保持领先。"
        "2024 年营收增速为 90.0%，区域差异明显。" + padding * 3,
    ]
    issue_fixed = {
        "chapter": 1,
        "type": "增速大幅波动",
        "detail": "增速范围 10.0% ~ 80.0%，差异70.0个百分点",
    }
    issue_remaining = {
        "chapter": 1,
        "type": "跨章矛盾",
        "detail": "营收增速 90.0% 与第2章 20.0% 不一致",
    }

    def agent_call(role, messages, **kwargs):
        return json.dumps({"fixes": [{
            "old": "2025 年行业规模增速为 10.0%[1]，头部企业保持领先。",
            "new": "2025 年行业规模增速在 10.0%–80.0% 区间[1]，头部企业保持领先。",
        }]}, ensure_ascii=False)

    bot = bare_bot(
        chapters_md=list(chapters),
        all_materials=[{"content": "2025年行业规模增速为10.0%至80.0%。"}],
        llm=SimpleNamespace(available=True),
        _agent_call=agent_call,
    )

    fixed = bot._fix_cross_chapter_conflicts([issue_fixed, issue_remaining])

    assert fixed == 1
    assert "10.0%–80.0%" in bot.chapters_md[0]
    assert bot._last_cross_chapter_fix["unresolved"] == [issue_remaining]


def test_cross_chapter_fix_rejects_unbacked_number_injection():
    padding = "公开资料显示行业结构持续调整，企业合规投入稳步增加。"
    old_sentence = "2025 年半固态电池装车 31.7 吉瓦时，同比增长 272%[2]。"
    chapters = ["### 第二章\n\n" + old_sentence + padding * 3]
    issue = {"chapter": 1, "type": "跨章矛盾", "detail": "增速差异 164.6 个百分点"}

    def agent_call(role, messages, **kwargs):
        return json.dumps({"fixes": [{
            "old": old_sentence,
            "new": "2025 年半固态电池装车 31.7 吉瓦时，同比增长 272%[2]"
                   "（与规模增速差异 164.6 个百分点）。",
        }]}, ensure_ascii=False)

    bot = bare_bot(
        chapters_md=list(chapters),
        all_materials=[{"content": "2025年半固态电池装车31.7吉瓦时，同比增长272%。"}],
        llm=SimpleNamespace(available=True),
        _agent_call=agent_call,
        _cross_chapter_conflict_remains=lambda issue, before, after: True,
    )
    fixed = bot._fix_cross_chapter_conflicts([issue])
    assert fixed == 0
    assert "164.6" not in bot.chapters_md[0]
    assert issue in bot._last_cross_chapter_fix["unresolved"]


def test_cross_chapter_fix_rejects_dropping_citation_for_number():
    padding = "公开资料显示行业结构持续调整，企业合规投入稳步增加。"
    old_sentence = "2025 年行业规模增速为 10.0%[1]，头部企业保持领先。"
    chapters = ["### 第一章\n\n" + old_sentence + padding * 3]
    issue = {"chapter": 1, "type": "增速大幅波动", "detail": "增速范围 10.0% ~ 80.0%"}

    def agent_call(role, messages, **kwargs):
        return json.dumps({"fixes": [{
            "old": old_sentence,
            "new": "2025 年行业规模增速为 10.0%，头部企业保持领先。",
        }]}, ensure_ascii=False)

    bot = bare_bot(
        chapters_md=list(chapters),
        all_materials=[],
        llm=SimpleNamespace(available=True),
        _agent_call=agent_call,
        _cross_chapter_conflict_remains=lambda issue, before, after: True,
    )
    fixed = bot._fix_cross_chapter_conflicts([issue])
    assert fixed == 0
    assert "[1]" in bot.chapters_md[0]


def test_cross_chapter_fix_allows_qualitative_rewrite_without_numbers():
    padding = "公开资料显示行业结构持续调整，企业合规投入稳步增加。"
    old_sentence = "2025 年行业规模增速为 10.0%[1]，头部企业保持领先。"
    chapters = ["### 第一章\n\n" + old_sentence + padding * 3]
    issue = {"chapter": 1, "type": "增速大幅波动", "detail": "增速范围 10.0% ~ 80.0%"}

    def agent_call(role, messages, **kwargs):
        return json.dumps({"fixes": [{
            "old": old_sentence,
            "new": "行业规模增速存在口径差异，头部企业保持领先。",
        }]}, ensure_ascii=False)

    bot = bare_bot(
        chapters_md=list(chapters),
        all_materials=[],
        llm=SimpleNamespace(available=True),
        _agent_call=agent_call,
        _cross_chapter_conflict_remains=lambda issue, before, after: False,
    )
    fixed = bot._fix_cross_chapter_conflicts([issue])
    assert fixed == 1
    assert "口径差异" in bot.chapters_md[0]


def test_cross_chapter_fix_accepts_matching_ton_and_energy_units():
    padding = "公开资料显示行业结构持续调整，企业合规投入稳步增加。"
    old_sentence = "2025 年产量为 100 吨[1]。"
    chapters = ["### 第一章\n\n" + old_sentence + padding * 3]
    issue = {"chapter": 1, "type": "跨章矛盾", "detail": "产量 100 吨与第2章 80 吨不一致"}

    def make_bot(new_value):
        def agent_call(role, messages, **kwargs):
            return json.dumps({"fixes": [{
                "old": old_sentence,
                "new": f"2025 年产量为 {new_value} 吨[1]。",
            }]}, ensure_ascii=False)
        return bare_bot(
            chapters_md=list(chapters),
            all_materials=[{"content": "2025年产量为80吨。"}],
            llm=SimpleNamespace(available=True),
            _agent_call=agent_call,
            _cross_chapter_conflict_remains=lambda issue, before, after: False,
        )

    ok_bot = make_bot("80")
    assert ok_bot._fix_cross_chapter_conflicts([issue]) == 1
    assert "80 吨" in ok_bot.chapters_md[0]
    bad_bot = make_bot("90")
    assert bad_bot._fix_cross_chapter_conflicts([issue]) == 0
    assert "90 吨" not in bad_bot.chapters_md[0]


def test_meta_chapters_are_excluded_from_report_claims():
    assert FusionResearchBot._is_claim_excluded_structural_chapter(
        "### 可复用模式提炼\n\n60亿元专项进入验收窗口。")
    assert FusionResearchBot._is_claim_excluded_structural_chapter(
        "## 十一、可复用模式提炼\n\n内容")
    assert not FusionResearchBot._is_claim_excluded_structural_chapter(
        "### 市场规模与竞争格局\n\n内容")


def test_extract_report_claims_default_limit_allows_over_30_claims():
    from shared.claim_ledger import ClaimLedger
    chapter = "### 市场规模\n\n" + "".join(
        f"2025年指标{i}为{i}0%。" for i in range(1, 41))
    bot = bare_bot(
        cfg={},
        claim_ledger=ClaimLedger(),
        all_materials=[],
        chapters_md=[chapter],
        event_log=None,
        _report_claim_count=0,
    )
    bot._extract_report_claims()
    assert bot._report_claim_count == 40


def test_step_quality_check_records_and_annotates_unresolved_conflicts():
    padding = "公开资料显示行业结构持续调整，企业合规投入稳步增加。"
    conflict = {
        "chapter": 1,
        "type": "增速大幅波动",
        "detail": "增速范围 10.0% ~ 80.0%，差异70.0个百分点",
    }
    bot = bare_bot(
        chapters_md=["### 第一章\n\n2025 年行业规模增速为 10.0%。" + padding * 4],
        _coverage_notes=[],
        _batch_budget_skipped=False,
        event_log=None,
        outline={"chapters": []},
        chapter_materials={},
        all_materials=[],
        _state_store=None,
        _usage_ledger=None,
        llm=SimpleNamespace(available=True),
        _agent_call=lambda role, messages, **kwargs: json.dumps({"fixes": []}),
    )
    notice_calls = []
    bot._post_generation_self_check = lambda: None
    bot._fabrication_check_all = lambda: {"status": "checked", "flagged": []}
    bot._citation_audit = lambda: {"ok": True}
    bot._data_trap_check = lambda: {
        "unit_conflicts": [],
        "fabricated_trends": [],
        "misattributions": [],
        "cross_chapter_inconsistencies": [conflict],
        "all_ok": False,
    }
    bot._check_source_diversity = lambda: {}
    bot._gap_ledger_coverage_notes = lambda: []
    bot._insert_coverage_notice = lambda notes: notice_calls.append(list(notes))
    bot._quality_scorer = lambda: {"status": "disabled"}
    bot._recover_report_claims_if_needed = lambda force=False: None
    bot._save_claim_ledger_snapshot = lambda: None
    bot._quality_gate = None
    bot._persist_chapters = lambda: None

    bot._step_quality_check()

    assert bot._last_data_trap["unresolved_conflicts"] == [conflict]
    assert notice_calls
    assert any(
        "跨章矛盾（未自动修正）" in note and "增速范围" in note
        for note in notice_calls[0]
    )


# ---------------------------------------------------------------------------
# 4) citation_support_ratio 与门禁正文声明口径一致
# ---------------------------------------------------------------------------

def test_quality_scorer_citation_support_ratio_matches_gate_claim_filter():
    from shared.claim_ledger import ClaimLedger, ClaimStatus, ClaimType

    ledger = ClaimLedger(project_id="t")
    ledger.register_claim(
        field_name="report_metric:report.chapter_0:1", value="100亿元",
        claim_type=ClaimType.METRIC, source="s",
        writer="report.chapter_0", status=ClaimStatus.SUPPORTED)
    ledger.register_claim(
        field_name="report_metric:report.chapter_1:1", value="20%",
        claim_type=ClaimType.METRIC, source="s",
        writer="report.chapter_1", status=ClaimStatus.UNSUPPORTED)
    ledger.register_claim(
        field_name="legacy:1", value="5家",
        claim_type=ClaimType.METRIC, source="s",
        writer="", status=ClaimStatus.SUPPORTED)
    ledger.register_claim(
        field_name="search:1", value="素材标题",
        claim_type=ClaimType.FACT, source="s",
        writer="search_engine", status=ClaimStatus.UNSUPPORTED)
    ledger.register_claim(
        field_name="synth:1", value="素材摘要",
        claim_type=ClaimType.FACT, source="s",
        writer="material_synthesizer", status=ClaimStatus.UNSUPPORTED)

    bot = bare_bot(
        cfg={},
        chapters_md=["### 第一章\n\n有效正文。"],
        claim_ledger=ledger,
    )
    bot._topic_relevance_stats = lambda: {
        "topic_relevance": 1.0,
        "topic_relevance_ok": True,
        "offtopic_chapters": [],
        "anchors": [],
    }

    result = bot._quality_scorer()

    assert result["citation_support_ratio"] == 0.67
    assert result["citation_support_ok"] is True


# ---------------------------------------------------------------------------
# 5) 验收兜底：素材回退、参考文献补齐与草稿章节身份校验
# ---------------------------------------------------------------------------

def test_fallback_materials_for_chapter_uses_flat_search_result_without_memory():
    from shared.search.models import SearchResult

    material = SearchResult(
        title="来源A",
        url="https://example.com/a",
        content="2025年市场规模为100亿元。",
    )
    bot = bare_bot(memory=None, all_materials=[material])

    tm = bot._fallback_materials_for_chapter(
        {"title": "核心发现", "points": [], "material_idxs": []})

    assert tm
    assert tm[0]["meta"]["content"] == "2025年市场规模为100亿元。"
    assert tm[0]["meta"]["material_id"] == material.material_id


def test_fallback_materials_prefers_assigned_material_idxs_over_global_first_six():
    from shared.search.models import SearchResult

    materials = [
        SearchResult(
            title=f"来源{i}",
            url=f"https://example.com/{i}",
            content=f"2025年市场规模为{100 + i}亿元。",
        )
        for i in range(1, 8)
    ]
    bot = bare_bot(memory=None, all_materials=materials)
    assigned_id = materials[6].material_id

    tm = bot._fallback_materials_for_chapter(
        {"title": "核心发现", "points": [], "material_idxs": [assigned_id]})
    assert tm
    assert tm[0]["meta"]["material_id"] == assigned_id
    assert tm[0]["meta"]["content"] == "2025年市场规模为107亿元。"


def test_step_write_and_polish_regenerates_references_after_chapter_repair():
    materials = [
        SimpleNamespace(
            material_id=f"mat_{i}",
            title=f"来源{i}",
            url=f"https://example.com/{i}",
            tier="A",
            source="web",
            llm_score=8.0,
        )
        for i in range(1, 61)
    ]
    meta60 = {
        "material_id": "mat_60",
        "title": "来源60",
        "url": "https://example.com/60",
        "content": "2025年市场规模为100亿元。",
    }
    bot = bare_bot(
        outline={"chapters": [{
            "title": "核心发现", "pages": 1, "material_idxs": ["mat_60"],
        }]},
        chapters_md=[],
        zero_draft="",
        final_draft="",
        all_materials=materials,
        memory=SimpleNamespace(get_by_ids=lambda refs: [{"meta": meta60}]),
        _agent_call=lambda *args, **kwargs: "",
        _persist_chapter=lambda *args: None,
    )
    bot.write_chapters = lambda draft: setattr(bot, "chapters_md", [""])
    bot._denoise_chapters_parallel = lambda chapters, titles: list(chapters)
    bot.final_gap_check = lambda: []
    bot._structure_review = lambda: None
    bot._ensure_chapter_integrity = lambda: None
    bot._synthesize_patterns = lambda: ""
    bot._extract_report_claims = lambda: None
    bot._persist_chapters = lambda: None

    bot._step_write_and_polish()

    assert bot._chapter_validation["valid"] is True
    assert "[60]" in bot.chapters_md[0]
    assert len(bot.chapters_md) == 2
    assert "[60]" in bot.chapters_md[1]
    assert "**来源60**" in bot.chapters_md[1]


def test_repair_empty_chapter_rejects_mismatched_draft_and_uses_materials():
    from shared.search.models import SearchResult

    chapter_one = "### 第一章\n\n" + VALID_SENTENCE * 10
    material = SearchResult(
        title="来源A",
        url="https://example.com/a",
        content="2025年市场规模为100亿元。",
    )
    bot = bare_bot(
        outline={"chapters": [
            {"title": "第一章", "pages": 1, "material_idxs": []},
            {"title": "第二章", "pages": 1, "material_idxs": []},
        ]},
        chapters_md=[chapter_one, ""],
        zero_draft=chapter_one,
        all_materials=[material],
        memory=None,
        _agent_call=lambda *args, **kwargs: "",
        _persist_chapter=lambda *args: None,
    )
    validation = bot._chapter_acceptance_issues()
    assert validation["invalid_indices"] == [1]

    repaired = bot._repair_empty_chapters_for_acceptance(validation)

    assert repaired
    assert "2025年市场规模为100亿元" in bot.chapters_md[1]
    assert "公开数据显示市场规模持续扩张" not in bot.chapters_md[1]


def test_repair_empty_chapter_uses_matching_draft_section():
    chapter_one = "### 第一章\n\n" + VALID_SENTENCE * 10
    chapter_two = "### 第二章\n\n" + "骨架草稿中的第二章事实陈述。" * 10
    bot = bare_bot(
        outline={"chapters": [
            {"title": "第一章", "pages": 1, "material_idxs": []},
            {"title": "第二章", "pages": 1, "material_idxs": []},
        ]},
        chapters_md=[chapter_one, ""],
        zero_draft=chapter_one + "\n\n" + chapter_two,
        all_materials=[],
        memory=None,
        _agent_call=lambda *args, **kwargs: "",
        _persist_chapter=lambda *args: None,
    )
    validation = bot._chapter_acceptance_issues()
    assert validation["invalid_indices"] == [1]

    repaired = bot._repair_empty_chapters_for_acceptance(validation)

    assert repaired
    assert "骨架草稿中的第二章事实陈述" in bot.chapters_md[1]


# ---------------------------------------------------------------------------
# 6) 骨架/大纲调用关闭推理预算，空骨架显式记录降级
# ---------------------------------------------------------------------------

def test_skeleton_generation_uses_reasoning_effort_none_and_retries_empty():
    calls = []
    skeleton = (
        "## 调研报告\n\n"
        "### 第一章\n\n> 概述一\n\n"
        "### 第二章\n\n> 概述二\n"
    )

    def agent_call(role, messages, **kwargs):
        calls.append((role, kwargs))
        if len(calls) == 1:
            kwargs["response_meta"]["finish_reason"] = "length"
            return ""
        kwargs["response_meta"]["finish_reason"] = "stop"
        return skeleton

    bot = bare_bot(cfg={"max_pages": 15}, _agent_call=agent_call)
    outline = {"chapters": [
        {"title": "第一章", "pages": 2, "thesis": "", "tables": 0, "cases": 0},
        {"title": "第二章", "pages": 2, "thesis": "", "tables": 0, "cases": 0},
    ]}

    draft = bot.generate_zero_shot_draft("调研任务", outline)

    assert draft == skeleton
    assert len(calls) == 2
    assert all(role == "planner" for role, _ in calls)
    assert all(kwargs["reasoning_effort"] == "none" for _, kwargs in calls)
    assert bot.zero_draft_issues == []


def test_empty_skeleton_after_retry_records_issue_and_explicit_single_chapter_fallback(
    caplog,
):
    calls = []

    def agent_call(role, messages, **kwargs):
        calls.append((role, kwargs))
        kwargs["response_meta"]["finish_reason"] = "length"
        return ""

    bot = bare_bot(cfg={"max_pages": 15}, _agent_call=agent_call)
    outline = {"chapters": [
        {"title": "第一章", "pages": 2, "thesis": "", "tables": 0, "cases": 0},
        {"title": "第二章", "pages": 2, "thesis": "", "tables": 0, "cases": 0},
    ]}

    with caplog.at_level(logging.WARNING, logger="xiaozui"):
        draft = bot.generate_zero_shot_draft("调研任务", outline)
        parsed = bot.parse_outline_from_draft(draft, {})

    assert draft == ""
    assert len(calls) == 2
    assert all(role == "planner" for role, _ in calls)
    assert all(kwargs["reasoning_effort"] == "none" for _, kwargs in calls)
    assert any(
        issue["type"] == "骨架生成失败" and issue["severity"] == "high"
        for issue in bot.zero_draft_issues
    )
    assert [ch["title"] for ch in parsed["chapters"]] == ["核心发现"]
    assert any(
        "显式降级为单章" in record.getMessage() for record in caplog.records
    )


def test_outline_generation_search_call_uses_reasoning_effort_none():
    calls = []
    payload = json.dumps([
        {"title": "市场规模", "pages": 2, "thesis": "分析规模", "cases": 0,
         "tables": 1, "material_idxs": [1]},
        {"title": "竞争格局", "pages": 2, "thesis": "分析竞争", "cases": 0,
         "tables": 0, "material_idxs": [2]},
    ], ensure_ascii=False)

    def agent_call(role, messages, **kwargs):
        calls.append((role, kwargs))
        return payload

    bot = bare_bot(
        cfg={"max_pages": 6},
        all_materials=[
            SimpleNamespace(title="来源甲", content="甲内容"),
            SimpleNamespace(title="来源乙", content="乙内容"),
        ],
        _agent_call=agent_call,
    )

    outline = bot.assess_materials_and_emerge_outline()

    assert len(outline["chapters"]) == 2
    assert calls and calls[0][0] == "search"
    assert calls[0][1]["reasoning_effort"] == "none"


# ---------------------------------------------------------------------------
# 7) table_without_data 安全修复：移除空表或重试，不编造数据
# ---------------------------------------------------------------------------

def _table_chapter(body: str = "", table_rows: str = "") -> str:
    table = "| 指标 | 数值 |\n|---|---|\n" + table_rows
    return f"### 市场规模\n\n{body}\n\n{table}"


def test_table_without_data_chapter_repair_removes_empty_table_and_keeps_body():
    chapter = _table_chapter(body=VALID_SENTENCE * 4)
    bot = bare_bot(
        outline={"chapters": [{"title": "市场规模", "pages": 1, "material_idxs": []}]},
        chapters_md=[chapter],
        zero_draft="",
        all_materials=[],
        memory=None,
        _agent_call=lambda *args, **kwargs: "",
        _persist_chapter=lambda *args: None,
    )
    validation = bot._chapter_acceptance_issues()
    assert validation["valid"] is False
    assert "table_without_data" in validation["chapters"][0]["issues"]

    repaired = bot._repair_empty_chapters_for_acceptance(validation)

    assert repaired
    assert "| 指标 | 数值 |" not in bot.chapters_md[0]
    assert VALID_SENTENCE in bot.chapters_md[0]
    assert bot._chapter_acceptance_issues()["valid"] is True


def test_normal_table_with_data_is_not_treated_as_table_without_data():
    chapter = _table_chapter(
        body=VALID_SENTENCE * 4,
        table_rows="| 市场规模 | 100亿元[1] |\n",
    )
    bot = bare_bot(
        outline={"chapters": [{"title": "市场规模", "pages": 1, "material_idxs": []}]},
        chapters_md=[chapter],
        zero_draft="",
        all_materials=[],
        memory=None,
        _agent_call=lambda *args, **kwargs: "",
        _persist_chapter=lambda *args: None,
    )
    validation = bot._chapter_acceptance_issues()

    assert validation["valid"] is True
    assert bot._repair_empty_chapters_for_acceptance(validation) == []
    assert "| 市场规模 | 100亿元[1] |" in bot.chapters_md[0]


def test_table_only_chapter_falls_back_to_material_excerpts_without_fabricating():
    material = SimpleNamespace(
        material_id="mat_a",
        title="来源A",
        url="https://example.com/a",
    )
    bot = bare_bot(
        outline={"chapters": [{"title": "市场规模", "pages": 1, "material_idxs": []}]},
        chapters_md=[_table_chapter()],
        zero_draft="",
        all_materials=[material],
        memory=SimpleNamespace(search=lambda *args, **kwargs: evidence_material()),
        _agent_call=lambda *args, **kwargs: "",
        _persist_chapter=lambda *args: None,
    )
    validation = bot._chapter_acceptance_issues()
    assert "table_without_data" in validation["chapters"][0]["issues"]
    assert "empty_body" in validation["chapters"][0]["issues"]

    repaired = bot._repair_empty_chapters_for_acceptance(validation)

    assert repaired
    assert bot._chapter_acceptance_issues()["valid"] is True
    assert "2025年市场规模为100亿元" in bot.chapters_md[0]
    assert "| 指标 | 数值 |" not in bot.chapters_md[0]


def test_table_without_data_repair_rejects_writer_empty_table_candidate():
    material = SimpleNamespace(
        material_id="mat_a",
        title="来源A",
        url="https://example.com/a",
    )
    calls = []

    def agent_call(role, messages, **kwargs):
        calls.append(role)
        return (
            "### 市场规模\n\n公开数据显示市场规模持续扩张。\n\n"
            "| 指标 | 数值 |\n|---|---|\n"
        )

    bot = bare_bot(
        outline={"chapters": [{"title": "市场规模", "pages": 1, "material_idxs": []}]},
        chapters_md=[_table_chapter()],
        zero_draft="",
        all_materials=[material],
        memory=SimpleNamespace(search=lambda *args, **kwargs: evidence_material()),
        _agent_call=agent_call,
        _persist_chapter=lambda *args: None,
    )
    validation = bot._chapter_acceptance_issues()

    repaired = bot._repair_empty_chapters_for_acceptance(validation)

    assert repaired
    assert calls == ["writer"]
    assert bot._chapter_acceptance_issues()["valid"] is True
    assert "| 指标 | 数值 |" not in bot.chapters_md[0]
    assert "|" not in bot.chapters_md[0]
    assert "2025年市场规模为100亿元" in bot.chapters_md[0]


def test_repair_rejects_table_issue_combined_with_citation_spam():
    chapter = (
        "### 市场规模\n\n"
        + VALID_SENTENCE * 4
        + "[1]" * 8
        + "\n\n| 指标 | 数值 |\n|---|---|\n"
    )
    bot = bare_bot(
        outline={"chapters": [{"title": "市场规模", "pages": 1, "material_idxs": []}]},
        chapters_md=[chapter],
        zero_draft="",
        all_materials=[],
        memory=None,
        _agent_call=lambda *args, **kwargs: "",
        _persist_chapter=lambda *args: None,
    )
    validation = bot._chapter_acceptance_issues()
    assert "citation_spam" in validation["chapters"][0]["issues"]
    assert "table_without_data" in validation["chapters"][0]["issues"]

    assert bot._repair_empty_chapters_for_acceptance(validation) == []
    assert bot._chapter_acceptance_issues()["valid"] is False


def test_step_write_and_polish_continues_after_table_without_data_repair():
    chapter = _table_chapter(body=VALID_SENTENCE * 4)
    bot = bare_bot(
        outline={"chapters": [{"title": "市场规模", "pages": 1, "material_idxs": []}]},
        chapters_md=[chapter],
        zero_draft="",
        final_draft="",
        all_materials=[],
        memory=None,
        _agent_call=lambda *args, **kwargs: "",
        _persist_chapter=lambda *args: None,
    )
    bot.write_chapters = lambda draft: None
    bot._denoise_chapters_parallel = lambda chapters, titles: list(chapters)
    bot.final_gap_check = lambda: []
    bot._structure_review = lambda: None
    bot._ensure_chapter_integrity = lambda: None
    bot._synthesize_patterns = lambda: ""
    bot._generate_reference_list = lambda: ""
    bot._extract_report_claims = lambda: None
    bot._persist_chapters = lambda: None

    bot._step_write_and_polish()

    assert bot._chapter_validation["valid"] is True
    assert "| 指标 | 数值 |" not in bot.chapters_md[0]
    assert VALID_SENTENCE in bot.chapters_md[0]
