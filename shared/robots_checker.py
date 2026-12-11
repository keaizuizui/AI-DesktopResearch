"""
shared/robots_checker — robots.txt 合规检查
============================================

在抓取网页前检查目标网站的 robots.txt，尊重站点抓取规则。
使用标准库 urllib.robotparser，零外部依赖。

安全边界：目标 URL 与 robots.txt 的每次重定向都经过
``shared.agent_security.check_fetch_url``；不自动跟随重定向。URL 无法安全
校验、DNS 失败或 robots 读取失败时保守拒绝，绝不向内网地址发起请求。

用法：
    from shared.robots_checker import can_fetch
    if can_fetch(url, user_agent="MyBot"):
        # 安全抓取
    else:
        # 跳过或使用 API 代理
"""

import logging
import threading
from urllib.error import HTTPError
from urllib.parse import urljoin, urlparse, urlunsplit
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
)
from urllib.robotparser import RobotFileParser

logger = logging.getLogger(__name__)

# 缓存已成功解析的 robots.txt（按 robots URL / origin 隔离）
_cache: dict[str, RobotFileParser] = {}
_cache_lock = threading.Lock()

# 默认 User-Agent（用于 robots.txt 匹配）
DEFAULT_UA = "Mozilla/5.0 (compatible; MarketingResearchBot/1.0)"
MAX_ROBOTS_REDIRECTS = 5


