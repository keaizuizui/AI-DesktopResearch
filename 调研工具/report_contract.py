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


def _citation_fact_tokens(text: str) -> set:
    """年份、金额、比例等事实锚点；排除 [1] 这类引用编号。"""
    body = _CITATION_RE.sub("", text or "")
    return set(re.findall(r"\d+(?:\.\d+)?%?", body))


def citation_sentence_similarity(source: str, target: str) -> float:
    """字符相似度 + 数字/年份重合，避免不同年份的数据句只因句式相近而错配。"""
    source_norm = _normalize_for_match(source)
    target_norm = _normalize_for_match(target)
    if not source_norm or not target_norm:
        return 0.0
    ratio = SequenceMatcher(None, source_norm, target_norm).ratio()
    source_tokens = _citation_fact_tokens(source)
    if source_tokens:
        target_tokens = _citation_fact_tokens(target)
        recall = len(source_tokens & target_tokens) / len(source_tokens)
        ratio += 0.9 * recall
    return ratio


_ADJACENT_DUPLICATE_CITATION_RE = re.compile(
    r"(\[\d+\])(?:[ \t]*\1)+"
)


def _deduplicate_adjacent_citations(text: str) -> Tuple[str, int, List[str]]:
    """折叠同一位置的重复标记；不同编号及跨正文出现的同编号保持不变。"""
    removed: List[str] = []

    def _collapse(match: re.Match) -> str:
        marker = match.group(1)
        count = len(_CITATION_RE.findall(match.group(0)))
        removed.extend([marker] * max(0, count - 1))
        return marker

    normalized = _ADJACENT_DUPLICATE_CITATION_RE.sub(_collapse, text or "")
    return normalized, len(removed), removed


