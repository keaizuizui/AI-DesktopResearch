#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""引用审计：扫描正文引用编号，校验范围，并建立“编号 → URL”映射。

只做确定性检查，不调用 LLM、不访问网络。
"""

import re
from typing import Dict, Iterable, List, Optional

_CITATION_RE = re.compile(r"\[(\d+)\]")
_UNRESOLVED_CITATION_RE = re.compile(r"\[\?\]")
_NUMBER_SENTENCE_RE = re.compile(r"\d")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？!?；;\n])")


def _field(material, name: str, default: str = "") -> str:
    if isinstance(material, dict):
        value = material.get(name, default)
    else:
        value = getattr(material, name, default)
    return value if isinstance(value, str) else ("" if value is None else str(value))


def _material_url(material) -> str:
    url = _field(material, "url").strip()
    if url:
        return url
    # 同源合并素材可能只在 merged_sources 中保留原始链接
    merged = (material.get("merged_sources") if isinstance(material, dict)
              else getattr(material, "merged_sources", None)) or []
    for item in merged:
        if isinstance(item, dict) and (item.get("url") or "").strip():
            return item["url"].strip()
    return ""


def build_citation_map(materials: Optional[Iterable], reference_limit: int = 50,
                       cited_numbers: Optional[Iterable[int]] = None) -> Dict[int, Dict]:
    """按参考文献编号规则建立 ``{编号: {url, title, source}}``。

    编号规则与 ``engine._generate_reference_list`` 一致：编号从 1 开始，
    上限取配置值，且至少覆盖正文实际引用到的最大编号。
    """
    materials = list(materials or [])
    cited = [int(n) for n in (cited_numbers or [])]
    try:
        limit = int(reference_limit or 0)
    except (TypeError, ValueError):
        limit = 50
    cited_max = max(cited, default=0)
    if limit > 0:
        limit = max(limit, cited_max)
    effective = len(materials) if limit <= 0 else min(len(materials), limit)

    mapping: Dict[int, Dict] = {}
    for i, material in enumerate(materials[:effective], 1):
        mapping[i] = {
            "url": _material_url(material),
            "title": _field(material, "title").strip(),
            "source": _field(material, "source").strip(),
        }
    return mapping


def citation_audit(chapters: Optional[Iterable], materials: Optional[Iterable],
                   reference_limit: int = 50,
                   min_numeric_coverage: float = 0.0) -> Dict:
    """审计引用编号并返回编号到 URL 的映射。

    Args:
        chapters: 章节文本列表。
        materials: 素材列表（对象或 dict）。
        reference_limit: 参考文献条数上限，与生成参考文献时保持一致。
        min_numeric_coverage: 含数字句子中带引用的最低占比；低于该值
            时 ``ok`` 为 False。默认 0 表示不因覆盖率判失败。
    """
    chapters = [c or "" for c in (chapters or [])]
    full_text = "\n".join(chapters)
    citations = _CITATION_RE.findall(full_text)
    cited_numbers = [int(x) for x in citations]
    mapping = build_citation_map(
        materials, reference_limit=reference_limit,
        cited_numbers=cited_numbers)

    invalid_indices: List[int] = []
    empty_url_indices: List[int] = []
    unresolved_count = len(_UNRESOLVED_CITATION_RE.findall(full_text))
    used_numbers = sorted(set(cited_numbers))
    for n in used_numbers:
        if n not in mapping:
            invalid_indices.append(n)
        elif not mapping[n].get("url"):
            empty_url_indices.append(n)

    per_chapter = []
    for idx, chapter in enumerate(chapters):
        nums = [int(x) for x in _CITATION_RE.findall(chapter)]
        chapter_unresolved = len(_UNRESOLVED_CITATION_RE.findall(chapter))
        per_chapter.append({
            "index": idx,
            "citation_count": len(nums),
            "unresolved_count": chapter_unresolved,
            "unique_numbers": sorted(set(nums)),
            "invalid_numbers": sorted({n for n in nums if n not in mapping}),
            "empty_url_numbers": sorted({n for n in nums if n in mapping and not mapping[n].get("url")}),
        })

    numeric_sentences = 0
    cited_numeric_sentences = 0
    for sentence in _SENTENCE_SPLIT_RE.split(full_text):
        if not sentence or not _NUMBER_SENTENCE_RE.search(sentence):
            continue
        # 参考文献列表本身也含数字，不能算作正文声明
        if re.match(r"^\s*\[\d+\]\s", sentence):
            continue
        numeric_sentences += 1
        if _CITATION_RE.search(sentence):
            cited_numeric_sentences += 1
    coverage = round(cited_numeric_sentences / numeric_sentences, 2) if numeric_sentences else 1.0

    ok = (not invalid_indices and not empty_url_indices and not unresolved_count
          and coverage >= float(min_numeric_coverage or 0.0))
    summary_parts = []
    if unresolved_count:
        summary_parts.append(f"未解决引用 [?] {unresolved_count} 处")
    if invalid_indices:
        summary_parts.append(f"越界引用 {len(invalid_indices)} 个：{invalid_indices[:8]}")
    if empty_url_indices:
        summary_parts.append(f"引用无 URL {len(empty_url_indices)} 个：{empty_url_indices[:8]}")
    if numeric_sentences and coverage < float(min_numeric_coverage or 0.0):
        summary_parts.append(f"数字句引用覆盖率 {coverage:.0%} 低于阈值")
    summary = "；".join(summary_parts) or f"引用 {len(citations)} 处，编号可映射 {len(used_numbers)} 个"

    return {
        "ok": ok,
        "citation_count": len(citations),
        "unresolved_count": unresolved_count,
        "unique_numbers": used_numbers,
        "invalid_indices": sorted(invalid_indices),
        "empty_url_indices": sorted(empty_url_indices),
        "number_to_url": {n: mapping[n].get("url", "") for n in used_numbers if n in mapping},
        "number_to_source": mapping,
        "numeric_sentence_count": numeric_sentences,
        "cited_numeric_sentence_count": cited_numeric_sentences,
        "numeric_citation_coverage": coverage,
        "chapters": per_chapter,
        "summary": summary,
    }


# 兼容常见命名
audit_citations = citation_audit
map_citation_numbers = build_citation_map
