# -*- coding: utf-8 -*-
"""Phase 3 Step 3：40 页超深度软门纯函数（G3-40P 推荐口径，计划 §2.3/§3.5）。

设计契约：

- 主口径是**入口配置目标页数** ``target_pages``（int；来源由调用方经
  ``source_pages`` 标注为 ``explicit_cli`` / ``config_max_pages`` / ``unknown``），
  阈值 ``threshold`` 默认 40 且可注入；
- 三态 ``mode``：``off``（显式关闭最高优先，任何页数都不启用）、
  ``auto``（>=阈值启用；低于阈值回退；None/脏值/负数缺失安全 off）、
  ``on``（显式强制，忽略阈值与脏值，但 reasons 保留警告）；
- 非法 mode 不抛异常，按 ``off`` 处理并记录 ``invalid_mode_default_off``；
- 事后估计（报告字数/CJK 折算页数、source_count）只进入
  ``GateDecision.estimate_only``，**永不反哺门控**；
- 本模块为纯函数：不读文件/环境/网络，不依赖桌面包，便于全边界表驱动测试。
"""

from dataclasses import asdict, dataclass, field
import re
from typing import Any, Dict, List, Optional

# ---- 受控词表（计划 §3.3/§3.5 冻结字面量） ---------------------------------

MODE_OFF = "off"
MODE_AUTO = "auto"
MODE_ON = "on"
_VALID_MODES = (MODE_OFF, MODE_AUTO, MODE_ON)

OUTCOME_DISABLED_OFF = "disabled_off"
OUTCOME_ELIGIBLE = "eligible_confirm"
OUTCOME_BELOW = "below_threshold_fallback"
OUTCOME_UNKNOWN_OFF = "pages_unknown_safe_off"
OUTCOME_FORCED_ON = "forced_on"

SOURCE_CONFIG = "config_max_pages"
SOURCE_CLI = "explicit_cli"
SOURCE_UNKNOWN = "unknown"

#: 计划 G3-40P：默认超深度门槛 = 目标 40 页。
DEFAULT_THRESHOLD_PAGES = 40
#: 字数/页折算默认口径（大纲 600 字/页；仅用于事后估计，不用于门控）。
DEFAULT_CHARS_PER_PAGE = 600


# ---- 页数归一化（脏值/缺失/负数固定策略） ----------------------------------

def _coerce_target_pages(raw: Any):
    """把输入页数归一为 ``(pages, note)``。

    返回：
    - ``(int, "ok")``：合法非负整数（含整值 float 与可转 int 的字符串）；
    - ``(None, "missing")``：None / 空串 / 纯空白；
    - ``(None, "negative")``：可解析但为负数（固定按脏值处理，不猜阈值）；
    - ``(None, "dirty")``：其它不可转 int 的脏值（bool 也视为脏值，避免 True→1）。
    """
    if raw is None:
        return None, "missing"
    # bool 是 int 子类，但作为页数语义非法，先拦截。
    if isinstance(raw, bool):
        return None, "dirty"
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, float):
        if not raw.is_integer():
            return None, "dirty"
        value = int(raw)
    elif isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None, "missing"
        try:
            value = int(text)
        except ValueError:
            try:
                as_float = float(text)
            except ValueError:
                return None, "dirty"
            if not as_float.is_integer():
                return None, "dirty"
            value = int(as_float)
    else:
        return None, "dirty"

    if value < 0:
        return None, "negative"
    return value, "ok"


# ---- 决策模型 ---------------------------------------------------------------

@dataclass
class GateDecision:
    """40 页软门决策快照（可 JSON 序列化落 ``ultra_depth_plan.json``）。"""

    enabled: bool = False
    mode: str = MODE_OFF
    source_pages: str = SOURCE_UNKNOWN
    target_pages: Optional[int] = None
    threshold_pages: int = DEFAULT_THRESHOLD_PAGES
    outcome: str = OUTCOME_DISABLED_OFF
    reasons: List[str] = field(default_factory=list)
    estimate_only: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> "GateDecision":
        """宽容反序列化：忽略未知键、缺失键补默认；非 dict 输入返回默认决策。"""
        if not isinstance(data, dict):
            return cls()
        known = {
            "enabled", "mode", "source_pages", "target_pages",
            "threshold_pages", "outcome", "reasons", "estimate_only",
        }
        kwargs: Dict[str, Any] = {}
        for key in known:
            if key not in data:
                continue
            value = data[key]
            if key == "reasons":
                kwargs[key] = list(value) if isinstance(value, (list, tuple)) else []
            elif key == "estimate_only":
                kwargs[key] = dict(value) if isinstance(value, dict) else {}
            else:
                kwargs[key] = value
        # 阈值脏值兜底为默认，避免反序列化出非法阈值。
        if not isinstance(kwargs.get("threshold_pages"), int) or kwargs.get("threshold_pages") <= 0:
            kwargs["threshold_pages"] = DEFAULT_THRESHOLD_PAGES
        return cls(**kwargs)


# ---- 纯函数门控 -------------------------------------------------------------

