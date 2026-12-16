#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BrowserManager —— 统一管理浏览器生命周期
优先使用 CloakBrowser（隐身Chromium），降级到 Playwright。

CloakBrowser: 源码级C++指纹补丁，30/30反机器人检测全过
Playwright: 标准浏览器自动化（降级方案）

替代 search.py / deep_scraper.py 中的重复初始化代码。
"""

import atexit
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger(__name__)

# ── CloakBrowser 优先 ──
try:
    from cloakbrowser import launch as cloak_launch
    CLOAK_AVAILABLE = True
    logger.info("[BrowserManager] CloakBrowser 可用，将使用隐身浏览器")
except ImportError:
    CLOAK_AVAILABLE = False
    logger.debug("[BrowserManager] CloakBrowser 未安装，将降级到 Playwright")

# ── Playwright 降级 ──
try:
    from playwright.sync_api import sync_playwright, Browser, Page
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False
    Browser = None
    Page = None

# 任一可用即可工作
BROWSER_AVAILABLE = CLOAK_AVAILABLE or PLAYWRIGHT_AVAILABLE


class _WorkerThread:
    """把同一浏览器引擎的全部同步调用固定到一条无事件循环的工作线程。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._executor = None
        self._thread_id = None

    def start(self):
        with self._lock:
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=1, thread_name_prefix="browser-manager"
                )
                self.submit(self._remember_thread).result()
            return self._executor

    def _remember_thread(self):
        self._thread_id = threading.get_ident()

    def submit(self, fn, *args, **kwargs):
        executor = self._executor
        if executor is None:
            raise RuntimeError("浏览器工作线程已关闭")
        return executor.submit(fn, *args, **kwargs)

    def run(self, fn, *args, **kwargs):
        if threading.get_ident() == self._thread_id:
            return fn(*args, **kwargs)
        return self.submit(fn, *args, **kwargs).result()

    def shutdown(self):
        with self._lock:
            executor = self._executor
            self._executor = None
            self._thread_id = None
        if executor is not None:
            executor.shutdown(wait=True, cancel_futures=True)


class _WorkerProxy:
    """仅转发浏览器句柄访问；普通属性和可调用对象也在工作线程解析。"""

    __slots__ = ("_worker", "_loader", "_target", "_lock")

    def __init__(self, worker, loader):
        object.__setattr__(self, "_worker", worker)
        object.__setattr__(self, "_loader", loader)
        object.__setattr__(self, "_target", None)
        object.__setattr__(self, "_lock", threading.Lock())

    def _get_target(self):
        target = object.__getattribute__(self, "_target")
        if target is None:
            lock = object.__getattribute__(self, "_lock")
            with lock:
                target = object.__getattribute__(self, "_target")
                if target is None:
                    loader = object.__getattribute__(self, "_loader")
                    target = loader()
                    object.__setattr__(self, "_target", target)
        return target

    def _wrap_value(self, worker, value):
        if value is None or isinstance(value, (str, bytes, int, float, bool)):
            return value
        if isinstance(value, list):
            return [self._wrap_value(worker, item) for item in value]
        if isinstance(value, tuple):
            return tuple(self._wrap_value(worker, item) for item in value)
        if isinstance(value, dict):
            return {
                key: self._wrap_value(worker, item)
                for key, item in value.items()
            }
        return _WorkerProxy(worker, lambda: value)

    def __getattr__(self, name):
        worker = object.__getattribute__(self, "_worker")

        def access():
            target = object.__getattribute__(self, "_target")
            if target is None:
                target = object.__getattribute__(self, "_get_target")()
            value = getattr(target, name)
            if callable(value):
                def call(*args, **kwargs):
                    result = worker.run(value, *args, **kwargs)
                    return self._wrap_value(worker, result)
                return call
            return self._wrap_value(worker, value)

        return worker.run(access)

    def __repr__(self):
        return "<BrowserWorkerProxy>"


