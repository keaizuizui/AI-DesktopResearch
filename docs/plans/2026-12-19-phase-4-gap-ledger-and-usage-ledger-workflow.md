---
draft_status: draft_for_user_review   # 草案，非批准版；批准后按 Phase 1/2/3 格式改写为正式 workflow
phase: 4
created_at: 2026-12-19
reviewed_by: 主编排复核（2026-12-19 抽查关键代码行号与口径；6 项待拍板门见 §4/§8.2）
baseline_head: 987769efc3f107b911f7cfadbd1c8131b0e482ea   # 主检出 C:\deepsearch\AI-DesktopResearch（含已提交 Phase 1/2/3/5）
draft_writer_boundary: 只读调研；唯一写入文件为本草案；未改产品代码/测试/配置；未运行测试或真实 API；未做 git 写操作；未读 research_config.json / .env* / *.key
suggested_branch: hotl/phase-4-gap-ledger
suggested_worktree: C:\deepsearch\worktrees\phase4-gap-ledger
suggested_evidence_dir: C:\deepsearch\experiment_runs\phase4_gap_ledger_20261220   # 执行时以实际日期为准
---

# Phase 4 工作计划草案：统一缺口账本（GapLedger）+ D5 策略 + 预算/费用 Token 台账（含 V15/CLI 分叉待拍板）

> **草案性质**：本文件是 Phase 4 的**计划草案**，供主编排者与用户评审后再由 `writing-plans` 转成正式 workflow（`docs/plans/2026-12-18-phase-4-...` 同构格式）。它不是施工令；§5 的执行 Steps 均未开始，复选框（若后续转正式计划时）不得预勾。
>
> **定稿说明（2026-12-19 主编排）**：本文件由子 agent 只读调研起草（原稿：`experiment_runs/phase5_gui_modes_20261219/phase4_plan_draft.md`），主编排已抽查关键代码事实（`shared/claim_ledger.py:412` 门禁公式、`engine.py` 四入口行号、`need_id` 仅预留未透传、`v16_1_utils.py:47` CNY 口径、`main.py` 预算 20/40）后定稿为当前文件；**未改动任何产品代码**。另：同基线 40 页 A/B（常规 vs 超深度 auto，基线 `987769e`）已于 2026-12-19 完成，结果已回填 §1.1（详见 `experiment_runs/phase5_gui_modes_20261219/ab40_strict_comparison_report.md`）。
>
> **依据链**（全部为只读核实）：
> - 设计文档：`docs/designs/2026-12-18-search-architecture-design.md`（§2.2 G-ARCH-5 L75、§5.6 素材归因/缺口账本 L195-204、§6 D5 L230、§7 Phase 4 L267-272、§9.2 Q-ITER/Q-SERVICE L363-365）
> - Phase 3 计划与交接：`docs/plans/2026-12-18-phase-3-three-layer-ultra-depth-workflow.md`（§2.9 L230-236、§3.1 Non-goals L246-253、Step 16 交接 L1000）；`experiment_runs/phase3_three_layer_ultra_depth_20261218/reports/phase3_verification.md` §8.3 L392-399
> - 宪章：`AGENTS.md`（G4/G5/G6/G7 L41-44；工作规则 §5 L98-110；决策状态 §6 L113-153）
> - 实测证据：`experiment_runs/phase5_gui_modes_20261219/ab_strict_comparison_report.md`、`comparison_report.md`、`v15_archaeology.md`，以及 `runs/ab_20261218T234316Z_A_regular/cli_stderr.log`、`runs/ab_20261218T234316Z_B_ultra_on/cli_stderr.log`
> - Phase 0 决策：`experiment_runs/attribution_20261218/phase0_review_decision.md` §2.1 L20-25（D5 倾向 `advise-only`）；`evaluation_contract.md` §5（C6/C8/C9 L173-176）
>
> **标签约定**：**【事实】**＝本次只读代码/证据/文档可直接核验（附 `文件:行号` 或证据路径）；**【建议】**＝草案推荐做法，非已批准；**【待拍板】**＝需用户/主编排书面决定（§4 人工门）。
> **行号口径**：代码行号均指主检出 `C:\deepsearch\AI-DesktopResearch`（HEAD=`987769e`）；证据行号指对应证据文件自身行号。行号会漂移，施工以符号名 Grep 重定位为准。

---

## 0. 起草边界与执行约定（草案版）

1. **起草者边界**【事实】：本次只读调研，仅写入本草案文件 `experiment_runs/phase5_gui_modes_20261219/phase4_plan_draft.md`；未修改任何产品代码/测试/配置，未运行 pytest 或真实 API，未做任何 git 写操作，未读取 `research_config.json`、`.env*`、`*.key`。
2. **执行位置**【建议】：主检出当前 HEAD=`987769e`（`git log --oneline -8` 实测），工作区仅 `docs/designs/`、`docs/plans/` 为未跟踪（`git status --short` 实测）。建议 Phase 4 在**新 worktree** `C:\deepsearch\worktrees\phase4-gap-ledger`（分支 `hotl/phase-4-gap-ledger`，基于 `987769e`）施工，主检出保持干净（AGENTS §5.5）；是否沿用旧 worktree 由 G4-EXEC 拍板。
3. **全程离线**【建议】：所有新测试用 tmp_path / monkeypatch / fake searcher / fake LLM；不联网；真实 API 花费仅在 G4-SPEND 书面授权后另行执行；不 commit/push/merge（除非 G4-COMMIT 当场书面指令）。
4. **PowerShell 5.1**：不使用 `&&`/`||`；用 `;` 或分步；`$env:PYTHONIOENCODING='utf-8'`；命令块自含变量（`$WT`/`$EVD`）。
5. **手术式修改 + 简洁至上**：新能力放新模块（`shared/` 纯逻辑）或 `engine.py`/`search.py` 薄接线，带 `# [Phase4]` 标记；未签字门一律按 §4「保守默认」执行并在 `$EVD\phase4_g0_decision.md` 标注，不得代签。

---

## 1. 事实基线（只读核实）

### 1.1 实测证据锚点（为什么需要 Phase 4）

**【事实】严格 A/B（同基线 `1467574`、同任务 EVAL-01 无糖茶、同 25 页、完整端到端）** —— `experiment_runs/phase5_gui_modes_20261219/ab_strict_comparison_report.md`：

| 指标 | A 常规 25 页（ultra off） | B 超深度 25 页（ultra on） |
|---|---|---|
| 素材数 | 101 | 77 |
| 报告正文声明数 | 210 | 251 |
| supported / unsupported / inferred | 151 / 48 / 11 | 174 / 74 / 3 |
| 引用支持率 | 0.72 | 0.69 |
| 质量综合分 | 87% | 86% |
| **质量门禁** | **不通过（48 无来源, 11 数值未命中, 0 被质疑）** | **不通过（74 无来源, 3 数值未命中, 0 被质疑）** |

（来源：`ab_strict_comparison_report.md:17-32`；结论 `:53-57`。）

**【事实】40 页超深度 auto run（旧基线 `1467574`）** —— `experiment_runs/phase5_gui_modes_20261219/comparison_report.md:11-23`：支持率 0.62、质量综合分 0.84、素材 87、**质量门禁不通过（94 无来源, 21 数值未命中）**（`:23`）。

**【事实】40 页同基线严格 A/B（基线 `987769e`，同任务 EVAL-01，同为 40 页，A 常规 off vs B 超深度 auto）** —— `experiment_runs/phase5_gui_modes_20261219/ab40_strict_comparison_report.md`：支持率 0.67 vs 0.66、质量综合分 91% vs 86%、素材 111 vs 78、来源 URL/域名 107/58 vs 73/48、耗时 1639.1s vs 1403.7s（B 少 235s）、数值未命中 16 vs 11；门禁均不通过（A 90 无来源/16 未命中；B 70 无来源/11 未命中）；B 的 3 层/9 批/18 轮/3 GPTR 全部完成。**结论：40 页档位超深度 auto 未显示净提升（来源更少、质量分更低、素材更少），与 25 页 A/B 方向一致；预算耗尽（20 次）仍是补搜/最终缺口被跳过的直接原因。**

**【事实】预算耗尽导致补搜/最终缺口被跳过**：
- A arm 日志：`[自动补搜] 搜索预算已耗尽，跳过`（`runs/ab_20261218T234316Z_A_regular/cli_stderr.log:248`）；`[最终缺口检查] 搜索预算为0，跳过无法补搜的缺口生成`（同文件 `:455`）；`[质量门禁] 不通过（48 无来源, 11 数值未命中, 0 被质疑）`（`:492`）。
- B arm 日志：`[自动补搜] 搜索预算已耗尽，跳过`（`runs/ab_20261218T234316Z_B_ultra_on/cli_stderr.log:334`）；`[最终缺口检查] 搜索预算为0，跳过无法补搜的缺口生成`（`:619`）；`[质量门禁] 不通过（74 无来源, 3 数值未命中, 0 被质疑）`（`:651`）。
- 报告推断：「两 arm 的 20 次搜索预算都在深度搜索后耗尽」（`ab_strict_comparison_report.md:59`）。**本次核实**：A/B 脚本未传 `--preset`（`scripts/run_ab_compare.py:28-29`；`runs/ab_20261218T234316Z_A_regular/run_meta.json:19-31`），CLI 走 `DEFAULT_CONFIG["max_search_budget"]=20`（`调研工具/config.py:464`）；GUI 深度预设页回退默认值为 40（`调研工具/main.py:599`），常规页 20（`main.py:543`）。

**【事实】V15 考古结论**（`experiment_runs/phase5_gui_modes_20261219/v15_archaeology.md`）：
- V15 是初始提交即存在的「超深度」旁路（框架涌现 + `_run_v15_full_pipeline`），不是「3 次 GPTR」（§0 L13-17）。
- GUI 在 Phase 5 已改为 `build_mode_ultra_config()` 固定 `v15_mode_forced=False`、`deep → ultra_depth_mode="auto"`（`调研工具/main.py:39-66`、`:819-820`）；**CLI `--mode deep` 与 eval `mode=deep` 仍置 `v15_mode_forced=True`**（`cli.py:70`、`cli.py:668`）→ 行为分叉。
- `v15_3_config.py` 无调用方，三处导入（`engine.py:51`、`search.py:17`、`config.py:14`）均为死导入；`docs/WIKI.md`、`docs/调研工具_全链路.md`、`README.md` 仍写「超深度=框架涌现」（v15_archaeology §4.1、§6 R6）。**本次复核**：`docs/WIKI.md:62`、`:363`，`README.md:306-307`、`:373` 仍为旧文案；`docs/WIKI.md` 无 `ultra_depth_mode` 字样（Grep 未命中 docs/ 下 WIKI/全链路）。

