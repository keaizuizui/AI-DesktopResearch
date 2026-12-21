# -*- coding: utf-8 -*-
"""超深度 40 页门禁交互回归（离线）。

背景：GUI 选择「超深度」但页数低于 40 时，旧流程只弹提示后按软门静默回退
普通深度流程；CLI/engine 的 auto 门禁关闭时也只写快照无提示。本文件锁定：

- 纯函数 ``ensure_ultra_pages``：仅 deep 模式抬升页数下限，普通/行业模式原样返回；
- GUI 选择超深度 / 点击开始时，低于 40 页自动抬升到 40 并给出明确提示，
  随后仍走既有花费确认，不再静默回退；
- GUI 普通模式页数行为保持不变；
- engine 在 auto 门禁因页数不足/未知关闭时输出明确 warning（CLI 可见），
  仍保持软门回退契约（返回 None，不取消门禁）。

全程离线：不创建 tkinter 窗口、不读真实配置/密钥、不访问网络。
"""

import asyncio
import json
import logging
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for _p in (str(ROOT), str(RESEARCH_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import main as gui_main  # noqa: E402
import engine as desktop_engine  # noqa: E402
from shared.orchestration.gate import evaluate_ultra_gate  # noqa: E402


class _Var:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


def _fake_messagebox(answer=True):
    calls = {"info": [], "warning": [], "yesno": []}
    fake = SimpleNamespace(
        showinfo=lambda title, msg, **kw: calls["info"].append((title, msg)),
        showwarning=lambda title, msg, **kw: calls["warning"].append((title, msg)),
        askyesno=lambda title, msg, **kw: (
            calls["yesno"].append((title, msg)) or answer
        ),
    )
    return fake, calls


def _make_gui(monkeypatch, tmp_path, *, mode, pages, answer=True):
    fake_mb, calls = _fake_messagebox(answer)
    monkeypatch.setattr(gui_main, "messagebox", fake_mb)
    applied = []
    monkeypatch.setattr(gui_main, "apply_config_to_env", lambda cfg: applied.append(cfg))
    started = []
    statuses = []

    gui = object.__new__(gui_main.ResearchGUI)
    gui.root = None
    gui.config = {
        "llm_api_key": "offline-unit-key",
        "output_dir": str(tmp_path),
        "max_pages": 25,
    }
    gui.task_input = SimpleNamespace(get=lambda *a, **k: "无糖茶市场研究")
    gui.task_placeholder = "在此输入你的调研需求..."
    gui.pages_var = _Var(str(pages))
    gui.mode_var = _Var(mode)
    gui.start_event = threading.Event()
    gui.resume_task_id = ""
    gui.waiting_state = None
    gui._apply_active_strategy = lambda: None
    gui._new_task_id = lambda: "research_offline_test"
    gui._start_worker = lambda: started.append(True)
    gui.set_status = lambda text: statuses.append(text)
    return gui, calls, applied, started, statuses


# ---- 1. 纯函数：仅超深度模式抬升页数下限 -------------------------------

def test_ensure_ultra_pages_clamps_only_deep_mode():
    assert gui_main.ensure_ultra_pages("deep", 15) == (40, True)
    assert gui_main.ensure_ultra_pages("deep", "25") == (40, True)
    assert gui_main.ensure_ultra_pages("deep", 39) == (40, True)
    assert gui_main.ensure_ultra_pages("deep", None) == (40, True)
    assert gui_main.ensure_ultra_pages("deep", "bad") == (40, True)
    assert gui_main.ensure_ultra_pages("deep", 40) == (40, False)
    assert gui_main.ensure_ultra_pages("deep", 60) == (60, False)
    # 普通/行业模式页数行为保持不变。
    assert gui_main.ensure_ultra_pages("quick", 15) == (15, False)
    assert gui_main.ensure_ultra_pages("industry", 15) == (15, False)


# ---- 2. GUI 开始：超深度低页数自动抬到 40、明确提示、不再静默回退 ------

def test_gui_start_deep_low_pages_bumps_to_40_and_prompts(
        monkeypatch, tmp_path):
    gui, calls, applied, started, statuses = _make_gui(
        monkeypatch, tmp_path, mode="deep", pages=15, answer=True)

    gui.on_start()

    assert gui.pages_var.get() == "40"
    assert gui.config["max_pages"] == 40
    assert gui.config["ultra_depth_mode"] == "auto"
    assert gui.config["confirm_ultra_spend"] is True
    # 明确提示页数已自动调整，并保留超深度花费确认。
    assert len(calls["info"]) == 1
    assert calls["info"][0][0] == "超深度页数已调整"
    assert "40" in calls["info"][0][1]
    assert len(calls["yesno"]) == 1
    assert calls["yesno"][0][0] == "超深度确认"
    assert started == [True]
    assert applied == [gui.config]

    # 抬升后的页数满足 engine 40 页门禁，不会再落入 below_threshold_fallback。
    decision = evaluate_ultra_gate(
        mode=gui.config["ultra_depth_mode"],
        target_pages=gui.config["max_pages"],
        threshold=gui.config["ultra_min_pages"],
    )
    assert decision.enabled is True
    assert decision.outcome == "eligible_confirm"


def test_gui_start_deep_low_pages_declined_does_not_start(
        monkeypatch, tmp_path):
    gui, calls, applied, started, _ = _make_gui(
        monkeypatch, tmp_path, mode="deep", pages=15, answer=False)

    gui.on_start()

    assert gui.pages_var.get() == "40"
    assert len(calls["info"]) == 1
    assert len(calls["yesno"]) == 1
    assert "confirm_ultra_spend" not in gui.config
    assert started == []
    assert applied == []


def test_gui_start_quick_keeps_pages_unchanged(monkeypatch, tmp_path):
    gui, calls, applied, started, _ = _make_gui(
        monkeypatch, tmp_path, mode="quick", pages=15)

    gui.on_start()

    assert gui.pages_var.get() == "15"
    assert gui.config["max_pages"] == 15
    assert gui.config["ultra_depth_mode"] == "off"
    assert "confirm_ultra_spend" not in gui.config
    assert calls["info"] == []
    assert calls["yesno"] == []
    assert started == [True]
    assert applied == [gui.config]


def test_gui_start_deep_pages_at_or_above_40_not_bumped(monkeypatch, tmp_path):
    gui, calls, applied, started, _ = _make_gui(
        monkeypatch, tmp_path, mode="deep", pages=50, answer=True)

    gui.on_start()

    assert gui.pages_var.get() == "50"
    assert gui.config["max_pages"] == 50
    assert gui.config["confirm_ultra_spend"] is True
    assert calls["info"] == []
    assert len(calls["yesno"]) == 1
    assert started == [True]
    assert applied == [gui.config]


# ---- 3. GUI 选择模式：切到超深度时同步抬升页数并提示 --------------------

def _make_mode_gui(monkeypatch, *, mode, pages):
    fake_mb, calls = _fake_messagebox(True)
    monkeypatch.setattr(gui_main, "messagebox", fake_mb)
    statuses = []
    gui = object.__new__(gui_main.ResearchGUI)
    gui.root = None
    gui.config = {"max_pages": 25}
    gui.pages_var = _Var(str(pages))
    gui.mode_var = _Var(mode)
    gui.regular_batches_var = SimpleNamespace(set=lambda v: None)
    gui.regular_auto_supplement_var = SimpleNamespace(set=lambda v: None)
    gui._load_preset_file = lambda name: {}
    gui._apply_strategy_to_vars = lambda name, data: None
    gui._apply_active_strategy = lambda: None
    gui.set_status = lambda text: statuses.append(text)
    return gui, calls, statuses


def test_mode_change_to_deep_bumps_pages_and_notifies(monkeypatch):
    gui, calls, statuses = _make_mode_gui(
        monkeypatch, mode="deep", pages=15)

    gui._on_mode_change()

    assert gui.pages_var.get() == "40"
    assert gui.config["max_pages"] == 40
    assert len(calls["info"]) == 1
    assert "40" in calls["info"][0][1]
    assert statuses and "40" in statuses[-1]


def test_mode_change_to_quick_keeps_pages(monkeypatch):
    gui, calls, statuses = _make_mode_gui(
        monkeypatch, mode="quick", pages=15)

    gui._on_mode_change()

    assert gui.pages_var.get() == "15"
    assert gui.config["max_pages"] == 25
    assert calls["info"] == []
    assert statuses == ["已加载常规搜索策略"]


# ---- 3.1 GUI 页数输入即时联动：超深度下改为低页数自动抬升并只提示一次 ----

class _TraceVar(_Var):
    """模拟 tk.StringVar：set 时同步触发 write trace。"""

    def __init__(self, value):
        super().__init__(str(value))
        self._callbacks = []

    def set(self, value):
        self.value = str(value)
        for callback in list(self._callbacks):
            callback("write", "", "")

    def trace_add(self, mode, callback):
        self._callbacks.append(callback)


class _FakeRoot:
    """模拟 Tk root 的 after/after_cancel，离线驱动防抖。"""

    def __init__(self):
        self.jobs = {}
        self._next = 0

    def after(self, ms, callback):
        self._next += 1
        job = f"job{self._next}"

        def _run():
            self.jobs.pop(job, None)
            callback()

        self.jobs[job] = _run
        return job

    def after_cancel(self, job):
        self.jobs.pop(job, None)


def _make_pages_gui(monkeypatch, *, mode, pages, root=None):
    fake_mb, calls = _fake_messagebox(True)
    monkeypatch.setattr(gui_main, "messagebox", fake_mb)
    statuses = []
    gui = object.__new__(gui_main.ResearchGUI)
    gui.root = root
    gui.config = {"max_pages": 25}
    gui.pages_var = _TraceVar(str(pages))
    gui.mode_var = _Var(mode)
    gui._ultra_pages_syncing = False
    gui._pages_edit_job = None
    gui.pages_var.trace_add("write", gui._on_pages_var_write)
    gui.set_status = lambda text: statuses.append(text)
    return gui, calls, statuses


def test_pages_change_deep_low_pages_bumps_to_40_once_and_syncs_status(
        monkeypatch):
    gui, calls, statuses = _make_pages_gui(
        monkeypatch, mode="deep", pages=15)

    gui.pages_var.set("15")

    # 输入过程只给非模态提示，不改正在编辑的值、不弹模态框。
    assert gui.pages_var.get() == "15"
    assert gui.config["max_pages"] == 25
    assert calls["info"] == []
    assert len(statuses) == 1
    assert "40" in statuses[-1]

    # 回车/失焦提交时才强制抬升并提示一次。
    gui._on_pages_commit(SimpleNamespace())
    assert gui.pages_var.get() == "40"
    assert gui.config["max_pages"] == 40
    assert len(calls["info"]) == 1
    assert calls["info"][0][0] == "超深度页数已调整"
    assert "40" in calls["info"][0][1]
    assert len(statuses) == 2
    assert "40" in statuses[-1]

    # 程序 set / 失焦重复结算不会递归或重复弹窗。
    gui.pages_var.set("40")
    gui._on_pages_commit(SimpleNamespace())
    assert gui.pages_var.get() == "40"
    assert len(calls["info"]) == 1
    assert len(statuses) == 2


def test_pages_change_quick_low_pages_unchanged(monkeypatch):
    gui, calls, statuses = _make_pages_gui(
        monkeypatch, mode="quick", pages=15)

    gui.pages_var.set("15")
    gui._on_pages_commit()

    assert gui.pages_var.get() == "15"
    assert gui.config["max_pages"] == 25
    assert calls["info"] == []
    assert statuses == []


def test_pages_change_deep_at_40_unchanged(monkeypatch):
    gui, calls, statuses = _make_pages_gui(
        monkeypatch, mode="deep", pages=40)

    gui.pages_var.set("40")
    gui._on_pages_commit()

    assert gui.pages_var.get() == "40"
    assert gui.config["max_pages"] == 25
    assert calls["info"] == []
    assert statuses == []


def test_pages_change_debounced_with_root_after(monkeypatch):
    root = _FakeRoot()
    gui, calls, statuses = _make_pages_gui(
        monkeypatch, mode="deep", pages=25, root=root)

    gui.pages_var.set("1")
    gui.pages_var.set("15")

    # 连续输入期间不弹窗，只保留最后一次防抖任务。
    assert gui.pages_var.get() == "15"
    assert calls["info"] == []
    assert len(root.jobs) == 1

    next(iter(root.jobs.values()))()

    # 防抖结算只做非模态提示，不覆盖正在编辑的值。
    assert gui.pages_var.get() == "15"
    assert gui.config["max_pages"] == 25
    assert calls["info"] == []
    assert len(statuses) == 1
    assert "40" in statuses[-1]
    assert root.jobs == {}

    # 提交后才强制抬升。
    gui._on_pages_commit()
    assert gui.pages_var.get() == "40"
    assert gui.config["max_pages"] == 40
    assert len(calls["info"]) == 1
    assert len(statuses) == 2


def test_pages_partial_edit_not_rewritten_by_debounce(monkeypatch):
    root = _FakeRoot()
    gui, calls, statuses = _make_pages_gui(
        monkeypatch, mode="deep", pages=40, root=root)

    # 把 40 改成 60 的中途停顿（输入 "6" 后停顿超过防抖窗口）不应被改回 40。
    gui.pages_var.set("6")
    next(iter(root.jobs.values()))()
    assert gui.pages_var.get() == "6"
    assert calls["info"] == []
    assert len(statuses) == 1
    assert "40" in statuses[-1]

    gui.pages_var.set("60")
    next(iter(root.jobs.values()))()
    assert gui.pages_var.get() == "60"
    assert calls["info"] == []
    assert len(statuses) == 1

    gui._on_pages_commit()
    assert gui.pages_var.get() == "60"
    assert calls["info"] == []
    assert len(statuses) == 1


def test_mode_change_to_deep_with_trace_notifies_once(monkeypatch):
    fake_mb, calls = _fake_messagebox(True)
    monkeypatch.setattr(gui_main, "messagebox", fake_mb)
    root = _FakeRoot()
    statuses = []
    gui = object.__new__(gui_main.ResearchGUI)
    gui.root = root
    gui.config = {"max_pages": 25}
    gui.pages_var = _TraceVar("15")
    gui.mode_var = _Var("deep")
    gui.regular_batches_var = SimpleNamespace(set=lambda v: None)
    gui.regular_auto_supplement_var = SimpleNamespace(set=lambda v: None)
    gui._load_preset_file = lambda name: {}
    gui._apply_strategy_to_vars = lambda name, data: None
    gui._apply_active_strategy = lambda: None
    gui.set_status = lambda text: statuses.append(text)
    gui.pages_var.trace_add("write", gui._on_pages_var_write)

    gui._on_mode_change()

    assert gui.pages_var.get() == "40"
    assert len(calls["info"]) == 1
    assert len(statuses) == 1
    # 程序 set 被标志位抑制，不会留下二次防抖任务。
    assert root.jobs == {}


# ---- 4. engine：auto 低页数回退时输出明确 warning（CLI 可见） ------------

def test_engine_auto_below_threshold_logs_explicit_warning(
        tmp_path, caplog):
    bot = object.__new__(desktop_engine.FusionResearchBot)
    bot.cfg = {
        "ultra_depth_mode": "auto",
        "max_pages": 25,
        "ultra_min_pages": 40,
    }
    artifacts = tmp_path / "artifacts"
    bot._ultra_artifact_dir = str(artifacts)

    with caplog.at_level(logging.WARNING, logger="xiaozui"):
        result = asyncio.run(bot._maybe_run_ultra_depth())

    # 门禁保持：低页数仍不启动三层超深度，回退旧主体。
    assert result is None
    gate = json.loads(
        (artifacts / "ultra_depth_plan.json").read_text(encoding="utf-8")
    )["gate"]
    assert gate["enabled"] is False
    assert gate["outcome"] == "below_threshold_fallback"

    # 明确提示页数与最低要求，避免静默回退。
    warnings = [r.getMessage() for r in caplog.records
                if r.levelno == logging.WARNING and "超深度" in r.getMessage()]
    assert warnings, caplog.text
    text = warnings[-1]
    assert "未启动" in text
    assert "below_threshold_fallback" in text
    assert "25" in text
    assert "40" in text


def test_engine_mode_off_does_not_log_ultra_warning(tmp_path, caplog):
    bot = object.__new__(desktop_engine.FusionResearchBot)
    bot.cfg = {"ultra_depth_mode": "off", "max_pages": 25}
    bot._ultra_artifact_dir = str(tmp_path / "artifacts")

    with caplog.at_level(logging.WARNING, logger="xiaozui"):
        result = asyncio.run(bot._maybe_run_ultra_depth())

    assert result is None
    assert not any("超深度" in r.getMessage() for r in caplog.records)
