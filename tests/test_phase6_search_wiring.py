#!/usr/bin/env python3
"""Phase 6 桌面配置与搜索接线离线测试。"""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for _p in (str(ROOT), str(RESEARCH_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import config as desktop_config  # noqa: E402
import search as desktop_search  # noqa: E402
from shared.planning.brief_translator import GPTR_BRIEF_PREFIX  # noqa: E402


def _adapter_cfg(**overrides):
    cfg = {
        "plan_model": "deepseek-flash",
        "write_model": "deepseek-flash",
        "llm_api_key": "synthetic-llm-key",
        "llm_base_url": "https://stub.invalid/v1",
        "language": "chinese",
        "max_search_results": 5,
        "search_provider": "deepseek",
        "search_api_key": "synthetic-search-key",
        "report_type": "research_report",
        "report_tone": "Objective",
        "gptr_task_timeout": 5,
    }
    cfg.update(overrides)
    return cfg


def test_default_config_phase6_switches_are_off():
    assert desktop_config.DEFAULT_CONFIG["gptr_brief_translation_enabled"] is False
    assert desktop_config.DEFAULT_CONFIG["gptr_tail_governance_enabled"] is False
    assert desktop_config.DEFAULT_CONFIG["gptr_brief_max_chars"] == 1500


def test_default_config_gptr_report_and_research_params():
    assert desktop_config.DEFAULT_CONFIG["report_type"] == "research_report"
    assert desktop_config.DEFAULT_CONFIG["report_tone"] == "Objective"
    assert desktop_config.DEFAULT_CONFIG["gptr_report_format"] == "markdown"
    assert desktop_config.DEFAULT_CONFIG["gptr_report_source"] == "web"
    assert desktop_config.DEFAULT_CONFIG["gptr_max_iterations"] == 3
    assert desktop_config.DEFAULT_CONFIG["gptr_max_subtopics"] == 3
    assert desktop_config.DEFAULT_CONFIG["gptr_deep_research_breadth"] == 3
    assert desktop_config.DEFAULT_CONFIG["gptr_deep_research_depth"] == 2
    assert desktop_config.DEFAULT_CONFIG["gptr_deep_research_concurrency"] == 4
    assert desktop_config.DEFAULT_CONFIG["gptr_temperature"] == 0.4
    assert desktop_config.DEFAULT_CONFIG["gptr_reasoning_effort"] == "medium"


def test_gptr_request_config_carries_research_params():
    adapter = desktop_search.GPTRResearcherAdapter(
        _adapter_cfg(
            gptr_report_format="apa",
            gptr_report_source="web",
            gptr_max_iterations=5,
            gptr_max_subtopics=4,
            gptr_deep_research_breadth=6,
            gptr_deep_research_depth=3,
            gptr_deep_research_concurrency=2,
            gptr_temperature=0.2,
            gptr_reasoning_effort="high",
        ),
        SimpleNamespace(),
    )
    cfg = adapter._gptr_request_config()
    assert cfg["report_format"] == "apa"
    assert cfg["report_source"] == "web"
    assert cfg["max_iterations"] == 5
    assert cfg["max_subtopics"] == 4
    assert cfg["deep_research_breadth"] == 6
    assert cfg["deep_research_depth"] == 3
    assert cfg["deep_research_concurrency"] == 2
    assert cfg["temperature"] == 0.2
    assert cfg["reasoning_effort"] == "high"


def test_build_enriched_query_preserves_research_brief_prefix():
    brief = GPTR_BRIEF_PREFIX + "\n" + "研究目标：了解无糖茶市场。\n" + "必须回答的问题：\n" + "问题" * 900
    out = desktop_search._build_enriched_query(brief, "")
    assert out.startswith(GPTR_BRIEF_PREFIX)
    assert len(out) == 1500
    assert "研究目标" in out


def test_prepare_gptr_query_allows_brief_and_scrubs_secret():
    adapter = desktop_search.GPTRResearcherAdapter(
        _adapter_cfg(), SimpleNamespace())
    brief = (
        GPTR_BRIEF_PREFIX + "\n研究目标：了解市场。\n"
        "密钥样例：sk-abcdefghijklmnopqrstuvwxyz123456\n" + "数据" * 800
    )
    prepared = adapter._prepare_gptr_query(brief)
    assert prepared.startswith(GPTR_BRIEF_PREFIX)
    assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in prepared
    assert len(prepared) <= 1500


def test_default_config_gptr_custom_prompt_is_empty():
    assert desktop_config.DEFAULT_CONFIG["gptr_custom_prompt"] == ""


def test_gptr_request_config_custom_prompt_passthrough_and_limit():
    adapter = desktop_search.GPTRResearcherAdapter(
        _adapter_cfg(gptr_custom_prompt="  只输出三章要点  "), SimpleNamespace())
    cfg = adapter._gptr_request_config()
    assert cfg["custom_prompt"] == "只输出三章要点"
    # 三层 max_iterations 覆盖不应覆盖 custom_prompt。
    merged = adapter._gptr_request_config(5)
    assert merged["custom_prompt"] == "只输出三章要点"
    assert merged["max_iterations"] == 5

    long_adapter = desktop_search.GPTRResearcherAdapter(
        _adapter_cfg(gptr_custom_prompt="提" * 2500), SimpleNamespace())
    long_cfg = long_adapter._gptr_request_config()
    assert len(long_cfg["custom_prompt"]) == 2000
    assert long_cfg["custom_prompt"] == "提" * 2000


def test_gptr_request_config_custom_prompt_absent_when_empty():
    for value in ("", "   ", None):
        adapter = desktop_search.GPTRResearcherAdapter(
            _adapter_cfg(gptr_custom_prompt=value), SimpleNamespace())
        assert "custom_prompt" not in adapter._gptr_request_config()


def test_gptr_request_config_custom_prompt_with_custom_report_type():
    adapter = desktop_search.GPTRResearcherAdapter(
        _adapter_cfg(report_type="custom_report", gptr_custom_prompt="按对比表格输出"),
        SimpleNamespace())
    assert adapter._gptr_request_config()["custom_prompt"] == "按对比表格输出"


def test_gptr_request_config_custom_prompt_scrubs_secret():
    secret = "sk-abcdefghijklmnopqrstuvwxyz123456"
    adapter = desktop_search.GPTRResearcherAdapter(
        _adapter_cfg(gptr_custom_prompt=f"请参考 {secret} 写报告"), SimpleNamespace())
    sent = adapter._gptr_request_config()["custom_prompt"]
    assert secret not in sent
    assert "***REDACTED***" in sent


def test_gptr_request_config_only_adds_return_artifacts_when_enabled():
    off = desktop_search.GPTRResearcherAdapter(
        _adapter_cfg(), SimpleNamespace())
    assert "return_artifacts" not in off._gptr_request_config()

    on = desktop_search.GPTRResearcherAdapter(
        _adapter_cfg(gptr_tail_governance_enabled=True), SimpleNamespace())
    assert on._gptr_request_config()["return_artifacts"] is True


def test_research_round_failure_resets_stale_last_meta():
    adapter = desktop_search.GPTRResearcherAdapter(
        _adapter_cfg(), SimpleNamespace())
    adapter.last_meta = {
        "gptr_task_id": "stale",
        "artifacts": {"visited_urls": ["https://stale.example/x"]},
    }

    class BoomClient:
        async def submit_with_meta(self, query, **kwargs):
            raise RuntimeError("boom")

    adapter._get_gptr_client = lambda: BoomClient()
    with pytest.raises(RuntimeError):
        asyncio.run(adapter._research_round("普通查询"))
    assert adapter.last_meta == {}


def test_research_round_uses_1500_cap_for_brief_query(monkeypatch):
    adapter = desktop_search.GPTRResearcherAdapter(
        _adapter_cfg(), SimpleNamespace())

    class FakeClient:
        def __init__(self):
            self.queries = []

        async def submit_with_meta(self, query, **kwargs):
            self.queries.append(query)
            return "R" * 250, {"gptr_task_id": "gt_1", "gptr_session_id": ""}

    fake = FakeClient()
    adapter._get_gptr_client = lambda: fake
    brief = GPTR_BRIEF_PREFIX + "\n" + "研究目标：了解市场。\n" + "问题" * 800
    report = asyncio.run(adapter._research_round(brief))
    assert report.startswith("RRR")
    assert len(fake.queries) == 1
    assert fake.queries[0].startswith(GPTR_BRIEF_PREFIX)
    assert len(fake.queries[0]) == 1500
