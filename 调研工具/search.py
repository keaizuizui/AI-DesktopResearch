#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小醉桌面研究 v1.0 / search.py
搜索层：多源API检索、LLM打分筛选、验证式QA、STORM辩论、搜索密度、GPT Researcher
"""

import os
import re, time, asyncio, json, atexit, threading, unicodedata
from contextlib import contextmanager
from typing import List, Dict, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

import requests

from datetime import datetime
from v15_3_config import SOURCE_CREDIBILITY, CHAPTER_BUDGET, get_source_tier
# 延迟导入 smart_truncate，避免循环依赖（search → v16_1_utils → config → search）
# smart_truncate 仅在函数内使用，不影响模块级加载
def smart_truncate(text, max_chars, min_ratio=0.7):
    """延迟导入的smart_truncate包装器"""
    from v16_1_utils import smart_truncate as _st
    return _st(text, max_chars, min_ratio)

from config import (
    LLMClient, SearchResult, normalize_query, logger,
    current_year_anchor, safe_json_loads, salvage_json_array,
    GPTR_DOMAIN_BLACKLIST,
    AGENT_PROMPTS,  # 专用Agent Prompt
)

# Agent 安全管控集成
try:
    from shared.agent_security import get_security_guard
    _SECURITY_AVAILABLE = True
except ImportError:
    _SECURITY_AVAILABLE = False
    logger.warning("[AgentSecurity] shared.agent_security 未找到，安全管控未启用")

# 多路线调度
from shared.billing import RouteDispatcher
from shared.planning.brief_translator import GPTR_BRIEF_PREFIX, GPTR_QUERY_HARD_LIMIT
from shared.search.models import CLAIM_NATURES, CLAIM_UNKNOWN
from shared.search.providers import ProviderNotFoundError


def _get_tier_from_url(url: str) -> str:
    """根据URL获取信源等级 - 使用shared模块的grade_source"""
    from shared.search.models import grade_source, SourceGrade
    grade = grade_source(url)
    return grade.value


class BaseSearchAdapter:
    def search(self, query: str, max_results: int = 5) -> List[SearchResult]:
        raise NotImplementedError


class SharedProviderAdapter(BaseSearchAdapter):
    """通用桌面适配器：委托 shared 注册表中的 provider 实现，
    复用查询守卫与 _shared_to_search_result 映射。"""

    def __init__(self, provider_name: str, api_key: str = "", endpoint: str = ""):
        from shared.search.providers import create_provider
        self.provider_name = provider_name
        self.log_label = provider_name
        self._adapter = create_provider(
            provider_name,
            api_key=api_key,
            endpoint=endpoint or None,
        )

    def search(self, query: str, max_results: int = 5) -> List[SearchResult]:
        # 适配器是直连路径的最后一道查询闸门；托管 SearchManager 可注入
        # 带年份上下文的清理器。拒绝时不发起 HTTP，也不抛断主流程。
        sanitizer = getattr(self, "query_sanitizer", None)
        result = (sanitizer(query) if callable(sanitizer)
                  else sanitize_search_query(query))
        if not result.valid:
            logger.info("[查询守卫拒绝] %s reason=%s query=%r",
                        self.log_label, result.reason, (query or "")[:160])
            return []
        results = self._adapter.search(result.query, max_results)
        return [_shared_to_search_result(r) for r in results]


class DeepSeekAdapter(SharedProviderAdapter):
    """
    DeepSeek 官方搜索适配器（shared DeepSeek 适配器的桌面薄封装）

    Endpoint: POST https://api.deepseek.com/v1/tools/search
    复用 DeepSeek LLM 的 API Key。保留模块级类名与构造签名，兼容既有
    monkeypatch（search.DeepSeekAdapter）与直接导入。
    """

    def __init__(self, api_key: str, endpoint: str = ""):
        super().__init__("deepseek", api_key=api_key, endpoint=endpoint)
        # 保持历史日志前缀逐字不变。
        self.log_label = "DeepSeekAdapter"


def _url_identity_key(url: str) -> str:
    """来源 URL 身份键：仅 scheme/host 转小写，保留 path/query 大小写，去 fragment。"""
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        from urllib.parse import urlsplit, urlunsplit
        parts = urlsplit(raw)
    except ValueError:
        return raw.split("#", 1)[0]
    if not parts.scheme or not parts.netloc:
        return raw.split("#", 1)[0]
    return urlunsplit((
        parts.scheme.lower(), parts.netloc.lower(),
        parts.path, parts.query, "",
    ))


# ─── 正文主题一致性守卫 ───────────────────────────────────────────────
# 抓取正文/LLM 正文写入 content 前，与标题+摘要做轻量相关性检查，拦截
# 串页、无关论文、导航模板等错配正文；不引入第三方依赖。
_TOPIC_STOP_CHARS = set("的了是在和与及为将中上下年月日等对把被由从向到以于而之其这那也就都还又或但并很更最")
_TOPIC_MIN_REF_TOKENS = 20
_TOPIC_MIN_OVERLAP = 0.15
# 日期/时间串（如 2026-08-03 07:46:13）里的数字不是主题事实证据，
# 跨语言主题判定前剔除，避免页面时间戳偶合无关论文数字而放行错配正文。
_TEMPORAL_NOISE_RE = re.compile(
    r"(?:19|20)\d{2}\s*[-/.年]\s*\d{1,2}\s*(?:[-/.月]\s*\d{1,2}\s*日?)?"
    r"|\d{1,2}:\d{2}(?::\d{2})?"
)


def _topic_tokens(text: str) -> set:
    """提取轻量主题词元：英文/数字词 + 中文 2-gram（过滤含虚词 bigram）。"""
    normalized = unicodedata.normalize("NFKC", str(text or "")).lower()
    tokens = set()
    for word in re.findall(r"[a-z0-9]{2,}", normalized):
        tokens.add(word)
    for segment in re.findall(r"[\u4e00-\u9fff]+", normalized):
        for i in range(len(segment) - 1):
            bigram = segment[i:i + 2]
            if bigram[0] in _TOPIC_STOP_CHARS or bigram[1] in _TOPIC_STOP_CHARS:
                continue
            tokens.add(bigram)
    return tokens


def _cjk_ratio(text: str) -> float:
    letters = [c for c in unicodedata.normalize("NFKC", str(text or "")) if c.isalpha()]
    if not letters:
        return 0.0
    cjk = sum(1 for c in letters if "\u4e00" <= c <= "\u9fff")
    return cjk / len(letters)


def content_matches_topic(title: str, snippet: str, content: str) -> bool:
    """判断候选正文是否与标题/摘要主题一致（保守判定，宁放勿杀）。

    主题词元重叠：参考文本词元充足时，正文至少命中一定比例；不因语言差异
    本身拒绝跨语言正文，候选为拉丁正文时改用参考中的英文词/数字词元判定。
    参考文本过短/为空、正文为空时不做否定判定。
    """
    candidate = str(content or "").strip()
    reference = f"{title or ''} {snippet or ''}".strip()
    if not candidate or not reference:
        return True
    cand_head = _TEMPORAL_NOISE_RE.sub(" ", candidate[:2000])
    ref_head = _TEMPORAL_NOISE_RE.sub(" ", reference[:1200])
    ref_tokens = _topic_tokens(ref_head)
    is_latin_candidate = _cjk_ratio(cand_head) < 0.05
    if len(ref_tokens) < _TOPIC_MIN_REF_TOKENS and not is_latin_candidate:
        return True
    cand_tokens = _topic_tokens(cand_head)
    if not cand_tokens:
        return False
    if len(ref_tokens) >= _TOPIC_MIN_REF_TOKENS:
        overlap = len(ref_tokens & cand_tokens) / len(ref_tokens)
        if overlap >= _TOPIC_MIN_OVERLAP:
            return True
    if is_latin_candidate:
        # 跨语言来源（如中文标题/摘要 + 英文正文）：中文 2-gram 无法与拉丁词元
        # 互命中，改用英文主题词与具体数字判定；年份/纯数字不能单独作为主题证据，
        # 缺少可比较主题词元时不授权覆盖正文（避免无关英文论文替换正确摘要）。
        ref_words = {t for t in ref_tokens if t.isascii() and not t.isdigit()}
        cand_words = {t for t in cand_tokens if t.isascii() and not t.isdigit()}
        word_hits = ref_words & cand_words
        if ref_words and word_hits and len(word_hits) / len(ref_words) >= _TOPIC_MIN_OVERLAP:
            return True
        ref_numbers = {
            t for t in ref_tokens
            if t.isascii() and t.isdigit() and not re.fullmatch(r"(?:19|20)\d{2}", t)
        }
        cand_numbers = {t for t in cand_tokens if t.isascii() and t.isdigit()}
        num_hits = ref_numbers & cand_numbers
        return (
            len(ref_numbers) >= 2
            and len(num_hits) >= 2
            and len(num_hits) / len(ref_numbers) >= _TOPIC_MIN_OVERLAP
        )
    return False


def guard_content_with_snippet(title: str, snippet: str, content: str) -> str:
    """正文为空或与标题/摘要明显不匹配时，回退为正确的摘要 snippet。"""
    content_text = str(content or "").strip()
    snippet_text = str(snippet or "").strip()
    if not content_text:
        return snippet_text
    if snippet_text and not content_matches_topic(title, snippet_text, content_text):
        return snippet_text
    return content_text


# DeepScraper 从无标题 URL（纯数字/通用 slug 路径）拼出的“转载/引用”搜索查询
# 没有主题语义，搜索结果会漂移到无关论文；在预留入口直接拒绝。
_REPOST_QUERY_TAIL_RE = re.compile(
    r'^(?:20\d{2}年\s*)?["“”\'「」]?(?P<kw>.+?)["“”\'「」]?\s+'
    r'(?:转载\s+引用\s+摘要|数据\s+要点)$'
)
_GENERIC_URL_SLUG_WORDS = {
    "searchtag", "search", "tag", "tags", "article", "articles", "news", "post",
    "posts", "detail", "details", "html", "htm", "shtml", "pdf", "content",
    "index", "view", "doc", "docs", "page", "report", "reports", "baogao",
    "newsinfo", "info", "show", "list", "ch", "reader", "create_pdf", "asp",
    "a", "p", "id", "hant", "cn", "www", "com",
}


def is_meaningless_repost_query(query: str) -> bool:
    """识别无主题语义的转载搜索查询（如 `"searchtag 27331814" 转载 引用 摘要`）。"""
    match = _REPOST_QUERY_TAIL_RE.match(str(query or "").strip())
    if not match:
        return False
    keywords = re.findall(r"[A-Za-z]+|[\u4e00-\u9fff]+|\d+", match.group("kw"))
    if not keywords:
        return True
    for kw in keywords:
        low = kw.lower()
        if low.isdigit() or low in _GENERIC_URL_SLUG_WORDS:
            continue
        # 带数字的混合 ID（如 1007389440_122014422）
        if re.fullmatch(r"[a-z0-9_]+", low) and any(c.isdigit() for c in low) and len(low) >= 6:
            continue
        return False
    return True


def _shared_to_search_result(r) -> SearchResult:
    """
    转换 shared.search.SearchResult 为调研工具的 SearchResult

    shared模型已合并所有字段，直接映射即可。
    增加 data_type 字段映射。
    """
    from shared.search.models import SourceGrade
    grade_val = r.tier or (r.grade.value if hasattr(r, 'grade') and hasattr(r.grade, 'value') else 'B')
    snippet = getattr(r, 'snippet', '') or ''
    content = r.content or snippet or ""
    if content and snippet and not content_matches_topic(r.title, snippet, content):
        logger.info(f"[主题守卫] 搜索正文与标题/摘要不匹配，回退摘要: {(r.title or '')[:40]}")
        content = snippet
    return SearchResult(
        title=r.title,
        url=r.url,
        content=content,
        source=r.source,
        source_type=r.source_type,
        tier=grade_val,
        llm_score=getattr(r, 'llm_score', 0.0),
        score=getattr(r, 'score', 0.0),
        facts=list(getattr(r, 'facts', [])),
        reliability=getattr(r, 'reliability', 'medium'),
        confidence=getattr(r, 'confidence', 0.0),
        fact_card=getattr(r, 'fact_card', ''),
        data_type=getattr(r, 'data_type', 'unknown'),
        published_date=getattr(r, 'published_date', '') or '',
        searched_at=getattr(r, 'searched_at', '') or '',
        relevance_score=getattr(r, 'relevance_score', 0.0),
        data_density=getattr(r, 'data_density', 0.0),
        score_reason=getattr(r, 'score_reason', ''),
        raw_html=getattr(r, 'raw_html', ''),
        snippet=getattr(r, 'snippet', ''),
        query=getattr(r, 'query', ''),
        claim_nature=getattr(r, 'claim_nature', ''),
        source_group=getattr(r, 'source_group', ''),
        material_id=getattr(r, 'material_id', ''),
    )


DESKTOP_SUPPORTED_PROVIDERS = ("deepseek", "bocha")


def resolve_search_provider(cfg: Optional[dict], route_config: Optional[dict] = None) -> str:
    """决定桌面/GPTR 线使用的搜索 provider：cfg 显式值优先，route 仅作缺省。

    未知/预留名称不使 SearchManager 构造失败：记录 warning 并回退 deepseek，
    保证默认搜索链路始终可用。
    """
    raw = str((cfg or {}).get("search_provider") or "").strip().lower()
    if not raw:
        raw = str((route_config or {}).get("gptr_retriever") or "deepseek").strip().lower()
    if raw in DESKTOP_SUPPORTED_PROVIDERS:
        return raw
    logger.warning("[Provider] 不支持或预留的 search_provider=%r，回退 deepseek", raw)
    return "deepseek"


def build_desktop_search_adapter(provider: str, api_key: str, endpoint: str = ""):
    """构造桌面主搜索适配器。

    必须在调用时经模块全局名解析 DeepSeekAdapter，以保留既有测试对
    ``search_module.DeepSeekAdapter`` 的 monkeypatch 注入。
    """
    if provider == "deepseek":
        return DeepSeekAdapter(api_key, endpoint)
    if provider == "bocha":
        return SharedProviderAdapter("bocha", api_key=api_key)
    raise ProviderNotFoundError(provider)


class PlaywrightEnhancer:
    def __init__(self, enabled: bool = False, cfg: Optional[dict] = None,
                 url_resolver=None):
        self.cfg = cfg or {}
        self.url_resolver = url_resolver
        self.blocked_domains = self.cfg.get("user_domain_blacklist", []) or []
        self.enabled = enabled
        self._playwright = None
        self._browser = None
        self._consecutive_failures = 0
        self._max_failures = max(1, int(self.cfg.get("playwright_max_failures", 3)))
        self._fallback = self._build_fallback()
        self._topic_contexts: Dict[str, tuple] = {}
        self._topic_lock = threading.Lock()

    @staticmethod
    def _topic_url_key(url: str) -> str:
        return _url_identity_key(url)

    def register_topic_context(self, url: str, title: str, snippet: str = "") -> None:
        """登记 URL 对应的标题/摘要，供 extract_article 返回前做主题一致性守卫。"""
        key = self._topic_url_key(url)
        if not key:
            return
        with self._topic_lock:
            self._topic_contexts[key] = (title or "", snippet or "")

    def _lookup_topic_context(self, url: str):
        key = self._topic_url_key(url)
        with self._topic_lock:
            return self._topic_contexts.get(key)

    def _finalize_article(self, url: str, text: str) -> str:
        """抓取正文返回前做主题守卫：与已登记标题/摘要明显不匹配时丢弃。"""
        if not text:
            return text
        context = self._lookup_topic_context(url)
        if context and not content_matches_topic(context[0], context[1], text):
            logger.info(f"[主题守卫] 抓取正文与标题/摘要不匹配，丢弃: {str(url or '')[:80]}")
            return ""
        return text

    def _build_fallback(self):
        """Playwright 连续失败后的 DeepSeek Fetch 兜底。"""
        key = (
            self.cfg.get("search_api_key")
            or self.cfg.get("llm_api_key")
            or os.environ.get("DEEPSEEK_API_KEY", "")
        )
        if not key:
            return None
        try:
            from deep_scraper import DeepSeekFetchAdapter
            return DeepSeekFetchAdapter(
                key,
                self.cfg.get("deepseek_fetch_endpoint", "https://api.deepseek.com/v1/tools/fetch"),
            )
        except Exception as e:
            logger.debug(f"[Playwright] DeepSeek 兜底初始化失败: {e}")
            return None

    def _record_failure(self, reason: str):
        self._consecutive_failures += 1
        logger.debug(
            f"[Playwright] 抓取失败 {self._consecutive_failures}/{self._max_failures}: {reason}"
        )
        if self._consecutive_failures >= self._max_failures and self.enabled:
            self.enabled = False
            logger.warning(
                f"[Playwright] 连续{self._max_failures}次失败，已切换到 DeepSeek Fetch"
            )

    def _check_url(self, url: str):
        try:
            from shared.agent_security import check_fetch_url
            return check_fetch_url(
                url, resolver=self.url_resolver,
                blocked_domains=self.blocked_domains)
        except ImportError:
            # 安全模块缺失时不把 URL 交给本机抓取；外部 Fetch 仍由其服务端负责。
            return False, "URL 安全模块不可用"

    def _deepseek_fetch(self, url: str) -> str:
        if not self._fallback:
            return ""
        allowed, reason = self._check_url(url)
        if not allowed:
            logger.info(f"[Playwright] 外部 Fetch 前 URL 校验拒绝: {reason}")
            return ""
        # 注意：该请求由 DeepSeek 外部服务发起，不代表本机 SSRF 防护覆盖其抓取网络。
        return self._fallback.scrape(url) or ""

    def _init_browser(self):
        if not self.enabled or self._browser:
            return
        try:
            # Replaced by BrowserManager
            from shared.browser_manager import BrowserManager
            self._bm = BrowserManager()
            self._browser = self._bm.ensure_browser()
            if not self._browser:
                raise RuntimeError("浏览器未就绪")
            logger.info("[Playwright] 浏览器已启动")
        except Exception as e:
            self._record_failure(f"启动失败: {e}")

    def extract_article(self, url: str) -> str:
        """智能全文提取——根据域名特征选择最优提取策略。

        策略分层：
        1. 域名特征匹配（知乎/公众号/新闻站/文档站）
        2. 通用CSS选择器（article/main/.content等）
        3. 兜底：body全文
        连续失败达到阈值后，自动切换到 DeepSeek Fetch。
        """
        allowed, reason = self._check_url(url)
        if not allowed:
            logger.info(f"[Playwright] URL 被安全策略拒绝: {reason}")
            return ""
        if not self.enabled:
            return self._finalize_article(url, self._deepseek_fetch(url))
        self._init_browser()
        if not self._browser:
            return self._finalize_article(url, self._deepseek_fetch(url))
        page = None
        blocked_hops: List[str] = []
        try:
            page = self._browser.new_page()
            # 每个浏览器请求/重定向逐跳校验；无法安装守卫时不进行本机渲染抓取。
            from shared.agent_security import install_playwright_url_guard
            blocked_hops = install_playwright_url_guard(
                page, resolver=self.url_resolver,
                blocked_domains=self.blocked_domains)
            page.goto(url, timeout=15000, wait_until="domcontentloaded")

            final_url = getattr(page, "url", "") or url
            final_allowed, final_reason = self._check_url(final_url)
            if not final_allowed:
                logger.info(
                    f"[Playwright] 最终 URL 被安全策略拒绝，停止正文提取: {final_reason}"
                )
                return ""

            # 域名特征匹配 → 选择最优提取策略
            domain_selectors = self._get_domain_selectors(url)
            text = ""
            
            # 先尝试域名特定选择器
            for sel in domain_selectors:
                el = page.query_selector(sel)
                if el:
                    text = el.inner_text()[:10000]
                    if len(text) > 500:
                        logger.debug(f"[Playwright] 域名匹配提取成功: {sel} ({len(text)}字)")
                        break
            
            # 再尝试通用选择器
            if not text or len(text) < 500:
                generic_selectors = ["article", "main", ".post-content", ".article-content",
                                     "#content", ".content", ".entry-content", ".rich_media_content"]
                for sel in generic_selectors:
                    el = page.query_selector(sel)
                    if el:
                        text = el.inner_text()[:10000]
                        if len(text) > 500:
                            logger.debug(f"[Playwright] 通用选择器提取成功: {sel} ({len(text)}字)")
                            break
            
            # 兜底：body全文
            if not text or len(text) < 200:
                text = page.inner_text("body")[:10000]
                logger.debug(f"[Playwright] body兜底提取: {len(text)}字")
            
            if text and len(text) >= 200:
                self._consecutive_failures = 0
                return self._finalize_article(url, text)
            self._record_failure("正文少于200字")
            return self._finalize_article(url, self._deepseek_fetch(url))
        except Exception as e:
            self._record_failure(str(e))
            if blocked_hops:
                logger.info("[Playwright] 请求已被 URL 守卫中止，不走外部 Fetch 兜底")
                return ""
            return self._finalize_article(url, self._deepseek_fetch(url))
        finally:
            if page:
                try:
                    page.close()
                except (RuntimeError, OSError) as e:
                    logger.debug(f"[Playwright] 页面关闭失败: {e}")

    def _get_domain_selectors(self, url: str) -> List[str]:
        """根据URL域名返回特定的CSS选择器列表"""
        url_lower = url.lower()
        
        # 知乎
        if "zhihu.com" in url_lower:
            return [".RichContent-inner", "#root .RichContent", ".Post-RichTextContainer"]
        
        # 微信公众号
        if "mp.weixin.qq.com" in url_lower or "weixin.qq.com" in url_lower:
            return ["#js_content", ".rich_media_content", "#img-content"]
        
        # 36氪
        if "36kr.com" in url_lower:
            return [".article-content", ".articleDetailContent", "article"]
        
        # 虎嗅
        if "huxiu.com" in url_lower:
            return [".article-content", "#article-content", "article"]
        
        # 钛媒体
        if "tmtpost.com" in url_lower:
            return [".post-content", "article", "#content"]
        
        # 新浪财经
        if "sina.com.cn" in url_lower or "finance.sina" in url_lower:
            return ["#artibody", ".article-content", "article"]
        
        # 网易
        if "163.com" in url_lower:
            return [".post_body", "#content", "article"]
        
        # 腾讯新闻
        if "qq.com" in url_lower:
            return ["#Cnt-Main-Article-QQ", ".content-article", "article"]
        
        # 今日头条
        if "toutiao.com" in url_lower or "ixigua.com" in url_lower:
            return [".article-content", "article", "#content"]
        
        # CSDN
        if "csdn.net" in url_lower:
            return ["#content_views", ".blog_container_aside ~ div", "article"]
        
        # 简书
        if "jianshu.com" in url_lower:
            return ["article", "._2rhmJa", "#content"]
        
        # 百度文库/百家号
        if "baijiahao.baidu.com" in url_lower:
            return [".index-module_articleWrap_2Zphx", "article", "#content"]
        
        # 默认：返回空列表，让通用选择器处理
        return []

    def close(self):
        try:
            if hasattr(self, '_bm') and self._bm:
                self._bm.close()
        except (RuntimeError, OSError) as e:
            # 浏览器关闭失败，记录日志但继续清理
            logger.debug(f"[Playwright] 浏览器关闭失败: {e}")
        self._browser = None
        self._playwright = None


class SearchScorer:
    def __init__(self, llm: LLMClient, cfg: dict):
        self.llm = llm
        self.cfg = cfg

    def score_batch(self, results: List[SearchResult], query: str) -> List[SearchResult]:
        """一次调用批量评分前 5 条，避免逐条 LLM 往返拖慢搜索。

        批量调用失败时保留适配器给出的相关度/信源等级，不再退化成 5 次
        串行模型调用；未返回的条目同样保留原评分。
        """
        if not results or not self.llm.available:
            return results

        candidates = results[:5]
        grade_scores = {"S": 9.0, "A": 7.5, "B": 6.0, "C": 4.0}
        for result in candidates:
            if result.llm_score > 0:
                continue
            grade = getattr(result.grade, "value", result.grade) or "B"
            source_score = grade_scores.get(str(grade).upper(), 6.0)
            relevance = min(1.0, max(0.0, float(result.relevance_score or 0)))
            result.llm_score = source_score * 0.6 + (1 + relevance * 9) * 0.4

        items = []
        for index, r in enumerate(candidates, 1):
            items.append({
                "index": index,
                "title": r.title,
                "content": smart_truncate(r.content, 1200),
            })

        prompt = f"""【角色】信息质量评估专家
