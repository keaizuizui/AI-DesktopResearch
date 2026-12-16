#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""搜索入口查询守卫的离线回归测试（v1.2.3）。

规则边界：
- 提示词/示例/占位符、超长或多段指令在预留预算前拒绝；
- 用户澄清中的口语指令只从查询主体剥离，不改写其他语义；
- 未设置研究年份时不修改任何年份；设置后也只对无依据的近一年
  “规模/增速/份额/排名”查询做锚定，明确预测、最新进展或多年比较不动。
"""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for path in (str(ROOT), str(RESEARCH_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import search as search_module
from config import SearchResult, normalize_query
from search import SearchManager


PROMPT_SAMPLES = [
    "2026年建立待删除项清单(原文片段—类型—处理动作)逐条标注",
    '2026年检索该主题的示范项目/试点名单与验收报告查询式:"<主题词>..."',
    "请根据以下调研要求生成搜索JSON，只输出查询数组，不要解释：\n"
    "1. 检索新能源汽车市场规模\n2. 输出格式为query字段",
    "检索中国茶饮市场规模，此处填写行业名称，TODO",
]

ORAL_QUERY = "无糖茶饮料全国口径区域仅时简要比较市场规模2026"
CLEANED_ORAL_QUERY = "无糖茶饮料市场规模2026"

# 来自 nogptr_20261216 的结构化澄清任务（仅保留本缺陷相关问答）。
CLARIFIED_TASK = """分析 2025 年中国无糖茶饮料市场规模、增速与主要品牌竞争格局

