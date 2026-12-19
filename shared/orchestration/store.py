#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 3 Step 6：三层超深工作流的本地分层存储（S3 演进占位）。

职责（计划 2026-12-18-phase-3 Step6）：
- ``ultra_depth_plan.json`` / ``layer_runs/lr_<id>.json`` 原子写（tmp + os.replace）；
- 层事件 JSONL 缓冲/定量/定时 flush、按行数或字节轮转 ``events.partN.jsonl``
  且仅保留最近 N 片；
- 多 JSONL 分片 + 旧 ``search_calls.json`` seed 合并：复用
  :class:`SearchCallTracer` 的 ``call_id`` 去重规则，按时间排序产出 Phase2
  兼容六键信封（``schema/task_id/plan_id/generated_at/record_count/records``），
  ``ultra_plan_id/layer_runs/batch_mapping`` 仅在显式传入时加法出现；
- 坏行隔离：物理行号 + 异常类型 + 原文 sha256 前 12 位入报告，绝不回显原文；
- resume 决策（fresh / rerun_failed / skip_completed）与目录穿越防护；
- 进程内单写者文件锁原语（``O_CREAT|O_EXCL``，不启动多进程）。

设计约束：纯标准库 + Phase2 既有 ``shared.observability.search_trace``；
不 import 桌面 ``task_state``；所有共享状态在同一把 ``threading.RLock`` 内。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from shared.observability.search_trace import SearchCallTracer, scrub_secret_text

#: resume 决策策略字面量（与计划/测试固定词表一致）。
STRATEGY_FRESH = "fresh"
STRATEGY_RERUN_FAILED = "rerun_failed"
STRATEGY_SKIP_COMPLETED = "skip_completed"
_RESUME_STRATEGIES = (
    STRATEGY_FRESH,
    STRATEGY_RERUN_FAILED,
    STRATEGY_SKIP_COMPLETED,
)

#: resume_state.json 信封版本。
RESUME_STATE_SCHEMA = "layer_resume.v1"

#: Phase2 搜索调用信封 schema（复数）。
SEARCH_CALLS_ENVELOPE_SCHEMA = "search_calls.v1"

#: events.partN.jsonl 分片命名。
_PART_RE = re.compile(r"events\.part(\d+)\.jsonl$")


class WriterLockHeld(RuntimeError):
    """单写者锁已被占用（锁文件已存在或本实例已持锁）。"""


class WriterLock:
    """``store.lock`` 单写者锁句柄；:meth:`release` 幂等。"""

    def __init__(self, path: Path, fd: int, on_release: Callable[["WriterLock"], None]):
        self.path = Path(path)
        self._fd = fd
        self._on_release = on_release
        self._released = False

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        try:
            os.close(self._fd)
        except OSError:
            pass
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass
        self._on_release(self)


class MergeReport:
    """合并器只读报告：坏行隔离计数 + 记录数；``to_dict`` 保证 JSON 安全。"""

    def __init__(self) -> None:
        self.bad_line_count: int = 0
        self.bad_lines: List[Dict[str, Any]] = []
        self.record_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bad_line_count": self.bad_line_count,
            "bad_lines": [dict(item) for item in self.bad_lines],
            "record_count": self.record_count,
        }


class MergeOutcome:
    """合并结果：Phase2 兼容信封 + 隔离报告。"""

    def __init__(self, envelope: Dict[str, Any], report: MergeReport):
        self.envelope = envelope
        self.report = report


