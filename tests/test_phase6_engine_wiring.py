#!/usr/bin/env python3
"""Phase 6 超深度翻译与尾巴入池离线测试。"""
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for _p in (str(ROOT), str(RESEARCH_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import engine as desktop_engine  # noqa: E402
from config import GPTR_DOMAIN_BLACKLIST  # noqa: E402
from shared.planning.brief_translator import GPTR_BRIEF_PREFIX  # noqa: E402
from shared.search.models import SearchResult  # noqa: E402

COMPLIANT_BRIEF = """研究目标：了解无糖茶渠道结构与动销情况。
必须回答的问题：
1. 主要渠道结构是什么？
2. 终端动销表现如何？
3. 2025 年渠道变化趋势是什么？
必须找到的数据点：
- 2024-2025 年渠道占比（%）
- 重点城市终端动销数据
重点对象与范围：
- 中国大陆无糖茶市场，2024-2025 年
排除项：
- 不重复已有报告内容
建议信源：
- 行业协会、上市公司财报、第三方研究机构"""


class FakeLLM:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        if not self.outputs:
            raise AssertionError("FakeLLM 没有更多输出")
        item = self.outputs.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    plan = chat


class FakeSearcher:
    def __init__(self, meta=None):
        self.deep_calls = []
        self.last_meta = meta or {}

    async def deep_research(self, plan_text, refined_task, _trace_ctx=None):
        self.deep_calls.append({
            "plan_text": plan_text,
            "refined_task": refined_task,
            "ctx": _trace_ctx,
        })
        return "Source: https://a.example/x\nTitle: A\nContent: 内容A"


def _layer_run():
    return SimpleNamespace(
        substudy_id="ss_micro",
        layer="micro",
        title="微观层超深度子研究",
        template_role="pano.micro",
        gptr_query=(
            "【超深度子研究简报】层级=微观（micro）；模板角色=pano.micro\n"
            "本简报由 Phase 3 planner 确定性合成，可用于 resume 比对。\n"
            "批次 1/1：pb_1｜微观层：渠道（批层级：micro）\n"
            "1. 无糖茶 渠道"
        ),
        matrix=SimpleNamespace(batches=[{
            "title": "微观层：渠道",
            "queries": ["无糖茶 渠道"],
        }]),
        stats={},
    )


def _tail_meta():
    return {
        "gptr_task_id": "gt_1",
        "gptr_session_id": "gs_1",
        "artifacts": {
            "schema": "gptr_tail.v1",
            "visited_urls": ["https://a.example/x"],
            "usage": {"status": "not_recorded"},
            "meta": {"report_generated": False},
        },
    }


def test_gptr_port_translates_brief_and_collects_tail_materials():
    cfg = {
        "gptr_brief_translation_enabled": True,
        "gptr_tail_governance_enabled": True,
        "gptr_brief_max_chars": 900,
    }
    searcher = FakeSearcher(_tail_meta())
    llm = FakeLLM([COMPLIANT_BRIEF])
    port = desktop_engine._EngineGptrPort(
        searcher, llm=llm, cfg=cfg, task_text="无糖茶行业研究")
    result = asyncio.run(port.submit(
        _layer_run(),
        {"task_id": "t1", "plan_id": "p1", "ultra_plan_id": "ud_1"},
    ))
    sent = searcher.deep_calls[0]["refined_task"]
    assert sent.startswith(GPTR_BRIEF_PREFIX)
    for term in ("batch_id", "plan_id", "模板角色", "macro", "微观"):
        assert term not in sent
    assert len(llm.calls) == 1
    call_kwargs = llm.calls[0][1]
    assert call_kwargs.get("reasoning_effort") == "none"
    assert int(call_kwargs.get("max_tokens", 0)) >= 2400
    assert port.collected_briefs[0]["ok"] is True
    assert port.collected_briefs[0]["fallback"] is False
    assert port.collected_briefs[0]["substudy_id"] == "ss_micro"
    assert port.collected_briefs[0]["layer"] == "micro"
    assert len(port.collected_tail_materials) == 1
    material = port.collected_tail_materials[0]
    assert material["url"] == "https://a.example/x"
    assert material["substudy_id"] == "ss_micro"
    assert material["layer"] == "micro"
    assert result.report.startswith("Source: https://a.example/x")


def test_gptr_port_off_keeps_legacy_query_and_no_tail():
    cfg = {
        "gptr_brief_translation_enabled": False,
        "gptr_tail_governance_enabled": False,
    }
    searcher = FakeSearcher(_tail_meta())
    llm = FakeLLM([])
    layer_run = _layer_run()
    port = desktop_engine._EngineGptrPort(
        searcher, llm=llm, cfg=cfg, task_text="无糖茶行业研究")
    asyncio.run(port.submit(layer_run, {"task_id": "t1"}))
    assert searcher.deep_calls[0]["refined_task"] == layer_run.gptr_query
    assert llm.calls == []
    assert port.collected_briefs == []
    assert port.collected_tail_materials == []


def test_gptr_port_translation_failure_falls_back_without_forbidden_terms():
    cfg = {
        "gptr_brief_translation_enabled": True,
        "gptr_tail_governance_enabled": False,
    }
    bad = "【超深度子研究简报】层级=宏观 macro batch_id=pb_1"
    searcher = FakeSearcher({})
    llm = FakeLLM([bad, bad])
    port = desktop_engine._EngineGptrPort(
        searcher, llm=llm, cfg=cfg, task_text="无糖茶行业研究")
    asyncio.run(port.submit(_layer_run(), {"task_id": "t1"}))
    sent = searcher.deep_calls[0]["refined_task"]
    assert sent.startswith(GPTR_BRIEF_PREFIX)
    assert "batch_id" not in sent
    assert "macro" not in sent.lower()
    assert "【超深度子研究简报】" not in sent
    assert port.collected_briefs[0]["ok"] is False
    assert port.collected_briefs[0]["fallback"] is True


def _make_bot(tmp_path, cfg):
    bot = object.__new__(desktop_engine.FusionResearchBot)
    bot.cfg = cfg
    bot.all_materials = []
    bot.memory = None
    bot._save_materials = lambda: None
    bot.state = SimpleNamespace(search_failure=True)
    bot._flush_search_tracer = lambda: None
    bot.raw_report_path = ""
    return bot


def _adopt(tmp_path, bot, gptr_port):
    plan = SimpleNamespace(ultra_plan_id="ud_1", layers=[], batch_mapping=None)
    store = SimpleNamespace(merge_search_calls=lambda **kwargs: {"envelope": {}})
    local_port = SimpleNamespace(collected_materials=[])
    artifact_dir = tmp_path / "artifacts"
    bot._adopt_ultra_result(plan, store, str(artifact_dir), gptr_port, local_port)
    return artifact_dir


def test_adopt_ultra_result_tail_on_appends_materials_and_audit(tmp_path):
    bot = _make_bot(tmp_path, {
        "output_dir": str(tmp_path),
        "gptr_tail_governance_enabled": True,
    })
    material = {
        "id": "GPTR-001",
        "material_id": "gptr_x",
        "title": "A",
        "url": "https://a.example/x",
        "content": "内容A",
        "source_type": "gptr_source",
        "claim_nature": "未知",
        "tags": ["micro"],
        "task_id": "t1",
        "plan_id": "p1",
        "substudy_id": "ss_micro",
        "layer": "micro",
    }
    gptr_port = SimpleNamespace(
        collected_reports=["GPTR report"],
        collected_briefs=[{"substudy_id": "ss_micro", "ok": True}],
        collected_tail_materials=[material],
    )
    artifact_dir = _adopt(tmp_path, bot, gptr_port)
    assert len(bot.all_materials) == 1
    material_obj = bot.all_materials[0]
    assert material_obj.substudy_id == "ss_micro"
    assert material_obj.layer == "micro"
    assert material_obj.task_id == "t1"
    assert material_obj.plan_id == "p1"
    assert material_obj.url == "https://a.example/x"
    assert material_obj.material_id == "gptr_x"
    payload = material_obj.to_dict()
    assert payload["substudy_id"] == "ss_micro"
    assert payload["layer"] == "micro"
    assert payload["task_id"] == "t1"
    restored = SearchResult.from_dict(payload)
    assert restored.substudy_id == "ss_micro"
    assert restored.layer == "micro"
    assert restored.task_id == "t1"
    l1 = tmp_path / "后台调试" / "L1_raw_report.md"
    assert l1.exists() and "GPTR report" in l1.read_text(encoding="utf-8")
    audit = json.loads((artifact_dir / "gptr_brief_audit.json").read_text(encoding="utf-8"))
    assert audit["briefs"][0]["substudy_id"] == "ss_micro"
    assert bot.state.search_failure is False


def test_adopt_ultra_result_ultra_tail_enabled_appends_without_global_flag(tmp_path):
    bot = _make_bot(tmp_path, {
        "output_dir": str(tmp_path),
        "ultra_depth_mode": "on",
        "ultra_gptr_tail_enabled": True,
        "gptr_tail_governance_enabled": False,
    })
    bot.refined_task = "无糖茶渠道研究"
    bot.topic_keywords = ["无糖茶"]
    gptr_port = SimpleNamespace(
        collected_reports=["GPTR report"],
        collected_briefs=[],
        collected_tail_materials=[{
            "material_id": "gptr_ultra",
            "title": "无糖茶渠道数据",
            "url": "https://a.example/ultra",
            "content": "无糖茶渠道动销数据",
        }],
    )
    _adopt(tmp_path, bot, gptr_port)
    assert [m.material_id for m in bot.all_materials] == ["gptr_ultra"]


def test_adopt_ultra_result_ultra_tail_can_be_disabled(tmp_path):
    bot = _make_bot(tmp_path, {
        "output_dir": str(tmp_path),
        "ultra_depth_mode": "on",
        "ultra_gptr_tail_enabled": False,
        "gptr_tail_governance_enabled": False,
    })
    gptr_port = SimpleNamespace(
        collected_reports=["GPTR report"],
        collected_briefs=[],
        collected_tail_materials=[{
            "material_id": "gptr_ultra",
            "title": "无糖茶渠道数据",
            "url": "https://a.example/ultra",
            "content": "无糖茶渠道动销数据",
        }],
    )
    _adopt(tmp_path, bot, gptr_port)
    assert bot.all_materials == []


def test_gptr_port_ultra_tail_enabled_collects_when_global_off(tmp_path):
    cfg = {
        "ultra_depth_mode": "on",
        "ultra_gptr_tail_enabled": True,
        "gptr_tail_governance_enabled": False,
    }
    searcher = FakeSearcher(_tail_meta())
    port = desktop_engine._EngineGptrPort(
        searcher, llm=None, cfg=cfg, task_text="无糖茶渠道研究",
        artifact_dir=str(tmp_path),
    )
    layer_run = _layer_run()
    asyncio.run(port.submit(layer_run, {"task_id": "t1"}))
    assert port.collected_tail_materials


def test_adopt_ultra_result_tail_off_keeps_legacy_behavior(tmp_path):
    bot = _make_bot(tmp_path, {
        "output_dir": str(tmp_path),
        "gptr_tail_governance_enabled": False,
    })
    gptr_port = SimpleNamespace(
        collected_reports=["GPTR report"],
        collected_briefs=[{"substudy_id": "ss_micro", "ok": True}],
        collected_tail_materials=[{
            "url": "https://a.example/x",
            "title": "A",
            "content": "内容A",
        }],
    )
    artifact_dir = _adopt(tmp_path, bot, gptr_port)
    assert bot.all_materials == []
    assert (tmp_path / "后台调试" / "L1_raw_report.md").exists()
    assert not (artifact_dir / "gptr_brief_audit.json").exists()


def test_adopt_ultra_result_keeps_selected_entity_tail_materials(tmp_path):
    bot = _make_bot(tmp_path, {
        "output_dir": str(tmp_path),
        "gptr_tail_governance_enabled": True,
    })
    bot.refined_task = "无糖茶渠道研究"
    bot.topic_keywords = ["无糖茶"]
    gptr_port = SimpleNamespace(
        collected_reports=["GPTR report"],
        collected_briefs=[],
        collected_tail_materials=[
            {"material_id": "gptr_ent", "title": "甲企业2025年财报",
             "url": "https://a.example/fin", "content": "甲企业营收与渠道数据"},
            {"material_id": "gptr_bad", "title": "汽车销量",
             "url": "https://b.example/bad", "content": "乘用车出口数据"},
        ],
    )
    entity_layer = SimpleNamespace(
        stats={"members": ["甲企业"]}, to_dict=lambda: {})
    plan = SimpleNamespace(
        ultra_plan_id="ud_1", layers=[entity_layer], batch_mapping=None)
    store = SimpleNamespace(merge_search_calls=lambda **kwargs: {"envelope": {}})
    local_port = SimpleNamespace(collected_materials=[])
    bot._adopt_ultra_result(
        plan, store, str(tmp_path / "artifacts"), gptr_port, local_port)
    assert [m.material_id for m in bot.all_materials] == ["gptr_ent"]


def test_gptr_port_entity_translation_fallback_keeps_topic_and_entities():
    cfg = {
        "gptr_brief_translation_enabled": True,
        "gptr_tail_governance_enabled": False,
    }
    bad = "【超深度子研究简报】层级=实体 macro batch_id=pb_1"
    searcher = FakeSearcher({})
    llm = FakeLLM([bad, bad])
    port = desktop_engine._EngineGptrPort(
        searcher, llm=llm, cfg=cfg, task_text="无糖茶企业研究")
    layer_run = _layer_run()
    layer_run.layer = "entity"
    layer_run.stats = {"members": ["甲企业", "乙企业"]}
    asyncio.run(port.submit(layer_run, {"task_id": "t1"}))
    sent = searcher.deep_calls[0]["refined_task"]
    assert "无糖茶企业研究" in sent
    assert "甲企业" in sent and "乙企业" in sent


def test_adopt_ultra_result_filters_irrelevant_tail_materials(tmp_path):
    bot = _make_bot(tmp_path, {
        "output_dir": str(tmp_path),
        "gptr_tail_governance_enabled": True,
    })
    bot.refined_task = "无糖茶渠道研究"
    bot.topic_keywords = ["无糖茶"]
    gptr_port = SimpleNamespace(
        collected_reports=["GPTR report"],
        collected_briefs=[],
        collected_tail_materials=[
            {"material_id": "gptr_ok", "title": "无糖茶渠道数据",
             "url": "https://a.example/ok", "content": "无糖茶渠道动销数据"},
            {"material_id": "gptr_bad", "title": "汽车销量",
             "url": "https://b.example/bad", "content": "乘用车出口数据"},
        ],
    )
    _adopt(tmp_path, bot, gptr_port)
    assert [m.material_id for m in bot.all_materials] == ["gptr_ok"]


def test_adopt_ultra_result_filters_blacklisted_domains(tmp_path):
    bot = _make_bot(tmp_path, {
        "output_dir": str(tmp_path),
        "gptr_tail_governance_enabled": True,
    })
    blocked = GPTR_DOMAIN_BLACKLIST[0]
    gptr_port = SimpleNamespace(
        collected_reports=["GPTR report"],
        collected_briefs=[],
        collected_tail_materials=[{
            "material_id": "gptr_bad",
            "title": "bad",
            "url": f"https://{blocked}/doc/1",
            "content": "bad content",
        }],
    )
    _adopt(tmp_path, bot, gptr_port)
    assert bot.all_materials == []


def test_gptr_port_empty_report_does_not_collect_stale_tail():
    cfg = {
        "gptr_brief_translation_enabled": False,
        "gptr_tail_governance_enabled": True,
    }

    class EmptySearcher:
        def __init__(self):
            self.last_meta = _tail_meta()

        async def deep_research(self, plan_text, refined_task, _trace_ctx=None):
            return ""

    port = desktop_engine._EngineGptrPort(EmptySearcher(), cfg=cfg)
    asyncio.run(port.submit(_layer_run(), {"task_id": "t1"}))
    assert port.collected_tail_materials == []


def test_resolve_gptr_meta_prefers_adapter_and_substantive_check():
    adapter_meta = {"gptr_task_id": "fresh", "artifacts": {"visited_urls": []}}
    searcher = SimpleNamespace(
        last_meta={"gptr_task_id": "stale"},
        gptr=SimpleNamespace(last_meta=adapter_meta),
    )
    assert desktop_engine._resolve_gptr_meta(searcher)["gptr_task_id"] == "fresh"
    assert desktop_engine._resolve_gptr_meta(
        SimpleNamespace(last_meta={"x": 1})) == {"x": 1}
    assert desktop_engine._resolve_gptr_meta(
        SimpleNamespace(last_meta={"gptr_task_id": "fallback"},
                        gptr=SimpleNamespace(last_meta={}))
    ) == {"gptr_task_id": "fallback"}

    stub = [{"title": "b.example", "url": "https://b.example/y",
             "content": "b.example"}]
    real = [{"title": "A", "url": "https://a.example/x", "content": "内容A"}]
    assert desktop_engine._has_substantive_gptr_materials(stub) is False
    assert desktop_engine._has_substantive_gptr_materials(real) is True


def test_gptr_foreign_keys_use_task_id_and_decomposition_plan():
    bot = object.__new__(desktop_engine.FusionResearchBot)
    bot._task_id = "t_regular"
    bot.cfg = {}
    bot.decomposition_plan = SimpleNamespace(plan_id="p_regular")
    assert desktop_engine._gptr_foreign_keys_for_bot(bot) == (
        "t_regular", "p_regular")


def test_gptr_port_translation_tail_and_usage_sink_together():
    cfg = {
        "gptr_brief_translation_enabled": True,
        "gptr_tail_governance_enabled": True,
        "gptr_brief_max_chars": 900,
    }
    searcher = FakeSearcher(_tail_meta())
    llm = FakeLLM([COMPLIANT_BRIEF])
    sessions = []
    port = desktop_engine._EngineGptrPort(
        searcher, llm=llm, cfg=cfg, task_text="无糖茶行业研究",
        usage_sink=sessions.append)
    result = asyncio.run(port.submit(_layer_run(), {
        "task_id": "t1", "plan_id": "p1", "ultra_plan_id": "ud_1"}))
    assert result.gptr_task_id == "gt_1"
    assert port.collected_briefs and port.collected_tail_materials
    assert len(sessions) == 1
    session = sessions[0]
    assert session["mode"] == "ultra_layer"
    assert session["gptr_task_id"] == "gt_1"
    assert session["gptr_session_id"] == "gs_1"
    assert session["result_count"] == 1
    assert session["elapsed_ms"] >= 0


def test_gptr_material_id_accepted_by_outline_refs_and_memory():
    bot = object.__new__(desktop_engine.FusionResearchBot)
    bot.all_materials = [SearchResult(
        material_id="gptr_abc123", url="https://a.example/x",
        title="A", content="内容A")]
    bot.outline = {"chapters": [{"material_idxs": ["gptr_abc123", 1]}]}
    assert bot._material_reference_id("gptr_abc123") == "gptr_abc123"
    bot._normalize_outline_material_refs()
    assert bot.outline["chapters"][0]["material_idxs"] == ["gptr_abc123"]

    from memory import HybridMemoryStore
    memory = object.__new__(HybridMemoryStore)
    memory._all_metas = [{
        "material_id": "gptr_abc123", "url": "https://a.example/x",
        "title": "A", "content": "内容A",
    }]
    memory._tombstoned_ids = set()
    hits = memory.get_by_ids(["gptr_abc123"])
    assert len(hits) == 1
    assert hits[0]["meta"]["material_id"] == "gptr_abc123"


def test_adopt_ultra_result_recovers_skipped_layer_report_and_tail(tmp_path):
    cfg = {
        "gptr_brief_translation_enabled": False,
        "gptr_tail_governance_enabled": True,
    }
    artifact_dir = tmp_path / "artifacts"
    searcher = FakeSearcher(_tail_meta())
    port = desktop_engine._EngineGptrPort(
        searcher, cfg=cfg, artifact_dir=str(artifact_dir))
    layer = _layer_run()
    layer.to_dict = lambda: {"substudy_id": layer.substudy_id}
    asyncio.run(port.submit(layer, {
        "task_id": "t1", "plan_id": "p1", "ultra_plan_id": "ud_1"}))
    assert port.collected_reports and port.collected_tail_materials

    bot = _make_bot(tmp_path, {
        "output_dir": str(tmp_path),
        "gptr_tail_governance_enabled": True,
    })
    bot._ultra_last_result = SimpleNamespace(
        decisions={"ss_micro": "skip"}, status="completed")
    plan = SimpleNamespace(
        ultra_plan_id="ud_1", layers=[layer], batch_mapping=None)
    store = SimpleNamespace(merge_search_calls=lambda **kwargs: {"envelope": {}})
    local_port = SimpleNamespace(collected_materials=[])
    skipped_port = SimpleNamespace(
        collected_reports=[], collected_briefs=[], collected_tail_materials=[])
    bot._adopt_ultra_result(
        plan, store, str(artifact_dir), skipped_port, local_port)
    l1 = tmp_path / "后台调试" / "L1_raw_report.md"
    assert l1.exists()
    assert "Source: https://a.example/x" in l1.read_text(encoding="utf-8")
    assert len(bot.all_materials) == 1
    assert bot.all_materials[0].material_id.startswith("gptr_")
    assert bot.all_materials[0].substudy_id == "ss_micro"


def test_gptr_tail_materials_from_meta_prefers_artifacts_and_parses_context():
    searcher = SimpleNamespace(last_meta=_tail_meta())
    materials = desktop_engine._gptr_tail_materials_from_meta(
        searcher,
        "Source: https://a.example/x\nTitle: A\nContent: 内容A",
        task_id="t1",
        plan_id="p1",
    )
    assert len(materials) == 1
    assert materials[0]["url"] == "https://a.example/x"
    assert materials[0]["task_id"] == "t1"

    legacy = SimpleNamespace(last_meta={})
    legacy_materials = desktop_engine._gptr_tail_materials_from_meta(
        legacy,
        "Source: https://b.example/y\nTitle: B\nContent: 内容B",
    )
    assert len(legacy_materials) == 1
    assert legacy_materials[0]["url"] == "https://b.example/y"

    empty = desktop_engine._gptr_tail_materials_from_meta(
        SimpleNamespace(last_meta={}), "没有来源结构的普通文本")
    assert empty == []
