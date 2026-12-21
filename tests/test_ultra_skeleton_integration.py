# -*- coding: utf-8 -*-
"""超深度三层 GPTR 骨架报告接入离线测试。

覆盖：
- 端口提交收集每层 artifacts.report_text（脱敏、单层限长）并写入层缓存；
- 采纳时按宏观/中观/微观合并三层报告、写出 后台调试/gptr_report.md 与审计；
- 无报告时回退空报告且不阻断；旧层缓存缺 report_text 字段兼容；
- skip_completed 层缓存恢复与 _restore_from_state 层缓存重建。
"""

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
from engine import ResearchState  # noqa: E402


class _LayerSkeletonSearcher:
    """按 _trace_ctx.layer 返回对应层 artifacts.report_text 的 fake searcher。"""

    def __init__(self, include_report_text=True, secret=""):
        self.include_report_text = include_report_text
        self.secret = secret
        self.last_meta = {}
        self.deep_calls = []

    async def deep_research(self, plan_text, refined_task, _trace_ctx=None):
        layer = str((_trace_ctx or {}).get("layer", "") or "")
        self.deep_calls.append(layer)
        report_text = (
            f"# {layer}报告\n## {layer}章节\n### 子项\n正文-{layer} {self.secret}\n"
            f"参考 https://example.com/{layer}"
        )
        artifacts = {"meta": {"report_generated": True}}
        if self.include_report_text:
            artifacts["report_text"] = report_text
        self.last_meta = {
            "gptr_task_id": f"gt_{layer}",
            "gptr_session_id": f"gs_{layer}",
            "artifacts": artifacts,
        }
        return (
            f"Source: https://example.com/{layer}\n"
            f"Title: {layer}\nContent: 内容-{layer}"
        )


def _layer_run(layer):
    return SimpleNamespace(
        substudy_id=f"ss_{layer}",
        layer=layer,
        title=f"{layer}层子研究",
        template_role=f"pano.{layer}",
        gptr_query=f"{layer} 查询",
        matrix=SimpleNamespace(batches=[{
            "title": f"{layer}批次",
            "queries": [f"{layer} 查询"],
        }]),
        stats={},
        to_dict=lambda: {"substudy_id": f"ss_{layer}", "layer": layer},
    )


def _make_bot(tmp_path, cfg_extra=None):
    cfg = {
        "output_dir": str(tmp_path),
        "gptr_skeleton_enabled": True,
        "gptr_tail_governance_enabled": False,
        "gptr_brief_translation_enabled": False,
    }
    if cfg_extra:
        cfg.update(cfg_extra)
    bot = object.__new__(desktop_engine.FusionResearchBot)
    bot.cfg = cfg
    bot.all_materials = []
    bot.memory = None
    bot._save_materials = lambda: None
    bot.state = SimpleNamespace(search_failure=True)
    bot._flush_search_tracer = lambda: None
    bot.raw_report_path = ""
    return bot


def _adopt(tmp_path, bot, gptr_port, layers, artifact_dir):
    plan = SimpleNamespace(
        ultra_plan_id="ud_skeleton", layers=list(layers), batch_mapping=None)
    store = SimpleNamespace(merge_search_calls=lambda **kwargs: {"envelope": {}})
    local_port = SimpleNamespace(collected_materials=[])
    bot._adopt_ultra_result(
        plan, store, str(artifact_dir), gptr_port, local_port)


def test_port_collects_scrubbed_clipped_layer_report_text_and_caches(tmp_path):
    secret = "sk-abcdefghijklmnopqrstuvwxyz123456"
    long_text = "# 报告\n## 章一\n" + secret + "\n" + "正" * 7000

    class _StaticSearcher:
        def __init__(self):
            self.last_meta = {
                "gptr_task_id": "gt_macro",
                "gptr_session_id": "gs_macro",
                "artifacts": {"report_text": long_text},
            }
            self.deep_calls = []

        async def deep_research(self, plan_text, refined_task, _trace_ctx=None):
            self.deep_calls.append(_trace_ctx)
            return "Source: https://example.com/a\nTitle: A\nContent: 内容A"

    static = _StaticSearcher()
    artifact_dir = tmp_path / "artifacts"
    port = desktop_engine._EngineGptrPort(
        static,
        cfg={"gptr_skeleton_enabled": True},
        artifact_dir=str(artifact_dir),
    )
    asyncio.run(port.submit(_layer_run("macro"), {"task_id": "t1"}))
    assert len(port.collected_skeleton_reports) == 1
    entry = port.collected_skeleton_reports[0]
    assert entry["substudy_id"] == "ss_macro"
    assert entry["layer"] == "macro"
    assert secret not in entry["report_text"]
    assert "***REDACTED***" in entry["report_text"]
    assert len(entry["report_text"]) <= desktop_engine._GPTR_LAYER_REPORT_MAX_CHARS
    cached = desktop_engine._read_gptr_layer_cache(str(artifact_dir), "ss_macro")
    assert cached["report_text"] == entry["report_text"]
    assert secret not in cached["report_text"]


