# -*- coding: utf-8 -*-
"""写作层引用治理测试：prompt 硬规则、细粒度补引、同章继承与资源提示去贡献。"""
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "调研工具"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from config import AGENT_PROMPTS, SearchResult  # noqa: E402
import engine as desktop_engine  # noqa: E402
from engine import FusionResearchBot  # noqa: E402


def _bare_bot(**attrs):
    bot = object.__new__(FusionResearchBot)
    bot.cfg = {}
    for key, value in attrs.items():
        setattr(bot, key, value)
    return bot


def test_writer_prompt_requires_per_clause_and_cell_citations():
    writer = AGENT_PROMPTS["writer"]
    assert "禁止只在整句/整行末尾标一个引用" in writer
    assert "表格单元格" in writer
    assert "据[n]测算" in writer
    assert "定性表述" in writer


def test_backfill_fine_clauses_inherits_and_skips_estimates():
    m1 = SearchResult(title="蓝皮书", url="https://a", content="全固态电池成本约2.8元/Wh，液态电池约1.1元/Wh。")
    m2 = SearchResult(title="成本资料", url="https://b", content="Li₆PS₅Cl量产成本降至300元/kg，较2020年下降40%。")
    bot = _bare_bot(all_materials=[m1, m2], _chapter_ref_material_limit=2)
    tm = [
        {"meta": {"material_id": m1.material_id, "title": m1.title, "content": m1.content}},
        {"meta": {"material_id": m2.material_id, "title": m2.title, "content": m2.content}},
    ]
    text = (
        "### 成本结构\n\n"
        "全固态电池成本约2.8元/Wh，液态电池约1.1元/Wh[1]。\n"
        "同时，300元/kg的电解质成本与液态电解液相比仍处高位。\n"
        "按上述数据计算，全固态电池单位成本约为液态电池的2.5倍，绝对差值为1.7元/Wh。\n"
        "行业平均良率约85%。\n"
    )
    out = bot._backfill_chapter_citations(text, tm)
    # 同句唯一引用组：前一并列分句继承同一引用
    assert "全固态电池成本约2.8元/Wh[1]，" in out
    assert "液态电池约1.1元/Wh[1]。" in out
    # 复述同章已引用数字：同章继承（此处素材唯一匹配 [2]）
    assert "300元/kg的电解质成本与液态电解液相比仍处高位[2]。" in out
    # 推算/假设句与无来源通用比例不补引，避免伪造来源
    assert "2.5倍" in out and "2.5倍[" not in out
    assert "1.7元/Wh[" not in out
    assert "行业平均良率约85%。" in out


def test_backfill_list_items_and_table_cells_inherit_same_chapter_ref():
    m = SearchResult(
        title="赣锋资料", url="https://c",
        content="电池级硫化锂量产线纯度达99.9%，Li₆PS₅Cl量产成本降至300元/kg，较2020年下降40%。")
    bot = _bare_bot(all_materials=[m], _chapter_ref_material_limit=1)
    tm = [{"meta": {"material_id": m.material_id, "title": m.title, "content": m.content}}]
    text = (
        "### 赣锋布局\n\n"
        "赣锋锂业建成电池级硫化锂量产线，纯度达99.9%，量产成本降至300元/kg（较2020年下降40%）[1]。\n"
        "【赣锋锂业】- 建成电池级硫化锂量产线，纯度达99.9%，Li₆PS₅Cl量产成本降至300元/kg（较2020年下降40%） - 从上游原料切入。\n"
        "| 指标 | 300元/kg（较2020年下降40%） | 来源 |\n"
    )
    out = bot._backfill_chapter_citations(text, tm)
    list_line = [ln for ln in out.splitlines() if ln.startswith("【赣锋锂业】")][0]
    assert "纯度达99.9%[1]" in list_line
    assert "300元/kg（较2020年下降40%）[1]" in list_line
    assert "| 指标 | 300元/kg（较2020年下降40%）[1] | 来源 |" in out


