---
intent: 在同一未提交 worktree（hotl/phase-1-provider-unification，HEAD=14675748，Phase1+2 共 21 个未提交路径）上，以「新模块承载 + 加法接线 + 默认关闭 + 全程离线」方式交付 Phase 3：把 GPTR 单跑深度搜索编排为宏观/中观/微观三层（可扩展 N 个 LayerRun）的超深度编排器与 UltraDepthPlan/LayerRunPlan schema；落地用户六条设计中的③批次/迭代参数归属、④三层矩阵展开（每层完整继承同一套批次×迭代）、⑤40 页门控（确定性可离线测试的代理口径 + 显式开关优先）、⑥行业模式评估与 G3-MODE 决策；同时把 Phase 2 独立评审 §9.5 的六项 Phase 3 准入门写成可执行 Step（Q-MAP 批次映射、存储演进 G3-STORE、追溯覆盖边界、R1/R2 首修、真实花费 G3-SPEND 门、既有未决门登记）。
success_criteria:
  - 三层编排器在全离线 fake GPTR adapter/fake task store 下断言调用矩阵正确：默认 3 层 × 每层完整继承同一套 B 批 × R 轮（用户#4 矩阵语义，例：2 批×3 迭代 → 宏观/中观/微观各 2×3，共三套），每层拥有独立 substudy_id 且 plan_id/substudy_id/batch_id/call_id 外键贯穿 ultra_depth_plan.json、layer_runs/ 分片与 search_calls/search_events 追溯。
  - 40 页门控为纯函数且边界可测（39/40/41、None/脏值、显式 on/off 优先级、auto 未达阈值回退旧路径）；门控依据为编制会话已核实的确定性口径（配置目标页数 max_pages），报告字数换算仅作事后估计证据，不臆造不存在的「渲染页数」字段。
  - 行业模式给出带代码/产物证据的评估章节与 G3-MODE 选项+推荐（推荐延续 AGENTS.md 2026-12-18 Q1 已拍板的「统一查询分解引擎 + 模式内模板」，Phase 3 只落配置/CLI/引擎/artifact 接口，不做 GUI）。
  - Phase 2 评审 §9.5 六项全部在本计划中有对应 Step 或用户决策门；R1/R2 作为首个 TDD 修复 Step；Q-MAP 交付 pb_↔旧执行批 dict 确定性映射、生产 ctx 透传 batch_id 与跨产物 join 测试；存储演进给出 2-3 方案对比、G3-STORE 决策与推荐并实现选定方案；三条追溯盲区给出补埋点或书面豁免的可执行步骤。
  - 行为保持硬门：超深度编排默认关闭，关闭时现有深度搜索（含 GUI 既有「超深度」radio=deep/v15_mode_forced 路径）行为零变化；全量测试在 Phase 2 终态 769 passed/4 skipped/2 subtests（JUnit tests 属性 775）基线上只增不减（新增测试数在本计划中均标注「预期」，执行时以 JUnit 实数替换，禁止编造）。
  - 改动文件限定第 4 节白名单（21 个 Phase1+2 路径 + Phase 3 新增/加法修改路径）；Phase 3 卫生脚本末行 PHASE3_HYGIENE_OK；Step 0 复跑 phase2_hygiene_check.py 得 PHASE2_HYGIENE_OK 并与 phase2_locked_snapshot 比对；HEAD 仍为 14675748（不 commit、不 push、不 merge）；全程离线，真实三层 GPTR 运行必须单独 G3-SPEND 书面授权。
risk_level: high
auto_approve: false
branch: hotl/phase-1-provider-unification
stacked_worktree: C:\deepsearch\worktrees\provider-unification
evidence_dir: C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218
---

# Phase 3：宏观/中观/微观三层超深度编排 + 40 页门控 + 模式评估 可执行 Workflow

