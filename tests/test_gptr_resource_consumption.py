# -*- coding: utf-8 -*-
"""GPTR resource_report（信源评估）消费链离线测试。

覆盖：
1. resource_report Markdown → 结构化信源（URL/可靠性/推荐等级/贡献/风险/口径提示/缺口）；
2. ≤800 字信源推荐摘要生成；
3. 服务端 worker 同会话额外生成 resource_report（脱敏/超时/异常/主类型复用/严格布尔）；
4. 客户端 _gptr_request_config 开关透传（关闭零新增键）；
5. 引擎落盘 gptr_resource_report.md + gptr_resource_sources.json、素材加权、大纲/章节注入；
6. 超深度端口收集/层缓存/三层合并与采纳。
"""

import asyncio
import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = ROOT / "调研工具"
for _p in (str(ROOT), str(RESEARCH_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from gptr_service.config.settings import config as service_config  # noqa: E402
from gptr_service.core.queue import ResearchTask  # noqa: E402
from gptr_service.core.worker import GPTRWorker  # noqa: E402
import engine as desktop_engine  # noqa: E402
import search as desktop_search  # noqa: E402
from config import SearchResult  # noqa: E402
from engine import FusionResearchBot  # noqa: E402


_RESOURCE_REPORT = """# 《无糖茶市场》文献推荐报告

**报告类型**：专题文献/资料推荐与评估报告（Bibliography Recommendation Report）

## 四、核心文献逐篇推荐与深度评析

### 4.1 第一顺位（必读）：华泰证券《无糖茶：需求韧性，赛道扩容，格局强化》

**来源**：网易订阅转载，[https://www.163.com/dy/article/L3D2A73C05568W0A.html?spss=adap_pc&referFrom=#2](https://www.163.com/dy/article/L3D2A73C05568W0A.html?spss=adap_pc&referFrom=#2)

**来源类型与可信度**：券商深度研报（华泰证券）。券商研报是本研究问题中唯一同时提供历史事实数据、未来预测框架与竞争机制解释的资料类型。

（1）**对Q1/Q3的直接贡献**：该报告引用欧睿数据指出，25年无糖茶在即饮茶行业中占比22%，并给出逐年渗透率路径预测。

（2）**对Q4/Q6的核心贡献**：提出"10亿看趋势、50亿看渠道、100亿看品牌"的进阶框架，量化份额集中度动能。

**局限性与使用风险**：
- **强烈的立场倾向**，看多逻辑的自证性论证，结论应视为假设而非事实。
- 预测部分不可当作历史数据引用。

**推荐等级**：★★★★★（必读，作为分析框架主干）

---

### 4.2 第二顺位（必读）：中泰证券《软饮料行业年度策略报告：无糖茶》

**来源**：中国茶叶流通协会转载，[https://www.ctma.com.cn/index.php/hangyeyaowen/82910.html#1](https://www.ctma.com.cn/index.php/hangyeyaowen/82910.html#1)
**发布时间**：2025-12-25

**来源类型与可信度**：券商策略报告，经全国性行业协会官网转载，提升内容可引用性。

（1）**对Q2的独特贡献**：给出2025年行业年度定调与旺季增速拐点判断。
（2）**对Q4的份额数据**：截至2025年6月农夫山泉市占率同比提升10.94个百分点至79.36%。

**局限性与使用风险**：
- 部分数据未标注第三方监测主体，引用时须注明口径未明。

**推荐等级**：★★★★☆（必读，作为2025年度事实基准）

---

### 4.3 第三顺位（重点）：三个皮匠报告《无糖茶最新报告》数据聚合页

**来源**：[https://www.sgpjbg.com/searchtag/26730060.html#1](https://www.sgpjbg.com/searchtag/26730060.html#1)

**来源类型与可信度**：第三方研究报告分享平台的数据聚合页，定位为"数据速查索引与口径地图"，非可独立引用的权威源。

（1）**对Q1的贡献（多口径并列）**：明确Euromonitor口径市场规模368.47亿元，同时并列勤策消费研究口径1058亿元。

**使用风险**：
- 正文数据多为二次摘编，未提供原始报告页级出处。

**推荐等级**：★★★★（作为数据索引与口径参考，引用需回溯原始机构）

---

## 五、文献对比汇总表

| 序号 | 资料 | 类型/机构 | 核心贡献 | 覆盖Q1—Q6 | 可靠性 | 推荐等级 |
|---|---|---|---|---|---|---|
| 4.1 | [华泰《无糖茶》](https://www.163.com/dy/article/L3D2A73C05568W0A.html?spss=adap_pc&referFrom=#2) | 券商深度研报 | 渗透率逐年预测、品牌壁垒框架 | Q1/Q3/Q4/Q6 | 高（但看多倾向强） | ★★★★★ |
| 4.2 | [中泰《无糖茶》](https://www.ctma.com.cn/index.php/hangyeyaowen/82910.html#1) | 券商策略报告 | 2025年度定调、旺季增速 | Q1/Q2/Q3/Q4/Q6 | 高 | ★★★★★ |
| 4.3 | [三个皮匠](https://www.sgpjbg.com/searchtag/26730060.html#1) | 数据聚合/索引 | 多口径市场规模并列 | Q1/Q3/Q4 | 中（须回溯原始机构） | ★★★★ |

## 六、关键数据交叉验证与口径冲突提示

**（1）市场规模：368.47亿元 vs 1058亿元**
- Euromonitor口径与勤策口径差异源于统计范围不同，应双口径并列并标注机构。

## 八、研究缺口与补充检索建议

| 缺口 | 说明 | 建议补充检索 |
|---|---|---|
| **一手财报缺失** | 215.96亿元等均系二手转引 | 农夫山泉2025年年报 |
| **市场规模口径未统一** | 368.47亿元 vs 1058亿元无法择一 | Euromonitor原报告 |

## 九、结论与总体推荐意见

必读两份：华泰证券与中泰证券。
"""


# ---------------------------------------------------------------------------
# 1. 解析器 / 摘要（纯函数）
# ---------------------------------------------------------------------------

def test_parse_resource_report_extracts_structured_sources():
    payload = desktop_engine._parse_gptr_resource_sources(_RESOURCE_REPORT)
    sources = payload["sources"]
    assert len(sources) == 3
    first = sources[0]
    assert "华泰证券" in first["title"]
    assert first["url"].startswith("https://163.com/dy/article/L3D2A73C05568W0A.html")
    assert "#2" not in first["url"]
    assert first["rating_stars"] == 5.0
    assert first["reliability_score"] == 3.0
    assert "券商深度研报" in first["source_type"]
    assert "Q1" in first["relevance"] and "Q4" in first["relevance"]
    assert "渗透率" in first["contribution"]
    assert any("立场倾向" in r for r in first["risks"])
    second = sources[1]
    assert second["rating_stars"] == 4.5
    assert "ctma.com.cn" in second["url"]
    third = sources[2]
    assert third["rating_stars"] == 4.0
    assert "中" in third["reliability"] or "中" in third["source_type"]
    assert payload["caveats"], "应提取口径冲突提示"
    assert any("市场规模" in c for c in payload["caveats"])
    assert any("一手财报缺失" in g for g in payload["gaps"])
    assert payload["report_chars"] == len(_RESOURCE_REPORT)


_TABLE_REPORT = """# 固态电池中观子研究书目推荐报告

## 2. 核心书目与资源推荐总表

| 编号 | 推荐资源 | 关联批次/查询 | 可靠性 | 核心用途与关键数据 |
|---|---|---|---|---|
| R01 | [国家标准全文公开系统：GB/T 48093.1-2026](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=0DDCACACCCCB7818FBB76F0C42E022D3#1) | pb_4336fc45d5-Q3 | A | 标准号、名称、发布/实施状态 |
| R02 | [SMM：固态电池国标7月发布信息](https://news.smm.cn/live/detail/103767244#1) | pb_4336fc45d5-Q3 | B | 征求意见期、验证测试、0.5%失重率 |
| R03 | [三个皮匠：固态电池最新资讯](https://www.sgpjbg.com.cn/searchtag/27628442.html#1) | pb_4336fc45d5-Q1 | C/B | 半固态31.7GWh/4.1% |

## 3. 批次推荐来源

| 查询要素 | 推荐来源 | 证据贡献与可靠性 |
|---|---|---|
| 2025 中国固态电池出货量 | [中国能源网](https://www.china5e.com/m/news/news-1212002-1.html#1)、[共研网](https://www.gonyn.com/news/1932832.html#1) | 出货/装车数据；可靠性：A/B |
"""


def test_parse_resource_report_tables_superdepth_format():
    payload = desktop_engine._parse_gptr_resource_sources(_TABLE_REPORT)
    sources = payload["sources"]
    by_title = {s["title"]: s for s in sources}
    assert len(sources) == 5
    std = by_title["国家标准全文公开系统：GB/T 48093.1-2026"]
    assert std["url"].startswith("https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=")
    assert "#1" not in std["url"]
    assert std["reliability_score"] == 3.0
    assert "A" in std["reliability"]
    assert "Q3" in std["relevance"]
    assert "标准号" in std["contribution"]
    smm = by_title["SMM：固态电池国标7月发布信息"]
    assert smm["reliability_score"] == 2.5
    c_b = by_title["三个皮匠：固态电池最新资讯"]
    assert c_b["reliability_score"] == 2.0
    micro = by_title["中国能源网"]
    assert micro["reliability_score"] == 2.75
    assert "出货/装车数据" in micro["contribution"]
    assert by_title["共研网"]["reliability_score"] == 2.75
    digest = desktop_engine._build_gptr_resource_digest(payload)
    assert "[A级]" in digest
    assert "国家标准全文公开系统" in digest
    assert len(digest) <= desktop_engine._GPTR_RESOURCE_DIGEST_MAX_CHARS


def test_table_resource_sources_weight_by_reliability_only():
    bot = _bare_bot(
        cfg={"output_dir": ""},
        all_materials=[],
        memory=None,
        _save_materials=lambda: None,
    )
    payload = desktop_engine._parse_gptr_resource_sources(_TABLE_REPORT)
    bot._gptr_resource_sources = payload["sources"]
    bot._gptr_resource_payload = payload
    bot._gptr_resource_weighted_count = 0
    strong = SearchResult(
        title="国家标准全文公开系统",
        url="https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=0DDCACACCCCB7818FBB76F0C42E022D3",
        content="标准内容", llm_score=4.0)
    weak = SearchResult(
        title="三个皮匠：固态电池最新资讯",
        url="https://www.sgpjbg.com.cn/searchtag/27628442.html",
        content="聚合内容", llm_score=4.0)
    bot.all_materials = [strong, weak]
    weighted = bot._apply_resource_weights_to_all_materials()
    assert weighted == 1
    assert strong.llm_score > 7.5
    assert strong.tier == "A"
    # C/B 级仅作交叉验证：不加权、不降权。
    assert weak.llm_score == 4.0


def test_parse_resource_report_empty_or_garbage_returns_empty():
    assert desktop_engine._parse_gptr_resource_sources("")["sources"] == []
    assert desktop_engine._parse_gptr_resource_sources("纯文本没有 URL 也没有标题")["sources"] == []


def test_build_resource_digest_bounded_and_ranked():
    payload = desktop_engine._parse_gptr_resource_sources(_RESOURCE_REPORT)
    digest = desktop_engine._build_gptr_resource_digest(payload)
    assert digest.startswith(desktop_engine._GPTR_RESOURCE_HEADER)
    assert len(digest) <= desktop_engine._GPTR_RESOURCE_DIGEST_MAX_CHARS
    assert "华泰证券" in digest and "中泰证券" in digest
    assert "163.com" in digest
    assert digest.index("华泰证券") < digest.index("中泰证券")
    assert "口径提示" in digest or "研究缺口" in digest
    assert desktop_engine._build_gptr_resource_digest({"sources": []}) == ""


def test_match_resource_source_by_url_and_title():
    sources = desktop_engine._parse_gptr_resource_sources(_RESOURCE_REPORT)["sources"]
    by_url = desktop_engine._match_gptr_resource_source(
        sources, url="http://www.163.com/dy/article/L3D2A73C05568W0A.html?spss=adap_pc&referFrom=")
    assert by_url is not None and "华泰" in by_url["title"]
    by_title = desktop_engine._match_gptr_resource_source(
        sources, title="华泰证券《无糖茶：需求韧性，赛道扩容，格局强化》")
    assert by_title is not None and "华泰" in by_title["title"]
    assert desktop_engine._match_gptr_resource_source(sources, url="https://unrelated.example/x") is None


def test_match_resource_source_prefers_exact_url_and_respects_query():
    sources = [
        {"index": 1, "title": "文档一", "url": "https://example.com/article?id=1",
         "urls": [], "rating_stars": 5.0},
        {"index": 2, "title": "文档二", "url": "https://example.com/article?id=2",
         "urls": [], "rating_stars": 3.0},
    ]
    exact = desktop_engine._match_gptr_resource_source(
        sources, url="https://example.com/article?id=2")
    assert exact is not None and exact["title"] == "文档二"
    # 不同 query 是不同文档，宽松指纹不得误配。
    assert desktop_engine._match_gptr_resource_source(
        sources, url="https://example.com/article?id=3") is None
    # scheme/www 差异且 query 相同（或一方为空）时允许宽松匹配。
    loose = desktop_engine._match_gptr_resource_source(
        sources, url="http://www.example.com/article?id=2")
    assert loose is not None and loose["title"] == "文档二"


# ---------------------------------------------------------------------------
# 2. 服务端 worker 同会话额外生成 resource_report
# ---------------------------------------------------------------------------

_MAIN_REPORT = "# 主研究报告\n" + "主报告正文内容。" * 80
_RESOURCE_LONG = _RESOURCE_REPORT + "\n" + "补充评析。" * 80


class _ResourceFakeResearcher:
    instances = []
    write_plan = {}
    calls = []

    def __init__(self, query, **kwargs):
        self.query = query
        self.cfg = SimpleNamespace(
            total_words=3000, smart_llm_model="m", smart_llm_provider="openai",
            smart_token_limit=8000, llm_kwargs={})
        self.report_type = str(kwargs.get("report_type", "research_report"))
        self.report_generator = SimpleNamespace(
            research_params={"report_type": self.report_type})
        self.calls = []
        self.report_type_history = []
        self.__class__.instances.append(self)

    async def conduct_research(self):
        return "Source: https://a.example/x\nTitle: A\nContent: 上下文素材"

    async def write_report(self, **kwargs):
        rtype = self.report_generator.research_params.get("report_type")
        self.calls.append((rtype, self.cfg.total_words))
        self.report_type_history.append(self.report_type)
        self.__class__.calls.append((rtype, self.cfg.total_words))
        result = self.__class__.write_plan.get(rtype, "")
        if isinstance(result, Exception):
            raise result
        if callable(result):
            return await result()
        return result

    def get_costs(self):
        return 0.1


def _install_resource_fake(monkeypatch, write_plan):
    _ResourceFakeResearcher.instances = []
    _ResourceFakeResearcher.calls = []
    _ResourceFakeResearcher.write_plan = dict(write_plan)
    fake_module = types.ModuleType("gpt_researcher")
    fake_module.GPTResearcher = _ResourceFakeResearcher
    monkeypatch.setitem(sys.modules, "gpt_researcher", fake_module)
    monkeypatch.setattr(service_config.service, "min_report_chars", 1)


def test_worker_extra_resource_report_keeps_main_report_and_restores_state(monkeypatch):
    _install_resource_fake(monkeypatch, {
        "research_report": _MAIN_REPORT,
        "resource_report": _RESOURCE_LONG,
    })
    task = ResearchTask(
        task_id="res-ok",
        query="q",
        config={
            "write_report": True,
            "report_in_artifacts": True,
            "return_artifacts": True,
            "resource_report_enabled": True,
            "resource_report_total_words": 900,
            "resource_report_timeout_sec": 5,
        },
    )
    text = asyncio.run(GPTRWorker().execute_unlocked(task))
    researcher = _ResourceFakeResearcher.instances[-1]
    assert "上下文素材" in text
    assert _MAIN_REPORT not in text
    artifacts = task.artifacts
    assert artifacts["report_text"] == _MAIN_REPORT
    assert artifacts["resource_report_text"] == _RESOURCE_LONG
    assert artifacts["meta"]["resource_report_generated"] is True
    assert artifacts["meta"]["resource_report_chars"] == len(_RESOURCE_LONG)
    assert "resource_report_error" not in artifacts["meta"]
    # 临时切换的 report_type / total_words 必须恢复，避免污染后续调用。
    assert researcher.report_generator.research_params["report_type"] == "research_report"
    assert researcher.report_type == "research_report"
    assert researcher.report_type_history == ["research_report", "resource_report"]
    assert researcher.cfg.total_words == 3000
    assert researcher.calls == [("research_report", 3000), ("resource_report", 900)]


def test_worker_extra_resource_report_failure_does_not_break_main(monkeypatch):
    _install_resource_fake(monkeypatch, {
        "research_report": _MAIN_REPORT,
        "resource_report": RuntimeError("boom"),
    })
    task = ResearchTask(
        task_id="res-err",
        query="q",
        config={
            "write_report": True,
            "report_in_artifacts": True,
            "return_artifacts": True,
            "resource_report_enabled": True,
        },
    )
    text = asyncio.run(GPTRWorker().execute_unlocked(task))
    assert "上下文素材" in text
    assert task.artifacts["report_text"] == _MAIN_REPORT
    assert "resource_report_text" not in task.artifacts
    assert task.artifacts["meta"]["resource_report_generated"] is False
    assert task.artifacts["meta"]["resource_report_error"] == "error"


def test_worker_extra_resource_report_timeout_does_not_break_main(monkeypatch):
    async def slow():
        await asyncio.sleep(2)
        return _RESOURCE_LONG

    _install_resource_fake(monkeypatch, {
        "research_report": _MAIN_REPORT,
        "resource_report": slow,
    })
    task = ResearchTask(
        task_id="res-timeout",
        query="q",
        config={
            "write_report": True,
            "report_in_artifacts": True,
            "return_artifacts": True,
            "resource_report_enabled": True,
            "resource_report_timeout_sec": 1,
        },
    )
    text = asyncio.run(GPTRWorker().execute_unlocked(task))
    assert "上下文素材" in text
    assert task.artifacts["meta"]["resource_report_error"] == "timeout"
    assert "resource_report_text" not in task.artifacts


def test_worker_resource_report_type_without_main_write_generates_once(monkeypatch):
    _install_resource_fake(monkeypatch, {"resource_report": _RESOURCE_LONG})
    task = ResearchTask(
        task_id="res-main-nowrite",
        query="q",
        report_type="resource_report",
        config={
            "return_artifacts": True,
            "resource_report_enabled": True,
            "resource_report_total_words": 800,
        },
    )
    text = asyncio.run(GPTRWorker().execute_unlocked(task))
    researcher = _ResourceFakeResearcher.instances[-1]
    assert "上下文素材" in text
    assert researcher.calls == [("resource_report", 800)]
    assert task.artifacts["resource_report_text"] == _RESOURCE_LONG
    assert "report_text" not in task.artifacts
    assert task.artifacts["meta"]["report_generated"] is False
    assert task.artifacts["meta"]["resource_report_generated"] is True


def test_worker_resource_report_skips_when_task_budget_low(monkeypatch):
    _install_resource_fake(monkeypatch, {
        "research_report": _MAIN_REPORT,
        "resource_report": _RESOURCE_LONG,
    })
    task = ResearchTask(
        task_id="res-budget",
        query="q",
        timeout=1,
        config={
            "write_report": True,
            "report_in_artifacts": True,
            "return_artifacts": True,
            "resource_report_enabled": True,
        },
    )
    text = asyncio.run(GPTRWorker().execute_unlocked(task))
    researcher = _ResourceFakeResearcher.instances[-1]
    assert "上下文素材" in text
    assert task.artifacts["report_text"] == _MAIN_REPORT
    assert "resource_report_text" not in task.artifacts
    assert task.artifacts["meta"]["resource_report_error"] == "budget"
    assert researcher.calls == [("research_report", 3000)]


def test_worker_resource_report_type_reuses_main_without_second_call(monkeypatch):
    _install_resource_fake(monkeypatch, {"resource_report": _RESOURCE_LONG})
    task = ResearchTask(
        task_id="res-main",
        query="q",
        report_type="resource_report",
        config={
            "write_report": True,
            "report_in_artifacts": True,
            "return_artifacts": True,
            "resource_report_enabled": True,
        },
    )
    asyncio.run(GPTRWorker().execute_unlocked(task))
    researcher = _ResourceFakeResearcher.instances[-1]
    assert len(researcher.calls) == 1
    assert task.artifacts["report_text"] == _RESOURCE_LONG
    assert task.artifacts["resource_report_text"] == _RESOURCE_LONG
    assert task.artifacts["meta"]["resource_report_generated"] is True


def test_worker_resource_report_flag_strict_bool(monkeypatch):
    _install_resource_fake(monkeypatch, {
        "research_report": _MAIN_REPORT,
        "resource_report": _RESOURCE_LONG,
    })
    task = ResearchTask(
        task_id="res-str",
        query="q",
        config={
            "write_report": True,
            "report_in_artifacts": True,
            "return_artifacts": True,
            "resource_report_enabled": "true",
        },
    )
    asyncio.run(GPTRWorker().execute_unlocked(task))
    researcher = _ResourceFakeResearcher.instances[-1]
    assert researcher.calls == [("research_report", 3000)]
    assert "resource_report_text" not in task.artifacts
    assert "resource_report_generated" not in task.artifacts["meta"]


# ---------------------------------------------------------------------------
# 3. 客户端请求配置
# ---------------------------------------------------------------------------

def _adapter(**overrides):
    cfg = {
        "plan_model": "deepseek-flash",
        "write_model": "deepseek-flash",
        "llm_api_key": "synthetic-llm-key",
        "llm_base_url": "https://stub.invalid/v1",
        "language": "chinese",
        "max_search_results": 5,
        "search_provider": "deepseek",
        "search_api_key": "synthetic-search-key",
        "report_type": "research_report",
        "report_tone": "Objective",
        "gptr_task_timeout": 5,
    }
    cfg.update(overrides)
    return desktop_search.GPTRResearcherAdapter(cfg, SimpleNamespace())


def test_request_config_resource_report_off_adds_no_keys():
    cfg = _adapter()._gptr_request_config()
    for key in ("resource_report_enabled", "resource_report_total_words",
                "resource_report_timeout_sec"):
        assert key not in cfg
    off = _adapter(gptr_resource_report_enabled=False)._gptr_request_config()
    assert "resource_report_enabled" not in off
    assert "return_artifacts" not in off


def test_request_config_resource_report_on_links_flags():
    cfg = _adapter(
        gptr_resource_report_enabled=True,
        gptr_resource_report_words=900,
        gptr_resource_report_timeout=90,
    )._gptr_request_config()
    assert cfg["resource_report_enabled"] is True
    assert cfg["return_artifacts"] is True
    assert cfg["resource_report_total_words"] == 900
    assert cfg["resource_report_timeout_sec"] == 90
    # 未开 skeleton 时不应强制主报告进 artifacts / 覆盖 write_report。
    assert "report_in_artifacts" not in cfg
    assert cfg["write_report"] is False


def test_request_config_resource_report_invalid_values_fallback():
    cfg = _adapter(
        gptr_resource_report_enabled=True,
        gptr_resource_report_words=99999,
        gptr_resource_report_timeout="bad",
    )._gptr_request_config()
    assert cfg["resource_report_total_words"] == 1200
    assert cfg["resource_report_timeout_sec"] == 120


def test_default_config_enables_resource_report():
    import config as desktop_config
    assert desktop_config.DEFAULT_CONFIG["gptr_resource_report_enabled"] is True
    assert desktop_config.DEFAULT_CONFIG["gptr_resource_report_words"] == 1200
    assert desktop_config.DEFAULT_CONFIG["gptr_resource_report_timeout"] == 120


# ---------------------------------------------------------------------------
# 4. 引擎消费链：落盘 / 加权 / 大纲与章节注入
# ---------------------------------------------------------------------------

def _bare_bot(**attrs):
    bot = object.__new__(FusionResearchBot)
    bot.cfg = {}
    for key, value in attrs.items():
        setattr(bot, key, value)
    return bot


def test_engine_adopt_writes_files_and_weights_materials(tmp_path):
    matched = SearchResult(
        title="华泰证券《无糖茶：需求韧性，赛道扩容，格局强化》",
        url="https://www.163.com/dy/article/L3D2A73C05568W0A.html?spss=adap_pc",
        content="无糖茶内容", llm_score=4.0)
    unmatched = SearchResult(
        title="无关素材", url="https://unrelated.example/x",
        content="其他内容", llm_score=4.0)
    bot = _bare_bot(
        cfg={"output_dir": str(tmp_path)},
        all_materials=[matched, unmatched],
        memory=None,
        _save_materials=lambda: None,
    )
    assert bot._adopt_gptr_resource_report(_RESOURCE_REPORT) is True
    assert (tmp_path / "后台调试" / "gptr_resource_report.md").exists()
    payload = json.loads(
        (tmp_path / "后台调试" / "gptr_resource_sources.json").read_text(encoding="utf-8"))
    assert payload["schema"] == "gptr_resource_sources.v1"
    assert len(payload["sources"]) == 3
    # 匹配的高推荐来源加权（llm_score/tier/reliability 提升），未匹配素材不变且不删除。
    assert matched.llm_score > 8.0
    assert matched.tier == "A"
    assert matched.reliability == "high"
    assert "GPTR信源评估" in matched.score_reason
    assert unmatched.llm_score == 4.0
    assert len(bot.all_materials) == 2
    assert bot._gptr_resource_weighted_count == 1


def test_engine_append_materials_applies_resource_weight(tmp_path):
    bot = _bare_bot(
        cfg={"output_dir": str(tmp_path)},
        all_materials=[],
        memory=None,
        _save_materials=lambda: None,
        _gptr_resource_sources=[],
        _gptr_resource_weighted_count=0,
        _gptr_resource_checked=True,
    )
    bot._adopt_gptr_resource_report(_RESOURCE_REPORT)
    fresh = SearchResult(
        title="中泰证券《软饮料行业年度策略报告：无糖茶》",
        url="https://www.ctma.com.cn/index.php/hangyeyaowen/82910.html",
        content="无糖茶年度策略", llm_score=3.0)
    bot._append_materials([fresh])
    assert fresh.llm_score > 8.0
    assert fresh.tier == "A"
    assert bot._gptr_resource_weighted_count == 1


def test_outline_prompt_injects_resource_digest_and_audit(tmp_path):
    captured = {}

    def fake_agent_call(role, messages, **kwargs):
        captured["prompt"] = messages[-1]["content"]
        return json.dumps([
            {"title": "市场规模", "pages": 2, "thesis": "分析本地素材",
             "cases": 0, "tables": 1, "material_idxs": [1]},
            {"title": "竞争格局", "pages": 2, "thesis": "分析竞争",
             "cases": 0, "tables": 0, "material_idxs": [1]},
        ], ensure_ascii=False)

    bot = _bare_bot(
        cfg={"output_dir": str(tmp_path), "gptr_skeleton_enabled": False, "max_pages": 6},
        all_materials=[SearchResult(
            title="华泰证券《无糖茶》", url="https://www.163.com/dy/article/L3D2A73C05568W0A.html",
            content="无糖茶市场规模100亿元")],
        refined_task="无糖茶调研", raw_task="无糖茶调研",
        _gptr_skeleton_report="",
        _agent_call=fake_agent_call,
    )
    bot._adopt_gptr_resource_report(_RESOURCE_REPORT)
    outline = bot.assess_materials_and_emerge_outline()
    prompt = captured["prompt"]
    assert desktop_engine._GPTR_RESOURCE_HEADER in prompt
    assert "【信源评估约束】" in prompt
    assert "华泰证券" in prompt
    assert len(outline["chapters"]) == 2


def test_outline_audit_includes_resource_counts(tmp_path):
    captured = {}

    def fake_agent_call(role, messages, **kwargs):
        captured["prompt"] = messages[-1]["content"]
        return json.dumps([
            {"title": "市场规模", "pages": 2, "thesis": "分析本地素材",
             "cases": 0, "tables": 1, "material_idxs": [1]},
            {"title": "竞争格局", "pages": 2, "thesis": "分析竞争",
             "cases": 0, "tables": 0, "material_idxs": [1]},
        ], ensure_ascii=False)

    bot = _bare_bot(
        cfg={"output_dir": str(tmp_path), "gptr_skeleton_enabled": True, "max_pages": 6},
        all_materials=[SearchResult(
            title="华泰证券《无糖茶》", url="https://www.163.com/dy/article/L3D2A73C05568W0A.html",
            content="无糖茶市场规模100亿元")],
        refined_task="无糖茶调研", raw_task="无糖茶调研",
        _gptr_skeleton_report="",
        _agent_call=fake_agent_call,
    )
    bot._adopt_gptr_resource_report(_RESOURCE_REPORT)
    bot.assess_materials_and_emerge_outline()
    audit = json.loads(
        (tmp_path / "后台调试" / "gptr_skeleton_audit.json").read_text(encoding="utf-8"))
    assert audit["resource_source_count"] == 3
    assert audit["resource_digest_chars"] > 0
    assert audit["resource_weighted_materials"] >= 1


def test_chapter_resource_hint_matches_topic_and_bounds(tmp_path):
    bot = _bare_bot(
        cfg={"output_dir": str(tmp_path)},
        all_materials=[],
        memory=None,
        _save_materials=lambda: None,
    )
    bot._adopt_gptr_resource_report(_RESOURCE_REPORT)
    hint = bot._build_chapter_resource_hint({
        "title": "无糖茶市场规模与竞争格局", "points": ["渗透率与市占率"]})
    assert "本章推荐信源" in hint
    assert "华泰证券" in hint or "中泰证券" in hint
    assert "不得直接引用" in hint
    assert len(hint) <= 460
    assert bot._build_chapter_resource_hint({"title": "", "points": []}) != ""


def test_resource_digest_and_hint_strip_numeric_contribution(tmp_path):
    payload = desktop_engine._parse_gptr_resource_sources(_RESOURCE_REPORT)
    digest = desktop_engine._build_gptr_resource_digest(payload)
    assert "22%" not in digest
    assert "10.94个百分点" not in digest
    assert "368.47亿元" not in digest
    assert "华泰证券" in digest
    bot = _bare_bot(
        cfg={"output_dir": str(tmp_path)},
        all_materials=[],
        memory=None,
        _save_materials=lambda: None,
    )
    bot._adopt_gptr_resource_report(_RESOURCE_REPORT)
    hint = bot._build_chapter_resource_hint(
        {"title": "无糖茶市场规模与竞争格局", "points": ["渗透率与市占率"]})
    assert "22%" not in hint
    assert "10.94个百分点" not in hint
    assert "不得直接引用" in hint
    assert "华泰证券" in hint or "中泰证券" in hint


def test_chapter_resource_hint_empty_without_sources(tmp_path):
    bot = _bare_bot(
        cfg={"output_dir": str(tmp_path)},
        all_materials=[],
        memory=None,
        _save_materials=lambda: None,
        _gptr_resource_sources=[],
    )
    assert bot._build_chapter_resource_hint({"title": "市场规模"}) == ""


def test_write_chapters_injects_resource_hint_into_writer_prompt(tmp_path):
    material = SearchResult(
        title="华泰证券《无糖茶：需求韧性，赛道扩容，格局强化》",
        url="https://www.163.com/dy/article/L3D2A73C05568W0A.html",
        content="无糖茶市场规模368.47亿元，东方树叶份额75%。", llm_score=6.0)
    captured = []

    def fake_agent_call(role, messages, **kwargs):
        captured.append(
            (kwargs.get("system") or "") + "\n" + messages[-1]["content"])
        return "### 市场规模与竞争格局\n\n" + "无糖茶市场规模持续扩大，头部品牌份额提升。" * 40

    bot = _bare_bot(
        cfg={
            "output_dir": str(tmp_path),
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
            "title": "市场规模与竞争格局", "pages": 1, "thesis": "",
            "cases": 0, "tables": 0, "points": ["无糖茶市场规模与份额"],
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
    bot._adopt_gptr_resource_report(_RESOURCE_REPORT)
    bot.write_chapters("")
    assert captured, "writer 应被调用"
    writer_prompt = captured[0]
    assert "本章推荐信源" in writer_prompt
    assert "华泰证券" in writer_prompt
    assert "【素材列表】" in writer_prompt
    assert len(bot.chapters_md) == 1


# ---------------------------------------------------------------------------
# 5. 超深度：端口收集 / 层缓存 / 合并 / 采纳
# ---------------------------------------------------------------------------

def _layer_run(layer):
    return SimpleNamespace(
        substudy_id=f"ss_{layer}",
        layer=layer,
        title=f"{layer}层子研究",
        template_role=f"pano.{layer}",
        gptr_query=f"{layer} 查询",
        matrix=SimpleNamespace(batches=[{"title": f"{layer}批次", "queries": [f"{layer} 查询"]}]),
        stats={},
        to_dict=lambda: {"substudy_id": f"ss_{layer}", "layer": layer},
    )


def test_ultra_port_collects_resource_report_and_caches(tmp_path):
    secret = "sk-abcdefghijklmnopqrstuvwxyz123456"

    class _StaticSearcher:
        def __init__(self):
            self.last_meta = {
                "gptr_task_id": "gt_macro",
                "gptr_session_id": "gs_macro",
                "artifacts": {
                    "report_text": "# 报告\n## 章一\n正文",
                    "resource_report_text": _RESOURCE_REPORT + "\n" + secret,
                },
            }

        async def deep_research(self, plan_text, refined_task, _trace_ctx=None):
            return "Source: https://example.com/a\nTitle: A\nContent: 内容A"

    artifact_dir = tmp_path / "artifacts"
    port = desktop_engine._EngineGptrPort(
        _StaticSearcher(), cfg={"gptr_skeleton_enabled": True},
        artifact_dir=str(artifact_dir))
    asyncio.run(port.submit(_layer_run("macro"), {"task_id": "t1"}))
    assert len(port.collected_resource_reports) == 1
    entry = port.collected_resource_reports[0]
    assert entry["layer"] == "macro"
    assert secret not in entry["report_text"]
    assert "***REDACTED***" in entry["report_text"]
    cached = desktop_engine._read_gptr_layer_cache(str(artifact_dir), "ss_macro")
    assert cached["resource_report_text"] == entry["report_text"]


def test_merge_ultra_resource_reports_orders_layers_and_bounds():
    merged = desktop_engine._merge_ultra_resource_reports([
        {"layer": "micro", "report_text": "### 4.1 微观源\n内容M"},
        {"layer": "macro", "report_text": "### 4.1 宏观源\n内容A"},
        {"layer": "meso", "report_text": "### 4.1 中观源\n内容B"},
    ])
    assert merged.index("【宏观层·信源评估】") < merged.index("【中观层·信源评估】")
    assert merged.index("【中观层·信源评估】") < merged.index("【微观层·信源评估】")
    assert len(merged) <= desktop_engine._GPTR_RESOURCE_ULTRA_MAX_CHARS
    assert desktop_engine._merge_ultra_resource_reports([]) == ""


class _FakeStateStore:
    def __init__(self, snap=None, mats=None):
        self.task_id = "t1"
        self.artifacts = {"pipeline": snap or {}, "materials": mats or []}
        self.data = {"clarification": {}, "config": {}}
        self.saved = {}

    def save_artifact(self, name, payload):
        self.saved[name] = payload

    def load_artifact(self, name):
        if name in self.saved:
            return self.saved[name]
        return self.artifacts.get(name)

    def is_stage_done(self, stage):
        return False

    def was_stage_started(self, stage):
        return False

    def read_text(self, name):
        return ""


def test_snapshot_and_restore_persist_resource_absence(tmp_path):
    debug_dir = tmp_path / "后台调试"
    debug_dir.mkdir(parents=True)
    # 旧运行残留的资源评估文件。
    (debug_dir / "gptr_resource_report.md").write_text(_RESOURCE_REPORT, encoding="utf-8")
    store = _FakeStateStore(snap={
        "gptr_resource_report": "", "gptr_resource_checked": True})
    bot = _bare_bot(
        cfg={"output_dir": str(tmp_path), "gptr_resource_report_enabled": True},
        _state_store=store,
        raw_task="t", refined_task="t", plan_text="", plan_directions=[],
        plan_core_questions=[], plan_coverage={}, search_batches=[],
        outline={}, zero_draft="", report_title="r", _material_assessment={},
        chapters_md=[],
        state=SimpleNamespace(search_budget=1, search_spent=0),
        all_materials=[], memory=None,
        _gptr_resource_report="", _gptr_resource_payload={},
        _gptr_resource_sources=[], _gptr_resource_weighted_count=0,
        _gptr_resource_checked=True,
        _outline_version=lambda: "h",
        _flush_search_tracer=lambda: None,
        _save_gap_ledger=lambda: None,
        _save_usage_ledger=lambda: None,
    )
    bot._snapshot_pipeline()
    snap = store.saved["pipeline"]
    assert snap["gptr_resource_checked"] is True
    assert snap["gptr_resource_report"] == ""

    bot2 = _bare_bot(
        cfg={"output_dir": str(tmp_path), "gptr_resource_report_enabled": True},
        _state_store=store,
        state=SimpleNamespace(searched_queries=set(), search_budget=1, search_spent=0),
        all_materials=[], memory=None, searcher=None,
        raw_task="t", refined_task="t",
        outline={}, zero_draft="", chapters_md=[], report_title="r",
        _material_assessment={},
        _gptr_resource_report="", _gptr_resource_payload={},
        _gptr_resource_sources=[], _gptr_resource_weighted_count=0,
        _gptr_resource_checked=False,
    )
    bot2._restore_from_state()
    assert bot2._gptr_resource_checked is True
    # 空结果权威：懒加载不得把旧磁盘文件重新加载回来。
    bot2._ensure_gptr_resource_sources()
    assert bot2._gptr_resource_sources == []


def test_snapshot_and_restore_rebuild_resource_sources(tmp_path):
    store = _FakeStateStore(snap={
        "gptr_resource_report": _RESOURCE_REPORT,
        "gptr_resource_checked": True,
    })
    bot = _bare_bot(
        cfg={"output_dir": str(tmp_path), "gptr_resource_report_enabled": True},
        _state_store=store,
        state=SimpleNamespace(searched_queries=set(), search_budget=1, search_spent=0),
        all_materials=[], memory=None, searcher=None,
        raw_task="t", refined_task="t",
        outline={}, zero_draft="", chapters_md=[], report_title="r",
        _material_assessment={},
        _gptr_resource_report="", _gptr_resource_payload={},
        _gptr_resource_sources=[], _gptr_resource_weighted_count=0,
        _gptr_resource_checked=False,
    )
    bot._restore_from_state()
    assert bot._gptr_resource_checked is True
    assert len(bot._gptr_resource_sources) == 3


def test_ultra_adopt_merges_resource_reports_and_writes_files(tmp_path):
    bot = _bare_bot(
        cfg={
            "output_dir": str(tmp_path),
            "gptr_skeleton_enabled": True,
            "gptr_resource_report_enabled": True,
        },
        all_materials=[],
        memory=None,
        _save_materials=lambda: None,
        _gptr_resource_report="",
        _gptr_resource_payload={},
        _gptr_resource_sources=[],
        _gptr_resource_weighted_count=0,
        _gptr_resource_checked=False,
    )
    bot.state = SimpleNamespace(search_failure=True)
    bot._flush_search_tracer = lambda: None
    bot.raw_report_path = ""
    plan = SimpleNamespace(ultra_plan_id="ud_res", layers=[], batch_mapping=None)
    store = SimpleNamespace(merge_search_calls=lambda **kwargs: {"envelope": {}})
    gptr_port = SimpleNamespace(
        collected_reports=["原始报告"],
        collected_resource_reports=[
            {"substudy_id": "ss_macro", "layer": "macro", "report_text": _RESOURCE_REPORT},
        ],
        collected_skeleton_reports=[],
        collected_tail_materials=[],
    )
    local_port = SimpleNamespace(collected_materials=[])
    bot._adopt_ultra_result(plan, store, str(tmp_path / "artifacts"), gptr_port, local_port)
    report_file = tmp_path / "后台调试" / "gptr_resource_report.md"
    sources_file = tmp_path / "后台调试" / "gptr_resource_sources.json"
    assert report_file.exists() and sources_file.exists()
    assert "【宏观层·信源评估】" in report_file.read_text(encoding="utf-8")
    payload = json.loads(sources_file.read_text(encoding="utf-8"))
    assert len(payload["sources"]) == 3
    assert bot._gptr_resource_checked is True


def test_gptr_search_failure_blocks_stale_resource_lazy_load(tmp_path):
    """GPTR 搜索失败提前返回时关闭懒加载，避免读取同 output_dir 旧任务资源报告。"""
    debug_dir = tmp_path / "后台调试"
    debug_dir.mkdir(parents=True)
    (debug_dir / "gptr_resource_report.md").write_text(
        "【宏观层·信源评估】固态电池旧任务残留\n"
        "### 4.1 旧信源\n"
        "**来源**：[https://old.example/x](https://old.example/x)\n"
        "**推荐等级**：★★★★★\n",
        encoding="utf-8",
    )

    async def _empty_deep_research(*args, **kwargs):
        return ""

    async def _no_ultra():
        return None

    bot = _bare_bot(
        cfg={"output_dir": str(tmp_path), "gptr_resource_report_enabled": True},
        raw_task="无糖茶", refined_task="无糖茶", plan_text="",
        state=SimpleNamespace(search_failure=False, search_budget=1, search_spent=0),
        all_materials=[], memory=None,
        _gptr_resource_report="", _gptr_resource_payload={},
        _gptr_resource_sources=[], _gptr_resource_weighted_count=0,
        _gptr_resource_checked=False,
    )
    bot.searcher = SimpleNamespace(
        search_failure=True, last_meta={}, deep_research=_empty_deep_research)
    bot._maybe_run_ultra_depth = _no_ultra
    bot._record_gptr_session = lambda *a, **k: None

    asyncio.run(bot.depth_search())

    assert bot._gptr_resource_checked is True
    bot._ensure_gptr_resource_sources()
    assert bot._gptr_resource_report == ""
    assert bot._gptr_resource_sources == []


def test_resource_report_debug_artifacts_isolated_by_task_id(tmp_path):
    """共享 output_dir 时，task_id 不同的任务不互相读取资源报告。"""
    bot_a = _bare_bot(
        cfg={
            "output_dir": str(tmp_path),
            "task_id": "task_a",
            "gptr_resource_report_enabled": True,
        },
        all_materials=[], memory=None,
        _gptr_resource_report="", _gptr_resource_payload={},
        _gptr_resource_sources=[], _gptr_resource_weighted_count=0,
        _gptr_resource_checked=False,
        _save_materials=lambda: None,
    )
    bot_a.searcher = None
    assert bot_a._adopt_gptr_resource_report(_RESOURCE_REPORT) is True
    report_file = tmp_path / "后台调试" / "task_a" / "gptr_resource_report.md"
    sources_file = tmp_path / "后台调试" / "task_a" / "gptr_resource_sources.json"
    assert report_file.exists() and sources_file.exists()
    assert not (tmp_path / "后台调试" / "gptr_resource_report.md").exists()

    bot_b = _bare_bot(
        cfg={
            "output_dir": str(tmp_path),
            "task_id": "task_b",
            "gptr_resource_report_enabled": True,
        },
        all_materials=[], memory=None,
        _gptr_resource_report="", _gptr_resource_payload={},
        _gptr_resource_sources=[], _gptr_resource_weighted_count=0,
        _gptr_resource_checked=False,
        _save_materials=lambda: None,
    )
    bot_b.searcher = None
    bot_b._ensure_gptr_resource_sources()
    assert bot_b._gptr_resource_report == ""
    assert bot_b._gptr_resource_sources == []
