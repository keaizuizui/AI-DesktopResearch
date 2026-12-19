#!/usr/bin/env python3
"""Phase 6 翻译层离线契约测试（不联网、不调用真实 LLM）。"""
from types import SimpleNamespace

from shared.orchestration.planner import build_layer_brief, compile_ultra_plan
from shared.planning.brief_translator import (
    GPTR_BRIEF_PREFIX,
    ResearchUnit,
    build_research_unit_from_layer,
    build_translation_prompt,
    sanitize_fallback_brief,
    translate_research_unit,
    validate_brief,
)

COMPLIANT_BRIEF = """研究目标：了解无糖茶市场规模与竞争格局。
必须回答的问题：
1. 2025 年无糖茶市场规模是多少？
2. 头部品牌份额如何？
3. 主要渠道结构是什么？
必须找到的数据点：
- 2024-2025 年市场规模（亿元）
- 主要品牌市占率（%）
重点对象与范围：
- 中国大陆无糖茶市场，2024-2025 年
排除项：
- 不重复已有报告内容
建议信源：
- 行业协会、上市公司财报、第三方研究机构"""


class FakeLLM:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []

    def __call__(self, messages):
        self.calls.append(messages)
        if not self.outputs:
            raise AssertionError("FakeLLM 没有更多输出")
        item = self.outputs.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_translate_research_unit_happy_path():
    llm = FakeLLM([COMPLIANT_BRIEF])
    unit = ResearchUnit(task_text="无糖茶行业研究", unit_kind="layer")
    result = translate_research_unit(unit, llm)
    assert result.ok is True
    assert result.fallback is False
    assert result.attempts == 1
    assert result.text.startswith(GPTR_BRIEF_PREFIX)
    assert "研究目标" in result.text
    assert validate_brief(result.text) == []
    assert len(llm.calls) == 1


def test_translate_retries_when_forbidden_terms_present():
    bad = COMPLIANT_BRIEF + "\nbatch_id=pb_1 macro 层级=宏观"
    llm = FakeLLM([bad, COMPLIANT_BRIEF])
    unit = ResearchUnit(task_text="无糖茶行业研究")
    result = translate_research_unit(unit, llm)
    assert result.ok is True
    assert result.fallback is False
    assert result.attempts == 2
    assert "batch_id" not in result.text
    assert "macro" not in result.text.lower()
    assert len(llm.calls) == 2


def test_translate_retry_includes_feedback_when_too_long():
    long_brief = COMPLIANT_BRIEF + "\n" + "补充说明" * 300
    llm = FakeLLM([long_brief, COMPLIANT_BRIEF])
    unit = ResearchUnit(task_text="无糖茶行业研究", max_chars=900)
    result = translate_research_unit(unit, llm)
    assert result.ok is True
    assert result.attempts == 2
    assert len(llm.calls) == 2
    feedback = llm.calls[1][-1]["content"]
    assert "too_long" in feedback
    assert "900" in feedback


def test_translate_falls_back_after_repeated_failures():
    bad = "【超深度子研究简报】层级=宏观（macro）；模板角色=pano.macro\n" + COMPLIANT_BRIEF + " batch_id=pb_1"
    llm = FakeLLM([bad, bad])
    unit = ResearchUnit(
        task_text="无糖茶行业研究",
        max_chars=300,
        plan_text=(
            "【超深度子研究简报】层级=宏观（macro）；模板角色=pano.macro\n"
            "本简报由 Phase 3 planner 确定性合成，可用于 resume 比对。\n"
            "一、子研究定位：分析市场规模与竞争格局\n"
            "批次 1/3：pb_1｜宏观层：行业规模（批层级：macro）\n"
            "1. 2025 年无糖茶市场规模\n"
            "四、关联纪律：跨产物 join 必须使用 batch_id（pb_）"
        ),
    )
    result = translate_research_unit(unit, llm)
    assert result.ok is False
    assert result.fallback is True
    assert result.attempts == 2
    assert result.text.startswith(GPTR_BRIEF_PREFIX)
    assert len(result.text) <= 300
    for term in ("【超深度子研究简报】", "模板角色", "batch_id", "join", "macro", "宏观"):
        assert term not in result.text