def test_port_skips_report_text_when_artifact_missing(tmp_path):
    no_report = _LayerSkeletonSearcher(include_report_text=False)
    port = desktop_engine._EngineGptrPort(
        no_report,
        cfg={"gptr_skeleton_enabled": True},
        artifact_dir=str(tmp_path / "a1"),
    )
    asyncio.run(port.submit(_layer_run("macro"), {"task_id": "t1"}))
    assert port.collected_skeleton_reports == []
    cached = desktop_engine._read_gptr_layer_cache(str(tmp_path / "a1"), "ss_macro")
    assert cached.get("report_text", "") == ""

    # 空 report（搜索失败）时即使 meta 残留 report_text 也不收集。
    class _EmptyReportSearcher:
        last_meta = {
            "artifacts": {"report_text": "# 旧\n## 章\n正文"},
        }

        async def deep_research(self, plan_text, refined_task, _trace_ctx=None):
            return ""

    port2 = desktop_engine._EngineGptrPort(
        _EmptyReportSearcher(),
        cfg={"gptr_skeleton_enabled": True},
        artifact_dir=str(tmp_path / "a2"),
    )
    asyncio.run(port2.submit(_layer_run("macro"), {"task_id": "t1"}))
    assert port2.collected_skeleton_reports == []


def test_adopt_merges_three_layers_writes_report_and_audit(tmp_path):
    searcher = _LayerSkeletonSearcher()
    artifact_dir = tmp_path / "artifacts"
    port = desktop_engine._EngineGptrPort(
        searcher,
        cfg={"gptr_skeleton_enabled": True},
        artifact_dir=str(artifact_dir),
    )
    layers = [_layer_run("macro"), _layer_run("meso"), _layer_run("micro")]
    for layer in layers:
        asyncio.run(port.submit(layer, {"task_id": "t1"}))

    bot = _make_bot(tmp_path)
    bot._gptr_skeleton_report = "旧报告"
    _adopt(tmp_path, bot, port, layers, artifact_dir)

    report = bot._gptr_skeleton_report
    assert "正文-macro" in report
    assert "正文-meso" in report
    assert "正文-micro" in report
    assert report.index("【宏观层】") < report.index("【中观层】")
    assert report.index("【中观层】") < report.index("【微观层】")
    assert len(report) <= desktop_engine._GPTR_ULTRA_SKELETON_MAX_CHARS
    assert "旧报告" not in report

    saved = tmp_path / "后台调试" / "gptr_report.md"
    assert saved.exists()
    assert saved.read_text(encoding="utf-8") == report
    audit = json.loads(
        (tmp_path / "后台调试" / "gptr_skeleton_audit.json").read_text(encoding="utf-8"))
    assert audit["enabled"] is True
    assert audit["fallback_reason"] == ""
    assert audit["candidate_chapters"] > 0
    assert audit["report_chars"] == len(report)


def test_adopt_without_report_clears_and_does_not_block(tmp_path):
    artifact_dir = tmp_path / "artifacts"
    port = desktop_engine._EngineGptrPort(
        _LayerSkeletonSearcher(include_report_text=False),
        cfg={"gptr_skeleton_enabled": True},
        artifact_dir=str(artifact_dir),
    )
    layers = [_layer_run("macro"), _layer_run("micro")]
    for layer in layers:
        asyncio.run(port.submit(layer, {"task_id": "t1"}))

    bot = _make_bot(tmp_path)
    bot._gptr_skeleton_report = "旧报告"
    _adopt(tmp_path, bot, port, layers, artifact_dir)

    assert bot._gptr_skeleton_report == ""
    assert not (tmp_path / "后台调试" / "gptr_report.md").exists()
    assert not (tmp_path / "后台调试" / "gptr_skeleton_audit.json").exists()


