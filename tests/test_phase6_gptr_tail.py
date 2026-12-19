#!/usr/bin/env python3
"""Phase 6 GPTR 尾巴解析契约测试（纯离线）。"""
import json

from shared.observability.gptr_tail import (
    GPTR_TAIL_SCHEMA,
    normalize_gptr_envelope,
    parse_gptr_context_sources,
    sources_to_materials,
)


def test_normalize_legacy_string_result():
    raw = "Source: https://a.example/x\nTitle: A\nContent: 内容A"
    tail = normalize_gptr_envelope(raw)
    assert tail["schema"] == GPTR_TAIL_SCHEMA
    assert tail["result"] == raw
    assert len(tail["sources"]) == 1
    assert tail["sources"][0]["url"] == "https://a.example/x"
    assert tail["sources"][0]["title"] == "A"
    assert tail["sources"][0]["snippet"] == "内容A"
    assert tail["meta"]["legacy"] is True
    assert tail["usage"] == {"status": "not_recorded"}


def test_normalize_envelope_merges_visited_urls_dedup_and_filters():
    raw = {
        "result": "Source: https://a.example/x\nTitle: A\nContent: 内容A\n\n"
                  "Source: https://b.example/y\nTitle: B\nContent: 内容B",
        "artifacts": {
            "visited_urls": [
                "https://a.example/x",
                "https://c.example/z",
                "ftp://bad.example/file",
            ],
            "usage": {"estimated_cost": 0.5, "currency": "USD"},
            "meta": {"agent_role": "researcher", "report_generated": False},
        },
    }
    tail = normalize_gptr_envelope(raw)
    urls = [s["url"] for s in tail["sources"]]
    assert urls == ["https://a.example/x", "https://b.example/y", "https://c.example/z"]
    assert tail["sources"][0]["title"] == "A"
    assert tail["sources"][2]["title"] == ""
    assert tail["usage"]["status"] == "reported"
    assert tail["usage"]["estimated_cost"] == 0.5
    assert tail["usage"]["currency"] == "USD"
    assert tail["meta"]["legacy"] is False
    assert tail["meta"]["agent_role"] == "researcher"
    assert tail["meta"]["report_generated"] is False


def test_parse_context_supports_single_line_pipe_format():
    text = "Source: https://x.example/1 | Title: T1 | Content: C1"
    sources = parse_gptr_context_sources(text)
    assert len(sources) == 1
    assert sources[0]["url"] == "https://x.example/1"
    assert sources[0]["title"] == "T1"
    assert sources[0]["snippet"] == "C1"


def test_parse_context_truncates_snippet_and_limits_sources():
    text = "Source: https://a.example/x\nTitle: A\nContent: " + "长" * 1000
    sources = parse_gptr_context_sources(text, max_sources=1, snippet_chars=50)
    assert len(sources) == 1
    assert len(sources[0]["snippet"]) <= 50


def test_sources_to_materials_keeps_foreign_keys_and_dedups():
    sources = [
        {"url": "https://a.example/x", "title": "A", "snippet": "内容A"},
        {"url": "https://a.example/x", "title": "A重复", "snippet": "重复"},
        {"url": "ftp://bad.example/file", "title": "坏", "snippet": "坏"},
        {"url": "https://b.example/y", "title": "", "snippet": ""},
    ]
    materials = sources_to_materials(
        sources,
        task_id="t1",
        plan_id="p1",
        substudy_id="ss_micro",
        layer="micro",
        max_items=10,
    )
    assert len(materials) == 2
    first = materials[0]
    assert first["url"] == "https://a.example/x"
    assert first["title"] == "A"
    assert first["content"] == "内容A"
    assert first["source_type"] == "gptr_source"
    assert first["claim_nature"] == "未知"
    assert first["task_id"] == "t1"
    assert first["plan_id"] == "p1"
    assert first["substudy_id"] == "ss_micro"
    assert first["layer"] == "micro"
    assert first["tags"] == ["micro"]
    assert first["material_id"].startswith("gptr_")
    assert materials[1]["title"] == "b.example"
    assert materials[1]["content"] == "b.example"


def test_sources_to_materials_respects_max_items():
    sources = [
        {"url": f"https://a.example/{i}", "title": f"T{i}", "snippet": "x"}
        for i in range(5)
    ]
    materials = sources_to_materials(sources, max_items=2)
    assert len(materials) == 2


def test_missing_usage_is_not_recorded_without_zero_fill():
    tail = normalize_gptr_envelope({"result": "", "artifacts": {"visited_urls": []}})
    assert tail["usage"] == {"status": "not_recorded"}
    assert "estimated_cost" not in tail["usage"]


def test_zero_estimated_cost_is_not_recorded():
    tail = normalize_gptr_envelope({
        "result": "",
        "artifacts": {"usage": {"status": "reported", "estimated_cost": 0}},
    })
    assert tail["usage"] == {"status": "not_recorded"}


def test_tail_scrubs_secrets_and_forces_report_generated_false():
    secret = "sk-abcdefghijklmnopqrstuvwxyz123456"
    raw = {
        "result": (
            f"Source: https://a.example/x?token={secret}\n"
            f"Title: A {secret}\nContent: 内容 {secret}"
        ),
        "artifacts": {
            "visited_urls": [f"https://b.example/y?api_key={secret}"],
            "meta": {"report_generated": True},
        },
    }
    tail = normalize_gptr_envelope(raw)
    serialized = json.dumps(tail, ensure_ascii=False)
    assert secret not in serialized
    assert tail["meta"]["report_generated"] is False


def test_parse_context_handles_json_encoded_list_and_content_without_title():
    payload = json.dumps([{
        "url": "https://a.example/x",
        "title": "A",
        "content": "内容A",
    }], ensure_ascii=False)
    sources = parse_gptr_context_sources(payload)
    assert len(sources) == 1
    assert sources[0]["url"] == "https://a.example/x"
    assert sources[0]["snippet"] == "内容A"

    joined = parse_gptr_context_sources(json.dumps([
        "Source: https://c.example/z",
        "Title: C",
        "Content: 内容C",
    ], ensure_ascii=False))
    assert len(joined) == 1
    assert joined[0]["url"] == "https://c.example/z"

    single = parse_gptr_context_sources(
        "Source: https://x.example/1 | Content: C1")
    assert len(single) == 1
    assert single[0]["url"] == "https://x.example/1"
    assert single[0]["snippet"] == "C1"

    with_pipe = parse_gptr_context_sources(
        "Source: https://x.example/2 | Title: T2 | Content: 份额 30% | 增速 12% | 其他")
    assert len(with_pipe) == 1
    assert with_pipe[0]["title"] == "T2"
    assert with_pipe[0]["snippet"] == "份额 30% | 增速 12% | 其他"


def test_zero_limits_return_empty_instead_of_unlimited():
    assert parse_gptr_context_sources(
        "Source: https://a.example/x\nTitle: A", max_sources=0) == []
    assert sources_to_materials(
        [{"url": "https://a.example/x", "title": "A", "snippet": "C"}],
        max_items=0,
    ) == []
