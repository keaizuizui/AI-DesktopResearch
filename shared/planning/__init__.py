# -*- coding: utf-8 -*-
"""Phase 2 Stage A：结构化分解计划（DecompositionPlan）纯模型与兼容解析器。

仅标准库，零桌面依赖、零网络调用。公开符号经本包 re-export，
测试与 engine 旁路统一使用 ``from shared.planning import ...``。
"""

from .model import (
    LAYER_CROSS,
    LAYER_ENTITY,
    LAYER_MACRO,
    LAYER_MESO,
    LAYER_MICRO,
    LAYER_UNKNOWN,
    PARSER_NAME,
    PARSER_VERSION,
    PLAN_SCHEMA_VERSION,
    STATUS_FALLBACK,
    STATUS_PARSED,
    DecompositionPlan,
    PlanBatch,
    PlanQuery,
    infer_layer,
)
from .parser import parse_decomposition_plan, to_legacy_search_batches

__all__ = [
    # constants
    "PLAN_SCHEMA_VERSION",
    "LAYER_MACRO",
    "LAYER_MESO",
    "LAYER_MICRO",
    "LAYER_CROSS",
    "LAYER_ENTITY",
    "LAYER_UNKNOWN",
    "STATUS_PARSED",
    "STATUS_FALLBACK",
    "PARSER_NAME",
    "PARSER_VERSION",
    # model
    "PlanQuery",
    "PlanBatch",
    "DecompositionPlan",
    "infer_layer",
    # parser / adapter
    "parse_decomposition_plan",
    "to_legacy_search_batches",
]