def test_resource_hint_drops_contribution_text(tmp_path):
    report = """# 文献推荐报告

### 4.1 第一顺位：华泰证券《无糖茶深度报告》

**来源**：[https://example.com/a#1](https://example.com/a#1)
**来源类型与可信度**：券商深度研报（华泰证券）

（1）**对Q1的直接贡献**：该报告提出渠道进阶框架与份额集中度动能，渗透率逐年预测。

**推荐等级**：★★★★★（必读）
"""
    bot = _bare_bot(
        cfg={"output_dir": str(tmp_path)}, all_materials=[], memory=None,
        _save_materials=lambda: None)
    bot._adopt_gptr_resource_report(report)
    hint = bot._build_chapter_resource_hint({"title": "无糖茶市场规模", "points": ["竞争格局"]})
    assert "本章推荐信源" in hint
    assert "华泰证券" in hint
    assert "渠道进阶框架" not in hint
    assert "份额集中度" not in hint


def test_attribution_prefix_citation_binds_following_figures():
    from shared.claim_ledger import ClaimLedger, extract_claims_from_llm
    m = SearchResult(
        title="成本测算", url="https://x",
        content="全固态电池电芯成本1.6至2.2元/Wh；70kWh电池包换用全固态电池多花8万元以上。")
    claims = extract_claims_from_llm(
        "据[1]测算，一辆搭载70kWh电池包的家用电动车，如果换成全固态电池，"
        "仅电池部分的成本就要多花8万元以上。",
        writer="test.attribution", ledger=ClaimLedger(), materials=[m], max_claims=20)
    claim = next(c for c in claims if c.value == "8万元")
    assert claim.status.value == "supported"
    assert claim.meta["citation_indices"] == [1]


def test_backfill_inherits_previous_chapter_unique_number():
    m1 = SearchResult(
        title="蓝皮书", url="https://a",
        content="全固态电池成本约2.8元/Wh，液态电池约1.1元/Wh。")
    m2 = SearchResult(title="良率", url="https://b", content="行业平均良率约85%。")
    bot = _bare_bot(
        all_materials=[m1, m2], _chapter_ref_material_limit=2, _cited_value_refs={})
    bot._merge_chapter_citation_refs("全固态电池成本约2.8元/Wh，液态电池约1.1元/Wh[1]。")
    tm = [{"meta": {"material_id": m2.material_id, "title": m2.title, "content": m2.content}}]
    out = bot._backfill_chapter_citations(
        "从材料价格下降到电芯单价从2.8元/Wh，向1.1元/Wh靠拢。", tm)
    assert "2.8元/Wh[1]，" in out
    assert "向1.1元/Wh靠拢[1]。" in out


def test_resource_link_block_strips_number_prefix_and_extracts_reliability():
    text = """# 报告
### 批次1（pb_abc）宏观层
**1. 三个皮匠报告《固态电池行业》专题页**
[url website](https://www.sgpjbg.com/searchtag/27235274.html#1)

这是核心一手汇编源，覆盖装车量等数据。**可靠性**：中等偏上。预测性数据需标注。

**2. 共研网《2026年中国固态电池市场》**
[url website](https://gonyn.com/news/1964096.html#1)

提供产能口径辨析。**可靠性**：高。行业正规期刊。
"""
    payload = desktop_engine._parse_gptr_resource_sources(text)
    sources = payload["sources"]
    assert len(sources) == 2
    assert sources[0]["title"] == "三个皮匠报告《固态电池行业》专题页"
    assert sources[0]["reliability"] == "中高"
    assert sources[0]["reliability_score"] == 2.5
    assert desktop_engine._gptr_resource_badge(sources[0]) == "中高"
    assert sources[1]["title"] == "共研网《2026年中国固态电池市场》"
    assert sources[1]["reliability"] == "高"


