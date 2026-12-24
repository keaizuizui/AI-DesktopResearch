#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""搜索正文主题一致性守卫的离线回归测试。

覆盖：错配抓取正文（无关论文/导航模板）不覆盖正确摘要、匹配正文正常使用、
GPTR 素材解析错配回退来源摘要、空正文回退摘要、无语义转载查询在预留入口拒绝。
"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for _p in (str(ROOT), str(RESEARCH_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import search as search_module  # noqa: E402
from search import PlaywrightEnhancer, SearchManager  # noqa: E402
from shared.search.models import SearchResult as SharedSearchResult  # noqa: E402

TEA_TITLE = "农夫领跑、康师傅承压，茶饮料“百亿俱乐部”完成排位更替"
TEA_SNIPPET = (
    "根据中泰证券研报数据，截至2025年6月，农夫山泉凭借东方树叶的超高品牌粘性和广泛渠道覆盖，"
    "市占率同比提升至79.36%，与三得利合计占据无糖即饮茶市场87.3%的份额，第二梯队品牌市场份额降至12.7%。"
)
TEA_MATCHED_CONTENT = (
    "农夫领跑、康师傅承压，茶饮料“百亿俱乐部”完成排位更替。"
    "根据中泰证券研报数据，截至2025年6月，农夫山泉凭借东方树叶的超高品牌粘性和广泛渠道覆盖，"
    "市占率同比提升至79.36%，与三得利合计占据无糖即饮茶市场87.3%的份额，第二梯队品牌市场份额降至12.7%。"
    "结语：靠低价和铺货快速抢占市场份额的打法不再奏效。"
)
AI_PAPER_CONTENT = (
    "# 人工智能与人类共同创造的范式演进与实践路径\n"
    "王从余 官平（中国人民公安大学侦查学院）\n"
    "[摘要]随着生成式人工智能在创造领域的广泛应用，AI成为具备一定自主性的共创者，人机共创成为智能时代"
    "创造力研究的前沿热点。不同于一般的AI辅助模式，真正意义上的人机共创模式要求人类在协作过程中从任务"
    "执行者的角色转向“导演”和“守门人”，并且始终保持积极主动的主体意识，充分发挥自身在发散思维、情境判断"
    "和真实性把控等方面不可替代的优势。但当前实践中，由于未充分遵循上述关键边界，创造力的人机协作在释放"
    "个体创造潜能与推动创造力平权的同时，也带来了集体创意同质化风险、人际沟通与协作意愿弱化以及版权归属"
    "争议等挑战。" * 2
)
ENGLISH_PAPER_CONTENT = (
    "Frontiers | The impact of left-behind experience on the mental health and marital satisfaction\n"
    "ORIGINAL RESEARCH article\nFront. Psychol., 27 May 2025\nSec. Psychology for Clinical Settings\n"
    "This study examines how left-behind experience affects mental health and marital satisfaction among "
    "rural migrant workers, using longitudinal survey data and structural equation modeling. " * 3
)
ENGLISH_MATCHED_CONTENT = (
    "Nongfu Spring leads China's sugar-free ready-to-drink tea market. "
    "According to Zhongtai Securities, as of June 2025 Nongfu Spring's market share rose to 79.36%, "
    "and together with Suntory it accounted for 87.3% of the sugar-free RTD tea market, "
    "while second-tier brands fell to 12.7%. " * 3
)
ENGLISH_UNRELATED_PAPER = (
    "Frontiers | The impact of left-behind experience on the mental health and marital satisfaction\n"
    "ORIGINAL RESEARCH article\n"
    "This study examines how left-behind experience affects mental health and marital satisfaction among "
    "rural migrant workers, using longitudinal survey data and structural equation modeling. " * 4
)
NAV_GARBAGE_CONTENT = (
    "关键词： ⇒ 阅读全文 作者： 来源： 编辑： 序号 时间 地区 地区路径 指标 指标数值 指标单位 "
    "趋势 趋势数值 趋势单位 相关文章: 作者的其他文章: 我要评论: 已有 0条评论 AI 可以针对当前文章继续提问 "
    "概念解析 内容扩展 中译英 英译中 复制文本"
)


@pytest.fixture(autouse=True)
def allow_search_queries(monkeypatch):
    """离线放行查询安全治理。"""

    class AllowGuard:
        def govern_search(self, query, agent_id="research"):
            return True, "", {}

    monkeypatch.setattr(search_module, "_SECURITY_AVAILABLE", True)
    monkeypatch.setattr(search_module, "get_security_guard", lambda: AllowGuard())


