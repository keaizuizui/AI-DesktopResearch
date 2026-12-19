# -*- coding: utf-8 -*-
"""Phase 6: GPTR 投喂翻译层（纯逻辑，无网络/无 IO/不读密钥）。

把内部拆解单元（层/实体组/批次矩阵）转译为 GPTR 能理解的自然语言研究任务书。
LLM 通过 ``llm_call(messages) -> str`` 注入，便于离线 fake 测试。
"""

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional
import re

GPTR_BRIEF_PREFIX = "【研究任务书】"
DEFAULT_BRIEF_MAX_CHARS = 1500
DEFAULT_BRIEF_TARGET_CHARS = 1000
GPTR_QUERY_HARD_LIMIT = 1500  # 服务端 ResearchRequest.query 上限
BRIEF_SOFT_TARGET_MARGIN = 80  # 模型普遍超写 20-40 字，留出余量避免硬上限拒收
MIN_BRIEF_TARGET_CHARS = 200
REQUIRED_BRIEF_SECTIONS = (
    "研究目标",
    "必须回答的问题",
    "必须找到的数据点",
    "重点对象与范围",
    "排除项",
    "建议信源",
)

# 任务书正文不得出现的内部工程术语（大小写不敏感匹配英文项）。
BRIEF_FORBIDDEN_TERMS = (
    "【超深度子研究简报】",
    "模板角色",
    "batch_id",
    "plan_id",
    "substudy_id",
    "ultra_plan_id",
    "层级=",
    "跨产物",
    "关联纪律",
    "批次×查询矩阵",
    "批次矩阵",
    "查询矩阵",
    "resume 比对",
)

# 词边界/短语级规则：避免误杀“宏观经济”“microLED”等正常研究词汇。
_BRIEF_FORBIDDEN_PATTERNS = (
    # 用 ASCII 边界而非 \b：Python Unicode 正则中中文属于 \w，\b 会被“macro层”绕过。
    ("macro_meso_micro", re.compile(
        r"(?i)(?<![A-Za-z0-9_])(?:macro|meso|micro)(?![A-Za-z0-9_])")),
    ("layer_label", re.compile(r"(宏观|中观|微观)(?:层|层面|视角|子研究)")),
    ("layer_assignment", re.compile(r"层级\s*[:：=]")),
    ("join", re.compile(r"(?i)(?<![A-Za-z0-9_])join(?![A-Za-z0-9_])")),
    ("resume", re.compile(r"(?i)(?<![A-Za-z0-9_])resume(?![A-Za-z0-9_])")),
    ("entity_group_label", re.compile(r"企业组\s*\d+\s*[（(]\s*\d+\s*家\s*[)）]")),
)


def _forbidden_issues(text: str) -> List[str]:
    issues: List[str] = []
    lowered = str(text or "").lower()
    for term in BRIEF_FORBIDDEN_TERMS:
        if term.lower() in lowered:
            issues.append(f"forbidden:{term}")
    for name, pattern in _BRIEF_FORBIDDEN_PATTERNS:
        if pattern.search(str(text or "")):
            issues.append(f"forbidden:{name}")
    return issues


@dataclass(frozen=True)
class ResearchUnit:
    """一个待投喂 GPTR 的研究单元（可来自层、实体组或批次）。"""

    task_text: str
    unit_kind: str = "layer"
    title: str = ""
    layer: str = ""
    template_role: str = ""
    entities: List[str] = field(default_factory=list)
    batch_titles: List[str] = field(default_factory=list)
    queries: List[str] = field(default_factory=list)
    plan_text: str = ""
    focus: str = ""
    max_chars: int = DEFAULT_BRIEF_MAX_CHARS


@dataclass
class TranslationResult:
    """翻译层输出；``ok=False`` 时 ``fallback=True`` 且 ``text`` 为清洗后的降级文本。"""

    text: str
    ok: bool = False
    fallback: bool = False
    reasons: List[str] = field(default_factory=list)
    attempts: int = 0


def _brief_body(text: str) -> str:
    stripped = str(text or "").strip()
    if stripped.startswith(GPTR_BRIEF_PREFIX):
        stripped = stripped[len(GPTR_BRIEF_PREFIX):].lstrip("\n").strip()
    return stripped


def _brief_body_limit(max_chars: int) -> int:
    """任务书正文字数上限：LLM 按正文计数，且含前缀后不得超过服务端 1000 字硬限。"""
    limit = int(max_chars or DEFAULT_BRIEF_MAX_CHARS)
    return max(1, min(limit, GPTR_QUERY_HARD_LIMIT - len(GPTR_BRIEF_PREFIX) - 1))


def _brief_target_chars(max_chars: int) -> int:
    """给 LLM 的软目标：默认 1000 字，小预算时仍保留超写余量。"""
    limit = _brief_body_limit(max_chars)
    soft = max(MIN_BRIEF_TARGET_CHARS, limit - BRIEF_SOFT_TARGET_MARGIN)
    return max(1, min(DEFAULT_BRIEF_TARGET_CHARS, soft, limit))


