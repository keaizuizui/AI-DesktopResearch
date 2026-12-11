#!/usr/bin/env python3
"""第四轮 GPTR 运行时回归：凭据隔离、依赖、超时线程隔离与客户端等待预算。

全部测试离线：不访问网络、不调用真实 LLM/Ollama，也不启动子进程。
"""
import asyncio
import copy
import importlib.util
import json
import os
import sys
import threading
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "third_party" / "gpt_researcher"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from gptr_service.client import GPTResearcherClient  # noqa: E402
from gptr_service.config.settings import config  # noqa: E402
from gptr_service.core.queue import ResearchTask, TaskQueue  # noqa: E402
from gptr_service.core.worker import GPTRWorker  # noqa: E402


@pytest.fixture(autouse=True)
def preserve_process_state():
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


def load_deepseek_retriever():
    """按文件加载，避免触发 gpt_researcher 包顶层的重型导入。"""
    path = (
        ROOT
        / "third_party/gpt_researcher/gpt_researcher/retrievers/deepseek/deepseek.py"
    )
    spec = importlib.util.spec_from_file_location(
        "offline_deepseek_retriever", path
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.DeepSeekSearch


def test_deepseek_retriever_does_not_implicitly_use_task_openai_key(monkeypatch):
    retriever_cls = load_deepseek_retriever()
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("GPTR_DEEPSEEK_FALLBACK_TO_LLM", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "task-third-party-llm-secret")

    retriever = retriever_cls("offline query")

    assert retriever.api_key == ""


def test_deepseek_retriever_requires_explicit_switch_for_legacy_llm_key(monkeypatch):
    retriever_cls = load_deepseek_retriever()
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "legacy-global-llm")
    monkeypatch.delenv("GPTR_DEEPSEEK_FALLBACK_TO_LLM", raising=False)
    assert retriever_cls("q").api_key == ""

    monkeypatch.setenv("GPTR_DEEPSEEK_FALLBACK_TO_LLM", "1")
    assert retriever_cls("q").api_key == "legacy-global-llm"

    monkeypatch.setenv("DEEPSEEK_API_KEY", "explicit-search")
    assert retriever_cls("q").api_key == "explicit-search"


def test_gptr_extra_includes_langchain_ollama():
    tomllib = pytest.importorskip("tomllib")
    with (ROOT / "pyproject.toml").open("rb") as handle:
        project = tomllib.load(handle)

    dependencies = project["project"]["optional-dependencies"]["gptr"]
    assert any(
        dep.split(">=", 1)[0].split("==", 1)[0].strip() == "langchain-ollama"
        for dep in dependencies
    )


@pytest.mark.parametrize(
    ("task_search_key", "expected_key"),
    [(None, ""), ("explicit-task-search", "explicit-task-search")],
)
def test_worker_empty_global_search_stays_empty_but_task_key_wins(
    monkeypatch, task_search_key, expected_key
):
    retriever_cls = load_deepseek_retriever()
    monkeypatch.setattr(config.llm, "api_key", "global-llm")
    monkeypatch.setattr(config.llm, "base_url", "https://global.invalid/v1")
    monkeypatch.setattr(config.search, "deepseek_api_key", "")
    monkeypatch.setattr(config.service, "min_report_chars", 1)

    captured = {}

    class FakeResearcher:
        def __init__(self, query, **kwargs):
            self.cfg = types.SimpleNamespace()

        async def conduct_research(self):
            captured["search_env"] = os.environ.get("DEEPSEEK_API_KEY")
            captured["retriever_key"] = retriever_cls("q").api_key
            return "报告" * 100

    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = FakeResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)

    task_config = {
        "llm_api_key": "task-third-party-llm",
        "llm_base_url": "https://arbitrary.invalid/v1",
    }
    if task_search_key is not None:
        task_config["search_api_key"] = task_search_key
    task = ResearchTask(
        task_id=f"search-key-{expected_key or 'empty'}",
        query="q",
        config=task_config,
        timeout=5,
    )

    asyncio.run(GPTRWorker().execute(task))

    assert captured["search_env"] == expected_key
    assert captured["retriever_key"] == expected_key


async def wait_until(predicate, timeout=2.0, message="condition not met"):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        if loop.time() >= deadline:
            raise AssertionError(message)
        await asyncio.sleep(0.01)