### 1.2 代码现状（Phase 4 直接相关的符号与行号）

#### A. 质量门禁与声明提取（主检出 `调研工具/engine.py` + `shared/claim_ledger.py`）

- **【事实】门禁判定**：`QualityGate.run_gate()`（`shared/claim_ledger.py:328-439`）——`passed = not missing_claims and not no_source and not number_miss and not disputed`（`:412`）；`stale` 与非法引用只产生 warnings（`:398-411`）；summary 形如 `不通过（N 无来源, M 数值未命中, K 被质疑）`（`:418-421`）。
- **【事实】门禁调用**：`_step_quality_check()`（`调研工具/engine.py:8103-8205`）在质量修正后强制重建声明（`:8167`），调用 `self._quality_gate.run_gate(...)`（`:8173-8182`），落 event `quality_gate`（`:8184-8194`）并写 `record_deliverable("质量门禁", ...)`（`:8198-8199`）；不阻断交付（`_insert_quality_gate_notice` `:6119-6149`；`run()` 中 `quality` 阶段 `critical=False` `:8428`）。
- **【事实】声明提取**：`_extract_report_claims()`（`engine.py:653-697`）逐章调用 `extract_claims_from_llm(..., max_claims=30)`（`:675-682`）；跳过含 `【AI训练知识】` 的章节（`:669-671`）；排除「参考文献与数据来源/数据可靠性声明/研究声明/免责声明」结构章（`:644-651`）。`extract_claims_from_llm` 在 `shared/claim_ledger.py:981` 起，`number_miss` 标记见 `:1023/:1051/:1088`。
- **【事实】CLI 指标**：`collect_metrics()` 输出 `support_ratio`、`gate_passed`、`gate_summary`、`quality_overall`、`cost_estimated`、`coverage_notes`、`pipeline_mode`（`cli.py:253-311`）；`gate_passed` 汇总于 `cli.py:599/607/623`；eval 子命令有 `--fail-on-gate`（存在 `gate_passed=false` 时返回非零，默认只报告，`cli.py:776-779`）。

#### B. 搜索预算与四个补搜入口

- **【事实】预算单位与机制**：`ResearchState.search_budget` 单位是**外部查询次数**（`engine.py:172-193` `reserve_budget`/`has_budget`）；`SearchManager` 在每次 `search()` 预留前逐条扣减（`search.py:2007-2015`，预留失败记 `outcome="budget_skip"` `:2010`）；`reserve_external_query` 见 `search.py:1742`；`_search_within_budget` 候选裁剪 + 委托 `multi_search`（`engine.py:2257-2278`）；预算快照 `_persist_budget_state`（`engine.py:7420-7436`），`_on_search_reserved` 钩子（`:7417-7418`）。
- **【事实】四个写作期/计划期入口均受同一预算约束**：
  1. 计划级覆盖补搜：`check_plan_coverage()`（`engine.py:2185-2255`，覆盖度算法保留）→ `auto_supplement_for_gaps()`（`:2290-2348`；`auto_supplement` 开关 `:2297`；预算耗尽即返回 `:2301-2303`；`call_site="plan_gap_supplement"` `:2334`）。
  2. 章节 EXPAND：写章循环内（`engine.py:3603-3682`；预算耗尽警告 `:3608-3612`；`call_site="chapter_expand"` `:3624/:3660`）。
  3. 去噪补搜：`chapter_level_denoise()`（`engine.py:3921-3998`；预算 0 跳过 `:3928-3930`；`call_site="denoise"` `:3965`；命中后追加素材并让 LLM 就地补充本章 `:3981-3996`）。
  4. 最终缺口：`final_gap_check()`（`engine.py:5324-5391`；预算 0 直接 return `[]` `:5327-5329`；`auto_fill_final_gaps` 默认 True `:5345`；`auto_fill_max_gaps=3`、`auto_fill_rounds=1`、`auto_fill_sources_per_round=20` `:5348-5350`；`call_site="final_gap"` `:5375`；命中仅 `_append_materials(results)` `:5383`）。
  - 调用点：常规 `_step_write_and_polish()` 在定稿章节后调 `final_gap_check()`（`engine.py:8055-8059`）；V15 管线内也调用（`engine.py:7091-7094`）；常规 `_step_gap_detection()` 调 `check_plan_coverage()` + `auto_supplement_for_gaps()`（`:7913-7924`）。
  - **【事实】最终缺口产物不回写正文、不落盘 artifact**：`final_gap_check` 返回的 `gaps` 只被 `logger.info(f"最终缺口: {gaps}")` 记录（`engine.py:8057-8059`；V15 `:7092-7094` 同样仅日志）；`docs/WIKI.md:501-512` 明确「不会自动回头重写已定稿章节」。
- **【事实】预算默认值与配置**：`DEFAULT_CONFIG["max_search_budget"]=20`（`config.py:464`）；`auto_supplement` 默认 True（`config.py:438`）；`auto_fill_final_gaps` 默认 True（`config.py:484`）；GUI 预设页默认常规 20 / 深度 40（`main.py:543`、`:599`）；CLI `--preset` 默认 None（`cli.py:728`）→ `load_config(None)`。
- **【事实】`_append_materials()`** 在同一 RLock 临界区完成去重、追加、memory 入库与快照（`engine.py:7392-7415`），当前不记录「哪条素材来自哪个缺口/need」。

#### C. 素材追溯与 `need_id` 预留

- **【事实】`SearchCallRecord`**（`shared/observability/search_trace.py:93-150`）已预留 `need_id: str = ""`（`:112`）与 `task_id/plan_id/substudy_id/batch_id`（`:108-117`）、`call_site/phase`（`:129-131`）、`gptr_session_id`（`:150`）；`SearchCallTracer` 记录/序列化（`:167-290`）。
- **【事实】`need_id` 目前没有任何写入方**：全仓 Grep `need_id` 仅命中 `shared/observability/search_trace.py:112` 与 `tests/test_phase2_search_trace.py:122`；`search.py` 的 `_trace_search()`（定义 `search.py:1892`）组装 `record_fields`（`search.py:1917-1943`）**没有** `need_id` 键；四个入口的 `_trace_ctx` 也只带 `call_site`/`phase`。
- **【事实】超深度外键**：`ultra_depth_plan.json`、`layer_runs/`、合并 `search_calls.json` 由 Phase 3 落地（`engine.py:1590-1686`、`_adopt_ultra_result` `:1762-1812`）；`MatrixSpec.local_query_rounds` 默认 2、`gptr_iterations` 默认 None（`shared/orchestration/model.py:74-80`）；`DecompositionPlan.local_query_rounds`/`gptr_iterations`（`shared/planning/model.py:160-165`）。
- **【事实】`GapLedger`/`GapNeed` 尚不存在**（全仓 Grep 无 `GapLedger`/`GapNeed` 命中）；设计文档 §4 已定义术语（`docs/designs/...:119`：`need_id`、来源阶段、缺口描述、建议 query、状态、预算预留、关联素材、消费状态）与 §5.6 终态语义（`:195-204`：`resolved`/`deferred`/`rejected`）。

#### D. 费用 / Token 台账现状

- **【事实】搜索成本追踪器 `SearchCostTracker`**（`调研工具/v16_1_utils.py:154-319`）：按来源记录调用次数与估算成本（`record_search` `:197-231`）；`gptr` 用 `gptr_cost_per_session`（默认 0.8，`config.py:492`；`v16_1_utils.py:47` 注释写「CNY」，而 Phase 3 计划 §6.4 称「0.8 美元/会话」——**单位口径冲突，待拍板**）；`crawl4ai` 用 `crawl4ai_cost_per_url`；deepseek/bocha 等「成本由外部传入，此处返回 0」（`v16_1_utils.py:243-248`）。
- **【事实】追踪器接线很薄**：`engine.py` 仅在初始化创建（`:427-431`）并在常规 `depth_search` 记录一次 `gptr`（`:1839-1842`）；`_EngineGptrPort.submit`（超深度三层）未记录 `cost_tracker`，也未填充 `LayerGptrResult.usage/estimated_cost`（`engine.py:291-297`；`LayerGptrResult` 字段见 `shared/orchestration/runner.py:144-145`），runner 因此恒写 `not_recorded`（`runner.py:594-601`、`:439-447`）。`cli.py` 只读 `cost_tracker.get_total()` 作为 `cost_estimated`（`cli.py:263-268`、`:279`）。
- **【事实】桌面 LLM usage**：`LLMClient.chat()` 每次调用经 `_emit_call_event()` 输出 `[LLMCall]` JSON 日志行（`config.py:820-828`、`:884-928`），字段含 `role/model_role/model/attempt/max_tokens/status/elapsed_ms/finish_reason/input_tokens/output_tokens/reasoning_tokens/total_tokens/error_type`；`_token_callback`（`config.py:750`、`:911-915`）仅回调单整数 `total_tokens`，**生产代码无任何消费者**（全仓 Grep 仅 config.py 与 `tests/test_llm_call_observability.py`）；无聚合落盘 artifact。Phase 0 主样本桌面 token 记为 `not_recorded_in_artifacts`（`experiment_runs/attribution_20261218/evaluation_contract.md:145`）。
- **【事实】GPTR 服务侧**：`gptr_service` 代码无 usage/token/cost 字段（Grep 仅命中 `api_token` 认证）；worker 用进程内 `asyncio.Lock` 串行（`gptr_service/core/worker.py:45` `_execution_lock`，`_task_environment` `:104`）。
- **【事实】单价配置线索**：`deepseek_cost_per_1k="0.01"`（`config.py:439`，注释约 0.01 元/千字）；`search_cost_tracking=True`（`config.py:490`）；DeepSeek 搜索「约 5 元/千次」仅历史参考（Phase 3 计划 §6.4；`evaluation_contract.md:145` 禁止用单价臆算）。

#### E. 双迭代语义（Q-ITER）与 CLI/V15 分叉

