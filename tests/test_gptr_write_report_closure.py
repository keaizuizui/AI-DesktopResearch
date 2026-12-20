"""GPTR 报告生成闭环离线契约测试。"""
import asyncio
import sys
import types
import warnings
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for _p in (str(ROOT), str(RESEARCH_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from gptr_service.config.settings import config as service_config  # noqa: E402
from gptr_service.core.queue import ResearchTask  # noqa: E402
from gptr_service.core.worker import (  # noqa: E402
    GPTRWorker,
    research_param_overrides,
)
import config as desktop_config  # noqa: E402
import search as desktop_search  # noqa: E402


class _FakeResearcher:
    instances = []
    write_report_result = ""

    def __init__(self, query, **kwargs):
        self.query = query
        self.cfg = SimpleNamespace(total_words=1200)
        self.write_report_called = False
        self.__class__.instances.append(self)

    async def conduct_research(self):
        return "Source: https://a.example/x\nTitle: A\nContent: 上下文素材"

    async def write_report(self):
        self.write_report_called = True
        if isinstance(self.write_report_result, Exception):
            raise self.write_report_result
        return self.write_report_result

    def get_costs(self):
        return 0.1


def _install_fake(monkeypatch, write_report_result):
    _FakeResearcher.instances = []
    _FakeResearcher.write_report_result = write_report_result
    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = _FakeResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)
    monkeypatch.setattr(service_config.service, "min_report_chars", 1)


def test_worker_write_report_enabled_returns_report(monkeypatch):
    _install_fake(monkeypatch, "# 深度报告\n" + "正文" * 100)
    task = ResearchTask(
        task_id="wr-on",
        query="q",
        config={
            "write_report": True,
            "return_artifacts": True,
            "total_words": 3000,
        },
    )
    text = asyncio.run(GPTRWorker().execute_unlocked(task))
    researcher = _FakeResearcher.instances[-1]
    assert text.startswith("# 深度报告")
    assert researcher.write_report_called is True
    assert researcher.cfg.total_words == 3000
    assert task.artifacts["meta"]["report_generated"] is True


def test_worker_write_report_disabled_keeps_context(monkeypatch):
    _install_fake(monkeypatch, "不应使用的报告")
    task = ResearchTask(
        task_id="wr-off",
        query="q",
        config={"return_artifacts": True},
    )
    text = asyncio.run(GPTRWorker().execute_unlocked(task))
    assert "上下文素材" in text
    assert _FakeResearcher.instances[-1].write_report_called is False
    assert task.artifacts["meta"]["report_generated"] is False


def test_worker_write_report_failure_falls_back_to_context(monkeypatch):
    _install_fake(monkeypatch, RuntimeError("boom"))
    task = ResearchTask(
        task_id="wr-fail",
        query="q",
        config={"write_report": True, "return_artifacts": True},
    )
    text = asyncio.run(GPTRWorker().execute_unlocked(task))
    assert "上下文素材" in text
    assert task.artifacts["meta"]["report_generated"] is False


def test_worker_write_report_empty_falls_back_to_context(monkeypatch):
    _install_fake(monkeypatch, "   \n")
    task = ResearchTask(
        task_id="wr-empty",
        query="q",
        config={"write_report": True, "return_artifacts": True},
    )
    text = asyncio.run(GPTRWorker().execute_unlocked(task))
    assert "上下文素材" in text
    assert task.artifacts["meta"]["report_generated"] is False


def test_worker_write_report_flag_requires_strict_true(monkeypatch):
    _install_fake(monkeypatch, "不应使用的报告")
    task = ResearchTask(
        task_id="wr-str",
        query="q",
        config={"write_report": "true", "return_artifacts": True},
    )
    text = asyncio.run(GPTRWorker().execute_unlocked(task))
    assert "上下文素材" in text
    assert _FakeResearcher.instances[-1].write_report_called is False
    assert task.artifacts["meta"]["report_generated"] is False


def test_worker_uses_config_report_format_and_source(monkeypatch):
    captured = {}

    class FakeResearcher:
        def __init__(self, query, report_type="research_report",
                     report_format="markdown", report_source="web",
                     tone="Objective", **kwargs):
            captured["report_format"] = report_format
            captured["report_source"] = report_source

        async def conduct_research(self):
            return "上下文素材"

    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = FakeResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)
    monkeypatch.setattr(service_config.service, "min_report_chars", 1)
    task = ResearchTask(
        task_id="fmt",
        query="q",
        config={"report_format": "apa", "report_source": "web"},
    )
    asyncio.run(GPTRWorker().execute_unlocked(task))
    assert captured == {"report_format": "apa", "report_source": "web"}


def test_research_param_overrides_total_words():
    assert research_param_overrides({"total_words": 3000}) == {
        "total_words": 3000}
    assert research_param_overrides({"total_words": 500}) == {
        "total_words": 500}
    assert research_param_overrides({"total_words": 6000}) == {
        "total_words": 6000}
    for bad in (0, 99999, "bad", True, None):
        assert "total_words" not in research_param_overrides(
            {"total_words": bad})


def test_detailed_report_prompt_mapping_has_no_warning(monkeypatch):
    vendored = str(ROOT / "third_party" / "gpt_researcher")
    for name in list(sys.modules):
        if name == "gpt_researcher" or name.startswith("gpt_researcher."):
            monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.syspath_prepend(vendored)
    from gpt_researcher.prompts import PromptFamily, get_prompt_by_report_type

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        prompt = get_prompt_by_report_type("detailed_report", PromptFamily)
    assert not [
        w for w in caught if "Invalid report type" in str(w.message)]
    assert callable(prompt)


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


def test_desktop_config_defaults_for_write_report():
    assert desktop_config.DEFAULT_CONFIG["gptr_write_report_enabled"] is False
    assert desktop_config.DEFAULT_CONFIG["gptr_total_words"] == 3000


def test_gptr_request_config_passes_write_report_and_total_words():
    default = desktop_search.GPTRResearcherAdapter(
        _adapter_cfg(), SimpleNamespace())
    cfg = default._gptr_request_config()
    assert cfg["write_report"] is False
    assert cfg["total_words"] == 3000

    enabled = desktop_search.GPTRResearcherAdapter(
        _adapter_cfg(gptr_write_report_enabled=True, gptr_total_words=4000),
        SimpleNamespace(),
    )
    cfg2 = enabled._gptr_request_config()
    assert cfg2["write_report"] is True
    assert cfg2["total_words"] == 4000
