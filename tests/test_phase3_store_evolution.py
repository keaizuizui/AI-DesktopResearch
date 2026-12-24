#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 3 Step 6：LayerStore 存储演进 S3 测试（计划 §3.7 / Step6 action）。

覆盖：
1. write_plan/write_layer 原子 JSON（无 .tmp 残留、往返、替换失败不半写）；
2. append_event 缓冲→flush，JSONL 每行合法且含 call_id；
3. 25 条计数 flush 与假时钟 2.0s 时间 flush（不真实 sleep）；
4. 按行数/字节轮转 .partN.jsonl，仅保留最近 5 片并登记 prune；
5. 合并器：多 JSONL + 旧 search_calls.json seed，call_id 去重、ts 排序，
   产出 Phase2 兼容六键信封，layer_runs/batch_mapping/ultra_plan_id 仅加法；
6. 坏行隔离：行号 + 脱敏哈希入报告，坏行原文（含密钥）不回显，好行不丢；
7. resume：completed 跳过；skip_completed/rerun_failed/fresh 决策；
8. 多线程 append 加锁不丢行；
9. 崩溃窗口：未 flush 内存事件允许丢、flush 后持久、layer JSON 原子不半写；
10. root 子目录方案 + ../ 穿越拒绝；单写者文件锁协议（不启动多进程）。