- **【事实】Q-ITER 现状**：`execute_search_batches(self, batches, max_iterations: int = 1)`（`search.py:2128`）形参默认 1；engine 常规调用传 `int(self.cfg.get("max_iterations", 2))`（`engine.py:1933`）；超深度本地端口传 `int(rounds or 1)`（`engine.py:326-328`，rounds 默认 2，`shared/orchestration/model.py:78`）。`gptr_iterations` 在 engine 缺省恒 None 不下发（`engine.py:1597-1598`、`:1757-1758` 注释「G3-ITER 未批准」）；`search.py` 有 `build_gptr_config_overrides` 纯函数（`:673-699`，仅合法 G 时写 `max_iterations` `:893`）；`gptr_service/core/worker.py` 无 `MAX_ITERATIONS`/`max_iterations` 命中（worker 未改）。
- **【事实】V15 / CLI 分叉**：`cli.py:70` `cfg["v15_mode_forced"] = args.mode == "deep"`；`cli.py:668` eval 题同；`main.py:50` GUI 固定 False；`config.py:508` 默认键；`engine.py:8347-8372` 为 V15 阶段与收尾；`v15_archaeology.md` §4.1-4.3 列出活代码、测试依赖与可删/不可删边界。
- **【事实】测试基线**：本草案未复跑 pytest（红线）；基线实数由正式计划 Step 1 在干净 worktree 复跑 `python -m pytest tests 调研工具 -q` 并以 JUnit 落盘为准（AGENTS §4 L94 旧记录 679 passed/4 skipped 为旧基线，Phase 2 终态口径见 Phase 3 计划 §0.2，**不得直接引用为 Phase 4 基线**）。

### 1.3 上游约束与已拍板项

- **【事实】Phase 0 用户决定**：D5/final_gap 倾向 **`advise-only`**（「只输出缺口清单与建议 query，不自动发起 final_gap 补搜」）；「Phase 4 相关工作的默认方向…；本决定不禁止在 Phase 4 workflow 中把 advise-only 实现为可配置项，但默认值必须是 advise-only」；「Phase 4 施工前仍可依据埋点实验调整」；「如要升级为 append-only 或 staged-rewrite，须凭 2-3 次重复实验区间另行评审」（`phase0_review_decision.md:20-25`）。同文件 §3.2（`:49`）：token/费用无落盘来源前统一记 `not_recorded_in_artifacts`，禁止单价臆算。
- **【事实】设计文档 D5 状态**：「待数据与用户决策；现状 append-only 且不回写，需消除『静默花费』」（`docs/designs/...:230`）；G-ARCH-5：「补到的素材要么被章节消费，要么被显式标记为 `deferred/仅供人工复核`，不再存在静默花预算且无消费/无标记的灰色状态」（`:75`）。
- **【事实】Phase 3 计划 §2.9 登记给 Phase 4 的未决项**（`docs/plans/2026-12-18-phase-3-...:232-233`）：D5/final_gap/need_id、GapLedger、自动补搜策略、final_gap 循环；token/费用台账、桌面 LLM 调用台账。Phase 3 Non-goals 第 1 条明确不做这些（`:247`）。
- **【事实】Phase 3 验证报告 §8.3 Phase 4 交接建议**（`phase3_verification.md:394-399`）：GapLedger/D5 三策略/final_gap 素材回写正文验证/`need_id` 全链/claim_id-citation 后段；token/费用台账与桌面 LLM 台账（C6/C9，缺失写 `not_recorded` 禁填 0）；Q-SERVICE 单独立项；Q-ITER 统一默认值与形参命名；身份链与耐久性；provider 扩展（Tavily/Bocha 任务级凭据）。
- **【事实】Phase 3 交接口径**（Phase 3 计划 Step 16 L1000）：Phase 4 = GapLedger/D5 策略/final_gap 回写验证/`need_id`/token 与桌面 LLM 台账/Q-ITER 默认值与形参重命名/Q-SERVICE；Phase 5 = GUI 三模板与控件、40 页档位、「超深度」文案与 M2 关系正名、`--confirm-ultra-spend` 弹窗化。
- **【事实】AGENTS G7**（`AGENTS.md:44`）：final_gap 现状「只入池不回写」是 WIKI 记载的有意设计；真正的张力是 `auto_fill_final_gaps` 默认开、自动花搜索预算、素材默认不进正文；默认策略待用户批准。
- **【事实】AGENTS 工作规则**（`AGENTS.md:100-109`）：不擅自 commit/push/merge；实验产物放仓库外；不读密钥；证据引用文件与符号；跨阶段重构须先设计/计划批准。

---

## 2. 目标与可验证成功标准

### 2.1 Phase 4 要解决的问题（以证据为锚）

1. **补搜是「开环」的**：EXPAND/denoise/final_gap/计划补搜的素材只 `_append_materials()` 入池（`engine.py:7392-7415`），无 `need_id`、无终态、无消费标记；final_gap 产物甚至不落盘 artifact（`:8057-8059`）；与设计 G-ARCH-5 的「不允许静默花预算且无消费/无标记」冲突。
2. **质量门禁两边都不通过且缺口结构不同**：A 常规 25 页 48 无来源/11 数值未命中；B 超深度 25 页 74 无来源/3 数值未命中；40 页 auto 94 无来源/21 数值未命中（`ab_strict_comparison_report.md:32`、`comparison_report.md:23`）。Phase 4 不靠调阈值「让门禁变绿」，而是让**缺口可追踪、可定向补搜、可解释**，并让门禁分项指标结构化可复算。
3. **预算耗尽使补搜/最终缺口失效**：20 次查询预算在深度搜索后耗尽（`cli_stderr.log:248/455` 与 `:334/619`；`ab_strict_comparison_report.md:59`）；`final_gap_check` 在预算为 0 时直接 return（`engine.py:5327-5329`）——即使 D5=advise-only（不花搜索预算）也需要能产出缺口建议。
4. **费用/token 台账缺失**：桌面 LLM 仅有日志行 `[LLMCall]`，无落盘聚合；GPTR 会话成本只记常规 `depth_search` 一次、超深度三层未逐层记；搜索费用 `deepseek` 恒 0；Phase 0 记 `not_recorded_in_artifacts`（`evaluation_contract.md:145/173-176`）。
5. **V15/CLI 分叉与文档漂移**：GUI 已走新引擎、CLI/eval 仍触发 V15（`cli.py:70/668`），文档仍写框架涌现（`docs/WIKI.md:62/363`、`README.md:306-307`）；`v15_3_config.py` 死代码（`v15_archaeology.md` §4.1、R4/R6）。

### 2.2 成功标准（可验证，正式计划 frontmatter 的 `success_criteria` 草案）

> 所有数字以执行期实测落盘为准；本草案不预写「passed 数」或质量提升承诺。

1. **GapLedger 离线闭环（TDD 硬门）**：存在纯逻辑模块（建议 `shared/gap_ledger.py`）与离线测试，覆盖：①声明级/章节级/计划级缺口产生 `need_id`；②重复缺口合并/去重；③状态机仅允许 `open → resolved / deferred / rejected`；④预算耗尽时缺口记 `deferred` 而非静默丢弃；⑤任务恢复时账本可从 artifact 重建（幂等）；⑥每条通过补搜入池的素材在账本中有 `need_id` 与终态，或显式标 `deferred`；⑦`final_gap` 在 `advise-only` 下不调用任何搜索、不扣预算，但仍输出缺口清单与建议 query 并落 artifact。
2. **三入口统一 + `need_id` 透传**：`plan_gap_supplement` / `chapter_expand` / `denoise` / `final_gap` 四个 `call_site` 的搜索调用 ctx 携带 `need_id`；`SearchCallRecord.need_id` 由 `search.py::_trace_search` 透传落盘（当前未透传，见 §1.2 C）；跨产物 join：`search_calls.json` 的 `need_id` ↔ `gap_ledger.json` 的 `need_id` ↔ `material_ids`。
3. **D5 默认策略按门签字生效**：G4-D5 签字后 `final_gap_strategy` 默认值切为 `advise_only`（不自动搜索、不花搜索预算；缺口清单/建议 query 落 artifact 且在报告/任务产物可见）；未签字时保守默认保持现状 `append_only`（`auto_fill_final_gaps=True`）且零行为变化；`staged_rewrite` 仅保留接口/拒绝启用，不实现自动回写正文。
4. **预算策略可配置且默认零变化**：若 G4-BUDGET 批准，新增「补搜保留额度」配置键（默认 0=关闭，即与 HEAD `987769e` 行为一致）；开启时在深度搜索/批次搜索前为写作期补搜预留额度，并有离线测试证明补搜不再被深度搜索耗尽；未签字时不改任何默认预算。
5. **费用/token 台账落盘且遵守 `not_recorded` 纪律**：新增台账 artifact（建议 `llm_usage.json` + `cost_summary.json`，或合并为 `usage_ledger.json`），含：桌面 LLM 调用次数与 input/output/reasoning/total tokens（按 role/model 汇总，含重试/失败/耗时）、GPTR 会话数/耗时/成本（常规 1 次、超深度每层 1 次）、搜索外部查询次数与预算消耗；任何缺失字段写 `"not_recorded"`，禁止填 0 冒充（`evaluation_contract.md:145/173`、Phase 3 计划 §6.4）；币种与单价版本显式记录；台账只增不改既有字段/行为。
6. **质量门禁可复算但不改阈值**：`quality_gate.json`（或等价 artifact）落盘 `passed/summary/unsupported/number_miss/disputed/stale/unsupported_reason_counts/claim_count`；CLI metrics 仅加法扩展；`passed` 判定公式与默认口径零变化（`shared/claim_ledger.py:412` 不动）。
7. **默认行为零变化硬门**（未签字门的保守默认下）：关闭/缺省新配置键时，搜索调用次数、参数、预算扣减、最终缺口行为、章节内容与 HEAD `987769e` 一致；新增 artifact 仅加法（若 G4-LEDGER 未批准默认开启，则台账开关默认关闭或仅写 `not_recorded` 占位——见 G4-LEDGER）。
8. **测试与卫生**：全量 `python -m pytest tests 调研工具 -q` 的 JUnit `tests >= Step 1 基线`、failures=0、errors=0、skipped 不增加；改动限定 §6 白名单；卫生脚本打印 `PHASE4_HYGIENE_OK`；独立评审 `VERDICT` 为 APPROVED / APPROVED_WITH_FOLLOWUPS；默认不 commit（HEAD 保持 `987769e` 或 G4-COMMIT 授权的新提交）。
9. **证据齐备**：`$EVD` 下 `phase4_g0_decision.md`、`junit/phase4_step1_baseline.xml`、`junit/phase4_full.xml`、`reports/phase4_verification.md`、`review/phase4_review_packet.md` + `phase4_code_review.md` + `phase4_review_decision.md`、`snapshots/phase4_locked_snapshot/` 齐备；若做真实实验另见 `spend/`。
10. **文档（若 G4-V15 批准文档步）**：`docs/WIKI.md`、`docs/调研工具_全链路.md`、`README.md` 与现状一致（GUI 超深度=三层新引擎/40 页软门；CLI `--mode deep` 现状；`v15_3_config.py` 处置；预算口径 20/40；D5 策略）；否则在 verification 记录「文档漂移仍存在，待 Phase 5/G4-V15」。

