#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 2 Step 10 H2：provider → 凭据环境变量映射的离线一致性测试。

对齐四个事实源（计划 §1.5 P3-2 / Step 10 H2）：
1. ``shared/search/providers.py`` 的 ``ProviderSpec.credential_env``；
2. ``gptr_service/core/worker.py`` 的 ``SEARCH_KEY_ENV_BY_PROVIDER``；
3. ``调研工具/config.py`` 的 ``apply_config_to_env`` 归一白名单与密钥下发；
4. ``调研工具/search.py`` 的 ``DESKTOP_SUPPORTED_PROVIDERS``。

全程离线：只构造合成凭据字符串并在测试结束后完整还原 ``os.environ``，
不读取真实 research_config.json/.env/*.key，不发起网络请求。
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
# 顺序：桌面调研目录优先（import config/search 命中调研工具内模块），
# 其次仓库根（shared/gptr_service 包），最后 vendored gpt_researcher，
# 与 tests/test_phase1_provider_unification.py、tests/test_third_round_gptr.py
# 以及 tests/test_third_round_search_security.py 的既有 path 处理保持一致。
for path in (
    str(ROOT / "third_party" / "gpt_researcher"),
    str(ROOT),
    str(RESEARCH_DIR),
):
    if path not in sys.path:
        sys.path.insert(0, path)

import config as desktop_config  # noqa: E402
import search as desktop_search  # noqa: E402
from gptr_service.core.worker import SEARCH_KEY_ENV_BY_PROVIDER  # noqa: E402
from shared.search.providers import get_provider_spec  # noqa: E402


def test_provider_credential_env_facts_are_consistent(monkeypatch):
    expected = {
        "deepseek": "DEEPSEEK_API_KEY",
        "bocha": "BOCHA_API_KEY",
    }

    # 事实源 1/2：shared 注册表与 GPTR worker 映射逐 provider 一致。
    for provider, env_name in expected.items():
        spec = get_provider_spec(provider)
        assert spec.status == "active"
        assert spec.credential_env == env_name
        assert SEARCH_KEY_ENV_BY_PROVIDER[provider] == env_name

    # 预留 provider 不得进入 worker 密钥映射，避免跨厂商串 key。
    assert "tavily" not in SEARCH_KEY_ENV_BY_PROVIDER

    # 事实源 4：桌面支持集合含 deepseek 与 bocha。
    assert set(expected).issubset(set(desktop_search.DESKTOP_SUPPORTED_PROVIDERS))

    # 事实源 3：config 归一白名单接受二者并把各自凭据写入对应环境变量。
    # 先注销相关键以证明值来自 cfg 而非机器既有环境。
    env_keys = (
        "DEEPSEEK_API_KEY",
        "BOCHA_API_KEY",
        "RETRIEVER",
        "SEARCH_PROVIDER",
    )
    for key in env_keys:
        monkeypatch.delenv(key, raising=False)

    # apply_config_to_env 直接写 os.environ；用快照保证测试后完整还原，
    # 与 tests/test_phase1_provider_unification.py 既有同函数测试同口径。
    saved_env = dict(os.environ)
    try:
        desktop_config.apply_config_to_env({
            "search_provider": "deepseek",
            "search_api_key": "synthetic-deepseek-credential",
            "bocha_api_key": "",
            "llm_api_key": "",
        })
        assert os.environ["SEARCH_PROVIDER"] == "deepseek"
        assert os.environ["RETRIEVER"] == "deepseek"
        assert os.environ["DEEPSEEK_API_KEY"] == "synthetic-deepseek-credential"

        desktop_config.apply_config_to_env({
            "search_provider": "bocha",
            "search_api_key": "synthetic-deepseek-credential",
            "bocha_api_key": "synthetic-bocha-credential",
            "llm_api_key": "",
        })
        assert os.environ["SEARCH_PROVIDER"] == "bocha"
        assert os.environ["RETRIEVER"] == "bocha"
        assert os.environ["BOCHA_API_KEY"] == "synthetic-bocha-credential"

        # 归一白名单：未知/预留 provider 必须回退 deepseek（config.py 约
        # L694-L696 的 ``not in ("deepseek", "bocha")`` 分支）。
        desktop_config.apply_config_to_env({
            "search_provider": "tavily",
            "search_api_key": "synthetic-deepseek-credential",
            "bocha_api_key": "synthetic-bocha-credential",
            "llm_api_key": "",
        })
        assert os.environ["SEARCH_PROVIDER"] == "deepseek"
        assert os.environ["RETRIEVER"] == "deepseek"
    finally:
        os.environ.clear()
        os.environ.update(saved_env)
