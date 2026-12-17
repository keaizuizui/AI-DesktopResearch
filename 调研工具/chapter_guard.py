#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""章节质量契约：确定性、零 LLM、可离线回放。

供写作、统稿和交付前调用，只检查传入的正文章节。参考文献、来源附录和
免责声明不应交给 :func:`validate_chapters` 按大纲正文章节校验。

设计原则是“宁可漏报极短的特殊稿件，也不误杀正常短摘要、列表和表格”：
- 单章 ``expected_title`` 仅作为参考信息，不强制与标题完全相等；
- 大纲数量、顺序和标题相似性只在批量接口中检查；
- ``【AI训练知识】`` 是受限来源标记，不是质量缺陷；
- 只有明显的失败/补搜占位、元回复、结构残缺、引用堆积才判无效。

``issues`` 使用稳定的机器可读代码，例如 ``empty_body``、``meta_reply``、
``unfinished_heading``、``truncated_table``、``citation_spam``。批量结果会
给单章问题加 ``chapter_{index}:`` 前缀。
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Sequence

# 正文至少包含的文字/数字。短列表和有效表格行使用更低的豁免阈值。
_MIN_SUBSTANTIVE_CHARS = 4
_MIN_SHORT_FORM_CHARS = 4

# 连续 8 个引用才报警；7 个及以下视为合理的密集引用。
_CITATION_TOKEN = r"\[(?:\d+|\?)\]"
_CITATION_RE = re.compile(_CITATION_TOKEN)
_CITATION_RUN_RE = re.compile(
    _CITATION_TOKEN + r"(?:[ \t]*" + _CITATION_TOKEN + r"){7,}"
)

_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*$")
_ANY_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+")
_LIST_RE = re.compile(r"^\s{0,3}(?:[-*+]|\d+[.)])\s+\S+")
_TABLE_SEPARATOR_RE = re.compile(
    r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$"
)
_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$|^[^|\n]+\|[^|\n]*$")
_FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})(.*)$")

# 只剔除机器生成的审计/覆盖说明，普通引用块仍计入正文。
_SYSTEM_NOTICE_RE = re.compile(
    r"质量门禁未通过|无来源/推断|数值未命中|引用支持率偏低|"
    r"素材覆盖说明|以上声明请结合原文来源复核|"
    r"个章节由\s*AI\s*训练知识补写"
)

_META_PATTERNS = (
    re.compile(r"【本章内容】[^。！？\n]{0,100}(?:为空|是空|未提供|未收到|没有|缺失)"),
    re.compile(r"(?:你的|您的|你提供的|您提供的|所提供的|当前消息|用户消息|收到的)[^。！？\n]{0,50}(?:正文|内容|原文|稿件|材料)[^。！？\n]{0,20}(?:为空|是空|未提供|未收到|缺失)"),
    re.compile(r"(?:请|麻烦|请您|需要你)[^。！？\n]{0,24}(?:提供|粘贴|发送|补充)[^。！？\n]{0,40}(?:完整)?(?:正文|原文|内容|稿件)"),
    re.compile(r"请把[^。！？\n]{0,40}(?:正文|原文|内容|稿件)[^。！？\n]{0,30}粘贴"),
    re.compile(r"(?:无法|不能|没法)(?:进行)?(?:润色|续写)|无法在缺少[^。！？\n]{0,30}(?:正文|原文|稿件)[^。！？\n]{0,20}(?:润色|改写)"),
    re.compile(r"(?:缺少|没有|未收到|未提供)[^。！？\n]{0,30}(?:正文|原文|稿件)[^。！？\n]{0,30}(?:润色|改写|输出)"),
    re.compile(r"(?:没有取得|未取得|未看到|未收到)[^。！？\n]{0,30}(?:需要)?(?:润色|改写)?[^。！？\n]{0,20}(?:正文|内容|原文)"),
)
# 这些表述几乎只可能出现在模型对空输入的回复中，长回复也不能豁免。
_STRONG_META_PATTERNS = (
    _META_PATTERNS[0],
    _META_PATTERNS[2],
    _META_PATTERNS[3],
    _META_PATTERNS[4],
)

_PLACEHOLDER_RE = re.compile(
    r"本章(?:生成|写作|撰写|补写)?失败|"
    r"本章补搜\s*\d*\s*次仍无素材|"
    r"AI\s*知识填充(?:未产出有效正文|已关闭)|"
    r"未收到本章正文|请提供后润色|无法提取核心发现|本章无素材"
)

