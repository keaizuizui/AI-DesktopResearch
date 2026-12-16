#!/usr/bin/env python3
"""离线回归测试：服务凭据隔离、认证/容量、客户端取消与 CLI 评测语义。"""
import asyncio
import importlib
import json
import os
import sys
import tomllib
import types
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cli as cli_module  # noqa: E402
from gptr_service.api import routes  # noqa: E402
from gptr_service.client import GPTResearcherClient  # noqa: E402
from gptr_service.core.queue import ResearchTask, TaskPriority, TaskQueue  # noqa: E402
from gptr_service.core.worker import GPTRWorker  # noqa: E402


class FakeResponse:
    def __init__(self, payload=None, status_code=200):
        self._payload = payload or {}
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


def make_client(queue, monkeypatch, token="test-token", remote_client=False):
    monkeypatch.setenv("GPTR_API_TOKEN", token)
    monkeypatch.setattr(routes, "queue", queue)
    app = FastAPI()
    app.include_router(routes.router, prefix="/api/v1")
    kwargs = {"client": ("203.0.113.10", 50000)} if remote_client else {}
    return TestClient(app, **kwargs)


@pytest.fixture
def task_queue():
    return TaskQueue(max_concurrent=2, max_pending=100)


def auth_body():
    return {
        "query": "离线测试",
        "report_type": "research_report",
        "timeout": 60,
    }


def test_research_and_reload_require_token(task_queue, monkeypatch):
    client = make_client(task_queue, monkeypatch)
    headers = {"X-API-Token": "test-token"}

    assert client.get("/api/v1/health").status_code == 200

    protected_requests = [
        ("get", "/api/v1/research", None),
        ("get", "/api/v1/research/missing", None),
        ("delete", "/api/v1/research/missing", None),
        ("post", "/api/v1/research", auth_body()),
        ("post", "/api/v1/research/batch", {"tasks": [auth_body()]}),
        ("post", "/api/v1/config/reload", None),
    ]
    for method, path, body in protected_requests:
        kwargs = {"json": body} if body is not None else {}
        response = getattr(client, method)(path, **kwargs)
        assert response.status_code == 401, (method, path, response.status_code)

    wrong = client.get("/api/v1/research", headers={"X-API-Token": "wrong"})
    assert wrong.status_code == 401

    fake_task = ResearchTask(task_id="health", query="q")
    monkeypatch.setattr(task_queue, "get_task", lambda task_id: fake_task)
    fake_health = client.get("/api/v1/research/health")
    assert fake_health.status_code == 401

    ok = client.post("/api/v1/research", json=auth_body(), headers=headers)
    assert ok.status_code == 200
    assert ok.json()["task_id"]


def test_empty_token_only_allows_loopback(task_queue, monkeypatch):
    monkeypatch.delenv("GPTR_API_TOKEN", raising=False)
    monkeypatch.setattr(routes, "queue", task_queue)
    app = FastAPI()
    app.include_router(routes.router, prefix="/api/v1")

    class ClientScopeMiddleware:
        def __init__(self, app, host):
            self.app = app
            self.host = host

        async def __call__(self, scope, receive, send):
            if scope["type"] == "http":
                scope["client"] = (self.host, 50000)
            await self.app(scope, receive, send)

    loopback_app = ClientScopeMiddleware(app, "127.0.0.1")
    assert TestClient(loopback_app).get("/api/v1/research").status_code == 200

    remote_app = ClientScopeMiddleware(app, "203.0.113.10")
    assert TestClient(remote_app).get("/api/v1/research").status_code == 403


