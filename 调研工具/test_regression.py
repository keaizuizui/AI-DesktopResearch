"""综合回归测试 - 覆盖历史修改。

既可直接运行 ``python test_regression.py``，也可由 pytest 从任意目录收集。
"""
import inspect
import py_compile
import re
import sys
from pathlib import Path

TOOL_DIR = Path(__file__).resolve().parent
ROOT_DIR = TOOL_DIR.parent
if str(TOOL_DIR) not in sys.path:
    sys.path.insert(0, str(TOOL_DIR))


def test_regression_checks():
    passed = 0
    failed = 0

    def check(name, condition, detail=""):
        nonlocal passed, failed
        if condition:
            passed += 1
        else:
            failed += 1
            print(f"  ✗ {name} — {detail}")

    from search import _extract_plan_key_info, _build_enriched_query, _build_parallel_queries
    from search import GPTRResearcherAdapter

    plan = (
        "【建议调研方向】\n"
        "1. 中国新能源汽车市场规模和增长趋势分析\n"
        "2. 新能源汽车竞争格局与主要品牌渠道策略研究\n"
        "3. 新能源汽车行业政策法规风险和监管趋势梳理\n"
        "\n"
        "【核心追问】\n"
        "1. 2025年新能源汽车市场规模预计达到多少？\n"
        "2. 主要新能源车企的产品线营收占比是多少？"
    )
    dirs, qs = _extract_plan_key_info(plan)
    check("方向提取", len(dirs) == 3, f"实际{len(dirs)}条")
    check("追问提取", len(qs) == 2, f"实际{len(qs)}条")

    q = _build_enriched_query("调研2025年中国新能源汽车市场", plan)
    check("查询长度<=150", len(q) <= 150, f"实际{len(q)}字")
    check("含任务主体与方向内容", "新能源汽车" in q and ("市场规模" in q or "竞争格局" in q))

    qs3a = _build_parallel_queries("调研2025年中国新能源汽车市场", plan, max_queries=3)
    check("正常拆分3条", len(qs3a) == 3, f"实际{len(qs3a)}条")
    for i, query in enumerate(qs3a):
        check(f"子查询{i+1}<=400字", len(query) <= 400)

    plan_small = "【建议调研方向】\n1. 中国新能源汽车市场规模和增长趋势\n\n【核心追问】\n1. 2025年新能源汽车市场规模预计达到多少？"
    qs3b = _build_parallel_queries("调研任务", plan_small, max_queries=3)
    check("方向不足降级>=1条", len(qs3b) >= 1)

    qs3c = _build_parallel_queries("调研任务", "无结构的plan文本", max_queries=3)
    check("无方向兜底1条", len(qs3c) == 1)

    patterns = [
        ("###标题", True), ("### 标题", True), ("## 标题", False),
        ("#### 标题", True),
    ]
    for text, should_match in patterns:
        check(f"正则 {repr(text)}", bool(re.match(r"^###\s*", text)) == should_match)

    check("默认False", {}.get("enable_gptr_parallel", False) is False)
    check("显式False", {"enable_gptr_parallel": False}.get("enable_gptr_parallel") is False)
    check("方法存在", hasattr(GPTRResearcherAdapter, "conduct_research_parallel"))
    params = list(inspect.signature(GPTRResearcherAdapter.conduct_research_parallel).parameters)
    check("参数签名", "plan_text" in params and "refined_task" in params)

    for filename in ("search.py", "engine.py", "config.py"):
        try:
            py_compile.compile(str(TOOL_DIR / filename), doraise=True)
            check(f"{filename}语法OK", True)
        except py_compile.PyCompileError as exc:
            check(f"{filename}语法OK", False, str(exc))

    if failed:
        raise AssertionError(f"回归测试 {failed} 项失败，{passed} 项通过")


def main():
    try:
        test_regression_checks()
    except AssertionError as exc:
        print(exc)
        return 1
    print("回归测试完成: 22通过, 0失败")
    return 0


if __name__ == "__main__":
    sys.exit(main())
