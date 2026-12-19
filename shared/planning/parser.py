# -*- coding: utf-8 -*-
"""Phase 2 Stage A：历史计划书宽松标题解析器与旧批 dict 同构适配。

纯标准库、零桌面依赖、零网络/文件 IO（调用方负责读夹具/artifact）。

解析策略来自计划 §1.3/§3.2 编制者实跑核实：
- 真实历史标题为 ``【批次1】宏观层：…``（``】`` 后紧跟标题文字而非冒号），
  engine 旧正则要求批次号后紧跟冒号/破折号，故 4 个真实样本全部 0 命中；
- 本解析器使用 compile 时带 ``re.M`` 的宽松标题正则，支持可选加粗 ``**``、
  阿拉伯/中文批次号；
- 块内只接受显式列表/序号标记的查询行，复用旧解析器的保守约束
  （每块前 8 个非空行、query 长度严格大于 5 且严格小于 100——端点 5/100
  均不收录、每批最多 8 条），在非查询段落处自然收敛。
"""

import hashlib
import re
from typing import List, Optional

from .model import (
    LAYER_MACRO,
    LAYER_MESO,
    LAYER_MICRO,
    STATUS_FALLBACK,
    STATUS_PARSED,
    DecompositionPlan,
    PlanBatch,
    PlanQuery,
    infer_layer,
)

# 注意：re.M 必须在 compile 时传入（计划 §1.3 记录过把 re.M 误传给 finditer pos 的陷阱）。
HEADING_RE = re.compile(
    r"^\s*(?:\*\*)?【?批次\s*([0-9一二三四五]+)】?\s*(.*?)(?:\*\*)?\s*$",
    re.M,
)

# “每批进行2轮” / “每批 2 轮” → local_query_rounds
ROUNDS_RE = re.compile(r"每批(?:进行)?\s*(\d{1,2})\s*轮")

# 查询行标记：'- '/'* '（要求其后至少一个空白，避免误吞 **加粗段**）、
# '•'（空白可选）、'1.'/'1、'/'1)'/'1）' 序号。
QUERY_LINE_RE = re.compile(
    r"^\s*(?:[-*][ \t]+|•[ \t]*|\d{1,2}\s*[.、)）]\s*)(.+?)\s*$"
)

_CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5}

MAX_BLOCK_NONEMPTY_LINES = 8
MAX_QUERIES_PER_BATCH = 8
# 查询长度边界为严格不等式（与下方 if 条件一致）：仅收录 5 < len < 100 的 query，
# 即长度恰为 5 或 100 的端点都被排除；P3-2 仅订正注释，未改变任何过滤行为。
MIN_QUERY_LEN = 5
MAX_QUERY_LEN = 100


def _heading_index(raw_number: str, occurrence: int) -> int:
    """标题号 → int；中文小映射未覆盖/异常形态按出现顺序编号。"""
    if raw_number.isdigit():
        return int(raw_number)
    return _CN_NUM.get(raw_number, occurrence)


def _parse_block_queries(block: str) -> List[PlanQuery]:
    """从一个标题块正文中保守收集查询词（上限/长度与旧解析器一致）。"""
    queries: List[PlanQuery] = []
    nonempty_lines = [line.strip() for line in block.splitlines() if line.strip()]
    for line in nonempty_lines[:MAX_BLOCK_NONEMPTY_LINES]:
        match = QUERY_LINE_RE.match(line)
        if not match:
            continue
        query_text = match.group(1).strip()
        if MIN_QUERY_LEN < len(query_text) < MAX_QUERY_LEN:
            queries.append(PlanQuery(text=query_text, ordinal=len(queries) + 1))
            if len(queries) >= MAX_QUERIES_PER_BATCH:
                break
    return queries


