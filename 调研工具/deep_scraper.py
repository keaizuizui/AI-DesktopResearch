#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小醉桌面研究 v1.0 / deep_scraper.py
Layer 2 定向深挖模块 —— 对 LLM 打分 Top N 的高价值 URL 做全文抓取

支持多 Provider（Crawl4AI），自动降级，并行抓取。
被 engine.py 在 L2/L3 补搜阶段调用。
"""

import os
import re
import requests
from typing import List, Optional, Dict, Any, Callable  # [Phase3 Step7] Callable 加法
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FuturesTimeout

from config import logger


# ============================================================
#  Adapter 基类
# ============================================================

class BaseDeepScrapeAdapter:
    """全文抓取适配器基类"""

    def scrape(self, url: str) -> Optional[str]:
        """抓取单个 URL，返回全文文本；失败返回 None"""
        raise NotImplementedError

    @property
    def name(self) -> str:
        return self.__class__.__name__


# ============================================================
#  DeepSeek Fetch 适配器
# ============================================================

class DeepSeekFetchAdapter(BaseDeepScrapeAdapter):
    """通过 DeepSeek 官方 Fetch 接口抓取网页正文（Markdown）。

    目标 URL 由 DeepSeek 外部服务请求，不是本机直接连接；本类自身不提供
    本机 SSRF 防护。经过 DeepScraper/PlaywrightEnhancer 时会先做本机 URL
    字面量与 DNS 检查，但这不能覆盖外部服务的解析、网络位置和重定向。
    """

    MAX_CHARS = 15000
    TIMEOUT = 60

    def __init__(self, api_key: str, endpoint: str = "https://api.deepseek.com/v1/tools/fetch"):
        self.api_key = api_key or ""
        self.endpoint = endpoint or "https://api.deepseek.com/v1/tools/fetch"

    def scrape(self, url: str) -> Optional[str]:
        if not self.api_key or not url:
            return None
        try:
            resp = requests.post(
                self.endpoint,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={"url": url},
                timeout=self.TIMEOUT,
            )
            if resp.status_code != 200:
                logger.debug(f"[DeepSeekFetch] HTTP {resp.status_code} for {url}")
                return None
            content = (resp.json().get("content") or "").strip()
            if not content:
                return None
            logger.info(f"[DeepSeekFetch] 抓取成功 {url} ({len(content)}字)")
            return content[:self.MAX_CHARS]
        except requests.exceptions.Timeout:
            logger.debug(f"[DeepSeekFetch] 超时 {url}")
            return None
        except Exception as e:
            logger.debug(f"[DeepSeekFetch] 抓取失败 {url}: {e}")
            return None


# ============================================================
#  Crawl4AI 适配器
# ============================================================

class Crawl4AIAdapter(BaseDeepScrapeAdapter):
    """通过本地 Crawl4AI 服务抓取全文"""

    # 成功时截取前 15000 字符
    MAX_CHARS = 15000
    TIMEOUT = 60

    def __init__(self, api_url: str):
        """
        Args:
            api_url: Crawl4AI 服务地址，例如 http://localhost:11235
        """
        self.api_url = api_url.rstrip("/")

    def scrape(self, url: str) -> Optional[str]:
        if not self.api_url:
            return None
        try:
            resp = requests.post(
                f"{self.api_url}/crawl",
                json={"urls": [url], "priority": 8},
                timeout=self.TIMEOUT,
            )
            if resp.status_code != 200:
                logger.debug(f"[Crawl4AI] HTTP {resp.status_code} for {url}")
                return None
            data = resp.json()

            # Crawl4AI 返回格式：可能是列表或字典，提取 markdown / text 字段
            result = None
            if isinstance(data, list) and data:
                result = data[0]
            elif isinstance(data, dict):
                # 如果有 results 字段则取第一个
                if "results" in data and isinstance(data["results"], list) and data["results"]:
                    result = data["results"][0]
                else:
                    result = data

            if not isinstance(result, dict):
                return None

            # 优先取 markdown，其次取 text
            text = result.get("markdown") or result.get("text") or ""
            text = text.strip()
            if not text:
                return None
            logger.info(f"[Crawl4AI] 抓取成功 {url} ({len(text)}字)")
            return text[:self.MAX_CHARS]
        except requests.exceptions.Timeout:
            logger.debug(f"[Crawl4AI] 超时 {url}")
            return None
        except Exception as e:
            logger.debug(f"[Crawl4AI] 抓取失败 {url}: {e}")
            return None


# ============================================================
#  DeepScraper 主类
# ============================================================

class DeepScraper:
    """Layer 2 定向深挖 —— 对高价值URL做全文抓取"""

    def __init__(self, cfg: dict, reserve_search=None, search_fallback=None,
                 url_resolver=None, allow_independent_fallback: bool = True,
                 trace_sink: Optional[Callable[[Dict[str, Any]], None]] = None,
                 browser_fallback: Optional[Callable[[str], str]] = None,  # [Phase3 Step7]
                 url_precheck: Optional[Callable[[str], bool]] = None):
        """
        Args:
            cfg: 配置字典。
            reserve_search: 可选 ``reserve_search(query) -> bool``，由主 SearchManager
                提供，负责去重、预算预留、已搜标记及崩溃持久化。False 时不得搜索。
            search_fallback: 可选 ``search_fallback(query, max_results=3)``，必须与
                reserve_search 配套；执行已预留查询，不得再次预留/扣费。
            url_resolver: 可注入 DNS resolver，供离线测试；生产默认使用 socket。
            allow_independent_fallback: 仅直接 API 调用允许旧的独立 SearchManager 兜底。
                引擎便捷函数默认 False，直到显式接入主搜索回调。
            trace_sink: [Phase3 Step7] 可选事件回调 ``trace_sink(event_dict)``，把
                深爬外部搜索（托管回调或第二套 shared.search.SearchManager 兜底）的
                最小事件桥接给主 tracer。默认 None = 零变化；本期不合并两套管理器。
            url_precheck: 可选选前预检回调 ``url_precheck(url) -> bool``，在 Top N
                选择阶段按排序顺序对 canonical URL 预检；返回 False（或抛异常，默认
                保守跳过）的 URL 不占 Top N 名额，继续取下一个可用候选。
                默认 None = 不预检，行为与旧实现一致。
        """
        self.cfg = cfg
        self.reserve_search = reserve_search
        self.search_fallback = search_fallback
        self.url_resolver = url_resolver
        self.browser_fallback = browser_fallback
        self.url_precheck = url_precheck
        self.blocked_domains = cfg.get("user_domain_blacklist", []) or []
        self.allow_independent_fallback = bool(allow_independent_fallback)
        # [Phase3 Step7] 深爬追溯桥（默认 None，搜索路径行为逐字不变）。
        self.trace_sink = trace_sink
        self.top_n: int = int(cfg.get("deep_scrape_top_n", 5))

        # ---------- 构建适配器链 ----------
        provider = cfg.get("deep_scrape_provider", "deepseek").lower()

        self._primary: Optional[BaseDeepScrapeAdapter] = None
        self._fallback: Optional[BaseDeepScrapeAdapter] = None

        deepseek_key = (
            cfg.get("deepseek_api_key", "")
            or cfg.get("search_api_key", "")
            or cfg.get("llm_api_key", "")
            or os.environ.get("DEEPSEEK_API_KEY", "")
        )
        deepseek_endpoint = cfg.get(
            "deepseek_fetch_endpoint", "https://api.deepseek.com/v1/tools/fetch"
        )
        crawl4ai_url = cfg.get("crawl4ai_api_url", "")

        # DeepSeek Fetch 为默认，Crawl4AI 作为可选备用
        if provider in ("deepseek", "auto") and deepseek_key:
            self._primary = DeepSeekFetchAdapter(deepseek_key, deepseek_endpoint)
            if crawl4ai_url:
                self._fallback = Crawl4AIAdapter(crawl4ai_url)
        elif crawl4ai_url:
            self._primary = Crawl4AIAdapter(crawl4ai_url)

        # ---------- 可用性检查 ----------
        if self._primary is None:
            logger.warning(
                "[DeepScraper] 未配置任何全文抓取 Provider。"
                "请配置 DeepSeek API Key 或 crawl4ai_api_url。"
            )

    def scrape_url(self, url: str) -> Optional[str]:
        """抓取单个 URL，返回全文或 None。

        自动降级逻辑：主力失败时切换到备用适配器，最后尝试搜索合法转载来源。
        所有直接抓取方式均尊重 robots.txt。
        """
        if not url:
            return None

        # 先于 robots 网络读取和所有本机 Provider，避免内网目标触发任何请求。
        try:
            from shared.agent_security import check_fetch_url
            allowed, reason = check_fetch_url(
                url, resolver=self.url_resolver,
                blocked_domains=self.blocked_domains)
            if not allowed:
                logger.info(f"[DeepScraper] URL 安全检查拒绝，跳过: {reason} | {url[:120]}")
                return None
        except ImportError:
            logger.warning("[DeepScraper] URL 安全模块不可用，停止本机直接抓取")
            return None

        # 检查 robots.txt（对直接抓取方式生效）
        try:
            from shared.robots_checker import can_fetch
            if not can_fetch(url):
                logger.info(f"[DeepScraper] robots.txt 禁止抓取，跳过: {url}")
                # robots.txt 禁止时，尝试搜索合法转载来源
                if self.cfg.get("enable_search_fallback", True):
                    return self._search_legal_source(url)
                return None
        except ImportError:
            pass  # robots_checker 不可用时不阻断

        # 主力适配器
        if self._primary is not None:
            text = self._primary.scrape(url)
            if text is not None:
                return text
            logger.debug(f"[DeepScraper] 主力 {self._primary.name} 失败，尝试降级...")

        # 备用适配器
        if self._fallback is not None:
            text = self._fallback.scrape(url)
            if text is not None:
                return text
            logger.debug(f"[DeepScraper] 备用 {self._fallback.name} 也失败")

        # 浏览器补抓（如 PlaywrightEnhancer）：安全与 robots 校验已在上方通过。
        if callable(self.browser_fallback):
            try:
                text = self.browser_fallback(url)
            except Exception as e:
                logger.debug(f"[DeepScraper] 浏览器补抓失败: {e}")
                text = None
            if text and len(str(text).strip()) >= 200:
                logger.debug(f"[DeepScraper] 浏览器补抓成功: {url[:80]}")
                return text

        # →搜索合法转载来源（替代 OCR 兜底）
        if self.cfg.get("enable_search_fallback", True):
            return self._search_legal_source(url)

        return None

    def _emit_trace(self, outcome: str, *, phase: str = "legal_source_managed",
                    query: str = "", source_url: str = "", error_type: str = "",
                    result_count: int = 0) -> None:  # [Phase3 Step7]
        """向可选 ``trace_sink`` 发一个深爬外部搜索最小事件（加法旁路）。

        - sink 为 None（默认）时立即返回，深爬既有行为逐字不变；
        - sink 自身抛异常只 debug 留痕，绝不影响抓取/搜索主流程；
        - query 先经共享密钥擦洗再截断，异常只带类型名（与 P2-2 同口径）。
        本期不合并第二套 shared.search.SearchManager，仅做事件桥接。
        """
        sink = self.trace_sink
        if sink is None:
            return
        try:
            try:
                from shared.observability.search_trace import scrub_secret_text
                safe_query = scrub_secret_text(str(query or ""))[:200]
            except Exception:
                safe_query = str(query or "")[:200]
            event = {
                "call_site": "deep_scraper_external",
                "phase": phase,
                "outcome": outcome,
                "query": safe_query,
                "source_url": str(source_url or "")[:300],
                "error_type": str(error_type or ""),
                "result_count": int(result_count or 0),
            }
            sink(event)
        except Exception:
            logger.debug("[DeepScraper] trace_sink 回调失败（不影响抓取）", exc_info=True)

    def _search_legal_source(self, url: str) -> Optional[str]:
        """搜索合法转载来源 — 替代 OCR 兜底

        当原始 URL 无法直接抓取时（robots.txt 禁止/付费墙/反爬），
        从 URL 提取报告名称，通过搜索引擎查找该报告的合法转载来源
        （如媒体引用、行业论坛转载、政府公开引用等）。

        适用于：艾瑞、亿欧、199IT、CBNData 等高价值付费报告站点。
        """
        try:
            # 从 URL 提取报告标题关键词
            title_keywords = self._extract_title_from_url(url)
            if not title_keywords:
                logger.debug(f"[DeepScraper] 无法从 URL 提取标题关键词: {url}")
                return None

            # 构建搜索查询：报告名称 + 转载/引用关键词（最多 2 条，避免兜底搜索拖死整批抓取）
            search_queries = [
                f'"{title_keywords}" 转载 引用 摘要',
                f'"{title_keywords}" 数据 要点',
            ]

            # 托管路径：每条查询先经主 SearchManager 原子预留/去重/持久化。
            if self.reserve_search is not None:
                executor = self.search_fallback
                if executor is None:
                    # 只传 SearchManager.reserve_external_query 绑定方法时自动配对，
                    # 避免调用方为了执行已预留查询再绕回普通 search() 造成重复预留。
                    owner = getattr(self.reserve_search, "__self__", None)
                    candidate = getattr(owner, "search_reserved", None)
                    if callable(candidate):
                        executor = candidate
                if executor is None:
                    logger.warning(
                        "[DeepScraper] 已提供 reserve_search 但缺少 search_fallback，"
                        "且无法从回调所属 SearchManager 配对执行器，停止转载搜索"
                    )
                    return None
                for query in search_queries:
                    try:
                        if not self.reserve_search(query):
                            logger.debug(f"[DeepScraper] 转载查询未获预留（去重/预算）: {query}")
                            # [Phase3 Step7] 预留拒绝（去重/预算）-> blocked 最小事件。
                            self._emit_trace(
                                "blocked", phase="legal_source_managed",
                                query=query, source_url=url,
                            )
                            continue
                        # executor 必须执行“已预留”查询，不得再次扣费。
                        results = executor(query, max_results=3) or []
                        found_long_content = False
                        for r in results:
                            content = r.get("content", "") if isinstance(r, dict) else getattr(r, "content", "")
                            r_url = r.get("url", "") if isinstance(r, dict) else getattr(r, "url", "")
                            if content and len(content) > 200:
                                logger.info(
                                    f"[DeepScraper] 搜索合法来源成功: "
                                    f"原始={url[:50]}... → 合法来源={r_url[:50]}..."
                                )
                                # [Phase3 Step7] 成功出口事件（桥接，不改抓取返回）。
                                self._emit_trace(
                                    "success", phase="legal_source_managed",
                                    query=query, source_url=r_url or url,
                                    result_count=len(results),
                                )
                                found_long_content = True
                                return content[:15000]
                        if not found_long_content:
                            # [Phase3 Step7] 有调用但无可用长正文 -> empty_results。
                            self._emit_trace(
                                "empty_results", phase="legal_source_managed",
                                query=query, source_url=url,
                                result_count=len(results),
                            )
                    except Exception as e:
                        # [Phase3 Step7] 异常出口只带类型名；既有吞异常/continue 不变。
                        self._emit_trace(
                            "error", phase="legal_source_managed",
                            query=query, source_url=url,
                            error_type=type(e).__name__,
                        )
                        logger.debug(f"[DeepScraper] 托管转载搜索失败: {e}")
                        continue
                return None

            if not self.allow_independent_fallback:
                logger.debug("[DeepScraper] 未接入主搜索预留回调，禁止独立 SearchManager 兜底")
                return None

            # 仅直接 API 调用的独立兜底；引擎托管路径不得进入这里。
            return self._independent_legal_search(url, search_queries)

        except Exception as e:
            logger.debug(f"[DeepScraper] 搜索合法来源异常: {e}")
            return None

    def _independent_legal_search(self, url: str, search_queries=None) -> Optional[str]:
        """直接 API 兼容路径：自行创建 shared SearchManager（无主预算时才允许）。"""
        try:
            if search_queries is None:
                title_keywords = self._extract_title_from_url(url)
                if not title_keywords:
                    return None
                search_queries = [
                    f'"{title_keywords}" 转载 引用 摘要',
                    f'"{title_keywords}" 数据 要点',
                ]
            for query in search_queries:
                try:
                    from shared.search import SearchManager, SearchConfig
                    cfg = SearchConfig(
                        deepseek_api_key=(
                            self.cfg.get("search_api_key", "")
                            or self.cfg.get("llm_api_key", "")
                            or os.environ.get("DEEPSEEK_API_KEY", "")
                        )
                    )
                    mgr = SearchManager(cfg)
                    results = mgr.search(query, max_results=3)

                    if results:
                        # 从搜索结果中提取正文
                        for r in results:
                            if r.content and len(r.content) > 200:
                                logger.info(
                                    f"[DeepScraper] 搜索合法来源成功: "
                                    f"原始={url[:50]}... → 合法来源={r.url[:50]}..."
                                )
                                # [Phase3 Step7] 第二套管理器成功出口桥接事件。
                                self._emit_trace(
                                    "success", phase="legal_source_independent",
                                    query=query, source_url=getattr(r, "url", "") or url,
                                    result_count=len(results),
                                )
                                return r.content[:15000]
                    # [Phase3 Step7] 无长正文可用 -> empty_results（最小事件）。
                    self._emit_trace(
                        "empty_results", phase="legal_source_independent",
                        query=query, source_url=url,
                        result_count=len(results or []),
                    )
                except Exception as e:
                    # [Phase3 Step7] 第二套管理器异常仅桥接类型名，吞异常语义不变。
                    self._emit_trace(
                        "error", phase="legal_source_independent",
                        query=query, source_url=url,
                        error_type=type(e).__name__,
                    )
                    logger.debug(f"[DeepScraper] 搜索合法来源失败: {e}")
                    continue

            logger.debug(f"[DeepScraper] 未找到合法转载来源: {url}")
            return None

        except Exception as e:
            logger.debug(f"[DeepScraper] 搜索合法来源异常: {e}")
            return None

    def _extract_title_from_url(self, url: str) -> str:
        """从 URL 路径中提取报告标题关键词"""
        from urllib.parse import urlparse, unquote

        try:
            parsed = urlparse(url)
            # 去掉扩展名，取路径最后几段
            path = unquote(parsed.path)
            # 去掉 .html, .pdf, / 等后缀
            for suffix in ['.html', '.htm', '.pdf', '.shtml', '.asp', '.jsp']:
                path = path.replace(suffix, '')
            parts = [p for p in path.split('/') if p and len(p) > 2]
            if not parts:
                return ""
            # 取最后 2-3 段作为标题
            title_parts = parts[-min(3, len(parts)):]
            return ' '.join(title_parts)
        except Exception:
            return ""

    def _screenshot_url(self, url: str) -> Optional[str]:
        """使用BrowserManager（CloakBrowser优先）对URL截图，返回截图文件路径"""
        try:
            from shared.agent_security import check_fetch_url
            allowed, _ = check_fetch_url(
                url, resolver=self.url_resolver,
                blocked_domains=self.blocked_domains)
            if not allowed:
                return None
            from shared.browser_manager import BrowserManager

            with BrowserManager(headless=True) as bm:
                page = bm.get_page()
                if not page:
                    return None

                from shared.agent_security import install_playwright_url_guard
                blocked_hops = install_playwright_url_guard(
                    page, resolver=self.url_resolver,
                    blocked_domains=self.blocked_domains)
                page.goto(url, timeout=20000, wait_until="domcontentloaded")
                if blocked_hops:
                    return None
                final_url = getattr(page, "url", "") or url
                from shared.agent_security import check_fetch_url
                allowed, _ = check_fetch_url(final_url, resolver=self.url_resolver)
                if not allowed:
                    return None
                page.wait_for_timeout(3000)  # 等待页面渲染

                # 保存截图到临时文件
                import tempfile
                screenshot_path = tempfile.mktemp(suffix=".png")
                page.screenshot(path=screenshot_path, full_page=True)
                page.close()
                return screenshot_path

        except ImportError:
            logger.debug("[DeepScraper OCR] BrowserManager未安装")
            return None
        except Exception as e:
            logger.debug(f"[DeepScraper OCR] 截图失败: {e}")
            return None

    def scrape_batch(self, results: list, top_n: int = None, rerank_terms: list = None,
                     url_precheck: Optional[Callable[[str], bool]] = None) -> list:
        """对搜索结果列表选技 Top N 做全文抓取。

        Args:
            results: 搜索结果列表（SearchResult 或 dict）。
                     每个元素需有 url 属性/键 和 llm_score 属性/键。
            top_n:   覆盖默认的 Top N 数量。
            rerank_terms: 可选 STORM 证据词/审稿问题，仅 storm_rerank 策略使用。
            url_precheck: 可选选前预检回调 ``(canonical_url) -> bool``，覆盖构造时
                注入的回调；返回 False（或抛异常，默认保守跳过）的 URL 不占 Top N
                名额。默认 None 且构造时未注入 = 不预检，与旧行为一致。

        Returns:
            增强后的结果列表。每个元素会新增 full_content 字段（dict 模式）
            或 full_content 属性（SearchResult 模式）。
        """
        if not results:
            return results

        n = top_n if top_n is not None else self.top_n
        strategy = str(
            self.cfg.get("deep_scrape_selection_strategy", "need_full_gptr") or ""
        ).strip().lower()
        if strategy not in ("llm_score", "need_full_gptr", "storm_rerank"):
            strategy = "need_full_gptr"
        self.last_selection_strategy = strategy

        def _get_score(item: Any) -> float:
            if isinstance(item, dict):
                return float(item.get("llm_score", 0) or 0)
            return float(getattr(item, "llm_score", 0) or 0)

        def _get_url(item: Any) -> str:
            if isinstance(item, dict):
                return item.get("url", "")
            return getattr(item, "url", "")

        def _get_content_len(item: Any) -> int:
            if isinstance(item, dict):
                return len(str(item.get("content") or ""))
            return len(str(getattr(item, "content", "") or ""))

        def _is_gptr(item: Any) -> int:
            source = (item.get("source") if isinstance(item, dict)
                      else getattr(item, "source", "")) or ""
            return 1 if str(source).lower() == "gptr" else 0

        def _text(item: Any) -> str:
            if isinstance(item, dict):
                title = str(item.get("title") or "")
                content = str(item.get("content") or "")
            else:
                title = str(getattr(item, "title", "") or "")
                content = str(getattr(item, "content", "") or "")
            return f"{title} {content[:2000]}".lower()

        def _rerank_score(item: Any) -> int:
            terms = [str(t).strip().lower() for t in (rerank_terms or []) if str(t).strip()]
            if not terms:
                return 0
            text = _text(item)
            hits = 0
            for term in terms:
                for token in re.findall(r"[\u4e00-\u9fa5]{2,8}|[A-Za-z0-9]{2,}", term):
                    if token.lower() in text:
                        hits += 1
            return hits

        # 同分时优先已有较长正文的 URL（历史可访问/高价值来源），减少无效抓取。
        def _canonical_key(url: str) -> str:
            return str(url or "").split("#", 1)[0]

        groups: Dict[str, List[Any]] = {}
        for item in results:
            url = _get_url(item)
            if not url:
                continue
            groups.setdefault(_canonical_key(url), []).append(item)

        def _selection_key(item: Any):
            if strategy == "llm_score":
                return (_get_score(item), _get_content_len(item))
            return (
                _is_gptr(item),
                _rerank_score(item) if strategy == "storm_rerank" else 0,
                _get_score(item),
                -_get_content_len(item),
            )

        # 同页 fragment 去重：每个 canonical URL 只选一个代表参与抓取，避免 #1/#gptr-6 重复占名额。
        representatives = [
            max(items, key=_selection_key)
            for items in groups.values() if items
        ]
        if strategy == "llm_score":
            sorted_results = sorted(
                representatives,
                key=lambda item: (_get_score(item), _get_content_len(item)),
                reverse=True,
            )
        else:
            # need_full_gptr / storm_rerank：优先正文短/摘要级（<2000字）+ GPTR + 数据密度。
            need_full = [
                item for item in representatives
                if _get_content_len(item) < 2000
            ]
            pool = need_full or list(representatives)
            sorted_results = sorted(
                pool,
                key=lambda item: (
                    _is_gptr(item),
                    _rerank_score(item) if strategy == "storm_rerank" else 0,
                    _get_score(item),
                    -_get_content_len(item),
                ),
                reverse=True,
            )
        precheck = url_precheck if url_precheck is not None else self.url_precheck
        precheck_fail_open = bool(self.cfg.get("deep_scrape_precheck_fail_open", False))

        def _precheck_ok(canonical_url: str) -> bool:
            if not callable(precheck):
                return True
            try:
                return bool(precheck(canonical_url))
            except Exception as e:
                logger.debug(f"[DeepScraper] 选前预检异常，按保守跳过处理: {e} | {canonical_url[:120]}")
                return precheck_fail_open

        # 选前预检：拒绝的候选不占 Top N 名额，继续按排序取下一个可用候选。
        top_items: List[Any] = []
        precheck_skipped = 0
        for item in sorted_results:
            if len(top_items) >= n:
                break
            canonical_url = _canonical_key(_get_url(item))
            if not canonical_url:
                continue
            if not _precheck_ok(canonical_url):
                precheck_skipped += 1
                continue
            top_items.append(item)

        # 过滤掉没有 URL 的条目
        candidates = [(i, item) for i, item in enumerate(top_items) if _get_url(item)]

        if not candidates:
            logger.info("[DeepScraper] 无有效 URL 可抓取")
            return results

        skipped_note = f"，选前预检跳过 {precheck_skipped} 条" if precheck_skipped else ""
        logger.info(
            f"[DeepScraper] 开始并行抓取 Top {len(candidates)} 条高价值URL"
            f"（fragment 去重 {len(results)}→{len(representatives)}{skipped_note}）..."
        )

        # ---------- 并行抓取（最多 5 线程） ----------
        def _do_scrape(idx: int, item: Any) -> tuple:
            url = _canonical_key(_get_url(item))
            text = self.scrape_url(url)
            return idx, item, text

        scraped_map: Dict[int, str] = {}
        executor = ThreadPoolExecutor(max_workers=5)
        futures = {
            executor.submit(_do_scrape, orig_idx, item): orig_idx
            for orig_idx, item in candidates
        }
        try:
            for fut in as_completed(futures, timeout=180):
                try:
                    orig_idx, item, text = fut.result()
                    if text is not None:
                        scraped_map[orig_idx] = text
                except Exception as e:
                    logger.debug(f"[DeepScraper] 线程异常: {e}")
        except FuturesTimeout:
            logger.warning(
                f"[DeepScraper] 抓取超时（180s），已获取 {len(scraped_map)} 条，跳过剩余抓取"
            )
        finally:
            for fut in futures:
                fut.cancel()
            executor.shutdown(wait=False, cancel_futures=True)

        # ---------- 将全文写回同 canonical URL 的全部重复条目 ----------
        for orig_idx, full_text in scraped_map.items():
            item = top_items[orig_idx]
            base = _canonical_key(_get_url(item))
            for dup in groups.get(base, [item]):
                if isinstance(dup, dict):
                    dup["full_content"] = full_text
                else:
                    # SearchResult dataclass —— 动态添加属性
                    setattr(dup, "full_content", full_text)

        success_count = len(scraped_map)
        logger.info(
            f"[DeepScraper] 抓取完成: {success_count}/{len(candidates)} 成功"
        )
        return results


# ============================================================
#  便捷函数 —— 供 engine.py 直接调用
# ============================================================

def deep_scrape_results(results: list, cfg: dict, reserve_search=None,
                        search_fallback=None, url_resolver=None,
                        trace_sink=None, browser_fallback=None,
                        rerank_terms=None, url_precheck=None) -> list:
    """便捷函数：对搜索结果做 Layer 2 全文深挖。

    Args:
        results: 搜索结果列表（SearchResult 或 dict）。
        cfg: 配置字典。
        reserve_search: 引擎必须传入的查询预留回调 ``(query) -> bool``。
        search_fallback: 执行已预留查询的回调 ``(query, max_results=3) -> results``。
        url_resolver: 可选 DNS 注入点（测试用）。
        trace_sink: [Phase3 F5] 可选深爬外部搜索事件回调，透传给 ``DeepScraper``；
            默认 None 保持零变化。
        url_precheck: 可选选前预检回调 ``(canonical_url) -> bool``，透传给
            ``DeepScraper``；拒绝的 URL 不占 Top N 名额。默认 None 保持旧行为。

    未传 ``reserve_search`` 时关闭转载搜索，但仍允许不产生新查询的直接抓取；
    这样 engine 旧调用不会另建 shared SearchManager 绕过预算。
    """
    scraper = DeepScraper(
        cfg,
        reserve_search=reserve_search,
        search_fallback=search_fallback,
        url_resolver=url_resolver,
        allow_independent_fallback=False,
        trace_sink=trace_sink,
        browser_fallback=browser_fallback,
        url_precheck=url_precheck,
    )
    if rerank_terms:
        return scraper.scrape_batch(results, rerank_terms=rerank_terms)
    return scraper.scrape_batch(results)
