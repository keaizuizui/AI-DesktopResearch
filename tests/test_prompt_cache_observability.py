# -*- coding: utf-8 -*-
"""提示词缓存可观测性（LLMCall 缓存字段 + usage_ledger 聚合）离线测试。"""

import json
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(RESEARCH_DIR) not in sys.path:
    sys.path.insert(0, str(RESEARCH_DIR))

import config as config_module  # noqa: E402
from config import LLMClient  # noqa: E402


class FakeCompletions:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)

    def create(self, **kwargs):
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _make_response(usage):
    return SimpleNamespace(
        choices=[SimpleNamespace(
            finish_reason="stop", message=SimpleNamespace(content="正文"))],
        usage=usage,
    )


def _make_client(outcomes):
    client = object.__new__(LLMClient)
    client.cfg = {"write_model": "write-model", "plan_model": "plan-model", "llm_api_key": ""}
    client._client = SimpleNamespace(
        chat=SimpleNamespace(completions=FakeCompletions(outcomes)))
    client._token_callback = None
    client._usage_callback = None
    return client


def _llm_events(caplog):
    events = []
    prefix = "[LLMCall] "
    for record in caplog.records:
        message = record.getMessage()
        if message.startswith(prefix):
            events.append(json.loads(message[len(prefix):]))
    return events


def test_llm_call_event_records_deepseek_prompt_cache_tokens(caplog):
    caplog.set_level(logging.DEBUG, logger="xiaozui")
    usage = SimpleNamespace(
        prompt_tokens=1000, completion_tokens=20, total_tokens=1020,
        prompt_cache_hit_tokens=900, prompt_cache_miss_tokens=100,
    )
    client = _make_client([_make_response(usage)])
    usage_events = []
    client._usage_callback = usage_events.append

    result = client.chat([{"role": "user", "content": "hi"}], role="writer")

    assert result == "正文"
    event = next(e for e in _llm_events(caplog) if e.get("status") == "success")
    assert event["prompt_cache_hit_tokens"] == 900
    assert event["prompt_cache_miss_tokens"] == 100
    assert usage_events[-1]["prompt_cache_hit_tokens"] == 900
    assert usage_events[-1]["prompt_cache_miss_tokens"] == 100


def test_llm_call_event_derives_cache_hit_from_openai_details(caplog):
    caplog.set_level(logging.DEBUG, logger="xiaozui")
    usage = SimpleNamespace(
        prompt_tokens=1000, completion_tokens=20, total_tokens=1020,
        prompt_tokens_details=SimpleNamespace(cached_tokens=250),
    )
    client = _make_client([_make_response(usage)])

    client.chat([{"role": "user", "content": "hi"}], role="writer")

    event = next(e for e in _llm_events(caplog) if e.get("status") == "success")
    assert event["prompt_cache_hit_tokens"] == 250
    assert event["prompt_cache_miss_tokens"] == 750


def test_llm_call_event_marks_cache_fields_missing_as_none(caplog):
    caplog.set_level(logging.DEBUG, logger="xiaozui")
    usage = SimpleNamespace(prompt_tokens=11, completion_tokens=7, total_tokens=18)
    client = _make_client([_make_response(usage)])

    client.chat([{"role": "user", "content": "hi"}], role="writer")

    event = next(e for e in _llm_events(caplog) if e.get("status") == "success")
    assert event["prompt_cache_hit_tokens"] is None
    assert event["prompt_cache_miss_tokens"] is None


