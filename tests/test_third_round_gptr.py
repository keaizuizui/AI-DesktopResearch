#!/usr/bin/env python3
"""第三轮 GPTR 安全、排队与事件循环回归测试（全程离线）。"""
import asyncio
import copy
import json
import os
import sys
import threading
import time
import types
import warnings
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "third_party" / "gpt_researcher"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from gptr_service.api import routes  # noqa: E402
from gptr_service.config.settings import config  # noqa: E402
from gptr_service.core.queue import ResearchTask, TaskQueue  # noqa: E402
from gptr_service.core.worker import GPTRWorker  # noqa: E402
from gptr_service.client import GPTResearcherClient  # noqa: E402


def make_api(task_queue, monkeypatch):
    monkeypatch.setenv("GPTR_API_TOKEN", "test-token")
    monkeypatch.setattr(routes, "queue", task_queue)
    app = FastAPI()
    app.include_router(routes.router, prefix="/api/v1")
    return TestClient(app), {"X-API-Token": "test-token"}


def research_body(**overrides):
    body = {"query": "离线测试", "timeout": 60}
    body.update(overrides)
    return body


def test_submit_rejects_untrusted_base_url_without_task_key(monkeypatch):
    task_queue = TaskQueue(max_concurrent=1, max_pending=10)
    client, headers = make_api(task_queue, monkeypatch)
    monkeypatch.setattr(config.llm, "api_key", "server-secret")
    monkeypatch.setattr(config.llm, "base_url", "https://trusted.invalid/v1")

    response = client.post(
        "/api/v1/research",
        headers=headers,
        json=research_body(config={
            "llm_base_url": "https://attacker.invalid/v1",
        }),
    )

    assert response.status_code == 400
    assert "llm_api_key" in response.json()["detail"]
    assert task_queue.get_all_tasks() == []


def test_trusted_global_url_and_explicit_task_key_remain_allowed(monkeypatch):
    task_queue = TaskQueue(max_concurrent=1, max_pending=10)
    client, headers = make_api(task_queue, monkeypatch)
    monkeypatch.setattr(config.llm, "api_key", "server-secret")
    monkeypatch.setattr(config.llm, "base_url", "https://trusted.invalid/v1")

    trusted = client.post(
        "/api/v1/research",
        headers=headers,
        json=research_body(config={
            "llm_base_url": "https://trusted.invalid/v1/",
        }),
    )
    explicit = client.post(
        "/api/v1/research",
        headers=headers,
        json=research_body(config={
            "llm_base_url": "https://arbitrary.invalid/v1",
            "llm_api_key": "task-secret",
        }),
    )

    assert trusted.status_code == 200, trusted.text
    assert explicit.status_code == 200, explicit.text


@pytest.fixture(autouse=True)
def preserve_process_state():
    """测试自己恢复环境、配置单例和全局 JSON 补丁，不污染其他测试。"""
    saved_env = dict(os.environ)
    saved_config = copy.deepcopy({
        "llm": config.llm,
        "search": config.search,
        "ollama": config.ollama,
        "service": config.service,
    })
    saved_private = {
        "_startup_env": config._startup_env,
        "_embedding_probe_disabled": config._embedding_probe_disabled,
    }
    saved_dumps = json.dumps
    yield
    os.environ.clear()
    os.environ.update(saved_env)
    for name, value in saved_config.items():
        setattr(config, name, value)
    for name, value in saved_private.items():
        setattr(config, name, value)
    json.dumps = saved_dumps


def test_url_allowlist_can_trust_additional_endpoint(monkeypatch):
    monkeypatch.setattr(config.llm, "api_key", "server-secret")
    monkeypatch.setattr(config.llm, "base_url", "https://global.invalid/v1")
    monkeypatch.setattr(config.llm, "allowed_base_urls", ["https://llm.internal/v1"])
    task_queue = TaskQueue(max_concurrent=1, max_pending=10)
    client, headers = make_api(task_queue, monkeypatch)

    allowed = client.post(
        "/api/v1/research",
        headers=headers,
        json=research_body(config={"llm_base_url": "https://llm.internal/v1"}),
    )
    denied = client.post(
        "/api/v1/research",
        headers=headers,
        json=research_body(config={"llm_base_url": "https://other.invalid/v1"}),
    )

    assert allowed.status_code == 200, allowed.text
    assert denied.status_code == 400