class JsonlLayerStore:
    """本地 JSON/JSONL 分层存储（一个 root 对应一个 ultra-depth 任务）。"""

    def __init__(
        self,
        root: Any,
        *,
        clock: Callable[[], float] = None,
        flush_every: int = 25,
        flush_interval: float = 2.0,
        max_bytes: int = 5 * 1024 * 1024,
        max_lines: int = 5000,
        retain_parts: int = 5,
        task_id: str = "",
        plan_id: str = "",
    ) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.layer_dir = self.root / "layer_runs"
        self.layer_dir.mkdir(parents=True, exist_ok=True)

        self._clock = clock if clock is not None else _default_clock
        self.flush_every = int(flush_every)
        self.flush_interval = float(flush_interval)
        self.max_bytes = int(max_bytes)
        self.max_lines = int(max_lines)
        self.retain_parts = int(retain_parts)
        self.task_id = task_id or ""
        self.plan_id = plan_id or ""

        self.plan_path = self.root / "ultra_depth_plan.json"
        self.resume_path = self.layer_dir / "resume_state.json"
        self.events_path = self.layer_dir / "events.jsonl"
        self.lock_path = self.layer_dir / "store.lock"

        self._buffer: List[Dict[str, Any]] = []
        self._lock = threading.RLock()
        self._last_flush = self._clock()
        self._writer_lock: Optional[WriterLock] = None

        #: 轮转/裁剪审计事件（rotate/prune），供测试与运行报告对账。
        self.rotation_events: List[Dict[str, Any]] = []

    # ---- 原子 JSON 写 -------------------------------------------------------

    @staticmethod
    def _atomic_write_bytes(target: Path, data: bytes) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.parent / f"{target.name}.{uuid.uuid4().hex[:8]}.tmp"
        try:
            with open(tmp, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, target)
        except BaseException:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    def _atomic_write_json(self, target: Path, obj: Any) -> None:
        data = json.dumps(obj, ensure_ascii=False, indent=2, default=str).encode("utf-8")
        self._atomic_write_bytes(target, data)

    def write_plan(self, plan: Any) -> Path:
        """原子写 ultra_depth_plan.json；接受 dict 或带 ``to_dict()`` 的对象。"""
        obj = plan.to_dict() if hasattr(plan, "to_dict") and callable(plan.to_dict) else plan
        with self._lock:
            self._atomic_write_json(self.plan_path, obj)
        return self.plan_path

    # ---- 层运行 JSON + resume 索引 -----------------------------------------

    @staticmethod
    def _validate_layer_run_id(run_id: Any) -> str:
        if not isinstance(run_id, str) or not run_id:
            raise ValueError("layer_run_id 必须是非空字符串")
        p = Path(run_id)
        if p.is_absolute() or ".." in p.parts or "/" in run_id or "\\" in run_id or "\x00" in run_id:
            raise ValueError(f"非法 layer_run_id（禁止目录穿越/分隔符）: {run_id!r}")
        return run_id

    def write_layer(self, layer: Dict[str, Any]) -> Path:
        """原子写 ``layer_runs/lr_<layer_run_id>.json`` 并同事务更新 resume 索引。"""
        if not isinstance(layer, dict):
            raise ValueError("layer 必须是 dict")
        run_id = self._validate_layer_run_id(layer.get("layer_run_id"))
        path = self.layer_dir / f"lr_{run_id}.json"
        with self._lock:
            self._atomic_write_json(path, layer)

            state = self.load_resume_state()
            layers = state.setdefault("layers", {})
            entry = dict(layer)
            entry.setdefault("layer_run_id", run_id)
            layers[run_id] = entry
            self._atomic_write_json(self.resume_path, state)
        return path

    def load_resume_state(self) -> Dict[str, Any]:
        """读取 resume 索引；文件缺失/损坏/结构错误一律回落到空状态。"""
        fallback = {"version": RESUME_STATE_SCHEMA, "layers": {}}
        try:
            data = json.loads(self.resume_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return fallback
        if not isinstance(data, dict) or not isinstance(data.get("layers"), dict):
            return fallback
        data.setdefault("version", RESUME_STATE_SCHEMA)
        return data

    # ---- 事件缓冲 / flush / 轮转 -------------------------------------------

    def append_event(self, substudy_id: str, record: Dict[str, Any]) -> None:
        """追加一条层事件；缺 ``call_id`` 生成 ``evt_<uuid>``，缺外键时注入。"""
        if not isinstance(record, dict):
            raise ValueError("event record 必须是 dict")
        with self._lock:
            row = dict(record)
            if "query" in row:
                row["query"] = scrub_secret_text(str(row.get("query") or ""))
            if not row.get("call_id"):
                row["call_id"] = f"evt_{uuid.uuid4().hex}"
            if "substudy_id" not in row:
                row["substudy_id"] = substudy_id
            self._buffer.append(row)

            now = self._clock()
            if (
                len(self._buffer) >= self.flush_every
                or (now - self._last_flush) >= self.flush_interval
            ):
                self._flush_locked()
                self._rotate_locked()

    def flush(self) -> None:
        """把缓冲事件追加写入 events.jsonl，并执行一次轮转检查。"""
        with self._lock:
            self._flush_locked()
            self._rotate_locked()

    def _flush_locked(self) -> None:
        if self._buffer:
            self.layer_dir.mkdir(parents=True, exist_ok=True)
            with open(self.events_path, "a", encoding="utf-8", newline="\n") as fh:
                for row in self._buffer:
                    fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            self._buffer.clear()
        self._last_flush = self._clock()

    def rotate_if_needed(self) -> None:
        with self._lock:
            self._rotate_locked()

    def _existing_parts(self) -> List[Path]:
        parts: List[Path] = []
        try:
            candidates = list(self.layer_dir.glob("events.part*.jsonl"))
        except OSError:
            return []
        for path in candidates:
            match = _PART_RE.match(path.name)
            if match:
                parts.append(path)
        parts.sort(key=lambda p: int(_PART_RE.match(p.name).group(1)))
        return parts

    def _rotate_locked(self) -> None:
        if not self.events_path.exists():
            return
        try:
            size = self.events_path.stat().st_size
            with open(self.events_path, "rb") as fh:
                line_count = sum(1 for _ in fh)
        except OSError:
            return
        if line_count < self.max_lines and size < self.max_bytes:
            return

        parts = self._existing_parts()
        next_number = 1
        if parts:
            next_number = int(_PART_RE.match(parts[-1].name).group(1)) + 1
        part_path = self.layer_dir / f"events.part{next_number}.jsonl"
        os.replace(self.events_path, part_path)
        self.rotation_events.append({
            "action": "rotate",
            "part": part_path.name,
            "lines": line_count,
            "bytes": size,
        })

        # 仅保留序号最大的最近 retain_parts 片，最旧的先删。
        parts = self._existing_parts()
        if self.retain_parts >= 0 and len(parts) > self.retain_parts:
            for old in parts[: len(parts) - self.retain_parts]:
                old_lines = 0
                old_bytes = 0
                try:
                    old_bytes = old.stat().st_size
                    with open(old, "rb") as fh:
                        old_lines = sum(1 for _ in fh)
                    old.unlink()
                except OSError:
                    continue
                self.rotation_events.append({
                    "action": "prune",
                    "part": old.name,
                    "lines": old_lines,
                    "bytes": old_bytes,
                })

    # ---- 合并器 -------------------------------------------------------------

    def _merge_jsonl_sources(self) -> List[Path]:
        """旧→新顺序：events.part1..N.jsonl（序号升序）+ active events.jsonl。"""
        sources = self._existing_parts()
        if self.events_path.exists():
            sources.append(self.events_path)
        return sources

    @staticmethod
    def _accept_raw(bucket: Dict[str, Dict[str, Any]], row: Any) -> None:
        """保留每个 call_id 的首次出现原始行（首次出现顺序即旧→新来源顺序）。"""
        if not isinstance(row, dict):
            return
        call_id = row.get("call_id")
        if isinstance(call_id, str) and call_id and call_id not in bucket:
            clean = dict(row)
            if "query" in clean:
                clean["query"] = scrub_secret_text(str(clean.get("query") or ""))
            bucket[call_id] = clean

    def merge_search_calls(
        self,
        seed_paths: Optional[List[Any]] = None,
        *,
        ultra_plan_id: Any = None,
        layer_runs: Any = None,
        batch_mapping: Any = None,
    ) -> MergeOutcome:
        """合并旧 seed 信封与本层 JSONL 分片；去重、按时间排序、隔离坏行。"""
        with self._lock:
            # 复用 Phase2 tracer 的 call_id 唯一去重/字段校验规则（不直接产出其信封，
            # 因为层事件允许 SearchCallRecord 已知字段之外的负载键）。
            tracer = SearchCallTracer(task_id=self.task_id, plan_id=self.plan_id)
            raw_by_id: Dict[str, Dict[str, Any]] = {}

            for seed in seed_paths or []:
                seed_path = Path(seed)
                envelope = json.loads(seed_path.read_text(encoding="utf-8"))
                tracer.seed_from_dict(envelope)
                for row in envelope.get("records", []) if isinstance(envelope, dict) else []:
                    self._accept_raw(raw_by_id, row)

            report = MergeReport()
            good_rows: List[Dict[str, Any]] = []
            for jsonl_path in self._merge_jsonl_sources():
                text = jsonl_path.read_text(encoding="utf-8")
                # splitlines 保留物理行序号（空行占号但跳过、不计坏行）。
                for line_number, raw_line in enumerate(text.splitlines(), start=1):
                    stripped = raw_line.strip()
                    if not stripped:
                        continue
                    try:
                        row = json.loads(stripped)
                    except Exception as exc:  # noqa: BLE001 - 坏行必须隔离不中断
                        report.bad_lines.append({
                            "line_number": line_number,
                            "error_type": type(exc).__name__,
                            "line_sha256_12": hashlib.sha256(
                                raw_line.rstrip("\r\n").encode("utf-8")
                            ).hexdigest()[:12],
                        })
                        continue
                    good_rows.append(row)
                    self._accept_raw(raw_by_id, row)

            if good_rows:
                tracer.seed_from_dict({"records": good_rows})

            records = sorted(
                raw_by_id.values(),
                key=lambda r: (r.get("ts_started") or r.get("ts") or ""),
            )
            report.bad_line_count = len(report.bad_lines)
            report.record_count = len(records)

            envelope: Dict[str, Any] = {
                "schema": SEARCH_CALLS_ENVELOPE_SCHEMA,
                "task_id": self.task_id,
                "plan_id": self.plan_id,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "record_count": len(records),
                "records": records,
            }
            # 加法键：仅显式提供（含空列表）时出现，默认严格六键。
            if ultra_plan_id is not None:
                envelope["ultra_plan_id"] = ultra_plan_id
            if layer_runs is not None:
                envelope["layer_runs"] = layer_runs
            if batch_mapping is not None:
                envelope["batch_mapping"] = batch_mapping

            return MergeOutcome(envelope, report)

    # ---- resume 决策 --------------------------------------------------------

    def resume_decisions(self, layer_ids: List[str], strategy: str) -> Dict[str, str]:
        if strategy not in _RESUME_STRATEGIES:
            raise ValueError(f"未知 resume 策略: {strategy!r}")
        state = self.load_resume_state()
        layers = state.get("layers", {})
        decisions: Dict[str, str] = {}
        for layer_id in layer_ids:
            if strategy == STRATEGY_FRESH:
                decisions[layer_id] = "rerun"
                continue
            entry = layers.get(layer_id)
            status = entry.get("status") if isinstance(entry, dict) else None
            # skip_completed 与 rerun_failed 的最小公共契约：仅 completed 跳过，
            # failed/无状态一律 rerun（G3-SPEND 保护已完成层）。
            decisions[layer_id] = "skip" if status == "completed" else "rerun"
        return decisions

    def should_skip(self, layer_run_id: str, strategy: str) -> bool:
        return self.resume_decisions([layer_run_id], strategy)[layer_run_id] == "skip"

    # ---- 目录穿越防护 -------------------------------------------------------

    def resolve_path(self, relative: str) -> Path:
        """把相对路径解析到 root 内；绝对路径或逃逸 root 的路径一律 ValueError。"""
        candidate = Path(relative)
        if candidate.is_absolute():
            raise ValueError(f"只接受 root 内相对路径，拒绝绝对路径: {relative!r}")
        root_resolved = self.root.resolve()
        target = (root_resolved / relative).resolve()
        if not target.is_relative_to(root_resolved):
            raise ValueError(f"路径逃逸 store root，拒绝: {relative!r} -> {target}")
        return target

    # ---- 单写者文件锁 -------------------------------------------------------

    def acquire_writer_lock(self) -> WriterLock:
        """获取 ``layer_runs/store.lock`` 单写者锁；占用中抛 :class:`WriterLockHeld`。"""
        with self._lock:
            if self._writer_lock is not None:
                raise WriterLockHeld(f"本 store 实例已持有写锁: {self.lock_path}")
            self.layer_dir.mkdir(parents=True, exist_ok=True)
            try:
                fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError as exc:
                raise WriterLockHeld(f"写锁已被占用: {self.lock_path}") from exc
            try:
                os.write(fd, str(os.getpid()).encode("utf-8"))
            except OSError:
                pass
            lock = WriterLock(self.lock_path, fd, self._on_lock_released)
            self._writer_lock = lock
            return lock

    def _on_lock_released(self, lock: WriterLock) -> None:
        with self._lock:
            if self._writer_lock is lock:
                self._writer_lock = None


def _default_clock() -> float:
    """默认单调时钟（延迟引用 time，便于测试注入）。"""
    import time

    return time.monotonic()
