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


def _chapter(index, repeat=24):
    return (
        f"### 第{index}章\n\n"
        + f"2025 年第{index}市场营收为{100 + index}亿元[1]，头部企业保持领先。" * repeat
    )


def _candidate(index, repeat=24):
    return (
        f"### 第{index}章\n\n"
        + f"据公开资料，2025 年第{index}市场营收为{100 + index}亿元[1]，头部企业保持领先。" * repeat
    )


def _make_agent_call(sleep_seconds=0.0, fail_index=None, retry_length_index=None):
    lock = threading.Lock()
    state = {"active": 0, "max_active": 0}
    calls = []
    retried = set()

    def agent_call(role, messages, **kwargs):
        idx = kwargs["chapter_index"]
        with lock:
            calls.append(idx)
            state["active"] += 1
            state["max_active"] = max(state["max_active"], state["active"])
        try:
            if sleep_seconds:
                time.sleep(sleep_seconds)
            if idx == fail_index:
                raise RuntimeError("editor boom")
            if idx == retry_length_index and idx not in retried:
                retried.add(idx)
                kwargs["response_meta"]["finish_reason"] = "length"
                return f"### 第{idx}章\n\n被截断的统稿"
            kwargs["response_meta"]["finish_reason"] = "stop"
            return _candidate(idx)
        finally:
            with lock:
                state["active"] -= 1

    return agent_call, calls, state


def test_editorial_review_chapters_runs_concurrently_and_matches_serial():
    chapters = [_chapter(index) for index in (1, 2, 3)]

    serial_call, serial_calls, serial_state = _make_agent_call(retry_length_index=2)
    serial_bot = _bot({"editor_chapter_workers": 1})
    serial_bot._agent_call = serial_call
    serial_out = serial_bot._editorial_review_chapters(chapters)

    concurrent_call, concurrent_calls, concurrent_state = _make_agent_call(
        sleep_seconds=0.03, retry_length_index=2)
    concurrent_bot = _bot({"editor_chapter_workers": 2})
    concurrent_bot._agent_call = concurrent_call
    concurrent_out = concurrent_bot._editorial_review_chapters(chapters)

    assert serial_state["max_active"] == 1
    assert concurrent_state["max_active"] >= 2
    assert sorted(serial_calls) == [1, 2, 2, 3]
    assert sorted(concurrent_calls) == [1, 2, 2, 3]
    assert concurrent_out == serial_out == [_candidate(index) for index in (1, 2, 3)]
    assert concurrent_bot._editorial_chapter_snapshots == serial_bot._editorial_chapter_snapshots
    assert concurrent_bot._editorial_citation_audit == serial_bot._editorial_citation_audit
    records = concurrent_bot._editorial_citation_audit["chapters"]
    assert [record["chapter_index"] for record in records] == [1, 2, 3]
    assert [record["reason"] for record in records] == ["accepted"] * 3
    assert records[1]["finish_reason"] == "stop"


def test_editorial_review_chapters_serial_when_workers_one():
    chapters = [_chapter(1), _chapter(2)]
    agent_call, calls, state = _make_agent_call(sleep_seconds=0.01)
    bot = _bot({"editor_chapter_workers": 1})
    bot._agent_call = agent_call

    out = bot._editorial_review_chapters(chapters)

    assert state["max_active"] == 1
    assert calls == [1, 2]
    assert out == [_candidate(1), _candidate(2)]


def test_editorial_review_chapters_error_and_skip_preserve_originals():
    good = _chapter(1)
    broken = "### 第2章\n\n" + "2025 年渠道库存为 30 亿元[1]，企业持续优化供应链。" * 20
    ai_chapter = "### 第3章\n\n【AI训练知识】2025 年市场规模为 100 亿元。[1]"
    long_chapter = "### 第4章\n\n" + "公开数据[1]。" * 2600
    agent_call, calls, _state = _make_agent_call(sleep_seconds=0.02, fail_index=2)
    bot = _bot({"editor_chapter_workers": 3})
    bot._agent_call = agent_call

    out = bot._editorial_review_chapters([good, broken, ai_chapter, long_chapter])

    assert out == [_candidate(1), broken, ai_chapter, long_chapter]
    assert sorted(calls) == [1, 2]
    assert 3 not in calls and 4 not in calls
    records = bot._editorial_citation_audit["chapters"]
    assert [record["reason"] for record in records] == [
        "accepted", "agent_error", "ai_skipped", "too_long_skipped",
    ]
    assert [record["rolled_back"] for record in records] == [False, True, False, False]
    snapshots = bot._editorial_chapter_snapshots
    assert [item["original"] for item in snapshots] == [
        good, broken, ai_chapter, long_chapter,
    ]
    assert [item["candidate"] for item in snapshots] == [_candidate(1), None, None, None]