【任务】一次性评估下列搜索结果的相关性、信息密度与来源可靠性。

【用户查询】{query}
【搜索结果】{json.dumps(items, ensure_ascii=False)}

【输出要求】
- 只输出纯 JSON 对象，不要 Markdown 或解释
- results 必须包含每个输入条目的 index（从 1 开始）
- score 为 1-10 的数字；facts 为 2-4 条来自原文的核心事实
- reliability 只能是 high / medium / low；reason 为一句话理由
- 无法确认的信息不要编造

【标准格式】
{{"results":[{{"index":1,"score":8,"facts":["事实1"],"reliability":"high","reason":"相关且有数据"}}]}}"""

        try:
            raw = self.llm.fast(
                [{"role": "user", "content": prompt}],
                system=AGENT_PROMPTS["evaluator"],
                max_tokens=1000, json_mode=True,
            )
            data = safe_json_loads(raw, {})
            evaluations = data.get("results", []) if isinstance(data, dict) else []
            if isinstance(evaluations, dict):
                evaluations = list(evaluations.values())
            by_index = {}
            for position, evaluation in enumerate(evaluations or [], 1):
                if not isinstance(evaluation, dict):
                    continue
                try:
                    index = int(evaluation.get("index", position))
                except (TypeError, ValueError):
                    index = position
                by_index[index] = evaluation

            for index, r in enumerate(candidates, 1):
                evaluation = by_index.get(index)
                if not evaluation:
                    continue
                try:
                    r.llm_score = min(10.0, max(1.0, float(
                        evaluation.get("score", r.llm_score or 5))))
                except (TypeError, ValueError):
                    pass
                facts = evaluation.get("facts")
                if isinstance(facts, list):
                    r.facts = [str(fact) for fact in facts if fact][:5]
                reliability = evaluation.get("reliability")
                if reliability in ("high", "medium", "low"):
                    r.reliability = reliability
                if evaluation.get("reason"):
                    r.score_reason = str(evaluation["reason"])[:300]
        except Exception as e:
            logger.debug(f"[批量打分失败，保留规则评分] {e}")

        return results

def _extract_plan_key_info(plan_text: str) -> tuple:
    """从plan_text提取调研方向和核心追问，用于注入GPT Researcher。"""
    directions = []
    core_questions = []

    # 提取【建议调研方向】
    dir_match = re.search(r'【建议调研方向】\s*(.+?)(?=【|$)', plan_text, re.DOTALL)
    if dir_match:
        dir_text = dir_match.group(1)
        for line in dir_text.split('\n'):
            line = re.sub(r'^\d+[\.\、\s]*\**', '', line).strip()
            line = re.sub(r'\*+', '', line)
            if len(line) > 10:
                directions.append(line)

    # 提取【核心追问】
    q_match = re.search(r'【核心追问】\s*(.+?)(?=\n\n|$)', plan_text, re.DOTALL)
    if q_match:
        q_text = q_match.group(1)
        for line in q_text.split('\n'):
            line = re.sub(r'^\d+[\.\、\s]*', '', line).strip()
            line = re.sub(r'\*+', '', line)
            if len(line) > 10:
                core_questions.append(line)

    return directions, core_questions


_TIME_ANCHOR_RE = re.compile(r"【\s*时间锚定[^】]*】")
_TASK_BRIEF_SECTION_RE = re.compile(
    r"【\s*(?:用户补充信息|澄清问题自动回答|建议调研方向|核心追问|"
    r"用户对调研计划的修改意见)\s*】?"
)
_PLAN_SECTION_RE = re.compile(
    r"【\s*(?:建议调研方向|核心追问|用户对调研计划的修改意见)\s*】?"
)


def _task_brief(task: str) -> str:
    """只取原始任务主体；澄清问答和计划修改意见不进入搜索构造。"""
    text = _TIME_ANCHOR_RE.sub("", task or "")
    return _TASK_BRIEF_SECTION_RE.split(text, maxsplit=1)[0].strip()


def _task_year_evidence(task: str) -> str:
    """保留原题与用户回答中的年份，排除澄清提问和计划生成内容。"""
    text = _TIME_ANCHOR_RE.sub("", task or "")
    text = _PLAN_SECTION_RE.split(text, maxsplit=1)[0]
    clarify = re.search(r"【\s*澄清问题自动回答\s*】?", text)
    if clarify:
        head = text[:clarify.start()]
        answers = text[clarify.end():]
        # 只删 Q 到对应 A 之间的提问；A 中的统计口径/历史年份仍是用户证据。
        answers = re.sub(
            r"Q\s*[:：].*?(?=\n?\s*A\s*[:：]|$)",
            " ",
            answers,
            flags=re.DOTALL | re.IGNORECASE,
        )
        text = head + " " + answers
    return text


# [Phase3 F1] 三层超深度层简报前缀（planner.build_layer_brief 确定性合成）。
_ULTRA_LAYER_BRIEF_PREFIX = "【超深度子研究简报】"


def _build_enriched_query(refined_task: str, plan_text: str) -> str:
    """构建精简查询——任务主体 + 最多 3 个方向标题，上限 150 字。

    注意：不要把“方向一、xxx、方向二、xxx”这类长句碎片拼进来，
    否则 GPTR 会拿整段任务当搜索词，召回广告页/报告列表页。
    """
    # [Phase3 F1 修复] 超深度层简报是完整子研究指令，必须原样送达 GPTR
    # （服务端 ResearchRequest.query 上限 1000），不得被普通单次 GPTR 的
    # 150 字富化截断；默认 off 路径行为不变。
    for candidate in (refined_task, plan_text):
        text = str(candidate or "").strip()
        if text.startswith(_ULTRA_LAYER_BRIEF_PREFIX) or text.startswith(GPTR_BRIEF_PREFIX):
            return text[:GPTR_QUERY_HARD_LIMIT]
    directions, core_questions = _extract_plan_key_info(plan_text)

    def _clean_direction(d: str) -> str:
        d = (d or "").strip()
        # "方向一：三重监管..."先去掉方向编号，保留真正标题
        m = re.match(r'^方向[一二三四五六七八九十\d]+[、：:.\s]*(.*)$', d)
        if m and m.group(1).strip():
            d = m.group(1).strip()
        head = re.split(r'[：:\n]', d, maxsplit=1)[0].strip()
        # 去掉括号注释，避免查询词被截断在“（”处
        head = re.sub(r'[（(][^）)]*[）)]', '', head).strip()
        return re.sub(r'^\*+|\*+$', '', head).strip()[:16]

    # 任务主体取原始需求，澄清 Q/A 不进入 GPTR 查询。
    task_brief = _task_brief(refined_task)
    task_brief = re.sub(r"\s+", " ", task_brief).strip()
    task_brief = (task_brief or refined_task)[:120].rstrip('。；;，,')
    parts = [task_brief] if task_brief else []
    # 优先取“方向X”标题行，避免把方向下的解释段当成关键词
    dir_titles = [d for d in directions if d.strip().startswith("方向")]
    source = dir_titles or directions
    short_dirs = [s for s in (_clean_direction(d) for d in source[:3]) if s]
    if short_dirs:
        parts.append("；".join(short_dirs))
    elif core_questions:
        parts.append(core_questions[0][:40])
    query = "。".join(parts)
    return query[:150]


def _build_parallel_queries(refined_task: str, plan_text: str, max_queries: int = 3) -> List[str]:
    """基于Plan调研方向拆分多个互补子查询，用于GPTR并行搜索。

    拆分策略：
    - 从plan_text提取【建议调研方向】和【核心追问】
    - 每个方向生成一个独立的子查询（含任务主题+方向+追问）
    - 如果方向不足，用核心追问补充
    - 上限 max_queries 条，每条不超过400字

    Args:
        refined_task: 精炼后的调研任务
        plan_text: Plan文本（含【建议调研方向】和【核心追问】）
        max_queries: 最大子查询数

    Returns:
        子查询列表（1~max_queries条）
    """
    directions, core_questions = _extract_plan_key_info(plan_text)
    task_brief = re.sub(r"\s+", " ", _task_brief(refined_task)).strip()[:150]

    queries = []

    # 策略1：每个调研方向生成一个子查询
    for direction in directions[:max_queries]:
        parts = [task_brief]
        parts.append(f"重点调研：{direction[:100]}")
        # 附加一个相关的核心追问（如果有）
        if core_questions:
            parts.append(f"需回答：{core_questions[0][:60]}")
        query = "。".join(parts)
        queries.append(query[:400])

    # 策略2：方向不足时，用核心追问补充
    if len(queries) < max_queries and core_questions:
        for q in core_questions:
            if len(queries) >= max_queries:
                break
            parts = [task_brief]
            parts.append(f"重点调研：{q[:100]}")
            query = "。".join(parts)
            queries.append(query[:400])

    # 兜底：至少返回一条原始 enriched_query
    if not queries:
        queries.append(_build_enriched_query(refined_task, plan_text))

    return queries


# GPTR 服务熔断（进程级，按 base_url 共享）
# 服务不可达时在冷却期内直接走 DeepSeek 回退，避免每次调研都先等连接失败。
_GPTR_COOLDOWN_SECONDS = 600
_GPTR_HEALTHCHECK_TIMEOUT = 1.5
_GPTR_UNAVAILABLE_UNTIL: Dict[str, float] = {}


class _GPTRServiceUnavailable(Exception):
    """GPTR 服务熔断打开（内部信号，不对外暴露）"""


def _repair_mojibake(text: str) -> str:
    """修复 GPTR 抓取内容常见的 UTF-8→Latin-1 乱码。"""
    if not text:
        return text
    try:
        fixed = text.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text
    cjk = lambda s: len(re.findall(r'[\u4e00-\u9fa5]', s))
    return fixed if cjk(fixed) > cjk(text) else text


# [Phase3 Step9] GPTR 任务配置覆盖允许的最大服务端迭代数（防御性上限）。
_GPTR_MAX_ITERATIONS_CAP = 100


def build_gptr_config_overrides(layer_or_matrix=None) -> dict:
    """把三层计划的 ``gptr_iterations``（G）翻译为 GPTR 服务端 config 覆盖。

    纯函数、无 IO、不读取密钥。``layer_or_matrix`` 接受：

    * 真实 ``int``：直接作为候选 G（bool 被显式拒绝）；
    * ``dict``：读取其 ``gptr_iterations`` 键；
    * ``LayerRunPlan`` / ``MatrixSpec`` 等对象：读取同名属性；
    * ``None`` / 缺失 / 非法（0、负数、bool、字符串、浮点、超过上限）→ ``{}``，
      即「忽略非法值、不新增 max_iterations 键」（计划 Step 9 固定策略）。

    G3-ITER 尚未批准：本函数仅做配置翻译与离线锁定；桌面默认调用恒传 None，
    因此 Phase1/2 的 GPTR 请求 config 快照保持零 diff，也不下发 worker.py。
    [Phase4 Q-ITER 命名澄清] 本函数的 ``gptr_iterations`` 与服务端 GPTR 迭代对应；
    不要与本地 ``execute_search_batches(max_iterations=...)`` / ``local_query_rounds`` 混用。
    """
    value = layer_or_matrix
    if isinstance(value, dict):
        value = value.get("gptr_iterations")
    elif value is not None and not isinstance(value, (int, bool)):
        # LayerRunPlan / MatrixSpec 等对象：只读同名属性，缺失回落 None。
        value = getattr(value, "gptr_iterations", None)

    # bool 是 int 子类，必须先排除（True/False 不是合法迭代数）。
    if isinstance(value, bool) or not isinstance(value, int):
        return {}
    if value <= 0 or value > _GPTR_MAX_ITERATIONS_CAP:
        return {}
    return {"max_iterations": int(value)}


class GPTRResearcherAdapter:
    def __init__(self, cfg: dict, llm: LLMClient, gptr_retriever: str = "deepseek",
                 budget=None, reserve_search=None, execute_reserved_search=None,
                 sanitize_query=None):
        self.cfg = cfg
        self.llm = llm
        self.gptr_retriever = gptr_retriever  # 动态 retriever
        self.query_sanitizer = sanitize_query
        # 仅约束 GPTR 失败后的 DeepSeek 直连回退；HTTP 主研究内部查询数不可知。
        self.budget = budget
        # 主 SearchManager 的统一预留/执行入口；直接独立使用时保留 budget 兼容路径。
        self.reserve_search = reserve_search
        self.execute_reserved_search = execute_reserved_search
        # 可选去重探测，由 SearchManager 注入；未注入时重复项仍由 reserve 拒绝。
        self.query_deduplicator = None
        self.last_call_failed: bool = False  # GPTR+DeepSeek均失败标志
        # GPT-Researcher Service 地址（微服务化）
        self._gptr_base_url = cfg.get("gptr_service_url", "http://127.0.0.1:8000/api/v1")
        self._gptr_client = None
        self._service_proc = None
        self._auto_start_attempted = False
        # [Phase3 Step9 G3-SESSION] 最近一次 GPTR 提交的服务端身份
        # （gptr_task_id/gptr_session_id），由 _research_round 在
        # submit_with_meta 成功后写入；SearchManager.deep_research 读取并并入
        # 恰好一条 call_site="gptr_main" 的 trace record。
        self.last_meta: dict = {}

    def _get_gptr_client(self):
        """延迟导入 HTTP 客户端"""
        if self._gptr_client is None:
            import sys
            gptr_path = self.cfg.get("gptr_service_path", "")
            if gptr_path and gptr_path not in sys.path:
                sys.path.insert(0, gptr_path)
            from gptr_service.client import GPTResearcherClient
            self._gptr_client = GPTResearcherClient(base_url=self._gptr_base_url)
        return self._gptr_client

    def _circuit_open(self) -> bool:
        """熔断是否处于冷却期"""
        return time.monotonic() < _GPTR_UNAVAILABLE_UNTIL.get(self._gptr_base_url, 0.0)

    def _trip_circuit(self, reason: str = "服务不可用") -> None:
        """打开熔断；同一冷却窗口内只记录一条 WARNING"""
        if self._circuit_open():
            return
        _GPTR_UNAVAILABLE_UNTIL[self._gptr_base_url] = (
            time.monotonic() + _GPTR_COOLDOWN_SECONDS
        )
        logger.warning(
            f"[GPTR Service] {reason}（{self._gptr_base_url}），已熔断，"
            f"{_GPTR_COOLDOWN_SECONDS // 60} 分钟内不再尝试"
        )

    def _sanitize_external_query(self, query: str) -> str:
        """GPTR HTTP 与回退查询共用的最后文本闸门；无效时抛 ValueError。"""
        sanitizer = self.query_sanitizer or sanitize_search_query
        result = sanitizer(query)
        if not result.valid:
            logger.info("[查询守卫拒绝] GPTR reason=%s query=%r",
                        result.reason, (query or "")[:160])
            raise ValueError(f"query_guard: {result.reason}")
        return result.query

    def _is_duplicate_query(self, query: str) -> bool:
        if self.query_deduplicator is None:
            return False
        try:
            return bool(self.query_deduplicator(query))
        except Exception:
            return False

    async def _gptr_service_reachable(self) -> bool:
        """TCP 健康检查：短超时内能建立连接即视为可用"""
        from urllib.parse import urlparse
        parsed = urlparse(self._gptr_base_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        writer = None
        try:
            _, writer = await asyncio.wait_for(
                asyncio.open_connection(host, port), timeout=_GPTR_HEALTHCHECK_TIMEOUT
            )
            return True
        except Exception:
            return False
        finally:
            if writer is not None:
                writer.close()
                try:
                    await writer.wait_closed()
                except Exception:
                    pass

    def _start_local_service(self) -> bool:
        """服务未运行时，尝试在后台启动本地 GPTR 服务。"""
        # C1: 仅本机地址才允许自动拉起本地服务；远程地址不得标记为"已尝试启动"
        from urllib.parse import urlparse
        host = (urlparse(self._gptr_base_url).hostname or "").lower()
        if host not in ("127.0.0.1", "localhost", "::1"):
            logger.debug(
                f"[GPTR Service] 远程 GPTR 不自动启动本地服务: {self._gptr_base_url}"
            )
            return False
        if self._auto_start_attempted:
            return False
        self._auto_start_attempted = True
        if not self.cfg.get("gptr_auto_start", True):
            return False

        service_dir = self.cfg.get("gptr_service_path", "") or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "gptr_service"
        )
        main_py = os.path.join(service_dir, "main.py")
        if not os.path.isfile(main_py):
            logger.debug(f"[GPTR Service] 未找到本地服务入口: {main_py}")
            return False

        import subprocess
        import sys
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self._service_proc = subprocess.Popen(
                [sys.executable, "main.py"],
                cwd=service_dir,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
            logger.info(f"[GPTR Service] 本地服务未运行，已在后台启动: {service_dir}")
            atexit.register(self._stop_local_service)
            return True
        except Exception as e:
            logger.warning(f"[GPTR Service] 自动启动失败: {e}")
            return False

    def _stop_local_service(self):
        proc = self._service_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                pass
        self._service_proc = None

    async def _ensure_gptr_available(self) -> bool:
        """统一闸门：冷却期内直接拒绝；否则做一次短超时健康检查"""
        if self._circuit_open():
            return False
        if await self._gptr_service_reachable():
            _GPTR_UNAVAILABLE_UNTIL.pop(self._gptr_base_url, None)
            return True

        # 服务没起来时尝试自动拉起一次，再给启动留出时间
        if self._start_local_service():
            timeout = max(5, int(self.cfg.get("gptr_start_timeout", 20)))
            for _ in range(timeout * 2):
                await asyncio.sleep(0.5)
                if await self._gptr_service_reachable():
                    logger.info("[GPTR Service] 本地服务已就绪")
                    _GPTR_UNAVAILABLE_UNTIL.pop(self._gptr_base_url, None)
                    return True

        self._trip_circuit()
        return False

    def _gptr_task_timeout(self) -> int:
        """骨架开启时提升 GPTR 任务超时，避免检索+写报告超过默认 600s。"""
        try:
            timeout = int(self.cfg.get("gptr_task_timeout", 600) or 600)
        except (TypeError, ValueError):
            timeout = 600
        if self.cfg.get("gptr_skeleton_enabled") is True:
            try:
                skeleton_timeout = int(
                    self.cfg.get("gptr_skeleton_timeout", 1200) or 1200)
            except (TypeError, ValueError):
                skeleton_timeout = 1200
            timeout = max(timeout, skeleton_timeout)
        return timeout

    def _gptr_request_config(self, layer_or_matrix=None) -> dict:
        """构造任务配置；独立搜索 Key 只在显式配置时覆盖服务端凭据。

        [Phase3 Step9] 可选 ``layer_or_matrix`` 提供三层 G 覆盖；默认 None 时
        merge 空 dict，既有 Phase1/2 请求键集合与取值零 diff。
        """
        config = {
            "smart_model": self.cfg.get("plan_model", "deepseek-flash"),
            "fast_model": self.cfg.get("write_model", "deepseek-flash"),
            "strategic_model": self.cfg.get("plan_model", "deepseek-flash"),
            "llm_api_key": self.cfg.get("llm_api_key", ""),
            "llm_base_url": self.cfg.get("llm_base_url", ""),
            "language": self.cfg.get("language", "chinese"),
            "max_search_results": self.cfg.get("max_search_results", 10),
            "search_provider": self.gptr_retriever,
            # GPTR 报告/研究参数（服务端 worker 按任务实例覆盖 researcher.cfg）
            "report_format": self.cfg.get("gptr_report_format", "markdown"),
            "report_source": self.cfg.get("gptr_report_source", "web"),
            "max_iterations": self.cfg.get("gptr_max_iterations", 3),
            "max_subtopics": self.cfg.get("gptr_max_subtopics", 3),
            "deep_research_breadth": self.cfg.get("gptr_deep_research_breadth", 3),
            "deep_research_depth": self.cfg.get("gptr_deep_research_depth", 2),
            "deep_research_concurrency": self.cfg.get("gptr_deep_research_concurrency", 4),
            "temperature": self.cfg.get("gptr_temperature", 0.4),
            "reasoning_effort": self.cfg.get("gptr_reasoning_effort", "medium"),
            "write_report": self.cfg.get("gptr_write_report_enabled") is True,
            "total_words": self.cfg.get("gptr_total_words", 3000),
        }
        if self.gptr_retriever == "bocha":
            search_key = (self.cfg.get("bocha_api_key", "")
                          or os.environ.get("BOCHA_API_KEY", ""))
        else:
            # DeepSeek 线搜索 Key 独立：只取显式搜索 Key，不回退 LLM Key。
            search_key = self.cfg.get("search_api_key", "")
        if search_key:
            config["search_api_key"] = search_key
        # [Phase3 Step9] 仅当三层计划提供合法 G 时加法写入 max_iterations；
        # None/非法 -> {} 不新增键，保证默认请求快照与 Phase1/2 一致。
        config.update(build_gptr_config_overrides(layer_or_matrix))
        # 自定义报告提示词：仅非空时下发（服务端只在 report_type=custom_report 时使用），
        # 空串不新增键，保持既有默认请求快照不变；限长 2000。
        custom_prompt = self.cfg.get("gptr_custom_prompt", "")
        if isinstance(custom_prompt, str):
            try:
                from shared.observability.search_trace import scrub_secret_text
                custom_prompt = scrub_secret_text(custom_prompt)
            except Exception:
                pass
            custom_prompt = custom_prompt.strip()[:2000]
            if custom_prompt:
                config["custom_prompt"] = custom_prompt
        # [Phase6] 尾巴治理开关开启时才请求结构化 artifacts；默认关闭不改请求键。
        if self.cfg.get("gptr_tail_governance_enabled"):
            config["return_artifacts"] = True
        # [GPTR骨架] 仅严格 is True 时联动报告进 artifacts；关闭时零新增键。
        if self.cfg.get("gptr_skeleton_enabled") is True:
            config["write_report"] = True
            config["report_in_artifacts"] = True
            config["return_artifacts"] = True
            config["report_timeout_sec"] = 120
        # [GPTR信源评估] 开关开启时同会话额外生成 resource_report；关闭时零新增键。
        if self.cfg.get("gptr_resource_report_enabled") is True:
            config["resource_report_enabled"] = True
            config["return_artifacts"] = True
            words = self.cfg.get("gptr_resource_report_words", 1200)
            if isinstance(words, bool) or not isinstance(words, int) or not (300 <= words <= 3000):
                words = 1200
            config["resource_report_total_words"] = words
            timeout = self.cfg.get("gptr_resource_report_timeout", 120)
            if isinstance(timeout, bool) or not isinstance(timeout, int) or not (1 <= timeout <= 600):
                timeout = 120
            config["resource_report_timeout_sec"] = timeout
        return config

    def _prepare_gptr_query(self, query: str) -> str:
        """[Phase3 F1] GPTR 查询准备：普通查询走既有 400 字/单行守卫；超深度
        层简报（planner 确定性合成的多行子研究指令）不走普通搜索词闸门，
        但仍做密钥擦洗/控制字符清理并限制在服务端 query 上限 1000 字内。"""
        text = str(query or "").strip()
        if text.startswith(_ULTRA_LAYER_BRIEF_PREFIX) or text.startswith(GPTR_BRIEF_PREFIX):
            try:
                from shared.observability.search_trace import scrub_secret_text
                text = scrub_secret_text(text)
            except Exception:
                pass
            text = "".join(
                ch for ch in text if ord(ch) >= 32 or ch in "\n\t")
            return text[:GPTR_QUERY_HARD_LIMIT]
        return self._sanitize_external_query(query)

    async def _research_round(self, query: str) -> str:
        """通过 GPT-Researcher Service 执行研究（HTTP调用）。
        配置直接透传cfg，避免重复组装。"""
        # [Phase6] 每次调用先清空上次身份/尾巴 meta，避免失败时跨层复用旧 artifacts。
        self.last_meta = {}
        query = self._prepare_gptr_query(query)
        try:
            try:
                client = self._get_gptr_client()
            except Exception as e:
                # C8: 客户端不可导入时同样打开熔断，避免每次调研重复失败
                self._trip_circuit(reason=f"客户端不可用: {e}")
                logger.warning(
                    f"[GPTR Service] 客户端获取失败（{e}），已熔断并回退 DeepSeek Search"
                )
                raise
            # 直接透传cfg中的GPTR相关配置，避免重复组装
            gptr_config = self._gptr_request_config()

            # [Phase3 Step9 G3-SESSION] 取 report + 服务端身份 meta；成功后把
            # task_id/session_id 写回 adapter.last_meta，供 deep_research 并入
            # 恰好一条 gptr_main trace record（Step7 test_gptr_main_* 锁定）。
            # [Phase3 Step10 ruling step10_legacy_compat_ruling.md A2] 旧 client/替身无
            # submit_with_meta 时能力检测回退 HEAD 的 submit -> str 契约，并清空残留 meta。
            # [Phase3 F1 修复] 超深度层简报放宽到服务端上限 1000 字；其余仍 400。
            query_cap = (
                GPTR_QUERY_HARD_LIMIT if (
                    str(query).lstrip().startswith(_ULTRA_LAYER_BRIEF_PREFIX)
                    or str(query).lstrip().startswith(GPTR_BRIEF_PREFIX))
                else 400)
            submit_with_meta = getattr(client, "submit_with_meta", None)
            if callable(submit_with_meta):
                report, gptr_meta = await submit_with_meta(
                    query=query[:query_cap],
                    report_type=self.cfg.get("report_type", "research_report"),
                    tone=self.cfg.get("report_tone", "Objective"),
                    config=gptr_config,
                    timeout=self._gptr_task_timeout(),
                )
                self.last_meta = dict(gptr_meta or {})
            else:
                report = await client.submit(
                    query=query[:query_cap],
                    report_type=self.cfg.get("report_type", "research_report"),
                    tone=self.cfg.get("report_tone", "Objective"),
                    config=gptr_config,
                    timeout=self._gptr_task_timeout(),
                )
                self.last_meta = {}
            return _repair_mojibake(report)
        except Exception as e:
            self.last_meta = {}
            logger.error(f"[GPTR Service] 调用失败: {e}")
            raise

    async def conduct_research(self, plan_text: str, refined_task: str,
                               _trace_ctx: Optional[dict] = None) -> str:  # [Phase3 Step7]
        # 每次检索入口复位失败标志与上次 meta，避免上一次失败污染本次结果
        self.last_call_failed = False
        self.last_meta = {}
        # [Phase3 Step7] 上游身份/阶段 ctx（plan/ultra_plan/substudy/batch/layer），
        # 仅加法透传；None 时回退旧行为。GPTR 托管回退记录统一打 gptr_fallback。
        upstream_trace_ctx = dict(_trace_ctx or {})
        # 构建富含规划信息的查询
        enriched_query = _build_enriched_query(refined_task, plan_text)
        logger.info(f"[GPT Researcher] enriched_query ({len(enriched_query)}字): {enriched_query[:200]}...")

        try:
            # 熔断闸门——服务不可达时直接走回退，不再尝试连接
            if not await self._ensure_gptr_available():
                raise _GPTRServiceUnavailable()

            # 通过 GPT-Researcher Service 执行研究（HTTP调用）
            report = await self._research_round(enriched_query)
            if not report or len(report.strip()) < 200:
                raise RuntimeError(f"GPTR 返回空上下文（{len((report or '').strip())} 字符）")

            # 域名黑名单过滤 —— 标记被屏蔽的源
            filtered_lines = []
            blocked_count = 0
            for line in report.split('\n'):
                is_blocked = False
                for domain in GPTR_DOMAIN_BLACKLIST:
                    if domain in line.lower():
                        is_blocked = True
                        blocked_count += 1
                        break
                if not is_blocked:
                    filtered_lines.append(line)
            if blocked_count > 0:
                logger.info(f"[GPTR黑名单] 过滤 {blocked_count} 条来自文档分享平台的低质量内容")
            return '\n'.join(filtered_lines)

        except _GPTRServiceUnavailable:
            pass  # 熔断已在 _trip_circuit 记录唯一一条 WARNING
        except asyncio.TimeoutError:
            logger.warning("[GPT Researcher] 搜索超时")
        except Exception as e:
            logger.warning(f"[GPT Researcher] 调用失败: {e}")

        # [Phase6] 进入失败/回退路径，清空本轮 meta，避免旧 artifacts 归到当前层。
        self.last_meta = {}
        if not self.cfg.get("gptr_fallback_to_deepseek", False):
            self.last_call_failed = True
            logger.warning(
                "[搜索失败] GPTR 不可用，且未启用 DeepSeek 自动补搜"
                "（gptr_fallback_to_deepseek=False），按搜索失败处理"
            )
            return ""

        logger.info("[回退] 使用 DeepSeek Search 替代 GPT Researcher...")
        keywords = " ".join(re.findall(r'[\u4e00-\u9fa5]{2,6}|[a-zA-Z]{2,20}|20\d{2}', refined_task)[:12])
        queries = [
            f"{keywords} 市场规模 {datetime.now().year}",
            f"{keywords} 竞争格局",
            f"{keywords} 发展趋势",
        ]
        all_res = []
        managed_fallback = bool(self.reserve_search and self.execute_reserved_search)
        # [Phase3 Step7] 回退记录固定 call_site=gptr_fallback（即使上游 ctx 带
        # gptr_main 也覆盖——这是回退出口的独立调用点），其余外键原样继承。
        fallback_trace_ctx = dict(upstream_trace_ctx)
        fallback_trace_ctx["call_site"] = "gptr_fallback"
        fallback_trace_ctx["phase"] = "gptr_fallback"
        # 保留原有适配器构造与可替换性；托管模式只把“预留/计费”交给 SearchManager。
        adapter = DeepSeekAdapter(
            self.cfg.get("search_api_key", "") or self.cfg.get("llm_api_key", ""),
            self.cfg.get("search_api_endpoint", ""),
        )
        for q in queries:
            try:
                q = self._sanitize_external_query(q)
            except ValueError:
                continue
            if managed_fallback:
                if self._is_duplicate_query(q):
                    logger.info("[DeepSeek回退] 重复查询跳过: %s", q[:80])
                    continue
                if not self.reserve_search(q):
                    if self._is_duplicate_query(q):
                        logger.info("[DeepSeek回退] 并发预留后确认重复，跳过: %s", q[:80])
                        continue
                    logger.info("[DeepSeek回退] 预算耗尽或未获预留，停止后续回退查询")
                    break
                try:
                    all_res.extend(self.execute_reserved_search(
                        q, max_results=3, adapter=adapter,
                        _trace_ctx=fallback_trace_ctx,  # [Phase3 Step7]
                    ) or [])
                except Exception as e:
                    logger.debug(f"[DeepSeek回退搜索失败] 查询'{q}': {e}")
                continue

            # 无主管理器的直接 API 旧路径：GPTR 回退查询不占用补搜预算。
            try:
                all_res.extend(adapter.search(q, 3))
            except Exception as e:
                logger.debug(f"[DeepSeek回退搜索失败] 查询'{q}': {e}")

        # 如果 GPTR 和 DeepSeek 回退都失败，标记搜索彻底失败
        if not all_res:
            self.last_call_failed = True
            logger.warning("[搜索失败] GPTR连接失败且 DeepSeek 回退也失败，标记搜索彻底失败")

        return "\n---\n".join([
            f"来源: {r.title} ({r.url})\n{r.content}"
            for r in all_res
        ])

    @staticmethod
    async def _cancel_unfinished_parallel_tasks(client, task_ids, results_map):
        """best-effort 取消未进入终态的并行任务，避免等待结束后留下孤儿。

        已完成/失败/超时/取消（results_map 中包括 None）的任务不再发 DELETE。
        单个取消最多等待 3 秒，任何取消异常都不得覆盖主流程结果或原始异常。
        """
        unfinished = [tid for tid in task_ids if tid not in results_map]
        if not unfinished:
            return

        async def cancel_one(tid):
            try:
                await asyncio.wait_for(client.cancel(tid), timeout=3)
                logger.info(f"[GPTR并行] 已请求取消未完成任务: {tid}")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.debug(f"[GPTR并行] 取消任务失败（忽略）: {tid}: {e}")

        try:
            await asyncio.gather(
                *(cancel_one(tid) for tid in unfinished),
                return_exceptions=True,
            )
        except asyncio.CancelledError:
            logger.warning("[GPTR并行] 调用方取消中断了远端任务取消等待")
            raise

    async def conduct_research_parallel(self, plan_text: str, refined_task: str,
                                         max_queries: int = 3) -> str:
        """并行GPTR搜索——基于Plan方向拆分子查询，并行提交，合并结果。

        与 conduct_research() 的区别：
        - conduct_research: 1个大查询 → 1次GPTR调用（串行）
        - conduct_research_parallel: N个子查询 → N次GPTR调用（并行）

        成本控制：每个子查询的搜索量与原来相当（GPTR内部仍做sub-query拆分），
        总信息量增加但单次搜索更聚焦，整体成本基本不变。

        Args:
            plan_text: Plan文本
            refined_task: 精炼后的调研任务
            max_queries: 最大并行子查询数（默认3）

        Returns:
            合并后的搜索结果文本
        """
        # 与服务不可用熔断共享同一闸门，避免逐个提交子查询再失败
        if not await self._ensure_gptr_available():
            return await self.conduct_research(plan_text, refined_task)

        sub_queries = _build_parallel_queries(refined_task, plan_text, max_queries)

        # 如果只拆出1条查询，退化为普通串行调用
        if len(sub_queries) <= 1:
            return await self.conduct_research(plan_text, refined_task)

        logger.info(f"[GPTR并行] 拆分为 {len(sub_queries)} 个子查询，使用异步提交模式")
        for i, q in enumerate(sub_queries):
            logger.info(f"[GPTR并行] 子查询{i+1}: {q[:120]}...")

        try:
            client = self._get_gptr_client()
        except Exception as e:
            # C8: 客户端不可导入时打开熔断，并直接走串行路径的 DeepSeek 回退
            self._trip_circuit(reason=f"客户端不可用: {e}")
            logger.warning(
                f"[GPTR Service] 客户端获取失败（{e}），已熔断，并行路径回退串行/DeepSeek"
            )
            return await self.conduct_research(plan_text, refined_task)

        # 阶段1: 异步提交所有任务（只提交不等待）
        task_timeout = self._gptr_task_timeout()
        task_ids = []
        try:
            for q in sub_queries:
                try:
                    tid = await client.submit_async(
                        query=self._sanitize_external_query(q)[:400],
                        report_type=self.cfg.get("report_type", "research_report"),
                        tone=self.cfg.get("report_tone", "Objective"),
                        config=self._gptr_request_config(),
                        timeout=task_timeout,
                    )
                    task_ids.append(tid)
                    logger.info(f"[GPTR并行] 子查询已提交: {tid}")
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    logger.warning(f"[GPTR并行] 提交失败（已跳过）: {e}")
        except BaseException:
            # 提交阶段被取消/出现非普通异常时，已创建的任务同样不能遗留。
            await self._cancel_unfinished_parallel_tasks(client, task_ids, {})
            raise

        if not task_ids:
            logger.warning("[GPTR并行] 所有子查询提交均失败，降级到DeepSeek搜索")
            return await self.conduct_research(plan_text, refined_task)

        # 阶段2: 统一轮询等待所有任务完成（单轮询循环，避免多个submit()的HTTP风暴）
        poll_interval = 5
        max_wait = task_timeout + 60  # 客户端等待需长于子任务超时，避免提前放弃
        elapsed = 0
        results_map = {}  # task_id -> result

        try:
            while elapsed < max_wait and len(results_map) < len(task_ids):
                await asyncio.sleep(poll_interval)
                elapsed += poll_interval

                for tid in task_ids:
                    if tid in results_map:
                        continue
                    try:
                        status = await client.get_status(tid)
                        remote_status = status.get("status")
                        if remote_status == "completed":
                            results_map[tid] = _repair_mojibake(status.get("result", ""))
                            logger.info(f"[GPTR并行] 子查询完成: {tid} ({elapsed}s)")
                        elif remote_status in (
                            "failed", "timeout", "queue_timeout", "cancelled"
                        ):
                            error = status.get("error", "未知错误")
                            logger.warning(
                                f"[GPTR并行] 子查询终态失败: {tid}, "
                                f"状态: {remote_status}, 原因: {error}"
                            )
                            results_map[tid] = None  # 标记为失败/已终态
                    except asyncio.CancelledError:
                        raise
                    except Exception as e:
                        logger.debug(f"[GPTR并行] 轮询异常: {tid}: {e}")
        finally:
            # 正常收齐、等待超时、轮询异常或调用方取消都必须清理未终态任务。
            await self._cancel_unfinished_parallel_tasks(
                client, task_ids, results_map
            )

        # 收集成功结果
        valid_results = [r for r in results_map.values() if r and len(r.strip()) > 50]
        if not valid_results:
            logger.warning("[GPTR并行] 所有子查询均失败，降级到DeepSeek搜索")
            return await self.conduct_research(plan_text, refined_task)

        # 域名黑名单过滤（对合并后的整体结果做一次）
        all_text = "\n\n".join(valid_results)
        filtered_lines = []
        blocked_count = 0
        for line in all_text.split('\n'):
            is_blocked = False
            for domain in GPTR_DOMAIN_BLACKLIST:
                if domain in line.lower():
                    is_blocked = True
                    blocked_count += 1
                    break
            if not is_blocked:
                filtered_lines.append(line)
        if blocked_count > 0:
            logger.info(f"[GPTR黑名单] 过滤 {blocked_count} 条来自文档分享平台的低质量内容")

        merged = '\n'.join(filtered_lines)
        logger.info(f"[GPTR并行] 合并完成: {len(valid_results)}/{len(task_ids)} 个子查询成功, "
                     f"总耗时 {elapsed}s, 总长度 {len(merged)} 字")
        return merged


# GPT Researcher 报告拆分素材的约束：
# - 单次输出过大时 LLM 会在 max_tokens 处截断，降低分片输入并限制单次输出条数
# - 整份报告按片覆盖（实测约 2.1-2.4 万字），上限仅作成本兜底
# - 下游 _append_materials 会去重追加、只把前 10 条加入 confirmed，60 条不破坏下游假设
GPTR_PARSE_CHUNK_SIZE = 3000
GPTR_PARSE_MAX_CHARS = 30000
MAX_GPTR_MATERIALS = 60


def _report_source_contexts(raw_report: str) -> Dict[str, str]:
    """从 GPTR 报告文本按 URL 提取 Source 块（Title/Content），作为摘要回退来源。"""
    contexts: Dict[str, str] = {}
    for block in re.split(r"(?im)^\s*source\s*[:：]\s*", raw_report or "")[1:]:
        first_line = block.splitlines()[0] if block.splitlines() else ""
        url = first_line.split("|", 1)[0].strip()
        if not url.lower().startswith(("http://", "https://")):
            continue
        rest = block[len(url):].lstrip(" |\r\n")[:1500]
        key = _url_identity_key(url)
        if key and len(rest) > len(contexts.get(key, "")):
            contexts[key] = rest
    return contexts


def _source_block_snippet(block: str) -> str:
    """从 Source 块提取 Content 摘要（无 Content 标记时取整块）并清理。"""
    match = re.search(r"(?is)content\s*[:：]\s*(.+)$", block or "")
    text = match.group(1) if match else (block or "")
    return re.sub(r"\s+", " ", text).strip()[:500]


def parse_research_to_materials(raw_report: str, llm: LLMClient, plan_model: str,
                                 plan_directions: Optional[List[str]] = None) -> List[Dict]:
    """解析GPT Researcher报告时，利用Plan的调研方向标注素材维度。"""
    directions_hint = ""
    if plan_directions:
        dir_list = "\n".join([f"{i+1}. {d}" for i, d in enumerate(plan_directions[:5])])
        directions_hint = f"""