class _NoRedirectHandler(HTTPRedirectHandler):
    """把 3xx 留给本模块逐跳校验，禁止 urllib 自动跟随。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _check_url(url, resolver=None, blocked_domains=None):
    try:
        from shared.agent_security import check_fetch_url
    except ImportError as exc:
        logger.warning("[robots.txt] URL 安全模块不可用，拒绝检查: %s", exc)
        return False
    try:
        allowed, reason = check_fetch_url(
            url, resolver=resolver, blocked_domains=blocked_domains
        )
    except Exception as exc:
        logger.warning("[robots.txt] URL 安全检查异常，拒绝: %s", exc)
        return False
    if not allowed:
        logger.info("[robots.txt] URL 安全检查拒绝: %s", reason)
    return bool(allowed)


def _build_opener():
    return build_opener(_NoRedirectHandler())


def _status_code(response):
    return int(getattr(response, "status", None) or getattr(response, "code", 200))


def _close_response(response):
    close = getattr(response, "close", None)
    if callable(close):
        try:
            response.close()
        except Exception:
            pass


def _open_robots_url(robots_url, resolver=None, opener=None,
                     blocked_domains=None):
    """逐跳安全打开 robots.txt，返回最终响应；失败/过深重定向返回 None。"""
    opener = opener or _build_opener()
    current_url = robots_url

    for redirect_count in range(MAX_ROBOTS_REDIRECTS + 1):
        if not _check_url(current_url, resolver, blocked_domains):
            return None
        request = Request(current_url, method="GET")
        try:
            response = opener.open(request, timeout=5)
        except HTTPError as exc:
            # 未自动跟随的 3xx 以及 4xx/5xx 都由 HTTPError 承载。
            response = exc

        status = _status_code(response)
        headers = getattr(response, "headers", None) or {}
        location = headers.get("Location") or headers.get("location")
        if status in (301, 302, 303, 307, 308) and location:
            if redirect_count >= MAX_ROBOTS_REDIRECTS:
                logger.info("[robots.txt] 重定向次数过多，拒绝: %s", robots_url)
                _close_response(response)
                return None
            next_url = urljoin(current_url, location)
            _close_response(response)
            current_url = next_url
            continue
        return response

    return None


def _apply_http_status(rp, status):
    """按 RFC 9309 对无法取得 robots 内容的状态设置语义。"""
    if status in (401, 403):
        rp.disallow_all = True
        return rp
    if 400 <= status < 500:
        rp.allow_all = True
        return rp
    if 500 <= status < 600:
        rp.disallow_all = True
        return rp
    return None


def _parse_robots(domain: str, resolver=None, opener=None,
                  blocked_domains=None, robots_url: str = None):
    """安全读取并解析 robots.txt（带缓存）。

    ``domain`` 保留旧调用形式；``robots_url`` 用于传入与目标同源的
    scheme/host/port。失败返回 None，由 ``can_fetch`` 保守拒绝。
    """
    if robots_url is None:
        if "://" in domain:
            robots_url = domain
        else:
            robots_url = f"https://{domain}/robots.txt"
    cache_key = robots_url

    with _cache_lock:
        if cache_key in _cache:
            return _cache[cache_key]

    response = None
    try:
        response = _open_robots_url(
            robots_url,
            resolver=resolver,
            opener=opener,
            blocked_domains=blocked_domains,
        )
        if response is None:
            return None

        rp = RobotFileParser()
        rp.set_url(robots_url)
        status = _status_code(response)
        status_rp = _apply_http_status(rp, status)
        if status_rp is not None:
            rp = status_rp
        elif not (200 <= status < 300):
            logger.info("[robots.txt] 非成功状态 %s，保守拒绝: %s", status, robots_url)
            return None
        else:
            raw = response.read()
            text = raw.decode("utf-8", "surrogateescape")
            rp.parse(text.splitlines())

        with _cache_lock:
            _cache[cache_key] = rp
        logger.debug("[robots.txt] 已解析: %s", robots_url)
        return rp
    except Exception as exc:
        # DNS/连接/解码/解析失败均不缓存，也绝不默认放行。
        logger.info("[robots.txt] 读取或解析失败，保守拒绝 %s: %s", robots_url, exc)
        return None
    finally:
        if response is not None:
            _close_response(response)


def can_fetch(url: str, user_agent: str = DEFAULT_UA, resolver=None,
              opener=None, blocked_domains=None, url_resolver=None) -> bool:
    """
    检查是否允许抓取指定 URL。

    规则：
    - 目标 URL 未通过公网/DNS/域名黑名单检查 → False；
    - robots.txt 明确禁止、401/403、5xx 或读取失败 → False；
    - robots.txt 返回 4xx（含 404）或未提及该路径 → True。

    ``resolver`` 与 ``opener`` 可注入用于离线测试；真实使用时分别走系统
    DNS 与禁用自动重定向的 urllib opener。
    """
    try:
        if resolver is None:
            resolver = url_resolver
        if not _check_url(url, resolver=resolver, blocked_domains=blocked_domains):
            return False

        parsed = urlparse(url)
        if not parsed.hostname or parsed.scheme.lower() not in ("http", "https"):
            return False
        robots_url = urlunsplit((
            parsed.scheme.lower(), parsed.netloc, "/robots.txt", "", ""
        ))

        rp = _parse_robots(
            parsed.hostname,
            resolver=resolver,
            opener=opener,
            blocked_domains=blocked_domains,
            robots_url=robots_url,
        )
        if rp is None:
            return False

        path = parsed.path or "/"
        allowed = rp.can_fetch(user_agent, path)
        if not allowed:
            logger.info(f"[robots.txt] 禁止抓取: {url[:80]}... (UA: {user_agent})")
        return bool(allowed)
    except Exception:
        # 任何无法确认合规性的异常都不得变成内网请求或默认放行。
        logger.info("[robots.txt] 检查异常，保守拒绝: %s", str(url)[:120])
        return False


def clear_cache(domain: str = None):
    """清除缓存（域名级或全部）；domain 可为主机名或 robots URL。"""
    with _cache_lock:
        if not domain:
            _cache.clear()
            return
        if domain in _cache:
            _cache.pop(domain, None)
            return
        stale_keys = []
        for key in _cache:
            host = urlparse(key).hostname
            if host == domain or key == domain:
                stale_keys.append(key)
        for key in stale_keys:
            _cache.pop(key, None)
