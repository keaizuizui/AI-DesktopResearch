"""
shared/search/cache — 搜索缓存
================================

迁移自：调研工具 search_cache.py
功能：内存+文件双缓存，TTL自动过期，查询归一化
定位：服务工具流同步（洞察→调研→方案），非长期知识存储
"""

from __future__ import annotations

import json
import logging
import os
import threading
import unicodedata
from dataclasses import asdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# v2：保留 +/-、小数点、货币/数学符号及所有 Unicode 文字；旧磁盘条目
# 的 normalized_query 由旧算法生成，不能直接当作当前键使用。
CACHE_KEY_VERSION = 2


def normalize_query(query: str) -> str:
    """统一查询身份：归一大小写、空白与句读，保留语义字符。

    所有 Unicode 字母/数字均保留（例如日文），数学/货币符号以及小数点、
    连字符、百分号等可能改变数值含义的标点也保留。归一后为空时使用原始
    文本作为身份，避免纯标点/空查询碰撞。
    """
    original = unicodedata.normalize("NFKC", str(query or "")).lower().strip()
    # 只丢弃明确的句末/分隔标点；其余标点（#、&、%、+、-、小数点、
    # 斜杠、引号、括号等）可能属于型号、技术名、精确匹配或数值口径。
    formatting_marks = set("，。！？!?；;、…")
    kept = []
    for index, char in enumerate(original):
        if char.isspace() or char in formatting_marks:
            continue
        if char == ",":
            previous = original[index - 1] if index else ""
            following = original[index + 1] if index + 1 < len(original) else ""
            # 普通中文/英文逗号是分隔符；数字间逗号可能是千分位/小数口径。
            if not (previous.isdigit() and following.isdigit()):
                continue
        kept.append(char)
    normalized = "".join(kept)
    if normalized:
        return normalized
    return f"\x1eraw:{original}" if original else "\x1eempty"


@dataclass
class CacheEntry:
    """缓存条目"""
    query: str
    normalized_query: str
    results: List[Dict]
    cached_at: str
    hit_count: int = 0
    context_key: str = ""