【澄清问题自动回答】
Q: 这份报告服务什么决策场景（投资立项、品牌方产品与渠道规划、经销商选品），读者是谁？希望以客观事实汇总为主，还是包含判断性结论与策略建议？
A: 内部市场研究与竞品对标；全国口径，区域仅在有公开数据时简要比较，不单独拆章。 (来源: user_baseline_fixture, 置信度: high)
Q: 2025年数据你希望以已实现的估算/监测值呈现，还是以趋势预测值呈现？是否需要回溯2019—2024历史规模并延伸2026—2028预测？
A: 以事实和数据梳理为主，可写公开信息支持的策略含义，不做具体投资或进入决策建议。 (来源: user_baseline_fixture, 置信度: high)
"""
POLLUTED_BATCH_QUERY = (
    "无糖茶饮料 澄清问题自动回答 服务什么决策场景 投资立项 "
    "经销商 渠道 市场规模 2026"
)
CLEANED_BATCH_QUERY = "无糖茶饮料 经销商 渠道 市场规模 2025"
GENERATED_CLARIFY_ARTIFACT = "2025年 无糖茶自动回答工具决策场景落地"


class Budget:
    def __init__(self, remaining=5):
        self.remaining = remaining
        self.spent = 0

    def reserve_budget(self, amount=1):
        if amount <= 0 or amount > self.remaining:
            return 0
        self.remaining -= amount
        self.spent += amount
        return amount


class RecordingAdapter:
    name = "recording"

    def __init__(self, results=False):
        self.results = results
        self.calls = []

    def search(self, query, max_results=5):
        self.calls.append(query)
        if not self.results:
            return []
        return [SearchResult(
            title=f"结果 {query}",
            url=f"https://example.com/search/{len(self.calls)}",
            content=f"{query} 的离线正文",
        )]


@pytest.fixture(autouse=True)
def allow_search_queries(monkeypatch):
    class AllowGuard:
        def govern_search(self, query, agent_id="research"):
            return True, "", {}

    monkeypatch.setattr(search_module, "_SECURITY_AVAILABLE", True)
    monkeypatch.setattr(search_module, "get_security_guard", lambda: AllowGuard())


def make_manager(monkeypatch, budget=None, results=False, cache=False):
    manager = SearchManager(
        {
            "enable_search_cache": cache,
            "output_dir": "",
            "enable_browser_enhance": False,
        },
        SimpleNamespace(available=False),
        budget=budget,
    )
    adapter = RecordingAdapter(results=results)
    manager.adapters = [adapter]
    manager.parallel_search = False
    return manager, adapter


def guard(query, **kwargs):
    return search_module.sanitize_search_query(query, **kwargs)


@pytest.mark.parametrize("query", PROMPT_SAMPLES)
def test_prompt_leaks_placeholders_and_multipart_instructions_are_rejected(query):
    result = guard(query)

    assert result.valid is False
    assert result.reason


def test_long_normal_chinese_query_is_preserved():
    query = (
        "2025年中国无糖茶饮料行业市场规模、增长驱动、渠道结构、"
        "主要品牌份额、区域价格带、消费者偏好、供应链成本与监管政策研究"
    )

    result = guard(query)

    assert result.valid is True
    assert result.query == query


def test_overlong_instruction_is_rejected_before_search():
    result = guard("请检索新能源汽车市场规模并逐条解释" + "要求" * 300)

    assert result.valid is False
    assert result.reason == "too_long"


def test_oral_answer_fragments_are_stripped_from_query_subject():
    result = guard(ORAL_QUERY)

    assert result.valid is True
    assert result.query == CLEANED_ORAL_QUERY
    for fragment in ("全国口径", "区域仅时", "简要比较", "不单独拆章"):
        assert fragment not in result.query


def test_other_chapter_instruction_fragments_are_stripped():
    query = "无糖茶饮料市场规模2025 不单独拆章，无需单独拆分章节"

    result = guard(query)

    assert result.valid is True
    assert "拆章" not in result.query
    assert "拆分章节" not in result.query
    assert "无糖茶饮料市场规模2025" in result.query


def test_clarification_question_echo_is_removed_from_final_query():
    result = guard(POLLUTED_BATCH_QUERY, target_year=2025, current_year=2026)

    assert result.valid is True
    assert result.query == CLEANED_BATCH_QUERY
    for noise in ("澄清", "自动回答", "服务什么决策场景", "投资立项"):
        assert noise not in result.query
    for topic in ("无糖茶饮料", "经销商", "渠道", "市场规模", "2025"):
        assert topic in result.query


def test_clarification_derived_tool_phrase_is_removed_using_task_context(monkeypatch):
    manager, _ = make_manager(monkeypatch)
    manager.set_research_context(CLARIFIED_TASK)

    result = manager.sanitize_query(GENERATED_CLARIFY_ARTIFACT)

    assert result.valid is True
    assert result.query == "2025年 无糖茶决策场景落地"


def test_connected_clarification_rule_does_not_remove_later_investment_query(monkeypatch):
    manager, _ = make_manager(monkeypatch)
    manager.set_research_context(CLARIFIED_TASK)
    query = "2025年 无糖茶 投资立项 财务模型与回报周期"

    result = manager.sanitize_query(query)

    assert result.valid is True
    assert result.query == query


def test_automatic_answer_tool_remains_legal_when_present_in_original_task(monkeypatch):
    manager, _ = make_manager(monkeypatch)
    task = (
        "分析2025年企业客服自动回答工具决策场景与落地效果\n\n"
        "【用户补充信息】\n优先看智能客服与知识库问答。"
    )
    manager.set_research_context(task)
    query = "2025年 企业客服自动回答工具决策场景落地"

    result = manager.sanitize_query(query)

    assert result.valid is True
    assert result.query == query


def test_automatic_answer_tool_added_by_user_supplement_is_not_clarify_noise(monkeypatch):
    manager, _ = make_manager(monkeypatch)
    task = (
        "分析2025年中国无糖茶饮料市场规模与竞争格局\n\n"
        "【用户补充信息】\n额外研究企业自动回答工具的决策场景。"
    )
    manager.set_research_context(task)
    query = "2025年 企业自动回答工具决策场景"

    result = manager.sanitize_query(query)

    assert result.valid is True
    assert result.query == query


@pytest.mark.parametrize("query", [
    "2025年 无糖茶 投资立项 财务模型与回报周期",
    "2025年 企业级调研工具 决策场景落地",
])
def test_legitimate_investment_and_decision_topics_are_preserved(query):
    result = guard(query, target_year=2025, current_year=2026)

    assert result.valid is True
    assert result.query == query


def test_without_research_context_years_are_not_changed():
    query = "2026年无糖茶饮料市场规模"

    result = guard(query)

    assert result.valid is True
    assert result.query == query
    assert result.changed is False


def test_set_research_context_extracts_core_year_and_exposes_alias(monkeypatch):
    manager, _ = make_manager(monkeypatch)
    task = "题目要求分析2025年无糖茶饮料行业，2026年进展可作为补充"

    year = manager.set_research_context(task)

    assert year == 2025
    assert manager.target_year == 2025
    assert manager.research_year == 2025


def test_year_anchor_only_corrects_unsupported_near_year_metric_query():
    corrected = guard(
        "2026年无糖茶饮料市场规模",
        target_year=2025,
        current_year=2026,
    )
    assert corrected.valid is True
    assert corrected.query == "2025年无糖茶饮料市场规模"
    assert corrected.reason == "year_anchored"

    latest = guard(
        "2026年无糖茶饮料市场规模最新数据",
        target_year=2025,
        current_year=2026,
    )
    assert latest.query == "2026年无糖茶饮料市场规模最新数据"

    comparison = guard(
        "2025年与2026年无糖茶饮料市场规模对比",
        target_year=2025,
        current_year=2026,
    )
    assert comparison.query == "2025年与2026年无糖茶饮料市场规模对比"

    forecast = guard(
        "2030年无糖茶饮料市场规模预测",
        target_year=2025,
        current_year=2026,
    )
    assert forecast.query == "2030年无糖茶饮料市场规模预测"

    policy = guard(
        "2026年无糖茶饮料监管政策",
        target_year=2025,
        current_year=2026,
    )
    assert policy.query == "2026年无糖茶饮料监管政策"


def test_no_year_metric_query_is_anchored_before_reservation_and_dispatch(monkeypatch):
    class FakeDateTime:
        @classmethod
        def now(cls):
            return SimpleNamespace(year=2026)

    monkeypatch.setattr(search_module, "datetime", FakeDateTime)
    budget = Budget()
    manager, adapter = make_manager(monkeypatch, budget=budget)
    manager.set_research_context(target_year=2025)

    manager.search("无糖茶饮料市场规模", score_results=False)

    assert adapter.calls == ["2025年 无糖茶饮料市场规模"]
    assert normalize_query(adapter.calls[0]) in manager.searched_queries
    assert budget.spent == 1


def test_inferred_task_year_does_not_rewrite_other_years_explicit_in_task(monkeypatch):
    manager, _ = make_manager(monkeypatch)
    manager.set_research_context(
        "题目要求分析2025年无糖茶饮料行业，2026年进展可作为补充"
    )

    result = manager.sanitize_query("2026年无糖茶饮料市场规模")

    assert result.query == "2026年无糖茶饮料市场规模"


def test_clarification_question_years_are_not_task_year_evidence(monkeypatch):
    manager, _ = make_manager(monkeypatch)

    year = manager.set_research_context(CLARIFIED_TASK)
    result = manager.sanitize_query(POLLUTED_BATCH_QUERY)

    assert year == 2025
    assert manager._allowed_query_years == {2025}
    assert result.query == CLEANED_BATCH_QUERY


def test_research_year_property_alias_drives_sanitizer(monkeypatch):
    manager, _ = make_manager(monkeypatch)

    manager.research_year = 2025
    result = manager.sanitize_query("2026年无糖茶饮料市场规模")

    assert manager.target_year == 2025
    assert result.query == "2025年无糖茶饮料市场规模"


def test_year_drift_can_be_rejected_instead_of_corrected():
    result = guard(
        "2026年无糖茶饮料市场份额排名",
        target_year=2025,
        current_year=2026,
        year_drift_action="reject",
    )

    assert result.valid is False
    assert result.reason == "year_drift"


def test_reserve_rejects_invalid_query_without_budget_or_identity_side_effects(monkeypatch):
    budget = Budget()
    manager, adapter = make_manager(monkeypatch, budget=budget)

    assert manager.reserve_external_query(PROMPT_SAMPLES[0]) is False
    assert manager.search(PROMPT_SAMPLES[1]) == []

    assert budget.spent == 0
    assert adapter.calls == []
    assert manager.searched_queries == set()
    assert manager._pending_reservations == set()


def test_search_cache_and_dedup_use_cleaned_query(monkeypatch):
    budget = Budget()
    manager, adapter = make_manager(monkeypatch, budget=budget, results=True, cache=True)
    second_variant = CLEANED_ORAL_QUERY + " 不单独拆章"

    first = manager.search(ORAL_QUERY)
    second = manager.search(second_variant)

    assert len(first) == 1
    assert len(second) == 1, "清理后应命中同一缓存，而不是被当成新查询或重复查询丢弃"
    assert adapter.calls == [CLEANED_ORAL_QUERY]
    assert budget.spent == 1
    assert normalize_query(CLEANED_ORAL_QUERY) in manager.searched_queries


def test_reserved_execution_receives_cleaned_query(monkeypatch):
    budget = Budget()
    manager, adapter = make_manager(monkeypatch, budget=budget)

    assert manager.reserve_external_query(ORAL_QUERY) is True
    assert manager.search_reserved(ORAL_QUERY, max_results=3) == []

    assert adapter.calls == [CLEANED_ORAL_QUERY]
    assert budget.spent == 1


def test_real_clarification_pollution_never_reaches_adapter(monkeypatch):
    budget = Budget(remaining=3)
    manager, adapter = make_manager(monkeypatch, budget=budget)
    manager.set_research_context(CLARIFIED_TASK)

    manager.search(POLLUTED_BATCH_QUERY, score_results=False)
    assert manager.reserve_external_query(GENERATED_CLARIFY_ARTIFACT) is True
    assert manager.search_reserved(GENERATED_CLARIFY_ARTIFACT, max_results=3) == []

    assert adapter.calls == [
        CLEANED_BATCH_QUERY,
        "2025年 无糖茶决策场景落地",
    ]
    for sent in adapter.calls:
        for noise in ("澄清", "自动回答", "服务什么决策场景", "投资立项"):
            assert noise not in sent
    assert budget.spent == 2


def test_should_skip_and_mark_searched_use_cleaned_identity(monkeypatch):
    manager, _ = make_manager(monkeypatch)

    manager.mark_searched(ORAL_QUERY)

    assert manager.should_skip(CLEANED_ORAL_QUERY) is True
    assert manager.should_skip(CLEANED_ORAL_QUERY + " 不单独拆章") is True
    assert normalize_query(CLEANED_ORAL_QUERY) in manager.searched_queries


def test_gptr_enriched_query_strips_time_anchor_before_multiline_guard():
    refined = "分析2025年中国无糖茶市场规模\n【时间锚定：2026年12月16日】"
    query = search_module._build_enriched_query(refined, "### 【建议调研方向】\n方向一：市场规模")

    assert "时间锚定" not in query
    assert "\n" not in query
    result = guard(query)
    assert result.valid is True, result.reason


def test_query_construction_excludes_structured_clarification_questions():
    plan = "### 【建议调研方向】\n方向一：总量与渠道结构\n"
    enriched = search_module._build_enriched_query(CLARIFIED_TASK, plan)
    parallel = search_module._build_parallel_queries(CLARIFIED_TASK, plan, 1)[0]

    for query in (enriched, parallel):
        assert "无糖茶饮料市场规模" in query.replace(" ", "")
        assert "澄清" not in query
        assert "服务什么决策场景" not in query
        assert "投资立项" not in query


def test_refined_query_prompt_uses_clean_original_query(monkeypatch):
    class QueryLLM:
        available = True

        def __init__(self):
            self.prompts = []

        def fast(self, messages, **kwargs):
            self.prompts.append(messages[-1]["content"])
            return '[{"query":"无糖茶 渠道动销 2025"}]'

    manager, _ = make_manager(monkeypatch)
    manager.set_research_context(CLARIFIED_TASK)
    llm = QueryLLM()
    manager.llm = llm
    result = SearchResult(
        title="离线结果",
        url="https://example.com/result",
        content="无糖茶渠道动销正文",
    )

    queries = manager._generate_refined_queries(POLLUTED_BATCH_QUERY, [result], 2)

    assert len(llm.prompts) == 1
    assert "澄清问题自动回答" not in llm.prompts[0]
    assert "服务什么决策场景" not in llm.prompts[0]
    assert "投资立项" not in llm.prompts[0]
    assert CLEANED_BATCH_QUERY in llm.prompts[0]
    assert queries == ["无糖茶 渠道动销 2025"]


def test_non_metric_query_has_same_year_identity_in_search_and_reserve(monkeypatch):
    manager, _ = make_manager(monkeypatch)
    manager.set_research_context(target_year=2025)

    sanitized = manager.sanitize_query("竞争格局")

    assert sanitized.query == "2025年 竞争格局"
    assert manager.should_skip("竞争格局") is False
    manager.mark_searched("竞争格局")
    assert manager.should_skip("2025年 竞争格局") is True


def test_cache_identity_includes_final_research_year(monkeypatch, tmp_path):
    budget = Budget(remaining=10)
    manager, adapter = make_manager(monkeypatch, budget=budget, results=True, cache=True)
    manager.cfg["output_dir"] = str(tmp_path)
    from shared.search.cache import SearchCache
    manager.cache = SearchCache(
        enabled=True, ttl_days=7, max_items=1000,
        cache_dir=str(tmp_path / ".cache"),
    )
    manager.set_research_context(target_year=2025)
    manager.search("无糖茶饮料市场规模", score_results=False)
    manager.set_research_context(target_year=2024)
    manager.search("无糖茶饮料市场规模", score_results=False)

    assert len(adapter.calls) == 2
    assert any("2025" in q for q in adapter.calls)
    assert any("2024" in q for q in adapter.calls)


def test_gptr_rejects_prompt_query_before_http_submit():
    class FakeClient:
        def __init__(self):
            self.calls = []

        async def submit(self, query, **kwargs):
            self.calls.append(query)
            return "不应发生"

    adapter = search_module.GPTRResearcherAdapter(
        {}, SimpleNamespace(available=False)
    )
    client = FakeClient()
    adapter._get_gptr_client = lambda: client
    adapter._gptr_request_config = lambda: {}

    with pytest.raises(ValueError, match="query_guard"):
        asyncio.run(adapter._research_round(PROMPT_SAMPLES[1]))

    assert client.calls == []