---

## 3. 范围与 Non-goals

### 3.1 In scope（候选，均需在正式计划中锁定白名单）

| 编号 | 范围 | 说明 |
|---|---|---|
| S1 | **GapLedger 最小实现** | 新模块（建议 `shared/gap_ledger.py`）：`GapNeed`/`GapLedger` 纯 dataclass、状态机（`open/resolved/deferred/rejected`）、`need_id` 生成（`need_<...>`）、JSON 序列化/反序列化、终态校验、与 `material_ids` 关联 |
| S2 | **三入口 + 计划级接入** | `engine.py` 的 `auto_supplement_for_gaps`、EXPAND（`write_chapters` 内）、`chapter_level_denoise`、`final_gap_check` 调用点记账；`_trace_ctx` 加 `need_id`；`search.py::_trace_search` 透传 `need_id`；`_append_materials` 调用方登记素材归属（不改 `_append_materials` 去重语义） |
| S3 | **素材消费/终态标记** | 缺口命中素材 → `resolved`（或 `partial`→`deferred`）；未消费素材显式 `deferred`（`reason=not_consumed`）并进入人工复核清单（artifact + 报告/coverage_notes 可见）；账本落盘 artifact（建议 `artifacts/gap_ledger.json` 或任务状态 artifact `gap_ledger`） |
| S4 | **D5 策略** | `final_gap_strategy`（`advise_only` / `append_only` / `staged_rewrite` 仅枚举拒绝）；`advise_only`：不调 `multi_search`、不扣预算，仍生成缺口清单+建议 query 并落 artifact（含 `llm_tokens` 记录）；`append_only`：保持现状行为并给素材打 `deferred` 终态；默认值按 G4-D5 |
| S5 | **预算策略（可配置，默认零变化）** | 新增「补搜保留额度」纯函数/配置键（建议 `supplement_reserve_budget`，默认 0=关闭），可选在深度搜索前预留；不修改默认预算数值与预设（除非 G4-BUDGET 另批） |
| S6 | **费用/token 台账** | 新模块（建议 `shared/observability/usage_ledger.py`）：桌面 LLM usage 聚合（从 `LLMClient` 回调/事件接入）、GPTR 会话台账（常规 + 超深度每层）、搜索次数/预算/估算费用汇总；artifact 落盘；`not_recorded` 纪律 |
| S7 | **质量门禁结构化观测** | 落盘 `quality_gate.json`（不改 `passed` 公式、不调阈值）；CLI metrics 加法字段 |
| S8 | **条件小项：Q-ITER** | 默认只做命名澄清与纯函数/测试准备（不改默认值、不改 worker）；若 G4-QITER 批准再改默认/形参 |
| S9 | **条件小项：V15/CLI 分叉与文档正名** | 默认仅低风险项：文档正名 + 删除 `v15_3_config.py` 死代码与三处导入（若 G4-V15 批准）；CLI/eval `--mode deep` 是否切换由 G4-V15 决定；不删 V15 管线主体 |
| S10 | **证据/评审/门禁流程** | `$EVD` 骨架、基线 JUnit、卫生脚本、快照、verification、独立评审、g0 定稿、Phase 4/5 交接 |

### 3.2 Non-goals（明确不做）

1. **不做 `staged-rewrite` 自动回写正文**：D5 默认方向是 `advise-only`；任何回写/定点重写升级须凭 2–3 次重复实验区间另立门与实验（`phase0_review_decision.md:25`；设计文档 §5.6）。
2. **不调整质量门禁阈值/口径**：不改 `passed = not missing_claims and not no_source and not number_miss and not disputed`（`shared/claim_ledger.py:412`）、不豁免 `【AI训练知识】`/结构章规则、不按报告类型分档——这些属 G4-GATE 待拍板，Phase 4 只加观测。
3. **不改 `third_party/gpt_researcher`**；不做 Q-SERVICE（服务端锁/协议/子 query 穿透/任务级凭据映射）——单独立项（Phase 3 交接 §8.3）。
4. **不整体退役 V15、不改 CLI `--mode deep` 默认语义**（除非 G4-V15 明确批准）；不动 `task_state.py` 的 `"v15"` 阶段键、`_should_enter_v15_on_resume`、`pipeline_mode` 恢复逻辑（旧任务兼容与测试依赖，`v15_archaeology.md` §4.3）。
5. **不做 GUI 新控件/布局/文案（`main.py` 零 diff）**——Phase 5 范围；`--confirm-ultra-spend` 弹窗化已在 Phase 5 落地，Phase 4 不碰。
6. **不合并两套 SearchManager**（`调研工具/search.py` 与 `shared/search/manager.py`）；不新增 provider 路由引擎；Tavily 仍后置。
7. **不改默认预算/预设数值**（`max_search_budget` 20/40、`auto_supplement`、`auto_fill_final_gaps` 默认值）——除非 G4-D5/G4-BUDGET 签字。
8. **不做真实 API 实验/不花钱**（除非 G4-SPEND 授权）；不 commit/push/merge（除非 G4-COMMIT 授权）。
9. **不重命名/删除既有测试断言**（除 G4-V15 批准后随死代码删除的 `v15_3_config` 相关项；当前无测试引用 `v15_3_config`，`v15_archaeology.md` §4.2）。
10. **不实现 Q-MAP/Phase 5 模板产品化**（Phase 3/5 已交付部分不动）。

---

## 4. 人工门与保守默认（G4 门总表）

> 未书面签字时，执行 agent 一律按「保守默认」列执行，并在 `$EVD\phase4_g0_decision.md` 标注「按保守默认执行」，**不得**写成「用户已批准」。用户签字原件由用户/主编排填写，执行 agent 不得代签。

| 门 | 决策内容 | 推荐【建议】 | 未签字时的保守默认 | 证据/签字位置 |
|---|---|---|---|---|
| **G4-D5** | `final_gap` 默认策略：`advise_only`（Phase 0 倾向）还是维持 `append_only`；`advise_only` 下是否允许一次缺口生成 LLM 调用（即使搜索预算为 0） | 默认 `advise_only`（不自动搜索、不扣搜索预算，缺口清单/建议 query 落 artifact）；仍允许一次 `max_tokens=200` 级 LLM 调用生成缺口并记录 token | 默认保持现状 `append_only`（`auto_fill_final_gaps=True`）；只新增可配置键，零行为变化 | `$EVD\phase4_g0_decision.md`；`phase0_review_decision.md:20-25` |
| **G4-BUDGET** | 是否引入「补搜保留额度」及默认值；是否调整 CLI/GUI 默认预算（20/40） | 新增可配置 `supplement_reserve_budget`（默认 0=关闭）；是否默认开启/改预设由用户决定 | 默认 0（关闭），预算行为零变化；仅在文档与 verification 记录「预算耗尽导致补搜/final_gap 跳过」现状 | g0；`ab_strict_comparison_report.md:59`；`cli_stderr.log:248/455/334/619` |
| **G4-LEDGER** | 费用/token 台账口径：币种（CNY/USD）、`gptr_cost_per_session=0.8` 单位、DeepSeek 搜索单价版本、桌面 LLM 是否按 `deepseek_cost_per_1k` 估算或只记 tokens；台账 artifact 是否默认开启（新增文件） | 只记 tokens 与调用次数（可复算）；费用字段全部 `estimated` 标记 + 单价版本；缺失一律 `not_recorded`；新增 artifact 默认开启（加法、不改既有字段） | 台账默认**关闭**（新配置键 `usage_ledger_enabled=False`），仅模块与测试落地；不新增默认 artifact；不改既有 `cost_estimated` 语义 | g0；`evaluation_contract.md:145/173-176`；`config.py:439/492`；`v16_1_utils.py:47/154-319` |
| **G4-GATE** | 是否调整质量门禁阈值/口径（分报告类型、分档、豁免规则） | **不动**阈值与公式；仅新增 `quality_gate.json` 结构化观测与 metrics 加法字段 | 不动（同推荐）；仅观测落盘 | g0；`shared/claim_ledger.py:412`；`ab_strict_comparison_report.md:32` |
| **G4-QITER** | Q-ITER：`execute_search_batches(max_iterations=1)` 形参默认与 engine `cfg.get("max_iterations",2)` 口径统一/重命名；`gptr_iterations` 是否下发、worker `MAX_ITERATIONS` 是否改 | 仅做命名澄清文档 + 纯函数测试；**不**改默认值/形参/worker | 不改任何默认值与 worker；仅文档/测试记录双迭代命名 | g0；`search.py:2128`；`engine.py:1933/326-328`；`shared/planning/model.py:160-165` |
| **G4-V15** | V15 退役与 CLI 分叉：①仅文档正名 + 删 `v15_3_config.py` 死代码；②CLI/eval `--mode deep` 改走新引擎；③整体退役 V15 | ①（低风险）：文档正名 + 删死代码与三处导入；②留待单独拍板（需同步测试/恢复兼容）；③不做 | 仅做文档正名（若 G4-V15 不批则文档也不动，记入残留风险）；不删任何代码、不改 `cli.py:70/668` | g0；`v15_archaeology.md` §4/§6 R1/R4/R6/R7；`cli.py:70/668`；`main.py:50` |
| **G4-REVIEW** | 独立评审（未参与实现的评审子 agent） | 流程门不可豁免：P0/P1 必须修复→复审→`phase4_review_decision.md` | 无 APPROVED/APPROVED_WITH_FOLLOWUPS 不得进入最终签字 | `$EVD\review\` |
| **G4-SPEND** | 是否授权真实 API 实验（如 40 页常规 vs 超深度 A/B、D5 `advise_only` vs `append_only` 对照），授权书需含 run 上限/双币种预算/key 来源/样本/时间窗/熔断/证据要求 | 默认 **BLOCKED**：Phase 4 离线交付；真实实验另行授权（`ab_strict_comparison_report.md:64` 已列 40 页 A/B 待授权） | 零真实请求；`spend\BLOCKED_BY_G4_SPEND.md` | g0 + `spend\authorization.md` |
| **G4-EXEC** | 执行位置：新 worktree 还是旧 `provider-unification` worktree | 新 worktree（`C:\deepsearch\worktrees\phase4-gap-ledger`，分支 `hotl/phase-4-gap-ledger`，基于 `987769e`） | 新 worktree；主检出保持干净 | g0；AGENTS §5.5 |
| **G4-COMMIT** | 是否提交 | 默认 **DEFERRED**：不 commit/push/merge | 不提交；HEAD 保持 `987769e`（或授权提交后记录新 HEAD） | g0；`review\step*_head.txt` |

---

## 5. 总体设计（最小实现，不做过度设计）

### 5.1 GapLedger 最小数据模型【建议】

```python
# shared/gap_ledger.py（新文件；仅标准库 dataclasses/json/uuid/time，不 import 桌面 调研工具）
GAP_SCHEMA_VERSION = "gap_ledger.v1"