【调研方向参考】请将每条素材的tags字段标注为对应的方向编号（如"方向1"、"方向2"）：
{dir_list}
"""

    def _looks_truncated(raw: str) -> bool:
        """判断上次输出是否疑似被 max_tokens 截断。"""
        text = (raw or "").strip()
        if not text:
            return False
        if text.endswith("```"):
            text = text[:-3].rstrip()
        return (not text.endswith("]")) or len(raw or "") >= 6000

    def _parse_chunk(chunk: str) -> List[Dict]:
        base_prompt = f"""【任务】将研究报告拆解为结构化素材条目
【原则】每条素材只包含一个核心事实、数据或案例
【跳过】纯导航/菜单/页脚、报告列表页、空白模板、乱码页面直接跳过，不要编造素材
【软文处理】企业官网新闻、招商加盟页、品牌宣传稿不要整篇丢弃：
只提取可核验的事实（主体、动作、数量、时间、价格与政策条款、合作方、门店/城市分布、产品型号），
忽略“万亿蓝海、颠覆行业、独家IP、初心愿景、赋能升级”等评价性话术
【来源判定】claim_nature 只能是以下三种之一：
企业自述 —— 企业官网、招商页、品牌新闻稿、加盟广告
第三方数据 —— 研究机构报告、政府部门、媒体调查、财报、学术论文
未知 —— 无法判断
{directions_hint}