> 编制日期：2026-12-18（计划起草子 agent 只读调研后编制；本文件是该子 agent 唯一写入文件）
> 上游依据（均在编制会话中用 Read/Grep/只读 Python 重新核实，未盲信转述）：
> - 用户六条原始设计：[AGENTS.md](file:///C:/deepsearch/AI-DesktopResearch/AGENTS.md)（重点 ③批次搜索=分解给 GPTR 的批次与迭代参数、④超深度=GPTR 再分拆宏/中/微 3 次且每层完整继承批次×迭代矩阵、⑤一般 40 页以上才启动、⑥行业搜索本是广度搜索别名但出现产业链/产业规模等行业研究需求，要求评估「开两个模式 vs 合并检索策略」；AGENTS.md L122-L141 已记录 Q1 于 2026-12-18 拍板「统一查询分解引擎 + 模式内模板」、Q2/Q3 推荐口径）。
> - 设计文档：[2026-12-18-search-architecture-design.md](file:///C:/deepsearch/AI-DesktopResearch/docs/designs/2026-12-18-search-architecture-design.md)（术语 L113-L119、Q-ITER L116/L363、第 7 节路线图 Phase 3「GPTR 多子研究编排探针（高风险，需单独授权真实花费）」、第 8 节契约 search_call.v1/DecompositionPlan、第 9 节 D1-D5 决策与 Q-MAP/Q-SERVICE）。
> - Phase 2 评审链：[phase2_code_review.md](file:///C:/deepsearch/experiment_runs/phase2_decomposition_trace_20261218/phase2_code_review.md)（§一 P2-1/P2-3、§9.4 三项缓办正式意见、§9.5 六项 Phase 3 准入门、§9.3 R1/R2、§9.6 复审结论）、[phase2_verification.md](file:///C:/deepsearch/experiment_runs/phase2_decomposition_trace_20261218/phase2_verification.md)（§8 修复轮、§7.2 Phase 3 建议）、[phase2_review_decision.md](file:///C:/deepsearch/experiment_runs/phase2_decomposition_trace_20261218/phase2_review_decision.md)（用户 2026-12-18 批准 Phase 2、继续不提交、授权 Phase 3 起草）、phase2_review_packet.md。
> - Phase 1 边界：[phase1_review_decision.md](file:///C:/deepsearch/experiment_runs/phase1_provider_20261218/phase1_review_decision.md)（桌面归一 provider/key 与 worker 直连边界；进程内读取 research_config.json key 的授权**仅限 Phase 1 单次 DeepSeek 冒烟**，不延伸至 Phase 3 GPTR 花费）。
> - Phase 0 合同：[evaluation_contract.md](file:///C:/deepsearch/experiment_runs/attribution_20261218/evaluation_contract.md)（§5 九项埋点清单、§5.7 search_call_id）、[call_sites.md](file:///C:/deepsearch/experiment_runs/attribution_20261218/call_sites.md)（九调用点主检出 14675748 行号）、attribution.md、fixed_task.json、artifact_inventory.md、phase0_review_decision.md（D5=advise-only，不补跑历史任务）。
> - 镜像计划：[Phase 1 workflow](file:///C:/deepsearch/AI-DesktopResearch/docs/plans/2026-12-18-phase-1-provider-unification-workflow.md)（frontmatter/Step/卫生/人工门/自检结构）、[Phase 2 workflow](file:///C:/deepsearch/AI-DesktopResearch/docs/plans/2026-12-18-phase-2-decomposition-plan-and-search-trace-workflow.md)（双 Stage、TDD RED/GREEN、证据目录、白名单、回滚、自检）。
> 语义身份（slug）：`phase-3-three-layer-ultra-depth`；证据目录（`$EVD`，由**执行 agent** 在 Step 0/1 创建，本计划起草者不创建）：`C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218\`。
> 执行位置：代码与测试全部落在既有 worktree `C:\deepsearch\worktrees\provider-unification`（分支 `hotl/phase-1-provider-unification`，不新建 worktree/分支）；本计划文件位于主检出 `C:\deepsearch\AI-DesktopResearch\docs\plans\`（worktree 内无 docs 副本，沿用 Phase 2 已知 P2-3 现象，以主检出路径为权威文本）。

## 0. 执行约定（执行前必读）

1. **执行模式**：inline 逐步执行、逐步勾选本文件复选框、不依赖 `.hotl/state`；Windows PowerShell 5.1（前缀 `$env:PYTHONIOENCODING='utf-8';`；**禁止使用 `&&`**，PS5.1 不支持；用 `;` 或分行）。本机 bash 为损坏 WSL 占位，禁止 bash 语法。
2. **固定变量**：
   - 主仓库（authoring checkout）：`C:\deepsearch\AI-DesktopResearch`
   - 执行 worktree（`$WT`）：`C:\deepsearch\worktrees\provider-unification`
   - 基线 HEAD：`14675748dc0c53430c2f879a790e3e4c7b1b69e9`（Phase1+2 共 21 路径全部未提交；Phase 3 继续堆叠，不 commit）
   - Phase 2 证据目录（只读上游）：`C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218`（下称 `$P2EVD`）
   - Phase 3 证据目录（`$EVD`）：`C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218`
   - 基线测试口径：Phase 2 复审 canonical 为 **769 passed / 4 skipped / 17 warnings / 2 subtests passed**，JUnit `tests` 属性 775、`<testcase>` 元素 773（见 `$P2EVD\phase2_code_review.md` L255-L257）。编制者只读复跑一次 `python -m pytest tests 调研工具 -q`（cwd=`$WT`），临时 JUnit 曾写入 `$P2EVD\junit\phase3_draft_baseline.xml`，**已立即删除**并复核 `junit\` 无 `phase3*` 残留、`git status --porcelain -uall` 仍为 21 行、phase2 卫生脚本仍 `PHASE2_HYGIENE_OK`；该次 JUnit 解析 tests=775/failures=0/errors=0/skipped=4/time≈41.6s，与复审口径一致。执行 Step 1 必须把正式 JUnit 写入 `$EVD\junit\` 并以实数记账。
3. **纪律（与 Phase 1/2 相同，逐 Step 适用）**：
   - 除本计划文件外，起草者未写/改任何文件；**执行 agent 也只允许写第 4 节白名单内的 worktree 路径与 `$EVD` 内证据**；禁止改主检出其他文件。
   - 禁止任何 git 写操作（add/commit/push/merge/restore/reset/checkout 均需用户在人工门明确授权）；禁止联网；禁止发起真实 DeepSeek/博查/GPTR 搜索或三层 GPTR 运行（离线 fake/合成凭据除外；真实花费仅在 Step 15 的 G3-SPEND 书面授权后按授权范围执行）。
   - 禁止读取 `research_config.json`、`.env*`、`*.key`（含 `$WT\调研工具\research_config.json`）；允许读 `research_config.example.json`、代码、测试、`$EVD`/`experiment_runs` 下的 JSON/MD 报告。
   - 所有新测试必须离线可重复（tmp_path/monkeypatch/依赖注入 fake；合成密钥运行时拼接）；数字、行号、测试名不得编造，执行漂移以符号名为准并在 verification 记录实际行号。
4. **证据目录结构（Step 0/1 由执行 agent 创建；起草者不预创建）**：

```text
$EVD\
  phase3_g0_decision.md            # G3 计划门决定：Step 0 建骨架并记录计划门选择或保守默认，Step 16 定稿补签；逐项 G3-MODE/MAP/40P/STORE/SESSION/ITER/COVERAGE/SPEND/REVIEW/COMMIT；条件 Step（如 Step 9 读 G3-ITER）在文件缺失/未签字时一律按 §2 保守默认执行
  red\                             # 各 TDD Step 的 RED 原始输出（stepN_*.txt）
  green\                           # GREEN/定向复跑输出
  junit\phase3_full.xml            # Step 12 全量 JUnit（唯一权威计数源）
  scripts\phase3_hygiene_check.py  # Step 13 卫生脚本（白名单=21+Phase3）
  snapshots\phase3_locked_snapshot\# Step 13 终态逐文件副本+whitelist.txt+phase3_full.patch
  reports\phase3_verification.md   # Step 13 验证报告（§1-§8 结构镜像 Phase2）
  review\                          # Step 14 独立评审/复审/决策
  spend\                           # Step 15 仅在 G3-SPEND 授权后使用（授权书、预算、run 矩阵、真实证据）
```

5. **证据等级标注约定**：本计划用 **【已核实】**（起草会话 Read/Grep/只读脚本/只读 pytest 实证，附 文件:行号 或 artifact 路径）、**【待决策】**（G3 人工门选项）、**【执行期验证】**（需执行 agent 用真实文件/测试确认，起草时不能下定论）三类标签区分事实、决策与待验项。

## 1. 事实基线（编制时逐行/逐产物核实；行号基于 2026-12-18 未提交 WT，漂移以符号名为准）

### 1.1 Phase 2 终态与 §9.5 六项准入门（本计划的直接任务来源）

- **【已核实】阶段状态**：Phase 2 已于 2026-12-18 获用户批准（`$P2EVD\phase2_review_decision.md`）：批准 Phase 2 成果、继续不提交、授权 Phase 3 计划起草；Phase 2 复审结论为「可以进入用户评审门；**可以开始 Phase 3 计划起草：有条件可以**，条件为 §9.5 六项必须写入 Phase 3 计划」（`phase2_code_review.md` L300-L302）。
- **【已核实】§9.5 六项清单**（`phase2_code_review.md` L289-L296，本计划对应位置）：

| # | 准入门 | 本计划对应 |
| --- | --- | --- |
| 1 | **Q-MAP（P1-2 残余）**：pb_↔旧执行批 dict 确定性映射、生产 ctx 透传 `batch_id`、跨产物 join 测试；此前禁止 0/1 基数字直接 join，过渡期仅 task/plan 级关联（契约见 [search_trace.py L82-L97](file:///C:/deepsearch/worktrees/provider-unification/shared/observability/search_trace.py#L82-L97)） | Step 5 + §3.6 + G3-MAP |
| 2 | **存储演进（P2-3+P1-1 长期语义）**：JSONL append / run（层）分片 / 读-改-写合并 / 轮转上限 / flush 频率与崩溃窗口 / 多进程写语义；注意 Phase 2 已有 seed-merge 整文件 JSON | Step 6 + §2.4 G3-STORE |
| 3 | **追溯覆盖边界（P2-1）**：`search_reserved`/`search_external`、GPTR fallback、`deep_scraper` 第二套 SearchManager 三盲区「补埋点或书面豁免」；细化 `phase` 九调用点（gptr_main/local_batch/plan_gap_supplement/chapter_expand/denoise/final_gap 等，以 `call_sites.md` 实际为准）与 error 分类运营 | Step 7 + §2.7 + 附录 A |
| 4 | **安全增强 R1/R2**：`scrub_secret_text` 加 `re.IGNORECASE` + 变体测试；`infer_layer` 入参剥离 `**` + 冲突用例 | **Step 2（首个 TDD 小修）** |
| 5 | **真实 provider/GPTR 冒烟与花费门仍 BLOCKED**：全程离线；任何真实三层 GPTR 运行必须单独 G3-SPEND 授权（预算上限、最大 run 数、key 来源沿用 Phase1/2 边界；Phase 1 单次 DeepSeek 授权不延伸） | Step 15 + §2.8 G3-SPEND |
| 6 | **既有未决门保持**：Q-ITER 默认值/UI/形参重命名（`gptr_iterations` 仍恒 None 的 Phase2 冻结状态）、Q-SERVICE 服务端 trace（当前批准不做、`gptr_session_id` 恒空）、D5/final_gap/`need_id`（Phase 4）、token/费用与桌面 LLM 台账（Phase 4）、40 页/GUI 页数档对 DecompositionPlan 的消费（GUI 属 Phase 5） | §2.5/§2.6/§2.9 决策登记 + Step 16 |

- **【已核实】R1/R2 现状（修复尚未施工，属 Phase 3）**：R1——[search_trace.py L36-L58](file:///C:/deepsearch/worktrees/provider-unification/shared/observability/search_trace.py#L36-L58) 的两个密钥正则（`sk-[A-Za-z0-9]{20,}`、`Bearer\s+[A-Za-z0-9._-]{20,}`）未带 `re.IGNORECASE`，评审探针实测 `SK-AAAA...`/`Sk-...`/`bearer`/`BEARER` 原样 PLAIN（`phase2_code_review.md` L269）；R2——[model.py `infer_layer` L67-L101](file:///C:/deepsearch/worktrees/provider-unification/shared/planning/model.py#L67-L101) 直接以 `text=title or ""` 起算，未在入口剥离内层 `**`，`【批次3】**微观层**：消费者、产品对标` 会因前缀失配被「对标」误判 cross（评审 L270）；生产 parser 在 [parser.py 约 L119](file:///C:/deepsearch/worktrees/provider-unification/shared/planning/parser.py#L119) 先 `replace("**","")` 再调 `infer_layer`，故真实语料当前结果正确，R2 仅影响未来直接调用方。
- **【已核实】Phase 2 已闭环且不得回退的能力**：`DecompositionPlan/PlanBatch/PlanQuery`（[shared/planning/model.py](file:///C:/deepsearch/worktrees/provider-unification/shared/planning/model.py)，ID 前缀 `plan_/pb_/pq_`）、宽松标题 parser 与 `to_legacy_search_batches`（[parser.py L181-L195](file:///C:/deepsearch/worktrees/provider-unification/shared/planning/parser.py#L181-L195)，当前产出**不含** `batch_id` 键）、`SearchCallTracer`（线程安全内存记录 + `seed_from_dict` 按 call_id 去重合并，[search_trace.py L130-L188](file:///C:/deepsearch/worktrees/provider-unification/shared/observability/search_trace.py#L130-L188)）、engine 旁路 artifact `decomposition_plan.json`（[engine.py L1175-L1211](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L1175-L1211)）与 `search_calls.json` flush/seed（[engine.py L6790](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L6790)、[L7703-L7704](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L7703-L7704)）、`execute_search_batches` 已支持从批 dict 读可选 `batch_id` 并经 ctx 透传（[search.py L1964-L1999](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L1964-L1999)）。

### 1.2 三层编排直接相关的代码锚点（WT 未提交工作区）

| 符号/位置 | 行号 | Phase 3 相关性（已核实事实） |
| --- | --- | --- |
| `FusionResearchBot.depth_search()` | [engine.py L1320](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L1320) 起 | 现有深度搜索主体：**单次** `self.searcher.deep_research(self.plan_text, time_anchored)`（[L1325](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L1325)）；本地批次矩阵在 [L1431](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L1431) `execute_search_batches(self.search_batches, max_iterations=int(self.cfg.get("max_iterations", 2)))`。三层编排默认关闭时这两个调用的次数/参数必须零变化 |
| `GPTRResearcherAdapter.deep_research(plan_text, refined_task)` | [search.py L2178](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L2178)；实际 HTTP 轮询在 `_research_round` [L842](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L842) 起 | 当前一次深度任务对应一次 GPTR 子研究；`_gptr_request_config()` [L820-L840](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L820-L840) 透传 smart/fast/strategic 模型、`llm_api_key/llm_base_url/language/max_search_results/search_provider` 与可选 `search_api_key`；**当前不含 `max_iterations`/批次/子研究 id 字段**（已逐行核实） |
| GPTR worker 任务环境 | [gptr_service/core/worker.py L104-L171](file:///C:/deepsearch/worktrees/provider-unification/gptr_service/core/worker.py#L104-L171)（provider/key/max_results/language 应用）、模型应用 L257-L267；provider→key 映射 `SEARCH_KEY_ENV_BY_PROVIDER` [L23-L31](file:///C:/deepsearch/worktrees/provider-unification/gptr_service/core/worker.py#L23-L31) | worker 按 `task.config` 白名单式取值应用到 `os.environ`/`cfg`；**当前无任务级 `MAX_ITERATIONS` 应用分支**（grep `MAX_ITERATIONS` 在 `gptr_service/` 仅命中 settings 环境白名单线索，【执行期验证】实施时以实际 settings.py 为准）；Phase 1 已改过本文件（属 21 路径之一），Phase 3 条件性加法需 G3-ITER 决策 |
| GPTR 客户端 | [gptr_service/client.py L51-L157](file:///C:/deepsearch/worktrees/provider-unification/gptr_service/client.py#L51-L157) | `submit` 内部从响应取得服务端 task id 但**只 return report 字符串**；三层 run 若要关联 `gptr_session_id`（评审合同项 1），需加法暴露 task id（新方法或结果对象），属 G3-SESSION |
| `execute_search_batches(batches, max_iterations=1)` | [search.py L1955-L2002](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L1955-L2002) | 本地「批次×迭代」语义所在：外层 `for batch_idx,batch`、内层 `for iteration in range(max_iterations)`；iteration>0 走 `_generate_refined_queries`；每轮 `multi_search(..., _trace_ctx={"batch_index","iteration","batch_id","call_site"})`。注意形参默认 1 而 engine 生产传 cfg `max_iterations` 默认 2，Q-ITER 默认值未决 |
| `SearchManager.search_reserved` / `search_external` | [search.py L1695](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L1695) / [L1733](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L1733)；`_trace_search` helper [L1739](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L1739) | 盲区①：两方法当前不经过 `SearchManager.search` 的 7 出口埋点；GPTR 托管回退经 `execute_reserved_search=self.search_reserved`（装配 [L1514](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L1514)，调用 [L927-L949](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L927-L949)）是盲区② |
| 深爬第二套 SearchManager | [deep_scraper.py 约 L335-L365](file:///C:/deepsearch/worktrees/provider-unification/调研工具/deep_scraper.py#L335-L365) | 盲区③：`deep_scraper` 使用 `shared/search/manager.py` 的另一套 SearchManager（Phase1/2 均未合并、未埋点）；本 Phase Non-goal 仍是不合并两套 SearchManager，处置=补轻量回调或书面豁免（G3-COVERAGE） |
| engine 批次现状（旧解析器兜底） | `_parse_search_batches` [engine.py L1186-L1213](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L1186-L1213)；`_limit_search_batches` L1179-L1184 | 生产执行批来自旧解析器/宏中微 3 批兜底，批 dict 仅 `queries/max_results/description`（+Phase2 可选读 `batch_id`）；新 `DecompositionPlan` 尚未接入执行链（Phase2 明确只旁路产出）；Q-MAP 要解决两套批的确定性映射而不切换默认来源 |
| V15「超深度」既有入口（**命名碰撞**） | GUI radio [main.py L265-L266](file:///C:/deepsearch/worktrees/provider-unification/调研工具/main.py#L265-L266)（文案「超深度」value=`deep`）→ [main.py L768](file:///C:/deepsearch/worktrees/provider-unification/调研工具/main.py#L768) `config["v15_mode_forced"]=(mode=="deep")`；engine 消费 [engine.py L7251-L7259](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L7251-L7259)（`_step_v15_deep_mode`，框架涌现失败降级 V14），V15 主流程 `_run_v15_full_pipeline` [L6492](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L6492)、`depth_search` 调用 [L6499](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L6499) | **【已核实】GUI 现有「超深度」三字指 V15 框架模式，不是用户#4 的三层 GPTR 编排**。Phase 3 不得劫持 `deep`/`v15_mode_forced` 语义；新开关用独立键（推荐 `ultra_depth_mode`，取值 off/auto/on），GUI 控件与文案重命名属 Phase 5；CLI `--mode` 当前 choices 仅 `regular/deep`（[cli.py L575](file:///C:/deepsearch/worktrees/provider-unification/cli.py#L575)），`--dry-run` 已存在（[cli.py L581](file:///C:/deepsearch/worktrees/provider-unification/cli.py#L581)） |
| 行业/广度既有碎片 | GUI「行业搜索」radio [main.py L267-L268](file:///C:/deepsearch/worktrees/provider-unification/调研工具/main.py#L267-L268)；行为仅 `search_batches≥3 + auto_supplement=True`（[main.py L677-L682](file:///C:/deepsearch/worktrees/provider-unification/调研工具/main.py#L677-L682)、[L769-L772](file:///C:/deepsearch/worktrees/provider-unification/调研工具/main.py#L769-L772)，注释自称「行业级搜索，不逐企业展开」）；预设映射 industry→regular（`_active_preset_name` [L661-L662 附近](file:///C:/deepsearch/worktrees/provider-unification/调研工具/main.py#L661-L662)）；CLI 无 industry 选项 | 【已核实】GUI「行业搜索」当前**没有**独立引擎模式/模板，仅改批数与补搜开关；与用户#6 描述的「逐企业关键词喂 GPTR」只在 V15 框架与广度启发式中存在（见 §1.4） |
| 页数相关代码口径 | 默认 `max_pages=25`（[config.py L452](file:///C:/deepsearch/worktrees/provider-unification/调研工具/config.py#L452)）；页数分档 PAGE_CONFIG [L365-L379](file:///C:/deepsearch/worktrees/provider-unification/调研工具/config.py#L365-L379)（<10/10-20/20-35/35-50/50-70/>70）；`report_max_words` 在 [report_contract.py L61-L71](file:///C:/deepsearch/worktrees/provider-unification/调研工具/report_contract.py#L61-L71)（hard_cap=24000）；engine 隐式页数按大纲章节 `pages*600` 字（[engine.py L2603-L2626](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L2603-L2626)，cfg 缺失回退 15）；精炼版字数映射约 800 字/页、模式档 regular3/deep5/breadth7（[deliverables.py L1621-L1630](file:///C:/deepsearch/worktrees/provider-unification/调研工具/deliverables.py#L1621-L1630)） | 【已核实】代码中「页」是**写作预算/分档概念**，不是可从产物读取的渲染页数；且存在 25（config 默认）与 15（engine 回退）两个默认值，门控实现必须显式处理取值来源与缺失 |
| 产物存储 | `TaskStateStore.save_artifact/load_artifact`（[task_state.py L359-L377 附近](file:///C:/deepsearch/worktrees/provider-unification/调研工具/task_state.py#L359-L377)，固定 `任务状态/<task_id>/artifacts/<name>.json`、锁+原子写+目录穿越防护） | Phase 3 新 artifact 优先复用；layer 分片若用子目录需执行期确认 `_artifact_path` 是否允许子路径（【执行期验证】，不允许则分片用 `layer_runs__<substudy_id>.json` 平铺命名） |

### 1.3 「40 页」可用度量核查（不得臆造口径；编制者只读脚本实测）

**扫描范围**：`C:\deepsearch\baseline_runs`、`C:\deepsearch\experiment_runs`、`C:\deepsearch\AI-DesktopResearch\output`（os.walk 跳过 .git/node_modules/__pycache__；只读 JSON/MD/DOCX zip 元数据；未读任何禁读配置）。

1. **配置目标页数（门控时点唯一确定性度量，推荐主口径）**：10 个含 `report.md` 的真实任务目录，其 `task.json -> config.max_pages` **全部为 25**，同时 `search_batches=3、max_iterations=2、search_depth='b'`（实测样本：`baseline_runs\nogptr_20261216\...cli_20261216_212334_048ae1df78`、`gui_25p_20261216\...research_20261216_143320_612684`、`gptr_noembed_20261216\...cli_20261216_190743_7bb24cb646` 等）。Phase 0 固定评测题 `fixed_task.json` 的深度组目标为 40 页（【已核实】`evaluation_contract.md` 评测集 EVAL-05/10/17/19 为 deep/40 页档），故「40」在评测体系中是**目标页数档位**，与用户#5「40 页以上才启动」的入口语义一致。
2. **真实产物不存在可信的「实际页数」字段（关键反证）**：
   - `materials.json` 为 list（实测 n=67/42/24 三份），并集键为 `claim_nature/confidence/content/data_density/data_type/fact_card/facts/grade/llm_score/material_id/published_date/query/raw_html/relevance_score/reliability/score/score_reason/searched_at/snippet/source/source_group/source_type/tier/title/url`——**无任何 page/page_count/pages 键**；content 长度 113-8000 字符（三份总和 117551/89131/61321）。来源计数样本：nogptr 全 `deepseek=67`；gui_25p `gptr=5+deepseek=37`；gptr_noembed `gptr=4+deepseek=20`。
   - 11 个真实 `.docx` 的 `docProps/app.xml` 元数据**全部 `Pages=1、Words=0、Characters=0`**（python-docx 生成时不计算渲染页，Word 打开后才会回填；服务端/离线无法获得）。
   - `task.json`/`pipeline.json` 无实际页数字段；`deliverables` 仅存质量门禁结果（如「不通过（103 无来源, 26 数值未命中…）」）。
3. **报告正文字数代理度量（噪声大，推荐仅作事后估计/证据，不作入口硬门）**：10 份 `report.md` 实测字符/CJK 字数与「CJK/配置页」比值：

| 任务副本（末段目录） | report.md 字符 | 其中 CJK | CJK/25 目标页 |
| --- | --- | --- | --- |
| gptr_noembed `cli_...190743_7bb24cb646` | 23502 | 13061 | 522 |
| gui_25p `research_...143320_612684` | 17797 | 8687 | 347 |
| gui_25p_v123_writing_rerun 同任务 | 17625 | 8356 | 334 |
| nogptr `cli_...212334_048ae1df78` | 24267 | 11908 | 476 |
| writing_observability 同任务 replay | 24744 | 11199 | 448 |
| editor_length_29e5c76_replay | 45004 | 24662 | 986 |
| quality_52d3529_replay | 38100 | 19875 | 795 |
| quality_fixes_e2e_20261217 | 40862 | 21075 | 843 |
| reasoning_none_e2e_20261217 | 46908 | 25548 | 1022 |
| stability_221a49c_replay | 44151 | 23364 | 935 |

   同一「25 页」目标下成稿 CJK 密度 334-1022 字/页、跨 replay 差异巨大（编辑/长度策略改变），证明**不能**用成稿字数反推入口页门；代码内字数/页口径本身也不统一（大纲 600 字/页 [engine.py L2612/L2623](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L2612)、精炼版 800 字/页 [deliverables.py L1627-L1630](file:///C:/deepsearch/worktrees/provider-unification/调研工具/deliverables.py#L1627-L1630)、骨架 350 字/页注释同处）。
4. **GPTR 原始报告长度（三层 run 的层产出代理，可供事后对账）**：`后台调试\L1_raw_report.md` 实测 4 份：50061、49020、39114、0 字节（`baseline_runs\gptr_noembed_20261216\` 等）；可作为 LayerRun 产出体量的离线字段来源（复制/读取，不触发请求）。
5. **门控推荐结论（提交 G3-40P 拍板）**：主门控用**入口配置目标页数 `max_pages`（int，阈值 ≥40）**——确定性、离线可测、与评测合同 40 页档和用户语义一致；`estimate_pages_from_report_text()`（复用 `report_contract.count_words`/`report_max_words` 口径，按可配置 `chars_per_page` 默认 600 换算）与 `source_count` 只写入 `ultra_depth_plan.json` 作证据/事后估计，**不**作为入口触发条件；`max_pages` 缺失/脏值时 `auto` 模式安全默认**不自动开启**（显式 `on` 仍可覆盖）。若用户坚持以「实际成稿 40 页」为门，则该门只能放在报告/交付后（无法在启动前判断），与「启动超深度」语义矛盾，需在 G3-40P 书面确认替代口径。

### 1.4 模式评估证据（用户#6：两个模式 vs 统一检索策略）

- **【已核实】现状不是「两个完整模式」，而是一个未分化引擎 + 三处行业/广度碎片**：
  1. GUI 三选一 radio（常规/超深度/行业搜索）中，「行业搜索」无独立引擎分支，只做 `search_batches≥3 + auto_supplement`（main.py L677-L682、L769-L772），预设仍落到 regular（`_active_preset_name`）；CLI 只有 regular/deep（cli.py L575）。
  2. 逐企业关键词搜索真实存在于 **V15 框架路径**：`_build_search_batches_from_framework`（[engine.py L6571-L6597](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L6571-L6597)）把 `fw.entities` 按 ≤8 家一批、≤30 家每组 7 家、更多每组 5 家，生成 `"<企业名> <行业名>"`（大组加「商业模式」）查询批——这正是用户#6 所述「逐企业关键词喂 GPTR/搜索」的广度别名形态，但它挂在 V15「超深度」框架涌现体系内（`load_framework_from_text`，L7256），不是 GUI 行业 radio 的直接实现。
  3. 广度矩阵模板：计划书阶段当 `batches_hint>=4` 时注入「实体×维度交叉矩阵」强制模板（[engine.py L1074-L1092 附近](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L1074-L1092)），并可用 `_prefetch_entity_list`（[L995-L1039](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L995-L1039)）先搜企业/竞品清单注入 planner；另有用户自带企业清单检测分支（L1092-L1114）。
  4. 精炼交付存在 `mode="breadth"` 档（3/5/7 页映射，deliverables.py L1621-L1630），但仅是精炼版字数策略；【执行期验证】`compile_brief` 生产调用点（grep 见 main.py L882 附近）实际传入的 mode 取值需执行 agent 核实，不得在本计划断言其已接入 breadth。
- **【已核实】上游已拍板方向**：AGENTS.md L122-L141 记录 **Q1（2026-12-18 用户拍板）= 统一查询分解引擎 + 模式内模板**：GUI 保留「企业广度 / 行业全景 / 混合」等模式选择，底层共用 `DecompositionPlan`，差异在模板与编排策略；Q2 推荐编排层拆多个子 ResearchRequest 调现有 GPTR HTTP 服务（不改 vendored 优先、worker 全局锁串行、需并发/预算/取消设计）；Q3 推荐 40 页软门 `deep_min_pages=40`（选 deep 但页数<40 时提示+确认，不硬阻断）。
- **推荐（G3-MODE 请用户在计划门确认）**：**方案②统一 `DecompositionPlan` + 模板/编排策略**，但 Phase 3 只交付引擎/配置/CLI/artifact 边界：①新增 `shared/orchestration/` 统一编排器，把「行业全景三层（PANO：宏观/中观/微观 LayerRun）」「企业广度逐企（ENT：entity 分组 LayerRun，编译器复用 V15 `_build_search_batches_from_framework` 的分组规则但不依赖 V15 框架对象）」「混合（HYBRID）」实现为 plan template 字段与编译策略；②**不**新建两套并行搜索引擎、**不**合并两套 SearchManager、**不**做 GUI；③GUI 三 radio 与新模板的映射、40 页档位控件、行业模式文案统一留 Phase 5（Step 16 交接）。若 G3-MODE 选方案①（两个独立模式），需用户书面说明与 Q1 拍板的关系，本计划 Step 4/8 的模板编译设计需先修订再执行。

### 1.5 双迭代语义与 GPTR 透传现状（用户#3、Q-ITER）

- **【已核实】两个「迭代」是不同坐标系，Phase 2 已冻结命名**：`gptr_iterations`（DecompositionPlan 字段，对应 GPTR 服务端研究迭代/`MAX_ITERATIONS` 语义；Phase 2 解析器恒置 `None` 并注释「服务侧迭代，桌面不控制」，见 Phase2 计划 D-NAMING=N1 与 `model.py` 字段）与 `local_query_rounds`（对应 `execute_search_batches(max_iterations=...)` 的本地查询扩展轮次，真实样本 `384a4bab` 计划书含「迭代说明：每批进行2轮」，解析为 2）。
- **【已核实】生产当前实际传参**：engine L1431 所有执行批共用 `int(self.cfg.get("max_iterations", 2))` 作为本地轮次；该 cfg 键同时被 GUI/CLI 策略使用（research_config.example.json L22 `"max_iterations": 2`），与 GPTR 服务端 `MAX_ITERATIONS`（环境/服务配置，vendored GPTR 内部使用）**不是同一变量、当前互不透传**；`_gptr_request_config`（search.py L822-L831）无迭代字段、worker 无任务级迭代应用分支。
- **推荐目标语义（写入 §3.4 schema，G3-ITER 拍板是否本期接线服务端）**：每个 `LayerRunPlan` 显式携带 `gptr_iterations`（可空 int）与 `local_query_rounds`（int）；默认三层**完整复制同一份矩阵参数**（用户#4：三套 2×3），schema 另允许 `layer_overrides` 但默认不使用、GUI 不暴露；离线编排器与 fake adapter 先断言参数矩阵；真实服务端迭代透传（adapter config 加键 + worker 加法应用 + 离线 worker 测试）作为 G3-ITER 的可选项，若不批准则 `gptr_iterations` 仅落计划/证据字段，真实 GPTR 迭代仍由服务端环境决定（必须在 verification 与 spend 授权书中如实写明该缺口）。

### 1.6 计划镜像与验证命令事实

- **【已核实】Phase 2 计划结构**：frontmatter（intent/success_criteria/risk_level/auto_approve/branch/stacked_worktree/evidence_dir）→ §0 执行约定 → §1 事实基线（含代码锚点表/语料证据）→ §2 决策方案（A/B/C 对比 + G0 清单）→ §3 总体设计 → §4 白名单 → §5 编号 Step（`- [ ] **Step N: 标题**` + action/loop/max_iterations/verify 可复制 PS/Python）→ §6 自检。Phase 1 计划为 Step 1-11 同构。本计划镜像该结构。
- **【已核实】全量回归命令（PS5.1，cwd=`$WT`，禁 `&&`）**：`$env:PYTHONIOENCODING='utf-8'; python -m pytest tests 调研工具 -q`；JUnit 用 `--junitxml=C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218\junit\phase3_full.xml`（目录由执行 agent 创建）。Phase 2 复审独立复跑命令另加 `$env:PYTHONDONTWRITEBYTECODE='1'; -p no:cacheprovider` 与 `$env:TEMP` JUnit（review L255），Phase 3 Step 12/14 沿用。
- **【已核实】Phase 2 卫生脚本可复跑**：`python C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\scripts\phase2_hygiene_check.py` → 退出码 0、末行 `PHASE2_HYGIENE_OK`、`whitelist_total=21 (phase1_nine=9 + phase2_only=12)`、head `14675748...`（编制者本会话复跑）。锁定快照在 `$P2EVD\phase2_locked_snapshot\`（`files\` 逐文件副本、`whitelist.txt`、`phase2_full.patch`）。

---

## 2. 用户决策门（G3；未书面拍板前，执行 agent 只能做 Step 0-2 与各 Step 的离线 RED/纯函数部分，涉及分叉实现按「未确认时默认」列执行并在证据中标注）

> 所有决策写入 `$EVD\phase3_g0_decision.md`（执行 agent 在 Step 0 创建模板，Step 16 由用户签字）。每项给出：选项、证据、推荐、**未确认时的保守默认**（默认必须满足「行为零变化 + 不花钱 + 可回滚」）。

### 2.1 G3-MODE：行业模式评估结论与 Phase 3 模板范围（对应任务 D、§9.5-6 模式门）

- **选项 M1（方案①：两个独立模式）**：新建「企业广度逐企搜索」与「行业全景三层研究」两套并行编排/入口。代价：与 AGENTS.md L122-L141 已拍板 Q1「统一查询分解引擎 + 模式内模板」相悖；与现有 V15 实体分组、广度启发式、DecompositionPlan 三套概念进一步重复；评审已明确不建议继续堆 `search.py/engine.py`。
- **选项 M2（方案②：统一 DecompositionPlan + 模板/编排策略，推荐）**：一套 `shared/orchestration` 编排器，plan template ∈ `pano_three_layer`（行业全景：宏/中/微 3 个 LayerRun）、`ent_breadth`（企业广度：按企业分组生成 entity LayerRun，复用 engine L6571-L6597 分组规则为纯函数编译器）、`hybrid`（混合：先全景三层再按实体组补跑）。差异只在「模板编译出的 LayerRun 列表与每层 query/批次」，执行、追溯、存储、门控、熔断共用同一内核。GUI/CLI 暴露边界：本期仅 `config.ultra_depth_mode` + CLI `--ultra-depth {off,auto,on}` 与可选 `--ultra-template {pano,ent,hybrid}`（默认 pano）；**不做** main.py 控件（Phase 5）。
- **证据**：§1.4 全部锚点；AGENTS.md Q1 已拍板；设计文档第 9 节 D1-D3（统一 schema、三层=编排层多子研究、不改 vendored 优先）；Phase 0 九调用点证明引擎内搜索入口已高度碎片化，再开两套模式会放大追溯盲区。
- **推荐**：**M2**，且 Phase 3 只完整实现 `pano_three_layer`（用户#4 直接要求）+ `ent_breadth` 的**离线编译器与 fake 编排测试**（不接真实逐企 GPTR 花费）；`hybrid` 仅留枚举与 `NotImplementedError` 之外的显式「模板未启用」结果（推荐直接在 planner 支持编译，但 runner 真实执行仍受 G3-SPEND 与 flag 双重门控——执行期若工作量超预期，可在 Step 16 评审门申请把 ent/hybrid 编译器标记为实验）。
- **未确认时默认**：按 M2 执行 pano 主链；不新增任何 GUI；`ent/hybrid` 不接生产 engine 分支。

### 2.2 G3-MAP：三层 run 与批次/迭代矩阵的映射（Q-MAP + 用户#3/#4，对应 §9.5-1）

- **语义冻结（推荐，写入计划 schema 与术语表）**：
  - `plan_id`（`plan_`）= 一份 DecompositionPlan；`ultra_plan_id`（`ud_`）= 其三层编排计划，**1:1 关联** `plan_id`；`substudy_id`（`ss_`）= 一个 LayerRun（宏观/中观/微观/实体组/cross 汇总）；`batch_id`（`pb_`）沿用 DecompositionPlan 批次；`call_id`（`sc_`）沿用 search_call.v1。
  - 用户#4 矩阵：默认 `layers=[macro, meso, micro]`，每层 `MatrixSpec` **完整复制同一份** `batches`（B 个）、`local_query_rounds`（R）、`gptr_iterations`（G，可空）；即 3×(B×R) 个本地批次轮次上下文 + 3 个 GPTR 层 run（路线 A）。示例 B=2、R=3、G=3 → 三套「2 批×3 迭代」，总本地轮次 18、GPTR run 数 3（路线 A）。
- **GPTR 粒度三路线（设计文档 Q-MAP 同构，需用户确认探针路线）**：
  - **路线 A（推荐默认）layer=子研究**：每层 1 个 GPTR run，层 query 由该层 batches 的 queries 确定性合成（`build_layer_brief(layer, batches)`，纯函数、可快照）；该层本地批次矩阵照旧执行并打本层 `substudy_id`。真实 GPTR run 数=N 层（默认 3），花费可控。
  - **路线 B batch=子研究**：每个 (层,批) 1 个 GPTR run（默认 3B=6 个；ent 模板下可能数十个），批次与 GPTR 一一对应，最贴合用户#3「批次分解给 GPTR」的强解释，但花费/时长/worker 全局锁（worker.py 串行环境应用）压力最大，仅在 G3-SPEND 授权矩阵内做小规模对照探针。
  - **路线 C（兼容基线）**：不新增 GPTR run，仅在现有单次 GPTR + 本地批次上补 layer/substudy 标签与追溯；作为 flag 关闭时的现状与测试对照。
  - 推荐：离线 orchestrator 的 `gptr_granularity` 同时支持 `layer`/`batch` 编译目标（同一矩阵模型展开），生产接线默认 `layer`；`batch` 仅 fake 测试 + G3-SPEND 后授权探针；`none` 对应路线 C（不调 GPTR 子研究，仅本地矩阵）。
- **Q-MAP 确定性映射（pb_ ↔ 旧执行批 dict）**：在新模块 `shared/planning/qmap.py`（纯函数、无 IO）实现，规则按优先级：
  1. `plan_sourced`：若执行链使用 `plan.to_legacy_search_batches(with_batch_id=True)`（Step 5 给该函数做**加法**扩展：新参数 `with_batch_id: bool=False` 默认 False 保持 Phase2 快照不变；True 时每个 dict 增 `batch_id=pb_` 与 `layer`），则 pb_ 与执行批 1:1，映射来源记 `plan_sourced`。
  2. `query_exact`：旧 `self.search_batches` 与 `plan.batches` 做**归一化 query 集合**匹配（normalize=去空白/标点/大小写/排序；集合相等且唯一才匹配），记录匹配方式与分数。
  3. `layer_ordinal`：query 不精确时，按 layer 桶（`infer_layer(description)`）+ 层内顺序做保序对齐（要求桶内数量相等）；仍无法唯一确定则 `mapping_status="ambiguous"`，**禁止**用 0/1 基 index 直接 join（Phase2 评审硬约束）。
  4. 映射结果对象 `BatchMapping(legacy_index, batch_id, layer, match_basis, confidence, ambiguous_reason)` 列表随 `ultra_depth_plan.json` 与 `search_calls.json` 信封 `batch_mapping` 字段落盘（加法字段）。
  - engine 生产 ctx 透传：在 `depth_search` 调 `execute_search_batches` 前构造「带身份的执行批视图」（不改 queries/顺序/数量；仅注入 `batch_id/layer/substudy_id` 到批 dict 的加法键，`execute_search_batches` 已会读 `batch_id`），并在每次调用的 `_trace_ctx`/tracer record 中带 `substudy_id`（Step 5/8 落地；若 tracer record 尚无 substudy_id 字段，按 search_call.v1 契约做加法可选字段，同步 contract 测试与 scrub）。
  - **跨产物 join 测试（硬门）**：用 `$P2EVD\sample_output\任务状态\demo-task\artifacts\decomposition_plan.json`（真实 plan_id `plan_58ad7f490d1c`、4 批 pb_0001-pb_0004、substudy_ids `['ss_main_01']`、gptr_iterations=null、local_query_rounds=2）+ 该目录 `search_calls.json` 夹具，断言：每条带 batch_id 的 record 都能 join 到 plan.batches 且 `batch.layer` 与 record 一致；ambiguous 映射的 record 不得伪造 pb_ 外键（batch_id 允许空串，符合契约 L82-L97）；构造 0 基/1 基错位夹具证明映射器不依赖裸 index。

### 2.3 G3-40P：40 页门控口径与软/硬性质（对应任务 C、AGENTS Q3）

- **推荐 G3-40P 决定**：
  1. 主口径=`cfg["max_pages"]`（int；来源优先级：显式 CLI `--pages` > task.json/config 快照 > config.py 默认 25；注意 engine 隐式大纲回退 15 仅用于写作字数，不用于门控）。阈值 `ultra_min_pages=40`（可配置，纯函数参数，不写死在逻辑里）。
  2. 三态开关 `ultra_depth_mode`：`off`（**默认**：行为零变化，编排器完全不介入）/`auto`（仅当 `evaluate_ultra_gate` 返回 `eligible_confirm` 时启用编排；<40 或页数未知时回退旧深度路径并在日志/artifact 记录原因）/`on`（显式强制，忽略阈值，但 gate 结果仍记录 `forced_below_threshold`/`forced_unknown_pages` 警告；真实 GPTR 花费仍受 G3-SPEND 门）。
  3. **软门而非硬阻断**（延续 AGENTS Q3 与设计 D4 推荐）：`auto` 未达阈值不报错、不阻断旧深度搜索，只在 `ultra_depth_plan.json` 写 `gate_decision` 与（CLI 模式）打印一行提示；GUI 弹窗确认属 Phase 5。
  4. 门控位置（双点）：①engine run 入口 cfg 解析后、`_step_v15_deep_mode`/plan 生成前（决定是否构造 orchestrator）；②DecompositionPlan 生成后（用 plan 摘要/预计层 run 数与预算做二次确认记录，但不改变①的纯页数判定）。
  5. 事后估计字段（非门控）：`estimated_report_pages`（`count_words(report_md)/chars_per_page`，chars_per_page 默认 600，可配）、`source_count`、`gptr_raw_report_bytes`，写入 LayerRun 证据；明确标注 `estimate_only=true`，禁止在文档/UI 宣称为实际页数。
- **待用户拍板的备选**：若用户要求门控基于「真实材料/报告体量」而非目标页数，可选 `materials_chars/600` 或 `sources_count` 复合代理（起草会话实测材料 content 总和与页数无稳定线性关系，**不推荐**作为唯一硬门）；以及是否把 `auto` 设为出厂默认（推荐 Phase 3 仍默认 `off`，待 Phase 5 GUI 门与 G3-SPEND 探针验收后再议）。
- **未确认时默认**：推荐项全部生效（off 默认 + 目标页数口径 + 软门 + 缺失安全 off）。

### 2.4 G3-STORE：追溯/编排存储演进（§9.5-2，2-3 方案对比）

Phase 2 现状：`search_calls.json` 单文件整信封（tracer 内存 list + `seed_from_dict` 合并去重 + 任务结束 `_flush_search_tracer` 读-改-写；engine L6790/L7703）；`decomposition_plan.json` 整文件；`TaskStateStore.save_artifact` 原子写但不支持子路径（待执行期验证）。三层编排后 record 量级与崩溃窗口放大（3+ 层 × 批次 × 轮次 × 多出口），评审要求对比：

| 方案 | 形态 | 优点 | 代价/风险 | 推荐度 |
| --- | --- | --- | --- | --- |
| **S1 纯 JSONL append** | `artifacts/search_events.jsonl` 每 call 一行（call_id 幂等），结束合并出 `search_calls.json` | 追加写 O(1)、崩溃窗口≤缓冲行、天然多进程 append（Windows 下需单写者/短锁）、易轮转 | 消费者需读 JSONL；坏行需隔离计数；需合并器 | 中（作为底层事件日志推荐） |
| **S2 维持单 JSON 读-改-写 + 增量 flush + 上限** | 沿用现信封，dirty 阈值/定时 flush，加最大 record 上限与裁剪 | 改动最小、消费者不变 | O(n²) 序列化、崩溃仍可能丢整窗、三层放大后写延迟、多进程互相覆盖风险未解 | 低（仅作兼容导出） |
| **S3 层分片文档 + JSONL 事件 + 合并视图（推荐混合）** | `artifacts/ultra_depth_plan.json`（计划+层状态索引+gate+batch_mapping）；`artifacts/layer_runs/lr_<substudy_id>.json`（每层状态/参数/统计/产出引用，原子写）；`artifacts/layer_runs/lr_<substudy_id>.events.jsonl`（该层 call 事件 append）；任务收尾合并生成**兼容的** `search_calls.json`（含全部层，按 ts 排序、call_id 去重、seed-merge 旧文件） | 与 LayerRun 模型对齐、resume/失败隔离自然、分片控制单文件体积、JSONL 解决写放大、旧消费者契约不变 | 文件数增多；需实现合并器/轮转/损坏行处理；`TaskStateStore` 子路径支持需验证（不支持则平铺 `layer_runs__lr_xxx.json`） | **高（推荐）** |

- **S3 必须明确的参数（给默认值，执行期可在配置覆盖并在 verification 实测）**：flush 策略=record 入内存后每 **25 条**或距上次 flush **2.0s** 或层/Step 边界 flush（先到先 flush）；JSONL 单分片上限 **5 MB 或 5000 行**（先到轮转 `*.part1.jsonl`，保留最近 **5** 个轮转片段，超出按最旧删除并在合并清单登记）；崩溃窗口=最多丢失最后一个 flush 间隔（≤25 行/≤2s）的内存事件，层状态以原子写为准；多进程语义=**单任务单写者原则**（桌面 engine 是唯一写者；GPTR worker 不写桌面 artifact，维持 D-SERVER-TRACE=不做），若未来多进程写同一任务必须经 `TaskStateStore` 锁 + JSONL 以 `call_id` 幂等合并，禁止裸 O_APPEND 跨平台假设；resume=启动时 seed 合并已有 JSON/JSONL（复用并扩展 `seed_from_dict`，新增 `seed_from_jsonl`），按 call_id/substudy 去重，已 `completed` 的 LayerRun 默认跳过（除非 `resume_strategy="rerun_failed"`）。
- **G3-STORE 待用户拍板**：S3（推荐）/ S1 精简（不要层分片文档）/ S2 最小改动。**未确认时默认按 S3 实现离线部分**（因评审已把存储演进列为准入且 Phase 2 seed-merge 必须保留；S3 对旧产物纯加法），但**不**改变 Phase 2 两个 artifact 的既有 schema 与测试快照（新字段均可选）。

### 2.5 G3-SESSION / Q-SERVICE：gptr_session_id 与服务端 trace（§9.5-6）

- 现状：D-SERVER-TRACE=不做（不向 GPTR HTTP config/worker/vendored retriever 透传桌面 `search_call_id`；`SearchCallRecord.gptr_session_id` 默认空串）；client.submit 内部持有服务端 task id 但仅返回报告。
- **推荐 G3-SESSION**：Phase 3 只做**客户端只读关联**（不违反 Q-SERVICE）：①给 `GptResearcherServiceClient` 增加返回 `(report, meta)` 或新增 `submit_with_meta()`（旧 `submit` 签名保留），从提交/轮询响应提取服务端 `task_id`/session 标识；②写入 `LayerRunPlan.gptr_task_id` 与该层 GPTR 主调用 record 的 `gptr_session_id`（字段已存在，语义在 Phase 3 文档细化为「GPTR 服务端任务 id（客户端关联）」，**不是**桌面 call_id 透传）；③不修改 GPTR 服务端 trace 协议、不改 vendored 内部。
- Q-SERVICE（向服务端透传 call_id/子研究关联的服务端埋点）继续**缓办**，如用户要求重启需单独立项（涉及 worker/routes/vendored）。**未确认时默认**：实现①②的离线 fake/契约测试；真实 id 提取的响应字段名【执行期验证】（以 client.py 实际响应模型为准，禁止编造字段）。

### 2.6 G3-ITER：服务端迭代透传与 Q-ITER 未决项（§9.5-6）

- **推荐**：本期做**加法透传**（若用户批准）：`_gptr_request_config()` 在 `plan.gptr_iterations`/LayerRun 覆盖值非空时增 `"max_iterations": int`（None 时不下发该键，保持 Phase1/2 请求快照不变）；worker `_task_environment`/config 应用处增加白名单分支把 `task.config["max_iterations"]` 应用到 `researcher.cfg.max_iterations`（优先于环境变量，任务结束恢复），配套离线 worker 测试（fake researcher 捕获 cfg，不联网）。
- Q-ITER 的其余三项（`max_iterations` 默认值 1 vs 2 vs 3 统一、GUI 迭代表述/控件、`execute_search_batches(max_iterations=...)` 形参重命名为 `local_query_rounds`）**不在 Phase 3 强行做**（评审明确保持未决）：新代码在新模块使用 `local_query_rounds/gptr_iterations` 命名；对旧形参只在 docstring 标注双语义并保留原名（可加 `local_query_rounds=None` 关键字别名，若加必须保证位置参数兼容与全量测试），默认值统一留用户门。
- **未确认时默认**：只做 schema/矩阵/fake 层的双迭代建模与断言；**不**改 worker、**不**改 `_gptr_request_config` 真实下发键（可先写好被 flag 关闭的纯函数 `build_gptr_config_overrides(layer_run)` 与单测），真实透传随 G3-SPEND 探针一并授权验证。

### 2.7 G3-COVERAGE：三条追溯盲区处置（§9.5-3，补埋点 vs 书面豁免）

对每条盲区给两选项，**推荐默认组合**（离线可测、不合并 SearchManager）：

1. `search_reserved`/`search_external`：**推荐补埋点**（低成本、同文件）。给两方法加可选 `tracer=None, _trace_ctx=None`（或经 `self._trace_search` 包装），在 sanitize 后、各返回/异常出口记录 `call_site="search_reserved"`/`"search_external"`、phase 由 ctx 传入（默认 `reserved`/`external`，纳入 phase 受控词表扩展——需同步 contract 测试允许的 phase 集合，或复用现有最接近枚举并在 verification 记录决策）；预留令牌语义（不退款/不重试/不打印）不变。
2. GPTR fallback（`execute_reserved_search` 经 `search_reserved`，search.py L927-L949/L1514）：**推荐补 ctx 透传**：fallback 调用点构造 `_trace_ctx={"call_site":"gptr_fallback","phase":"gptr_fallback","substudy_id":...,"batch_id":...}`（phase 词表加法，contract 测试同步），使 fallback 内 `search_reserved` record 能 join 到层/批；GPTR 主 run 本身（HTTP）由 orchestrator 在调用前后显式 record 一条 `call_site="gptr_main"`（含 requested/effective provider、latency、outcome、gptr_session_id 若有），补上 Phase0 合同项 1 的桌面侧事件（服务端内部检索仍不穿透）。
3. `deep_scraper` 第二套 SearchManager：**推荐书面豁免 + 可选回调接口**（不合并两套管理器，符合 Non-goal）：①在 `$EVD\reports\phase3_verification.md` 与本计划附录 A 形成《追溯覆盖矩阵》，逐调用点标注 covered/exempt 与理由（深爬为本地 HTML 抽取增强、其搜索调用属 shared/search 独立管线，Phase 3 不改变其行为）；②加法提供 `trace_sink: Callable[[dict],None] | None = None` 注入点（默认 None，零行为变化），若 Step 7 工作量允许则在 deep_scraper 调用 shared SearchManager 处把最小事件（query/url/时间/结果数/错误类型）桥接到 `SearchCallTracer.record`（call_site=`deep_scraper_external`），并用离线测试覆盖；若不做桥接，必须由独立评审在 Step 14 书面确认豁免（对应 §9.5「补埋点或书面豁免」二选一硬要求）。

### 2.8 G3-SPEND：真实 GPTR/Provider 冒烟与花费门（§9.5-5，默认 BLOCKED）

- 实施全程（Step 0-14）**离线**：fake adapter、fake client、fake task store、合成 key；不发真实搜索/GPTR 请求。
- Step 15 为**独立人工门**：仅当用户在 `$EVD\phase3_g0_decision.md` 与 `$EVD\spend\authorization.md` 书面授权后执行。授权书必须含：①最大 GPTR run 数（推荐探针矩阵：路线 A 三层 × 1 任务 = **3** 个 run；如加路线 B 对照，总 run ≤ **9**，超出需重新授权）；②预算上限（人民币/美元双币种填写实际数额，**计划不臆造单价**；桌面 `gptr_cost_per_session` 默认 0.8 美元/会话仅为成本估算字段 [engine.py L1343 附近](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L1343)，非账单；Phase0 记载 DeepSeek 搜索约 5 元/千次仅作历史参考）；③key 来源：沿用 Phase 1 桌面归一/worker 直连边界与 Phase 2「不读 research_config.json」状态；**Phase 1 那次进程内读取 key 的授权明确不延伸**到 Phase 3；如需进程内读取 `research_config.json` 或由用户在环境/UI 提供 key，必须在授权书中逐次写明；④允许的 provider 与任务样本（推荐仅用 fixed_task 无糖茶题或用户书面指定的 ≤1 个任务）；⑤取消/熔断条件（超 run 数、超预算、连续 2 个层失败即停）；⑥证据要求（请求配置脱敏快照、task id、耗时、token/费用若服务端返回、报告产物）。
- 未获授权：Step 15 标记 `BLOCKED_BY_G3_SPEND` 并在最终评审门说明「真实三层链路未验证」，**不**影响离线成果交付，但 Phase 3 不得宣称真实端到端可用。

### 2.9 其他保持中的未决门（登记，不在 Phase 3 擅自关闭）

- **D5/final_gap/need_id（Phase 4）**：GapLedger、自动补搜策略、final_gap 循环、`need_id` 全链外键仅在新 schema 预留可选字段，不实现策略（Phase0 决策 D5=advise-only，不补跑历史任务）。
- **token/费用台账、桌面 LLM 调用台账（Phase 4）**：Phase 3 LayerRun 仅记录 adapter 可直接得到的 usage/费用估算原始字段（若响应含），不建台账系统。
- **40 页 GUI 档位、行业模板控件、超深度文案正名（Phase 5）**：main.py 不改；CLI/配置接口先行。
- **Q-SERVICE**：见 §2.5，维持不做直到单独立项。
- **G3 决策总表**（Step 16 自检逐项核对签字状态）：`G3-MODE`（推荐 M2）、`G3-MAP`（推荐 A 为默认+B 可编译对照）、`G3-40P`（推荐目标页数/软门/off 默认）、`G3-STORE`（推荐 S3）、`G3-SESSION`（推荐客户端关联）、`G3-ITER`（推荐加法透传、默认不下发）、`G3-COVERAGE`（推荐补两盲区+深爬豁免/回调）、`G3-SPEND`（默认 BLOCKED）、`G3-REVIEW`（Step 14 独立评审与修复复审）、`G3-COMMIT`（最终提交门；本 Phase 默认继续不 commit，提交需用户明确指令并另走提交规范）。

---

## 3. 总体设计（离线可测；新模块承载，engine/search 仅薄接线）

### 3.1 范围与 Non-goals

**In scope**：`shared/orchestration/` 新包（gate/model/planner/qmap 归属见下/runner/store 接口）；`shared/planning/qmap.py`；`shared/observability/search_trace.py` 的 R1 修复与可选字段/phase 词表加法；`shared/planning/model.py` 的 R2 修复；`search.py` 盲区补埋点与可选配置 override 纯函数；`engine.py` 薄接线（flag 门控入口、身份化批视图、orchestrator 装配、artifact 落盘）；`cli.py` 加法参数；`task_state.py` 仅在验证需要时做子路径/分片的加法支持（若已有则不改）；`deep_scraper.py` 仅在 G3-COVERAGE 选择回调时做加法注入；新增离线测试文件；`$EVD` 证据与卫生脚本/快照/评审。

**Non-goals（明确不做）**：
1. 不做 Phase 4 的 GapLedger/自动补搜/D5 策略/final_gap 落地/`need_id` 语义实现/费用与 token 台账（仅预留可选字段）。
2. 不做 Phase 5 GUI（不改 `main.py` 控件/布局/文案；现有「超深度」radio=deep/V15 语义保持不变）。
3. 不合并两套 SearchManager（`调研工具/search.py` 与 `shared/search/manager.py`），除非用户在 G3-MODE/G3-COVERAGE 明确要求且计划修订单列；本期深爬仅豁免或加回调。
4. 不改 `third_party/gpt_researcher`（vendored）；若真实探针证明必须改，列为单独决策 `G3-VENDOR` 并新增/更新 `vendor_manifest`（Phase 1 已有 vendor 清单机制）与许可证说明，不在本计划默认范围。
5. 不做真实花费冒烟（Step 15 门控除外）、不联网、不 commit。
6. 不重命名既有 `execute_search_batches(max_iterations=...)` 位置参数、不统一 Q-ITER 默认值（仅新模块新命名 + 可选关键字别名）。
7. 不改变 Phase 2 `decomposition_plan.json`/`search_calls.json` 的既有必填 schema 与已锁定测试快照（所有新字段可选、新参数默认关闭）。

### 3.2 模块布局（推荐；执行期如与现有包约定冲突，在 verification 记录等价调整）

```text
shared/
  orchestration/                 # 【新增包】三层超深度编排（纯逻辑 + 协议注入，不 import 桌面 engine/search 具体类）
    __init__.py                  # 导出公共 API 与 SCHEMA_VERSION="ultra_depth_plan.v1"
    gate.py                      # evaluate_ultra_gate / estimate_pages_from_report_text / GateDecision
    model.py                     # UltraDepthPlan / LayerRunPlan / MatrixSpec / BatchMapping / 枚举与序列化
    planner.py                   # compile_ultra_plan(decomp_plan, *, template, layers, matrix, granularity, gate, now)
                                 # build_layer_brief() 确定性合成；pano/ent/hybrid 模板编译器；矩阵展开
    qmap.py                      # （或置 shared/planning/qmap.py，二选一，推荐后者：Q-MAP 属 planning 域）
    runner.py                    # ResearchOrchestrator：依赖注入 GPTR 协议、本地批次协议、TraceSink、LayerStore、预算熔断
    failures.py                  # LayerFailurePolicy（continue_isolated/fail_fast）、错误分类（复用错误类型字符串）
    store.py                     # LayerStore 协议 + JsonlLayerStore/S3 合并器（seed/轮转/损坏行隔离）
  planning/
    qmap.py                      # Q-MAP 确定性映射（推荐位置）：map_plan_batches_to_legacy()/BatchMapping
    model.py  (改 R2)
    parser.py (加法 with_batch_id)
  observability/
    search_trace.py (改 R1；加法可选字段 substudy_id 若缺、phase 词表、seed_from_jsonl 可放 store.py)
调研工具/
  engine.py   (薄接线：_maybe_run_ultra_depth()、身份化批视图、artifact 落盘；默认 off 时零分支副作用)
  search.py   (R1 无关；盲区埋点、build_gptr_config_overrides 纯函数、submit_with_meta 适配)
  cli.py      (--ultra-depth/--ultra-template/--ultra-min-pages 加法)
  deep_scraper.py (可选 trace_sink 注入)
  task_state.py   (仅当子路径不支持时的加法；否则不动)
tests/
  test_phase3_ultra_gate.py
  test_phase3_ultra_plan_model.py
  test_phase3_ultra_planner_matrix.py
  test_phase3_qmap_batch_mapping.py
  test_phase3_store_evolution.py
  test_phase3_trace_coverage.py
  test_phase3_orchestrator.py
  test_phase3_engine_wiring.py
  test_phase3_cli_config.py
  （R1/R2 用例追加到既有 tests/test_phase2_search_trace.py、tests/test_phase2_decomposition_plan.py）
```

依赖方向硬约束（评审「新模块承载、避免继续堆 search.py/engine.py」）：`shared/orchestration` **不得** import `调研工具.engine/search/main`；桌面侧实现 adapter 协议（`GptrSubResearchPort`、`LocalBatchPort`、`TraceSinkPort`、`LayerStorePort`）后在 engine 装配注入；orchestrator 全部可用 fake 在 `tests/` 离线测试。`shared/planning`、`shared/observability` 保持无重型依赖（沿用 Phase2 约束）。

### 3.3 数据模型（复用外键，不另起炉灶；JSON 快照测试纳入 Step 4）

```python
# shared/orchestration/model.py（示意字段；实施以 TDD 快照为准，全部新文件）
ULTRA_SCHEMA_VERSION = "ultra_depth_plan.v1"

class UltraDepthGateDecision:
    enabled: bool                 # 最终是否启用编排（off/auto+eligible/on）
    mode: str                     # "off" | "auto" | "on"
    source_pages: str             # "config_max_pages" | "explicit_cli" | "unknown"
    target_pages: int | None
    threshold_pages: int          # 默认 40
    outcome: str                  # "disabled_off" | "eligible_confirm" | "below_threshold_fallback"
                                  # | "pages_unknown_safe_off" | "forced_on"
    reasons: list[str]
    estimate_only: dict           # {"estimated_report_pages":..., "source_count":..., "chars_per_page":600}

class MatrixSpec:
    batches: list[dict]           # 来自 DecompositionPlan PlanBatch 的可序列化视图（含 pb_ batch_id/layer/queries）
    local_query_rounds: int       # = 用户#4 的「迭代」在桌面本地轮次语义（R）
    gptr_iterations: int | None   # 服务端迭代（G）；None=不下发、沿用服务端
    granularity: str              # "layer" | "batch" | "none"（G3-MAP 路线 A/B/C）

class LayerRunPlan:
    substudy_id: str              # ss_ 前缀（确定性：ss_<layer>_<ultra_plan_short> 或 uuid，规划阶段定，resume 稳定）
    layer: str                    # macro|meso|micro|cross|entity
    title: str
    template_role: str            # pano.macro / pano.meso / pano.micro / ent.group / hybrid.cross ...
    gptr_query: str               # build_layer_brief 确定性产物（granularity=layer 用）
    matrix: MatrixSpec            # 本层矩阵（默认=父 MatrixSpec 的完整深拷贝；layer_overrides 可覆盖）
    depends_on: list[str]         # 层间依赖（推荐默认 micro→meso→macro 顺序或三层并行后的汇总；见 §3.9）
    status: str                   # planned|running|completed|failed|skipped
    gptr_task_id: str             # G3-SESSION 客户端关联，默认 ""
    gptr_session_id: str          # 兼容 search_call.v1 字段，默认 ""
    artifact_paths: list[str]
    stats: dict                   # calls/result_count/material_ids/bytes/usage/estimated_cost/错误分类
    error_type: str | None

class UltraDepthPlan:
    schema_version: str = ULTRA_SCHEMA_VERSION
    ultra_plan_id: str            # ud_ 前缀
    plan_id: str                  # 外键 → DecompositionPlan.plan_id（必填，无 plan 时先跑离线 planner 生成最小 plan 引用）
    task_id: str
    template: str                 # pano_three_layer|ent_breadth|hybrid
    gate: UltraDepthGateDecision
    matrix_defaults: MatrixSpec
    layers: list[LayerRunPlan]    # 默认 3；ent 模板为实体组数；hybrid 为 3+N(+cross)
    batch_mapping: list[dict]     # BatchMapping 序列化（G3-MAP）
    budget: dict                  # max_gptr_runs/max_local_calls/max_wall_seconds/max_cost（None=不限但有硬顶默认）
    resume: dict                  # strategy/completed_substudy_ids/seed_sources
    created_at: str; parser_versions: dict
```

- 与 `DecompositionPlan.layers/batches/substudy_ids` 的关系：**不修改** Phase 2 既有字段语义；`UltraDepthPlan.plan_id` 外键引用；LayerRun 的 `matrix.batches[*].batch_id` 引用 `pb_`；Phase 2 `substudy_ids=['ss_main_01']` 是桌面主研究占位，三层 run 使用新的 `ss_<layer>_...`，并在 `UltraDepthPlan` 记录 `parent_substudy_id="ss_main_01"` 保持可回溯（【执行期验证】Phase2 model 是否有该字段；没有则放入 `lineage` dict 加法字段，不改旧 schema）。
- `search_call.v1` record 外键贯穿：复用现有 `plan_id/substudy_id/batch_id/call_id`（契约已有这些字段，search_trace.py L62-L80）；若实施发现 `substudy_id` 尚未在 `SearchCallRecord` dataclass 显式声明（Phase2 契约文档有、代码以实际为准——编制时已见 record 构造接受 `substudy_id` kwarg 的线索，**Step 3 必须先读全 dataclass 核实**，缺失则按可选字段加法并同步 `SCHEMA`/`_RECORD_FIELDS`/contract 测试）。

### 3.4 矩阵展开与参数透传（用户#3/#4）

1. `compile_ultra_plan()` 从 `DecompositionPlan` + cfg 构造 `MatrixSpec`：`B=len(plan.batches)`、`R=plan.local_query_rounds or cfg.max_iterations(默认2)`、`G=plan.gptr_iterations`（Phase2 parser 恒 None；允许 cfg 显式 `gptr_iterations` 仅在 G3-ITER 后下发）。
2. **严格复制语义（默认）**：每个 LayerRun 的 `matrix` 是默认矩阵的深拷贝（相同 B/R/G/granularity），保证「三套 2×3」；`layer_overrides` 仅在 `UltraDepthPlan` 显式传入时生效（配置键 `ultra_layer_overrides`，本期 CLI 不暴露，可由测试/未来 GUI 构造），覆盖必须逐字段白名单（rounds/iterations/granularity/enabled），并在 plan 中留 `overridden=true` 审计。
3. 本地执行透传链：`ResearchOrchestrator` → `LocalBatchPort.run(batches, rounds, ctx={plan_id, ultra_plan_id, substudy_id, layer, phase:"local_batch"}, tracer)` → 适配到现有 `execute_search_batches`（批 dict 已带 batch_id/layer；ctx 已被 search.py L1974-L1999 消费）；每轮 `iteration` 与层身份同时进入 record。
4. GPTR 透传链（离线部分）：`GptrSubResearchPort.submit(layer_run)` → adapter 组装 `build_gptr_config_overrides(layer_run.matrix)`（纯函数：仅在 G 非空且 G3-ITER 开关开启时返回 `{"max_iterations": G}`，否则 `{}`；断言不下发未知键）→ 合并进 `_gptr_request_config()` 结果（加法 merge，不破坏 Phase1 provider/key 路由与脱敏）；真实 worker 应用为 Step 9 条件项（G3-ITER）。
5. 调用矩阵测试（fake 断言总次数与参数，见 Step 8）：默认 pano + B=2/R=3/G=None/granularity=layer ⇒ 3 个层 run、每层 LocalBatchPort 收到 2 批 ×3 轮（记录数与 ctx 正确）、GPTR port 调用 3 次且每次 query 非空/互不相同/含层标记、`max_iterations` 不出现在请求 config；granularity=batch ⇒ GPTR port 调用 6 次且每次绑定唯一 pb_；granularity=none ⇒ 0 次 GPTR port、本地矩阵仍 3×(2×3)。

### 3.5 40 页门控纯函数（Step 3 TDD）

```python
# shared/orchestration/gate.py
def evaluate_ultra_gate(*, mode: str, target_pages, threshold: int = 40,
                        estimated_report_pages=None, source_count=None,
                        chars_per_page: int = 600) -> GateDecision: ...
```

规则（与 §2.3 一致）：mode 非法值按 `off` 处理并记 reason（不抛异常阻断主流程）；off→`disabled_off`；on→`forced_on`（任何页数，含 None/脏值，reasons 加警告）；auto：target_pages 可转 int 且 ≥threshold→`eligible_confirm`（Phase3 无交互 UI，engine 接线时 auto+eligible 直接启用编排还是仅产计划？**推荐：CLI/配置显式 auto 即视为预授权启用离线编排；真实 GPTR 仍受 G3-SPEND**；GUI 未来弹窗在 Phase5）；可转 int 但 <threshold→`below_threshold_fallback`（enabled=False）；None/不可转→`pages_unknown_safe_off`（enabled=False）。估计字段永远只进 `estimate_only`。门控函数**不读文件、不读环境、不发请求**（阈值与页数全部参数注入），便于全边界表驱动测试。

### 3.6 Q-MAP 与生产接线（Step 5）

见 §2.2。工程顺序：先在 `shared/planning/qmap.py` 实现纯映射与表驱动测试（RED 用 0/1 错位夹具与 demo-task 真实 plan 快照）→ 给 `to_legacy_search_batches(with_batch_id=False)` 加可选键（默认关，Phase2 快照测试零 diff）→ engine 在超深度接线点（Step 10）与**普通深度路径**分别处理：普通路径本期也可启用「身份化批视图」吗？**推荐：不改变默认执行批来源**；Q-MAP 映射结果先只用于 trace 后处理 join 与 `ultra_depth_plan.json.batch_mapping`，生产 ctx 的 batch_id 透传通过「给现有 `self.search_batches` dict 在内存中补加法键」实现（不改 queries/顺序），补键来源是 `map_plan_batches_to_legacy(plan, self.search_batches)`；映射 ambiguous 时不补 batch_id（保持空串）并记日志/artifact。这样 Q-MAP 的「生产 ctx 透传 batch_id（含跨产物 join 测试）」在默认路径即生效且行为保持（只增 trace 字段），三层路径天然复用。

### 3.7 存储演进（Step 6，S3）

- `LayerStore` 协议：`write_plan(ultra_plan)`、`write_layer(layer_run)`（原子 JSON）、`append_event(substudy_id, record_dict)`（JSONL + 批量/定时 flush）、`merge_search_calls(seed_paths)`（去重合并出兼容 `search_calls.json`）、`rotate_if_needed()`、`load_resume_state()`。
- 实现置于 `shared/orchestration/store.py`（纯 Python 文件 IO；路径由 engine/task_state 注入，便于 tmp_path 测试）；复用 `SearchCallTracer.scrub_secret_text` 与 `seed_from_dict` 去重规则（call_id 唯一）；JSONL 坏行隔离（移动到 `*.corrupt-<n>.log` 或在合并报告计数并跳过，不丢好行——推荐跳过+计数+在 merge 报告列出行号与脱敏片段哈希）。
- 与 TaskStateStore 关系：优先用 `save_artifact("ultra_depth_plan", ...)` 落主计划；layer 分片若 `_artifact_path` 拒绝子路径（Step 0 执行期用一个 tmp task 实测并记录），采用平铺 artifact 名 `layer_runs__lr_<id>.json` / `layer_events__lr_<id>.jsonl`，不强行改安全路径校验（若改，仅允许 artifacts 下固定前缀子目录并保留穿越防护测试）。
- Phase2 兼容：任务结束仍产出 `artifacts/search_calls.json`（信封 schema 不变，`records` 为合并后全量；新增可选顶层键 `layer_runs`/`batch_mapping`/`ultra_plan_id` 为加法）；`decomposition_plan.json` 不变；seed-merge 旧 JSON 行为保留并有回归测试。

### 3.8 失败/部分层语义、resume、熔断（Step 8）

- 层执行顺序（推荐）：pano 模板按 **micro → meso → macro**（自下而上，宏观综合可引用下层素材）顺序执行本地矩阵；GPTR 层 run 默认同序但层间不做硬内容依赖（每层 query 自包含），避免一层失败全盘无产出；`depends_on` 字段保留给未来汇总层。
- 失败策略 `LayerFailurePolicy`：默认 `continue_isolated`——单层（含其 GPTR/本地批次）异常被捕获、层状态 `failed` + `error_type`（复用受控错误分类：provider/auth/rate_limit/timeout/network/parse/unknown），其余层继续；全部层结束后 `UltraDepthPlan` 汇总 `partial_success`（有失败层但至少一层 completed）/`failed`（全部失败）/`completed`。可选 `fail_fast`（首个层失败即取消未启动层，已在跑的调用按现有超时/取消语义收尾）由 cfg/CLI 配置，默认不启用。
- 熔断硬顶（离线可测，默认值保守）：`max_gptr_runs`（默认 off 模式 0；auto/on 且未 G3-SPEND 时 orchestrator 的真实 GPTR port 必须是 fake/拒绝实现——生产 adapter 在无授权标记时被装配为「拒绝真实调用」guard，见 Step 10）、`max_local_calls`（默认沿用现有预算 `search_budget_limit` 语义，三层矩阵放大需显式预算 `ultra_max_local_calls`，缺省按 `3*B*R*每轮multi_search批数` 计算并在 plan 写明）、`max_wall_seconds`（默认沿用任务级超时，不新造）、连续失败阈值=2（触发熔断，取消后续层，保留已完成层 artifact）。
- resume：`resume_strategy="skip_completed"`（默认）从 layer 分片/JSONL 恢复，completed 层跳过且不重复花钱（G3-SPEND 核心安全属性）；`rerun_failed` 仅重跑 failed/pending；`fresh` 忽略层状态但仍 seed trace 去重。崩溃窗口语义按 §2.4 明示并测试「kill 模拟」（flush 前事件允许丢失、flush 后不丢、层原子文件不半写）。

### 3.9 engine 薄接线与行为保持（Step 10）

- 新入口方法 `FusionResearchBot._maybe_run_ultra_depth(...) -> UltraDepthResult | None`：在 `run()`/深度分支中、现有 `depth_search()` 调用点**之前**调用；返回 None 表示不接管（off/门控未过/非 deep 路径/构造异常），主流程原样走 `depth_search()`（含 V15 `v15_mode_forced` 路径——**关键**：现有 GUI「超深度」radio 仍进 V15；新 ultra 开关是独立 cfg 键，不读不改 `v15_mode_forced`）。
- 接管条件（全部满足）：`cfg.get("ultra_depth_mode","off") in ("auto","on")` 且 gate.enabled；orchestrator 装配的端口在离线测试为 fake、在生产为真实 adapter（真实 GPTR 调用另受 G3-SPEND guard：未授权环境下真实 port 调用直接抛 `SpendGateBlocked` 并被记为层失败/回退建议，不静默花钱）。
- 不接管时零行为变化的可验证声明：①不实例化 orchestrator（或实例化但不产生 IO）；②`self.search_batches` 内容/顺序/数量不变（只允许在 Step 5 后向批 dict 内存注入加法身份键，且该注入本身要有「默认关闭」测试——推荐把身份化放在 orchestrator/映射函数返回的视图里，普通路径连键都不注入，最大保持）；③`deep_research`/`execute_search_batches` 调用次数与参数快照与 Phase2 相同（Step 12 用 engine wiring 回归测试锁定）。
- artifact：`artifacts/ultra_depth_plan.json` 始终在 gate 判定后写出（即使 enabled=False，也写一份 `enabled=false` 的门控记录？**推荐：仅当显式配置了 ultra_depth_mode（非默认缺省）时写门控记录**，默认 off 且未配置时完全不新增文件，保证 769 基线任务产物清单零变化——该取舍写入 Step 10 测试与 verification）；启用时写 plan + layer_runs + 合并 search_calls。

### 3.10 CLI/配置接口（Step 11，无 GUI）

- `cli.py` 加法参数（默认 None/不改变现有默认）：`--ultra-depth {off,auto,on}`（未提供时读 cfg `ultra_depth_mode`，再缺省 off）、`--ultra-template {pano,ent,hybrid}`（默认 pano）、`--ultra-min-pages INT`（默认 40）、`--ultra-granularity {layer,batch,none}`（默认 layer）、`--ultra-fail-policy {continue_isolated,fail_fast}`（默认 continue_isolated）、`--ultra-resume {skip_completed,rerun_failed,fresh}`（默认 skip_completed）。`--dry-run` 扩展：dry-run 且 ultra 启用时只编译并打印/落 `ultra_depth_plan.json` 预览（含矩阵总次数、gate、batch_mapping），**不**执行任何搜索（复用现有 dry-run 不调模型约束），该预览可作为 Step 8/11 的离线端到端证据。
- 花费确认双守卫（Step 10/11 细化 §3.9 SpendGuard 的运行时授权表达，属同一安全设计的落地补全，不新增产品范围）：另加一次性 CLI flag `--confirm-ultra-spend`（`store_true`、默认 `False`、仅本次进程有效，**不**写入 `research_config.json`/example；编程入口等价参数 `spend_confirmed=True`）。`ultra_depth_mode in (auto,on)` 仅表示功能启用；真实三层 GPTR 调用还须通过花费守卫：未确认时生产 GPTR port 绑定 deny 实现，任意调用抛 `SpendGateBlocked`，engine 捕获后写 `ultra_spend_blocked_fallback` 记录、CLI 打印显著 WARNING（明示三层放大未执行、回退常规深度路径可能产生**既有单次** GPTR 费用、纯预览用 `--dry-run`），再按 §2.3 软门回退；离线 fake 注入测试不受该 flag 限制。**层级区分**：`--confirm-ultra-spend` 是代码运行时闸门；它不等同 Step 15 的 G3-SPEND 实施授权——执行 agent 在 Step 15 前一律禁止真实运行，真实探针须同时具备 §2.8 授权书（六要素、run/预算上限）与该运行时确认（或授权运行器注入 `spend_confirmed`）。
- 配置示例：在 `research_config.example.json` 以**注释外的真实 JSON 键**（该文件无注释）增加 `"ultra_depth_mode": "off"`、`"ultra_min_pages": 40`、`"ultra_template": "pano_three_layer"`、`"ultra_gptr_granularity": "layer"`（example 文件是白名单内可改的 tracked 示例；**禁止**动 research_config.json）。

---

## 4. 改动白名单与卫生（Phase 3 版 = 21 基线 + Phase 3 路径）

### 4.1 基线 21 路径（Phase1+2 锁定，Step 0 以 `$P2EVD\phase2_locked_snapshot\whitelist.txt` 为权威清单，禁止回退）

```text
gptr_service/core/worker.py
shared/observability/__init__.py
shared/observability/search_trace.py
shared/planning/__init__.py
shared/planning/model.py
shared/planning/parser.py
shared/search/__init__.py
shared/search/providers.py
tests/conftest.py
tests/fixtures/plan_snapshots/historical_plans.json
tests/fixtures/provider_responses/bocha_web_search.json
tests/fixtures/provider_responses/deepseek_search.json
tests/test_phase1_provider_unification.py
tests/test_phase2_decomposition_plan.py
tests/test_phase2_provider_credential_consistency.py
tests/test_phase2_search_trace.py
tests/test_third_round_gptr.py
tests/test_third_round_search_security.py
调研工具/config.py
调研工具/engine.py
调研工具/search.py
```

### 4.2 Phase 3 允许新增/修改路径（执行 agent 编写 `$EVD\scripts\phase3_hygiene_check.py` 时必须把 4.1 常量原样复用为 BASELINE_21，再叠加下列路径；最终以 `git status --porcelain -uall` 实测为准，任何额外路径必须先停止并在评审门说明）

**新增（产品代码）**：

- `shared/orchestration/__init__.py`
- `shared/orchestration/gate.py`
- `shared/orchestration/model.py`
- `shared/orchestration/planner.py`
- `shared/orchestration/runner.py`
- `shared/orchestration/failures.py`
- `shared/orchestration/store.py`
- `shared/planning/qmap.py`

**新增（测试，9 个文件为预期轮廓；允许按 TDD 合并/拆分，但测试函数只增不减、文件名保留 `test_phase3_` 前缀）**：

- `tests/test_phase3_ultra_gate.py`
- `tests/test_phase3_ultra_plan_model.py`
- `tests/test_phase3_ultra_planner_matrix.py`
- `tests/test_phase3_qmap_batch_mapping.py`
- `tests/test_phase3_store_evolution.py`
- `tests/test_phase3_trace_coverage.py`
- `tests/test_phase3_orchestrator.py`
- `tests/test_phase3_engine_wiring.py`
- `tests/test_phase3_cli_config.py`

**修改（均为加法/修复，保留 Phase2 既有行为与快照；带 `[Phase3]` 注释标记）**：

- `shared/observability/search_trace.py`（R1 修复；仅在核实缺字段时加法 `substudy_id`/phase 词表；可选 `seed_from_jsonl` 若不放 orchestration/store.py）
- `shared/planning/model.py`（R2 修复）
- `shared/planning/parser.py`（`to_legacy_search_batches(with_batch_id=False)` 加法参数与 `batch_id/layer` 键）
- `调研工具/search.py`（盲区埋点、`build_gptr_config_overrides`、`submit_with_meta` 或等价加法；不改 Phase1 provider/key 路由语义）
- `调研工具/engine.py`（`_maybe_run_ultra_depth` 薄接线、身份化批视图、artifact/flush 接线；默认路径零行为变化）
- `cli.py`（注意：**不在**基线 21 内，Phase 3 新增进白名单；仅加法参数）
- `research_config.example.json`（**不在**基线 21 内；仅加法示例键）
- `tests/test_phase2_search_trace.py`、`tests/test_phase2_decomposition_plan.py`（追加 R1/R2/with_batch_id 用例，不删改既有用例）

**条件性修改（触发需在对应 Step 证据中记录门批准/必要性，否则不动并在 verification 写豁免）**：

- `gptr_service/client.py`（不在基线 21；G3-SESSION 客户端关联，推荐做）
- `gptr_service/core/worker.py`（**已在**基线 21；仅 G3-ITER 批准的任务级 `max_iterations` 白名单分支）
- `调研工具/deep_scraper.py`（不在基线 21；仅 G3-COVERAGE 选择回调桥接时）
- `调研工具/task_state.py`（不在基线 21；仅当实测 `_artifact_path` 不支持 layer 子路径且平铺方案不可接受时做加法）

**明确禁改**：`调研工具/main.py`（GUI=Phase5）、`third_party/**`（除非 G3-VENDOR 单独授权 + vendor_manifest）、`research_config.json`/`.env*`/`*.key`、Phase2 锁定快照目录（`$P2EVD\phase2_locked_snapshot\` 只读）、`$P2EVD` 内任何文件（Step 0 临时 JUnit 事故不得重演——所有新证据只写 `$EVD`）。

### 4.3 卫生脚本要求（Step 13 落地，Step 0 先手工核对）

`phase3_hygiene_check.py` 镜像 `$P2EVD\scripts\phase2_hygiene_check.py`：①`git rev-parse HEAD` 必须等于 `14675748dc0c53430c2f879a790e3e4c7b1b69e9`；②`git status --porcelain -uall` 路径集合必须等于 `BASELINE_21 ∪ PHASE3_PATHS`（条件路径按实际启用集合登记在脚本 `ENABLED_OPTIONAL` 常量并在 verification 说明）；③密钥扫描沿用 Phase2 的 tracked 计数与禁读文件检查（不得出现 research_config.json/.env 跟踪或变更；测试合成密钥白名单同 Phase2）；④`$EVD` 外不得有测试副产物（特别检查 `$P2EVD\junit\phase3*` 不存在、WT 内无 `ultra_depth_plan.json`/`layer_runs` 误写）；⑤末行 `PHASE3_HYGIENE_OK`、退出码 0；⑥打印 `whitelist_total=` 与基线/新增计数。

---

## 5. 执行 Steps（TDD：每个行为变更先 RED 后 GREEN；所有命令 PowerShell 5.1，每条命令自带变量定义，禁 `&&`）

### Step 0：阶段边界校验 + Phase 3 证据骨架 + 锁定快照比对

- [x] **Step 0: 复跑 Phase2 卫生、比对锁定快照 21/21 一致、创建 `$EVD` 骨架并记录边界证据**
  - action：
    1. 只读复跑 Phase2 卫生脚本，输出留存。
    2. 用内联 Python 把 `$P2EVD\phase2_locked_snapshot\files\` 下 21 个文件与 `$WT` 工作区当前内容逐字节比对（注意：此时 Phase3 尚未改码，必须 21/21 完全一致；若不一致立即停止，说明 Phase2 后工作区被外部改动，先报告主编排者，不得自行 restore）。
    3. 创建 `$EVD` 八个子目录；把 `git status --porcelain -uall`、`git rev-parse HEAD`、快照比对结果写入 `$EVD\reports\step0_boundary.txt`（用重定向，不写 WT）。
    4. 读 `$P2EVD\scripts\phase2_hygiene_check.py` 的 `PHASE1_NINE`/`PHASE2_PATHS` 常量与 `$P2EVD\phase2_locked_snapshot\whitelist.txt`，在执行笔记中抄录为 Phase3 卫生脚本的 BASELINE_21 来源（Step 13 直接 import/复制，避免手抄漏路径）。
    5. 实测 `TaskStateStore._artifact_path`/`save_artifact` 是否接受 artifact 名含 `/` 或子目录（用 `$env:TEMP` 临时 task 目录跑一次性 Python，不写 WT、不写 `$EVD` 外项目目录），结论写入 `$EVD\reports\step0_artifact_path_probe.txt`，决定 Step 6/10 用子目录还是平铺 `layer_runs__` 命名。
  - verify（可直接复制；预期末行 `PHASE3_STEP0_OK`）：

```powershell
$env:PYTHONIOENCODING='utf-8'
$WT='C:\deepsearch\worktrees\provider-unification'
$P2EVD='C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218'
$EVD='C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218'
New-Item -ItemType Directory -Force -Path "$EVD\red","$EVD\green","$EVD\junit","$EVD\scripts","$EVD\snapshots","$EVD\reports","$EVD\review","$EVD\spend" | Out-Null
python "$P2EVD\scripts\phase2_hygiene_check.py" 2>&1 | Tee-Object -FilePath "$EVD\reports\step0_phase2_hygiene.txt" | Select-Object -Last 2
git -C $WT status --porcelain -uall | Set-Content -Encoding utf8 "$EVD\reports\step0_git_status.txt"
git -C $WT rev-parse HEAD | Set-Content -Encoding utf8 "$EVD\reports\step0_head.txt"
@'
import pathlib, sys
wt = pathlib.Path(r"C:\deepsearch\worktrees\provider-unification")
snap = pathlib.Path(r"C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\phase2_locked_snapshot")
wl = [l.strip() for l in (snap/"whitelist.txt").read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
bad=[]
for rel in wl:
    a=(snap/"files"/rel).read_bytes()
    b=(wt/rel).read_bytes()
    if a!=b: bad.append(rel)
print("whitelist_files=",len(wl),"identical=",len(wl)-len(bad),"diff=",bad)
assert len(wl)==21 and not bad, "boundary mismatch: %r" % bad
print("PHASE3_STEP0_SNAPSHOT_OK")
p2j = pathlib.Path(r"C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\junit")
assert not (p2j / "phase3_draft_baseline.xml").exists(), "draft baseline junit residue must stay deleted"
assert list(p2j.glob("phase3*")) == [], "phase3* residue in P2 junit"
print("PHASE3_STEP0_EXTRA_HYGIENE_OK")
print("PHASE3_STEP0_OK")
'@ | python -
```

  - 额外卫生断言（**已并入上方 verify 的 Python 块末尾**，成功时顺序打印 `PHASE3_STEP0_EXTRA_HYGIENE_OK` 与 `PHASE3_STEP0_OK`；等价 PS 手工核对：`Test-Path "$P2EVD\junit\phase3_draft_baseline.xml"` 必须为 `False`（起草者临时文件已删），`(Get-ChildItem "$P2EVD\junit" -Filter phase3* | Measure-Object).Count` 必须为 0）。
  - 若 verify 失败：停止后续 Step，按第 7 节回滚/上报；禁止 `git checkout/restore` 任何文件。

### Step 1：基线全量测试落盘（只记账，不改码）

- [x] **Step 1: 在 `$WT` 复跑全量回归并把 JUnit/控制台写入 `$EVD`，作为「只增不减」基线**
  - action：cwd=`$WT`；运行 Phase2 同口径命令（含 `tests 调研工具` 两路径），JUnit 写到 `$EVD\junit\phase3_step1_baseline.xml`；控制台尾部存 `$EVD\reports\step1_baseline_console.txt`；用 Python 解析 JUnit tests/failures/errors/skipped 与 Phase2 canonical（775/0/0/4，其中 769 passed+4 skipped+2 subtests）比对，差异（如环境波动）必须在报告解释，不得改测试凑数。
  - verify：

```powershell
$env:PYTHONIOENCODING='utf-8'; $env:PYTHONDONTWRITEBYTECODE='1'
$WT='C:\deepsearch\worktrees\provider-unification'; $EVD='C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218'
Set-Location $WT
python -m pytest tests 调研工具 -q --junitxml="$EVD\junit\phase3_step1_baseline.xml" 2>&1 | Tee-Object -FilePath "$EVD\reports\step1_baseline_console.txt" | Select-Object -Last 4
@'
import xml.etree.ElementTree as ET
p=r"C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218\junit\phase3_step1_baseline.xml"
r=ET.parse(p).getroot(); ss=[r] if r.tag=="testsuite" else r.findall("testsuite")
t=sum(int(s.get("tests",0)) for s in ss); f=sum(int(s.get("failures",0)) for s in ss)
e=sum(int(s.get("errors",0)) for s in ss); sk=sum(int(s.get("skipped",0)) for s in ss)
print("STEP1_JUNIT tests=%d failures=%d errors=%d skipped=%d" % (t,f,e,sk))
assert f==0 and e==0, "baseline not green"
print("PHASE3_STEP1_OK")
'@ | python -
```

  - 预期（标注「预期」，以实数为准）：`tests≈775 failures=0 errors=0 skipped=4`；若实数与 775 不符，记录实际值作为 Phase3 比较基线，Step 12 以该实际值为「只增不减」起点。
  - loop：本 Step 不改产品代码；若基线红，按 Phase2 评审遗留先判断是否环境污染（参照 `$P2EVD\phase2_verification.md` §3 环境说明：`PYTHONDONTWRITEBYTECODE`、TEMP JUnit、PS 编码），无法解释则停止上报。

### Step 2：R1/R2 安全与解析 TDD 首修（§9.5-4，计划第一个行为修复）

- [x] **Step 2: 先追加 R1/R2 变体测试看 RED，再做最小修复转 GREEN**
  - action（严格 RED→GREEN，证据分存 `$EVD\red\step2_r1r2.txt`、`$EVD\green\step2_r1r2.txt`）：
    1. 在 `tests/test_phase2_search_trace.py` **追加**（不修改既有断言）R1 用例（预期新增 4-6 个测试函数/参数化）：`scrub_secret_text` 对 `SK-`/`Sk-`/`sK-` + 20 位以上字符、`Bearer`/`BEARER`/`bearer` + token、`authorization: Bearer ...` 混合大小写均必须替换为 `<REDACTED>`；同时保留 Phase2 既有小写 `sk-` 与「正常文本不误伤」用例；增加「脱敏后不得残留原 token 子串」断言。
    2. 在 `tests/test_phase2_decomposition_plan.py` **追加** R2 用例（预期 3-5 个）：`infer_layer("【批次3】**微观层**：消费者、产品对标与成本")=="micro"`；冲突用例 `**宏观层**：微观供应链成本对照` 必须显式前缀优先判 `macro`；`### **中观层**：产业链`、`**微观**` 裸标记变体；并加一条直接调用 `infer_layer`（不经 parser）的回归，证明入口剥离 `**` 后与 parser 路径结果一致。
    3. 跑新增用例确认 RED（R1 混合大小写 PLAIN 泄漏；R2 视正则实际可能部分已过——**以真实 RED 输出为准**：若某 R2 变体当前已通过，保留为 Characterization 测试并在证据注明「未复现失败」，不得伪造 RED）。
    4. 最小修复：R1 在 `shared/observability/search_trace.py` 密钥正则编译处加 `flags=re.IGNORECASE`（注意不要把替换占位符/普通模式误伤；仅密钥类两个 pattern 加标志，URL 等其他规则不动）；R2 在 `shared/planning/model.py` `infer_layer` 入口做 `text = (title or "").replace("**", "")`（可同时 strip 行首 `#`/空白，但不得改变无 `**` 输入的结果——用既有 Phase2 测试保证）。
    5. GREEN：复跑两个测试文件 + 全量中受影响文件（`tests/test_phase2_search_trace.py tests/test_phase2_decomposition_plan.py tests/test_phase1_provider_unification.py`）。
  - verify：

```powershell
$env:PYTHONIOENCODING='utf-8'; $env:PYTHONDONTWRITEBYTECODE='1'
Set-Location 'C:\deepsearch\worktrees\provider-unification'
python -m pytest tests/test_phase2_search_trace.py tests/test_phase2_decomposition_plan.py -q 2>&1 | Tee-Object -FilePath 'C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218\green\step2_r1r2.txt' | Select-Object -Last 4
```

  - 完成标准：新增用例全绿；两文件既有测试零删除零放宽；`git diff` 仅落在白名单文件；把 RED 原始输出（含失败断言）保存到 `red\step2_r1r2.txt`（执行 agent 在修复前运行并 Tee）。
  - rollback：仅还原这两个产品文件中 Step 2 的 hunk（手动 Edit 反向；不用 git checkout）。

### Step 3：40 页门控纯函数 TDD（G3-40P 推荐口径）

- [x] **Step 3: 新建 `shared/orchestration/gate.py` 与 `tests/test_phase3_ultra_gate.py`，表驱动锁定阈值/优先级/缺失安全默认**
  - action：
    1. 先建 `shared/orchestration/__init__.py`（导出占位与 `SCHEMA_VERSION="ultra_depth_plan.v1"`）与测试文件；RED 用例（预期 14-18 个测试函数）覆盖：
       - off：任何 pages（含 40/100/None）→ `enabled=False, outcome=disabled_off`；
       - on：pages=39/0/None/`"abc"` 均 `enabled=True, outcome=forced_on` 且 reasons 含阈值/缺失警告；
       - auto：39→`below_threshold_fallback`(False)、40 与 41→`eligible_confirm`(True)、`"40"` 可转 int 同 40、None/`""`/`"abc"`→`pages_unknown_safe_off`(False)、负数按脏值/低于阈值（固定一种并测试）；
       - 阈值可注入（threshold=10 时 10 即 eligible）；非法 mode（如 `"YES"`）按 off 且不抛；
       - 显式开关优先级：同一 pages=100 下 off 仍 False（显式关闭最高优先）；on 覆盖 auto 的低页回退；
       - `estimate_only` 永远不影响 enabled：传入巨大 estimated_report_pages 但 target_pages=25 + auto → 仍 False；估计字段被原样记录；
       - `estimate_pages_from_report_text`：用合成中文文本（构造已知 CJK 数）验证 `cjk_count/chars_per_page` 与 `count_words` 口径一致（若复用 `report_contract.count_words`，测试 import 路径 `调研工具.report_contract` 可能引入路径依赖——**推荐在 gate.py 内实现无依赖 CJK+word 计数或经协议注入 count 函数**，保持 shared 包不依赖桌面包；执行期二选一并记录）。
    2. RED 确认模块不存在/导入失败后，实现 `GateDecision`（dataclass，to_dict/from_dict，枚举字符串常量集中在 model 或 gate）与 `evaluate_ultra_gate`（纯函数、无 IO/env）。
    3. GREEN 后追加 2 个「文档化实测」测试（不读真实 experiment_runs，避免测试依赖机器外部目录）：把 §1.3 的实测关系以合成夹具表达（如 target=25、报告 CJK=13061 → estimate≈21.8 页但 gate 仍按 25 判低于 40），锁定「估计不反哺门控」契约。
  - verify：`python -m pytest tests/test_phase3_ultra_gate.py -q` 全绿；RED/GREEN 输出分存 `$EVD\red\step3_gate.txt`、`green\step3_gate.txt`。
  - 完成标准：函数不 import os/sys/requests/桌面模块（可用静态检查测试：读源码断言无 `import requests` 等，可选）；边界 39/40/41 必须显式有用例。

### Step 4：UltraDepthPlan/LayerRunPlan/MatrixSpec 模型与矩阵编译 TDD

- [x] **Step 4: 实现 `shared/orchestration/model.py` + `planner.py` 骨架与 `tests/test_phase3_ultra_plan_model.py`、`test_phase3_ultra_planner_matrix.py`**
  - action（RED 先行，预期合计 28-36 个测试函数）：
    1. model 测试：`UltraDepthPlan/LayerRunPlan/MatrixSpec/GateDecision/BatchMapping` 的构造、默认值、`to_dict/from_dict` 往返、未知枚举/缺字段的宽容解析（与 Phase2 model 风格一致：parse_status/errors 不抛）、ID 前缀断言（`ud_/ss_`；`plan_/pb_/sc_` 复用）、`schema_version` 常量；快照 JSON 写入 `tests/fixtures/phase3_snapshots/`（**新 fixtures 目录需加入 Step13 白名单**：`tests/fixtures/phase3_snapshots/*.json`，或直接在测试内用 tmp_path 生成避免新增 tracked fixture——**推荐后者**减少白名单面；若用 fixture 必须显式列入 4.2 补充清单并更新卫生脚本）。
    2. planner 测试（核心矩阵语义，对应任务 A/G）：
       - 用合成 `DecompositionPlan`（可直接 import `shared.planning.model` 构造，4 批 pb_0001..pb_0004、`local_query_rounds=2/3` 两组参数化）编译 pano：断言恰好 3 个 LayerRun，layer 顺序默认 `[micro,meso,macro]`（或规划常量 `[macro,meso,micro]` 展示顺序 + 执行顺序字段，二者区分并测试），每层 `matrix.batches` 数量/ID/queries 与父矩阵**完全一致**（深拷贝隔离：改 layer matrix 不污染父/兄弟），R/G/granularity 三层相同；
       - 用户#4 样本：B=2、R=3、G=3、granularity=layer ⇒ plan 展开统计 `total_layer_runs=3, total_local_rounds=18, total_gptr_runs=3`；granularity=batch ⇒ `total_gptr_runs=6` 且每个 GPTR 目标绑定唯一 `(substudy_id,pb_)`；granularity=none ⇒ 0 GPTR；
       - `build_layer_brief` 确定性：同输入两次编译的 `gptr_query` 逐字节相同；三层 query 互不相同且包含层名/该层批 query 要素；不使用当前时间/随机数（ID 生成允许注入 `id_factory`/`now`，测试传固定值）；
       - layer_overrides 白名单：仅可覆盖 rounds/iterations/granularity/enabled；非法键抛/记录 parse error（固定策略并测试）；覆盖只影响目标层且 plan 留审计；
       - ent 模板：输入实体组（合成 `entities=["甲","乙",...12 家]` 与分组参数 7/5，镜像 engine L6571-L6597 规则）编译出预期 entity LayerRun 数与每组 query 含 `"<企业> <行业>"`；**编译器纯函数不依赖 V15 framework 对象**；hybrid 模板编译为 3+N（若本期实现，否则测试显式断言返回「未启用模板」错误结果且 runner 不执行——二选一在 Step 16 评审说明，推荐实现编译）；
       - gate 集成：compile 接受 gate 决策；gate.enabled=False 时仍可产出「预览 plan」（`status="gate_blocked"`、layers 可为空或保留为 planned 预览——固定一种：推荐保留 layers 预览但 `executable=False`，供 `--dry-run`），真实 runner 拒绝执行不可执行 plan。
  - verify：`python -m pytest tests/test_phase3_ultra_plan_model.py tests/test_phase3_ultra_planner_matrix.py -q` 全绿；RED 证据 `red\step4_*.txt`。
  - 完成标准：`shared/orchestration` 不 import 桌面包/网络；矩阵总数在测试中以显式整数断言（不允许只断言 >0）。

### Step 5：Q-MAP 确定性映射 + 生产 batch_id ctx 透传 + 跨产物 join（§9.5-1）

- [x] **Step 5: 实现 `shared/planning/qmap.py`，扩展 `to_legacy_search_batches(with_batch_id=...)`，并在 engine/search 接线身份透传与 join 测试**
  - action（TDD，预期 `test_phase3_qmap_batch_mapping.py` 12-16 个 + Phase2 追加快照用例 2-3 个）：
    1. RED 映射器用例：①`plan_sourced`（with_batch_id 视图与 plan 1:1）；②`query_exact`（旧批 query 顺序被打乱但集合一致 → 正确对齐 pb_）；③`layer_ordinal`（description 含「宏观层/中观层/微观层」且桶内保序）；④ambiguous（同层两批 query 完全无法区分/数量不等）→ `batch_id=""` + reason，**不猜 index**；⑤0 基/1 基错位夹具（旧批 index 与 pb_ 序号故意差 1）证明结果不依赖裸数字 join；⑥归一化（全角/半角/空白/大小写/标点）；⑦映射结果可 JSON 序列化且字段稳定（快照/键集合测试）。
    2. 用 **demo-task 真实产物**做只读夹具（测试中从 `C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\sample_output\...` 读取会导致测试依赖机器目录——**推荐把必要最小夹具复制为 `tests/fixtures/phase3_qmap/demo_decomposition_plan.json` 与 `demo_search_calls.json`（脱敏后）并加入白名单**；复制动作由执行 agent 用 Read/Write 在白名单测试目录完成，禁止复制 research_config；若不复制则测试 skip-if-missing 并在 verification 说明，但评审硬门要求「跨产物 join 测试」必须在 CI/本机可重复，故**推荐入库脱敏夹具**）。断言 record→pb_→batch.layer join 一致、ambiguous 不伪造外键。
    3. GREEN：实现 `map_plan_batches_to_legacy(plan, legacy_batches)` 与 `BatchMapping`；给 `parser.to_legacy_search_batches` 加 `with_batch_id: bool=False`（False 时输出与 Phase2 逐键一致——用 Phase2 既有快照测试锁定零 diff；True 时增 `batch_id`、`layer` 键）。
    4. 生产透传（最小加法）：在 `engine.py` 增加 `_identity_view_for_batches(self.search_batches, plan)`（或在超深度接线模块），默认普通路径**不替换** `self.search_batches`，仅在构造 `_trace_ctx`/调用 `execute_search_batches` 处可传入映射后的身份；若选择直接给内存批 dict 注入加法键，必须由新增 cfg 开关 `trace_batch_identity`（**默认 True 还是 False？推荐默认 True 但只增 trace 字段、不改 queries/顺序**，因 Phase2 评审已要求生产透传 batch_id；若 Step 12 回归发现任何快照 diff，则退回默认 False 并在 G3 门说明）。`execute_search_batches` 已读 `batch.get("batch_id","")`（search.py L1974 附近），无需改其核心循环；确认 `substudy_id` 在 record 链路的传递（若 dataclass 缺字段，按 §3.3 加法补齐并同步契约测试）。
    5. 跨产物 join 验证脚本（evidence）：对 demo 夹具跑一个独立 Python 校验，输出 `$EVD\green\step5_cross_artifact_join.txt`（每条 sc_ record 的 plan_id/batch_id 可 join 率；ambiguous 数）。
  - verify：

```powershell
$env:PYTHONIOENCODING='utf-8'; $env:PYTHONDONTWRITEBYTECODE='1'
Set-Location 'C:\deepsearch\worktrees\provider-unification'
python -m pytest tests/test_phase3_qmap_batch_mapping.py tests/test_phase2_decomposition_plan.py tests/test_phase2_search_trace.py -q 2>&1 | Tee-Object -FilePath 'C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218\green\step5_qmap.txt' | Select-Object -Last 4
```

  - 完成标准：Phase2 两个测试文件全绿（快照零非预期 diff）；映射器无 IO/无随机；join 测试在不联网下重复通过。

### Step 6：存储演进 S3（JSONL 分片 + 合并 + 轮转 + resume + 坏行）

- [x] **Step 6: 实现 `shared/orchestration/store.py` 与 `tests/test_phase3_store_evolution.py`（预期 14-20 个测试）**
  - action（RED 先行）：
    1. tmp_path 测试：①`write_plan`/`write_layer` 原子写（无 `.tmp` 残留、内容往返）；②`append_event` 缓冲→flush 后 JSONL 每行合法 JSON 且含 call_id；③25 条/2s/边界 flush 策略（用假时钟/手动 flush 控制，不 sleep 真实 2s——注入 `clock`/`flush_every`）；④轮转：写入超 5MB（测试用小阈值 `max_bytes=2000` 注入）或 5000 行（注入小值如 50 行）产生 `.part1` 且仅保留最近 5 段；⑤合并器读多 JSONL + 旧 `search_calls.json` seed，按 call_id 去重、按 ts 排序产出兼容信封（必需顶层 schema 与 Phase2 一致：`schema/plan_id/task_id/generated_at/record_count/records`），加法键 `layer_runs/batch_mapping/ultra_plan_id` 可选；⑥坏行隔离：写一行截断 JSON/非 JSON，合并跳过并计数、好行不丢，坏行记录到 merge 报告（行号+脱敏哈希，不回显密钥）；⑦resume：已 completed layer 状态恢复、`skip_completed` 不重放事件、`rerun_failed/fresh` 语义；⑧并发/多线程：多线程 append 同一 store 不丢行（锁），跨进程语义以文档+单写者断言测试（不启动多进程，避免 Windows 不稳定；用文件锁存在性/协议约束测试代替）；⑨崩溃窗口模拟：flush 前的内存事件在「崩溃」（丢弃 store 对象）后允许丢失且文档化，flush 后事件不丢，layer JSON 永不半写（原子替换）；⑩子目录 vs 平铺：按 Step 0 探针结果实现，若用 `TaskStateStore` 子路径必须保留目录穿越防护测试（`../` 被拒）。
    2. GREEN 实现 `LayerStore` 协议 + `JsonlLayerStore`（或 `S3LayerStore`）；合并器复用 `SearchCallTracer` 的 scrub/`seed_from_dict` 去重规则（可把 `seed_from_jsonl` 作为 `SearchCallTracer` 加法类方法或 store 内函数，二选一，保持 Phase2 测试不变）。
    3. 兼容性回归：用 `$P2EVD\sample_output\任务状态\demo-task\artifacts\search_calls.json` 只读输入合并器（复制最小夹具到 phase3 fixtures 或测试内构造同 schema 信封），断言合并后 record_count 与 seed 一致、无重复 call_id、信封可被 Phase2 既有读取代码消费（跑 `tests/test_phase2_search_trace.py`）。
  - verify：`python -m pytest tests/test_phase3_store_evolution.py tests/test_phase2_search_trace.py -q` 全绿；证据 `red\step6_store.txt`/`green\step6_store.txt`。
  - 完成标准：不改变 Phase2 `search_calls.json` 无 ultra 时的字节/schema（除时间戳等固有动态字段外，用 schema/键集合而非整文件比对）。

### Step 7：追溯覆盖三盲区 + 九调用点 phase 细化 + 覆盖矩阵（§9.5-3）

- [x] **Step 7: 补 `search_reserved/search_external`、GPTR fallback、deep_scraper 处置与九调用点 ctx，形成《追溯覆盖矩阵》**
  - action（TDD，`tests/test_phase3_trace_coverage.py` 预期 12-18 个；先读 `call_sites.md` 与 `phase2_code_review.md` §一 P2-1 复核行号漂移）：
    1. 先写覆盖契约测试（用 fake SearchManager/tracer）：
       - `search_reserved` 成功/空结果/异常/预留拒绝四出口均产生恰好一条 record（outcome=success/empty_results/error/blocked 固定词表），且不含预留令牌明文（scrub 后断言）；`search_external` 同样；
       - GPTR fallback 路径：monkeypatch `_research_round`/预留执行器触发 fallback，断言 fallback 内 reserved 调用 record 带 `call_site="gptr_fallback"` 与上游 `substudy_id/batch_id/plan_id`（ctx 传播），且 GPTR 主调用存在一条 `call_site="gptr_main"` 记录（fake adapter 注入）；
       - 九调用点 phase/call_site 矩阵（以 `attribution_20261218\call_sites.md` 实际表为准：gptr_main、local_batch（execute_search_batches）、entity_prefetch、plan_gap_supplement、chapter_expand/coverage、denoise、final_gap、storm、reserved/external 等）：对可离线触发的路径用 monkeypatch/fake 驱动并断言 record 的 `phase`/`call_site` 属于受控词表且 ctx 外键正确；无法在单测触发的重型路径（GUI/LLM 全链）列入覆盖矩阵标注「由 Step 12/15 或人工评审验证」，**不得**在测试中发真实请求；
       - error 分类运营（§9.5 第 3 项末）：断言 error record 含受控 `error_type`（Phase2 P2-2 已落地 except 暂存 `type(e).__name__`——先 grep 核实现状，缺则补最小分类映射 `classify_error(exc)` 纯函数并测试 provider/auth/rate_limit/timeout/network/parse/unknown 归类，不改动异常传播与重试语义）。
    2. 实现补埋点（加法、默认 tracer=None 时零行为变化）：`search.py` 两方法加可选 tracer/ctx 并在出口 record；fallback 装配处透传 ctx；在 `SearchCallTracer` 受控词表（若有 `PHASES`/常量集合）加法 `gptr_main/gptr_fallback/reserved/external/deep_scraper_external`（同步契约文档字符串与任何 phase 枚举测试）。
    3. deep_scraper 二选一（按 G3-COVERAGE 默认推荐）：实现 `trace_sink` 可选回调桥接（默认 None）+ 离线测试；若评审倾向书面豁免，则在 `$EVD\reports\phase3_coverage_matrix.md` 写清豁免边界并在 Step 14 取得独立评审签字——**二选一必须在 Step 14 前闭合，不允许悬置**。
    4. 产出 `$EVD\reports\phase3_coverage_matrix.md`：表格列 `call_site | 代码位置(文件:符号:行) | Phase0 合同项 | Phase3 处置(covered/bridge/exempt) | 测试名 | 证据文件`，九调用点 + 三盲区逐行填，行号执行期实测（grep -n），禁止照抄本计划行号作为实测。
  - verify：

```powershell
$env:PYTHONIOENCODING='utf-8'; $env:PYTHONDONTWRITEBYTECODE='1'
Set-Location 'C:\deepsearch\worktrees\provider-unification'
python -m pytest tests/test_phase3_trace_coverage.py tests/test_phase2_search_trace.py tests/test_phase2_provider_credential_consistency.py -q 2>&1 | Tee-Object -FilePath 'C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218\green\step7_coverage.txt' | Select-Object -Last 4
```

  - 安全约束：预留搜索「不退款/不重试/不打印令牌」语义必须有回归测试（Phase1 凭据一致性测试不得改弱）。

### Step 8：ResearchOrchestrator 核心（fake 全离线：矩阵执行/外键贯穿/失败/熔断/resume）

- [x] **Step 8: 实现 `shared/orchestration/runner.py`、`failures.py` 与 `tests/test_phase3_orchestrator.py`（预期 26-34 个测试，Phase3 最大测试文件）**
  - action（RED 先行；全部依赖注入，测试不 import 桌面 engine）：
    1. 定义端口协议（`GptrSubResearchPort.submit(layer_run, ctx) -> LayerGptrResult`、`LocalBatchPort.run(batches, rounds, ctx, tracer)`、`TraceSinkPort.record(...)`、`LayerStorePort`、`SpendGuardPort`）与 fake 实现（记录调用列表、可注入每层异常/延迟/usage）。
    2. 用例组：
       - **调用矩阵**：B=2/R=3/G=None、pano/layer ⇒ 3 GPTR + 18 本地轮次上下文，参数与 Step 4 plan 一致；batch 粒度 ⇒ 6 GPTR 且绑定 pb_；none ⇒ 0 GPTR；
       - **外键贯穿**：每次端口调用与每条 trace record 都带 `plan_id/ultra_plan_id/substudy_id/layer`，本地批次带 `batch_id`，GPTR 主调用带 `gptr_task_id`（fake 返回固定 id）；最终 `ultra_depth_plan.json`/layer 分片/合并 `search_calls.json` 三者外键可 join（用 Step 6 store + 内存 tracer 端到端 tmp_path 测试）；
       - **层顺序与隔离**：micro→meso→macro 调用顺序；中间层抛 `RateLimitError`（用合成异常类/真实异常类型均可）时 `continue_isolated` 下其余层仍执行、plan 汇总 `partial_success` 且失败层 `error_type` 正确；全部失败→`failed`；`fail_fast` 下未启动层被 skip 且调用数符合预期；
       - **熔断**：`max_gptr_runs` 超限→后续 GPTR 调用不发生并记 `budget_block`；连续 2 层失败熔断（注入阈值）；`max_local_calls` 超限停止本地轮次；SpendGuard 拒绝（模拟未授权真实端口）抛/记 `SpendGateBlocked` 且不产生真实网络（fake 端口断言）；
       - **resume**：首次运行在第 2 层后「崩溃」（用 store 落盘 + 丢弃 orchestrator），第二次 `skip_completed` 只跑剩余层，GPTR fake 调用总数不包含已完成层（不重复花费）；`rerun_failed` 重跑失败层；
       - **幂等/去重**：同一 call_id 重放不产生重复 record（与 store seed 合并联动）；
       - **取消**（若现有任务有 cancel 事件机制）：注入 `is_cancelled` 回调，层边界停止，已完成层保留；若桌面暂无取消协议，记录为 Phase4/5 事项并仅测 orchestrator 自己的 cancel token；
       - **统计**：每层 stats 正确汇总 calls/result_count/bytes/usage（fake usage）与 estimated_cost（仅估算字段，标注非账单）。
    3. GREEN 实现 runner（不做真实 IO/网络；文件 IO 走 store 协议；时间/ID/睡眠全部注入）；`failures.py` 实现策略与错误分类复用。
  - verify：`python -m pytest tests/test_phase3_orchestrator.py -q` 全绿；RED/GREEN 证据入 `$EVD\red|green\step8_orchestrator.txt`。
  - 完成标准：测试中不存在真实 socket（可用 `pytest-socket` 若已有则禁用；否则在 fake 层保证不 import requests/httpx——用源码检查测试辅助）；所有时间相关用例假时钟，套件不允许真实 sleep >0.2s。

### Step 9：GPTR 端口适配、G3-SESSION 客户端关联与 G3-ITER 条件透传（离线 TDD）

- [x] **Step 9: 在 `tests/test_phase3_engine_wiring.py` 先落适配层用例（计入该文件 10-14 个总区间，本 Step 约 3-5 个），实现 config override 纯函数、`submit_with_meta` 加法与（仅 G3-ITER 批准时）worker 分支**
  - action（严格 RED→GREEN；本 Step 不发任何真实请求）：
    1. RED 用例（函数名含下列关键字，便于 `-k` 选择；执行期可按实际命名调整并在证据注明）：
       - `test_build_gptr_config_overrides_*`：`gptr_iterations` 为 `None`/0/非法（负数、bool、字符串、超上限如 >100）时返回 `{}` 或抛受控校验错误（二选一固定并测试，推荐「忽略非法值 + 不新增键」以保持请求快照稳定）；合法 G=3 时恰好返回 `{"max_iterations": 3}`（值为 int）；输出不得含 api_key/query/未知键；该纯函数推荐置于 `调研工具/search.py` 紧邻 `_gptr_request_config`（标 `# [Phase3]`），若执行期判断应留在 `shared/orchestration` 亦可，但必须在 verification 记录唯一位置，禁止两处重复定义。
       - `test_submit_with_meta_*`：用 monkeypatch/fake 客户端响应分别模拟服务端 id 字段为 `task_id`/`id`/`session_id` 的形态，驱动新增的 `GptResearcherServiceClient.submit_with_meta()` 返回 `(report, meta)`，断言能提取真实存在的 id；**响应字段名以 `gptr_service/client.py` 与 `gptr_service/api/routes.py` 执行期核实为准【执行期验证】**（编制时仅核实 `submit` 内部持有 task id 但只 return report，见 §1.2），禁止编造字段；若真实响应确无可用 id，meta 中 `gptr_task_id=""` 并以测试锁定该事实、在 Step 14 评审说明。旧 `submit()` 签名与「只返回 report 字符串」的行为保持不变（内部可委托 `submit_with_meta`）。
       - `test_layer_run_identity_from_gptr_meta_*`：fake `GptrSubResearchPort` 返回固定 `(report, meta)`，断言适配层把 id 写入 `LayerRunPlan.gptr_task_id/gptr_session_id` 与该层 `call_site="gptr_main"` record（与 Step 8 外键贯穿断言衔接，不重复矩阵测试）。
       - 条件 G3-ITER（**仅当** `$EVD\phase3_g0_decision.md` 中 G3-ITER=APPROVED）：`test_worker_applies_task_max_iterations_*` 沿用 `tests/test_phase2_provider_credential_consistency.py` 顶部 import `gptr_service.core.worker` 的桩方式，用 fake researcher/cfg 捕获任务 config 应用结果，断言 `task.config["max_iterations"]` 被应用到 researcher 配置且任务退出（含异常）后环境/配置恢复；无该键时与 Phase 2 行为逐键一致。**未批准则不写该用例、不改 `gptr_service/core/worker.py`**，并在 `$EVD\green\step9_gptr_adapter.txt` 与 verification §7 记录 `G3_ITER_NOT_APPROVED`。
    2. GREEN：search.py 在 `_gptr_request_config()` 组装结果上做**加法 merge**（`cfg.update(build_gptr_config_overrides(layer_or_matrix))` 或在返回前合并；G 恒为 None 时 merge 空 dict，Phase1/2 请求快照必须零 diff，由 Step 12 与 Phase1 provider 测试锁定）；client.py 仅新增 `submit_with_meta`（该文件属 §4.2 条件白名单：G3-SESSION 为推荐默认做的**离线只读关联**，不涉及真实花费授权、不改服务端协议）。
    3. 本 Step 全部 HTTP/轮询以 fake/monkeypatch 注入；不得运行 Step 15 的真实冒烟，不得启动真实 GPTR 服务（若既有测试有本地服务自启桩，保持其 fake 性质）。
  - verify（RED 在实现前先跑并 Tee 到 `red\step9_gptr_adapter.txt`；`-k` 无匹配导致 pytest 退出码 5 属预期 RED 原始证据，须保留）：

```powershell
$env:PYTHONIOENCODING='utf-8'; $env:PYTHONDONTWRITEBYTECODE='1'
$WT='C:\deepsearch\worktrees\provider-unification'; $EVD='C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218'
Set-Location $WT
python -m pytest tests/test_phase3_engine_wiring.py -q -k "gptr_override or submit_with_meta or gptr_identity or worker_max_iter" 2>&1 | Tee-Object -FilePath "$EVD\green\step9_gptr_adapter.txt" | Select-Object -Last 4
```

  - 完成标准：旧 `submit()` 返回类型不变；G=None 下 `_gptr_request_config()` 输出与 Phase 2 完全一致（Phase1 provider/key 路由测试全绿）；worker.py 在无 G3-ITER 批准时不出现在 `git diff`（Step 13 卫生核对）；不新增第 10 个 `test_phase3_*.py` 文件（本 Step 用例并入 `test_phase3_engine_wiring.py`；若执行期认定必须改 `tests/test_third_round_gptr.py`，因该文件虽在 BASELINE_21 但未列入 §4.2 Phase3 修改清单，须按 §4.3 先在评审门申请，不得自行扩面）。
  - rollback：手动反删 search.py 中 `# [Phase3]` override/merge hunk、client.py 的 `submit_with_meta`（若启用）与对应测试函数；worker.py 若经批准修改，仅手动反删 Phase3 hunk——**该文件含 Phase 1 hunk，严禁 `git restore/checkout` 整文件还原**。

### Step 10：engine 薄接线、「功能开关 + 花费确认」双守卫与默认 off 行为保持硬门

- [x] **Step 10: 实现 `_maybe_run_ultra_depth` 唯一前置 guard 与桌面 ports 适配，用 `tests/test_phase3_engine_wiring.py` 余下用例把默认 off 零变化与接管/回退锁定（该文件合计预期 10-14 个测试函数，Step 9 子集 3-5 + 本 Step 7-9；下列为断言点，允许用参数化合并函数数）**
  - action（RED 先行；全部用 fake searcher、tmp TaskStateStore/output、monkeypatch 记忆库与 Meili 写入，禁止真实网络与真实任务目录）：
    1. 先写行为保持/接管用例（可复用 `调研工具/test_engine.py` 与 Phase2 engine 测试的轻量 stub 构造模式；若既有 stub 缺新属性，按执行期 `depth_search`/`_snapshot_pipeline` 实际引用补齐**测试夹具**，不得改产品默认行为）：
       - **默认零变化**：cfg 无 `ultra_depth_mode` 键（缺省）与显式 `"off"` 两组参数化：必须走旧 `depth_search` 主体；fake searcher 记录 `deep_research` 恰好 1 次、`execute_search_batches` 恰好 1 次且 `max_iterations=int(cfg.get("max_iterations",2))` 与 Phase2 一致；任务 artifacts 目录**不**出现 `ultra_depth_plan.json`、`layer_runs*`、`*.events.jsonl` 任何新文件（产物文件集合与基线相同）。
       - **auto 低页数软回退**：`ultra_depth_mode="auto"` + `max_pages=25` → gate `below_threshold_fallback`、guard 返回 None、旧主体调用序列同上；因用户显式配置了 ultra 键，此时允许且必须写**仅含门决策**的 `ultra_depth_plan.json`（`enabled=false`、`outcome=below_threshold_fallback`、gate 估计字段齐全），但不得有 layer 分片/GPTR 放大（§3.9 取舍）。
       - **合格接管（fake ports）**：auto+`max_pages=40` 与 on+页数 None 两组：注入 fake ports 时 guard 返回非 None，旧主体的「单次 GPTR + 旧批次矩阵」路径被跳过（用 `legacy_body_entered` 探针或等价包装计数断言，避免与 port 内部委托的同名调用混淆）；orchestrator 按 Step 8 矩阵执行；tmp artifacts 产出 `ultra_depth_plan.json` + layer 分片（命名按 Step 0 探针：子目录或 `layer_runs__` 平铺）+ 合并 `search_calls.json`；素材经既有 `_append_materials` 进入捕获列表。
       - **花费双守卫（关键安全设计）**：功能开关 `ultra_depth_mode in ("auto","on")` 与一次性花费确认 `spend_confirmed`（编程入口参数；CLI 来源为 Step 11 的 `--confirm-ultra-spend`，**默认 False 且不写入 research_config.json**）分离；未确认时真实 `GptrSubResearchPort` 绑定为 deny 实现，其任意方法被调即抛 `SpendGateBlocked`（异常类型定义在 `shared/orchestration/failures.py`，deny 实现自身零网络）。断言：`on` 但 `spend_confirmed=False` → 捕获 `SpendGateBlocked`、写 `ultra_spend_blocked_fallback` 记录、guard 返回 None 回退旧深度路径（延续 §2.3 软门不阻断原则；回退后的**单次**既有 GPTR 调用属桌面既有产品行为，其授权沿用用户桌面 GPTR 配置，**不属于** Phase 3 三层放大花费，此边界必须写入 verification §6 与 Step 15 授权书）。fake ports 注入的离线测试路径不受 `spend_confirmed` 限制。
       - **防御不阻断**：planner/store/port 装配或 `compile_ultra_plan` 抛任意异常时，guard 必须捕获、写 `ultra_init_error`（含脱敏错误类型/消息，经 `scrub_secret_text`）后返回 None，现有深度搜索继续；不得静默吞异常（artifact/日志至少一处留痕）。
       - **命名与边界**：guard 的启用条件**不得**读取或修改 `v15_mode_forced`（现有 GUI「超深度」radio→V15 语义保持，§1.2）；Step 13 卫生断言 `调研工具/main.py` 不在变更集合；所有新增 engine 代码带 `# [Phase3]` 注释标记。
       - **两调用点同一 guard**：用源码检查或行为测试证明 V15 流水线（`_run_v15_full_pipeline` 内的 `depth_search()` 调用，主检出 call_sites L6450 / worktree 约 L6499）与常规步骤（约 L7283）都收敛到 `depth_search()` 内**唯一前置 guard**（推荐切口：在 `depth_search` 方法体最前端、年份锚定与 `deep_research` 之前插入；若执行期证实该方法前后置耦合使单切口无法满足下游契约，可改为两个调用点分别调用同一 `_maybe_run_ultra_depth`，但两处都必须接、都有测试，并在 verification §3 记录最终切口与原因）。
    2. GREEN：在 `调研工具/engine.py` 内实现 `_maybe_run_ultra_depth(...)`、`_adopt_ultra_depth_result(...)`（或等价的结果回填）与桌面侧 ports 小适配器类/私有方法（`_EngineGptrPort` 委托 `self.searcher.deep_research`/`_research_round`+Step9 meta、`_EngineLocalBatchPort` 委托 `self.searcher.execute_search_batches` 并注入含 `substudy_id/batch_id/layer` 的 ctx、TraceSink 委托 `self._search_tracer`、LayerStore 用 `shared/orchestration/store.py` 并由 engine 注入 tmp/任务 artifacts 路径）；**不新增 §4.2 之外的 `调研工具/ultra_runtime.py`**；若执行期认定必须独立文件，按 §4.3 停止并在 Step 14 评审申请白名单修订。
    3. **接管后的下游契约**：guard 返回非 None 时，必须为后续 `check_plan_coverage`/`auto_supplement_for_gaps`/写作/denoise 提供与旧 `depth_search` 等价的最小状态：原始报告文本（可写合并视图到 `后台调试/L1_raw_report.md` 或在 state 保存等价字段）、`state.search_failure=False`、素材经 `_append_materials` 入池、trace flush；用一个驱动到 `check_plan_coverage` 之前的轻量离线 engine 测试断言 `all_materials`/raw 契约非空（完整 LLM 写作链不要求在单测跑通）。
  - verify（RED 输出先存 `red\step10_engine_wiring.txt`）：

```powershell
$env:PYTHONIOENCODING='utf-8'; $env:PYTHONDONTWRITEBYTECODE='1'
$WT='C:\deepsearch\worktrees\provider-unification'; $EVD='C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218'
Set-Location $WT
python -m pytest tests/test_phase3_engine_wiring.py -q 2>&1 | Tee-Object -FilePath "$EVD\green\step10_engine_wiring.txt" | Select-Object -Last 6
python -m pytest 调研工具/test_engine.py 调研工具/test_guards.py tests/test_search_budget.py tests/test_phase2_search_trace.py tests/test_phase2_decomposition_plan.py tests/test_phase1_provider_unification.py -q 2>&1 | Tee-Object -FilePath "$EVD\green\step10_engine_regression.txt" | Select-Object -Last 4
python -m py_compile 调研工具/engine.py 调研工具/search.py shared/orchestration/runner.py shared/orchestration/store.py
```

  - 完成标准：三条命令 rc=0；默认 off 下既有 engine/search 测试**零修改**全绿——若必须改动 Phase3 两个追加测试文件之外的既有测试才能通过，立即停止，判定为行为回退，按 §7 回滚本 Step hunk 后重新设计；`main.py` 无 diff；`git status --porcelain -uall` 不出现真实任务目录下的 `ultra_depth_plan.json`/`layer_runs`（测试必须使用 tmp_path/monkeypatch 路径）。
  - rollback：手动反删 engine.py 内全部 `# [Phase3]` hunk（guard、结果回填、ports 适配、新增 import）；engine.py 同时含 Phase 1/2 hunk，**严禁整文件 `git restore/checkout`**；删除 `test_phase3_engine_wiring.py` 中本 Step 用例（保留 Step 9 若其独立提交——本 Phase 不 commit，故按 hunk/函数边界手动反删）；运行期 ultra artifact 为纯新增产物，删除测试/任务 artifacts 下 `ultra_depth_plan.json`、`layer_runs*`、`*.events.jsonl` 不影响 `pipeline.json/materials.json/search_calls.json` 基线（若误写真实任务目录，按 §7.3 stop-the-line 报告，不得悄悄删除真实证据）。

### Step 11：CLI/config 加法接口与 `--dry-run` 离线预览（不做 GUI）

- [x] **Step 11: 新建 `tests/test_phase3_cli_config.py`（预期 6-10 个测试函数），在 `cli.py` 与 `research_config.example.json` 做加法；dry-run+ultra 只编译预览、不执行搜索**
  - action（RED 先行）：
    1. 用例（沿用 `tests/test_third_round_cli_packaging.py` 等既有 CLI 测试的 argv/main 调用与 capsys 模式）：
       - `--ultra-depth {off,auto,on}`：缺省时读 cfg `ultra_depth_mode`、再缺省 `off`；非法 choice 由 argparse 退出码 2；
       - `--ultra-template {pano,ent,hybrid}`（默认 `pano`）、`--ultra-granularity {layer,batch,none}`（默认 `layer`）、`--ultra-fail-policy {continue_isolated,fail_fast}`（默认 `continue_isolated`）、`--ultra-resume {skip_completed,rerun_failed,fresh}`（默认 `skip_completed`）、`--ultra-min-pages INT`（默认 40，非整数退出码 2）；
       - `--confirm-ultra-spend` 为 `store_true`、默认 `False`，仅一次性 CLI 语义，**不**写入 example/任何配置文件；
       - `--dry-run` 与 ultra 启用组合：用合成 cfg/最小 DecompositionPlan 驱动 CLI 入口，断言只编译并输出/落 tmp 预览 `ultra_depth_plan.json`（含 gate 决策、`total_layer_runs/total_local_rounds/total_gptr_runs`、`batch_mapping`），runner 执行函数与任何 port 均不被调用（把执行入口 monkeypatch 成「被调即失败」），不发网络；
       - 优先级：CLI 显式值 > cfg 文件值 > 缺省值（参数化三组）；
       - `research_config.example.json` 可被 `json.load` 解析且恰好包含 §3.10 四个示例键：`"ultra_depth_mode": "off"`、`"ultra_min_pages": 40`、`"ultra_template": "pano_three_layer"`、`"ultra_gptr_granularity": "layer"`；不得含任何密钥值或 `confirm` 持久键；
       - 既有 `--mode {regular,deep}`、`--dry-run` 与位置参数行为不回退（解析结果快照/既有 CLI 测试）。
    2. GREEN：`cli.py` 仅加法 argparse 参数与到 cfg dict 的映射（不改既有参数默认与 main 流程；ultra 执行入口在 Step 10 已就位，CLI 只负责把参数传入 cfg/编程入口）；`research_config.example.json` 仅新增四键并保持 JSON 合法（注意相邻键逗号；该文件是 §4.2 白名单内 tracked 示例，**严禁**改 `research_config.json`）；不修改 `调研工具/main.py`。
  - verify（RED 先存 `red\step11_cli_config.txt`）：

```powershell
$env:PYTHONIOENCODING='utf-8'; $env:PYTHONDONTWRITEBYTECODE='1'
$WT='C:\deepsearch\worktrees\provider-unification'; $EVD='C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218'
Set-Location $WT
python -m pytest tests/test_phase3_cli_config.py -q 2>&1 | Tee-Object -FilePath "$EVD\green\step11_cli_config.txt" | Select-Object -Last 4
$cliPkg = Join-Path $WT 'tests\test_third_round_cli_packaging.py'
if (Test-Path $cliPkg) { python -m pytest tests/test_phase3_cli_config.py tests/test_third_round_cli_packaging.py -q 2>&1 | Tee-Object -FilePath "$EVD\green\step11_cli_packaging_regression.txt" | Select-Object -Last 4 } else { Write-Output "STEP11_CLI_PACKAGING_TEST_NOT_FOUND record actual CLI test path in verification" }
python cli.py --help 2>&1 | Select-String -Pattern "ultra-depth|ultra-template|ultra-min-pages" | Tee-Object -FilePath "$EVD\green\step11_help_excerpt.txt"
```

  - 若 `tests/test_third_round_cli_packaging.py` 路径在执行期漂移【执行期验证】，用 `Get-ChildItem "$WT\tests" -Filter *cli*.py` 找实测 CLI 测试文件并在证据/verification 记录实际路径，不得编造；`python cli.py --help` 必须立即退出（argparse 帮助路径不进入任务/网络），若挂起立即停止并按 §7.3 报告。
  - 完成标准：新参数缺省时现有 CLI 命令行行为零变化；`--help` 含全部新参数；无任何真实搜索被触发（dry-run 用例内断言 + 全程离线纪律）。
  - rollback：手动反删 `cli.py` 中 Phase3 参数/cfg 映射 hunk、恢复 `research_config.example.json` 四键（含 JSON 逗号）；删除 `tests/test_phase3_cli_config.py`。

### Step 12：全量回归、JUnit 权威计数与「只增不减」硬门

- [x] **Step 12: cwd=`$WT` 跑全量 `tests 调研工具`，JUnit 落 `$EVD\junit\phase3_full.xml`，与 Step 1 基线 XML 做只增不减断言，并统计 Phase3 新增测试实数**
  - action：
    1. 运行与 Step 1/Phase 2 同口径全量命令（含 `tests 调研工具` 两路径、UTF-8、`PYTHONDONTWRITEBYTECODE=1`），控制台 Tee 到 `$EVD\green\step12_full_regression.txt`，JUnit 写到 `$EVD\junit\phase3_full.xml`（§0 证据结构指定的唯一权威计数源）。
    2. 用内联 Python 同时解析 Step 1 基线 `phase3_step1_baseline.xml` 与 `phase3_full.xml`：硬断言 `failures=0`、`errors=0`、`tests_full >= tests_base`、`skipped_full <= skipped_base`（基线实数为 4，以 Step 1 XML 为准；若新增无书面说明的 skip 即判不合格）；打印 `tests_base/tests_full/delta/skipped_base/skipped_full` 并把结果 Tee/重定向到 `$EVD\reports\step12_junit_compare.txt`。
    3. 用 AST 统计 9 个全新 `tests/test_phase3_*.py` 的测试函数/方法定义数（参数化函数按 1 个定义计），输出 `$EVD\reports\step12_new_test_funcs_ast.txt`；设计预期 9 个新文件合计约 **122-166** 个函数定义（gate 14-18、model+planner 28-36、qmap 12-16、store 14-20、coverage 12-18、orchestrator 26-34、engine_wiring 10-14、cli_config 6-10），加 Step 2/5 在两个 Phase2 文件**追加**的约 9-14 个，全 Phase3 新增约 **130-180 个测试函数/参数化组（预期区间，不是实测承诺）**。
    4. **口径纪律**：130-180 是设计区间（函数/参数化组口径），JUnit `tests` 属性增量是执行实数（参数化展开与 subTest 会使两口径不等）；硬门只有「JUnit tests 只增不减 + 0 failures/errors + skipped 不增」。若 AST 函数总数明显低于区间下限，必须在 verification §2 解释（合并/参数化/文件合并），**严禁为凑数拆分无断言的空测试或复制用例**；若高于上限，如实记录即可。
    5. 对全部新增/修改 `.py` 运行 `python -m py_compile`（完整列表见 verify 块，含两个被追加的 Phase2 测试文件、`gptr_service/client.py` 与三个条件性文件——条件文件即使本轮未修改，仅做语法编译亦不改动源码，可保证任一可选门启用后仍被覆盖；`research_config.example.json` 用 `json.load` 校验）。
    6. loop：全量红时回到对应 Step 修复（每 Step 最多 3 轮），修复后重跑本 Step；**不得修改或删除既有测试断言来变绿**（Step 2/5 明确允许的「向两个 Phase2 文件追加」除外；Step 7 受控词表扩展若要求同步契约枚举测试，只允许加法断言）。
  - verify（可直接复制；预期末行 `PHASE3_STEP12_OK`）：

```powershell
$env:PYTHONIOENCODING='utf-8'; $env:PYTHONDONTWRITEBYTECODE='1'
$WT='C:\deepsearch\worktrees\provider-unification'; $EVD='C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218'
Set-Location $WT
python -m pytest tests 调研工具 -q --junitxml="$EVD\junit\phase3_full.xml" 2>&1 | Tee-Object -FilePath "$EVD\green\step12_full_regression.txt" | Select-Object -Last 6
@'
import xml.etree.ElementTree as ET, pathlib, ast
EVD = pathlib.Path(r"C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218")
def stats(p):
    r = ET.parse(p).getroot(); ss = [r] if r.tag == "testsuite" else r.findall("testsuite")
    return dict(t=sum(int(s.get("tests",0)) for s in ss),
                f=sum(int(s.get("failures",0)) for s in ss),
                e=sum(int(s.get("errors",0)) for s in ss),
                sk=sum(int(s.get("skipped",0)) for s in ss))
base = stats(EVD/"junit"/"phase3_step1_baseline.xml")
full = stats(EVD/"junit"/"phase3_full.xml")
print("STEP12 base=", base, "full=", full, "delta_tests=", full["t"]-base["t"])
assert full["f"] == 0 and full["e"] == 0, (full["f"], full["e"])
assert full["t"] >= base["t"], (full["t"], base["t"])
assert full["sk"] <= base["sk"], ("skipped increased", full["sk"], base["sk"])
wt = pathlib.Path(r"C:\deepsearch\worktrees\provider-unification")
total = 0; lines = []
for f in sorted((wt/"tests").glob("test_phase3_*.py")):
    tree = ast.parse(f.read_text(encoding="utf-8"))
    n = sum(1 for x in tree.body if isinstance(x,(ast.FunctionDef,ast.AsyncFunctionDef)) and x.name.startswith("test_"))
    for c in [x for x in tree.body if isinstance(x, ast.ClassDef)]:
        n += sum(1 for m in c.body if isinstance(m,(ast.FunctionDef,ast.AsyncFunctionDef)) and m.name.startswith("test_"))
    lines.append("%s %d" % (f.name, n)); total += n
(EVD/"reports"/"step12_new_test_funcs_ast.txt").write_text("\n".join(lines+["PHASE3_NEW_FILE_FUNCS=%d" % total]), encoding="utf-8")
print("\n".join(lines)); print("PHASE3_NEW_FILE_FUNCS=", total, "(design soft range 122-166 across 9 new files)")
print("PHASE3_STEP12_OK")
'@ | python - | Tee-Object -FilePath "$EVD\reports\step12_junit_compare.txt"
python -m py_compile shared/orchestration/__init__.py shared/orchestration/gate.py shared/orchestration/model.py shared/orchestration/planner.py shared/orchestration/runner.py shared/orchestration/failures.py shared/orchestration/store.py shared/planning/qmap.py shared/observability/search_trace.py shared/planning/model.py shared/planning/parser.py gptr_service/client.py gptr_service/core/worker.py 调研工具/search.py 调研工具/engine.py 调研工具/deep_scraper.py 调研工具/task_state.py cli.py tests/test_phase2_search_trace.py tests/test_phase2_decomposition_plan.py tests/test_phase3_ultra_gate.py tests/test_phase3_ultra_plan_model.py tests/test_phase3_ultra_planner_matrix.py tests/test_phase3_qmap_batch_mapping.py tests/test_phase3_store_evolution.py tests/test_phase3_trace_coverage.py tests/test_phase3_orchestrator.py tests/test_phase3_engine_wiring.py tests/test_phase3_cli_config.py
python -c "import json,pathlib; p=pathlib.Path(r'C:\deepsearch\worktrees\provider-unification\research_config.example.json'); d=json.loads(p.read_text(encoding='utf-8')); assert d['ultra_depth_mode']=='off' and d['ultra_min_pages']==40; print('STEP12_EXAMPLE_JSON_OK')"
```

  - 完成标准：末行 `PHASE3_STEP12_OK`、py_compile 无输出（rc=0）、example JSON 断言通过；若全量红，证据保留在 `green\step12_full_regression.txt`（Tee 含失败摘要）并回对应 Step，禁止带红进入 Step 13/14。

### Step 13：Phase3 卫生脚本、锁定快照与 `phase3_verification.md`（§1-§8）

- [x] **Step 13: 创建并跑通 `$EVD\scripts\phase3_hygiene_check.py`（末行 `PHASE3_HYGIENE_OK`）、固化 `$EVD\snapshots\phase3_locked_snapshot\`（逐字节校验）、写出八节验证报告**
  - action 1（卫生脚本，镜像 `$P2EVD\scripts\phase2_hygiene_check.py`，仅标准库）：
    1. `HEAD` 必须等于 `14675748dc0c53430c2f879a790e3e4c7b1b69e9`（本 Step 在 Step 16 提交门之前，默认不 commit；若此处 HEAD 已变，立即按 §7.3 停止）。
    2. 集合对账：`BASELINE_21` 直接读 `$P2EVD\phase2_locked_snapshot\whitelist.txt`（断言 21 行）并与脚本内复制的 §4.1 常量互相断言一致；`PHASE3_REQUIRED_NEW` = 8 个新产品文件（`shared/orchestration/{__init__,gate,model,planner,runner,failures,store}.py` + `shared/planning/qmap.py`）+ 9 个 `tests/test_phase3_*.py`；`PHASE3_REQUIRED_MODIFIED_TRACKED` = `cli.py`、`research_config.example.json`、`gptr_service/client.py`（后者对应 G3-SESSION **推荐默认做**的加法；若 G3-SESSION 书面缓办则移入 `ENABLED_OPTIONAL` 关闭集合并在 verification 说明）。
    3. `ENABLED_OPTIONAL` 显式登记四个条件项的实际布尔（默认值：`gptr_service/client.py=True`、`gptr_service/core/worker.py=False`（G3-ITER 未批准）、`调研工具/deep_scraper.py=False`（默认走书面豁免，若 Step 7 做了回调桥接则 True）、`调研工具/task_state.py=False`（默认用平铺 `layer_runs__` 命名））与可选夹具目录（`tests/fixtures/phase3_qmap/*.json` 默认 Step 5 入库 2 个脱敏夹具=True；`tests/fixtures/phase3_snapshots/` 默认用 tmp_path=False）。脚本必须用 `git status --porcelain -uall` 实测校验这些布尔与路径是否存在**一致**（标 True 的必须在 status；标 False 的产品路径必须不在 status），任何 `BASELINE_21 ∪ REQUIRED_NEW ∪ REQUIRED_MODIFIED_TRACKED ∪ 已启用 OPTIONAL ∪ 已登记夹具` 之外的路径一律判失败并打印 `extra=` 列表。
    4. 禁径与密钥：`third_party/**` 无 diff（除非存在单独 G3-VENDOR 授权文件，本计划默认无）；`调研工具/main.py`、`research_config.json`、`.env*`、`*.key` 不得出现在 status；对 `git diff` 全文 + 全部未跟踪 Phase3 新文件跑 Phase 2 同款密钥正则（含 Step 2 修复后的大小写不敏感版本），命中即失败；复制进快照/夹具的内容不得含密钥。
    5. 副产物检查：`$P2EVD\junit\phase3*` 必须不存在（起草期误写事故不得重演）；`$WT` 内不得有误写的 `ultra_depth_plan.json`/`layer_runs`/`*.events.jsonl`（用 `git status -uall` 已能捕获未跟踪项，另对 `$WT\任务状态`、`$WT\output`、`$WT\后台调试` 做一次只读 Test-Path 模式扫描并打印）；所有正式证据只允许写 `$EVD` 与白名单 WT 路径。
    6. 末行打印 `PHASE3_HYGIENE_OK`、`whitelist_total=` 与 `baseline_21/phase3_new/phase3_modified/optional/fixtures` 分项计数，退出码 0；若提供 `PHASE3_POST_COMMIT=1` 开关（Step 16 授权提交后复核用），跳过「BASELINE_21 必须仍在 status」与 HEAD 前缀断言改为打印新 HEAD，但禁径/密钥/副产物断言仍生效。
  - verify 1（正式卫生门；脚本由执行 agent 按上列规格创建于 `$EVD\scripts\phase3_hygiene_check.py`）：

```powershell
$env:PYTHONIOENCODING='utf-8'
$EVD='C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218'
python "$EVD\scripts\phase3_hygiene_check.py" 2>&1 | Tee-Object -FilePath "$EVD\reports\step13_hygiene.txt" | Select-Object -Last 6
```

  - verify 1b（不依赖正式脚本的只读「白名单外路径」备份对账，可直接复制；`extra` 必须为空，`missing` 仅打印供与正式脚本/verification 核对）：

```powershell
$env:PYTHONIOENCODING='utf-8'
@'
import subprocess, pathlib
WT = pathlib.Path(r"C:\deepsearch\worktrees\provider-unification")
P2 = pathlib.Path(r"C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218")
base = [l.strip().replace("\\","/") for l in (P2/"phase2_locked_snapshot"/"whitelist.txt").read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
assert len(base) == 21, len(base)
newprod = ["shared/orchestration/__init__.py","shared/orchestration/gate.py","shared/orchestration/model.py","shared/orchestration/planner.py","shared/orchestration/runner.py","shared/orchestration/failures.py","shared/orchestration/store.py","shared/planning/qmap.py"]
newtests = ["tests/test_phase3_ultra_gate.py","tests/test_phase3_ultra_plan_model.py","tests/test_phase3_ultra_planner_matrix.py","tests/test_phase3_qmap_batch_mapping.py","tests/test_phase3_store_evolution.py","tests/test_phase3_trace_coverage.py","tests/test_phase3_orchestrator.py","tests/test_phase3_engine_wiring.py","tests/test_phase3_cli_config.py"]
modtracked = ["cli.py","research_config.example.json","gptr_service/client.py"]
expected = set(base) | set(newprod) | set(newtests) | set(modtracked)
fx = WT/"tests"/"fixtures"/"phase3_qmap"
if fx.exists():
    expected |= {str(p.relative_to(WT)).replace("\\","/") for p in fx.glob("*.json")}
out = subprocess.run(["git","-C",str(WT),"status","--porcelain","-uall"],capture_output=True,text=True,encoding="utf-8").stdout
actual = set()
for line in out.splitlines():
    p = line[3:].strip().strip('"')
    if " -> " in p: p = p.split(" -> ")[-1].strip('"')
    actual.add(p.replace("\\","/"))
extra = sorted(actual - expected)
print("actual=", len(actual), "expected_default=", len(expected))
print("EXTRA_MUST_BE_EMPTY=", extra)
print("MISSING_REVIEW=", sorted(expected - actual))
assert not extra, ("whitelist violation", extra)
print("PHASE3_STEP13_INLINE_EXTRA_CHECK_OK")
'@ | python - | Tee-Object -FilePath "$EVD\reports\step13_inline_whitelist.txt"
```

  - action 2（锁定快照）：镜像 `$P2EVD\scripts\snapshot_phase2.py` 创建 `$EVD\scripts\snapshot_phase3.py`：把当前 `git status --porcelain -uall` 全部路径（含 `??` 未跟踪新文件，按相对路径复制到 `$EVD\snapshots\phase3_locked_snapshot\files\`，保持目录结构）逐文件复制；写 `whitelist.txt`（实测路径清单）、`git_status.txt`、`head.txt`、`phase3_full.patch`（`git -C $WT diff` 的 tracked 差异；未跟踪新文件不在 patch 内而在 `files\` 副本中，与 Phase2 同构）。
  - verify 2（快照逐字节校验，可直接复制；前提是 action 2 已生成快照）：

```powershell
$env:PYTHONIOENCODING='utf-8'
@'
import pathlib
EVD = pathlib.Path(r"C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218")
WT = pathlib.Path(r"C:\deepsearch\worktrees\provider-unification")
snap = EVD/"snapshots"/"phase3_locked_snapshot"
wl = [l.strip() for l in (snap/"whitelist.txt").read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
bad, missing = [], []
for rel in wl:
    a = (snap/"files"/rel).read_bytes()
    b = WT/rel
    if not b.exists(): missing.append(rel); continue
    if a != b.read_bytes(): bad.append(rel)
assert not missing and not bad, ("missing=%r bad=%r" % (missing, bad))
assert len(wl) >= 40, len(wl)
print("PHASE3_SNAPSHOT_VERIFY_OK files=%d" % len(wl))
'@ | python - | Tee-Object -FilePath "$EVD\snapshots\phase3_snapshot_verify.txt"
```

  - action 3（验证报告）：写 `$EVD\reports\phase3_verification.md`（中文；§0 证据结构指定路径），必须含以下 8 个逐字二级标题（镜像 Phase 2 七节并扩展第 5/8 节）：
    1. `## 1. 执行环境、G3 范围门与 worktree`（逐项记录 G3-MODE/MAP/40P/STORE/SESSION/ITER/COVERAGE/SPEND 的实际决定或「按保守默认执行」、日期、HEAD=14675748、同一堆叠 worktree、全程离线与禁读文件声明）
    2. `## 2. 测试结果（Step 1 基线 vs Step 12 终态 JUnit 实数）`（两个 XML 的 tests/failures/errors/skipped/time；delta；9 个新文件 AST 函数数与两 Phase2 文件追加数；130-180 预期对照；禁止编造）
    3. `## 3. 变更清单与阶段边界`（逐文件；8 新产品+9 新测试+加法修改+条件路径实际启用；`# [Phase3]` hunk 位置；与 Phase1/2 hunk 同文件共存的区分方式；白名单 40+ 路径对账与快照位置；Step 0 快照 21/21 比对结论）
    4. `## 4. 用户六条设计与三层矩阵验收门逐条核对`（③批次/迭代参数归属与双迭代语义；④三层各完整继承同一 B×R 矩阵的测试证据与 `total_*` 整数断言；⑤40 页口径=配置目标页数软门+估计字段不反哺；⑥模式评估结论与 G3-MODE=M2 模板范围；外键 plan/ultra_plan/substudy/batch/call 贯穿与跨产物 join；resume/熔断/失败隔离）
    5. `## 5. Phase 2 评审 §9.5 六项与 Phase 0 九调用点合同处置`（六项逐条：Q-MAP/存储 S3/覆盖三盲区+九调用点/R1R2/SPEND 状态/未决门；引用 `reports/phase3_coverage_matrix.md` 与附录 A；合同 §5 九项埋点能力的落地/缓办映射）
    6. `## 6. 行为保持、离线安全与花费守卫证据`（默认 off 调用/产物零变化；Step 10 回归；无真实 socket/密钥泄漏/禁读文件；`--confirm-ultra-spend` 双守卫与 `ultra_spend_blocked_fallback`；G3-SPEND=BLOCKED 时真实 e2e 未验证的明确声明；Step 15 状态）
    7. `## 7. 已知限制、降级与执行期验证项`（至少：TaskStateStore 子路径探针结论；SearchCallRecord.substudy_id 字段核实结果；client 服务端 id 真实字段名；worker `MAX_ITERATIONS` 分支与 G3-ITER 状态；行号漂移以符号为准；ent/hybrid 模板成熟度；深爬豁免/回调二选一结论；Q-ITER 默认值/形参重命名、Q-SERVICE、D5/final_gap/need_id、token 费用台账、GUI 均未做；崩溃窗口按 §2.4）
    8. `## 8. 未执行事项、Step 15 花费门状态与 Phase 4/5 交接建议`（BLOCKED 真实三层 e2e 与授权所需 run/预算；Phase 4 GapLedger/D5/台账；Phase 5 GUI 控件/文案正名/40 页档位/模板选择器；Q-SERVICE/Q-ITER 后续；给主编排者/用户的下一步决策清单）
  - verify 3：

```powershell
$env:PYTHONIOENCODING='utf-8'
@'
from pathlib import Path
p = Path(r"C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218\reports\phase3_verification.md")
assert p.is_file(), "verification missing"
t = p.read_text(encoding="utf-8")
hs = ["## 1. 执行环境、G3 范围门与 worktree","## 2. 测试结果（Step 1 基线 vs Step 12 终态 JUnit 实数）","## 3. 变更清单与阶段边界","## 4. 用户六条设计与三层矩阵验收门逐条核对","## 5. Phase 2 评审 §9.5 六项与 Phase 0 九调用点合同处置","## 6. 行为保持、离线安全与花费守卫证据","## 7. 已知限制、降级与执行期验证项","## 8. 未执行事项、Step 15 花费门状态与 Phase 4/5 交接建议"]
miss = [h for h in hs if h not in t]
assert not miss, miss
print("phase3 verification ok chars=", len(t))
'@ | python - | Tee-Object -FilePath "$EVD\reports\step13_verification_check.txt"
```

  - 完成标准：三个 verify 全部 rc=0 且分别出现 `PHASE3_HYGIENE_OK`、`PHASE3_SNAPSHOT_VERIFY_OK files=N`、`phase3 verification ok chars=N`；证据全部在 `$EVD`（卫生脚本/快照/报告本身），WT 内只允许白名单产品/测试改动。

### Step 14：独立评审、修复复审与 G3-REVIEW 门

- [x] **Step 14: 执行 agent 产出评审包；主编排者另起未参与实现的评审子 agent 出 code_review；P0/P1 修复→复审→decision，未闭环不得进入 Step 16 签字**
  - action：
    1. 评审包 `$EVD\review\phase3_review_packet.md`（中文；章节组织镜像 `$P2EVD\phase2_review_packet.md`；执行 agent 只汇总证据，不写自评结论）：①范围门与 G3 实际采用/保守默认状态、HEAD、同一堆叠 worktree、全程离线与禁读文件声明；②`git diff --stat`、白名单路径集合、新文件清单与 `# [Phase3]` hunk/符号索引；③Step 1 基线 vs Step 12 JUnit 实数、9 个新文件 AST 函数数与两 Phase2 文件追加数、新增测试清单；④Step 13 卫生/快照/verification 三个 OK 与 `phase3_snapshot_verify.txt`；⑤用户六条设计、§3.4 矩阵整数断言、§2.3 40 页口径的「验收点→测试名→证据文件」索引；⑥Phase 2 §9.5 六项闭合表、`reports/phase3_coverage_matrix.md` 与附录 A 九调用点矩阵；⑦默认 off 行为保持、双守卫与 Step 15 状态；⑧§7 回滚索引与全部【执行期验证】项的实测结论；⑨评审轮次与修复记录（若有）。
    2. 独立评审：主编排者**另起一个未参与本 Phase 实现的评审子 agent**（执行 agent 不得自审），输入本计划、评审包、`$P2EVD\phase2_code_review.md` 及只读 worktree/`$EVD`/`$P2EVD`/Phase 0 证据（同样禁读 `research_config.json`/`.env*`/`*.key`，禁联网、禁 git 写），产出 `$EVD\review\phase3_code_review.md`：首行含 `VERDICT: APPROVED | APPROVED_WITH_FOLLOWUPS | CHANGES_REQUESTED | BLOCKED`；问题按 P0（行为回退、密钥泄漏、白名单越界、证据造假、未授权花费）/P1（验收门缺失、矩阵语义错误、外键断裂、测试无有效断言）/P2/P3 分级，每条给 `文件:符号`（行号可能漂移，以符号为准）、Symptom→Source→Consequence→Remedy、对应计划 Step/章节与建议测试名；并对 §9.5 六项、九调用点覆盖、130-180 区间内是否存在空测试/重复凑数、默认门选择（M2/S3/SESSION/双守卫/SPEND）逐项给「闭合/未闭合/缓办合理」判定。
    3. 修复轮（仅当 `CHANGES_REQUESTED`；P0/P1 必须闭环）：执行 agent 在 §4 白名单内按 TDD 修复（先 RED 后 GREEN），每轮：①定向跑相关测试文件；②**第一轮修复前**先 `Copy-Item "$EVD\junit\phase3_full.xml" "$EVD\junit\phase3_full_prereview.xml"` 留存评审前权威结果，随后按 Step 12 原命令重跑全量并刷新 `phase3_full.xml`（该文件始终对应当前最新候选代码），同轮另存 `--junitxml="$EVD\junit\phase3_post_review_rN.xml"` 轮次证据；③重跑 Step 13 卫生脚本；快照先写到 `$EVD\snapshots\phase3_locked_snapshot_rN\`，最终轮再重刷正式 `phase3_locked_snapshot\` 并复跑字节校验；④写 `$EVD\review\phase3_review_fixes_rN.md`（逐条问题→修复 hunk/符号→新增或修改测试→证据路径）。
    4. 复审与决策：评审 agent（或主编排者指定的复审 agent）产出 `$EVD\review\phase3_review_recheck.md`（逐条 P0/P1 复核 `已修复/未修复/不采纳（理由）` 与最终 VERDICT）；主编排者据复审写 `$EVD\review\phase3_review_decision.md`（镜像 `$P2EVD\phase2_review_decision.md`）：最终结论、G3-REVIEW 状态、是否允许进入 Step 15（若已有 G3-SPEND 授权）与 Step 16 最终门、遗留 follow-up 的 Phase 4/5 归属、G3-COMMIT 建议（默认继续不提交）。
  - verify（可直接复制；预期 `PHASE3_STEP14_REVIEW_GATE_OK`）：

```powershell
$env:PYTHONIOENCODING='utf-8'
$EVD='C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218'
@'
from pathlib import Path
EVD = Path(r"C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218")
rv = EVD/"review"
need = ["phase3_review_packet.md","phase3_code_review.md","phase3_review_decision.md"]
missing = [n for n in need if not (rv/n).is_file()]
assert not missing, ("missing review artifacts", missing)
cr = (rv/"phase3_code_review.md").read_text(encoding="utf-8")
assert "14675748" in cr, "review must pin baseline HEAD"
assert "VERDICT" in cr.upper(), "review needs a VERDICT line"
dec = (rv/"phase3_review_decision.md").read_text(encoding="utf-8")
assert any(k in dec for k in ["APPROVED", "批准", "CHANGES_REQUESTED", "不批准"]), "decision needs a conclusion"
if "CHANGES_REQUESTED" in cr or "CHANGES_REQUESTED" in dec:
    assert (rv/"phase3_review_recheck.md").is_file(), "recheck required after CHANGES_REQUESTED"
print("PHASE3_STEP14_REVIEW_GATE_OK")
'@ | python - | Tee-Object -FilePath "$EVD\review\step14_review_gate_check.txt"
```

  - 完成标准：decision 为 `APPROVED` 或 `APPROVED_WITH_FOLLOWUPS`；`CHANGES_REQUESTED`/`BLOCKED` 未闭环前不得进入 Step 16 最终签字（Step 15 仅在已有书面授权时可并行，默认仍 BLOCKED）；评审产物只写 `$EVD\review`，不得借评审自行扩白名单。
  - rollback：评审问题按对应 Step 的 rollback/TDD 纪律修复；任何修复若需 §4 之外的新路径，必须先在 `phase3_review_decision.md` 登记、同步 Step 13 卫生集合与本计划白名单（计划修订需主编排者同意），否则按 §7.3 停止。

### Step 15：G3-SPEND 真实三层冒烟门（默认 BLOCKED；无书面授权零真实请求）

- [x] **Step 15: 无授权则落 `BLOCKED_BY_G3_SPEND.md` 并保持零真实请求；仅当 `phase3_g0_decision.md` 与 `spend\authorization.md` 双 APPROVED 且六要素齐全时，按授权矩阵执行离线后的首次真实冒烟**
  - action A（默认分支：无授权书或未 APPROVED）：
    1. 写 `$EVD\spend\BLOCKED_BY_G3_SPEND.md`（中文）：明确「Phase 3 离线工程与测试已完成，但真实三层 GPTR 端到端未执行、未验证，不得对外宣称真实 e2e 可用」；列申请授权所需六要素（镜像 §2.8：①最大 GPTR run 数——推荐路线 A=**3 run**（单任务 pano 三层各 1 个 GPTR run，样本推荐 fixed_task 深度组 40 页档 EVAL-05/10/17/19 之一或用户书面指定的 ≤1 个任务），可选路线 B 对照使总 run **≤9**；②预算上限（双币种实际数额，计划不臆造单价，0.8 美元/会话仅估算字段）；③key 来源（沿用 Phase 1/2 边界，Phase 1 进程内读 key 授权不延伸；如需进程内读 `research_config.json` 或由环境/UI 提供 key 须逐次写明）；④允许的 provider 与任务样本；⑤时间窗与熔断（超 run 数、超预算、连续 2 个层失败即停）；⑥证据要求（脱敏请求配置、task/session id、耗时、token/费用或 `not_recorded`、报告产物））；并说明运行时代码闸门 `--confirm-ultra-spend`/`spend_confirmed`（§3.10）与实施授权书是两个独立条件。
    2. 不启动真实 GPTR 服务、不发真实请求；运行 verify 块走 BLOCKED 分支。
  - action B（仅授权分支；执行前逐项核对授权书，任一缺失/超界即退回 action A 并上报，不得「先跑后补」）：
    1. 内联校验 `authorization.md` 含 `G3-SPEND=APPROVED`、`max_runs<=9`、预算数值、`key_source`、`sample`、`abort` 六要素，且 `phase3_g0_decision.md` 同步记载 G3-SPEND=APPROVED。
    2. 按授权矩阵运行：真实启动/调用命令以授权书结合执行期 `gptr_service` 文档具体化（**本计划不提供一键花钱命令**）；在主编排者/用户可观测下运行，逐 run 落 `$EVD\spend\runs\<UTC时间戳>\`：脱敏请求配置快照、task/session id、started/ended/耗时/状态/错误类型、token 与费用（服务端未给一律写 `not_recorded`，禁止填 0 冒充，合同 §5.6）、每层 `layer_runs` 分片与合并 `search_calls.json`、报告与控制台日志。
    3. 每完成 1 run 立即核对累计 run 数与预算估算；触顶或连续 2 个层失败立即熔断停止（用 StopCommand/任务取消，不得重试绕过）；路线 B 仅在授权明确包含对照时执行。
    4. 冒烟发现缺陷：回对应 Step 走 RED→修复→Step 12 全量→Step 13 重刷→Step 14 复审；**禁止**在 `spend\` 证据脚本里热修产品代码。
    5. 产出 `$EVD\spend\smoke_report.md`：实际 run 矩阵 vs 授权、三层外键 join 抽查（plan/ultra_plan/substudy/batch/call）、40 页门实测、失败/熔断记录、费用实测或 `not_recorded`、真实 e2e 是否达标的结论与遗留问题。
  - verify（可直接复制；脚本自动识别分支。授权分支在真实运行完成后要求 `smoke_report.md`）：

```powershell
$env:PYTHONIOENCODING='utf-8'
$EVD='C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218'
@'
from pathlib import Path
import re
EVD = Path(r"C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218")
sp = EVD/"spend"
auth = sp/"authorization.md"
g0 = EVD/"phase3_g0_decision.md"
decision = g0.read_text(encoding="utf-8") if g0.is_file() else ""
auth_text = auth.read_text(encoding="utf-8") if auth.is_file() else ""
if "G3-SPEND=APPROVED" in decision and "G3-SPEND=APPROVED" in auth_text:
    m = re.search(r"max_runs\s*[:=]\s*(\d+)", auth_text)
    assert m and int(m.group(1)) <= 9, "authorization max_runs missing or >9"
    low = auth_text.lower()
    for key in ["budget", "key_source", "sample", "abort"]:
        assert key in low, ("authorization missing element", key)
    print("PHASE3_STEP15_AUTHORIZED_BRANCH verified; execute action B matrix")
    assert (sp/"smoke_report.md").is_file(), "authorized branch requires spend/smoke_report.md after runs"
    print("PHASE3_STEP15_SMOKE_REPORT_OK")
else:
    block = sp/"BLOCKED_BY_G3_SPEND.md"
    assert block.is_file(), "default branch requires spend/BLOCKED_BY_G3_SPEND.md"
    assert not (sp/"runs").exists(), "spend/runs/ forbidden without G3-SPEND authorization"
    secret = re.compile(r"sk-[A-Za-z0-9]{16,}|Bearer\s+[A-Za-z0-9._-]{16,}", re.IGNORECASE)
    hits = []
    for p in sp.rglob("*"):
        if p.is_file() and p.suffix.lower() in {".md", ".txt", ".json", ".log", ".yaml", ".yml"}:
            if secret.search(p.read_text(encoding="utf-8", errors="ignore")):
                hits.append(str(p))
    assert not hits, ("possible secret material in spend evidence", hits)
    print("PHASE3_STEP15_BLOCKED_OK zero real runs; real three-layer e2e remains unverified")
'@ | python - | Tee-Object -FilePath "$EVD\spend\step15_spend_gate_check.txt"
```

  - 完成标准：二选一——默认分支打印 `PHASE3_STEP15_BLOCKED_OK` 且 BLOCKED 说明齐备、无 `runs\`、无疑似密钥；授权分支打印 `PHASE3_STEP15_SMOKE_REPORT_OK` 且 run/费用不越授权。任何绕过授权的真实请求按 P0 处理并依 §7.3 停止上报。
  - rollback：`spend\` 全部是证据（非产品代码）；若发生误发请求，立即停止、保留全部日志、在评审与最终门如实上报，**不得删除或篡改证据**；产品代码回滚按对应 Step 与 §7 执行。

### Step 16：最终人工门、G3 决策定稿、G3-COMMIT 提交门与 Phase 4/5 交接

- [ ] **Step 16: 汇总定稿 `phase3_g0_decision.md` 与 verification §8 交接；跑最终齐备性核对；G3-COMMIT 默认继续不提交，提交须用户当场明确书面指令**
  - action：
    1. 定稿 `$EVD\phase3_g0_decision.md`（Step 0 仅建骨架或文件缺失时按 §2.9 总表补建；该文件是**用户签字原件，执行 agent 不得代签**）：一张总表逐门列 `门 | 推荐 | 执行实际采用 | 计划门决定或保守默认依据 | 证据路径 | 用户签字/日期`，至少含 G3-MODE（推荐 M2：统一 DecompositionPlan + pano/ent/hybrid 模板）、G3-MAP（路线 A 默认 layer 子研究；路线 B 仅离线编译与授权对照）、G3-40P（配置目标页数 `max_pages`、阈值 40 纯函数软门、出厂默认 off）、G3-STORE（S3：JSON 分片 + JSONL + 合并 `search_calls.json`）、G3-SESSION（`submit_with_meta` 关联，真实 id 字段执行期核实）、G3-ITER（纯函数/加法 merge 就绪、默认不下发、worker 默认不改）、G3-COVERAGE（补两盲区 + 九调用点矩阵 + 深爬书面豁免/可选回调）、G3-SPEND（默认 BLOCKED 或授权冒烟结论）、G3-REVIEW（Step 14 decision 结论与日期）、G3-COMMIT（默认 DEFERRED：继续不 commit）。未取得用户逐项签字的门必须显式写「按保守默认执行」及其影响，**不得**写「用户已批准」。
    2. 最终齐备性：跑 verify 块；勾选本计划 Step 0-15 复选框（Step 15 走 BLOCKED 也勾选并在条目内标注 `BLOCKED_BY_G3_SPEND`），仅剩 Step 16 自身可在用户签字前保持未勾。
    3. 提交门 G3-COMMIT（默认）：**继续不 commit、不 push、不 merge**，HEAD 必须仍为 `14675748dc0c53430c2f879a790e3e4c7b1b69e9`，Phase 1/2/3 路径保持未提交堆叠（与 Phase 1/2 决策一致）。仅当用户在最终门**当场明确书面指令**提交时：只对白名单显式路径执行 `git add`（禁止 `git add -A`/`.`/`*`）、禁止交互式 `-p`；建议提交信息 `feat(phase3): three-layer ultra-depth orchestration with offline gates`，body 列明范围、JUnit 实数与 `$EVD` 证据目录；提交后以 `$env:PHASE3_POST_COMMIT='1'` 复跑 `phase3_hygiene_check.py`（脚本跳过基线 status/HEAD 前缀断言，禁径/密钥/副产物仍生效），把新 HEAD、`git --no-pager status --porcelain -uall` 与提交 hash 写入 `$EVD\review\phase3_commit_record.md`；**不得**自行 push/merge（除非用户另下明确指令）。无提交指令时把 HEAD 复核输出留存并记录 `G3_COMMIT_DEFERRED`。
    4. Phase 4/5 交接（只写入既有 `phase3_verification.md` §8 与 `phase3_g0_decision.md` 末尾，**不新建** Phase 4/5 计划或代码文件）：Phase 4=GapLedger/D5 策略/final_gap 回写验证/`need_id`/token 与桌面 LLM 台账/Q-ITER 默认值与形参重命名/Q-SERVICE；Phase 5=GUI 三模板与 granularity/fail-policy/resume 控件、40 页档位、「超深度」文案与 M2 关系正名（保持 `v15_mode_forced` 不被劫持）、`--confirm-ultra-spend` 的弹窗化；Step 15 BLOCKED 时的真实 e2e 授权待办；全部【执行期验证】项（TaskStateStore 子路径、`SearchCallRecord.substudy_id` 字段、client 服务端 id 字段、worker `MAX_ITERATIONS` 分支、行号漂移）与覆盖矩阵未闭合行（若有）转为后续输入。
  - verify（可直接复制；预期末行 `PHASE3_STEP16_READY_FOR_USER_SIGN_OFF`——表示「可交用户最终签字」，**不**代表用户已批准或已提交）：

```powershell
$env:PYTHONIOENCODING='utf-8'
$WT='C:\deepsearch\worktrees\provider-unification'; $EVD='C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218'
Set-Location $WT
python "$EVD\scripts\phase3_hygiene_check.py" 2>&1 | Tee-Object -FilePath "$EVD\reports\step16_hygiene_final.txt" | Select-Object -Last 3
git rev-parse HEAD | Tee-Object -FilePath "$EVD\review\step16_head.txt"
@'
from pathlib import Path
import re, subprocess
EVD = Path(r"C:\deepsearch\experiment_runs\phase3_three_layer_ultra_depth_20261218")
plan = Path(r"C:\deepsearch\AI-DesktopResearch\docs\plans\2026-12-18-phase-3-three-layer-ultra-depth-workflow.md")
txt = plan.read_text(encoding="utf-8")
unchecked = re.findall(r"- \[ \] \*\*Step (\d+)", txt)
print("UNCHECKED_STEPS=", unchecked)
assert set(unchecked) <= {"16"}, ("steps other than 16 must be checked", unchecked)
required = [
    EVD/"phase3_g0_decision.md", EVD/"reports"/"phase3_verification.md",
    EVD/"review"/"phase3_review_packet.md", EVD/"review"/"phase3_code_review.md",
    EVD/"review"/"phase3_review_decision.md",
    EVD/"snapshots"/"phase3_locked_snapshot"/"whitelist.txt",
    EVD/"snapshots"/"phase3_snapshot_verify.txt",
    EVD/"junit"/"phase3_full.xml",
]
missing = [str(p) for p in required if not p.is_file()]
assert not missing, ("missing final artifacts", missing)
dec = (EVD/"phase3_g0_decision.md").read_text(encoding="utf-8")
for g in ["G3-MODE","G3-MAP","G3-40P","G3-STORE","G3-SESSION","G3-ITER","G3-COVERAGE","G3-SPEND","G3-REVIEW","G3-COMMIT"]:
    assert g in dec, ("g0 decision missing gate", g)
assert (EVD/"spend"/"BLOCKED_BY_G3_SPEND.md").is_file() or (EVD/"spend"/"smoke_report.md").is_file(), "step15 state artifact missing"
head = subprocess.run(["git","-C",r"C:\deepsearch\worktrees\provider-unification","rev-parse","HEAD"],capture_output=True,text=True).stdout.strip()
if (EVD/"review"/"phase3_commit_record.md").is_file():
    print("G3_COMMIT_AUTHORIZED_BRANCH new HEAD=", head)
else:
    assert head == "14675748dc0c53430c2f879a790e3e4c7b1b69e9", ("HEAD moved without phase3_commit_record.md", head)
    print("G3_COMMIT_DEFERRED head unchanged=", head)
print("PHASE3_STEP16_READY_FOR_USER_SIGN_OFF")
'@ | python - | Tee-Object -FilePath "$EVD\review\step16_final_gate_check.txt"
```

  - 完成标准：卫生终态打印 `PHASE3_HYGIENE_OK`；最终核对打印 `PHASE3_STEP16_READY_FOR_USER_SIGN_OFF` 且无 assert；`phase3_g0_decision.md` 十门齐全（未签字项明确标注保守默认）；提交状态与 G3-COMMIT 一致（默认 HEAD 仍为 14675748）；向主编排者/用户返回中文总结：计划与证据路径、JUnit 实数、评审结论、Step 15 状态、未决门与 Phase 4/5 交接。
  - rollback：最终门用户不批准时，按书面意见回到指定 Step 修复并重跑 Step 12-14/16；若已产生提交而用户要求撤销，**不得**自行 `git reset --hard`/`push --force`，须由用户明确授权后以新 `git revert` 提交或用户指定方式处理（见 §7.5）。

---

## 6. 计划自检（起草者 2026-12-18 已完成；本节是起草交付物的一部分。Step 0-16 复选框仍全部保持 `- [ ]`，由执行 agent 施工时按实勾选，起草者不代勾）

### 6.1 结构镜像核对

- frontmatter 七字段（`intent`/`success_criteria`/`risk_level`/`auto_approve`/`branch`/`stacked_worktree`/`evidence_dir`）与 Phase 1/2 计划同构；正文为 §0 执行约定 → §1 事实基线（1.1-1.6）→ §2 用户决策门（2.1-2.9）→ §3 总体设计（3.1-3.10）→ §4 白名单与卫生（4.1-4.3）→ §5 执行 Steps（Step 0-16 共 **17 个**，编号连续）→ §6 自检 → §7 回滚/停止/上报（7.1-7.6）→ 附录 A（A.1-A.3）。Phase 2 计划只有 §6 自检、无独立 §7（回滚散在 §6 与各 Step）；本 Phase 因「21 路径未提交堆叠 + 三层放大花费门 + 提交门」新增 §7 集中索引。
- 正文对第 7 节的前向引用全部由本次新增 §7 闭合：共 **7 个 Step、8 处引用**（以 Step 编号与引文定位；计划后续仅勾选复选框不增行，若有细微行漂移以符号/引文为准）——Step 0 verify 失败分支（「按第 7 节回滚/上报」→§7.1/§7.3）、Step 10 完成标准（「按 §7 回滚本 Step hunk」→§7.1/§7.2）与其 rollback（误写真实任务目录「按 §7.3 stop-the-line 报告」）、Step 11 CLI 打包测试路径漂移分支（「按 §7.3 报告」）、Step 13 卫生 action 1（HEAD 异常「按 §7.3 停止」）、Step 14 rollback（白名单外新路径「按 §7.3 停止」）、Step 15 完成标准（「依 §7.3 停止上报」）及其 rollback（证据保留不删改）、Step 16 rollback（提交后撤销「见 §7.5」）。
- 17 个 Step 节奏：Step 0 边界/骨架（只读+建证据目录）、Step 1 基线 JUnit（只记账不改码）、Step 2 R1/R2 首个 TDD 修复、Step 3 gate 纯函数、Step 4 model+planner、Step 5 qmap+身份透传+跨产物 join、Step 6 store、Step 7 三盲区+九调用点覆盖矩阵、Step 8 runner/failures 核心、Step 9 GPTR 适配/SESSION/ITER 条件项、Step 10 engine 薄接线+双守卫+默认 off 硬门、Step 11 CLI/config 加法+`--dry-run`、Step 12 全量 JUnit 只增不减硬门+AST 统计+py_compile、Step 13 卫生脚本+逐字节快照+八节验证报告、Step 14 独立评审/修复轮/复审 decision、Step 15 G3-SPEND 双分支门、Step 16 十门定稿+齐备性校验+G3-COMMIT+Phase4/5 交接。
- 每个实现 Step 统一为 `- [ ] **Step N: 标题**` + action 编号子项 + 可直接复制的 PowerShell verify 围栏块（变量自含、输出 Tee 落 `$EVD`）+ 完成标准 + rollback；门/证据类 Step（0/1/12/13/14/15/16）按其性质给出校验脚本与预期末行标记，风格镜像 Phase 1/2。

### 6.2 可执行性核对

- 每条 PS 块均在块首自带 `$WT`/`$EVD`（需要时含 `$P2EVD`）字面赋值与 `Set-Location $WT`，不依赖跨 Shell 调用的状态持久；全部按 Windows PowerShell 5.1 语法书写。对可执行代码块检索 `&&`：所有命中均为**禁止使用 `&&` 的说明性文字**（§0 执行约定、§1 事实、§5 引导语及本节自检的元描述句自身），无一处位于可复制执行的命令行；无 bash 语法、无 `Read-Host`/`pause`/交互式 `git add -p`。
- Python 校验一律用单引号 here-string `@'` … `'@ | python -` 内联（单引号定界符阻止 PS 插值，Python 代码内可自由使用双引号与 `$` 无关字符）；所有 `'@` 闭合符均位于行首；证据写入均经 `Tee-Object -FilePath "$EVD\..."`、`Set-Content "$EVD\..."` 或 Python `Path(r"...phase3...").write_text`，无把证据重定向到 WT 产品目录或主检出的命令（Step 0 的 `git status`/`rev-parse` 输出目标均为 `$EVD\reports`）。
- 可对照的预期末行/标记：Step 0 同块顺序打印 `PHASE3_STEP0_SNAPSHOT_OK`→`PHASE3_STEP0_EXTRA_HYGIENE_OK`→`PHASE3_STEP0_OK`、`PHASE3_STEP1_OK`、`PHASE3_STEP12_OK`（+AST 行 `PHASE3_NEW_FILE_FUNCS=`）、`PHASE3_HYGIENE_OK`、`PHASE3_STEP13_INLINE_EXTRA_CHECK_OK`、`PHASE3_SNAPSHOT_VERIFY_OK files=N`、`phase3 verification ok chars=N`、`PHASE3_STEP14_REVIEW_GATE_OK`、`PHASE3_STEP15_BLOCKED_OK`/`PHASE3_STEP15_SMOKE_REPORT_OK`、`PHASE3_STEP16_READY_FOR_USER_SIGN_OFF`；这些是脚本打印的**预期字符串**，不是已发生的实测结果。
- 证据文件名跨 Step 互相对齐：Step 1 `junit\phase3_step1_baseline.xml`、`reports\step1_baseline_console.txt`；Step 12 `junit\phase3_full.xml`（唯一权威计数源）、`green\step12_full_regression.txt`、`reports\step12_junit_compare.txt`、`reports\step12_new_test_funcs_ast.txt`；Step 13 `scripts\phase3_hygiene_check.py`、`scripts\snapshot_phase3.py`、`snapshots\phase3_locked_snapshot\`（`files\`+`whitelist.txt`+`git_status.txt`+`head.txt`+`phase3_full.patch`）、`snapshots\phase3_snapshot_verify.txt`、`reports\phase3_verification.md`（八个逐字二级标题在 Step 13 action 3 列出并由 verify 3 同字符串断言）、`reports\step13_hygiene.txt`/`step13_inline_whitelist.txt`/`step13_verification_check.txt`；Step 14 必备 `review\phase3_review_packet.md`/`phase3_code_review.md`/`phase3_review_decision.md` 三件 + `step14_review_gate_check.txt`（`phase3_review_recheck.md` 与 `review\phase3_review_fixes_rN.md` 仅 CHANGES_REQUESTED 修复轮产生，配套 `junit\phase3_full_prereview.xml`、`junit\phase3_post_review_rN.xml`、`snapshots\phase3_locked_snapshot_rN\`）；Step 15 `spend\BLOCKED_BY_G3_SPEND.md` 或 `spend\authorization.md`+`spend\smoke_report.md`+`spend\step15_spend_gate_check.txt`；Step 16 `review\step16_head.txt`、`review\step16_final_gate_check.txt` 与条件性 `review\phase3_commit_record.md`。§0 证据树（L47-L58）八个子目录 `red/green/junit/scripts/snapshots/reports/review/spend` 与 Step 0 `New-Item -ItemType Directory -Force -Path ...` 八项一一对应。
- 全部测试/脚本命令离线可重复（tmp_path/monkeypatch/依赖注入 fake/合成密钥运行时拼接）；计划不含「一键花钱」命令，Step 15 真实运行命令要求结合授权书与执行期 `gptr_service` 文档具体化。

### 6.3 占位符与标签纪律

- 对 §0-§5 执行正文（设计章节与 Step 0-16）检索 `TODO|TBD|FIXME|待补充|待定` **零命中**；§6/§7/附录中出现的同形词仅为本节说明检索规则时的元描述（例如本句引用的检索词本身），不构成未完成槽位。`占位` 在 §0-§5 共 5 处，均为正常技术语义而非未填槽位（以章节/Step 与引文定位，避免行号漂移）：§0 执行约定第 1 条「损坏 WSL 占位」（说明禁用 bash 的环境事实）、§2.4 S3 方案中的平铺命名示例 `layer_runs__lr_xxx.json`、§3 总体设计中 Phase2 `substudy_ids=['ss_main_01']` 被称为「桌面主研究占位」的历史语义、Step 2 action 4 R1 注意事项「替换占位符」（指脱敏替换串）、Step 3 action 1 先建 `__init__.py`「导出占位」（最小包初始化动作）；§6/§7/附录中的同词为自检元描述或回滚说明。`ud_`/`ss_`/`pb_`/`sc_` 前缀、`lr_<substudy_id>.json`、`<UTC时间戳>`、`lr_xxx` 等尖括号/`xxx` 是 ID 与文件名**格式记法**（同 Phase 2 计划 `<uuid4hex...>`/`<sha1[:8]>` 先例），执行期以真实值替换，不是遗留待填文本。
- 三类证据标签贯穿全文：**【已核实】**=起草会话 Read/Grep/只读 Python/一次只读 pytest 实证并附 文件:行号 或 artifact 路径；**【待决策】**=§2 十门的用户/评审书面决定；**【执行期验证】**=必须由执行 agent 在真实 worktree/测试中确认的事项（行号漂移以符号重定位、`TaskStateStore` 子路径支持、`SearchCallRecord.substudy_id` 是否显式声明、client 服务端 task id 真实响应字段名、worker `MAX_ITERATIONS` 分支、`compile_brief` 生产 `mode` 实参、CLI 打包测试实际路径等）。附录 A 的「WT 实测位置/实测测试名/证据结果」列同属【执行期验证】，由 Step 7 初填、Step 14 闭合，不留无标签空单元格。
- 所有 `- [ ] **Step N` 复选框均为待执行状态，起草者未勾选任何 Step；Step 16 verify 的 Python 断言要求执行期文件中除 Step 16 自身外不存在未勾选项（`assert set(unchecked) <= {"16"}`），与本自检不冲突——本节是起草者自检记录（普通 bullet），不是施工勾选。

### 6.4 数字纪律

- 起草者实测、可溯源的硬数字仅：①基线全量 JUnit `tests=775 failures=0 errors=0 skipped=4`、time≈41.6s（§0.2；JUnit `tests` 属性口径，与 Phase 2 复审 canonical「769 passed/4 skipped/17 warnings/2 subtests passed」及 `<testcase>` 773 元素口径并存，Step 1 以重新落盘的 XML 实数为准）；②Phase2 锁定快照 `whitelist.txt` 21 行（`whitelist_total=21 (phase1_nine=9 + phase2_only=12)`，起草会话复跑 `phase2_hygiene_check.py` 末行 `PHASE2_HYGIENE_OK`）；③§1.3 只读扫描结论：10 个含 `report.md` 真实任务的 `task.json -> config.max_pages` 全为 25、11 个真实 docx 的 `docProps/app.xml` 全为 `Pages=1/Words=0/Characters=0`、10 份 report.md 的 CJK/25 页密度 334-1022 字/页、materials.json 无 page 字段（样本 n=67/42/24）。
- 「9 个新文件 AST 软区间合计约 122-166 个函数定义（gate 14-18、model+planner 28-36、qmap 12-16、store 14-20、coverage 12-18、orchestrator 26-34、engine_wiring 10-14、cli_config 6-10）+ 两 Phase2 文件追加约 9-14 ⇒ 全 Phase3 新增约 **130-180** 测试函数/参数化组」是**设计预期区间，不是实测承诺**（Step 12 action 3/4 与 verify 已编码 AST 统计与口径说明）；参数化展开/subTest 使 JUnit `tests` 增量与 AST 函数数天然不等。硬门只有「JUnit `tests_full >= tests_step1`、failures=0、errors=0、`skipped_full <= skipped_step1`」，严禁为凑区间拆分无断言空测试或复制用例。
- 花费与费用不臆造：`gptr_cost_per_session` 默认 0.8 美元/会话仅是 engine 成本估算字段线索（§2.8），Phase 0 记载「DeepSeek 搜索约 5 元/千次」仅作历史参考；真实双币种预算数额由用户在 Step 15 授权书填写；token/费用服务端未返回时一律写 `not_recorded`（合同 §5 第 6 项、Step 15 action B），禁止填 0 冒充实测。
- **双行号坐标纪律**：§1.2 表与各 Step 内联锚点为 **worktree 堆叠工作区**坐标（含 Phase1/2 未提交 hunk，例如 `depth_search` WT L1320 起、WT `execute_search_batches` L1955/L1431、WT `search_reserved` L1695）；附录 A 与 call_sites.md 为**主检出** `C:\deepsearch\AI-DesktopResearch`（HEAD=`14675748` 的 Phase0 归因基线）坐标（`depth_search` L1271 起、`execute_search_batches` L1816/调用 L1382、`search_reserved` L1635）。两套坐标已在附录 A 抬头显著警告，施工一律以符号名 + WT grep 重定位，并在 verification §3/§7 记录 WT 实测行号。

### 6.5 起草者边界与唯一纪律事故（先例）

- 起草者全程仅写入本计划文件；**未创建 `$EVD`**（八子目录与全部证据由执行 agent 自 Step 0 起创建）、未修改 worktree 或主检出任何产品/测试代码、未做任何 git 写操作、未 commit、未联网、未发起真实 DeepSeek/博查/GPTR 请求、未读取 `research_config.json`/`.env*`/`*.key`（仅读 `research_config.example.json` 这类允许文件的事实在 §1/§3 引用）。
- 唯一一次越界事故：起草早期复跑基线 pytest 时把 JUnit 写到了 `C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\junit\phase3_draft_baseline.xml`（违反「唯一可写文件」）。发现后立即用 DeleteFile 删除该文件，并复核：`$P2EVD\junit` 下无 `phase3*` 残留、`git status --porcelain -uall` 仍恰为 21 行、复跑 `phase2_hygiene_check.py` 仍得 `PHASE2_HYGIENE_OK`。该事故作为负面先例写入 Step 0 额外卫生断言（`Test-Path "$P2EVD\junit\phase3_draft_baseline.xml"` 必须 False、`phase3*` 计数必须 0）、§4.3 卫生脚本副产物检查④与 §7.4。
- 基线数字 775/0/0/4 来自该次已删除 XML 的解析与起草者控制台记录（§0.2 已如实标注「临时 JUnit 曾写入…已立即删除」）；正式权威基线由执行 agent 在 Step 1 重新跑出 `$EVD\junit\phase3_step1_baseline.xml`，起草者不复跑、不替执行 agent 制造证据。起草者未运行 Phase 3 任何新代码（模块/测试尚不存在），未预演 RED 之后步骤。

### 6.6 G3 人工门总表（与 §2.9 同源；Step 16 逐门核对，未签字按「保守默认」列执行并在 `phase3_g0_decision.md` 标注）

| 门 | 推荐 | 未书面签字时的保守默认 | 签字/证据位置 |
| --- | --- | --- | --- |
| G3-MODE | **M2**：统一 DecompositionPlan + 模板/编排策略；pano 完整交付，ent 交付离线编译器+fake 测试，hybrid 仅枚举/显式未启用结果；不做 GUI | 按 M2 执行 pano 主链；ent/hybrid 不接生产 engine 分支；`main.py` 零 diff | `$EVD\phase3_g0_decision.md`（§2.1）；verification §1/§4 |
| G3-MAP | 路线 A=layer 子研究为生产默认；路线 B=batch 仅离线编译 + G3-SPEND 后授权对照；C=none 作关闭对照；Q-MAP 确定性映射与跨产物 join 是评审硬门，照做 | `gptr_granularity` 生产默认 `layer`；batch 不接真实 GPTR；Q-MAP 纯函数、`with_batch_id` 加法、身份 ctx、join 硬门全部执行 | g0（§2.2）；Step 5 证据与 join 硬门；verification §4 |
| G3-40P | 主口径=配置目标页数 `max_pages`，阈值 `ultra_min_pages=40` 纯函数可注入；出厂 `off`；`auto` 未达阈值软回退并写门记录；`on` 强制但仍受花费守卫；报告字数仅 `estimate_only` | 推荐项全部生效（off 默认 + 目标页数 + 软门 + 缺失安全 off） | g0（§2.3）；Step 3；verification §4 |
| G3-STORE | **S3**：层分片 JSON + 每层 JSONL 事件 + 收尾合并兼容 `search_calls.json`（25 条/2.0s/层边界 flush；5MB 或 5000 行轮转保留 5 片；单任务单写者；seed/resume 幂等） | 按 S3 实现离线部分（Phase2 评审准入）；Phase2 两个 artifact 的 schema 与锁定快照不变、新字段全可选；子路径不支持则平铺 `layer_runs__<id>.json` | g0（§2.4）；`reports\step0_artifact_path_probe.txt`；Step 6 |
| G3-SESSION | `submit_with_meta()` 客户端只读关联服务端 task id → `LayerRunPlan.gptr_task_id` 与 `gptr_main` record 的 `gptr_session_id`；不改服务端协议（Q-SERVICE 继续缓办） | 只做加法方法与离线 fake/契约测试；真实响应字段名【执行期验证】，确无 id 则写空串并以测试锁定 | g0（§2.5）；Step 9；verification §7 |
| G3-ITER | 双迭代建模 + `build_gptr_config_overrides` 纯函数/加法 merge 就绪；G 恒 None 时不下发 `max_iterations` 键、Phase1/2 请求快照零 diff；worker 默认不改 | 不改 `gptr_service/core/worker.py`、不真实下发；仅纯函数/fake/空 merge；真实透传随 Step 15 授权探针验证 | g0（§2.6）；Step 9 条件分支（默认关闭，卫生 `ENABLED_OPTIONAL.worker=False`） |
| G3-COVERAGE | 补 `search_reserved`/`search_external` 四出口与 GPTR fallback/`gptr_main` ctx；深爬第二套 SearchManager 默认**书面豁免** + 可选 `trace_sink` 回调；不合并两套管理器 | 前两盲区补埋点照做；深爬走书面豁免并必须在 Step 14 取得独立评审签字；矩阵「补埋点或豁免」二选一不允许悬置 | g0（§2.7）；`reports\phase3_coverage_matrix.md`；附录 A；Step 14 |
| G3-SPEND | 默认 **BLOCKED**；授权探针推荐路线 A=3 run（单任务 pano 三层各 1 GPTR run），含路线 B 对照总 run **≤9**；授权书六要素（run 上限/双币种预算/key 来源/provider 与样本≤1 任务/时间窗与连续 2 层失败熔断/证据要求） | 零真实请求；落 `spend\BLOCKED_BY_G3_SPEND.md`；Phase 3 不得宣称真实端到端可用 | g0 与 `spend\authorization.md` 双 `G3-SPEND=APPROVED`；Step 15 |
| G3-REVIEW | Step 14 由主编排者**另起未参与实现的评审子 agent** 出 `VERDICT`；P0/P1 必须修复→复审→`phase3_review_decision.md` | 流程门不可豁免：无 APPROVED/APPROVED_WITH_FOLLOWUPS decision 不得进入 Step 16 最终签字 | `$EVD\review\` 评审四件；`step14_review_gate_check.txt` |
| G3-COMMIT | 默认 **DEFERRED**：继续不 commit/push/merge，HEAD 保持 `14675748dc0c53430c2f879a790e3e4c7b1b69e9` | 不提交；Step 16 留存 `step16_head.txt` 与 `G3_COMMIT_DEFERRED`；仅用户当场书面指令后按 §7.5 显式路径提交 | g0；`review\step16_head.txt`；授权提交时 `review\phase3_commit_record.md` |

### 6.7 自检结论与残留风险

- 起草者结论：本计划已达到「执行 agent 可从 Step 0 顺序施工至 Step 16」的可执行粒度——每个行为 Step 具备 RED/GREEN 路径、可直接复制的 verify 块、完成标准与逐 Step 回滚索引（§7.2）；事实性陈述均带 文件:行号 或 artifact 路径，未决项全部收敛到 §2 十门与显式【执行期验证】清单；默认路径满足「行为零变化（off 时调用次数/参数/产物集合不变）+ 不花钱（双守卫 + G3-SPEND BLOCKED）+ 可回滚（hunk 级手动反向 + 全新文件删除 + 证据目录隔离）」三原则。
- 主要残留风险（执行期须如实记账，计划文本不预先消除）：①**真实三层 e2e 在 G3-SPEND BLOCKED 下完全未验证**，离线 fake 不能证明 GPTR 服务端全局 `asyncio.Lock` 串行墙钟、真实 token/账单与三层产物质量，且合同原则 3 明确单次真实 e2e 也不足以支撑质量/稳定性结论；②worktree 行号相对主检出已因 Phase1/2 堆叠漂移，附录 A 主检出坐标仅作符号索引，施工以 WT grep 重定位为准；③若干【执行期验证】事实（TaskStateStore 子路径、`SearchCallRecord.substudy_id` 显式字段、client 服务端 id 字段名、worker `MAX_ITERATIONS` 分支、行号漂移、`compile_brief` mode 实参）若与计划假设不符，按对应 Step 的「最小等价调整 + verification 记录」处理，凡涉及 §4 白名单扩张或 schema 变更必须停在 Step 14 评审门/计划修订，不得自行扩面；④130-180 为设计预期而非承诺，JUnit 实数与 AST 函数数口径不等，禁止凑数；⑤Phase 1/2/3 共 21+N 路径长期未提交堆叠，回滚只能按 hunk/函数边界手动反向（§7.1/§7.2），任何整文件 git 还原/checkout/reset 都会永久误伤前两阶段未提交成果。

---

## 7. 回滚、停止与上报（执行 agent 与评审子 agent 共用；本节闭合 Step 0/10/11/13/14/15/16 对第 7 节的全部前向引用）

### 7.1 总原则：禁止整文件 git 还原，按 hunk/文件/证据三层回滚

- 基线 21 路径（§4.1）承载 Phase 1 九路径 + Phase 2 十二路径的**未提交**成果，Phase 3 继续在同一 worktree 堆叠。任何 `git checkout -- <file>`、`git restore <file>`、`git reset --hard`、`git clean -fd`（针对白名单目录）在无提交可恢复时都会永久销毁 Phase 1/2 hunk，**全程禁止**；Step 0 快照比对失败时同样禁止自行 restore，只准按 §7.3 停止上报。
- **修改类文件**（§4.2「修改」与「条件性修改」中的 tracked 文件）回滚 = 按 `# [Phase3]` 注释标记与函数边界，用 Edit 手动反向删除本 Phase 引入的 hunk、import、参数与测试追加；反向编辑后必须复跑受影响测试文件与 `python -m py_compile`，确认 Phase1/2 既有断言全绿。典型高共存文件：`调研工具/engine.py`、`调研工具/search.py`、`shared/observability/search_trace.py`、`shared/planning/model.py`、`shared/planning/parser.py`、`gptr_service/core/worker.py`（均含 Phase1/2 hunk，严禁整文件还原）。
- **全新文件**（§4.2「新增」8 个产品文件、9 个 `tests/test_phase3_*.py`、`tests/fixtures/phase3_qmap/` 夹具、`$EVD` 内脚本与证据）回滚 = 由执行 agent 用 DeleteFile 删除（起草者不操作删除）；删除测试文件后按 Step 12 口径重跑全量确认收集与计数。
- **证据目录**：`$EVD` 是 Phase 3 专属目录，单 Step 回滚时其 `red/green` 输出可保留作审计轨迹，也可在报告说明后删除重跑；但 `phase3_g0_decision.md`、`review/phase3_review_decision.md`、`spend/authorization.md`（若有）、`snapshots/`（含 `phase3_locked_snapshot_rN/`）、`junit/phase3_full.xml`、`junit/phase3_full_prereview.xml`、`junit/phase3_post_review_rN.xml` 属于门/审计证据，**不得**为让校验通过而删除、覆盖或手改 XML；重跑产生新轮次文件，不销毁旧轮次。
- **运行期误写真实任务目录**（`$WT\任务状态\`、`$WT\output\`、`$WT\后台调试\`、`C:\deepsearch\experiment_runs\` 下非 `$EVD` 目录、`C:\deepsearch\baseline_runs\`）的产物按 §7.4 处理，不得悄悄删除。

### 7.2 逐 Step 回滚索引

| Step | Phase 3 主要产物 | 回滚动作（手动；tracked 文件禁整文件 git 还原） |
| --- | --- | --- |
| 0 | `$EVD` 八子目录；`reports/step0_boundary.txt`、`step0_git_status.txt`、`step0_head.txt`、`step0_phase2_hygiene.txt`、`step0_artifact_path_probe.txt` | 纯只读证据/空目录，可整目录删除后重跑 Step 0；对 WT 零修改。若 21/21 快照不一致或 Phase2 卫生非 OK，禁止任何还原，按 §7.3-5 上报 |
| 1 | `junit/phase3_step1_baseline.xml`、`reports/step1_baseline_console.txt` | 纯证据，删除两文件即可（Step 1 不改码）；基线红按 Step 1 loop 先排查环境（`PYTHONDONTWRITEBYTECODE`、TEMP、UTF-8），无法解释则停止上报 |
| 2 | 两 Phase2 测试文件追加的 R1/R2 用例；`search_trace.py` 两个密钥正则的 `re.IGNORECASE` flags hunk；`model.py` `infer_layer` 入口 `replace("**","")` hunk | 先删追加测试函数/参数化，再手动反删两个产品 hunk；复跑 `tests/test_phase2_search_trace.py tests/test_phase2_decomposition_plan.py tests/test_phase1_provider_unification.py` 确认回到 Phase2 绿；注意 R1 仅两个密钥 pattern 加标志，反删时勿动其他规则 |
| 3 | `shared/orchestration/gate.py`、`tests/test_phase3_ultra_gate.py`、`shared/orchestration/__init__.py`（最小导出） | DeleteFile 两个主文件；若 `__init__.py` 为本 Step 新建且尚无 Step 4+ 内容可一并删除，否则仅反删 gate 相关导出行 |
| 4 | `shared/orchestration/model.py`、`planner.py`、`tests/test_phase3_ultra_plan_model.py`、`tests/test_phase3_ultra_planner_matrix.py` | DeleteFile 四文件；同步反删 `__init__.py` 中仅服务这些模块的导出行 |
| 5 | `shared/planning/qmap.py`、`tests/test_phase3_qmap_batch_mapping.py`、`tests/fixtures/phase3_qmap/*.json`（默认 2 个脱敏夹具）；`parser.py` 的 `with_batch_id=False` 加法参数与 `batch_id/layer` 输出键；engine/search 身份透传 ctx hunk；两 Phase2 测试文件追加的 join/`with_batch_id` 用例 | 删新文件与夹具目录；parser 手动反删加法参数/键并复跑 Phase2 快照测试（旧输出须逐字节不变）；engine/search 按 `# [Phase3]` 反删身份注入与 ctx；删追加测试。Q-MAP 是 §9.5 评审硬门，整体回滚须在评审记录说明原因 |
| 6 | `shared/orchestration/store.py`、`tests/test_phase3_store_evolution.py`；可能放在 `search_trace.py` 的 `seed_from_jsonl` 加法 | DeleteFile 两文件；若 `seed_from_jsonl` 加在 `search_trace.py`，仅反删该函数/hunk，保留 Step 2 的 R1 修复（除非联合回滚 Step 2） |
| 7 | `tests/test_phase3_trace_coverage.py`、`$EVD/reports/phase3_coverage_matrix.md`；`search.py` 的 reserved/external/fallback/`gptr_main` 埋点与 phase 受控词表加法；可选 `deep_scraper.py` 的 `trace_sink` 回调；契约/枚举测试的加法断言 | 删测试文件；矩阵是 Step 14 评审输入，若已被评审包引用，回滚须在评审/decision 留痕；search.py/deep_scraper.py 按 `# [Phase3]` 手动反删；仅当产品词表一并移除时才反删同步的契约枚举加法。深爬若走书面豁免则本无产品 hunk，只需保留/修订豁免说明 |
| 8 | `shared/orchestration/runner.py`、`failures.py`、`tests/test_phase3_orchestrator.py` | DeleteFile 三文件；若 `failures.py` 的 `SpendGateBlocked` 已被 Step 10 引用，按 Step 8+10 联合回滚（先反删 Step 10 引用方） |
| 9 | `tests/test_phase3_engine_wiring.py` 中 Step 9 子集（`gptr_override`/`submit_with_meta`/`gptr_identity`/`worker_max_iter` 关键字）；`search.py` 的 `build_gptr_config_overrides` 与加法 merge hunk；`gptr_service/client.py` 的 `submit_with_meta` 新方法；仅 G3-ITER 批准时的 `worker.py` max_iterations 分支 | 按函数边界删 Step 9 用例；search.py 仅反删 Phase3 hunk（保留 Phase1 provider/key 路由 hunk）；client.py 是既有 tracked 文件，只能 Edit 反删新增方法（不可 DeleteFile）；worker.py 含 Phase 1 hunk，严禁整文件还原，仅反删 Phase3 条件分支 |
| 10 | `engine.py` 的 `_maybe_run_ultra_depth`、结果回填、桌面 ports 适配、新增 import 等全部 `# [Phase3]` hunk；`test_phase3_engine_wiring.py` 的 Step 10 子集；测试在 tmp_path 产生的 artifact | engine.py 手动反删全部 Phase3 hunk（该文件同时含 Phase1/2 hunk，严禁 `git restore/checkout`）；删 Step10 测试函数（保留 Step9 子集或按联合回滚）；tmp 产物随 pytest 临时目录清除；误写真实任务目录的 ultra artifact 按 §7.4 处置；回滚后必须复跑 Step 10 verify 的三条命令与默认 off 零变化断言 |
| 11 | `tests/test_phase3_cli_config.py`；`cli.py` 的 argparse 参数/cfg 映射 hunk；`research_config.example.json` 四个示例键 | 删测试文件；cli.py 手动反删参数与映射（恢复既有参数与 main 流程）；example JSON 反删四键并恢复相邻逗号，以 `python -c "import json;json.load(...)"` 验证合法；`main.py` 本应零 diff，若发现 diff 按 §7.3-1 停止 |
| 12 | `junit/phase3_full.xml`、`green/step12_full_regression.txt`、`reports/step12_junit_compare.txt`、`reports/step12_new_test_funcs_ast.txt` | 无独立产品改动；全量红时按失败归属回 Step 2-11 修复（每 Step 修复循环最多 3 轮）后重跑本 Step；不得手改 JUnit/控制台证据 |
| 13 | `scripts/phase3_hygiene_check.py`、`scripts/snapshot_phase3.py`、`snapshots/phase3_locked_snapshot/`、`reports/phase3_verification.md`、`reports/step13_*.txt` | 均在 `$EVD`，可删除后按 Step 13 重建；**禁止**用快照 `files/` 副本反向覆盖 WT（那等同未授权整文件还原，会覆盖 Phase3 之后的修复）；卫生脚本规格变更须同步 §4.3 与 Step 13 正文 |
| 14 | `review/phase3_review_packet.md`、`phase3_code_review.md`、`phase3_review_recheck.md`、`phase3_review_decision.md`、`phase3_review_fixes_rN.md`、`step14_review_gate_check.txt`；修复轮代码与 `junit/phase3_post_review_rN.xml`、`snapshots/phase3_locked_snapshot_rN/` | 评审证据保留不删；评审修复代码按其所属 Step 行回滚。若用户在 CHANGES_REQUESTED 后决定终止 Phase 3，建议按 Step 11→10→9→…→2 反向回滚全部代码/新文件，每批回滚后跑 Step 12 同口径全量，最终回到 Step 1 基线实数（预期 775/0/0/4），并复跑 Phase2 卫生 `PHASE2_HYGIENE_OK` 与 Step 0 的 21/21 快照比对 |
| 15 | `spend/` 全部（`BLOCKED_BY_G3_SPEND.md` 或 `authorization.md`、`runs/`、`smoke_report.md`、`step15_spend_gate_check.txt`） | 证据类不回滚；若发生误发真实请求，按 §7.3-3 P0 停止并保留全部日志与 `runs/`（意外产物也不得删除/篡改），产品代码按对应 Step 回滚；授权书撤回须用户书面作出并在 g0 文件留痕 |
| 16 | `phase3_g0_decision.md` 定稿、`review/step16_head.txt`、`review/step16_final_gate_check.txt`、条件性 `review/phase3_commit_record.md` 与真实 git 提交 | 未提交时，定稿修改须依用户书面意见；已产生提交的撤销只走 §7.5（新 `git revert`），禁止 `reset --hard`/force push；Step 16 勾选状态按实际完成与用户签字处理，执行 agent 不代签 |

### 7.3 stop-the-line 条件与上报路径

出现下列任一情况，**立即停止后续 Step**，保留现场（不重跑绕过、不重试扩权、不删除日志），并在 `$EVD\reports\stop_the_line_step<N>_<简短原因>.md` 记录：触发条件、执行命令与时间、关键输出/证据路径、是否涉及花费/密钥/HEAD 变化、建议的下一步；若发生在 Step 0 创建 `$EVD` 骨架之前，则不创建任何计划外文件，直接在返回主编排者/用户的消息中完整说明并等待指令：

1. **白名单越界**：Step 13 卫生 `EXTRA_MUST_BE_EMPTY` 非空、`git status --porcelain -uall` 出现 §4.1/§4.2 与已登记 `ENABLED_OPTIONAL`/夹具之外的路径；或实现中发现必须新增 §4 外产品路径/新模块文件（先停，经主编排者同意、修订本计划与卫生集合后才可继续；Step 14 修复若需新路径同此，见 Step 14 rollback）。
2. **密钥或禁读事件**：卫生密钥扫描命中、证据/快照/夹具中发现疑似真实密钥、误读 `research_config.json`/`.env*`/`*.key`（立即停止引用其内容、不复制进任何证据、不上传/外发，上报主编排者与用户处置；已误写证据的按 §7.4 保留原始件+脱敏展示）。
3. **未授权真实请求/花费**：任何绕过 `--confirm-ultra-spend`/`spend_confirmed` 双守卫或 G3-SPEND 授权的真实 DeepSeek/博查/GPTR 请求、真实启动 GPTR 服务并产生外部费用、Step 15 授权分支超 `max_runs`（硬顶 9）/预算、或连续 2 个层失败未熔断；按 **P0** 处理，用 StopCommand/任务取消停止，保留 `spend/runs/` 与控制台证据，不得「先跑后补」授权。
4. **HEAD 异常移动**：Step 16 提交门之前任何时点 `git rev-parse HEAD` ≠ `14675748dc0c53430c2f879a790e3e4c7b1b69e9`（唯一例外是按 §7.5/Step 16 取得当场书面提交指令后的授权提交分支，此时以 `phase3_commit_record.md` 与 `PHASE3_POST_COMMIT=1` 复核为凭）。
5. **边界基线不一致**：Step 0 锁定快照逐字节比对不是 21/21 完全一致，或 `$P2EVD\scripts\phase2_hygiene_check.py` 未打印 `PHASE2_HYGIENE_OK`（说明 Phase 2 后工作区被外部改动；禁止自行 `git checkout/restore`，先报告主编排者核对外部变更来源）。
6. **测试纪律失败**：Step 12 全量红经归属 Step 最多 3 轮修复仍不绿；发现必须修改/删除既有测试断言才能变绿（Step 2/5 明确允许的**追加**与 Step 7 受控词表的**加法**断言除外）；JUnit 出现无书面说明的新增 skip；Step 14 发现空测试/复制凑数/证据造假（P0/P1）。
7. **快照/报告不一致**：Step 13 逐字节校验出现 `missing`/`bad`；最终快照与最新 `phase3_full.xml`、卫生结果不对应（评审修复轮后未重刷正式快照）；`phase3_verification.md` 八个逐字二级标题缺失。
8. **工具挂起或失控**：`python cli.py --help` 不立即退出（argparse 帮助路径不应进入任务/网络）；全量 pytest 非正常长时间无输出挂起；Step 15 真实 run 超过授权时间窗；本机出现计划外的后台花钱进程。用 StopCommand 终止对应命令并保留输出，不得继续后续 Step。
9. **评审/签字门未闭环**：Step 14 `VERDICT` 为 `CHANGES_REQUESTED`/`BLOCKED` 且 P0/P1 未修复复审，或 `phase3_review_decision.md` 未给出 APPROVED/APPROVED_WITH_FOLLOWUPS；`phase3_g0_decision.md`/`spend/authorization.md` 缺签或被发现代签（执行 agent 不得代签）。

**上报路径与权限边界**：执行 agent → 主编排者（中文摘要 + `$EVD` 证据绝对路径 + 触发的 stop 条款编号）→ 用户（凡涉及 G3 门签字、真实预算/花费、密钥、HEAD/提交/历史撤销、白名单与计划修订、真实 e2e 结论，必须由用户书面决定）。执行 agent 不得自行扩大授权范围、不得替用户/评审子 agent 签字、不得自行 push/merge/发联网请求。

### 7.4 `$EVD` 外误写产物与证据保留

- 总原则：**真实任务目录与历史实验目录中的任何文件都不得由执行 agent 擅自删除或覆盖**——它们可能是 Phase 0/1/2、用户真实运行或其他流程的证据。发现测试/脚本误写到这些位置时，先按 §7.3 停止，记录绝对路径、大小、修改时间与来源命令，在 stop-the-line 报告说明，由主编排者/用户决定保留、复制进 `$EVD` 还是删除。
- 执行 agent 可自行清理的仅限两类：①经 `git status --porcelain -uall` 确认是**本 Phase 测试新建且位于 `$WT` 内**的未跟踪副产物（典型：未正确使用 tmp_path/monkeypatch 而误写的 `ultra_depth_plan.json`、`layer_runs/`、`layer_runs__*`、`*.events.jsonl`），用 DeleteFile 删除，并在对应 Step 证据与卫生报告记录「误写路径→删除」与防再发措施；②`$EVD` 内本 Step 可重建的临时输出（门/审计证据除外，见 §7.1）。
- **起草期先例（已闭环，勿重演）**：起草者误写的 `C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\junit\phase3_draft_baseline.xml`（位于 `$EVD` 之外、`$P2EVD` 之内）由起草者本人立即 DeleteFile 删除，并复核 `$P2EVD\junit\` 无 `phase3*` 残留、`git status` 恰 21 行、Phase2 卫生 `PHASE2_HYGIENE_OK`。Step 0 已把「该固定路径 `Test-Path` 必须为 False、`$P2EVD\junit` 下 `phase3*` 计数必须为 0」编码为额外卫生断言；§4.3 卫生脚本副产物检查④同样锁定。**注意此后手仅适用于「操作者自己刚创建的误写文件」；执行期发现的非本 Step 创建的既有文件不适用，必须走 §7.3 上报。**
- 证据中若发现疑似密钥明文：不删除原始日志（安全/花费审计需要），将原始件保留在 `$EVD` 受控目录并在报告/评审包中仅引用脱敏片段（`sk-***REDACTED***`、`Bearer ***REDACTED***`），同时按 §7.3-2 上报。

### 7.5 G3-COMMIT 提交门与提交后撤销（默认 DEFERRED）

- **默认状态**：Phase 3 全程不 commit、不 push、不 merge；Step 16 verify 硬断言：不存在 `review/phase3_commit_record.md` 时 HEAD 必须仍为 `14675748dc0c53430c2f879a790e3e4c7b1b69e9`，否则按 §7.3-4 停止。
- **仅当**用户在最终门**当场明确书面指令**提交（计划批准时的概括「可以提交」或 G3 门推荐项不等于对 Phase 3 成果的提交指令；指令须覆盖提交范围与提交信息）：
  1. 只对白名单显式路径逐条 `git add <path>`（禁止 `git add -A`/`git add .`/`git add *`/`git add -p`；新增目录可显式列目录路径，但 add 后必须用 `git --no-pager diff --cached --name-only` 复核暂存集合等于预期）；
  2. 建议提交信息 `feat(phase3): three-layer ultra-depth orchestration with offline gates`，body 写明范围、Step 1/12 JUnit 实数（tests/failures/errors/skipped）、`$EVD` 证据目录、G3 各门保守默认与 G3-SPEND 状态；提交前必须向用户书面说明「21 个 Phase1/2 基线未提交路径与 Phase3 改动同处一个工作区」的堆叠事实及本次实际纳入的路径集合；
  3. 提交后以 `$env:PHASE3_POST_COMMIT='1'` 复跑 `python "$EVD\scripts\phase3_hygiene_check.py"`（该开关跳过「BASELINE_21 必须仍在 status」与 HEAD 前缀断言，但禁径/密钥/副产物/`$P2EVD\junit\phase3*` 断言仍生效），并把新 HEAD、`git --no-pager status --porcelain -uall`、提交 hash、显式 add 路径清单、POST_COMMIT 卫生尾部输出写入 `$EVD\review\phase3_commit_record.md`；
  4. **不得**自行 `git push`、创建/合并 MR（除非用户另下明确书面指令；本计划不含远端操作 Step）。
- **提交后撤销**：若用户要求撤销已产生的提交，**禁止** `git reset --hard`、`git push --force`/`--force-with-lease` 或任何重写已推送/共享历史的操作；只能在用户明确授权后以**新的** `git revert <hash>`（或用户书面指定的其他非破坏性方式）处理，revert 仍限定本 Phase 显式路径并把结果追加进 `phase3_commit_record.md`。若提交把 Phase1/2 路径与 Phase3 混在同一 commit（堆叠工作区的现实风险），拆分/撤销方案必须由用户与主编排者书面确认，执行 agent 不得自行 reset 拆分历史。
- 提交后若需继续修复：新改动保持未提交堆叠，重走 Step 12 → Step 13（POST_COMMIT 模式）→ Step 14 复审 → Step 16，并在 `phase3_commit_record.md` 追加轮次；除非用户明确要求，不自行 `git commit --amend`（全局纪律：NEVER amend unless explicitly asked）。

### 7.6 未签字门保守默认汇总（权威细节见 §2.1-§2.9 与 §6.6 总表）

- 行为默认：`ultra_depth_mode=off`（缺省即零新产物、零分支副作用）；`gptr_granularity=layer` 仅离线实现、`batch` 仅 fake 测试；`ultra_min_pages=40` 为纯函数软门、页数缺失安全 off；STORE 按 S3 实现离线部分但不改 Phase2 已锁定 schema/快照；SESSION 仅客户端只读关联；ITER 纯函数与空 merge 就绪、默认不下发、worker 不改；COVERAGE 补两盲区 + 深爬书面豁免（Step 14 签字）；SPEND=BLOCKED 零真实请求；REVIEW 必须经独立评审闭环；COMMIT=DEFERRED 保持 HEAD。
- 保守默认被用户书面决定覆盖时（`phase3_g0_decision.md` 逐项签字；花费另需 `spend/authorization.md` 双 APPROVED），以签字文本为准；执行 agent 必须在 `phase3_verification.md` §1 与 g0 总表同时记录「计划推荐 / 实际采用 / 保守默认或签字依据 / 证据路径」，**不得**把「按保守默认执行」写成「用户已批准推荐项」，也不得代签日期或意见。

---

## 附录 A：九调用点追溯覆盖矩阵模板（Step 7 初填、Step 14 评审闭合；与执行期产物 `$EVD\reports\phase3_coverage_matrix.md` 同源）

> **坐标口径警告（两套行号不可混用）**：本附录「主检出基线行」列由起草者于 2026-12-18 在**主检出** `C:\deepsearch\AI-DesktopResearch`（HEAD=`14675748…`，Phase 0 归因对象；起草会话已逐符号 Grep/Read 复核）取得，与 [call_sites.md](file:///C:/deepsearch/experiment_runs/attribution_20261218/call_sites.md) §6（L172-L196 日志事件标记对照表，文件共 204 行）同一坐标；而 §1.2 表及各 Step 内联锚点是 **worktree** `C:\deepsearch\worktrees\provider-unification` 堆叠 21 个未提交路径后的漂移坐标（典型差：`depth_search` 1271→约 1320、`execute_search_batches` 1816/调用 1382→约 1955/1431、`search_reserved` 1635→约 1695）。执行 agent 在 worktree 施工**必须以符号名重新 Grep 定位**，把 WT 实测位置写入 `phase3_coverage_matrix.md`；禁止把本附录行号直接当作 WT 实测证据，行号漂移本身按【执行期验证】记账。
>
> **两个维度不要混淆**：①A.1 的「九调用点」是 Phase 0 `attribution.md`/`call_sites.md` 归纳的**引擎内搜索/素材调用点代码地图**（7 个 engine 业务环节 + 1 个素材汇聚临界区 + 1 个 search.py 提供方/管理器基础设施组；call_sites.md §6 的 21 行日志标记是其事件级细化，Step 7 须逐行对账）；②A.2 的 C1-C9 是合同 [evaluation_contract.md](file:///C:/deepsearch/experiment_runs/attribution_20261218/evaluation_contract.md) §5（L164-L176）规定的**九项埋点能力**（会话 id、子 query、provider、起止时间、层级/批次/迭代标签、token 费用、search_call_id 全链、final_gap 专项、桌面 LLM 台账）。矩阵「合同项」列以 C1-C9 引用，两维度交叉但不等价。
>
> **填写纪律**：事实列（调用点、符号、主检出坐标、合同项、Phase3 处置、计划测试文件）已由起草者预填并复核；标注【执行期验证】的单元格由 Step 7 以 WT 实测替换/补全，不得留空字符串；确无对应测试时填 `exempt:<Step14 评审意见位置>` 或 `phase4` 并在 Step 14 闭合，不允许「未覆盖且无说明」的悬置行。

### A.1 九调用点矩阵（主检出 14675748 坐标；文件均相对 `C:\deepsearch\AI-DesktopResearch\调研工具\`）

| 调用点（日志标记，call_sites §6 行） | 符号与主检出基线位置（函数区间/体内关键调用，起草会话 Grep 复核） | 合同项 | Phase 3 处置（对应 Step） | 测试名（预期命名；执行期以实际为准） | 证据文件 |
| --- | --- | --- | --- | --- | --- |
| 1. `entity_prefetch`（实体预取；无独立方括号标记，call_sites L129 列于 multi_search 清单） | engine.py `_prefetch_entity_list` L985-L1029；体内 `self.searcher.multi_search([...], max_results=5, workers=2)` 在 L1001（扣桌面搜索预算） | C3/C4/C5/C7 | ctx 加 `call_site="entity_prefetch"` 与 layer/batch 身份（Step 7）；编排接管后归属当前 LayerRun 统计；默认 off 不改变其调用 | `test_phase3_trace_coverage.py::test_entity_prefetch_ctx_*`【执行期验证】 | `green\step7_coverage.txt`；矩阵第 1 行 |
| 2. `gptr_main` + `local_batch`（`[L1 全景扫描]` L1272/`[L1素材文件]` L1290；`[GPTR Service]`；`[批次搜索] 准备执行 N 个搜索批次` L1379/`补充 N 条素材` L1384/`预算已耗尽` L1375；`[搜索批次] <desc> 迭代 n/m` 在 search.py L1846） | engine.py **async** `depth_search` L1271 起：GPTR `self.searcher.deep_research(...)` L1276（主检出不扣桌面 `search_budget`；0.8 美元/会话估算线索在 L1292-L1295，call_sites L181）；`self._append_materials(results)` L1351；本地 `execute_search_batches(self.search_batches, max_iterations=int(cfg.get("max_iterations", 2)))` L1382（调用返回后 L1385 入池）。**方法体延续到 L1394 之后**：Meili 索引 try 块 L1394；条件 STORM 辩论 `multi_search(qs, max_results=2, workers=4, aggressive=True)` L1427（`enable_storm_debate` 默认 False，L1420）、`_append_materials(storm_results)` L1433、跨源去重 L1437、深度爬取 L1441 起（见第 9 行与 A.3 追加规则） | C1/C2/C3/C4/C5/C6/C7 | 三层矩阵核心：GPTR 主调用 record（Step 7 `gptr_main` + Step 9 会话/任务关联）；本地批次经 `LocalBatchPort` 与身份化批视图打 layer/batch/iteration（Step 5/8/10）；STORM 条件分支登记为同行子入口；默认 off 时 L1276/L1382/L1427 调用次数与参数零变化（Step 10 硬门） | `test_phase3_orchestrator.py` 矩阵用例；`test_phase3_engine_wiring.py::test_default_off_*`；`test_phase3_trace_coverage.py::test_gptr_main_*`/`test_local_batch_*` | `green\step8_orchestrator.txt`；`green\step10_engine_wiring.txt`；`junit\phase3_full.xml` |
| 3. `plan_coverage`（覆盖检查；无搜索日志） | engine.py `check_plan_coverage` L1617-L1687（下一方法 `_search_within_budget` 起于 L1689；本方法不直接发起搜索，主要为 LLM 覆盖判定） | C4/C5（阶段标签）；C9 缓办 | 仅登记阶段归属与调用时序；orchestrator 接管后其 LLM 调用的 token/耗时归入 LayerRun 可观测范围，但桌面 LLM 台账系统本身属 Phase 4（Non-goal） | `test_phase3_engine_wiring.py` 驱动至覆盖检查前的下游契约用例【执行期验证】 | `green\step10_engine_regression.txt`；矩阵第 3 行 |
| 4. `plan_gap_supplement`（`[自动补搜] 未启用/预算耗尽/覆盖充足/发现 N 个空缺/补充 N 条素材/无结果`，L1719/L1723/L1734/L1740/L1762/L1766；`[搜索密度] 生成 N 个候选，执行 TopK 搜索` 在 search.py L1990，engine 调用 L1743/L1748） | engine.py `auto_supplement_for_gaps` L1711-L1766：`self.searcher.search_density(...)` L1743（定义 search.py L1925-L1991）、`self._search_within_budget(...)` L1753（定义 engine.py L1689，内部 `multi_search(..., workers=workers)` L1697）；入池 L1746/L1760 | C3/C4/C5/C7 | ctx `call_site="plan_gap_supplement"` 透传 layer/substudy/batch（Step 7）；不改补搜开关与预算语义；接管时调用归属当前层并计入层 stats 与熔断 | `test_phase3_trace_coverage.py::test_plan_gap_supplement_ctx_*` | `green\step7_coverage.txt`；矩阵第 4 行 |
| 5. `chapter_expand` / `chapter_rewrite`（`[EXPAND] 第 N 章 ... 触发定向补搜` L3037、`补搜 N 条`；空结果替代查询 L3068-L3089；`[写作] ...尝试定向补搜重写` L3230、重写后字数日志约 L3268-L3270） | engine.py 章节 EXPAND 补搜区间约 L3021-L3090：`multi_search([gap_query], max_results=5, workers=3)` L3040、入池 L3046；空结果替代查询 `multi_search([alt_query], ...)` L3072、入池 L3085。低字数定点重写：触发日志 L3230、`multi_search([alt_query], ...)` L3236、入池 L3245（结果日志约 L3268） | C3/C4/C5/C7 | ctx 标签 `chapter_expand`/`chapter_rewrite` + 章号 + 层身份（Step 7）；素材仍经 `_append_materials` 入池；不改变「同章生成中消费」现状 | `test_phase3_trace_coverage.py` 对应 ctx 用例（重型 LLM 链以 monkeypatch/helper 级触发；无法离线触发的标 `manual:step14-review`） | 矩阵第 5 行；`phase3_verification.md` §5 |
| 6. `denoise`（`[TTD-DR去噪] <title>` 与跳过三类，L3329/L3332/L3335/L3337；并行版日志） | engine.py `chapter_level_denoise` L3327（体内 `_search_within_budget(...)` L3369、入池 L3385）；`_denoise_chapters_parallel` L3404（体内 `_search_within_budget(queries, ..., workers=3)` L3494、入池 L3500）；补搜后直接改写并回写章节 | C3/C4/C5/C7/C8（章节改写时间戳为 Phase 4 专项） | ctx `call_site="denoise"`；保持「补搜 + 直接改写章节」现状；矩阵注明该环节对素材与正文双向影响，Phase 3 只追溯不改策略 | `test_phase3_trace_coverage.py::test_denoise_ctx_*`（helper 级离线触发） | 矩阵第 6 行 |
| 7. `final_gap`（`[最终缺口检查] 搜索预算为 0...` L4728、`发现未覆盖话题` V15 调用点 L6486；`最终缺口: [...]` 常规调用点 L7431；`[缺口补搜] 第 x/y 轮 ... → 补充 N 条` L4759/L4781、`预算耗尽` L4764、`失败` L4785） | engine.py `final_gap_check` L4724-L4787：`auto_fill_final_gaps` 默认 True（L4745；Phase 0 记载最多 3 缺口 × 1 轮 × 20 信源）、`multi_search([query], max_results=per_gap, workers=2)` L4773、`_append_materials(results)` L4779。两个调用点：V15 `_run_v15_full_pipeline` L6484-L6486、常规定稿步骤 L7429-L7431（两处均仅 `logger.info` gaps；素材**只入池不回正文**，Phase 0 D5 结论） | C4/C5/C7/**C8**（合同专项） | Step 7 加 `phase="final_gap"`/`call_site="final_gap"` 与补搜 ctx，矩阵登记「默认花钱、素材不回正文」现状；**不实现** D5 三策略/回写验证（属 Phase 4）；不改 `auto_fill_final_gaps` 默认值（off 时零变化） | `test_phase3_trace_coverage.py::test_final_gap_ctx_*` + 现状锁定 Characterization 用例（若既有测试已覆盖则引用实名） | 矩阵第 7 行；verification §5/§7；C8 交接 Phase 4 |
| 8. （无搜索日志；素材汇聚临界区） | engine.py `_append_materials` L6765-L6788（`RLock` 去重临界区；被第 2/4/5/6/7 行及 L1433（STORM）、L4185（审稿重写入池）、手动补搜 L4944 区入池等汇聚调用；定义本身不是搜索源）。另核实两个 Phase 0 表外入口：`_do_rewrite` L4167 起、`_search_within_budget` 调用 L4179（审稿后重写，只接受 issue 显式 query，L4171-L4175，入池 L4185）；`supplement_search` L4913 起、`multi_search` L4936（GUI/用户手动补搜，非自动流水线，结果过滤 L4937-L4940） | C7（call→material_id 关联落点） | Step 5/7 评估在去重临界区**加法**冗余写入 `substudy_id/batch_id/call_id` 到素材记录（material schema 不支持时改在 tracer record 侧记 material_id 列表，不改 `materials.json` 既有必填字段）；保持锁与去重语义。`_do_rewrite`/`supplement_search` 作为 A.3 追加行登记（前者纳入 ctx；后者标记为用户触发入口、不属三层自动矩阵） | `test_phase3_qmap_batch_mapping.py` / `test_phase3_trace_coverage.py` 外键 join 用例 | `green\step5_join.txt`（以 Step 5 实际 verify 文件名为准）；矩阵第 8 行 |
| 9. 提供方/管理器基础设施组：`[搜索矩阵]` engine L7246；`[搜索批次]` search.py L1062/L1157/L1183/L1212；`[GPTR并行]` search.py L987-L1091；`[DeepSeek回退]` L889-L922；`[GPTR Client]` client.py L89/L133/L138/L210；`[API]` routes.py L174/L237；`[Task id]` worker.py L214/L263/L266 | search.py（主检出）：`DeepSeekAdapter` L57-L84（`search` L72）；`GPTRResearcherAdapter` L612 起：`_gptr_request_config` L774-L789（无 `max_iterations` 键）、`_research_round` L791-L818（`client.submit(...)` L808-L814）、DeepSeek fallback 区 L889-L922（经 `search_reserved`）、`conduct_research_parallel` L958 起（拆分日志 L987、`submit_async` L1007、合并 L1091）、`deep_research` 约 L2026-L2045（并行调用 L2037）；`SearchManager` L1396 起：`search_reserved` L1635、`search_external` L1673、`search` L1679（适配器异常/空结果出口 L1746/L1749）、`multi_search` L1789-L1815、`execute_search_batches` L1816-L1872（日志 L1846、细化查询 L1834-L1841）。服务层坐标见 call_sites §4（client.py/routes.py/worker.py，L134-L157）；深爬第二套管理器在 `deep_scraper.py` 约 L335-L365（使用 `shared/search/manager.py`） | C1/C2/C3/C4/C5/C6/C7 全覆盖的基础设施层 | 三盲区补埋点（Step 7：reserved/external 四出口、fallback ctx、`gptr_main`）；SESSION `submit_with_meta`（Step 9，client.py 加法）；ITER override 纯函数 + 加法 merge（Step 9，默认不下发；worker 条件分支仅 G3-ITER 批准）；深爬第二套管理器走书面豁免或可选 `trace_sink`（Step 7 + Step 14 签字）；**不合并两套 SearchManager**（Non-goal） | `test_phase3_trace_coverage.py`（reserved/external/fallback/deep_scraper）；`test_phase3_engine_wiring.py`（`gptr_override`/`submit_with_meta`） | `green\step7_coverage.txt`；`green\step9_gptr_adapter.txt`；`review\phase3_code_review.md` 覆盖判定 |

注：表中「约」表示区间边界以符号体为准；call_sites.md 已核实事件行（search.py L1846、engine L4728/L6486/L7431 等）与起草会话 Grep 结果一致。执行期 WT grep 若发现符号消失、拆分或改名，在矩阵记录 `relocated:<主检出旧坐标>→<WT 新坐标/新符号>`，不得沿用旧行号冒充实测。

### A.2 合同 §5 九项埋点能力（C1-C9）× Phase 3 处置对照

| 合同项 | 能力要求摘要（原文 evaluation_contract.md L168-L176） | Phase 3 落点（Step/产物） | 状态 |
| --- | --- | --- | --- |
| C1 | GPTR 服务端会话/研究 id 与桌面 run/task 双向关联 | `submit_with_meta()` 只读提取服务端 task/session id（真实字段名【执行期验证】）→ `LayerRunPlan.gptr_task_id` 与 `gptr_main` record 的 `gptr_session_id`；LayerRun 分片落盘（Step 6/9） | 计划内（客户端关联）；服务端双向对账受 Q-SERVICE 限制 |
| C2 | GPTR 子 query 原文、顺序、层级与批次/迭代标签 | 桌面侧：LayerRun/MatrixSpec 的 macro/meso/micro、`batch_id`、iteration（n/m）、受控 `phase` 词表贯穿本地批次与桌面发起的 GPTR 层 query（`build_layer_brief` 确定性合成，Step 4/5/8）；GPTR 服务端**内部**拆解的子 query 属 worker/vendored 内部，Q-SERVICE 不做、不透传 | 桌面侧计划内；服务端内部子 query 穿透缓办（Q-SERVICE / 可能的 G3-VENDOR 单独授权） |
| C3 | 实际 provider/retriever/模型/endpoint 类别与 key 来源名（绝不记密钥值） | Phase1 provider 归一成果 + Step 7 `gptr_main` record 的 requested/effective provider；脱敏大小写不敏感（Step 2 R1 flags）；`key_source` 只记来源名（Step 15 授权书同样只记来源） | 计划内 |
| C4 | 每次会话/子 query/桌面调用的 started_at/ended_at/耗时/状态/错误类型 | runner 端口调用与 tracer record 统一时间/结果/`error_type`（Step 7/8；如需 `classify_error` 纯函数则在 failures.py 内实现）；离线测试用假时钟 | 计划内；既有 tracer 时间字段是否齐全【执行期验证】，缺则加法补齐 |
| C5 | 层级/批次/迭代（n/m）/阶段来源标签，素材入池时冗余写入 | 受控 phase 词表加法（`gptr_main`/`local_batch`/`entity_prefetch`/`plan_gap_supplement`/`chapter_expand`/`chapter_rewrite`/`denoise`/`final_gap`/`reserved`/`external`/`gptr_fallback`/`deep_scraper_external`）+ ctx 传播（Step 5/7/8）；`_append_materials` 冗余见 A.1 第 8 行 | 计划内（词表扩展同步契约/枚举测试，只加不删） |
| C6 | token/费用字段（prompt/completion/reasoning、模型与单价版本、币种、估算或实际标记、会话/run 汇总）；缺失写 `not_recorded`，**禁填 0** | LayerRun stats/usage/`estimated_cost` 仅记录 adapter/响应直接可得的原始字段并标 `estimated`/`not_recorded`（Step 8）；Step 15 真实 run 按授权记录服务端返回或 `not_recorded` | 部分覆盖；token/费用台账系统属 Phase 4（Non-goal） |
| C7 | `search_call_id` 贯穿「预留 → 返回 → 去重/过滤 → 素材入池(material_id) → 章节引用(claim_id/citation index)」 | Phase2 call_id/tracer/seed-merge 基础上，Phase3 补 layer/batch/substudy 外键与跨产物 join（Step 5 硬门，demo-task `plan_58ad7f490d1c`/`pb_0001-0004`/`ss_main_01`）、reserved/external 全出口（Step 7）、入池关联（A.1 第 8 行）；素材→`claim_id`/citation 后段与 `need_id` 语义不实现 | 调用→素材段计划内强化；素材→claim/citation 全链属 Phase 4 |
| C8 | final_gap 专项：事件、缺口条目、补搜 query、新素材 id、是否进正文补证包、章节 diff 与重写时间戳 | Phase 3 仅补 phase/call_site 标签、ctx 与覆盖矩阵，以 Characterization 测试锁定「素材只入池不回正文」现状（Step 7，A.1 第 7 行） | 追溯部分计划内；D5 三策略、回写验证、章节 diff/时间戳属 Phase 4 |
| C9 | 桌面 LLM 调用台账（clarify/plan/outline/skeleton/writing/quality 的次数/token/重试/耗时） | 不建台账系统；orchestrator 层 stats 只覆盖搜索/GPTR 端口 | Phase 4（§2.9；Non-goal 1） |

### A.3 Step 7/14 闭合检查

- Step 7 产出 `$EVD\reports\phase3_coverage_matrix.md`，列按 Step 7 action 4：`call_site | 代码位置(文件:符号:WT 实测行) | Phase0 合同项(C1-C9) | Phase3 处置(covered/bridge/exempt/phase4) | 测试名 | 证据文件`；其九行（+ reserved/external 可并入第 9 行或单列、GPTR fallback 同行、deep_scraper 单列）必须与本附录 A.1/A.2 一一对应；WT 实测行号须附 grep 命令输出或符号定位说明（落 `$EVD\green\step7_coverage.txt`）。
- Step 14 独立评审对每行给「闭合 / 未闭合 / 缓办合理」判定（Step 14 action 2）；任何 `exempt`（尤其 deep_scraper 书面豁免与无法离线触发的章节/denoise 链）必须有评审子 agent 在 `phase3_code_review.md` 的明确意见与 `phase3_review_decision.md` 结论，执行 agent 不得自我豁免。
- 执行期若在 WT 发现 A.1 之外仍可触达的搜索入口（起草会话已额外记录三个候选：`depth_search` 内条件 STORM 分支 L1420-L1435、审稿后 `_do_rewrite` L4167 起（补搜 L4179）、手动 `supplement_search` L4913 起（`multi_search` L4936）），按「新增行」追加进 `phase3_coverage_matrix.md` 并在 `phase3_verification.md` §5 说明：仅追溯登记不构成 §4 白名单扩张；但若需为新入口修改产品代码（加 ctx/埋点），必须按 §7.3-1 先走白名单/计划修订并在 Step 14 评审。
- 矩阵与合同 §5 的最终对账结果（C1-C9 各为 covered/partial/phase4 及证据）写入 `phase3_verification.md` §7 与 Step 16 齐备性校验；凡标 `phase4` 的项必须与 §2.9 Non-goals/Phase 4 交接清单措辞一致，不得在 Phase 3 提前实现。


