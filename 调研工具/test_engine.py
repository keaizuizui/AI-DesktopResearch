#!/usr/bin/env python3
"""
调研工具 - 核心引擎专属测试工具
=====================================
专注测试 engine.py / search.py / deliverables.py / memory.py 等核心模块

运行方式：
  python test_engine.py              # 完整测试
  python test_engine.py --quick      # 快速模式（跳过耗时测试）
  python test_engine.py --report     # 生成报告

测试类别：
  - 引擎测试: FusionResearchBot.run() 核心流程
  - 搜索测试: SearchManager 搜索去重/打分/迭代
  - 交付测试: DeliverableCompiler Word/Excel生成
  - 记忆测试: HybridMemoryStore 存储/检索
  - 深挖测试: DeepScraper 定向抓取
"""

import sys
import os
import json
import time
import tempfile
import shutil
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from datetime import datetime
from unittest.mock import Mock, patch, MagicMock

# 添加项目路径
sys.path.insert(0, str(Path(__file__).parent))


# ==================== 颜色输出 ====================

class Colors:
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    MAGENTA = '\033[95m'
    RESET = '\033[0m'
    BOLD = '\033[1m'


def print_header(text, char='='):
    print(f"\n{Colors.BLUE}{char*70}{Colors.RESET}")
    print(f"{Colors.BLUE}{Colors.BOLD}{text}{Colors.RESET}")
    print(f"{Colors.BLUE}{char*70}{Colors.RESET}")


def print_success(text):
    print(f"{Colors.GREEN}✅ {text}{Colors.RESET}")


def print_error(text):
    print(f"{Colors.RED}❌ {text}{Colors.RESET}")


def print_warning(text):
    print(f"{Colors.YELLOW}⚠️ {text}{Colors.RESET}")


def print_info(text):
    print(f"{Colors.CYAN}ℹ️ {text}{Colors.RESET}")


# ==================== 数据结构 ====================

@dataclass
class TestResult:
    __test__ = False  # 数据类不是 pytest 测试类
    name: str
    category: str
    passed: bool
    message: str
    duration: float = 0
    details: List[str] = field(default_factory=list)
    kind: str = "smoke"  # behavior=真实行为；smoke=导入/方法/结构检查
    skipped: bool = False


@dataclass
class TestReport:
    __test__ = False
    timestamp: str
    total_tests: int
    passed: int
    failed: int
    duration: float
    results: List[TestResult]


# ==================== 测试套件 ====================

