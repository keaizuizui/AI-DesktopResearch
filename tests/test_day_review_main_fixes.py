#!/usr/bin/env python3
"""日审查主提交修复的离线回归测试。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for _p in (str(ROOT), str(RESEARCH_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import config as desktop_config  # noqa: E402
from shared.orchestration.store import JsonlLayerStore  # noqa: E402

SECRET = "sk-abcdefghijklmnopqrstuvwxyz123456"


def test_load_config_ignores_persisted_confirm_ultra_spend(monkeypatch, tmp_path):
    cfg_path = tmp_path / "research_config.json"
    cfg_path.write_text(json.dumps({
        "confirm_ultra_spend": True,
        "max_pages": 30,
    }), encoding="utf-8")
    monkeypatch.setattr(desktop_config, "get_config_path", lambda: str(cfg_path))
    loaded = desktop_config.load_config()
    assert loaded["max_pages"] == 30
    assert not loaded.get("confirm_ultra_spend")


def test_save_config_strips_confirm_ultra_spend(monkeypatch, tmp_path):
    cfg_path = tmp_path / "research_config.json"
    monkeypatch.setattr(desktop_config, "get_config_path", lambda: str(cfg_path))
    assert desktop_config.save_config({
        "confirm_ultra_spend": True,
        "max_pages": 40,
        "llm_api_key": "",
        "search_api_key": "",
        "bocha_api_key": "",
    }) is True
    saved = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert "confirm_ultra_spend" not in saved
    assert saved["max_pages"] == 40


def test_layer_store_scrubs_query_in_events_and_merged_records(tmp_path):
    store = JsonlLayerStore(tmp_path, flush_every=1, task_id="t1", plan_id="p1")
    store.append_event("ss_1", {
        "call_id": "c_1",
        "query": f"研究任务 {SECRET}",
    })
    store.flush()
    events_text = store.events_path.read_text(encoding="utf-8")
    assert SECRET not in events_text
    assert "研究任务" in events_text

    bucket = {}
    JsonlLayerStore._accept_raw(bucket, {
        "call_id": "c_2",
        "query": f"历史查询 {SECRET}",
    })
    assert SECRET not in bucket["c_2"]["query"]
    assert "历史查询" in bucket["c_2"]["query"]
