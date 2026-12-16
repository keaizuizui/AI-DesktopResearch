#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BrowserManager 在 asyncio 主流程中的线程亲和与资源清理回归测试。"""

import asyncio
import atexit
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for path in (str(ROOT), str(RESEARCH_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import shared.agent_security as agent_security
import shared.browser_manager as browser_manager
from search import PlaywrightEnhancer


URL = "https://example.com/public-report"
ARTICLE = "公开报告正文" * 100
LOOP_ERROR = (
    "It looks like you are using Playwright Sync API inside the asyncio event loop"
)


class FakePlaywright:
    def __init__(self, state, *, start_error=None, launch_error=None,
                 close_error=None, goto_error=None):
        self.state = state
        self.start_error = start_error
        self.launch_error = launch_error
        self.stop_calls = 0
        self.browser = FakeBrowser(state, close_error=close_error, goto_error=goto_error)
        self.chromium = type("Chromium", (), {"launch": self.launch})()
        # 真实 API 中 start() 返回 Playwright 驱动；上下文管理器本身没有 chromium。
        self.driver = SimpleNamespace(chromium=self.chromium, stop=self.stop)

    def _record(self, operation):
        thread_id = threading.get_ident()
        self.state["threads"].append((operation, thread_id))
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return thread_id
        raise RuntimeError(LOOP_ERROR)

    def start(self):
        self._record("playwright.start")
        if self.start_error is not None:
            raise self.start_error
        return self.driver

    def launch(self, **kwargs):
        self._record("chromium.launch")
        if self.launch_error is not None:
            raise self.launch_error
        return self.browser

    def stop(self):
        self.stop_calls += 1
        self._record("playwright.stop")

    def __exit__(self, *args):
        self.stop()


class FakeBrowser:
    contexts = []

    def __init__(self, state, *, close_error=None, goto_error=None):
        self.state = state
        self.close_error = close_error
        self.goto_error = goto_error
        self.close_calls = 0
        self.closed = False
        self.pages = []

    def _record(self, operation):
        thread_id = threading.get_ident()
        self.state["threads"].append((operation, thread_id))
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return thread_id
        raise RuntimeError(LOOP_ERROR)

    def new_page(self, **kwargs):
        self._record("browser.new_page")
        page = FakePage(self.state, goto_error=self.goto_error)
        self.pages.append(page)
        return page

    def close(self):
        self.close_calls += 1
        self.closed = True
        self._record("browser.close")
        if self.close_error is not None:
            raise self.close_error


class FakePage:
    def __init__(self, state, *, goto_error=None):
        self.state = state
        self.goto_error = goto_error
        self.closed = False
        self.route_handler = None

    def _record(self, operation):
        thread_id = threading.get_ident()
        self.state["threads"].append((operation, thread_id))
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return thread_id
        raise RuntimeError(LOOP_ERROR)

    @property
    def url(self):
        self._record("page.url")
        return URL

    def route(self, pattern, handler):
        self._record("page.route")
        self.route_handler = handler

    def goto(self, url, **kwargs):
        self._record("page.goto")
        if self.goto_error is not None:
            raise self.goto_error

    def query_selector(self, selector):
        self._record("page.query_selector")
        if selector == "article":
            return FakeElement(self.state)
        return None

    def inner_text(self, selector):
        self._record("page.inner_text")
        return ARTICLE

    def close(self):
        self.closed = True
        self._record("page.close")


class FakeElement:
    def __init__(self, state):
        self.state = state

    def inner_text(self):
        thread_id = threading.get_ident()
        self.state["threads"].append(("element.inner_text", thread_id))
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return ARTICLE
        raise RuntimeError(LOOP_ERROR)


class RecordingFetch:
    name = "DeepSeekFetch"

    def __init__(self, text="DeepSeek Fetch 正文" * 20):
        self.text = text
        self.urls = []

    def scrape(self, url):
        self.urls.append(url)
        return self.text


@pytest.fixture
def fake_playwright(monkeypatch):
    def install(**kwargs):
        state = {"threads": []}
        playwright = FakePlaywright(state, **kwargs)
        monkeypatch.setattr(browser_manager, "CLOAK_AVAILABLE", False)
        monkeypatch.setattr(browser_manager, "PLAYWRIGHT_AVAILABLE", True)
        monkeypatch.setattr(browser_manager, "BROWSER_AVAILABLE", True)
        monkeypatch.setattr(browser_manager, "sync_playwright", lambda: playwright)
        return playwright

    return install


@pytest.fixture
def allow_url(monkeypatch):
    monkeypatch.setattr(
        agent_security, "check_fetch_url", lambda *args, **kwargs: (True, "ok")
    )


def make_enhancer(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    enhancer = PlaywrightEnhancer(
        enabled=True,
        cfg={"playwright_max_failures": 3},
        url_resolver=lambda host: ["93.184.216.34"],
    )
    enhancer._fallback = None
    return enhancer


def test_full_playwright_path_uses_one_worker_thread_inside_running_loop(
    monkeypatch, fake_playwright, allow_url
):
    playwright = fake_playwright()
    enhancer = make_enhancer(monkeypatch)
    loop_thread = {}

    async def scenario():
        loop_thread["id"] = threading.get_ident()
        try:
            return enhancer.extract_article(URL)
        finally:
            enhancer.close()

    text = asyncio.run(scenario())

    assert text == ARTICLE
    operations = playwright.state["threads"]
    assert operations
    assert all(thread_id != loop_thread["id"] for _, thread_id in operations)
    assert len({thread_id for _, thread_id in operations}) == 1
    assert playwright.browser.pages[0].closed is True
    assert playwright.browser.close_calls == 1
    assert playwright.stop_calls == 1


def test_launch_failure_stops_partial_playwright_and_fetch_fallback(
    monkeypatch, fake_playwright, allow_url
):
    playwright = fake_playwright(launch_error=RuntimeError("browser executable missing"))
    enhancer = make_enhancer(monkeypatch)
    fetch = RecordingFetch()
    enhancer._fallback = fetch

    text = enhancer.extract_article(URL)

    assert text == fetch.text
    assert fetch.urls == [URL]
    assert playwright.stop_calls == 1, "launch 失败也必须停止已启动的 Playwright"
    assert enhancer._bm._playwright is None

    enhancer.close()
    assert playwright.stop_calls == 1, "重复 close 不得重复 stop"


def test_playwright_start_failure_is_contained_and_can_close_without_browser(
    fake_playwright,
):
    playwright = fake_playwright(start_error=RuntimeError("driver unavailable"))
    manager = browser_manager.BrowserManager()

    assert manager.ensure_browser() is None
    assert manager._playwright is None
    assert playwright.stop_calls == 1
    manager.close()
    assert playwright.stop_calls == 1


def test_page_error_closes_page_browser_and_uses_fetch_inside_loop(
    monkeypatch, fake_playwright, allow_url
):
    playwright = fake_playwright(goto_error=RuntimeError("navigation crashed"))
    enhancer = make_enhancer(monkeypatch)
    fetch = RecordingFetch()
    enhancer._fallback = fetch

    async def scenario():
        try:
            return enhancer.extract_article(URL)
        finally:
            enhancer.close()

    text = asyncio.run(scenario())

    assert text == fetch.text
    assert fetch.urls == [URL]
    assert len(playwright.browser.pages) == 1
    assert playwright.browser.pages[0].closed is True
    assert playwright.browser.close_calls == 1
    assert playwright.stop_calls == 1


def test_successful_browser_has_exit_cleanup_that_close_unregisters(
    monkeypatch, fake_playwright
):
    registrations = []
    unregistrations = []
    monkeypatch.setattr(atexit, "register", registrations.append)
    monkeypatch.setattr(atexit, "unregister", unregistrations.append)
    manager = browser_manager.BrowserManager()
    assert manager.ensure_browser() is not None

    assert registrations == [manager._exit_callback]
    manager.close()
    assert unregistrations == [manager._exit_callback]


def test_close_error_does_not_skip_playwright_stop_and_close_is_idempotent(
    fake_playwright,
):
    playwright = fake_playwright(close_error=RuntimeError("browser close failed"))
    manager = browser_manager.BrowserManager()
    assert manager.ensure_browser() is not None
    loop_thread = {}

    async def close_in_loop():
        loop_thread["id"] = threading.get_ident()
        manager.close()

    asyncio.run(close_in_loop())

    close_threads = [
        thread_id
        for operation, thread_id in playwright.state["threads"]
        if operation in {"browser.close", "playwright.stop"}
    ]
    assert len(close_threads) == 2
    assert all(thread_id != loop_thread["id"] for thread_id in close_threads)
    assert playwright.browser.close_calls == 1
    assert playwright.stop_calls == 1
    assert manager._browser is None
    assert manager._playwright is None

    manager.close()
    assert playwright.browser.close_calls == 1
    assert playwright.stop_calls == 1