def validate_brief(text: str, max_chars: int = DEFAULT_BRIEF_MAX_CHARS) -> List[str]:
    """校验任务书，返回问题码列表；空列表表示通过。"""
    issues: List[str] = []
    raw = str(text or "").strip()
    body = _brief_body(raw)
    if not body:
        issues.append("empty_brief")
    if len(body) > _brief_body_limit(max_chars):
        issues.append("too_long")
    for section in REQUIRED_BRIEF_SECTIONS:
        if section not in body:
            issues.append(f"missing_section:{section}")
    issues.extend(_forbidden_issues(raw))
    return issues


def _strip_code_fence(text: str) -> str:
    value = str(text or "").strip()
    if not value.startswith("```"):
        return value
    lines = value.splitlines()
    if lines and lines[0].strip().startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip().startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines).strip()


def sanitize_fallback_brief(
    text: str,
    max_chars: int = DEFAULT_BRIEF_MAX_CHARS,
    topic: str = "",
) -> str:
    """翻译失败时的保守降级：去掉模板/工程行，保留可读的研究线索并截断。"""
    kept: List[str] = []
    for line in str(text or "").splitlines():
        value = line.strip()
        if not value:
            continue
        if _forbidden_issues(value):
            continue
        if re.match(r"^批次\s*\d+\s*/\s*\d+", value):
            continue
        if any(marker in value for marker in (
                "本简报由", "关联纪律", "批层级", "综合要求", "resume", "跨产物",
                "子研究定位", "视角综合", "可回溯到具体批次")):
            continue
        kept.append(value)
    body = "\n".join(kept).strip()
    subject = str(topic or "").strip()
    if not subject or _forbidden_issues(subject):
        subject = "研究主题"
    objective = (
        f"研究目标：围绕{subject}检索并整理可核验的事实与数据。\n"
        "必须回答的问题：该主题的关键事实、数据与趋势是什么？\n"
        "必须找到的数据点：可核验的指标、年份与来源。\n"
        "重点对象与范围：与主题直接相关的核心对象、市场或时间段。\n"
        "排除项：不收录与主题无关的广告、泛泛介绍和无法核验的说法。\n"
        "建议信源：行业协会、上市公司公告/财报、权威媒体与政府统计。"
    )
    if not body:
        body = objective
    elif str(topic or "").strip() and "研究目标" not in body:
        # [Phase6 P3] 降级只剩企业名单/查询线索时，补回可读研究目标。
        body = objective + "\n" + body
    candidate = f"{GPTR_BRIEF_PREFIX}\n{body}"
    limit = max(len(GPTR_BRIEF_PREFIX) + 1, int(max_chars))
    if len(candidate) > limit:
        candidate = candidate[:limit].rstrip()
    return candidate


def build_translation_prompt(unit: ResearchUnit) -> List[Dict[str, str]]:
    """构造翻译层 LLM 消息；要求输出自然语言研究任务书而非 JSON。"""
    target = _brief_target_chars(unit.max_chars or DEFAULT_BRIEF_MAX_CHARS)
    system = (
        "你是资深研究策划。请把内部研究拆解转写成给外部研究助手（GPT Researcher）"
        "的自然语言研究任务书。外部助手只理解自然语言研究任务，不理解内部层级、"
        "模板角色、批次矩阵、计划编号等工程术语。\n"
        "硬性要求：\n"
        "1. 只输出任务书正文，不要 JSON、不要代码块、不要解释。\n"
        "2. 必须包含以下小节：研究目标、必须回答的问题、必须找到的数据点、"
        "重点对象与范围、排除项、建议信源。\n"
        "3. 必须回答的问题写 3-5 条；必须找到的数据点写清指标、年份或口径。\n"
        "4. 禁止出现这些内部工程术语或标签：macro、meso、micro、宏观层/中观层/微观层、"
        "层级=、模板角色、batch_id、plan_id、substudy_id、ultra_plan_id、join、resume、"
        "关联纪律、批次×查询矩阵、批次矩阵、查询矩阵、企业组N(k家)。"
        "正常研究词汇（如宏观经济、microLED、产业链）可以使用。\n"
        f"5. 总长度不超过 {target} 字，内容精炼、优先保留关键数据点。\n"
        "6. 若研究单元包含多家企业，必须对每家企业分别列出 3-5 个具体问题与必查数据点，"
        "不要把企业名单只当成关键词堆砌。"
    )
    parts = [
        f"研究主题：{unit.task_text or unit.title}",
        f"研究单元类型：{unit.unit_kind}",
    ]
    if unit.title:
        parts.append(f"单元标题（内部参考，不要照抄工程词）：{unit.title}")
    if unit.entities:
        parts.append("重点企业：" + "、".join(unit.entities))
        parts.append("请对上述每家企业分别给出具体问题清单与必查数据点。")
    if unit.batch_titles:
        parts.append("研究要点（内部参考）：" + "；".join(unit.batch_titles[:12]))
    if unit.queries:
        parts.append("已有检索线索（内部参考）：" + "；".join(unit.queries[:20]))
    if unit.plan_text:
        parts.append("原始计划文本（内部参考，仅用于理解意图）：\n" + unit.plan_text[:2000])
    if unit.focus:
        parts.append(f"本单元重点：{unit.focus}")
    parts.append("请输出研究任务书正文。")
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