def parse_decomposition_plan(
    plan_text: Optional[str],
    *,
    plan_id: str = "",
    task_id: str = "",
    max_batches: int = 6,
) -> DecompositionPlan:
    """把计划书文本解析为 :class:`DecompositionPlan`；任何输入都不抛异常。

    ``fallback`` 状态下必须区分两种输入形态（P3-1 订正）：

    1. 非字符串 / None / 空串 / 纯空白：``parse_status="fallback"`` 但
       **batches 为空列表**，且 ``source_char_count=0``、``source_sha1=""``，
       由 validate() 报告 ``empty_plan_text``；
    2. 非空文本但解析不到任何批次标题：``parse_status="fallback"`` 并构造
       宏/中/微 3 个空查询占位批次（不复制 engine 的关键词兜底，那是执行层
       逻辑，保留在 engine 不动）。

    只有命中至少一个批次标题时才返回 ``heading_parsed``。
    """
    # 1) 空 / 纯空白 / 非字符串输入：不抛异常；无可解析文本统一按 0 字符计，
    #    使 validate() 报告 empty_plan_text（空白字符不构成有效计划书）。
    if not isinstance(plan_text, str) or not plan_text.strip():
        return DecompositionPlan(
            plan_id=plan_id,
            task_id=task_id,
            parse_status=STATUS_FALLBACK,
            batches=[],
            source_sha1="",
            source_char_count=0,
        )

    # 2) 来源元数据。
    source_sha1 = hashlib.sha1(plan_text.encode("utf-8")).hexdigest()
    source_char_count = len(plan_text)

    # 3) 宽松标题匹配（全量匹配用于块边界；构造时按 max_batches 截断）。
    all_headings = list(HEADING_RE.finditer(plan_text))
    if max_batches and max_batches > 0:
        selected_headings = all_headings[:max_batches]
    else:
        selected_headings = all_headings

    # 4-5) 构造批次。
    batches: List[PlanBatch] = []
    if selected_headings:
        for i, match in enumerate(selected_headings):
            occurrence = i + 1
            index = _heading_index(match.group(1), occurrence)
            title = match.group(2).replace("**", "").strip()
            next_start = (
                all_headings[i + 1].start()
                if i + 1 < len(all_headings)
                else len(plan_text)
            )
            block = plan_text[match.end():next_start]
            batches.append(
                PlanBatch(
                    index=index,
                    title=title,
                    layer=infer_layer(title),
                    queries=_parse_block_queries(block),
                    source_ordinal=match.start(2),
                )
            )
        parse_status = STATUS_PARSED
    else:
        # 标题数 = 0：3 个空查询占位批次（仅结构化占位；执行兜底仍由 engine 旧逻辑负责）。
        batches = [
            PlanBatch(index=1, title="宏观层", layer=LAYER_MACRO, queries=[]),
            PlanBatch(index=2, title="中观层", layer=LAYER_MESO, queries=[]),
            PlanBatch(index=3, title="微观层", layer=LAYER_MICRO, queries=[]),
        ]
        parse_status = STATUS_FALLBACK

    # 6) 双迭代命名：本地查询扩展轮次可解析；GPTR 服务侧迭代桌面无法从计划书确定。
    rounds_match = ROUNDS_RE.search(plan_text)
    local_query_rounds: Optional[int] = int(rounds_match.group(1)) if rounds_match else None
    gptr_iterations: Optional[int] = None

    # levels 按批次顺序去重派生。
    levels: List[str] = []
    for batch in batches:
        if batch.layer not in levels:
            levels.append(batch.layer)

    # 7) plan_id/task_id 透传（plan_id 为空时模型 __post_init__ 自动生成）。
    return DecompositionPlan(
        plan_id=plan_id,
        task_id=task_id,
        source_sha1=source_sha1,
        source_char_count=source_char_count,
        parse_status=parse_status,
        batches=batches,
        local_query_rounds=local_query_rounds,
        gptr_iterations=gptr_iterations,
        levels=levels,
        substudy_ids=[],
    )


def to_legacy_search_batches(
    plan: DecompositionPlan, *, max_results: int = 5,
    with_batch_id: bool = False,
) -> List[dict]:
    """转换为与 ``engine._parse_search_batches`` 成功批同构的三键 dict 列表。

    返回 ``[{"queries": [str, ...], "max_results": int, "description": title[:40]}]``。
    Phase 2 内无生产调用方（仅测试锁定结构），供 Phase 3 新旧解析影子对比，
    避免被误读为已接入搜索执行链。

    [Phase3 Step5] ``with_batch_id=True`` 时仅**加法** ``batch_id``（pb_ 稳定
    键）与 ``layer`` 两键，queries/顺序/数量及其余三键保持不变；缺省 False 时
    返回结构与 Phase2 逐键一致（既有快照/键集合测试锁定零 diff）。
    """
    legacy: List[dict] = []
    for batch in plan.batches:
        item = {
            "queries": [query.text for query in batch.queries],
            "max_results": max_results,
            "description": batch.title[:40],
        }
        if with_batch_id:
            item["batch_id"] = batch.batch_id
            item["layer"] = batch.layer
        legacy.append(item)
    return legacy