def test_thousands_separator_not_truncated_and_backfilled():
    from shared.claim_ledger import ClaimLedger, extract_claims_from_llm
    m = SearchResult(
        title="专利分析", url="https://p",
        content="中国全固态电池新公开专利占全球44%，固态锂电池专利申请量3,341件，日本3,225件。")
    bot = _bare_bot(all_materials=[m], _chapter_ref_material_limit=1, _cited_value_refs={})
    tm = [{"meta": {"material_id": m.material_id, "title": m.title, "content": m.content}}]
    text = "中国新公开专利占全球44%，固态锂电池专利申请量达3,341件，日本为3,225件[1]。\n"
    out = bot._backfill_chapter_citations(text, tm)
    assert "44%[1]，" in out
    assert "3,341件[1]，" in out
    assert "3,225件[1]。" in out
    claims = extract_claims_from_llm(
        text=out, writer="test.thousand", ledger=ClaimLedger(),
        materials=[m], max_claims=20)
    values = [c.value for c in claims]
    assert "3341件" in values and "3225件" in values
    assert "341件" not in values and "225件" not in values
    for claim in claims:
        assert claim.status.value == "supported", claim.value
        assert not claim.meta.get("number_miss"), claim.value


def test_table_row_and_shared_sentence_citation_binding():
    from shared.claim_ledger import ClaimLedger, extract_claims_from_llm
    m = SearchResult(
        title="专利", url="https://p",
        content="中国固态锂电池专利申请量3,341件；高价值专利1,471件；优先权人申请480件；日本3,225件；美国3,860件，韩国2,185件。")
    text = (
        "| 中国 | 固态锂电池专利申请量3,341件；高价值专利1,471件；优先权人申请480件[1] | [1] |\n"
        "中国专利申请量达3,341件，日本（3,225件）同处前列[1]。\n"
        "美国（3,860件）和韩国（2,185件）紧随其后[1]。\n"
    )
    claims = extract_claims_from_llm(
        text=text, writer="test.table", ledger=ClaimLedger(), materials=[m], max_claims=30)
    values = {c.value for c in claims}
    assert "341件" not in values and "471件" not in values
    for val in ("3341件", "1471件", "480件", "3225件", "3860件", "2185件"):
        claim = next(c for c in claims if c.value == val)
        assert claim.status.value == "supported", (val, claim.status, claim.meta.get("citation_indices"))
        assert claim.meta["citation_indices"] == [1]


def test_writer_chapter_prompt_contains_citation_governance_rules():
    material = SearchResult(
        title="华泰证券《无糖茶》", url="https://example.com/a",
        content="无糖茶市场规模368.47亿元，东方树叶份额75%。", llm_score=6.0)
    captured = []

    def fake_agent_call(role, messages, **kwargs):
        captured.append(
            (kwargs.get("system") or "") + "\n" + messages[-1]["content"])
        return "### 市场规模\n\n" + "无糖茶市场规模持续扩大。" * 40

    bot = _bare_bot(
        cfg={
            "output_dir": ".",
            "max_pages": 3,
            "enable_expand_gap_fill": False,
            "enable_self_check_writing": False,
            "enable_ai_knowledge_fallback": False,
            "layered_semantic_supplement": False,
            "gptr_skeleton_enabled": False,
            "chapter_min_length_ratio": 0.1,
            "chapter_max_length_ratio": 5.0,
        },
        outline={"title": "报告", "chapters": [{
            "title": "市场规模", "pages": 1, "thesis": "",
            "cases": 0, "tables": 0, "points": ["无糖茶市场规模"],
            "material_idxs": [material.material_id],
        }]},
        all_materials=[material],
        chapters_md=[],
        _cluster_reports=[],
        state=SimpleNamespace(search_budget=0, has_budget=lambda: False),
        _state_store=None,
        llm=None,
        _persist_chapter=lambda idx, text: None,
        _save_materials=lambda: None,
        _save_gap_ledger=lambda: None,
        _record_gap_need=lambda *a, **k: None,
        _mark_gap_need=lambda *a, **k: None,
        global_context=SimpleNamespace(update_from_chapter=lambda *a, **k: None),
        _factcheck_chapter=lambda draft, title, idx: draft,
        critic_and_rewrite=lambda draft, title: draft,
        _agent_call=fake_agent_call,
    )
    bot.memory = SimpleNamespace(
        get_by_ids=lambda refs: [{"meta": material.to_dict(), "text": "", "score": 1.0}])
    bot.write_chapters("")
    assert captured
    prompt = captured[0]
    assert "每个含数字的分句" in prompt
    assert "禁止只在整句/整行末尾标一个引用" in prompt
    assert "列表项（-）" in prompt
    assert "据[n]测算" in prompt
    assert "【本章推荐信源】仅作选材与可信度参考" in prompt