class BrowserManager:
    """统一浏览器管理类，负责浏览器的初始化、页面获取和资源释放。
    
    策略：
    1. CloakBrowser 可用 → 使用隐身浏览器（反检测30/30全过）
    2. CloakBrowser 不可用 → 降级到 Playwright 标准模式
    3. 都不可用 → 所有操作返回 None
    """

    def __init__(self, headless: bool = True, humanize: bool = False):
        """
        Args:
            headless: 是否无头模式（默认True）
            humanize: 是否模拟人类行为（仅CloakBrowser支持，鼠标贝塞尔曲线+逐字输入）
        """
        self._headless = headless
        self._humanize = humanize
        self._playwright = None  # 仅Playwright模式需要，始终归属工作线程
        self._browser = None
        self._using_cloak = False  # 标记当前使用的引擎
        self._worker = _WorkerThread()
        self._lifecycle_lock = threading.RLock()
        self._exit_callback = self.close
        self._exit_registered = False

    def _start_cloak(self):
        launch_kwargs = {"headless": self._headless}
        if self._humanize:
            launch_kwargs["humanize"] = True
        browser = cloak_launch(**launch_kwargs)
        self._browser = _WorkerProxy(self._worker, lambda: browser)
        self._using_cloak = True
        if not self._exit_registered:
            atexit.register(self._exit_callback)
            self._exit_registered = True

    def _start_playwright(self):
        context = sync_playwright()
        playwright = None
        try:
            playwright = context.start()
            self._playwright = playwright
            browser = playwright.chromium.launch(headless=self._headless)
        except Exception:
            # start/chromium.launch 任一步失败都可能已建立 driver，必须尝试回收。
            try:
                if playwright is not None:
                    playwright.stop()
                else:
                    context.__exit__(None, None, None)
            except Exception as stop_error:
                logger.debug(f"[BrowserManager] 启动失败后停止 Playwright: {stop_error}")
            self._playwright = None
            raise
        self._browser = _WorkerProxy(self._worker, lambda: browser)
        self._using_cloak = False
        if not self._exit_registered:
            atexit.register(self._exit_callback)
            self._exit_registered = True

    def ensure_browser(self):
        """获取或初始化浏览器实例。优先CloakBrowser，降级Playwright。"""
        with self._lifecycle_lock:
            if self._browser is not None and hasattr(self._browser, 'contexts'):
                return self._browser

            # 策略1: CloakBrowser
            if CLOAK_AVAILABLE:
                try:
                    self._worker.start()
                    self._worker.run(self._start_cloak)
                    logger.info("[BrowserManager] CloakBrowser 隐身浏览器已启动")
                    return self._browser
                except Exception as e:
                    self._browser = None
                    self._using_cloak = False
                    logger.warning(f"[BrowserManager] CloakBrowser 启动失败，降级到 Playwright: {e}")

            # 策略2: Playwright 降级
            if PLAYWRIGHT_AVAILABLE:
                try:
                    self._worker.start()
                    self._worker.run(self._start_playwright)
                    logger.info("[BrowserManager] Playwright 浏览器已启动（标准模式）")
                    return self._browser
                except Exception as e:
                    self._browser = None
                    self._using_cloak = False
                    logger.error(f"[BrowserManager] Playwright 启动失败: {e}")

            if self._browser is None:
                self._worker.shutdown()
            if not CLOAK_AVAILABLE and not PLAYWRIGHT_AVAILABLE:
                logger.warning("[BrowserManager] 无可用浏览器引擎（CloakBrowser和Playwright均未安装）")
            return None

    def get_page(self):
        """获取一个新页面实例。"""
        browser = self.ensure_browser()
        if browser:
            try:
                return browser.new_page(viewport={"width": 1920, "height": 1080})
            except Exception as e:
                logger.error(f"[BrowserManager] 创建页面失败: {e}")
        return None

    @property
    def using_cloak(self) -> bool:
        """当前是否使用CloakBrowser隐身模式"""
        return self._using_cloak

    @property
    def available(self) -> bool:
        """是否有可用浏览器引擎"""
        return BROWSER_AVAILABLE

    def close(self):
        """在所属工作线程释放 browser/Playwright，最后回收线程且可重复调用。"""
        with self._lifecycle_lock:
            worker = self._worker
            browser = self._browser
            playwright = self._playwright
            self._browser = None
            self._playwright = None

            if browser is not None:
                try:
                    worker.run(browser.close)
                except Exception as e:
                    logger.debug(f"[BrowserManager] 关闭浏览器: {e}")
            if playwright is not None:
                try:
                    worker.run(playwright.stop)
                except Exception as e:
                    logger.debug(f"[BrowserManager] 停止 Playwright: {e}")
            if browser is not None or playwright is not None:
                worker.shutdown()
            if self._exit_registered:
                atexit.unregister(self._exit_callback)
                self._exit_registered = False

    def __enter__(self):
        self.ensure_browser()
        return self

    def __exit__(self, *args):
        self.close()
