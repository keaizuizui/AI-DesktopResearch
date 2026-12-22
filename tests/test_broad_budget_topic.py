# -*- coding: utf-8 -*-
"""广度模式修复回归：补搜预算语义 + 大纲主题锚定。"""

import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(RESEARCH_DIR))

import engine  # noqa: E402
import search as search_module  # noqa: E402
from config import SearchResult  # noqa: E402
from engine import FusionResearchBot, ResearchState  # noqa: E402
from search import SearchManager  # noqa: E402


class FakeAdapter:
    def __init__(self):
        self.calls = []
        self.lock = threading.Lock()

    def search(self, query, max_results=5):
        with self.lock:
            self.calls.append(query)
            n = len(self.calls)
        return [SearchResult(
            title=f"结果 {query}",
            url=f"https://example.com/broad/{n}",
            content=f"{query} 的离线正文",
        )]


@pytest.fixture(autouse=True)
def offline_search_guard(monkeypatch):
    class AllowGuard:
        def govern_search(self, query, agent_id="research"):
            return True, "", {}

    monkeypatch.setattr(search_module, "_SECURITY_AVAILABLE", True)
    monkeypatch.setattr(search_module, "get_security_guard", lambda: AllowGuard())
    monkeypatch.setattr(search_module.time, "sleep", lambda *_a, **_k: None)


def test_search_manager_exempt_vs_supplement_budget():
    state = ResearchState(search_budget=2)
    adapter = FakeAdapter()
    manager = SearchManager(
        {"enable_search_cache": False, "output_dir": "", "enable_browser_enhance": False},
        SimpleNamespace(available=False),
        budget=state,
    )
    manager.adapters = [adapter]
    manager.parallel_search = False

    with manager.supplement_budget_exempt():
        manager.multi_search(["主搜索甲", "主搜索乙", "主搜索丙"], max_results=1, workers=1)
    assert len(adapter.calls) == 3
    assert state.search_budget == 2
    assert state.search_spent == 0

    manager.multi_search(["补搜甲", "补搜乙", "补搜丙"], max_results=1, workers=1)
    assert len(adapter.calls) == 5, "补搜仍受预算约束：预算2只执行2条补搜"
    assert state.search_budget == 0
    assert state.search_spent == 2


def _make_outline_bot(materials, agent_call):
    bot = object.__new__(FusionResearchBot)
    bot.cfg = {"max_pages": 15}
    bot.refined_task = "分析中国无糖茶饮料市场主要品牌竞争格局与产品布局"
    bot.raw_task = bot.refined_task
    bot.topic_keywords = ["无糖茶", "品牌竞争", "产品布局", "茶饮料"]
    bot.all_materials = list(materials)
    bot._gptr_resource_sources = []
    bot._gptr_skeleton_report = ""
    bot._ensure_gptr_resource_sources = lambda: None
    bot._agent_call = agent_call
    return bot


def test_outline_prompt_anchors_topic_and_filters_unrelated_material():
    materials = [
        SearchResult(title="无糖茶竞争格局：东方树叶与三得利", url="https://a/1",
                     content="无糖茶品牌竞争与产品布局分析，东方树叶、三得利、康师傅市场份额。"),
        SearchResult(title="无糖茶渠道与产品布局", url="https://a/2",
                     content="无糖茶饮料产品布局与渠道结构。"),
        SearchResult(title="券商研报聚焦AI三主线，春季躁动节奏或偏后", url="https://a/3",
                     content="AI算力、机器人、AI应用三主线与市场节奏研判。"),
    ]
    captured = []
    good_outline = [
        {"title": "无糖茶竞争格局与品牌梯队", "pages": 2,
         "thesis": "无糖茶品牌竞争与产品布局", "cases": 0, "tables": 1,
         "material_idxs": [1, 2]},
        {"title": "产品布局与渠道结构", "pages": 2,
         "thesis": "无糖茶产品布局", "cases": 0, "tables": 1,
         "material_idxs": [2]},
    ]

    def fake_agent_call(role, messages, **kwargs):
        captured.append(messages[0]["content"])
        return json.dumps(good_outline, ensure_ascii=False)

    bot = _make_outline_bot(materials, fake_agent_call)
    outline = bot.assess_materials_and_emerge_outline()

    prompt = captured[0]
    assert "【调研任务】" in prompt
    assert "无糖茶" in prompt
    assert "【主题锚定强制约束】" in prompt
    assert "券商研报聚焦AI三主线" not in prompt
    assert "无糖茶竞争格局：东方树叶与三得利" in prompt
    assert [ch["title"] for ch in outline["chapters"]] == [
        "无糖茶竞争格局与品牌梯队", "产品布局与渠道结构"]


def test_outline_retries_when_model_returns_unrelated_outline():
    materials = [
        SearchResult(title="无糖茶竞争格局", url="https://a/1",
                     content="无糖茶品牌竞争与产品布局。"),
        SearchResult(title="券商研报聚焦AI三主线", url="https://a/2",
                     content="AI算力与机器人主题。"),
    ]
    calls = []
    unrelated = [
        {"title": "AI算力基建", "pages": 2, "thesis": "AI算力需求",
         "cases": 0, "tables": 1, "material_idxs": [1]},
        {"title": "机器人产业链", "pages": 2, "thesis": "机器人量产节奏",
         "cases": 0, "tables": 1, "material_idxs": [1]},
    ]
    related = [
        {"title": "无糖茶品牌竞争格局", "pages": 2,
         "thesis": "无糖茶品牌竞争与产品布局", "cases": 0, "tables": 1,
         "material_idxs": [1]},
    ]

    def fake_agent_call(role, messages, **kwargs):
        calls.append(messages[0]["content"])
        return json.dumps(unrelated if len(calls) == 1 else related, ensure_ascii=False)

    bot = _make_outline_bot(materials, fake_agent_call)
    outline = bot.assess_materials_and_emerge_outline()

    assert len(calls) >= 2, "偏题大纲应触发重试"
    assert [ch["title"] for ch in outline["chapters"]] == ["无糖茶品牌竞争格局"]
