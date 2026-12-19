# -*- coding: utf-8 -*-
"""Phase 6: GPTR 尾巴结构化解析与素材映射（纯逻辑，无网络/无 LLM）。"""

from typing import Any, Dict, List
import hashlib
import json
import re
from urllib.parse import urlparse

try:
    from shared.observability.search_trace import scrub_secret_text
except Exception:  # pragma: no cover - 安全模块缺失时不阻塞尾巴解析
    def scrub_secret_text(text):
        return str(text or "")

GPTR_TAIL_SCHEMA = "gptr_tail.v1"
DEFAULT_MAX_SOURCES = 200
DEFAULT_SNIPPET_CHARS = 500


def _clean_text(value: Any, max_chars: int) -> str:
    text = re.sub(r"\s+", " ", scrub_secret_text(str(value or ""))).strip()
    limit = max(0, int(max_chars))
    if limit and len(text) > limit:
        return text[:limit].rstrip()
    return text


def _source_domain(url: str) -> str:
    try:
        return (urlparse(url).netloc or "").lower()
    except Exception:
        return ""


def _normalize_sources(
    items: List[Dict[str, Any]],
    max_sources: int = DEFAULT_MAX_SOURCES,
    snippet_chars: int = DEFAULT_SNIPPET_CHARS,
) -> List[Dict[str, str]]:
    seen = set()
    out: List[Dict[str, str]] = []
    limit = int(max_sources)
    if limit <= 0:
        return []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        url = scrub_secret_text(str(item.get("url") or "")).strip()
        if not url.lower().startswith(("http://", "https://")):
            continue
        if url in seen:
            continue
        seen.add(url)
        out.append({
            "url": url,
            "title": _clean_text(item.get("title"), 300),
            "snippet": _clean_text(item.get("snippet") or item.get("content"), snippet_chars),
            "source_domain": _source_domain(url),
        })
        if len(out) >= limit:
            break
    return out


def parse_gptr_context_sources(
    text: str,
    max_sources: int = DEFAULT_MAX_SOURCES,
    snippet_chars: int = DEFAULT_SNIPPET_CHARS,
) -> List[Dict[str, str]]:
    """从 GPTR context 文本切出结构化来源；兼容多行块与单行管道格式。"""
    raw = str(text or "").strip()
    if not raw:
        return []
    if raw.startswith("[") or raw.startswith('"'):
        try:
            decoded = json.loads(raw)
        except Exception:
            decoded = None
        if isinstance(decoded, str):
            return parse_gptr_context_sources(
                decoded, max_sources=max_sources, snippet_chars=snippet_chars)
        if isinstance(decoded, list):
            if decoded and all(isinstance(item, str) for item in decoded):
                return parse_gptr_context_sources(
                    "\n".join(decoded),
                    max_sources=max_sources,
                    snippet_chars=snippet_chars,
                )
            items_from_json = []
            for item in decoded:
                if isinstance(item, dict):
                    items_from_json.append({
                        "url": item.get("url") or item.get("source") or "",
                        "title": item.get("title") or "",
                        "snippet": item.get("snippet") or item.get("content") or "",
                    })
            return _normalize_sources(
                items_from_json, max_sources=max_sources, snippet_chars=snippet_chars)
    items: List[Dict[str, Any]] = []
    current: Dict[str, Any] = {}

    def flush():
        nonlocal current
        if current.get("url"):
            items.append(current)
        current = {}

    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        source_match = re.match(r"(?i)^source\s*[:：]\s*(.+)$", stripped)
        if source_match:
            flush()
            rest = source_match.group(1).strip()
            if "|" in rest and re.search(r"(?i)\b(?:title|content)\s*[:：]", rest):
                # [DayReview P2-10] 只在字段分隔符 | Title:/| Content: 处切分，保留 content 内部的竖线。
                parts = [
                    p.strip() for p in re.split(
                        r"\s*\|\s*(?=(?:title|content)\s*[:：])",
                        rest, flags=re.IGNORECASE,
                    )
                ]
                current = {"url": parts[0].strip(), "title": "", "snippet": ""}
                for part in parts[1:]:
                    title_match = re.match(r"(?i)^title\s*[:：]\s*(.*)$", part)
                    content_match = re.match(r"(?i)^content\s*[:：]\s*(.*)$", part)
                    if title_match:
                        current["title"] = title_match.group(1).strip()
                    elif content_match:
                        current["snippet"] = content_match.group(1).strip()
            else:
                current = {"url": rest, "title": "", "snippet": ""}
            continue
        if not current:
            continue
        title_match = re.match(r"(?i)^title\s*[:：]\s*(.*)$", stripped)
        content_match = re.match(r"(?i)^content\s*[:：]\s*(.*)$", stripped)
        if title_match:
            current["title"] = title_match.group(1).strip()
        elif content_match:
            current["snippet"] = content_match.group(1).strip()
        elif current.get("snippet"):
            current["snippet"] = (current["snippet"] + "\n" + stripped).strip()
    flush()
    return _normalize_sources(items, max_sources=max_sources, snippet_chars=snippet_chars)


