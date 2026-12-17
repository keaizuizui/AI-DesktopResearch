#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""c78cbf3 之后的章节、引用、并发与恢复回归。"""

import asyncio
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "调研工具"))

import engine as engine_module
import report_contract as rc
from config import SearchResult
from engine import FusionResearchBot, ResearchState
from task_state import TaskStateStore


def make_bot(chapters=None, materials=None, cfg=None):
    bot = object.__new__(FusionResearchBot)
    bot.cfg = dict(cfg or {})
    bot.gui = None
    bot.chapters_md = list(chapters or [])
    bot.all_materials = list(materials or [])
    bot.outline = {}
    bot.topic_keywords = []
    bot.refined_task = ""
    bot.raw_task = ""
    bot.claim_ledger = None
    bot._state_store = None
    bot._quality_gate = None
    bot._last_citation_audit = None
    bot.event_log = None
    return bot


def make_state_bot(tmp_path, task_id):
    store = TaskStateStore(str(tmp_path), task_id, task_text="原题", config={})
    bot = make_bot(cfg={"output_dir": str(tmp_path)})
    bot._state_store = store
    bot.state = ResearchState(search_budget=10)
    bot.memory = SimpleNamespace(clear=lambda: None, add_fast=lambda items: None)
    bot.route_config = {}
    bot._report_claim_count = 0
    bot.refined_task = "原题"
    bot.plan_text = ""
    bot.plan_directions = []
    bot.plan_core_questions = []
    bot.plan_coverage = {}
    bot.search_batches = []
    bot.zero_draft = ""
    bot.report_title = "报告"
    bot._material_assessment = {}
    return bot, store


def material(title="来源", content="100亿元", url="https://example.com/a"):
    return SearchResult(title=title, content=content, url=url)


# ---------- 章节结构 ----------

def test_structure_review_rejects_zero_based_identity_and_duplicates():
    chapters = [f"### 第{i + 1}章\n\n章节正文{i + 1}。" * 3 for i in range(4)]
    bot = make_bot(chapters=chapters)
    bot._agent_call = lambda *args, **kwargs: json.dumps({"reorder": [0, 1, 2, 3]})
    bot._structure_review()
    assert bot.chapters_md == chapters

    three = chapters[:3]
    bot = make_bot(chapters=three)
    bot._agent_call = lambda *args, **kwargs: json.dumps({"reorder": [2, 2, 3]})
    bot._structure_review()
    assert bot.chapters_md == three


def test_structure_review_supports_zero_and_legacy_one_based_permutations():
    chapters = [f"### 第{i + 1}章\n\n正文{i + 1}。" * 3 for i in range(3)]
    for order, expected in (
        ([2, 0, 1], [chapters[2], chapters[0], chapters[1]]),
        ([2, 3, 1], [chapters[1], chapters[2], chapters[0]]),
    ):
        bot = make_bot(chapters=list(chapters))
        bot._agent_call = lambda *args, _order=order, **kwargs: json.dumps({"reorder": _order})
        bot._structure_review()
        assert bot.chapters_md == expected


def test_short_table_and_real_short_conclusion_are_not_ai_replaced():
    chapter = (
        "### 市场规模\n\n| 指标 | 数值 |\n|---|---:|\n"
        "| 规模 | 100亿元 |\n\n数据来自公开资料[1]。"
    )
    bot = make_bot(chapters=[chapter], cfg={"enable_ai_knowledge_fallback": True})
    bot.outline = {"chapters": [{"title": "市场规模"}]}
    replaced = []
    bot._write_ai_knowledge_chapter = lambda ch: replaced.append(ch["title"]) or "AI稿"
    bot._persist_chapter = lambda *args: None

    bot._ensure_chapter_integrity()

    assert replaced == []
    assert bot.chapters_md == [chapter]


@pytest.mark.parametrize("detail", ["AI 知识填充未产出有效正文。", "AI 知识填充已关闭。"])
def test_actual_no_material_placeholder_is_replaced(detail):
    chapter = (
        "### 市场规模\n\n"
        f"> 本章补搜3次仍无素材，{detail}"
        "请在【控制面修改】输入关键词后点击【补搜本章】重试。"
    )
    bot = make_bot(chapters=[chapter], cfg={"enable_ai_knowledge_fallback": True})
    bot.outline = {"chapters": [{"title": "市场规模"}]}
    replaced = []
    bot._write_ai_knowledge_chapter = lambda ch: replaced.append(ch["title"]) or "有效正文" * 20
    bot._persist_chapter = lambda *args: None

    bot._ensure_chapter_integrity()

    assert replaced == ["市场规模"]