class _RecordingAdapter:
    name = "recording"

    def __init__(self, text):
        self.text = text
        self.calls = []

    def scrape(self, url):
        self.calls.append(url)
        return self.text


class _FixedSearchAdapter:
    name = "fixed"

    def __init__(self, results):
        self.results = results
        self.calls = []

    def search(self, query, max_results=5):
        self.calls.append((query, max_results))
        return list(self.results)


def _make_manager():
    manager = SearchManager(
        {"enable_search_cache": False, "output_dir": "", "enable_browser_enhance": False},
        SimpleNamespace(available=False),
    )
    manager.parallel_search = False
    return manager


# ─── 1. 主题一致性判定 ────────────────────────────────────────────────

def test_content_matches_topic_rejects_unrelated_and_accepts_matched():
    assert search_module.content_matches_topic(TEA_TITLE, TEA_SNIPPET, TEA_MATCHED_CONTENT) is True
    assert search_module.content_matches_topic(TEA_TITLE, TEA_SNIPPET, AI_PAPER_CONTENT) is False
    assert search_module.content_matches_topic(TEA_TITLE, TEA_SNIPPET, ENGLISH_PAPER_CONTENT) is False
    assert search_module.content_matches_topic(TEA_TITLE, TEA_SNIPPET, NAV_GARBAGE_CONTENT) is False


def test_content_matches_topic_allows_cross_language_english_body_with_shared_facts():
    # 中文标题/摘要 + 英文正文：数字/关键词重叠足够时不应因语言差异被拒
    assert search_module.content_matches_topic(TEA_TITLE, TEA_SNIPPET, ENGLISH_MATCHED_CONTENT) is True


def test_content_matches_topic_rejects_unrelated_english_paper_without_overlap():
    assert search_module.content_matches_topic(TEA_TITLE, TEA_SNIPPET, ENGLISH_UNRELATED_PAPER) is False


def test_url_identity_key_normalizes_host_and_fragment_but_keeps_path_case():
    key = search_module._url_identity_key
    # 不同 path 大小写不合并
    assert key("https://example.com/ReportA") != key("https://example.com/reporta")
    # scheme/host 大小写等价，fragment 去除
    assert key("HTTPS://Example.COM/ReportA#sec-1") == key("https://example.com/ReportA")
    # query 大小写保留，fragment 仍去除
    assert key("https://example.com/ReportA?Id=AbC#frag") == key("https://example.com/ReportA?Id=AbC")
    assert key("https://example.com/ReportA?Id=AbC") != key("https://example.com/ReportA?id=abc")


def test_guard_content_with_snippet_falls_back_to_snippet():
    assert search_module.guard_content_with_snippet(TEA_TITLE, TEA_SNIPPET, AI_PAPER_CONTENT) == TEA_SNIPPET
    assert search_module.guard_content_with_snippet(TEA_TITLE, TEA_SNIPPET, TEA_MATCHED_CONTENT) == TEA_MATCHED_CONTENT
    assert search_module.guard_content_with_snippet(TEA_TITLE, TEA_SNIPPET, "") == TEA_SNIPPET
    assert search_module.guard_content_with_snippet(TEA_TITLE, TEA_SNIPPET, "   ") == TEA_SNIPPET


# ─── 2. 搜索 API 结果映射 ──────────────────────────────────────────────

def test_shared_to_search_result_keeps_matched_content():
    shared = SharedSearchResult(
        title=TEA_TITLE, url="https://example.com/tea", content=TEA_MATCHED_CONTENT,
        snippet=TEA_SNIPPET, source="deepseek", source_type="web",
    )
    mapped = search_module._shared_to_search_result(shared)
    assert mapped.content == TEA_MATCHED_CONTENT
    assert mapped.snippet == TEA_SNIPPET


def test_shared_to_search_result_replaces_mismatched_content_with_snippet():
    shared = SharedSearchResult(
        title=TEA_TITLE, url="https://example.com/tea", content=AI_PAPER_CONTENT,
        snippet=TEA_SNIPPET, source="deepseek", source_type="web",
    )
    mapped = search_module._shared_to_search_result(shared)
    assert mapped.content == TEA_SNIPPET


def test_shared_to_search_result_falls_back_to_snippet_for_empty_content():
    shared = SharedSearchResult(
        title=TEA_TITLE, url="https://example.com/tea", content="",
        snippet=TEA_SNIPPET, source="deepseek", source_type="web",
    )
    mapped = search_module._shared_to_search_result(shared)
    assert mapped.content == TEA_SNIPPET


# ─── 3. 搜索增强抓取覆盖 ──────────────────────────────────────────────

