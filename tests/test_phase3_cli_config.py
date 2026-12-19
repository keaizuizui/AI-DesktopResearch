#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 3 Step 11：CLI/config 加法接口与 ``--dry-run`` 离线超深度预览。

覆盖计划 Step 11（docs/plans/2026-12-18-phase-3-...md L727-754）：

- 8 个加法参数（其中 ``--dry-run`` 为既有参数，新增 7 个 ultra 参数）；
- 优先级：CLI 显式 > research_config 文件 > 缺省（三组参数化）；
- ``--dry-run`` + ultra(auto/on) 只做 gate 判定与离线编译预览，把
  ``ultra_depth_plan.json`` 写到 tmp 输出目录，含 gate/totals/batch_mapping；
  真实执行入口（run_single/FusionResearchBot/ResearchOrchestrator）一律不得被调用；
- ``--confirm-ultra-spend`` 仅运行时生效、默认 False、不回写 example/任何配置；
- ``调研工具/research_config.example.json`` 恰好新增四个 ultra 示例键。

全部用例离线：monkeypatch ``cli.load_config`` 返回合成 cfg（不读真实
research_config.json/.env），输出全部落在 pytest tmp_path。
"""

import argparse
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for _p in (str(ROOT), str(RESEARCH_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import cli as cli_module  # noqa: E402
from shared.planning.qmap import MATCH_PLAN_SOURCED  # noqa: E402


# ---- 辅助 ------------------------------------------------------------------

def _patch_cfg(monkeypatch, tmp_path, **over):
    """把 load_config 替换为返回合成 cfg；每次调用返回独立拷贝。"""
    cfg = {
        "output_dir": str(tmp_path / "task_out"),
        "llm_api_key": "offline-unit-key",
        "max_pages": 40,
    }
    cfg.update(over)
    monkeypatch.setattr(cli_module, "load_config", lambda preset=None: dict(cfg))
    return cfg


def _args(**over):
    """构造 build_cfg 会读取的全部参数（含 eval parser 没有的 ultra 字段）。"""
    base = dict(
        preset=None,
        output_dir=None,
        pages=None,
        mode=None,
        ultra_depth=None,
        ultra_template=None,
        ultra_granularity=None,
        ultra_fail_policy=None,
        ultra_resume=None,
        ultra_min_pages=None,
        confirm_ultra_spend=False,
    )
    base.update(over)
    return argparse.Namespace(**base)


def _run_dry(monkeypatch, tmp_path, capsys, argv_extra, cfg_over=None):
    """以 run 子命令跑 --dry-run；执行入口被替换为“被调即失败”。"""
    _patch_cfg(monkeypatch, tmp_path, **(cfg_over or {}))

    def _boom(*args, **kwargs):
        raise AssertionError("dry-run/超深度预览路径不得调用真实执行入口")

    monkeypatch.setattr(cli_module, "run_single", _boom)
    monkeypatch.setattr(cli_module, "FusionResearchBot", _boom)
    code = cli_module.main(["run", "离线合成任务", "--dry-run", *argv_extra])
    captured = capsys.readouterr()
    return code, json.loads(captured.out)


# ---- 1. 默认/显式 off：旧 dry-run 四键契约逐字不变，且无任何 artifact ----------

def test_step11_default_and_explicit_off_keep_legacy_dry_run_payload(
        monkeypatch, tmp_path, capsys):
    code, payload = _run_dry(monkeypatch, tmp_path, capsys, [])
    assert code == 0
    assert set(payload.keys()) == {
        "output_dir", "max_pages", "v15_mode_forced", "has_llm_key",
    }
    assert payload["max_pages"] == 40
    assert payload["v15_mode_forced"] is False
    assert payload["has_llm_key"] is True
    assert "ultra_preview" not in payload
    assert not (tmp_path / "task_out" / "artifacts").exists()

    # 显式 --ultra-depth off 与缺省完全同形（不产生预览/目录）。
    code2, payload2 = _run_dry(
        monkeypatch, tmp_path, capsys, ["--ultra-depth", "off"])
    assert code2 == 0
    assert set(payload2.keys()) == {
        "output_dir", "max_pages", "v15_mode_forced", "has_llm_key",
    }
    assert "ultra_preview" not in payload2
    assert not (tmp_path / "task_out" / "artifacts").exists()


# ---- 2. 非法枚举/非整数页数：argparse rc=2 ----------------------------------

def test_step11_invalid_choice_and_nonint_min_pages_exit_2():
    with pytest.raises(SystemExit) as exc1:
        cli_module.main(["run", "t", "--ultra-depth", "bogus"])
    assert exc1.value.code == 2

    with pytest.raises(SystemExit) as exc2:
        cli_module.main(["run", "t", "--ultra-min-pages", "not-an-int"])
    assert exc2.value.code == 2

    with pytest.raises(SystemExit) as exc3:
        cli_module.main(["run", "t", "--ultra-template", "bogus-template"])
    assert exc3.value.code == 2

    with pytest.raises(SystemExit) as exc4:
        cli_module.main(["run", "t", "--ultra-granularity", "week"])
    assert exc4.value.code == 2


# ---- 3. 优先级：CLI 显式 > cfg 文件 > 缺省（参数化三组） ---------------------

@pytest.mark.parametrize(
    "cfg_over,args_over,expect_mode,expect_min",
    [
        # cfg 文件提供 ultra 值时压过缺省。
        ({"ultra_depth_mode": "on", "ultra_min_pages": 33},
         {}, "on", 33),
        # CLI 显式参数压过 cfg 文件。
        ({"ultra_depth_mode": "on", "ultra_min_pages": 33},
         {"ultra_depth": "off", "ultra_min_pages": 50}, "off", 50),
        # 两边都没有时回落安全缺省 off/40。
        ({}, {}, "off", 40),
    ],
)
def test_step11_priority_cli_over_cfg_over_default(
        monkeypatch, tmp_path, cfg_over, args_over, expect_mode, expect_min):
    _patch_cfg(monkeypatch, tmp_path, **cfg_over)
    cfg = cli_module.build_cfg(_args(**args_over))
    assert cfg["ultra_depth_mode"] == expect_mode
    assert cfg["ultra_min_pages"] == expect_min


# ---- 4. on + dry-run：离线编译完整可执行预览（gate/totals/mapping/落盘） ------

def test_step11_dry_run_on_writes_compiled_preview_with_totals_and_mapping(
        monkeypatch, tmp_path, capsys):
    code, payload = _run_dry(
        monkeypatch, tmp_path, capsys, ["--ultra-depth", "on"])
    assert code == 0
    preview = payload["ultra_preview"]

    # stdout 摘要：on 恒启用 gate，预览计划可执行。
    assert preview["executable"] is True
    assert preview["status"] == "compiled"
    assert preview["gate"]["enabled"] is True
    assert preview["gate"]["mode"] == "on"

    # 合成 2 个 plan 批 × pano 三层（每层复制 2 批、每批 2 本地轮），
    # layer 粒度每层 1 次 GPTR：layers=3 / gptr=3 / local=2*2*3=12。
    totals = preview["totals"]
    assert totals["total_layer_runs"] == 3
    assert totals["total_gptr_runs"] == 3
    assert totals["total_local_rounds"] == 12
    assert totals["total_matrix_batches"] == 6
    assert len(preview["batch_mapping"]) == 2

    # 预览 JSON 落盘到 tmp 输出目录内。
    plan_path = Path(preview["plan_path"])
    assert plan_path.is_file()
    plan_path.resolve().relative_to(tmp_path.resolve())

    disk = json.loads(plan_path.read_text(encoding="utf-8"))
    assert disk["executable"] is True
    assert disk["status"] == "compiled"
    assert disk["gate"]["enabled"] is True
    assert disk["totals"]["total_layer_runs"] == 3
    assert disk["totals"]["total_gptr_runs"] == 3
    assert disk["totals"]["total_local_rounds"] == 12
    assert len(disk["layers"]) == 3

    # 旧批（由同一 decomp 生成、带 pb_ 外键）→ plan_sourced 1:1 映射。
    assert [(m["batch_id"], m["layer"], m["match_basis"])
            for m in disk["batch_mapping"]] == [
        ("pb_0001", "macro", MATCH_PLAN_SOURCED),
        ("pb_0002", "micro", MATCH_PLAN_SOURCED),
    ]


# ---- 5. auto 低页数：gate 关闭但保留三层预览，状态 gate_blocked --------------

def test_step11_dry_run_auto_below_threshold_keeps_preview_but_gate_blocked(
        monkeypatch, tmp_path, capsys):
    code, payload = _run_dry(
        monkeypatch, tmp_path, capsys,
        ["--ultra-depth", "auto", "--ultra-min-pages", "40"],
        cfg_over={"max_pages": 25},
    )
    assert code == 0
    preview = payload["ultra_preview"]
    assert preview["gate"]["enabled"] is False
    assert preview["gate"]["outcome"] == "below_threshold_fallback"
    assert preview["gate"]["target_pages"] == 25
    assert preview["gate"]["threshold_pages"] == 40
    assert preview["executable"] is False
    assert preview["status"] == "gate_blocked"
    # 软门关闭仍保留三层与 totals 预览（planner 契约：仅整计划不可执行）。
    assert preview["totals"]["total_layer_runs"] == 3

    disk = json.loads(Path(preview["plan_path"]).read_text(encoding="utf-8"))
    assert disk["gate"]["enabled"] is False
    assert disk["status"] == "gate_blocked"
    assert disk["executable"] is False
    assert len(disk["layers"]) == 3


# ---- 6. --confirm-ultra-spend 仅运行时生效，不持久化到 example/配置 ----------

def test_step11_confirm_spend_flag_is_runtime_only_and_not_persisted(
        monkeypatch, tmp_path, capsys):
    example = cli_module.RESEARCH_DIR / "research_config.example.json"
    before = example.read_text(encoding="utf-8")

    # 缺省不确认花费。
    _patch_cfg(monkeypatch, tmp_path)
    cfg0 = cli_module.build_cfg(_args())
    assert cfg0["confirm_ultra_spend"] is False

    # 带 flag 的 on 预览成功；flag 进入运行时 cfg，但 example 文件逐字不变。
    code, payload = _run_dry(
        monkeypatch, tmp_path, capsys,
        ["--ultra-depth", "on", "--confirm-ultra-spend"])
    assert code == 0
    assert payload["ultra_preview"]["gate"]["enabled"] is True

    after = example.read_text(encoding="utf-8")
    assert before == after
    example_data = json.loads(before)
    assert "confirm_ultra_spend" not in example_data


def test_step11_confirm_spend_cfg_file_cannot_bypass_cli_gate(monkeypatch, tmp_path):
    _patch_cfg(monkeypatch, tmp_path, confirm_ultra_spend=True)
    cfg_without_flag = cli_module.build_cfg(_args())
    assert cfg_without_flag["confirm_ultra_spend"] is False

    cfg_with_flag = cli_module.build_cfg(_args(confirm_ultra_spend=True))
    assert cfg_with_flag["confirm_ultra_spend"] is True


# ---- 7. example 配置恰好新增四个 ultra 键 -----------------------------------

def test_step11_example_json_has_exactly_four_ultra_keys():
    path = cli_module.RESEARCH_DIR / "research_config.example.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["ultra_depth_mode"] == "off"
    assert data["ultra_min_pages"] == 40
    assert isinstance(data["ultra_min_pages"], int)
    assert data["ultra_template"] == "pano_three_layer"
    assert data["ultra_gptr_granularity"] == "layer"
    ultra_keys = {k for k in data if k.startswith("ultra_")}
    assert ultra_keys == {
        "ultra_depth_mode",
        "ultra_min_pages",
        "ultra_template",
        "ultra_gptr_granularity",
    }


# ---- 8. 枚举/模板别名/其余 ultra 参数的 CLI→cfg 映射 -------------------------

def test_step11_enum_and_alias_cli_overrides_map_into_cfg(monkeypatch, tmp_path):
    _patch_cfg(monkeypatch, tmp_path)
    cfg = cli_module.build_cfg(_args(
        ultra_template="pano",
        ultra_granularity="batch",
        ultra_fail_policy="fail_fast",
        ultra_resume="fresh",
        confirm_ultra_spend=True,
    ))
    # 计划字面短别名 pano 归一到 Step4 真实模板枚举 pano_three_layer。
    assert cfg["ultra_template"] == "pano_three_layer"
    assert cfg["ultra_gptr_granularity"] == "batch"
    assert cfg["ultra_fail_policy"] == "fail_fast"
    assert cfg["ultra_resume"] == "fresh"
    assert cfg["confirm_ultra_spend"] is True

    for raw, canonical in [
        ("ent", "ent_breadth"),
        ("pano_three_layer", "pano_three_layer"),
        ("ent_breadth", "ent_breadth"),
        ("hybrid", "hybrid"),
    ]:
        one = cli_module.build_cfg(_args(ultra_template=raw))
        assert one["ultra_template"] == canonical

    # 缺省安全值（无 CLI、无 cfg 文件键）。
    default_cfg = cli_module.build_cfg(_args())
    assert default_cfg["ultra_template"] == "pano_three_layer"
    assert default_cfg["ultra_gptr_granularity"] == "layer"
    assert default_cfg["ultra_fail_policy"] == "continue_isolated"
    assert default_cfg["ultra_resume"] == "skip_completed"


# ---- 9. 预览路径零执行/零 runner 实例化（离线、不搜索） ----------------------

def test_step11_preview_never_invokes_runner_or_execution(
        monkeypatch, tmp_path, capsys):
    import shared.orchestration.runner as runner_mod

    def _boom_runner(*args, **kwargs):
        raise AssertionError("dry-run 预览不得实例化 ResearchOrchestrator")

    monkeypatch.setattr(runner_mod, "ResearchOrchestrator", _boom_runner)

    code, payload = _run_dry(
        monkeypatch, tmp_path, capsys, ["--ultra-depth", "on"])
    assert code == 0
    assert Path(payload["ultra_preview"]["plan_path"]).is_file()


def test_cli_preview_default_gptr_iterations_none(monkeypatch, tmp_path, capsys):
    """F3: CLI 预览默认 gptr_iterations 恒 None（G3-ITER 未批准）。"""
    code, payload = _run_dry(
        monkeypatch, tmp_path, capsys,
        ["--ultra-depth", "on", "--pages", "40"])
    assert code == 0
    plan_path = Path(payload["ultra_preview"]["plan_path"])
    data = json.loads(plan_path.read_text(encoding="utf-8"))
    assert data["matrix_defaults"]["gptr_iterations"] is None
    assert all(lr["matrix"]["gptr_iterations"] is None for lr in data["layers"])


# ---- 10. [Phase5] 前端三模式 -> ultra 运行时配置映射（纯函数） ----------------

def test_phase5_gui_mode_ultra_config_mapping():
    import main as gui_main
    quick = gui_main.build_mode_ultra_config("quick")
    assert quick["ultra_depth_mode"] == "off"
    assert quick["v15_mode_forced"] is False

    deep = gui_main.build_mode_ultra_config("deep")
    assert deep["ultra_depth_mode"] == "auto"
    assert deep["ultra_template"] == "pano_three_layer"
    assert deep["ultra_min_pages"] == 40
    assert deep["v15_mode_forced"] is False

    ind = gui_main.build_mode_ultra_config("industry", ["甲公司", " 乙公司 ", ""])
    assert ind["ultra_depth_mode"] == "on"
    assert ind["ultra_template"] == "ent_breadth"
    assert ind["ultra_entities"] == ["甲公司", "乙公司"]

    ind_empty = gui_main.build_mode_ultra_config("industry", [])
    assert ind_empty["ultra_depth_mode"] == "off"
    assert "ultra_entities" not in ind_empty