def test_integrity_preserves_reorder_and_structural_appendix():
    chapters = [
        "### 市场规模\n\n" + "市场数据与结论。" * 15,
        "### 竞争格局\n\n" + "竞争格局分析。" * 15,
        "### 渠道变革\n\n" + "渠道变革分析。" * 15,
        "## 数据可靠性声明\n\n本报告引用10条来源。" * 5,
    ]
    reordered = [chapters[2], chapters[0], chapters[1], chapters[3]]
    bot = make_bot(chapters=list(reordered))
    bot.outline = {"chapters": [
        {"title": "市场规模"}, {"title": "竞争格局"}, {"title": "渠道变革"}]}
    bot._persist_chapter = lambda *args: None

    bot._ensure_chapter_integrity()

    assert bot.chapters_md == reordered


# ---------- 引用与系统块 ----------

def test_self_check_preserves_original_invalid_numbers_across_reruns():
    bot = make_bot(
        chapters=["### 第一章\n\n规模100亿元[9]。"],
        materials=[material()],
    )
    first = bot._post_generation_self_check()
    assert first["invalid_citations"] == [9]
    assert bot.chapters_md[0].count("[?]") == 1

    bot._post_generation_self_check()
    audit = bot._citation_audit()
    assert audit["invalid_indices"] == [9]
    assert audit["unresolved_count"] == 1
    assert audit["ok"] is False

    bot.chapters_md[0] = bot.chapters_md[0].replace("[?]", "[1]")
    repaired = bot._citation_audit()
    assert repaired["invalid_indices"] == []
    assert repaired["unresolved_count"] == 0
    assert repaired["ok"] is True


def test_system_notice_literal_question_mark_does_not_block_repair():
    bot = make_bot(
        chapters=["### 第一章\n\n规模100亿元[9]。"], materials=[material()])
    bot._post_generation_self_check()
    bot.chapters_md[0] = (
        "> **质量门禁未通过**：复核。\n> - 越界引用：1 处已标记为 [?]\n\n"
        + bot.chapters_md[0].replace("[?]", "[1]")
    )
    audit = bot._citation_audit()
    assert audit["unresolved_count"] == 0
    assert audit["invalid_indices"] == []
    assert audit["ok"] is True


def test_citation_counts_and_sentence_attribution_are_preserved():
    source = "第一句100亿元[1]。第二句200亿元[1]。"
    rewritten = "第一句100亿元[1]。第二句200亿元。"
    restored = rc.preserve_citation_markers(source, rewritten)
    assert restored.count("[1]") == 2

    source = "规模达到100亿元。[1] 竞争格局高度集中。[2]"
    restored = rc.preserve_citation_markers(
        source, "规模达到100亿元。竞争格局高度集中。")
    first, second = restored.index("规模"), restored.index("竞争格局")
    assert "[1]" in restored[first:second]
    assert "[2]" in restored[second:]


def test_citation_recovery_compares_counts_not_just_same_number_elsewhere():
    restored = rc.preserve_citation_markers(
        "规模100亿元[1]。增速20%[2]。",
        "规模100亿元[2]。增速20%。",
    )
    assert restored.count("[2]") == 2
    assert "[2]" in restored[restored.index("增速"):]


def test_system_audit_filter_keeps_policy_and_interview_quotes():
    policy = "> 政策原文：本办法所称引用审计，是指公开报告核查流程；2025年补贴100亿元[1]。"
    interview = "> - 受访者原话：2025年终端动销增长20%，经销商库存下降[2]。"
    plain = "> 引用审计：我们每年请第三方核查一次，2025年投入100万元[3]。"
    system = "> **引用审计**：以下为系统核查说明。"
    filtered = FusionResearchBot._strip_system_audit_blocks(
        system + "\n> - 越界引用：[9]\n" + interview + "\n\n" + policy + "\n" + plain)
    assert "系统核查说明" not in filtered
    assert "越界引用：[9]" not in filtered
    assert interview in filtered
    assert policy in filtered
    assert plain in filtered


# ---------- 主题、篇幅、配置 ----------

def test_local_chapter_relevance_after_reorder_and_word_budget():
    bot = make_bot(chapters=[
        "### 渠道变革\n\n经销商体系与终端动销正在变化。",
        "### 市场规模\n\n市场规模达到100亿元。",
        "### 竞争格局\n\n头部企业竞争格局稳定。",
    ], cfg={"max_pages": 15})
    bot.topic_keywords = ["无糖茶", "东方树叶"]
    bot.outline = {"chapters": [
        {"title": "市场规模", "pages": 2, "points": ["市场规模"]},
        {"title": "竞争格局", "pages": 2, "points": ["竞争格局"]},
        {"title": "渠道变革", "pages": 2, "points": ["经销商体系", "终端动销"]},
    ]}
    stats = bot._topic_relevance_stats()
    assert stats["offtopic_chapters"] == []
    assert stats["topic_relevance"] >= 0.7
    assert stats["topic_relevance_ok"] is True
    assert bot._report_max_words() == 3600


