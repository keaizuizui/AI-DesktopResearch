#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 4 Step 10 离线测试：V15 文档正名（G4-V15 保守默认，仅文档不改代码）。

锁定：
- 文档不再出现与现状矛盾的「超深度=强制框架涌现」单一表述；
- 文档写明 GUI 超深度=新三层引擎（≥40 页软门）、CLI `--mode deep` 仍走遗留 V15、
  `v15_3_config.py` 为未使用遗留；
- 代码侧零行为变更：`v15_3_config.py` 仍在、`cli.py` 仍置 `v15_mode_forced=True`、
  `main.py` 仍固定 `v15_mode_forced=False`。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(RESEARCH_DIR))


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_wiki_docs_name_gui_three_layer_and_cli_legacy_v15():
    wiki = _read("docs/WIKI.md")
    assert "新三层超深度引擎" in wiki
    assert "pano_three_layer" in wiki
    assert "40 页软门" in wiki
    assert "遗留 V15" in wiki
    assert "CLI `--mode deep`" in wiki
    assert "不传 `--mode deep`" in wiki
    assert "`--ultra-depth auto`" in wiki
    assert "v15_3_config.py` 为未使用遗留" in wiki
    # 旧的单一矛盾表述不再作为现状出现
    assert "| 超深度 | 强制框架涌现 + 深度管线 |" not in wiki
    assert "**超深度**走框架涌现管线" not in wiki


def test_readme_names_gui_three_layer_and_cli_legacy_v15():
    readme = _read("README.md")
    assert "新三层超深度引擎" in readme
    assert "CLI `--mode deep`" in readme
    assert "遗留 V15" in readme
    assert "未使用遗留" in readme
    assert "C -- 是 --> D[框架涌现 + 用户确认 + 深度管线]" not in readme


def test_full_chain_doc_names_gui_three_layer_and_cli_legacy_v15():
    doc = _read("docs/调研工具_全链路.md")
    assert "新三层超深度引擎" in doc
    assert "遗留 V15" in doc
    assert "CLI `--mode deep`" in doc
    assert "强制启用框架涌现与深度调研管线" not in doc


def test_v15_code_untouched_by_conservative_default():
    # V15 主体暂未退役；未使用遗留 v15_3_config.py 已清理删除，cli/GUI 行为保持不变
    assert not (RESEARCH_DIR / "v15_3_config.py").exists()
    cli = _read("cli.py")
    assert 'cfg["v15_mode_forced"] = args.mode == "deep"' in cli
    main = _read("调研工具/main.py")
    assert '"v15_mode_forced": False' in main
    assert 'cfg["ultra_depth_mode"] = "auto"' in main
