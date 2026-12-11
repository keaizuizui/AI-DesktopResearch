import sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup

from ..utils import get_relevant_images, extract_title, get_text_from_soup, clean_soup


def _agent_security():
    """取得仓库内的 shared.agent_security（兼容 GPTR 独立进程路径）。"""
    try:
        import shared.agent_security as security
        return security
    except ImportError:
        # GPTR 微服务以脚本方式启动时可能只把 third_party/gpt_researcher
        # 放入 sys.path；本文件向上五层即为仓库根目录。
        repo_root = Path(__file__).resolve().parents[5]
        if str(repo_root) not in sys.path:
            sys.path.insert(0, str(repo_root))
        import shared.agent_security as security
        return security


class BeautifulSoupScraper:

    MAX_REDIRECTS = 5

    def __init__(self, link, session=None, resolver=None, blocked_domains=None,
                 max_redirects=None, url_resolver=None):
        self.link = link
        self.session = session or requests.Session()
        # resolver/url_resolver/blocked_domains 可注入，供离线测试和调用方
        # 统一策略；两种 resolver 命名兼容现有 Playwright/DeepScraper 接线。
        self.resolver = resolver if resolver is not None else url_resolver
        self.blocked_domains = blocked_domains
        self.max_redirects = (
            self.MAX_REDIRECTS if max_redirects is None else max(0, int(max_redirects))
        )

    def _check_url(self, url):
        security = _agent_security()
        allowed, reason = security.check_fetch_url(
            url,
            resolver=self.resolver,
            blocked_domains=self.blocked_domains,
        )
        if not allowed:
            print(f"Error! : URL blocked by security policy: {reason}")
        return bool(allowed)

    def _get_safe_response(self):
        """关闭自动重定向并逐跳校验；任何无法确认安全的响应都拒绝。"""
        current_url = self.link
        for redirect_count in range(self.max_redirects + 1):
            if not self._check_url(current_url):
                return None

            # 不支持 allow_redirects=False 的 session 无法保证逐跳校验，
            # 调用会失败并由 scrape() 拒绝，不能退化为自动跟随。
            response = self.session.get(
                current_url, timeout=4, allow_redirects=False
            )
            status = int(getattr(response, "status_code", 200) or 200)
            headers = response.headers or {}
            location = headers.get("Location") or headers.get("location")
            if status not in (301, 302, 303, 307, 308) or not location:
                # 真正的 requests session 在 allow_redirects=False 时不会改变
                # response.url。若自定义 session 仍自行跟随，中间跳已无法逐跳
                # 审计，必须拒绝，不能只事后检查最终 URL。
                final_url = getattr(response, "url", None)
                if final_url and self._same_request_url(str(final_url), current_url):
                    final_url = None
                if final_url:
                    print(
                        "Error! : HTTP session followed a redirect without "
                        "hop-by-hop validation; refusing response"
                    )
                    self._close_response(response)
                    return None
                return response

            if redirect_count >= self.max_redirects:
                print("Error! : Too many redirects; refusing unverifiable response")
                self._close_response(response)
                return None

            next_url = urljoin(current_url, location)
            self._close_response(response)
            current_url = next_url

        return None

    @staticmethod
    def _same_request_url(left, right):
        """比较 requests 规范化前后的同一 URL（仅忽略 fragment）。"""
        try:
            def canonical(value):
                prepared = requests.PreparedRequest()
                prepared.prepare_url(value, None)
                parts = urlsplit(prepared.url)
                return urlunsplit((
                    parts.scheme, parts.netloc, parts.path, parts.query, "",
                ))

            return canonical(left) == canonical(right)
        except Exception:
            return False

    @staticmethod
    def _close_response(response):
        close = getattr(response, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass

    def scrape(self):
        """
        Scrape a webpage after validating the initial URL and every redirect hop.

        Returns:
          (cleaned text, image URLs, title); any security/network/parse failure
          yields ("", [], "").
        """
        response = None
        try:
            response = self._get_safe_response()
            if response is None:
                return "", [], ""

            final_url = getattr(response, "url", None) or self.link
            soup = BeautifulSoup(
                response.content, "lxml", from_encoding=response.encoding
            )

            soup = clean_soup(soup)

            content = get_text_from_soup(soup)

            image_urls = get_relevant_images(soup, final_url)

            # Extract the title using the utility function
            title = extract_title(soup)

            return content, image_urls, title

        except Exception as e:
            print("Error! : " + str(e))
            return "", [], ""
        finally:
            if response is not None:
                self._close_response(response)