def test_usage_ledger_aggregates_prompt_cache_hits_and_ratio():
    from shared.observability.usage_ledger import UsageLedger

    ledger = UsageLedger(task_id="t-cache")
    ledger.add_llm_call({
        "role": "writer", "model_role": "writer", "model": "deepseek-flash",
        "attempt": 1, "status": "success", "elapsed_ms": 100,
        "input_tokens": 1000, "output_tokens": 20, "total_tokens": 1020,
        "prompt_cache_hit_tokens": 900, "prompt_cache_miss_tokens": 100,
    })
    ledger.add_llm_call({
        "role": "writer", "model_role": "writer", "model": "deepseek-flash",
        "attempt": 1, "status": "success", "elapsed_ms": 80,
        "input_tokens": 500, "output_tokens": 10, "total_tokens": 510,
        "prompt_cache_hit_tokens": 300, "prompt_cache_miss_tokens": 200,
    })
    ledger.add_llm_call({
        "role": "planner", "model_role": "planner", "model": "deepseek-flash",
        "attempt": 1, "status": "success", "elapsed_ms": 50,
        "input_tokens": 100, "output_tokens": 10, "total_tokens": 110,
    })

    llm = ledger.to_dict()["llm"]
    assert llm["prompt_cache_hit_tokens_total"] == 1200
    assert llm["prompt_cache_miss_tokens_total"] == 300
    assert llm["prompt_cache_hit_ratio"] == 0.8
    writer = llm["by_role"]["writer"]
    assert writer["prompt_cache_hit_tokens_total"] == 1200
    assert writer["prompt_cache_hit_ratio"] == 0.8
    planner = llm["by_role"]["planner"]
    assert planner["prompt_cache_hit_tokens_total"] == "not_recorded"
    assert planner["prompt_cache_miss_tokens_total"] == "not_recorded"
    assert planner["prompt_cache_hit_ratio"] == "not_recorded"


def test_chapter_writer_sends_stable_rules_in_system():
    import engine as engine_module
    from config import AGENT_PROMPTS, SearchResult

    material = SearchResult(
        title="华泰证券《无糖茶》", url="https://example.com/a",
        content="无糖茶市场规模368.47亿元，东方树叶份额75%。", llm_score=6.0)
    captured = []

    def fake_agent_call(role, messages, **kwargs):
        if role == "writer":
            captured.append({
                "messages": messages,
                "system": kwargs.get("system"),
            })
        return "### 市场规模\n\n" + "无糖茶市场规模持续扩大。" * 40

    bot = object.__new__(engine_module.FusionResearchBot)
    bot.cfg = {
        "output_dir": ".",
        "max_pages": 3,
        "enable_expand_gap_fill": False,
        "enable_self_check_writing": False,
        "enable_ai_knowledge_fallback": False,
        "layered_semantic_supplement": False,
        "gptr_skeleton_enabled": False,
        "chapter_min_length_ratio": 0.1,
        "chapter_max_length_ratio": 5.0,
    }
    bot.outline = {"title": "报告", "chapters": [{
        "title": "市场规模", "pages": 1, "thesis": "",
        "cases": 0, "tables": 0, "points": ["无糖茶市场规模"],
        "material_idxs": [material.material_id],
    }]}
    bot.all_materials = [material]
    bot.chapters_md = []
    bot._cluster_reports = []
    bot.state = SimpleNamespace(search_budget=0, has_budget=lambda: False)
    bot._state_store = None
    bot.llm = None
    bot._persist_chapter = lambda idx, text: None
    bot._save_materials = lambda: None
    bot._save_gap_ledger = lambda: None
    bot._record_gap_need = lambda *a, **k: None
    bot._mark_gap_need = lambda *a, **k: None
    bot.global_context = SimpleNamespace(update_from_chapter=lambda *a, **k: None)
    bot._factcheck_chapter = lambda draft, title, idx: draft
    bot.critic_and_rewrite = lambda draft, title: draft
    bot._agent_call = fake_agent_call
    bot.memory = SimpleNamespace(
        get_by_ids=lambda refs: [{"meta": material.to_dict(), "text": "", "score": 1.0}])
    bot.write_chapters("")

    assert captured
    system = captured[0]["system"] or ""
    user = captured[0]["messages"][-1]["content"]
    # 稳定规则前缀全部进 system，与通用 writer 人设合并为同一可复用前缀
    assert "资深商业报告撰稿人" in system
    assert "【铁律】" in system
    assert "【引用规则】" in system
    assert "【资源信源】" in system
    assert "【自述素材】" in system
    assert "严禁在正文和表格中自行做算术" in system
    # user 仅保留章节变化内容
    assert "【章节标题】【市场规模】" in user
    assert "【素材列表】" in user
    assert "【本章目标】" in user
    assert "【引用规则】" not in user
    assert "【自述素材】" not in user
    assert AGENT_PROMPTS["writer"].splitlines()[0] in system