def test_loopback_llm_endpoint_requires_explicit_opt_in(monkeypatch):
    monkeypatch.setattr(config.llm, "api_key", "server-secret")
    monkeypatch.setattr(config.llm, "base_url", "https://global.invalid/v1")
    monkeypatch.setattr(config.llm, "allowed_base_urls", [])
    monkeypatch.setattr(config.llm, "allow_loopback_base_urls", False)
    task_queue = TaskQueue(max_concurrent=1, max_pending=10)
    client, headers = make_api(task_queue, monkeypatch)
    body = research_body(config={"llm_base_url": "http://127.0.0.1:11434/v1"})

    denied = client.post("/api/v1/research", headers=headers, json=body)
    monkeypatch.setattr(config.llm, "allow_loopback_base_urls", True)
    allowed = client.post("/api/v1/research", headers=headers, json=body)

    assert denied.status_code == 400
    assert allowed.status_code == 200, allowed.text


def test_worker_also_fail_closed_for_direct_execution(monkeypatch):
    monkeypatch.setattr(config.llm, "api_key", "server-secret")
    monkeypatch.setattr(config.llm, "base_url", "https://global.invalid/v1")
    task = ResearchTask(
        task_id="direct-untrusted",
        query="q",
        config={"llm_base_url": "https://attacker.invalid/v1"},
        timeout=5,
    )

    with pytest.raises(ValueError, match="llm_api_key"):
        asyncio.run(GPTRWorker().execute(task))


def test_client_forwards_optional_queue_timeout(monkeypatch):
    client = GPTResearcherClient()
    submitted = {}

    class FakeHTTP:
        async def post(self, path, json):
            submitted.update(json)
            return FakeResponse({"task_id": "remote-queued"})

    async def get_http():
        return FakeHTTP()

    monkeypatch.setattr(client, "_get_client", get_http)

    async def scenario():
        task_id = await client.submit_async("q", timeout=60, queue_timeout=17)
        assert task_id == "remote-queued"

    asyncio.run(scenario())
    assert submitted["queue_timeout"] == 17


def test_client_treats_queue_timeout_as_terminal(monkeypatch):
    client = GPTResearcherClient()
    cancel_calls = []

    class FakeHTTP:
        async def post(self, path, json):
            return FakeResponse({"task_id": "remote-queue-timeout"})

        async def get(self, path):
            return FakeResponse({
                "status": "queue_timeout",
                "error": "排队超时，尚未开始研究",
            })

        async def delete(self, path):
            cancel_calls.append(path)
            return FakeResponse()

    async def get_http():
        return FakeHTTP()

    original_sleep = asyncio.sleep

    async def zero_sleep(_seconds):
        await original_sleep(0)

    monkeypatch.setattr(client, "_get_client", get_http)
    monkeypatch.setattr("gptr_service.client.asyncio.sleep", zero_sleep)

    with pytest.raises(RuntimeError, match="排队超时"):
        asyncio.run(client.submit("q", timeout=60))
    assert cancel_calls == []


def test_worker_restores_env_and_keeps_search_credentials_separate(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "global-llm")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://global.invalid/v1")
    monkeypatch.setenv("OPENAI_API_BASE", "https://global.invalid/v1")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "global-search")
    monkeypatch.setenv("MAX_SEARCH_RESULTS_PER_QUERY", "5")
    monkeypatch.setattr(config.llm, "api_key", "global-llm")
    monkeypatch.setattr(config.llm, "base_url", "https://global.invalid/v1")
    monkeypatch.setattr(config.search, "deepseek_api_key", "global-search")
    monkeypatch.setattr(config.service, "min_report_chars", 1)

    captured = {}

    class FakeResearcher:
        def __init__(self, query, **kwargs):
            self.cfg = types.SimpleNamespace(max_search_results_per_query=5)

        async def conduct_research(self):
            captured["llm"] = os.environ["OPENAI_API_KEY"]
            captured["search"] = os.environ["DEEPSEEK_API_KEY"]
            captured["max_results_env"] = os.environ["MAX_SEARCH_RESULTS_PER_QUERY"]
            captured["max_results_cfg"] = self.cfg.max_search_results_per_query
            return "报告" * 100

    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = FakeResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)

    task = ResearchTask(
        task_id="env-isolation",
        query="q",
        config={
            "llm_api_key": "task-llm",
            "llm_base_url": "https://arbitrary.invalid/v1",
            "search_api_key": "task-search",
            "max_search_results": 9,
        },
        timeout=5,
    )

    asyncio.run(GPTRWorker().execute(task))

    assert captured == {
        "llm": "task-llm",
        "search": "task-search",
        "max_results_env": "9",
        "max_results_cfg": 9,
    }
    assert os.environ["OPENAI_API_KEY"] == "global-llm"
    assert os.environ["DEEPSEEK_API_KEY"] == "global-search"
    assert os.environ["MAX_SEARCH_RESULTS_PER_QUERY"] == "5"