def test_nonloopback_startup_without_token_is_rejected(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GPTR_API_TOKEN", raising=False)
    monkeypatch.delenv("SERVICE_HOST", raising=False)
    monkeypatch.setenv("GPTR_HOST", "0.0.0.0")

    async def fake_probe(*args, **kwargs):
        return {"enabled": False}

    import gptr_service.core.embedding_check as embedding_check
    import gptr_service.core.keepalive as keepalive_module
    import gptr_service.main as service_main

    monkeypatch.setattr(embedding_check, "probe_embedding", fake_probe)
    monkeypatch.setattr(keepalive_module.keepalive, "start", lambda: None)
    monkeypatch.setattr(keepalive_module.keepalive, "stop", lambda: None)
    monkeypatch.setattr(keepalive_module.system_keepalive, "prevent_sleep", lambda: None)
    monkeypatch.setattr(keepalive_module.system_keepalive, "allow_sleep", lambda: None)

    with pytest.raises(RuntimeError, match="GPTR_API_TOKEN"):
        with TestClient(service_main.app):
            pass


def test_pending_capacity_and_batch_limit(task_queue, monkeypatch):
    task_queue.max_pending = 1
    client = make_client(task_queue, monkeypatch)
    headers = {"X-API-Token": "test-token"}

    assert client.post("/api/v1/research", json=auth_body(), headers=headers).status_code == 200
    limited = client.post("/api/v1/research", json=auth_body(), headers=headers)
    assert limited.status_code == 429

    task_queue.max_pending = 100
    batch = {"tasks": [auth_body() for _ in range(21)]}
    too_large = client.post("/api/v1/research/batch", json=batch, headers=headers)
    assert too_large.status_code == 400
    assert task_queue.get_all_tasks() and len(task_queue.get_all_tasks()) == 1

    task_queue.max_pending = 2
    batch_two = {"tasks": [auth_body(), auth_body()]}
    no_partial = client.post("/api/v1/research/batch", json=batch_two, headers=headers)
    assert no_partial.status_code == 429
    assert len(task_queue.get_all_tasks()) == 1


def test_worker_serializes_environment_and_covers_delayed_client_reads(monkeypatch):
    import gptr_service.config.settings as settings

    monkeypatch.setattr(settings.config.llm, "api_key", "global-key")
    monkeypatch.setattr(settings.config.llm, "base_url", "https://global.invalid/v1")
    monkeypatch.setattr(settings.config.service, "min_report_chars", 1)
    monkeypatch.setattr(settings.config.service, "task_timeout", 5)

    instances = []

    class FakeResearcher:
        active = 0
        max_active = 0

        def __init__(self, query, **kwargs):
            self.query = query
            self.init_key = os.environ.get("OPENAI_API_KEY")
            self.init_url = os.environ.get("OPENAI_BASE_URL")
            self.init_retriever = os.environ.get("RETRIEVER")
            self.late_key = None
            self.late_url = None
            self.late_retriever = None
            instances.append(self)

        async def conduct_research(self):
            type(self).active += 1
            type(self).max_active = max(type(self).max_active, type(self).active)
            await asyncio.sleep(0.03)
            # 模拟第三方客户端在请求发出时才读取环境变量。
            self.late_key = os.environ.get("OPENAI_API_KEY")
            self.late_url = os.environ.get("OPENAI_BASE_URL")
            self.late_retriever = os.environ.get("RETRIEVER")
            type(self).active -= 1
            return "离线报告" * 50

    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = FakeResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)

    worker = GPTRWorker()

    def task(index):
        return ResearchTask(
            task_id=f"t{index}",
            query=f"q{index}",
            config={
                "llm_api_key": f"key-{index}",
                "llm_base_url": f"https://key-{index}.invalid/v1",
                "search_provider": f"retriever-{index}",
            },
            priority=TaskPriority.NORMAL,
            timeout=5,
        )

    async def run():
        tasks = [task(1), task(2)]
        await asyncio.gather(*(worker.execute(t) for t in tasks))
        assert worker._execution_lock.locked() is False

    asyncio.run(run())

    by_query = {item.query: item for item in instances}
    for index in (1, 2):
        item = by_query[f"q{index}"]
        assert item.init_key == item.late_key == f"key-{index}"
        assert item.init_url == item.late_url == f"https://key-{index}.invalid/v1"
        assert item.init_retriever == item.late_retriever == f"retriever-{index}"
    assert FakeResearcher.max_active == 1


