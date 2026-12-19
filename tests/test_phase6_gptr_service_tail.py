#!/usr/bin/env python3
"""Phase 6 GPTR 服务尾巴契约测试（全部离线 fake）。"""
import asyncio
import sys
import types
from types import SimpleNamespace

import pytest

from gptr_service.api import routes
from gptr_service.client import GPTResearcherClient
from gptr_service.config.settings import config
from gptr_service.core.queue import ResearchTask, TaskStatus
from gptr_service.core.worker import GPTRWorker


class _FakeResearcher:
    instances = []

    def __init__(self, query, report_type="research_report", tone="Objective", **kwargs):
        self.query = query
        self.cfg = SimpleNamespace()
        self.agent = "researcher"
        self.role = "analyst"
        self.visited_urls = {"https://a.example/x", "https://b.example/y"}
        self.sub_queries = ["q1", "q2"]
        self.write_report_called = False
        self.__class__.instances.append(self)

    async def conduct_research(self):
        return (
            "Source: https://a.example/x\nTitle: A\nContent: 内容A\n\n"
            "Source: https://b.example/y\nTitle: B\nContent: 内容B"
        )

    async def write_report(self):
        self.write_report_called = True
        return "SHOULD NOT BE USED"

    def get_costs(self):
        return 0.25


def _install_fake(monkeypatch, researcher_cls=_FakeResearcher):
    researcher_cls.instances = []
    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = researcher_cls
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)
    monkeypatch.setattr(config.service, "min_report_chars", 1)


def test_execute_without_return_artifacts_keeps_legacy_shape(monkeypatch):
    _install_fake(monkeypatch)
    task = ResearchTask(task_id="t-legacy", query="q", config={})
    text = asyncio.run(GPTRWorker().execute_unlocked(task))
    assert isinstance(text, str)
    assert "Source: https://a.example/x" in text
    assert task.artifacts is None
    assert _FakeResearcher.instances[-1].write_report_called is False


def test_execute_with_return_artifacts_collects_tail_without_write_report(monkeypatch):
    _install_fake(monkeypatch)
    task = ResearchTask(
        task_id="t-tail",
        query="q",
        config={"return_artifacts": True},
    )
    text = asyncio.run(GPTRWorker().execute_unlocked(task))
    assert isinstance(text, str)
    artifacts = task.artifacts
    assert artifacts["schema"] == "gptr_tail.v1"
    assert set(artifacts["visited_urls"]) == {
        "https://a.example/x", "https://b.example/y"}
    assert artifacts["usage"] == {
        "status": "reported", "estimated_cost": 0.25, "currency": "USD"}
    meta = artifacts["meta"]
    assert meta["agent"] == "researcher"
    assert meta["role"] == "analyst"
    assert meta["report_generated"] is False
    assert meta["sub_queries"] == ["q1", "q2"]
    assert meta["elapsed_seconds"] >= 0
    assert _FakeResearcher.instances[-1].write_report_called is False


def test_worker_zero_cost_is_not_recorded(monkeypatch):
    _install_fake(monkeypatch)
    monkeypatch.setattr(_FakeResearcher, "get_costs", lambda self: 0.0)
    task = ResearchTask(
        task_id="t-zero",
        query="q",
        config={"return_artifacts": True},
    )
    asyncio.run(GPTRWorker().execute_unlocked(task))
    assert task.artifacts["usage"] == {"status": "not_recorded"}


def test_worker_scrubs_secret_in_visited_urls(monkeypatch):
    secret = "sk-abcdefghijklmnopqrstuvwxyz123456"

    class _SecretResearcher(_FakeResearcher):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.visited_urls = {f"https://a.example/x?api_key={secret}"}

    _install_fake(monkeypatch, _SecretResearcher)
    task = ResearchTask(
        task_id="t-secret",
        query="q",
        config={"return_artifacts": True},
    )
    asyncio.run(GPTRWorker().execute_unlocked(task))
    serialized = str(task.artifacts["visited_urls"])
    assert secret not in serialized
    assert "***REDACTED***" in serialized


def test_worker_handles_missing_sub_queries(monkeypatch):
    class _NoSubQueries(_FakeResearcher):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            del self.sub_queries

    _install_fake(monkeypatch, _NoSubQueries)
    task = ResearchTask(
        task_id="t-nosub",
        query="q",
        config={"return_artifacts": True},
    )
    asyncio.run(GPTRWorker().execute_unlocked(task))
    assert task.artifacts["schema"] == "gptr_tail.v1"
    assert "sub_queries" not in task.artifacts["meta"]


