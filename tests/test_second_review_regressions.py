#!/usr/bin/env python3
"""第二轮合并审查发现的恢复/引用/缓存边界回归。"""

import asyncio
import os
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "调研工具"))

from config import SearchResult
from engine import FusionResearchBot, ResearchState
from task_state import TaskStateStore


def make_bot(tmp_path, task_id="research_second_review"):
    store = TaskStateStore(str(tmp_path), task_id, task_text="原题", config={})
    bot = object.__new__(FusionResearchBot)
    bot._state_store = store
    bot.state = ResearchState(search_budget=10)
    bot.cfg = {}
    bot.all_materials = []
    bot.chapters_md = []
    bot.outline = {"chapters": [{"title": "第一章", "material_idxs": []}]}
    bot.memory = SimpleNamespace(clear=lambda: None, add_fast=lambda x: None)
    bot.route_config = {}
    bot._report_claim_count = 0
    bot._synthesizer = SimpleNamespace(claim_ledger=None)
    bot.event_log = None
    bot._quality_gate = None
    bot.delivery_required = False
    bot.output_only_resume = False
    bot._task_id = ""
    bot._stage_retries = 0
    bot._material_assessment = {}
    bot.raw_task = "原题"
    bot.refined_task = "原题"
    bot.plan_text = ""
    bot.plan_directions = []
    bot.plan_core_questions = []
    bot.plan_coverage = {}
    bot.search_batches = []
    bot.zero_draft = ""
    bot.report_title = "报告"
    return bot, store


def test_regular_pipeline_v15_done_is_not_v15_mode(tmp_path):
    bot, store = make_bot(tmp_path)
    store.begin_stage("v15")
    store.finish_stage("v15")
    store.data["pipeline_mode"] = "regular"
    store._save()

    assert bot._should_enter_v15_on_resume() is False


def test_explicit_completed_v15_marker_is_recognized(tmp_path):
    bot, store = make_bot(tmp_path, "research_v15_marker")
    store.begin_stage("v15")
    store.finish_stage("v15")
    store.data["pipeline_mode"] = "v15"
    store._save()

    assert bot._should_enter_v15_on_resume() is True


def test_restore_prefers_latest_chapter_files_over_stale_pipeline(tmp_path):
    bot, store = make_bot(tmp_path, "research_chapter_recovery")
    for stage in ("v15", "writing"):
        store.begin_stage(stage)
        store.finish_stage(stage)
    latest = ["### 第一章\n\n最终质量修订100亿元[1]。"]
    store.save_chapters(latest)
    store.save_artifact("pipeline", {"chapters_md": ["旧稿"]})

    bot._restore_from_state()

    assert bot.chapters_md == latest


def test_restore_reads_all_v15_chapters_without_writing_stage(tmp_path):
    bot, store = make_bot(tmp_path, "research_v15_chapters")
    store.begin_stage("v15")
    store.finish_stage("v15")
    store.save_chapters(["第一章", "第二章", "附录"])

    chapters = bot._load_persisted_chapters()
    assert chapters == ["第一章", "第二章", "附录"]


def test_budget_snapshot_after_search_survives_older_pipeline(tmp_path):
    bot, store = make_bot(tmp_path, "research_budget_crash")
    store.save_artifact("pipeline", {
        "search_budget": 5, "search_spent": 15, "search_budget_limit": 20,
    })
    bot.state.search_spent = 15
    bot.state.search_budget = 5
    bot.state.reserve_budget(5)
    bot._persist_budget_state()

    restored, _ = make_bot(tmp_path, "research_budget_crash")
    restored._restore_from_state()

    assert restored.state.search_spent == 20
    assert restored.state.search_budget == 0


def test_unknown_material_id_is_preserved_when_normalizing(tmp_path):
    bot, _ = make_bot(tmp_path, "research_unknown_id")
    bot.outline["chapters"][0]["material_idxs"] = ["mat_missing", "1", 2]
    bot.all_materials = [SearchResult(url="https://a", content="a")]

    bot._normalize_outline_material_refs()

    refs = bot.outline["chapters"][0]["material_idxs"]
    assert "mat_missing" in refs
    assert bot.all_materials[0].material_id in refs


