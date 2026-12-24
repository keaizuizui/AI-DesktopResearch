#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DeepScraper 浏览器补抓与候选排序离线测试。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for path in (str(ROOT), str(RESEARCH_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

from config import SearchResult  # noqa: E402
import deep_scraper as deep_scraper_module  # noqa: E402
from deep_scraper import DeepScraper  # noqa: E402


class _NoneAdapter:
    name = "none"

    def scrape(self, url):
        return None


def _allow_network(monkeypatch):
    monkeypatch.setattr(
        "shared.agent_security.check_fetch_url",
        lambda url, **kwargs: (True, ""),
    )
    monkeypatch.setattr("shared.robots_checker.can_fetch", lambda url: True)


def test_deep_scraper_uses_browser_fallback_after_primary_failure(monkeypatch):
    _allow_network(monkeypatch)
    calls = []

    def browser_fallback(url):
        calls.append(url)
        return "浏览器补抓正文" * 80

    scraper = DeepScraper(
        {"enable_search_fallback": False},
        browser_fallback=browser_fallback,
    )
    scraper._primary = _NoneAdapter()
    scraper._fallback = None

    text = scraper.scrape_url("https://example.com/article")

    assert text == "浏览器补抓正文" * 80
    assert calls == ["https://example.com/article"]


def test_deep_scraper_does_not_call_browser_fallback_when_robots_blocked(monkeypatch):
    monkeypatch.setattr(
        "shared.agent_security.check_fetch_url",
        lambda url, **kwargs: (True, ""),
    )
    monkeypatch.setattr("shared.robots_checker.can_fetch", lambda url: False)
    calls = []
    scraper = DeepScraper(
        {"enable_search_fallback": False},
        browser_fallback=lambda url: calls.append(url) or "正文" * 200,
    )
    scraper._primary = _NoneAdapter()
    scraper._fallback = None

    assert scraper.scrape_url("https://example.com/blocked") is None
    assert calls == []


def test_deep_scraper_browser_fallback_exception_does_not_raise(monkeypatch):
    _allow_network(monkeypatch)

    def browser_fallback(url):
        raise RuntimeError("browser down")

    scraper = DeepScraper(
        {"enable_search_fallback": False},
        browser_fallback=browser_fallback,
    )
    scraper._primary = _NoneAdapter()
    scraper._fallback = None

    assert scraper.scrape_url("https://example.com/error") is None


def test_deep_scraper_candidate_sort_prefers_longer_content_on_tie():
    scraper = DeepScraper({
        "enable_search_fallback": False,
        "deep_scrape_selection_strategy": "llm_score",
    })
    items = [
        SearchResult(title="短", url="https://example.com/short", content="短", llm_score=5.0),
        SearchResult(title="长", url="https://example.com/long", content="长正文" * 100, llm_score=5.0),
    ]
    captured = []

    def fake_scrape(url):
        captured.append(url)
        return None

    scraper.scrape_url = fake_scrape
    scraper.scrape_batch(items, top_n=1)

    assert captured == ["https://example.com/long"]


def test_deep_scraper_need_full_prefers_short_content_over_long_high_score():
    scraper = DeepScraper({"enable_search_fallback": False})
    items = [
        SearchResult(title="长", url="https://example.com/long", content="长正文" * 800, llm_score=9.0),
        SearchResult(title="短", url="https://example.com/short", content="短摘要", llm_score=5.0, source="gptr"),
    ]
    captured = []

    def fake_scrape(url):
        captured.append(url)
        return None

    scraper.scrape_url = fake_scrape
    scraper.scrape_batch(items, top_n=1)

    assert captured == ["https://example.com/short"]
    assert scraper.last_selection_strategy == "need_full_gptr"


def test_deep_scraper_llm_score_strategy_keeps_old_behavior():
    scraper = DeepScraper({
        "enable_search_fallback": False,
        "deep_scrape_selection_strategy": "llm_score",
    })
    items = [
        SearchResult(title="长", url="https://example.com/long", content="长正文" * 800, llm_score=9.0),
        SearchResult(title="短", url="https://example.com/short", content="短摘要", llm_score=5.0, source="gptr"),
    ]
    captured = []

    def fake_scrape(url):
        captured.append(url)
        return None

    scraper.scrape_url = fake_scrape
    scraper.scrape_batch(items, top_n=1)

    assert captured == ["https://example.com/long"]


def test_deep_scraper_storm_rerank_boosts_matching_short_candidate():
    scraper = DeepScraper({
        "enable_search_fallback": False,
        "deep_scrape_selection_strategy": "storm_rerank",
    })
    items = [
        SearchResult(title="无关短摘要", url="https://example.com/a", content="其他内容", llm_score=9.0),
        SearchResult(title="口径冲突证据", url="https://example.com/b",
                     content="无糖茶 368.47亿元 31.49% 口径 负增长", llm_score=5.0, source="gptr"),
    ]
    captured = []

    def fake_scrape(url):
        captured.append(url)
        return None

    scraper.scrape_url = fake_scrape
    scraper.scrape_batch(items, top_n=1, rerank_terms=["368.47亿元 口径 负增长"])

    assert captured == ["https://example.com/b"]