全程 tmp_path 离线；另含一个基于合成夹具的旧版 search_calls.v1 seed 只读合并测试，
不依赖本机绝对路径或外部实验产物。
"""

import hashlib
import json
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.observability.search_trace import SearchCallTracer  # noqa: E402
from shared.orchestration.store import (  # noqa: E402
    STRATEGY_FRESH,
    STRATEGY_RERUN_FAILED,
    STRATEGY_SKIP_COMPLETED,
    JsonlLayerStore,
    WriterLockHeld,
)


class FakeClock:
    """可控单调时钟：测试时间 flush 不 sleep 真实 2s。"""

    def __init__(self, start=1000.0):
        self.t = float(start)

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += float(seconds)


def _record(call_id, ts, query="离线查询", **extra):
    row = {
        "call_id": call_id,
        "schema_version": "search_call.v1",
        "ts_started": ts,
        "ts_ended": ts,
        "task_id": "demo-task",
        "plan_id": "plan_main",
        "substudy_id": "ss_main_01",
        "batch_id": "pb_0001",
        "query": query,
        "outcome": "success",
    }
    row.update(extra)
    return row


def _read_jsonl(path):
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


# ---- 1：原子 JSON 写 --------------------------------------------------------

def test_write_plan_atomic_roundtrip_and_no_tmp_residue(tmp_path):
    store = JsonlLayerStore(tmp_path / "store")
    plan = {"plan_id": "ud_1", "schema_version": "ultra_depth_plan.v1", "layers": []}

    path = store.write_plan(plan)

    assert path == tmp_path / "store" / "ultra_depth_plan.json"
    assert json.loads(path.read_text(encoding="utf-8")) == plan
    leftovers = list((tmp_path / "store").rglob("*.tmp"))
    assert leftovers == []


def test_write_layer_atomic_json_roundtrip_and_resume_index(tmp_path):
    store = JsonlLayerStore(tmp_path / "store")
    layer = {
        "layer_run_id": "lr_macro_0001", "layer": "macro",
        "substudy_id": "ss_main_01", "status": "completed",
    }

    path = store.write_layer(layer)

    assert path.parent == tmp_path / "store" / "layer_runs"
    assert path.name == "lr_lr_macro_0001.json"
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "completed"
    state = store.load_resume_state()
    assert state["version"] == "layer_resume.v1"
    assert state["layers"]["lr_macro_0001"]["status"] == "completed"
    assert state["layers"]["lr_macro_0001"]["layer"] == "macro"
    assert list((tmp_path / "store").rglob("*.tmp")) == []


def test_atomic_replace_failure_keeps_existing_target_and_cleans_tmp(tmp_path, monkeypatch):
    import shared.orchestration.store as store_module

    store = JsonlLayerStore(tmp_path / "store")
    target = store.write_plan({"plan_id": "ud_old", "v": 1})
    original_bytes = target.read_bytes()

    def _boom(src, dst, *a, **k):
        raise OSError("simulated replace crash")

    monkeypatch.setattr(store_module.os, "replace", _boom)
    with pytest.raises(OSError):
        store.write_plan({"plan_id": "ud_new", "v": 2})

    # 既有目标文件内容未被半写破坏；临时文件已清理。
    assert target.read_bytes() == original_bytes
    assert list((tmp_path / "store").rglob("*.tmp")) == []


# ---- 2/3：缓冲与 flush 策略 --------------------------------------------------

def test_append_event_flush_produces_valid_jsonl_with_call_id(tmp_path):
    store = JsonlLayerStore(tmp_path / "store", flush_every=100)
    store.append_event("ss_main_01", {"query": "无 call_id 的事件"})
    store.flush()

    active = tmp_path / "store" / "layer_runs" / "events.jsonl"
    rows = _read_jsonl(active)
    assert len(rows) == 1
    assert rows[0]["call_id"].startswith("evt_")
    assert rows[0]["substudy_id"] == "ss_main_01"  # 入参外键加法注入


def test_flush_every_25_count_threshold(tmp_path):
    clock = FakeClock()  # 冻结时钟，排除时间策略干扰
    store = JsonlLayerStore(tmp_path / "store", clock=clock, flush_every=25)
    active = tmp_path / "store" / "layer_runs" / "events.jsonl"

    for i in range(24):
        store.append_event("ss_main_01", _record(f"sc_c_{i:02d}", f"2026-12-18T10:{i:02d}:00"))
    assert not active.exists()  # 未达 25 条，仍缓冲

    store.append_event("ss_main_01", _record("sc_c_24", "2026-12-18T10:24:00"))
    assert active.exists()
    assert len(_read_jsonl(active)) == 25


def test_time_based_flush_uses_injected_clock_without_real_sleep(tmp_path):
    clock = FakeClock()
    store = JsonlLayerStore(tmp_path / "store", clock=clock,
                           flush_every=10_000, flush_interval=2.0)
    active = tmp_path / "store" / "layer_runs" / "events.jsonl"

    store.append_event("ss_main_01", _record("sc_t_0", "2026-12-18T10:00:00"))
    assert not active.exists()  # 计数/时间均未到

    clock.advance(2.5)  # 注入时钟越过 2.0s，不真实 sleep
    store.append_event("ss_main_01", _record("sc_t_1", "2026-12-18T10:00:03"))
    assert active.exists()
    assert len(_read_jsonl(active)) == 2


# ---- 4：轮转与保留 ----------------------------------------------------------

def test_rotation_by_lines_creates_parts_and_retains_only_five(tmp_path):
    store = JsonlLayerStore(tmp_path / "store", flush_every=1,
                           max_lines=50, retain_parts=5)
    for i in range(330):
        store.append_event("ss_main_01",
                           _record(f"sc_r_{i:03d}", f"2026-12-18T11:{i // 60:02d}:{i % 60:02d}"))
    store.flush()

    lr_dir = tmp_path / "store" / "layer_runs"
    parts = sorted(lr_dir.glob("events.part*.jsonl"),
                   key=lambda p: int(p.name.split("part")[1].split(".")[0]))
    # 330 行 / 50 => part1..part6 产生，prune 后仅保留最近 part2..part6 共 5 片。
    assert [p.name for p in parts] == [
        f"events.part{n}.jsonl" for n in range(2, 7)]
    assert not (lr_dir / "events.part1.jsonl").exists()
    assert (lr_dir / "events.jsonl").exists()

    total_lines = sum(len(_read_jsonl(p)) for p in parts)
    total_lines += len(_read_jsonl(lr_dir / "events.jsonl"))
    # retain_parts=5 策略显式删除最旧 part1（50 行）：磁盘保留 2..6 共 250 行
    # + active 30 行 = 280；被删的 50 行在轮转报告的 rotate 事件中可对账。
    assert total_lines == 280

    prune_events = [e for e in store.rotation_events if e["action"] == "prune"]
    assert any(e["part"] == "events.part1.jsonl" for e in prune_events)
    rotate_events = [e for e in store.rotation_events if e["action"] == "rotate"]
    assert len(rotate_events) == 6
    # 6 次轮转各完整封存 50 行 = 300，加 active 30 = 写入总量 330（轮转本身不丢行）。
    assert sum(e["lines"] for e in rotate_events) + len(
        _read_jsonl(lr_dir / "events.jsonl")) == 330


def test_rotation_by_bytes_threshold_creates_part(tmp_path):
    store = JsonlLayerStore(tmp_path / "store", flush_every=1,
                           max_bytes=2000, max_lines=10**9, retain_parts=5)
    # ASCII 填充使每行约 500+ 字节，4 行即越过 2000 字节阈值。
    for i in range(6):
        store.append_event("ss_main_01",
                           _record(f"sc_b_{i}", f"2026-12-18T12:00:0{i}",
                                   query="x" * 500))
    store.flush()
    parts = list((tmp_path / "store" / "layer_runs").glob("events.part*.jsonl"))
    assert len(parts) >= 1
    assert all(p.stat().st_size > 0 for p in parts)


# ---- 5：合并器 --------------------------------------------------------------

def test_merger_dedup_sort_compatible_envelope_and_additive_keys(tmp_path):
    store = JsonlLayerStore(tmp_path / "store", task_id="demo-task", plan_id="plan_main")
    lr_dir = tmp_path / "store" / "layer_runs"
    lr_dir.mkdir(parents=True, exist_ok=True)

    # 两个历史分片（旧→新），sc_dup 在 part1/part2 重复。
    (lr_dir / "events.part1.jsonl").write_text("\n".join([
        json.dumps(_record("sc_dup", "2026-12-18T09:00:00", "重复旧拷贝")),
        json.dumps(_record("sc_a", "2026-12-18T10:00:00", "甲")),
    ]) + "\n", encoding="utf-8")
    (lr_dir / "events.part2.jsonl").write_text("\n".join([
        json.dumps(_record("sc_b", "2026-12-18T11:00:00", "乙")),
        json.dumps(_record("sc_dup", "2026-12-18T09:30:00", "重复新拷贝")),
    ]) + "\n", encoding="utf-8")

    # 旧版 search_calls.v1 seed 信封：sc_seed + 又一次 sc_dup。
    seed = tmp_path / "old_search_calls.json"
    seed.write_text(json.dumps({
        "schema": "search_calls.v1",
        "task_id": "demo-task",
        "plan_id": "plan_main",
        "generated_at": "2026-12-18T08:30:00",
        "record_count": 2,
        "records": [
            _record("sc_seed", "2026-12-18T08:00:00", "种子"),
            _record("sc_dup", "2026-12-18T09:00:00", "重复旧拷贝"),
        ],
    }, ensure_ascii=False), encoding="utf-8")

    outcome = store.merge_search_calls(
        [seed],
        ultra_plan_id="ud_1",
        layer_runs=[{"layer_run_id": "lr_macro_0001", "status": "completed"}],
        batch_mapping=[{"legacy_index": 0, "batch_id": "pb_0001"}],
    )
    env = outcome.envelope

    # Phase2 兼容六键必须原样存在。
    assert env["schema"] == "search_calls.v1"
    for key in ("schema", "plan_id", "task_id", "generated_at",
                "record_count", "records"):
        assert key in env
    # 加法键仅在显式提供时出现。
    assert env["ultra_plan_id"] == "ud_1"
    assert env["layer_runs"][0]["status"] == "completed"
    assert env["batch_mapping"][0]["batch_id"] == "pb_0001"

    assert env["record_count"] == len(env["records"]) == 4
    ids_in_ts_order = [r["call_id"] for r in env["records"]]
    # 按 ts 升序：seed(08:00) → sc_dup 首次出现(09:00) → sc_a(10:00) → sc_b(11:00)。
    assert ids_in_ts_order == ["sc_seed", "sc_dup", "sc_a", "sc_b"]
    assert len(set(ids_in_ts_order)) == 4
    assert outcome.report.bad_line_count == 0
    assert outcome.report.record_count == 4


def test_merger_without_optional_keys_has_exactly_phase2_six_keys(tmp_path):
    store = JsonlLayerStore(tmp_path / "store", task_id="t", plan_id="p")
    store.append_event("ss_main_01", _record("sc_only", "2026-12-18T10:00:00"))
    store.flush()
    env = store.merge_search_calls().envelope
    assert set(env.keys()) == {
        "schema", "task_id", "plan_id", "generated_at", "record_count", "records"}


def test_merger_bad_lines_isolated_with_hashed_report_and_no_secret_echo(tmp_path):
    store = JsonlLayerStore(tmp_path / "store")
    lr_dir = tmp_path / "store" / "layer_runs"
    lr_dir.mkdir(parents=True, exist_ok=True)
    secret_line = 'this is not json sk-ABCDEFGHIJKLMNOPQRSTUVWXYZ123456'
    (lr_dir / "events.jsonl").write_text("\n".join([
        json.dumps(_record("sc_good_1", "2026-12-18T10:00:00", "好行一")),
        '{"call_id": "sc_truncated", "query": "被截断的 JSON',  # 截断行
        secret_line,                                            # 非 JSON + 密钥
        json.dumps(_record("sc_good_2", "2026-12-18T10:01:00", "好行二")),
    ]) + "\n", encoding="utf-8")

    outcome = store.merge_search_calls()

    assert outcome.envelope["record_count"] == 2
    assert [r["call_id"] for r in outcome.envelope["records"]] == [
        "sc_good_1", "sc_good_2"]
    report = outcome.report
    assert report.bad_line_count == 2
    assert [b["line_number"] for b in report.bad_lines] == [2, 3]
    for bad in report.bad_lines:
        assert len(bad["line_sha256_12"]) == 12
        assert bad["error_type"]
    # 报告 JSON 与合并信封都不得回显坏行原文/密钥明文。
    report_text = json.dumps(report.to_dict(), ensure_ascii=False)
    envelope_text = json.dumps(outcome.envelope, ensure_ascii=False)
    assert "sk-ABCDEFGHIJKLMNOPQRSTUVWXYZ123456" not in report_text
    assert "sk-ABCDEFGHIJKLMNOPQRSTUVWXYZ123456" not in envelope_text
    assert secret_line not in report_text
    # 哈希确实是坏行原文的 sha256 前 12 位（可核验但不可逆）。
    expected_hash = hashlib.sha256(secret_line.encode("utf-8")).hexdigest()[:12]
    assert report.bad_lines[1]["line_sha256_12"] == expected_hash


def test_merged_envelope_is_consumable_by_phase2_tracer(tmp_path):
    store = JsonlLayerStore(tmp_path / "store", task_id="demo-task", plan_id="plan_main")
    seed = tmp_path / "seed.json"
    seed.write_text(json.dumps({
        "schema": "search_calls.v1", "task_id": "demo-task", "plan_id": "plan_main",
        "record_count": 1,
        "records": [_record("sc_seed", "2026-12-18T08:00:00")],
    }), encoding="utf-8")
    store.append_event("ss_main_01", _record("sc_new", "2026-12-18T09:00:00"))
    store.flush()

    envelope = store.merge_search_calls([seed]).envelope
    fresh_tracer = SearchCallTracer()
    added = fresh_tracer.seed_from_dict(envelope)  # Phase2 既有消费入口
    assert added == 2
    out = fresh_tracer.to_dict()
    assert out["schema"] == "search_calls.v1"
    assert {r.call_id for r in fresh_tracer.records()} == {"sc_seed", "sc_new"}


# ---- 7：resume --------------------------------------------------------------

def test_resume_completed_layer_skipped_under_skip_completed(tmp_path):
    root = tmp_path / "store"
    store = JsonlLayerStore(root)
    store.write_layer({"layer_run_id": "lr_macro_1", "status": "completed",
                       "layer": "macro", "substudy_id": "ss_main_01"})
    store.write_layer({"layer_run_id": "lr_meso_1", "status": "failed",
                       "layer": "meso", "substudy_id": "ss_main_01"})

    # 重新打开 store（模拟跨对象/进程恢复），状态从 resume_state.json 读回。
    reopened = JsonlLayerStore(root)
    state = reopened.load_resume_state()
    assert state["layers"]["lr_macro_1"]["status"] == "completed"

    decisions = reopened.resume_decisions(
        ["lr_macro_1", "lr_meso_1", "lr_micro_1"], STRATEGY_SKIP_COMPLETED)
    assert decisions["lr_macro_1"] == "skip"
    assert decisions["lr_meso_1"] == "rerun"       # failed 必须重跑
    assert decisions["lr_micro_1"] == "rerun"      # 无状态=未完成，重跑
    assert reopened.should_skip("lr_macro_1", STRATEGY_SKIP_COMPLETED) is True
    assert reopened.should_skip("lr_meso_1", STRATEGY_SKIP_COMPLETED) is False


def test_resume_rerun_failed_and_fresh_semantics(tmp_path):
    store = JsonlLayerStore(tmp_path / "store")
    store.write_layer({"layer_run_id": "lr_done", "status": "completed"})
    store.write_layer({"layer_run_id": "lr_bad", "status": "failed"})

    # rerun_failed：completed 仍受 G3-SPEND 保护跳过；failed 重跑。
    decisions_rf = store.resume_decisions(
        ["lr_done", "lr_bad"], STRATEGY_RERUN_FAILED)
    assert decisions_rf == {"lr_done": "skip", "lr_bad": "rerun"}

    # fresh：忽略层状态，全部重跑（trace 侧仍由 call_id 去重，由合并器保证）。
    decisions_fresh = store.resume_decisions(
        ["lr_done", "lr_bad"], STRATEGY_FRESH)
    assert decisions_fresh == {"lr_done": "rerun", "lr_bad": "rerun"}


# ---- 8：并发 ----------------------------------------------------------------

def test_concurrent_appends_with_lock_no_lost_lines(tmp_path):
    store = JsonlLayerStore(tmp_path / "store", flush_every=1, max_lines=10**9)
    thread_count, per_thread = 8, 50

    def worker(t):
        for i in range(per_thread):
            store.append_event("ss_main_01",
                               _record(f"sc_t{t}_{i}", f"2026-12-18T13:{t:02d}:{i % 60:02d}"))

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(thread_count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    store.flush()

    rows = _read_jsonl(tmp_path / "store" / "layer_runs" / "events.jsonl")
    assert len(rows) == thread_count * per_thread
    ids = [r["call_id"] for r in rows]
    assert len(set(ids)) == len(ids)  # 无重复/丢失


# ---- 9：崩溃窗口 ------------------------------------------------------------

def test_crash_window_unflushed_events_discarded_flushed_durable(tmp_path):
    root = tmp_path / "store"
    clock = FakeClock()

    # 「崩溃」：store1 仅缓冲未 flush 即被丢弃。
    store1 = JsonlLayerStore(root, clock=clock, flush_every=1000)
    store1.append_event("ss_main_01", _record("sc_mem_only", "2026-12-18T10:00:00"))
    del store1

    reopened = JsonlLayerStore(root)
    assert reopened.merge_search_calls().envelope["record_count"] == 0

    # flush 后的事件在新对象中不丢。
    writer = JsonlLayerStore(root, flush_every=1)
    writer.append_event("ss_main_01", _record("sc_durable", "2026-12-18T10:05:00"))
    del writer

    reader = JsonlLayerStore(root)
    env = reader.merge_search_calls().envelope
    assert env["record_count"] == 1
    assert env["records"][0]["call_id"] == "sc_durable"


# ---- 10：目录穿越 + 单写者协议 ----------------------------------------------

def test_path_traversal_rejected(tmp_path):
    store = JsonlLayerStore(tmp_path / "store")
    with pytest.raises(ValueError):
        store.resolve_path("../escape.json")
    with pytest.raises(ValueError):
        store.resolve_path("layer_runs/../../escape.json")
    with pytest.raises(ValueError):
        store.resolve_path(str(tmp_path / "outside.json"))  # 绝对路径

    with pytest.raises(ValueError):
        store.write_layer({"layer_run_id": "../../evil", "status": "completed"})

    assert not (tmp_path / "escape.json").exists()
    assert not (tmp_path.parent / "escape.json").exists()
    assert list((tmp_path / "store").rglob("evil*")) == []


def test_single_writer_lock_protocol_second_claim_rejected(tmp_path):
    store = JsonlLayerStore(tmp_path / "store")
    lock = store.acquire_writer_lock()
    try:
        assert lock.path.exists()
        with pytest.raises(WriterLockHeld):
            store.acquire_writer_lock()
    finally:
        lock.release()
    assert not lock.path.exists()

    # 释放后可重新获取（不启动多进程，仅验证单写者协议原语）。
    lock2 = store.acquire_writer_lock()
    lock2.release()


# ---- 附：旧版 P2EVD search_calls.v1 seed 只读合并（自包含合成夹具） --------

def test_legacy_p2evd_search_calls_seed_readonly_merge(tmp_path):
    seed = tmp_path / "search_calls.json"
    seed.write_text(json.dumps({
        "schema": "search_calls.v1",
        "task_id": "demo-task",
        "plan_id": "plan-demo-0001",
        "generated_at": "2026-12-18T08:30:00",
        "record_count": 3,
        "records": [
            _record("sc_seed_1", "2026-12-18T08:00:00", "旧版记录甲", batch_id=""),
            _record("sc_seed_2", "2026-12-18T08:01:00", "旧版记录乙", batch_id=""),
            _record("sc_seed_3", "2026-12-18T08:02:00", "旧版记录丙", batch_id=""),
        ],
    }, ensure_ascii=False), encoding="utf-8")
    seed_bytes_before = seed.read_bytes()  # 只读证据：前后字节必须不变

    store = JsonlLayerStore(tmp_path / "store",
                            task_id="demo-task", plan_id="plan-demo-0001")
    outcome = store.merge_search_calls([seed])
    env = outcome.envelope

    assert env["schema"] == "search_calls.v1"
    assert env["record_count"] == 3
    ids = [r["call_id"] for r in env["records"]]
    assert len(ids) == len(set(ids)) == 3
    # 旧版记录的空 batch_id 不得被合并器伪造填充。
    assert all(r.get("batch_id", "") == "" for r in env["records"])
    # 源文件全程只读。
    assert seed.read_bytes() == seed_bytes_before