class EngineTestSuite:
    def __init__(self, quick_mode=False, generate_report=False):
        self.base_dir = Path(__file__).parent
        self.results: List[TestResult] = []
        self.quick_mode = quick_mode
        self.generate_report = generate_report
        self.start_time = time.time()
        self.temp_dir = None

    def add_result(self, result: TestResult):
        self.results.append(result)

    def setup(self):
        """创建临时目录"""
        self.temp_dir = tempfile.mkdtemp(prefix="test_engine_")
        print_info(f"临时目录: {self.temp_dir}")

    def teardown(self):
        """清理临时目录"""
        if self.temp_dir and os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)
            print_info(f"清理临时目录: {self.temp_dir}")

    # ==================== 引擎测试 ====================

    def test_engine_import(self):
        """测试1: 引擎模块导入"""
        print_header("测试1: 引擎模块导入")
        start = time.time()

        try:
            from engine import FusionResearchBot
            print_success("FusionResearchBot 可导入")

            # 这些是当前 CLI/评测/去重/交付依赖的真实契约；旧的 _plan 等
            # 方法名已随管线演进，不再作为目标，更不能缺失后仍假通过。
            observed_methods = required_methods = [
                'run', '_agent_call', '_deduplicate_materials',
                'deliver_compiled_report', 'mark_output_failed',
                'mark_output_delivered', 'get_eval_metrics',
            ]

            details = []
            missing = []
            for m in observed_methods:
                exists = hasattr(FusionResearchBot, m)
                details.append(f"FusionResearchBot.{m}: {'✓' if exists else '✗'}")
                if m in required_methods and not exists:
                    missing.append(m)

            passed = not missing
            self.add_result(TestResult(
                name="引擎模块导入",
                category="引擎",
                passed=passed,
                message="模块导入成功；关键入口完整" if passed else f"缺少关键方法: {missing}",
                duration=time.time() - start,
                details=details,
                kind="smoke",
            ))
        except Exception as e:
            print_error(f"引擎导入失败: {e}")
            self.add_result(TestResult(
                name="引擎模块导入",
                category="引擎",
                passed=False,
                message=str(e)[:50],
                duration=time.time() - start,
                kind="smoke",
            ))

    def test_engine_method_map(self):
        """测试2: 引擎方法映射完整性"""
        print_header("测试2: 引擎方法映射检查")
        start = time.time()

        try:
            from engine import FusionResearchBot
            from config import LLMClient

            # 检查所有映射的方法在LLMClient中是否存在
            required_methods = ['plan', 'clarify', 'fast', 'factcheck', 'editor']
            missing = []
            details = []

            for m in required_methods:
                if hasattr(LLMClient, m):
                    details.append(f"LLMClient.{m}: ✓")
                else:
                    details.append(f"LLMClient.{m}: ✗")
                    missing.append(m)

            if missing:
                print_error(f"缺少方法: {missing}")
                self.add_result(TestResult(
                    name="引擎方法映射",
                    category="引擎",
                    passed=False,
                    message=f"缺少{len(missing)}个方法",
                    duration=time.time() - start,
                    details=details
                ))
            else:
                print_success("所有方法映射完整")
                self.add_result(TestResult(
                    name="引擎方法映射",
                    category="引擎",
                    passed=True,
                    message="方法映射完整",
                    duration=time.time() - start,
                    details=details
                ))
        except Exception as e:
            print_error(f"方法映射检查失败: {e}")
            self.add_result(TestResult(
                name="引擎方法映射",
                category="引擎",
                passed=False,
                message=str(e)[:50],
                duration=time.time() - start
            ))

    def test_engine_mock_run(self):
        """测试3: 引擎核心流程（Mock测试）；quick 下明确记为 skipped。"""
        if self.quick_mode:
            print_info("快速模式：跳过引擎Mock行为测试（计入 skipped，非 passed）")
            self.add_result(TestResult(
                name="引擎核心流程(Mock)",
                category="引擎",
                passed=True,
                skipped=True,
                message="quick 模式跳过，未计为 behavior passed",
                kind="behavior",
            ))
            return

        print_header("测试3: 引擎核心流程（Mock）")
        start = time.time()

        try:
            from engine import FusionResearchBot

            # Mock LLMClient
            mock_llm = Mock()
            mock_llm.plan.return_value = '{"search_strategy": "test", "keywords": ["test"]}'
            mock_llm.fast.return_value = "测试报告内容"
            mock_llm.factcheck.return_value = "事实核查通过"
            mock_llm.editor.return_value = "编辑后内容"
            mock_llm.clarify.return_value = "澄清问题"

            # 创建Bot实例（不调用真实API）
            bot = FusionResearchBot.__new__(FusionResearchBot)
            bot.llm = mock_llm
            bot.cfg = {"search_batches": 1, "max_iterations": 1, "search_cost_tracking": False}
            bot.searcher = Mock()
            bot.searcher.execute_search_batches.return_value = [
                Mock(title="测试标题", url="http://test.com", content="测试内容", source_grade="A")
            ]
            bot.memory = Mock()
            bot.state = Mock()
            bot.state.search_budget = 20
            bot.state.search_count = 0
            bot.state.material_count = 0
            bot.raw_task = ""
            bot.refined_task = ""
            bot.plan_text = ""
            bot.plan_directions = []
            bot.plan_core_questions = []
            bot.plan_coverage = {}
            bot.search_batches = []
            bot.outline = {}
            bot.zero_draft = ""
            bot.final_draft = ""
            bot.chapters_md = []
            bot.all_materials = []
            bot.report_title = "调研报告"
            bot.raw_report_path = ""
            bot.zero_draft_issues = []
            bot.chapter_materials = {}
            bot._supplement_triggered = False
            bot.global_context = Mock()
            bot.cost_tracker = None

            print_success("Bot实例创建成功（Mock模式）")

            # 关键方法缺失必须失败，不能仅把 ✗ 写进 details 后仍判通过。
            core_methods = ['run', '_agent_call', '_detect_entity_type',
                          '_parse_search_batches', '_deduplicate_materials',
                          '_sanitize_output', '_quality_scorer']
            method_checks = []
            missing = []
            for m in core_methods:
                exists = hasattr(bot, m)
                method_checks.append(f"{m}: {'✓' if exists else '✗'}")
                if not exists:
                    missing.append(m)
            if missing:
                raise AssertionError(f"缺少关键方法: {missing}")

            # 测试_agent_call 实际路由调用
            result = bot._agent_call("planner", [{"role": "user", "content": "测试"}])
            assert result == mock_llm.plan.return_value

            details = [
                "Bot实例化: ✓",
                f"_agent_call: ✓ ({result[:30]}...)",
            ] + method_checks

            self.add_result(TestResult(
                name="引擎核心流程(Mock)",
                category="引擎",
                passed=True,
                message="Mock行为通过",
                duration=time.time() - start,
                details=details,
                kind="behavior",
            ))
        except Exception as e:
            print_error(f"引擎Mock测试失败: {e}")
            self.add_result(TestResult(
                name="引擎核心流程(Mock)",
                category="引擎",
                passed=False,
                message=str(e)[:50],
                duration=time.time() - start,
                kind="behavior",
            ))

    # ==================== 搜索测试 ====================

    def test_search_manager(self):
        """测试4: SearchManager功能"""
        print_header("测试4: SearchManager功能")
        start = time.time()

        try:
            from search import SearchManager, DeepSeekAdapter

            details = []

            # 检查适配器类
            adapters = [DeepSeekAdapter]
            for adapter in adapters:
                exists = hasattr(adapter, 'search')
                details.append(f"{adapter.__name__}.search: {'✓' if exists else '✗'}")
                if not exists:
                    raise AssertionError(f"{adapter.__name__}.search 缺失")

            # 当前真实接口：deep_research 是 GPTR 入口，_research_round 属于
            # GPTRResearcherAdapter，不能再把不存在的旧方法当作通过。
            sm_methods = [
                'execute_search_batches', 'multi_search', 'deep_research',
                'reserve_search', 'search_reserved',
            ]
            missing = []
            for m in sm_methods:
                exists = hasattr(SearchManager, m)
                details.append(f"SearchManager.{m}: {'✓' if exists else '✗'}")
                if not exists:
                    missing.append(m)
            if missing:
                raise AssertionError(f"SearchManager 缺少方法: {missing}")

            print_success("SearchManager结构检查通过")
            self.add_result(TestResult(
                name="SearchManager功能",
                category="搜索",
                passed=True,
                message="结构检查通过（非行为验证）",
                duration=time.time() - start,
                details=details
            ))
        except Exception as e:
            print_error(f"SearchManager测试失败: {e}")
            self.add_result(TestResult(
                name="SearchManager功能",
                category="搜索",
                passed=False,
                message=str(e)[:50],
                duration=time.time() - start
            ))

    def test_search_deduplication(self):
        """测试5: 实际执行 engine._deduplicate_materials 并断言保留数。"""
        print_header("测试5: 素材 URL 去重真实行为")
        start = time.time()

        try:
            from engine import FusionResearchBot
            from shared.search.models import SearchResult

            bot = object.__new__(FusionResearchBot)
            bot.all_materials = [
                SearchResult(title="重复A", url="https://same.example/a", content="A"),
                SearchResult(title="重复A-2", url="https://same.example/a", content="A2"),
                SearchResult(title="不同B", url="https://different.example/b", content="B"),
                SearchResult(title="无URL-C", url="", content="C"),
            ]
            sync_calls = []
            bot._sync_memory_materials = lambda: sync_calls.append(len(bot.all_materials))

            assert hasattr(bot, "_deduplicate_materials"), "缺少 _deduplicate_materials"
            bot._deduplicate_materials()
            kept = len(bot.all_materials)
            urls = [m.url for m in bot.all_materials]
            assert kept == 3, f"预期保留3条（含无URL项），实际{kept}"
            assert urls == [
                "https://same.example/a", "https://different.example/b", ""
            ]
            assert sync_calls == [3], f"删除重复后未同步记忆库: {sync_calls}"
            detail = "4 条输入，删除 1 条重复 URL，保留 3 条；记忆库同步 1 次"
            print_success(detail)

            self.add_result(TestResult(
                name="搜索结果去重",
                category="搜索",
                passed=True,
                message="保留 3/4 条，重复 URL 已删除",
                duration=time.time() - start,
                details=[detail],
                kind="behavior",
            ))
        except Exception as e:
            print_error(f"去重测试失败: {e}")
            self.add_result(TestResult(
                name="搜索结果去重",
                category="搜索",
                passed=False,
                message=str(e)[:80],
                duration=time.time() - start,
                kind="behavior",
            ))

    # ==================== 交付测试 ====================

    def test_deliverables_import(self):
        """测试6: 交付物模块导入"""
        print_header("测试6: 交付物模块导入")
        start = time.time()

        try:
            from deliverables import DeliverableCompiler

            methods = [
                'compile_word', 'compile_brief',
                'generate_excel_appendix', 'generate_dashboard',
            ]
            details = []
            missing = []

            for m in methods:
                exists = hasattr(DeliverableCompiler, m)
                details.append(f"DeliverableCompiler.{m}: {'✓' if exists else '✗'}")
                if not exists:
                    missing.append(m)
            if missing:
                raise AssertionError(f"DeliverableCompiler 缺少方法: {missing}")

            print_success("交付物模块导入成功")
            self.add_result(TestResult(
                name="交付物模块导入",
                category="交付",
                passed=True,
                message="模块导入成功（结构检查）",
                duration=time.time() - start,
                details=details
            ))
        except Exception as e:
            print_error(f"交付物导入失败: {e}")
            self.add_result(TestResult(
                name="交付物模块导入",
                category="交付",
                passed=False,
                message=str(e)[:50],
                duration=time.time() - start
            ))

    def test_deliverables_word_generation(self):
        """测试7: 实际调用 compile_word，并用 python-docx 打开临时 DOCX。"""
        print_header("测试7: Word报告真实生成")
        start = time.time()

        try:
            from deliverables import DeliverableCompiler
            from docx import Document
            import shared.md_to_docx as md_to_docx

            class OfflineLLM:
                def chat(self, *args, **kwargs):
                    # 不访问网络；让摘要走本地正文截取降级路径。
                    return ""

            compiler = DeliverableCompiler(
                self.temp_dir,
                {"enable_excel_appendix": False},
                OfflineLLM(),
            )
            chapters = [
                "## 第一章 离线验证\n\n这是用于验证 Word 实际生成的正文段落。"
            ]
            # 强制走 python-docx 降级路径，避免测试依赖宿主机是否安装 pandoc。
            with patch.object(md_to_docx, "is_pandoc_available", return_value=False):
                path = compiler.compile_word(
                    "离线测试报告", chapters, "## 行动建议\n\n- 离线建议",
                    source_appendix="", coverage_notes=[],
                )

            assert path and os.path.isfile(path), f"未生成文件: {path}"
            assert os.path.getsize(path) > 1000, "DOCX 文件过小"
            with zipfile.ZipFile(path) as zf:
                assert zf.testzip() is None, "DOCX ZIP 结构损坏"
            document = Document(path)
            text = "\n".join(p.text for p in document.paragraphs)
            assert "离线测试报告" in text
            assert "离线验证" in text
            assert "行动建议" in text
            detail = f"compile_word 生成 {os.path.getsize(path)} 字节 DOCX；Document 可读且含正文/行动建议"
            print_success(detail)

            self.add_result(TestResult(
                name="Word报告生成",
                category="交付",
                passed=True,
                message="真实 DOCX 生成并可读",
                duration=time.time() - start,
                details=[detail, f"路径: {path}"],
                kind="behavior",
            ))
        except Exception as e:
            print_error(f"Word生成测试失败: {e}")
            self.add_result(TestResult(
                name="Word报告生成",
                category="交付",
                passed=False,
                message=str(e)[:80],
                duration=time.time() - start,
                kind="behavior",
            ))

    # ==================== 记忆测试 ====================

    def test_memory_store(self):
        """测试9: 记忆存储"""
        print_header("测试9: 记忆存储")
        start = time.time()

        try:
            from memory import HybridMemoryStore

            methods = ['add', 'add_fast', 'search', 'get_by_ids', 'remove', 'retain']
            details = []
            missing = []

            for m in methods:
                exists = hasattr(HybridMemoryStore, m)
                details.append(f"HybridMemoryStore.{m}: {'✓' if exists else '✗'}")
                if not exists:
                    missing.append(m)
            if missing:
                raise AssertionError(f"HybridMemoryStore 缺少方法: {missing}")

            print_success("HybridMemoryStore结构检查通过")
            self.add_result(TestResult(
                name="记忆存储",
                category="记忆",
                passed=True,
                message="结构检查通过（非行为验证）",
                duration=time.time() - start,
                details=details
            ))
        except Exception as e:
            print_error(f"记忆存储测试失败: {e}")
            self.add_result(TestResult(
                name="记忆存储",
                category="记忆",
                passed=False,
                message=str(e)[:50],
                duration=time.time() - start
            ))

    # ==================== 深挖测试 ====================

    def test_deep_scraper(self):
        """测试10: 深度抓取"""
        print_header("测试10: 深度抓取")
        start = time.time()

        try:
            from deep_scraper import DeepScraper, Crawl4AIAdapter

            adapters = [Crawl4AIAdapter]
            details = []

            for adapter in adapters:
                exists = hasattr(adapter, 'scrape')
                details.append(f"{adapter.__name__}.scrape: {'✓' if exists else '✗'}")
                if not exists:
                    raise AssertionError(f"{adapter.__name__}.scrape 缺失")

            if hasattr(DeepScraper, 'scrape_url'):
                details.append("DeepScraper.scrape_url: ✓")
            else:
                details.append("DeepScraper.scrape_url: ✗")
                raise AssertionError("DeepScraper.scrape_url 缺失")

            print_success("深度抓取模块检查通过")
            self.add_result(TestResult(
                name="深度抓取",
                category="深挖",
                passed=True,
                message="模块检查通过",
                duration=time.time() - start,
                details=details
            ))
        except Exception as e:
            print_error(f"深度抓取测试失败: {e}")
            self.add_result(TestResult(
                name="深度抓取",
                category="深挖",
                passed=False,
                message=str(e)[:50],
                duration=time.time() - start
            ))

    # ==================== 报告生成 ====================

    def _generate_report_file(self):
        """生成测试报告"""
        print_header("生成测试报告", '-')

        total_time = time.time() - self.start_time
        passed = sum(1 for r in self.results if r.passed and not r.skipped)
        failed = sum(1 for r in self.results if not r.passed)
        skipped = sum(1 for r in self.results if r.skipped)

        report = TestReport(
            timestamp=datetime.now().isoformat(),
            total_tests=len(self.results),
            passed=passed,
            failed=failed,
            duration=total_time,
            results=self.results
        )

        # JSON报告
        json_path = self.base_dir / "test_engine_report.json"
        data = {
            "timestamp": report.timestamp,
            "summary": {
                "total": report.total_tests,
                "passed": report.passed,
                "failed": report.failed,
                "skipped": skipped,
                "behavior": self._kind_summary("behavior"),
                "smoke": self._kind_summary("smoke"),
                "duration": round(report.duration, 2)
            },
            "results": [
                {
                    "name": r.name,
                    "category": r.category,
                    "passed": r.passed,
                    "skipped": r.skipped,
                    "kind": r.kind,
                    "message": r.message,
                    "duration": round(r.duration, 2),
                    "details": r.details
                }
                for r in report.results
            ]
        }

        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        print_success(f"JSON报告: {json_path.name}")
        return json_path

    def _kind_summary(self, kind: str) -> dict:
        rows = [r for r in self.results if r.kind == kind]
        return {
            "passed": sum(1 for r in rows if r.passed and not r.skipped),
            "failed": sum(1 for r in rows if not r.passed),
            "skipped": sum(1 for r in rows if r.skipped),
            "total": len(rows),
        }

    def print_summary(self):
        """打印测试总结；真实行为与结构/冒烟检查分开计数。"""
        print_header("测试总结")

        total_time = time.time() - self.start_time
        passed = sum(1 for r in self.results if r.passed and not r.skipped)
        failed = sum(1 for r in self.results if not r.passed)
        skipped = sum(1 for r in self.results if r.skipped)

        print(f"\n{Colors.CYAN}测试耗时: {total_time:.1f}秒{Colors.RESET}")
        print(f"总计: {len(self.results)}项（passed 不含 skipped）")
        print_success(f"通过: {passed}项；跳过: {skipped}项")
        if failed > 0:
            print_error(f"失败: {failed}项")
        for kind, label in (("behavior", "BEHAVIOR"), ("smoke", "SMOKE")):
            stats = self._kind_summary(kind)
            print(
                f"{label}: {stats['passed']} passed, {stats['failed']} failed, "
                f"{stats['skipped']} skipped (total {stats['total']})"
            )

        # 按类别统计
        print(f"\n{Colors.CYAN}分类统计:{Colors.RESET}")
        categories = {}
        for r in self.results:
            if r.category not in categories:
                categories[r.category] = {"passed": 0, "failed": 0, "skipped": 0}
            if r.skipped:
                categories[r.category]["skipped"] += 1
            elif r.passed:
                categories[r.category]["passed"] += 1
            else:
                categories[r.category]["failed"] += 1

        for cat, stats in categories.items():
            status = f"{Colors.GREEN}✓{Colors.RESET}" if stats["failed"] == 0 else f"{Colors.YELLOW}!{Colors.RESET}"
            skipped_label = f"，skipped {stats['skipped']}" if stats["skipped"] else ""
            print(
                f"  {status} {cat}: {stats['passed']}/{stats['passed']+stats['failed']} 通过"
                f"{skipped_label}"
            )

        print("\n详细结果:")
        for r in self.results:
            if r.skipped:
                status = f"{Colors.YELLOW}⊘{Colors.RESET}"
            else:
                status = f"{Colors.GREEN}✓{Colors.RESET}" if r.passed else f"{Colors.RED}✗{Colors.RESET}"
            duration = f" [{r.duration:.1f}s]" if r.duration > 0.1 else ""
            print(
                f"  {status} [{r.kind}/{r.category}] {r.name}: "
                f"{'SKIPPED - ' if r.skipped else ''}{r.message}{duration}"
            )

        print(f"\n{Colors.BLUE}{'='*70}{Colors.RESET}")
        if failed == 0:
            print(
                f"{Colors.GREEN}🎉 无失败项；behavior passed={self._kind_summary('behavior')['passed']}，"
                f"smoke passed={self._kind_summary('smoke')['passed']}，"
                f"skipped={skipped}。结构 smoke 不计入 behavior。{Colors.RESET}"
            )
        else:
            print(f"{Colors.YELLOW}⚠️ 有{failed}项测试未通过。{Colors.RESET}")
        print(f"{Colors.BLUE}{'='*70}{Colors.RESET}")

        if self.generate_report or failed > 0:
            self._generate_report_file()

        return 0 if failed == 0 else 1

    def run_all(self):
        """运行所有测试"""
        print(f"{Colors.BLUE}{Colors.BOLD}调研工具 - 核心引擎专属测试工具{Colors.RESET}")
        print(f"测试时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"项目路径: {self.base_dir}")
        if self.quick_mode:
            print(f"{Colors.YELLOW}快速模式: 跳过耗时测试{Colors.RESET}")

        self.setup()

        try:
            # 引擎测试
            self.test_engine_import()
            self.test_engine_method_map()
            self.test_engine_mock_run()

            # 搜索测试
            self.test_search_manager()
            self.test_search_deduplication()

            # 交付测试
            self.test_deliverables_import()
            self.test_deliverables_word_generation()

            # 记忆测试
            self.test_memory_store()

            # 深挖测试
            self.test_deep_scraper()

        finally:
            self.teardown()

        return self.print_summary()


def main():
    if sys.platform == 'win32':
        import io
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

    quick_mode = '--quick' in sys.argv or '-q' in sys.argv
    generate_report = '--report' in sys.argv or '-r' in sys.argv

    suite = EngineTestSuite(quick_mode=quick_mode, generate_report=generate_report)
    exit_code = suite.run_all()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