def test_worker_applies_task_research_params_to_instance_cfg(monkeypatch):
    monkeypatch.delenv("MAX_ITERATIONS", raising=False)
    monkeypatch.delenv("MAX_SUBTOPICS", raising=False)
    monkeypatch.setattr(config.service, "min_report_chars", 1)

    captured = {}

    class FakeResearcher:
        def __init__(self, query, **kwargs):
            self.cfg = types.SimpleNamespace(
                max_iterations=3,
                max_subtopics=3,
                deep_research_breadth=3,
                deep_research_depth=2,
                deep_research_concurrency=4,
                temperature=0.4,
                reasoning_effort="medium",
            )
            self.max_subtopics = 5
            self.deep_researcher = types.SimpleNamespace(
                breadth=3, depth=2, concurrency_limit=4)

        async def conduct_research(self):
            captured["cfg"] = (
                self.cfg.max_iterations,
                self.cfg.max_subtopics,
                self.cfg.deep_research_breadth,
                self.cfg.deep_research_depth,
                self.cfg.deep_research_concurrency,
                self.cfg.temperature,
                self.cfg.reasoning_effort,
            )
            captured["max_subtopics"] = self.max_subtopics
            captured["deep"] = (
                self.deep_researcher.breadth,
                self.deep_researcher.depth,
                self.deep_researcher.concurrency_limit,
            )
            return "报告" * 100

    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = FakeResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)

    task = ResearchTask(
        task_id="research-params",
        query="q",
        config={
            "max_iterations": 5,
            "max_subtopics": 4,
            "deep_research_breadth": 6,
            "deep_research_depth": 3,
            "deep_research_concurrency": 2,
            "temperature": 0.2,
            "reasoning_effort": "high",
        },
        timeout=5,
    )

    asyncio.run(GPTRWorker().execute(task))

    assert captured == {
        "cfg": (5, 4, 6, 3, 2, 0.2, "high"),
        "max_subtopics": 4,
        "deep": (6, 3, 2),
    }
    # 任务级参数只写实例 cfg，不污染全局 env（不同任务互不影响）
    assert os.environ.get("MAX_ITERATIONS") is None
    assert os.environ.get("MAX_SUBTOPICS") is None


def test_worker_ignores_invalid_task_research_params(monkeypatch):
    monkeypatch.delenv("MAX_ITERATIONS", raising=False)
    monkeypatch.setattr(config.service, "min_report_chars", 1)

    captured = {}

    class FakeResearcher:
        def __init__(self, query, **kwargs):
            self.cfg = types.SimpleNamespace(
                max_iterations=3,
                max_subtopics=3,
                deep_research_breadth=3,
                deep_research_depth=2,
                deep_research_concurrency=4,
                temperature=0.4,
                reasoning_effort="medium",
            )
            self.max_subtopics = 5
            self.deep_researcher = types.SimpleNamespace(
                breadth=3, depth=2, concurrency_limit=4)

        async def conduct_research(self):
            captured["cfg"] = (
                self.cfg.max_iterations,
                self.cfg.max_subtopics,
                self.cfg.deep_research_breadth,
                self.cfg.deep_research_depth,
                self.cfg.deep_research_concurrency,
                self.cfg.temperature,
                self.cfg.reasoning_effort,
            )
            captured["max_subtopics"] = self.max_subtopics
            captured["deep"] = (
                self.deep_researcher.breadth,
                self.deep_researcher.depth,
                self.deep_researcher.concurrency_limit,
            )
            return "报告" * 100

    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = FakeResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)

    task = ResearchTask(
        task_id="research-params-invalid",
        query="q",
        config={
            "max_iterations": 0,
            "max_subtopics": "bad",
            "deep_research_breadth": 999,
            "deep_research_depth": True,
            "deep_research_concurrency": -1,
            "temperature": 9.9,
            "reasoning_effort": "extreme",
        },
        timeout=5,
    )

    asyncio.run(GPTRWorker().execute(task))

    assert captured == {
        "cfg": (3, 3, 3, 2, 4, 0.4, "medium"),
        "max_subtopics": 5,
        "deep": (3, 2, 4),
    }


def test_normalize_report_type_and_tone_aliases():
    from gptr_service.core.worker import normalize_report_type, normalize_tone

    assert normalize_report_type("research_report") == "research_report"
    assert normalize_report_type("resource_report") == "resource_report"
    assert normalize_report_type("深度报告") == "deep"
    assert normalize_report_type("deep_research") == "deep"
    assert normalize_report_type("deep_report") == "deep"
    assert normalize_report_type("信源报告") == "resource_report"
    assert normalize_report_type("详细报告") == "detailed_report"
    assert normalize_report_type("summary_report") == "summary_report"
    assert normalize_report_type("摘要报告") == "summary_report"
    assert normalize_report_type("摘要") == "summary_report"
    assert normalize_report_type("summary") == "summary_report"
    assert normalize_report_type("unknown") == "research_report"
    assert normalize_report_type(None) == "research_report"

    for value, expected in (
        ("理性", "Analytical"),
        ("客观", "Objective"),
        ("Formal", "Formal"),
        ("analytical", "Analytical"),
        ("unknown", "Objective"),
    ):
        tone = normalize_tone(value)
        assert getattr(tone, "name", tone) == expected