@dataclass
class GapNeed:
    need_id: str                 # "need_" + uuid4().hex[:12]
    task_id: str = ""
    source_stage: str = ""       # plan_gap_supplement | chapter_expand | denoise | final_gap
    chapter_id: str = ""         # 例如 "chapter_2"（0 基下标）或 ""
    claim_ref: str = ""          # 可选：声明/缺口原文摘要（<=120 字）
    gap: str = ""                # 缺口描述
    suggested_query: str = ""    # 建议 query
    status: str = "open"         # open | resolved | deferred | rejected
    reason: str = ""             # deferred/rejected 原因（budget_exhausted/not_consumed/no_results/duplicate）
    material_ids: List[str] = field(default_factory=list)
    consumed: bool = False       # 补到的素材是否进入章节正文/被章节引用
    created_at: str = ""
    updated_at: str = ""
```

- 状态机：`open → resolved`（补到素材且被消费/可验证消费）、`open → deferred`（预算不足/证据不足/未消费）、`open → rejected`（重复/无效 query）；禁止终态回退（除非显式 `force` 且测试锁定）。
- 序列化：`GapLedger.to_dict()/from_dict()`，schema 版本字段；未知键容忍（镜像 Phase 2 `from_dict` 风格）。
- **不做**：不做复杂优先级评分、不做跨任务账本、不做数据库；单任务单 JSON artifact。

### 5.2 三入口 + 计划级接入与 `need_id` 透传【建议】

- **入口 1 计划级**：`auto_supplement_for_gaps`（`engine.py:2290-2348`）对每个 `空缺` 方向生成 `GapNeed(source_stage="plan_gap_supplement", gap=direction, suggested_query=query)`；调用 `_search_within_budget` / `search_density` 时把 `need_id` 放入 `_trace_ctx`。
- **入口 2 章节 EXPAND**：`write_chapters` 内两处 `multi_search`（`engine.py:3622-3626`、`:3658-3662`）生成 `GapNeed(source_stage="chapter_expand", chapter_id=f"chapter_{idx}", gap=ch["title"], suggested_query=gap_query/alt_query)`；命中素材写回 `need.material_ids`。
- **入口 3 去噪**：`chapter_level_denoise`（`engine.py:3948-3996`）对每个 LLM 给出的 gap `{claim, missing, query}` 生成 `GapNeed(source_stage="denoise", chapter_id=..., gap=claim/missing, suggested_query=query)`；`_search_within_budget` ctx 带 `need_id`（多条 query 同属一个 need 时取首条或逐条 need——**建议**：一个 gap 条目一个 `need_id`，其多条 query 共享；实现最简）。
- **入口 4 最终缺口**：`final_gap_check`（`engine.py:5324-5391`）对每个 gap 生成 `GapNeed(source_stage="final_gap", gap=gap, suggested_query=gap)`。
- **透传**：`search.py::_trace_search` 的 `record_fields` 增加 `need_id=ctx.get("need_id", "")`（加法；旧调用 ctx 无此键 → `""`，与 `SearchCallRecord` 默认一致）；`SearchCallRecord.need_id` 已有字段（`search_trace.py:112`）。
- **落盘**：`_state_store.save_artifact("gap_ledger", ledger.to_dict())`（沿用 `TaskStateStore` 机制；`artifacts/gap_ledger.json` 由 store 落盘），并在 `_flush_search_tracer`/`_adopt_ultra_result` 收尾时刷新。
- **消费判定（最小版）**：补搜命中后若同一流程把素材加入 `all_materials` 且章节/正文引用（`material_id` 出现在章节文本引用或 `chapter_materials` 分配）则 `consumed=True` → `resolved`；否则 `consumed=False` → `deferred(reason="not_consumed")`。**不做**自动回写正文（staged-rewrite 是 non-goal）。
  - **【事实】注意**：EXPAND 与 denoise 在命中后会立即让 LLM 就地补写当前章节（`engine.py:3633-3638`、`:3981-3996`），可视为「消费」；`final_gap` 与 `plan_gap_supplement` 只入池（`engine.py:5383`、`:2325/2342`），默认只能是 `deferred(not_consumed)` 或由章节素材分配/引用检测判定为 `resolved`。此判定口径需 G4-D5 确认（`advise_only` 下 final_gap 无素材入池，全部 `open→deferred` 并输出建议）。

### 5.3 D5 策略【建议】

- 新配置键 `final_gap_strategy`，取值 `"advise_only" | "append_only"`（`staged_rewrite` 仅枚举/显式拒绝，记录 `not_enabled`）。
- `advise_only`：`final_gap_check()` 生成 gaps（LLM 调用，`max_tokens=200` 不变）→ 写 `GapNeed` → 落 artifact → **不调用** `multi_search`、不扣预算；即使 `search_budget == 0` 也允许生成缺口（不消耗搜索预算；但会产生一次 LLM token，需 G4-D5 确认）；不因 `auto_fill_final_gaps` 为 True 而搜索（`advise_only` 优先级高于旧布尔键，且旧键保持兼容）。
- `append_only`：保持现状（`auto_fill_final_gaps=True` 时搜索入池），但命中素材在账本记 `deferred(not_consumed)`，artifact 与 `coverage_notes` 显式提示「补证包未入正文」，消除「静默」。
- 默认值：G4-D5 签字前缺省 `append_only`（零变化）；签字后缺省 `advise_only`。
- **不做**：不自动重写章节、不改 `auto_fill_max_gaps/rounds/sources_per_round` 默认值。

### 5.4 预算策略【建议】

- 新增配置键 `supplement_reserve_budget`（默认 0=关闭）。纯函数 `compute_depth_search_budget(limit, reserve)`：深度搜索/批次搜索阶段可用额度 = `max(0, limit - reserve)`；`reserve` 预留给写作期补搜（EXPAND/denoise/final_gap）。实现最简：在 `engine.py` 的 `_resolve_search_budget` 之后不改 `state.search_budget` 语义，只在 `depth_search` 批次/超深度本地批次前判断 `state.search_budget > reserve`（超深度经 `_EngineLocalBatchPort` 传入时也受限）——**需在正式计划里用最小等价实现确定**，避免引入第二套预算状态机。
- 默认 0 时与现状完全一致；开启后由测试锁定「保留额度不被批次搜索耗尽」。
- **不做**：不改 20/40 默认值、不改 GUI 预设、不做动态预算分配算法。

### 5.5 费用 / Token 台账【建议】

- 新模块 `shared/observability/usage_ledger.py`（纯逻辑 + 聚合，不 import 桌面模块）：
  - `LlmCallRecord`：`ts/role/model/model_role/route/attempt/status/elapsed_ms/finish_reason/input_tokens/output_tokens/reasoning_tokens/total_tokens/error_type`（字段与现有 `[LLMCall]` 事件一致，`config.py:884-928`）。
  - `UsageLedger.add_llm_call(record)` / `add_gptr_session(...)` / `add_search_summary(...)` / `to_dict()`（按 role/model 汇总 + totals；缺失字段写 `"not_recorded"`；`cost_basis` 标 `estimated|not_recorded`）。
- 接线（薄）：
  - `调研工具/config.py`：`LLMClient` 在 `_emit_call_event` 同位置把事件字典回调给可选 `usage_sink`（或 `_token_callback` 扩展为保留旧签名 + 新增 `_usage_callback`；**建议**新增可选 `_usage_callback`，旧 `_token_callback` 不动，零破坏）。
  - `调研工具/engine.py`：`__init__` 创建 `UsageLedger` 并挂到 `llm`；常规 `depth_search` 的 gptr 记录改为 `add_gptr_session`（同时保留旧 `cost_tracker.record_search("gptr", ...)` 兼容）；`_EngineGptrPort.submit` 每层记录会话（substudy_id/layer/gptr_task_id/gptr_session_id/耗时/结果字节数/`usage="not_recorded"`/`estimated_cost="not_recorded"`）；收尾 `_finish_engine_run` 或 `_step_quality_check` 后 `save_artifact("usage_ledger", ledger.to_dict())`（是否默认开启见 G4-LEDGER）。
  - 搜索次数/预算：复用 `search_calls.json`（`_flush_search_tracer` `engine.py:7349-7364`）与 `budget` 快照（`:7420-7436`），在台账里汇总 `outcome` 计数（success/cache_hit/dedup_skip/budget_skip/error…）；DeepSeek 搜索费用默认 `not_recorded`（除非 G4-LEDGER 给定单价版本）。
- **不做**：不解析/不依赖日志文件做聚合（内存记录 + artifact）；不臆造 GPTR 服务端 token；不改 `SearchCostTracker` 既有接口。

### 5.6 Q-ITER / Q-SERVICE / V15 与 CLI 分叉【建议】

- **Q-ITER（条件 Step，默认仅准备）**：文档/注释明确 `gptr_iterations`（服务端 `MAX_ITERATIONS`）与 `local_query_rounds`（桌面批内扩展轮数）双命名；不改 `execute_search_batches(max_iterations=1)` 形参默认（旧位置参数兼容）；不改 `gptr_iterations` 缺省 None；不改 `gptr_service/core/worker.py`。若 G4-QITER 批准统一默认值，另起 Step 并全量回归。
- **Q-SERVICE**：Phase 4 **不做**（维持缓办）；在 verification 记录现状（`worker.py:45` 全局锁、无 usage 字段）。
- **V15/CLI 分叉（条件 Step）**：
  - 默认（若 G4-V15 批准①）：更新 `docs/WIKI.md`（`:62-83`、`:92`、`:298`、`:363`、`:733`、`:773`）、`docs/调研工具_全链路.md`（`:38`、`:52-53`、`:95-104`）、`README.md`（`:306-307`、`:373`、`:450`）说明：GUI「超深度」= `ultra_depth_mode=auto` + `pano_three_layer`（≥40 页软门、花费确认）；CLI `--mode deep` 当前仍触发 V15（遗留）；`v15_3_config.py` 为死代码/已删。删除 `调研工具/v15_3_config.py` + `engine.py:51`、`search.py:17`、`config.py:14` 三处导入（全仓无调用、无测试引用；`v15_archaeology.md` §4.1-4.2）。
  - 若 G4-V15 批准②（CLI 切换）：`cli.py:70`/`668` 改为 `v15_mode_forced=False`，`--mode deep` 映射 `ultra_depth_mode="auto"`（与 GUI 一致），并补 CLI 测试 + 处理依赖 `v15_mode_forced=True` 的既有测试；不删 V15 管线主体（保留 `v15` 阶段键与恢复兼容）。
  - 整体退役③：Phase 4 不做（列为后续独立 Phase 候选）。

### 5.7 模块布局与依赖方向【建议】

```text
shared/
  gap_ledger.py                       # 新：GapNeed/GapLedger 纯模型 + 状态机 + 序列化
  observability/
    usage_ledger.py                   # 新：桌面 LLM / GPTR 会话 / 搜索汇总台账（纯逻辑）
