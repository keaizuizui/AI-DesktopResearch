#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第四轮搜索身份、缓存、回调、抓取 SSRF 与 GPTR 清理回归测试。

全部外部交互均由内存 fake/resolver/opener/session 承担；autouse fixture
禁止真实 DNS、HTTP 与 socket 连接。
"""

import asyncio
import json
import socket
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import requests

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
GPTR_DIR = ROOT / "third_party" / "gpt_researcher"
for path in (str(ROOT), str(RESEARCH_DIR), str(GPTR_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import config as tool_config
import search as search_module
import shared.agent_security as agent_security
import shared.robots_checker as robots_checker
from shared.search.cache import SearchCache
from search import SearchManager
from gpt_researcher.scraper.beautiful_soup.beautiful_soup import BeautifulSoupScraper


PUBLIC_DNS = lambda host: ["93.184.216.34"]


@pytest.fixture(autouse=True)
def prohibit_real_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("测试不得进行真实 DNS/HTTP/socket 网络访问")

    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    monkeypatch.setattr(requests.sessions.Session, "request", forbidden)
    robots_checker.clear_cache()
    yield
    robots_checker.clear_cache()


# ─── 1. 查询身份：符号、小数与非中文文字 ─────────────────────────────

@pytest.mark.parametrize("left,right", [
    ("营收同比+5%", "营收同比-5%"),
    ("1.5亿元", "15亿元"),
    ("トヨタ2026", "ホンダ2026"),
    ("营收占比5%", "营收占比5元"),
    ("$100", "¥100"),
    ("C# 2026", "C 2026"),
    ("R&D投入", "RD投入"),
])
def test_query_normalization_preserves_semantic_characters(left, right):
    cache = SearchCache(enabled=True, cache_dir=None)

    left_key = tool_config.normalize_query(left)
    right_key = tool_config.normalize_query(right)

    assert left_key != right_key, (left, right, left_key)
    assert cache._normalize(left) == left_key
    assert cache._normalize(right) == right_key


def test_query_normalization_keeps_formatting_equivalence_and_raw_fallback():
    assert tool_config.normalize_query("营收，同比 +5%！") == \
        tool_config.normalize_query("营收同比+5%")
    assert tool_config.normalize_query("トヨタ ２０２６") == \
        tool_config.normalize_query("トヨタ2026")

    for query in ("!!!", "???", ""):
        config_key = tool_config.normalize_query(query)
        cache_key = SearchCache()._normalize(query)
        assert config_key
        assert config_key == cache_key
    assert tool_config.normalize_query("!!!") != tool_config.normalize_query("???")


# ─── 2. 磁盘缓存不得信任旧 normalized_query ──────────────────────────

def _write_cache_entry(cache_dir, *, query, normalized_query, version_marker=False):
    now = datetime.now().isoformat()
    entry = {
        "query": query,
        "normalized_query": normalized_query,
        "results": [{"url": "https://example.com/old", "title": "旧结果"}],
        "cached_at": now,
        "hit_count": 0,
    }
    data = {"saved_at": now, "entries": [entry]}
    if version_marker:
        data["key_version"] = 1
    (cache_dir / "search_cache.json").write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8"
    )


def test_v1_disk_cache_cannot_use_stale_normalized_query(tmp_path):
    # 模拟旧实现/旧数据：query 是“预测”，但历史 normalized_query 被错误写成
    # “2024市场”。加载时若直接信任该字段，就会错误命中另一条查询。
    _write_cache_entry(
        tmp_path,
        query="2024市场预测",
        normalized_query="2024市场",
    )

    cache = SearchCache(cache_dir=str(tmp_path))

    assert cache.get("2024市场") is None
    assert cache.get("2024市场预测") is None


def test_versioned_disk_cache_round_trips_and_still_isolates_queries(tmp_path):
    first = SearchCache(cache_dir=str(tmp_path))
    first.set("2024市场预测", [{"url": "https://example.com/forecast"}])

    reloaded = SearchCache(cache_dir=str(tmp_path))

    assert reloaded.get("2024市场预测") == [
        {"url": "https://example.com/forecast"}
    ]
    assert reloaded.get("2024市场") is None


# ─── 3. 成本回调 fail-safe，且正常只报告一次 ─────────────────────────

class Budget:
    def __init__(self):
        self.spent = 0

    def reserve_budget(self, amount=1):
        self.spent += amount
        return amount


class RecordingAdapter:
    def __init__(self):
        self.calls = []

    def search(self, query, max_results=5):
        self.calls.append((query, max_results))
        return []


def make_manager(monkeypatch, budget=None, cost_callback=None):
    class AllowGuard:
        def govern_search(self, query, agent_id="research"):
            return True, "", {}

    monkeypatch.setattr(search_module, "_SECURITY_AVAILABLE", True)
    monkeypatch.setattr(search_module, "get_security_guard", lambda: AllowGuard())
    manager = SearchManager(
        {
            "enable_search_cache": False,
            "output_dir": "",
            "enable_browser_enhance": False,
        },
        SimpleNamespace(available=False),
        budget=budget,
        cost_callback=cost_callback,
    )
    manager.parallel_search = False
    return manager


def test_search_survives_any_cost_callback_exception_and_still_calls_adapter(monkeypatch):
    budget = Budget()
    calls = []

    def broken_callback(amount):
        calls.append(amount)
        raise RuntimeError("offline cost tracker unavailable")

    manager = make_manager(monkeypatch, budget, broken_callback)
    adapter = RecordingAdapter()
    manager.adapters = [adapter]

    assert manager.search("成本回调异常查询 2026") == []
    assert len(adapter.calls) == 1
    assert calls == [1]
    assert manager._search_count == 1
    assert budget.spent == 1


def test_search_reserved_survives_callback_exception_without_losing_request(monkeypatch):
    budget = Budget()
    calls = []

    def broken_callback(amount):
        calls.append(amount)
        raise RuntimeError("broken reserved cost callback")

    manager = make_manager(monkeypatch, budget, broken_callback)
    adapter = RecordingAdapter()
    manager.adapters = [adapter]
    query = "预留搜索回调异常 2026"

    assert manager.reserve_external_query(query) is True
    assert manager.search_reserved(query) == []
    assert adapter.calls == [(query, 3)]
    assert calls == [1]
    assert budget.spent == 1

    # 已消费的预留令牌不得重复执行或重复报告成本。
    assert manager.search_reserved(query) == []
    assert len(adapter.calls) == 1
    assert calls == [1]


def test_normal_search_and_reserved_execution_report_exactly_once(monkeypatch):
    calls = []
    manager = make_manager(monkeypatch, Budget(), calls.append)
    adapter = RecordingAdapter()
    manager.adapters = [adapter]

    manager.search("正常计费查询 2026")
    query = "独立预留查询 2026"
    assert manager.reserve_external_query(query) is True
    manager.search_reserved(query)

    assert calls == [1, 1]
    assert manager._search_count == 2


# ─── 4. GPTR BeautifulSoupScraper 初始 URL 与逐跳重定向安全 ──────────

class FakeHTTPResponse:
    def __init__(self, status=200, body=b"", location=None, url=None):
        self.status_code = status
        self.content = body
        self.encoding = "utf-8"
        self.url = url
        self.headers = {}
        if location is not None:
            self.headers["Location"] = location


class FakeSession:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, timeout=None, allow_redirects=True):
        self.calls.append((url, allow_redirects))
        response = self.routes[url]
        if isinstance(response, Exception):
            raise response
        return response


PUBLIC_HTML = (
    "<html><head><title>公开报告</title></head><body><article>"
    + "公开正文内容" * 30
    + "</article></body></html>"
).encode("utf-8")


def test_scraper_rejects_private_initial_url_before_session():
    session = FakeSession({})
    scraper = BeautifulSoupScraper(
        "http://169.254.169.254/latest/meta-data",
        session=session,
        resolver=PUBLIC_DNS,
    )

    assert scraper.scrape() == ("", [], "")
    assert session.calls == []


def test_url_resolver_alias_is_supported_for_scraper_and_robots():
    def failing_resolver(host):
        raise OSError("offline alias DNS failure")

    session = FakeSession({})
    scraper = BeautifulSoupScraper(
        "https://example.com/report",
        session=session,
        url_resolver=failing_resolver,
    )
    assert scraper.scrape() == ("", [], "")
    assert session.calls == []

    opener = FakeOpener([])
    assert robots_checker.can_fetch(
        "https://example.com/public",
        opener=opener,
        url_resolver=failing_resolver,
    ) is False
    assert opener.urls == []


def test_scraper_dns_and_security_check_fail_closed():
    session = FakeSession({})

    def failing_resolver(host):
        raise OSError("offline DNS failure")

    scraper = BeautifulSoupScraper(
        "https://example.com/report", session=session, resolver=failing_resolver
    )
    assert scraper.scrape() == ("", [], "")
    assert session.calls == []

    original = agent_security.check_fetch_url

    def broken_check(*args, **kwargs):
        raise ImportError("security module unavailable")

    agent_security.check_fetch_url = broken_check
    try:
        scraper2 = BeautifulSoupScraper(
            "https://example.com/report", session=session, resolver=PUBLIC_DNS
        )
        assert scraper2.scrape() == ("", [], "")
        assert session.calls == []
    finally:
        agent_security.check_fetch_url = original


def test_scraper_blocks_redirect_to_private_without_following_it():
    start = "https://example.com/start"
    session = FakeSession({
        start: FakeHTTPResponse(302, location="http://127.0.0.1/admin"),
    })
    scraper = BeautifulSoupScraper(start, session=session, resolver=PUBLIC_DNS)

    assert scraper.scrape() == ("", [], "")
    assert session.calls == [(start, False)]


def test_scraper_allows_public_redirect_and_normal_public_html():
    start = "https://example.com/start"
    final = "https://cdn.example.com/final"
    session = FakeSession({
        start: FakeHTTPResponse(301, location="/final"),
        "https://example.com/final": FakeHTTPResponse(200, body=PUBLIC_HTML),
    })
    scraper = BeautifulSoupScraper(start, session=session, resolver=PUBLIC_DNS)

    content, images, title = scraper.scrape()

    assert "公开正文内容" in content
    assert title == "公开报告"
    assert images == []
    assert [url for url, _ in session.calls] == [
        start, "https://example.com/final"
    ]
    assert all(allow_redirects is False for _, allow_redirects in session.calls)


# ─── 5. robots_checker 同样 fail-closed 并保护重定向 ─────────────────

class FakeRobotsResponse:
    def __init__(self, status=200, body=b"", location=None):
        self.status = status
        self.code = status
        self.headers = {}
        if location is not None:
            self.headers["Location"] = location
        self._body = body
        self.closed = False

    def read(self):
        return self._body

    def close(self):
        self.closed = True


class FakeOpener:
    def __init__(self, responses):
        self.responses = list(responses)
        self.urls = []

    def open(self, request, timeout=None):
        url = getattr(request, "full_url", request)
        self.urls.append(url)
        if not self.responses:
            raise AssertionError("不应发生额外 robots 请求")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/private",
    "http://localhost/private",
    "http://10.0.0.8/private",
    "http://192.168.1.1/private",
    "http://169.254.169.254/latest/meta-data",
])
def test_robots_rejects_internal_target_without_network(url):
    opener = FakeOpener([])

    assert robots_checker.can_fetch(
        url, resolver=PUBLIC_DNS, opener=opener
    ) is False
    assert opener.urls == []


def test_robots_dns_failure_and_security_import_failure_are_denied(monkeypatch):
    opener = FakeOpener([])

    def failing_resolver(host):
        raise OSError("no offline DNS")

    assert robots_checker.can_fetch(
        "https://example.com/private", resolver=failing_resolver, opener=opener
    ) is False
    assert opener.urls == []

    def broken_check(*args, **kwargs):
        raise ImportError("shared security unavailable")

    monkeypatch.setattr(agent_security, "check_fetch_url", broken_check)
    assert robots_checker.can_fetch(
        "https://example.com/private", resolver=PUBLIC_DNS, opener=opener
    ) is False
    assert opener.urls == []


def test_robots_public_fetch_enforces_rules_and_blocks_private_redirect():
    body = b"User-agent: *\nDisallow: /private\n"
    opener = FakeOpener([FakeRobotsResponse(200, body=body)])

    assert robots_checker.can_fetch(
        "https://example.com/public", resolver=PUBLIC_DNS, opener=opener
    ) is True
    assert robots_checker.can_fetch(
        "https://example.com/private", resolver=PUBLIC_DNS, opener=opener
    ) is False
    assert opener.urls == ["https://example.com/robots.txt"]

    robots_checker.clear_cache()
    redirect_opener = FakeOpener([
        FakeRobotsResponse(
            302, location="http://169.254.169.254/robots.txt"
        )
    ])
    assert robots_checker.can_fetch(
        "https://example.com/public",
        resolver=PUBLIC_DNS,
        opener=redirect_opener,
    ) is False
    assert redirect_opener.urls == ["https://example.com/robots.txt"]


# ─── 6. GPTR 并行轮询终态与孤儿任务清理 ──────────────────────────────

class ParallelBudget:
    def __init__(self):
        self.calls = []

    def reserve_budget(self, amount=1):
        self.calls.append(amount)
        raise AssertionError("GPTR 主研究不得占用桌面搜索预算")

    def consume_budget(self, amount=1):
        self.calls.append(amount)
        raise AssertionError("GPTR 主研究不得占用桌面搜索预算")


class FakeParallelClient:
    def __init__(self, statuses=None, poll_error=None):
        self.statuses = statuses or {}
        self.poll_error = poll_error
        self.submit_calls = []
        self.status_calls = []
        self.cancel_calls = []

    async def submit_async(self, query, **kwargs):
        task_id = f"task-{len(self.submit_calls) + 1}"
        self.submit_calls.append((task_id, query))
        return task_id

    async def get_status(self, task_id):
        self.status_calls.append(task_id)
        if self.poll_error is not None:
            raise self.poll_error
        status = self.statuses.get(task_id, {"status": "running"})
        if callable(status):
            return status(task_id)
        return status

    async def cancel(self, task_id):
        self.cancel_calls.append(task_id)
        return True


def make_parallel_adapter(monkeypatch, client, budget=None):
    adapter = search_module.GPTRResearcherAdapter(
        {"gptr_task_timeout": 1, "gptr_fallback_to_deepseek": False},
        SimpleNamespace(available=False),
        budget=budget,
    )
    adapter._ensure_gptr_available = AsyncMock(return_value=True)
    adapter._get_gptr_client = lambda: client
    adapter.conduct_research = AsyncMock(return_value="deepseek-fallback")
    monkeypatch.setattr(
        search_module,
        "_build_parallel_queries",
        lambda *args, **kwargs: ["q1", "q2", "q3"],
    )

    original_sleep = asyncio.sleep

    async def zero_sleep(_seconds):
        await original_sleep(0)

    monkeypatch.setattr(search_module.asyncio, "sleep", zero_sleep)
    return adapter


def test_parallel_queue_timeout_is_terminal_and_does_not_cancel_finished_remote(monkeypatch):
    client = FakeParallelClient(statuses={
        f"task-{i}": {"status": "queue_timeout", "error": "排队超时"}
        for i in range(1, 4)
    })
    adapter = make_parallel_adapter(monkeypatch, client)

    report = asyncio.run(adapter.conduct_research_parallel("", "主题", 3))

    assert report == "deepseek-fallback"
    assert adapter.conduct_research.await_count == 1
    assert client.cancel_calls == []
    assert len(client.status_calls) == 3, "queue_timeout 后不得继续轮询"


def test_parallel_wait_timeout_cancels_every_unfinished_task_without_budget_charge(monkeypatch):
    budget = ParallelBudget()
    client = FakeParallelClient()
    adapter = make_parallel_adapter(monkeypatch, client, budget=budget)

    report = asyncio.run(adapter.conduct_research_parallel("", "主题", 3))

    assert report == "deepseek-fallback"
    assert adapter.conduct_research.await_count == 1
    assert sorted(client.cancel_calls) == ["task-1", "task-2", "task-3"]
    assert len(client.cancel_calls) == 3
    assert budget.calls == []


def test_parallel_timeout_cancels_only_pending_and_keeps_completed_result(monkeypatch):
    client = FakeParallelClient(statuses={
        "task-1": {"status": "completed", "result": "有效研究结果" * 20},
        "task-2": {"status": "failed", "error": "offline failure"},
        "task-3": {"status": "running"},
    })
    adapter = make_parallel_adapter(monkeypatch, client)

    report = asyncio.run(adapter.conduct_research_parallel("", "主题", 3))

    assert "有效研究结果" in report
    assert client.cancel_calls == ["task-3"]
    assert adapter.conduct_research.await_count == 0


def test_parallel_cancellation_during_submission_cancels_already_created_tasks(monkeypatch):
    class CancelDuringSubmitClient(FakeParallelClient):
        async def submit_async(self, query, **kwargs):
            task_id = await super().submit_async(query, **kwargs)
            if task_id == "task-2":
                raise asyncio.CancelledError()
            return task_id

    client = CancelDuringSubmitClient()
    adapter = make_parallel_adapter(monkeypatch, client)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(adapter.conduct_research_parallel("", "主题", 3))

    assert client.cancel_calls == ["task-1"]


def test_parallel_unexpected_polling_exception_cancels_submitted_tasks(monkeypatch):
    client = FakeParallelClient()
    adapter = make_parallel_adapter(monkeypatch, client)

    async def exploding_sleep(_seconds):
        raise RuntimeError("polling loop crashed")

    monkeypatch.setattr(search_module.asyncio, "sleep", exploding_sleep)

    with pytest.raises(RuntimeError, match="polling loop crashed"):
        asyncio.run(adapter.conduct_research_parallel("", "主题", 3))

    assert sorted(client.cancel_calls) == ["task-1", "task-2", "task-3"]
