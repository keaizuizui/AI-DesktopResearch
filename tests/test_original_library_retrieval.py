#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""原文库检索接入：章节检索返回原文片段，默认任务内隔离。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for path in (str(ROOT), str(RESEARCH_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import engine as desktop_engine  # noqa: E402
from shared.search.original_library import OriginalLibrary  # noqa: E402


def _make_bot(tmp_path, task_id):
    bot = object.__new__(desktop_engine.FusionResearchBot)
    bot.cfg = {
        "output_dir": str(tmp_path),
        "task_id": task_id,
        "original_library_enabled": True,
        "original_library_ttl_days": 3,
        "original_library_retrieval_enabled": True,
        "original_library_retrieval_top_k": 2,
    }
    bot.refined_task = "分析无糖茶品牌竞争格局"
    bot.topic_keywords = ["无糖茶", "品牌竞争"]
    return bot


def test_original_library_materials_returns_chunks_for_current_task(tmp_path):
    lib = OriginalLibrary(str(tmp_path / "original_library.db"), "task_a")
    lib.save_document(
        "https://example.com/a", "无糖茶品牌竞争格局",
        "无糖茶品牌竞争格局与渠道数据，东方树叶领先。" * 40)
    bot = _make_bot(tmp_path, "task_a")

    materials = bot._original_library_materials("无糖茶品牌竞争格局")

    assert materials
    assert materials[0].source == "original_library"
    assert "无糖茶品牌竞争格局" in materials[0].content
    assert materials[0].url.startswith("https://example.com/a#lib-")


def test_original_library_materials_isolated_between_tasks(tmp_path):
    lib = OriginalLibrary(str(tmp_path / "original_library.db"), "task_other")
    lib.save_document(
        "https://example.com/other", "无糖茶品牌竞争格局",
        "无糖茶品牌竞争格局其他任务内容。" * 40)
    bot = _make_bot(tmp_path, "task_current")

    assert bot._original_library_materials("无糖茶品牌竞争格局") == []