# 明确的未完句标志。普通标题/列表没有句号并不在此列。
_CONTINUATION_PUNCT = "，,、：:；;（(【「『"
_CUTOFF_PHRASE_RE = re.compile(
    r"(?:升至|降至|增至|减至|达到|约为|占比为|占比|由|从|截至|"
    r"位居|超过|(?<!较为)(?<!相对)接近|预计|主要包括|分别为|如下|如图|见表)$"
)
_UNFINISHED_HEADING_RE = re.compile(r"[，,、：:；;–—-]$|" + _CUTOFF_PHRASE_RE.pattern)
_TERMINAL_PUNCT = "。！？!?；;…”\"」』）)]"
_COMPLETE_BODY_END_RE = re.compile(r"[。！？!?][”\"’」』）)]*$")
_NOMINAL_FRAGMENT_RE = re.compile(
    r"^(?P<modifier>[\u3400-\u4dbf\u4e00-\u9fff]{2,8})的"
    r"(?P<head>[\u3400-\u4dbf\u4e00-\u9fff]{2,6})$"
)
_NOMINAL_MODIFIER_BLOCK_RE = re.compile(
    r"本章|下一章|上一章|前文|后文|综上|总之|此外|同时|但是|然而|因此|"
    r"所以|首先|其次|最后|接下来|例如|比如|其中|分析|讨论|探讨|说明|"
    r"显示|表明|认为|指出|预计|将|应|需|可|要"
)
# “规格优势”“规模优势”等是完整偏正短语；只有单独落在“规格”等
# 量化/属性中心词上才像未写完的宾语，避免把完整名词短语误判为断尾。
_NOMINAL_INCOMPLETE_HEAD_SUFFIXES = (
    "规格", "价格", "规模", "份额", "增速", "数量", "结构", "能力",
    "占比", "水平", "数据", "现状", "布局", "路径", "模式", "进展",
)
_REFERENCE_HEADING_RE = re.compile(
    r"^\s{0,3}#{1,6}\s+(?:参考文献|参考资料|引用文献|资料来源|来源)\s*$"
)

_NORMALIZE_PUNCT_RE = re.compile(
    r"[\s\*`>『』「」\"'“”‘’：:，,。．\.、；;（）()\[\]【】"
    r"\-—_/\\|！？!?<>]+"
)
_TITLE_TAG_RE = re.compile(r"【[^】]{0,40}】")
_CHAPTER_PREFIX_RE = re.compile(
    r"^\s*第\s*[0-9一二三四五六七八九十百]+\s*[章节回部分]"
    r"\s*[：:、.．\-—]?\s*"
)
_NUMBER_PREFIX_RE = re.compile(r"^\s*\d+(?:\.\d+)*\s*[.、]?\s*")
_TITLE_MATCH_THRESHOLD = 0.58
_SAME_POSITION_TITLE_THRESHOLD = 0.38


def _is_system_notice(line: str) -> bool:
    stripped = line.lstrip()
    return stripped.startswith(">") and bool(_SYSTEM_NOTICE_RE.search(line))


def _is_table_separator(line: str) -> bool:
    return "|" in line and bool(_TABLE_SEPARATOR_RE.match(line))


def _is_table_row(line: str) -> bool:
    return bool(line.strip()) and "|" in line and not _is_table_separator(line)


def _table_cell_count(line: str) -> int:
    value = line.strip()
    if value.startswith("|"):
        value = value[1:]
    if value.endswith("|"):
        value = value[:-1]
    return len(value.split("|")) if value else 0


def _analyze_tables(lines: List[str]):
    """返回表格数据、空表和末尾断表信息。"""
    separators = {i for i, line in enumerate(lines) if _is_table_separator(line)}
    headers = {
        i - 1 for i in separators
        if i > 0 and _is_table_row(lines[i - 1])
    }

    without_data = False
    has_data = False
    for sep in sorted(separators):
        found = False
        j = sep + 1
        while j < len(lines):
            line = lines[j]
            if not line.strip():
                break
            if j in separators:
                break
            if j in headers:
                j += 1
                continue
            if not _is_table_row(line):
                break
            found = True
            has_data = True
            j += 1
        if not found:
            without_data = True

    truncated = False
    last = _last_content_index(lines)
    if last is not None and last > 0 and _is_table_row(lines[last]):
        # 找到该表最近的分隔行/表头，用于核对列数。
        sep = None
        for i in range(last - 1, -1, -1):
            if not lines[i].strip():
                break
            if i in separators:
                sep = i
                break
        if sep is not None:
            expected = _table_cell_count(lines[sep])
            actual = _table_cell_count(lines[last])
            raw_last = _CITATION_RE.sub("", lines[last]).rstrip()
            unfinished_phrase = bool(
                raw_last and raw_last[-1] in _CONTINUATION_PUNCT
            ) or bool(_CUTOFF_PHRASE_RE.search(raw_last))
            missing_columns = (
                expected >= 3 and actual > 0 and actual <= expected - 2
                and not raw_last.endswith("|")
            )
            if unfinished_phrase or missing_columns:
                truncated = True

    return {
        "separators": separators,
        "headers": headers,
        "has_data": has_data,
        "without_data": without_data,
        "truncated": truncated,
    }


