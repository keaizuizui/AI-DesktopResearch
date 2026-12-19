# -*- coding: utf-8 -*-
"""Phase 3 三层超深编排：受控失败分类与门控异常。

Step 7 先落地最小纯函数 ``classify_error``（覆盖合同要求的
provider/auth/rate_limit/timeout/network/parse 受控归类，补 Phase2 P2-1 盲区）：
- 只读取异常的类型名/MRO 名，不读取 ``str(exc)`` 消息文本——异常消息可能携带
  密钥/请求细节，禁止进入 trace/产物（与 P2-2、scrub_secret_text 同口径）；
- 不改变任何既有异常传播/重试语义，仅供编排层统计与覆盖矩阵使用。

Step 8 在本模块追加 ``SpendGateBlocked``（双守卫拒绝）等编排异常。
"""

from __future__ import annotations

from typing import Optional

#: 受控错误类别（加法词表；unknown 为兜底）。
ERROR_CATEGORIES = (
    "rate_limit",
    "auth",
    "timeout",
    "network",
    "parse",
    "provider",
    "unknown",
)

#: 类别 -> 类型名小写子串（按优先级匹配；先具体后泛化）。
_CATEGORY_NAME_HINTS = (
    ("rate_limit", ("ratelimit", "toomanyrequests", "throttl", "429")),
    ("auth", ("authentication", "unauthorized", "forbidden", "permission",
              "invalidapi", "apikey", "credential", "auth")),
    ("timeout", ("timeout", "timedout", "deadlineexceeded")),
    ("network", ("connection", "connect", "network", "dns", "socket", "ssl", "tls",
                 "unreachable", "refused", "reset", "httperror", "httpstatus",
                 "badstatus", "transport")),
    ("parse", ("jsondecode", "parse", "decode", "invalidjson", "valueerror",
               "schema", "validation")),
    ("provider", ("provider", "apierror", "serviceerror", "internalserver",
                  "badgateway", "unavailable", "http")),
)


def classify_error(exc: Optional[BaseException]) -> str:
    """把异常按类型名归入受控类别；无法识别返回 ``"unknown"``。

    纯函数、无 IO、不读异常消息。``None`` 入参返回 ``""``（表示无异常）。
    """
    if exc is None:
        return ""
    names = [type(exc).__name__]
    for base in type(exc).__mro__[1:]:
        names.append(getattr(base, "__name__", ""))
    haystack = " ".join(n for n in names if n).lower()
    if not haystack:
        return "unknown"
    for category, hints in _CATEGORY_NAME_HINTS:
        for hint in hints:
            if hint in haystack:
                return category
    return "unknown"


# ---- Step 8：层失败隔离策略 --------------------------------------------------

#: 单层失败后继续执行其余层（默认；产出 partial_success 而非整盘失败）。
FAIL_POLICY_CONTINUE_ISOLATED = "continue_isolated"
#: 任一层失败后不再启动后续层（已完成层保留，未启动层 skipped）。
FAIL_POLICY_FAIL_FAST = "fail_fast"
VALID_FAIL_POLICIES = (FAIL_POLICY_CONTINUE_ISOLATED, FAIL_POLICY_FAIL_FAST)
DEFAULT_FAIL_POLICY = FAIL_POLICY_CONTINUE_ISOLATED


def normalize_fail_policy(value: object) -> str:
    """非法/缺失策略安全回落到 ``continue_isolated``（纯函数，不抛）。"""
    if isinstance(value, str) and value in VALID_FAIL_POLICIES:
        return value
    return DEFAULT_FAIL_POLICY


# ---- Step 8：双守卫花费门异常 ------------------------------------------------

class SpendGateBlocked(RuntimeError):
    """双守卫未通过：真实三层 GPTR 放大花费缺少一次性显式确认（G3-SPEND）。

    编排器在装配了 spend guard 或 deny 型 GPTR 端口时，任一真实花费动作被拒
    都抛/记本异常；拒绝路径必须保证**零真实网络请求**。产物中只允许出现异常
    类型名与受控 ``reason``，禁止写入可能携带密钥/请求细节的 ``str(exc)``。
    """

    def __init__(self, reason: str = (
            "spend gate blocked: ultra-depth GPTR amplification requires "
            "one-time explicit spend confirmation")):
        super().__init__(reason)
        self.reason = reason if isinstance(reason, str) else "spend_gate_blocked"
