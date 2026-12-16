#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P1-P5 回抄项的离线回归测试。

只使用标准库 + 项目内纯函数；不访问网络、不调用真实 LLM。
运行：
    cd 调研工具
    python -m pytest test_p1_p5_parity.py -v
或：
    python -m unittest test_p1_p5_parity -v
"""

import json
import sys
import time
import types
import unittest
from pathlib import Path

TOOL_DIR = Path(__file__).resolve().parent
ROOT_DIR = TOOL_DIR.parent
for p in (str(TOOL_DIR), str(ROOT_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import engine  # noqa: E402
import report_contract as rc  # noqa: E402
from citation_audit import citation_audit as audit_fn  # noqa: E402
from shared.search.models import SearchResult  # noqa: E402


class FakeLLM:
    """记录调用次数的假 LLM；planner/evaluator 走 plan 方法。"""

    def __init__(self, response="[]"):
        self.response = response
        self.calls = []

    def plan(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        return self.response

    def fast(self, messages, **kwargs):
        return self.plan(messages, **kwargs)

    def factcheck(self, messages, **kwargs):
        return self.plan(messages, **kwargs)

    def editor(self, messages, **kwargs):
        return self.plan(messages, **kwargs)

    def clarify(self, messages, **kwargs):
        return self.plan(messages, **kwargs)


def make_bot(cfg=None, chapters=None, materials=None, llm=None):
    bot = object.__new__(engine.FusionResearchBot)
    bot.cfg = dict(cfg or {})
    bot.gui = None
    bot.llm = llm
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
    return bot


def mat(title, content, url="https://example.com/x"):
    return SearchResult(title=title, content=content, url=url)


class TestP1FabricationAll(unittest.TestCase):
    def test_evidence_beyond_first_15_materials_is_found(self):
        """旧路径只看前 15 条素材；第 20 条支持的事实不能被误判为编造。"""
        materials = [mat(f"无关素材{i}", "与本主题无关的内容。") for i in range(19)]
        materials.append(mat(
            "目标资料", "2025年全球无糖茶市场规模达到123亿元，同比增长18%。", url="https://target/20"))
        bot = make_bot(materials=materials)
        review = bot._fabrication_review([{
            "claim": "2025年全球无糖茶市场规模达到123亿元",
            "chapter_index": 0,
            "chapter_title": "市场规模",
        }])
        self.assertEqual(review["supported"], 1)
        self.assertEqual(review["claims"][0]["evidence"]["material_index"], 19)

    def test_year_omitted_in_material_is_not_false_positive(self):
        """素材省略年份但核心数字命中时，不应按编造处理。"""
        bot = make_bot(materials=[mat("资料", "全球无糖茶市场规模达到123亿元。")])
        review = bot._fabrication_review([{
            "claim": "2025年全球无糖茶市场规模达到123亿元",
            "chapter_index": 0,
            "chapter_title": "市场规模",
        }])
        self.assertTrue(review["claims"][0]["found_in_source"])

    def test_single_pass_replaces_per_chapter_calls(self):
        """全篇核查只按批次调用 LLM，不再逐章调用。"""
        chapters = [
            "### 第一章\n\n2025年市场规模达到100亿元。\n",
            "### 第二章\n\n2026年预计增长20%。\n",
            "### 第三章\n\n头部品牌份额超过30%。\n",
        ]
        llm = FakeLLM(json.dumps([
            {"id": 1, "found_in_source": True, "evidence_material": 1, "reason": "命中"},
            {"id": 2, "found_in_source": True, "evidence_material": 1, "reason": "命中"},
            {"id": 3, "found_in_source": True, "evidence_material": 1, "reason": "命中"},
        ], ensure_ascii=False))
        bot = make_bot(
            cfg={"enable_fabrication_check": True, "fabrication_batch_size": 8},
            chapters=chapters,
            materials=[mat("资料", "2025年市场规模达到100亿元，2026年预计增长20%，头部品牌份额超过30%。")],
            llm=llm,
        )
        report = bot._fabrication_check_all()
        self.assertEqual(report["status"], "checked")
        self.assertEqual(report["llm_calls"], 1)
        self.assertEqual(len(llm.calls), 1)
        self.assertEqual(report["supported"], report["total"])

    def test_switch_off_does_not_call_llm(self):
        llm = FakeLLM("[]")
        bot = make_bot(cfg={"enable_fabrication_check": False},
                       chapters=["### 第一章\n\n2025年规模100亿元。"],
                       materials=[mat("资料", "2025年规模100亿元。")], llm=llm)
        report = bot._fabrication_check_all()
        self.assertEqual(report["status"], "disabled")
        self.assertEqual(llm.calls, [])

    def test_low_support_annotates_chapter(self):
        chapters = ["### 第一章\n\n2025年市场规模达到999亿元。"]
        llm = FakeLLM(json.dumps([
            {"id": 1, "found_in_source": False, "evidence_material": 0, "reason": "无依据"}
        ], ensure_ascii=False))
        bot = make_bot(
            cfg={"enable_fabrication_check": True, "fabrication_min_support_ratio": 0.4},
            chapters=chapters,
            materials=[mat("资料", "2025年市场规模达到100亿元。")],
            llm=llm,
        )
        report = bot._fabrication_check_all()
        self.assertLess(report["ratio"], 0.4)
        self.assertIn("> **全篇编造核查**", bot.chapters_md[0])

    def test_system_audit_blocks_are_excluded_from_report_claim_recovery(self):
        from shared.claim_ledger import ClaimLedger

        audit_block = (
            "> **全篇编造核查**：本章 1 条关键断言未在素材中找到明确依据。\n"
            "> - 系统核查句：2025年不存在的999亿元断言。\n"
        )
        source = "### 第一章\n\n2025年市场规模达到100亿元[1]。\n\n" + audit_block
        bot = make_bot(chapters=[source])
        bot.claim_ledger = ClaimLedger(project_id="audit-block-exclusion")
        bot.event_log = None
        bot.all_materials = [mat("资料", "2025年市场规模达到100亿元。")]

        bot._extract_report_claims()

        values = [str(c.value) for c in bot.claim_ledger.get_all_claims()]
        self.assertTrue(any("100亿元" in value for value in values))
        self.assertFalse(any("系统核查句" in value or "关键断言" in value for value in values))
        self.assertTrue(any("系统核查句" in ch for ch in bot.chapters_md), "只排除提取，不删除报告提示")


class TestPostMergeChapterIntegrity(unittest.TestCase):
    def _bot(self, chapters, response):
        bot = make_bot(chapters=chapters)
        bot._agent_call = lambda role, messages, **kwargs: response
        return bot

    def test_zero_based_identity_order_never_drops_chapters(self):
        chapters = [f"### 第{i + 1}章\n\n章节正文{i + 1}。" * 3 for i in range(4)]
        bot = self._bot(chapters, json.dumps({"reorder": [0, 1, 2, 3]}))

        bot._structure_review()

        self.assertEqual(len(bot.chapters_md), 4)
        self.assertEqual(bot.chapters_md, chapters)

    def test_duplicate_order_is_rejected_instead_of_copying_and_dropping(self):
        chapters = [f"### 第{i + 1}章\n\n章节正文{i + 1}。" * 3 for i in range(3)]
        original = list(chapters)
        bot = self._bot(chapters, json.dumps({"reorder": [2, 2, 3]}))

        bot._structure_review()

        self.assertEqual(bot.chapters_md, original)

    def test_zero_based_and_legacy_one_based_permutations_are_supported(self):
        chapters = [f"### 第{i + 1}章\n\n章节正文{i + 1}。" * 3 for i in range(3)]
        zero_bot = self._bot(list(chapters), json.dumps({"reorder": [2, 0, 1]}))
        zero_bot._structure_review()
        self.assertEqual(zero_bot.chapters_md, [chapters[2], chapters[0], chapters[1]])

        one_bot = self._bot(list(chapters), json.dumps({"reorder": [2, 3, 1]}))
        one_bot._structure_review()
        self.assertEqual(one_bot.chapters_md, [chapters[1], chapters[2], chapters[0]])

    def test_small_valid_table_and_short_paragraph_are_not_replaced(self):
        chapter = (
            "### 市场规模\n\n"
            "| 指标 | 数值 |\n|---|---:|\n| 规模 | 100亿元 |\n\n"
            "数据来自公开资料[1]。"
        )
        bot = make_bot(
            cfg={"enable_ai_knowledge_fallback": True},
            chapters=[chapter],
        )
        bot.outline = {"chapters": [{"title": "市场规模"}]}
        replaced = []
        bot._write_ai_knowledge_chapter = lambda ch: (
            replaced.append(ch["title"]) or "### 市场规模\n\n【AI训练知识】替代"
        )
        bot._persist_chapter = lambda *args: None

        bot._ensure_chapter_integrity()

        self.assertEqual(replaced, [])
        self.assertEqual(bot.chapters_md[0], chapter)

    def test_actual_no_material_placeholders_are_replaced_even_over_40_chars(self):
        for detail in (
            "AI 知识填充未产出有效正文。",
            "AI 知识填充已关闭。",
        ):
            with self.subTest(detail=detail):
                chapter = (
                    "### 市场规模\n\n"
                    f"> 本章补搜3次仍无素材，{detail}"
                    "请在【控制面修改】输入关键词（逗号分隔）后点击【补搜本章】重试。"
                )
                bot = make_bot(
                    cfg={"enable_ai_knowledge_fallback": True}, chapters=[chapter])
                bot.outline = {"chapters": [{"title": "市场规模"}]}
                replaced = []
                bot._write_ai_knowledge_chapter = lambda ch: (
                    replaced.append(ch["title"]) or "### 市场规模\n\n有效补写" * 20)
                bot._persist_chapter = lambda *args: None

                bot._ensure_chapter_integrity()

                self.assertEqual(replaced, ["市场规模"])

    def test_structural_appendix_survives_integrity_alignment(self):
        chapters = [
            "### 市场规模\n\n" + "市场数据与结论。" * 15,
            "### 竞争格局\n\n" + "竞争格局分析。" * 15,
            "## 数据可靠性声明\n\n本报告引用10条来源。" * 5,
        ]
        bot = make_bot(chapters=chapters)
        bot.outline = {"chapters": [{"title": "市场规模"}, {"title": "竞争格局"}]}
        bot._persist_chapter = lambda *args: None

        bot._ensure_chapter_integrity()

        self.assertEqual(len(bot.chapters_md), 3)
        self.assertIn("数据可靠性声明", bot.chapters_md[-1])

    def test_valid_structure_reorder_is_not_undone_by_integrity_alignment(self):
        original = [
            "### 市场规模\n\n" + "市场规模数据。" * 15,
            "### 竞争格局\n\n" + "竞争格局分析。" * 15,
            "### 渠道变革\n\n" + "渠道变革分析。" * 15,
        ]
        reordered = [original[2], original[0], original[1]]
        bot = make_bot(chapters=list(reordered))
        bot.outline = {"chapters": [
            {"title": "市场规模"}, {"title": "竞争格局"}, {"title": "渠道变革"}]}
        bot._persist_chapter = lambda *args: None

        bot._ensure_chapter_integrity()

        self.assertEqual(bot.chapters_md, reordered)

    def test_real_placeholder_is_still_replaced(self):
        chapter = "### 市场规模\n\n本章生成失败，请在【控制面修改】输入关键词后补搜。"
        bot = make_bot(
            cfg={"enable_ai_knowledge_fallback": True},
            chapters=[chapter],
        )
        bot.outline = {"chapters": [{"title": "市场规模"}]}
        replaced = []

        def fallback(ch):
            replaced.append(ch["title"])
            return "### 市场规模\n\n【AI训练知识】有效补写内容。" * 4

        bot._write_ai_knowledge_chapter = fallback
        bot._persist_chapter = lambda *args: None

        bot._ensure_chapter_integrity()

        self.assertEqual(replaced, ["市场规模"])


class TestP2TopicRelevance(unittest.TestCase):
    def _score(self, chapter):
        bot = make_bot(
            cfg={"enable_quality_scoring": True, "quality_dimensions": "basic",
                 "quality_min_data_density": 0, "quality_min_source_coverage": 0},
            chapters=[chapter],
        )
        bot.topic_keywords = ["无糖茶", "东方树叶"]
        return bot._quality_scorer()

    def test_offtopic_content_lowers_score(self):
        on_topic = ("### 第一章\n\n无糖茶市场2025年规模100亿元[1]，"
                    "东方树叶份额30%[2]，同比增长18%[3]。")
        off_topic = ("### 第一章\n\n新能源汽车市场2025年规模100亿元[1]，"
                     "比亚迪份额30%[2]，同比增长18%[3]。")
        good = self._score(on_topic)
        bad = self._score(off_topic)
        self.assertGreater(good["topic_relevance"], bad["topic_relevance"])
        self.assertFalse(bad["topic_relevance_ok"])
        self.assertLess(bad["overall_quality"], good["overall_quality"])

    def test_stats_marks_offtopic_chapter(self):
        bot = make_bot(chapters=["### 第一章\n\n完全无关的天气讨论。",
                                 "### 第二章\n\n无糖茶与东方树叶的渠道对比。"])
        bot.topic_keywords = ["无糖茶", "东方树叶"]
        stats = bot._topic_relevance_stats()
        self.assertEqual(stats["status"], "ok")
        self.assertEqual(stats["offtopic_chapters"], [0])
        self.assertIn(1, [c["index"] for c in stats["chapter_scores"] if c["on_topic"]])


class TestP3CitationAudit(unittest.TestCase):
    def test_number_to_url_and_invalid_indices(self):
        materials = [
            mat("来源A", "内容A", "https://a.example/1"),
            mat("来源B", "内容B", "https://b.example/2"),
            mat("来源C", "内容C", "https://c.example/3"),
        ]
        chapters = ["### 第一章\n\n规模100亿元[1]，增速20%[3]，份额10%[9]。"]
        audit = audit_fn(chapters, materials, reference_limit=50)
        self.assertEqual(audit["invalid_indices"], [9])
        self.assertEqual(audit["number_to_url"][1], "https://a.example/1")
        self.assertEqual(audit["number_to_url"][3], "https://c.example/3")
        self.assertFalse(audit["ok"])

    def test_empty_material_url_is_flagged(self):
        materials = [mat("无链接来源", "内容", "")]
        audit = audit_fn(["规模100亿元[1]。"], materials)
        self.assertEqual(audit["empty_url_indices"], [1])
        self.assertFalse(audit["ok"])

    def test_quality_stage_runs_citation_audit(self):
        bot = make_bot(
            chapters=["### 第一章\n\n规模100亿元[9]。"],
            materials=[mat("来源A", "内容", "https://a.example/1")],
        )
        bot._post_generation_self_check = lambda: {"status": "ok"}
        bot._data_trap_check = lambda: {}
        bot._fix_cross_chapter_conflicts = lambda x: 0
        bot._check_source_diversity = lambda: {}
        notes = []
        bot._insert_coverage_notice = lambda n: notes.extend(n)
        bot._quality_scorer = lambda: {"status": "disabled"}
        bot._recover_report_claims_if_needed = lambda force=False: None
        bot._save_claim_ledger_snapshot = lambda: None

        bot._step_quality_check()
        self.assertEqual(bot._last_citation_audit["invalid_indices"], [9])
        self.assertTrue(any("引用审计" in n for n in notes))

    def test_self_check_rewrite_does_not_hide_original_out_of_range_citation(self):
        bot = make_bot(
            chapters=["### 第一章\n\n规模100亿元[9]。"],
            materials=[mat("来源A", "内容", "https://a.example/1")],
        )

        self_check = bot._post_generation_self_check()
        audit = bot._citation_audit()

        self.assertEqual(self_check["invalid_citations"], [9])
        self.assertEqual(bot.chapters_md[0].count("[?]"), 1)
        self.assertEqual(audit["invalid_indices"], [9])
        self.assertEqual(audit["unresolved_count"], 1)
        self.assertFalse(audit["ok"])

        # 质量阶段重试/重复自检后，原始越界信息也不能丢失。
        bot._post_generation_self_check()
        second_audit = bot._citation_audit()
        self.assertEqual(second_audit["invalid_indices"], [9])
        self.assertFalse(second_audit["ok"])

    def test_system_notice_placeholder_literal_does_not_block_repaired_report(self):
        bot = make_bot(
            chapters=["### 第一章\n\n规模100亿元[9]。"],
            materials=[mat("来源A", "内容", "https://a.example/1")],
        )
        bot._post_generation_self_check()
        bot.chapters_md[0] = (
            "> **质量门禁未通过**：复核。\n"
            "> - 越界引用：1 处已标记为 [?]\n\n"
            + bot.chapters_md[0].replace("[?]", "[1]")
        )

        audit = bot._citation_audit()

        self.assertEqual(audit["unresolved_count"], 0)
        self.assertEqual(audit["invalid_indices"], [])
        self.assertTrue(audit["ok"])

    def test_repaired_placeholder_can_clear_previous_invalid_citation(self):
        bot = make_bot(
            chapters=["### 第一章\n\n规模100亿元[9]。"],
            materials=[mat("来源A", "内容", "https://a.example/1")],
        )
        bot._post_generation_self_check()
        bot.chapters_md[0] = bot.chapters_md[0].replace("[?]", "[1]")

        audit = bot._citation_audit()

        self.assertEqual(audit["invalid_indices"], [])
        self.assertEqual(audit["unresolved_count"], 0)
        self.assertTrue(audit["ok"])


class TestP4ReportContract(unittest.TestCase):
    def test_count_words_mixed_language(self):
        self.assertEqual(rc.count_words("中文测试"), 4)
        self.assertEqual(rc.count_words("中文 hello world 123"), 5)
        # 引用标记和 Markdown 装饰不计入字数
        self.assertEqual(rc.count_words("## 标题\n\n市场100亿元[1] **加粗**"), 9)

    def test_report_max_words(self):
        bot = make_bot(cfg={"max_pages": 15})
        self.assertEqual(bot._report_max_words(), rc.report_max_words(15))
        self.assertGreater(bot._report_max_words(30), bot._report_max_words(15))

    def test_final_report_budget_uses_writer_600_words_per_page_not_skeleton_350(self):
        bot = make_bot(
            cfg={"max_pages": 15},
            chapters=["### 第一章\n\n" + "内容" * 550],
        )
        bot.outline = {"chapters": [{"title": "第一章", "pages": 2}]}

        self.assertEqual(bot._report_max_words(), 1200)
        self.assertGreater(bot._report_max_words(), rc.report_max_words(2))
        self.assertTrue(bot._post_generation_self_check()["word_budget_ok"])


class TestPostMergeRelevanceAndConfig(unittest.TestCase):
    def test_chapter_specific_anchor_and_assigned_material_prevent_false_offtopic(self):
        bot = make_bot(chapters=[
            "### 渠道变革\n\n本章只讨论经销商体系与终端动销，不展开茶行业宏观规模。",
        ])
        bot.topic_keywords = ["无糖茶", "东方树叶", "市场规模", "竞争格局"]
        bot.outline = {"chapters": [{
            "title": "渠道变革",
            "points": ["经销商体系", "终端动销"],
            "material_idxs": ["mat_channel"],
        }]}
        bot.all_materials = [mat(
            "渠道资料", "经销商体系与终端动销是本章核心证据。",
            "https://example.com/channel")]
        bot.all_materials[0].material_id = "mat_channel"

        stats = bot._topic_relevance_stats()

        self.assertEqual(stats["offtopic_chapters"], [])
        self.assertTrue(stats["chapter_scores"][0]["on_topic"])
        self.assertEqual(stats["topic_relevance"], 0.75)
        self.assertTrue(stats["topic_relevance_ok"])

    def test_reordered_chapters_match_outline_by_title_for_local_relevance(self):
        bot = make_bot(chapters=[
            "### 渠道变革\n\n经销商体系与终端动销正在变化。",
            "### 市场规模\n\n市场规模达到100亿元。",
            "### 竞争格局\n\n头部企业竞争格局稳定。",
        ])
        bot.topic_keywords = ["无糖茶", "东方树叶"]
        bot.outline = {"chapters": [
            {"title": "市场规模", "points": ["市场规模"]},
            {"title": "竞争格局", "points": ["竞争格局"]},
            {"title": "渠道变革", "points": ["经销商体系", "终端动销"]},
        ]}

        stats = bot._topic_relevance_stats()

        self.assertEqual(stats["offtopic_chapters"], [])
        self.assertEqual([c["title"] for c in stats["chapter_scores"]],
                         ["渠道变革", "市场规模", "竞争格局"])
        self.assertIn("经销商体系", stats["chapter_scores"][0]["local_terms"])

    def test_system_filter_preserves_policy_and_interview_quotes(self):
        policy = "> 政策原文：本办法所称引用审计，是指公开报告核查流程；2025年补贴100亿元[1]。"
        interview = "> - 受访者原话：2025年终端动销增长20%，经销商库存下降[2]。"
        system = "> **引用审计**：以下为系统核查说明。"
        filtered = engine.FusionResearchBot._strip_system_audit_blocks(
            system + "\n" + interview + "\n\n" + policy)

        self.assertNotIn("系统核查说明", filtered)
        self.assertIn("受访者原话", filtered)
        self.assertIn("政策原文", filtered)
        self.assertIn("[1]", filtered)
        self.assertIn("[2]", filtered)

    def test_plain_quote_starting_with_citation_audit_is_preserved(self):
        quote = "> 引用审计：我们每年请第三方核查一次，2025年投入100万元[1]。"
        filtered = engine.FusionResearchBot._strip_system_audit_blocks(quote)
        self.assertEqual(filtered, quote)

    def test_requirements_reuse_complete_gptr_extra(self):
        from pathlib import Path

        requirements = (ROOT_DIR / "gptr_service" / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn(".[gptr]", requirements)

    def test_gptr_request_passes_strategic_model(self):
        import search as search_module

        manager = object.__new__(search_module.GPTRResearcherAdapter)
        manager.cfg = {"plan_model": "plan-model", "write_model": "write-model"}
        manager.gptr_retriever = "deepseek"

        request = manager._gptr_request_config()

        self.assertEqual(request["strategic_model"], "plan-model")

    def test_worker_applies_strategic_model_to_researcher(self):
        import asyncio
        import types
        from gptr_service.core.queue import ResearchTask
        from gptr_service.core.worker import GPTRWorker

        captured = {}

        class FakeResearcher:
            def __init__(self, query, **kwargs):
                self.cfg = types.SimpleNamespace()

            async def conduct_research(self):
                captured["strategic"] = self.cfg.strategic_llm_model
                return "报告" * 100

        import sys
        import gptr_service.core.worker as worker_module
        old = sys.modules.get("gpt_researcher")
        sys.modules["gpt_researcher"] = types.ModuleType("gpt_researcher")
        sys.modules["gpt_researcher"].GPTResearcher = FakeResearcher
        try:
            worker = GPTRWorker()
            task = ResearchTask(
                task_id="strategic-model", query="q",
                config={"strategic_model": "custom-strategic",
                        "llm_api_key": "key", "llm_base_url": "https://example.invalid/v1"},
                timeout=5,
            )
            asyncio.run(worker.execute(task))
        finally:
            if old is None:
                sys.modules.pop("gpt_researcher", None)
            else:
                sys.modules["gpt_researcher"] = old

        self.assertEqual(captured["strategic"], "custom-strategic")

class TestP4CitationContract(unittest.TestCase):
    def test_split_chapters(self):
        text = "### 第一章\n\n内容一\n\n### 第二章\n\n内容二\n"
        chapters = rc.split_chapters(text)
        self.assertEqual([c["title"] for c in chapters], ["第一章", "第二章"])
        self.assertEqual(chapters[0]["content"], "内容一")
        self.assertEqual(chapters[1]["content"], "内容二")

    def test_preserve_citation_markers(self):
        source = "市场规模达到100亿元[1][2]，同比增长18%[3]。"
        rewritten = "市场规模达到100亿元，同比增长18%。"
        restored = rc.preserve_citation_markers(source, rewritten)
        for marker in ("[1]", "[2]", "[3]"):
            self.assertIn(marker, restored)

    def test_editor_restores_dropped_citations(self):
        bot = make_bot(chapters=[])
        bot._agent_call = lambda role, messages, **kw: "### 第一章\n\n市场规模100亿元。"
        out = bot._editorial_review(["### 第一章\n\n市场规模100亿元[1]。"])
        self.assertIn("[1]", out[0])

    def test_duplicate_citations_are_restored_by_occurrence_count(self):
        source = "第一句100亿元[1]。第二句200亿元[1]。"
        rewritten = "第一句100亿元[1]。第二句200亿元。"

        restored = rc.preserve_citation_markers(source, rewritten)

        self.assertEqual(restored.count("[1]"), 2)
        first = restored.index("第一句")
        second = restored.index("第二句")
        self.assertIn("[1]", restored[first:second])
        self.assertIn("[1]", restored[second:])

    def test_citation_only_fragment_is_not_dropped(self):
        restored = rc.preserve_citation_markers(
            "规模达到100亿元。[1]", "规模达到100亿元。")

        self.assertEqual(restored.count("[1]"), 1)

    def test_citation_only_fragment_stays_with_preceding_sentence(self):
        restored = rc.preserve_citation_markers(
            "规模达到100亿元。[1] 竞争格局高度集中。[2]",
            "规模达到100亿元。竞争格局高度集中。",
        )

        first = restored.index("规模")
        second = restored.index("竞争格局")
        self.assertIn("[1]", restored[first:second])
        self.assertIn("[2]", restored[second:])

    def test_marker_is_not_considered_restored_when_only_number_survives_elsewhere(self):
        source = "规模100亿元[1]。增速20%[2]。"
        rewritten = "规模100亿元[2]。增速20%。"

        restored = rc.preserve_citation_markers(source, rewritten)

        self.assertEqual(restored.count("[2]"), 2)
        self.assertIn("[2]", restored[restored.index("增速"):])


class TestP5ParallelDenoise(unittest.TestCase):
    def test_parallel_matches_serial_with_delays(self):
        bot = make_bot(cfg={"enable_parallel_denoise": True})
        chapters = [f"### 第{i}章\n\n内容{i}" for i in range(6)]
        titles = [f"第{i}章" for i in range(6)]

        def fake_denoise(self, text, title):
            time.sleep(0.01 * (len(text) % 3))
            return text + f"|去噪:{title}"

        bot.chapter_level_denoise = types.MethodType(fake_denoise, bot)
        serial = [bot.chapter_level_denoise(ch, t) for ch, t in zip(chapters, titles)]
        parallel = bot._denoise_chapters_parallel(chapters, titles, max_workers=4)
        self.assertEqual(parallel, serial)

    def test_failed_chapter_keeps_original(self):
        bot = make_bot(cfg={"enable_parallel_denoise": True})
        chapters = ["A", "B", "C"]

        def fake_denoise(self, text, title):
            if text == "B":
                raise RuntimeError("boom")
            return text.lower()

        bot.chapter_level_denoise = types.MethodType(fake_denoise, bot)
        out = bot._denoise_chapters_parallel(chapters, ["a", "b", "c"], max_workers=3)
        self.assertEqual(out, ["a", "B", "c"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
