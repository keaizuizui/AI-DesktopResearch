#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/ 目录共享 pytest fixtures。

Phase 2 Step 10 H3（G0 决策 D-HARDEN=H1+H2+H3 全量授权）：
将原先定义在 tests/test_third_round_search_security.py 内的 ``fernet_env``
fixture 上移为 tests/ 公共 fixture，供配置加解密相关用例隔离
``XIAOZUI_ENCRYPTION_KEY``。fixture 行为与原实现逐字一致：每个用例生成
一次性合成 Fernet key 并通过 monkeypatch 注入环境变量，用例结束自动还原；
不读取、不写入本机真实密钥（~/.xiaozui_enc_key 不被触碰）。

作用域说明：本文件位于 tests/ 根，仅对 tests/ 子树生效；当前唯一使用方
tests/test_third_round_search_security.py 正在该子树内，因此无需在
调研工具/ 另建 conftest.py。
"""

import pytest
from cryptography.fernet import Fernet


@pytest.fixture
def fernet_env(monkeypatch):
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("XIAOZUI_ENCRYPTION_KEY", key)
    return key
