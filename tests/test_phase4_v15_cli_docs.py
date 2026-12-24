#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V15 退役后的 CLI 模式映射与文档测试。

锁定：
- CLI `--mode deep` / eval `mode=deep` 映射到新三层引擎（auto + pano_three_layer，
  ≥40 页软门）；CLI 非交互场景视为确认超深度花费；
- 遗留 V15 框架涌现管线已退役，v15_3_config.py / framework_loader.py 已删除；
- 文档写明 GUI 与 CLI 超深度行为一致，遗留 V15 仅保留已完成旧状态的只读恢复交付。
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(RESEARCH_DIR))


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_wiki_docs_name_gui_three_layer_and_cli_mode():
    wiki = _read("docs/WIKI.md")
    assert "新三层超深度引擎" in wiki
    assert "pano_three_layer" in wiki
    assert "40 页软门" in wiki
    assert "遗留 V15" in wiki
    assert "CLI `--mode deep`" in wiki
    assert "`--ultra-depth auto`" in wiki
    assert "v15_3_config.py`" in wiki
    assert "退役" in wiki
    # 旧的单一矛盾表述不再作为现状出现
    assert "| 超深度 | 强制框架涌现 + 深度管线 |" not in wiki
    assert "**超深度**走框架涌现管线" not in wiki


def test_readme_names_gui_three_layer_and_cli_retired_v15():
    readme = _read("README.md")
    assert "新三层超深度引擎" in readme
    assert "CLI `--mode deep`" in readme
    assert "遗留 V15" in readme
    assert "退役" in readme
    assert "C -- 是 --> D[框架涌现 + 用户确认 + 深度管线]" not in readme


def test_full_chain_doc_names_gui_three_layer_and_cli_retired_v15():
    doc = _read("docs/调研工具_全链路.md")
    assert "新三层超深度引擎" in doc
    assert "遗留 V15" in doc
    assert "CLI `--mode deep`" in doc
    assert "强制启用框架涌现与深度调研管线" not in doc


def test_v15_pipeline_removed_and_cli_deep_maps_to_three_layer():
    assert not (RESEARCH_DIR / "v15_3_config.py").exists()
    assert not (RESEARCH_DIR / "framework_loader.py").exists()
    cli = _read("cli.py")
    assert 'cfg["ultra_depth_mode"] = "auto"' in cli
    assert 'cfg["ultra_template"] = "pano_three_layer"' in cli
    assert 'cfg["v15_mode_forced"] = args.mode == "deep"' not in cli
    engine_src = _read("调研工具/engine.py")
    assert "_step_v15_deep_mode" not in engine_src
    assert "_run_v15_full_pipeline" not in engine_src
    assert "framework_loader" not in engine_src
    main = _read("调研工具/main.py")
    assert '"v15_mode_forced": False' in main
    assert 'cfg["ultra_depth_mode"] = "auto"' in main


def test_cli_build_cfg_mode_deep_maps_to_ultra_three_layer(monkeypatch):
    import cli as cli_module

    monkeypatch.setattr(cli_module, "load_config", lambda preset=None: {
        "output_dir": "out", "llm_api_key": "fake", "max_pages": 15})
    args = argparse.Namespace(
        preset=None, output_dir=None, pages=None, mode="deep",
        ultra_depth=None, ultra_template=None, ultra_granularity=None,
        ultra_fail_policy=None, ultra_resume=None, ultra_min_pages=None,
        confirm_ultra_spend=False,
    )
    cfg = cli_module.build_cfg(args)
    assert cfg["v15_mode_forced"] is False
    assert cfg["ultra_depth_mode"] == "auto"
    assert cfg["ultra_template"] == "pano_three_layer"
    assert cfg["ultra_min_pages"] == 40
    assert cfg["confirm_ultra_spend"] is True

    args.mode = "regular"
    cfg2 = cli_module.build_cfg(args)
    assert cfg2["v15_mode_forced"] is False
    assert cfg2["ultra_depth_mode"] == "off"
    assert cfg2["confirm_ultra_spend"] is False
