# -*- coding: utf-8 -*-
"""Phase 2 Stage A：结构化分解计划（DecompositionPlan）纯数据模型。

仅依赖 Python 标准库（dataclasses/uuid），不 import 桌面 ``调研工具``，
可被未来 GPTR 侧、脚本与离线测试复用。

设计依据：``docs/plans/2026-12-18-phase-2-decomposition-plan-and-search-trace-workflow.md``
§3.1（D-NAMING=N1：``gptr_iterations`` / ``local_query_rounds`` 双迭代命名）。
"""

from dataclasses import asdict, dataclass, field, fields
from typing import Any, Dict, List, Optional
import re
import uuid

# ---- schema / 状态 / 解析器常量 -------------------------------------------

PLAN_SCHEMA_VERSION = "decomposition_plan.v1"

LAYER_MACRO = "macro"
LAYER_MESO = "meso"
LAYER_MICRO = "micro"
LAYER_CROSS = "cross"
LAYER_ENTITY = "entity"
LAYER_UNKNOWN = "unknown"

STATUS_PARSED = "heading_parsed"
STATUS_FALLBACK = "fallback"

PARSER_NAME = "phase2_heading_parser"
PARSER_VERSION = "1.0.0"

# ---- 层级推断关键词（模块级常量元组，测试锁定 4 样本标题判定） -------------
# 顺序敏感：交叉/参照/对标必须先于 micro（交叉批标题内可能出现“成本”等微观词）。

CROSS_KEYWORDS = ("交叉", "参照", "对标")
MACRO_KEYWORDS = ("宏观", "总量", "大盘", "规模")
MESO_KEYWORDS = ("中观", "品牌", "竞争格局", "份额", "价格带")
MICRO_KEYWORDS = ("微观", "消费者", "动销", "供应链", "产能", "成本", "渠道终端")
ENTITY_KEYWORDS = ("实体", "企业", "公司")

# [P1-3 评审修复] 开头紧邻的显式层级前缀。匹配前允许跳过标题装饰：
# 前导 # 标题号、空白、加粗 **、【批次N】/批次N 标记、阿拉伯/中文序号。
# 层级词必须出现在「剥离装饰后的开头」，其后允许可选「层」字（兼容
# 「宏观层：」「微观层:」以及「交叉与参照：」这类以交叉起头、无层/冒号的写法）；
# ^ 锚定保证标题中部出现的层级词（如「产业链交叉格局」中的「交叉」）不被当前缀。
_EXPLICIT_LAYER_PREFIX_RE = re.compile(
    r"^\s*"
    r"(?:#{1,6}\s*)?"
    r"(?:\*\*\s*)?"
    r"(?:【\s*批次\s*[0-9一二三四五]+\s*】\s*"
    r"|批次\s*[0-9一二三四五]+\s*[：:\-]?\s*)?"
    r"(?:[0-9]{1,2}\s*[.、)）]\s*)?"
    r"(宏观|中观|微观|交叉|实体)"
    r"(?:层)?"
)

_EXPLICIT_PREFIX_LAYER = {
    "宏观": LAYER_MACRO,
    "中观": LAYER_MESO,
    "微观": LAYER_MICRO,
    "交叉": LAYER_CROSS,
    "实体": LAYER_ENTITY,
}


def infer_layer(title: str) -> str:
    """从批次标题推断层级字面量；无法判定返回 :data:`LAYER_UNKNOWN`。

    [P1-3] 判定分两段：
    1. 显式前缀优先：剥离【批次N】/序号/加粗/``#`` 装饰后，标题开头紧邻的
       宏观/中观/微观/交叉/实体前缀（兼容可选「层」字与全/半角冒号、
       「交叉与参照」式连写）命中即采用，不再走关键词顺序——因此
       「微观层：…产品对标与供应链」判 micro 而非 cross。
    2. 无前缀时完整保留关键词回退顺序：cross → macro → meso → micro →
       entity → unknown（标题中部出现的词仍按原逻辑参与回退匹配）。

    [Phase3 Step2 / R2] 入口先统一剥离 Markdown 加粗标记 ``**``，覆盖加粗
    位于【批次N】与层词之间等 P1-3 锚定正则未允许的位置；对不含 ``**``
    的输入，本步为恒等变换，判定结果与 P1-3 完全一致。
    """
    text = (title or "").replace("**", "")
    prefix_match = _EXPLICIT_LAYER_PREFIX_RE.match(text)
    if prefix_match:
        return _EXPLICIT_PREFIX_LAYER[prefix_match.group(1)]
    if any(kw in text for kw in CROSS_KEYWORDS):
        return LAYER_CROSS
    if any(kw in text for kw in MACRO_KEYWORDS):
        return LAYER_MACRO
    if any(kw in text for kw in MESO_KEYWORDS):
        return LAYER_MESO
    if any(kw in text for kw in MICRO_KEYWORDS):
        return LAYER_MICRO
    if any(kw in text for kw in ENTITY_KEYWORDS):
        return LAYER_ENTITY
    return LAYER_UNKNOWN