def test_adopt_recovers_skipped_layer_from_cache_and_ignores_old_cache(tmp_path):
    artifact_dir = tmp_path / "artifacts"
    searcher = _LayerSkeletonSearcher()
    port = desktop_engine._EngineGptrPort(
        searcher,
        cfg={"gptr_skeleton_enabled": True},
        artifact_dir=str(artifact_dir),
    )
    layers = [_layer_run("macro"), _layer_run("meso"), _layer_run("micro")]
    for layer in layers[:2]:
        asyncio.run(port.submit(layer, {"task_id": "t1"}))
    # 旧缓存格式：无 report_text 字段，读取/合并不得抛错。
    old_cache_path = desktop_engine._gptr_layer_cache_path(
        str(artifact_dir), "ss_micro")
    Path(old_cache_path).parent.mkdir(parents=True, exist_ok=True)
    Path(old_cache_path).write_text(json.dumps({
        "schema": "gptr_layer_cache.v1",
        "substudy_id": "ss_micro",
        "layer": "micro",
        "report": "旧缓存报告",
        "tail_materials": [],
    }, ensure_ascii=False), encoding="utf-8")

    bot = _make_bot(tmp_path)
    bot._ultra_last_result = SimpleNamespace(
        decisions={"ss_macro": "skip", "ss_meso": "skip", "ss_micro": "skip"},
        status="completed",
    )
    skipped_port = SimpleNamespace(
        collected_reports=[], collected_briefs=[], collected_tail_materials=[])
    _adopt(tmp_path, bot, skipped_port, layers, artifact_dir)

    report = bot._gptr_skeleton_report
    assert "正文-macro" in report
    assert "正文-meso" in report
    assert "正文-micro" not in report
    assert (tmp_path / "后台调试" / "gptr_report.md").exists()


def test_restore_from_state_rebuilds_skeleton_report_from_layer_cache(tmp_path):
    from task_state import TaskStateStore

    artifact_dir = tmp_path / "ultra_cache"
    searcher = _LayerSkeletonSearcher()
    port = desktop_engine._EngineGptrPort(
        searcher,
        cfg={"gptr_skeleton_enabled": True},
        artifact_dir=str(artifact_dir),
    )
    asyncio.run(port.submit(_layer_run("macro"), {"task_id": "t1"}))
    asyncio.run(port.submit(_layer_run("micro"), {"task_id": "t1"}))

    store = TaskStateStore(str(tmp_path / "state"), "t-ultra-cache")
    store.save_artifact("pipeline", {"raw_task": "原题"})
    bot = object.__new__(desktop_engine.FusionResearchBot)
    bot.cfg = {"output_dir": str(tmp_path)}
    bot.raw_task = ""
    bot.refined_task = ""
    bot.plan_text = ""
    bot.plan_directions = []
    bot.plan_core_questions = []
    bot.plan_coverage = {}
    bot.search_batches = []
    bot.outline = {}
    bot.zero_draft = ""
    bot.chapters_md = []
    bot._material_assessment = {}
    bot._action_plan = ""
    bot.report_title = ""
    bot.all_materials = []
    bot._state_store = store
    bot.state = ResearchState(search_budget=10)
    bot.memory = SimpleNamespace(clear=lambda: None, add_fast=lambda items: None)
    bot._report_claim_count = 0
    bot._ultra_artifact_dir = str(artifact_dir)
    bot._restore_budget_state = lambda snap: None
    bot._load_persisted_chapters = lambda: []
    bot._outline_version = lambda: ""

    bot._restore_from_state()
    assert "正文-macro" in bot._gptr_skeleton_report
    assert "正文-micro" in bot._gptr_skeleton_report
    assert "【宏观层】" in bot._gptr_skeleton_report
    assert "【微观层】" in bot._gptr_skeleton_report