def test_worker_return_artifacts_requires_strict_true(monkeypatch):
    _install_fake(monkeypatch)
    task = ResearchTask(
        task_id="t-str",
        query="q",
        config={"return_artifacts": "false"},
    )
    text = asyncio.run(GPTRWorker().execute_unlocked(task))
    assert isinstance(text, str)
    assert task.artifacts is None


def test_worker_artifact_collection_failure_does_not_fail_research(monkeypatch):
    class _ExplodingVisited(_FakeResearcher):
        @property
        def visited_urls(self):
            raise RuntimeError("boom")

        @visited_urls.setter
        def visited_urls(self, value):
            return None

    _install_fake(monkeypatch, _ExplodingVisited)
    task = ResearchTask(
        task_id="t-explode",
        query="q",
        config={"return_artifacts": True},
    )
    text = asyncio.run(GPTRWorker().execute_unlocked(task))
    assert isinstance(text, str)
    assert task.artifacts is None


def test_research_task_to_dict_includes_optional_artifacts():
    task = ResearchTask(task_id="t-dict", query="q")
    payload = task.to_dict()
    assert "artifacts" in payload
    assert payload["artifacts"] is None
    task.artifacts = {"schema": "gptr_tail.v1"}
    assert task.to_dict()["artifacts"] == {"schema": "gptr_tail.v1"}


def test_task_status_response_exposes_optional_artifacts(monkeypatch):
    task = ResearchTask(
        task_id="t-status",
        query="q",
        status=TaskStatus.COMPLETED,
        result="R",
        artifacts={"schema": "gptr_tail.v1"},
    )
    task.started_at = 1.0
    task.completed_at = 2.0
    monkeypatch.setattr(routes.queue, "get_task", lambda tid: task)
    response = asyncio.run(routes.get_task_status("t-status"))
    assert response.artifacts == {"schema": "gptr_tail.v1"}

    plain = routes.TaskStatusResponse(
        task_id="t-plain",
        status="running",
        progress=0,
        stage="",
        created_at=1,
        started_at=None,
        completed_at=None,
        elapsed=None,
        result=None,
        error=None,
    )
    assert plain.artifacts is None


class _FakeHttpResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class _FakeHttpxClient:
    def __init__(self, payloads):
        self._payloads = list(payloads)
        self.posts = []
        self.gets = []
        self.is_closed = False

    async def post(self, url, json=None, **kwargs):
        self.posts.append(json)
        return _FakeHttpResponse(self._payloads.pop(0))

    async def get(self, url, **kwargs):
        self.gets.append(url)
        return _FakeHttpResponse(self._payloads.pop(0))

    async def aclose(self):
        return None


def test_client_submit_with_meta_passes_artifacts_only_when_present(monkeypatch):
    async def _no_sleep(*_args, **_kwargs):
        return None

    monkeypatch.setattr(asyncio, "sleep", _no_sleep)

    artifacts = {
        "schema": "gptr_tail.v1",
        "visited_urls": ["https://a.example/x"],
        "usage": {"status": "not_recorded"},
        "meta": {"report_generated": False},
    }
    http = _FakeHttpxClient([
        {"task_id": "g1", "status": "pending"},
        {"task_id": "g1", "status": "completed", "result": "R", "artifacts": artifacts},
    ])
    client = GPTResearcherClient(base_url="http://stub.invalid/api/v1")
    client._client = http
    report, meta = asyncio.run(client.submit_with_meta(query="q", timeout=1))
    assert report == "R"
    assert meta["gptr_task_id"] == "g1"
    assert meta["gptr_session_id"] == ""
    assert meta["artifacts"] == artifacts

    http_old = _FakeHttpxClient([
        {"task_id": "g2", "status": "pending"},
        {"task_id": "g2", "status": "completed", "result": "R2"},
    ])
    client_old = GPTResearcherClient(base_url="http://stub.invalid/api/v1")
    client_old._client = http_old
    report2, meta2 = asyncio.run(client_old.submit_with_meta(query="q", timeout=1))
    assert report2 == "R2"
    assert meta2 == {"gptr_task_id": "g2", "gptr_session_id": ""}