def _search_result_with_short_content():
    return search_module.SearchResult(
        title=TEA_TITLE,
        url="https://m.sohu.com/a/1007389440_122014422",
        content=TEA_SNIPPET,
        snippet=TEA_SNIPPET,
        source="deepseek",
        reliability="high",
    )


def test_search_enhance_does_not_overwrite_content_with_unrelated_paper():
    manager = _make_manager()
    manager.adapters = [_FixedSearchAdapter([_search_result_with_short_content()])]
    manager.enhancer.enabled = True
    manager.enhancer.extract_article = lambda url: AI_PAPER_CONTENT

    results = manager.search("无糖茶市场份额", max_results=3, score_results=False, enhance_top=1)

    assert len(results) == 1
    assert results[0].content == TEA_SNIPPET
    assert results[0].raw_html == ""


def test_search_enhance_uses_matched_scraped_content():
    manager = _make_manager()
    manager.adapters = [_FixedSearchAdapter([_search_result_with_short_content()])]
    manager.enhancer.enabled = True
    manager.enhancer.extract_article = lambda url: TEA_MATCHED_CONTENT

    results = manager.search("无糖茶市场份额", max_results=3, score_results=False, enhance_top=1)

    assert len(results) == 1
    assert results[0].content.startswith("农夫领跑、康师傅承压")
    assert results[0].raw_html == TEA_MATCHED_CONTENT


# ─── 4. PlaywrightEnhancer 抓取返回守卫（引擎深度增强同用） ──────────────

def _make_enhancer(fallback_text):
    enhancer = PlaywrightEnhancer(
        enabled=False,
        cfg={},
        url_resolver=lambda host: ["93.184.216.34"],
    )
    enhancer._fallback = _RecordingAdapter(fallback_text)
    return enhancer


def test_enhancer_discards_scraped_content_mismatching_registered_topic():
    enhancer = _make_enhancer(AI_PAPER_CONTENT)
    url = "https://m.sohu.com/a/1007389440_122014422"
    enhancer.register_topic_context(url, TEA_TITLE, TEA_SNIPPET)

    assert enhancer.extract_article(url) == ""
    assert enhancer._fallback.calls == [url]


def test_enhancer_returns_scraped_content_matching_registered_topic():
    enhancer = _make_enhancer(TEA_MATCHED_CONTENT)
    url = "https://m.sohu.com/a/1007389440_122014422#1"
    enhancer.register_topic_context(url, TEA_TITLE, TEA_SNIPPET)

    assert enhancer.extract_article(url) == TEA_MATCHED_CONTENT


# ─── 5. GPTR 报告素材解析 ─────────────────────────────────────────────

class _FakePlanLLM:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def plan(self, messages, max_tokens=6000, **kwargs):
        self.calls.append({"messages": messages, "max_tokens": max_tokens, **kwargs})
        return self.response


GPTR_REPORT = (
    "研究摘要：2025年无糖茶市场规模存在不同口径。\n\n"
    "Source: https://www.sgpjbg.com/searchtag/27480112.html#1\n"
    "Title: 勤策消费研究：2026年中国茶饮料行业研究报告\n"
    "Content: 勤策宽口径下2025年无糖茶市场规模为1058亿元，茶饮料总盘约2350亿元，"
    "无糖茶占45%，含糖茶705亿元占30%。\n"
)


def _gptr_material(title, content, url="https://www.sgpjbg.com/searchtag/27480112.html#1"):
    return {
        "id": "MAT-001",
        "title": title,
        "url": url,
        "content": content,
        "tags": ["方向1"],
        "source_type": "report",
        "claim_nature": "第三方数据",
    }


def test_parse_research_to_materials_falls_back_to_source_snippet_on_mismatch():
    title = "勤策宽口径2025年无糖茶1058亿元，茶饮料总盘约2350亿元，无糖茶占45%"
    payload = [_gptr_material(title, ENGLISH_PAPER_CONTENT)]
    llm = _FakePlanLLM(json.dumps(payload, ensure_ascii=False))

    mats = search_module.parse_research_to_materials(GPTR_REPORT, llm, "fake-plan-model")

    assert len(mats) == 1
    assert "1058亿元" in mats[0]["content"]
    assert "Frontiers" not in mats[0]["content"]


def test_parse_research_to_materials_falls_back_to_source_snippet_on_empty_content():
    title = "勤策宽口径2025年无糖茶1058亿元，茶饮料总盘约2350亿元，无糖茶占45%"
    payload = [_gptr_material(title, "")]
    llm = _FakePlanLLM(json.dumps(payload, ensure_ascii=False))

    mats = search_module.parse_research_to_materials(GPTR_REPORT, llm, "fake-plan-model")

    assert len(mats) == 1
    assert "1058亿元" in mats[0]["content"]


