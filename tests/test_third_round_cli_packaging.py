#!/usr/bin/env python3
"""离线集成回归：CLI 交付/澄清指标、GPTR 隔离、wheel 完整性与旧测试真实性。"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
import types
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL_DIR = ROOT / "调研工具"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(TOOL_DIR) not in sys.path:
    sys.path.insert(0, str(TOOL_DIR))

import cli as cli_module  # noqa: E402


class RecordingBot:
    instances = []
    run_error = None
    after_run = None
    pipeline_mode = "regular"
    eval_metrics = None

    def __init__(self, cfg, gui=None, **kwargs):
        self.cfg = dict(cfg)
        self.budget_kwargs = {
            key: kwargs.get(key) for key in ("search_budget", "search_budget_explicit")
        }
        self.gui = gui
        self.llm = types.SimpleNamespace()
        self.claim_ledger = None
        self.cost_tracker = None
        self.all_materials = []
        self.chapters_md = ["## 第一章\n\n正文"]
        self.report_title = "离线报告"
        self._state_store = types.SimpleNamespace(
            data={"pipeline_mode": self.pipeline_mode}
        )
        self.clarify_context = ""
        self.refined_task = "原题"
        self.delivered = []
        self.delivery_failures = []
        self.searcher = types.SimpleNamespace()
        self.instances.append(self)

    async def run(self, task):
        if self.after_run:
            self.after_run(self)
        if self.run_error:
            raise self.run_error

    def get_eval_metrics(self):
        return dict(self.eval_metrics or {})

    def add_action_plan(self):
        return ""

    def _get_source_appendix(self):
        return ""

    def mark_output_delivered(self, path):
        self.delivered.append(str(path))
        self._state_store.data["status"] = "completed"

    def mark_output_failed(self, error):
        self.delivery_failures.append(error)
        self._state_store.data["status"] = "failed"


@pytest.fixture
def recording_bot(monkeypatch):
    RecordingBot.instances = []
    RecordingBot.run_error = None
    RecordingBot.after_run = None
    RecordingBot.eval_metrics = None
    monkeypatch.setattr(cli_module, "FusionResearchBot", RecordingBot)
    monkeypatch.setattr(cli_module, "apply_config_to_env", lambda cfg: None)
    return RecordingBot


def test_run_single_merges_engine_eval_metrics_and_pipeline_mode(recording_bot):
    recording_bot.pipeline_mode = "v15"
    recording_bot.eval_metrics = {
        "clarification_skipped": True,
        "clarification_question_count": 2,
        "clarification_questions": [{"question": "目标区域？"}],
    }

    metrics = cli_module.run_single(
        "q", {"output_dir": "/tmp/offline", "llm_api_key": "x"}, deliver=False
    )

    assert metrics["clarification_skipped"] is True
    assert metrics["clarification_question_count"] == 2
    assert metrics["clarification_questions"] == [{"question": "目标区域？"}]
    assert metrics["pipeline_mode"] == "v15"
    assert metrics["run_completed"] is True
    assert metrics["report_delivered"] is None  # deliver=False 语义不变


def test_cli_passes_loaded_budget_provenance_to_engine(recording_bot):
    cfg = {
        "output_dir": "/tmp/offline",
        "llm_api_key": "x",
        "max_search_budget": 20,
        "_user_set_keys": set(),
    }
    cli_module.run_single("q", cfg, deliver=False)
    assert recording_bot.instances[-1].budget_kwargs == {
        "search_budget": 20,
        "search_budget_explicit": False,
    }


def test_gptr_requests_include_only_explicit_independent_search_key():
    import search as search_module

    adapter = search_module.GPTRResearcherAdapter(
        {"llm_api_key": "llm", "search_api_key": "search-secret"},
        types.SimpleNamespace(),
    )
    captured = []

    class Client:
        async def submit(self, **kwargs):
            captured.append(kwargs["config"])
            return "report"

    adapter._gptr_client = Client()
    adapter._circuit_open = lambda: False
    adapter._ensure_gptr_available = lambda: True
    asyncio.run(adapter._research_round("query"))
    assert captured[0]["search_api_key"] == "search-secret"

    adapter.cfg.pop("search_api_key")
    asyncio.run(adapter._research_round("query"))
    assert "search_api_key" not in captured[1]


class GoodCompiler:
    def __init__(self, *args, **kwargs):
        pass

    def compile_word(self, *args, **kwargs):
        return "/tmp/offline/report.docx"


class BadCompiler(GoodCompiler):
    def compile_word(self, *args, **kwargs):
        raise RuntimeError("docx failed")


def test_run_single_counts_callback_answered_questions_without_exporting_answers(
    recording_bot,
):
    recording_bot.eval_metrics = {
        "clarification_skipped": False,
        "clarification_question_count": 0,
        "clarification_questions": [],
    }

    def answer_callback_transcript(bot):
        bot.refined_task = (
            "原题\n\n【澄清问题自动回答】\n"
            "Q: 区域？\nA: 只看华东 (来源: callback)\n"
            "Q: 渠道？\nA: 线上 (来源: callback)\n"
        )

    recording_bot.after_run = staticmethod(answer_callback_transcript)
    metrics = cli_module.run_single(
        "q", {"output_dir": "/tmp/offline", "llm_api_key": "x"}, deliver=False
    )

    assert metrics["clarification_answered"] is True
    assert metrics["clarification_status"] == "已澄清"
    assert metrics["clarification_question_count"] == 2
    serialized = json.dumps(metrics, ensure_ascii=False)
    assert "只看华东" not in serialized
    assert "线上" not in serialized


def test_run_single_marks_actual_word_delivery(recording_bot, monkeypatch):
    monkeypatch.setattr(cli_module, "DeliverableCompiler", GoodCompiler)

    metrics = cli_module.run_single(
        "q", {"output_dir": "/tmp/offline", "llm_api_key": "x"}, deliver=True
    )

    bot = recording_bot.instances[-1]
    assert metrics["report_delivered"] is True
    assert metrics["report_path"].endswith("report.docx")
    assert bot.delivered == ["/tmp/offline/report.docx"]
    assert bot._state_store.data["status"] == "completed"


def test_run_single_marks_word_failure_and_does_not_leave_completed(
    recording_bot, monkeypatch
):
    monkeypatch.setattr(cli_module, "DeliverableCompiler", BadCompiler)

    metrics = cli_module.run_single(
        "q", {"output_dir": "/tmp/offline", "llm_api_key": "x"}, deliver=True
    )

    bot = recording_bot.instances[-1]
    assert metrics["report_delivered"] is False
    assert "docx failed" in metrics["deliver_error"]
    assert len(bot.delivery_failures) == 1
    assert bot._state_store.data["status"] == "failed"


def test_eval_second_question_does_not_inherit_first_gptr_trip(
    recording_bot, monkeypatch, tmp_path
):
    import search

    url = "http://127.0.0.1:8000/api/v1"
    monkeypatch.setitem(search._GPTR_UNAVAILABLE_UNTIL, url, 123456789.0)
    monkeypatch.setattr(search, "_GPTR_UNRELATED_STATE", {"keep": True}, raising=False)
    seen_at_init = []

    original_init = recording_bot.__init__

    def init(self, cfg, gui=None, **kwargs):
        seen_at_init.append(dict(search._GPTR_UNAVAILABLE_UNTIL))
        original_init(self, cfg, gui, **kwargs)

    def trip_after_run(bot):
        search._GPTR_UNAVAILABLE_UNTIL[url] = 999999999.0

    monkeypatch.setattr(recording_bot, "__init__", init)
    monkeypatch.setattr(recording_bot, "after_run", staticmethod(trip_after_run))

    questions = tmp_path / "questions.json"
    questions.write_text(json.dumps({"questions": [
        {"id": "Q1", "task": "q1"}, {"id": "Q2", "task": "q2"},
    ]}), encoding="utf-8")
    monkeypatch.setattr(cli_module, "load_config", lambda preset=None: {
        "output_dir": str(tmp_path / "base"), "llm_api_key": "offline",
    })

    code = cli_module.main([
        "eval", "--questions", str(questions),
        "--results-dir", str(tmp_path / "results"), "--no-deliver",
    ])
    assert code == 0
    assert len(recording_bot.instances) == 2
    assert search._GPTR_UNAVAILABLE_UNTIL[url] == 999999999.0
    assert seen_at_init == [{}, {}]
    assert search._GPTR_UNRELATED_STATE == {"keep": True}
    assert search._GPTR_COOLDOWN_SECONDS == 600


def test_eval_records_and_summary_expose_clarification_and_pipeline(
    recording_bot, monkeypatch, tmp_path
):
    questions = tmp_path / "questions.json"
    questions.write_text(json.dumps({"questions": [
        {"id": "Q1", "task": "q1"},
        {"id": "Q2", "task": "q2"},
        {"id": "Q3", "task": "q3"},
    ]}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(cli_module, "load_config", lambda preset=None: {
        "output_dir": str(tmp_path / "out"), "llm_api_key": "offline",
    })
    responses = {
        "q1": {
            "materials": 0, "claims_total": 0, "support_ratio": 0,
            "gate_passed": None, "pipeline_mode": "v15",
            "clarification_skipped": True,
            "clarification_question_count": 2,
            "clarification_questions": [{"question": "a"}, {"question": "b"}],
            "clarification_answered": False,
        },
        "q2": {
            "materials": 0, "claims_total": 0, "support_ratio": 0,
            "gate_passed": None, "pipeline_mode": "regular",
            "clarification_skipped": False,
            "clarification_question_count": 0,
            "clarification_questions": [],
            "clarification_answered": False,
        },
        "q3": {
            "materials": 0, "claims_total": 0, "support_ratio": 0,
            "gate_passed": None, "pipeline_mode": "regular",
            "clarification_skipped": False,
            "clarification_question_count": 1,
            "clarification_questions": [{"question": "c"}],
            "clarification_answered": True,
        },
    }
    monkeypatch.setattr(
        cli_module, "run_single",
        lambda task, cfg, deliver=True: dict(responses[task]),
    )

    code = cli_module.main([
        "eval", "--questions", str(questions),
        "--results-dir", str(tmp_path / "results"), "--no-deliver",
    ])
    assert code == 0
    run_dir = next(p for p in (tmp_path / "results").iterdir() if p.is_dir())
    records = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))

    assert [(r["clarification_status"], r["clarification_question_count"])
            for r in records] == [("未澄清", 2), ("不适用", 0), ("已澄清", 1)]
    assert [r["pipeline_mode"] for r in records] == ["v15", "regular", "regular"]
    assert records[0]["metrics"]["clarification_questions"] == [
        {"question": "a"}, {"question": "b"}
    ]

    summary = (run_dir / "summary.md").read_text(encoding="utf-8")
    assert "| ID | 执行 | 交付 | 澄清 | 问题数 | 管线 |" in summary
    assert "| Q1 | 完成 | 未要求 | 未澄清 | 2 | v15 |" in summary
    assert "| Q2 | 完成 | 未要求 | 不适用 | 0 | regular |" in summary
    assert "| Q3 | 完成 | 未要求 | 已澄清 | 1 | regular |" in summary


def test_eval_readme_states_headless_clarification_semantics():
    text = (ROOT / "eval" / "README.md").read_text(encoding="utf-8")
    assert "不会等待" in text
    assert "不会自动回答" in text
    assert "无人工澄清" in text
    assert "不代表 GUI 全流程" in text
    assert "clarify_callback" in text


def _gptr_proc(returncode=1):
    return types.SimpleNamespace(poll=lambda: returncode)


def test_gptr_missing_extra_has_explicit_auto_start_error(
    recording_bot, monkeypatch
):
    class AutoStartBot(RecordingBot):
        def __init__(self, cfg, gui=None, **kwargs):
            super().__init__(cfg, gui, **kwargs)
            self.searcher.gptr = types.SimpleNamespace(
                _auto_start_attempted=True,
                _service_proc=_gptr_proc(1),
                _gptr_base_url="http://127.0.0.1:8000/api/v1",
            )

    monkeypatch.setattr(cli_module, "FusionResearchBot", AutoStartBot)
    monkeypatch.setattr(cli_module, "missing_gptr_modules", lambda: ["langchain_core"])
    recording_bot.run_error = RuntimeError("empty report")

    with pytest.raises(RuntimeError, match=r"xiaozui-research\[gptr\]") as excinfo:
        cli_module.run_single("q", {
            "output_dir": "/tmp/offline", "llm_api_key": "x",
            "gptr_auto_start": True,
            "gptr_service_url": "http://127.0.0.1:8000/api/v1",
        }, deliver=False)
    message = str(excinfo.value)
    assert ".whl[gptr]" in message
    assert 'pip install -e ".[gptr]"' in message


def test_gptr_missing_extra_is_reported_even_when_engine_swallows_search_failure(
    recording_bot, monkeypatch
):
    class DegradedBot(RecordingBot):
        def __init__(self, cfg, gui=None, **kwargs):
            super().__init__(cfg, gui, **kwargs)
            self.searcher.search_failure = True
            self.searcher.gptr = types.SimpleNamespace(
                _auto_start_attempted=True,
                _service_proc=_gptr_proc(1),
                _gptr_base_url="http://127.0.0.1:8000/api/v1",
            )

    monkeypatch.setattr(cli_module, "FusionResearchBot", DegradedBot)
    monkeypatch.setattr(cli_module, "missing_gptr_modules", lambda: ["langchain_core"])

    with pytest.raises(RuntimeError, match=r"xiaozui-research\[gptr\]"):
        cli_module.run_single("q", {
            "output_dir": "/tmp/offline", "llm_api_key": "x",
            "gptr_auto_start": True,
        }, deliver=False)


def test_pyproject_packages_all_vendored_gptr_packages_and_extra():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    packages = set(project["tool"]["setuptools"]["packages"])

    gptr_root = ROOT / "third_party" / "gpt_researcher" / "gpt_researcher"
    expected = set()
    for init in gptr_root.rglob("__init__.py"):
        rel = init.parent.relative_to(gptr_root).as_posix()
        expected.add(
            "gpt_researcher" if rel == "." else
            "gpt_researcher." + rel.replace("/", ".")
        )
    assert expected
    assert expected <= packages, sorted(expected - packages)

    extras = project["project"]["optional-dependencies"]["gptr"]
    normalized = {re.split(r"[<>=!~\[ ]", dep, 1)[0].lower() for dep in extras}
    assert {
        "langchain-core", "langchain-community", "langchain-classic",
        "langchain-text-splitters", "langchain-openai", "tiktoken",
        "aiofiles", "json-repair", "arxiv", "pdfplumber", "aiohttp",
        "colorama", "markdown",
    } <= normalized
    base_names = {
        re.split(r"[<>=!~\[ ]", dep, maxsplit=1)[0].lower()
        for dep in project["project"]["dependencies"]
    }
    assert not base_names & normalized, "GPTR 核心重依赖不得进入基础安装"


def _copy_build_sources(dst):
    def ignore(directory, names):
        ignored = {
            ".git", ".uploads", "build", "dist", "__pycache__", ".pytest_cache",
            "eval-results", "results",
        }
        return {n for n in names if n in ignored or n.endswith(".egg-info")}

    shutil.copytree(ROOT, dst, ignore=ignore)


@pytest.fixture(scope="module")
def built_wheel(tmp_path_factory):
    work = tmp_path_factory.mktemp("wheel-build")
    source = work / "src"
    _copy_build_sources(source)
    wheelhouse = work / "wheelhouse"
    wheelhouse.mkdir()
    proc = subprocess.run([
        sys.executable, "-m", "pip", "wheel", str(source),
        "--no-deps", "--no-build-isolation", "--wheel-dir", str(wheelhouse),
    ], cwd=source, text=True, capture_output=True, timeout=180)
    assert proc.returncode == 0, proc.stdout + "\n" + proc.stderr
    wheels = list(wheelhouse.glob("*.whl"))
    assert len(wheels) == 1
    return wheels[0]


def test_wheel_contains_complete_patched_gptr_and_desktop_assets(built_wheel):
    source_root = ROOT / "third_party" / "gpt_researcher" / "gpt_researcher"
    with zipfile.ZipFile(built_wheel) as zf:
        names = set(zf.namelist())
        source_py = [
            p for p in source_root.rglob("*.py") if "__pycache__" not in p.parts
        ]
        assert len(source_py) == 109
        for source_file in source_py:
            rel = source_file.relative_to(source_root).as_posix()
            member = f"gpt_researcher/{rel}"
            assert member in names, member
            assert zf.read(member) == source_file.read_bytes(), member

        query_bytes = zf.read("gpt_researcher/actions/query_processing.py")
        assert b"asyncio.to_thread" in query_bytes
        assert "gpt_researcher/patches/pdfplumber_loader.py" in names
        assert "gpt_researcher/vendor_manifest.json" in names
        assert "gpt_researcher/LICENSE" in names
        assert b"Apache License" in zf.read("gpt_researcher/LICENSE")

        for expected in (
            "research_tool/engine.py", "research_tool/search.py",
            "shared/claim_ledger.py", "shared/search/sources.json",
            "gptr_service/main.py", "xiaozui_eval/questions.json",
        ):
            assert expected in names

        metadata_name = next(n for n in names if n.endswith(".dist-info/METADATA"))
        metadata = zf.read(metadata_name).decode("utf-8")
        assert "Provides-Extra: gptr" in metadata
        assert 'Requires-Dist: langchain-openai' in metadata


def test_wheel_gptr_resolves_from_bundle_and_patch_is_present(built_wheel, tmp_path):
    extract = tmp_path / "unpacked"
    extract.mkdir()
    with zipfile.ZipFile(built_wheel) as zf:
        zf.extractall(extract)

    script = (
        "import importlib.util, pathlib\n"
        "spec = importlib.util.find_spec('gpt_researcher')\n"
        "assert spec is not None and spec.origin\n"
        "print(spec.origin)\n"
        "p = pathlib.Path(spec.origin).parent / 'actions' / 'query_processing.py'\n"
        "text = p.read_text(encoding='utf-8')\n"
        "assert 'await asyncio.to_thread' in text\n"
        "print(str(p))\n"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(extract)
    proc = subprocess.run(
        [sys.executable, "-S", "-c", script], cwd=tmp_path,
        env=env, text=True, capture_output=True, timeout=30,
    )
    assert proc.returncode == 0, proc.stdout + "\n" + proc.stderr
    origins = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    assert origins[0].startswith(str(extract))
    assert origins[1].startswith(str(extract))


def test_engine_suite_fails_when_critical_method_missing(monkeypatch):
    import engine
    import test_engine as engine_tests

    class MissingMethods:
        pass

    monkeypatch.setattr(engine, "FusionResearchBot", MissingMethods)
    suite = engine_tests.EngineTestSuite(quick_mode=True)
    suite.test_engine_import()
    assert suite.results[-1].passed is False
    assert suite.results[-1].kind == "smoke"
    assert any("run" in detail for detail in suite.results[-1].details)


def test_engine_quick_reports_real_behavior_and_smoke_separately():
    proc = subprocess.run([
        sys.executable, str(TOOL_DIR / "test_engine.py"), "--quick",
    ], cwd=ROOT, text=True, capture_output=True, timeout=120)
    output = re.sub(r"\x1b\[[0-9;]*m", "", proc.stdout + proc.stderr)
    assert proc.returncode == 0, output
    assert "BEHAVIOR: 2 passed, 0 failed, 1 skipped" in output
    assert "SMOKE: 6 passed, 0 failed, 0 skipped" in output
    assert "保留 3/4 条" in output
    assert "真实 DOCX 生成并可读" in output
    assert "7/7" not in output


def test_regression_main_classifies_11_structure_checks():
    proc = subprocess.run([
        sys.executable, str(TOOL_DIR / "test_regression.py"),
    ], cwd=ROOT, text=True, capture_output=True, timeout=120)
    output = proc.stdout + proc.stderr
    assert proc.returncode == 0, output
    assert "BEHAVIOR: 11 passed, 0 failed" in output
    assert "STRUCTURE/ENV: 11 passed, 0 failed" in output
    assert "TOTAL: 22 passed, 0 failed" in output
