#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 1 搜索 Provider 统一层离线测试。

覆盖：
- shared.search.providers 注册表/工厂（deepseek/bocha active，tavily reserved，未知报错）；
- shared DeepSeek/Bocha 适配器对合成录制响应的契约归一化；
- 桌面 search.SearchManager 的 provider 解析、装配与 GPTR 请求密钥路由；
- 桌面 config 的 bocha_api_key 加密往返与 apply_config_to_env 分流。

全程离线：HTTP 由 FakeResponse 承接，配置路径重定向到 tmp_path，不读取真实
research_config.json/.env，不访问网络。
"""

import json
import logging
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(RESEARCH_DIR))

import search as search_module  # noqa: E402
import config as desktop_config  # noqa: E402
from shared.search.adapters import BochaAdapter, DeepSeekSearchAdapter  # noqa: E402
from shared.search.providers import (  # noqa: E402
    ProviderError,
    ProviderNotFoundError,
    ProviderSpec,
    ReservedProviderError,
    available_provider_names,
    create_provider,
    get_provider_spec,
    normalize_provider_name,
)

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "provider_responses"


def _load_fixture(name):
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


class _FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("synthetic http error %s" % self.status_code)


def _base_cfg(**overrides):
    cfg = {
        "output_dir": "",
        "enable_search_cache": False,
        "search_api_key": "",
        "llm_api_key": "",
        "search_provider": "deepseek",
        "enable_browser_enhance": False,
    }
    cfg.update(overrides)
    return cfg


def _make_manager(cfg):
    return search_module.SearchManager(cfg, SimpleNamespace(available=False))


# ── 1–4：注册表 ────────────────────────────────────────────────────────────

def test_registry_lists_deepseek_bocha_and_reserves_tavily():
    assert set(available_provider_names()) == {"deepseek", "bocha"}
    all_names = available_provider_names(include_reserved=True)
    assert "deepseek" in all_names and "bocha" in all_names and "tavily" in all_names
    spec = get_provider_spec("TAVILY")
    assert isinstance(spec, ProviderSpec)
    assert spec.status == "reserved"
    assert spec.credential_env == "TAVILY_API_KEY"
    assert normalize_provider_name("  BoCha ") == "bocha"


def test_registry_creates_deepseek_and_bocha_adapters():
    assert isinstance(create_provider("deepseek", "k"), DeepSeekSearchAdapter)
    assert isinstance(create_provider("bocha", "k"), BochaAdapter)
    # 空 key 也允许构造（真正发起搜索时适配器自身返回 []）。
    assert isinstance(create_provider("deepseek", ""), DeepSeekSearchAdapter)
    assert isinstance(create_provider("bocha", ""), BochaAdapter)


def test_registry_create_tavily_raises_reserved_error():
    with pytest.raises(ReservedProviderError) as exc_info:
        create_provider("tavily", "tvly-synthetic")
    assert "tavily" in str(exc_info.value).lower()
    assert isinstance(exc_info.value, ProviderError)


def test_registry_unknown_provider_raises_not_found():
    with pytest.raises(ProviderNotFoundError) as exc_info:
        get_provider_spec("nope-provider")
    message = str(exc_info.value)
    assert "nope-provider" in message
    assert "deepseek" in message
    with pytest.raises(ProviderNotFoundError):
        create_provider("nope-provider", "k")


# ── 5–6：适配器契约（合成录制响应） ────────────────────────────────────────

def test_deepseek_contract_fixture_normalizes_fields():
    payload = _load_fixture("deepseek_search.json")
    with mock.patch(
        "shared.search.adapters.requests.post",
        return_value=_FakeResponse(payload),
    ) as post:
        results = create_provider("deepseek", "test-deepseek-key").search(
            "无糖茶 市场规模", 10
        )

    assert len(results) == 1
    item = results[0]
    assert item.title == "无糖茶市场测试标题"
    assert item.url == "https://example.com/deepseek/a?utm_source=x#frag"
    assert item.source == "deepseek"
    assert item.grade.value == "A"
    assert item.content == "2025 年市场规模测试正文"

    args, kwargs = post.call_args
    assert args[0] == "https://api.deepseek.com/v1/tools/search"
    assert kwargs["headers"]["Authorization"] == "Bearer test-deepseek-key"
    assert kwargs["json"]["query"] == "无糖茶 市场规模"
    assert kwargs["json"]["count"] == 10


def test_bocha_contract_fixture_normalizes_fields():
    payload = _load_fixture("bocha_web_search.json")
    with mock.patch(
        "shared.search.adapters.requests.post",
        return_value=_FakeResponse(payload),
    ) as post:
        results = create_provider("bocha", "test-bocha-key").search("储能电芯", 5)

    assert len(results) == 1
    item = results[0]
    assert item.title == "博查测试标题"
    assert item.url == "https://example.com/bocha/b"
    assert item.content == "博查摘要正文"
    assert item.source == "bocha"

    args, kwargs = post.call_args
    assert args[0] == "https://api.bochaai.com/v1/web-search"
    assert kwargs["headers"]["Authorization"] == "Bearer test-bocha-key"
    assert kwargs["json"] == {"query": "储能电芯", "count": 5}


# ── 7–9：provider 解析 ────────────────────────────────────────────────────

def test_resolve_provider_defaults_to_deepseek():
    assert (
        search_module.resolve_search_provider(
            {}, {"gptr_retriever": "deepseek"}
        )
        == "deepseek"
    )
    assert search_module.resolve_search_provider({"search_provider": ""}, None) == "deepseek"


def test_resolve_provider_uses_config_bocha():
    assert (
        search_module.resolve_search_provider(
            {"search_provider": "BOCHA"}, {"gptr_retriever": "deepseek"}
        )
        == "bocha"
    )


def test_resolve_provider_tavily_and_unknown_fall_back_with_warning(caplog):
    with caplog.at_level(logging.WARNING):
        assert (
            search_module.resolve_search_provider({"search_provider": "tavily"}, None)
            == "deepseek"
        )
        assert "tavily" in caplog.text

        caplog.clear()
        assert (
            search_module.resolve_search_provider(
                {"search_provider": "not-a-provider"}, None
            )
            == "deepseek"
        )
        assert "not-a-provider" in caplog.text


# ── 10–13：桌面 SearchManager 装配与 GPTR 请求密钥路由 ────────────────────

def test_search_manager_default_assembly_is_deepseek():
    manager = _make_manager(_base_cfg())
    assert manager.search_provider == "deepseek"
    assert manager.gptr_retriever == "deepseek"
    assert len(manager.adapters) == 1
    assert isinstance(manager.adapters[0], search_module.DeepSeekAdapter)

    request_config = manager.gptr._gptr_request_config()
    assert request_config["search_provider"] == "deepseek"
    assert "search_api_key" not in request_config


def test_search_manager_bocha_assembly_and_request_key_routing():
    cfg = _base_cfg(search_provider="bocha", bocha_api_key="task-bocha-key")
    manager = _make_manager(cfg)

    assert manager.search_provider == "bocha"
    assert manager.gptr_retriever == "bocha"
    assert len(manager.adapters) == 1
    adapter = manager.adapters[0]
    assert isinstance(adapter, search_module.SharedProviderAdapter)
    assert adapter.provider_name == "bocha"

    request_config = manager.gptr._gptr_request_config()
    assert request_config["search_provider"] == "bocha"
    assert request_config["search_api_key"] == "task-bocha-key"


def test_search_manager_bocha_env_key_fallback(monkeypatch):
    monkeypatch.setenv("BOCHA_API_KEY", "env-bocha-key")
    cfg = _base_cfg(search_provider="bocha", bocha_api_key="")
    manager = _make_manager(cfg)

    request_config = manager.gptr._gptr_request_config()
    assert request_config["search_provider"] == "bocha"
    assert request_config["search_api_key"] == "env-bocha-key"


def test_gptr_request_config_deepseek_does_not_use_llm_key():
    cfg = _base_cfg(
        search_provider="deepseek",
        llm_api_key="llm-only-key",
        search_api_key="",
    )
    manager = _make_manager(cfg)

    request_config = manager.gptr._gptr_request_config()
    assert request_config["search_provider"] == "deepseek"
    assert "search_api_key" not in request_config


# ── 14–15：桌面配置加密与 env 下发 ─────────────────────────────────────────

def test_config_bocha_key_encrypted_roundtrip(tmp_path, monkeypatch):
    cfg_path = tmp_path / "research_config.json"
    monkeypatch.setattr(desktop_config, "get_config_path", lambda: str(cfg_path))

    cfg = dict(desktop_config.DEFAULT_CONFIG)
    cfg["bocha_api_key"] = "bocha-plain-test"
    cfg["output_dir"] = str(tmp_path)

    assert desktop_config.save_config(cfg) is True
    raw_on_disk = cfg_path.read_text(encoding="utf-8")
    assert "bocha-plain-test" not in raw_on_disk

    loaded = desktop_config.load_config()
    assert loaded["bocha_api_key"] == "bocha-plain-test"
    assert loaded["search_provider"] == "deepseek"


def test_apply_config_to_env_routes_bocha():
    # apply_config_to_env 直接写 os.environ；用快照保证测试后完整还原，
    # 避免污染同进程后续测试（比只 monkeypatch 四个键更严密）。
    saved_env = dict(os.environ)
    try:
        for key in (
            "RETRIEVER",
            "SEARCH_PROVIDER",
            "BOCHA_API_KEY",
            "DEEPSEEK_API_KEY",
        ):
            os.environ[key] = "old-" + key

        cfg = {
            "search_provider": "bocha",
            "bocha_api_key": "bocha-env-test",
            "search_api_key": "deepseek-env-test",
            "llm_api_key": "",
            "llm_base_url": "",
            "search_api_endpoint": "https://api.deepseek.com/v1/tools/search",
        }
        desktop_config.apply_config_to_env(cfg)

        assert os.environ["RETRIEVER"] == "bocha"
        assert os.environ["SEARCH_PROVIDER"] == "bocha"
        assert os.environ["BOCHA_API_KEY"] == "bocha-env-test"
        assert os.environ["DEEPSEEK_API_KEY"] == "deepseek-env-test"
    finally:
        os.environ.clear()
        os.environ.update(saved_env)


# ── 16–17：Phase 2 Step 10 H1 加固（仅追加，不改既有 15 个测试） ──────────

def test_phase2_caplog_locks_deepseek_guard_reject_prefix(caplog):
    # H1：锁定桌面薄子类 DeepSeekAdapter 的历史日志前缀逐字不变
    # （调研工具/search.py 中 self.log_label = "DeepSeekAdapter"）。
    adapter = search_module.DeepSeekAdapter("synthetic-deepseek-key")
    assert adapter.log_label == "DeepSeekAdapter"

    # 空查询在查询守卫处被拒绝，不发起任何 HTTP。
    caplog.set_level(logging.INFO, logger=search_module.logger.name)
    results = adapter.search("")

    assert results == []
    assert "[查询守卫拒绝] DeepSeekAdapter reason=" in caplog.text


def test_phase2_desktop_shared_bocha_wrapper_maps_material_id():
    # H1：桌面 SharedProviderAdapter("bocha") 经工厂装配后，其 .search()
    # 必须把 shared BochaAdapter 的合成录制响应映射为桌面 SearchResult，
    # 并补齐 mat_ 前缀的任务内稳定 material_id（全程 mock，不联网）。
    payload = _load_fixture("bocha_web_search.json")
    with mock.patch(
        "shared.search.adapters.requests.post",
        return_value=_FakeResponse(payload),
    ):
        adapter = search_module.SharedProviderAdapter(
            "bocha", api_key="test-bocha-key"
        )
        results = adapter.search("储能电芯", 5)

    assert len(results) == 1
    first = results[0]
    assert isinstance(first, search_module.SearchResult)
    assert first.title == "博查测试标题"
    assert first.url == "https://example.com/bocha/b"
    assert first.source == "bocha"
    assert first.material_id
    assert first.material_id.startswith("mat_")