def test_rebind_fixes_mischosen_citation_by_unique_number_and_attribution():
    from shared.claim_ledger import ClaimLedger, extract_claims_from_llm
    wrong = SearchResult(title="东方树叶绿茶商品页", url="https://w", content="东方树叶绿茶 0糖0脂0卡。")
    correct = SearchResult(
        title="饮料夏日旺销季收官", url="https://c",
        content=(
            "数据来源：中金《食品饮料行业终端渠道月度洞察》。"
            "大盘全线承压的环境下，只有无糖即饮茶稳住了约10%的正向增长。"
            "2024年旺季，无糖即饮茶在即饮茶整体销售额占比28.2%，有糖茶占59.3%。"
            "到2026年同期，无糖份额抬到38.4%，有糖茶下滑至51.5%。"))
    decoy = SearchResult(
        title="其他行业增速", url="https://d",
        content="某细分行业今年增长约10%，无糖被误写成其他比例。")
    bot = _bare_bot(
        all_materials=[wrong, correct, decoy], _chapter_ref_material_limit=3)
    tm = [{"meta": {"material_id": m.material_id, "title": m.title, "content": m.content}}
          for m in (wrong, correct, decoy)]
    text = (
        "据中金《食品饮料行业终端渠道月度洞察》，只有无糖即饮茶稳住了约10%的正向增长[1]。"
        "2024年旺季，无糖即饮茶在即饮茶整体销售额占比28.2%，有糖茶占59.3%[1]。"
        "到2026年同期，无糖份额抬到38.4%，有糖茶下滑至51.5%[1]。\n"
        "| 2026年Q3即饮茶品类无糖占比 | 41.3%[1] | [1] |\n"
    )
    fixed = bot._rebind_chapter_citations(text, tm)
    fixed = bot._backfill_chapter_citations(fixed, tm)
    assert "约10%的正向增长[2]" in fixed
    assert "占比28.2%[2]" in fixed
    assert "有糖茶占59.3%[2]" in fixed
    assert "抬到38.4%[2]" in fixed
    assert "下滑至51.5%[2]" in fixed
    # 表格行 41.3% 不在候选素材中，不得乱绑
    assert "41.3%[1]" in fixed
    claims = extract_claims_from_llm(
        text=fixed, writer="test.rebind", ledger=ClaimLedger(),
        materials=[wrong, correct, decoy], max_claims=30)
    for value in ("10%", "28.2%", "59.3%", "38.4%", "51.5%"):
        claim = next(c for c in claims if c.value == value)
        assert claim.status.value == "supported", (value, claim.meta)


def test_rebind_keeps_derived_and_ambiguous_numbers_flagged():
    wrong = SearchResult(title="价格页", url="https://w", content="售价500ml*15瓶/89元。")
    decoy1 = SearchResult(title="行业观察", url="https://d1", content="行业整体增长约10%。")
    decoy2 = SearchResult(title="另一观察", url="https://d2", content="某赛道约10%的正增长。")
    bot = _bare_bot(
        all_materials=[wrong, decoy1, decoy2], _chapter_ref_material_limit=3)
    tm = [{"meta": {"material_id": m.material_id, "title": m.title, "content": m.content}}
          for m in (wrong, decoy1, decoy2)]
    text = (
        "桃香乌龙500ml*15瓶/89元，折合约5.9元/瓶[1]。\n"
        "行业整体仍保持约10%的增长[1]。\n"
    )
    fixed = bot._rebind_chapter_citations(text, tm)
    # 推算值（5.9元）与多候选冲突（10%）都不改绑，继续交给质量门禁暴露
    assert "折合约5.9元/瓶[1]" in fixed
    assert "约10%的增长[1]" in fixed