def test_append_same_cached_material_twice_only_ingests_once(tmp_path):
    bot, _ = make_bot(tmp_path, "research_duplicate_material")
    added = []
    bot.memory = SimpleNamespace(add_fast=lambda items: added.extend(items))
    material = SearchResult(url="https://same", title="same", content="100亿元")

    first = bot._append_materials([material])
    second = bot._append_materials([material])

    assert first == [material]
    assert second == []
    assert len(bot.all_materials) == 1
    assert len(added) == 1


def test_sparse_chapter_manifest_preserves_real_indices(tmp_path):
    bot, store = make_bot(tmp_path, "research_sparse_chapters")
    store.save_text("chapters/01.md", "第一章正文")
    store.save_text("chapters/03.md", "第三章正文")
    store.save_artifact("chapter_manifest", {"chapters": [
        {"index": 0, "file": "chapters/01.md"},
        {"index": 2, "file": "chapters/03.md"},
    ]})

    assert bot._load_persisted_chapters() == ["第一章正文", "", "第三章正文"]


def test_sparse_manifest_missing_file_fails_instead_of_shifting_chapters(tmp_path):
    bot, store = make_bot(tmp_path, "research_sparse_missing")
    store.save_text("chapters/03.md", "第三章正文")
    store.save_artifact("chapter_manifest", {"chapters": [
        {"index": 0, "file": "chapters/01.md"},
        {"index": 2, "file": "chapters/03.md"},
    ]})

    with pytest.raises(RuntimeError, match="01.md"):
        bot._load_persisted_chapters()


def test_legacy_sparse_chapters_without_manifest_keep_later_files(tmp_path):
    bot, store = make_bot(tmp_path, "research_legacy_sparse")
    store.save_text("chapters/01.md", "第一章正文")
    store.save_text("chapters/03.md", "第三章正文")

    assert bot._load_persisted_chapters() == ["第一章正文", "", "第三章正文"]


def test_concurrent_material_appends_are_atomic_and_saved_once_per_batch(tmp_path):
    bot, _ = make_bot(tmp_path, "research_concurrent_materials")
    ingested = []
    ingest_lock = threading.Lock()

    def add_fast(items):
        # 故意扩大竞态窗口；若追加过程没有整体锁，URL 会重复入库。
        time.sleep(0.02)
        with ingest_lock:
            ingested.extend(items)

    saved = []
    bot.memory = SimpleNamespace(add_fast=add_fast)
    bot._save_materials = lambda: saved.append(len(bot.all_materials))
    material = SearchResult(url="https://same", title="same", content="100亿元")

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(bot._append_materials, [[material] for _ in range(6)]))

    assert sum(len(items) for items in results) == 1
    assert len(bot.all_materials) == 1
    assert len(ingested) == 1
    assert saved == [1]


def test_incomplete_skeleton_resets_downstream_stages_and_reruns_generation(tmp_path):
    bot, store = make_bot(tmp_path, "research_skeleton_incomplete")
    store.begin_stage("skeleton")
    store.finish_stage("skeleton")
    for stage in ("outline_confirm", "writing", "quality", "output"):
        store.begin_stage(stage)
        store.finish_stage(stage)
    store.save_artifact("pipeline", {"outline": {"chapters": []}, "zero_draft": ""})
    bot._restore_from_state()
    rerun = []

    async def scenario():
        async def run_stage(name, fn, critical=True):
            rerun.append(name)
            if name == "skeleton":
                fn()
            return None

        bot._run_stage = run_stage
        bot._step_prepare_task = lambda task: task
        bot._step_v15_deep_mode = lambda task: False
        bot._step_clarify = lambda task: None
        bot._step_setup_search_matrix = lambda: None
        bot._step_generate_plan = lambda task: None
        bot._step_confirm_plan = lambda: None
        bot._step_deep_search = AsyncMock()
        bot._step_gap_detection = lambda: None
        bot._step_outline_iteration = lambda: {"chapters": [{"title": "新大纲"}]}
        bot._step_skeleton_generation = lambda *args: setattr(
            bot, "outline", {"chapters": [{"title": "新大纲"}]})
        bot._step_outline_interaction = lambda assessment: None
        bot._step_write_and_polish = lambda: None
        bot._step_quality_check = lambda: None
        bot._step_output_to_gui = lambda: None
        bot._finish_engine_run = lambda: None
        bot._normalize_outline_material_refs = lambda: None
        bot._recover_report_claims_if_needed = lambda: 0
        await bot.run("原题")

    asyncio.run(scenario())

    assert store.is_stage_done("skeleton") is False
    assert store.is_stage_done("writing") is False
    assert "skeleton" in rerun
    assert "writing" in rerun


