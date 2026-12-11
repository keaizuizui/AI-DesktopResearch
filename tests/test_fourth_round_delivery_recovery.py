#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第四轮：Word 实际交付前的崩溃必须保留 output-only 恢复入口。"""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
for path in (ROOT, ROOT / "调研工具", TESTS_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from task_state import list_unfinished_tasks  # noqa: E402
from test_third_round_engine_recovery import _recovery_bot as _third_recovery_bot  # noqa: E402


def _recovery_bot(tmp_path, task_id):
    bot, store, gui = _third_recovery_bot(tmp_path, task_id)
    bot._stage_retries = 0
    bot.llm = SimpleNamespace()
    return bot, store, gui


def _use_existing_bot(monkeypatch, cli_module, bot):
    # 保持旧构造签名：delivery_required 必须在构造后、run 前设置。
    def factory(cfg, gui=None, search_budget=None, search_budget_explicit=None):
        bot.cfg = dict(cfg)
        return bot

    monkeypatch.setattr(cli_module, "FusionResearchBot", factory)


RESEARCH_STAGES = (
    "prepare", "v15", "clarify", "plan", "plan_confirm", "search",
    "gap_check", "outline", "skeleton", "outline_confirm", "writing",
    "quality",
)


def _forbid_research(bot, monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("交付恢复不得重跑研究阶段")

    for name in (
        "_step_prepare_task", "_step_v15_deep_mode", "_step_clarify",
        "_step_setup_search_matrix", "_step_generate_plan",
        "_step_confirm_plan", "_step_deep_search", "_step_gap_detection",
        "_step_outline_iteration", "_step_skeleton_generation",
        "_step_outline_interaction", "_step_write_and_polish",
        "_step_quality_check",
    ):
        monkeypatch.setattr(bot, name, unexpected)


def _all_research_stages_done(store):
    for stage in RESEARCH_STAGES:
        if not store.is_stage_done(stage):
            store.begin_stage(stage)
            store.finish_stage(stage)
    store.data["pipeline_mode"] = "regular"
    store.reset_stage("output")
    store._save()


def _mark_output_awaiting_word(store):
    store.data["status"] = "running"
    store.data["current_stage"] = "output"
    store.data["error"] = ""
    store._save()


def test_engine_output_with_required_word_stays_recoverable_and_resume_delivers(
    tmp_path, monkeypatch
):
    task_id = "research_delivery_crash_before_word"
    bot, store, _gui = _recovery_bot(tmp_path, task_id)
    _all_research_stages_done(store)
    bot.cfg.update({"task_id": task_id, "resume_task_id": task_id})
    bot.delivery_required = True
    _forbid_research(bot, monkeypatch)

    # 所有研究阶段已完成；run() 只执行 output 展示阶段，随后模拟进程在
    # GUI/CLI 编译 Word 前退出，不能继续写 completed。
    asyncio.run(bot.run("原题"))

    unfinished = list_unfinished_tasks(str(tmp_path))
    assert [item["task_id"] for item in unfinished] == [task_id]
    assert unfinished[0]["stage"] == "output"
    active_store = bot._state_store
    assert active_store.data["status"] == "running"
    assert active_store.data["current_stage"] == "output"

    # 模拟新进程：从磁盘恢复同一任务，连续两次恢复都只能重建交付现场。
    resumed, resumed_store, _ = _recovery_bot(tmp_path, task_id)
    # 测试夹具初始化会把 output 标记 done；恢复为刚才崩溃落盘的现场。
    _mark_output_awaiting_word(resumed_store)
    resumed.cfg.update({"task_id": task_id, "resume_task_id": task_id})
    resumed.delivery_required = True
    _forbid_research(resumed, monkeypatch)

    asyncio.run(resumed.run("原题"))
    assert resumed.output_only_resume is True
    asyncio.run(resumed.run("原题"))
    assert resumed.output_only_resume is True
    resumed_store = resumed._state_store
    assert resumed_store.data["status"] == "running"
    assert resumed_store.data["current_stage"] == "output"

    report_path = tmp_path / "delivered.docx"

    class GoodCompiler:
        def compile_word(self, *args, **kwargs):
            return report_path

    delivered_path = resumed.deliver_compiled_report(compiler=GoodCompiler())

    assert Path(delivered_path) == report_path
    assert resumed_store.data["status"] == "completed"
    assert resumed_store.data["current_stage"] == ""
    assert resumed_store.data["report_path"] == str(report_path)
    assert list_unfinished_tasks(str(tmp_path)) == []


def test_crash_between_output_stage_finish_and_delivery_marker_is_output_only(
    tmp_path, monkeypatch
):
    task_id = "research_delivery_after_output_stage_done"
    bot, store, _ = _recovery_bot(tmp_path, task_id)
    _all_research_stages_done(store)
    store.begin_stage("output")
    store.finish_stage("output")
    store.data["status"] = "running"
    store.data["current_stage"] = ""
    store._save()
    bot.cfg.update({"task_id": task_id, "resume_task_id": task_id})
    bot.delivery_required = True
    _forbid_research(bot, monkeypatch)

    asyncio.run(bot.run("原题"))

    assert bot.output_only_resume is True
    assert bot._state_store.data["status"] == "running"
    assert bot._state_store.data["current_stage"] == "output"


def test_required_delivery_without_chapters_still_does_not_complete(tmp_path):
    bot, store, _ = _recovery_bot(tmp_path, "research_delivery_empty_chapters")
    bot._state_store = store
    bot.chapters_md = []
    bot.delivery_required = True
    store.begin_stage("output")
    store.finish_stage("output")

    bot._finish_engine_run()

    assert store.data["status"] == "running"
    assert store.data["current_stage"] == "output"


def test_cli_no_deliver_explicitly_completes_pending_output_without_word(
    tmp_path, monkeypatch
):
    import cli as cli_module

    task_id = "research_cli_no_deliver_pending"
    bot, store, _ = _recovery_bot(tmp_path, task_id)
    _mark_output_awaiting_word(store)

    _use_existing_bot(monkeypatch, cli_module, bot)
    monkeypatch.setattr(cli_module, "apply_config_to_env", lambda cfg: None)
    monkeypatch.setattr(cli_module, "reset_gptr_connectivity_cooldown", lambda: None)
    monkeypatch.setattr(cli_module, "_require_key", lambda cfg: True)
    monkeypatch.setattr(cli_module, "build_cfg", lambda args: {
        "output_dir": str(tmp_path), "resume_task_id": task_id,
    })

    exit_code = cli_module.main([
        "run", "原题", "--no-deliver", "--resume-task-id", task_id,
    ])

    assert exit_code == 0
    assert bot.delivery_required is False
    active_store = bot._state_store
    assert active_store.data["status"] == "completed"
    assert active_store.data["current_stage"] == ""
    assert list_unfinished_tasks(str(tmp_path)) == []


def test_cli_deliver_marks_requirement_before_output_only_resume(
    tmp_path, monkeypatch
):
    import cli as cli_module

    task_id = "research_cli_deliver_required"
    bot, store, _ = _recovery_bot(tmp_path, task_id)
    store.complete()
    _use_existing_bot(monkeypatch, cli_module, bot)
    monkeypatch.setattr(cli_module, "apply_config_to_env", lambda cfg: None)
    monkeypatch.setattr(cli_module, "reset_gptr_connectivity_cooldown", lambda: None)
    states_at_compile = []

    class InspectingCompiler:
        def __init__(self, *args, **kwargs):
            pass

        def compile_word(self, *args, **kwargs):
            active_store = bot._state_store
            states_at_compile.append({
                "status": active_store.data.get("status"),
                "stage": active_store.data.get("current_stage"),
            })
            return tmp_path / "cli-delivered.docx"

    monkeypatch.setattr(cli_module, "DeliverableCompiler", InspectingCompiler)

    metrics = cli_module.run_single(
        "原题",
        {"output_dir": str(tmp_path), "resume_task_id": task_id},
        deliver=True,
    )

    assert bot.delivery_required is True
    active_store = bot._state_store
    assert states_at_compile == [{"status": "running", "stage": "output"}]
    assert metrics["report_delivered"] is True
    assert active_store.data["status"] == "completed"
    assert active_store.data["report_path"].endswith("cli-delivered.docx")


def test_gui_word_failure_from_pending_delivery_marks_output_failed(
    tmp_path, monkeypatch
):
    import main as gui_main

    task_id = "research_gui_pending_word_failure"
    bot, store, _ = _recovery_bot(tmp_path, task_id)
    bot.chapters_md = ["### 第一章\n\n正文"]
    bot.delivery_required = True
    bot._state_store = store
    store.begin_stage("output")
    store.finish_stage("output")
    store.complete()
    bot._finish_engine_run()
    assert store.data["current_stage"] == "output"

    class BadCompiler:
        def __init__(self, *args, **kwargs):
            pass

        def generate_charts(self, *args, **kwargs):
            return ""

        def generate_excel_appendix(self, *args, **kwargs):
            return ""

        def generate_dashboard(self, *args, **kwargs):
            return ""

        def compile_word(self, *args, **kwargs):
            raise RuntimeError("word crashed after engine finish")

    monkeypatch.setattr(gui_main, "FusionResearchBot", lambda *a, **k: bot)
    monkeypatch.setattr(gui_main, "DeliverableCompiler", BadCompiler)

    def close_coro(coro):
        coro.close()

    monkeypatch.setattr(gui_main.asyncio, "run", close_coro)

    gui = object.__new__(gui_main.ResearchGUI)
    gui.config = {"output_dir": str(tmp_path), "max_search_budget": 17}
    gui.current_record = {"status": "running", "stage": ""}
    gui._chapters_md = bot.chapters_md
    gui._action_plan = "计划"
    gui._all_materials = []
    gui.mode_var = SimpleNamespace(get=lambda: "regular")
    gui.last_failed_task = None
    gui._safe_ui = lambda fn: fn()
    gui._update_retry_button = lambda: None
    gui.set_progress = lambda value: None
    gui.set_status = lambda text: None
    gui.start_btn = SimpleNamespace(config=lambda **kwargs: None)
    gui.resume_task_id = ""

    gui.run_bot()

    assert store.data["status"] == "failed"
    assert store.data["current_stage"] == "output"
    assert "word crashed after engine finish" in store.data["stages"]["output"]["error"]
    assert [item["task_id"] for item in list_unfinished_tasks(str(tmp_path))] == [task_id]


def test_gui_marks_word_delivery_required_before_run(tmp_path, monkeypatch):
    import main as gui_main
    from task_state import TaskStateStore

    store = TaskStateStore(str(tmp_path), "research_gui_delivery_required", config={})
    seen_requirements = []

    class FakeBot:
        def __init__(self, cfg, gui=None, search_budget=None,
                     search_budget_explicit=None):
            self.llm = SimpleNamespace()
            self.report_title = "报告"
            self.chapters_md = ["### 第一章\n\n正文"]
            self._state_store = store

        def run(self, task=None):
            seen_requirements.append(getattr(self, "delivery_required", None))

        def _get_source_appendix(self):
            return "来源"

        def mark_output_delivered(self, path=""):
            store.set_report_path(str(path))
            store.complete()

    class FakeCompiler:
        def __init__(self, *args, **kwargs):
            pass

        def generate_charts(self, *args, **kwargs):
            return ""

        def generate_excel_appendix(self, *args, **kwargs):
            return ""

        def generate_dashboard(self, *args, **kwargs):
            return ""

        def compile_word(self, *args, **kwargs):
            return str(tmp_path / "gui.docx")

        def compile_brief(self, *args, **kwargs):
            return ""

        def generate_excel_appendix_with_traceability(self, *args, **kwargs):
            return ""

    monkeypatch.setattr(gui_main, "FusionResearchBot", FakeBot)
    monkeypatch.setattr(gui_main, "DeliverableCompiler", FakeCompiler)
    monkeypatch.setattr(gui_main.asyncio, "run", lambda coro: None)

    gui = object.__new__(gui_main.ResearchGUI)
    gui.config = {"output_dir": str(tmp_path), "max_search_budget": 17}
    gui.current_record = {"status": "running", "stage": ""}
    gui._chapters_md = ["### 第一章\n\n正文"]
    gui._action_plan = "计划"
    gui._all_materials = []
    gui.mode_var = SimpleNamespace(get=lambda: "regular")
    gui.last_failed_task = None
    gui._safe_ui = lambda fn: fn()
    gui._update_retry_button = lambda: None
    gui.set_progress = lambda value: None
    gui.set_status = lambda text: None
    gui.set_final_report = lambda path: None
    gui._extract_data_points_for_traceability = lambda: []
    gui.start_btn = SimpleNamespace(config=lambda **kwargs: None)
    gui.resume_task_id = ""

    gui.run_bot()

    assert seen_requirements == [True]
    assert store.data["status"] == "completed"
    assert store.data["report_path"].endswith("gui.docx")
