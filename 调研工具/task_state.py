#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小醉桌面研究 v1.0 / task_state.py
任务状态持久化：记录每个阶段的执行状态、错误和产物。
核心阶段失败时不静默降级，任务标记为“可重试”，重启后仍可从失败阶段继续。
"""

import json
import logging
import ntpath
import os
import re
import tempfile
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

logger = logging.getLogger("xiaozui")

# 阶段中文名（写日志、GUI 展示共用）
STAGE_LABELS = {
    "prepare": "准备任务",
    "v15": "超深度管线",
    "clarify": "澄清追问",
    "plan": "生成调研计划",
    "plan_confirm": "确认调研计划",
    "search": "深度搜索",
    "gap_check": "覆盖度检查与补搜",
    "outline": "素材评估与大纲生成",
    "skeleton": "生成骨架与素材分配",
    "outline_confirm": "确认报告骨架",
    "writing": "章节写作与统稿",
    "quality": "质量检查",
    "output": "输出报告",
}

# 配置里不落盘的敏感字段。key 单独做边界匹配，避免误删 key_points/monkey。
_SECRET_MARKERS = ("token", "secret", "password", "cookie", "authorization")
_OMIT = object()

_STATE_DIRNAME = "任务状态"
_TASK_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _validate_task_id(task_id: str) -> str:
    """任务 ID 只能是单层目录名，同时拦截 POSIX/Windows 分隔符与绝对路径。"""
    if not isinstance(task_id, str) or not _TASK_ID_RE.fullmatch(task_id):
        raise ValueError(f"非法任务 ID: {task_id!r}")
    return task_id


def _resolve_contained_path(base_dir: str, rel_path: str, label: str) -> str:
    """解析最终路径，并确保其真实位置仍在 base_dir 内（含符号链接）。"""
    if not isinstance(rel_path, str) or not rel_path or "\x00" in rel_path:
        raise ValueError(f"非法{label}路径: {rel_path!r}")
    if (os.path.isabs(rel_path) or ntpath.isabs(rel_path)
            or ntpath.splitdrive(rel_path)[0]):
        raise ValueError(f"{label}不能使用绝对路径或驱动器路径: {rel_path!r}")
    # 同时按两种平台的分隔符解释，避免跨平台构造的 ..\ 路径被当作普通文件名。
    rel_path = rel_path.replace("/", os.sep).replace("\\", os.sep)

    base_real = os.path.realpath(base_dir)
    path = os.path.join(base_real, rel_path)
    path_real = os.path.realpath(path)
    try:
        contained = os.path.commonpath([base_real, path_real]) == base_real
    except ValueError:
        contained = False
    if not contained or path_real == base_real:
        raise ValueError(f"{label}路径越出任务目录: {rel_path!r}")
    return path_real


def stage_label(name: str) -> str:
    return STAGE_LABELS.get(name, name)


class StageFailed(RuntimeError):
    """核心阶段重试后仍失败，任务可恢复。"""

    def __init__(self, stage: str, error: Exception, attempts: int):
        self.stage = stage
        self.stage_name = stage_label(stage)
        self.error = error
        self.attempts = attempts
        super().__init__(f"阶段【{self.stage_name}】失败（尝试{attempts}次）：{error}")


def _atomic_write_json(path: str, data: Any):
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(
        prefix=f".{os.path.basename(path)}.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def _atomic_write_text(path: str, text: str):
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(
        prefix=f".{os.path.basename(path)}.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def _is_secret_config_key(key: Any) -> bool:
    if not isinstance(key, str):
        return False
    lowered = key.lower()
    normalized = re.sub(r"[^a-z0-9]+", "", lowered)
    if any(marker in normalized for marker in _SECRET_MARKERS):
        return True
    # key 必须是独立末段：key、api_key、llm-key、privateKey、apikey。
    # key_points/keyPoints/key_findings/monkey 等前置或嵌入用法不在此列。
    camel_spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", key)
    segments = re.findall(r"[a-z0-9]+", camel_spaced.lower())
    return normalized.endswith("apikey") or bool(
        segments and segments[-1] == "key"
    )


def _clean_config_value(value: Any) -> Any:
    if isinstance(value, dict):
        clean = {}
        for k, v in value.items():
            if _is_secret_config_key(k):
                continue
            cleaned = _clean_config_value(v)
            if cleaned is not _OMIT:
                clean[k] = cleaned
        return clean
    if isinstance(value, list):
        return [v for item in value
                if (v := _clean_config_value(item)) is not _OMIT]
    if isinstance(value, tuple):
        # JSON 不区分 tuple/list；沿用原行为，落盘后为数组。
        return tuple(v for item in value
                     if (v := _clean_config_value(item)) is not _OMIT)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return _OMIT


def safe_config_snapshot(cfg: Dict) -> Dict:
    """递归保留可恢复配置；凭据键（含嵌套容器内）不落盘。"""
    if not isinstance(cfg, dict):
        return {}
    return _clean_config_value(cfg)


class TaskStateStore:
    """单个任务的持久化状态。"""

    def __init__(self, root_dir: str, task_id: str, task_text: str = "",
                 config: Optional[Dict] = None):
        self.task_id = _validate_task_id(task_id)
        self._state_root = os.path.realpath(
            os.path.join(root_dir or ".", _STATE_DIRNAME)
        )
        self.task_dir = os.path.join(root_dir or ".", _STATE_DIRNAME, task_id)
        self._task_dir_real = _resolve_contained_path(
            self._state_root, task_id, "任务目录"
        )
        self.state_path = os.path.join(self.task_dir, "task.json")
        self._lock = threading.RLock()
        self._had_state = os.path.exists(self.state_path)
        self.data = self._load() or {
            "task_id": task_id,
            "task_text": task_text,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "updated_at": "",
            "status": "running",
            "current_stage": "",
            "error": "",
            "stages": {},
            "optional_errors": [],
            "deliverables": {},
            "report_path": "",
            "config": safe_config_snapshot(config or {}),
        }
        if task_text and not self.data.get("task_text"):
            self.data["task_text"] = task_text
        self._save()

    # ---------- 基础读写 ----------
    def _load(self) -> Optional[Dict]:
        if not os.path.exists(self.state_path):
            return None
        try:
            with open(self.state_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            logger.error(f"[任务状态] 文件损坏或无法读取，拒绝覆盖 {self.state_path}: {e}")
            raise ValueError(
                f"任务状态文件损坏或无法读取，拒绝自动覆盖: {self.state_path}"
            ) from e
        if not isinstance(data, dict):
            raise ValueError(
                f"任务状态文件格式非法（顶层必须是对象），拒绝自动覆盖: {self.state_path}"
            )
        return data

    def _save(self):
        with self._lock:
            self.data["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            try:
                state_path = _resolve_contained_path(
                    self._current_task_dir(), "task.json", "状态文件")
                _atomic_write_json(state_path, self.data)
            except (ValueError, OSError) as e:
                # 阶段状态是恢复依据；写入失败必须中止当前操作，不能带旧状态继续。
                logger.error(f"[任务状态] 写入失败 {self.state_path}: {e}")
                raise

    @property
    def exists(self) -> bool:
        return self._had_state

    # ---------- 阶段状态 ----------
    def is_stage_done(self, name: str) -> bool:
        return self.data.get("stages", {}).get(name, {}).get("status") == "done"

    def was_stage_started(self, name: str) -> bool:
        """是否有该阶段的历史执行记录（用于区分老任务与半重置现场）。"""
        stage = self.data.get("stages", {}).get(name, {})
        return bool(stage) and int(stage.get("attempts", 0) or 0) > 0

    def begin_stage(self, name: str):
        stage = self.data.setdefault("stages", {}).setdefault(name, {})
        stage["status"] = "running"
        stage["attempts"] = int(stage.get("attempts", 0)) + 1
        stage["started_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        stage.pop("error", None)
        self.data["status"] = "running"
        self.data["current_stage"] = name
        self._save()

    def finish_stage(self, name: str):
        stage = self.data.setdefault("stages", {}).setdefault(name, {})
        stage["status"] = "done"
        stage["ended_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.data["current_stage"] = ""
        self._save()

    def reset_stage(self, name: str):
        """把阶段标记为未完成，任务恢复时会重新执行该阶段。"""
        with self._lock:
            stage = self.data.setdefault("stages", {}).setdefault(name, {})
            stage["status"] = "pending"
            stage.pop("ended_at", None)
            self._save()

    def invalidate_stages_from(self, name: str, reason: str = ""):
        """一次性使某阶段及其全部下游阶段失效。

        不能逐个 reset + 落盘：若中途再次崩溃，上游已非 done，恢复逻辑可能
        不再进入修复分支，而下游 writing/quality 仍被错误跳过。
        """
        names = list(STAGE_LABELS)
        try:
            start = names.index(name)
        except ValueError:
            names = [name, "outline_confirm", "writing", "quality", "output"]
        else:
            names = names[start:]
        with self._lock:
            for stage_name in names:
                stage = self.data.setdefault("stages", {}).setdefault(stage_name, {})
                stage["status"] = "pending"
                stage.pop("ended_at", None)
                stage.pop("error", None)
            self.data["status"] = "running"
            self.data["current_stage"] = ""
            if reason:
                self.data["recovery_reason"] = reason
            self._save()

    def attempt_failed(self, name: str, error: Exception, attempts: int):
        stage = self.data.setdefault("stages", {}).setdefault(name, {})
        stage["status"] = "running"
        stage["error"] = f"{type(error).__name__}: {error}"
        stage["attempts"] = attempts
        self._save()

    def fail_stage(self, name: str, error: Exception):
        stage = self.data.setdefault("stages", {}).setdefault(name, {})
        stage["status"] = "failed"
        stage["error"] = f"{type(error).__name__}: {error}"
        stage["ended_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.data["status"] = "failed"
        self.data["current_stage"] = name
        self.data["error"] = f"阶段【{stage_label(name)}】失败：{error}"
        self._save()

    def optional_failed(self, name: str, error: Exception):
        stage = self.data.setdefault("stages", {}).setdefault(name, {})
        stage["status"] = "failed"
        stage["error"] = f"{type(error).__name__}: {error}"
        stage["ended_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.data.setdefault("optional_errors", []).append({
            "stage": name,
            "label": stage_label(name),
            "error": f"{type(error).__name__}: {error}",
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        self._save()

    def complete(self):
        self.data["status"] = "completed"
        self.data["current_stage"] = ""
        self.data["error"] = ""
        self._save()

    def record_deliverable(self, name: str, ok: bool, detail: str = ""):
        self.data.setdefault("deliverables", {})[name] = {
            "ok": bool(ok),
            "detail": detail,
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        if not ok:
            self.data.setdefault("optional_errors", []).append({
                "stage": name,
                "label": name,
                "error": detail,
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
        self._save()

    def set_report_path(self, path: str):
        self.data["report_path"] = path or ""
        self._save()

    def _current_task_dir(self) -> str:
        """返回初始化时的真实任务目录，并拒绝运行期被替换成外部链接。"""
        current_real = os.path.realpath(os.path.join(self._state_root, self.task_id))
        if current_real != self._task_dir_real:
            raise ValueError(f"任务目录已被替换为外部路径: {self.task_dir}")
        return self._task_dir_real

    # ---------- 产物 ----------
    def save_artifact(self, name: str, data: Any):
        with self._lock:
            path = self._artifact_path(name)
            # 大纲、素材和章节清单都是断点恢复依据，失败必须让当前阶段失败。
            _atomic_write_json(path, data)

    def _artifact_path(self, name: str) -> str:
        if not isinstance(name, str) or not name:
            raise ValueError(f"非法产物名称: {name!r}")
        filename = f"{name}.json"
        task_dir_real = self._current_task_dir()
        # 第一层限制在 artifacts 内（防 ../task.json）；第二层限制在任务目录内
        # （防 artifacts 自身被替换为指向任务外的符号链接）。
        _resolve_contained_path(
            os.path.join(task_dir_real, "artifacts"), filename, "产物"
        )
        return _resolve_contained_path(
            task_dir_real, os.path.join("artifacts", filename), "产物"
        )

    def load_artifact(self, name: str) -> Any:
        path = self._artifact_path(name)
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"[任务状态] 读取产物 {name} 失败: {e}")
            return None

    def save_text(self, rel_path: str, text: str):
        with self._lock:
            path = _resolve_contained_path(self._current_task_dir(), rel_path, "文本")
            _atomic_write_text(path, text)

    def read_text(self, rel_path: str) -> str:
        path = _resolve_contained_path(self._current_task_dir(), rel_path, "文本")
        if not os.path.exists(path):
            return ""
        try:
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
        except Exception:
            return ""

    def save_chapters(self, chapters: List[str]):
        for i, text in enumerate(chapters):
            if text and text.strip():
                self.save_text(os.path.join("chapters", f"{i+1:02d}.md"), text)

    def load_chapters(self, count: int) -> Dict[int, str]:
        found = {}
        for i in range(count):
            text = self.read_text(os.path.join("chapters", f"{i+1:02d}.md"))
            if text.strip():
                found[i] = text
        return found


# ============================================================
# 未完成任务恢复
# ============================================================

def list_unfinished_tasks(root_dir: str) -> List[Dict]:
    """扫描任务状态目录，返回失败/中断的任务摘要。"""
    base = os.path.join(root_dir or ".", _STATE_DIRNAME)
    if not os.path.isdir(base):
        return []
    result = []
    for task_id in sorted(os.listdir(base)):
        path = os.path.join(base, task_id, "task.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if data.get("status") in ("failed", "running"):
                result.append({
                    "id": datetime.now().strftime("%m%d-%H%M-") + task_id[-6:],
                    "task_id": task_id,
                    "title": (data.get("task_text") or task_id)[:30],
                    "text": data.get("task_text", ""),
                    "status": "failed",
                    "stage": data.get("current_stage", ""),
                    "error": data.get("error", ""),
                    "report_path": data.get("report_path", ""),
                    "cost_api": 0.0,
                    "cost_search": 0.0,
                })
        except Exception:
            continue
    return result

