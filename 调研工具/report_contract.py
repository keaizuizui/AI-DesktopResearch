#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""报告口径契约：统一中英字数、篇幅上限、切章与引用标记保全。

这个模块只做确定性文本处理，不调用 LLM、不访问网络，便于离线单测。
"""

import re
from collections import Counter
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple

# 中文（含扩展区）逐字计数；英文/数字按连续词计数。
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:[._+\-&/][A-Za-z0-9]+)*")
_CITATION_RE = re.compile(r"\[(?:\d+|\?)\]")
_URL_RE = re.compile(r"https?://[^\s)>\]]+")
_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`]*)`")
_HEADING_PREFIX_RE = re.compile(r"^\s{0,3}#{1,6}\s+", re.MULTILINE)
_LIST_PREFIX_RE = re.compile(r"^\s{0,3}(?:[-*+]|\d+[.)])\s+", re.MULTILINE)
_MD_DECORATION_RE = re.compile(r"[*_~|>]+")
_TABLE_SEP_RE = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$", re.MULTILINE)

# 与 config.PAGE_CONFIG 的兜底保持一致；优先使用 config.get_page_config。
_FALLBACK_PAGE_WORDS = (
    (10, 2500),
    (20, 5000),
    (35, 7000),
    (50, 9000),
    (70, 14000),
)


def strip_markdown(text: str) -> str:
    """去掉不影响字数的 Markdown 装饰、链接和引用标记。"""
    text = text or ""
    text = _FENCE_RE.sub(" ", text)
    text = _INLINE_CODE_RE.sub(r"\1", text)
    text = _URL_RE.sub(" ", text)
    text = _CITATION_RE.sub(" ", text)
    text = _TABLE_SEP_RE.sub(" ", text)
    text = _HEADING_PREFIX_RE.sub(" ", text)
    text = _LIST_PREFIX_RE.sub(" ", text)
    text = _MD_DECORATION_RE.sub(" ", text)
    return text


def count_words(text: str) -> int:
    """统一中英字数口径：中文逐字 + 英文/数字连续词各计 1。"""
    clean = strip_markdown(text)
    if not clean.strip():
        return 0
    cjk = len(_CJK_RE.findall(clean))
    # 先把中文替换为空格，避免英文词正则把中文片段也算进去
    latin_source = _CJK_RE.sub(" ", clean)
    latin = len(_LATIN_WORD_RE.findall(latin_source))
    return cjk + latin


def report_max_words(max_pages: int, hard_cap: int = 24000) -> int:
    """按页数返回报告篇幅上限（字数口径与 count_words 一致）。"""
    try:
        pages = max(1, int(max_pages or 15))
    except (TypeError, ValueError):
        pages = 15
    try:
        from config import get_page_config  # 延迟导入，避免测试环境循环依赖

        cfg = get_page_config(pages)
        words = int(cfg.get("skeleton_words") or 5000)
    except Exception:
        words = _FALLBACK_PAGE_WORDS[-1][1]
        for threshold, value in _FALLBACK_PAGE_WORDS:
            if pages <= threshold:
                words = value
                break
        words = min(int(pages * 350), hard_cap)
    return max(500, min(int(words), int(hard_cap)))


def split_chapters(markdown: str) -> List[Dict]:
    """按一至三级标题切章；也兼容 ``---CHAPTER_BREAK---`` 分隔。

    返回 ``[{"index", "title", "level", "content", "raw"}]``。标题行保留在
    ``raw`` 中，``content`` 为去掉标题后的正文；找不到标题时整体作为一章。
    """
    text = markdown or ""
    if not text.strip():
        return []

    if "---CHAPTER_BREAK---" in text:
        parts = [p.strip() for p in text.split("---CHAPTER_BREAK---")]
        parts = [p for p in parts if p]
        chapters = []
        for i, part in enumerate(parts):
            m = re.search(r"^\s{0,3}(#{1,3})\s+(.+)$", part, re.MULTILINE)
            title = m.group(2).strip() if m else f"第{i + 1}章"
            content = re.sub(r"^\s{0,3}#{1,3}\s+.+$", "", part, count=1, flags=re.MULTILINE).strip()
            chapters.append({
                "index": i,
                "title": title,
                "level": len(m.group(1)) if m else 0,
                "content": content,
                "raw": part,
            })
        return chapters

    matches = list(re.finditer(r"^\s{0,3}(#{1,3})\s+(.+)$", text, re.MULTILINE))
    if not matches:
        return [{
            "index": 0,
            "title": "",
            "level": 0,
            "content": text.strip(),
            "raw": text.strip(),
        }]
    chapters = []
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        raw = text[start:end].strip()
        body_start = m.end()
        content = text[body_start:end].strip()
        chapters.append({
            "index": i,
            "title": m.group(2).strip(),
            "level": len(m.group(1)),
            "content": content,
            "raw": raw,
        })
    return chapters


def _split_long_line(line: str, max_words: int) -> List[str]:
    """把超长行按句号/分号切分，避免切断 ``[n]`` 引用标记。"""
    pieces = re.split(r"(?<=[。！？!?；;])\s*", line)
    chunks, current = [], ""
    for piece in pieces:
        if not piece:
            continue
        if current and count_words(current + piece) > max_words:
            chunks.append(current)
            current = piece
        else:
            current += piece
    if current:
        chunks.append(current)
    return chunks or [line]


def split_text_by_words(text: str, max_words: int, overlap_words: int = 200) -> List[str]:
    """按字数切块，优先在换行/段落边界切分，并保留少量重叠。"""
    text = text or ""
    if not text.strip():
        return []
    max_words = max(100, int(max_words or 5000))
    if count_words(text) <= max_words:
        return [text]

    lines: List[str] = []
    for line in text.splitlines(keepends=True):
        if count_words(line) > max_words:
            lines.extend(p + ("\n" if not p.endswith("\n") else "") for p in _split_long_line(line.rstrip("\n"), max_words))
        else:
            lines.append(line)

    chunks: List[str] = []
    current: List[str] = []
    current_words = 0
    for line in lines:
        line_words = count_words(line)
        if current and current_words + line_words > max_words:
            chunks.append("".join(current))
            # 重叠：从尾部回取，避免分片边界丢上下文
            overlap: List[str] = []
            overlap_total = 0
            for prev in reversed(current):
                w = count_words(prev)
                if overlap and overlap_total + w > overlap_words:
                    break
                overlap.insert(0, prev)
                overlap_total += w
            current = overlap
            current_words = overlap_total
        current.append(line)
        current_words += line_words
    if current:
        chunks.append("".join(current))
    return chunks


def _sentence_spans(text: str) -> List[Tuple[int, int]]:
    spans: List[Tuple[int, int]] = []
    start = 0
    for m in re.finditer(r"[。！？!?；;\n]", text or ""):
        end = m.end()
        if end > start:
            spans.append((start, end))
        start = end
    if start < len(text or ""):
        spans.append((start, len(text)))
    return spans


def _normalize_for_match(text: str) -> str:
    text = _CITATION_RE.sub("", text or "")
    return re.sub(r"[\s。！？!?；;，,、：:]+", "", text)


def preserve_citation_markers(source: str, rewritten: str) -> str:
    """确保重写稿不丢原稿中的 ``[n]`` / ``[?]`` 引用标记。

    先按句子匹配原稿与重写稿；能在重写稿中找到对应句子时，把缺失标记补在
    该句末。实在找不到对应句时，把剩余标记补到全文末尾，至少保留可追溯性。
    """
    source = source or ""
    rewritten = rewritten or ""
    if not _CITATION_RE.search(source):
        return rewritten

    target_text = rewritten
    target_spans = _sentence_spans(target_text)
    target_sentences = [target_text[s:e] for s, e in target_spans]
    target_counts = [Counter(_CITATION_RE.findall(s)) for s in target_sentences]
    planned: Dict[int, Counter] = {}
    unmatched: List[str] = []

    # 先把“事实句。[1]”产生的纯引用片段并回前一个源句，避免后续匹配
    # 把 [1] 错挂到下一句。
    source_units: List[str] = []
    for src_start, src_end in _sentence_spans(source):
        piece = source[src_start:src_end]
        leading = re.match(r"^\s*((?:\[\d+\]\s*)+)([\s\S]*)$", piece)
        if leading and source_units and _normalize_for_match(leading.group(2)):
            # 中文常见写法“事实句。[1] 下一句”会把 [1] 切到下一段开头。
            source_units[-1] += leading.group(1)
            piece = leading.group(2)
        if not _normalize_for_match(piece) and _CITATION_RE.search(piece) and source_units:
            source_units[-1] += piece
        else:
            source_units.append(piece)

    pending_citation_only: List[str] = []
    for src_sent in source_units:
        src_cites = _CITATION_RE.findall(src_sent)
        if not src_cites:
            continue
        src_norm = _normalize_for_match(src_sent)
        if not src_norm:
            pending_citation_only.extend(src_cites)
            continue
        best_idx, best_ratio = -1, 0.0
        for i, target_sent in enumerate(target_sentences):
            ratio = SequenceMatcher(None, src_norm, _normalize_for_match(target_sent)).ratio()
            if ratio > best_ratio:
                best_idx, best_ratio = i, ratio
        if best_idx < 0 or best_ratio < 0.45:
            unmatched.extend(src_cites + pending_citation_only)
            pending_citation_only.clear()
            continue

        # 按目标句累计原稿所需次数；多个源句合并成一个目标句时也不会漏补。
        planned.setdefault(best_idx, Counter()).update(src_cites + pending_citation_only)
        pending_citation_only.clear()

    insertions: List[Tuple[int, str]] = []
    for idx, required in planned.items():
        need = required - target_counts[idx]
        if not need:
            continue
        tgt_start, tgt_end = target_spans[idx]
        pos = tgt_end
        while pos > tgt_start and target_text[pos - 1] in "\r\n":
            pos -= 1
        markers = "".join(marker * count for marker, count in need.items())
        insertions.append((pos, markers))

    for pos, add in sorted(insertions, key=lambda x: x[0], reverse=True):
        target_text = target_text[:pos] + add + target_text[pos:]

    unmatched.extend(pending_citation_only)
    if unmatched:
        target_text = target_text.rstrip() + " " + "".join(unmatched)
    return target_text


# 兼容常见命名
restore_citation_markers = preserve_citation_markers
_report_max_words = report_max_words
count_report_words = count_words
split_report_sections = split_chapters