@pytest.mark.parametrize("poll_times_out", [False, True])
def test_client_cancels_remote_task_on_timeout(monkeypatch, poll_times_out):
    client = GPTResearcherClient()
    cancel_calls = []

    class FakeHTTPClient:
        async def post(self, path, json):
            return FakeResponse({"task_id": "remote-1"})

        async def get(self, path):
            if poll_times_out:
                raise asyncio.TimeoutError()
            return FakeResponse({"status": "pending"})

        async def delete(self, path):
            cancel_calls.append(path)
            return FakeResponse(status_code=200)

    fake_http = FakeHTTPClient()
    original_sleep = asyncio.sleep

    async def get_http():
        return fake_http

    monkeypatch.setattr(client, "_get_client", get_http)
    monkeypatch.setattr("gptr_service.client.asyncio.sleep", lambda _seconds: original_sleep(0))

    async def run():
        if poll_times_out:
            with pytest.raises(TimeoutError):
                await client.submit("query", timeout=60)
        else:
            with pytest.raises(TimeoutError):
                await client.submit("query", timeout=0)

    asyncio.run(run())
    assert cancel_calls == ["/research/remote-1"]


def test_client_cancels_on_httpx_timeout(monkeypatch):
    client = GPTResearcherClient()
    cancel_calls = []

    class TimeoutHTTPClient:
        async def post(self, path, json):
            return FakeResponse({"task_id": "remote-httpx"})

        async def get(self, path):
            raise httpx.ReadTimeout("offline timeout")

        async def delete(self, path):
            cancel_calls.append(path)
            return FakeResponse(status_code=200)

    async def get_http():
        return TimeoutHTTPClient()

    original_sleep = asyncio.sleep
    monkeypatch.setattr(client, "_get_client", get_http)
    monkeypatch.setattr("gptr_service.client.asyncio.sleep", lambda _seconds: original_sleep(0))

    with pytest.raises(TimeoutError):
        asyncio.run(client.submit("query", timeout=60))
    assert cancel_calls == ["/research/remote-httpx"]


def test_client_sends_configured_token(monkeypatch):
    monkeypatch.setenv("GPTR_API_TOKEN", "secret")
    client = GPTResearcherClient()
    assert client.api_token == "secret"
    assert client._default_headers()["X-API-Token"] == "secret"


def load_cli(monkeypatch):
    for path in (str(ROOT / "调研工具"), str(ROOT)):
        if path not in sys.path:
            sys.path.insert(0, path)
    return importlib.reload(cli_module)


def test_run_single_unique_task_id_and_explicit_resume(monkeypatch):
    cli = load_cli(monkeypatch)
    captured = []

    class FakeBot:
        def __init__(self, cfg, gui=None, **kwargs):
            self.cfg = dict(cfg)
            self.budget_kwargs = kwargs
            captured.append(self.cfg)
            self.claim_ledger = None
            self.cost_tracker = None
            self.all_materials = []
            self.chapters_md = []
            self.report_title = "t"

        async def run(self, task):
            return None

    monkeypatch.setattr(cli, "FusionResearchBot", FakeBot)
    monkeypatch.setattr(cli, "apply_config_to_env", lambda cfg: None)

    base = {"output_dir": "/tmp/out", "task_id": "fixed-id"}
    cli.run_single("q1", base, deliver=False)
    cli.run_single("q2", base, deliver=False)
    assert captured[0]["task_id"] != captured[1]["task_id"]
    assert captured[0]["task_id"] != "fixed-id"
    assert "resume_task_id" not in captured[0]

    resume = {"output_dir": "/tmp/out", "resume_task_id": "resume-1"}
    cli.run_single("q3", resume, deliver=False)
    assert captured[2]["resume_task_id"] == "resume-1"
    assert captured[2]["task_id"] == "resume-1"


def write_questions(path, questions):
    path.write_text(json.dumps({"questions": questions}, ensure_ascii=False), encoding="utf-8")


def test_eval_preflights_every_question_before_limit(monkeypatch, tmp_path):
    cli = load_cli(monkeypatch)
    questions = tmp_path / "questions.json"
    write_questions(questions, [
        {"id": "Q1", "task": "ok"},
        {"id": "Q2"},
    ])
    with pytest.raises(SystemExit, match="第 2 条"):
        cli.main(["eval", "--questions", str(questions), "--limit", "1", "--dry-run"])