def test_translate_falls_back_on_llm_exception():
    llm = FakeLLM([RuntimeError("boom"), RuntimeError("boom2")])
    unit = ResearchUnit(task_text="无糖茶行业研究", plan_text="行业规模与竞争格局")
    result = translate_research_unit(unit, llm)
    assert result.ok is False
    assert result.fallback is True
    assert result.text.startswith(GPTR_BRIEF_PREFIX)
    assert "llm_error" in " ".join(result.reasons)


def test_entity_prompt_lists_every_company_and_asks_per_company_questions():
    unit = ResearchUnit(
        task_text="无糖茶企业研究",
        unit_kind="entity",
        entities=["甲企业", "乙企业"],
    )
    messages = build_translation_prompt(unit)
    text = "\n".join(m["content"] for m in messages)
    assert "甲企业" in text
    assert "乙企业" in text
    assert "每家企业" in text
    assert "具体问题" in text


def test_validate_brief_rejects_empty_long_and_forbidden():
    assert "empty_brief" in validate_brief("")
    long_text = GPTR_BRIEF_PREFIX + "\n" + "数据" * 600
    assert "too_long" in validate_brief(long_text, max_chars=900)
    bad = GPTR_BRIEF_PREFIX + "\n研究目标：宏观 与 batch_id=1"
    issues = validate_brief(bad)
    assert any(issue.startswith("forbidden:") for issue in issues)


def test_sanitize_fallback_brief_removes_template_lines_and_truncates():
    raw = (
        "【超深度子研究简报】层级=宏观（macro）；模板角色=pano.macro\n"
        "本简报由 Phase 3 planner 确定性合成，可用于 resume 比对。\n"
        "一、子研究定位：市场规模与竞争格局\n"
        "批次 1/3：pb_1｜宏观层：行业规模（批层级：macro）\n"
        "1. 2025 年无糖茶市场规模\n"
        "四、关联纪律：跨产物 join 必须使用 batch_id（pb_）"
    )
    out = sanitize_fallback_brief(raw, max_chars=200)
    assert out.startswith(GPTR_BRIEF_PREFIX)
    assert len(out) <= 200
    for term in ("模板角色", "batch_id", "join", "resume", "macro", "【超深度子研究简报】"):
        assert term not in out


def test_validate_allows_normal_research_terms_and_rejects_batch_matrix():
    good = (
        GPTR_BRIEF_PREFIX + "\n研究目标：分析宏观经济与 microLED 产业链。\n"
        "必须回答的问题：\n1. 政策与需求如何变化？\n"
        "必须找到的数据点：\n- 2025 年市场规模（亿元）\n"
        "重点对象与范围：\n- 中国大陆，2024-2025 年\n"
        "排除项：\n- 不重复已有内容\n"
        "建议信源：\n- 行业协会、上市公司财报"
    )
    assert validate_brief(good) == []

    bad = good + "\n二、完整复制的批次×查询矩阵（B=3）"
    issues = validate_brief(bad)
    assert any("批次×查询矩阵" in issue or "查询矩阵" in issue for issue in issues)

    for bypass in ("macro层", "micro视角", "join纪律", "resume比对", "层级：宏观"):
        assert validate_brief(good + "\n" + bypass), bypass

    missing = validate_brief(GPTR_BRIEF_PREFIX + "\n研究目标：只有目标")
    assert any(issue.startswith("missing_section:") for issue in missing)


def test_validate_brief_requires_all_six_sections():
    assert validate_brief(GPTR_BRIEF_PREFIX + "\n" + COMPLIANT_BRIEF) == []
    without_exclusions = COMPLIANT_BRIEF.replace("排除项：", "其他说明：")
    issues = validate_brief(GPTR_BRIEF_PREFIX + "\n" + without_exclusions)
    assert "missing_section:排除项" in issues


def test_validate_brief_limit_counts_body_and_caps_server_query():
    pad = "补" * (1492 - len(COMPLIANT_BRIEF))
    body_1492 = COMPLIANT_BRIEF + pad
    assert len(body_1492) == 1492
    candidate = GPTR_BRIEF_PREFIX + "\n" + body_1492
    assert len(candidate) == 1500
    assert validate_brief(candidate, max_chars=1500) == []
    assert "too_long" in validate_brief(candidate + "多", max_chars=1500)
    assert "too_long" in validate_brief(candidate + "多", max_chars=2000)