def test_labeled_chapter_title_matches_outline_for_local_relevance():
    bot = make_bot(chapters=[
        "### 【市场规模】渠道结构\n\n经销商体系与终端动销正在变化。",
    ])
    bot.topic_keywords = ["无糖茶", "东方树叶"]
    bot.outline = {"chapters": [{
        "title": "渠道变革", "points": ["经销商体系", "终端动销"]}]}

    stats = bot._topic_relevance_stats()

    assert stats["offtopic_chapters"] == []
    assert "经销商体系" in stats["chapter_scores"][0]["local_terms"]


def test_gptr_request_and_worker_use_strategic_model():
    import search as search_module

    adapter = object.__new__(search_module.GPTRResearcherAdapter)
    adapter.cfg = {"plan_model": "plan-model", "write_model": "write-model"}
    adapter.gptr_retriever = "deepseek"
    assert adapter._gptr_request_config()["strategic_model"] == "plan-model"

    from gptr_service.core.queue import ResearchTask
    from gptr_service.core.worker import GPTRWorker
    import gptr_service.core.worker as worker_module

    captured = {}

    class FakeResearcher:
        def __init__(self, query, **kwargs):
            self.cfg = SimpleNamespace()

        async def conduct_research(self):
            captured["model"] = self.cfg.strategic_llm_model
            return "报告" * 100

    old = sys.modules.get("gpt_researcher")
    fake = types_module = __import__("types").ModuleType("gpt_researcher")
    fake.GPTResearcher = FakeResearcher
    sys.modules["gpt_researcher"] = fake
    try:
        task = ResearchTask(
            task_id="strategic-model", query="q",
            config={"strategic_model": "custom-strategic",
                    "llm_api_key": "key", "llm_base_url": "https://example.invalid/v1"},
            timeout=5,
        )
        asyncio.run(GPTRWorker().execute(task))
    finally:
        if old is None:
            sys.modules.pop("gpt_researcher", None)
        else:
            sys.modules["gpt_researcher"] = old
    assert captured["model"] == "custom-strategic"


# ---------- 并发与恢复 ----------

def test_concurrent_material_append_deduplicates_and_saves_once(tmp_path):
    bot, _ = make_state_bot(tmp_path, "materials-lock")
    ingested = []
    ingest_lock = threading.Lock()

    def add_fast(items):
        time.sleep(0.02)
        with ingest_lock:
            ingested.extend(items)

    saved = []
    bot.memory = SimpleNamespace(add_fast=add_fast)
    bot._save_materials = lambda: saved.append(len(bot.all_materials))
    item = material()

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(bot._append_materials, [[item] for _ in range(6)]))

    assert sum(len(items) for items in results) == 1
    assert len(bot.all_materials) == 1
    assert len(ingested) == 1
    assert saved == [1]


def test_sparse_manifest_and_legacy_sparse_files_keep_real_indices(tmp_path):
    bot, store = make_state_bot(tmp_path, "sparse-manifest")
    store.save_text("chapters/01.md", "第一章")
    store.save_text("chapters/03.md", "第三章")
    store.save_artifact("chapter_manifest", {"chapters": [
        {"index": 0, "file": "chapters/01.md"},
        {"index": 2, "file": "chapters/03.md"},
    ]})
    assert bot._load_persisted_chapters() == ["第一章", "", "第三章"]

    store.save_artifact("chapter_manifest", {"chapters": []})
    assert bot._load_persisted_chapters() == ["第一章", "", "第三章"]

    store.save_artifact("chapter_manifest", {"chapters": [
        {"index": 0, "file": "chapters/missing.md"},
    ]})
    with pytest.raises(RuntimeError, match="missing.md"):
        bot._load_persisted_chapters()


def test_outline_hash_mismatch_and_legacy_title_mismatch_invalidate_writing(tmp_path):
    bot, store = make_state_bot(tmp_path, "hash-mismatch")
    for stage in ("skeleton", "outline_confirm", "writing"):
        store.begin_stage(stage)
        store.finish_stage(stage)
    store.save_artifact("pipeline", {
        "outline": {"chapters": [{"title": "新大纲"}]},
        "outline_hash": "old-hash",
        "chapters_md": ["### 旧大纲\n\n旧正文"],
    })
    bot._restore_from_state()
    assert store.is_stage_done("writing") is False
    assert bot.chapters_md == []

    legacy, legacy_store = make_state_bot(tmp_path, "legacy-title-mismatch")
    for stage in ("skeleton", "outline_confirm", "writing"):
        legacy_store.begin_stage(stage)
        legacy_store.finish_stage(stage)
    chapters = ["### 旧大纲\n\n旧正文"]
    legacy_store.save_chapters(chapters)
    legacy_store.save_artifact("pipeline", {
        "outline": {"chapters": [{"title": "新大纲"}]},
        "chapters_md": chapters,
    })
    legacy._restore_from_state()
    assert legacy_store.is_stage_done("writing") is False
    assert legacy.chapters_md == []