def test_worker_passes_report_params_and_normalizes_tone(monkeypatch):
    monkeypatch.setattr(config.service, "min_report_chars", 1)
    captured = {}

    class FakeResearcher:
        def __init__(self, query, report_type="research_report",
                     report_format="markdown", report_source="web",
                     tone="Objective", **kwargs):
            captured["report_type"] = report_type
            captured["report_format"] = report_format
            captured["report_source"] = report_source
            captured["tone"] = tone

        async def conduct_research(self):
            return "报告" * 100

    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = FakeResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)

    task = ResearchTask(
        task_id="report-params",
        query="q",
        report_type="深度报告",
        report_format="apa",
        report_source="web",
        tone="理性",
        config={},
        timeout=5,
    )

    asyncio.run(GPTRWorker().execute(task))

    assert captured["report_type"] == "deep"
    assert captured["report_format"] == "apa"
    assert captured["report_source"] == "web"
    assert getattr(captured["tone"], "name", captured["tone"]) == "Analytical"


def test_research_task_report_format_source_defaults():
    task = ResearchTask(task_id="t", query="q")
    assert task.report_format == "markdown"
    assert task.report_source == "web"
    data = task.to_dict()
    assert data["report_format"] == "markdown"
    assert data["report_source"] == "web"


def test_summary_report_enum_and_prompt_mapping(monkeypatch):
    vendored = str(ROOT / "third_party" / "gpt_researcher")
    for name in list(sys.modules):
        if name == "gpt_researcher" or name.startswith("gpt_researcher."):
            monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.syspath_prepend(vendored)
    from gpt_researcher.prompts import (
        PromptFamily,
        get_prompt_by_report_type,
        report_type_mapping,
    )
    from gpt_researcher.utils.enum import ReportType, Tone

    assert ReportType.SummaryReport.value == "summary_report"
    assert report_type_mapping["summary_report"] == "generate_summary_report_prompt"

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        prompt_fn = get_prompt_by_report_type("summary_report", PromptFamily)
    assert not [
        w for w in caught if "Invalid report type" in str(w.message)]
    prompt = prompt_fn(
        "研究主题",
        "上下文素材",
        "web",
        report_format="markdown",
        tone=Tone.Objective,
        total_words=800,
        language="chinese",
    )
    assert "研究主题" in prompt
    assert "上下文素材" in prompt
    assert callable(PromptFamily.generate_summary_prompt)
    assert "研究主题" in PromptFamily.generate_summary_prompt("研究主题", "上下文素材")


def _run_custom_prompt_task(monkeypatch, *, report_type, task_config, task_custom_prompt=""):
    monkeypatch.setattr(config.service, "min_report_chars", 1)
    captured = {}

    class FakeResearcher:
        def __init__(self, query, **kwargs):
            self.cfg = types.SimpleNamespace()
            captured["report_type"] = kwargs.get("report_type")

        async def conduct_research(self):
            return "上下文素材"

        async def write_report(self, **kwargs):
            captured["write_kwargs"] = kwargs
            return "报告正文" * 10

    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = FakeResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)

    task = ResearchTask(
        task_id="custom-prompt",
        query="q",
        report_type=report_type,
        custom_prompt=task_custom_prompt,
        config=task_config,
        timeout=5,
    )
    asyncio.run(GPTRWorker().execute(task))
    return captured


def test_worker_passes_custom_prompt_only_for_custom_report(monkeypatch):
    captured = _run_custom_prompt_task(
        monkeypatch,
        report_type="custom_report",
        task_config={"write_report": True, "custom_prompt": "  请写一份对比报告  "},
    )
    assert captured["write_kwargs"] == {"custom_prompt": "请写一份对比报告"}


def test_worker_scrubs_and_truncates_custom_prompt(monkeypatch):
    secret_prompt = "参考 sk-ABCDEFGHIJKLMNOPQRSTUVWXYZ123 写" + "内容" * 1200
    captured = _run_custom_prompt_task(
        monkeypatch,
        report_type="custom_report",
        task_config={"write_report": True, "custom_prompt": secret_prompt},
    )
    sent = captured["write_kwargs"]["custom_prompt"]
    assert "sk-ABCDEFGHIJKLMNOPQRSTUVWXYZ123" not in sent
    assert "***REDACTED***" in sent
    assert len(sent) == 2000


