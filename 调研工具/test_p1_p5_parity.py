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
