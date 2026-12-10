#!/usr/bin/env python3
"""第二轮合并审查发现的恢复/引用/缓存边界回归。"""

import os
import sys
import tempfile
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
    task_real.symlink_to(outside, target_is_directory=True)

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
