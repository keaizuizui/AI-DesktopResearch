# -*- coding: utf-8 -*-
"""
Claim Ledger — 声明账本（借鉴 BriefLoop）

核心原则：
  "智能部分没有权威，权威部分是确定性的。"
  - Python 拥有状态和账本，永远不调用 LLM
  - LLM 拥有草稿，通过合约交接执行内容工作
  - 每个字段一个写入者，没有模块可以"帮忙"更新它不拥有的状态

功能：
  1. Claim Ledger：每个关键声明必须注册来源，无来源的标记 unsupported
  2. Quality Gates：确定性检查（来源新鲜度、新事实、缺少支持）
  3. Source Appendix：最终输出附带来源追溯表
  4. Event Log：追加式记录所有阶段转换

用法：
    from shared.claim_ledger import ClaimLedger, QualityGate, EventLog

    ledger = ClaimLedger(project_id="brand_kate")
    ledger.register_claim("市场规模", "2800亿元", source="用户回答", source_id="answers_q1")
    ledger.register_claim("品牌阶段", "全新品牌，尚未上市", source="用户描述", source_id="user_desc")

    gate = QualityGate(ledger)
    unsupported = gate.find_unsupported()
    stale = gate.find_stale(max_age_days=365)

    event_log = EventLog(project_id="brand_kate")
    event_log.log("stage_complete", "round1", details="4 sections, 2 gaps")
"""

import time
import json
import re
import hashlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from enum import Enum
from pathlib import Path


# ============================================================
# 数据模型
# ============================================================

class ClaimStatus(str, Enum):
    """声明状态"""
    SUPPORTED = "supported"       # 有来源支持
    UNSUPPORTED = "unsupported"   # 无来源
    INFERRED = "inferred"        # 从已有信息推断（非幻觉，但有风险）
    DISPUTED = "disputed"         # 被后续校验质疑
    OVERRIDE = "override"         # 用户手动覆盖


class ClaimType(str, Enum):
    """声明类型"""
    FACT = "fact"                 # 事实性断言（市场规模、增长率等）
    OPINION = "opinion"           # 判断性结论（品牌定位、竞争格局）
    METRIC = "metric"             # 数值指标（价格、份额、增长率）
    ENTITY = "entity"             # 实体描述（品牌名、竞品名）


@dataclass
class Claim:
    """单个声明"""
    claim_id: str
    claim_type: ClaimType
    field_name: str           # 字段名（如"市场规模"、"品牌阶段"）
    value: str                # 声明值（如"2800亿元"、"知名"）
    status: ClaimStatus = ClaimStatus.UNSUPPORTED
    source: str = ""          # 来源描述（如"用户回答"、"行业报告"）
    source_id: str = ""       # 来源标识（如文件名、回答ID）
    source_date: str = ""     # 来源日期（如"2025-06-30"）
    writer: str = ""          # 写入者（节点ID，如"round1.brand_phase"）
    created_at: float = 0.0
    updated_at: float = 0.0
    meta: Dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.created_at:
            self.created_at = time.time()
            self.updated_at = time.time()

    def to_dict(self) -> Dict:
        return {
            "claim_id": self.claim_id,
            "claim_type": self.claim_type.value,
            "field_name": self.field_name,
            "value": self.value,
            "status": self.status.value,
            "source": self.source,
            "source_id": self.source_id,
            "source_date": self.source_date,
            "writer": self.writer,
            "created_at": self.created_at,
            "meta": self.meta,
        }


@dataclass
class GateResult:
    """门控检查结果"""
    passed: bool
    unsupported_claims: List[Claim] = field(default_factory=list)
    number_miss_claims: List[Claim] = field(default_factory=list)
    stale_claims: List[Claim] = field(default_factory=list)
    disputed_claims: List[Claim] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    summary: str = ""
    claim_count: int = 0
    extracted_claim_count: Optional[int] = None
    claims_required: bool = False
    no_claims: bool = False
    missing_claims: bool = False
    # 追加在末尾，避免改变旧代码按位置构造 GateResult 的参数顺序。
    invalid_citation_claims: List[Claim] = field(default_factory=list)
    invalid_citation_indices: List[Any] = field(default_factory=list)
    unsupported_reason_counts: Dict[str, int] = field(default_factory=dict)


# ============================================================
# Claim Ledger
# ============================================================