def evaluate_ultra_gate(
    *,
    mode: str,
    target_pages: Any,
    threshold: int = DEFAULT_THRESHOLD_PAGES,
    estimated_report_pages: Any = None,
    source_count: Any = None,
    chars_per_page: int = DEFAULT_CHARS_PER_PAGE,
    source_pages: str = SOURCE_UNKNOWN,
) -> GateDecision:
    """按 §2.3/§3.5 规则计算超深度软门决策；任何输入都不抛异常。"""
    reasons: List[str] = []

    # 阈值本身非法时回退默认（纯函数不抛）。
    if not isinstance(threshold, int) or isinstance(threshold, bool) or threshold <= 0:
        reasons.append("invalid_threshold_fallback_default: %r" % (threshold,))
        threshold = DEFAULT_THRESHOLD_PAGES

    # 非法 mode（含 None/非字符串/未枚举值）-> 保守 off。
    if not isinstance(mode, str) or mode.strip().lower() not in _VALID_MODES:
        reasons.append("invalid_mode_default_off: %r" % (mode,))
        normalized_mode = MODE_OFF
    else:
        normalized_mode = mode.strip().lower()

    pages, note = _coerce_target_pages(target_pages)

    if normalized_mode == MODE_OFF:
        outcome = OUTCOME_DISABLED_OFF
        enabled = False
        if not any(r.startswith("invalid_mode") for r in reasons):
            reasons.append("explicit_mode_off: ultra depth orchestration disabled")

    elif normalized_mode == MODE_ON:
        outcome = OUTCOME_FORCED_ON
        enabled = True
        if note == "ok" and pages is not None and pages < threshold:
            reasons.append(
                "forced_below_threshold: target_pages=%d < threshold=%d but mode=on"
                % (pages, threshold)
            )
        elif note == "ok":
            reasons.append(
                "forced_on_target_pages_known: target_pages=%d >= threshold=%d"
                % (pages, threshold)
            )
        elif note == "missing":
            reasons.append(
                "forced_unknown_pages: target pages missing; mode=on overrides threshold gate"
            )
        elif note == "negative":
            reasons.append(
                "forced_unknown_pages: target pages negative/invalid (%r); mode=on overrides"
                % (target_pages,)
            )
        else:
            reasons.append(
                "forced_unknown_pages: target pages uncoercible/dirty (%r); mode=on overrides"
                % (target_pages,)
            )

    else:  # MODE_AUTO
        if note == "ok" and pages is not None and pages >= threshold:
            outcome = OUTCOME_ELIGIBLE
            enabled = True
            reasons.append(
                "target_at_or_above_threshold: target_pages=%d >= threshold=%d"
                % (pages, threshold)
            )
        elif note == "ok":
            outcome = OUTCOME_BELOW
            enabled = False
            reasons.append(
                "target_below_threshold: target_pages=%d < threshold=%d; "
                "fallback to legacy depth path" % (pages, threshold)
            )
        elif note == "missing":
            outcome = OUTCOME_UNKNOWN_OFF
            enabled = False
            reasons.append(
                "pages_missing_safe_off: auto mode requires known target_pages; "
                "missing/blank -> disabled"
            )
        elif note == "negative":
            outcome = OUTCOME_UNKNOWN_OFF
            enabled = False
            reasons.append(
                "pages_negative_invalid_safe_off: negative target_pages=%r is not a "
                "valid page count -> disabled" % (target_pages,)
            )
        else:
            outcome = OUTCOME_UNKNOWN_OFF
            enabled = False
            reasons.append(
                "pages_dirty_uncoercible_safe_off: target_pages=%r cannot be coerced "
                "to int -> disabled" % (target_pages,)
            )

    estimate_only: Dict[str, Any] = {
        "estimated_report_pages": estimated_report_pages,
        "source_count": source_count,
        "chars_per_page": chars_per_page,
    }

    return GateDecision(
        enabled=enabled,
        mode=normalized_mode,
        source_pages=source_pages if isinstance(source_pages, str) and source_pages else SOURCE_UNKNOWN,
        target_pages=pages,
        threshold_pages=threshold,
        outcome=outcome,
        reasons=reasons,
        estimate_only=estimate_only,
    )


# ---- 无依赖报告字数/页数估计（事后证据，不参与门控） ------------------------

_CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
#: 拉丁字母/数字连续串（连字符/下划线连接的整体算一个词，如 supply-chain）。
_LATIN_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*")


def count_report_words(text: Any) -> int:
    """混合中英文的保守字数口径：每个 CJK 字记 1 词 + 每个拉丁/数字串记 1 词。

    不依赖桌面包 ``report_contract``（计划 Step 3 action 1 允许的无依赖实现），
    保证 ``shared`` 包可独立导入；与 :func:`estimate_pages_from_report_text`
    使用同一口径。
    """
    if text is None:
        return 0
    if not isinstance(text, str):
        text = str(text)
    cjk_words = len(_CJK_CHAR_RE.findall(text))
    latin_words = len(_LATIN_WORD_RE.findall(text))
    return cjk_words + latin_words


def estimate_pages_from_report_text(
    report_text: Any,
    *,
    chars_per_page: int = DEFAULT_CHARS_PER_PAGE,
) -> Dict[str, Any]:
    """把成稿文本按 ``chars_per_page`` 折算为**估计**页数（仅事后证据）。

    返回 ``estimated_report_pages``（四舍五入到 0.1 页）、``word_count``、
    ``cjk_count``、``char_count``、``chars_per_page``。该估计**不**参与
    :func:`evaluate_ultra_gate` 的门控判定（计划 §2.3-5/§1.3 反证）。
    """
    text = report_text if isinstance(report_text, str) else ("" if report_text is None else str(report_text))
    if not isinstance(chars_per_page, int) or isinstance(chars_per_page, bool) or chars_per_page <= 0:
        chars_per_page = DEFAULT_CHARS_PER_PAGE
    cjk_count = len(_CJK_CHAR_RE.findall(text))
    word_count = count_report_words(text)
    estimated = round(word_count / chars_per_page, 1)
    return {
        "estimated_report_pages": estimated,
        "word_count": word_count,
        "cjk_count": cjk_count,
        "char_count": len(text),
        "chars_per_page": chars_per_page,
    }
