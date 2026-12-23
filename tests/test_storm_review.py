#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""STORM 审稿实验开关测试：全部使用假 LLM，不访问网络。"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for path in (ROOT, RESEARCH_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import config as config_module  # noqa: E402
import engine  # noqa: E402
from task_state import TaskStateStore  # noqa: E402


def _storm_questions(count=7):
    perspectives = ["支持者", "质疑者", "旁观者"]
    return [
        {
            "perspective": perspectives[i % 3],
            "question": f"审稿问题{i}：该结论是否有足够证据？",
            "target": f"第{i % 3 + 1}章",
            "rationale": "核查论证链",
        }
        for i in range(count)
    ]


def _make_bot(tmp_path, cfg=None, agent_call=None):
    calls = []

    def default_agent_call(role, messages, **kwargs):
        calls.append({"role": role, "messages": messages, **kwargs})
        raise AssertionError("默认关闭时不应调用 LLM")

    bot = object.__new__(engine.FusionResearchBot)
    bot.cfg = dict(cfg or {})
    bot._state_store = TaskStateStore(str(tmp_path / "out"), "t-storm")
    bot.chapters_md = ["### 第一章\n\n有效正文[1]。", "### 第二章\n\n结论有数据支撑[2]。"]
    bot.all_materials = [object(), object()]
    bot.searcher = type(
        "FakeSearcher", (),
        {
            "multi_search": lambda *a, **k: (_ for _ in ()).throw(
                AssertionError("STORM 审稿不应触发搜索")),
            "search": lambda *a, **k: (_ for _ in ()).throw(
                AssertionError("STORM 审稿不应触发搜索")),
        },
    )()
    bot._quality_gate = None
    bot.event_log = None
    bot._gap_ledger = None
    bot._search_tracer = None
    bot._usage_ledger = None
    bot._post_generation_self_check = lambda: None
    bot._fabrication_check_all = lambda: {"status": "checked", "flagged": []}
    bot._citation_audit = lambda: {"ok": True}
    bot._data_trap_check = lambda: {}
    bot._fix_cross_chapter_conflicts = lambda items: []
    bot._check_source_diversity = lambda: {}
    bot._insert_coverage_notice = lambda notes: None
    bot._quality_scorer = lambda: {"status": "disabled"}
    bot._recover_report_claims_if_needed = lambda force=False: None
    bot._save_claim_ledger_snapshot = lambda: None
    bot._persist_chapters = lambda: None
    bot._agent_call = agent_call or default_agent_call
    return bot, calls


def test_storm_review_default_off_in_config():
    assert config_module.DEFAULT_CONFIG["enable_storm_review"] is False
    assert config_module.DEFAULT_CONFIG["enable_storm_debate"] is False


def test_disabled_storm_review_does_not_call_llm_or_write_artifact(tmp_path):
    bot, calls = _make_bot(tmp_path)
    artifact_path = Path(bot._state_store.task_dir) / "artifacts" / "storm_review.json"

    bot._step_quality_check()

    assert calls == []
    assert bot._storm_review() is None
    assert not artifact_path.exists()
    assert bot._state_store.load_artifact("storm_review") is None


def test_enabled_storm_review_writes_questions_without_touching_materials(tmp_path):
    questions = _storm_questions(7)
    calls = []

    def agent_call(role, messages, **kwargs):
        calls.append({"role": role, "messages": messages, **kwargs})
        return json.dumps(questions, ensure_ascii=False)

    bot, _ = _make_bot(
        tmp_path,
        cfg={"enable_storm_review": True},
        agent_call=agent_call,
    )
    materials_before = list(bot.all_materials)
    chapters_before = list(bot.chapters_md)

    bot._step_quality_check()

    artifact = bot._state_store.load_artifact("storm_review")
    assert artifact is not None
    assert artifact["status"] == "ok"
    assert artifact["question_count"] == 7
    assert len(artifact["questions"]) == 7
    assert artifact["questions"][0]["perspective"] == "支持者"
    assert artifact["questions"][0]["question"].startswith("审稿问题0")
    assert artifact["perspectives"] == ["支持者", "质疑者", "旁观者"]

    assert len(calls) == 1
    assert calls[0]["role"] == "factcheck"
    assert calls[0]["json_mode"] is True
    prompt = calls[0]["messages"][0]["content"]
    assert "支持者" in prompt and "质疑者" in prompt and "旁观者" in prompt
    assert "6-8条" in prompt

    # 不写素材、不改正文、不触发搜索
    assert bot.all_materials == materials_before
    assert bot.chapters_md == chapters_before
    assert (Path(bot._state_store.task_dir) / "artifacts" / "storm_review.json").exists()


@pytest.mark.parametrize("raw", [
    "",
    "not-json",
    "[]",
    "{}",
    json.dumps({"questions": "not-a-list"}),
    json.dumps([None, {"question": ""}, "bad"]),
])
def test_storm_review_json_parse_failure_degrades_without_raising(tmp_path, raw):
    bot, _ = _make_bot(
        tmp_path,
        cfg={"enable_storm_review": True},
        agent_call=lambda role, messages, **kwargs: raw,
    )

    artifact = bot._storm_review()

    assert artifact["status"] == "parse_error"
    assert artifact["questions"] == []
    assert artifact["question_count"] == 0
    assert artifact["error"]
    saved = bot._state_store.load_artifact("storm_review")
    assert saved["status"] == "parse_error"


