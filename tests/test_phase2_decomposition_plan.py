#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 2 Stage A 离线测试。

覆盖：
- DecompositionPlan/PlanBatch/PlanQuery 数据模型（ID、校验、序列化、双迭代命名）；
- 4 份真实历史计划书去重快照（tests/fixtures/plan_snapshots/historical_plans.json）
  的宽松标题解析兼容性，以及旧 engine._parse_search_batches 全兜底行为表征；
- engine.FusionResearchBot._record_decomposition_plan 旁路 artifact（测试 23/24）。

TDD 节奏：Step 2 先落本文件与夹具并跑出 RED（shared.planning 尚不存在、
_record_decomposition_plan 尚未添加）；Step 3/4 实现转绿。

全部离线：仅标准库/pytest/本地夹具/真实 TaskStateStore(tmp_path)，
不联网、不读 research_config.json/.env/*.key、不发起任何真实搜索。
"""

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(RESEARCH_DIR))

import engine  # noqa: E402  既有桌面引擎：测试 21 旧解析器表征、测试 23/24 旁路方法

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "plan_snapshots" / "historical_plans.json"


def _corpus():
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def _sample(sample_id):
    for sample in _corpus()["samples"]:
        if sample["sample_id"] == sample_id:
            return sample
    raise KeyError(sample_id)


def _planning():
    # 延迟导入：Step 2 RED 时 shared.planning 尚不存在。
    import shared.planning as planning
    return planning


# ---------------------------------------------------------------------------
# 1-7：数据模型
# ---------------------------------------------------------------------------

def test_plan_id_format_and_uniqueness():
    planning = _planning()
    plan1 = planning.DecompositionPlan()
    plan2 = planning.DecompositionPlan()
    assert plan1.plan_id.startswith("plan_")
    assert len(plan1.plan_id) == len("plan_") + 12
    assert plan1.plan_id != plan2.plan_id
    fixed = planning.parse_decomposition_plan("", plan_id="plan_fixed123")
    assert fixed.plan_id == "plan_fixed123"


def test_batch_and_query_ids_follow_plan_prefix():
    planning = _planning()
    q1 = planning.PlanQuery(text="查询词甲甲乙", ordinal=1)
    q2 = planning.PlanQuery(text="查询词乙乙丙", ordinal=2)
    b1 = planning.PlanBatch(index=1, title="宏观层", layer=planning.LAYER_MACRO, queries=[q1])
    b2 = planning.PlanBatch(index=2, title="中观层", layer=planning.LAYER_MESO, queries=[q2])
    assert q1.query_id.startswith("pq_")
    assert len(q1.query_id) == len("pq_") + 10
    assert b1.batch_id.startswith("pb_")
    assert len(b1.batch_id) == len("pb_") + 10
    assert q1.query_id != q2.query_id
    assert b1.batch_id != b2.batch_id


def test_plan_to_dict_from_dict_roundtrip_ignores_unknown():
    planning = _planning()
    plan = planning.parse_decomposition_plan(
        _sample("1ddc03d5")["plan_text"], plan_id="plan_roundtrip1"
    )
    data = plan.to_dict()
    # 前向兼容：旧/新产物里的未知键在 from_dict 时必须被过滤而非 TypeError。
    data["unknown_top_level"] = "whatever"
    data["batches"][0]["unknown_batch_key"] = 123
    data["batches"][0]["queries"][0]["unknown_query_key"] = True

    restored = planning.DecompositionPlan.from_dict(data)
    assert restored.plan_id == "plan_roundtrip1"
    assert restored.batches[0].title == plan.batches[0].title
    assert restored.to_dict()["batches"][0]["queries"][0]["text"] == \
        plan.batches[0].queries[0].text
    # ID 与全部已知字段保留 -> dataclass 结构相等。
    assert restored == plan


def test_validate_flags_missing_batches():
    planning = _planning()
    empty_plan = planning.DecompositionPlan()
    assert "no_batches" in empty_plan.validate()

    orphan = planning.PlanBatch(
        index=1, title="无法判定层级的标题", layer=planning.LAYER_UNKNOWN, queries=[]
    )
    plan = planning.DecompositionPlan(batches=[orphan], source_char_count=10)
    issues = plan.validate()
    assert "batch_without_queries" in issues
    assert "unknown_layer" in issues


def test_layer_inferred_from_titles():
    planning = _planning()
    cases = [
        ("宏观层：总量、历史序列、品类与渠道结构", planning.LAYER_MACRO),
        ("中观层：品牌份额、价格带与 SKU", planning.LAYER_MESO),
        ("微观层：产能、成本、终端动销与消费者", planning.LAYER_MICRO),
        ("交叉与参照：替代品挤压、原料成本、成熟市场对标", planning.LAYER_CROSS),
        ("实体企业与公司主体梳理", planning.LAYER_ENTITY),
        ("一些没有任何层级线索的标题文本", planning.LAYER_UNKNOWN),
    ]
    for title, expected in cases:
        assert planning.infer_layer(title) == expected, title


def test_iteration_naming_fields_distinct_and_serialized():
    planning = _planning()
    plan = planning.parse_decomposition_plan(_sample("384a4bab")["plan_text"])
    # D-NAMING=N1：local_query_rounds 可从计划书解析；gptr_iterations 本阶段恒 None。
    assert plan.local_query_rounds == 2
    assert plan.gptr_iterations is None
    data = plan.to_dict()
    assert data["local_query_rounds"] == 2
    assert "gptr_iterations" in data
    assert data["gptr_iterations"] is None

    blank = planning.DecompositionPlan()
    assert blank.local_query_rounds is None
    assert blank.gptr_iterations is None
    fields = planning.DecompositionPlan.__dataclass_fields__
    assert "local_query_rounds" in fields
    assert "gptr_iterations" in fields


def test_plan_json_is_utf8_safe():
    planning = _planning()
    plan = planning.parse_decomposition_plan(
        _sample("1ddc03d5")["plan_text"], plan_id="plan_utf8safe"
    )
    data = plan.to_dict()
    decoded = json.loads(json.dumps(data, ensure_ascii=False).encode("utf-8").decode("utf-8"))
    assert "无糖茶" in json.dumps(decoded, ensure_ascii=False)

    ascii_text = json.dumps(data, ensure_ascii=True)
    assert "无糖茶" not in ascii_text  # 非 ASCII 已被 \uXXXX 转义
    assert json.loads(ascii_text)["plan_id"] == "plan_utf8safe"


# ---------------------------------------------------------------------------
# 8-17：历史语料快照与解析兼容性
# ---------------------------------------------------------------------------

def test_corpus_fixture_has_four_unique_samples_with_hashes():
    data = _corpus()
    assert data["schema"] == "phase2_plan_corpus.v1"
    samples = data["samples"]
    assert len(samples) == 4
    ids = {s["sample_id"] for s in samples}
    assert ids == {"1ddc03d5", "7f583921", "384a4bab", "83fbb7bd"}
    for sample in samples:
        assert sample["sample_id"] == sample["source_sha1"][:8]
        assert len(sample["source_sha1"]) == 40
        assert hashlib.sha1(sample["plan_text"].encode("utf-8")).hexdigest() == \
            sample["source_sha1"]
        assert sample["char_count"] == len(sample["plan_text"])
        assert sample["plan_text"].strip()


def test_sample_1ddc03d5_parses_four_batches_with_layers():
    planning = _planning()
    plan = planning.parse_decomposition_plan(
        _sample("1ddc03d5")["plan_text"], plan_id="plan_sample1"
    )
    assert plan.parse_status == planning.STATUS_PARSED
    assert len(plan.batches) == 4
    assert [b.index for b in plan.batches] == [1, 2, 3, 4]
    layers = [b.layer for b in plan.batches]
    assert layers == [
        planning.LAYER_MACRO,
        planning.LAYER_MESO,
        planning.LAYER_MICRO,
        planning.LAYER_CROSS,
    ]
    assert plan.levels == [
        planning.LAYER_MACRO,
        planning.LAYER_MESO,
        planning.LAYER_MICRO,
        planning.LAYER_CROSS,
    ]


def test_sample_7f583921_parses_three_batches():
    planning = _planning()
    plan = planning.parse_decomposition_plan(_sample("7f583921")["plan_text"])
    assert plan.parse_status == planning.STATUS_PARSED
    assert len(plan.batches) == 3
    assert [b.index for b in plan.batches] == [1, 2, 3]
    assert [b.layer for b in plan.batches] == [
        planning.LAYER_MACRO,
        planning.LAYER_MESO,
        planning.LAYER_MICRO,
    ]
    assert all(b.queries for b in plan.batches)


def test_sample_384a4bab_parses_bold_headings_and_local_rounds():
    planning = _planning()
    plan = planning.parse_decomposition_plan(_sample("384a4bab")["plan_text"])
    assert plan.parse_status == planning.STATUS_PARSED
    assert len(plan.batches) == 3
    assert [b.index for b in plan.batches] == [1, 2, 3]
    assert plan.batches[0].title == "宏观层：规模基准、增速与品类边界"
    for batch in plan.batches:
        assert "**" not in batch.title
        assert "【" not in batch.title
        assert "批次" not in batch.title
    assert plan.local_query_rounds == 2
    assert plan.gptr_iterations is None


def test_sample_83fbb7bd_truncated_uses_fallback():
    planning = _planning()
    plan = planning.parse_decomposition_plan(_sample("83fbb7bd")["plan_text"])
    assert plan.parse_status == planning.STATUS_FALLBACK
    assert len(plan.batches) == 3
    assert [b.index for b in plan.batches] == [1, 2, 3]
    assert [b.title for b in plan.batches] == ["宏观层", "中观层", "微观层"]
    assert [b.layer for b in plan.batches] == [
        planning.LAYER_MACRO,
        planning.LAYER_MESO,
        planning.LAYER_MICRO,
    ]
    assert all(b.queries == [] for b in plan.batches)
    assert "batch_without_queries" in plan.validate()


def test_sample_1_first_batch_queries_verbatim():
    planning = _planning()
    plan = planning.parse_decomposition_plan(_sample("1ddc03d5")["plan_text"])
    first_queries = [q.text for q in plan.batches[0].queries[:3]]
    assert first_queries == [
        "2025年 中国无糖茶饮料 零售额 市场规模 增速",
        "2019-2025 无糖茶 市场规模 历史 数据 尼尔森 欧睿",
        "无糖茶 无糖纯茶 无糖调味茶 品类 占比 增速 2025",
    ]
    all_ordinals = [q.ordinal for q in plan.batches[0].queries]
    assert all_ordinals == list(range(1, len(all_ordinals) + 1))


def test_query_cap_is_eight_per_batch():
    planning = _planning()
    lines = ["【批次1】查询条数上限合成标题"]
    for i in range(1, 13):
        lines.append(f"- 第{i:02d}条足够长的合成查询词内容编号{i}")
    plan = planning.parse_decomposition_plan("\n".join(lines))
    assert len(plan.batches) == 1
    queries = plan.batches[0].queries
    assert len(queries) == 8
    assert [q.ordinal for q in queries] == [1, 2, 3, 4, 5, 6, 7, 8]


def test_query_line_forms_accepted():
    planning = _planning()
    text = "\n".join([
        "【批次1】查询行形态合成标题",
        "- 横线开头的合法查询词",
        "* 星号开头的合法查询词",
        "• 圆点开头的合法查询词",
        "1. 数字点开头的合法查询",
        "2、数字顿号开头查询词",
        "3）括号数字开头查询词",
    ])
    plan = planning.parse_decomposition_plan(text)
    assert [q.text for q in plan.batches[0].queries] == [
        "横线开头的合法查询词",
        "星号开头的合法查询词",
        "圆点开头的合法查询词",
        "数字点开头的合法查询",
        "数字顿号开头查询词",
        "括号数字开头查询词",
    ]


def test_non_query_prose_and_headings_ignored():
    planning = _planning()
    text = "\n".join([
        "【批次1】噪声收敛合成标题",
        "这是一段没有任何列表标记的普通说明文字，即使长度足够也不应当被收集为查询。",
        "**迭代说明**：每批进行2轮。",
        "**短加粗段**",
        "- 真实查询词子丑寅卯",
        "另一段无标记的普通 prose，应当被查询行正则忽略掉。",
        "* 第二个真实查询词辰巳午未",
    ])
    plan = planning.parse_decomposition_plan(text)
    assert len(plan.batches) == 1
    assert [q.text for q in plan.batches[0].queries] == [
        "真实查询词子丑寅卯",
        "第二个真实查询词辰巳午未",
    ]


def test_parse_metadata_hash_and_parser_version():
    planning = _planning()
    sample = _sample("1ddc03d5")
    plan = planning.parse_decomposition_plan(sample["plan_text"])
    assert plan.source_sha1 == sample["source_sha1"]
    assert plan.source_char_count == sample["char_count"]
    assert plan.source_sha1 == hashlib.sha1(sample["plan_text"].encode("utf-8")).hexdigest()
    assert plan.parser_name == planning.PARSER_NAME
    assert plan.parser_version == planning.PARSER_VERSION
    assert plan.schema_version == planning.PLAN_SCHEMA_VERSION


def test_empty_text_fallback_without_raise():
    planning = _planning()
    for bad_text in ("", "   \n\t", None):
        plan = planning.parse_decomposition_plan(bad_text)
        assert plan.parse_status == planning.STATUS_FALLBACK
        assert plan.batches == []
        assert "empty_plan_text" in plan.validate()


def test_max_batches_parameter_truncates():
    planning = _planning()
    text = _sample("1ddc03d5")["plan_text"]  # 宽松正则命中 4 个标题
    truncated = planning.parse_decomposition_plan(text, max_batches=2)
    assert len(truncated.batches) == 2
    assert [b.index for b in truncated.batches] == [1, 2]
    full = planning.parse_decomposition_plan(text)
    assert len(full.batches) == 4


def test_to_legacy_search_batches_shape():
    planning = _planning()
    plan = planning.parse_decomposition_plan(_sample("1ddc03d5")["plan_text"])
    legacy = planning.to_legacy_search_batches(plan)
    assert len(legacy) == 4
    for batch in legacy:
        assert set(batch.keys()) == {"queries", "max_results", "description"}
        assert batch["max_results"] == 5
        assert isinstance(batch["queries"], list)
        assert all(isinstance(query, str) for query in batch["queries"])
        assert len(batch["description"]) <= 40
    assert legacy[0]["queries"][:3] == [
        "2025年 中国无糖茶饮料 零售额 市场规模 增速",
        "2019-2025 无糖茶 市场规模 历史 数据 尼尔森 欧睿",
        "无糖茶 无糖纯茶 无糖调味茶 品类 占比 增速 2025",
    ]
    assert legacy[0]["description"] == plan.batches[0].title[:40]
    custom = planning.to_legacy_search_batches(plan, max_results=7)
    assert all(batch["max_results"] == 7 for batch in custom)


# ---------------------------------------------------------------------------
# 21-22：旧 engine 解析器表征 + 新旧覆盖对比
# ---------------------------------------------------------------------------

def _legacy_batches_for_text(text):
    bot = object.__new__(engine.FusionResearchBot)
    bot.cfg = {}
    bot.topic_keywords = ["无糖茶", "饮料"]
    # 锁定确定性：去掉业态词注入改写（该协作者本身已在全量回归覆盖）。
    bot._inject_business_terms_into_batches = lambda batches: batches
    return engine.FusionResearchBot._parse_search_batches(bot, text)


def test_legacy_engine_parser_characterization_brackets_and_fallback():
    """旧解析器兼容【批次N】标题格式；仅无批次样本走主题词兜底。"""
    samples = _corpus()["samples"]
    assert len(samples) == 4
    for sample in samples:
        batches = _legacy_batches_for_text(sample["plan_text"])
        assert all(
            set(b.keys()) == {"queries", "max_results", "description"}
            for b in batches
        ), sample["sample_id"]
        if "批次" in sample["plan_text"]:
            assert len(batches) >= 3, sample["sample_id"]
            assert all(len(b["description"]) > 3 for b in batches), sample["sample_id"]
            assert all(len(b["queries"]) >= 3 for b in batches), sample["sample_id"]
            assert all(
                not q.startswith(("宏观层：", "中观层：", "微观层：", "第一轮", "第二轮"))
                for b in batches for q in b["queries"]
            ), sample["sample_id"]
        else:
            assert len(batches) == 3, sample["sample_id"]
            assert [b["description"] for b in batches] == ["宏观层", "中观层", "微观层"], \
                sample["sample_id"]
            assert all(len(b["queries"]) == 2 for b in batches), sample["sample_id"]


def test_legacy_parser_handles_bracket_batch_format_and_cleans_queries():
    text = (
        "### 【搜索批次规划】\n\n"
        "【批次1】宏观层：总量与增速\n\n"
        "第一轮（口径）\n"
        "1. `2025 无糖茶 市场规模 增速`\n"
        "2. **无糖茶 品牌 份额 2025**\n\n"
        "【批次2】中观层：竞争格局\n"
        "- 无糖茶 头部品牌 竞争 格局\n\n"
        "### 【核心追问】\n"
        "- 这段不应成为查询词\n"
    )
    batches = _legacy_batches_for_text(text)
    assert len(batches) == 2
    assert batches[0]["description"].startswith("宏观层")
    assert batches[0]["queries"] == [
        "2025 无糖茶 市场规模 增速",
        "无糖茶 品牌 份额 2025",
    ]
    assert batches[1]["queries"] == ["无糖茶 头部品牌 竞争 格局"]


def test_new_parser_coverage_not_below_legacy_on_corpus():
    planning = _planning()
    for sample in _corpus()["samples"]:
        legacy_batches = _legacy_batches_for_text(sample["plan_text"])
        new_plan = planning.parse_decomposition_plan(sample["plan_text"])
        assert len(legacy_batches) >= 3
        assert len(new_plan.batches) >= len(legacy_batches), sample["sample_id"]


# ---------------------------------------------------------------------------
# 23-24：engine 旁路 decomposition_plan artifact（Step 4 实现）
# ---------------------------------------------------------------------------

def test_record_decomposition_plan_writes_artifact(tmp_path):
    from task_state import TaskStateStore

    text = _sample("1ddc03d5")["plan_text"]
    store = TaskStateStore(str(tmp_path / "out"), "t1")
    bot = object.__new__(engine.FusionResearchBot)
    bot.plan_text = text
    bot._state_store = store
    bot._task_id = "t1"
    bot.decomposition_plan = None

    engine.FusionResearchBot._record_decomposition_plan(bot)

    artifact = store.load_artifact("decomposition_plan")
    assert artifact is not None
    assert len(artifact["batches"]) == 4
    assert artifact.get("plan_id")
    assert artifact["schema_version"] == "decomposition_plan.v1"
    assert artifact["task_id"] == "t1"
    assert bot.decomposition_plan is not None
    assert bot.decomposition_plan.plan_id == artifact["plan_id"]


def test_record_decomposition_plan_failure_is_non_fatal(tmp_path, monkeypatch):
    import shared.planning as planning
    from task_state import TaskStateStore

    def _boom(*args, **kwargs):
        raise RuntimeError("synthetic phase2 parser failure")

    monkeypatch.setattr(planning, "parse_decomposition_plan", _boom)

    store = TaskStateStore(str(tmp_path / "out"), "t1")
    bot = object.__new__(engine.FusionResearchBot)
    bot.plan_text = _sample("1ddc03d5")["plan_text"]
    bot._state_store = store
    bot._task_id = "t1"
    bot.decomposition_plan = "pre-existing-sentinel"

    # 旁路失败必须被吞掉，不向 generate_plan 主流程抛异常。
    result = engine.FusionResearchBot._record_decomposition_plan(bot)
    assert result is None
    assert bot.decomposition_plan is None
    assert store.load_artifact("decomposition_plan") is None


# ---------------------------------------------------------------------------
# 评审修复轮（2026-12-18）
# P1-3 显式层级前缀优先 + 4 语料逐层锁定；P3-2 严格长度边界；
# P3-4 落盘失败保留内存 plan。
# ---------------------------------------------------------------------------

def test_explicit_layer_prefix_wins_over_conflicting_keywords():
    planning = _planning()
    # 显式「微观层：」前缀必须压过标题中部的 cross 关键词「对标」（P1-3 主缺陷）。
    assert planning.infer_layer(
        "微观层：消费者、价格带、产品对标与供应链"
    ) == planning.LAYER_MICRO
    # 「宏观层：」前缀压过标题中部出现的 cross 关键词「交叉」。
    assert planning.infer_layer(
        "宏观层：产业链交叉格局与总量回顾"
    ) == planning.LAYER_MACRO
    # 半角冒号与可选「层」字、以及「交叉与参照」这类交叉起头写法均须识别。
    assert planning.infer_layer("微观层:成本与对标") == planning.LAYER_MICRO
    assert planning.infer_layer("宏观:总量与交叉对照") == planning.LAYER_MACRO
    assert planning.infer_layer(
        "交叉与参照：替代品挤压、成熟市场对标"
    ) == planning.LAYER_CROSS
    # 带【批次N】/加粗残留的原始标题同样在剥离后识别开头前缀。
    assert planning.infer_layer(
        "**【批次3】微观层：消费者、价格带、产品对标与供应链**"
    ) == planning.LAYER_MICRO


def test_explicit_prefix_does_not_match_words_in_middle_and_fallback_kept():
    planning = _planning()
    # 无前缀时完整保留 cross→macro→meso→micro→entity→unknown 回退顺序：
    # 「对标」仍使无显式前缀标题判为 cross（评审要求不弱化原规则）。
    assert planning.infer_layer("产品对标与供应链") == planning.LAYER_CROSS
    # 层级词只出现在标题中部、开头不是显式前缀：走关键词回退（消费者→micro）。
    assert planning.infer_layer(
        "品类观察：微观消费者趋势与渠道动销"
    ) == planning.LAYER_MICRO
    # 原有关键词优先级用例的核心断言保持不变。
    assert planning.infer_layer(
        "交叉与参照：替代品挤压、原料成本、成熟市场对标"
    ) == planning.LAYER_CROSS
    assert planning.infer_layer("实体企业与公司主体梳理") == planning.LAYER_ENTITY
    assert planning.infer_layer("一些没有任何层级线索的标题文本") == planning.LAYER_UNKNOWN


def test_all_four_corpus_samples_layer_expectations_locked():
    """P1-3：锁定全部 4 个语料样本的逐层期望（含 384a4bab#3 纠正为 micro）。"""
    planning = _planning()
    expected_by_sample = {
        "1ddc03d5": [
            planning.LAYER_MACRO, planning.LAYER_MESO,
            planning.LAYER_MICRO, planning.LAYER_CROSS,
        ],
        "384a4bab": [
            planning.LAYER_MACRO, planning.LAYER_MESO, planning.LAYER_MICRO,
        ],
        "7f583921": [
            planning.LAYER_MACRO, planning.LAYER_MESO, planning.LAYER_MICRO,
        ],
        # 非空无标题样本：fallback 3 占位批宏/中/微同样锁定。
        "83fbb7bd": [
            planning.LAYER_MACRO, planning.LAYER_MESO, planning.LAYER_MICRO,
        ],
    }
    for sample_id, expected_layers in expected_by_sample.items():
        plan = planning.parse_decomposition_plan(_sample(sample_id)["plan_text"])
        actual = [b.layer for b in plan.batches]
        assert actual == expected_layers, sample_id
        # 显式前缀样本的人工标题与判定必须一致（384a4bab#3 为评审点名项）。
        if sample_id == "384a4bab":
            third = plan.batches[2]
            assert third.index == 3
            assert third.title.startswith("微观层")
            assert third.layer == planning.LAYER_MICRO


def test_query_length_filter_uses_strict_endpoints():
    """P3-2：代码为严格不等式 5 < len < 100；锁定端点 5/100 被排除（仅订正注释，
    不改过滤行为；若未来改端点，本测试会显式失败要求同步契约）。"""
    planning = _planning()
    text = "\n".join([
        "【批次1】严格长度边界合成标题",
        "- " + "甲" * 5,    # len == 5  -> 排除
        "- " + "甲" * 6,    # len == 6  -> 收录
        "- " + "乙" * 99,   # len == 99 -> 收录
        "- " + "乙" * 100,  # len == 100 -> 排除
    ])
    plan = planning.parse_decomposition_plan(text)
    assert len(plan.batches) == 1
    lengths = sorted(len(q.text) for q in plan.batches[0].queries)
    assert lengths == [6, 99]


def test_record_plan_save_artifact_failure_keeps_memory_plan(
        tmp_path, monkeypatch):
    """P3-4：解析+赋值+bind 与落盘拆两个 try；save_artifact 抛错只 warning，
    已解析的 self.decomposition_plan 不得被置 None。"""
    from task_state import TaskStateStore

    store = TaskStateStore(str(tmp_path / "out"), "t-save-fail")

    def _boom(*args, **kwargs):
        raise OSError("synthetic artifact disk failure")

    monkeypatch.setattr(store, "save_artifact", _boom)

    bot = object.__new__(engine.FusionResearchBot)
    bot.plan_text = _sample("1ddc03d5")["plan_text"]
    bot._state_store = store
    bot._task_id = "t-save-fail"
    bot._search_tracer = None
    bot.decomposition_plan = None

    # 落盘失败不得向调用方抛异常。
    result = engine.FusionResearchBot._record_decomposition_plan(bot)
    assert result is None
    # 内存解析结果保留（评审 P3-4 核心断言）。
    assert bot.decomposition_plan is not None
    assert len(bot.decomposition_plan.batches) == 4
    assert bot.decomposition_plan.plan_id
    # 落盘确实失败：磁盘无 artifact。
    assert store.load_artifact("decomposition_plan") is None


# ---------------------------------------------------------------------------
# Phase 3 Step 2 / R2：infer_layer 入口剥离内层 ** 加粗标记
# 计划 Step 2 action 2。注：P1-3 锚定前缀正则已能覆盖部分加粗位置，
# 已通过的变体按 Characterization 保留，不伪造 RED。
# ---------------------------------------------------------------------------

def test_phase3_r2_infer_layer_strips_inner_bold_after_batch3_marker():
    planning = _planning()
    # R2 主缺陷形态：** 位于【批次N】与层词之间，P1-3 前缀正则在批次标记后
    # 不允许 **，导致前缀失配、被中部关键词「对标」误判为 cross。
    title = "【批次3】**微观层**：消费者、产品对标与成本"
    assert planning.infer_layer(title) == planning.LAYER_MICRO


def test_phase3_r2_conflicting_macro_prefix_wins_over_micro_keywords():
    planning = _planning()
    # 冲突用例：显式宏观前缀必须压过标题中部的「微观/供应链/成本」关键词。
    title = "**宏观层**：微观供应链成本对照"
    assert planning.infer_layer(title) == planning.LAYER_MACRO


def test_phase3_r2_heading_hash_and_bare_bold_variants():
    planning = _planning()
    # ### 标题号 + 加粗层标记；以及裸 **微观** 标记变体。
    assert planning.infer_layer("### **中观层**：产业链") == planning.LAYER_MESO
    assert planning.infer_layer("**微观**") == planning.LAYER_MICRO
    assert planning.infer_layer("**宏观**：总量规模回顾") == planning.LAYER_MACRO


def test_phase3_r2_direct_call_matches_parser_path():
    """直接调用 infer_layer（不经 parser）与 parser 先剥 ** 的路径结果一致。"""
    planning = _planning()
    raw = "【批次3】**微观层**：消费者、产品对标与成本"
    # parser 路径：HEADING_RE 命中后对 group(2) 执行 replace("**","") 再 infer。
    parsed = planning.parse_decomposition_plan(raw)
    assert parsed.parse_status == "heading_parsed"
    assert len(parsed.batches) == 1
    parser_layer = parsed.batches[0].layer
    # 直接调用路径在 R2 修复后入口统一剥离 **，应与 parser 路径同一结论。
    direct_layer = planning.infer_layer(raw)
    assert direct_layer == parser_layer == planning.LAYER_MICRO


def test_phase3_r2_plain_titles_unchanged_by_star_strip():
    planning = _planning()
    # 无 ** 输入的结果必须与 P1-3 既有行为完全一致（入口 replace 不改变普通文本）。
    cases = [
        ("微观层：消费者、价格带、产品对标与供应链", planning.LAYER_MICRO),
        ("宏观层：产业链交叉格局", planning.LAYER_MACRO),
        ("微观层:成本与对标", planning.LAYER_MICRO),
        ("产品对标与供应链", planning.LAYER_CROSS),
        ("实体企业与公司主体梳理", planning.LAYER_ENTITY),
        ("一些没有任何层级线索的标题文本", planning.LAYER_UNKNOWN),
        ("", planning.LAYER_UNKNOWN),
    ]
    for title, expected in cases:
        assert planning.infer_layer(title) == expected, title


# ---------------------------------------------------------------------------
# Phase 3 Step 5：to_legacy_search_batches(with_batch_id=...) 加法扩展
# 默认 False 时 Phase2 三键结构/内容零 diff；True 时仅加法 batch_id/layer。
# ---------------------------------------------------------------------------

def test_phase3_step5_with_batch_id_default_false_keeps_phase2_keys_exact():
    planning = _planning()
    plan = planning.parse_decomposition_plan(_sample("1ddc03d5")["plan_text"])
    default_view = planning.to_legacy_search_batches(plan)
    explicit_false = planning.to_legacy_search_batches(plan, with_batch_id=False)
    # 缺省与显式 False 完全同构（Phase2 快照零非预期 diff）。
    assert default_view == explicit_false
    assert len(default_view) == 4
    for batch in default_view:
        assert set(batch.keys()) == {"queries", "max_results", "description"}
        assert "batch_id" not in batch
        assert "layer" not in batch


def test_phase3_step5_with_batch_id_true_adds_pb_and_layer_in_order():
    planning = _planning()
    plan = planning.parse_decomposition_plan(_sample("1ddc03d5")["plan_text"])
    plain = planning.to_legacy_search_batches(plan)
    identified = planning.to_legacy_search_batches(plan, with_batch_id=True)
    assert len(identified) == len(plan.batches) == 4
    for i, batch in enumerate(plan.batches):
        assert identified[i]["batch_id"] == batch.batch_id
        assert identified[i]["layer"] == batch.layer
        # 既有三键的 queries/顺序/数量/max_results/description 完全不变。
        assert identified[i]["queries"] == plain[i]["queries"]
        assert identified[i]["max_results"] == plain[i]["max_results"]
        assert identified[i]["description"] == plain[i]["description"]
        assert set(identified[i].keys()) == {
            "queries", "max_results", "description", "batch_id", "layer"}


def test_phase3_step5_with_batch_id_true_json_roundtrip_unique_ids():
    planning = _planning()
    plan = planning.parse_decomposition_plan(_sample("1ddc03d5")["plan_text"])
    identified = planning.to_legacy_search_batches(plan, with_batch_id=True)
    restored = json.loads(json.dumps(identified, ensure_ascii=False))
    ids = [batch["batch_id"] for batch in restored]
    assert len(ids) == len(set(ids)) == 4
    assert all(batch["layer"] in {"macro", "meso", "micro", "cross"}
               for batch in restored)