def _last_content_index(lines: List[str]) -> Optional[int]:
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip():
            return i
    return None


def _fence_unclosed(lines: List[str]) -> bool:
    char = ""
    length = 0
    for line in lines:
        match = _FENCE_RE.match(line)
        if not match:
            continue
        run = match.group(1)
        if not char:
            char, length = run[0], len(run)
            continue
        if run[0] == char and len(run) >= length and not match.group(2).strip():
            char, length = "", 0
    return bool(char)


def _extract_title(text: str) -> str:
    match = re.search(r"^\s{0,3}#{1,6}\s+(.+?)\s*$", text, re.MULTILINE)
    return match.group(1).strip() if match else ""


def _normalize_title(title: str) -> str:
    value = str(title or "").lower().strip()
    value = _TITLE_TAG_RE.sub("", value)
    value = _CHAPTER_PREFIX_RE.sub("", value)
    value = _NUMBER_PREFIX_RE.sub("", value)
    value = _NORMALIZE_PUNCT_RE.sub("", value)
    return value


def _title_similarity(actual: str, expected: str) -> float:
    if str(actual or "").strip() and str(actual or "").strip() == str(expected or "").strip():
        return 1.0
    left, right = _normalize_title(actual), _normalize_title(expected)
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    ratio = SequenceMatcher(None, left, right).ratio()
    if min(len(left), len(right)) >= 3 and (left in right or right in left):
        ratio = max(ratio, 0.82)

    # 中文长标题常被统稿压缩成短主题（“渠道结构与消费场景变迁”→“渠道变革”）。
    # 用二元组召回补充字符序列相似度；批量校验仍要求全局一对一和位置复核。
    if min(len(left), len(right)) >= 4:
        shorter, longer = (left, right) if len(left) <= len(right) else (right, left)
        bigrams = {shorter[i:i + 2] for i in range(len(shorter) - 1)}
        if bigrams:
            overlap = sum(
                1 for i in range(len(longer) - 1) if longer[i:i + 2] in bigrams
            ) / len(bigrams)
            ratio = max(ratio, 0.55 * overlap)
    return float(ratio)


def _effective_content(lines: List[str], tables) -> str:
    """删除标题、引用、表格表头/分隔线及 Markdown 装饰后的数据正文。"""
    pieces: List[str] = []
    for i, original in enumerate(lines):
        if _ANY_HEADING_RE.match(original):
            continue
        if i in tables["separators"] or i in tables["headers"]:
            continue
        if _is_system_notice(original):
            continue
        line = _CITATION_RE.sub(" ", original)
        line = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", line)
        line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)
        line = re.sub(r"https?://\S+", " ", line)
        line = re.sub(r"^\s{0,3}(?:>|[-*+]|\d+[.)])\s+", " ", line)
        line = line.replace("|", " ")
        pieces.append(line)
    content = "\n".join(pieces)
    # 只统计文字和数字，避免一串标点或 Markdown 符号冒充正文。
    return "".join(re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaffA-Za-z0-9]", content))


def _looks_like_meta_reply(text: str, effective_len: int) -> bool:
    if any(pattern.search(text) for pattern in _STRONG_META_PATTERNS):
        return True
    if effective_len >= 400:
        return False
    return any(pattern.search(text) for pattern in _META_PATTERNS)


def _looks_like_placeholder(text: str, effective_len: int) -> bool:
    # 长章节里顺带提到“补搜失败”不等于整章是占位；没有多少有效正文才拒绝。
    return effective_len < 120 and bool(_PLACEHOLDER_RE.search(text))


def _body_cutoff(lines: List[str], last: int, in_fence: bool, table_truncated: bool) -> bool:
    if in_fence or table_truncated or _is_table_row(lines[last]):
        return False
    line = lines[last].rstrip()
    if _ANY_HEADING_RE.match(line):
        return False
    compact = line.strip()
    if not compact:
        return False

    citation_stripped = _CITATION_RE.sub("", line).rstrip()
    if not citation_stripped:
        return False
    if citation_stripped[-1] in _TERMINAL_PUNCT or citation_stripped[-1] == "|":
        return False
    if citation_stripped[-1] in _CONTINUATION_PUNCT:
        return True
    if _CUTOFF_PHRASE_RE.search(citation_stripped):
        return True

    # 没有句末标点可能只是作者省略句号；仅靠段落长度不能证明被截断。
    return False


