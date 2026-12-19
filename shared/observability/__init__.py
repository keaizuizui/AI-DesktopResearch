# -*- coding: utf-8 -*-
"""shared.observability — Phase 2 可观测性最小包。

当前仅承载搜索调用追溯（计划 §3.4）：
``SearchCallRecord`` / ``SearchCallTracer``。
"""

from .search_trace import (
    SEARCH_CALL_SCHEMA_VERSION,
    SEARCH_CALLS_ENVELOPE_SCHEMA,
    SearchCallRecord,
    SearchCallTracer,
)

__all__ = [
    "SearchCallRecord",
    "SearchCallTracer",
    "SEARCH_CALL_SCHEMA_VERSION",
    "SEARCH_CALLS_ENVELOPE_SCHEMA",
]