def translate_research_unit(
    unit: ResearchUnit,
    llm_call: Callable[[List[Dict[str, str]]], str],
    max_attempts: int = 2,
) -> TranslationResult:
    """调用 LLM 翻译研究单元；失败重试后回退到清洗文本。"""
    base_messages = build_translation_prompt(unit)
    reasons: List[str] = []
    last_issues: List[str] = []
    attempts = max(1, int(max_attempts or 1))
    for attempt in range(1, attempts + 1):
        messages = list(base_messages)
        if attempt > 1 and last_issues:
            feedback = (
                f"上次输出未通过校验：{'；'.join(dict.fromkeys(last_issues))}。"
                f"请重写并严格控制在 {_brief_target_chars(unit.max_chars or DEFAULT_BRIEF_MAX_CHARS)} 字以内"
                f"（硬上限 {_brief_body_limit(unit.max_chars or DEFAULT_BRIEF_MAX_CHARS)} 字），"
                "保留全部必需小节与关键数据点，删除解释性长句和重复内容。"
            )
            messages.append({"role": "user", "content": feedback})
        try:
            raw = llm_call(messages)
        except Exception as exc:  # noqa: BLE001 - 翻译失败必须降级而不是中断研究
            reasons.append(f"llm_error:{type(exc).__name__}")
            continue
        body = _strip_code_fence(str(raw or ""))
        if body.startswith(GPTR_BRIEF_PREFIX):
            body = body[len(GPTR_BRIEF_PREFIX):].lstrip("\n").strip()
        candidate = f"{GPTR_BRIEF_PREFIX}\n{body}" if body else ""
        issues = validate_brief(candidate, max_chars=unit.max_chars)
        if not issues and unit.unit_kind == "entity" and unit.entities:
            missing = [name for name in unit.entities if name not in candidate]
            if missing:
                issues.extend(f"missing_entity:{name}" for name in missing)
        if not issues:
            return TranslationResult(
                text=candidate, ok=True, fallback=False, reasons=[], attempts=attempt)
        reasons.extend(issues)
        last_issues = list(issues)
    fallback_source = unit.plan_text or unit.title or unit.task_text
    if unit.unit_kind == "entity" and unit.entities:
        # [Phase6 P3] 实体单元降级也必须保留企业名单，放在最前避免被长度截断。
        entity_line = "重点企业：" + "、".join(unit.entities)
        fallback_source = f"{entity_line}\n{fallback_source}".strip()
    fallback_text = sanitize_fallback_brief(
        fallback_source,
        max_chars=unit.max_chars,
        topic=unit.task_text or unit.title,
    )
    return TranslationResult(
        text=fallback_text,
        ok=False,
        fallback=True,
        reasons=list(dict.fromkeys(reasons)),
        attempts=attempts,
    )


def build_research_unit_from_layer(
    layer_run: Any,
    task_text: str = "",
    plan_text: str = "",
    entities: Optional[List[str]] = None,
    max_chars: int = DEFAULT_BRIEF_MAX_CHARS,
) -> ResearchUnit:
    """从 duck-typed 的 LayerRunPlan 构造 ResearchUnit（不依赖桌面类）。"""
    title = str(getattr(layer_run, "title", "") or "")
    layer = str(getattr(layer_run, "layer", "") or "")
    template_role = str(getattr(layer_run, "template_role", "") or "")
    matrix = getattr(layer_run, "matrix", None)
    batches = getattr(matrix, "batches", None) or []
    batch_titles: List[str] = []
    queries: List[str] = []
    for batch in batches:
        if not isinstance(batch, dict):
            continue
        batch_title = str(batch.get("title") or "").strip()
        if batch_title:
            batch_titles.append(batch_title)
        for query in batch.get("queries") or []:
            text = str(query or "").strip()
            if text:
                queries.append(text)

    entity_list: List[str] = []
    for name in entities or []:
        value = str(name or "").strip()
        if value:
            entity_list.append(value)
    if not entity_list:
        stats = getattr(layer_run, "stats", None)
        if isinstance(stats, dict):
            members = stats.get("members")
            if isinstance(members, (list, tuple)):
                entity_list = [str(m).strip() for m in members if str(m).strip()]

    source_brief = str(getattr(layer_run, "gptr_query", "") or "").strip()
    return ResearchUnit(
        task_text=str(task_text or plan_text or title or "").strip(),
        unit_kind="entity" if layer == "entity" else "layer",
        title=title,
        layer=layer,
        template_role=template_role,
        entities=entity_list,
        batch_titles=batch_titles,
        queries=queries,
        plan_text=source_brief or str(plan_text or ""),
        max_chars=max_chars,
    )
