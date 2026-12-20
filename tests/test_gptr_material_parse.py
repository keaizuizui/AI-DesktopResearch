#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GPT Researcher 报告拆分素材（parse_research_to_materials）的离线回归测试。

覆盖：完整 JSON / markdown 包裹解析、截断 JSON 容错恢复、重试反馈、
空返回不崩溃、分片覆盖 15000 字之后的报告、去重与 claim_nature 归一化。
"""

import json
import logging
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for _p in (str(ROOT), str(RESEARCH_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from shared.llm_client import salvage_json_array  # noqa: E402
import search as desktop_search  # noqa: E402


class FakeLLM:
    """按顺序返回预设响应，并记录每次调用的消息内容。"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def plan(self, messages, max_tokens=6000, **kwargs):
        self.calls.append({"messages": messages, "max_tokens": max_tokens, **kwargs})
        if not self.responses:
            return ""
        item = self.responses.pop(0)
        return item(messages) if callable(item) else item


def _mat(title, content="正文内容", claim_nature="第三方数据"):
    return {
        "id": "MAT-001",
        "title": title,
        "url": "https://example.com/a",
        "content": content,
        "tags": ["方向1"],
        "source_type": "report",
        "claim_nature": claim_nature,
    }


def test_salvage_json_array_handles_edge_inputs():
    assert salvage_json_array("") == []
    assert salvage_json_array(None) == []
    assert salvage_json_array("   ") == []
    assert salvage_json_array("只有说明文字，没有数组") == []
    assert salvage_json_array("[") == []
    assert salvage_json_array('[{"a": 1') == []


def test_salvage_json_array_nested_quotes_and_trailing_comma():
    raw = (
        '说明 [注意] 如下：\n'
        '```json\n'
        '[\n'
        '  {"title": "含[括号]与\\"引号\\"", '
        '"nested": {"arr": [1, {"k": "v]}"}]}, "esc": "a\\\\b"},\n'
        '  {"title": "第二条", "tags": ["a]b"]},\n'
    )
    results = salvage_json_array(raw)
    assert [r["title"] for r in results] == ["含[括号]与\"引号\"", "第二条"]
    assert results[0]["nested"]["arr"][1]["k"] == "v]}"
    assert results[1]["tags"] == ["a]b"]


def test_parse_complete_json_array_with_markdown_fence():
    payload = [
        _mat("完整素材A", "内容A", "企业自述"),
        _mat("完整素材B", "内容B", "未知"),
    ]
    raw = "以下是结果：\n```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```"
    llm = FakeLLM([raw])

    mats = desktop_search.parse_research_to_materials("报告正文", llm, "fake-plan-model")

    assert [m["title"] for m in mats] == ["完整素材A", "完整素材B"]
    assert mats[0]["claim_nature"] == "企业自述"
    assert mats[1]["claim_nature"] == "未知"
    assert len(llm.calls) == 1
    # 关闭推理预算，避免 reasoning_tokens 挤占 JSON 输出配额
    assert llm.calls[0].get("reasoning_effort") == "none"


def test_parse_salvages_truncated_json_array():
    raw = (
        '[\n'
        '  {"id":"MAT-001","title":"含[括号]与\\"引号\\"","url":"https://a",'
        '"meta":{"nested":[1,2]},"content":"完整内容","tags":["方向1"],'
        '"source_type":"report","claim_nature":"第三方数据"},\n'
        '  {"id":"MAT-002","title":"截断素材","url":"https://b","content":"写到一半'
    )
    llm = FakeLLM([raw])

    mats = desktop_search.parse_research_to_materials("报告正文", llm, "fake-plan-model")

    assert [m["title"] for m in mats] == ['含[括号]与"引号"']
    assert mats[0]["claim_nature"] == "第三方数据"
    # 已恢复出完整对象，不再重试
    assert len(llm.calls) == 1


@pytest.mark.parametrize("first_response", [
    '[{"id":"MAT-001","title":"写到一半被截断',
    "",
    "这不是 JSON",
])
def test_parse_retries_after_bad_first_response(first_response):
    good = json.dumps([_mat("重试成功素材")], ensure_ascii=False)
    llm = FakeLLM([first_response, good])

    mats = desktop_search.parse_research_to_materials("报告正文", llm, "fake-plan-model")

    assert [m["title"] for m in mats] == ["重试成功素材"]
    assert len(llm.calls) == 2
    if first_response.startswith("["):
        # 上次明显截断时，重试提示要求精简输出
        assert "精简重试" in llm.calls[1]["messages"][0]["content"]


def test_parse_empty_and_invalid_returns_empty_list():
    llm = FakeLLM(["", "完全不是JSON"])

    mats = desktop_search.parse_research_to_materials("报告正文", llm, "fake-plan-model")

    assert mats == []
    assert len(llm.calls) == 2


