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
