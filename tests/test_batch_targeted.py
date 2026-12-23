#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批次搜索定向化：只补 GPTR 未覆盖的查询。"""
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for path in (str(ROOT), str(RESEARCH_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

from engine import FusionResearchBot  # noqa: E402


def _bot(materials, cfg=None):
    bot = object.__new__(FusionResearchBot)
    bot.cfg = cfg or {}
    bot.all_materials = list(materials)
    return bot


def test_targeted_batches_skips_queries_covered_by_gptr_and_keeps_uncovered():
    gptr = SimpleNamespace(
        source="gptr", title="无糖茶 市场规模 竞争格局",
        content="无糖茶市场规模与品牌竞争格局数据。",
    )
    batches = [
        {"queries": ["无糖茶 市场规模 2025", "固态电池 产能 2025"]},
        {"queries": ["无糖茶 品牌 竞争格局"]},
    ]
    bot = _bot([gptr], {"batch_search_targeted": True})

    targeted = bot._targeted_batches(batches)

    assert len(targeted) == 1
    assert targeted[0]["queries"] == ["固态电池 产能 2025"]


def test_targeted_batches_keeps_first_batch_when_all_covered():
    gptr = SimpleNamespace(source="gptr", title="无糖茶 品牌 竞争格局", content="无糖茶品牌竞争格局")
    batches = [{"queries": ["无糖茶 品牌 竞争格局"]}]
    bot = _bot([gptr], {"batch_search_targeted": True})

    targeted = bot._targeted_batches(batches)

    assert targeted and targeted[0]["queries"] == ["无糖茶 品牌 竞争格局"]


def test_targeted_batches_no_gptr_or_switch_off_returns_original():
    batches = [{"queries": ["无糖茶 品牌 竞争格局"]}]
    bot_no_gptr = _bot([], {"batch_search_targeted": True})
    assert bot_no_gptr._targeted_batches(batches) is batches

    bot_off = _bot(
        [SimpleNamespace(source="gptr", title="无糖茶", content="无糖茶")],
        {"batch_search_targeted": False},
    )
    assert bot_off._targeted_batches(batches) is batches