调研工具/
  engine.py                           # 薄接线（# [Phase4]）：四入口记账、need_id ctx、final_gap 策略、
                                      #   gate artifact、_EngineGptrPort 会话台账、_append_materials 调用方登记
  search.py                           # 仅 _trace_search 透传 need_id（加法）
  config.py                           # 新增配置键默认值（默认保持现状）+ LLMClient usage 回调钩子（可选）
  v15_3_config.py                     # 条件删除（G4-V15 ①）
cli.py                                # 仅条件 Step（G4-V15 ② / G4-QITER）；默认零改动
调研工具/research_config.example.json # 示例键加法（# [Phase4]）
docs/WIKI.md、docs/调研工具_全链路.md、README.md  # 条件 Step（G4-V15 ① 文档正名）
tests/
  test_phase4_gap_ledger.py
  test_phase4_gap_entrypoints.py
  test_phase4_final_gap_strategy.py
  test_phase4_budget_policy.py
  test_phase4_usage_ledger.py
  test_phase4_quality_gate_artifact.py
  test_phase4_v15_cli_docs.py（条件）
```

依赖方向：`shared/gap_ledger.py`、`shared/observability/usage_ledger.py` 不 import `调研工具`/`engine`/`search`；桌面侧实现注入。新增文件均为全新文件（回滚=DeleteFile）；tracked 文件（engine/search/config/cli/example/docs）仅按 `# [Phase4]` hunk 手动反向，禁止整文件 git 还原。

---

## 6. 执行 Steps（草案；每步含目的 / 改动文件候选 / 验证标准 / 回滚）

> 施工遵循 TDD：每个行为变更先 RED 后 GREEN；每步结束跑相关测试并留存输出到 `$EVD\red\`、`$EVD\green\`。以下命令为建议形态（PS5.1；`$WT`/`$EVD` 执行时赋值，无 `&&`）。

### Step 0：阶段边界校验 + 证据骨架 + 卫生脚本基线
- **目的**：确认基线 HEAD=`987769e`、工作区干净/仅已知未跟踪、记录 `git status` 与基线快照；创建 `$EVD` 子目录（`red/green/junit/scripts/snapshots/reports/review/spend`）；建 `phase4_g0_decision.md` 骨架（逐门列 G4-*，不代签）。
- **改动文件候选**：无产品改动；仅 `$EVD` 内文件。
- **验证标准**：`git -C $WT rev-parse HEAD` = `987769efc3f107b911f7cfadbd1c8131b0e482ea`；`git -C $WT status --porcelain -uall` 输出为空或与记录的基线一致；卫生脚本初版 `scripts/phase4_hygiene_check.py` 打印 `PHASE4_HYGIENE_OK`。
- **回滚**：删除 `$EVD` 内 Step 0 文件（纯证据/空目录）；产品零改动。

### Step 1：基线全量测试 JUnit 记账（只记账不改码）
- **目的**：在干净 worktree 复跑全量测试，落 `junit/phase4_step1_baseline.xml` 与控制台输出；确定 Phase 4 的 JUnit `tests` 基线与 skipped 上限。
- **改动文件候选**：无。
- **验证标准**：`python -m pytest tests 调研工具 -q --junitxml=$EVD\junit\phase4_step1_baseline.xml` 退出码 0；解析 XML 记 `tests/failures/errors/skipped` 写入 `reports/step1_baseline_console.txt`；禁止引用旧文档数字代替实测。
- **回滚**：删除两份证据即可（不改码）。

### Step 2：GapLedger 纯模型 + 状态机 TDD
- **目的**：`shared/gap_ledger.py` 最小实现与离线测试（§2.2-1 的①-⑤）。
- **改动文件候选**：新增 `shared/gap_ledger.py`、`tests/test_phase4_gap_ledger.py`。
- **验证标准**：`python -m pytest tests/test_phase4_gap_ledger.py -q` 全绿；RED 输出先落 `red/step2_gap_ledger.txt`；测试覆盖 `need_id` 生成、终态合法迁移/非法迁移拒绝、重复缺口合并、`to_dict/from_dict` 往返、`deferred` 原因、幂等重建。
- **回滚**：DeleteFile 两文件。

### Step 3：四入口接入 + `need_id` 透传 + 账本落盘（离线 fake）
- **目的**：`engine.py` 四个补搜入口（`auto_supplement_for_gaps`、EXPAND、`chapter_level_denoise`、`final_gap_check`）记账；`search.py::_trace_search` 透传 `need_id`；`_state_store.save_artifact("gap_ledger", ...)`；`_append_materials` 调用方登记素材归属。默认搜索行为不变（仍按原预算/开关执行）。
- **改动文件候选**：`调研工具/engine.py`（`# [Phase4]` hunk）、`调研工具/search.py`（`_trace_search` 加 `need_id`）、`tests/test_phase4_gap_entrypoints.py`。
- **验证标准**：离线 fake searcher 测试：每个入口产生 `need_id` 且进入 `_trace_ctx`；`SearchCallRecord.need_id` 落盘值正确；默认配置下 `multi_search` 调用次数/参数/预算扣减与基线一致；`gap_ledger.json` 存在且字段可 join `search_calls.json`。
- **回滚**：DeleteFile 测试；按 `# [Phase4]` 手动反删 engine/search hunk；复跑 `tests/test_search_budget.py tests/test_phase2_search_trace.py` 确认旧断言全绿。

### Step 4：素材消费/终态标记与可见性
- **目的**：补搜素材命中后更新 `GapNeed.material_ids` 与终态；未消费素材标 `deferred(not_consumed)` 并写 `coverage_notes`（如「N 条补搜素材未入正文，见 gap_ledger」）；报告/artifact 可见。
- **改动文件候选**：`调研工具/engine.py`（`_append_materials` 调用方 / `_step_quality_check` 前汇总）、`tests/test_phase4_gap_entrypoints.py`（追加）、必要时 `shared/gap_ledger.py` 小助手函数。
- **验证标准**：离线测试覆盖「命中并消费 → resolved」「命中未消费 → deferred」「预算耗尽 → deferred(budget_exhausted)」「重复缺口 → rejected/合并」；`_coverage_notes` 不破坏既有断言（`tests/test_phase2/3` 回归）。
- **回滚**：按 `# [Phase4]` 反删 hunk 与测试追加。

### Step 5：D5 策略（`final_gap_strategy`）TDD
- **目的**：按 G4-D5 实现 `advise_only` 与 `append_only` 分支；`advise_only` 不调 `multi_search`、不扣预算、仍产出缺口清单+建议 query 并落 artifact；`staged_rewrite` 显式拒绝；默认值按门签字（未签=现状 `append_only`）。
- **改动文件候选**：`调研工具/engine.py`（`final_gap_check` 分支 + 配置读取）、`调研工具/config.py`（新键默认值，未签默认保持现状）、`tests/test_phase4_final_gap_strategy.py`。
- **验证标准**：`advise_only` 下 fake searcher `multi_search` 调用 0 次、预算不变、`final_gap_ledger` 有缺口条目与 `suggested_query`；`append_only` 下行为与 HEAD 一致；`search_budget=0` 时 `advise_only` 仍输出缺口（若 G4-D5 确认允许 LLM 调用）；`tests/test_search_budget.py::test_zero_budget_skips_final_gap_llm_check` 等既有断言按签字后的默认口径处理（未签默认时保持旧断言全绿）。
- **回滚**：按 `# [Phase4]` 反删分支与配置键；删测试文件。

### Step 6：预算策略（`supplement_reserve_budget`，默认 0）TDD
- **目的**：按 G4-BUDGET 实现可配置补搜保留额度（默认 0=零变化）；开启时深度搜索/批次/超深度本地批次不耗尽保留额度；测试覆盖保留额度存在时 EXPAND/denoise/final_gap 可执行。
- **改动文件候选**：`调研工具/engine.py`（`depth_search`/批次/`_EngineLocalBatchPort` 预留判断）、`调研工具/config.py`（默认 0）、`tests/test_phase4_budget_policy.py`。
- **验证标准**：默认 0 时 `tests/test_search_budget.py` 全绿且调用次数/参数与基线一致；开启保留额度时离线 fake 断言批次阶段不越过 `limit-reserve`、写作期补搜仍有额度；超深度路径（`ultra_depth_mode=on` fake GPTR）同样受限。
- **回滚**：按 `# [Phase4]` 反删；删测试。