def test_default_prompt_soft_target_is_1000():
    prompt = build_translation_prompt(ResearchUnit(task_text="无糖茶行业研究"))
    system = prompt[0]["content"]
    assert "不超过 1000 字" in system
    assert "硬上限" not in system


def test_fallback_subject_with_forbidden_terms_uses_neutral_topic():
    out = sanitize_fallback_brief("", max_chars=300, topic="微观层：无糖茶渠道")
    assert "微观层" not in out
    assert "研究主题" in out


def test_entity_fallback_keeps_company_names():
    llm = FakeLLM([RuntimeError("boom"), RuntimeError("boom2")])
    unit = ResearchUnit(
        task_text="无糖茶企业研究",
        unit_kind="entity",
        entities=["甲企业", "乙企业"],
        plan_text="【超深度子研究简报】层级=实体\n批次 1/1：pb_1",
    )
    result = translate_research_unit(unit, llm)
    assert result.fallback is True
    assert "甲企业" in result.text and "乙企业" in result.text
    assert "无糖茶企业研究" in result.text
    assert "研究目标" in result.text
    assert validate_brief(result.text) == []


def test_fallback_sanitizes_real_planner_brief_without_internal_terms():
    brief = build_layer_brief(
        "micro",
        [{
            "batch_id": "pb_1",
            "index": 1,
            "title": "微观层：渠道",
            "layer": "micro",
            "queries": ["无糖茶 渠道"],
        }],
        template_role="pano.micro",
    )
    out = sanitize_fallback_brief(brief, max_chars=900, topic="无糖茶渠道研究")
    assert out.startswith(GPTR_BRIEF_PREFIX)
    for term in (
            "批次×查询矩阵", "批次矩阵", "查询矩阵", "模板角色",
            "batch_id", "macro", "微观层", "关联纪律", "join", "resume"):
        assert term not in out
    assert "无糖茶 渠道" in out


def test_fallback_keeps_topic_when_template_lines_are_all_removed():
    brief = build_layer_brief(
        "micro",
        [{
            "batch_id": "pb_1",
            "index": 1,
            "title": "微观层：渠道",
            "layer": "micro",
            "queries": [],
        }],
        template_role="pano.micro",
    )
    out = sanitize_fallback_brief(brief, max_chars=300, topic="无糖茶渠道研究")
    assert "无糖茶渠道研究" in out
    assert "研究目标" in out


def test_entity_translation_requires_every_company_name():
    first = COMPLIANT_BRIEF
    second = COMPLIANT_BRIEF + "\n重点企业：甲企业、乙企业\n甲企业：渠道问题；乙企业：渠道问题。"
    llm = FakeLLM([first, second])
    unit = ResearchUnit(
        task_text="无糖茶企业研究",
        unit_kind="entity",
        entities=["甲企业", "乙企业"],
    )
    result = translate_research_unit(unit, llm)
    assert result.ok is True
    assert result.attempts == 2
    assert "甲企业" in result.text and "乙企业" in result.text


def test_ent_breadth_plan_exposes_members_to_translator():
    plan = compile_ultra_plan(
        None,
        ultra_plan_id="ud_enttest",
        template="ent_breadth",
        entities=["甲企业", "乙企业"],
        industry="无糖茶",
    )
    assert plan.layers
    layer = plan.layers[0]
    assert set(layer.stats.get("members") or []) == {"甲企业", "乙企业"}
    unit = build_research_unit_from_layer(layer, task_text="无糖茶企业研究")
    assert set(unit.entities) == {"甲企业", "乙企业"}


def test_build_research_unit_from_layer_extracts_queries_and_members():
    layer_run = SimpleNamespace(
        title="实体广度·企业组1(2家)",
        layer="entity",
        template_role="ent.group.1",
        gptr_query="【超深度子研究简报】层级=实体",
        matrix=SimpleNamespace(batches=[{
            "title": "企业组1(2家)",
            "queries": ["甲企业 无糖茶", "乙企业 无糖茶"],
        }]),
        stats={"members": ["甲企业", "乙企业"]},
    )
    unit = build_research_unit_from_layer(layer_run, task_text="无糖茶企业研究")
    assert unit.unit_kind == "entity"
    assert unit.entities == ["甲企业", "乙企业"]
    assert unit.queries == ["甲企业 无糖茶", "乙企业 无糖茶"]
    assert unit.plan_text == "【超深度子研究简报】层级=实体"