def _trailing_noun_fragment(lines: List[str], last: int) -> bool:
    """识别完整正文后突然出现的短名词性断尾，如“头部企业的规格”。

    只接受独立短段、受限的“定语的+中心词”结构，并且前一段必须是完整
    正文或更深一级标题。列表、表格、参考文献和含并列/叙述结构的行不判。
    """
    raw = lines[last].strip()
    if not raw or raw != lines[last].rstrip().strip():
        return False
    if (
        _ANY_HEADING_RE.match(raw) or _LIST_RE.match(raw)
        or _is_table_row(raw) or raw.startswith((">", "[", "!", "```", "~~~"))
    ):
        return False
    if any(_REFERENCE_HEADING_RE.match(line) for line in lines[:last]):
        return False

    compact = _CITATION_RE.sub("", raw).strip()
    if not compact or compact[-1] in _TERMINAL_PUNCT + _CONTINUATION_PUNCT:
        return False
    if re.search(r"[，,、：:；;（(）)【】\[\]0-9A-Za-z]", compact):
        return False
    if "与" in compact or "和" in compact or "及" in compact:
        return False
    match = _NOMINAL_FRAGMENT_RE.fullmatch(compact)
    if not match:
        return False
    modifier, head = match.group("modifier"), match.group("head")
    if _NOMINAL_MODIFIER_BLOCK_RE.search(modifier + head):
        return False
    if not any(head.endswith(suffix) for suffix in _NOMINAL_INCOMPLETE_HEAD_SUFFIXES):
        return False

    previous = None
    for index in range(last - 1, -1, -1):
        if lines[index].strip():
            previous = lines[index].strip()
            break
    if previous is None:
        return False
    if _ANY_HEADING_RE.match(previous):
        top_heading = next(
            (m for line in lines[:last] if (m := _HEADING_RE.match(line))), None
        )
        previous_heading = _HEADING_RE.match(previous)
        if not top_heading or not previous_heading:
            return False
        return len(previous_heading.group(1)) > len(top_heading.group(1))
    if _is_table_row(previous) or _LIST_RE.match(previous):
        return False
    previous_text = _CITATION_RE.sub("", previous).rstrip()
    return bool(_COMPLETE_BODY_END_RE.search(previous_text))


def analyze_chapter(
    text: str,
    expected_title: Optional[str] = None,
    index: Optional[int] = None,
) -> Dict:
    """分析单个章节，不调用 LLM、不访问网络。

    ``expected_title`` 只参与返回值中的相似度参考，不影响 ``valid``；
    大纲标题一致性请使用 :func:`validate_chapters`。
    """
    raw = text if isinstance(text, str) else ""
    lines = raw.splitlines()
    tables = _analyze_tables(lines)
    effective = _effective_content(lines, tables)
    effective_len = len(effective)
    issues: List[str] = []
    likely_meta = _looks_like_meta_reply(raw, effective_len)
    placeholder = _looks_like_placeholder(raw, effective_len)
    citation_spam = bool(_CITATION_RUN_RE.search(raw))

    # 元回复中的“请提供正文、我将保留结构”等文字不是有效章节内容。
    if likely_meta:
        effective_len = 0
        issues.append("meta_reply")
    if placeholder:
        issues.append("placeholder")

    has_short_form = (tables["has_data"] and effective_len >= _MIN_SHORT_FORM_CHARS) or (
        any(_LIST_RE.match(line) for line in lines)
        and effective_len >= _MIN_SHORT_FORM_CHARS
    )
    if effective_len == 0 or (
        effective_len < _MIN_SUBSTANTIVE_CHARS and not has_short_form
    ):
        issues.append("empty_body")

    if citation_spam:
        issues.append("citation_spam")
    if tables["without_data"]:
        issues.append("table_without_data")

    truncated = False
    if _fence_unclosed(lines):
        issues.append("unclosed_code_fence")
        truncated = True

    top_heading = next(
        (_HEADING_RE.match(line) for line in lines if _HEADING_RE.match(line)),
        None,
    )
    top_level = len(top_heading.group(1)) if top_heading else 1

    last = _last_content_index(lines)
    if last is not None:
        last_line = lines[last]
        heading = _HEADING_RE.match(last_line)
        if heading:
            heading_text = heading.group(2).strip()
            if _UNFINISHED_HEADING_RE.search(heading_text):
                issues.append("unfinished_heading")
                truncated = True
            elif len(heading.group(1)) > top_level and effective_len >= 8:
                # 章末更深一级标题后没有任何正文，通常是统稿/续写在标题处截断。
                issues.append("empty_trailing_heading")
                truncated = True

    if tables["truncated"]:
        issues.append("truncated_table")
        truncated = True

    if last is not None and _body_cutoff(
        lines, last, _fence_unclosed(lines), tables["truncated"]
    ):
        issues.append("sudden_cutoff")
        truncated = True
    elif last is not None and _trailing_noun_fragment(lines, last):
        issues.append("trailing_noun_fragment")
        truncated = True

    # 去重并保持固定顺序。
    issues = list(dict.fromkeys(issues))
    title = _extract_title(raw)
    result = {
        "valid": not issues,
        "effective_chars": effective_len,
        "issues": issues,
        "likely_meta_reply": likely_meta,
        "truncated": truncated,
        "citation_spam": citation_spam,
        "index": index,
        "title": title,
    }
    if expected_title is not None:
        result["expected_title"] = str(expected_title)
        result["title_similarity"] = round(_title_similarity(title, str(expected_title)), 4)
    return result