def test_half_reset_with_writing_already_reset_blocks_output_only(tmp_path):
    bot, store = make_state_bot(tmp_path, "half-reset-writing")
    for stage in ("skeleton", "outline_confirm", "writing", "quality", "output"):
        store.begin_stage(stage)
        store.finish_stage(stage)
    store.reset_stage("skeleton")
    store.reset_stage("outline_confirm")
    store.reset_stage("writing")
    store.data["status"] = "completed"
    store._save()
    store.save_artifact("pipeline", {
        "outline": {"chapters": [{"title": "新大纲"}]},
        "outline_hash": bot._outline_version(),
        "chapters_md": ["### 旧大纲\n\n旧正文"],
    })
    bot.cfg["resume_task_id"] = store.task_id
    bot._restore_from_state()
    calls = []

    async def scenario():
        async def run_stage(name, fn, critical=True):
            calls.append(name)
            result = fn()
            if asyncio.iscoroutine(result):
                await result

        bot._run_stage = run_stage
        bot._step_prepare_task = lambda task: task
        bot._step_v15_deep_mode = lambda task: False
        bot._step_clarify = lambda task: None
        bot._step_setup_search_matrix = lambda: None
        bot._step_generate_plan = lambda task: None
        bot._step_confirm_plan = lambda: None
        bot._step_deep_search = __import__("unittest.mock", fromlist=["AsyncMock"]).AsyncMock()
        bot._step_gap_detection = lambda: None
        bot._step_outline_iteration = lambda: {"chapters": [{"title": "新大纲"}]}
        bot._step_skeleton_generation = lambda *args: None
        bot._step_outline_interaction = lambda assessment: None
        bot._step_write_and_polish = lambda: calls.append("write_fn")
        bot._step_quality_check = lambda: calls.append("quality_fn")
        bot._step_output_to_gui = lambda: None
        bot._finish_engine_run = lambda: None
        bot._normalize_outline_material_refs = lambda: None
        bot._recover_report_claims_if_needed = lambda: 0
        bot._synthesizer = SimpleNamespace(claim_ledger=None)
        bot.delivery_required = False
        bot._task_id = store.task_id
        await bot.run("原题")

    asyncio.run(scenario())
    assert bot.output_only_resume is False
    assert "write_fn" in calls
    assert "quality_fn" in calls


def test_writing_done_without_outline_or_final_content_rebuilds_skeleton(tmp_path):
    bot, store = make_state_bot(tmp_path, "empty-skeleton-no-final-report")
    for stage in ("skeleton", "outline_confirm", "writing", "quality", "output"):
        store.begin_stage(stage)
        store.finish_stage(stage)
    store.save_artifact("pipeline", {
        "outline": {"chapters": []}, "zero_draft": "", "chapters_md": []})

    bot._restore_from_state()

    assert store.is_stage_done("skeleton") is False
    assert store.is_stage_done("writing") is False
    assert store.is_stage_done("quality") is False
    assert store.is_stage_done("output") is False


def test_output_failure_after_optional_quality_failure_keeps_delivery_resume(tmp_path):
    bot, store = make_state_bot(tmp_path, "output-after-quality-failed")
    for stage in ("skeleton", "outline_confirm", "writing", "quality"):
        store.begin_stage(stage)
        store.finish_stage(stage)
    store.fail_stage("quality", RuntimeError("optional quality failed"))
    store.begin_stage("output")
    store.attempt_failed("output", OSError("docx busy"), 1)
    store.data["current_stage"] = "output"
    store.data["status"] = "failed"
    store._save()
    bot.chapters_md = ["### 第一章\n\n正文100亿元[1]。"]
    bot.cfg["resume_task_id"] = store.task_id
    bot._restore_from_state()
    bot.delivery_required = False
    bot._synthesizer = SimpleNamespace(claim_ledger=None)
    bot._restore_delivery_context = lambda: None
    bot._task_id = store.task_id
    bot.event_log = None
    bot._stage_retries = 0
    bot._restore_delivery_context = lambda: None

    asyncio.run(bot.run("原题"))

    assert bot.output_only_resume is True


def test_atomic_stage_invalidation_and_critical_write_errors(tmp_path, monkeypatch):
    _, store = make_state_bot(tmp_path, "atomic-invalidate")
    for stage in ("skeleton", "outline_confirm", "writing", "quality", "output"):
        store.begin_stage(stage)
        store.finish_stage(stage)
    calls = []
    real_save = store._save
    store._save = lambda: (calls.append(1), real_save())
    store.invalidate_stages_from("skeleton")
    assert len(calls) == 1
    for stage in ("skeleton", "outline_confirm", "writing", "quality", "output"):
        assert store.is_stage_done(stage) is False

    def fail_write(path, data):
        raise OSError("disk full")

    monkeypatch.setattr("task_state._atomic_write_json", fail_write)
    with pytest.raises(OSError, match="disk full"):
        store.save_artifact("outline", {})
    with pytest.raises(OSError, match="disk full"):
        store.finish_stage("writing")


