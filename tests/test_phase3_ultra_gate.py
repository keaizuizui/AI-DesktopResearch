#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 3 Step 3：40 页超深度软门纯函数 TDD（G3-40P 推荐口径）。

契约来源：计划 §2.3 / §3.5 / Step 3 action。
- 纯函数、无 IO/env/网络；阈值与页数全部参数注入；
- off 显式关闭最高优先；on 强制（保留阈值/缺失警告）；
- auto：>=threshold 可启用，低于阈值回退，None/脏值缺失安全 off；
- 估计字段（字数/页数估计、source_count）只进 estimate_only，永不反哺门控；
- 边界 39/40/41 显式锁定。

全部用例离线，不读真实 experiment_runs 目录（文档化实测值以合成夹具表达）。
"""

import json
import re
import sys
from pathlib import Path

import pytest  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.orchestration.gate import (  # noqa: E402
    DEFAULT_CHARS_PER_PAGE,
    DEFAULT_THRESHOLD_PAGES,
    MODE_AUTO,
    MODE_OFF,
    MODE_ON,
    OUTCOME_BELOW,
    OUTCOME_DISABLED_OFF,
    OUTCOME_ELIGIBLE,
    OUTCOME_FORCED_ON,
    OUTCOME_UNKNOWN_OFF,
    GateDecision,
    count_report_words,
    estimate_pages_from_report_text,
    evaluate_ultra_gate,
)


# ---------------------------------------------------------------------------
# off：显式关闭，任何页数都不启用（最高优先级）
# ---------------------------------------------------------------------------

def test_off_disabled_for_any_pages():
    for pages in (40, 100, 39, 0, None, "abc"):
        d = evaluate_ultra_gate(mode=MODE_OFF, target_pages=pages)
        assert d.enabled is False
        assert d.outcome == OUTCOME_DISABLED_OFF
        assert d.mode == MODE_OFF
        assert d.threshold_pages == 40


def test_off_decision_records_explicit_reason():
    d = evaluate_ultra_gate(mode="off", target_pages=100, source_pages="explicit_cli")
    assert d.enabled is False
    assert any("off" in r for r in d.reasons)
    assert d.source_pages == "explicit_cli"
    assert d.target_pages == 100


# ---------------------------------------------------------------------------
# on：显式强制，忽略阈值/脏值，但保留警告原因
# ---------------------------------------------------------------------------

def test_on_forces_enabled_for_low_zero_missing_and_dirty_pages():
    for pages in (39, 0, None, "abc"):
        d = evaluate_ultra_gate(mode=MODE_ON, target_pages=pages)
        assert d.enabled is True, pages
        assert d.outcome == OUTCOME_FORCED_ON, pages
        assert d.mode == MODE_ON


def test_on_reasons_include_threshold_or_missing_warnings():
    low = evaluate_ultra_gate(mode="on", target_pages=39)
    assert any("below_threshold" in r or "threshold" in r for r in low.reasons)
    zero = evaluate_ultra_gate(mode="on", target_pages=0)
    assert any("threshold" in r for r in zero.reasons)
    missing = evaluate_ultra_gate(mode="on", target_pages=None)
    assert any("unknown" in r or "missing" in r for r in missing.reasons)
    dirty = evaluate_ultra_gate(mode="on", target_pages="abc")
    assert any("unknown" in r or "dirty" in r or "invalid" in r for r in dirty.reasons)


def test_on_high_pages_forced_on():
    d = evaluate_ultra_gate(mode="on", target_pages=100)
    assert d.enabled is True
    assert d.outcome == OUTCOME_FORCED_ON
    assert d.target_pages == 100


# ---------------------------------------------------------------------------
# auto：39/40/41 边界、字符串数字、缺失/脏值安全 off
# ---------------------------------------------------------------------------

def test_auto_39_below_threshold_fallback_disabled():
    d = evaluate_ultra_gate(mode=MODE_AUTO, target_pages=39)
    assert d.enabled is False
    assert d.outcome == OUTCOME_BELOW
    assert d.target_pages == 39
    assert any("39" in r and "40" in r for r in d.reasons)


def test_auto_40_and_41_eligible_confirm_enabled():
    for pages in (40, 41):
        d = evaluate_ultra_gate(mode="auto", target_pages=pages)
        assert d.enabled is True, pages
        assert d.outcome == OUTCOME_ELIGIBLE, pages


def test_auto_numeric_string_is_coerced():
    d40 = evaluate_ultra_gate(mode="auto", target_pages="40")
    assert d40.enabled is True
    assert d40.outcome == OUTCOME_ELIGIBLE
    assert d40.target_pages == 40
    d_ws = evaluate_ultra_gate(mode="auto", target_pages="  41 ")
    assert d_ws.enabled is True
    assert d_ws.target_pages == 41


def test_auto_missing_blank_and_dirty_safe_off():
    for raw in (None, "", "   ", "abc", "40页"):
        d = evaluate_ultra_gate(mode="auto", target_pages=raw)
        assert d.enabled is False, raw
        assert d.outcome == OUTCOME_UNKNOWN_OFF, raw


def test_negative_pages_fixed_policy_dirty_safe_off():
    # 固定策略：负数不是合法页数，按脏值处理 -> 缺失安全 off（不猜阈值）。
    d = evaluate_ultra_gate(mode="auto", target_pages=-5)
    assert d.enabled is False
    assert d.outcome == OUTCOME_UNKNOWN_OFF
    assert d.target_pages is None
    assert any("negative" in r or "invalid" in r or "dirty" in r for r in d.reasons)


def test_threshold_is_injectable():
    d10_ok = evaluate_ultra_gate(mode="auto", target_pages=10, threshold=10)
    assert d10_ok.enabled is True
    assert d10_ok.outcome == OUTCOME_ELIGIBLE
    assert d10_ok.threshold_pages == 10
    d10_below = evaluate_ultra_gate(mode="auto", target_pages=9, threshold=10)
    assert d10_below.enabled is False
    assert d10_below.outcome == OUTCOME_BELOW
    # 默认阈值常量锁定为计划口径 40 / 600 字每页。
    assert DEFAULT_THRESHOLD_PAGES == 40
    assert DEFAULT_CHARS_PER_PAGE == 600


# ---------------------------------------------------------------------------
# 非法 mode / 优先级
# ---------------------------------------------------------------------------

def test_invalid_mode_defaults_off_without_raising():
    for bad in ("YES", "yes", "TRUE", "", None, 123, object()):
        d = evaluate_ultra_gate(mode=bad, target_pages=100)
        assert d.enabled is False, bad
        assert d.outcome == OUTCOME_DISABLED_OFF, bad
        assert any("invalid_mode" in r for r in d.reasons), bad


def test_explicit_off_has_priority_over_high_pages():
    # 同一 pages=100：off 仍 False（显式关闭最高优先）。
    d = evaluate_ultra_gate(mode="off", target_pages=100)
    assert d.enabled is False
    assert d.outcome == OUTCOME_DISABLED_OFF


def test_on_overrides_auto_low_page_fallback():
    # target=25 在 auto 下低于阈值；on 显式覆盖为强制启用。
    auto = evaluate_ultra_gate(mode="auto", target_pages=25)
    assert auto.enabled is False
    forced = evaluate_ultra_gate(mode="on", target_pages=25)
    assert forced.enabled is True
    assert forced.outcome == OUTCOME_FORCED_ON


# ---------------------------------------------------------------------------
# 估计字段永不反哺门控
# ---------------------------------------------------------------------------

def test_estimate_only_never_feeds_gate_decision():
    huge = 10 ** 9
    d = evaluate_ultra_gate(
        mode="auto",
        target_pages=25,
        estimated_report_pages=huge,
        source_count=999,
        chars_per_page=600,
    )
    # 门控仍只按 target_pages=25 判低于 40 -> False。
    assert d.enabled is False
    assert d.outcome == OUTCOME_BELOW
    assert d.estimate_only["estimated_report_pages"] == huge
    assert d.estimate_only["source_count"] == 999
    assert d.estimate_only["chars_per_page"] == 600
    # 估计值不得被提升为 target_pages。
    assert d.target_pages == 25


def test_estimate_only_defaults_present_and_jsonable():
    d = evaluate_ultra_gate(mode="auto", target_pages=None)
    assert set(d.estimate_only.keys()) == {
        "estimated_report_pages", "source_count", "chars_per_page"
    }
    payload = d.to_dict()
    # 全结构可 JSON 序列化（落 ultra_depth_plan.json 的前提）。
    json.dumps(payload, ensure_ascii=False)


# ---------------------------------------------------------------------------
# GateDecision 序列化宽容往返
# ---------------------------------------------------------------------------

def test_gate_decision_to_dict_from_dict_roundtrip():
    d = evaluate_ultra_gate(
        mode="auto", target_pages="40", source_pages="explicit_cli",
        estimated_report_pages=21.8, source_count=3,
    )
    payload = d.to_dict()
    assert payload["enabled"] is True
    assert payload["outcome"] == OUTCOME_ELIGIBLE
    again = GateDecision.from_dict(json.loads(json.dumps(payload)))
    assert again == d
    assert again.reasons == d.reasons
    assert again.estimate_only == d.estimate_only


def test_gate_decision_from_dict_tolerates_missing_and_unknown_keys():
    d = GateDecision.from_dict({"enabled": False, "outcome": "disabled_off", "future_field": 123})
    assert d.enabled is False
    assert d.outcome == "disabled_off"
    # 缺字段补默认，不抛。
    assert isinstance(d.reasons, list)
    assert isinstance(d.estimate_only, dict)
    assert d.threshold_pages == 40


# ---------------------------------------------------------------------------
# 无依赖 CJK+word 计数与页数估计（gate.py 内实现，不 import 桌面包）
# ---------------------------------------------------------------------------

def test_estimate_pages_from_synthetic_cjk_text_known_count():
    text = "微" * 6000 + "观" * 60
    est = estimate_pages_from_report_text(text, chars_per_page=600)
    assert est["cjk_count"] == 6060
    # 纯 CJK 文本 word_count 与 cjk_count 同口径（每字一词）。
    assert est["word_count"] == 6060
    assert est["chars_per_page"] == 600
    assert est["estimated_report_pages"] == round(6060 / 600, 1)


def test_count_words_mixed_cjk_and_latin_runs():
    text = "微观层 macro meso 供应链 supply-chain 2026"
    # CJK：微观层供应链 = 6；拉丁/数字串：macro, meso, supply-chain(连字符整体), 2026 = 4。
    assert count_report_words(text) == 10
    est = estimate_pages_from_report_text(text, chars_per_page=600)
    assert est["cjk_count"] == 6
    assert est["word_count"] == 10


def test_documented_measurement_13061_cjk_est_21_8_but_gate_uses_target_25():
    # 计划 §1.3 实测关系的合成复刻：报告 CJK=13061、600 字/页 -> ≈21.8 页；
    # 但门控主口径是入口目标页数 25（<40），auto 仍回退，估计不反哺。
    report_text = "字" * 13061
    est = estimate_pages_from_report_text(report_text, chars_per_page=600)
    assert est["cjk_count"] == 13061
    assert est["estimated_report_pages"] == 21.8
    d = evaluate_ultra_gate(
        mode="auto", target_pages=25,
        estimated_report_pages=est["estimated_report_pages"],
        source_count=1,
    )
    assert d.enabled is False
    assert d.outcome == OUTCOME_BELOW
    assert d.estimate_only["estimated_report_pages"] == 21.8
    assert d.target_pages == 25


def test_gate_module_is_pure_no_io_or_desktop_imports():
    src = (ROOT / "shared" / "orchestration" / "gate.py").read_text(encoding="utf-8")
    # 不允许 import os/sys/subprocess/socket/requests/pathlib（门控纯函数无 IO）。
    forbidden = re.compile(
        r"^\s*(?:from|import)\s+(os|sys|subprocess|socket|requests|pathlib|urllib|http)\b",
        re.M,
    )
    assert forbidden.search(src) is None
    assert "open(" not in src
    assert "调研工具" not in src