【报告内容】{chunk}

【输出要求】
- 只输出纯JSON数组，不要解释文字
- 每片最多输出约 10 条素材，确保 JSON 数组完整闭合
- 每条素材包含完整字段
- 标准格式：
[
  {{
    "id":"MAT-001",
    "title":"素材标题（概括核心内容）",
    "url":"来源URL",
    "content":"核心事实/数据/案例（100-200字）",
    "tags":["方向1","方向2"],
    "source_type":"report/news/official/promo",
    "claim_nature":"企业自述/第三方数据/未知"
  }}
]"""
        truncated_prev = False
        for attempt in range(2):
            retry_note = ""
            if attempt > 0 and truncated_prev:
                retry_note = (
                    "\n\n【精简重试】上次输出过长被截断，本次请减少输出："
                    "最多输出 5 条素材，每条 content 不超过 80 字，确保输出完整闭合的 JSON 数组。"
                )
            try:
                # 关闭推理预算：实测 deepseek-flash 的 reasoning_tokens 会占用
                # max_tokens 输出配额（最高约 3900/6000），导致正文截断且单次耗时 12-32s。
                raw = llm.plan(
                    [{"role": "user", "content": base_prompt + retry_note}],
                    max_tokens=6000,
                    reasoning_effort="none",
                )
                mats = safe_json_loads(raw, [])
                if isinstance(mats, list) and mats:
                    return mats
                salvaged = salvage_json_array(raw)
                if salvaged:
                    logger.warning(
                        f"[素材解析] 第{attempt+1}次输出疑似被截断，已从残缺JSON恢复 "
                        f"{len(salvaged)} 条完整素材（LLM 返回 {len(raw or '')} 字）"
                    )
                    return salvaged
                truncated_prev = _looks_truncated(raw)
                logger.warning(
                    f"[素材解析] 第{attempt+1}次未得到素材数组（LLM 返回 {len(raw or '')} 字）: {(raw or '')[:120]!r}"
                )
            except (json.JSONDecodeError, TypeError, KeyError, AttributeError) as e:
                logger.debug(f"[素材解析失败] {e}")
                truncated_prev = True
                time.sleep(1)
        return []

    # 分片解析：单片过大时 LLM 输出会被 max_tokens 截断，导致 JSON 解析失败
    report = raw_report or ""
    source_contexts = _report_source_contexts(report)
    all_mats: List[Dict] = []
    for start in range(0, min(len(report), GPTR_PARSE_MAX_CHARS), GPTR_PARSE_CHUNK_SIZE):
        all_mats.extend(_parse_chunk(report[start:start + GPTR_PARSE_CHUNK_SIZE]))

    seen = set()
    url_counts: Dict[str, int] = {}
    cleaned = []
    for m in all_mats:
        if not isinstance(m, dict):
            continue
        key = m.get("title", "") + str(m.get("content", ""))[:50]
        if key in seen:
            continue
        seen.add(key)
        url = str(m.get("url", "") or "").strip()
        if url:
            count = url_counts.get(url, 0) + 1
            url_counts[url] = count
            if count > 1:
                # 同一来源页可产出多条独立事实；给后续条目加唯一片段，
                # 避免入库时被 _material_keys 的 url 键去重吞掉。
                if "#" in url:
                    base, frag = url.split("#", 1)
                    m["url"] = f"{base}#{frag}-gptr-{count}"
                else:
                    m["url"] = f"{url}#gptr-{count}"
        # 主题一致性守卫：正文为空或与标题/来源摘要明显不匹配时，回退为
        # 报告 Source 块中的正确摘要（避免把无关论文正文作为素材）。
        title = str(m.get("title", "") or "").strip()
        content = str(m.get("content", "") or "").strip()
        own_snippet = str(m.get("snippet", "") or "").strip()
        source_snippet = _source_block_snippet(
            source_contexts.get(_url_identity_key(url), ""))
        fallback = own_snippet or source_snippet or title
        if not content:
            m["content"] = fallback
            if fallback:
                logger.info(f"[素材守卫] 素材正文为空，回退来源摘要: {title[:40]}")
        elif not content_matches_topic(title, own_snippet, content):
            logger.info(f"[素材守卫] GPTR素材正文与标题/摘要不匹配，回退摘要: {title[:40]}")
            m["content"] = fallback
        nature = str(m.get("claim_nature", "")).strip()
        m["claim_nature"] = nature if nature in CLAIM_NATURES else CLAIM_UNKNOWN
        cleaned.append(m)
    logger.info(f"[素材解析] 解析出 {len(cleaned)} 条素材")
    return cleaned[:MAX_GPTR_MATERIALS]


# ─── 搜索入口查询守卫 ───────────────────────────────────────────────
# 只做确定性的文本清理/拒绝，不调用模型，也不改写研究主题。查询身份、
# 缓存键、预算预留和实际适配器必须使用同一个清理结果。
QUERY_MAX_CHARS = 400

_QUERY_PROMPT_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"忽略(?:以上|之前|先前).{0,16}(?:指令|提示|规则)|"
        r"系统提示词|system\s+prompt|developer\s+message|"
        r"ignore\s+(?:all\s+)?previous\s+instructions",
        r"只(?:输出|返回|给出|列出).{0,36}(?:JSON|数组|查询|结果|列表|代码)|"
        r"不要(?:解释|说明|添加解释|输出其他)|无需解释",
        r"输出格式为|返回格式为|标准格式\s*[:：]|【输出要求】|"
        r'"query"\s*:|\bquery\s*字段|查询数组|搜索词数组',
        r"根据(?:以下|上述|下列).{0,100}(?:生成|输出|撰写|列出)."
        r"{0,60}(?:查询|搜索|JSON|内容|报告)",
        r"待删除项|删除项清单|逐条标注|"
        r"原文片段\s*[-—–]\s*类型\s*[-—–]\s*处理动作",
        r"(?:检索|搜索|查找)(?:该|本)主题|查询式\s*[:：]|检索式\s*[:：]",
        r"此处填写|请填写|待填写|占位符|placeholder|\bTODO\b|\bTBD\b|"
        r"<(?:主题词|关键词|行业名称|城市名称|query|topic|keyword)[^>]*>|"
        r"\{(?:主题词|关键词|行业名称|城市名称|query|topic|keyword)\}",
    )
]

# 这些是用户对报告口径/章节安排的回答，不是检索主题。只删除明确短语，
# 不删除“全国”“区域”“比较”等可能具有独立检索意义的词。
_QUERY_ORAL_FRAGMENT_PATTERNS = [
    re.compile(pattern)
    for pattern in (
        r"全国口径",
        r"区域(?:仅|只)(?:时|作|做|需|要|简要|简单)?",
        r"(?:简要|简单|粗略)(?:比较|对比|分析)",
        r"(?:不|无需|不用|不需要|不要|无须)"
        r"(?:单独|另|另行)?"
        r"(?:拆(?:分)?|成|设(?:立)?|列(?:出)?)"
        r"(?:为|成)?"
        r"(?:单独)?"
        r"(?:章节|章|小节)",
    )
]

# 仅清理“澄清问句被拼进关键词”的已知连续片段，不把其中的商业词
# （如“投资立项”“决策场景”）设为全局禁用词。
_QUERY_CLARIFY_ECHO_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"(?:【\s*)?澄清问题自动回答(?:\s*】)?",
        r"Q\s*[:：].*?(?=\s+A\s*[:：]|$)",
        r"(?:这份|该|本)?报告?\s*服务什么决策场景"
        r"(?:\s*[（(]\s*投资立项[^）)]*[）)])?"
        r"(?:\s*[，,、]\s*读者是谁)?"
        r"(?:\s*希望以客观事实汇总为主)?"
        r"(?:\s*还是包含判断性结论与策略建议)?",
        r"服务什么决策场景"
        r"(?:\s+投资立项)?"
        r"(?=\s+(?:经销商|渠道|市场|行业|竞争|案例|转化|$))",
    )
]

# 模型可能把“澄清问题自动回答”误提炼成“自动回答工具”。该规则只有在
# 任务上下文确实含结构化澄清问答时启用，避免误伤真实的 AI/客服工具研究。
_QUERY_CLARIFY_TOOL_PHRASE_RE = re.compile(r"自动回答工具")

_QUERY_YEAR_RE = re.compile(r"(?<!\d)(20\d{2})(?!\d)")
_QUERY_YEAR_METRIC_RE = re.compile(
    r"市场规模|规模|增速|增长率|同比增长|份额|市场占比|占有率|排名|排行榜|前十"
)
_QUERY_YEAR_EXEMPT_RE = re.compile(
    r"最新|最近|当前|目前|今年|近\s*\d+\s*年|未来|预测|预计|展望|"
    r"规划|目标|路线图|对比|比较|相较|相比|同比|环比|复合增长|CAGR",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class QuerySanitizeResult:
    query: str
    valid: bool = True
    reason: str = ""
    changed: bool = False
    original: str = ""
    target_year: Optional[int] = None


def _coerce_research_year(value) -> Optional[int]:
    try:
        year = int(value)
    except (TypeError, ValueError):
        return None
    return year if 2000 <= year <= 2100 else None


def extract_research_year(text: str) -> Optional[int]:
    """从任务说明中提取核心研究年份；显式研究动作优先于截止/当前日期。"""
    if not isinstance(text, str) or not text.strip():
        return None
    normalized = unicodedata.normalize("NFKC", text)
    explicit_patterns = (
        r"(?:题目|任务|主题|调研|研究|分析|评估|测算|报告)"
        r"[^。；;\n]{0,24}?(20\d{2})\s*年",
        r"(?:目标|核心|基准|报告|数据|统计|分析)?\s*年份"
        r"\s*[:：为是]?\s*(20\d{2})",
        r"(20\d{2})\s*年\s*(?:度)?"
        r"(?:市场|行业|报告|数据|分析|研究|规模|增速|份额)",
    )
    for pattern in explicit_patterns:
        match = re.search(pattern, normalized)
        if match:
            year = _coerce_research_year(match.group(1))
            if year is not None:
                return year

    # 无显式线索时取第一个不像“当前日期/截止时间”的年份，避免把运行日
    # 当成研究基准年；仍无法判断则返回 None，由调用方保持原查询不变。
    for match in _QUERY_YEAR_RE.finditer(normalized):
        prefix = normalized[max(0, match.start() - 12):match.start()]
        if re.search(r"当前|今天|今日|日期|截止|截至|生成时间", prefix):
            continue
        year = _coerce_research_year(match.group(1))
        if year is not None:
            return year
    return None


def sanitize_search_query(
    query: str,
    *,
    target_year: Optional[int] = None,
    current_year: Optional[int] = None,
    year_drift_action: str = "correct",
    allowed_years=None,
    clarify_context: bool = False,
) -> QuerySanitizeResult:
    """清理并校验一条即将外发的搜索查询。

    - 提示词/示例/占位符、多段说明和超长文本直接拒绝；
    - 明确的用户口语/章节指令从查询中剥离；
    - ``target_year`` 为空时绝不修改年份；设置后也只修正单一、无显式
      时效/预测/比较语义且落在目标年之后近一年窗口的指标查询。
    """
    original = query if isinstance(query, str) else ""
    target = _coerce_research_year(target_year)
    if not isinstance(query, str):
        return QuerySanitizeResult("", False, "not_text", original=original,
                                    target_year=target)

    text = query.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return QuerySanitizeResult("", False, "empty", original=original,
                                    target_year=target)
    if len(text) > QUERY_MAX_CHARS:
        return QuerySanitizeResult("", False, "too_long", original=original,
                                    target_year=target)
    if any(ord(ch) < 32 and ch not in "\n\t" for ch in text):
        return QuerySanitizeResult("", False, "control_char", original=original,
                                    target_year=target)

    lines = [line.strip() for line in text.split("\n") if line.strip()]
    if len(lines) >= 2:
        return QuerySanitizeResult("", False, "multiline_instruction",
                                    original=original, target_year=target)

    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\ufeff", "").replace("\u200b", "")
    text = re.sub(r"\s+", " ", text).strip()

    for pattern in _QUERY_PROMPT_PATTERNS:
        if pattern.search(text):
            return QuerySanitizeResult("", False, "prompt_or_placeholder",
                                        original=original, target_year=target)

    for pattern in _QUERY_ORAL_FRAGMENT_PATTERNS:
        text = pattern.sub("", text)
    for pattern in _QUERY_CLARIFY_ECHO_PATTERNS:
        text = pattern.sub("", text)
    if clarify_context:
        text = _QUERY_CLARIFY_TOOL_PHRASE_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s*[，,；;]{2,}\s*", "，", text)
    text = text.strip(" \t，,；;。")

    if len(text) < 2 or not re.search(r"[\w\u4e00-\u9fff]", text, re.UNICODE):
        return QuerySanitizeResult("", False, "empty_after_clean",
                                    original=original, target_year=target)

    reason = "oral_fragments_stripped" if text != original else ""
    current = _coerce_research_year(current_year or datetime.now().year)
    action = str(year_drift_action or "correct").lower()
    years = [int(y) for y in _QUERY_YEAR_RE.findall(text)]
    explicit_years = set()
    for value in (allowed_years or ()):
        year_value = _coerce_research_year(value)
        if year_value is not None:
            explicit_years.add(year_value)

    if (target and current and action in ("correct", "reject")
            and len(years) == 1
            and years[0] not in explicit_years
            and _QUERY_YEAR_METRIC_RE.search(text)
            and not _QUERY_YEAR_EXEMPT_RE.search(text)):
        year = years[0]
        # 只处理目标年之后、当前年及其后一年内的漂移；更早历史年和
        # 更远的未来预测年保持原样，避免把“最新进展/2030展望”误改。
        if target < year <= min(current + 1, target + 2):
            if action == "reject":
                return QuerySanitizeResult(
                    "", False, "year_drift", original=original,
                    target_year=target,
                )
            text = _QUERY_YEAR_RE.sub(str(target), text, count=1)
            reason = "year_anchored"

    return QuerySanitizeResult(
        query=text,
        valid=True,
        reason=reason,
        changed=text != original,
        original=original,
        target_year=target,
    )


class SearchManager:
    def __init__(self, cfg: dict, llm: LLMClient, cost_callback=None,
                 route: str = "deepseek_standard", budget=None, on_reserve=None,
                 tracer=None):  # [Phase2] 尾部可选 tracer；None 时全部埋点 no-op
        self.cfg = cfg
        self.llm = llm
        self.searched_queries: set = set()
        self._pending_reservations: set = set()
        self._query_lock = threading.RLock()
        self._budget_exempt_depth = 0  # 主搜索/GPTR/批次阶段不占用补搜预算
        self.cost_callback = cost_callback  # 成本统计回调函数
        self._search_count = 0  # 搜索次数统计
        # 可选 ResearchState（或等价预算对象）；None 表示不限制，保持旧调用兼容。
        self.budget = budget
        self.on_reserve = on_reserve
        self.tracer = tracer  # [Phase2] None 时 _trace_search 立即 return，搜索行为逐字不变
        # 默认 None：未接任务上下文时绝不自动改年份。主流程可在任务
        # 确认后调用 set_research_context(refined_task/raw_task)。
        self._target_year = _coerce_research_year(cfg.get("research_year"))
        self._year_context_explicit = self._target_year is not None
        self._allowed_query_years = set()
        self._has_clarification_context = False
        self._clarify_tool_topic_protected = False
        self.year_drift_action = str(cfg.get("year_drift_action", "correct"))

        # 路由配置
        self.route = route
        self.route_config = RouteDispatcher.get_route(route)
        # Provider 显式配置优先于 route；默认解析为 deepseek，保持历史行为。
        self.search_provider = resolve_search_provider(cfg, self.route_config)
        self.gptr_retriever = self.search_provider

        # 初始化搜索缓存（统一使用shared版本，7天TTL）
        from shared.search.cache import SearchCache
        cache_dir = None
        output_dir = cfg.get("output_dir", "")
        if output_dir:
            cache_dir = os.path.join(output_dir, ".cache")
        self.cache = SearchCache(
            enabled=cfg.get("enable_search_cache", True),
            ttl_days=7,
            max_items=cfg.get("search_cache_max_items", 1000),
            cache_dir=cache_dir,
        )

        self.adapters: List[BaseSearchAdapter] = []
        self.search_failure: bool = False  # 搜索彻底失败标志（GPTR+DeepSeek均失败）

        # 按解析后的 provider 装配唯一主搜索适配器（默认 deepseek，行为保持）。
        if self.search_provider == "bocha":
            provider_key = cfg.get("bocha_api_key", "") or os.environ.get("BOCHA_API_KEY", "")
            provider_endpoint = ""
        else:
            provider_key = cfg.get("search_api_key", "") or cfg.get("llm_api_key", "")
            provider_endpoint = cfg.get("search_api_endpoint", "")
        self.adapters.append(build_desktop_search_adapter(
            self.search_provider, provider_key, provider_endpoint,
        ))
        for adapter in self.adapters:
            adapter.query_sanitizer = self.sanitize_query

        self.parallel_search = True

        self.scorer = SearchScorer(llm, cfg)
        self.enhancer = PlaywrightEnhancer(cfg.get("enable_browser_enhance", False), cfg)
        self.gptr = GPTRResearcherAdapter(
            cfg, llm, self.gptr_retriever, budget=budget,
            reserve_search=self._reserve_gptr_query,
            execute_reserved_search=self.search_reserved,
            sanitize_query=self.sanitize_query,
        )
        self.gptr.query_deduplicator = self.should_skip

    def _reserve_gptr_query(self, query: str) -> bool:
        """GPTR 主研究/回退查询不占用补搜预算。"""
        with self.supplement_budget_exempt():
            return self.reserve_external_query(query)

    def _report_cost(self, num_calls: int = 1):
        """报告搜索成本"""
        self._search_count += num_calls
        if self.cost_callback:
            try:
                self.cost_callback(num_calls)
            except Exception as e:
                # 成本统计是旁路：任意回调异常都不得中断已预留的真实搜索，
                # 也不能让调用方误以为请求未发出而重试/重复预留。
                logger.warning(f"[成本回调失败] {e}")

    @property
    def target_year(self) -> Optional[int]:
        return self._target_year

    @target_year.setter
    def target_year(self, value):
        self._target_year = _coerce_research_year(value)
        self._year_context_explicit = value is not None

    @property
    def research_year(self) -> Optional[int]:
        return self._target_year

    @research_year.setter
    def research_year(self, value):
        self.target_year = value

    def set_research_context(self, task: str = "", *, target_year=None,
                             research_year=None) -> Optional[int]:
        """设置任务核心年份；返回最终目标年份（无法识别时为 None）。

        主 agent 可在澄清完成后调用 ``set_research_context(refined_task)``，
        或显式传 ``target_year=2025``。重复调用以最后一次显式设置为准。
        """
        explicit = target_year if target_year is not None else research_year
        explicit_year = _coerce_research_year(explicit)
        year_evidence = _task_year_evidence(task or "")
        inferred_year = extract_research_year(year_evidence) if explicit is None else None
        year = explicit_year or inferred_year
        self._target_year = year
        self._year_context_explicit = explicit_year is not None
        self._has_clarification_context = bool(re.search(
            r"【\s*(?:澄清问题自动回答|用户补充信息)", task or ""
        ))
        # 原题、用户补充或澄清 A 明确研究“自动回答工具”时，不得把它
        # 当成澄清 Q 标记的派生词；澄清 Q 本身已从证据中排除。
        self._clarify_tool_topic_protected = (
            "自动回答工具" in year_evidence
        )
        # 仅从任务推断年份时，原题与用户回答明确写出的其他年份视为有依据；
        # 澄清提问中的预测区间不是用户对研究年份的确认，不能豁免年份锚定。
        self._allowed_query_years = (
            {int(y) for y in _QUERY_YEAR_RE.findall(year_evidence)}
            if inferred_year is not None else set()
        )
        return year

    def sanitize_query(self, query: str) -> QuerySanitizeResult:
        result = sanitize_search_query(
            query,
            target_year=self.target_year,
            year_drift_action=self.year_drift_action,
            allowed_years=(None if self._year_context_explicit
                           else self._allowed_query_years),
            clarify_context=(self._has_clarification_context
                             and not self._clarify_tool_topic_protected),
        )
        # 主搜索、GPTR、预留、缓存和去重共用同一补年规则。不能只给
        # “规模/份额”等指标词补年，否则“竞争格局”会在不同入口形成两个身份。
        if (result.valid and (self.target_year or datetime.now().year)
                and not _QUERY_YEAR_RE.search(result.query)
                and not _QUERY_YEAR_EXEMPT_RE.search(result.query)):
            query_year = self.target_year or datetime.now().year
            result = QuerySanitizeResult(
                query=f"{query_year}年 {result.query}",
                valid=True,
                reason="target_year_added",
                changed=True,
                original=result.original,
                target_year=self.target_year,
            )
        return result

    def _invalid_query(self, result: QuerySanitizeResult, *, prefix: str) -> bool:
        if result.valid:
            return False
        logger.info("[查询守卫拒绝] %s reason=%s query=%r",
                    prefix, result.reason, (result.original or "")[:160])
        return True

    def should_skip(self, query: str) -> bool:
        result = self.sanitize_query(query)
        if not result.valid:
            return False
        return normalize_query(result.query) in self.searched_queries

    def mark_searched(self, query: str):
        result = self.sanitize_query(query)
        if not result.valid:
            return
        with self._query_lock:
            self.searched_queries.add(normalize_query(result.query))

    def _allow_external_query(self, query: str) -> bool:
        """所有付费/外部查询的统一安全边界；防护不可用即拒绝。"""
        if not _SECURITY_AVAILABLE:
            logger.error("[AgentSecurity] 安全模块不可用，拒绝外部搜索")
            return False
        try:
            guard = get_security_guard()
            allowed, reason, _audit_info = guard.govern_search(
                query, agent_id="research")
            if not allowed:
                logger.warning(f"[AgentSecurity] 搜索被阻止: {reason}")
            return bool(allowed)
        except Exception as e:
            logger.error(f"[AgentSecurity] 检查异常，拒绝外部搜索: {e}")
            return False

    @contextmanager
    def supplement_budget_exempt(self):
        """主搜索/GPTR/批次阶段不占用补搜预算（仅补搜环节扣减预算）。

        使用实例级计数而不是线程局部，确保 GPTR/批次内部线程池中的
        外部查询预留同样豁免；补搜阶段退出上下文后恢复计费。
        """
        with self._query_lock:
            self._budget_exempt_depth = int(
                getattr(self, "_budget_exempt_depth", 0) or 0) + 1
        try:
            yield
        finally:
            with self._query_lock:
                self._budget_exempt_depth = max(
                    0, int(getattr(self, "_budget_exempt_depth", 0) or 0) - 1)

    def reserve_external_query(self, query: str, require_token: bool = True,
                               already_checked: bool = False) -> bool:
        """为任意外部查询做原子去重、预算预留和崩溃持久化。

        成功返回 True 后，调用方必须使用 ``search_reserved`` 执行一次，
        或自行保证只执行一次外部请求。查询同时进入 ``searched_queries``，
        因此崩溃/异常/空结果均不会通过重试再次执行或退费。
        主搜索/GPTR/批次阶段通过 ``supplement_budget_exempt`` 豁免预算扣减。
        """
        if is_meaningless_repost_query(query):
            logger.info("[查询守卫拒绝] 预留拒绝 reason=meaningless_repost_keywords query=%r",
                        str(query or "")[:160])
            return False
        result = self.sanitize_query(query)
        if self._invalid_query(result, prefix="预留拒绝"):
            return False
        query = result.query
        if not already_checked and not self._allow_external_query(query):
            return False
        normalized = normalize_query(query)
        with self._query_lock:
            if normalized in self.searched_queries:
                return False
            budget = self.budget
            exempt = int(getattr(self, "_budget_exempt_depth", 0) or 0) > 0
            if budget is not None and not exempt:
                if hasattr(budget, "reserve_budget"):
                    reserved = budget.reserve_budget(1)
                else:
                    # 兼容只实现 consume_budget 的轻量预算对象。
                    reserved = 1 if budget.consume_budget(1) else 0
                if not reserved:
                    return False
            self.searched_queries.add(normalized)
            if require_token:
                self._pending_reservations.add(normalized)
            callback = self.on_reserve
            if callback and not exempt:
                try:
                    # 在同一临界区按预留顺序落盘，避免旧快照后写覆盖新预算。
                    callback(query)
                except Exception:
                    # 持久化失败不能退款或移除已搜标记；调用方仍可继续已付费查询。
                    logger.debug("[搜索预算] 预留后持久化回调失败", exc_info=True)
        return True

    def reserve_search(self, query: str) -> bool:
        """``reserve_search(query) -> bool`` 回调命名别名，供 DeepScraper 接线。"""
        return self.reserve_external_query(query)

    # 保留 engine 已接线的旧私有名称；外部回退随后调用 search_reserved 消费令牌。
    def _reserve_external_search(self, query: str) -> bool:
        return self.reserve_external_query(query)

    def _claim_reserved_query(self, query: str) -> bool:
        normalized = normalize_query(query)
        with self._query_lock:
            if normalized not in self._pending_reservations:
                return False
            self._pending_reservations.remove(normalized)
            return True

    def search_reserved(self, query: str, max_results: int = 3,
                        score_results: bool = False, adapter=None,
                        tracer=None, _trace_ctx: Optional[dict] = None) -> List[SearchResult]:
        """执行已经由 reserve_external_query 预留的查询，不再次扣费/去重。

        用于 GPTR 回退、深度转载等外部搜索路径。适配器异常被记录并返回空列表，
        与主搜索一致：预留成功后的失败不退款、不允许同查询自动重试。

        [Phase3 Step7] 加法埋点：成功/空/异常/预留拒绝四个出口各恰好写一条
        trace record（默认 call_site="reserved"，可由 ``_trace_ctx`` 覆盖为
        gptr_fallback/deep_scraper_external 等）；tracer 为 None（含 self.tracer
        也为空）时全部 no-op，行为与旧实现逐字一致。
        """
        started = time.perf_counter()
        ts_started = datetime.now().isoformat()
        trace_ctx = dict(_trace_ctx or {})
        trace_ctx.setdefault("call_site", "reserved")
        active_tracer = tracer if tracer is not None else getattr(self, "tracer", None)

        def _emit(outcome: str, *, results=None, guard_reason: str = "",
                  error_type: str = "") -> None:
            self._trace_search(
                query, outcome=outcome, started=started, ts_started=ts_started,
                results=results, ctx=trace_ctx, guard_reason=guard_reason,
                error_type=error_type, tracer_override=active_tracer,
            )

        result = self.sanitize_query(query)
        if self._invalid_query(result, prefix="预留执行拒绝"):
            _emit("blocked", guard_reason=getattr(result, "reason", "invalid_query"))
            return []
        query = result.query
        if not self._claim_reserved_query(query):
            logger.warning("[预留搜索] 查询未预留、已执行或重复执行，拒绝: %s", query[:100])
            _emit("blocked", guard_reason="not_reserved_or_already_consumed")
            return []
        self._report_cost(1)
        all_results: List[SearchResult] = []
        adapters = [adapter] if adapter is not None else self.adapters
        last_error_type = ""
        for active_adapter in adapters:
            try:
                res = active_adapter.search(query, max_results)
                if res:
                    all_results.extend(res)
                    break
            except Exception as e:
                # P2-2：仅暂存异常类名，异常消息不入 trace（可能含请求细节/密钥）。
                last_error_type = type(e).__name__
                logger.warning(f"[预留搜索适配器错误] {e}")
        if not all_results:
            _emit(
                "error" if last_error_type else "empty_results",
                error_type=last_error_type,
            )
            return []
        deduped = []
        seen = set()
        for r in all_results:
            key = r.url + r.title
            if key and key not in seen:
                seen.add(key)
                deduped.append(r)
        if score_results and self.llm.available:
            deduped = self.scorer.score_batch(deduped, query)
        final_results = deduped[:max_results]
        _emit("success", results=final_results)
        return final_results

    def search_external(self, query: str, max_results: int = 3,
                        tracer=None, _trace_ctx: Optional[dict] = None) -> List[SearchResult]:
        """一步完成预留与执行，供深度转载的 search_fallback 回调使用。

        [Phase3 Step7] 加法埋点：预留拒绝出口写一条 call_site="external" 的
        blocked record；预留成功后的唯一执行 record 由 search_reserved 写出
        （ctx 默认 call_site="external"），因此每次 search_external 调用恰好一条。
        """
        started = time.perf_counter()
        ts_started = datetime.now().isoformat()
        trace_ctx = dict(_trace_ctx or {})
        trace_ctx.setdefault("call_site", "external")
        active_tracer = tracer if tracer is not None else getattr(self, "tracer", None)
        if not self.reserve_external_query(query):
            self._trace_search(
                query, outcome="blocked", started=started, ts_started=ts_started,
                ctx=trace_ctx, guard_reason="reserve_denied",
                tracer_override=active_tracer,
            )
            return []
        return self.search_reserved(
            query, max_results=max_results,
            tracer=active_tracer, _trace_ctx=trace_ctx,
        )

    def _trace_search(self, query, *, outcome, started, ts_started,
                      results=None, ctx=None, guard_reason="", error_type="",
                      tracer_override=None, gptr_session_id=""):  # [Phase2]
        """Phase 2 Stage B：把一次 search 出口记录到可选 tracer。

        tracer 为 None（默认）时立即返回；任何记录/序列化异常都被吞掉并仅
        debug 留痕——追溯旁路绝不影响搜索主流程。传给 tracer.record 的键严格
        限定为 SearchCallRecord 已定义字段（计划 §3.5 第 2 点完整键集合）。

        [Phase3 Step7] 加法形参：
        - ``tracer_override``：search_reserved/search_external 显式注入的 tracer，
          None 时回退 ``self.tracer``（旧调用零变化）；
        - ``gptr_session_id``：GPTR 主 run 身份写回；
        - ctx 内 ``plan_id`` 非空时作为显式外键透传（否则沿用 tracer 绑定值）。
        """
        tracer = tracer_override if tracer_override is not None else getattr(self, "tracer", None)
        if tracer is None:
            return
        try:
            ctx = ctx or {}
            mats = []
            for r in (results or []):
                mid = getattr(r, "material_id", "") or ""
                if mid:
                    mats.append(mid)
            record_fields = dict(
                query=(query or "")[:500],
                outcome=outcome,
                guard_reason=guard_reason,
                error_type=error_type,
                ts_started=ts_started,
                ts_ended=datetime.now().isoformat(),
                latency_ms=(time.perf_counter() - started) * 1000.0,
                requested_provider=(
                    ctx.get("requested_provider")
                    or getattr(self, "search_provider", "") or ""
                ),
                effective_provider=(
                    ctx.get("effective_provider")
                    or ("cache" if outcome == "cache_hit"
                        else getattr(self, "search_provider", "") or "")
                ),
                result_count=len(results or []),
                material_ids=mats,
                batch_index=ctx.get("batch_index"),
                iteration=ctx.get("iteration"),
                batch_id=ctx.get("batch_id", ""),
                substudy_id=ctx.get("substudy_id", ""),  # [Phase3 Step5] ss_ 外键加法透传
                need_id=ctx.get("need_id", ""),  # [Phase4] 缺口账本 need_id 加法透传（缺省空串）
                call_site=ctx.get("call_site", "SearchManager.search"),
                phase=ctx.get("phase", ""),
                gptr_session_id=gptr_session_id or ctx.get("gptr_session_id", ""),
            )
            # 仅当上游 ctx 显式携带非空 plan_id 时覆盖 tracer 绑定默认值，
            # 避免空串以 setdefault 语义阻断 tracer.bind_plan 的既有行为。
            if ctx.get("plan_id"):
                record_fields["plan_id"] = ctx["plan_id"]
            tracer.record(**record_fields)
        except Exception:
            logger.debug("[search_trace] 记录失败(不影响搜索)", exc_info=True)

    def search(self, query: str, max_results: int = 5, score_results: bool = True,
               enhance_top: int = 0, aggressive: bool = False,
               _trace_ctx: Optional[dict] = None) -> List[SearchResult]:  # [Phase2] 尾部可选追溯上下文
        # [Phase2] 时间采集仅在注入 tracer 时进行：默认 None 下零额外调用，
        # 也兼容既存测试把 search_module.datetime 换成只实现 .now().year 的轻量 fake。
        _trace_started = time.perf_counter() if getattr(self, "tracer", None) is not None else 0.0
        _trace_ts0 = datetime.now().isoformat() if getattr(self, "tracer", None) is not None else ""
        result = self.sanitize_query(query)
        if not result.valid:
            if result.reason == "empty":
                logger.info("[空查询跳过] 不调用搜索适配器，不消耗预算")
            else:
                self._invalid_query(result, prefix="搜索拒绝")
            self._trace_search(query, outcome="invalid_query", started=_trace_started,
                               ts_started=_trace_ts0, ctx=_trace_ctx,
                               guard_reason=getattr(result, "reason", ""))  # [Phase2]
            return []

        query = result.query

        # 即使命中缓存也先执行查询安全治理：策略变更后不得继续外放旧结果。
        if not self._allow_external_query(query):
            self._trace_search(query, outcome="guard_blocked", started=_trace_started,
                               ts_started=_trace_ts0, ctx=_trace_ctx)  # [Phase2]
            return []

        # 缓存读取发生在预算预留之前：命中缓存没有外部搜索请求，
        # 同一会话的重复查询也应返回缓存结果，而不是被去重成空列表。
        # 超长查询多为任务原文碎片，缓存结果不可靠，直接走真实搜索。
        cache_context = {
            "adapters": [getattr(a, "name", type(a).__name__) for a in self.adapters],
            "max_results": int(max_results),
            "score_results": bool(score_results and self.llm.available),
            "aggressive": bool(aggressive),
        }
        cached_results = (self.cache.get(query, context=cache_context)
                          if len(query) <= 50 else None)
        if cached_results is not None:
            results = [SearchResult.from_dict(r) for r in cached_results][:max_results]
            register_topic = getattr(self.enhancer, "register_topic_context", None)
            if callable(register_topic):
                for r in results:
                    register_topic(r.url, r.title, r.snippet)
            logger.info(f"[缓存命中] {query[:50]}... ({len(results)}条结果)")
            self._trace_search(query, outcome="cache_hit", started=_trace_started,
                               ts_started=_trace_ts0, results=results,
                               ctx=_trace_ctx)  # [Phase2]
            return results

        with self._query_lock:
            already_searched = self.should_skip(query)
        if already_searched:
            logger.info(f"[去重跳过] {query}")
            self._trace_search(query, outcome="dedup_skip", started=_trace_started,
                               ts_started=_trace_ts0, ctx=_trace_ctx)  # [Phase2]
            return []

        original_query = query

        if not self.reserve_external_query(query, require_token=False,
                                           already_checked=True):
            logger.info(f"[去重或预算不足跳过] {query[:80]}")
            self._trace_search(query, outcome="budget_skip", started=_trace_started,
                               ts_started=_trace_ts0, ctx=_trace_ctx)  # [Phase2]
            return []

        # 预留成功即视为即将发生一次外部查询；后续空结果/异常不退费。
        self._report_cost(1)
        all_results: List[SearchResult] = []
        # [P2-2 评审修复] 记录本查询最近一个适配器异常的**类型名**（仅类名，
        # 严禁 str(e)：异常消息可能含 URL/header/key 片段），供空结果归因。
        last_error_type = ""

        # 并行搜索（free/all模式同时调用多源）
        if self.parallel_search and len(self.adapters) > 1:
            with ThreadPoolExecutor(max_workers=len(self.adapters)) as ex:
                futures = {ex.submit(adapter.search, query, max_results): adapter for adapter in self.adapters}
                for fut in as_completed(futures):
                    try:
                        res = fut.result()
                        if res:
                            all_results.extend(res)
                    except Exception as e:
                        last_error_type = type(e).__name__
                        logger.debug(f"[并行搜索错误] {e}")
        else:
            for adapter in self.adapters:
                try:
                    res = adapter.search(query, max_results)
                    if res:
                        all_results.extend(res)
                        break
                except Exception as e:
                    last_error_type = type(e).__name__
                    logger.warning(f"[搜索适配器错误] {e}")

        if not all_results:
            # [P2-2] 捕获过适配器异常的空批记 error + error_type（仅类型名）；
            # 无异常的合法空结果仍为 empty_results（保持原受控字面量语义）。
            if last_error_type:
                logger.info(f"[搜索无结果且适配器异常] {query} type={last_error_type}")
                self._trace_search(query, outcome="error", error_type=last_error_type,
                                   started=_trace_started, ts_started=_trace_ts0,
                                   ctx=_trace_ctx)  # [Phase2/P2-2]
            else:
                logger.info(f"[搜索无结果] {query}")
                self._trace_search(query, outcome="empty_results", started=_trace_started,
                                   ts_started=_trace_ts0, ctx=_trace_ctx)  # [Phase2]
            return []

        seen = set()
        deduped = []
        for r in all_results:
            key = r.url + r.title
            if key and key not in seen:
                seen.add(key)
                deduped.append(r)

        if score_results and self.llm.available:
            deduped = self.scorer.score_batch(deduped, query)

        # 登记 URL → 标题/摘要，供 enhancer 在后续抓取（含引擎深度增强）时做主题守卫
        register_topic = getattr(self.enhancer, "register_topic_context", None)
        if callable(register_topic):
            for r in deduped:
                register_topic(r.url, r.title, r.snippet)

        if enhance_top > 0 and self.enhancer.enabled:
            for r in deduped[:enhance_top]:
                if r.reliability == "high" and len(r.content) < 1000:
                    extra = self.enhancer.extract_article(r.url)
                    if extra:
                        if content_matches_topic(r.title, r.snippet, extra):
                            r.raw_html = extra
                            r.content = smart_truncate(extra, 2500)
                        else:
                            logger.info(
                                f"[主题守卫] 抓取正文与标题/摘要不匹配，不覆盖: {(r.title or '')[:40]}"
                            )
                            if not (r.content or "").strip():
                                r.content = r.snippet or ""

        if aggressive:
            top_k = self.cfg.get("aggressive_filter_top_k", 3)
            deduped = deduped[:top_k]

        deduped.sort(key=lambda x: x.llm_score, reverse=True)
        # 搜索预处理层
        deduped = self._preprocess_results(deduped)
        
        # 保存到缓存（将SearchResult序列化为dict）
        if deduped:
            cache_data = [r.to_dict() for r in deduped]
            # original_query 已完成清理；年份自动补全不进入缓存身份，
            # 避免跨年度复用旧缓存，也让“清理前变体”命中同一键。
            self.cache.set(original_query, cache_data, context=cache_context)

        # 按请求上限截断，避免适配器返回超过 max_results 条（缓存保留完整集）
        final_results = deduped[:max_results]  # [Phase2] 提取最终返回的同一列表供追溯
        self._trace_search(query, outcome="success", started=_trace_started,
                           ts_started=_trace_ts0, results=final_results,
                           ctx=_trace_ctx)  # [Phase2]
        return final_results

    def multi_search(self, queries: List[str], max_results: int = 3,
                     workers: int = 5, aggressive: bool = False,
                     _trace_ctx: Optional[dict] = None) -> List[SearchResult]:  # [Phase2] 尾部可选追溯上下文
        all_res: List[SearchResult] = []
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futures = {ex.submit(self.search, q, max_results, True, 1, aggressive,
                                 _trace_ctx=_trace_ctx): q for q in queries}  # [Phase2] 向每个 search 透传 ctx
            for fut in as_completed(futures):
                try:
                    res = fut.result()
                    if res:
                        # 标注每条结果的来源查询词，供溯源表使用
                        q = futures[fut]
                        for r in res:
                            r.query = q
                        all_res.extend(res)
                except Exception as e:
                    logger.warning(f"[并行搜索错误] {e}")

        seen = set()
        deduped = []
        for r in all_res:
            key = r.url + r.title
            if key and key not in seen:
                seen.add(key)
                deduped.append(r)
        deduped.sort(key=lambda x: x.llm_score, reverse=True)
        return deduped

    def execute_search_batches(self, batches: List[Dict], max_iterations: int = 1) -> List[SearchResult]:
        """分批×迭代搜索矩阵。每批执行max_iterations轮，每轮基于前一轮结果细化查询。
        TERMINATE信息饱和度检测——新增素材信息增量低于阈值时提前停止。

        [Phase4 Q-ITER 命名澄清] 形参 ``max_iterations`` 是**本地批内查询扩展轮数**
        （对应计划模型 ``local_query_rounds``）；与服务端 GPTR 内部研究迭代
        ``gptr_iterations``（gptr_service worker 侧 MAX_ITERATIONS）不是同一语义，
        不共用默认值。G4-QITER 保守默认：仅命名澄清，不改形参默认/缺省/worker。"""
        max_iterations = int(max_iterations)  # 防护：确保整数类型
        all_results: List[SearchResult] = []
        for batch_idx, batch in enumerate(batches):
            queries = batch.get("queries", [])
            max_results = batch.get("max_results", 5)
            desc = batch.get("description", f"批次{batch_idx+1}")
            # [P1-2 契约] 可选稳定批次身份透传：调用方（未来 Phase3 Q-MAP 后的
            # engine，或测试/脚本）可在批 dict 显式提供 PlanBatch.batch_id（pb_）；
            # 旧形态批 dict 无此键时为 ""，执行批次来源与调用次数完全不变。
            batch_id = batch.get("batch_id", "") or ""

            batch_results: List[SearchResult] = []
            prev_result_count = 0
            low_gain_streak = 0  # 连续低增量计数

            for iteration in range(max_iterations):
                if iteration == 0:
                    current_queries = queries
                else:
                    # 第2+轮迭代——基于前一轮结果，LLM生成细化查询
                    if not batch_results:
                        break
                    current_queries = self._generate_refined_queries(
                        queries[0] if queries else "",
                        batch_results,
                        iteration + 1
                    )
                    if not current_queries:
                        break

                iter_label = f"迭代{iteration+1}/{max_iterations}" if max_iterations > 1 else ""
                logger.info(f"[搜索批次] {desc}{iter_label}: {len(current_queries)}个查询")
                # [Phase2/P1-2] 批次/迭代/稳定身份显式上下文：
                # batch_index 为执行矩阵 0 基序号（见 SearchCallRecord 契约注释）；
                # batch_id 为调用方可选透传的 pb_ 稳定键，缺省 ""。
                # [P3-5] 原 batch_desc 死键已删除（无任何消费方，描述不进 trace schema）。
                _trace_ctx = {"batch_index": batch_idx, "iteration": iteration,
                              "batch_id": batch_id,
                              # [Phase3 Step5] 批 dict 可由身份化视图加法携带 ss_；
                              # 旧形态批 dict 无此键时为 ""，记录行为与 Phase2 一致。
                              "substudy_id": batch.get("substudy_id", "") or "",
                              # [Phase3 F2 修复] 批 dict 带层身份时标注 local_batch 阶段。
                              "phase": batch.get("phase", "") or (
                                  "local_batch" if batch.get("substudy_id") else ""),
                              "call_site": "execute_search_batches"}
                results = self.multi_search(current_queries, max_results=max_results,
                                            workers=5, aggressive=False,
                                            _trace_ctx=_trace_ctx)  # [Phase2]
                if results:
                    batch_results.extend(results)
                time.sleep(1)

                # TERMINATE信息饱和度检测
                if self.cfg.get("enable_terminate_saturation", False) and iteration > 0:
                    new_count = len(batch_results) - prev_result_count
                    if prev_result_count > 0 and new_count > 0:
                        gain_ratio = new_count / prev_result_count
                    else:
                        gain_ratio = 0.0
                    saturation_threshold = self.cfg.get("terminate_gain_threshold", 0.05)
                    if gain_ratio < saturation_threshold:
                        low_gain_streak += 1
                        logger.info(f"[TERMINATE] {desc} 迭代{iteration+1}: 新增{new_count}条(增量{gain_ratio:.1%}<{saturation_threshold:.0%})，连续低增量{low_gain_streak}/2")
                        if low_gain_streak >= 2:
                            logger.info(f"[TERMINATE] {desc} 信息饱和，提前停止(原计划{max_iterations}轮，实际{iteration+1}轮)")
                            break
                    else:
                        low_gain_streak = 0
                prev_result_count = len(batch_results)

            if batch_results:
                all_results.extend(batch_results)
        return all_results

    def _generate_refined_queries(self, original_query: str, prev_results: List[SearchResult], iteration: int) -> List[str]:
        """基于前一轮搜索结果，让LLM生成细化查询。"""
        if not self.llm.available or not prev_results:
            return []
        results_summary = "\n".join([
            f"- {r.title}: {r.content[:200]}"
            for r in prev_results[:8]
        ])
        prompt = f"""【任务】基于前一轮搜索结果生成细化查询
