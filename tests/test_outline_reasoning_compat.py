# -*- coding: utf-8 -*-
"""大纲 dict 归一化、报告 reasoning_effort 透传与章节补引兼容测试。"""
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
import engine as desktop_engine  # noqa: E402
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


def test_vendored_gptr_supports_reasoning_effort_models():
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


def test_backfill_chapter_citations_only_unique_material():
    m1 = SearchResult(title="A", url="https://a", content="2025年固态电池出货31.7GWh，同比增长272%。")
    m2 = SearchResult(title="B", url="https://b", content="行业渗透率约4.1%。")
    bot = _bare_bot(all_materials=[m1, m2], _chapter_ref_material_limit=2)
    tm = [
        {"meta": {"material_id": m1.material_id, "title": m1.title, "content": m1.content}},
        {"meta": {"material_id": m2.material_id, "title": m2.title, "content": m2.content}},
    ]
    text = (
        "### 市场规模\n\n"
        "2025年固态电池出货31.7GWh，同比增长272%。\n"
        "行业渗透率约4.1%。\n"
        "行业平均良率约85%。\n"
        "已有引用31.7GWh[1]。\n"
        "| 指标 | 31.7GWh |\n"
    )
    out = bot._backfill_chapter_citations(text, tm)
    assert "同比增长272%[1]。" in out
    assert "行业渗透率约4.1%[2]。" in out
    assert "行业平均良率约85%。" in out
    assert "已有引用31.7GWh[1]。" in out
    assert "| 指标 | 31.7GWh[1] |" in out


def test_quantity_with_extra_unit_not_truncated_as_currency():
    from shared.claim_ledger import ClaimLedger, extract_claims_from_llm
    claims = extract_claims_from_llm(
        "项目规划产能1万吨，厂房面积1万平方米，投资1万元。",
        writer="test.unit", ledger=ClaimLedger(), materials=[], max_claims=10)
    values = [c.value for c in claims]
    assert "1万" not in values
    assert "1万元" in values


def test_resource_report_batch_tables_parse_specific_sources():
    text = """# 报告
### 批次 1/5：pb_abc｜行业基本面
| 序号 | 文献 | 覆盖查询 | 可信度 | 关键数据 |
|---|---|---|---|---|
| 1-1 | [蓝皮书报道](https://china-mcc.com/news_show-34280.html#1) | Q1/Q3 | 高（转引财联社） | 2026 出货 11.4GWh |
| 1-2 | [SMM 快讯](https://news.smm.cn/live/detail/X#1) | Q1 | 中高 | 中试线良率>90% |
"""
    payload = desktop_engine._parse_gptr_resource_sources(text)
    sources = payload["sources"]
    assert len(sources) == 2
    titles = [s["title"] for s in sources]
    assert "蓝皮书报道" in titles and "SMM 快讯" in titles
    assert not any(t.startswith("批次") for t in titles)
    first = next(s for s in sources if s["title"] == "蓝皮书报道")
    assert first["reliability"] == "高"
    assert first["reliability_score"] == 3.0
    assert "Q1" in first["relevance"]
    assert "11.4GWh" in first["contribution"]


def test_resource_report_link_block_parses_specific_sources():
    text = """# 报告
### 批次1（pb_abc）宏观层：行业基本面
**1. 三个皮匠报告《固态电池的发展现状》** — [sgpjbg.com](https://www.sgpjbg.com/searchtag/27439918.html#1)
该页提供基础数据锚点：2025年装车31.7GWh。
**2. 共研网《2026年中国固态电池市场》** — [gonyn.com](https://gonyn.com/news/1964096.html#1)
提供产能口径辨析。
"""
    payload = desktop_engine._parse_gptr_resource_sources(text)
    sources = payload["sources"]
    assert len(sources) == 2
    titles = [s["title"] for s in sources]
    assert any("三个皮匠" in t for t in titles)
    assert any("共研网" in t for t in titles)
    assert not any(t.startswith("批次") for t in titles)
    assert desktop_engine._gptr_resource_badge({"reliability": "高（学术综述）"}) == "高"
    assert desktop_engine._gptr_resource_badge({"reliability": "中高"}) == "中高"
