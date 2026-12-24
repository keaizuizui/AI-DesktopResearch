#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""小醉桌面研究 CLI：无 GUI 运行调研任务和评测题库。

用法：
    python cli.py run "分析中国无糖茶市场" --pages 30
    python cli.py eval --limit 3
"""
import argparse
import asyncio
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RESEARCH_DIR = ROOT / "调研工具"
PACKAGED_MODE = not RESEARCH_DIR.is_dir()
if PACKAGED_MODE:
    # wheel 将无 __init__.py 的中文目录映射为 research_tool；其模块沿用
    # 顶层 import（config/engine/search），因此把映射目录加入 sys.path。
    try:
        import research_tool as _research_tool_pkg
    except ImportError:
        _research_tool_pkg = None
    if _research_tool_pkg is not None:
        package_file = getattr(_research_tool_pkg, "__file__", None)
        if package_file:
            RESEARCH_DIR = Path(package_file).resolve().parent
        else:
            # research_tool 没有 __init__.py，安装后是 namespace package。
            RESEARCH_DIR = Path(next(iter(_research_tool_pkg.__path__))).resolve()
    else:
        fallback = os.environ.get("XIAOZUI_RESEARCH_DIR", "")
        if not fallback:
            raise SystemExit(
                "找不到调研工具目录：请重新安装完整 wheel，或设置 "
                "XIAOZUI_RESEARCH_DIR 指向源码目录")
        RESEARCH_DIR = Path(fallback)
sys.path.insert(0, str(RESEARCH_DIR))

from config import load_config, apply_config_to_env  # noqa: E402
from engine import FusionResearchBot  # noqa: E402
from deliverables import DeliverableCompiler  # noqa: E402


_ULTRA_TEMPLATE_ALIASES = {  # [Phase3 Step11] 计划短别名 -> Step4 真实模板枚举
    "pano": "pano_three_layer",
    "ent": "ent_breadth",
}


def _normalize_ultra_template(value) -> str:
    """把 CLI/配置中的模板短别名归一到真实枚举；未知值原样小写返回（内核再兜底）。"""
    text = str(value or "pano_three_layer").strip().lower()
    return _ULTRA_TEMPLATE_ALIASES.get(text, text)


def build_cfg(args) -> dict:
    """加载配置并应用 CLI 覆盖项。"""
    cfg = load_config(getattr(args, "preset", None))
    if getattr(args, "output_dir", None):
        cfg["output_dir"] = str(Path(args.output_dir).expanduser().resolve())
    if getattr(args, "pages", None):
        cfg["max_pages"] = args.pages
    # 遗留 V15 管线已退役：--mode deep 改为新三层超深度引擎（与 GUI deep 对齐）。
    cfg["v15_mode_forced"] = False
    cli_mode_deep = getattr(args, "mode", None) == "deep"
    if cli_mode_deep:
        cfg["ultra_depth_mode"] = "auto"
        cfg["ultra_template"] = "pano_three_layer"
        cfg["ultra_min_pages"] = 40

    # [Phase3 Step11] 三层超深度加法配置：优先级 CLI 显式 > cfg 文件 > 安全缺省。
    # eval 子 parser 没有这些参数，getattr 缺省保证其 build_cfg 行为不变。
    cfg.setdefault("ultra_depth_mode", "off")
    cfg.setdefault("ultra_min_pages", 40)
    cfg.setdefault("ultra_template", "pano_three_layer")
    cfg.setdefault("ultra_gptr_granularity", "layer")
    cfg.setdefault("ultra_fail_policy", "continue_isolated")
    cfg.setdefault("ultra_resume", "skip_completed")
    cfg.setdefault("confirm_ultra_spend", False)

    cli_ultra_depth = getattr(args, "ultra_depth", None)
    if cli_ultra_depth is not None:
        cfg["ultra_depth_mode"] = cli_ultra_depth
    cli_min_pages = getattr(args, "ultra_min_pages", None)
    if cli_min_pages is not None:
        cfg["ultra_min_pages"] = int(cli_min_pages)
    cli_template = getattr(args, "ultra_template", None)
    if cli_template is not None:
        cfg["ultra_template"] = _normalize_ultra_template(cli_template)
    else:
        # 配置文件里也可能写计划短别名 pano/ent，统一归一。
        cfg["ultra_template"] = _normalize_ultra_template(cfg.get("ultra_template"))
    cli_granularity = getattr(args, "ultra_granularity", None)
    if cli_granularity is not None:
        cfg["ultra_gptr_granularity"] = cli_granularity
    cli_fail_policy = getattr(args, "ultra_fail_policy", None)
    if cli_fail_policy is not None:
        cfg["ultra_fail_policy"] = cli_fail_policy
    cli_resume = getattr(args, "ultra_resume", None)
    if cli_resume is not None:
        cfg["ultra_resume"] = cli_resume
    # 一次性运行时确认：只认本次 CLI flag 或 --mode deep 的显式超深度选择；
    # 配置文件/预设里的同名字段一律忽略。
    cfg["confirm_ultra_spend"] = (
        bool(getattr(args, "confirm_ultra_spend", False)) or cli_mode_deep)
    return cfg


def reset_gptr_connectivity_cooldown() -> None:
    """只清空 GPTR 服务连通性冷却，保留查询去重、预算和其他运行状态。

    评测题与题之间必须独立尝试本机服务；进程级冷却字典若不清空，第一题
    服务未启动会让后续所有题直接跳过 GPTR。这里不重建 SearchManager，也
    不清除 searched_queries / 缓存 / 预算。
    """
    try:
        import search as search_module
    except ImportError:
        return
    reset = getattr(search_module, "reset_gptr_circuit", None)
    if callable(reset):
        reset()
        return
    cooldowns = getattr(search_module, "_GPTR_UNAVAILABLE_UNTIL", None)
    if isinstance(cooldowns, dict):
        cooldowns.clear()


def missing_gptr_modules() -> list:
    """返回本地 GPTR 服务所需、但当前解释器缺失的核心模块。"""
    import importlib.util

    required = (
        "langchain_core",
        "langchain_community",
        "langchain_classic",
        "langchain_text_splitters",
        "langchain_openai",
        "tiktoken",
        "aiofiles",
        "json_repair",
        "markdown",
        "arxiv",
        "pdfplumber",
        "aiohttp",
        "colorama",
    )
    missing = []
    vendored_gptr = ROOT / "third_party" / "gpt_researcher" / "gpt_researcher" / "__init__.py"
    if vendored_gptr.is_file():
        # 不要求安装 PyPI gpt-researcher；来源由 GPTR 服务启动时的 vendor guard 校验。
        try:
            from gptr_service.core.vendor_guard import validate_vendored_gptr
            validate_vendored_gptr(
                search_paths=[str(ROOT / "third_party" / "gpt_researcher")],
                expected_package=vendored_gptr.parent,
            )
        except RuntimeError:
            missing.append("gpt_researcher[patched-vendor-manifest]")
    else:
        # wheel/其他安装形态从已安装的补丁包读取清单；上游 PyPI 包会在此失败。
        try:
            from gptr_service.core.vendor_guard import validate_vendored_gptr
            validate_vendored_gptr()
        except (ImportError, RuntimeError):
            missing.append("gpt_researcher[xiaozui-patched-bundle]")
    for name in required:
        try:
            if importlib.util.find_spec(name) is None:
                missing.append(name)
        except (ImportError, ModuleNotFoundError, ValueError):
            missing.append(name)
    return missing


def _gptr_dependency_startup_error(bot, cfg: dict) -> str:
    """仅在自动拉起的 GPTR 进程已退出且核心依赖缺失时给出安装提示。"""
    if not cfg.get("gptr_auto_start", True):
        return ""
    gptr = getattr(getattr(bot, "searcher", None), "gptr", None)
    if gptr is None or not getattr(gptr, "_auto_start_attempted", False):
        return ""
    process = getattr(gptr, "_service_proc", None)
    if process is None:
        return ""
    try:
        if process.poll() is None:
            return ""
    except Exception:
        return ""
    missing = missing_gptr_modules()
    if not missing:
        return ""
    return (
        "GPTR 本地服务自动启动失败，当前 Python 环境缺少核心依赖或补丁版来源无效："
        + ", ".join(missing)
        + "。请安装带 GPTR 扩展的发行包：GitHub Release 下载的 wheel 执行 "
        "python -m pip install \"<下载的 .whl 路径>[gptr]\"（例如 "
        "python -m pip install \".\\xiaozui_research-1.3.0-py3-none-any.whl[gptr]\"），注意不要漏掉 [gptr]；"
        "从代码镜像/PyPI 安装可执行 python -m pip install \"xiaozui-research[gptr]\"；"
        "源码运行可执行 python -m pip install -e \".[gptr]\"，并恢复完整的 "
        "third_party/gpt_researcher。不要用 PyPI gpt-researcher 替代仓库补丁版。"
        "若使用已独立运行且健康的 GPTR 服务，请检查 gptr_service_url。"
    )


def _pipeline_mode(bot) -> object:
    getter = getattr(bot, "get_pipeline_mode", None)
    if callable(getter):
        try:
            value = getter()
            if value:
                return value
        except Exception:
            pass
    store = getattr(bot, "_state_store", None)
    data = getattr(store, "data", None)
    if isinstance(data, dict) and data.get("pipeline_mode"):
        return data["pipeline_mode"]
    return getattr(bot, "pipeline_mode", None)


def _clarification_answered(bot, metrics: dict) -> bool:
    explicit = metrics.get("clarification_answered")
    if explicit is not None:
        return bool(explicit)
    if metrics.get("clarification_skipped"):
        return False
    refined_task = str(getattr(bot, "refined_task", "") or "")
    return any(marker in refined_task for marker in (
        "【用户补充信息】", "【澄清问题自动回答】"
    ))


def clarification_display(metrics: dict):
    """返回评测记录顶层的（状态, 问题数）；旧替身缺字段时标为未采集。"""
    if ("clarification_question_count" not in metrics
            and "clarification_skipped" not in metrics):
        return "未采集", None
    has_count = "clarification_question_count" in metrics
    try:
        count = int(metrics.get("clarification_question_count", 0) or 0) if has_count else None
    except (TypeError, ValueError):
        count = None
    if metrics.get("clarification_answered") and count != 0:
        return "已澄清", count
    if metrics.get("clarification_skipped"):
        return "未澄清", count
    if count == 0:
        return "不适用", 0
    if count is None:
        return "未采集", None
    return "未澄清", count


def collect_metrics(bot, elapsed: float) -> dict:
    """从 bot 收集评测指标。"""
    ledger = getattr(bot, "claim_ledger", None)
    claims = ledger.get_all_claims() if ledger else []
    by_status = {}
    for c in claims:
        key = getattr(c.status, "value", str(c.status))
        by_status[key] = by_status.get(key, 0) + 1
    gate = getattr(bot, "_last_gate_result", None)
    quality = getattr(bot, "_last_quality_report", {}) or {}
    cost = None
    if getattr(bot, "cost_tracker", None):
        try:
            cost = bot.cost_tracker.get_total()
        except Exception:
            cost = None
    metrics = {
        "elapsed_sec": elapsed,
        "materials": len(getattr(bot, "all_materials", []) or []),
        "chapters": len(getattr(bot, "chapters_md", []) or []),
        "claims_total": len(claims),
        "claims_by_status": by_status,
        "support_ratio": quality.get("citation_support_ratio"),
        "gate_passed": getattr(gate, "passed", None),
        "gate_summary": getattr(gate, "summary", ""),
        "quality_overall": quality.get("overall_quality"),
        "cost_estimated": cost,
        "coverage_notes": list(getattr(bot, "_coverage_notes", []) or []),
        "pipeline_mode": _pipeline_mode(bot),
    }
    get_eval_metrics = getattr(bot, "get_eval_metrics", None)
    if callable(get_eval_metrics):
        try:
            extra = get_eval_metrics() or {}
            if isinstance(extra, dict):
                # 不允许覆盖 CLI 的运行/交付基础字段；pipeline_mode 是例外：
                # 引擎以后若直接提供，应优先于外部读取 state 的兼容推断。
                for key, value in extra.items():
                    if key not in metrics:
                        metrics[key] = value
                    elif key == "pipeline_mode" and value:
                        metrics[key] = value
        except Exception as exc:
            metrics["eval_metrics_error"] = f"{type(exc).__name__}: {exc}"
    metrics["clarification_answered"] = _clarification_answered(bot, metrics)
    if (metrics["clarification_answered"]
            and not metrics.get("clarification_question_count")):
        # 引擎对 callback 自动回答路径不保存 last_clarification。只统计
        # 注入文本中的 Q: 行数，不提取/回传问题或答案正文。
        refined_task = str(getattr(bot, "refined_task", "") or "")
        section = refined_task.split("【澄清问题自动回答】", 1)[-1]
        answered_count = len(re.findall(r"(?m)^Q[:：]\s*", section))
        if answered_count:
            metrics["clarification_question_count"] = answered_count
    status, count = clarification_display(metrics)
    metrics["clarification_status"] = status
    if count is not None:
        metrics["clarification_question_count"] = count
    return metrics


def _new_task_id() -> str:
    stamp = time.strftime("%Y%m%d_%H%M%S")
    return f"cli_{stamp}_{uuid.uuid4().hex[:10]}"


def _safe_path_part(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value or "question")).strip("._")
    return cleaned[:80] or "question"


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("必须是正整数") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("必须是正整数（不能为 0 或负数）")
    return number


def run_single(task: str, cfg: dict, deliver: bool = True) -> dict:
    """跑一个任务并返回指标；交付失败只记录，不掩盖调研结果。

    每次普通 CLI 运行都使用新 task_id，避免 engine 按秒生成的 ID 撞车并恢复
    旧状态。只有调用方显式提供 resume_task_id 时才允许续跑。
    """
    run_cfg = dict(cfg)
    resume_id = str(run_cfg.get("resume_task_id") or "").strip()
    if resume_id:
        run_cfg["task_id"] = resume_id
    else:
        run_cfg.pop("resume_task_id", None)
        run_cfg["task_id"] = _new_task_id()

    apply_config_to_env(run_cfg)
    # 每题独立：只清 GPTR 连通性冷却，其他去重/预算/缓存状态保持不变。
    reset_gptr_connectivity_cooldown()
    started = time.time()
    user_keys = run_cfg.get("_user_set_keys")
    budget_explicit = ("max_search_budget" in user_keys
                       if isinstance(user_keys, set) else None)
    bot = FusionResearchBot(
        run_cfg, gui=None,
        search_budget=run_cfg.get("max_search_budget"),
        search_budget_explicit=budget_explicit,
    )
    # 在 run 前显式声明；构造后赋值也兼容保留旧构造签名的 bot/测试替身。
    bot.delivery_required = deliver
    try:
        asyncio.run(bot.run(task))
    except Exception as exc:
        hint = _gptr_dependency_startup_error(bot, run_cfg)
        if hint:
            raise RuntimeError(f"{exc}\n{hint}") from exc
        raise
    # 某些引擎路径会把 GPTR 搜索失败降级为空素材后继续；缺 extra 导致自动
    # 启动进程已退出时仍需明确告知安装方式，不能让用户误以为只是无信源。
    hint = _gptr_dependency_startup_error(bot, run_cfg)
    if hint:
        raise RuntimeError(hint)
    metrics = collect_metrics(bot, round(time.time() - started, 1))
    metrics["task"] = task
    metrics["task_id"] = run_cfg["task_id"]
    metrics["report_title"] = getattr(bot, "report_title", "")
    metrics["run_completed"] = True
    metrics["report_delivered"] = False if deliver else None
    if not deliver:
        # --no-deliver 明确只要求引擎完成；即使恢复的是待 Word 交付任务，
        # 也不能在状态库中留下虚假的未完成项。
        complete_without_delivery = getattr(
            bot, "mark_engine_completed_without_delivery", None)
        if callable(complete_without_delivery):
            complete_without_delivery()
        else:
            store = getattr(bot, "_state_store", None)
            complete = getattr(store, "complete", None)
            if callable(complete):
                complete()
    if deliver:
        try:
            compiler = DeliverableCompiler(run_cfg["output_dir"], run_cfg, bot.llm)
            # 与 GUI 使用同一交付边界：成功才 complete，失败只重开 output。
            deliver_report = getattr(bot, "deliver_compiled_report", None)
            if callable(deliver_report):
                path = deliver_report(compiler=compiler)
            else:
                path = compiler.compile_word(
                    bot.report_title,
                    bot.chapters_md,
                    bot.add_action_plan(),
                    source_appendix=bot._get_source_appendix(),
                    coverage_notes=getattr(bot, "_coverage_notes", None),
                )
                mark_delivered = getattr(bot, "mark_output_delivered", None)
                if callable(mark_delivered):
                    mark_delivered(str(path or ""))
            metrics["report_path"] = str(path)
            metrics["report_delivered"] = True
        except Exception as e:
            mark_failed = getattr(bot, "mark_output_failed", None)
            if callable(mark_failed):
                try:
                    mark_failed(e)
                except Exception as mark_exc:
                    metrics["state_mark_error"] = (
                        f"{type(mark_exc).__name__}: {mark_exc}"
                    )
            metrics["deliver_error"] = f"{type(e).__name__}: {e}"
    return metrics


def _require_key(cfg: dict) -> bool:
    if cfg.get("llm_api_key") or os.environ.get("OPENAI_API_KEY"):
        return True
    print("未配置 llm_api_key。请先在 GUI 的【配置】中保存，或设置 research_config.json。")
    return False


def _build_cli_ultra_preview_decomp(task: str, cfg: dict):
    """构造 dry-run 预览专用最小两层 DecompositionPlan（不调用 LLM、不读真实拆解产物）。

    两层（macro/micro）经 pano 模板复制为三层矩阵，足以确定性预览 gate、totals 与 Q-MAP。
    """
    from shared.planning.model import DecompositionPlan, PlanBatch, PlanQuery

    title = str(task or "cli_ultra_preview")[:40]
    specs = (
        ("pb_0001", "macro", f"{title}｜宏观概览",
         ("宏观背景与政策口径", "市场总量与周期阶段")),
        ("pb_0002", "micro", f"{title}｜微观竞品",
         ("主要竞品与份额", "竞品技术路线差异")),
    )
    batches = []
    for index, (batch_id, layer, batch_title, query_texts) in enumerate(specs, start=1):
        queries = [
            PlanQuery(text=text, ordinal=ordinal)
            for ordinal, text in enumerate(query_texts, start=1)
        ]
        batches.append(PlanBatch(
            index=index, title=batch_title, layer=layer,
            queries=queries, batch_id=batch_id,
        ))
    task_id = str(cfg.get("task_id") or "cli_ultra_preview")
    return DecompositionPlan(
        plan_id="plan_cli_ultra_preview",
        task_id=task_id,
        batches=batches,
        local_query_rounds=int(cfg.get("ultra_local_rounds", 2) or 2),
        # [Phase3 F3 修复] G3-ITER 未批准：缺省恒 None（不下发 max_iterations）。
        gptr_iterations=cfg.get("ultra_gptr_iterations"),
        substudy_ids=["ss_main_cli_preview"],
    )


def _build_ultra_dry_run_preview(cfg: dict, task: str) -> dict:
    """[Phase3 Step11] 纯离线 gate 判定 + 计划编译 + Q-MAP 预览，并原子落盘预览 JSON。

    只使用 shared 内核的纯函数/编译器与本地文件写入；不 import/实例化
    ResearchOrchestrator，不调用 run_single/FusionResearchBot，不发任何网络请求。
    """
    from shared.orchestration.gate import evaluate_ultra_gate
    from shared.orchestration import planner as ultra_planner
    from shared.planning.parser import to_legacy_search_batches
    from shared.planning.qmap import map_plan_batches_to_legacy

    mode = str(cfg.get("ultra_depth_mode", "off") or "off").strip().lower()
    threshold = int(cfg.get("ultra_min_pages", 40) or 40)
    gate_decision = evaluate_ultra_gate(
        mode=mode,
        target_pages=cfg.get("max_pages"),
        threshold=threshold,
        source_pages="explicit_cli",
    )

    decomp = _build_cli_ultra_preview_decomp(task, cfg)
    template = _normalize_ultra_template(cfg.get("ultra_template"))
    granularity = str(cfg.get("ultra_gptr_granularity", "layer") or "layer").strip().lower()
    if granularity not in ("layer", "batch", "none"):
        granularity = "layer"
    resume = str(cfg.get("ultra_resume", "skip_completed") or "skip_completed").strip().lower()
    if resume not in ("skip_completed", "rerun_failed", "fresh"):
        resume = "skip_completed"

    plan = ultra_planner.compile_ultra_plan(
        decomp,
        task_id=str(cfg.get("task_id") or "cli_ultra_preview"),
        plan_id="plan_cli_ultra_preview",
        template=template,
        granularity=granularity,
        local_query_rounds=int(cfg.get("ultra_local_rounds", 2) or 2),
        # [Phase3 F3 修复] G3-ITER 未批准：缺省恒 None（不下发 max_iterations）。
        gptr_iterations=cfg.get("ultra_gptr_iterations"),
        gate=gate_decision,
        resume_strategy=resume,
    )

    # Q-MAP：用同一 decomp 生成带 pb_ 外键的旧批视图，再做确定性 plan_sourced 1:1 映射。
    legacy_batches = to_legacy_search_batches(decomp, with_batch_id=True)
    mappings = map_plan_batches_to_legacy(decomp, legacy_batches)
    plan.batch_mapping = mappings

    payload = plan.to_dict()
    artifact_dir = Path(str(cfg.get("output_dir") or ".")) / "artifacts" / "ultra_depth"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    plan_path = artifact_dir / "ultra_depth_plan.json"
    tmp_path = plan_path.with_name(plan_path.name + ".tmp")
    tmp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    tmp_path.replace(plan_path)

    return {
        "plan_path": str(plan_path),
        "executable": bool(plan.executable),
        "status": plan.status,
        "gate": gate_decision.to_dict(),
        "totals": dict(plan.totals or {}),
        "batch_mapping": [mapping.to_dict() for mapping in mappings],
    }


def cmd_run(args) -> int:
    cfg = build_cfg(args)
    if args.dry_run:
        payload = {
            "output_dir": cfg.get("output_dir"),
            "max_pages": cfg.get("max_pages"),
            "v15_mode_forced": cfg.get("v15_mode_forced", False),
            "has_llm_key": bool(cfg.get("llm_api_key")),
        }
        # [Phase3 Step11] auto/on 附加离线超深度编译预览；off/缺省保持旧四键逐字不变。
        ultra_mode = str(cfg.get("ultra_depth_mode", "off") or "off").strip().lower()
        if ultra_mode in ("auto", "on"):
            payload["ultra_preview"] = _build_ultra_dry_run_preview(cfg, args.task)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if not _require_key(cfg):
        return 2
    if args.resume_task_id:
        cfg["resume_task_id"] = args.resume_task_id
    else:
        cfg.pop("resume_task_id", None)
    metrics = run_single(args.task, cfg, deliver=not args.no_deliver)
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    return 1 if metrics.get("deliver_error") else 0


def _load_questions(path: str) -> list:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get("questions", [])
    if not isinstance(data, list) or not data:
        raise SystemExit("题库格式错误：需要非空数组或 {\"questions\": [...]}")

    # 在 --only/--limit 筛选前校验全部条目，避免坏题被截掉后误报通过。
    seen_ids = set()
    for index, question in enumerate(data, start=1):
        if not isinstance(question, dict):
            raise SystemExit(f"题库第 {index} 条格式错误：应为对象")
        qid = str(question.get("id") or f"Q{index}").strip()
        question["id"] = qid
        task = question.get("task")
        if qid in seen_ids:
            raise SystemExit(f"题库第 {index} 条 id 重复：{qid}")
        seen_ids.add(qid)
        if not isinstance(task, str) or not task.strip():
            raise SystemExit(f"题库第 {index} 条（{qid}）缺少非空 task")
        if question.get("pages") is not None:
            try:
                if int(question["pages"]) <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                raise SystemExit(f"题库第 {index} 条（{qid}）pages 必须为正整数")
    return data


def _write_summary(results_dir: Path, run_id: str, results: list):
    lines = [
        f"# 评测结果 {run_id}",
        "",
        f"- 题目数：{len(results)}",
        f"- 执行完成：{sum(1 for r in results if r.get('run_completed'))}",
        f"- 报告交付：{sum(1 for r in results if r.get('report_delivered') is True)}",
        f"- 门禁通过：{sum(1 for r in results if r.get('gate_passed') is True)}",
        f"- 未澄清：{sum(1 for r in results if r.get('clarification_status') == '未澄清')}",
        f"- 已澄清：{sum(1 for r in results if r.get('clarification_status') == '已澄清')}",
        f"- 不适用：{sum(1 for r in results if r.get('clarification_status') == '不适用')}",
        "",
        "> 澄清指标是 CLI 无头模式口径：无 GUI 且未配置 clarify_callback 时，"
        "必问不会等待或自动回答；“未澄清”不等于 GUI 全流程未澄清。",
        "",
        "| ID | 执行 | 交付 | 澄清 | 问题数 | 管线 | 耗时(s) | 素材 | 声明 | 支持率 | 门禁 | 成本估算 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        m = r.get("metrics", {})
        delivered = r.get("report_delivered")
        status = r.get("clarification_status") or "未采集"
        question_count = r.get("clarification_question_count")
        if question_count is None:
            question_count = "—"
        lines.append(
            f"| {r['id']} | {'完成' if r.get('run_completed') else '失败'} | "
            f"{'成功' if delivered is True else '失败' if delivered is False else '未要求'} | "
            f"{status} | {question_count} | {r.get('pipeline_mode') or m.get('pipeline_mode') or '—'} | "
            f"{m.get('elapsed_sec', '—')} | {m.get('materials', '—')} | "
            f"{m.get('claims_total', '—')} | {m.get('support_ratio', '—')} | "
            f"{'通过' if r.get('gate_passed') else '不通过' if r.get('gate_passed') is False else '—'} | "
            f"{m.get('cost_estimated', '—')} |"
        )
    (results_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def cmd_eval(args) -> int:
    questions = _load_questions(args.questions)
    if args.only:
        wanted = {x.strip() for x in args.only.split(",") if x.strip()}
        questions = [q for q in questions if q.get("id") in wanted]
    if args.limit:
        questions = questions[: args.limit]
    if not questions:
        print("没有匹配的题目")
        return 2

    if args.dry_run:
        for q in questions:
            print(f"{q.get('id')}: {q.get('task')}")
        print(f"共 {len(questions)} 题；题库校验通过")
        return 0

    cfg = build_cfg(args)
    if not _require_key(cfg):
        return 2

    run_id = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
    results_dir = Path(args.results_dir).expanduser().resolve() / run_id
    results_dir.mkdir(parents=True, exist_ok=False)

    results = []
    for index, q in enumerate(questions, start=1):
        qid = q["id"]
        local_cfg = dict(cfg)
        # output_dir 同时承载 task_state、调试产物与 .cache 搜索缓存；
        # 每题独立目录即可隔离状态，且无需修改 engine。
        question_dir = results_dir / "cases" / f"{index:03d}_{_safe_path_part(qid)}"
        question_dir.mkdir(parents=True, exist_ok=False)
        local_cfg["output_dir"] = str(question_dir)
        local_cfg.pop("task_id", None)
        local_cfg.pop("resume_task_id", None)
        if q.get("pages") and not args.pages:
            local_cfg["max_pages"] = int(q["pages"])
        if q.get("mode") and not args.mode:
            if q["mode"] == "deep":
                # 评测题的 deep 同样走新三层引擎（非交互，视为明确花费授权）。
                local_cfg["v15_mode_forced"] = False
                local_cfg["ultra_depth_mode"] = "auto"
                local_cfg["ultra_template"] = "pano_three_layer"
                local_cfg["ultra_min_pages"] = 40
                local_cfg["confirm_ultra_spend"] = True
            else:
                local_cfg["v15_mode_forced"] = False
        print(f"[评测] {qid} 开始：{q.get('task')}")
        try:
            metrics = run_single(q["task"], local_cfg, deliver=not args.no_deliver)
            report_delivered = metrics.get("report_delivered")
            if report_delivered is None and not args.no_deliver:
                # 兼容旧调用方/测试替身：有交付路径且无交付异常才算成功。
                report_delivered = bool(metrics.get("report_path")) and not metrics.get("deliver_error")
            clarification_status, clarification_count = clarification_display(metrics)
            record = {
                "id": qid,
                "ok": True,
                "run_completed": True,
                "report_delivered": report_delivered,
                "gate_passed": metrics.get("gate_passed"),
                "pipeline_mode": metrics.get("pipeline_mode"),
                "clarification_status": clarification_status,
                "clarification_question_count": clarification_count,
                "clarification_answered": bool(metrics.get("clarification_answered")),
                "clarification_skipped": bool(metrics.get("clarification_skipped")),
                "metrics": metrics,
            }
            if metrics.get("deliver_error"):
                record["ok"] = False
                record["deliver_error"] = metrics["deliver_error"]
            results.append(record)
            print(f"[评测] {qid} 完成：素材 {metrics['materials']} 条，"
                  f"声明 {metrics['claims_total']} 条，支持率 {metrics['support_ratio']}")
        except Exception as e:
            results.append({
                "id": qid,
                "ok": False,
                "run_completed": False,
                "report_delivered": False,
                "gate_passed": None,
                "pipeline_mode": None,
                "clarification_status": "未采集",
                "clarification_question_count": None,
                "clarification_answered": False,
                "clarification_skipped": None,
                "error": f"{type(e).__name__}: {e}",
            })
            print(f"[评测] {qid} 失败：{type(e).__name__}: {e}")

    (results_dir / "metrics.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_summary(results_dir, run_id, results)
    print(f"评测完成：{results_dir}")
    execution_or_delivery_failed = any(not r.get("ok") for r in results)
    gate_failed = bool(args.fail_on_gate) and any(
        r.get("gate_passed") is False for r in results
    )
    return 1 if execution_or_delivery_failed or gate_failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="xiaozui-research", description="小醉桌面研究 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--preset", default=None, help="配置预设名")
    common.add_argument("--output-dir", default=None, help="输出目录")
    common.add_argument("--pages", type=int, default=None, help="目标页数")
    common.add_argument("--mode", choices=["regular", "deep"], default=None,
                        help="调研模式（deep=新三层超深度引擎：auto + pano_three_layer、≥40 页软门；"
                             "CLI 非交互场景视为确认超深度花费）")

    p_run = sub.add_parser("run", parents=[common], help="运行单个调研任务")
    p_run.add_argument("task", help="调研任务文本")
    p_run.add_argument("--no-deliver", action="store_true", help="不生成 Word 交付物")
    p_run.add_argument("--resume-task-id", default=None, help="显式恢复指定任务 ID；默认总是新任务")
    p_run.add_argument("--dry-run", action="store_true", help="只打印配置，不调用模型")
    # [Phase3 Step11] 三层超深度加法参数；缺省全部安全关闭，不改变既有 run 行为。
    p_run.add_argument("--ultra-depth", choices=["off", "auto", "on"], default=None,
                       help="三层超深度模式：off 关闭（缺省）/auto 达页数阈值启用/on 强制启用")
    p_run.add_argument(
        "--ultra-template", default=None,
        choices=["pano", "ent", "hybrid", "pano_three_layer", "ent_breadth"],
        help="超深度模板：pano(=pano_three_layer 全景三层，生产启用)/ent(=ent_breadth 实体广度，仅离线实验)/hybrid(未启用)",
    )
    p_run.add_argument("--ultra-granularity", choices=["layer", "batch", "none"], default=None,
                       help="GPTR 粒度：每层一次 layer（缺省）/每批一次 batch/仅本地 none")
    p_run.add_argument("--ultra-fail-policy", choices=["continue_isolated", "fail_fast"],
                       default=None, help="层失败策略：隔离继续 continue_isolated（缺省）/快速失败 fail_fast")
    p_run.add_argument("--ultra-resume", choices=["skip_completed", "rerun_failed", "fresh"],
                       default=None, help="续跑策略：跳过已完成 skip_completed（缺省）/重跑失败/全新")
    p_run.add_argument("--ultra-min-pages", type=int, default=None,
                       help="auto 模式启用超深度的目标页数阈值（缺省 40）")
    p_run.add_argument("--confirm-ultra-spend", action="store_true", default=False,
                       help="一次性确认超深度真实花费（仅本次运行有效，不写入配置文件）")
    p_run.set_defaults(func=cmd_run)

    p_eval = sub.add_parser("eval", parents=[common], help="运行评测题库")
    default_questions = ROOT / "eval" / "questions.json"
    if PACKAGED_MODE:
        try:
            import xiaozui_eval as _eval_pkg
            _eval_paths = list(getattr(_eval_pkg, "__path__", []))
            if _eval_paths:
                default_questions = Path(_eval_paths[0]) / "questions.json"
        except ImportError:
            pass
    p_eval.add_argument("--questions", default=str(default_questions))
    p_eval.add_argument("--limit", type=_positive_int, default=None)
    p_eval.add_argument("--only", default=None, help="只跑指定 id，逗号分隔")
    default_results = (
        Path.cwd() / "eval-results" if PACKAGED_MODE else ROOT / "eval" / "results"
    )
    p_eval.add_argument("--results-dir", default=str(default_results))
    p_eval.add_argument("--no-deliver", action="store_true")
    p_eval.add_argument(
        "--fail-on-gate", action="store_true",
        help="存在 gate_passed=false 时返回非零；默认只报告，不改变质量门禁语义",
    )
    p_eval.add_argument("--dry-run", action="store_true")
    p_eval.set_defaults(func=cmd_eval)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