def test_completed_status_does_not_force_output_only_when_writing_was_reset(tmp_path):
    bot, store = make_bot(tmp_path, "research_completed_writing_reset")
    for stage in ("skeleton", "outline_confirm", "writing", "quality", "output"):
        store.begin_stage(stage)
        store.finish_stage(stage)
    store.data["status"] = "completed"
    store.data["pipeline_mode"] = "regular"
    store.reset_stage("writing")
    store.data["status"] = "completed"
    store._save()
    store.save_artifact("pipeline", {
        "outline": {"chapters": [{"title": "新大纲"}]},
        "outline_hash": bot._outline_version(),
        "chapters_md": ["### 旧大纲\n\n旧正文"],
    })
    bot.cfg["resume_task_id"] = store.task_id
    bot._restore_from_state()
    calls = []

    async def scenario():
        async def run_stage(name, fn, critical=True):
            calls.append(name)
            if name in ("skeleton", "writing", "quality", "output"):
                result = fn()
                if asyncio.iscoroutine(result):
                    await result
            return None

        bot._run_stage = run_stage
        bot._step_prepare_task = lambda task: task
        bot._step_v15_deep_mode = lambda task: False
        bot._step_clarify = lambda task: None
        bot._step_setup_search_matrix = lambda: None
        bot._step_generate_plan = lambda task: None
        bot._step_confirm_plan = lambda: None
        bot._step_deep_search = AsyncMock()
        bot._step_gap_detection = lambda: None
        bot._step_outline_iteration = lambda: {"chapters": [{"title": "新大纲"}]}
        bot._step_skeleton_generation = lambda *args: None
        bot._step_outline_interaction = lambda assessment: None
        bot._step_write_and_polish = lambda: calls.append("write_fn")
        bot._step_quality_check = lambda: calls.append("quality_fn")
        bot._step_output_to_gui = lambda: None
        bot._finish_engine_run = lambda: None
        bot._normalize_outline_material_refs = lambda: None
        bot._recover_report_claims_if_needed = lambda: 0
        await bot.run("原题")

    asyncio.run(scenario())

    assert bot.output_only_resume is False
    assert "write_fn" in calls
    assert "quality_fn" in calls


def test_writing_done_with_stale_outline_hash_is_invalidated(tmp_path):
    bot, store = make_bot(tmp_path, "research_stale_outline_hash")
    store.begin_stage("writing")
    store.finish_stage("writing")
    store.save_artifact("pipeline", {
        "outline": {"chapters": [{"title": "新大纲"}]},
        "outline_hash": "old-hash",
        "chapters_md": ["### 旧大纲\n\n旧正文"],
    })
    bot._restore_from_state()

    assert store.is_stage_done("writing") is False
    assert bot.chapters_md == []


def test_legacy_outline_without_hash_cannot_rebadge_mismatched_chapters(tmp_path):
    bot, store = make_bot(tmp_path, "research_legacy_mismatched_outline")
    for stage in ("skeleton", "outline_confirm", "writing"):
        store.begin_stage(stage)
        store.finish_stage(stage)
    chapters = ["### 旧大纲\n\n旧正文内容"]
    store.save_chapters(chapters)
    store.save_artifact("pipeline", {
        "outline": {"chapters": [{"title": "新大纲"}]},
        "chapters_md": chapters,
    })
    bot._restore_from_state()

    assert store.is_stage_done("writing") is False
    assert bot.chapters_md == []


