# -*- coding: utf-8 -*-
"""C7：分片统稿并发执行（保序、worker 上限、错误定位）。"""
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "调研工具"
for _p in (ROOT, TOOL):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from engine import FusionResearchBot  # noqa: E402


def _bot(cfg=None):
    bot = object.__new__(FusionResearchBot)
    bot.cfg = dict(cfg or {})
    return bot


def test_editorial_rewrite_chunks_runs_concurrently_and_preserves_order():
    bot = _bot({"editor_chunk_workers": 2})
    lock = threading.Lock()
    state = {"active": 0, "max_active": 0}

    def fake_rewrite(chunk, label, chunk_index=0):
        with lock:
            state["active"] += 1
            state["max_active"] = max(state["max_active"], state["active"])
        time.sleep(0.05)
        with lock:
            state["active"] -= 1
        return f"edited-{chunk_index}", "ok"

    bot._editor_rewrite_text = fake_rewrite

    results = bot._editorial_rewrite_chunks(["a", "b", "c"])

    assert results == [
        ("edited-1", "ok"),
        ("edited-2", "ok"),
        ("edited-3", "ok"),
    ]
    assert state["max_active"] == 2


def test_editorial_rewrite_chunks_serial_when_workers_one():
    bot = _bot({"editor_chunk_workers": 1})
    order = []
    active = {"n": 0, "max": 0}
    lock = threading.Lock()

    def fake_rewrite(chunk, label, chunk_index=0):
        with lock:
            active["n"] += 1
            active["max"] = max(active["max"], active["n"])
        order.append(chunk_index)
        time.sleep(0.01)
        with lock:
            active["n"] -= 1
        return chunk, "ok"

    bot._editor_rewrite_text = fake_rewrite

    results = bot._editorial_rewrite_chunks(["x", "y"])

    assert results == [("x", "ok"), ("y", "ok")]
    assert order == [1, 2]
    assert active["max"] == 1


def test_editorial_rewrite_chunks_error_keeps_chunk_index_and_cause():
    bot = _bot({"editor_chunk_workers": 2})

    def fake_rewrite(chunk, label, chunk_index=0):
        if chunk_index == 2:
            raise ValueError("boom")
        return chunk, "ok"

    bot._editor_rewrite_text = fake_rewrite

    with pytest.raises(RuntimeError, match="第2片统稿失败") as excinfo:
        bot._editorial_rewrite_chunks(["a", "b"])
    assert isinstance(excinfo.value.__cause__, ValueError)