def test_restore_keeps_snapshot_report_and_falls_back_empty(tmp_path):
    from task_state import TaskStateStore

    store = TaskStateStore(str(tmp_path / "state_snap"), "t-snap-report")
    store.save_artifact("pipeline", {
        "raw_task": "原题",
        "gptr_skeleton_report": "# 快照\n## 章一\n正文\n",
    })
    bot = object.__new__(desktop_engine.FusionResearchBot)
    bot.cfg = {"output_dir": str(tmp_path)}
    bot.raw_task = ""
    bot.refined_task = ""
    bot.plan_text = ""
    bot.plan_directions = []
    bot.plan_core_questions = []
    bot.plan_coverage = {}
    bot.search_batches = []
    bot.outline = {}
    bot.zero_draft = ""
    bot.chapters_md = []
    bot._material_assessment = {}
    bot._action_plan = ""
    bot.report_title = ""
    bot.all_materials = []
    bot._state_store = store
    bot.state = ResearchState(search_budget=10)
    bot.memory = SimpleNamespace(clear=lambda: None, add_fast=lambda items: None)
    bot._report_claim_count = 0
    bot._ultra_artifact_dir = str(tmp_path / "no_cache")
    bot._restore_budget_state = lambda snap: None
    bot._load_persisted_chapters = lambda: []
    bot._outline_version = lambda: ""
    bot._restore_from_state()
    assert "快照" in bot._gptr_skeleton_report

    store_empty = TaskStateStore(str(tmp_path / "state_empty"), "t-empty-report")
    store_empty.save_artifact("pipeline", {"raw_task": "原题"})
    bot_empty = object.__new__(desktop_engine.FusionResearchBot)
    bot_empty.cfg = {"output_dir": str(tmp_path)}
    bot_empty.raw_task = ""
    bot_empty.refined_task = ""
    bot_empty.plan_text = ""
    bot_empty.plan_directions = []
    bot_empty.plan_core_questions = []
    bot_empty.plan_coverage = {}
    bot_empty.search_batches = []
    bot_empty.outline = {}
    bot_empty.zero_draft = ""
    bot_empty.chapters_md = []
    bot_empty._material_assessment = {}
    bot_empty._action_plan = ""
    bot_empty.report_title = ""
    bot_empty.all_materials = []
    bot_empty._state_store = store_empty
    bot_empty.state = ResearchState(search_budget=10)
    bot_empty.memory = SimpleNamespace(clear=lambda: None, add_fast=lambda items: None)
    bot_empty._report_claim_count = 0
    bot_empty._ultra_artifact_dir = str(tmp_path / "no_cache")
    bot_empty._restore_budget_state = lambda snap: None
    bot_empty._load_persisted_chapters = lambda: []
    bot_empty._outline_version = lambda: ""
    bot_empty._gptr_skeleton_report = "旧内存报告"
    bot_empty._restore_from_state()
    assert bot_empty._gptr_skeleton_report == ""


def test_merge_ultra_skeleton_reports_respects_total_limit_and_order():
    entries = [
        {"layer": "micro", "report_text": "# micro\n## 章\n" + "微" * 4000},
        {"layer": "macro", "report_text": "# macro\n## 章\n" + "宏" * 4000},
        {"layer": "meso", "report_text": "# meso\n## 章\n" + "中" * 4000},
    ]
    merged = desktop_engine._merge_ultra_skeleton_reports(entries)
    assert len(merged) <= desktop_engine._GPTR_ULTRA_SKELETON_MAX_CHARS
    assert merged.index("【宏观层】") < merged.index("【中观层】")
    assert merged.index("【中观层】") < merged.index("【微观层】")
    assert "宏" in merged and "中" in merged and "微" in merged
    assert desktop_engine._merge_ultra_skeleton_reports([]) == ""
    assert desktop_engine._merge_ultra_skeleton_reports(
        [{"layer": "macro", "report_text": "   "}]) == ""


def test_adopt_single_layer_with_one_chapter_reports_unparsable(tmp_path):
    searcher = _LayerSkeletonSearcher()
    artifact_dir = tmp_path / "artifacts"
    port = desktop_engine._EngineGptrPort(
        searcher,
        cfg={"gptr_skeleton_enabled": True},
        artifact_dir=str(artifact_dir),
    )
    layers = [_layer_run("macro")]
    asyncio.run(port.submit(layers[0], {"task_id": "t1"}))

    bot = _make_bot(tmp_path)
    _adopt(tmp_path, bot, port, layers, artifact_dir)

    report = bot._gptr_skeleton_report
    assert "正文-macro" in report
    audit = json.loads(
        (tmp_path / "后台调试" / "gptr_skeleton_audit.json").read_text(encoding="utf-8"))
    assert audit["enabled"] is True
    assert audit["candidate_chapters"] == 0
    assert audit["fallback_reason"] == "unparsable_report"


def test_merged_layer_labels_do_not_replace_real_three_level_chapters():
    entries = [
        {"layer": "macro", "report_text": "# 宏观报告\n### 宏观章一\n正文A\n### 宏观章二\n正文B"},
        {"layer": "micro", "report_text": "# 微观报告\n### 微观章一\n正文C"},
    ]
    merged = desktop_engine._merge_ultra_skeleton_reports(entries)
    chapters = desktop_engine._parse_gptr_skeleton_candidates(merged, [])
    titles = [ch["title"] for ch in chapters]
    assert titles == ["宏观章一", "宏观章二", "微观章一"]
    assert "宏观层" not in titles and "微观层" not in titles