def test_storm_review_accepts_fenced_and_dict_json_with_cap(tmp_path):
    questions = _storm_questions(10)
    fenced = "```json\n" + json.dumps(
        {"questions": questions}, ensure_ascii=False,
    ) + "\n```"
    bot, _ = _make_bot(
        tmp_path,
        cfg={"enable_storm_review": True},
        agent_call=lambda role, messages, **kwargs: fenced,
    )

    artifact = bot._storm_review()

    assert artifact["status"] == "ok"
    assert artifact["question_count"] == 8
    assert len(artifact["questions"]) == 8


def test_storm_review_llm_exception_does_not_block_quality_stage(tmp_path):
    def agent_call(role, messages, **kwargs):
        raise RuntimeError("LLM down")

    bot, _ = _make_bot(
        tmp_path,
        cfg={"enable_storm_review": True},
        agent_call=agent_call,
    )
    persist_calls = []
    bot._persist_chapters = lambda: persist_calls.append(True)

    bot._step_quality_check()

    artifact = bot._state_store.load_artifact("storm_review")
    assert artifact["status"] == "error"
    assert "LLM down" in artifact["error"]
    assert bot._last_storm_review["status"] == "error"
    assert persist_calls == [True]


def test_storm_review_artifact_save_failure_does_not_raise(tmp_path):
    bot, _ = _make_bot(
        tmp_path,
        cfg={"enable_storm_review": True},
        agent_call=lambda role, messages, **kwargs: json.dumps(
            _storm_questions(6), ensure_ascii=False),
    )

    def boom(name, data):
        raise OSError("disk full (synthetic)")

    bot._state_store.save_artifact = boom

    artifact = bot._storm_review()

    assert artifact["status"] == "ok"
    assert artifact["question_count"] == 6


def test_storm_review_unwraps_json_mode_content_review_questions(tmp_path):
    raw = json.dumps({
        "type": "json_object",
        "content": {
            "review_questions": [{
                "perspective": "质疑者",
                "question": "1058亿元与368.47亿元口径冲突",
                "target": "第1章",
                "rationale": "口径未统一",
                "suggestion": "补口径对照表",
                "severity": "high",
            }],
        },
    }, ensure_ascii=False)
    bot, _ = _make_bot(
        tmp_path,
        cfg={"enable_storm_review": True},
        agent_call=lambda role, messages, **kwargs: raw,
    )

    artifact = bot._storm_review()

    assert artifact["status"] == "ok"
    assert artifact["question_count"] == 1
    q = artifact["questions"][0]
    assert q["question"] == "1058亿元与368.47亿元口径冲突"
    assert q["suggestion"] == "补口径对照表"
    assert q["severity"] == "high"


def test_storm_review_records_gap_needs_as_advise_only(tmp_path):
    from shared.gap_ledger import GapLedger

    bot, _ = _make_bot(
        tmp_path,
        cfg={"enable_storm_review": True},
        agent_call=lambda role, messages, **kwargs: json.dumps(
            _storm_questions(2), ensure_ascii=False),
    )
    bot._gap_ledger = GapLedger(task_id="t-storm")

    artifact = bot._storm_review()

    assert artifact["status"] == "ok"
    assert artifact["gap_needs_recorded"] == 2
    needs = bot._gap_ledger.needs_by_stage("storm_review")
    assert len(needs) == 2
    assert all(n.status == "deferred" and n.reason == "advise_only" for n in needs)
    saved = bot._state_store.load_artifact("gap_ledger")
    assert saved["needs"][0]["source_stage"] == "storm_review"


def test_storm_review_ledger_failure_does_not_block(tmp_path):
    bot, _ = _make_bot(
        tmp_path,
        cfg={"enable_storm_review": True},
        agent_call=lambda role, messages, **kwargs: json.dumps(
            _storm_questions(1), ensure_ascii=False),
    )
    bot._gap_ledger = None
    bot._gap_ledger_ref = lambda: None

    artifact = bot._storm_review()

    assert artifact["status"] == "ok"
    assert artifact["gap_needs_recorded"] == 0


def test_storm_review_batches_long_chapters_and_covers_all(tmp_path):
    chapters = [f"### 第{i}章\n" + ("正文内容" * 1200) for i in range(1, 5)]
    calls = []

    def agent_call(role, messages, **kwargs):
        calls.append(messages[0]["content"])
        return json.dumps(_storm_questions(2), ensure_ascii=False)

    bot, _ = _make_bot(
        tmp_path,
        cfg={"enable_storm_review": True},
        agent_call=agent_call,
    )
    bot.chapters_md = chapters

    artifact = bot._storm_review()

    assert artifact["status"] == "ok"
    assert artifact["batch_count"] == len(chapters)
    assert artifact["covered_chapters"] == len(chapters)
    assert len(calls) == len(chapters)
    assert all("章节范围" in prompt for prompt in calls)