def _normalize_usage(raw_usage: Any) -> Dict[str, Any]:
    if not isinstance(raw_usage, dict):
        return {"status": "not_recorded"}
    status = str(raw_usage.get("status") or "").strip()
    if status == "not_recorded":
        return {"status": "not_recorded"}
    keys = ("estimated_cost", "currency", "searches", "total_tokens", "input_tokens", "output_tokens")
    usage: Dict[str, Any] = {"status": "reported"}
    has_value = False
    for key in keys:
        if key not in raw_usage or raw_usage[key] is None:
            continue
        value = raw_usage[key]
        if key == "estimated_cost":
            # [Phase6 P3] 缺失/零费用按 not_recorded 处理，禁止把 0 当作已报告成本。
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                continue
        usage[key] = value
        has_value = True
    if not has_value:
        return {"status": "not_recorded"}
    return usage


def normalize_gptr_envelope(
    raw: Any,
    max_sources: int = DEFAULT_MAX_SOURCES,
    snippet_chars: int = DEFAULT_SNIPPET_CHARS,
) -> Dict[str, Any]:
    """兼容旧字符串结果与新 artifacts 信封，输出统一尾巴结构。"""
    if isinstance(raw, dict):
        result = scrub_secret_text(
            str(raw.get("result") or raw.get("context") or raw.get("report") or ""))
        artifacts = raw.get("artifacts") if isinstance(raw.get("artifacts"), dict) else raw
        legacy = (
            bool(raw.get("legacy", False))
            or not isinstance(raw.get("artifacts"), dict)
            or not raw.get("artifacts")
        )
        raw_usage = artifacts.get("usage") if isinstance(artifacts, dict) else None
        raw_meta = artifacts.get("meta") if isinstance(artifacts, dict) else None
        visited = artifacts.get("visited_urls") if isinstance(artifacts, dict) else None
    else:
        result = scrub_secret_text(str(raw or ""))
        artifacts = {}
        legacy = True
        raw_usage = None
        raw_meta = None
        visited = None

    context_sources = parse_gptr_context_sources(
        result, max_sources=max_sources, snippet_chars=snippet_chars)
    merged_items: List[Dict[str, Any]] = list(context_sources)
    if isinstance(visited, (list, tuple, set)):
        for url in visited:
            merged_items.append({"url": str(url or ""), "title": "", "snippet": ""})
    sources = _normalize_sources(
        merged_items, max_sources=max_sources, snippet_chars=snippet_chars)

    meta: Dict[str, Any] = {}
    if isinstance(raw_meta, dict):
        meta.update(raw_meta)
    meta["legacy"] = legacy
    meta["report_generated"] = False

    return {
        "schema": GPTR_TAIL_SCHEMA,
        "result": result,
        "sources": sources,
        "usage": _normalize_usage(raw_usage),
        "meta": meta,
    }


def sources_to_materials(
    sources: List[Dict[str, Any]],
    task_id: str = "",
    plan_id: str = "",
    substudy_id: str = "",
    layer: str = "",
    max_items: int = 50,
) -> List[Dict[str, Any]]:
    """把结构化来源映射为桌面素材 dict（保留任务/计划/子研究外键）。"""
    limit = int(max_items)
    if limit <= 0:
        return []
    materials: List[Dict[str, Any]] = []
    seen = set()
    for source in sources or []:
        if not isinstance(source, dict):
            continue
        url = scrub_secret_text(str(source.get("url") or "")).strip()
        if not url.lower().startswith(("http://", "https://")) or url in seen:
            continue
        seen.add(url)
        title = _clean_text(source.get("title"), 300) or _source_domain(url) or url
        content = _clean_text(source.get("snippet"), DEFAULT_SNIPPET_CHARS) or title
        digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]
        materials.append({
            "id": f"GPTR-{len(materials) + 1:03d}",
            "material_id": f"gptr_{digest}",
            "title": title,
            "url": url,
            "content": content,
            "source_type": "gptr_source",
            "claim_nature": "未知",
            "tags": [layer] if layer else [],
            "task_id": task_id,
            "plan_id": plan_id,
            "substudy_id": substudy_id,
            "layer": layer,
        })
        if len(materials) >= limit:
            break
    return materials