### Step 7：费用 / Token 台账（`usage_ledger`）TDD
- **目的**：实现 `shared/observability/usage_ledger.py` 与薄接线（§5.5）；落 artifact（默认开关按 G4-LEDGER）；`not_recorded` 纪律；记录 GPTR 常规与超深度每层会话；LLM 调用按 role/model 汇总 tokens/耗时/重试/失败；搜索次数汇总。
- **改动文件候选**：新增 `shared/observability/usage_ledger.py`、`tests/test_phase4_usage_ledger.py`；`调研工具/config.py`（可选 usage 回调钩子 + 开关默认）、`调研工具/engine.py`（创建/挂接/落盘/`_EngineGptrPort` 会话记录）、`调研工具/research_config.example.json`（示例键）。
- **验证标准**：离线测试：fake LLM 回调事件聚合正确；缺失 usage 写 `"not_recorded"` 且不出现 0 冒充（用显式断言）；超深度 fake 3 层产生 3 条 gptr 会话记录；默认开关关闭时（若 G4-LEDGER 未签）不新增 artifact、既有 metrics 不变；`tests/test_llm_call_observability.py` 全绿。
- **回滚**：DeleteFile 新模块/测试；按 `# [Phase4]` 反删 config/engine hunk；example JSON 反删键并 `json.load` 校验。

### Step 8：质量门禁结构化观测（不改阈值）
- **目的**：把 `GateResult` 结构化字段落盘 `quality_gate.json`（artifact），CLI metrics 仅加法；不改 `run_gate` 公式与 summary 文案。
- **改动文件候选**：`调研工具/engine.py`（`_step_quality_check` 落盘）、`cli.py`（仅加法 metrics，若需要）、`tests/test_phase4_quality_gate_artifact.py`。
- **验证标准**：离线测试：artifact 字段与 `GateResult` 一致（`passed/summary/unsupported/number_miss/disputed/stale/claim_count/unsupported_reason_counts`）；`passed` 公式/既有 `tests/test_claim_ledger.py` 全绿；`cli.py` 既有 metrics 断言不回归。
- **回滚**：按 `# [Phase4]` 反删。

### Step 9：Q-ITER 条件 Step（默认仅命名/纯函数/文档准备）
- **目的**：按 G4-QITER 执行；默认只补注释/文档与纯函数测试（`build_gptr_config_overrides` 行为不变），不改 `execute_search_batches` 形参默认、不改 `gptr_iterations` 缺省、不改 `worker.py`。
- **改动文件候选**：`tests/test_phase4_qiter_naming.py`（或并入现有测试追加）；条件批准时 `search.py`/`engine.py`/`cli.py`/`worker.py` 另行最小改动（需重新评审白名单）。
- **验证标准**：默认分支下 `tests/test_phase3_cli_config.py`、`tests/test_phase2_search_trace.py` 全绿；无 `worker.py` diff。
- **回滚**：删测试/反删 hunk。

### Step 10：V15 / CLI 分叉与文档正名（条件 Step，G4-V15）
- **目的**：按 G4-V15 执行①/②/③；默认仅①（文档正名 + 删死代码 `v15_3_config.py` 与三处导入）；不改 `cli.py:70/668` 除非②获批准；不删 V15 管线主体与 `v15` 阶段键。
- **改动文件候选**：`docs/WIKI.md`、`docs/调研工具_全链路.md`、`README.md`；`调研工具/v15_3_config.py`（删除）+ `调研工具/engine.py:51`、`调研工具/search.py:17`、`调研工具/config.py:14`（删导入）；条件②：`cli.py` + `tests/test_phase4_v15_cli_docs.py`。
- **验证标准**：`python -m py_compile` 相关文件退出 0；全量回归全绿；文档 Grep 不再出现与现状矛盾的「超深度=强制框架涌现」表述（保留历史说明需明确标注）；若删 `v15_3_config.py`，全仓 Grep 无引用。
- **回滚**：文档按 diff 手动反向；三处导入手动恢复；`v15_3_config.py` 可从 git 历史恢复（`git show 987769e:调研工具/v15_3_config.py` 只读查看，禁止 checkout 覆盖其他改动）。

### Step 11：全量回归、JUnit 只增不减硬门、卫生与快照、验证报告
- **目的**：跑全量 JUnit 落 `junit/phase4_full.xml`；对比 Step 1；卫生脚本检查白名单/禁径/密钥/副产物；快照与 `reports/phase4_verification.md`（镜像 Phase 3 八节结构：环境/测试/变更/设计验收/交接处置/行为保持与安全/已知限制/未执行与交接）。
- **改动文件候选**：仅 `$EVD` 内脚本/报告/快照。
- **验证标准**：JUnit `tests_full >= tests_step1`、failures=0、errors=0、skipped 不增；卫生打印 `PHASE4_HYGIENE_OK`；快照逐字节校验通过；verification 无占位符。
- **回滚**：删除 `$EVD` 可重建部分；不得用快照反向覆盖 worktree。

### Step 12：独立评审、人工门定稿与交接（默认不 commit）
- **目的**：主编排另起未参与实现的评审子 agent，出 `review/phase4_code_review.md`（首行 `VERDICT:`、P0-P3 分级、Symptom→Source→Consequence→Remedy）→ 修复轮 → 复审 → `phase4_review_decision.md`；定稿 `phase4_g0_decision.md`（逐门记录推荐/实际/保守默认依据/证据路径/签字，不代签）；最终齐备性校验；G4-COMMIT 默认 DEFERRED；Phase 5 交接（若有）。
- **改动文件候选**：`$EVD\review\`、`$EVD\phase4_g0_decision.md`；修复代码按所属 Step 回滚。
- **验证标准**：最终核对打印 `PHASE4_STEP12_READY_FOR_USER_SIGN_OFF`；`phase4_g0_decision.md` 含全部门（G4-D5/BUDGET/LEDGER/GATE/QITER/V15/REVIEW/SPEND/EXEC/COMMIT）；HEAD 仍为 `987769e`（除非授权提交并记录）。
- **回滚**：评审证据保留；代码按 Step 反向；提交撤销只走 `git revert`（不 `reset --hard`）。

---

## 7. 证据目录与验证清单

### 7.1 建议 `$EVD` 结构（执行 agent 创建；起草者未创建）

```text
$EVD\
  phase4_g0_decision.md          # G4 十门总表（推荐/实际采用/保守默认依据/证据路径/用户签字），不代签
  red\                           # 各 TDD Step RED 原始输出（stepN_*.txt）
  green\                         # GREEN/定向复跑输出
  junit\
    phase4_step1_baseline.xml    # Step 1 基线（权威）
    phase4_full.xml              # Step 11 终态（唯一权威计数源）
  scripts\
    phase4_hygiene_check.py      # 白名单/禁径/密钥/副产物检查，末行 PHASE4_HYGIENE_OK
    snapshot_phase4.py
  snapshots\phase4_locked_snapshot\   # 逐文件副本 + whitelist.txt + git_status.txt + head.txt + phase4_full.patch
  reports\
    step1_baseline_console.txt
    phase4_verification.md       # 八节结构
    step11_junit_compare.txt
    step11_hygiene.txt
  review\
    phase4_review_packet.md
    phase4_code_review.md        # 首行 VERDICT:
    phase4_review_recheck.md（条件）
    phase4_review_decision.md
    step12_head.txt
    step12_final_gate_check.txt
    phase4_commit_record.md（仅授权提交时）
  spend\
    BLOCKED_BY_G4_SPEND.md       # 默认（未授权真实实验时）
    authorization.md + runs\ + experiment_report.md（仅 G4-SPEND 授权后）