def _new_plan_id() -> str:
    return "plan_" + uuid.uuid4().hex[:12]


def _new_batch_id() -> str:
    return "pb_" + uuid.uuid4().hex[:10]


def _new_query_id() -> str:
    return "pq_" + uuid.uuid4().hex[:10]


# ---- 数据模型 --------------------------------------------------------------

@dataclass
class PlanQuery:
    """批次内的一条查询词。"""

    text: str
    ordinal: int  # 块内从 1 开始
    query_id: str = ""

    def __post_init__(self) -> None:
        if not self.query_id:
            self.query_id = _new_query_id()


@dataclass
class PlanBatch:
    """计划书解析出的一个批次（标题块）。"""

    index: int  # 从 1 开始，对应标题中的批次号
    title: str  # ``】`` 之后的完整标题文本（加粗标记已剥离）
    layer: str
    queries: List[PlanQuery]
    batch_id: str = ""
    source_ordinal: int = 0  # 标题在原文中的字符偏移，供快照审计

    def __post_init__(self) -> None:
        if not self.batch_id:
            self.batch_id = _new_batch_id()


@dataclass
class DecompositionPlan:
    """结构化分解计划（Phase 2 Stage A 只产出、不接搜索执行链）。"""

    # 身份 / 来源
    plan_id: str = ""
    schema_version: str = PLAN_SCHEMA_VERSION
    parser_name: str = PARSER_NAME
    parser_version: str = PARSER_VERSION
    source_sha1: str = ""
    source_char_count: int = 0
    parse_status: str = STATUS_FALLBACK

    # 内容
    task_id: str = ""  # 与 SearchCallRecord.task_id 对齐；本阶段 engine 旁路可传入
    summary: str = ""  # 预留，本阶段取空
    batches: List[PlanBatch] = field(default_factory=list)

    # 双迭代命名（D-NAMING=N1）
    # local_query_rounds：桌面侧每批查询扩展轮数（可从“每批进行2轮”解析；None=未知，禁止填 0 冒充）
    local_query_rounds: Optional[int] = None
    # gptr_iterations：GPTR 服务侧研究迭代语义（对应服务端 MAX_ITERATIONS；
    # 桌面 planner 无法从计划书确定该值，本阶段恒为 None）
    gptr_iterations: Optional[int] = None

    # 层级 / 子研究预留
    levels: List[str] = field(default_factory=list)  # 实际出现 layer 的去重有序列表，由 batches 派生
    substudy_ids: List[str] = field(default_factory=list)  # Phase 3 预留，本阶段恒空

    def __post_init__(self) -> None:
        if not self.plan_id:
            self.plan_id = _new_plan_id()

    # ---- 校验（只报告问题码，不抛异常，旁路解析不得影响主流程） ----
    def validate(self) -> List[str]:
        issues: List[str] = []
        if self.source_char_count == 0:
            issues.append("empty_plan_text")
        if not self.batches:
            issues.append("no_batches")
        for batch in self.batches:
            if not batch.queries:
                issues.append("batch_without_queries")
            if batch.layer == LAYER_UNKNOWN:
                issues.append("unknown_layer")
        return issues

    # ---- 序列化 ----
    def to_dict(self) -> Dict[str, Any]:
        """dataclass asdict；内容仅含 str/int/None/list/dict，保证 JSON 安全。"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DecompositionPlan":
        """从 dict 恢复；过滤未知键（与 ``SearchResult.from_dict`` 同策略，向前兼容）。"""
        if not isinstance(data, dict):
            raise TypeError("DecompositionPlan.from_dict expects a dict")

        known = {f.name for f in fields(cls)}
        kwargs: Dict[str, Any] = {k: v for k, v in data.items() if k in known}

        raw_batches = kwargs.get("batches") or []
        batch_fields = {f.name for f in fields(PlanBatch)}
        query_fields = {f.name for f in fields(PlanQuery)}
        batches: List[PlanBatch] = []
        for raw_batch in raw_batches:
            if not isinstance(raw_batch, dict):
                continue
            batch_kwargs = {k: v for k, v in raw_batch.items() if k in batch_fields}
            raw_queries = batch_kwargs.get("queries") or []
            queries: List[PlanQuery] = []
            for raw_query in raw_queries:
                if isinstance(raw_query, PlanQuery):
                    queries.append(raw_query)
                elif isinstance(raw_query, dict):
                    q_kwargs = {k: v for k, v in raw_query.items() if k in query_fields}
                    queries.append(PlanQuery(**q_kwargs))
            batch_kwargs["queries"] = queries
            batches.append(PlanBatch(**batch_kwargs))
        kwargs["batches"] = batches

        # 列表类字段兜底，防止旧产物缺键或显式 null。
        for list_field in ("levels", "substudy_ids"):
            if kwargs.get(list_field) is None:
                kwargs[list_field] = []

        return cls(**kwargs)
