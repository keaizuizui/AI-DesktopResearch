#!/usr/bin/env python3
"""Phase 6 文档与示例配置一致性测试（离线）。"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_docs_and_example_mention_phase6_switches():
    for relative in ("docs/WIKI.md", "docs/调研工具_全链路.md", "README.md"):
        text = (ROOT / relative).read_text(encoding="utf-8")
        assert "gptr_brief_translation_enabled" in text
        assert "gptr_tail_governance_enabled" in text

    example = json.loads(
        (ROOT / "调研工具" / "research_config.example.json").read_text(encoding="utf-8"))
    assert example["gptr_brief_translation_enabled"] is False
    assert example["gptr_tail_governance_enabled"] is False
    assert example["gptr_brief_max_chars"] == 1500


def test_gptr_query_hard_limit_matches_server_contract():
    from shared.planning.brief_translator import GPTR_QUERY_HARD_LIMIT

    routes = (ROOT / "gptr_service" / "api" / "routes.py").read_text(encoding="utf-8")
    assert f"max_length={GPTR_QUERY_HARD_LIMIT}" in routes
