#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ultra 路径批次定向化与原文库写入离线测试。"""
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for path in (str(ROOT), str(RESEARCH_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import engine as desktop_engine  # noqa: E402
from config import SearchResult  # noqa: E402


def test_engine_local_batch_port_applies_batch_filter():
    calls = []

    class FakeSearcher:
        def execute_search_batches(self, batches, max_iterations=1):
            calls.append((batches, max_iterations))
            return []

    port = desktop_engine._EngineLocalBatchPort(
        FakeSearcher(),
        enable_batch_search=True,
        batch_filter=lambda batches: [{"queries": ["剩余查询"]}],
    )
    import asyncio
    asyncio.run(port.run([{"queries": ["已被GPTR覆盖"]}], 2, {"substudy_id": "ss1"}))

    assert calls and calls[0][0][0]["queries"] == ["剩余查询"]
    assert calls[0][1] == 2


def test_targeted_batches_uses_gptr_report_text_and_port_provider():
    bot = object.__new__(desktop_engine.FusionResearchBot)
    bot.cfg = {"batch_search_targeted": True}
    bot.all_materials = []
    batches = [
        {"queries": ["无糖茶 市场规模 2025", "固态电池 产能 2025"]},
        {"queries": ["无糖茶 竞争格局"]},
    ]
    targeted = bot._targeted_batches(
        batches, gptr_text="无糖茶 市场规模 竞争格局 研究")
    assert targeted and targeted[0]["queries"] == ["固态电池 产能 2025"]
    assert len(targeted) == 1

    calls = []

    class FakeSearcher:
        def execute_search_batches(self, batches, max_iterations=1):
            calls.append(batches)
            return []

    port = desktop_engine._EngineLocalBatchPort(
        FakeSearcher(),
        enable_batch_search=True,
        batch_filter=bot._targeted_batches,
        gptr_text_provider=lambda: "无糖茶 市场规模 竞争格局 研究",
    )
    import asyncio
    asyncio.run(port.run(batches, 1, {}))
    assert calls and calls[0][0]["queries"] == ["固态电池 产能 2025"]


def test_deep_scrape_and_store_writes_original_library(tmp_path, monkeypatch):
    bot = object.__new__(desktop_engine.FusionResearchBot)
    bot.cfg = {
        "output_dir": str(tmp_path),
        "task_id": "task_ultra",
        "enable_deep_scrape": True,
        "original_library_enabled": True,
        "original_library_ttl_days": 3,
        "deep_scrape_selection_strategy": "need_full_gptr",
    }
    bot.searcher = SimpleNamespace()
    bot._fetched_urls = set()
    materials = [SearchResult(
        title="无糖茶品牌竞争格局",
        url="https://example.com/a",
        content="无糖茶品牌竞争摘要",
        source="deepseek",
    )]
    # 通过主题守卫：正文与标题主题一致
    long_text = "无糖茶品牌竞争格局与渠道数据。" * 80

    def fake_deep_scrape_results(results, cfg, **kwargs):
        results[0]["full_content"] = long_text
        return results

    monkeypatch.setattr("deep_scraper.deep_scrape_results", fake_deep_scrape_results)

    updated = bot._deep_scrape_and_store(materials)

    assert updated == 1
    assert materials[0].content == long_text[:8000]
    from shared.search.original_library import OriginalLibrary
    lib = OriginalLibrary(str(tmp_path / "original_library.db"), "task_ultra")
    rows = lib.search("无糖茶品牌竞争格局")
    assert rows and rows[0]["url"] == "https://example.com/a"
