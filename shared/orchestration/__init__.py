# -*- coding: utf-8 -*-
"""Phase 3 三层超深度编排包（纯逻辑 + 协议注入）。

依赖方向硬约束（计划 §3.2）：本包不得 import 桌面 ``调研工具`` 的
engine/search/main 具体类；桌面侧实现端口协议后在 engine 装配注入，
全部编排逻辑可用 fake 在 tests/ 离线验证。

Step 3 导出 40 页软门；Step 4 导出三层计划模型与确定性编译器；
runner 自 Step 8 起加法导出（含端口协议与 SpendGateBlocked）；
store 由后续 Step 加法导出。
"""

from .gate import (
    DEFAULT_CHARS_PER_PAGE,
    DEFAULT_THRESHOLD_PAGES,
    GateDecision,
    count_report_words,
    estimate_pages_from_report_text,
    evaluate_ultra_gate,
)
from .model import (
    GRANULARITY_BATCH,
    GRANULARITY_LAYER,
    GRANULARITY_NONE,
    LAYER_DISPLAY_ORDER,
    LAYER_EXECUTION_ORDER,
    LAYER_STATUS_COMPLETED,
    LAYER_STATUS_FAILED,
    LAYER_STATUS_PLANNED,
    LAYER_STATUS_RUNNING,
    LAYER_STATUS_SKIPPED,
    TEMPLATE_ENT,
    TEMPLATE_HYBRID,
    TEMPLATE_PANO,
    ULTRA_SCHEMA_VERSION,
    BatchMapping,
    LayerRunPlan,
    MatrixSpec,
    UltraDepthPlan,
)
from .planner import (
    PLANNER_VERSION,
    build_layer_brief,
    compile_ultra_plan,
    compute_totals,
    default_substudy_id,
    group_entities,
    iter_gptr_targets,
)
from .failures import SpendGateBlocked
from .runner import (
    CancelToken,
    GptrSubResearchPort,
    LayerGptrResult,
    LayerOrchestrator,
    LayerStorePort,
    LocalBatchPort,
    OrchestratorResult,
    ResearchOrchestrator,
    SpendGuardPort,
    TraceSinkPort,
)

#: 三层超深度计划信封 schema 版本（计划 §3.3 冻结字面量）。
SCHEMA_VERSION = ULTRA_SCHEMA_VERSION

__all__ = [
    "SCHEMA_VERSION",
    "ULTRA_SCHEMA_VERSION",
    # gate
    "GateDecision",
    "evaluate_ultra_gate",
    "estimate_pages_from_report_text",
    "count_report_words",
    "DEFAULT_THRESHOLD_PAGES",
    "DEFAULT_CHARS_PER_PAGE",
    # model
    "UltraDepthPlan",
    "LayerRunPlan",
    "MatrixSpec",
    "BatchMapping",
    "TEMPLATE_PANO",
    "TEMPLATE_ENT",
    "TEMPLATE_HYBRID",
    "GRANULARITY_LAYER",
    "GRANULARITY_BATCH",
    "GRANULARITY_NONE",
    "LAYER_DISPLAY_ORDER",
    "LAYER_EXECUTION_ORDER",
    "LAYER_STATUS_PLANNED",
    "LAYER_STATUS_RUNNING",
    "LAYER_STATUS_COMPLETED",
    "LAYER_STATUS_FAILED",
    "LAYER_STATUS_SKIPPED",
    # planner
    "compile_ultra_plan",
    "build_layer_brief",
    "compute_totals",
    "iter_gptr_targets",
    "group_entities",
    "default_substudy_id",
    "PLANNER_VERSION",
    # failures（Step 8 花费/熔断门异常）
    "SpendGateBlocked",
    # runner（Step 8 编排核心、结果模型与端口协议）
    "ResearchOrchestrator",
    "LayerOrchestrator",
    "OrchestratorResult",
    "LayerGptrResult",
    "CancelToken",
    "GptrSubResearchPort",
    "LocalBatchPort",
    "TraceSinkPort",
    "LayerStorePort",
    "SpendGuardPort",
]