def test_half_reset_skeleton_without_hash_invalidates_stale_writing(tmp_path):
    bot, store = make_bot(tmp_path, "research_half_reset_no_hash")
    for stage in ("skeleton", "outline_confirm", "writing", "quality", "output"):
        store.begin_stage(stage)
        store.finish_stage(stage)
    store.reset_stage("skeleton")
    store.reset_stage("outline_confirm")
    store.save_artifact("pipeline", {"outline": {"chapters": []}})

    bot._restore_from_state()

    assert store.is_stage_done("writing") is False
    assert store.is_stage_done("quality") is False
    assert store.is_stage_done("output") is False
    assert bot.chapters_md == []


def test_atomic_stage_reset_covers_all_downstream_stages_once(tmp_path):
    bot, store = make_bot(tmp_path, "research_atomic_reset")
    for stage in ("skeleton", "outline_confirm", "writing", "quality", "output"):
        store.begin_stage(stage)
        store.finish_stage(stage)
    calls = []
    real_save = store._save

    def counting_save():
        calls.append(1)
        return real_save()

    store._save = counting_save
    store.invalidate_stages_from("skeleton", reason="骨架现场不完整")

    assert len(calls) == 1
    for stage in ("skeleton", "outline_confirm", "writing", "quality", "output"):
        assert store.is_stage_done(stage) is False


def test_citation_attribution_and_sentence_final_reference():
    from shared.claim_ledger import ClaimLedger, extract_claims_from_llm

    materials = [SearchResult(url="https://a", title="A", content="营收100亿元")]
    for sentence in ("根据资料[1]，营收100亿元。", "据行业报告[1]，营收100亿元。",
                     "营收100亿元。[1]"):
        ledger = ClaimLedger(project_id="citation_regression")
        claims = extract_claims_from_llm(
            sentence, "w", ledger=ledger, materials=materials)
        assert claims, sentence
        assert claims[0].status.value == "supported", (sentence, claims[0].meta)


def test_stable_id_without_claim_value_does_not_crash():
    from shared.claim_ledger import _claim_source_from_citation

    material = SearchResult(url="https://a", content="x")
    idx, source, *_ = _claim_source_from_citation(
        f"证据[{material.material_id}]", [material])
    assert source == "https://a"


def test_shared_cache_preserves_source_order():
    from shared.search.manager import SearchManager

    assert SearchManager._cache_context(["a", "b"], 3, "B")["sources"] == ["a", "b"]
    assert SearchManager._cache_context(["b", "a"], 3, "B")["sources"] == ["b", "a"]


def test_task_state_save_rechecks_state_path(tmp_path):
    if not hasattr(os, "symlink"):
        pytest.skip("symlink unsupported")
    bot, store = make_bot(tmp_path, "research_symlink_state")
    outside = tmp_path / "outside"
    outside.mkdir()
    task_real = Path(store.task_dir)
    renamed = task_real.with_name("real-task-dir")
    task_real.rename(renamed)
    try:
        task_real.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("当前 Windows 账户无创建符号链接权限；安全断言未执行")
        raise

    with pytest.raises(ValueError):
        store.begin_stage("search")
    assert not (outside / "task.json").exists()


def test_undefined_names_in_search_adapters_are_fixed():
    import typing
    import shared.search.adapters as adapters

    assert "os" in vars(adapters)
    hints = typing.get_type_hints(adapters.MeiliAdapter.index_documents_any)
    assert hints["docs"] == typing.List[typing.Dict]


def test_config_encryption_failure_path_does_not_raise_undefined_name():
    from config import encrypt_api_key

    # 长度 >50 且不是合法 Fernet 密文，会进入“尝试解密失败”的分支。
    encrypted = encrypt_api_key("x" * 60)
    assert encrypted