【迭代轮次】第{iteration-1}轮
【原始查询】{original_query}
【搜索结果摘要】{results_summary}

【生成规则】
1. 生成3-5个细化搜索查询
2. 覆盖首次搜索中未充分展开的角度
3. 查询必须具体，避免泛泛而谈
4. 每个查询针对一个具体的信息缺口

【输出要求】
- 只输出纯JSON数组，不要解释文字
- 标准格式：
[{{"query":"具体的细化搜索查询"}}]"""
        try:
            original_result = self.sanitize_query(original_query)
            clean_original = (original_result.query if original_result.valid
                               else original_query)
            prompt = prompt.replace(
                f"【原始查询】{original_query}",
                f"【原始查询】{clean_original}",
                1,
            )
            raw = self.llm.fast(
                [{"role":"user","content":prompt}],
                system=AGENT_PROMPTS["query_generator"],
                max_tokens=400, json_mode=True
            )
            data = safe_json_loads(raw, [])
            if isinstance(data, dict):
                data = [data]
            queries = []
            for item in data:
                q = item.get("query", "")
                cleaned = self.sanitize_query(q)
                if cleaned.valid and not self.should_skip(cleaned.query):
                    queries.append(cleaned.query)
            return list(dict.fromkeys(queries))[:5]
        except Exception as e:
            logger.warning(f"[细化查询生成失败] {e}")
            return []

    def search_density(self, gaps: List[Dict], top_k: int = 10,
                       _trace_ctx: Optional[dict] = None) -> List[SearchResult]:  # [Phase4] 加法追溯上下文
        if not gaps or not self.llm.available:
            return []
        prompt = f"""【角色】搜索策略专家
