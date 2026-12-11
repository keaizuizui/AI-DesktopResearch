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
    behavior_passed = behavior_failed = 0
    structure_passed = structure_failed = 0

    def check(name, condition, detail="", kind="behavior"):
        nonlocal behavior_passed, behavior_failed
        nonlocal structure_passed, structure_failed
        if kind == "structure":
            if condition:
                structure_passed += 1
            else:
                structure_failed += 1
                print(f"  ✗ [structure/env] {name} — {detail}")
            return
        if condition:
            behavior_passed += 1
        else:
            behavior_failed += 1
            print(f"  ✗ [behavior] {name} — {detail}")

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

    answered_task = (
        "调研2025年中国新能源汽车市场\n\n"
        "【用户补充信息】只调研上海市的充电桩政策细节"
    )
    answered_q = _build_enriched_query(answered_task, plan)
    check(
        "澄清追加段不污染GPTR主查询",
        "充电桩政策细节" not in answered_q and "新能源汽车" in answered_q,
        answered_q,
    )

    qs3a = _build_parallel_queries("调研2025年中国新能源汽车市场", plan, max_queries=3)
    check("正常拆分3条", len(qs3a) == 3, f"实际{len(qs3a)}条")
    for i, query in enumerate(qs3a):
        check(f"子查询{i+1}<=400字", len(query) <= 400)

    plan_small = "【建议调研方向】\n1. 中国新能源汽车市场规模和增长趋势\n\n【核心追问】\n1. 2025年新能源汽车市场规模预计达到多少？"
    qs3b = _build_parallel_queries("调研任务", plan_small, max_queries=3)
    check("方向不足降级>=1条", len(qs3b) >= 1)

    qs3c = _build_parallel_queries("调研任务", "无结构的plan文本", max_queries=3)
    check("无方向兜底1条", len(qs3c) == 1)

    # 以下 11 项只是环境/结构/字面量检查：4 个正则样例、2 个 dict 默认值、
    # 方法存在、参数签名、3 个文件语法。保留用于诊断，但不计入行为检查。
    patterns = [
        ("###标题", True), ("### 标题", True), ("## 标题", False),
        ("#### 标题", True),
    ]
    for text, should_match in patterns:
        check(
            f"正则 {repr(text)}",
            bool(re.match(r"^###\s*", text)) == should_match,
            kind="structure",
        )

    check("默认False", {}.get("enable_gptr_parallel", False) is False,
          kind="structure")
    check("显式False", {"enable_gptr_parallel": False}.get("enable_gptr_parallel") is False,
          kind="structure")
    check("方法存在", hasattr(GPTRResearcherAdapter, "conduct_research_parallel"),
          kind="structure")
    params = list(inspect.signature(GPTRResearcherAdapter.conduct_research_parallel).parameters)
    check("参数签名", "plan_text" in params and "refined_task" in params,
          kind="structure")

    for filename in ("search.py", "engine.py", "config.py"):
        try:
            py_compile.compile(str(TOOL_DIR / filename), doraise=True)
            check(f"{filename}语法OK", True, kind="structure")
        except py_compile.PyCompileError as exc:
            check(f"{filename}语法OK", False, str(exc), kind="structure")

    failed = behavior_failed + structure_failed
    if failed:
        raise AssertionError(
            f"回归测试失败：behavior {behavior_failed}，"
            f"structure/env {structure_failed}"
        )
    # pytest 会把非 None 返回值的测试函数判为失败；直接运行时由本模块保存
    # 最近一次分类计数供 main() 使用。
    global last_summary
    last_summary = {
        "behavior": (behavior_passed, behavior_failed),
        "structure": (structure_passed, structure_failed),
    }


last_summary = None


def main():
    global last_summary
    try:
        test_regression_checks()
    except AssertionError as exc:
        print(exc)
        return 1
    stats = last_summary or {"behavior": (0, 0), "structure": (0, 0)}
    bp, bf = stats["behavior"]
    sp, sf = stats["structure"]
    print(f"BEHAVIOR: {bp} passed, {bf} failed")
    print(f"STRUCTURE/ENV: {sp} passed, {sf} failed")
    print(f"TOTAL: {bp + sp} passed, {bf + sf} failed（结构检查不计入 behavior）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
