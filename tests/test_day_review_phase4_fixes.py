#!/usr/bin/env python3
"""日审查 Phase 4 修复的离线回归测试（P2-1/P2-2/P2-4/P2-5/P2-6）。"""
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for _p in (str(ROOT), str(RESEARCH_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import engine  # noqa: E402
from shared.gap_ledger import GapLedger  # noqa: E402
from shared.observability.usage_ledger import UsageLedger  # noqa: E402

SECRET = "sk-abcdefghijklmnopqrstuvwxyz123456"


class FakeStore:
    def __init__(self, artifacts=None):
        self.artifacts = dict(artifacts or {})
        self.saved = []

    def load_artifact(self, name):
        return self.artifacts.get(name)

    def save_artifact(self, name, data):
        self.artifacts[name] = data
        self.saved.append(name)


def _bot(**attrs):
    bot = object.__new__(engine.FusionResearchBot)
    for k, v in attrs.items():
        setattr(bot, k, v)
    return bot


def test_finalize_gap_ledger_mark_resolved_does_not_typeerror():
    ledger = GapLedger(task_id="t1")
    need = ledger.add_need("final_gap", gap="缺数据", suggested_query="补搜")
    ledger.attach_materials(need.need_id, ["mat_1"])
    store = FakeStore()
    bot = _bot(
        _gap_ledger=ledger,
        _state_store=store,
        all_materials=[SimpleNamespace(material_id="mat_1")],
        outline={},
        chapter_materials={},
        chapters_md=["正文引用 [1]"],
        _chapter_ref_material_limit=1,
        _gap_ledger_enabled=lambda: True,
    )
    bot._save_gap_ledger = lambda: store.save_artifact("gap_ledger", ledger.to_dict())
    bot._finalize_gap_ledger()
    saved = store.artifacts["gap_ledger"]
    item = saved["needs"][0]
    assert item["status"] == "resolved"
    assert item["consumed"] is True
    assert item["need_id"] == need.need_id


def test_finalize_gap_ledger_does_not_map_old_out_of_range_ref_to_new_material():
    ledger = GapLedger(task_id="t1")
    need = ledger.add_need("final_gap", gap="缺数据", suggested_query="补搜")
    ledger.attach_materials(need.need_id, ["mat_new"])
    store = FakeStore()
    bot = _bot(
        _gap_ledger=ledger,
        _state_store=store,
        all_materials=[
            SimpleNamespace(material_id="mat_old"),
            SimpleNamespace(material_id="mat_new"),
        ],
        outline={},
        chapter_materials={},
        chapters_md=["旧正文越界引用 [2]"],
        _chapter_ref_material_limit=1,
    )
    bot._save_gap_ledger = lambda: store.save_artifact("gap_ledger", ledger.to_dict())
    bot._finalize_gap_ledger()
    item = store.artifacts["gap_ledger"]["needs"][0]
    assert item["status"] == "deferred"
    assert item["reason"] == "not_consumed"
    assert item["consumed"] is False


def test_deferred_not_consumed_resolves_only_after_consumed():
    ledger = GapLedger(task_id="t1")
    need = ledger.add_need("chapter_expand", gap="章节素材不足", suggested_query="补搜")
    ledger.mark_deferred(need.need_id, reason="not_consumed",
                         material_ids=["mat_2"])
    store = FakeStore()
    bot = _bot(
        _gap_ledger=ledger,
        _state_store=store,
        all_materials=[SimpleNamespace(material_id="mat_1"),
                       SimpleNamespace(material_id="mat_2")],
        outline={},
        chapter_materials={},
        chapters_md=["改写正文引用 [2]"],
        _chapter_ref_material_limit=2,
    )
    bot._save_gap_ledger = lambda: store.save_artifact("gap_ledger", ledger.to_dict())
    bot._finalize_gap_ledger()
    item = store.artifacts["gap_ledger"]["needs"][0]
    assert item["status"] == "resolved"
    assert item["consumed"] is True


def test_gap_ledger_to_dict_scrubs_secret_text():
    ledger = GapLedger(task_id="t1")
    need = ledger.add_need(
        "final_gap", gap=f"缺口 {SECRET}",
        suggested_query=f"查询 {SECRET}",
    )
    ledger.mark_deferred(need.need_id, reason=f"失败 {SECRET}")
    payload = ledger.to_dict()
    raw = str(payload)
    assert SECRET not in raw
    item = payload["needs"][0]
    assert "缺口" in item["gap"]
    assert "查询" in item["suggested_query"]


def test_save_usage_ledger_does_not_overwrite_existing_on_output_only_resume():
    existing = {"schema": "usage_ledger.v1", "task_id": "t1", "marker": "keep"}
    store = FakeStore({"usage_ledger": existing})
    bot = _bot(
        cfg={"usage_ledger_enabled": True},
        _state_store=store,
        _usage_ledger=UsageLedger(task_id="t1"),
        _search_tracer=None,
        state=SimpleNamespace(search_budget=5, search_spent=0),
        output_only_resume=True,
    )
    bot._save_usage_ledger()
    assert store.artifacts["usage_ledger"] == existing
    assert "usage_ledger" not in store.saved