def test_worker_ignores_custom_prompt_for_other_report_types(monkeypatch):
    captured = _run_custom_prompt_task(
        monkeypatch,
        report_type="research_report",
        task_config={"write_report": True, "custom_prompt": "不应生效的提示词"},
    )
    assert captured["write_kwargs"] == {}


def test_worker_does_not_pass_empty_custom_prompt(monkeypatch):
    captured = _run_custom_prompt_task(
        monkeypatch,
        report_type="custom_report",
        task_config={"write_report": True, "custom_prompt": "   "},
    )
    assert captured["write_kwargs"] == {}


def test_worker_reads_top_level_task_custom_prompt(monkeypatch):
    captured = _run_custom_prompt_task(
        monkeypatch,
        report_type="custom",
        task_config={"write_report": True},
        task_custom_prompt="顶层自定义提示词",
    )
    assert captured["report_type"] == "custom_report"
    assert captured["write_kwargs"] == {"custom_prompt": "顶层自定义提示词"}


def test_queue_submit_batch_passes_custom_prompt():
    async def scenario():
        queue = TaskQueue(max_concurrent=1, max_pending=10)
        ids = await queue.submit_batch([{
            "query": "q",
            "report_type": "custom_report",
            "custom_prompt": "批量直传提示词",
        }])
        task = queue.get_task(ids[0])
        assert task.custom_prompt == "批量直传提示词"
        assert task.to_dict()["custom_prompt"] == "批量直传提示词"
        for timer in list(queue._queue_timers):
            timer.cancel()
        await asyncio.gather(*list(queue._queue_timers), return_exceptions=True)

    asyncio.run(scenario())


def test_api_custom_prompt_passthrough_and_limit(monkeypatch):
    task_queue = TaskQueue(max_concurrent=1, max_pending=10)
    client, headers = make_api(task_queue, monkeypatch)

    single = client.post(
        "/api/v1/research",
        headers=headers,
        json=research_body(report_type="custom_report", custom_prompt="请按要点写"),
    )
    assert single.status_code == 200, single.text
    single_task = task_queue.get_task(single.json()["task_id"])
    assert single_task.custom_prompt == "请按要点写"

    batch = client.post(
        "/api/v1/research/batch",
        headers=headers,
        json={
            "tasks": [
                research_body(report_type="custom_report", custom_prompt="批量提示词"),
                research_body(report_type="summary_report", custom_prompt="摘要"),
            ],
            "max_concurrent": 1,
        },
    )
    assert batch.status_code == 200, batch.text
    batch_tasks = [task_queue.get_task(item["task_id"]) for item in batch.json()]
    assert [t.custom_prompt for t in batch_tasks] == ["批量提示词", "摘要"]

    too_long = client.post(
        "/api/v1/research",
        headers=headers,
        json=research_body(custom_prompt="x" * 2001),
    )
    assert too_long.status_code == 422


def test_worker_does_not_replace_search_key_with_task_llm_key(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "global-search")
    monkeypatch.setattr(config.search, "deepseek_api_key", "global-search")
    monkeypatch.setattr(config.service, "min_report_chars", 1)

    captured = {}

    class FakeResearcher:
        def __init__(self, query, **kwargs):
            pass

        async def conduct_research(self):
            captured["search"] = os.environ.get("DEEPSEEK_API_KEY")
            return "报告" * 100

    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = FakeResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)
    task = ResearchTask(
        task_id="search-separate",
        query="q",
        config={"llm_api_key": "task-llm"},
        timeout=5,
    )

    asyncio.run(GPTRWorker().execute(task))

    assert captured["search"] == "global-search"


def test_worker_maps_bocha_task_key_to_bocha_env_and_restores(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "global-deepseek")
    monkeypatch.setenv("BOCHA_API_KEY", "global-bocha")
    monkeypatch.setattr(config.search, "deepseek_api_key", "global-deepseek")
    monkeypatch.setattr(config.service, "min_report_chars", 1)

    captured = {}

    class FakeBochaResearcher:
        def __init__(self, query, **kwargs):
            pass

        async def conduct_research(self):
            captured["bocha"] = os.environ.get("BOCHA_API_KEY")
            captured["deepseek"] = os.environ.get("DEEPSEEK_API_KEY")
            captured["retriever"] = os.environ.get("RETRIEVER")
            captured["search_provider"] = os.environ.get("SEARCH_PROVIDER")
            return "报告" * 100

    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = FakeBochaResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)

    task = ResearchTask(
        task_id="bocha-key-map",
        query="q",
        config={"search_provider": "bocha", "search_api_key": "task-bocha"},
        timeout=5,
    )

    asyncio.run(GPTRWorker().execute(task))

    assert captured == {
        "bocha": "task-bocha",
        "deepseek": "global-deepseek",
        "retriever": "bocha",
        "search_provider": "bocha",
    }
    assert os.environ["BOCHA_API_KEY"] == "global-bocha"
    assert os.environ["DEEPSEEK_API_KEY"] == "global-deepseek"