【任务】针对知识缺口生成多维度搜索查询

【缺口列表】{json.dumps(gaps[:5], ensure_ascii=False)}

【生成要求——必须覆盖三个维度】
1. 时间维度：包含{datetime.now().year - 1}/{datetime.now().year}/历史趋势的查询
2. 主体维度：覆盖市场规模/竞争格局/政策法规/风险挑战
3. 反向维度：包含失败案例/争议/瓶颈的查询

【输出要求】
- 至少生成15个具体查询
- 每条查询用 "gaps":[0,1] 标注它服务的缺口下标（对应【缺口列表】顺序，可多选，至少一个）
- 只输出纯JSON数组，不要解释文字
- 标准格式：
[{{"query":"具体搜索查询","angle":"时间/主体/反向","expected_info":"预期获取的信息类型","gaps":[0]}}]"""
        try:
            raw = self.llm.plan([{"role": "user", "content": prompt}], max_tokens=2000, json_mode=True)
            candidates = safe_json_loads(raw, [])
            if isinstance(candidates, dict):
                candidates = [candidates]
            if not isinstance(candidates, list) or not candidates:
                salvaged = salvage_json_array(raw)
                if salvaged:
                    logger.warning(
                        f"[搜索密度] 候选查询输出疑似被截断，已从残缺JSON恢复 "
                        f"{len(salvaged)} 条候选（LLM 返回 {len(raw or '')} 字）"
                    )
                    candidates = salvaged
                else:
                    logger.warning(
                        f"[搜索密度] 未解析到候选查询（LLM 返回 {len(raw or '')} 字）: "
                        f"{(raw or '')[:120]!r}"
                    )
                    candidates = []
        except Exception as e:
            logger.warning(f"[搜索密度生成失败] {e}")
            return []

        unique_queries = []
        gap_indices_by_query = {}
        for c in candidates:
            if not isinstance(c, dict):
                continue
            q = c.get("query", "")
            cleaned = self.sanitize_query(q)
            if (cleaned.valid and not self.should_skip(cleaned.query)
                    and cleaned.query not in unique_queries):
                unique_queries.append(cleaned.query)
                raw_gaps = c.get("gaps", c.get("gap_indices"))
                idxs = []
                if isinstance(raw_gaps, (list, tuple)):
                    for idx in raw_gaps:
                        try:
                            i = int(idx)
                        except (TypeError, ValueError):
                            continue
                        if 0 <= i < len(gaps):
                            idxs.append(i)
                gap_indices_by_query[cleaned.query] = sorted(set(idxs))

        if not unique_queries:
            return []

        scored_queries = []
        for q in unique_queries[:25]:
            score_prompt = f"""【任务】评估搜索查询的预期信息价值