# ---------- 正式审查后的边界回归 ----------

def test_missing_chapter_never_overwrites_another_outline_chapter():
    title_c = "### 渠道变革\n\n" + "渠道变革持续推进。" * 12
    # 重复标题合并后只剩 C 和 A 的占位；B 也缺失。处理 B 时，i=1 已属于 A，
    # 不能再把同一槽位分配给 B，否则两次补写会互相覆盖。
    placeholder_a = "### 市场规模\n\n本章生成失败，请补搜。"
    bot = make_bot(chapters=[title_c, placeholder_a])
    bot.outline = {"chapters": [
        {"title": "市场规模"}, {"title": "竞争格局"}, {"title": "渠道变革"}]}
    persisted = []
    bot._persist_chapter = lambda idx, text: persisted.append((idx, text))
    bot._write_ai_knowledge_chapter = lambda ch: f"### {ch['title']}\n\n{ch['title']}补写正文。" * 8

    bot._ensure_chapter_integrity()

    assert title_c in bot.chapters_md
    assert sum("市场规模补写正文" in ch for ch in bot.chapters_md) == 1
    assert sum("竞争格局补写正文" in ch for ch in bot.chapters_md) == 1
    assert len(bot.chapters_md) == 3
    assert len({idx for idx, _ in persisted}) == len(persisted)
    assert all(idx != 0 for idx, _ in persisted)


def test_position_fallback_does_not_rebadge_duplicate_title_as_another_chapter():
    first = "### 市场规模\n\n" + "第一份规模正文。" * 12
    duplicate = "### 市场规模\n\n" + "第二份规模正文。" * 12
    bot = make_bot(chapters=[first, duplicate])
    bot.outline = {"chapters": [
        {"title": "市场规模"}, {"title": "竞争格局"}]}
    bot._persist_chapter = lambda *args: None
    bot._write_ai_knowledge_chapter = lambda ch: f"### {ch['title']}\n\n竞争补写。" * 8

    bot._ensure_chapter_integrity()

    assert any("竞争格局" in ch and "竞争补写" in ch for ch in bot.chapters_md)
    assert sum("竞争补写" in ch for ch in bot.chapters_md) == 1


def test_reordered_chapter_manifest_uses_actual_title_and_reuse_checks_it(tmp_path):
    bot, store = make_state_bot(tmp_path, "reordered-manifest-title")
    bot.outline = {"chapters": [
        {"title": "市场规模", "material_idxs": []},
        {"title": "竞争格局", "material_idxs": []},
        {"title": "渠道变革", "material_idxs": []},
    ]}
    actual = [
        "### 渠道变革\n\n" + "渠道正文。" * 30,
        "### 市场规模\n\n" + "规模正文。" * 30,
        "### 竞争格局\n\n" + "竞争正文。" * 30,
    ]
    bot.chapters_md = actual

    bot._persist_chapters()
    manifest = store.load_artifact("chapter_manifest")

    assert [entry["title"] for entry in manifest["chapters"]] == [
        "渠道变革", "市场规模", "竞争格局"]
    reusable = bot._load_reusable_chapters(bot.outline["chapters"])
    # 返回键是大纲下标：C→2、A→0、B→1；不能按文件槽位直接复用。
    assert reusable == {
        2: actual[0],
        0: actual[1],
        1: actual[2],
    }


def test_arbitrary_coverage_note_lines_are_excluded_without_deleting_author_quotes():
    text = (
        "> ⚠️ **素材覆盖说明**\n"
        "> 两个核心方向的一手来源不足。\n"
        "> 结论仅供参考。\n\n"
        "> 受访者原话：2025年终端动销增长20%[1]。"
    )

    filtered = FusionResearchBot._strip_system_audit_blocks(text)

    assert "一手来源不足" not in filtered
    assert "结论仅供参考" not in filtered
    assert "受访者原话" in filtered
    assert "[1]" in filtered


def test_real_fabrication_claim_lines_do_not_reenter_claim_ledger():
    from shared.claim_ledger import ClaimLedger

    bot = make_bot(materials=[material("来源", "2025年市场规模为100亿元。")])
    bot.claim_ledger = ClaimLedger(project_id="real-fabrication-block")
    bot.all_materials = [material("来源", "2025年市场规模为100亿元。")]
    original = "### 市场规模\n\n2025年市场规模达到100亿元[1]。"
    fabricated = "2025年不存在的999亿元断言"
    bot.chapters_md = [
        original
        + "\n\n> **全篇编造核查**：本章 1 条关键断言未在素材中找到明确依据。"
        + f"\n> - {fabricated}"
    ]

    bot._extract_report_claims()

    values = [str(claim.value) for claim in bot.claim_ledger.get_all_claims()]
    assert any("100亿元" in value for value in values)
    assert not any("999亿元" in value for value in values)


