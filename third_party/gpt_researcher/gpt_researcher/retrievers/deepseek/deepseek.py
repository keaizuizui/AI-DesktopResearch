# DeepSeek Search Retriever
#
# 使用 DeepSeek 官方网页搜索接口：
#   POST https://api.deepseek.com/v1/tools/search
# 鉴权与 DeepSeek LLM 相同，计费 5 元/千次成功请求。

import os
import logging
import requests

logger = logging.getLogger(__name__)


class DeepSeekSearch:
    """DeepSeek 官方网页搜索 Retriever"""

    def __init__(self, query, query_domains=None):
        self.query = query
        self.query_domains = query_domains or None
        # 搜索凭据默认只取 DEEPSEEK_API_KEY。尤其不能回退 OPENAI_API_KEY：
        # 服务执行任务时该变量可能是任务自带的第三方 LLM Key。
        self.api_key = os.environ.get("DEEPSEEK_API_KEY", "")
        if not self.api_key and os.environ.get(
            "GPTR_DEEPSEEK_FALLBACK_TO_LLM", "0"
        ).strip().lower() in ("1", "true", "yes", "on"):
            # 仅兼容显式启用的旧式全局 LLM_API_KEY；仍不读取 OPENAI_API_KEY。
            self.api_key = os.environ.get("LLM_API_KEY", "")
        self.endpoint = os.environ.get(
            "DEEPSEEK_SEARCH_ENDPOINT",
            "https://api.deepseek.com/v1/tools/search",
        )

    def search(self, max_results=7) -> list[dict[str, str]]:
        """执行搜索，返回 GPT-Researcher 统一的结果格式"""
        if not self.api_key or not self.query:
            return []

        # DeepSeek 限制 query 1-128 字符、count 1-50
        query = self.query.strip()[:128]
        count = max(1, min(int(max_results or 7), 50))

        try:
            resp = requests.post(
                self.endpoint,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={"query": query, "count": count, "need_content": False},
                timeout=30,
            )
            resp.raise_for_status()
            results = resp.json().get("results", []) or []
            return [
                {
                    "title": item.get("title", ""),
                    "href": item.get("url", ""),
                    "body": (item.get("summary") or item.get("snippet") or "")[:2000],
                }
                for item in results
            ]
        except Exception as e:
            logger.warning(f"[DeepSeekSearch] 搜索失败: {e}")
            return []