【查询】{q}
【调研主题】{self.cfg.get('report_type', 'research_report')}

【评分标准】1-10分
- 10分：非常具体，预期能获得高价值数据
- 5分：一般具体，预期获得一般性信息
- 1分：过于宽泛，预期信息价值低

【输出要求】只输出数字，不要任何其他文字"""
            try:
                score_raw = self.llm.fast(
                    [{"role": "user", "content": score_prompt}],
                    system=AGENT_PROMPTS["evaluator"],
                    max_tokens=10
                )
                score = float(re.search(r'\d+', score_raw).group()) if re.search(r'\d+', score_raw) else 5
            except (ValueError, TypeError, AttributeError) as e:
                # LLM返回格式异常，使用默认分数
                logger.debug(f"[评分解析失败] {e}")
                score = 5
            scored_queries.append((q, score))

        scored_queries.sort(key=lambda x: x[1], reverse=True)
        top_queries = [q for q, s in scored_queries[:top_k]]
        logger.info(f"[搜索密度] 生成{len(unique_queries)}个候选，执行Top{len(top_queries)}")
        if _trace_ctx is None:  # [Phase4] 默认分支与旧调用逐字等价
            results = self.multi_search(top_queries, max_results=3, workers=5, aggressive=True)
        else:
            results = self.multi_search(top_queries, max_results=3, workers=5, aggressive=True,
                                        _trace_ctx=_trace_ctx)
        # [Phase4 P2-8] 把查询的缺口归因透传到结果，供引擎按缺口挂接素材。
        for r in results:
            q = getattr(r, "query", "")
            if q in gap_indices_by_query:
                r.gap_indices = gap_indices_by_query[q]
        return results

    def storm_debate_queries(self, topic: str) -> List[str]:
        if not self.cfg.get("enable_storm_debate", False) or not self.llm.available:
            return []
        prompt = f"""【任务】模拟三方辩论生成多角度搜索查询