def preserve_citation_markers_with_stats(
    source: str, rewritten: str
) -> Tuple[str, Dict[str, object]]:
    """恢复可可靠归位的引用，并报告未归位而未追加的源引用。

    ``unmatched_count``/``dropped_count`` 按源引用出现次数统计；
    ``unmatched_markers`` 保留对应标记，便于调用方记录或审计。
    同一位置连续重复的标记会折叠，并通过 ``deduplicated_*`` 记录；
    不同编号及不同事实上的同编号引用不会被删除。
    """
    source, source_duplicates, source_duplicate_markers = (
        _deduplicate_adjacent_citations(source or "")
    )
    rewritten, deduplicated_count, deduplicated_markers = (
        _deduplicate_adjacent_citations(rewritten or "")
    )
    deduplicated_count += source_duplicates
    deduplicated_markers = source_duplicate_markers + deduplicated_markers
    empty_stats: Dict[str, object] = {
        "unmatched_count": 0,
        "dropped_count": 0,
        "unmatched_markers": [],
        "deduplicated_count": deduplicated_count,
        "deduplicated_markers": deduplicated_markers,
    }
    if not _CITATION_RE.search(source):
        return rewritten, empty_stats

    # “事实句。[1]”可能把 [1] 切到下一段开头或独立片段，先并回前一源句。
    source_units: List[str] = []
    for src_start, src_end in _sentence_spans(source):
        piece = source[src_start:src_end]
        leading = re.match(r"^\s*((?:\[\d+\]\s*)+)([\s\S]*)$", piece)
        if leading and source_units and _normalize_for_match(leading.group(2)):
            source_units[-1] += leading.group(1)
            piece = leading.group(2)
        if not _normalize_for_match(piece) and _CITATION_RE.search(piece) and source_units:
            source_units[-1] += piece
        else:
            source_units.append(piece)

    target_text = rewritten
    target_spans = _sentence_spans(target_text)
    target_sentences = [target_text[s:e] for s, e in target_spans]
    target_counts = [Counter(_CITATION_RE.findall(s)) for s in target_sentences]
    planned: Dict[int, Counter] = {}
    unmatched: List[str] = []
    pending_citation_only: List[str] = []
    source_records: List[Tuple[str, List[str]]] = []

    for src_sent in source_units:
        src_cites = _CITATION_RE.findall(src_sent)
        if not src_cites:
            continue
        src_norm = _normalize_for_match(src_sent)
        if not src_norm:
            pending_citation_only.extend(src_cites)
            continue
        source_records.append((src_norm, src_cites + pending_citation_only))
        pending_citation_only = []

    # 保持源句/目标句顺序的对齐。一个目标句可对应多个源句（统稿合并句），
    # 但一个源句只选一个目标句，避免不同事实的引用无序堆积。
    n, m = len(source_records), len(target_sentences)
    ratios: List[List[float]] = []
    for src_norm, _ in source_records:
        row = []
        for target_sent in target_sentences:
            ratio = citation_sentence_similarity(src_norm, target_sent)
            row.append(ratio if ratio >= 0.45 else 0.0)
        ratios.append(row)

    dp = [[0.0] * (m + 1) for _ in range(n + 1)]
    choices = [[""] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            candidates = [
                (dp[i - 1][j], "skip_source"),
                (dp[i][j - 1], "skip_target"),
            ]
            if ratios[i - 1][j - 1] > 0:
                candidates.append((
                    dp[i - 1][j - 1] + ratios[i - 1][j - 1], "match"))
                if i > 1 and choices[i - 1][j] in ("match", "merge"):
                    # 前一源句已经落在同一个目标句，当前句才能合并进来。
                    candidates.append((
                        dp[i - 1][j] + ratios[i - 1][j - 1], "merge"))
            # 同分时优先匹配，其次合并，保证可重复的回溯路径。
            best_value, best_choice = max(
                candidates,
                key=lambda item: (item[0], item[1] in ("match", "merge")))
            dp[i][j] = best_value
            choices[i][j] = best_choice

    i, j = n, m
    matched: List[Tuple[int, List[str]]] = []
    while i > 0 and j > 0:
        choice = choices[i][j]
        if choice in ("match", "merge"):
            matched.append((j - 1, source_records[i - 1][1]))
            i -= 1
            if choice == "match":
                j -= 1
        elif choice == "skip_source":
            unmatched.extend(source_records[i - 1][1])
            i -= 1
        else:
            j -= 1
    while i > 0:
        unmatched.extend(source_records[i - 1][1])
        i -= 1
    unmatched.reverse()
    for target_idx, cites in matched:
        planned.setdefault(target_idx, Counter()).update(cites)

    insertions: List[Tuple[int, str]] = []
    for idx, required in planned.items():
        need = required - target_counts[idx]
        if not need:
            continue
        tgt_start, tgt_end = target_spans[idx]
        pos = tgt_end
        while pos > tgt_start and target_text[pos - 1] in "\r\n":
            pos -= 1
        # 先按源出现次数补回，再由相邻去重折叠同位置重复；
        # Counter 仍会核减目标句中已经存在的引用标记。
        markers = "".join(marker * count for marker, count in need.items())
        insertions.append((pos, markers))

    for pos, add in sorted(insertions, key=lambda x: x[0], reverse=True):
        target_text = target_text[:pos] + add + target_text[pos:]

    target_text, added_dupes, added_markers = _deduplicate_adjacent_citations(
        target_text
    )
    deduplicated_count += added_dupes
    deduplicated_markers.extend(added_markers)

    unmatched.extend(pending_citation_only)
    stats: Dict[str, object] = {
        "unmatched_count": len(unmatched),
        "dropped_count": len(unmatched),
        "unmatched_markers": list(unmatched),
        "deduplicated_count": deduplicated_count,
        "deduplicated_markers": deduplicated_markers,
    }
    return target_text, stats


def preserve_citation_markers(source: str, rewritten: str) -> str:
    """按对应句子及出现次数保全引用；无法归位的标记不再集中追加。"""
    restored, _stats = preserve_citation_markers_with_stats(source, rewritten)
    return restored


# 兼容常见命名
restore_citation_markers = preserve_citation_markers
_report_max_words = report_max_words
count_report_words = count_words
split_report_sections = split_chapters