def test_eval_legacy_question_without_id_gets_stable_fallback(monkeypatch, tmp_path):
    cli = load_cli(monkeypatch)
    questions = tmp_path / "legacy.json"
    write_questions(questions, [{"task": "legacy q"}])
    assert cli.main([
        "eval", "--questions", str(questions), "--dry-run",
    ]) == 0


@pytest.mark.parametrize("value", ["0", "-1"])
def test_eval_rejects_nonpositive_limit(monkeypatch, value):
    cli = load_cli(monkeypatch)
    with pytest.raises(SystemExit) as exc:
        cli.main(["eval", "--limit", value, "--dry-run"])
    assert exc.value.code == 2


def setup_eval(monkeypatch, tmp_path, results):
    cli = load_cli(monkeypatch)
    questions = tmp_path / "questions.json"
    write_questions(questions, [
        {"id": "Q1", "task": "q1"},
        {"id": "Q2", "task": "q2"},
    ])
    monkeypatch.setattr(cli, "load_config", lambda preset=None: {
        "output_dir": str(tmp_path / "base-output"),
        "llm_api_key": "offline-key",
    })
    monkeypatch.setattr(cli, "run_single", results["run_single"])
    return cli, questions


def test_eval_separates_output_dirs_and_gate_exit_code(monkeypatch, tmp_path):
    captured = []

    def fake_run(task, cfg, deliver=True):
        captured.append(dict(cfg))
        return {
            "materials": 0,
            "claims_total": 0,
            "support_ratio": 0,
            "gate_passed": False,
            "report_path": str(Path(cfg["output_dir"]) / "report.docx"),
        }

    cli, questions = setup_eval(monkeypatch, tmp_path, {"run_single": fake_run})
    results_dir = tmp_path / "results"
    argv = [
        "eval", "--questions", str(questions), "--results-dir", str(results_dir),
    ]
    assert cli.main(argv) == 0  # 门禁失败默认只报告。
    assert len(captured) == 2
    assert captured[0]["output_dir"] != captured[1]["output_dir"]
    assert Path(captured[0]["output_dir"]).parent == Path(captured[1]["output_dir"]).parent

    assert cli.main(argv + ["--fail-on-gate"]) == 1
    run_dirs = [p for p in results_dir.iterdir() if p.is_dir()]
    payloads = [json.loads((p / "metrics.json").read_text(encoding="utf-8")) for p in run_dirs]
    assert all(item["run_completed"] is True for payload in payloads for item in payload)
    assert all(item["report_delivered"] is True for payload in payloads for item in payload)
    assert all(item["gate_passed"] is False for payload in payloads for item in payload)


def test_eval_delivery_failure_and_execution_failure_are_nonzero(monkeypatch, tmp_path):
    def fake_run(task, cfg, deliver=True):
        if task == "q2":
            raise RuntimeError("offline execution failed")
        return {
            "materials": 0,
            "claims_total": 0,
            "support_ratio": None,
            "gate_passed": True,
            "deliver_error": "docx failed",
        }

    cli, questions = setup_eval(monkeypatch, tmp_path, {"run_single": fake_run})
    code = cli.main([
        "eval", "--questions", str(questions), "--results-dir", str(tmp_path / "results"),
    ])
    assert code == 1
    run_dir = next(p for p in (tmp_path / "results").iterdir() if p.is_dir())
    payload = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
    assert payload[0]["run_completed"] is True
    assert payload[0]["report_delivered"] is False
    assert payload[1]["run_completed"] is False
    assert payload[1]["report_delivered"] is False


def test_wheel_config_and_runtime_dependencies_include_research_pipeline():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    packages = project["tool"]["setuptools"]["packages"]
    assert "research_tool" in packages
    assert "shared" in packages
    assert "shared.search" in packages
    assert "xiaozui_eval" in packages
    package_data = project["tool"]["setuptools"]["package-data"]
    assert "research_config.example.json" in package_data["research_tool"]
    assert "*.json" not in package_data["research_tool"]
    assert project["tool"]["setuptools"]["include-package-data"] is False
    assert "*.json" in package_data["shared.search"]
    assert "questions.json" in package_data["xiaozui_eval"]

    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    assert "rank-bm25" in requirements.lower()