【调研主题】"{topic}"

【三方视角】
【支持者角度】：这个主题有哪些积极因素、机会、成功案例？
【质疑者角度】：这个主题有哪些风险、挑战、失败案例、争议点？
【旁观者角度】：有哪些被忽视的数据或视角？

【输出要求】
1. 生成6-8个搜索查询
2. 确保覆盖正反两面和盲区
3. 只输出纯JSON数组，不要解释文字
4. 标准格式：
[{{"query":"具体搜索查询","perspective":"支持者/质疑者/旁观者"}}]"""
        try:
            raw = self.llm.plan([{"role": "user", "content": prompt}], max_tokens=1200, json_mode=True)
            data = safe_json_loads(raw, [])
            if isinstance(data, dict):
                data = [data]
            queries = []
            for item in data:
                q = item.get("query", "")
                cleaned = self.sanitize_query(q)
                if cleaned.valid and not self.should_skip(cleaned.query):
                    queries.append(cleaned.query)
            return list(dict.fromkeys(queries))[:8]
        except Exception as e:
            logger.warning(f"[STORM辩论查询失败] {e}")
            return []

    async def deep_research(self, plan_text: str, refined_task: str,
                            _trace_ctx: Optional[dict] = None) -> str:  # [Phase3 Step7]
        """GPTR搜索入口。

        并行模式因Ollama embedding单点瓶颈暂不可用，默认串行。
        上服务器后（无Ollama依赖或embedding服务独立部署）可重新启用：
        设置 enable_gptr_parallel=True, gptr_parallel_queries=3

        [Phase3 Step7] 加法埋点：主 run 结束后恰好写一条 call_site="gptr_main"
        record（requested/effective provider、latency、outcome、gptr_session_id，
        身份 meta 由 Step9 submit_with_meta 注入 gptr.last_meta）；``_trace_ctx``
        中的 plan/ultra_plan/substudy/batch/layer 外键原样透传给串行 GPTR 与记录。
        """
        # 检索入口复位失败标志，成功后不会残留上一次的 True
        self.gptr.last_call_failed = False
        started = time.perf_counter()
        ts_started = datetime.now().isoformat()
        trace_ctx = dict(_trace_ctx or {})
        trace_ctx.setdefault("call_site", "gptr_main")
        trace_ctx.setdefault("phase", "gptr_main")
        try:
            if self.cfg.get("enable_gptr_parallel", False):
                max_queries = self.cfg.get("gptr_parallel_queries", 3)
                report = await self.gptr.conduct_research_parallel(
                    plan_text, refined_task, max_queries=max_queries
                )
            else:
                report = await self.gptr.conduct_research(
                    plan_text, refined_task, _trace_ctx=trace_ctx
                )
        except Exception as exc:
            # 与旧语义一致：串行 conduct_research 内部已吞大部分异常；并行路径
            # 可能外抛。此处只补一条 error record 后原样上抛，不新增吞异常/重试。
            self.search_failure = True
            self._trace_search(
                refined_task or plan_text or "", outcome="error",
                started=started, ts_started=ts_started, ctx=trace_ctx,
                error_type=type(exc).__name__,
            )
            raise

        # 按本次调用结果复位失败标志，避免上一次的 True 残留
        self.search_failure = bool(self.gptr.last_call_failed)
        meta = getattr(self.gptr, "last_meta", None) or {}
        if self.search_failure:
            outcome = "error"
            error_type = str(meta.get("error_type", "")) or "gptr_call_failed"
        elif not (report or "").strip():
            outcome = "empty_results"
            error_type = ""
        else:
            outcome = "success"
            error_type = ""
        self._trace_search(
            refined_task or plan_text or "", outcome=outcome,
            started=started, ts_started=ts_started, ctx=trace_ctx,
            error_type=error_type,
            gptr_session_id=str(meta.get("gptr_session_id", "") or ""),
        )
        return report

    def _preprocess_results(self, results: List[SearchResult]) -> List[SearchResult]:
        """搜索预处理层（豆包方案4简化版）。
        去重+质量排序+结构化前置。"""
        if not results:
            return []

        # 1. 语义去重（基于标题+内容前200字的Jaccard相似度）
        def jaccard_sim(a: str, b: str) -> float:
            set_a = set(a)
            set_b = set(b)
            if not set_a or not set_b:
                return 0.0
            return len(set_a & set_b) / len(set_a | set_b)

        deduped = []
        for r in results:
            r_text = (r.title + r.content[:200]).lower().replace(' ', '')
            is_dup = False
            for d in deduped:
                d_text = (d.title + d.content[:200]).lower().replace(' ', '')
                if jaccard_sim(r_text, d_text) > 0.85:
                    is_dup = True
                    break
            if not is_dup:
                deduped.append(r)

        # 2. 质量排序：llm_score + tier权重 + confidence
        tier_weight = {"S": 4, "A": 3, "B": 2, "C": 1}
        reliability_order = {"high": 3, "medium": 2, "low": 1}
        deduped.sort(key=lambda x: (
            x.llm_score + x.confidence * 3 + tier_weight.get(x.tier, 2),
            reliability_order.get(x.reliability, 1),
            len(x.content)
        ), reverse=True)

        # 3. 域名分级处理（priority=0 标记但不丢弃）
        from config import get_merged_domain_priority
        priority_map = get_merged_domain_priority()
        filtered = []
        for r in deduped:
            r_domain = ""
            if r.url:
                from urllib.parse import urlparse
                parsed = urlparse(r.url)
                r_domain = parsed.netloc.replace("www.", "")
            priority = 5  # 默认
            for key, pri in priority_map.items():
                if key in r_domain:
                    priority = pri
                    break
            if priority == 0:
                # 文档平台：标记为"需手动上传"，保留在结果中
                r.source_type = "doc_platform"
                r.content = f"[文档平台] {r.title}\n来源: {r.url}\n提示: 该文档需要手动上传后解析全文"
                filtered.append(r)
            else:
                filtered.append(r)

        removed = len(results) - len(filtered)
        if removed > 0:
            logger.info(f"[预处理] 去重{len(results)-len(deduped)}条 → 保留{len(filtered)}条")
        return filtered

    def close(self):
        self.enhancer.close()
