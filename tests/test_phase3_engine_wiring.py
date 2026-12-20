#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 3 Step 9-10 引擎/桌面接线离线测试（本文件跨两个 Step 追加）。

Step 9（GPTR 适配，本文件首批 5 个用例）：
- ``build_gptr_config_overrides`` 纯函数：None/0/非法值忽略为 ``{}``，
  合法 ``G`` 映射为恰好一个 ``{"max_iterations": int}`` 键；
- ``GPTResearcherClient.submit_with_meta`` 返回 ``(report, meta)``，字段名以
  ``gptr_service/client.py`` + ``gptr_service/api/routes.py`` 执行期核实为准
  （真实 ``ResearchResponse``/``TaskStatusResponse`` 仅有 ``task_id``，无
  ``session_id``，故真实形态 ``gptr_session_id == ""`` 由测试锁定）；
- ``GPTRResearcherAdapter`` 在 ``_research_round`` 成功后把身份 meta 写入
  ``self.last_meta``，供 Step 7 已锁定的 ``deep_research -> gptr_main``
  trace record 读取；身份键与 ``LayerRunPlan`` 字段同名可直接映射。

Step 10 的 engine guard / 双守卫 / 默认 off 硬门用例在同文件后续追加。

全程离线：HTTP 由 fake httpx client 承接，不读真实 research_config.json/.env，
不访问网络，不启动真实 GPTR 服务。
"""

import asyncio
import dataclasses
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest  # noqa: F401  # Step10 参数化/夹具复用

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for _p in (str(ROOT), str(RESEARCH_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import search as desktop_search  # noqa: E402
from gptr_service.client import GPTResearcherClient  # noqa: E402
from shared.observability.search_trace import SearchCallRecord  # noqa: E402
from shared.orchestration.model import LayerRunPlan  # noqa: E402


# ---------------------------------------------------------------------------
# Step 9.1：build_gptr_config_overrides 纯函数
# ---------------------------------------------------------------------------

def test_gptr_override_pure_function_ignores_invalid_and_maps_valid_g():
    f = desktop_search.build_gptr_config_overrides

    # None / 0 / 负数 / bool / 字符串 / 浮点 / 超上限 -> 一律忽略为 {}，
    # 即「不新增 max_iterations 键」，保持请求快照稳定。
    assert f(None) == {}
    assert f(0) == {}
    assert f(-3) == {}
    assert f(True) == {}
    assert f(False) == {}
    assert f("3") == {}
    assert f(3.0) == {}
    assert f(101) == {}

    # 合法正整数 G -> 恰好一个键，值为真实 int（不得是 bool）。
    assert f(3) == {"max_iterations": 3}
    top = f(100)
    assert top == {"max_iterations": 100}
    assert isinstance(top["max_iterations"], int) and not isinstance(
        top["max_iterations"], bool
    )

    # 接受 dict / LayerRunPlan·MatrixSpec 等对象形态。
    assert f({"gptr_iterations": 4}) == {"max_iterations": 4}
    assert f(SimpleNamespace(gptr_iterations=5)) == {"max_iterations": 5}
    assert f({"gptr_iterations": None}) == {}
    assert f(SimpleNamespace(gptr_iterations="bad")) == {}

    # 输出只允许 max_iterations 一个键，绝不携带 api_key/query/未知键。
    assert set(f(3).keys()) == {"max_iterations"}


def test_gptr_request_config_defaults_and_layer_override():
    cfg = {
        "plan_model": "plan-m",
        "write_model": "write-m",
        "llm_api_key": "synthetic-llm-key",
        "llm_base_url": "http://stub.invalid/v1",
        "language": "chinese",
        "max_search_results": 7,
        "search_provider": "deepseek",
        "search_api_key": "synthetic-search-key",
    }
    adapter = desktop_search.GPTRResearcherAdapter(cfg, SimpleNamespace())

    # 默认请求配置包含 GPTR 报告/研究参数（与 GPTR 内置默认一致）。
    base = adapter._gptr_request_config()
    assert base["max_iterations"] == 3
    assert base["max_subtopics"] == 3
    assert base["deep_research_breadth"] == 3
    assert base["deep_research_depth"] == 2
    assert base["deep_research_concurrency"] == 4
    assert base["report_format"] == "markdown"
    assert base["report_source"] == "web"
    assert base["temperature"] == 0.4
    assert base["reasoning_effort"] == "medium"
    assert adapter._gptr_request_config() == base

    # 显式合法 G 才覆盖 max_iterations；既有键（含独立搜索 Key 路由）不被覆盖/删除。
    merged = adapter._gptr_request_config(5)
    assert merged["max_iterations"] == 5
    assert merged["strategic_model"] == "plan-m"
    assert merged["fast_model"] == "write-m"
    assert merged["search_api_key"] == "synthetic-search-key"
    assert merged["search_provider"] == "deepseek"

    # 非法 G 不覆盖默认值，结果与 base 完全相同。
    assert adapter._gptr_request_config(0) == base
    assert adapter._gptr_request_config({"gptr_iterations": "bad"}) == base
    assert adapter._gptr_request_config(True) == base


# ---------------------------------------------------------------------------
# Step 9.2：GPTResearcherClient.submit_with_meta（fake httpx，零网络/零 sleep）
# ---------------------------------------------------------------------------

class _FakeHttpResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("synthetic http status %s" % self.status_code)

    def json(self):
        return self._payload


class _FakeHttpxClient:
    """记录请求并按脚本依次返回 GET 状态；不建立任何真实连接。"""

    def __init__(self, submit_payload, get_payloads):
        self._submit_payload = submit_payload
        self._get_payloads = list(get_payloads)
        self.posts = []
        self.gets = []
        self.is_closed = False

    async def post(self, url, json=None, **kwargs):
        self.posts.append({"url": url, "json": json, "kwargs": kwargs})
        return _FakeHttpResponse(self._submit_payload)

    async def get(self, url, **kwargs):
        self.gets.append(url)
        return _FakeHttpResponse(self._get_payloads.pop(0))

    async def aclose(self):
        self.is_closed = True


def _patch_no_poll_sleep(monkeypatch):
    async def _no_sleep(*_args, **_kwargs):
        return None

    # client 模块通过 ``asyncio.sleep`` 模块属性调用；patch 后由 monkeypatch 恢复。
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)


def test_submit_with_meta_real_task_id_protocol_has_empty_session(monkeypatch):
    _patch_no_poll_sleep(monkeypatch)

    # 执行期核实：api/routes.py 的 ResearchResponse 仅 task_id/status/message，
    # TaskStatusResponse 仅 task_id/status/.../result/error —— 无 session_id。
    http = _FakeHttpxClient(
        {"task_id": "gt_real_1", "status": "pending", "message": "queued"},
        [
            {"task_id": "gt_real_1", "status": "running", "result": None},
            {"task_id": "gt_real_1", "status": "completed", "result": "# 报告正文"},
        ],
    )
    client = GPTResearcherClient(base_url="http://stub.invalid/api/v1")
    client._client = http

    report, meta = asyncio.run(client.submit_with_meta(query="q", timeout=1))

    assert report == "# 报告正文"
    assert meta == {"gptr_task_id": "gt_real_1", "gptr_session_id": ""}
    assert http.posts[0]["url"] == "/research"
    assert http.gets[-1] == "/research/gt_real_1"
    # 提交体保持既有字段（config 透传、priority/timeout 不丢失）。
    sent_body = http.posts[0]["json"]
    assert sent_body["query"] == "q"
    assert sent_body["timeout"] == 1

    # 旧 submit() 签名与「只返回 report 字符串」行为保持不变（内部委托）。
    http2 = _FakeHttpxClient(
        {"task_id": "gt_real_2", "status": "pending"},
        [{"task_id": "gt_real_2", "status": "completed", "result": "R2"}],
    )
    client2 = GPTResearcherClient(base_url="http://stub.invalid/api/v1")
    client2._client = http2
    out = asyncio.run(client2.submit(query="q2", timeout=1))
    assert out == "R2"
    assert isinstance(out, str)


def test_submit_with_meta_accepts_id_and_session_id_alias_shapes(monkeypatch):
    _patch_no_poll_sleep(monkeypatch)

    # 异构/未来形态：提交响应用 id 别名，终态显式携带 session_id。
    http = _FakeHttpxClient(
        {"id": "gt_alias_9", "session_id": "gs_from_submit", "status": "pending"},
        [
            {
                "id": "gt_alias_9",
                "session_id": "gs_terminal",
                "status": "completed",
                "result": "RALIAS",
            }
        ],
    )
    client = GPTResearcherClient(base_url="http://stub.invalid/api/v1")
    client._client = http

    report, meta = asyncio.run(client.submit_with_meta(query="q", timeout=1))
    assert report == "RALIAS"
    assert meta["gptr_task_id"] == "gt_alias_9"  # task_id 缺失时回退 id
    assert meta["gptr_session_id"] == "gs_terminal"  # 终态优先于提交态

    # 终态无 session_id 时回退提交态；两者皆无则空串（不编造）。
    http_b = _FakeHttpxClient(
        {"task_id": "tB", "session_id": "gs_sub_only"},
        [{"task_id": "tB", "status": "completed", "result": "RB"}],
    )
    client_b = GPTResearcherClient(base_url="http://stub.invalid/api/v1")
    client_b._client = http_b
    _r_b, meta_b = asyncio.run(client_b.submit_with_meta(query="q", timeout=1))
    assert meta_b == {"gptr_task_id": "tB", "gptr_session_id": "gs_sub_only"}


# ---------------------------------------------------------------------------
# Step 9.3：adapter 身份写回 last_meta（衔接 Step 7 gptr_main record）
# ---------------------------------------------------------------------------

def test_gptr_identity_adapter_writes_last_meta_and_matches_layer_fields():
    cfg = {
        "report_type": "research_report",
        "report_tone": "Objective",
        "gptr_task_timeout": 5,
    }
    adapter = desktop_search.GPTRResearcherAdapter(cfg, SimpleNamespace())

    class _FakeGptrService:
        """模拟 GPTResearcherClient：记录调用并返回 (report, meta)。"""

        def __init__(self):
            self.calls = []

        async def submit_with_meta(self, **kwargs):
            self.calls.append(kwargs)
            return (
                "# synthetic gptr report",
                {"gptr_task_id": "gt_micro_1", "gptr_session_id": "gs_demo"},
            )

        async def submit(self, **kwargs):
            report, _meta = await self.submit_with_meta(**kwargs)
            return report

    fake_service = _FakeGptrService()
    # 预置非 None 客户端，跳过 _get_gptr_client 的真实导入/构造与网络。
    adapter._gptr_client = fake_service

    out = asyncio.run(adapter._research_round("micro research query"))

    assert "synthetic gptr report" in out
    # 身份 meta 必须真正写入 adapter.last_meta（Step 7 deep_research 读此属性）。
    assert adapter.last_meta == {
        "gptr_task_id": "gt_micro_1",
        "gptr_session_id": "gs_demo",
    }
    assert fake_service.calls, "expected _research_round to call the gptr service"
    assert "config" in fake_service.calls[0]
    assert fake_service.calls[0]["timeout"] == 5

    # 身份键与 LayerRunPlan 字段同名：Step 8 runner 写回 LayerRunPlan.gptr_*；
    # trace 侧 Step2 冻结的 SearchCallRecord schema 以 gptr_session_id 关联
    # GPTR 会话（gptr_task_id 归属 LayerRunPlan/last_meta，不重复进 record，
    # 避免在 Step9 扩张已冻结 schema）；Step7 已锁定 gptr_main record 身份贯穿。
    layer_fields = {f.name for f in dataclasses.fields(LayerRunPlan)}
    assert {"gptr_task_id", "gptr_session_id"} <= layer_fields
    record_fields = {f.name for f in dataclasses.fields(SearchCallRecord)}
    assert "gptr_session_id" in record_fields


# ===========================================================================
# Step 10：engine 唯一前置 guard / 双守卫 / 默认 off 零变化 / 下游等价契约
#
# 全部离线：bot 由 object.__new__(FusionResearchBot) + 手塞属性构造（范式见
# tests/test_search_budget.py），searcher 为记录型 fake，产物全部落 tmp_path；
# 不读真实 research_config.json，不起真实 GPTR，无 socket/sleep。
# ===========================================================================

import ast as _ast  # noqa: E402
import json as _json  # noqa: E402

import engine as desktop_engine  # noqa: E402
from config import SearchResult as _SearchResult  # noqa: E402
from shared.orchestration.failures import (  # noqa: E402
    SpendGateBlocked as _SpendGateBlocked,
)
from shared.orchestration.runner import (  # noqa: E402
    LayerGptrResult as _LayerGptrResult,
)
from shared.orchestration.store import JsonlLayerStore as _JsonlLayerStore  # noqa: E402,F401
from shared.planning.model import (  # noqa: E402
    DecompositionPlan as _DecompPlan,
    PlanBatch as _PlanBatch,
    PlanQuery as _PlanQuery,
)


# ---- 合成 decomposition plan（与 test_phase3_orchestrator._decomp_plan 同构） ----

def _s10_queries(prefix, n=3):
    return [_PlanQuery(text=f"{prefix}-查询词-{i}", ordinal=i) for i in range(1, n + 1)]


def _s10_decomp():
    return _DecompPlan(
        plan_id="plan_s10",
        task_id="task_s10",
        batches=[
            _PlanBatch(index=1, title="【批次1】宏观概览", layer="macro",
                       queries=_s10_queries("macro"), batch_id="pb_0001"),
            _PlanBatch(index=2, title="【批次2】微观竞品", layer="micro",
                       queries=_s10_queries("micro"), batch_id="pb_0002"),
        ],
        local_query_rounds=2,
        gptr_iterations=2,
        substudy_ids=["ss_main_s10"],
    )


# ---- 记录型旧桌面 searcher（deep_research=单次 GPTR；execute=旧批次矩阵） ----

class _LegacySearcher:
    def __init__(self, deep_report="legacy gptr report"):
        self.search_failure = False
        self.deep_calls = []
        self.batch_calls = []
        self.last_meta = {}
        self._report = deep_report

    async def deep_research(self, plan_text, refined_task, _trace_ctx=None):
        self.deep_calls.append({
            "plan_text": plan_text, "refined": refined_task, "ctx": _trace_ctx,
        })
        return self._report

    def execute_search_batches(self, batches, max_iterations=1, **kwargs):
        self.batch_calls.append({
            "batches": list(batches),
            "max_iterations": max_iterations,
            "kwargs": dict(kwargs),
        })
        return []


# ---- 接管路径注入的三层 fake ports（带采集产物，供 adopt 断言） ----

class _TakeoverGptrPort:
    def __init__(self):
        self.calls = []
        self.collected_reports = [
            "# micro 层报告\n微观素材正文",
            "# meso 层报告\n中观素材正文",
            "# macro 层报告\n宏观素材正文",
        ]

    async def submit(self, layer_run, ctx):
        self.calls.append((layer_run.layer, dict(ctx)))
        idx = {"micro": 0, "meso": 1, "macro": 2}.get(layer_run.layer, 0)
        return _LayerGptrResult(
            report=self.collected_reports[idx],
            gptr_task_id=f"gt_{layer_run.layer}_s10",
            gptr_session_id="gs_fake_s10",
            result_count=1,
        )


class _TakeoverLocalPort:
    def __init__(self):
        self.calls = []
        self.collected_materials = [
            _SearchResult(title="接管素材1", url="https://example.com/s1", content="正文一"),
            _SearchResult(title="接管素材2", url="https://example.com/s2", content="正文二"),
        ]

    async def run(self, batches, rounds, ctx):
        self.calls.append({"n_batches": len(batches), "rounds": rounds, "ctx": dict(ctx)})
        return {"result_count": 2, "bytes": 64}


class _FakeTracer:
    def __init__(self):
        self.calls = []

    def record(self, **fields):
        self.calls.append(fields)


# ---- 最小 FusionResearchBot stub（范式同 tests/test_search_budget.py） ----

def _make_bot(tmp_path, cfg_extra=None, *, searcher=None):
    out_dir = tmp_path / "task_out"
    out_dir.mkdir(parents=True, exist_ok=True)
    artifacts = out_dir / "artifacts"  # 不预创建：off 分支必须证明零产物
    cfg = {
        "output_dir": str(out_dir),
        "max_iterations": 2,
        "enable_storm_debate": False,
        "enable_deep_scrape": False,
        "enable_browser_enhance": False,
    }
    if cfg_extra:
        cfg.update(cfg_extra)

    bot = object.__new__(desktop_engine.FusionResearchBot)
    bot.cfg = cfg
    bot.state = desktop_engine.ResearchState(search_budget=100)
    bot.state.search_failure = False
    bot.refined_task = "无糖茶饮料行业研究"
    bot.plan_text = (
        "【批次1】宏观概览\n- 无糖茶市场规模与增速\n"
        "【批次2】微观竞品\n- 主要品牌对比"
    )
    bot.plan_directions = []
    bot.all_materials = []
    bot.memory = None
    bot.on_first_batch_done = None
    bot.cost_tracker = None
    bot.llm = object()
    bot.search_batches = [
        {"description": "宏观概览", "queries": ["无糖茶 市场规模 2026", "无糖茶 增速"]},
        {"description": "微观竞品", "queries": ["无糖茶 品牌 竞品"]},
    ]
    bot.decomposition_plan = None
    bot._search_tracer = None
    bot._state_store = None
    bot._materials_lock = None
    bot._fetched_urls = set()
    bot.searcher = searcher or _LegacySearcher()

    # Step10 测试注入接缝（生产代码用 getattr 默认值，不强制存在）。
    bot._ultra_artifact_dir = str(artifacts)

    # 隔离旧主体中与本 Step 无关的重依赖/下游阶段。
    bot._register_search_claims = lambda: None
    bot._enhance_high_score_materials = lambda: None
    bot._identity_view_for_batches = lambda batches, plan=None: list(batches)
    return bot, out_dir, artifacts


def _patch_legacy_body(monkeypatch, entered):
    """legacy_body_entered 探针：current_year_anchor 是旧 depth_search 主体
    在 guard 之后的第一个调用（engine.py L1341）。"""

    def _anchor():
        entered["n"] += 1
        return "2026"

    monkeypatch.setattr(desktop_engine, "current_year_anchor", _anchor)
    # GPTR 报告 -> 素材的 LLM 抽取在离线 stub 中置空（本 Step 不测该解析）。
    monkeypatch.setattr(
        desktop_engine, "parse_research_to_materials", lambda *a, **k: []
    )


def _read_json(path):
    return _json.loads(Path(path).read_text(encoding="utf-8"))


# ==== 1. 默认缺省 / 显式 off：旧主体序列不变且零 ultra 产物 ================

@pytest.mark.parametrize("cfg_mode", [None, "off"])
def test_ultra_default_off_missing_and_explicit_off_keep_legacy_body(
    tmp_path, monkeypatch, cfg_mode
):
    extra = {} if cfg_mode is None else {"ultra_depth_mode": cfg_mode}
    bot, out_dir, artifacts = _make_bot(tmp_path, extra)
    entered = {"n": 0}
    _patch_legacy_body(monkeypatch, entered)

    asyncio.run(bot.depth_search())

    # 旧主体被执行：年份锚定 1 次、单次 GPTR 1 次、旧批次矩阵 1 次。
    assert entered["n"] == 1
    assert len(bot.searcher.deep_calls) == 1
    assert len(bot.searcher.batch_calls) == 1
    # 旧契约：批次 max_iterations 取 cfg.max_iterations（缺省 2）。
    assert bot.searcher.batch_calls[0]["max_iterations"] == 2

    # 硬门：off/缺省不得产生任何三层编排产物。
    assert not list(out_dir.rglob("ultra_depth_plan.json"))
    assert not [p for p in out_dir.rglob("*") if p.name.startswith("layer_runs")]
    assert not list(out_dir.rglob("*.events.jsonl"))
    assert not artifacts.exists()


# ==== 2. auto + 25 页（<40）：仅门决策 plan + 回退旧主体 =====================

def test_ultra_auto_below_threshold_writes_gate_only_then_legacy_fallback(
    tmp_path, monkeypatch
):
    bot, out_dir, artifacts = _make_bot(tmp_path, {
        "ultra_depth_mode": "auto",
        "max_pages": 25,
        "ultra_min_pages": 40,
    })
    entered = {"n": 0}
    _patch_legacy_body(monkeypatch, entered)

    # 直接调 guard：低页数门关闭 -> None，只写门决策快照。
    direct = asyncio.run(bot._maybe_run_ultra_depth())
    assert direct is None

    plan_file = artifacts / "ultra_depth_plan.json"
    assert plan_file.exists()
    data = _read_json(plan_file)
    gate = data["gate"]
    assert gate["enabled"] is False
    assert gate["mode"] == "auto"
    assert gate["outcome"] == "below_threshold_fallback"
    assert gate["target_pages"] == 25
    assert gate["threshold_pages"] == 40
    # “仅含门决策”：不得创建层分片目录/事件。
    assert not (artifacts / "layer_runs").exists()
    assert not list(artifacts.glob("lr_*.json"))

    # 完整 depth_search：guard 再跑一次（幂等覆盖门快照）后回退旧主体。
    asyncio.run(bot.depth_search())
    assert entered["n"] == 1
    assert len(bot.searcher.deep_calls) == 1
    assert len(bot.searcher.batch_calls) == 1


# ==== 3. auto+40 / on+None：合格接管，旧“单次 GPTR+旧批次矩阵”主体被跳过 ====

@pytest.mark.parametrize("mode,pages", [("auto", 40), ("on", None)])
def test_ultra_qualified_takeover_skips_legacy_body(
    tmp_path, monkeypatch, mode, pages
):
    extra = {
        "ultra_depth_mode": mode,
        "ultra_template": "pano_three_layer",
        "ultra_gptr_granularity": "layer",
        "ultra_fail_policy": "continue_isolated",
        "ultra_resume": "skip_completed",
    }
    if pages is not None:
        extra["max_pages"] = pages
    bot, out_dir, artifacts = _make_bot(tmp_path, extra)
    entered = {"n": 0}
    _patch_legacy_body(monkeypatch, entered)

    gptr, local = _TakeoverGptrPort(), _TakeoverLocalPort()
    bot._ultra_decomp_plan = _s10_decomp()
    bot._ultra_ports_override = {"gptr_port": gptr, "local_port": local}

    # 经唯一切口 depth_search 驱动；guard 接管后必须在年份锚定之前 return。
    asyncio.run(bot.depth_search())

    result = getattr(bot, "_ultra_last_result", None)
    assert result is not None
    assert result.status == "completed"
    assert result.completed_count == 3

    # 旧主体零进入（legacy_body_entered 探针 + 旧 searcher 双证据）。
    assert entered["n"] == 0
    assert bot.searcher.deep_calls == []
    assert bot.searcher.batch_calls == []

    # 三层经注入 fake 端口执行（micro/meso/macro 各 1 次 GPTR + 1 次本地）。
    assert {layer for layer, _ctx in gptr.calls} == {"micro", "meso", "macro"}
    assert len(local.calls) == 3


# ==== 4. 接管产物：plan + 3 层分片 + 合并 search_calls + 下游等价契约 ========

def test_ultra_takeover_persists_plan_layers_merged_calls_and_feeds_downstream(
    tmp_path,
):
    bot, out_dir, artifacts = _make_bot(tmp_path, {"ultra_depth_mode": "on"})
    gptr, local = _TakeoverGptrPort(), _TakeoverLocalPort()
    bot._ultra_decomp_plan = _s10_decomp()
    bot._ultra_ports_override = {"gptr_port": gptr, "local_port": local}

    asyncio.run(bot.depth_search())

    # ultra_depth_plan.json（planner 编译产物，可执行）。
    plan_file = artifacts / "ultra_depth_plan.json"
    assert plan_file.exists()
    plan_data = _read_json(plan_file)
    assert plan_data.get("executable") is True

    # 3 个层分片 lr_<ssid>.json。
    layer_dir = artifacts / "layer_runs"
    layer_files = sorted(layer_dir.glob("lr_*.json"))
    assert len(layer_files) == 3

    # 合并信封 search_calls.json（store.flush 后 JSONL 非空；call_id 去重）。
    merged_file = artifacts / "search_calls.json"
    assert merged_file.exists()
    merged = _read_json(merged_file)
    assert merged["record_count"] == len(merged["records"])
    assert merged["record_count"] >= 3
    assert any(r.get("call_site") == "gptr_main" for r in merged["records"])
    assert any(
        str(r.get("substudy_id", "")).startswith("ss_") for r in merged["records"]
    )

    # 下游等价契约：原始报告落盘、素材入池、search_failure=False、trace flush 安全。
    raw_file = out_dir / "后台调试" / "L1_raw_report.md"
    assert raw_file.exists()
    assert raw_file.read_text(encoding="utf-8").strip()
    assert len(bot.all_materials) == 2
    assert bot.state.search_failure is False
    bot._flush_search_tracer()  # 无 _state_store 时必须 no-op 不抛


# ==== 5. 双守卫安全核心：on 但未确认花费 -> deny 端口熔断 -> 脱敏留痕 -> 回退 ==

def test_ultra_on_unconfirmed_deny_port_blocks_then_legacy_fallback(
    tmp_path, monkeypatch
):
    bot, out_dir, artifacts = _make_bot(tmp_path, {
        "ultra_depth_mode": "on",
        "max_pages": None,
    })
    entered = {"n": 0}
    _patch_legacy_body(monkeypatch, entered)

    # (1) 生产 deny GPTR 端口自身零网络，任意方法被调即抛 SpendGateBlocked。
    deny = desktop_engine._DenyUltraGptrPort(reason="unit synthetic deny")
    with pytest.raises(_SpendGateBlocked):
        asyncio.run(deny.submit(
            SimpleNamespace(substudy_id="ss_x", layer="micro"), {}
        ))
    assert not hasattr(deny, "_client")  # 不持有任何网络客户端

    # (2) 完整 depth_search：guard 内首层即被 deny 熔断 -> 留痕 -> 返回 None
    #     -> 旧深度路径执行其既有的“单次 GPTR + 批次矩阵”。
    asyncio.run(bot.depth_search())

    blocked_file = artifacts / "ultra_spend_blocked_fallback.json"
    assert blocked_file.exists()
    info = _read_json(blocked_file)
    assert info["event"] == "ultra_spend_blocked_fallback"
    assert info.get("error_type") == "SpendGateBlocked"

    # guard 内零放大花费（deny 在本地批次前触发，searcher 未被 guard 调用）；
    # 回退后旧主体恰好执行 1 次既有 GPTR + 1 次旧批次矩阵。
    assert entered["n"] == 1
    assert len(bot.searcher.deep_calls) == 1
    assert len(bot.searcher.batch_calls) == 1


# ==== 6. 防御不阻断：装配/编译异常 -> ultra_init_error 留痕 -> 返回 None ======

def test_ultra_assembly_error_writes_marker_and_returns_none(tmp_path, monkeypatch):
    bot, out_dir, artifacts = _make_bot(tmp_path, {"ultra_depth_mode": "on"})
    entered = {"n": 0}
    _patch_legacy_body(monkeypatch, entered)

    def _boom(*args, **kwargs):
        raise RuntimeError("synthetic compile boom")

    monkeypatch.setattr(
        "shared.orchestration.planner.compile_ultra_plan", _boom
    )

    direct = asyncio.run(bot._maybe_run_ultra_depth())
    assert direct is None

    err_file = artifacts / "ultra_init_error.json"
    assert err_file.exists()
    data = _read_json(err_file)
    assert data["event"] == "ultra_init_error"
    assert data["error_type"] == "RuntimeError"
    assert "synthetic compile boom" in data["message"]

    # 不阻断主流程：depth_search 仍回退跑完旧主体。
    asyncio.run(bot.depth_search())
    assert entered["n"] == 1
    assert len(bot.searcher.deep_calls) == 1


# ==== 7. AST 边界：不碰 v15_mode_forced；唯一 guard 切口覆盖两个调用点 ======

def test_ultra_guard_ast_boundaries_v15_and_single_cutover():
    src_path = Path(desktop_engine.__file__)
    src = src_path.read_text(encoding="utf-8")
    tree = _ast.parse(src)

    methods = {}
    for node in _ast.walk(tree):
        if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
            methods[node.name] = node

    guard = methods.get("_maybe_run_ultra_depth")
    assert guard is not None, "engine.FusionResearchBot._maybe_run_ultra_depth missing"
    guard_segment = _ast.get_source_segment(src, guard) or ""
    assert "v15_mode_forced" not in guard_segment

    depth = methods["depth_search"]
    # guard 必须是 depth_search 的第一条语句（def 后无 docstring），位于年份锚定前。
    first = depth.body[0]
    assert isinstance(first, _ast.If)
    assert any(
        isinstance(n, _ast.Attribute) and n.attr == "_maybe_run_ultra_depth"
        for n in _ast.walk(first.test)
    )
    deep_call_lines = [
        n.lineno for n in _ast.walk(depth)
        if isinstance(n, _ast.Call)
        and isinstance(n.func, _ast.Attribute)
        and n.func.attr == "deep_research"
    ]
    assert deep_call_lines and first.lineno < min(deep_call_lines)

    # 两个生产调用点（V15 全流程 L6558 / 常规 deep 步骤 L7410）都汇聚到
    # depth_search()，因此单前置 guard 即覆盖，无需在两处重复接线。
    for caller in ("_run_v15_full_pipeline", "_step_deep_search"):
        caller_node = methods.get(caller)
        assert caller_node is not None, caller
        has_depth_await = any(
            isinstance(n, _ast.Await)
            and isinstance(n.value, _ast.Call)
            and isinstance(n.value.func, _ast.Attribute)
            and n.value.func.attr == "depth_search"
            for n in _ast.walk(caller_node)
        )
        assert has_depth_await, f"{caller} must await self.depth_search()"

    # 全模块只有 depth_search 调用 guard（避免第二套隐式入口）。
    guard_callers = set()
    for name, node in methods.items():
        for n in _ast.walk(node):
            if (isinstance(n, _ast.Call) and isinstance(n.func, _ast.Attribute)
                    and n.func.attr == "_maybe_run_ultra_depth"):
                guard_callers.add(name)
    assert guard_callers == {"depth_search"}


# ==== 8. 桌面端口适配器：委托 SearchManager / tracer，字段映射正确 ==========

def test_ultra_desktop_adapters_delegate_to_searcher_and_tracer():
    searcher = _LegacySearcher(deep_report="adapter report")
    searcher.last_meta = {"gptr_task_id": "gt_9", "gptr_session_id": "gs_9"}

    # _EngineGptrPort -> searcher.deep_research + Step9 last_meta -> LayerGptrResult
    gptr_port = desktop_engine._EngineGptrPort(searcher)
    layer_run = SimpleNamespace(
        substudy_id="ss_micro", layer="micro", gptr_query="micro query"
    )
    gr = asyncio.run(gptr_port.submit(layer_run, {"task_id": "t"}))
    assert isinstance(gr, _LayerGptrResult)
    assert gr.report == "adapter report"
    assert gr.gptr_task_id == "gt_9"
    assert gr.gptr_session_id == "gs_9"
    assert searcher.deep_calls and searcher.deep_calls[0]["ctx"] is not None

    # _EngineLocalBatchPort -> execute_search_batches(rounds -> max_iterations)
    local_port = desktop_engine._EngineLocalBatchPort(searcher)
    out = asyncio.run(local_port.run([{"queries": ["x"]}], 3, {"layer": "micro"}))
    assert searcher.batch_calls[-1]["max_iterations"] == 3
    assert out["result_count"] == 0  # fake execute_search_batches 返回 []
    assert local_port.collected_materials == []

    # _EngineTraceSink -> 白名单委托 SearchCallTracer，加法键被过滤。
    tracer = _FakeTracer()
    sink = desktop_engine._EngineTraceSink(tracer)
    sink.record({
        "call_id": "c1",
        "call_site": "gptr_main",
        "outcome": "success",
        "unknown_additive_key": 123,
    })
    assert tracer.calls and tracer.calls[0]["call_id"] == "c1"
    assert "unknown_additive_key" not in tracer.calls[0]

    # tracer=None 时 sink 必须安全 no-op。
    desktop_engine._EngineTraceSink(None).record({"call_id": "ignored"})


# ==== 9. [Phase3 Step14 评审修复轮 F1-F6] P1 回归测试 ==========================

def test_engine_default_ultra_plan_records_gptr_iterations_none(tmp_path):
    """F3: 生产默认配置下 ultra plan 的 gptr_iterations 恒 None（G3-ITER 未批准）。"""
    bot, out_dir, artifacts = _make_bot(tmp_path, {
        "ultra_depth_mode": "on",
        "ultra_template": "pano_three_layer",
    })
    bot._ultra_ports_override = {
        "gptr_port": _TakeoverGptrPort(), "local_port": _TakeoverLocalPort()}
    # 无注入 decomp：走 _build_ultra_decomp_from_batches 生产合成路径。
    asyncio.run(bot.depth_search())
    plan = _read_json(artifacts / "ultra_depth_plan.json")
    assert plan["matrix_defaults"]["gptr_iterations"] is None
    assert all(lr["matrix"]["gptr_iterations"] is None for lr in plan["layers"])
    # ultra plan 的层 G 仍为 None；请求侧使用桌面默认研究参数（不再随层 G 变化）。
    adapter = desktop_search.GPTRResearcherAdapter(
        {"plan_model": "m", "write_model": "m", "llm_api_key": "k",
         "llm_base_url": "http://stub.invalid/v1", "language": "chinese",
         "max_search_results": 5, "search_provider": "deepseek",
         "search_api_key": "s"},
        SimpleNamespace())
    assert adapter._gptr_request_config()["max_iterations"] == 3


def test_confirm_spend_not_persisted_into_task_state_snapshot(tmp_path):
    """F4: 一次性 confirm_ultra_spend 不进入 TaskStateStore 配置快照。"""
    from task_state import TaskStateStore
    cfg = {
        "output_dir": str(tmp_path),
        "confirm_ultra_spend": True,
        "max_iterations": 2,
        "llm_api_key": "synthetic-secret-not-real",
    }
    snapshot = desktop_engine._strip_runtime_only_cfg(cfg)
    assert "confirm_ultra_spend" not in snapshot
    assert snapshot["max_iterations"] == 2
    assert cfg["confirm_ultra_spend"] is True  # 原 cfg 不被就地修改
    store = TaskStateStore(str(tmp_path), "task_f4_snapshot",
                           task_text="t", config=snapshot)
    saved = _read_json(store.state_path)
    assert "confirm_ultra_spend" not in (saved.get("config") or {})


def test_resume_does_not_inherit_confirm_ultra_spend(tmp_path):
    """F4: resume 恢复 saved_cfg 时剔除 confirm_ultra_spend，不得跨进程复活。"""
    class _FakeStore:
        def __init__(self, cfg):
            self.task_id = "task_resume_f4"
            self.data = {"config": cfg}

        def load_artifact(self, name):
            return {}

        def is_stage_done(self, stage):
            return False

        def was_stage_started(self, stage):
            return False

        def read_text(self, name):
            return ""

    bot = object.__new__(desktop_engine.FusionResearchBot)
    bot.cfg = {"max_iterations": 1, "output_dir": str(tmp_path)}
    bot._state_store = _FakeStore({
        "confirm_ultra_spend": True,
        "max_iterations": 3,
        "output_dir": str(tmp_path),
    })
    bot._restore_budget_state = lambda snap: None
    bot._load_persisted_chapters = lambda: []
    bot._outline_version = lambda: ""
    bot.chapters_md = []
    bot.outline = {}
    bot.zero_draft = ""
    bot._material_assessment = {}
    bot._action_plan = ""
    bot.report_title = ""
    bot.all_materials = []
    bot._restore_from_state()
    assert "confirm_ultra_spend" not in bot.cfg
    assert bot.cfg["max_iterations"] == 3  # 普通配置仍正常恢复


def test_ultra_ent_template_without_entities_does_not_take_over(tmp_path, monkeypatch):
    """F6: --ultra-template ent 在生产 engine 不得静默空层接管，必须回退旧路径。"""
    bot, out_dir, artifacts = _make_bot(tmp_path, {
        "ultra_depth_mode": "on",
        "ultra_template": "ent_breadth",
    })
    entered = {"n": 0}
    _patch_legacy_body(monkeypatch, entered)
    asyncio.run(bot.depth_search())
    assert entered["n"] == 1  # 回退旧主体
    marker = artifacts / "ultra_template_not_enabled_fallback.json"
    assert marker.exists()
    data = _read_json(marker)
    assert data["template"] == "ent_breadth"
    assert data["reason"] == "template_not_enabled_in_production"


def test_ultra_layer_brief_reaches_gptr_request_untruncated():
    """F1: 超深度层简报完整送达 GPTR 请求（不被 150/400 字截断）。"""
    brief = (
        "【超深度子研究简报】层级=微观（micro）；模板角色=pano.micro\n"
        "一、子研究定位\n" + "定位说明" * 40 + "\n"
        "二、本层批次与查询\n批次1查询：储能电芯 产能 价格\n"
        "批次2查询：储能电芯 主要厂商\n"
        "三、微观层综合要求\n" + "综合要求说明" * 30
    )
    assert 400 < len(brief) <= 1000
    assert desktop_search._build_enriched_query(brief, brief) == brief

    class _FakeGptrClient:
        def __init__(self):
            self.queries = []

        async def submit_with_meta(self, **kwargs):
            self.queries.append(kwargs["query"])
            return "GPTR report body", {
                "gptr_task_id": "gt_f1", "gptr_session_id": ""}

    adapter = desktop_search.GPTRResearcherAdapter(
        {"plan_model": "m", "write_model": "m", "llm_api_key": "k",
         "llm_base_url": "http://stub.invalid/v1", "language": "chinese",
         "max_search_results": 5, "search_provider": "deepseek",
         "search_api_key": "s"},
        SimpleNamespace())
    fake = _FakeGptrClient()
    adapter._gptr_client = fake
    report = asyncio.run(adapter._research_round(brief))
    assert report == "GPTR report body"
    assert fake.queries and fake.queries[0] == brief
    assert "批次2查询" in fake.queries[0]
    assert "三、微观层综合要求" in fake.queries[0]

    # 默认普通查询仍走既有 400 字/单行守卫（行为保持）。
    assert adapter._prepare_gptr_query("普通查询" * 50) == "普通查询" * 50
    with pytest.raises(ValueError):
        adapter._prepare_gptr_query("普通查询" * 120)


def test_engine_local_batch_records_carry_substudy_and_phase():
    """F2: 本地批次端口向 execute_search_batches 注入层身份（不改 plan 源对象）。"""
    searcher = _LegacySearcher()
    port = desktop_engine._EngineLocalBatchPort(searcher)
    batches = [{"batch_id": "pb_0001", "queries": ["q1"],
                "substudy_id": "", "phase": ""}]
    asyncio.run(port.run(batches, 2, {
        "substudy_id": "ss_micro_f2", "layer": "micro"}))
    sent = searcher.batch_calls[-1]["batches"][0]
    assert sent["substudy_id"] == "ss_micro_f2"
    assert sent["layer"] == "micro"
    assert sent["phase"] == "local_batch"
    # 原 plan 批对象不被就地修改
    assert batches[0]["substudy_id"] == ""
    assert batches[0]["phase"] == ""


def test_engine_sink_and_tracer_do_not_duplicate_call_ids(tmp_path):
    """F2: engine 同时传 sink 与 tracer 时 call_id 不重复。"""
    from shared.observability.search_trace import SearchCallTracer
    bot, out_dir, artifacts = _make_bot(tmp_path, {"ultra_depth_mode": "on"})
    tracer = SearchCallTracer(task_id="task_f2", plan_id="plan_f2")
    bot._search_tracer = tracer
    bot._ultra_decomp_plan = _s10_decomp()
    bot._ultra_ports_override = {
        "gptr_port": _TakeoverGptrPort(), "local_port": _TakeoverLocalPort()}
    asyncio.run(bot.depth_search())
    ids = [r.call_id for r in tracer.records()]
    assert ids and len(ids) == len(set(ids))


def test_engine_deep_scrape_passes_trace_sink_to_deep_scraper(tmp_path, monkeypatch):
    """F5: engine 深挖调用点向 deep_scrape_results 传入 trace_sink 适配器。"""
    import deep_scraper as deep_scraper_module
    from shared.observability.search_trace import SearchCallTracer
    captured = {}

    def _fake_deep_scrape_results(results, cfg, **kwargs):
        captured.update(kwargs)
        return []

    monkeypatch.setattr(deep_scraper_module, "deep_scrape_results",
                        _fake_deep_scrape_results)
    bot, out_dir, artifacts = _make_bot(tmp_path, {"enable_deep_scrape": True})
    bot.all_materials = [_SearchResult(
        title="t", url="https://example.com/a", content="正文" * 40)]
    tracer = SearchCallTracer(task_id="task_f5", plan_id="plan_f5")
    bot._search_tracer = tracer
    entered = {"n": 0}
    _patch_legacy_body(monkeypatch, entered)
    asyncio.run(bot.depth_search())
    assert "trace_sink" in captured and callable(captured["trace_sink"])
    captured["trace_sink"]({
        "call_site": "deep_scraper_external", "phase": "legal_source_managed",
        "outcome": "success", "query": "q", "source_url": "https://x",
        "error_type": "", "result_count": 1,
    })
    recs = [r for r in tracer.records() if r.call_site == "deep_scraper_external"]
    assert recs and recs[0].outcome == "success"


# ==== 10. [Phase5] 行业搜索逐企业广度（ent_breadth）生产接线 =================

def test_engine_ent_breadth_with_entities_takes_over_with_entity_layers(tmp_path):
    """Phase5: 行业搜索（ent_breadth）提供企业名单后按实体层接管执行。"""
    bot, out_dir, artifacts = _make_bot(tmp_path, {
        "ultra_depth_mode": "on",
        "ultra_template": "ent_breadth",
        "ultra_entities": ["甲公司", "乙公司", "丙公司"],
    })
    gptr, local = _TakeoverGptrPort(), _TakeoverLocalPort()
    bot._ultra_ports_override = {"gptr_port": gptr, "local_port": local}
    asyncio.run(bot.depth_search())
    plan = _read_json(artifacts / "ultra_depth_plan.json")
    assert plan["template"] == "ent_breadth"
    assert len(plan["layers"]) == 1  # 3 家 <= 8 → 单批「全部企业」
    assert plan["layers"][0]["layer"] == "entity"
    assert "甲公司" in plan["layers"][0]["gptr_query"]
    assert len(gptr.calls) == 1
    assert len(local.calls) == 1