def test_backfill_prefers_exact_match_over_fuzzy_tolerance_ambiguity():
    from shared.claim_ledger import ClaimLedger, extract_claims_from_llm
    m1 = SearchResult(
        title="旺季观察", url="https://a",
        content="据马上赢全量门店模型，2026年1-8月乌龙茶种新品的平均数值铺市率约为0.5%，三得利新品则达到1%以上。")
    m2 = SearchResult(
        title="干扰素材", url="https://b",
        content="2026年1-8月行业增速约1%，部分品类下滑0%。")
    bot = _bare_bot(all_materials=[m1, m2], _chapter_ref_material_limit=2,
                    _cited_value_refs={})
    tm = [{"meta": {"material_id": m.material_id, "title": m.title, "content": m.content}}
          for m in (m1, m2)]
    text = "据马上赢全量门店模型，2026年1-8月乌龙茶种新品的平均数值铺市率约为0.5%，三得利新品则达到1%以上。\n"
    out = bot._backfill_chapter_citations(text, tm)
    assert "约为0.5%[1]" in out
    claims = extract_claims_from_llm(
        text=out, writer="test.exact", ledger=ClaimLedger(),
        materials=[m1, m2], max_claims=20)
    claim = next(c for c in claims if c.value == "0.5%")
    assert claim.status.value == "supported"
    assert claim.meta["number_miss"] is False


def test_prompt_forbids_in_body_arithmetic_and_conversion():
    writer = AGENT_PROMPTS["writer"]
    assert "严禁在正文和表格中自行做算术" in writer
    assert "只能引用素材原文出现的字面数值" in writer
    engine_src = (ROOT / "调研工具" / "engine.py").read_text(encoding="utf-8")
    assert "严禁在正文和表格中自行做算术" in engine_src


def test_rebind_uses_joint_constraint_across_semicolons():
    wrong = SearchResult(title="东方树叶绿茶商品页", url="https://w", content="东方树叶绿茶 0糖0脂0卡。")
    correct = SearchResult(
        title="中金研报", url="https://c",
        content=("2024年旺季，无糖即饮茶在即饮茶整体销售额占比28.2%，有糖茶占59.3%；"
                 "到2026年同期，无糖份额抬到38.4%，有糖茶下滑至51.5%。"))
    decoy = SearchResult(title="其他报告", url="https://d", content="某品类占比28.2%，头部集中。")
    bot = _bare_bot(
        all_materials=[wrong, correct, decoy], _chapter_ref_material_limit=3)
    tm = [{"meta": {"material_id": m.material_id, "title": m.title, "content": m.content}}
          for m in (wrong, correct, decoy)]
    text = (
        "2024年旺季，无糖即饮茶在即饮茶整体销售额占比28.2%，有糖茶占59.3%[1]；"
        "到2026年同期，无糖份额抬到38.4%，有糖茶下滑至51.5%[1]。\n"
    )
    fixed = bot._rebind_chapter_citations(text, tm)
    # 分号两侧同属一句且同一引用编号，联合约束唯一命中 [2]
    assert "有糖茶占59.3%[2]" in fixed
    assert "有糖茶下滑至51.5%[2]" in fixed