```

### 7.2 每步证据留存要求

| Step | 必留证据 |
|---|---|
| 0 | `reports/step0_head.txt`、`reports/step0_git_status.txt`、`reports/step0_hygiene.txt`、`phase4_g0_decision.md` 骨架 |
| 1 | `junit/phase4_step1_baseline.xml`、`reports/step1_baseline_console.txt` |
| 2–8 | `red/stepN_*.txt`、`green/stepN_*.txt`、对应测试文件与产品 diff（快照在 Step 11 统一留存） |
| 9–10（条件） | 若执行：同 2–8；若未签字跳过：在 `phase4_g0_decision.md` 与 verification 记录「按保守默认跳过」 |
| 11 | `junit/phase4_full.xml`、`reports/step11_junit_compare.txt`、`reports/step11_hygiene.txt`、`snapshots/phase4_locked_snapshot/`、`snapshots/phase4_snapshot_verify.txt`、`reports/phase4_verification.md` |
| 12 | `review/` 四件 + `step12_head.txt` + `step12_final_gate_check.txt`；条件 `phase4_commit_record.md` |
| 花费（若授权） | `spend/authorization.md`（双签、run 上限、双币种预算、key 来源、样本、时间窗、熔断、证据要求）、`spend/runs/<UTC>/`、`spend/experiment_report.md` |

### 7.3 最终齐备性检查清单（Step 12 verify 断言草案）

- [ ] `$EVD\phase4_g0_decision.md` 存在且含 G4-D5、G4-BUDGET、G4-LEDGER、G4-GATE、G4-QITER、G4-V15、G4-REVIEW、G4-SPEND、G4-EXEC、G4-COMMIT 十个门；未签字门明确写「按保守默认执行」。
- [ ] `$EVD\junit\phase4_step1_baseline.xml` 与 `phase4_full.xml` 均存在；full 的 tests ≥ baseline、failures=0、errors=0、skipped ≤ baseline。
- [ ] `$EVD\reports\phase4_verification.md` 八节齐全且无 TODO/TBD 占位。
- [ ] `$EVD\review\phase4_code_review.md` 首行 `VERDICT:` 为 APPROVED 或 APPROVED_WITH_FOLLOWUPS；`phase4_review_decision.md` 存在。
- [ ] `$EVD\snapshots\phase4_locked_snapshot\whitelist.txt` 与 `git status --porcelain -uall` 对账一致；卫生 `PHASE4_HYGIENE_OK`。
- [ ] `$EVD\spend\BLOCKED_BY_G4_SPEND.md` 或授权实验三件套存在（二选一）。
- [ ] HEAD 仍为 `987769e`（未提交）或存在 `phase4_commit_record.md`（授权提交）。
- [ ] 无密钥扫描命中；`$EVD` 外无产品目录外的误写产物。

---

## 8. 风险与待决问题

### 8.1 主要风险

| 风险 | 影响 | 缓解 |
|---|---|---|
| 默认策略切换（`advise_only`）改变行为，与「未签字默认零变化」冲突 | 回归/争议 | 默认值只在 G4-D5 签字后切换；未签时保持现状并测试锁定 |
| `advise_only` 下预算为 0 仍调用一次 LLM 生成缺口 | 少量 token 花费/与零预算语义冲突 | 在 G4-D5 明确是否允许；不允许则 `search_budget==0` 时仅做纯规则/返回空并记 `deferred` |
| 账本消费判定误判（入池≠被引用） | `resolved/deferred` 失真 | 最小判定：引用/分配检测 + 显式 `consumed` 字段；测试覆盖；不做自动回写 |
| 台账币种/单价口径不一致（0.8 CNY vs USD；5 元/千次仅参考） | 错误成本结论 | 只记 tokens/次数；费用全部 `estimated`/`not_recorded`；G4-LEDGER 拍板单价版本 |
| V15 删除/CLI 切换波及恢复兼容与既有测试 | 回归面大 | 默认仅删死代码 + 文档；管线主体与 `v15` 阶段键不动；②单独门 + 全量回归 |
| 预算保留额度实现引入第二套预算状态机 | 复杂度/超扣风险 | 只在现有 `ResearchState` 上做「可用上限」判断，不新建状态；默认 0 关闭；纯函数 + 测试 |
| 真实 A/B 未授权 → 质量提升/闭环效果无 E2E 证据 | 只能宣称离线闭环 | 在 verification 明确「真实 E2E 未验证」；`ab_strict_comparison_report.md:64` 的 40 页 A/B 待 G4-SPEND 授权 |

### 8.2 待用户/主编排决定的开放问题（3–6 个核心）

1. **Q-D5（G4-D5）**：Phase 0 倾向 `advise-only`，是否在 Phase 4 把默认值切为 `advise_only`？`advise_only` 下搜索预算为 0 时是否允许一次 `max_tokens≈200` 的 LLM 缺口生成（有 token 花费、无搜索花费）？升级 `append-only`/`staged-rewrite` 的触发条件是否仍为「2–3 次重复实验区间 + 另评」？
2. **Q-BUDGET（G4-BUDGET）**：当前 CLI 默认 20 次查询预算在深度搜索后耗尽，导致自动补搜与 final_gap 被跳过（A/B 两 arm 日志实证）。是否引入「补搜保留额度」并设默认值？是否顺带调整 CLI 默认预算或 GUI 深度预设（40）？未签字是否严格维持 20/40 与零变化？
3. **Q-LEDGER（G4-LEDGER）**：费用/token 台账的口径——币种（CNY/USD）、`gptr_cost_per_session=0.8` 的单位与是否继续使用、DeepSeek 搜索单价是否采用某版本（或只记次数与 `not_recorded`）、桌面 LLM 是只记 tokens 还是按 `deepseek_cost_per_1k=0.01` 估算；台账 artifact 是否默认开启（新增文件）？
4. **Q-V15/CLI（G4-V15）**：是否接受「仅文档正名 + 删 `v15_3_config.py` 死代码与三处导入」作为 Phase 4 小步？CLI/eval `--mode deep` 是否同步切到 `ultra_depth_mode=auto`（与 GUI 一致），还是保留 V15 触发并仅文档标注？整体退役 V15 是否另立 Phase？
5. **Q-GATE（G4-GATE）**：质量门禁维持「无来源/数值未命中/被质疑任一 >0 即不通过」口径吗？是否需要按报告类型/分档，或调整 AI 章节豁免/结构章排除/`max_claims=30` 等口径？（Phase 4 建议不动，仅加结构化观测。）
6. **Q-SPEND/范围（G4-SPEND + Q-ITER/Q-SERVICE）**：是否授权真实 A/B（如 40 页常规 vs 超深度、`advise_only` vs `append_only` 各重复 2–3 次，需 run 上限/双币种预算/key 来源/时间窗）？Q-ITER 是否只做命名与纯函数准备、Q-SERVICE 继续缓办到独立 Phase？

---

## 9. 引用索引（本次只读核实）

### 9.1 代码（主检出 `C:\deepsearch\AI-DesktopResearch`，HEAD=`987769e`）

- `调研工具/engine.py`：`_extract_report_claims` L653；`_recover_report_claims_if_needed` L703；`_maybe_run_ultra_depth` L1485；`_adopt_ultra_result` L1762；`depth_search` L1814（批次搜索 L1915-1936、预算跳过 L1919-1923、gptr 成本 L1839-1842）；`check_plan_coverage` L2185；`_search_within_budget` L2257；`auto_supplement_for_gaps` L2290（预算耗尽 L2301-2303）；`_EngineGptrPort` L258；`_EngineLocalBatchPort` L300；`_EngineTraceSink` L337；`_DenyUltraGptrPort` L357；`cost_tracker` L427-431；`get_eval_metrics` L514；EXPAND 补搜 L3603-3682（ctx L3624/3660）；`chapter_level_denoise` L3921-3998（ctx L3965）；`final_gap_check` L5324-5391（预算 0 L5327-5329、`auto_fill_final_gaps` L5345、ctx L5375）；`manual_supplement` L5535-5543；`_flush_search_tracer` L7349；`_append_materials` L7392；`_on_search_reserved` L7417；`_persist_budget_state` L7420；`_step_gap_detection` L7913-7924；`_step_write_and_polish` L8036（final_gap 调用 L8057-8059）；`_step_quality_check` L8103-8205（gate L8173-8201）；`run()` L8342-8431（V15 分支 L8347-8372）
- `调研工具/search.py`：`build_gptr_config_overrides` L673-699（`:893` 写入 `max_iterations`）；`reserve_external_query` L1742；`search_reserved` L1798；`_trace_search` L1892-1950（record_fields L1917-1943，无 `need_id`）；`search()` 预算预留 L2007-2015（`budget_skip` L2010）；`multi_search` L2099；`execute_search_batches` L2128（ctx L2167-2175）
- `shared/claim_ledger.py`：`QualityGate` L294；`run_gate` L328-439（`passed` L412、summary L418-421）；`extract_claims_from_llm` L981（`number_miss` L1023/1051/1088；`max_claims` L1108）
- `shared/observability/search_trace.py`：`SearchCallRecord` L93-150（`need_id` L112、`task_id/plan_id/substudy_id/batch_id` L108-117、`call_site/phase` L129-131、`gptr_session_id` L150）；`SearchCallTracer` L167-290
- `shared/planning/model.py`：`DecompositionPlan` L142-169（`local_query_rounds` L162、`gptr_iterations` L165）
- `shared/orchestration/model.py`：`MatrixSpec` L74-80（`local_query_rounds=2`、`gptr_iterations=None`）；`LayerRunPlan` L109；`UltraDepthPlan` L156
- `shared/orchestration/runner.py`：`LayerGptrResult` usage/estimated_cost L144-145；totals 成本 L439-447；`max_local_calls` L546-554；`not_recorded` L594-601；usage/cost 汇总 L625-634
- `调研工具/config.py`：`DEFAULT_CONFIG` L427；`deepseek_cost_per_1k` L439；`auto_supplement` L438；`max_search_budget` L464；`auto_fill_final_gaps` L484；`search_cost_tracking` L490；`gptr_cost_per_session` L492；`v15_mode_forced` L508；`_token_callback` L750；`_emit_call_event` L820-828；`chat()` usage 事件 L884-928；`_token_callback` 调用 L911-915
- `调研工具/v16_1_utils.py`：`SearchCostTracker` L154-319（`record_search` L197、`_estimate_cost` L233-248、`get_summary` L259-292）
- `调研工具/main.py`：`build_mode_ultra_config` L39-66；`start_research` 模式覆盖/确认 L819-855；预算默认 regular L543、deep L599
- `cli.py`：`build_cfg` L62；`v15_mode_forced` L70；ultra 默认 L74-80；`collect_metrics` L253-311（`gate_passed` L276）；`eval` L668；`--preset` L728；`--mode` L731；`--ultra-depth` L739；eval `--fail-on-gate` L776-779
- `gptr_service/core/worker.py`：`_execution_lock` L45；`_task_environment` L104（无 `MAX_ITERATIONS`/usage 字段）
- `调研工具/research_config.example.json`：ultra 示例键 L57-59

### 9.2 证据与文档

- `experiment_runs/phase5_gui_modes_20261219/ab_strict_comparison_report.md`：L17-32（A/B 表）、L53-57（结论/门禁）、L59（预算耗尽）、L64（40 页 A/B 待授权）
- `experiment_runs/phase5_gui_modes_20261219/comparison_report.md`：L11-23（40 页 auto 表/门禁）
- `experiment_runs/phase5_gui_modes_20261219/v15_archaeology.md`：§0 L13-17、§3-§4（活代码/测试依赖/可删边界）、§6 R1/R4/R6/R7
- `experiment_runs/phase5_gui_modes_20261219/runs/ab_20261218T234316Z_A_regular/cli_stderr.log`：L248、L455、L492；`run_meta.json` L19-31
- `experiment_runs/phase5_gui_modes_20261219/runs/ab_20261218T234316Z_B_ultra_on/cli_stderr.log`：L334、L619、L651
- `experiment_runs/attribution_20261218/phase0_review_decision.md`：L20-25（D5=advise-only）、L49（token/费用 `not_recorded`、禁单价臆算）
- `experiment_runs/attribution_20261218/evaluation_contract.md`：L145（桌面 token `not_recorded_in_artifacts`）、L173-176（C6/C8/C9）
- `experiment_runs/phase3_three_layer_ultra_depth_20261218/reports/phase3_verification.md`：L392-399（Phase 4 交接）
- `docs/designs/2026-12-18-search-architecture-design.md`：L75（G-ARCH-5）、L119（GapNeed 术语）、L195-204（§5.6）、L230（D5）、L267-272（Phase 4）、L363-365（Q-ITER/Q-SERVICE）
- `docs/plans/2026-12-18-phase-3-three-layer-ultra-depth-workflow.md`：L230-236（§2.9）、L246-253（Non-goals）、L1000（Step 16 交接）
- `AGENTS.md`：L41-44（G4-G7）、L98-110（工作规则）
- `docs/WIKI.md`：L62（超深度走框架涌现）、L363（模式表）、L501-512（8.4 最终缺口）、L721（预算口径）
- `README.md`：L306-307（框架涌现）、L373（`v15_3_config.py`）
- `docs/调研工具_全链路.md`：L38、L52-53、L95-104（v15_archaeology §4.1/§7.3 引用）

---

*草案结束。待主编排者/用户评审后，按 G4 门签字情况转成正式 `docs/plans/` workflow；本文件不构成施工授权。*