def test_parse_covers_report_beyond_15000_chars():
    report = "前段内容" * 4000 + "后半段关键数据MARKER" + "尾段内容" * 1000
    assert len(report) > 16000

    def respond(messages):
        prompt = messages[0]["content"]
        if "后半段关键数据MARKER" in prompt:
            return json.dumps([_mat("后段素材", "后段关键事实")], ensure_ascii=False)
        return "[]"

    llm = FakeLLM([respond] * 30)

    mats = desktop_search.parse_research_to_materials(report, llm, "fake-plan-model")

    assert [m["title"] for m in mats] == ["后段素材"]
    assert any(
        "后半段关键数据MARKER" in c["messages"][0]["content"]
        for c in llm.calls
    )
    assert len(llm.calls) >= 6


def test_parse_dedup_and_normalize_claim_nature():
    payload = [
        _mat("重复标题", "相同内容" * 20, "第三方数据"),
        _mat("重复标题", "相同内容" * 20, "未知"),
        _mat("非法来源", "内容B", "瞎写来源"),
        "not a dict",
    ]
    llm = FakeLLM([json.dumps(payload, ensure_ascii=False)])

    mats = desktop_search.parse_research_to_materials("报告正文", llm, "fake-plan-model")

    assert [m["title"] for m in mats] == ["重复标题", "非法来源"]
    assert mats[0]["claim_nature"] == "第三方数据"
    assert mats[1]["claim_nature"] == "未知"


def test_parse_uniquifies_urls_for_same_source_page():
    payload = [
        _mat("同页事实A", "内容A"),
        _mat("同页事实B", "内容B"),
        _mat("同页事实C", "内容C"),
        _mat("另一页事实", "内容D"),
    ]
    payload[1]["url"] = "https://example.com/a"
    payload[2]["url"] = "https://example.com/a"
    payload[3]["url"] = "https://example.com/b#1"
    llm = FakeLLM([json.dumps(payload, ensure_ascii=False)])

    mats = desktop_search.parse_research_to_materials("报告正文", llm, "fake-plan-model")

    urls = [m["url"] for m in mats]
    assert urls[0] == "https://example.com/a"
    assert urls[1] == "https://example.com/a#gptr-2"
    assert urls[2] == "https://example.com/a#gptr-3"
    assert urls[3] == "https://example.com/b#1"
    # 每条素材 URL 唯一，入库时不会被 url 键去重吞掉
    assert len(set(urls)) == len(urls)


def test_parse_keeps_more_than_30_materials():
    payload = [_mat(f"素材{i}", f"内容{i}") for i in range(40)]
    llm = FakeLLM([json.dumps(payload, ensure_ascii=False)])

    mats = desktop_search.parse_research_to_materials("报告正文", llm, "fake-plan-model")

    assert len(mats) == 40


class _DensityFakeLLM:
    """search_density 用：固定 plan 输出，fast 返回评分。"""

    available = True

    def __init__(self, plan_response):
        self.plan_response = plan_response
        self.plan_calls = []
        self.fast_calls = []

    def plan(self, messages, max_tokens=6000, json_mode=False):
        self.plan_calls.append({
            "messages": messages, "max_tokens": max_tokens, "json_mode": json_mode,
        })
        return self.plan_response

    def fast(self, messages, system="", max_tokens=1000, json_mode=False):
        self.fast_calls.append({"messages": messages, "system": system})
        return "8"


def _make_density_manager(plan_response):
    llm = _DensityFakeLLM(plan_response)
    manager = desktop_search.SearchManager(
        {"enable_search_cache": False, "output_dir": "", "enable_browser_enhance": False},
        llm,
    )
    executed = []

    def fake_multi_search(queries, max_results=3, workers=5, aggressive=True, _trace_ctx=None):
        executed.extend(queries)
        return []

    manager.multi_search = fake_multi_search
    return manager, llm, executed


def test_search_density_salvages_truncated_json_array(caplog):
    raw = (
        '[\n'
        '  {"query":"2025年无糖茶市场规模","angle":"主体","expected_info":"规模","gaps":[0]},\n'
        '  {"query":"2025年无糖茶失败案例","angle":"反向","expected_info":"风险","gaps":[0,1]},\n'
        '  {"query":"写到一半被截断'
    )
    manager, _llm, executed = _make_density_manager(raw)
    gaps = [{"direction": "市场规模"}, {"direction": "风险挑战"}]

    with caplog.at_level(logging.WARNING):
        results = manager.search_density(gaps, top_k=5)

    assert results == []
    assert executed == ["2025年无糖茶市场规模", "2025年无糖茶失败案例"]
    warnings = [r.message for r in caplog.records if r.levelno == logging.WARNING]
    assert any("疑似被截断" in m and "2" in m for m in warnings)


def test_search_density_warns_when_no_candidates(caplog):
    raw = "这不是JSON"
    manager, llm, executed = _make_density_manager(raw)

    with caplog.at_level(logging.WARNING):
        results = manager.search_density([{"direction": "市场规模"}])

    assert results == []
    assert executed == []
    assert llm.plan_calls[0]["max_tokens"] == 2000
    warnings = [r.message for r in caplog.records if r.levelno == logging.WARNING]
    assert any("未解析到候选查询" in m and str(len(raw)) in m for m in warnings)