def test_parse_research_to_materials_keeps_matched_content():
    title = "勤策宽口径2025年无糖茶1058亿元，茶饮料总盘约2350亿元，无糖茶占45%"
    matched = (
        "勤策宽口径下2025年无糖茶市场规模为1058亿元，茶饮料总盘约2350亿元，"
        "无糖茶占45%，含糖茶705亿元占30%。"
    )
    payload = [_gptr_material(title, matched)]
    llm = _FakePlanLLM(json.dumps(payload, ensure_ascii=False))

    mats = search_module.parse_research_to_materials(GPTR_REPORT, llm, "fake-plan-model")

    assert len(mats) == 1
    assert mats[0]["content"] == matched


def test_parse_research_to_materials_does_not_mix_case_different_source_paths():
    report = (
        "Source: https://www.sgpjbg.com/ReportA\n"
        "Title: 报告A\n"
        "Content: ReportA_UNIQUE_FACT 1058亿元。\n\n"
        "Source: https://www.sgpjbg.com/reporta\n"
        "Title: 报告B\n"
        "Content: reporta_UNIQUE_FACT 2350亿元。\n"
    )
    title = "勤策宽口径2025年无糖茶1058亿元，茶饮料总盘约2350亿元，无糖茶占45%"
    payload = [_gptr_material(title, ENGLISH_PAPER_CONTENT, url="https://www.sgpjbg.com/reporta")]
    llm = _FakePlanLLM(json.dumps(payload, ensure_ascii=False))

    mats = search_module.parse_research_to_materials(report, llm, "fake-plan-model")

    assert len(mats) == 1
    assert "reporta_UNIQUE_FACT" in mats[0]["content"]
    assert "ReportA_UNIQUE_FACT" not in mats[0]["content"]


# ─── 6. 无语义转载查询在预留入口拒绝 ────────────────────────────────────

@pytest.mark.parametrize("query", [
    '"searchtag 27331814" 转载 引用 摘要',
    '"a 1007389440_122014422" 转载 引用 摘要',
    '"baogao 958173" 数据 要点',
])
def test_reserve_external_query_rejects_meaningless_repost_query(query):
    manager = _make_manager()

    assert manager.reserve_external_query(query) is False
    assert manager.searched_queries == set()


def test_reserve_external_query_allows_meaningful_repost_query():
    manager = _make_manager()

    assert search_module.is_meaningless_repost_query('"report-title" 转载 引用 摘要') is False
    assert manager.reserve_external_query('"report-title" 转载 引用 摘要') is True


def test_content_matches_topic_rejects_latin_text_with_only_incidental_numbers():
    incidental = (
        "This psychology study in 2025 surveyed 12 participants about marital satisfaction "
        "and mental health using longitudinal structural equation modeling. " * 3
    )
    assert search_module.content_matches_topic(TEA_TITLE, TEA_SNIPPET, incidental) is False


def test_content_matches_topic_rejects_english_paper_with_timestamp_number_coincidence():
    title = "华泰 无糖茶：需求韧性，赛道扩容，格局强化"
    snippet = (
        "# 华泰 | 无糖茶：需求韧性，赛道扩容，格局强化\n"
        "2026-08-03 07:46:13 来源: 新浪财经 北京 举报"
    )
    unrelated = (
        "# Migraine beyond attacks: Insights on the interictal phase\n"
        "Cephalalgia 2026, Vol. 46(11) 1–13\n"
        "© International Headache Society 2026\n"
        "Article reuse guidelines: DOI: 10.1177/03331024261502429"
    )
    # 页面时间戳 07:46:13 中的 46/13 不能作为跨语言主题匹配证据
    assert search_module.content_matches_topic(title, snippet, unrelated) is False


def test_engine_scraped_content_guard_blocks_mismatch_and_allows_match():
    import engine as engine_module

    material = SimpleNamespace(title=TEA_TITLE, snippet=TEA_SNIPPET, content="")
    mismatched = (
        "# 人工智能与人类共同创造的范式演进与实践路径\n"
        "随着生成式人工智能在创造领域的广泛应用，人机共创成为智能时代创造力研究的前沿热点。"
    )
    assert engine_module._scraped_content_is_trusted(material, mismatched) is False
    assert engine_module._scraped_content_is_trusted(material, TEA_MATCHED_CONTENT) is True