@pytest.mark.parametrize("cancel_running", [False, True])
def test_timeout_and_cancel_keep_execution_slot_until_blocking_thread_exits(
    monkeypatch, cancel_running
):
    """旧的 wait_for/cancel 会立刻释放锁；同步线程却仍在运行并共享 os.environ。"""
    monkeypatch.setattr(config.service, "min_report_chars", 1)
    monkeypatch.setattr(config.llm, "api_key", "global-llm")
    monkeypatch.setattr(config.llm, "base_url", "https://global.invalid/v1")

    entered = threading.Event()
    release_thread = threading.Event()
    second_started = threading.Event()
    order = []
    thread_env = {}

    class FakeResearcher:
        def __init__(self, query, **kwargs):
            self.query = query
            self.cfg = types.SimpleNamespace()

        def _blocking_sync_work(self):
            order.append("first-thread-enter")
            thread_env["at_enter"] = os.environ.get("OPENAI_API_KEY")
            entered.set()
            release_thread.wait(timeout=5)
            # 线程即将退出前，任务环境仍必须属于第一个任务。
            thread_env["before_exit"] = os.environ.get("OPENAI_API_KEY")
            order.append("first-thread-exit")
            return "sync-done"

        async def conduct_research(self):
            if self.query == "first":
                await asyncio.to_thread(self._blocking_sync_work)
            else:
                order.append("second-start")
                second_started.set()
            return "报告" * 100

    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = FakeResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)

    expected_status = "cancelled" if cancel_running else "timeout"

    async def scenario():
        worker = GPTRWorker()
        task_queue = TaskQueue(max_concurrent=1, max_pending=10)
        first_id = await task_queue.submit(
            query="first",
            config={
                "llm_api_key": "first-task-key",
                "llm_base_url": "https://first.invalid/v1",
            },
            timeout=5 if cancel_running else 0.15,
            queue_timeout=0,
        )
        second_id = await task_queue.submit(
            query="second",
            config={
                "llm_api_key": "second-task-key",
                "llm_base_url": "https://second.invalid/v1",
            },
            timeout=5,
            queue_timeout=0,
        )
        first = task_queue.get_task(first_id)
        second = task_queue.get_task(second_id)
        queue_loop = asyncio.create_task(task_queue.start_worker(worker.execute))

        try:
            await wait_until(entered.is_set, message="首个阻塞线程未启动")

            if cancel_running:
                assert await task_queue.cancel(first_id) is True
            else:
                await wait_until(
                    lambda: first.status.value == "timeout",
                    message="首任务未在预期时间内标记 timeout",
                )

            # 给旧实现足够时间错误地启动第二任务；新实现此时必须仍在等待线程。
            await asyncio.sleep(0.25)
            assert second_started.is_set() is False, (
                "旧同步线程尚未退出，第二任务已启动，可能共享/恢复 os.environ"
            )
            assert second.status.value == "pending"
            assert first.status.value == expected_status

            release_thread.set()
            await wait_until(
                lambda: second.status.value == "completed",
                timeout=3.0,
                message=f"第二任务未继续完成，状态={second.status.value} {second.error}",
            )
            await wait_until(
                lambda: first.task_id not in task_queue._running,
                timeout=1.0,
                message="首任务底层执行结束后仍未清理 running 记录",
            )
            assert first.status.value == expected_status
            assert second.result
            assert order.index("first-thread-exit") < order.index("second-start")
            assert thread_env == {
                "at_enter": "first-task-key",
                "before_exit": "first-task-key",
            }
            assert os.environ.get("OPENAI_API_KEY") not in (
                "first-task-key", "second-task-key"
            )
            assert worker._execution_lock.locked() is False
        finally:
            release_thread.set()
            queue_loop.cancel()
            await asyncio.gather(queue_loop, return_exceptions=True)
            await task_queue.shutdown()

    asyncio.run(scenario())


def test_external_runner_cancellation_still_waits_for_thread_and_queue_continues(
    monkeypatch,
):
    """即使 queue 的 runner Task 被直接取消，也不能提前释放执行锁。"""
    monkeypatch.setattr(config.service, "min_report_chars", 1)
    entered = threading.Event()
    release_thread = threading.Event()
    second_started = threading.Event()

    class FakeResearcher:
        def __init__(self, query, **kwargs):
            self.query = query
            self.cfg = types.SimpleNamespace()

        async def conduct_research(self):
            if self.query == "first":
                await asyncio.to_thread(self._block)
            else:
                second_started.set()
            return "报告" * 100

        def _block(self):
            entered.set()
            release_thread.wait(timeout=5)

    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = FakeResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)

    async def scenario():
        worker = GPTRWorker()
        task_queue = TaskQueue(max_concurrent=1, max_pending=10)
        first_id = await task_queue.submit(query="first", timeout=5, queue_timeout=0)
        second_id = await task_queue.submit(query="second", timeout=5, queue_timeout=0)
        first = task_queue.get_task(first_id)
        second = task_queue.get_task(second_id)
        queue_loop = asyncio.create_task(task_queue.start_worker(worker.execute))
        try:
            await wait_until(entered.is_set)
            runner = task_queue._running[first_id]
            runner.cancel()
            await wait_until(
                lambda: first.status.value == "cancelled",
                message="runner 取消后任务未标记 cancelled",
            )
            await asyncio.sleep(0.15)
            assert not second_started.is_set()

            release_thread.set()
            await wait_until(
                lambda: second.status.value == "completed",
                timeout=3.0,
                message=f"队列未继续: {second.status.value} {second.error}",
            )
        finally:
            release_thread.set()
            queue_loop.cancel()
            await asyncio.gather(queue_loop, return_exceptions=True)
            await task_queue.shutdown()

    asyncio.run(scenario())


