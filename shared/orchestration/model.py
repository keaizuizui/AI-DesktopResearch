# -*- coding: utf-8 -*-
"""Phase 3 Step 4：三层超深度编排数据模型（计划 §3.3 冻结字段）。

本模块只依赖标准库与同包 :mod:`shared.orchestration.gate`（软门决策），
不 import 桌面 ``调研工具`` 具体类；Phase 2 的
``shared.planning.model.DecompositionPlan`` 由 planner 侧适配进来。

ID 约定（§3.3）：``ud_`` 超深度计划、``ss_`` 子研究（层/实体组）、
``lr_`` 层运行记录（Step 6 store）；``plan_``/``pb_``/``sc_`` 为
Phase 1/2 既有外键，原样保留。
"""

from dataclasses import asdict, dataclass, field, fields
import uuid
from typing import Any, Dict, List, Optional

# [Phase3 Step5] BatchMapping 规范定义按计划 §3.2 迁至 planning 域 qmap.py
# （Q-MAP 属 planning 域，依赖方向 orchestration → planning）；此处 re-export
# 以保持 Step4 冻结的 shared.orchestration(.model).BatchMapping 导入路径不变。
from shared.planning.qmap import BatchMapping

from .gate import GateDecision

#: 超深度计划信封 schema（计划 §3.3 冻结字面量，与包 __init__ 同源）。
ULTRA_SCHEMA_VERSION = "ultra_depth_plan.v1"

# ---- 模板/粒度/状态受控词表（§2.1/§3.3/§3.4） ------------------------------

TEMPLATE_PANO = "pano_three_layer"
TEMPLATE_ENT = "ent_breadth"
TEMPLATE_HYBRID = "hybrid"
VALID_TEMPLATES = (TEMPLATE_PANO, TEMPLATE_ENT, TEMPLATE_HYBRID)

GRANULARITY_LAYER = "layer"
GRANULARITY_BATCH = "batch"
GRANULARITY_NONE = "none"
VALID_GRANULARITY = (GRANULARITY_LAYER, GRANULARITY_BATCH, GRANULARITY_NONE)

LAYER_STATUS_PLANNED = "planned"
LAYER_STATUS_RUNNING = "running"
LAYER_STATUS_COMPLETED = "completed"
LAYER_STATUS_FAILED = "failed"
LAYER_STATUS_SKIPPED = "skipped"
VALID_LAYER_STATUS = (
    LAYER_STATUS_PLANNED, LAYER_STATUS_RUNNING, LAYER_STATUS_COMPLETED,
    LAYER_STATUS_FAILED, LAYER_STATUS_SKIPPED,
)

PLAN_STATUS_DRAFT = "draft"
PLAN_STATUS_PLANNED = "planned"
PLAN_STATUS_COMPILED = "compiled"
PLAN_STATUS_GATE_BLOCKED = "gate_blocked"
PLAN_STATUS_TEMPLATE_NOT_ENABLED = "template_not_enabled"

#: 展示/默认层序列（§2.2：layers=[macro, meso, micro]）。
LAYER_DISPLAY_ORDER = ("macro", "meso", "micro")
#: 执行顺序（§3.8：默认 micro → meso → macro，自底向上）。
LAYER_EXECUTION_ORDER = ("micro", "meso", "macro")
LAYER_CN_NAMES = {"macro": "宏观", "meso": "中观", "micro": "微观", "entity": "实体"}


def _new_ultra_plan_id() -> str:
    return "ud_" + uuid.uuid4().hex[:10]


def _filter_known(data: Dict[str, Any], cls: type) -> Dict[str, Any]:
    known = {f.name for f in fields(cls)}  # type: ignore[arg-type]
    return {k: v for k, v in data.items() if k in known}


# ---- 矩阵规格（三层各复制一份） ---------------------------------------------

@dataclass
class MatrixSpec:
    """同一 B 批 × R 轮矩阵的可序列化规格（每层独立深拷贝）。"""

    batches: List[Dict[str, Any]] = field(default_factory=list)
    local_query_rounds: int = 2          # R：桌面侧本地查询轮数（§3.4）
    gptr_iterations: Optional[int] = None  # G：GPTR 服务端迭代（G3-ITER，默认不下发）
    granularity: str = GRANULARITY_LAYER  # layer|batch|none

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> "MatrixSpec":
        if not isinstance(data, dict):
            return cls()
        kwargs = _filter_known(data, cls)
        batches = kwargs.get("batches")
        kwargs["batches"] = list(batches) if isinstance(batches, list) else []
        if not isinstance(kwargs.get("local_query_rounds"), int) or isinstance(
                kwargs.get("local_query_rounds"), bool):
            kwargs["local_query_rounds"] = 2
        if kwargs.get("granularity") not in VALID_GRANULARITY:
            kwargs["granularity"] = GRANULARITY_LAYER
        return cls(**kwargs)


# ---- Q-MAP 映射结果 ---------------------------------------------------------
# BatchMapping 已在 [Phase3 Step5] 迁至 shared.planning.qmap 并在本模块顶部
# re-export（§3.2 推荐位置）；UltraDepthPlan.batch_mapping 反序列化仍直接引用
# 本模块命名空间内的 BatchMapping。