class ClaimLedger:
    """声明账本：所有关键声明的来源追踪"""

    def __init__(self, project_id: str = "default"):
        self.project_id = project_id
        self._claims: Dict[str, Claim] = {}  # claim_id -> Claim
        self._field_index: Dict[str, str] = {}  # field_name -> claim_id（每字段一个写入者）

    @staticmethod
    def _gen_id(field_name: str, writer: str) -> str:
        """生成声明ID"""
        raw = f"{field_name}:{writer}:{time.time()}"
        return hashlib.md5(raw.encode()).hexdigest()[:12]

    def register_claim(
        self,
        field_name: str,
        value: str,
        claim_type: ClaimType = ClaimType.FACT,
        source: str = "",
        source_id: str = "",
        source_date: str = "",
        writer: str = "",
        status: ClaimStatus = None,
        meta: Dict = None,
    ) -> Claim:
        """注册一个声明

        规则：
        - 如果字段已有声明，且新声明有来源，覆盖旧声明
        - 如果新声明无来源，不覆盖已有 supported 的声明
        """
        # 检查是否已有此字段的声明
        existing_id = self._field_index.get(field_name)
        if existing_id and existing_id in self._claims:
            existing = self._claims[existing_id]
            # 如果新声明无来源且旧声明已支持，拒绝覆盖
            if (not source and
                existing.status == ClaimStatus.SUPPORTED and
                status != ClaimStatus.OVERRIDE):
                return existing

        # 自动判断状态
        if status is None:
            status = ClaimStatus.SUPPORTED if source else ClaimStatus.UNSUPPORTED

        claim_id = self._gen_id(field_name, writer or "unknown")
        claim = Claim(
            claim_id=claim_id,
            claim_type=claim_type,
            field_name=field_name,
            value=value,
            status=status,
            source=source,
            source_id=source_id,
            source_date=source_date,
            writer=writer,
            meta=meta or {},
        )

        self._claims[claim_id] = claim
        self._field_index[field_name] = claim_id
        return claim

    def get_claim(self, field_name: str) -> Optional[Claim]:
        """获取字段的声明"""
        claim_id = self._field_index.get(field_name)
        if claim_id:
            return self._claims.get(claim_id)
        return None

    def get_value(self, field_name: str, default: str = "") -> str:
        """获取字段的值（便捷方法）"""
        claim = self.get_claim(field_name)
        return claim.value if claim else default

    def mark_disputed(self, field_name: str, reason: str = ""):
        """标记声明为被质疑"""
        claim = self.get_claim(field_name)
        if claim:
            claim.status = ClaimStatus.DISPUTED
            claim.updated_at = time.time()
            if reason:
                claim.meta["dispute_reason"] = reason

    def mark_supported(self, field_name: str, source: str, source_id: str = ""):
        """标记声明为已支持（补充来源）"""
        claim = self.get_claim(field_name)
        if claim:
            claim.status = ClaimStatus.SUPPORTED
            claim.source = source
            claim.source_id = source_id
            claim.updated_at = time.time()

    def remove_claims_by_writer_prefix(self, prefix: str) -> int:
        """移除某类写入者的声明，供恢复时幂等重建；保留其他阶段声明。"""
        removed = 0
        for claim_id, claim in list(self._claims.items()):
            if not claim.writer.startswith(prefix):
                continue
            self._claims.pop(claim_id, None)
            if self._field_index.get(claim.field_name) == claim_id:
                self._field_index.pop(claim.field_name, None)
            removed += 1
        return removed

    def get_all_claims(self, status: ClaimStatus = None) -> List[Claim]:
        """获取所有声明"""
        claims = list(self._claims.values())
        if status:
            claims = [c for c in claims if c.status == status]
        return claims

    def count_by_status(self) -> Dict[str, int]:
        """按状态统计"""
        result = {}
        for claim in self._claims.values():
            key = claim.status.value
            result[key] = result.get(key, 0) + 1
        return result

    def to_dict(self) -> Dict:
        """导出为字典"""
        return {
            "project_id": self.project_id,
            "claims": [c.to_dict() for c in self._claims.values()],
            "stats": self.count_by_status(),
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    def save(self, filepath: str):
        """保存到文件"""
        Path(filepath).write_text(self.to_json(), encoding="utf-8")

    @classmethod
    def from_dict(cls, data: Dict, project_id: str = "default") -> "ClaimLedger":
        """从字典恢复账本，保留原 claim_id 与字段索引。"""
        ledger = cls(project_id=project_id)
        for c_dict in (data or {}).get("claims", []):
            claim = Claim(
                claim_id=c_dict["claim_id"],
                claim_type=ClaimType(c_dict["claim_type"]),
                field_name=c_dict["field_name"],
                value=c_dict["value"],
                status=ClaimStatus(c_dict["status"]),
                source=c_dict.get("source", ""),
                source_id=c_dict.get("source_id", ""),
                source_date=c_dict.get("source_date", ""),
                writer=c_dict.get("writer", ""),
                created_at=c_dict.get("created_at", time.time()),
                meta=c_dict.get("meta", {}),
            )
            ledger._claims[claim.claim_id] = claim
            ledger._field_index[claim.field_name] = claim.claim_id
        return ledger

    @classmethod
    def load(cls, filepath: str, project_id: str = "default") -> "ClaimLedger":
        """从 JSON 文件恢复账本。"""
        data = json.loads(Path(filepath).read_text(encoding="utf-8"))
        return cls.from_dict(data, project_id=project_id)


# ============================================================
# Quality Gate
# ============================================================

# 搜索阶段与素材合成阶段写入的非正文声明，保留在账本但不进入正文门禁统计。
_NON_REPORT_WRITER_PREFIXES = ("search_engine", "material_synthesizer")


def _is_report_claim(claim: Claim) -> bool:
    """门禁统计只纳入正文声明；无 writer 的旧声明视为正文兼容保留。"""
    writer = str(getattr(claim, "writer", "") or "").strip()
    if not writer or writer.startswith("report."):
        return True
    return not writer.startswith(_NON_REPORT_WRITER_PREFIXES)


class QualityGate:
    """质量门控：确定性检查声明质量

    不依赖 LLM 判断，用 Python 代码执行检查。
    """

    def __init__(self, ledger: ClaimLedger):
        self.ledger = ledger

    def find_unsupported(self) -> List[Claim]:
        """找出所有无直接来源的声明（含推断声明）"""
        return [c for c in self.ledger.get_all_claims()
                if c.status in (ClaimStatus.UNSUPPORTED, ClaimStatus.INFERRED)]

    def find_stale(self, max_age_days: int = 365) -> List[Claim]:
        """找出来源过期的声明"""
        now = time.time()
        stale = []
        for claim in self.ledger.get_all_claims(ClaimStatus.SUPPORTED):
            if claim.source_date:
                try:
                    from datetime import datetime
                    source_ts = datetime.strptime(claim.source_date, "%Y-%m-%d").timestamp()
                    if (now - source_ts) > max_age_days * 86400:
                        stale.append(claim)
                except (ValueError, OSError):
                    pass
        return stale

    def find_disputed(self) -> List[Claim]:
        """找出所有被质疑的声明"""
        return [c for c in self.ledger.get_all_claims()
                if c.status == ClaimStatus.DISPUTED]

    def run_gate(
        self,
        max_age_days: int = 365,
        require_claims: bool = False,
        expected_content_present: Optional[bool] = None,
        extracted_claim_count: Optional[int] = None,
    ) -> GateResult:
        """运行完整门控检查

        声明分三档：
        - 无来源（UNSUPPORTED）：没有 [n] 或编号越界
        - 数值未命中（INFERRED + number_miss）：有 [n]，但声明里的数值没在素材原文找到
        - 被质疑（DISPUTED）

        require_claims=True 时，空账本不通过；expected_content_present=True
        等价于 require_claims=True，False/None 不改变旧的空账本默认行为。
        extracted_claim_count 可传入本轮正文提取数；为 0 时即使账本中已有
        搜索结果声明，也按“正文未提取到声明”处理。
        门禁统计只纳入正文声明（writer 以 report. 开头或无 writer 的旧声明），
        search_engine/material_synthesizer 等非正文声明保留在账本但不计数。
        """
        if expected_content_present is True:
            require_claims = True
        all_claims = self.ledger.get_all_claims()
        report_claims = [c for c in all_claims if _is_report_claim(c)]
        no_claims = not report_claims
        if extracted_claim_count is None:
            extraction_empty = no_claims
        else:
            try:
                extraction_empty = int(extracted_claim_count) <= 0
            except (TypeError, ValueError):
                extraction_empty = no_claims
        missing_claims = bool(require_claims and extraction_empty)
        no_source = [c for c in report_claims if c.status == ClaimStatus.UNSUPPORTED]
        number_miss = [c for c in report_claims
                       if c.status == ClaimStatus.INFERRED and c.meta.get("number_miss")]
        other_inferred = [c for c in report_claims
                          if c.status == ClaimStatus.INFERRED and not c.meta.get("number_miss")]
        stale = [c for c in self.find_stale(max_age_days) if _is_report_claim(c)]
        disputed = [c for c in self.find_disputed() if _is_report_claim(c)]
        invalid_citation_claims = [
            c for c in report_claims if c.meta.get("invalid_citation_indices")
        ]
        invalid_citation_indices = []
        for claim in invalid_citation_claims:
            for idx in claim.meta.get("invalid_citation_indices", []):
                if idx not in invalid_citation_indices:
                    invalid_citation_indices.append(idx)

        # 只解释既有 unsupported 集合，不改变状态、门禁或支持率分母。
        unsupported_reason_counts = {
            "no_citation": 0, "invalid_citation": 0, "other_inferred": 0,
        }
        for claim in no_source:
            indices = claim.meta.get("citation_indices") or []
            invalid = claim.meta.get("invalid_citation_indices") or []
            if indices and len(invalid) == len(indices):
                unsupported_reason_counts["invalid_citation"] += 1
            else:
                unsupported_reason_counts["no_citation"] += 1
        unsupported_reason_counts["other_inferred"] = len(other_inferred)

        warnings = []
        if missing_claims:
            warning = "正文存在但未提取到声明，来源与数值均未验证"
            warnings.append(warning)
        if no_source:
            warnings.append(f"有 {len(no_source)} 个声明无来源")
        if number_miss:
            warnings.append(f"有 {len(number_miss)} 个声明的数值未在素材原文命中")
        if other_inferred:
            warnings.append(f"有 {len(other_inferred)} 个声明为推断")
        if stale:
            warnings.append(f"有 {len(stale)} 个声明来源可能过时")
        if disputed:
            warnings.append(f"有 {len(disputed)} 个声明被后续校验质疑")
        if invalid_citation_indices:
            shown = ", ".join(str(idx) for idx in invalid_citation_indices[:20])
            if len(invalid_citation_indices) > 20:
                shown += ", ..."
            warnings.append(
                f"有 {len(invalid_citation_claims)} 个声明含非法引用"
                f"（编号/素材ID：{shown}）；有效引用仍按至少一个可支持来源处理"
            )

        # 非法附加引用只产生警告；是否通过仍由无来源/数值未命中/争议等既有语义决定。
        passed = not missing_claims and not no_source and not number_miss and not disputed
        if missing_claims:
            summary = "不通过（正文存在但未提取到声明，来源与数值均未验证）"
        elif passed:
            summary = "通过"
        else:
            summary = (
                f"不通过（{len(no_source)} 无来源, "
                f"{len(number_miss)} 数值未命中, {len(disputed)} 被质疑）"
            )

        return GateResult(
            passed=passed,
            unsupported_claims=no_source + other_inferred,
            number_miss_claims=number_miss,
            stale_claims=stale,
            disputed_claims=disputed,
            warnings=warnings,
            invalid_citation_claims=invalid_citation_claims,
            invalid_citation_indices=invalid_citation_indices,
            unsupported_reason_counts=unsupported_reason_counts,
            summary=summary,
            claim_count=len(report_claims),
            extracted_claim_count=extracted_claim_count,
            claims_required=bool(require_claims),
            no_claims=no_claims,
            missing_claims=missing_claims,
        )

    def build_source_appendix(self, limit: int = 50) -> str:
        """构建来源追溯表（按来源去重）。

        limit=0 表示不截断；默认 50，可通过 source_appendix_limit 调整。
        """
        claims = self.ledger.get_all_claims(ClaimStatus.SUPPORTED)
        if not claims:
            return "（无已支持的声明）"

        sources = {}
        for c in sorted(claims, key=lambda x: x.created_at):
            title = (c.meta.get("source_title") or "").strip()
            if not title:
                title = (c.value or c.field_name or "").strip()
            url = (c.source or "").strip()
            key = c.source_id or url or title
            if not key or key in sources:
                continue
            sources[key] = (title, url)

        def _cell(text: str, limit: int = 0) -> str:
            """Markdown 表格单元格转义：竖线转义、换行折成空格。"""
            s = (text or "").replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()
            return s[:limit] if limit else s

        items = list(sources.items())
        shown = items[:limit] if limit and limit > 0 else items
        lines = ["| 序号 | 来源 | 链接 |",
                 "|------|------|------|"]
        for i, (_, (title, url)) in enumerate(shown, 1):
            lines.append(f"| {i} | {_cell(title, 80) or '—'} | {_cell(url) or '—'} |")
        if len(items) > len(shown):
            lines.append(
                f"\n共 {len(items)} 个来源，已列前 {len(shown)} 个；"
                "可通过 source_appendix_limit 调整上限（0=全部）。"
            )

        return "\n".join(lines)


# ============================================================
# Event Log
# ============================================================

class EventLog:
    """事件日志：追加式记录所有阶段转换"""

    def __init__(self, project_id: str = "default"):
        self.project_id = project_id
        self._events: List[Dict] = []

    def log(self, event_type: str, stage: str, details: str = "", meta: Dict = None):
        """记录事件"""
        self._events.append({
            "event_type": event_type,
            "stage": stage,
            "details": details,
            "meta": meta or {},
            "timestamp": time.time(),
        })

    def get_events(self, event_type: str = None, stage: str = None) -> List[Dict]:
        """获取事件"""
        events = self._events
        if event_type:
            events = [e for e in events if e["event_type"] == event_type]
        if stage:
            events = [e for e in events if e["stage"] == stage]
        return events

    def to_json(self, indent: int = 2) -> str:
        return json.dumps({
            "project_id": self.project_id,
            "events": self._events,
        }, ensure_ascii=False, indent=indent, default=str)


# ============================================================
# 便捷函数：LLM 声明提取
# ============================================================

_NUM_TOKEN_RE = re.compile(
    r'(\d+(?:\.\d+)?)\s*'
    r'(万亿|千亿|百亿|亿|万|千)?\s*'
    r'(%|％|个百分点|人民币|美元|港元|港币|欧元|日元|英镑|元|'
    r'吉瓦时|GWh|MWh|kWh|Wh|吨|'
    r'家门店|家|人|名|位|台|门店|个月|店|个|所|例|项|倍|小时|天|岁|年|月|日|'
    r'件|套|辆|块)?'
)
_UNIT_SCALE = {"百亿": 1e10, "千亿": 1e11, "万亿": 1e12, "千": 1e3, "万": 1e4, "亿": 1e8}

# 货币按币种匹配；“元/人民币”是同一币种，“港元/港币”亦然。
_CURRENCY_SIGNATURES = {
    "元": "CNY",
    "人民币": "CNY",
    "块": "CNY",
    "美元": "USD",
    "港元": "HKD",
    "港币": "HKD",
    "欧元": "EUR",
    "日元": "JPY",
    "英镑": "GBP",
}
# 数量单位保留具体口径，避免“20家”命中“20人/20台”。
_QUANTITY_SIGNATURES = {
    "家": "家", "家门店": "家", "人": "人", "名": "名", "台": "台",
    "门店": "门店", "店": "店", "个": "个", "所": "所",
    "例": "例", "项": "项", "倍": "倍", "小时": "小时",
    "位": "位", "天": "天", "个月": "月", "岁": "岁", "件": "件",
    "套": "套", "辆": "辆",
    # 报告常见实物/能量单位（跨章修正校验与数值核验共用）
    "吨": "吨", "吉瓦时": "吉瓦时", "GWh": "吉瓦时",
    "MWh": "兆瓦时", "kWh": "千瓦时", "Wh": "瓦时",
}
_TIME_SIGNATURES = {"年": "年", "月": "月", "日": "日"}


class _NumericUnit(str):
    """兼容旧 token 的字符串形式，同时携带量纲与规范单位。

    旧调用方仍可把第二个元素当作“亿/万/%”字符串；新增属性只用于
    防止百分比、数量、货币及不同币种之间发生纯数值误匹配。
    """

    def __new__(cls, text: str, dimension: str = "unknown", unit: str = ""):
        obj = str.__new__(cls, text or "")
        obj.dimension = dimension
        obj.unit = unit
        return obj


def _normalize_numeric_text(text: str) -> str:
    """全角转半角、去千分位逗号，减少格式差异导致的误判。"""
    trans = str.maketrans("０１２３４５６７８９％．，", "0123456789%.,")
    return (text or "").translate(trans).replace(",", "").replace("，", "")


def _classify_numeric_unit(
    raw_unit: str, magnitude: str, normalized_text: str, match: re.Match
) -> tuple:
    """返回 (兼容字符串, 量纲, 规范单位)。"""
    raw_unit = (raw_unit or "").replace("％", "%")
    if raw_unit == "%":
        return "%", "percent", "%"
    if raw_unit == "个百分点":
        return "", "percentage_point", "pp"
    if raw_unit in _CURRENCY_SIGNATURES:
        return magnitude, "currency", _CURRENCY_SIGNATURES[raw_unit]
    if raw_unit in _QUANTITY_SIGNATURES:
        # “第1名/第1位”是排名，不能与“1名员工”混为同一数量口径。
        prefix = normalized_text[max(0, match.start() - 1):match.start()]
        if prefix == "第" and raw_unit in ("名", "位"):
            return magnitude, "rank", "名位"
        return magnitude, "quantity", _QUANTITY_SIGNATURES[raw_unit]
    if raw_unit in _TIME_SIGNATURES:
        return magnitude, "time", _TIME_SIGNATURES[raw_unit]
    if raw_unit:
        return magnitude, "unknown", raw_unit
    if magnitude:
        # 中文报告常把“100亿元”省略为“100亿”；它仍与 explicit CNY 兼容，
        # 但不能匹配美元、人数或百分比。
        return magnitude, "currency", "CNY"
    return "", "unknown", ""


def _extract_number_tokens(text: str) -> List[tuple]:
    """提取 (数值, 兼容量级单位) 列表，并附量纲签名。"""
    tokens = []
    # JSON 字段值常保留“100亿元[1]”；引用编号不是声明中的裸数值。
    # _CITATION_RE 在模块后部定义，运行调用时已完成初始化。
    normalized = _CITATION_RE.sub(" ", _normalize_numeric_text(text))
    matched = []
    for m in _NUM_TOKEN_RE.finditer(normalized):
        try:
            value = float(m.group(1))
        except ValueError:
            continue
        matched.append([m, value, m.group(2) or "", m.group(3) or ""])
    # “297.2/88.9亿元”这类 A/B 共用右侧单位的写法：让 A 继承 B 的量级与
    # 单位；时间单位（2024/2025年）与无单位纯数不继承，避免日期误判。
    for i in range(1, len(matched)):
        prev_match, _, prev_magnitude, prev_unit = matched[i - 1]
        cur_match, _, magnitude, raw_unit = matched[i]
        if prev_magnitude or prev_unit:
            continue
        if normalized[prev_match.end():cur_match.start()].strip() not in ("/", "／"):
            continue
        if not (magnitude or raw_unit) or raw_unit in _TIME_SIGNATURES \
                or raw_unit == "个月":
            continue
        matched[i - 1][2] = magnitude
        matched[i - 1][3] = raw_unit
    for m, value, magnitude, raw_unit in matched:
        compatible_unit, dimension, unit = _classify_numeric_unit(
            raw_unit, magnitude, normalized, m
        )
        tokens.append((value, _NumericUnit(compatible_unit, dimension, unit)))
    return tokens


def _unit_signature(unit: Any) -> tuple:
    if isinstance(unit, _NumericUnit):
        return unit.dimension, unit.unit
    # 兼容外部手工构造的旧 (value, "亿"/"%") token。
    text = str(unit or "").replace("％", "%")
    if text == "%":
        return "percent", "%"
    if text == "个百分点":
        return "percentage_point", "pp"
    if text in _CURRENCY_SIGNATURES:
        return "currency", _CURRENCY_SIGNATURES[text]
    if text in _UNIT_SCALE:
        return "currency", "CNY"
    if text in _QUANTITY_SIGNATURES:
        if text in ("名", "位"):
            return "rank", "名位"
        return "quantity", _QUANTITY_SIGNATURES[text]
    if text in _TIME_SIGNATURES:
        return "time", _TIME_SIGNATURES[text]
    return "unknown", text


def _numbers_match_tokens(claim_value: str, mat_tokens: List[tuple]) -> bool:
    """声明里的数值是否都能在素材 token 列表中找到（同量纲、同单位）。"""
    claim_tokens = _extract_number_tokens(claim_value)
    if not claim_tokens:
        return True
    if not mat_tokens:
        return False

    for cv, cu in claim_tokens:
        c_dimension, c_unit = _unit_signature(cu)
        if c_dimension == "unknown":
            # 裸数字或未识别单位无法证明“同一指标”，不作确定支持。
            return False
        hit = False
        for mv, mu in mat_tokens:
            m_dimension, m_unit = _unit_signature(mu)
            if (c_dimension, c_unit) != (m_dimension, m_unit):
                continue
            c_abs = cv * _UNIT_SCALE.get(str(cu), 1.0)
            m_abs = mv * _UNIT_SCALE.get(str(mu), 1.0)
            # 百分比常被四舍五入到整数，放宽到 5% 或 0.5 个百分点
            if c_dimension == "percent":
                tolerance = max(abs(m_abs) * 0.05, 0.5)
            else:
                tolerance = max(abs(m_abs) * 0.02, 0.05)
            if abs(c_abs - m_abs) <= tolerance:
                hit = True
                break
        if not hit:
            return False
    return True


def _numbers_match(claim_value: str, material_text: str) -> bool:
    """声明里的数值是否能在素材原文中找到（2% 相对误差）。

    返回 True 的情况：
    - 声明不含数值（无法机械化比对，不误杀定性结论）
    - 素材正文为空（无法比对）
    - 所有数值都能在素材中找到同量级、误差内的对应值
    """
    if not (material_text or "").strip():
        claim_tokens = _extract_number_tokens(claim_value)
        return not claim_tokens or all(
            _unit_signature(unit)[0] != "unknown" for _, unit in claim_tokens
        )
    return _numbers_match_tokens(claim_value, _extract_number_tokens(material_text))


# 提取与数值比对共用同一套分类器单位，避免新增币种/数量单位后漏登记。
_CURRENCY_UNIT_RE = "|".join(
    sorted(_CURRENCY_SIGNATURES, key=len, reverse=True)
)
# 新增实物/能量单位仅用于数值 token 识别（跨章修正校验、素材核验），
# 不进入通用 claim 提取模式，避免改变质量门禁的声明口径。
_EXTRA_REPORT_UNITS = {
    "吨", "吉瓦时", "GWh", "MWh", "kWh", "Wh",
    "平方米", "立方米", "亩", "公顷",
}
_EXTRA_REPORT_UNIT_RE = "|".join(
    sorted(_EXTRA_REPORT_UNITS, key=len, reverse=True)
)
_QUANTITY_UNIT_RE = "|".join(
    sorted(
        (unit for unit in _QUANTITY_SIGNATURES if unit not in _EXTRA_REPORT_UNITS),
        key=len, reverse=True)
)
_COVERED_METRIC_UNIT_RE = "|".join(
    f"(?:{unit})" for unit in (
        _CURRENCY_UNIT_RE, _QUANTITY_UNIT_RE, "年",
    )
)

_GENERIC_METRIC_PATTERNS = [
    # 金额（含亿/万/千与分类器支持的常见货币）
    rf'(?:约|近|超过|不足|超|突破|达到)?\s*\d+(?:\.\d+)?\s*'
    rf'(?:亿|万|千)?\s*(?:{_CURRENCY_UNIT_RE})',
    # 省略“元”的量级金额：9999亿 / 50万（排除年份、其他已覆盖单位与实物/能量单位，
    # 避免“1万吨/1万平方米”被截成“1万”）
    rf'\d+(?:\.\d+)?\s*(?:亿|万|千)(?!\s*(?:{_COVERED_METRIC_UNIT_RE}|{_EXTRA_REPORT_UNIT_RE}))',
    # 百分比与百分比区间
    r'\d+(?:\.\d+)?\s*%\s*(?:[-~～至—–]\s*\d+(?:\.\d+)?\s*%)?',
    # 百分点（必须在数量“个”之前，避免 164.6个百分点 被截成 164.6个）
    r'\d+(?:\.\d+)?\s*个百分点',
    # 数量、门店、人群、时长（长单位放前面，避免“个月/家门店”被截断）
    rf'(?<!第)\d+(?:\.\d+)?\s*(?:亿|万|千)?\s*(?:{_QUANTITY_UNIT_RE})(?!百分点)',
    # 排名
    r'第\s*\d+\s*[名位]',
]


_CITATION_RE = re.compile(r'\[(\d+|mat_[A-Za-z0-9_-]+)\]')
_FACT_BOUNDARY_RE = re.compile(r'[，,；;。！？!?\n]')
_ATTRIBUTION_CLAUSE_RE = re.compile(
    r'^\s*(?:'
    r'据.*|根据.*|依据.*|按照.*|援引.*|引自.*|综合.*|'
    r'(?:公开)?(?:资料|报道|报告|研究|数据|统计|调查).*'
    r')\s*$'
)


def _material_field(mat: Any, name: str, default: Any = "") -> Any:
    if isinstance(mat, dict):
        return mat.get(name, default)
    return getattr(mat, name, default)


def _find_material_by_id(material_id: str, materials: List[Any]):
    for position, material in enumerate(materials or [], start=1):
        if _material_field(material, "material_id", "") == material_id:
            return position, material
    return None


def _citation_source_at_index(idx: int, materials: List[Any]):
    """解析展示编号或稳定 material_id，返回六元组。"""
    if isinstance(idx, str) and idx.startswith("mat_"):
        found = _find_material_by_id(idx, materials or [])
        if found is None:
            return idx, f"素材ID[{idx}]不存在", "", "", "", ""
        position, mat = found
        idx = position
    else:
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return idx, f"引用编号[{idx}]无效", "", "", "", ""
        if not materials:
            return idx, f"引用编号[{idx}]（素材表未加载）", "", "", "", ""
        if idx < 1 or idx > len(materials):
            return idx, f"引用编号[{idx}]越界", "", "", "", ""
        mat = materials[idx - 1]
    if isinstance(mat, dict):
        url = mat.get("url", "") or mat.get("title", "")
        tier = mat.get("tier", "") or mat.get("grade", "")
        nature = mat.get("claim_nature", "")
        title = mat.get("title", "")
        content = mat.get("content", "") or ""
        fact_card = mat.get("fact_card", "") or ""
    else:
        url = getattr(mat, "url", "") or getattr(mat, "title", "")
        tier = getattr(mat, "tier", "") or getattr(mat, "grade", "")
        nature = getattr(mat, "claim_nature", "")
        title = getattr(mat, "title", "")
        content = getattr(mat, "content", "") or ""
        fact_card = getattr(mat, "fact_card", "") or ""
    content = str(content or "")
    fact_card = str(fact_card or "")
    # 事实卡片是同一素材的已核验摘要；正文被截断/污染时仍可从这里核验数值，
    # 与写作层同时使用 content/fact_card 的口径保持一致。
    if fact_card and fact_card not in content:
        content = f"{content}\n{fact_card}" if content else fact_card
    return (idx, str(url or ""), str(getattr(tier, "value", tier) or ""),
            str(nature or ""), str(title or ""), str(content or ""))


def _citation_source_identity(idx: Any, materials: List[Any]):
    """返回 claim 的稳定 source_id 与发布日期；旧素材无 ID 时保留位置格式。"""
    try:
        position = int(idx)
    except (TypeError, ValueError):
        return f"material:{idx}", ""
    if not materials or position < 1 or position > len(materials):
        return f"material:{idx}", ""
    material = materials[position - 1]
    material_id = str(_material_field(material, "material_id", "") or "")
    published_date = str(_material_field(material, "published_date", "") or "")
    return f"material:{material_id or position}", published_date


def _claim_anchor_span(sentence: str, claim_value: str):
    """定位声明值；引用插在数值中间时退化为首个同值数字锚点。"""
    if not claim_value:
        return None
    start = sentence.find(claim_value)
    if start >= 0:
        return start, start + len(claim_value)

    claim_numbers = _extract_number_tokens(claim_value)
    if not claim_numbers:
        return None
    target_number = claim_numbers[0][0]
    for match in _NUM_TOKEN_RE.finditer(sentence):
        try:
            matched_number = float(_normalize_numeric_text(match.group(1)))
            if matched_number == target_number:
                return match.span()
        except ValueError:
            continue
    return None


def _citation_path_crosses_fact_boundary(text: str) -> bool:
    """锚点到末尾引用之间是否存在不得跨越的句子/嵌套结构边界。

    逗号与顿号（，、,）只是同句并列指标的分隔，不视为边界；句末标点、
    分号、换行、表格列、括号与引号仍视为不得跨越的边界。
    """
    if re.search(
        r"[。！？!?；;\r\n|（）()【】\[\]〔〕〖〗〘〙〚〛「」『』{}｛｝]",
        text,
    ):
        return True
    for match in re.finditer(r"[.．]", text):
        before = text[match.start() - 1:match.start()]
        after = text[match.end():match.end() + 1]
        # 只有数字之间的句点才按小数点/数字范围豁免；“.乙”即使没有
        # 空格也是新的事实边界，不能把后一句引用借给前一事实。
        if not (before.isdigit() and after.isdigit()):
            return True
    return False


def _is_thousands_separator(text: str, pos: int) -> bool:
    """数字千分位逗号（如 3,341）不是事实分句边界。"""
    if pos <= 0 or pos + 1 >= len(text) or text[pos] not in ",，":
        return False
    if not text[pos - 1].isdigit():
        return False
    probe = pos + 1
    digits = 0
    while probe < len(text) and text[probe].isdigit() and digits < 4:
        digits += 1
        probe += 1
    return digits == 3 and (probe >= len(text) or not text[probe].isdigit())


def _claim_clause_bounds(text: str, anchor_start: int, anchor_end: int):
    """返回声明锚点所在事实片段的起点、终点及前一片段起点。"""
    clause_start = 0
    previous_clause_start = 0
    for boundary in _FACT_BOUNDARY_RE.finditer(text[:anchor_start]):
        if boundary.group(0) in ",，" and _is_thousands_separator(text, boundary.start()):
            continue
        previous_clause_start = clause_start
        clause_start = boundary.end()
    clause_end = len(text)
    for boundary in _FACT_BOUNDARY_RE.finditer(text[anchor_end:]):
        abs_pos = anchor_end + boundary.start()
        if boundary.group(0) in ",，" and _is_thousands_separator(text, abs_pos):
            continue
        clause_end = abs_pos
        break
    return previous_clause_start, clause_start, clause_end


def _deduplicate_adjacent_citation_indices(indices: List) -> tuple:
    """只折叠相邻的相同引用，保留 [1][2][1] 这类非连续顺序。"""
    normalized: List = []
    duplicate_count = 0
    for index in indices or []:
        if normalized and normalized[-1] == index:
            duplicate_count += 1
        else:
            normalized.append(index)
    return normalized, duplicate_count


def _strip_parenthetical_notes(text: str) -> str:
    """移除不含数字/引用/句末标点的纯说明括注，避免其阻断引用归属。

    例：“（该来源为未评级信源，仅作选材参考）”可移除；
    “（乙为20家[2]）”含数字与引用，不移除，仍按嵌套边界处理。
    """
    return re.sub(
        r"[（(][^（）()。！？；;\d\[\]]{0,80}[）)]", "", text or "")


def _is_source_label_residual(residual: str) -> bool:
    """表格“来源标注列”的残余文本判定：空/显式来源标签/短机构名，不含事实谓词。"""
    value = (residual or "").strip()
    if not value:
        return True
    if len(value) > 10 or re.search(r"\d", value):
        return False
    if re.match(r"^(?:数据|资料|信息)?来源[：:]?\s*\S{0,10}$", value):
        return True
    if re.search(r"[为是达有占增降超约已将被由与及，,；;。！？!?、]", value):
        return False
    return True


def _citation_indices_for_table_row(
    text: str, claim_value: str, anchor: tuple
) -> List:
    """表格行引用绑定：先同单元格，再向右寻找纯引用/来源标注单元格。

    - 同单元格内沿用现有局部绑定（锚点右侧/并列指标）；
    - 向右跳过无引用的说明列；遇到来源标注列（残余为空或短且无数字）绑定；
    - 遇到含其他事实/数值的引用列则停止，避免跨列借用（如“乙为20家[2]”）。
    """
    cells = [(m.start(), m.end(), m.group(0)) for m in re.finditer(r"[^|]+", text or "")]
    if not cells:
        return []
    anchor_start, anchor_end = anchor
    anchor_idx = None
    for i, (start, end, _) in enumerate(cells):
        if start <= anchor_start < end:
            anchor_idx = i
            break
    if anchor_idx is None:
        anchor_idx = next(
            (i for i, (start, _, _) in enumerate(cells) if start >= anchor_start), 0)
    cell_start, _, cell_text = cells[anchor_idx]
    local_anchor = (
        max(0, anchor_start - cell_start),
        max(0, min(len(cell_text), anchor_end - cell_start)),
    )
    # 1) 同一单元格内：沿用现有局部绑定（锚点右侧/并列指标）。
    local_indices = _citation_indices_for_claim(
        cell_text, claim_value, anchor_span=local_anchor)
    if local_indices:
        return local_indices
    # 2) 向右扫描：跳过无引用的说明列；遇到来源标注列则绑定，遇到事实列则停止。
    for _, _, next_text in cells[anchor_idx + 1:]:
        matches = list(_CITATION_RE.finditer(next_text))
        if not matches:
            continue
        first, last = matches[0], matches[-1]
        suffix = next_text[last.end():]
        if suffix.strip(" \t\r\n。！？!?）)]}】〕〗〙〛」』｝"):
            # 引用后还有正文，不是纯来源标注列。
            return []
        residual = _CITATION_RE.sub("", next_text).strip(
            " \t\r\n。！？!?：:，,；;、-—–（）()[]【】")
        if not _is_source_label_residual(residual):
            # 其他事实列（含数值/谓词/较长描述），不得把它的引用借给锚点。
            return []
        group = [first]
        for match in matches[1:]:
            if not next_text[group[-1].end():match.start()].strip():
                group.append(match)
            else:
                break
        return [
            m.group(1) if m.group(1).startswith("mat_") else int(m.group(1))
            for m in group
        ]
    return []


def _citation_indices_for_claim(
    sentence: str,
    claim_value: str = "",
    anchor_span: tuple = None,
) -> List:
    """返回当前事实附近的一组相邻引用编号。

    不传 claim_value 时保留旧行为：取句子中的第一个编号。传入后，只在
    当前数值所在的逗号/句号片段内选择距离最近的相邻引用组，避免把句首
    或前一事实的编号绑定给后一个数值。anchor_span 供提取流程区分同值的
    多个出现位置，避免总定位到第一个数值。
    """
    text = sentence or ""
    matches = list(_CITATION_RE.finditer(text))
    if not matches:
        return []
    if not claim_value and anchor_span is None:
        raw = matches[0].group(1)
        return [raw if raw.startswith("mat_") else int(raw)]

    anchor = anchor_span or _claim_anchor_span(text, claim_value)
    if anchor is None:
        # 无法定位时维持旧的兼容行为，不凭空丢弃原有引用。
        raw = matches[0].group(1)
        return [raw if raw.startswith("mat_") else int(raw)]
    if "|" in text:
        return _citation_indices_for_table_row(text, claim_value, anchor)
    anchor_start, anchor_end = anchor
    first_match = matches[0]
    only_one_group = all(
        not text[matches[i].end():matches[i + 1].start()].strip()
        for i in range(len(matches) - 1)
    )
    # 注意：此处不得提前按新边界返回。下面的局部片段、句末标点兼容和
    # 句首归因均为 HEAD 既有行为；严格边界只约束新增的全句末组回退。

    def _indices_of(group):
        return [
            m.group(1) if m.group(1).startswith("mat_") else int(m.group(1))
            for m in group
        ]

    # 数值后紧跟“括注+引用组”（如 88.7%（Q3线下零售口径）[1]）时，
    # 该组直接修饰当前数值，优先于字符距离更近的前一组。
    paren = re.match(r"\s*([（(〔])", text[anchor_end:])
    if paren:
        opener = paren.group(1)
        opener_pos = anchor_end + paren.start(1)
        closer = {"（": "）", "(": ")", "〔": "〕"}[opener]
        close_pos = text.find(closer, opener_pos + 1)
        if close_pos != -1:
            inside = text[opener_pos + 1:close_pos]
            if (len(inside) <= 60 and not _CITATION_RE.search(inside)
                    and not re.search(r"[。！？!?；;\n|]", inside)):
                pos = close_pos + 1
                while pos < len(text) and text[pos].isspace():
                    pos += 1
                cite = _CITATION_RE.match(text, pos)
                if cite:
                    group = [cite]
                    cur = cite
                    for nxt in _CITATION_RE.finditer(text, cite.end()):
                        if text[cur.end():nxt.start()].strip():
                            break
                        group.append(nxt)
                        cur = nxt
                    return _indices_of(group)

    # 数值前有归因前缀（如 [5]所载“…” / 据[5]…）时，优先绑定归因引用组，
    # 不让字符距离更近的后一事实引用抢占。
    all_groups = []
    current_group = [matches[0]]
    for match in matches[1:]:
        if not text[current_group[-1].end():match.start()].strip():
            current_group.append(match)
        else:
            all_groups.append(current_group)
            current_group = [match]
    all_groups.append(current_group)
    anchor_quote = next(
        ((qs, qe) for qs, qe in _quoted_spans(text)
         if qs <= anchor_start and anchor_end <= qe),
        None,
    )
    attribution_group = None
    for group in all_groups:
        if group[-1].end() > anchor_start:
            break
        if any(m.start() >= group[-1].end() and m.end() <= anchor_start
               for m in matches if m not in group):
            continue
        between = text[group[-1].end():anchor_start]
        if re.search(r"[。！？!?；;\n|]", between):
            continue
        tail = text[anchor_end:]
        if _CITATION_RE.match(text, anchor_end + len(tail) - len(tail.lstrip())):
            # 数值后紧跟显式引用组时，由相邻组直接绑定。
            continue
        qualifies = False
        if anchor_quote is not None:
            qs, qe = anchor_quote
            inner = [m for m in matches if qs <= m.start() and m.end() <= qe]
            if not inner and group[-1].end() <= qs:
                lead = text[group[-1].end():qs].strip()
                if re.fullmatch(
                        r"(?:的)?(?:所载|显示|披露|指出|称|表示|认为|发布|报告|"
                        r"写明|标注|明确|统计|测算|估算|预测|预计|监测|研究|分析|"
                        r"表明|数据)\s*[：:]?", lead):
                    qualifies = True
        if not qualifies:
            prefix = text[:group[0].start()]
            if re.search(r"(?:据|根据|依据|按照|援引|引自|综合)\s*$", prefix):
                qualifies = True
        if not qualifies:
            after = text[group[-1].end():]
            if re.match(
                    r"^\s*[：:]?\s*(?:所载|显示|披露|指出|称|表示|认为|发布|报告|"
                    r"写明|标注|明确|统计|测算|估算|预测|预计|监测|研究|分析|表明)",
                    after):
                qualifies = True
        if qualifies:
            attribution_group = group
    if attribution_group is not None:
        return _indices_of(attribution_group)

    previous_clause_start, clause_start, clause_end = _claim_clause_bounds(
        text, anchor_start, anchor_end
    )

    local = [m for m in matches
             if m.start() >= clause_start and m.end() <= clause_end]
    if not local:
        # 允许“事实。[1]”：句号后的相邻引用仍属于刚结束的事实片段。
        following = [m for m in matches
                     if m.start() >= clause_end
                     and not text[clause_end:m.start()].strip(" \t。！？!?")]
        if following:
            local = following[:1]
    if not local and clause_start > 0:
        # 兼容“据[1]，……”这类句首归因；只回溯无事实内容的归因从句。
        prefix = text[previous_clause_start:clause_start]
        prefix_without_citations = _CITATION_RE.sub("", prefix).strip(
            " \t，,；;。！？!?\n"
        )
        if _ATTRIBUTION_CLAUSE_RE.fullmatch(prefix_without_citations):
            local = [m for m in matches
                     if previous_clause_start <= m.start()
                     and m.end() <= clause_start]
        elif clause_start > anchor_start or text[clause_start - 1:clause_start] in "。！？!?":
            # 兼容“事实。[1]”：引用位于句末标点之后，仍归属前一事实。
            previous = [m for m in matches if m.end() <= clause_start]
            if previous:
                local = previous[-1:]
    if not local:
        # 整句只有一组引用且锚点在其之前：即使引用后还有说明分句/分号，
        # 只要锚点到引用之间不跨句末/分号/引号等边界（纯说明括注先剔除），
        # 仍归属该组。多组引用仅在锚点到最近组之间无其他数值时绑定最近组，
        # 避免把后一事实的引用借给前一事实（如“甲100亿元，乙20亿元[2]”）。
        between_anchor_and_group = text[anchor_end:first_match.start()]
        sanitized_between = _strip_parenthetical_notes(between_anchor_and_group)
        same_sentence = not _citation_path_crosses_fact_boundary(sanitized_between)
        if anchor_end <= first_match.start() and same_sentence:
            if only_one_group:
                # 引用后还有说明文字时，锚点到引用之间不得夹着其他数值事实，
                # 避免“甲100亿元，乙20亿元[2]，口径待核”误绑；句末唯一组
                # 仍保留并列指标共享引用的既有行为。
                trailing_text = text[matches[-1].end():]
                has_trailing_note = bool(trailing_text.strip(
                    " \t\r\n。！？!?）)]}】〕〗〙〛」』｝|；;"))
                if has_trailing_note and re.search(r"\d", sanitized_between):
                    return []
                return [
                    m.group(1) if m.group(1).startswith("mat_") else int(m.group(1))
                    for m in matches
                ]
            groups = []
            current = [matches[0]]
            for match in matches[1:]:
                if not text[current[-1].end():match.start()].strip():
                    current.append(match)
                else:
                    groups.append(current)
                    current = [match]
            groups.append(current)
            right_groups = [g for g in groups if g[0].start() >= anchor_end]
            if right_groups:
                nearest = min(right_groups, key=lambda g: g[0].start() - anchor_end)
                between = _strip_parenthetical_notes(text[anchor_end:nearest[0].start()])
                if (not _citation_path_crosses_fact_boundary(between)
                        and not re.search(r"\d", between)):
                    return [
                        m.group(1) if m.group(1).startswith("mat_") else int(m.group(1))
                        for m in nearest
                    ]
        if only_one_group and matches[-1].end() <= anchor_start:
            # 句首归因（如“据[1]测算，……多花8万元以上”）：整句只有一组引用，
            # 且引用前为归因句式、引用后紧跟归因动词时，归属整句事实。
            before_plain = _CITATION_RE.sub("", text[:first_match.start()]).strip(
                " \t，,；;。！？!?\n")
            after_plain = _CITATION_RE.sub(
                "", text[first_match.end():clause_start]).strip()
            if _ATTRIBUTION_CLAUSE_RE.fullmatch(before_plain) and (
                    not after_plain or re.match(
                        r"^[，,：:\s]*(?:测算|估算|预测|预计|统计|显示|披露|数据|报告|"
                        r"分析|指出|认为|表明)",
                        after_plain)):
                return [
                    m.group(1) if m.group(1).startswith("mat_") else int(m.group(1))
                    for m in matches
                ]
        return []

    groups = []
    current = [local[0]]
    for match in local[1:]:
        if not text[current[-1].end():match.start()].strip():
            current.append(match)
        else:
            groups.append(current)
            current = [match]
    groups.append(current)

    def _distance(group):
        first, last = group[0], group[-1]
        if last.end() <= anchor_start:
            return anchor_start - last.end()
        if first.start() >= anchor_end:
            return first.start() - anchor_end
        return 0

    best = min(groups, key=_distance)
    return [m.group(1) if m.group(1).startswith("mat_") else int(m.group(1))
            for m in best]


def _claim_source_from_citation(
    sentence: str,
    materials: List[Any],
    claim_value: str = "",
):
    """从句子里的 [n] 解析素材来源，返回 (编号, URL, 等级, 声明性质, 标题, 正文)。

    claim_value 为空时兼容旧行为，始终取第一个编号；否则取该声明值所属
    事实片段的引用组中的第一个编号。多引用核验由提取流程另行执行。
    """
    indices = _citation_indices_for_claim(sentence or "", claim_value)
    if not indices:
        return 0, "", "", "", "", ""
    return _citation_source_at_index(indices[0], materials or [])


_META_COMMENT_STRONG_RE = re.compile(
    r"不再引用|不再以此|不再作为(?:引用|口径|依据|参考)|"
    r"不再使用(?:该组|该数据|该数值|该指标|该口径|上述|此组|该批)|"
    r"不再使用[^。；，]{0,80}(?:这组|该组|这些|上述)(?:数据|数值|指标|口径)|"
    r"已剔除|已予剔除|予以剔除|"
    r"原稿中|原稿引用|未见原始出处|未见该组数据|存在口径疑点|口径疑点|存疑"
)
_META_COMMENT_WEAK_RE = re.compile(
    r"数学张力|逻辑冲突|审慎引用|方向性参考|建议以|需特别提示|需要说明的是|需说明的是"
)


def _is_meta_commentary_sentence(sentence: str) -> bool:
    """识别整句层面的元评论说明句。

    弱标记（数学张力、审慎引用、说明性引导语等）需至少两种组合命中，避免
    把仅带“口径不同/引用时须标注”的普通事实句误判为说明句。
    """
    text = sentence or ""
    weak_hits = set(_META_COMMENT_WEAK_RE.findall(text))
    return len(weak_hits) >= 2


def _is_meta_commentary_fragment(fragment: str) -> bool:
    """识别单个分句/片段中的强元评论或数据否定标记。

    强标记（不再引用、已剔除、原稿中、未见原始出处、存疑等）只作用于其所在
    分句，不能因同一句的另一个分句含评论标记而丢弃肯定事实分句。
    """
    return bool(_META_COMMENT_STRONG_RE.search(fragment or ""))


def _quoted_spans(text: str) -> List[tuple]:
    """返回成对引号片段 (start, end) 列表（end 含闭引号）。"""
    pairs = {"“": "”", "「": "」", "『": "』"}
    stack = []
    spans = []
    for pos, ch in enumerate(text or ""):
        if ch in pairs:
            stack.append((ch, pos))
        elif ch in pairs.values():
            for idx in range(len(stack) - 1, -1, -1):
                opener, start = stack[idx]
                if pairs[opener] == ch:
                    del stack[idx:]
                    spans.append((start, pos + 1))
                    break
        elif ch == '"':
            if stack and stack[-1][0] == '"':
                _, start = stack.pop()
                spans.append((start, pos + 1))
            else:
                stack.append(('"', pos))
    return spans


def _in_commentary_quoted_scope(sentence: str, anchor_span: tuple) -> bool:
    """判断指标是否位于被同一分句元评论否定的引号数据片段内。"""
    text = sentence or ""
    if not anchor_span or not _META_COMMENT_STRONG_RE.search(text):
        return False
    start, end = anchor_span
    for q_start, q_end in _quoted_spans(text):
        if not (q_start <= start and end <= q_end):
            continue
        delimiters = "，,；;。！？!?\n"
        left = max((text.rfind(d, 0, q_start) for d in delimiters), default=-1)
        right_candidates = [text.find(d, q_end) for d in delimiters]
        right_candidates = [p for p in right_candidates if p != -1]
        right = min(right_candidates) if right_candidates else len(text)
        context = text[left + 1:q_start] + text[q_start:q_end] + text[q_end:right]
        return bool(_META_COMMENT_STRONG_RE.search(context))
    return False


def extract_claims_from_llm(
    text: str,
    writer: str,
    default_source: str = "",
    ledger: ClaimLedger = None,
    materials: List[Any] = None,
    max_claims: int = 30,
) -> List[Claim]:
    """从 LLM 输出中提取关键声明并注册到账本。

    声明是否 SUPPORTED 只取决于能否绑定到具体来源：
    - 句子里有有效 [n] → 绑定 all_materials[n-1]，SUPPORTED
    - 没有 [n] 或编号越界 → UNSUPPORTED
    - JSON 键值同理，不再默认 SUPPORTED
    """
    if ledger is None:
        ledger = ClaimLedger()

    claims: List[Claim] = []
    seen = set()
    body_values = set()

    _token_cache: Dict[int, List[tuple]] = {}

    def _register(field: str, value: str, claim_type: ClaimType, sentence: str,
                  origin: str, anchor_span: tuple = None, indices: List = None):
        if indices is None:
            indices = _citation_indices_for_claim(
                sentence, value, anchor_span=anchor_span
            )
        indices, duplicate_citation_count = _deduplicate_adjacent_citation_indices(
            indices
        )
        resolved = [_citation_source_at_index(idx, materials or []) for idx in indices]
        valid = [item for item in resolved
                 if item[0] and item[1] and not any(marker in item[1] for marker in
                    ("越界", "未加载", "不存在", "无效"))]
        invalid = [item for item in resolved if item not in valid]

        verified = []
        missed = []
        selected = None
        number_miss = False
        if valid:
            # 同一事实后的相邻 [1][2] 是候选来源，逐一核验而非只看第一个。
            for item in valid:
                idx, _, _, _, _, content = item
                if not (content or "").strip():
                    # 旧行为：已识别单位不因空白素材判 miss；裸数字/未知单位
                    # 即使无正文也不能被当作“数值已核验”。
                    claim_tokens = _extract_number_tokens(value)
                    number_ok = not claim_tokens or all(
                        _unit_signature(unit)[0] != "unknown"
                        for _, unit in claim_tokens
                    )
                else:
                    if idx not in _token_cache:
                        _token_cache[idx] = _extract_number_tokens(content)
                    number_ok = _numbers_match_tokens(value, _token_cache[idx])
                if number_ok:
                    verified.append(idx)
                    if selected is None:
                        selected = item
                else:
                    missed.append(idx)

            if verified:
                status = ClaimStatus.SUPPORTED
            else:
                status = ClaimStatus.INFERRED
                number_miss = True
                selected = valid[0]
            idx, source, tier, nature, title, content = selected
            source_id = f"material:{idx}"
        else:
            status = ClaimStatus.UNSUPPORTED
            source_id = ""
            if resolved:
                idx, source, tier, nature, title, content = resolved[0]
            else:
                idx, source, tier, nature, title, content = (0, "", "", "", "", "")
            source = source or default_source or "报告未标注引用"

        stable_source_id, source_date = _citation_source_identity(idx, materials or [])
        if source_id:
            source_id = stable_source_id

        claims.append(ledger.register_claim(
            field_name=field,
            value=value,
            claim_type=claim_type,
            source=source,
            source_id=source_id,
            source_date=source_date,
            writer=writer,
            status=status,
            meta={
                "citation_index": idx,
                "citation_indices": indices,
                "verified_citation_indices": verified,
                "number_miss_citation_indices": missed,
                "invalid_citation_indices": [item[0] for item in invalid],
                "duplicate_citation_count": duplicate_citation_count,
                "source_grade": tier,
                "claim_nature": nature,
                "source_title": title,
                "published_date": source_date,
                "number_miss": number_miss,
                "extracted_from": origin,
            },
        ))

    # 1) 正文数值指标（先剔除 JSON 块，避免 JSON 内容被当正文重复提取）
    json_match = re.search(r'\{.*\}', text, re.DOTALL)
    body = text
    if json_match:
        body = text[:json_match.start()] + text[json_match.end():]
    raw_sentences = []
    for body_line in body.splitlines(keepends=True):
        if body_line.strip().startswith("|"):
            # 表格整行作为一个句子，避免分号/句号把行切断导致单元格引用错位。
            raw_sentences.append(body_line)
        else:
            raw_sentences.extend(re.split(r'(?<=[。！？；])', body_line))
    sentences = []
    for part in raw_sentences:
        # “事实。[1]”会在句号后切开；只含引用的片段应并回前一事实。
        if (sentences and re.fullmatch(r'(?:\s*\[(?:\d+|mat_[A-Za-z0-9_-]+)\])+\s*',
                                       part or "")):
            sentences[-1] += part
        else:
            sentences.append(part)
    for sentence in sentences:
        if len(claims) >= max_claims:
            break
        if not sentence.strip():
            continue
        # 口径说明/否定语境中的数字不是事实声明，避免计为无来源指标。
        if _is_meta_commentary_sentence(sentence):
            continue
        # 记录清理后字符在原句中的位置，确保同值的不同出现位置不会都
        # 定位到第一个数字，也能分别取得各自相邻的引用组。
        clean_parts = []
        clean_positions = []
        cursor = 0
        for citation_match in _CITATION_RE.finditer(sentence):
            clean_parts.append(sentence[cursor:citation_match.start()])
            clean_positions.extend(range(cursor, citation_match.start()))
            cursor = citation_match.end()
        clean_parts.append(sentence[cursor:])
        clean_positions.extend(range(cursor, len(sentence)))
        clean = "".join(clean_parts)
        # 数字千分位逗号（如 3,341件）不是事实分句边界：从 clean 中删除并
        # 同步清理位置映射，避免被截成“341件”并丢失原引用归属。
        if "," in clean or "，" in clean:
            filtered_chars = []
            filtered_positions = []
            clean_len = len(clean)
            for char_idx, char in enumerate(clean):
                if char in ",，" and char_idx > 0 and clean[char_idx - 1].isdigit():
                    probe = char_idx + 1
                    digits = 0
                    while probe < clean_len and clean[probe].isdigit() and digits < 4:
                        digits += 1
                        probe += 1
                    if digits == 3 and (probe >= clean_len or not clean[probe].isdigit()):
                        continue
                filtered_chars.append(char)
                filtered_positions.append(clean_positions[char_idx])
            clean = "".join(filtered_chars)
            clean_positions = filtered_positions
        accepted_spans = []

        for pattern in _GENERIC_METRIC_PATTERNS:
            for match in re.finditer(pattern, clean):
                if len(claims) >= max_claims:
                    break
                raw_value = match.group(0)
                value = raw_value.strip()
                if not value:
                    continue
                if re.fullmatch(r'20\d{2}\s*年?', value):
                    continue
                leading = len(raw_value) - len(raw_value.lstrip())
                trailing = len(raw_value) - len(raw_value.rstrip())
                clean_start = match.start() + leading
                clean_end = match.end() - trailing
                if clean_start >= len(clean_positions) or clean_end <= clean_start:
                    continue
                # “第20名/第 20 位”由排名模式整体提取，数量模式不要再
                # 从数字尾部截出“0名”或重复的“20名”。
                if (re.search(r"[名位]$", value)
                        and re.search(r"第\s*\d*(?:\.\d+)?\s*$",
                                      clean[:clean_start])):
                    continue
                # 同一数字的长单位优先（如“20人民币”不能再生成“20人”），
                # 但逗号分隔的不同事实即使相邻也仍可分别提取。
                if any(start <= clean_start and clean_end <= end
                       and (start, end) != (clean_start, clean_end)
                       for start, end in accepted_spans):
                    continue
                anchor_span = (
                    clean_positions[clean_start],
                    clean_positions[clean_end - 1] + 1,
                )
                _, clause_start, clause_end = _claim_clause_bounds(
                    sentence, *anchor_span
                )
                # 强元评论/否定标记只剔除其所在分句中的指标，避免同一句里
                # 肯定事实分句的数字被连带跳过。
                if _is_meta_commentary_fragment(
                    sentence[clause_start:clause_end]
                ) or _in_commentary_quoted_scope(sentence, anchor_span):
                    continue
                fact_anchor = sentence[clause_start:anchor_span[0]]
                indices = _citation_indices_for_claim(
                    sentence, value, anchor_span=anchor_span
                )
                # 同一句/事实锚点、同值、同引用组的重复匹配才去重；
                # 不同事实中的相同数值必须分别登记并暴露各自非法引用。
                dedup_key = (sentence, fact_anchor, value, tuple(indices))
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)
                body_values.add(value)
                accepted_spans.append((clean_start, clean_end))
                _register(f"report_metric:{writer}:{len(claims)}", value,
                          ClaimType.METRIC, sentence, "text",
                          anchor_span=anchor_span, indices=indices)
            if len(claims) >= max_claims:
                break

    # 2) JSON 键值（通用：不再限制品牌调研字段）
    try:
        if json_match:
            data = json.loads(json_match.group())
            if isinstance(data, dict):
                for key, val in data.items():
                    if len(claims) >= max_claims:
                        break
                    sval = str(val).strip() if val is not None else ""
                    if not sval or len(sval) > 200:
                        continue
                    field = f"report_field:{writer}:{key}"
                    if field in seen or sval in seen or sval in body_values:
                        continue
                    seen.add(field)
                    seen.add(sval)
                    ctype = ClaimType.METRIC if re.search(r'\d', sval) else ClaimType.FACT
                    _register(field, sval, ctype, sval, "json")
    except (json.JSONDecodeError, TypeError, re.error):
        pass

    return claims