def test_rebind_expands_candidates_beyond_chapter_tm():
    wrong = SearchResult(title="商品页", url="https://w", content="东方树叶绿茶 0糖0脂0卡。")
    correct = SearchResult(
        title="马上赢监测", url="https://c",
        content="2026年1-8月乌龙茶种新品铺市率约为0.5%。")
    bot = _bare_bot(
        all_materials=[wrong, correct], _chapter_ref_material_limit=2)
    tm = [{"meta": {"material_id": wrong.material_id, "title": wrong.title, "content": wrong.content}}]
    text = "据马上赢监测，乌龙茶种新品铺市率约为0.5%[1]。\n"
    fixed = bot._rebind_chapter_citations(text, tm)
    assert "约为0.5%[2]" in fixed


def test_rebind_picks_smallest_index_for_identical_duplicate_materials():
    wrong = SearchResult(title="商品页", url="https://w", content="无糖茶商品页。")
    dup = SearchResult(
        title="马上赢监测", url="https://c1",
        content="2026年1-8月乌龙茶种新品铺市率约为0.5%。")
    dup_again = SearchResult(
        title="马上赢监测", url="https://c2",
        content="2026年1-8月乌龙茶种新品铺市率约为0.5%。")
    bot = _bare_bot(
        all_materials=[wrong, dup, dup_again], _chapter_ref_material_limit=3)
    tm = [{"meta": {"material_id": m.material_id, "title": m.title, "content": m.content}}
          for m in (wrong, dup, dup_again)]
    text = "乌龙茶种新品铺市率约为0.5%[1]。\n"
    fixed = bot._rebind_chapter_citations(text, tm)
    assert "约为0.5%[2]" in fixed


def test_rebind_table_cell_uses_row_citation_consistency():
    wrong = SearchResult(title="商品页", url="https://w", content="东方树叶绿茶 0糖0脂0卡。")
    ambiguous = SearchResult(title="某行业观察", url="https://o", content="某新品份额约1%左右。")
    right = SearchResult(
        title="马上赢旺季观察", url="https://r",
        content="2026年1-8月三得利乌龙茶种新品数值铺市率达1%以上，加权铺市率约5.5%。")
    bot = _bare_bot(
        all_materials=[wrong, ambiguous, right], _chapter_ref_material_limit=3)
    tm = [{"meta": {"material_id": m.material_id, "title": m.title, "content": m.content}}
          for m in (wrong, ambiguous, right)]
    text = (
        "| 三得利 | 乌龙茶种新品数值铺市率（2026年1-8月）[3] | 1%以上[1] | 马上赢全量门店模型[1] | [1] |\n"
    )
    fixed = bot._rebind_chapter_citations(text, tm)
    # 单元格数值 1% 有多候选，行内已引用的 [3] 唯一核验，改绑 [3]
    assert "1%以上[3]" in fixed


def test_rebind_matches_number_phrase_without_qualifier_prefix():
    wrong = SearchResult(title="商品页", url="https://w", content="东方树叶绿茶 0糖0脂0卡。")
    right = SearchResult(
        title="渠道洞察", url="https://r",
        content="据中金《食品饮料行业终端渠道月度洞察》，2026年旺季苏打水跌幅突破20%，"
                "果汁普遍下滑10%-20%，仅无糖茶保持正向增长。")
    bot = _bare_bot(
        all_materials=[wrong, right], _chapter_ref_material_limit=2)
    tm = [{"meta": {"material_id": m.material_id, "title": m.title, "content": m.content}}
          for m in (wrong, right)]
    text = (
        "据中金《食品饮料行业终端渠道月度洞察》，2026年旺季苏打水跌幅突破20%[1]，"
        "果汁、运动饮料、传统有糖即饮茶普遍下滑10%-20%[1]，"
        "大盘全线承压的环境下，只有无糖即饮茶稳住了约10%的正向增长[1]。\n"
    )
    fixed = bot._rebind_chapter_citations(text, tm)
    # “达/约”等修饰前缀不应作为素材字面匹配条件，按数值+单位唯一命中改绑
    assert "突破20%[2]" in fixed
    assert "下滑10%-20%[2]" in fixed
    assert "约10%的正向增长[2]" in fixed
