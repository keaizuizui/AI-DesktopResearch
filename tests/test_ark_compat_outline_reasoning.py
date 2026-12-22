# -*- coding: utf-8 -*-
"""Ark 测试环境兼容：大纲 dict 归一化、GPTR 报告 reasoning_effort 透传。"""
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "调研工具", ROOT / "third_party" / "gpt_researcher"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from config import SearchResult  # noqa: E402
from engine import FusionResearchBot  # noqa: E402


def _bare_bot(**attrs):
    bot = object.__new__(FusionResearchBot)
    bot.cfg = {}
    for key, value in attrs.items():
        setattr(bot, key, value)
    return bot


def test_normalize_outline_json_accepts_wrapped_dict_and_single_chapter():
    chapters = [
        {"title": "市场规模", "pages": 2, "thesis": "分析", "cases": 0, "tables": 1, "material_idxs": [1]},
        {"title": "竞争格局", "pages": 2, "thesis": "分析", "cases": 0, "tables": 0, "material_idxs": [1]},
    ]
    assert FusionResearchBot._normalize_outline_json(chapters) == chapters
    assert FusionResearchBot._normalize_outline_json({"chapters": chapters}) == chapters
    assert FusionResearchBot._normalize_outline_json({"outline": chapters}) == chapters
    assert FusionResearchBot._normalize_outline_json({"data": chapters}) == chapters
    assert FusionResearchBot._normalize_outline_json(chapters[0]) == [chapters[0]]
    assert FusionResearchBot._normalize_outline_json({"other": chapters}) == chapters
    assert FusionResearchBot._normalize_outline_json("bad") == "bad"
    # 无 title 的对象/章节不得被接受为章节，交给调用方重试/回退。
    no_title = {"pages": 2, "thesis": "分析", "material_idxs": [1]}
    assert FusionResearchBot._normalize_outline_json(no_title) == no_title
    assert FusionResearchBot._normalize_outline_json({"chapters": [no_title]}) == {"chapters": [no_title]}


def test_outline_accepts_dict_wrapped_chapters_without_fallback(tmp_path):
    def fake_agent_call(role, messages, **kwargs):
        return json.dumps({"chapters": [
            {"title": "市场规模", "pages": 2, "thesis": "分析本地素材",
             "cases": 0, "tables": 1, "material_idxs": [1]},
            {"title": "竞争格局", "pages": 2, "thesis": "分析竞争",
             "cases": 0, "tables": 0, "material_idxs": [1]},
        ]}, ensure_ascii=False)

    bot = _bare_bot(
        cfg={"output_dir": str(tmp_path), "gptr_skeleton_enabled": False, "max_pages": 6},
        all_materials=[SearchResult(
            title="华泰证券《无糖茶》", url="https://example.com/a",
            content="无糖茶市场规模100亿元")],
        refined_task="无糖茶调研", raw_task="无糖茶调研",
        _gptr_skeleton_report="",
        _agent_call=fake_agent_call,
    )
    outline = bot.assess_materials_and_emerge_outline()
    titles = [ch.get("title") for ch in outline["chapters"]]
    assert titles == ["市场规模", "竞争格局"]


def test_worker_accepts_reasoning_effort_none():
    from gptr_service.core.worker import research_param_overrides
    assert research_param_overrides({"reasoning_effort": "none"}) == {"reasoning_effort": "none"}


def test_vendored_gptr_supports_ark_reasoning_effort():
    from gpt_researcher.llm_provider.generic.base import SUPPORT_REASONING_EFFORT_MODELS
    from gpt_researcher.utils.llm import normalize_reasoning_effort_for_model
    assert "deepseek-v4.1-flash" in SUPPORT_REASONING_EFFORT_MODELS
    assert normalize_reasoning_effort_for_model("deepseek-v4.1-flash", "none") == "none"
    assert normalize_reasoning_effort_for_model("o3-mini", "none") == "low"
    assert normalize_reasoning_effort_for_model("o3-mini", "high") == "high"


def test_generate_report_passes_reasoning_effort(monkeypatch):
    from gpt_researcher.actions import report_generation
    from gpt_researcher.utils.enum import Tone

    captured = {}

    async def fake_create(**kwargs):
        captured.update(kwargs)
        return "report-body"

    monkeypatch.setattr(report_generation, "create_chat_completion", fake_create)
    cfg = SimpleNamespace(
        smart_llm_model="deepseek-v4.1-flash", smart_llm_provider="openai",
        smart_token_limit=6000, llm_kwargs={}, reasoning_effort="none",
        report_format="markdown", total_words=100, language="chinese")
    out = asyncio.run(report_generation.generate_report(
        query="q", context="ctx", agent_role_prompt="role",
        report_type="research_report", tone=Tone.Objective,
        report_source="web", websocket=None, cfg=cfg))
    assert out == "report-body"
    assert captured["reasoning_effort"] == "none"
    assert captured["max_tokens"] == 6000

    captured.clear()
    cfg.reasoning_effort = None
    asyncio.run(report_generation.generate_report(
        query="q", context="ctx", agent_role_prompt="role",
        report_type="research_report", tone=Tone.Objective,
        report_source="web", websocket=None, cfg=cfg))
    assert captured["reasoning_effort"] == "medium"

    # 调用方显式传入 reasoning_effort 时优先，且不得触发重复关键字 TypeError。
    captured.clear()
    asyncio.run(report_generation.generate_report(
        query="q", context="ctx", agent_role_prompt="role",
        report_type="research_report", tone=Tone.Objective,
        report_source="web", websocket=None, cfg=cfg, reasoning_effort="high"))
    assert captured["reasoning_effort"] == "high"