@pytest.mark.parametrize("title", [
    "参考文献与数据来源",
    "数据可靠性声明",
    "研究声明",
    "免责声明",
])
def test_reference_and_statement_chapters_do_not_enter_claim_gate(title):
    from shared.claim_ledger import ClaimLedger

    body = "2025年市场规模达到100亿元[1]。"
    reference = "[1] 某来源：2025年市场规模999亿元 https://example.com/ref"
    bot = make_bot(chapters=[
        f"### 市场规模\n\n{body}",
        f"## {title}\n\n{reference}",
    ], materials=[material()])
    bot.claim_ledger = ClaimLedger(project_id=f"skip-{title}")

    bot._extract_report_claims()

    claims = bot.claim_ledger.get_all_claims()
    assert [claim.writer for claim in claims] == ["report.chapter_0"]
    assert bot._report_eligible_chapters == 1
    assert bot._report_claim_count == 1


def test_merged_statement_and_findings_title_is_not_excluded_as_structural():
    from shared.claim_ledger import ClaimLedger

    chapter = "### 研究声明与核心发现\n\n2025年市场规模达到100亿元[1]。"
    bot = make_bot(chapters=[chapter], materials=[material()])
    bot.claim_ledger = ClaimLedger(project_id="keep-merged-findings")

    bot._extract_report_claims()

    assert bot._report_claim_count == 1
    assert bot._report_eligible_chapters == 1


def test_old_reference_claims_snapshot_is_rebuilt_on_recovery():
    from shared.claim_ledger import ClaimLedger, ClaimStatus

    ledger = ClaimLedger(project_id="old-reference-snapshot")
    ledger.register_claim(
        field_name="old_reference:0",
        value="999亿元",
        writer="report.chapter_1",
        status=ClaimStatus.UNSUPPORTED,
        source="旧参考文献快照",
    )
    saved = {"claims": ledger.to_dict()["claims"]}
    saved_artifacts = []

    class Store:
        def is_stage_done(self, stage):
            return stage == "writing"

        def load_artifact(self, name):
            return saved if name == "claims" else None

        def save_artifact(self, name, data):
            saved_artifacts.append((name, data))

    body = "### 市场规模\n\n2025年市场规模达到100亿元[1]。"
    reference = "## 参考文献与数据来源\n\n[1] 某来源 https://example.com/ref"
    bot = make_bot(chapters=[body, reference], materials=[material()])
    bot.claim_ledger = ledger
    bot._state_store = Store()

    count = bot._recover_report_claims_if_needed()

    claims = ledger.get_all_claims()
    assert count == 1
    assert bot._report_claim_count == 1
    assert bot._report_eligible_chapters == 1
    assert [claim.writer for claim in claims] == ["report.chapter_0"]
    assert saved_artifacts and saved_artifacts[-1][0] == "claims"
    saved_data = saved_artifacts[-1][1]
    assert all(
        str(claim.get("writer")) != "report.chapter_1"
        for claim in saved_data["claims"]
    )


def test_named_appendix_with_body_claims_is_not_skipped_by_reference_filter():
    from shared.claim_ledger import ClaimLedger

    appendix = "### 附录：调研补充数据\n\n2025年补充规模为200亿元[1]。"
    bot = make_bot(chapters=[appendix], materials=[
        material(content="2025年补充规模为200亿元"),
    ])
    bot.claim_ledger = ClaimLedger(project_id="keep-body-appendix")

    bot._extract_report_claims()

    assert bot._report_claim_count == 1
    assert bot._report_eligible_chapters == 1


def test_topic_score_remains_anchor_coverage_despite_similar_outline_titles():
    bot = make_bot(chapters=[
        "### 渠道变革\n\n今天天气晴朗，适合郊外散步，与调研主题无关。",
    ])
    bot.topic_keywords = ["无糖茶", "东方树叶"]
    # 第一个候选与标题部分相似，第二个候选用于验证 score 不被最后一次
    # 候选比较覆盖；两个候选的 points 都不能为正文提供切题证据。
    bot.outline = {"chapters": [
        {"title": "渠道结构变革", "points": []},
        {"title": "市场规模", "points": []},
    ]}

    stats = bot._topic_relevance_stats()

    chapter = stats["chapter_scores"][0]
    assert chapter["score"] == 0.0
    assert chapter["on_topic"] is False
    assert stats["offtopic_chapters"] == [0]