def _match_outline_titles(actual_titles: Sequence[str], expected_titles: Sequence[str]):
    """全局一对一匹配，优先同位置，避免重排时重复抢占同一标题。"""
    candidates = []
    for i, actual in enumerate(actual_titles):
        for j, expected in enumerate(expected_titles):
            similarity = _title_similarity(actual, expected)
            if similarity >= _TITLE_MATCH_THRESHOLD or (
                i == j and similarity >= _SAME_POSITION_TITLE_THRESHOLD
            ):
                candidates.append((-similarity, abs(i - j), i, j))
    candidates.sort()

    actual_to_expected: Dict[int, int] = {}
    expected_to_actual: Dict[int, int] = {}
    for _neg_sim, _distance, i, j in candidates:
        if i in actual_to_expected or j in expected_to_actual:
            continue
        actual_to_expected[i] = j
        expected_to_actual[j] = i
    return actual_to_expected, expected_to_actual


def validate_chapters(
    chapters: List[str],
    expected_titles: Optional[List[str]] = None,
) -> Dict:
    """批量校验正文章节，并可选核对大纲数量、顺序和标题相似性。

    ``invalid_indices`` 是实际章节列表的零基下标；缺失的大纲章没有实际下标，
    只通过 ``missing_chapter:{大纲下标}`` 报告。参考文献/来源附录不要传入。
    """
    raw_chapters = chapters if isinstance(chapters, (list, tuple)) else []
    analyses = [analyze_chapter(ch, index=i) for i, ch in enumerate(raw_chapters)]
    issues: List[str] = []
    invalid_indices = {i for i, item in enumerate(analyses) if not item["valid"]}

    if not raw_chapters:
        issues.append("no_chapters")

    expected: List[str] = []
    if expected_titles:
        if isinstance(expected_titles, str):
            expected = [expected_titles]
        else:
            expected = [str(title) for title in expected_titles]

    if expected:
        if len(raw_chapters) != len(expected):
            issues.append(
                f"chapter_count_mismatch:expected={len(expected)},"
                f"actual={len(raw_chapters)}"
            )

        actual_titles = [item.get("title", "") for item in analyses]
        actual_to_expected, expected_to_actual = _match_outline_titles(
            actual_titles, expected
        )

        for i, item in enumerate(analyses):
            expected_title = expected[i] if i < len(expected) else ""
            item["expected_title"] = expected_title
            item["title_similarity"] = (
                round(_title_similarity(actual_titles[i], expected_title), 4)
                if i < len(expected) else 0.0
            )

            if i in actual_to_expected:
                j = actual_to_expected[i]
                if j != i:
                    issues.append(f"order_mismatch:{i}:expected_position={j}")
                    invalid_indices.add(i)
            elif i < len(expected):
                issues.append(f"title_mismatch:{i}")
                invalid_indices.add(i)
            else:
                issues.append(f"unexpected_chapter:{i}")
                invalid_indices.add(i)

        for j in range(len(expected)):
            if j not in expected_to_actual:
                issues.append(f"missing_chapter:{j}")

    for i, item in enumerate(analyses):
        for code in item["issues"]:
            issues.append(f"chapter_{i}:{code}")

    return {
        "valid": not issues,
        "issues": issues,
        "chapters": analyses,
        "invalid_indices": sorted(invalid_indices),
    }
