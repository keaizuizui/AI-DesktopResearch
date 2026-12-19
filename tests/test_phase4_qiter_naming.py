#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 4 Step 9 离线测试：Q-ITER 双迭代命名澄清（G4-QITER 保守默认）。

只锁定现状：本地批内查询扩展轮数 ``execute_search_batches(max_iterations=1)`` /
``local_query_rounds`` 与 GPTR 服务端研究迭代 ``gptr_iterations``（worker MAX_ITERATIONS）
是两套语义；Phase 4 不改形参默认、不改 gptr_iterations 缺省、不改 worker.py。
"""

import asyncio
import inspect
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(RESEARCH_DIR))

import engine  # noqa: E402
from config import DEFAULT_CONFIG  # noqa: E402
from search import SearchManager, build_gptr_config_overrides  # noqa: E402


def test_execute_search_batches_signature_default_unchanged():
    sig = inspect.signature(SearchManager.execute_search_batches)
    assert sig.parameters["max_iterations"].default == 1


def test_local_batch_port_passes_rounds_or_one():
    class FakeSearcher:
        def __init__(self):
            self.calls = []

        def execute_search_batches(self, batches, max_iterations=1):
            self.calls.append(max_iterations)
            return []

    searcher = FakeSearcher()
    port = engine._EngineLocalBatchPort(searcher)
    asyncio.run(port.run([{"queries": ["q"]}], None, {}))
    asyncio.run(port.run([{"queries": ["q"]}], 2, {}))
    assert searcher.calls == [1, 2]


def test_dual_iteration_model_defaults_unchanged():
    from shared.orchestration.model import MatrixSpec
    from shared.planning.model import DecompositionPlan

    assert MatrixSpec().local_query_rounds == 2
    assert MatrixSpec().gptr_iterations is None
    assert DecompositionPlan().gptr_iterations is None
    assert DecompositionPlan().local_query_rounds is None


def test_build_gptr_config_overrides_pure_function_unchanged():
    assert build_gptr_config_overrides(None) == {}
    assert build_gptr_config_overrides(True) == {}
    assert build_gptr_config_overrides(False) == {}
    assert build_gptr_config_overrides(0) == {}
    assert build_gptr_config_overrides(-1) == {}
    assert build_gptr_config_overrides(101) == {}
    assert build_gptr_config_overrides("2") == {}
    assert build_gptr_config_overrides(2.0) == {}
    assert build_gptr_config_overrides(2) == {"max_iterations": 2}
    assert build_gptr_config_overrides({"gptr_iterations": 3}) == {"max_iterations": 3}
    assert build_gptr_config_overrides(SimpleNamespace(gptr_iterations=4)) == {
        "max_iterations": 4}


def test_default_config_max_iterations_unchanged():
    assert DEFAULT_CONFIG["max_iterations"] == 2


def test_qiter_naming_comment_present():
    source = (RESEARCH_DIR / "search.py").read_text(encoding="utf-8")
    assert "[Phase4 Q-ITER" in source