def test_citation_preservation_keeps_distinct_facts_on_their_own_sentences():
    source = "2024年华东营收100亿元[1]。2025年华南营收200亿元[2]。"
    rewritten = "2024年华东营收100亿元。2025年华南市场规模持续扩大。"

    restored = rc.preserve_citation_markers(source, rewritten)

    first = restored.index("2024年")
    second = restored.index("2025年")
    assert "[1]" in restored[first:second]
    assert "[2]" in restored[second:]
    assert "[2]" not in restored[first:second]


def test_deleting_question_mark_without_valid_repair_keeps_citation_failure():
    bot = make_bot(
        chapters=["### 第一章\n\n规模100亿元[9]。"],
        materials=[material()],
    )
    bot._post_generation_self_check()
    bot.chapters_md[0] = "### 第一章\n\n规模100亿元。"

    audit = bot._citation_audit()

    assert audit["ok"] is False
    assert audit.get("historical_invalid_indices") == [9]
    assert "未确认修复" in audit["summary"]


def test_question_mark_in_system_notice_cannot_clear_real_citation_baseline():
    bot = make_bot(
        chapters=["### 第一章\n\n规模100亿元[9]。"],
        materials=[material()],
    )
    bot._post_generation_self_check()
    bot.chapters_md[0] = (
        "> **质量门禁未通过**\n> - 越界引用：1 处已标记为 [?]\n\n"
        + bot.chapters_md[0].replace("[?]", "")
    )

    audit = bot._citation_audit()

    assert audit["ok"] is False
    assert audit["historical_invalid_indices"] == [9]


def test_valid_replacement_citation_clears_historical_failure():
    bot = make_bot(
        chapters=["### 第一章\n\n规模100亿元[9]。"],
        materials=[material()],
    )
    bot._post_generation_self_check()
    bot.chapters_md[0] = bot.chapters_md[0].replace("[?]", "[1]")

    audit = bot._citation_audit()

    assert audit["ok"] is True
    assert "historical_invalid_indices" not in audit


def test_citation_repair_baseline_survives_task_restore(tmp_path):
    bot, store = make_state_bot(tmp_path, "citation-baseline-restore")
    bot.chapters_md = ["### 第一章\n\n规模100亿元[9]。"]
    bot.all_materials = [material()]
    bot._post_generation_self_check()
    store.save_text("report.md", bot.chapters_md[0])
    store.save_chapters(bot.chapters_md)

    restored, _ = make_state_bot(tmp_path, "citation-baseline-restore")
    restored._restore_from_state()
    assert len(restored.chapters_md) == 1
    restored.chapters_md[0] = "### 第一章\n\n规模100亿元。"

    audit = restored._citation_audit()

    assert audit["ok"] is False
    assert audit["historical_invalid_indices"] == [9]


def test_new_invalid_citation_from_later_rewrite_is_added_to_baseline():
    bot = make_bot(
        chapters=["### 第一章\n\n规模100亿元[9]。"],
        materials=[material()],
    )
    bot._post_generation_self_check()
    bot.chapters_md[0] = bot.chapters_md[0].replace("[?]", "[1]")
    bot._post_generation_self_check()
    # 后续重写引入新的越界编号；再次自检后删除 [?]，不能沿用旧基线销账。
    bot.chapters_md[0] += "增速20%[8]。"
    bot._post_generation_self_check()
    bot.chapters_md[0] = bot.chapters_md[0].replace("[?]", "")

    audit = bot._citation_audit()

    assert audit["ok"] is False
    assert 8 in audit["historical_invalid_indices"]


def test_outline_change_invalidates_old_citation_repair_baseline(tmp_path):
    bot, store = make_state_bot(tmp_path, "citation-baseline-outline-change")
    bot.chapters_md = ["### 第一章\n\n规模100亿元[9]。"]
    bot.all_materials = [material()]
    bot._post_generation_self_check()
    for stage in ("skeleton", "outline_confirm", "writing"):
        store.begin_stage(stage)
        store.finish_stage(stage)
    store.save_artifact("pipeline", {
        "outline": {"chapters": [{"title": "新大纲"}]},
        "outline_hash": "old-hash",
        "chapters_md": bot.chapters_md,
    })

    restored, _ = make_state_bot(tmp_path, "citation-baseline-outline-change")
    restored._restore_from_state()

    assert not getattr(restored, "_last_self_check", {})


def test_write_chapters_reuses_reordered_files_by_outline_identity(tmp_path):
    bot, _ = make_state_bot(tmp_path, "write-reordered-identity")
    bot.outline = {"chapters": [
        {"title": "市场规模", "material_idxs": []},
        {"title": "竞争格局", "material_idxs": []},
        {"title": "渠道变革", "material_idxs": []},
    ]}
    actual = [
        "### 渠道变革\n\n" + "渠道正文。" * 30,
        "### 市场规模\n\n" + "规模正文。" * 30,
        "### 竞争格局\n\n" + "竞争正文。" * 30,
    ]
    bot.chapters_md = actual
    bot._persist_chapters()
    bot.chapters_md = []
    bot._editorial_review = lambda chapters: chapters

    bot.write_chapters("")

    assert bot.chapters_md == [actual[1], actual[2], actual[0]]