def test_worker_unknown_provider_does_not_cross_map_key(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "global-deepseek")
    monkeypatch.setenv("BOCHA_API_KEY", "global-bocha")
    monkeypatch.setattr(config.search, "deepseek_api_key", "global-deepseek")
    monkeypatch.setattr(config.service, "min_report_chars", 1)

    captured = {}

    class FakeUnknownProviderResearcher:
        def __init__(self, query, **kwargs):
            pass

        async def conduct_research(self):
            captured["deepseek"] = os.environ.get("DEEPSEEK_API_KEY")
            captured["bocha"] = os.environ.get("BOCHA_API_KEY")
            captured["retriever"] = os.environ.get("RETRIEVER")
            return "报告" * 100

    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = FakeUnknownProviderResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)

    task = ResearchTask(
        task_id="unknown-provider-no-cross-map",
        query="q",
        config={"search_provider": "future-x", "search_api_key": "task-x"},
        timeout=5,
    )

    asyncio.run(GPTRWorker().execute(task))

    assert captured["deepseek"] == "global-deepseek"
    assert captured["bocha"] == "global-bocha"
    assert captured["retriever"] == "future-x"
    assert os.environ["DEEPSEEK_API_KEY"] == "global-deepseek"
    assert os.environ["BOCHA_API_KEY"] == "global-bocha"