def test_deep_scraper_dedupes_fragment_urls_and_fills_all_duplicates():
    scraper = DeepScraper({"enable_search_fallback": False})
    items = [
        SearchResult(title="短1", url="https://example.com/a#1", content="短摘要", llm_score=1.0),
        SearchResult(title="短2", url="https://example.com/a#gptr-6", content="短摘要2", llm_score=1.0, source="gptr"),
        SearchResult(title="另一页", url="https://example.com/b#1", content="其他", llm_score=1.0),
    ]
    captured = []

    def fake_scrape(url):
        captured.append(url)
        return "抓到的正文" * 300

    scraper.scrape_url = fake_scrape
    scraper.scrape_batch(items, top_n=2)

    # 同 canonical URL 只抓一次，且两个 fragment 重复条目都写回 full_content。
    assert captured.count("https://example.com/a") == 1
    assert len(captured) == 2
    assert getattr(items[0], "full_content", None)
    assert getattr(items[1], "full_content", None)


def test_deep_scraper_precheck_rejected_candidates_do_not_consume_top_n():
    scraper = DeepScraper({"enable_search_fallback": False})
    items = [
        SearchResult(title="a", url="https://example.com/a", content="短", llm_score=9.0),
        SearchResult(title="b", url="https://example.com/b", content="短", llm_score=8.0),
        SearchResult(title="c", url="https://example.com/c", content="短", llm_score=7.0),
        SearchResult(title="d", url="https://example.com/d", content="短", llm_score=6.0),
    ]
    captured = []

    def fake_scrape(url):
        captured.append(url)
        return None

    scraper.scrape_url = fake_scrape
    scraper.scrape_batch(
        items, top_n=2,
        url_precheck=lambda url: url not in ("https://example.com/a", "https://example.com/d"),
    )

    # a 被预检拒绝后不占名额，顺延取 b、c；d 被拒绝不会被选入。
    assert sorted(captured) == ["https://example.com/b", "https://example.com/c"]


def test_deep_scraper_precheck_exception_conservatively_skips_by_default():
    scraper = DeepScraper({"enable_search_fallback": False})
    items = [
        SearchResult(title="a", url="https://example.com/a", content="短", llm_score=9.0),
        SearchResult(title="b", url="https://example.com/b", content="短", llm_score=8.0),
    ]
    captured = []

    def fake_scrape(url):
        captured.append(url)
        return None

    def precheck(url):
        if url == "https://example.com/a":
            raise RuntimeError("precheck boom")
        return True

    scraper.scrape_url = fake_scrape
    scraper.scrape_batch(items, top_n=1, url_precheck=precheck)

    assert captured == ["https://example.com/b"]


def test_deep_scraper_precheck_exception_fail_open_when_configured():
    scraper = DeepScraper({
        "enable_search_fallback": False,
        "deep_scrape_precheck_fail_open": True,
    })
    items = [
        SearchResult(title="a", url="https://example.com/a", content="短", llm_score=9.0),
        SearchResult(title="b", url="https://example.com/b", content="短", llm_score=8.0),
    ]
    captured = []

    def fake_scrape(url):
        captured.append(url)
        return None

    def precheck(url):
        if url == "https://example.com/a":
            raise RuntimeError("precheck boom")
        return True

    scraper.scrape_url = fake_scrape
    scraper.scrape_batch(items, top_n=1, url_precheck=precheck)

    assert captured == ["https://example.com/a"]


def test_deep_scraper_precheck_runs_on_canonical_url_after_fragment_dedup():
    scraper = DeepScraper({"enable_search_fallback": False})
    items = [
        SearchResult(title="a1", url="https://example.com/a#1", content="短", llm_score=9.0),
        SearchResult(title="a2", url="https://example.com/a#gptr-6", content="短2", llm_score=8.0, source="gptr"),
        SearchResult(title="b", url="https://example.com/b#x", content="短", llm_score=5.0),
    ]
    captured = []
    precheck_calls = []

    def fake_scrape(url):
        captured.append(url)
        return "正文" * 300

    def precheck(url):
        precheck_calls.append(url)
        return url != "https://example.com/a"

    scraper.scrape_url = fake_scrape
    scraper.scrape_batch(items, top_n=1, url_precheck=precheck)

    # 预检只按 canonical URL 调用一次，fragment 重复不会多次预检。
    assert precheck_calls == ["https://example.com/a", "https://example.com/b"]
    assert captured == ["https://example.com/b"]
    assert getattr(items[0], "full_content", None) is None
    assert getattr(items[1], "full_content", None) is None


def test_deep_scrape_results_forwards_url_precheck(monkeypatch):
    captured = {}

    class _Recorder:
        def __init__(self, cfg, **kwargs):
            captured["kwargs"] = kwargs

        def scrape_batch(self, results, rerank_terms=None):
            return results

    monkeypatch.setattr(deep_scraper_module, "DeepScraper", _Recorder)
    precheck = lambda url: True
    deep_scraper_module.deep_scrape_results([], {}, url_precheck=precheck)

    assert captured["kwargs"]["url_precheck"] is precheck