# ---- 单层（子研究）运行计划 -------------------------------------------------

@dataclass
class LayerRunPlan:
    """一个层/实体组子研究的编译结果（Step 6 分片 JSON 持久化）。"""

    substudy_id: str
    layer: str
    title: str = ""
    template_role: str = ""
    gptr_query: str = ""
    matrix: Optional[MatrixSpec] = None
    depends_on: List[str] = field(default_factory=list)
    status: str = LAYER_STATUS_PLANNED
    gptr_task_id: str = ""
    gptr_session_id: str = ""
    artifact_paths: List[str] = field(default_factory=list)
    stats: Dict[str, Any] = field(default_factory=dict)
    error_type: Optional[str] = None
    # 加法字段：执行序（1=micro…3=macro），与展示序分离（§2.2/§3.8）。
    execution_order: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> "LayerRunPlan":
        if not isinstance(data, dict):
            raise TypeError("LayerRunPlan.from_dict expects a dict")
        kwargs = _filter_known(data, cls)
        raw_matrix = kwargs.get("matrix")
        if isinstance(raw_matrix, MatrixSpec):
            pass
        elif isinstance(raw_matrix, dict):
            kwargs["matrix"] = MatrixSpec.from_dict(raw_matrix)
        else:
            kwargs["matrix"] = None
        for list_field in ("depends_on", "artifact_paths"):
            value = kwargs.get(list_field)
            kwargs[list_field] = list(value) if isinstance(value, list) else []
        if not isinstance(kwargs.get("stats"), dict):
            kwargs["stats"] = {}
        if kwargs.get("status") not in VALID_LAYER_STATUS:
            kwargs["status"] = LAYER_STATUS_PLANNED
        return cls(**kwargs)


# ---- 超深度计划信封 ---------------------------------------------------------

@dataclass
class UltraDepthPlan:
    """三层超深度计划（``artifacts/ultra_depth_plan.json``）。

    全部字段 JSON 安全；未知键在 :meth:`from_dict` 忽略（向前兼容），
    新字段一律带默认值（Phase2 schema/快照不变，§4 白名单卫生）。
    """

    schema_version: str = ULTRA_SCHEMA_VERSION
    ultra_plan_id: str = ""
    plan_id: str = ""
    task_id: str = ""
    template: str = TEMPLATE_PANO

    gate: Optional[GateDecision] = None
    matrix_defaults: Optional[MatrixSpec] = None
    layers: List[LayerRunPlan] = field(default_factory=list)
    batch_mapping: List[BatchMapping] = field(default_factory=list)

    budget: Dict[str, Any] = field(default_factory=dict)
    resume: Dict[str, Any] = field(default_factory=dict)
    created_at: str = ""
    parser_versions: Dict[str, str] = field(default_factory=dict)

    # 血缘（§3.3：无父字段时同时落 lineage dict；这里新模型显式提供）。
    parent_substudy_id: str = ""
    lineage: Dict[str, Any] = field(default_factory=dict)

    # 加法审计/统计/状态（计划 action 要求 totals 与覆盖审计可测）。
    totals: Dict[str, int] = field(default_factory=dict)
    layer_overrides_audit: List[Dict[str, Any]] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    status: str = PLAN_STATUS_PLANNED
    executable: bool = True

    def __post_init__(self) -> None:
        if not self.ultra_plan_id:
            self.ultra_plan_id = _new_ultra_plan_id()

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> "UltraDepthPlan":
        if not isinstance(data, dict):
            return cls()
        kwargs = _filter_known(data, cls)

        gate = kwargs.get("gate")
        if isinstance(gate, GateDecision):
            pass
        elif isinstance(gate, dict):
            kwargs["gate"] = GateDecision.from_dict(gate)
        else:
            kwargs["gate"] = None

        md = kwargs.get("matrix_defaults")
        if isinstance(md, MatrixSpec):
            pass
        elif isinstance(md, dict):
            kwargs["matrix_defaults"] = MatrixSpec.from_dict(md)
        else:
            kwargs["matrix_defaults"] = None

        raw_layers = kwargs.get("layers") or []
        layers: List[LayerRunPlan] = []
        if isinstance(raw_layers, list):
            for item in raw_layers:
                if isinstance(item, LayerRunPlan):
                    layers.append(item)
                elif isinstance(item, dict):
                    layers.append(LayerRunPlan.from_dict(item))
        kwargs["layers"] = layers

        raw_mappings = kwargs.get("batch_mapping") or []
        mappings: List[BatchMapping] = []
        if isinstance(raw_mappings, list):
            for item in raw_mappings:
                if isinstance(item, BatchMapping):
                    mappings.append(item)
                elif isinstance(item, dict):
                    mappings.append(BatchMapping.from_dict(item))
        kwargs["batch_mapping"] = mappings

        for dict_field in ("budget", "resume", "parser_versions", "lineage", "totals"):
            if not isinstance(kwargs.get(dict_field), dict):
                kwargs[dict_field] = {}
        for list_field in ("layer_overrides_audit", "errors"):
            value = kwargs.get(list_field)
            kwargs[list_field] = list(value) if isinstance(value, list) else []
        if not isinstance(kwargs.get("executable"), bool):
            kwargs["executable"] = True
        return cls(**kwargs)