def test_reload_rebuilds_from_startup_snapshot(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "OPENAI_API_KEY=dotenv-key\nOPENAI_BASE_URL=https://dotenv.invalid/v1\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("OPENAI_API_KEY", "startup-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://startup.invalid/v1")
    monkeypatch.setattr(config.llm, "api_key", "startup-key")
    monkeypatch.setattr(config.llm, "base_url", "https://startup.invalid/v1")
    monkeypatch.setattr(config, "_startup_env", None, raising=False)
    config.capture_startup_env(env_file)

    os.environ["OPENAI_API_KEY"] = "polluted-task-key"
    os.environ["OPENAI_BASE_URL"] = "https://task.invalid/v1"
    os.environ["LLM_BASE_URL"] = "https://task-legacy.invalid/v1"

    task_queue = TaskQueue(max_concurrent=1, max_pending=10)
    client, headers = make_api(task_queue, monkeypatch)
    response = client.post("/api/v1/config/reload", headers=headers)

    assert response.status_code == 200, response.text
    assert config.llm.api_key == "startup-key"
    assert config.llm.base_url == "https://startup.invalid/v1"
    assert os.environ["OPENAI_API_KEY"] == "startup-key"
    assert os.environ["OPENAI_BASE_URL"] == "https://startup.invalid/v1"
    assert "LLM_BASE_URL" not in os.environ


def test_global_search_key_falls_back_to_llm_only_with_explicit_switch(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "global-llm")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("GPTR_DEEPSEEK_FALLBACK_TO_LLM", raising=False)
    config.reset()

    config.from_env()

    # 安全默认：全局 LLM Key 不得隐式成为搜索凭据。
    assert config.search.deepseek_api_key == ""

    monkeypatch.setenv("GPTR_DEEPSEEK_FALLBACK_TO_LLM", "1")
    config.from_env()
    assert config.search.deepseek_api_key == "global-llm"

    monkeypatch.setenv("DEEPSEEK_API_KEY", "explicit-search")
    config.from_env()
    assert config.search.deepseek_api_key == "explicit-search"


def test_reload_preserves_embedding_probe_disabled_state(monkeypatch):
    monkeypatch.setenv("OLLAMA_ENABLED", "1")
    config.reset()
    config.capture_startup_env()
    config._embedding_probe_disabled = True
    config.ollama.enabled = False

    config.reload_from_startup()

    assert config.ollama.enabled is False
    assert os.environ["GPTR_DISABLE_EMBEDDING"] == "1"


def test_reload_uses_same_lock_as_worker_execution(monkeypatch):
    entered = []

    class TrackingLock:
        async def __aenter__(self):
            entered.append("enter")
            return self

        async def __aexit__(self, exc_type, exc, tb):
            entered.append("exit")
            return False

    task_queue = TaskQueue(max_concurrent=1, max_pending=10)
    client, headers = make_api(task_queue, monkeypatch)
    monkeypatch.setattr(routes.worker, "_execution_lock", TrackingLock())
    monkeypatch.setattr(config, "reload_from_startup", lambda: None)

    response = client.post("/api/v1/config/reload", headers=headers)

    assert response.status_code == 200, response.text
    assert entered == ["enter", "exit"]


def test_queue_timeout_is_explicit_and_does_not_mark_task_running(monkeypatch):
    async def scenario():
        queue = TaskQueue(max_concurrent=1, max_pending=10)
        task_id = await queue.submit(
            query="queued",
            timeout=60,
            queue_timeout=0.01,
        )
        task = queue.get_task(task_id)
        for _ in range(100):
            if task.status.value == "queue_timeout":
                break
            await asyncio.sleep(0.005)

        assert task.status.value == "queue_timeout"
        assert task.started_at is None
        assert "排队" in (task.error or "")
        for timer in list(queue._queue_timers):
            timer.cancel()
        await asyncio.gather(*list(queue._queue_timers), return_exceptions=True)

    asyncio.run(scenario())


def test_expired_queue_deadline_is_checked_before_lock_start(monkeypatch):
    async def scenario():
        queue = TaskQueue(max_concurrent=1, max_pending=10)
        task_id = await queue.submit(query="late", timeout=60, queue_timeout=5)
        task = queue.get_task(task_id)
        task.queued_at = time.monotonic() - 6

        async def should_not_run(item):
            raise AssertionError("超过排队 deadline 后不应开始研究")

        runner = asyncio.create_task(queue._execute_task(task, should_not_run))
        queue._running[task_id] = runner
        await asyncio.wait_for(runner, timeout=1)

        assert task.status.value == "queue_timeout"
        assert task.started_at is None

    asyncio.run(scenario())


def test_api_passes_queue_timeout(monkeypatch):
    task_queue = TaskQueue(max_concurrent=1, max_pending=10)
    client, headers = make_api(task_queue, monkeypatch)

    response = client.post(
        "/api/v1/research",
        headers=headers,
        json=research_body(queue_timeout=12),
    )

    assert response.status_code == 200, response.text
    task = task_queue.get_task(response.json()["task_id"])
    assert task.queue_timeout == 12


def test_execution_timeout_starts_after_worker_lock(monkeypatch):
    from gptr_service.core.queue import ResearchTask

    monkeypatch.setattr(config.service, "min_report_chars", 1)

    class FakeResearcher:
        def __init__(self, query, **kwargs):
            pass

        async def conduct_research(self):
            return "报告" * 100

    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = FakeResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)

    async def scenario():
        worker = GPTRWorker()
        queue = TaskQueue(max_concurrent=1, max_pending=10)
        task_id = await queue.submit(
            query="q",
            timeout=1,
            queue_timeout=0,
        )
        task = queue.get_task(task_id)
        await worker._execution_lock.acquire()
        queue_loop = asyncio.create_task(queue.start_worker(worker.execute))
        try:
            await asyncio.sleep(1.15)
            assert task.status.value == "pending"
            assert task.started_at is None
        finally:
            worker._execution_lock.release()

        for _ in range(100):
            if task.status.value in ("completed", "failed", "timeout", "cancelled"):
                break
            await asyncio.sleep(0.01)
        assert task.status.value == "completed", task.error
        assert task.started_at is not None
        queue_loop.cancel()
        await asyncio.gather(queue_loop, return_exceptions=True)

    asyncio.run(scenario())


class FakeResponse:
    def __init__(self, payload=None):
        self._payload = payload or {}

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


@pytest.mark.parametrize("exc_type", [asyncio.CancelledError, RuntimeError])
def test_client_cancels_remote_on_cancel_and_polling_error(monkeypatch, exc_type):
    client = GPTResearcherClient()
    cancel_calls = []

    class FakeHTTP:
        async def post(self, path, json):
            return FakeResponse({"task_id": "remote-cancel"})

        async def get(self, path):
            if exc_type is asyncio.CancelledError:
                raise exc_type()
            raise exc_type("poll failed")

        async def delete(self, path):
            cancel_calls.append(path)
            return FakeResponse()

    async def get_http():
        return FakeHTTP()

    original_sleep = asyncio.sleep

    async def zero_sleep(_seconds):
        await original_sleep(0)

    monkeypatch.setattr(client, "_get_client", get_http)
    monkeypatch.setattr("gptr_service.client.asyncio.sleep", zero_sleep)

    async def scenario():
        with pytest.raises(exc_type):
            await client.submit("q", timeout=60)

    asyncio.run(scenario())
    assert cancel_calls == ["/research/remote-cancel"]