class SearchCache:
    """
    轻量级搜索缓存

    特点：
    - 内存+文件双缓存
    - 查询归一化（保留年份/时效，去除无意义修饰词与空格）
    - TTL自动过期（默认7天）
    - 统计信息
    """

    def __init__(
        self,
        enabled: bool = True,
        ttl_days: int = 7,
        max_items: int = 1000,
        cache_dir: str = None,
    ):
        self.enabled = enabled
        self.ttl = timedelta(days=ttl_days)
        self.max_items = max_items
        self._cache: Dict[str, CacheEntry] = {}
        self._lock = threading.Lock()
        self._cache_dir = None
        if cache_dir:
            self._cache_dir = Path(cache_dir)
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            self._load_from_disk()
        self._session_hits = 0
        self._session_misses = 0
        logger.info(f"[SearchCache] 初始化: enabled={enabled}, ttl={ttl_days}天, max={max_items}")

    @staticmethod
    def _context_key(context: Optional[Dict]) -> str:
        """把 sources/min_grade/max_results 等查询上下文稳定编码为键的一部分。"""
        if context is None:
            return ""
        try:
            return json.dumps(context, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":"), default=str)
        except (TypeError, ValueError):
            return repr(sorted(context.items(), key=lambda item: str(item[0])))

    def _cache_key(self, query: str, context: Optional[Dict] = None,
                   context_key: Optional[str] = None) -> str:
        normalized = self._normalize(query)
        if context_key is None:
            context_key = self._context_key(context)
        if not context_key:
            return normalized
        return f"{normalized}\x1f{context_key}"

    def _versioned_key(self, query: str, context: Optional[Dict] = None,
                       context_key: Optional[str] = None) -> str:
        """当前算法的磁盘/内存键；版本前缀隔离未来的算法变更。"""
        return (
            f"v{CACHE_KEY_VERSION}\x1f"
            f"{self._cache_key(query, context, context_key)}"
        )

    def get(self, query: str, context: Optional[Dict] = None) -> Optional[List[Dict]]:
        if not self.enabled:
            return None
        normalized = self._versioned_key(query, context)
        with self._lock:
            entry = self._cache.get(normalized)
            if entry:
                cached_at = datetime.fromisoformat(entry.cached_at)
                if datetime.now() - cached_at < self.ttl:
                    entry.hit_count += 1
                    self._session_hits += 1
                    return entry.results
                else:
                    del self._cache[normalized]
            self._session_misses += 1
        return None

    def set(self, query: str, results: List[Dict], context: Optional[Dict] = None):
        if not self.enabled or not results:
            return
        context_key = self._context_key(context)
        normalized = self._versioned_key(query, context_key=context_key)
        with self._lock:
            if len(self._cache) >= self.max_items:
                self._evict_oldest()
            self._cache[normalized] = CacheEntry(
                query=query,
                normalized_query=normalized,
                results=results,
                cached_at=datetime.now().isoformat(),
                context_key=context_key,
            )
            if self._cache_dir:
                # 锁内生成一致快照；_save_to_disk 负责临时文件 + os.replace。
                self._save_to_disk()

    def get_stats(self) -> Dict:
        total = self._session_hits + self._session_misses
        hit_rate = self._session_hits / total if total > 0 else 0
        return {
            "enabled": self.enabled,
            "session_hits": self._session_hits,
            "session_misses": self._session_misses,
            "hit_rate": f"{hit_rate:.1%}",
            "cached_items": len(self._cache),
            "estimated_savings": f"¥{self._session_hits * 0.01:.2f}",
            "ttl_days": self.ttl.days,
        }

    def clear(self):
        with self._lock:
            self._cache.clear()
            self._session_hits = 0
            self._session_misses = 0
        if self._cache_dir:
            for f in self._cache_dir.glob("*.json"):
                f.unlink()

    def _normalize(self, query: str) -> str:
        """查询归一化；与调研工具 config.normalize_query 保持同一规则。"""
        return normalize_query(query)

    def _evict_oldest(self):
        if not self._cache:
            return
        oldest = min(self._cache, key=lambda k: datetime.fromisoformat(self._cache[k].cached_at))
        del self._cache[oldest]

    def _save_to_disk(self):
        if not self._cache_dir:
            return
        try:
            data = {
                "saved_at": datetime.now().isoformat(),
                "key_version": CACHE_KEY_VERSION,
                "entries": [asdict(e) for e in self._cache.values()],
            }
            cache_file = self._cache_dir / "search_cache.json"
            tmp_file = self._cache_dir / "search_cache.json.tmp"
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(str(tmp_file), str(cache_file))
        except Exception as e:
            logger.warning(f"[SearchCache] 保存失败: {e}")

    def _load_from_disk(self):
        if not self._cache_dir:
            return
        try:
            f = self._cache_dir / "search_cache.json"
            if not f.exists():
                return
            data = json.loads(f.read_text(encoding="utf-8"))
            # 无版本号的 v1 文件一律不载入：旧 normalized_query 可能已吞掉
            # 符号/小数/非中文，无法可靠判断其真实查询上下文。
            if data.get("key_version") != CACHE_KEY_VERSION:
                logger.info("[SearchCache] 忽略旧版本/无版本缓存文件")
                return
            for e_data in data.get("entries", []):
                entry = CacheEntry(**e_data)
                expected_key = self._versioned_key(
                    entry.query, context_key=entry.context_key
                )
                if entry.normalized_query != expected_key:
                    logger.warning("[SearchCache] 忽略键身份不一致的缓存条目")
                    continue
                if datetime.now() - datetime.fromisoformat(entry.cached_at) < self.ttl:
                    self._cache[expected_key] = entry
        except Exception as e:
            logger.warning(f"[SearchCache] 加载失败: {e}")