def test_legal_replacement_is_not_blocked_by_removing_old_valid_citation():
    bot = make_bot(
        chapters=["### 第一章\n\n规模100亿元[1]。增速20%[9]。"],
        materials=[material()],
    )
    bot._post_generation_self_check()
    bot.chapters_md[0] = "### 第一章\n\n规模100亿元。增速20%[1]。"

    audit = bot._citation_audit()

    assert audit["ok"] is True


def test_unrelated_new_citation_cannot_clear_deleted_invalid_sentence():
    bot = make_bot(
        chapters=["### 第一章\n\n规模100亿元[9]。"],
        materials=[material()],
    )
    bot._post_generation_self_check()
    bot.chapters_md[0] = "### 第一章\n\n另一个无关事实20亿元[1]。"

    audit = bot._citation_audit()

    assert audit["ok"] is False
    assert audit["historical_invalid_indices"] == [9]


def test_coverage_notice_does_not_duplicate_historical_invalid_citation():
    bot = make_bot(
        chapters=["### 第一章\n\n规模100亿元[9]。"],
        materials=[material()],
    )
    bot._post_generation_self_check()
    bot._coverage_notes = ["引用审计：越界编号 [9]"]
    bot._insert_coverage_notice(bot._coverage_notes)
    bot._post_generation_self_check()
    bot.chapters_md[0] = bot._strip_system_audit_blocks(bot.chapters_md[0])
    bot.chapters_md[0] = bot.chapters_md[0].replace("[?]", "[1]")

    audit = bot._citation_audit()

    assert audit["ok"] is True


def test_policy_bold_title_with_audit_word_is_not_system_block():
    policy = (
        "> **政策原文：引用审计监督管理办法**\n"
        "> 第一条 2025年补贴资金100亿元[9]。\n"
        "> 第二条 申报单位应留存凭证。"
    )

    filtered = FusionResearchBot._strip_system_audit_blocks(policy)

    assert filtered == policy


def test_appendix_cannot_be_position_rebadged_as_missing_outline_chapter():
    chapters = [
        "### 市场规模\n\n" + "市场规模正文。" * 12,
        "### 竞争格局\n\n" + "竞争格局正文。" * 12,
        "## 数据可靠性声明\n\n本报告引用10条来源。" * 5,
    ]
    bot = make_bot(chapters=chapters)
    bot.outline = {"chapters": [
        {"title": "市场规模"}, {"title": "竞争格局"}, {"title": "渠道变革"}]}
    bot._persist_chapter = lambda *args: None
    bot._write_ai_knowledge_chapter = lambda ch: f"### {ch['title']}\n\n渠道补写。" * 8

    bot._ensure_chapter_integrity()

    assert any("渠道变革" in ch and "渠道补写" in ch for ch in bot.chapters_md)
    assert any("数据可靠性声明" in ch for ch in bot.chapters_md)


def test_manifest_with_unregistered_legacy_slot_still_requires_current_hash(tmp_path):
    bot, store = make_state_bot(tmp_path, "strict-manifest-missing-entry")
    bot.outline = {"chapters": [{"title": "渠道变革", "material_idxs": []}]}
    text = "### 渠道变革\n\n" + "渠道正文。" * 30
    store.save_text("chapters/04.md", text)
    store.save_artifact("chapter_manifest", {
        "outline_hash": "old-hash",
        "chapters": [{"index": 0, "file": "chapters/01.md",
                      "outline_hash": "old-hash", "sha256": "x"}],
    })

    reusable = bot._load_reusable_chapters(bot.outline["chapters"])

    assert reusable == {}


def test_merged_target_sentence_keeps_both_citations_near_facts():
    source = "2024年华东营收100亿元[1]。2025年华南营收200亿元[2]。2026年西南营收300亿元[3]。"
    rewritten = "2024年华东营收100亿元、2025年华南营收200亿元。2026年西南营收300亿元。"

    restored = rc.preserve_citation_markers(source, rewritten)

    first = restored.index("2024年")
    second = restored.index("2026年")
    merged = restored[first:second]
    assert "[1]" in merged
    assert "[2]" in merged
    assert "[3]" in restored[second:]


def test_explicit_max_pages_is_not_hidden_by_edited_outline_page_sum():
    bot = make_bot(cfg={"max_pages": 15})
    bot.outline = {"chapters": [
        {"title": "第一章", "pages": 50},
        {"title": "第二章", "pages": 2},
    ]}

    assert bot._report_max_words(3) == rc.report_max_words(3)
    assert bot._report_max_words() == 52 * 600