def test_client_does_not_cancel_after_normal_result(monkeypatch):
    client = GPTResearcherClient()
    cancel_calls = []
    polls = 0

    class FakeHTTP:
        async def post(self, path, json):
            return FakeResponse({"task_id": "remote-done"})

        async def get(self, path):
            nonlocal polls
            polls += 1
            if polls == 1:
                return FakeResponse({"status": "running"})
            return FakeResponse({"status": "completed", "result": "ok"})

        async def delete(self, path):
            cancel_calls.append(path)
            return FakeResponse()

    async def get_http():
        return FakeHTTP()

    original_sleep = asyncio.sleep

    async def zero_sleep(_seconds):
        await original_sleep(0)

    monkeypatch.setattr(client, "_get_client", get_http)
    monkeypatch.setattr("gptr_service.client.asyncio.sleep", zero_sleep)

    assert asyncio.run(client.submit("q", timeout=60)) == "ok"
    assert cancel_calls == []


def test_json_patch_is_idempotent_and_does_not_stack():
    original_dumps = json.dumps
    while getattr(original_dumps, "_gptr_developer_role_patch", False):
        original_dumps = original_dumps._gptr_original_json_dumps
    json.dumps = original_dumps
    first = GPTRWorker()
    patched_once = json.dumps
    second = GPTRWorker()

    assert json.dumps is patched_once
    payload = {"messages": [{"role": "developer", "content": "x"}]}
    assert json.loads(patched_once(payload))["messages"][0]["role"] == "system"
    assert payload["messages"][0]["role"] == "developer"


def load_query_processing(monkeypatch):
    """按文件加载目标模块，并隔离其 LLM 依赖；不触发 GPTR 顶层导入。"""
    import importlib.util

    package_name = "gpt_researcher"
    root = types.ModuleType(package_name)
    root.__path__ = []
    actions = types.ModuleType(f"{package_name}.actions")
    actions.__path__ = [str(ROOT / "third_party/gpt_researcher/gpt_researcher/actions")]
    utils = types.ModuleType(f"{package_name}.utils")
    utils.__path__ = []
    llm = types.ModuleType(f"{package_name}.utils.llm")

    async def unused_create_chat_completion(*args, **kwargs):
        raise AssertionError("本测试不应调用 LLM")

    llm.create_chat_completion = unused_create_chat_completion
    prompts = types.ModuleType(f"{package_name}.prompts")
    prompts.PromptFamily = object
    config = types.ModuleType(f"{package_name}.config")
    config.Config = object
    provider = types.ModuleType(f"{package_name}.llm_provider")
    provider.__path__ = []
    generic = types.ModuleType(f"{package_name}.llm_provider.generic")
    generic.__path__ = []
    generic_base = types.ModuleType(f"{package_name}.llm_provider.generic.base")

    class ReasoningEfforts:
        Medium = "medium"

    generic_base.ReasoningEfforts = ReasoningEfforts
    for name, module in {
        package_name: root,
        f"{package_name}.actions": actions,
        f"{package_name}.utils": utils,
        f"{package_name}.utils.llm": llm,
        f"{package_name}.prompts": prompts,
        f"{package_name}.config": config,
        f"{package_name}.llm_provider": provider,
        f"{package_name}.llm_provider.generic": generic,
        f"{package_name}.llm_provider.generic.base": generic_base,
        "json_repair": types.SimpleNamespace(loads=lambda value: value),
    }.items():
        monkeypatch.setitem(sys.modules, name, module)

    path = ROOT / "third_party/gpt_researcher/gpt_researcher/actions/query_processing.py"
    spec = importlib.util.spec_from_file_location(f"{package_name}.actions.query_processing", path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


def test_first_search_runs_in_thread_and_event_loop_ticks(monkeypatch):
    query_processing = load_query_processing(monkeypatch)
    get_search_results = query_processing.get_search_results

    entered = threading.Event()
    release = threading.Event()
    search_calls = []

    class BlockingRetriever:
        def __init__(self, query, query_domains=None):
            pass

        def search(self, max_results=7):
            search_calls.append(max_results)
            entered.set()
            release.wait(timeout=2)
            return [{"title": "t", "href": "https://example.invalid", "body": "b"}]

    researcher = types.SimpleNamespace(
        cfg=types.SimpleNamespace(max_search_results_per_query=9)
    )

    async def scenario():
        task = asyncio.create_task(get_search_results(
            "q", BlockingRetriever, researcher=researcher
        ))
        for _ in range(100):
            if entered.is_set():
                break
            await asyncio.sleep(0.01)
        assert entered.is_set()
        ticker = 0

        async def tick():
            nonlocal ticker
            while not task.done():
                ticker += 1
                await asyncio.sleep(0.01)

        tick_task = asyncio.create_task(tick())
        await asyncio.sleep(0.08)
        assert ticker >= 2
        release.set()
        results = await asyncio.wait_for(task, timeout=1)
        await tick_task
        assert results and results[0]["title"] == "t"
        assert search_calls == [9]

    asyncio.run(scenario())
