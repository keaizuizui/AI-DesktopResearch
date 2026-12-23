#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自建原文库：3 天 TTL、默认任务内隔离、跨任务显式读取。"""
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (str(ROOT),):
    if path not in sys.path:
        sys.path.insert(0, path)

from shared.search.original_library import OriginalLibrary  # noqa: E402


def test_original_library_save_search_and_task_isolation(tmp_path):
    db = str(tmp_path / "original_library.db")
    task1 = OriginalLibrary(db, "task1", ttl_days=3)
    task2 = OriginalLibrary(db, "task2", ttl_days=3)

    assert task1.save_document(
        "https://example.com/a", "无糖茶品牌竞争", "无糖茶品牌竞争格局与渠道数据。")
    assert task2.save_document(
        "https://example.com/b", "其他任务", "无糖茶其他任务原文。")

    rows = task1.search("无糖茶", limit=10)
    assert rows and all(r["task_id"] == "task1" for r in rows)
    assert any("品牌竞争" in r["content"] for r in rows)

    cross = task1.search("无糖茶", limit=10, allow_cross_task=True)
    assert any(r["task_id"] == "task2" for r in cross)


def test_original_library_ttl_excludes_expired_even_cross_task(tmp_path):
    db = str(tmp_path / "original_library.db")
    lib = OriginalLibrary(db, "task1", ttl_days=3)
    lib.save_document(
        "https://example.com/old", "过期原文", "无糖茶过期原文。",
        fetched_at=datetime.now() - timedelta(days=4),
    )
    lib.save_document(
        "https://example.com/new", "新原文", "无糖茶新原文。",
    )

    rows = lib.search("无糖茶", limit=10, allow_cross_task=True)
    assert rows
    assert all("过期" not in r["title"] for r in rows)
    assert any("新原文" in r["title"] for r in rows)