class FakeResponse:
    def __init__(self, payload=None, status_code=200):
        self._payload = payload or {}
        self.status_code = status_code

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def install_fake_clock(monkeypatch):
    """让客户端轮询 sleep 推进虚拟 monotonic 时钟，测试无需真实等待。"""
    clock = types.SimpleNamespace(now=1000.0)

    def fake_monotonic():
        return clock.now

    monkeypatch.setattr("gptr_service.client.time.monotonic", fake_monotonic)
    real_sleep = asyncio.sleep

    async def fake_sleep(delay, *args, **kwargs):
        if delay is not None:
            clock.now += max(0.0, float(delay))
        await real_sleep(0)

    monkeypatch.setattr("gptr_service.client.asyncio.sleep", fake_sleep)
    return clock


def test_client_queue_budget_excludes_queue_timeout_from_execution_timeout(
    monkeypatch,
):
    client = GPTResearcherClient()
    clock = install_fake_clock(monkeypatch)
    delete_calls = []
    poll_times = []

    class FakeHTTP:
        async def post(self, path, json):
            return FakeResponse({"task_id": "remote-queued-budget"})

        async def get(self, path):
            poll_times.append(clock.now)
            # timeout=5 已过去，但 queue_timeout=10 仍在总预算内。
            if clock.now >= 1007:
                return FakeResponse({"status": "completed", "result": "ok"})
            return FakeResponse({"status": "running"})

        async def delete(self, path):
            delete_calls.append(path)
            return FakeResponse(status_code=200)

    async def get_http():
        return FakeHTTP()

    monkeypatch.setattr(client, "_get_client", get_http)

    result = asyncio.run(client.submit("q", timeout=5, queue_timeout=10))

    assert result == "ok"
    assert any(now > 1005 for now in poll_times), "测试未覆盖超过 timeout 的排队时段"
    assert delete_calls == []


def test_client_still_has_total_fallback_cancel(monkeypatch):
    client = GPTResearcherClient()
    clock = install_fake_clock(monkeypatch)
    delete_calls = []

    class FakeHTTP:
        async def post(self, path, json):
            return FakeResponse({"task_id": "remote-stuck"})

        async def get(self, path):
            # 第一次轮询后直接跳到很远的未来，模拟 HTTP 阻塞/时钟推进。
            clock.now += 10_000
            return FakeResponse({"status": "running"})

        async def delete(self, path):
            delete_calls.append(path)
            return FakeResponse(status_code=200)

    async def get_http():
        return FakeHTTP()

    monkeypatch.setattr(client, "_get_client", get_http)

    with pytest.raises(TimeoutError):
        asyncio.run(client.submit("q", timeout=1, queue_timeout=2))

    assert delete_calls == ["/research/remote-stuck"]


def test_client_cancelled_terminal_state_does_not_delete_again(monkeypatch):
    client = GPTResearcherClient()
    delete_calls = []

    class FakeHTTP:
        async def post(self, path, json):
            return FakeResponse({"task_id": "remote-cancelled"})

        async def get(self, path):
            return FakeResponse({
                "status": "cancelled",
                "error": "Task was cancelled",
            })

        async def delete(self, path):
            delete_calls.append(path)
            return FakeResponse(status_code=200)

    async def get_http():
        return FakeHTTP()

    real_sleep = asyncio.sleep

    async def zero_sleep(_seconds):
        await real_sleep(0)

    monkeypatch.setattr(client, "_get_client", get_http)
    monkeypatch.setattr("gptr_service.client.asyncio.sleep", zero_sleep)

    with pytest.raises(RuntimeError, match="cancelled"):
        asyncio.run(client.submit("q", timeout=60))

    assert delete_calls == []
