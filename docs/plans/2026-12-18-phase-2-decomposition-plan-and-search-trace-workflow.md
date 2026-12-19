---
intent: 在同一未提交 worktree 中顺序交付两件 Phase 2 候选内容——Stage A：新增纯函数、零搜索调用的 DecompositionPlan 结构化分解计划模型与历史计划书快照兼容解析（设计文档第 7 节 Phase 2 原文范围，只产出、不接执行链）；Stage B：新增最小、加法式、默认 no-op 的 search_call_id 调用追溯与 search_calls.json 落盘（Phase 1 验证报告第 7 节重编号诉求，供 Phase 3 度量与对账）；二者共用 ID 命名空间一次设计，避免 Phase 3 返工。
success_criteria:
  - Stage A：4 份真实历史计划书去重样本（hash 1ddc03d5/7f583921/384a4bab/83fbb7bd）离线快照入仓，新解析器识别批次标题数 4/3/3/0；旧解析器对同样 4 文本全部走宏/中/微 3 批兜底的行为被表征测试锁定；新解析器有效批次数对每份样本均不低于旧解析器（3）；Stage A 全程不新增任何真实搜索调用、不把新解析器接入 self.search_batches 执行路径。
  - Stage B：SearchManager.search 的 7 类返回出口（invalid_query/guard_blocked/cache_hit/dedup_skip/budget_skip/empty_results/success）在注入 tracer 时各有一条 SearchCallRecord，未注入 tracer（默认 None）时行为与 Phase 1 终态逐字节兼容；记录含 call_id、task_id、可空 plan_id/substudy_id/need_id/batch_id 外键、requested_provider/effective_provider、outcome、result_count、material_ids、latency_ms、起止时间；engine 阶段快照后 artifacts/search_calls.json 可人工审阅。
  - 全量测试在 Phase 1 终态 696 passed/4 skipped/2 subtests 基线上只增不减：Stage A 结束预期约 720 passed（+24），Stage B 结束预期约 740 passed（再 +20）；若批准可选加固包 H1/H2，预期约 743 passed（再 +3）；所有新增测试离线（tmp_path/monkeypatch/合成 Fake，禁网络、禁真实 key）。
  - 改动文件限定第 4 节白名单；Phase 1 已有的 9 个未提交路径保持可区分（Step 0 存 phase1 边界快照、Step 13 存 phase2 锁定快照）；phase2 卫生脚本末行 HYGIENE_OK；HEAD 仍为 14675748dc0c53430c2f879a790e3e4c7b1b69e9（未 commit）；不 push、不 merge。
risk_level: medium
auto_approve: false
branch: hotl/phase-1-provider-unification
stacked_worktree: C:\deepsearch\worktrees\provider-unification
evidence_dir: C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218
---

# Phase 2：结构化分解计划 + 搜索调用追溯（双 Stage 顺序交付）可执行 Workflow

> 编制日期：2026-12-18
> 上游依据：
> - 正式设计文档 `C:\deepsearch\AI-DesktopResearch\docs\designs\2026-12-18-search-architecture-design.md` 第 7 节 L254-L258（Phase 2 = 结构化分解计划，只产出不接执行）、术语表 L113-L119（DecompositionPlan/Level/Batch/Iteration/Sub-Study/Material）、开放问题 Q-ITER（L116 与 L363）、第 9.1 节（Phase 2 建议以新模块承载）、第 9.2 节堆叠风险。
> - Phase 1 验证报告 `C:\deepsearch\experiment_runs\phase1_provider_20261218\phase1_verification.md` 第 7 节 L139/L145（「未做 Phase 2 的 search_call_id 埋点/可观测性」「后续建议顺序：Phase 2 埋点 → Phase 3」）、Phase 1 评审 `phase1_code_review.md`（P2-1/P2-2/P3-1/P3-2、§9.1/§9.2）与用户决定 `phase1_review_decision.md`（2026-12-18：批准 Phase 1、暂不提交、授权子 agent 继续推进 Phase 2/3/4 计划起草；同一未提交 worktree 堆叠；每阶段结束主编排者复跑全量）。
> - Phase 0 评测合同 `C:\deepsearch\experiment_runs\attribution_20261218\evaluation_contract.md` 第 5 节（Phase 3 前必须补齐的 9 项埋点清单，其中第 7 项明确「搜索调用关联 ID（Phase 2 建议一并完成）」，建议产物名 `search_events.jsonl`/`gptr_sessions.json`）、`call_sites.md`、`schema_notes.md`、`phase0_review_decision.md`（D5=advise-only，不补跑历史任务）。
> 语义身份（slug）：`phase-2-decomposition-plan-and-search-trace`；证据目录：`C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\`（下划线风格 `phase2_decomposition_trace_20261218`）。
> 执行位置：代码与测试全部落在既有 worktree `C:\deepsearch\worktrees\provider-unification`（分支 `hotl/phase-1-provider-unification`，不新建 worktree、不新建分支）；本计划文件是编制 agent 唯一写入主检出的文件，位于主检出 `C:\deepsearch\AI-DesktopResearch\docs\plans\`（worktree 内无 docs 副本，属已知 P2-3 现象，执行时以主检出路径为权威文本）。

## 0. 执行约定（执行前必读）

1. **执行模式**：沿用 Phase 1 的 inline 模式 + Windows PowerShell 5.1；逐步执行、逐步勾选本文件复选框、不依赖 `.hotl/state`。本机 `C:\WINDOWS\system32\bash.exe` 为损坏 WSL 占位，禁止使用 bash 语法。
2. **固定变量**：
   - 主仓库（authoring checkout）：`C:\deepsearch\AI-DesktopResearch`
   - 执行 worktree（`$WT`）：`C:\deepsearch\worktrees\provider-unification`
   - 基线 HEAD：`14675748dc0c53430c2f879a790e3e4c7b1b69e9`（Phase 1 终态仍未 commit）
   - Phase 1 证据：`C:\deepsearch\experiment_runs\phase1_provider_20261218\`（锁定快照在其 `phase1_locked_snapshot\`）
   - Phase 2 证据目录（`$EVD`）：`C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\`
3. **命令环境**：每个跑 Python/pytest 的 Shell 调用先设 `$env:PYTHONIOENCODING='utf-8'`；PowerShell 5.1 禁止 `&&`/`||`，顺序执行用 `;`，条件用上一条退出码 `$LASTEXITCODE`。所有 pytest 命令工作目录为 `$WT`（用 Shell 工具 `cwd` 参数传 `C:\deepsearch\worktrees\provider-unification`，或在命令内 `Set-Location`，不要写 `cd ... &&`）。复杂只读校验可用 `@' ... '@ | python -` 的 here-string 形式（编制时已在本机验证该形式可用）。
4. **密钥红线**：绝不读取、打印、复制 `调研工具\research_config.json`、任何 `.env`、`*.key`；测试一律合成假值（如 `test-phase2-key`）；报告中密钥形态统一脱敏为 `sk-***REDACTED***`、`Bearer ***REDACTED***`。历史计划书 fixture 入库前必须过一遍密钥正则（Step 2 抽取脚本内置）。
5. **Git 纪律**：执行期间**不执行 `git commit`/`push`/`merge`/`reset --hard`/`clean -f`/`restore`**（Step 14 人工门获用户明确授权的 checkpoint commit 除外，且只能 `git add` 该步列出的确切白名单路径，禁止 `git add -A`/`git add .`）；不删除 Phase 1/Phase 2 任何快照与证据目录。
6. **手术式修改**：只改第 4 节白名单文件；所有 Phase 2 对 `engine.py`/`search.py` 的插入块加 `# [Phase2]` 行内或块注释标记，便于评审与 hunk 级回滚识别；不重命名既有符号、不调整无关格式、不清理既有 dead code（发现只写入 `phase2_verification.md` 遗留观察）。
7. **TDD 节奏**：Stage A/B 均先写失败测试（RED 输出存 `$EVD\red\`，断言退出码非 0 且失败指向缺失模块/符号），再实现转绿；每步 verify 必须真实退出码为 0 才算完成。测试全部离线：tmp_path、monkeypatch、合成 Fake，禁网络、禁真实 provider 调用。
8. **行为保持总原则**：Phase 2 对生产代码只有两类加法——①新独立模块（`shared/planning/`、`shared/observability/`）；②`engine.py`/`search.py` 中被 try/except 包裹、缺省 None/no-op 的旁路调用。**不得改变** `self.search_batches` 的既有生成与截断、不得改变 `SearchManager.search/multi_search/execute_search_batches` 既有位置参数与返回值、不得改变缓存/预算/去重/守卫逻辑。
9. **范围门 G0（开工前）**：本计划 `auto_approve: false`。执行 agent 开工前必须向主编排者确认用户已在第 2.4 节决策清单上拍板（默认推荐：范围 **C** 双 Stage、命名 **N1**、加固包 **H1+H2**、不授权 commit、授权白名单内加法式改 `engine.py`/`search.py`、不做服务端透传）。若未获范围确认，只允许执行 Step 0–1（边界校验与只读基线复跑），**不得**进入 Step 2 及以后的写测试/写代码动作。用户若改选范围 A/B 或其他决策，以用户决定为准修订本文件对应 Step 的勾选与跳过说明后再执行。

## 1. 事实基线（编制者 2026-12-18 亲自复跑/复核；行号基于未提交工作区，后续执行以符号名为准）

### 1.1 阶段边界与基线（本计划编制时实跑结果）

| 事实 | 位置/命令 | 实测值 |
| --- | --- | --- |
| Phase 1 卫生复跑 | `python C:\deepsearch\experiment_runs\phase1_provider_20261218\scripts\phase1_hygiene_check.py` | 退出码 0，末行 `HYGIENE_OK`；HEAD `14675748dc0c`；恰好 9 个变更路径（M：`gptr_service/core/worker.py`、`shared/search/__init__.py`、`tests/test_third_round_gptr.py`、`调研工具/config.py`、`调研工具/search.py`；??：`shared/search/providers.py`、两个 provider fixture、`tests/test_phase1_provider_unification.py`） |
| 全量测试基线 | Shell cwd=`$WT`，`$env:PYTHONIOENCODING='utf-8'; python -m pytest tests 调研工具 -q` | **696 passed, 4 skipped, 17 warnings, 2 subtests passed in 27.95s**（与交接摘要的 27.83s 复跑一致） |
| 锁定 patch 归一化一致 | `git -c core.quotepath=false -C $WT diff` 取 bytes，与 `phase1_locked_snapshot\phase1_tracked.patch` 双方 `.replace(b"\r\n",b"\n")` 后比较 | `normalized equal: True 17541 17541`；`phase1_locked_snapshot\files\` 下 9 文件副本与 worktree 逐字节一致（`mismatch=[]`） |
| 裸文本比对陷阱 | 直接 PowerShell 字符串比 `git diff` 与快照会报 PATCH_DIFFERS | 假象来源：①git 默认 `core.quotepath=true` 转义中文路径（锁定快照用 `-c core.quotepath=false` 生成）；②CRLF/LF 归一差异。Step 0 必须用 Python bytes 归一化脚本，禁止用裸 `git diff` 文本相等断言 |
| Phase 1 快照脚本可复用 | `phase1_locked_snapshot\..\scripts\snapshot_phase1.py`（74 行，仅标准库） | 其 docstring 已写明「在 Phase 2 堆叠前保存当前未提交工作区的阶段边界证据」；Phase 2 的 Step 0 只读引用其产物，不重跑覆盖 Phase 1 目录，Phase 2 自有快照在 Step 13 写到 `$EVD\phase2_locked_snapshot\` |

### 1.2 阶段定义冲突的原始出处（第 2 节专节处理，不得静默选择）

| 出处 | 原文要点 | 位置 |
| --- | --- | --- |
| 正式设计文档 §7 Phase 2 | 「定义 `DecompositionPlan` 数据模型与 planner 输出 schema；用历史计划书/真实任务做离线快照与解析兼容测试；旧文本解析保留为兜底。明确『批次/迭代/层级/子研究』字段与 UI/日志命名。验证门：历史计划书解析成功率不低于旧解析器；结构化结果可人工审阅；此阶段不增加任何真实搜索调用。」 | `docs\designs\2026-12-18-search-architecture-design.md` L254-L258 |
| Phase 1 验证报告重编号 | 「未做 Phase 2 的 `search_call_id` 埋点/可观测性」（L139）；「后续建议顺序（供评审参考，不构成已授权工作）：Step 10 评审 → … → **Phase 2 埋点** → Phase 3 超深度编排 → Phase 4 …」（L145） | `experiment_runs\phase1_provider_20261218\phase1_verification.md` |
| Phase 0 合同埋点清单 | 第 5 节列 9 项；第 7 项「搜索调用关联 ID（**Phase 2 建议一并完成**）：为每次搜索分配 `search_call_id`，贯穿 query 预留→供应商返回→去重/过滤→素材入池（material_id）→章节引用全链路」；建议落盘 `search_events.jsonl` 与 `gptr_sessions.json`；第 5 项要求 `macro/meso/micro`、`batch_index`、`iteration(n/m)`、阶段来源标签 | `experiment_runs\attribution_20261218\evaluation_contract.md` L164-L176 |
| 双迭代命名（Q-ITER） | 术语表：「**Iteration（迭代）** 有两种必须区分的含义：①GPTR 内部研究迭代（受其配置如 `MAX_ITERATIONS` 影响）；②桌面侧查询扩展轮次（现有 `max_iterations`）。文档、UI、日志必须分别命名（如 `gptr_iterations` 与 `local_query_rounds`），不得共用一个数字。」开放问题 Q-ITER：「UI/日志中 `gptr_iterations` 与 `local_query_rounds` 如何呈现？默认数值是否沿用『深度 3 批 × 3 迭代』并重新映射？」 | 设计文档 L116、L363 |

### 1.3 历史计划书语料（编制者用只读 here-string 脚本全量复扫 `C:\deepsearch\baseline_runs`、`C:\deepsearch\experiment_runs`、`C:\deepsearch\AI-DesktopResearch\output`，并补扫 worktree `output\` 5 个 pipeline.json 均空 plan_text；结论：共 14 个含非空 `plan_text` 的 pipeline.json，去重后恰好 4 个不同样本）

| sample_id（plan_text sha1 前 8） | 字符数 | 副本数 | 代表源（仓库外，只读） | 宽松标题正则命中 | 旧解析器正则命中 | 落盘 `search_batches` |
| --- | --- | --- | --- | --- | --- | --- |
| `1ddc03d5` | 2996 | 10 | `C:\deepsearch\baseline_runs\writing_observability_20261216\任务状态\cli_20261216_212334_048ae1df78\artifacts\pipeline.json` | 4（`【批次1】宏观层…`～`【批次4】交叉与参照…`） | 0 | 兜底 3 批：宏观层/中观层/微观层 |
| `7f583921` | 3033 | 2 | `C:\deepsearch\baseline_runs\gui_25p_v123_writing_rerun\任务状态\research_20261216_143320_612684\artifacts\pipeline.json` | 3（宏/中/微） | 0 | 兜底 3 批（同上） |
| `384a4bab` | 3240 | 1 | `C:\deepsearch\baseline_runs\gptr_noembed_invalid_preheat_1856\任务状态\cli_20261216_185601_134ec4df2f\artifacts\pipeline.json` | 3（`**【批次N】…**` 加粗标题）；另有 `**迭代说明**：每批进行2轮。…` | 0 | 兜底 3 批（同上） |
| `83fbb7bd` | 607 | 1 | `C:\deepsearch\baseline_runs\gptr_noembed_20261216\任务状态\cli_20261216_190743_7bb24cb646\artifacts\pipeline.json` | 0（截断计划书，仅需求理解+方向一二，无批次段） | 0 | 兜底 3 批（同上） |

关键事实（Stage A 兼容性测试的直接动机，均已逐行核实）：

- 旧正则在 [engine.py](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L1189) L1189：`re.split(r'(?:【?批次|Batch)[\s]*[\d一二三四五]+[\s]*[】]?[：:\-]', plan_text)` 要求批次号与可选 `】` 之后**紧跟冒号或破折号**；真实标题是 `【批次1】宏观层：…`（`】` 后是标题文字「宏」，冒号在层级词之后），故 4 个真实样本 regex 命中全为 0。
- 编制者验证可用的宽松标题正则（执行时以测试夹具固化为准）：`re.compile(r"^\s*(?:\*\*)?【?批次\s*([0-9一二三四五]+)】?\s*(.*?)(?:\*\*)?\s*$", re.M)`——**注意 `re.M` 必须在 compile 时传入**；编制者首次复扫误把 `re.M`（整数 8）传给 `pattern.finditer(string, pos)` 的 `pos` 形参，曾得到假的 0 命中结论，执行 agent 勿重蹈。
- 标题块下查询行实测：样本 `1ddc03d5` 各块 5/5/5/3 条 `- 查询词`；`7f583921` 为 5/5，最后一块因延伸到后续编号段落宽松匹配到 22 行；`384a4bab` 为 5/5，最后一块 21 行（含 `迭代说明` 长段落与追加 query 引号文本）。新解析器必须复用旧解析器的行数/长度上限（每块前 8 个非空行、query 长度 5–100、每批最多 8 条）并在非查询段落处收敛，快照测试只锁定保守事实（批次数、层级、首批前 3 条逐字），不把噪声尾部计数写死。
- 全部 14 个含 plan_text 的 `pipeline.json` 落盘 `search_batches` 都是相同的兜底 3 批，证明历史运行实际走的是关键词兜底而非批次解析；这是新解析器价值与「不破坏旧兜底」门控的核心证据。

### 1.4 代码锚点（worktree 未提交工作区；行号编制时实测，漂移时以符号名为准）

| 符号/位置 | 行号 | Phase 2 相关性 |
| --- | --- | --- |
| `FusionResearchBot.generate_plan(task)` | [engine.py L1031](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L1031) 起；`self.search_batches = self._parse_search_batches(self.plan_text)` 在 L1155，随后 `_limit_search_batches()` L1156、`_extract_plan_key_info` L1160 | Stage A 唯一接入点：在 L1161 之后加法式调用新方法 `self._record_decomposition_plan()`（一行），**不改** L1155-L1156 的执行批次 |
| `_limit_search_batches()` | [engine.py L1179-L1184](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L1179-L1184) | 按 `cfg["search_batches"]`（默认 3）截断；新 artifact 记录截断前的完整解析计划（独立调用 parser），不经过此截断 |
| `_parse_search_batches(plan_text, max_batches=6)` | [engine.py L1186-L1213](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L1186-L1213) | 旧解析器：成功批 dict 仅 3 键 `{"queries": [...≤8], "max_results": int(cfg max_search_results 默认5), "description": lines[0][:40]}`（L1198）；空结果用 `topic_keywords or _task_anchors(refined_task)` 生成宏/中/微 3 批兜底（L1200-L1212），末行 `return self._inject_business_terms_into_batches(batches)`（L1213）。**本 Phase 不修改此方法**；测试 21 锁定其对 4 样本的兜底行为 |
| `__init__` 中 SearchManager 构造 | [engine.py L264-L271](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L264-L271) | L264-L267 构造调用使用关键字 `budget=/on_reserve=`；Phase 2 在 L264 前构造 `self._search_tracer` 并以尾部关键字 `tracer=self._search_tracer` 传入；L269-L271 `_task_id=""`、`_state_store=None` 已存在，无需新增同名属性 |
| `_snapshot_pipeline()` | [engine.py L6714-L6737](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L6714-L6737) | L6715-L6716 无 store 直接 return；L6717-L6737 一次性写 `pipeline` artifact（含全部既有键）。Phase 2 在 L6737 后加法式调用 `self._flush_search_tracer()`（新方法，内部独立 try/except + `save_artifact("search_calls", ...)`），**不向 pipeline.json 字典加键**（不改既有 schema） |
| `run()` 任务身份与 store | [engine.py L7614-L7621](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L7614-L7621) | L7614 `self._task_id = cfg.get("task_id") or f"research_{datetime...}"`；L7616 `effective_id = resume_id or self._task_id`；L7619-L7621 `TaskStateStore(output_dir, effective_id, task_text=task, config=self.cfg)`。Phase 2 在 L7621 后加一行 `self._search_tracer.bind_task(effective_id)` |
| plan 阶段在 run 中的顺序 | [engine.py L7728-L7743](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L7728-L7743) | clarify→`_snapshot_pipeline`（L7729）→`_step_generate_plan`（L7733，内含 `generate_plan`+预审）→snapshot（L7736）→plan_confirm→snapshot（L7739）→search（L7741）→`_save_materials`+snapshot（L7742-L7743）。故 `generate_plan` 内 `self._state_store` 在正常 run 中必已存在；独立 engine 测试中可能为 None，旁路方法必须防御 |
| `TaskStateStore` | [task_state.py L173-L185](file:///C:/deepsearch/worktrees/provider-unification/调研工具/task_state.py#L173-L185)、`save_artifact` L359-L363、`_artifact_path` L365-L377 | 产物固定 `<root_dir>/任务状态/<task_id>/artifacts/<name>.json`（`_STATE_DIRNAME` 即「任务状态」），`save_artifact` 带锁+原子写+目录穿越防护；测试用 `store.load_artifact("decomposition_plan")`/`("search_calls")` 读取，不要硬编码中文路径拼接 |
| 桌面 `SearchResult` 唯一定义 | [shared/search/models.py L77-L123](file:///C:/deepsearch/worktrees/provider-unification/shared/search/models.py#L77-L123)；[config.py L1037](file:///C:/deepsearch/worktrees/provider-unification/调研工具/config.py#L1037) `from shared.search.models import SourceGrade, SearchResult, grade_source` | 更正交接摘要的一处说法：桌面并非在 `调研工具/config.py` 另定义 SearchResult，而是由 config 再导出 shared 版本。字段 `material_id: str=""`（L81），`__post_init__` 自动 `mat_<uuid32hex>`（L83-L85）；`to_dict()` dataclass asdict（L113-L116）；`from_dict` 过滤未知字段（L118-L123）→ 新增 trace/plan 产物字段对旧缓存/旧 artifact 天然兼容，无需迁移 |
| `SearchManager.__init__` | [search.py L1447-L1505](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L1447-L1505) | 现签名 `(cfg, llm, cost_callback=None, route="deepseek_standard", budget=None, on_reserve=None)`；L1473 `self.search_provider=resolve_search_provider(...)`；L1499-L1501 装配唯一主适配器。Phase 2 尾部追加 `tracer=None`（第 7 个参数）并 `self.tracer = tracer`，不动其余参数与装配 |
| `SearchManager.search` 7 个返回点 | [search.py L1737-L1845](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L1737-L1845) | ①L1745 空/非法 query `[]`（reason empty 或 `_invalid_query`）；②L1750 安全治理 `_allow_external_query` 拒绝 `[]`；③L1763-L1766 缓存命中返回反序列化结果；④L1770-L1772 去重跳过；⑤L1776-L1779 预算/去重预留失败；⑥L1806-L1808 无结果；⑦L1845 正常 `deduped[:max_results]`。Phase 2 在每个 return 前加一行 `self._trace_search(...)`（helper 内部对 `self.tracer is None` 立即返回且整体 try/except） |
| `multi_search` | [search.py L1847-L1872](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L1847-L1872) | L1850-L1851 `ThreadPoolExecutor` 内以**位置参数** `ex.submit(self.search, q, max_results, True, 1, aggressive)` 并发；随后按 url+title 二次去重并回写 `r.query=q`。Phase 2 尾部追加 `_trace_ctx=None`，并把 ctx 经 submit 关键字传给 `search`（线程内显式传参，不依赖 contextvars 跨线程传播——`ThreadPoolExecutor` worker 不复制调用方 context） |
| `execute_search_batches` | [search.py L1874-L1930](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L1874-L1930) | 本地迭代语义所在：`for batch_idx,batch`（L1879）→`for iteration in range(max_iterations)`（L1888）；iteration 0 用原 queries，之后 `_generate_refined_queries`（L1895）；L1905 调 `self.multi_search(current_queries, max_results=..., workers=5, aggressive=False)`；L1908 `time.sleep(1)`；L1911-L1923 TERMINATE 饱和度（默认关）。Phase 2 在 L1905 调用尾部追加 `_trace_ctx={"batch_index":batch_idx,"iteration":iteration,"batch_desc":desc}`，**不改** `max_iterations` 形参名（Q-ITER 命名分离先落在 DecompositionPlan schema 与文档，不重命名热点方法参数） |
| `search.py` 导入 | [search.py L8-L16](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L8-L16) | `import re, time, asyncio, json, ...`（L9，`time` 已有）、`from datetime import datetime`（L16）；trace 计时直接用 `time.perf_counter()` 与 `datetime.now().isoformat()`，无需新增标准库导入（dataclasses 已在 L12） |
| 日志前缀（H1 锁定） | [search.py L78-L81](file:///C:/deepsearch/worktrees/provider-unification/调研工具/search.py#L78-L81)、L96-L98 | 通用适配器日志 `"[查询守卫拒绝] %s reason=%s query=%r"` 取 `self.log_label`；`DeepSeekAdapter` 子类 L98 显式 `self.log_label = "DeepSeekAdapter"` 保持历史逐字前缀。H1 用 caplog 锁定 `[查询守卫拒绝] DeepSeekAdapter reason=` 前缀仍存在 |
| 测试替身签名约束 | [调研工具/test_guards.py L82-L98](file:///C:/deepsearch/worktrees/provider-unification/调研工具/test_guards.py#L82-L98)；[tests/test_search_budget.py L74-L91](file:///C:/deepsearch/worktrees/provider-unification/tests/test_search_budget.py#L74-L91) | `FakeSearcher.multi_search(self, queries, max_results=3, workers=3, aggressive=False)` 精确 4 参（无 `_trace_ctx`），但 engine 对 `multi_search` 的直接调用不传新 kwarg，只有**真实 SearchManager 内部** `execute_search_batches→self.multi_search` 传 `_trace_ctx`，故 fake 不受影响；`make_manager` 以关键字 `budget=` 构造、`object.__new__(FusionResearchBot)` 造轻量 bot。新增参数必须全部尾部且带默认值；禁止给 engine 侧 9 个 `self.searcher.*` 调用点加参数 |
| DeepSeekAdapter monkeypatch 点 | `tests/test_search_budget.py` L289、`tests/test_third_round_search_security.py`、`tests/test_engine.py` L336-L341 | 工厂/构造必须继续经 `search` 模块全局名解析；Phase 2 不改变该解析路径 |
| 另一套 SearchManager | [shared/search/manager.py L83-L148](file:///C:/deepsearch/worktrees/provider-unification/shared/search/manager.py#L83-L148) | 桌面不用；Phase 2 **不合并、不修改**（与 Phase 1 一致 Non-goal）。trace 模块放新包 `shared/observability/` 而非 `shared/search/`，避免继续堆叠 Phase 1 已改目录 |

### 1.5 Phase 1 评审遗留项（本计划 Step 10 列为条件性可选包，需用户审批）

- **P2-1（已在 Phase 1 验证报告处置，无需改码）**：归因字段应区分「桌面请求的 requested_provider」与「实际命中的 effective retriever」。Stage B 记录 schema 直接落地为 `requested_provider` + `effective_provider` 两个字段（桌面单适配器路径二者通常相同；缓存命中时 `effective_provider="cache"`；守卫/非法 query 在适配器前返回时为 `""`）。
- **P2-2（可选加固，约十分钟级，建议纳入为 H1）**：给 `tests/test_phase1_provider_unification.py` 追加 1 个 caplog 用例锁定 `[查询守卫拒绝] DeepSeekAdapter reason=` 逐字前缀，再加 1 个桌面 `SharedProviderAdapter("bocha")` mock-post 映射用例（桌面 `SearchResult`/`material_id` 映射）。
- **P3-1（可选测试基建，建议缓行为 H3）**：Fernet 加密测试依赖主目录密钥；建议把 `tests/test_third_round_search_security.py` 约 L46-L49 的 `fernet_env` fixture 提升到新建根 `tests/conftest.py`（当前全仓无 `conftest.py`，已核实），或在用例内 monkeypatch `XIAOZUI_ENCRYPTION_KEY` 合成密钥。因会影响全量测试收集，默认本 Phase 不做，除非用户批准。
- **P3-2（可选离线一致性测试，建议纳入为 H2）**：provider→凭据环境变量存在 4 处事实源——`shared/search/providers.py` 的 `ProviderSpec.credential_env`、`gptr_service/core/worker.py` L23-L26 `SEARCH_KEY_ENV_BY_PROVIDER`、`调研工具/search.py` 的 `DESKTOP_SUPPORTED_PROVIDERS`、`调研工具/config.py` 归一白名单（约 L695-L696）；加 1 个离线一致性测试。
- **§9.1**：Phase 2 应以**新模块**承载（`shared/planning/` 或 `调研工具/decomposition*.py`），纯函数单测，不需真实 provider。本计划选择 `shared/planning/` 与 `shared/observability/` 两个新包。
- **§9.2 堆叠风险**：同一未提交 diff 持续累积；每 Phase 存独立 diff 快照+证据目录（本计划 Step 0/13 落地）；评审建议 Phase 3 大量复用前补齐 P2-2/P3-1/P3-2。

## 2. 阶段定义对齐与范围方案（批准前必读；不得静默选择）

### 2.1 冲突陈述

两份已批准/认可的上游文档对「Phase 2」给出了不同内容：

- **正式设计文档（权威设计源）**：Phase 2 = `DecompositionPlan` 结构化分解计划（只产出，不接执行），验收门是历史计划书兼容解析 + 可人工审阅 + 零新增搜索调用（第 1.2 节引）。
- **Phase 1 验证报告/评审链（执行序列建议）**：Phase 2 = `search_call_id` 埋点/可观测性，为 Phase 3 多子研究探针提供调用链、成本、去重归因度量；Phase 0 合同第 5.7 项也建议「Phase 2 建议一并完成」。

两者并不互斥，但如果执行 agent 静默二选一，会出现：只做 A 则 Phase 3 临头补埋点、且调用/计划两套 ID 命名空间可能返工；只做 B 则正式设计文档的 Phase 2 验收门（兼容解析、双迭代命名、结构化可审阅）继续空缺，Phase 3 的子研究/批次模型仍无 schema 承载。故本计划把选择显式提交用户。

### 2.2 方案 A/B/C

| 方案 | 内容 | 优点 | 代价/风险 |
| --- | --- | --- | --- |
| **方案 A：严格按设计文档** | 仅 Stage A（Step 2–5）：`shared/planning/` + 4 样本快照 + 旁路 `decomposition_plan` artifact；trace 整体推迟为 Phase 2.5 或并入 Phase 3 | 完全贴合正式设计 §7 验收门；diff 最小；不碰搜索热点返回路径 | Phase 3 启动前仍需补调用级归因（合同 §5 第 7 项），Phase 3 探针度量可能临头返工；`plan_id` 与未来 `call_id` 外键关系未经一次设计验证 |
| **方案 B：按 Phase 1 重编号** | 仅 Stage B（Step 6–9）：`shared/observability/` + SearchManager 加法埋点 + `search_calls.json` | 最快补齐 Phase 3 度量底座；满足 Phase 1 验证报告的下一步建议 | 设计文档 Phase 2 的 DecompositionPlan/兼容解析/Q-ITER 命名继续空缺；trace 记录中的 `plan_id/batch_id/need_id` 外键本阶段无模型可指，Phase 3 仍要回头定计划 schema 与 ID |
| **方案 C：双 Stage 单计划顺序交付（推荐）** | 先 A（Step 2–5，纯函数零调用）后 B（Step 6–9，最小加法埋点）；Step 10 可选加固；Step 11–14 统一回归、报告、卫生、快照、评审门 | 同时满足两份上游的 Phase 2 门；ID 命名空间（`plan_/pb_/pq_/sc_` 与可空 `substudy_id/need_id`）一次设计，Phase 3 直接复用；A 先落地使 B 的 `plan_id` 绑定有真实对象；两 Stage 各自独立 TDD/回归/回滚，中途可在评审门按方案 A 或方案 B 裁剪 | 本计划与 diff 体量较大（预期 +44～48 测试、生产代码约 +120～160 行加法）；`engine.py`/`search.py` 两个热点有加法式触碰（均 no-op/try-except 兜底，全量 696 基线为硬门） |

**推荐结论：选 C。** 关键理由：①Phase 0 合同把 `search_call_id` 明确标注「Phase 2 建议一并完成」，与设计文档 Phase 2 不冲突而是补充；②评审 §9.1 要求新模块承载，C 的两块新逻辑都在新包，对 Phase 1 已改文件仅最小加法；③A 产出的 `plan_id` 让 B 的外键字段在本阶段就有真实绑定（`run()` 中 plan 生成后 `tracer.bind_plan(...)`），不是空转设计；④若用户在 G0 选 A，Step 6–10 整体标记条件跳过，Step 11 回归目标改为约 720，收尾序列不变，计划无需重写。

### 2.3 推荐范围的边界（双 Stage 各自交付什么）

- **Stage A（Step 2–5）交付**：`shared/planning/` 包（`DecompositionPlan/PlanBatch/PlanQuery` 数据模型、ID、校验、序列化；宽松标题解析器；旧批 dict 同构适配函数；兜底构造）；入仓夹具 `tests/fixtures/plan_snapshots/historical_plans.json`（4 样本脱敏全文+哈希 manifest）；24 个新测试；engine 加法旁路产出 `artifacts/decomposition_plan.json`（不改 `pipeline.json` schema、不接 `self.search_batches` 执行）。
- **Stage B（Step 6–9）交付**：`shared/observability/search_trace.py`（`SearchCallRecord`/`SearchCallTracer`，线程安全、纯内存+序列化，不直接写文件）；20 个新测试；`SearchManager` 尾部可选 `tracer` 参数与 7 出口记录、`_trace_ctx` 批次/迭代上下文；engine 构造绑定、`bind_task/bind_plan`、`_snapshot_pipeline` 尾部 flush 出 `artifacts/search_calls.json`。
- **明确不做（两 Stage 共同 Non-goals）**：
  1. 不做宏/中/微三次真实 GPTR 编排与任何真实花费（Phase 3，需单独授权）；
  2. 不做 GapLedger、`need_id` 体系落地与 final_gap 三策略（Phase 4；D5=advise-only 仅在 schema 预留可空字段）；
  3. 不做 GUI 控件、CLI 参数、页数档与文档同步（Phase 5）；
  4. 不合并两套 SearchManager、不改 `shared/search/manager.py`/`models.py`；
  5. 不改 `third_party/**`、不改 `gptr_service/**`（含 routes.py/worker.py）：`search_call_id` 本阶段只覆盖桌面 SearchManager 层，**不做**向 GPTR HTTP 请求 config 与 vendored retriever 的端到端透传（那需要改请求模型/worker/可能改 third_party 与 vendor_manifest，属 Phase 3 服务侧决策 Q-SERVICE）；记录中保留可空 `gptr_session_id` 字段但本阶段不强制填充、不为它改服务端；
  6. 不把新 parser 输出接入搜索执行链（不替换 `_parse_search_batches`/`self.search_batches`）；Stage A 只产出与旁路审阅；
  7. 不做 JSONL 流式落盘：Phase 0 合同「建议 `search_events.jsonl`」是建议名，本计划用经 `TaskStateStore` 原子写的 `artifacts/search_calls.json`（信封 `search_calls.v1`），复用目录穿越防护与既有产物习惯；若 Phase 3 证明长任务崩溃丢 trace，再独立评估 JSONL sink（YAGNI）；
  8. 不 commit（除非 Step 14 人工门明确授权 checkpoint commit）。

### 2.4 需用户在计划批准时拍板的决策清单（G0 逐项确认；缺省值即推荐值）

- **D-SCOPE 范围**：**C（推荐，双 Stage）** / A（仅 DecompositionPlan）/ B（仅 search_call_id）。
- **D-NAMING 双迭代命名（Q-ITER 的本阶段冻结部分）**：
  - **N1（推荐，贴合设计文档 L116 原例）**：schema 字段用 `gptr_iterations`（对应 GPTR 服务侧 `MAX_ITERATIONS` 语义，本阶段恒为 `None` 且注释标明「服务侧迭代，桌面不控制」）与 `local_query_rounds`（对应桌面 `execute_search_batches(max_iterations=...)` 的查询扩展轮次，可从 `迭代说明：每批进行2轮` 解析为 2）。
  - N2：改用交接调研建议的 `gptr_max_iterations` 与 `local_query_rounds`（更贴近环境变量字面，但与设计文档示例名不一致，需在计划与 verification 中记录对 L116 的偏离）。
  - 无论 N1/N2，本阶段都**不**重命名 `execute_search_batches` 的 `max_iterations` 形参、**不**改 UI 数字、**不**决定默认「3 批 × 3 迭代」是否重映射（那是 Q-ITER 剩余部分，归 Phase 3/5 与用户后续决定）；本阶段只冻结结构化字段名与文档注释。
- **D-ENGINE 热点授权**：是否授权按第 3.3/3.6 节对 `调研工具/engine.py`（约 4 个加法插入点）与 `调研工具/search.py`（tracer 参数+helper+7 出口+ctx 贯穿，约 60–80 行加法）做最小修改（**推荐：授权**）。若不授权：Stage A 退化为仅 `shared/planning/` 纯模块+测试（取消 Step 4），Stage B 退化为仅 trace 模块+纯测试（取消 Step 8–9 的生产集成），「可人工审阅 artifact」与「真实调用记录」两个验收门无法满足，需用户书面确认接受降级。
- **D-HARDEN 可选加固包**：**H1（推荐纳入，+2 测试）**、**H2（推荐纳入，+1 测试）**、**H3（推荐缓行，测试基建移动）**；可逐项选择。
- **D-COMMIT checkpoint**：Phase 2 结束并通过独立评审后，是否授权在 `hotl/phase-1-provider-unification` 分支按 Step 14 确切白名单做**一个** checkpoint commit（**推荐：仍暂不提交**，延续 Phase 1 用户决定；若授权，建议拆两个 commit：`feat(planning): add decomposition plan model with legacy snapshot compatibility` 与 `feat(observability): add search call trace ids and artifact sink`，只 add 第 4 节列出的 Phase 2 路径，Phase 1 的 9 路径是否同 commit 由用户另行明确）。
- **D-SERVER-TRACE 服务端透传**：是否把 `search_call_id` 端到端透传进 GPTR 请求/worker/retriever（**推荐：本 Phase 不做**，归 Phase 3 随 Q-SERVICE 一起决策；若强行纳入，需新增 routes.py/worker.py 白名单并升级风险等级与测试规模，本计划正文步骤不覆盖该变体，需先修订计划）。

## 3. 总体设计（最小实现；新包承载、加法集成、缺省 no-op）

### 3.1 Stage A 数据模型 `shared/planning/model.py`（仅标准库 dataclasses/uuid/re）

定义并导出：

- 常量：`PLAN_SCHEMA_VERSION = "decomposition_plan.v1"`；层级字面量 `LAYER_MACRO="macro"`/`LAYER_MESO="meso"`/`LAYER_MICRO="micro"`/`LAYER_CROSS="cross"`/`LAYER_ENTITY="entity"`/`LAYER_UNKNOWN="unknown"`；解析状态 `STATUS_PARSED="heading_parsed"`/`STATUS_FALLBACK="fallback"`；`PARSER_NAME="phase2_heading_parser"`、`PARSER_VERSION="1.0.0"`。
- `@dataclass PlanQuery`：`text: str`；`ordinal: int`（块内从 1 开始）；`query_id: str = ""`（缺省 `pq_<uuid4hex[:10]>`，`__post_init__` 生成）。
- `@dataclass PlanBatch`：`index: int`（从 1 开始，对应标题中的批次号）；`title: str`（`】` 之后的完整标题文本，如 `宏观层：总量、历史序列、品类与渠道结构`；加粗标记已剥离）；`layer: str`（由 `infer_layer(title)` 推断）；`queries: List[PlanQuery]`；`batch_id: str = ""`（缺省 `pb_<uuid4hex[:10]>`）；`source_ordinal: int = 0`（标题在原文中的字符偏移，供快照审计，可选）。
- `@dataclass DecompositionPlan`：
  - 身份/来源：`plan_id: str`（缺省 `plan_<uuid4hex[:12]>`）、`schema_version: str = PLAN_SCHEMA_VERSION`、`parser_name: str = PARSER_NAME`、`parser_version: str = PARSER_VERSION`、`source_sha1: str = ""`、`source_char_count: int = 0`、`parse_status: str = STATUS_FALLBACK`；
  - 内容：`task_ref: str = ""`（本阶段留空，不强行关联 task_id；engine 旁路构造时可传入 `task_id=` 但模型字段名用 `task_id: str = ""` 与 trace 对齐——**以 `task_id` 为准**）、`summary: str = ""`（预留，本阶段取空）、`batches: List[PlanBatch] = field(default_factory=list)`；
  - 双迭代命名（D-NAMING=N1 推荐）：`local_query_rounds: Optional[int] = None`（桌面侧每批查询扩展轮数；从 `每批进行2轮` 等表述解析，解析不到为 `None`，**不得填 0 冒充**）、`gptr_iterations: Optional[int] = None`（GPTR 服务侧研究迭代语义；本阶段恒 `None`，注释写明桌面 planner 无法从计划书确定服务侧 `MAX_ITERATIONS`）；
  - 层级/子研究预留：`levels: List[str] = field(default_factory=list)`（实际出现的 layer 去重有序列表，由 batches 派生）、`substudy_ids: List[str] = field(default_factory=list)`（Phase 3 预留，本阶段恒空列表）；
  - 校验：`validate() -> List[str]` 返回问题码列表（如 `empty_plan_text`、`no_batches`、`batch_without_queries`、`unknown_layer`），**只报告不抛异常**（旁路解析不得影响主流程）。
  - 序列化：`to_dict() -> dict`（dataclass asdict + 保证 JSON 安全）；类方法 `from_dict(d)` 过滤未知键（与 `SearchResult.from_dict` 同策略，旧/新产物向前兼容）。
- 纯函数 `infer_layer(title: str) -> str`：先判 `交叉|参照|对标` → `cross`（注意「成熟市场对标」在交叉批标题内，顺序上 cross 先于 micro）；再 `宏观|总量|大盘|规模` → `macro`；`中观|品牌|竞争格局|份额|价格带` → `meso`；`微观|消费者|动销|供应链|产能|成本|渠道终端` → `micro`；`实体|企业|公司` → `entity`；否则 `unknown`。关键词表用模块级常量元组，测试锁定 4 样本标题的判定。
- 不做 LLM 调用、不读文件、不读环境变量、不 import `调研工具`（保持 `shared.planning` 零桌面依赖，可被未来 GPTR 侧/脚本复用）。

### 3.2 Stage A 解析器 `shared/planning/parser.py` 与兼容适配

- `parse_decomposition_plan(plan_text: str, *, plan_id: str = "", task_id: str = "", max_batches: int = 6) -> DecompositionPlan`：
  1. 空/非字符串输入不抛异常：返回 `parse_status=fallback`、`batches=[]`、校验含 `empty_plan_text`（或 `no_batches`）的 plan；
  2. 计算 `source_sha1=hashlib.sha1(plan_text.encode("utf-8")).hexdigest()`、`source_char_count=len(plan_text)`；
  3. 用第 1.3 节验证过的宽松标题正则（`re.compile(..., re.M)`）找全部标题；标题号支持 `0-9` 与 `一二三四五`（可先做中文数字→int 小映射，超出范围按出现顺序编号）；按 `max_batches` 截断；
  4. 块范围 = 当前标题末到下一标题起点（最后一块到文末）；块内逐行收集查询：接受 `- `、`* `、`•`、`数字+./、/）/)` 起始行，剥离标记后 `strip()`，沿用旧约束 `5 < len(q) < 100`，每块最多取前 8 条；遇到非查询形态的小节/加粗段（如 `**迭代说明**：…`）自然不匹配查询正则（长 prose 也会被长度过滤）；
  5. 标题数 >0 → `parse_status=heading_parsed`，构造 `PlanBatch(index=标题号, title=剥离 ** 与【批次N】前缀后的标题文本, layer=infer_layer(title), queries=...)`；标题数 =0 → `parse_status=fallback`，构造 3 个空查询占位批次（index 1/2/3，title 分别 `宏观层`/`中观层`/`微观层`，layer 对应 macro/meso/micro，`queries=[]`），**不复制** engine 的关键词兜底（那是执行层逻辑，保留在 engine 不动）；
  6. 用正则 `每批(?:进行)?\s*(\d{1,2})\s*轮` 在全文找 `local_query_rounds`（取首个匹配 int；样本 `384a4bab` 得 2，其余 `None`）；`gptr_iterations` 恒 `None`；`levels` 按批次顺序去重；
  7. `plan_id` 非空则用传入值（快照测试传固定值便于断言），否则模型自动生成；`task_id` 透传。
- `to_legacy_search_batches(plan: DecompositionPlan, *, max_results: int = 5) -> List[dict]`：返回与 [engine.py L1198](file:///C:/deepsearch/worktrees/provider-unification/调研工具/engine.py#L1198) **同构**的三键 dict 列表 `[{"queries": [q.text ...], "max_results": max_results, "description": b.title[:40]} ...]`，供未来 Phase 3 做新旧解析影子对比；**Phase 2 内无任何生产调用方**（仅测试锁定结构），避免被误读为已接执行链。
- `shared/planning/__init__.py` 仅 re-export 上述公开符号并定义 `__all__`。
- **夹具抽取脚本（仓库外证据目录，Step 2 创建）** `$EVD\scripts\extract_plan_corpus.py`：仅标准库；扫描第 1.3 节三个只读根（可被 argv 追加根）的 `pipeline.json`，取非空 `plan_text`，按 sha1 去重，对每份文本跑密钥正则（命中则打印 `SECRET_SUSPECT` 并以退出码 2 中止，不写夹具），写出 `C:\deepsearch\worktrees\provider-unification\tests\fixtures\plan_snapshots\historical_plans.json`：
  ```json
  {
    "schema": "phase2_plan_corpus.v1",
    "extracted_at": "2026-12-18",
    "note": "verbatim plan_text from read-only historical pipeline.json; offline compatibility fixture",
    "samples": [
      {"sample_id": "<sha1[:8]>", "source_sha1": "<full sha1>", "source_path": "<原始绝对路径>", "char_count": 0, "plan_text": "<逐字>"}
    ]
  }
  ```
  并在 `$EVD\snapshots\corpus_manifest.json` 写 sample_id→source_path/sha1/字符数/标题数的清单（标题数由脚本用同一宽松正则预算，仅供人工核对；测试以夹具重新计算为准）。执行后必须人工打开生成的 JSON 抽查 4 个样本齐全、无密钥形态。

### 3.3 Stage A engine 旁路集成（加法、防御、不改执行路径）

在 `调研工具/engine.py` 做且仅做以下两处加法（均带 `# [Phase2]` 注释）：

1. `generate_plan` 在 L1161（`_extract_plan_key_info` 两行）之后、方法返回前新增一行：
   ```python
   self._record_decomposition_plan()  # [Phase2] 旁路结构化解析+artifact，失败不影响主流程
   ```
2. 在 `generate_plan` 方法之后（或 `_parse_search_batches` 之前）新增方法：
   ```python
   def _record_decomposition_plan(self):  # [Phase2]
       """Phase 2：把 plan_text 旁路解析为 DecompositionPlan 并写独立 artifact。
       不修改 self.search_batches（执行链仍用旧解析器+兜底）。"""
       try:
           from shared.planning import parse_decomposition_plan
           plan = parse_decomposition_plan(
               self.plan_text or "",
               task_id=getattr(self, "_task_id", "") or "",
           )
           self.decomposition_plan = plan
           store = getattr(self, "_state_store", None)
           if store is not None:
               store.save_artifact("decomposition_plan", plan.to_dict())
       except Exception as e:  # 旁路功能永不阻断计划生成
           self.decomposition_plan = None
           logger.warning(f"[分解计划] 旁路解析/落盘失败(不影响主流程): {e}")
   ```
   并在 `__init__` L271 附近以加法初始化 `self.decomposition_plan = None  # [Phase2]`（避免独立测试/未跑 plan 阶段属性缺失）。
- **不**在 `_snapshot_pipeline` 的 dict 中加 `decomposition_plan` 键（保持 `pipeline.json` 既有 schema）；计划修订（GUI 反馈重生成，L7269）会覆盖同名 artifact，符合「最新计划」语义，本阶段不保留版本历史（YAGNI）。
- 测试 23/24 用 `object.__new__(FusionResearchBot)` + 手工属性 + 真实 `TaskStateStore(tmp_path, "t1")` 直接调该方法，不跑 LLM、不跑 `generate_plan` 全流程。

### 3.4 Stage B trace 模型与记录器 `shared/observability/search_trace.py`

- `@dataclass SearchCallRecord`（全部字段带默认值，旧消费方友好）：
  - 身份：`call_id: str = ""`（`__post_init__` 缺省 `sc_<uuid4().hex>`，与 `mat_` 同风格）、`schema_version: str = "search_call.v1"`、`ts_started: str = ""`、`ts_ended: str = ""`、`latency_ms: float = 0.0`；
  - 任务/计划外键（Phase 3/4 预留可空）：`task_id: str = ""`、`plan_id: str = ""`、`substudy_id: str = ""`、`need_id: str = ""`、`batch_id: str = ""`；
  - 批次/调用点归因（合同 §5.5）：`batch_index: Optional[int] = None`、`iteration: Optional[int] = None`、`call_site: str = "SearchManager.search"`、`phase: str = ""`（本阶段允许空/粗粒度，禁止臆造 `final_gap` 等阶段标签——精确 9 调用点阶段标注留待 Phase 3/4 动编排时接）；
  - 查询：`query: str = ""`（安全归一后实际搜索的 query；被守卫/非法拦截时记录送入归一后的原值或截断原文，不记录密钥——query 本身不含 key）、`guard_reason: str = ""`；
  - provider（P2-1）：`requested_provider: str = ""`、`effective_provider: str = ""`；
  - 结果：`outcome: str = ""`（受控字面量：`success`/`empty_results`/`cache_hit`/`dedup_skip`/`budget_skip`/`guard_blocked`/`invalid_query`/`error`）、`result_count: int = 0`、`material_ids: List[str] = field(default_factory=list)`、`error_type: str = ""`；
  - GPTR 预留：`gptr_session_id: str = ""`（本阶段不填充）。
- `class SearchCallTracer`：
  - `__init__(self, task_id: str = "", plan_id: str = "")`：`self._records: List[SearchCallRecord] = []`、`self._lock = threading.Lock()`、`self._task_id=task_id`、`self._plan_id=plan_id`；
  - `bind_task(self, task_id: str)` / `bind_plan(self, plan_id: str)`：加锁更新后续记录的默认外键（已生成记录不回填）；
  - `record(self, **fields) -> SearchCallRecord`：未传 `call_id`/时间戳时补默认；若 fields 未显式给 `task_id/plan_id` 则用 tracer 绑定值；加锁 append；返回记录。**不做文件 IO**；
  - `records(self) -> List[SearchCallRecord]`（返回 list 副本或快照）；`to_dict(self) -> dict`：`{"schema":"search_calls.v1","task_id":...,"plan_id":...,"generated_at":<iso>,"record_count":n,"records":[asdict(r)...]}`；
  - 线程安全测试：20 线程×25 次 `record` → 500 条、call_id 全唯一（`SearchManager.multi_search` 的线程池会并发调用）。
- `shared/observability/__init__.py` re-export `SearchCallTracer/SearchCallRecord` 与 `__all__`。
- 不引入 contextvars 跨线程魔法；批次/迭代上下文由调用参数显式传递（见 3.5）。

### 3.5 Stage B SearchManager 加法埋点（`调研工具/search.py`，行为保持硬门）

1. `SearchManager.__init__` 签名尾部追加 `tracer=None`（在 `on_reserve=None` 之后），方法体加 `self.tracer = tracer  # [Phase2] None 时全部埋点 no-op`。
2. 新增 helper（放在 `search` 方法之前）：
   ```python
   def _trace_search(self, query, *, outcome, started, ts_started,
                     results=None, ctx=None, guard_reason="", error_type=""):  # [Phase2]
       tracer = getattr(self, "tracer", None)
       if tracer is None:
           return
       try:
           ctx = ctx or {}
           mats = []
           for r in (results or []):
               mid = getattr(r, "material_id", "") or ""
               if mid:
                   mats.append(mid)
           tracer.record(
               query=(query or "")[:500],
               outcome=outcome,
               guard_reason=guard_reason,
               error_type=error_type,
               ts_started=ts_started,
               ts_ended=datetime.now().isoformat(),
               latency_ms=(time.perf_counter() - started) * 1000.0,
               requested_provider=getattr(self, "search_provider", "") or "",
               effective_provider=("cache" if outcome == "cache_hit"
                                   else getattr(self, "search_provider", "") or ""),
               result_count=len(results or []),
               material_ids=mats,
               batch_index=ctx.get("batch_index"),
               iteration=ctx.get("iteration"),
               batch_id=ctx.get("batch_id", ""),
               call_site=ctx.get("call_site", "SearchManager.search"),
               phase=ctx.get("phase", ""),
           )
       except Exception:
           logger.debug("[search_trace] 记录失败(不影响搜索)", exc_info=True)
   ```
   注意：`tracer.record(**fields)` 的键必须严格是第 3.4 节 `SearchCallRecord` 已定义字段（上面代码块即为可直接采用的完整键集合，不得自行加入 dataclass 未定义的键——多余键会在 `SearchCallRecord(...)` 构造时抛 TypeError 并被本 helper 的 try/except 吞掉，表现为「没有记录」）；测试 9–15 必须真实收到记录才算 GREEN，测试 16 只锁定「tracer 自身抛异常不影响搜索」。
3. `search()` 签名尾部追加 `_trace_ctx: Optional[dict] = None`（在 `aggressive=False` 之后；纯尾部可选，既有位置/关键字调用全部兼容）；方法体第一行附近加 `_trace_started = time.perf_counter(); _trace_ts0 = datetime.now().isoformat()`；在 7 个返回点分别在 `return` 前插入（示意）：
   - L1745：`self._trace_search(query, outcome="invalid_query", started=_trace_started, ts_started=_trace_ts0, ctx=_trace_ctx, guard_reason=getattr(result, "reason", ""))`；
   - L1750：`outcome="guard_blocked"`；
   - L1766：`outcome="cache_hit", results=results`（在 `results = [...]` 之后、return 之前）；
   - L1772：`outcome="dedup_skip"`；
   - L1779：`outcome="budget_skip"`；
   - L1808：`outcome="empty_results"`；
   - L1845：`outcome="success", results=deduped[:max_results]`（用最终返回的同一列表对象）。
4. `multi_search()` 签名尾部追加 `_trace_ctx: Optional[dict] = None`；把 L1851 的 submit 改为把 ctx 传入每个 `self.search`（保持其余 5 个位置参数不变），例如：
   ```python
   futures = {ex.submit(self.search, q, max_results, True, 1, aggressive,
                        _trace_ctx=_trace_ctx): q for q in queries}
   ```
   并在方法内二次去重后无需额外记录（每次 `search` 已有记录；multi_search 层不造重复 call_id）。
5. `execute_search_batches()` 不改签名；仅把 L1905 调用改为：
   ```python
   _trace_ctx = {"batch_index": batch_idx, "iteration": iteration,
                 "batch_desc": desc, "call_site": "execute_search_batches"}
   results = self.multi_search(current_queries, max_results=max_results,
                               workers=5, aggressive=False, _trace_ctx=_trace_ctx)
   ```
   （ctx 可在循环内每轮新建；`batch_desc` 不是 record 字段，helper 用 `ctx.get` 取已知键，多余键忽略。）
6. **兼容硬门**：不得给 engine 的 9 个 `self.searcher.*` 调用点（`_prefetch_entity_list` L1001、`depth_search` L1382/L1427、`_search_within_budget` L1697、`write_chapters` 内嵌 `_w1` L3040/L3072/L3236、`final_gap_check` L4773、`supplement_search` L4936）加参数；`FakeSearcher`/`FakeAdapter`/monkeypatch 测试必须原样通过。若 Step 8 证明 `_trace_ctx` 贯穿会破坏无法修改的既有 fake（预期不会），降级预案：保留 7 出口记录（不带 batch/iteration），撤销第 4–5 点签名改动，测试 17 改为断言「无 ctx 时记录仍成立」，并在 `phase2_verification.md` 第 6 节记录降级原因——不得通过修改既有测试断言来强行转绿。

### 3.6 Stage B engine 绑定与落盘（`调研工具/engine.py`，与 3.3 同一文件的追加插入）

1. `__init__` L264 构造 SearchManager **之前**：
   ```python
   from shared.observability.search_trace import SearchCallTracer
   self._search_tracer = SearchCallTracer()  # [Phase2]
   ```
   L264-L267 构造调用追加 `tracer=self._search_tracer`；并在 L271 附近初始化 `self._search_tracer` 已在前面完成（注意顺序：tracer 必须先于 SearchManager）。
2. `run()` L7621 `TaskStateStore(...)` 之后加 `self._search_tracer.bind_task(effective_id)  # [Phase2]`。
3. 第 3.3 节 `_record_decomposition_plan` 成功得到 plan 后加 `self._search_tracer.bind_plan(plan.plan_id)  # [Phase2]`（放在 try 内 `self.decomposition_plan = plan` 之后；解析失败不绑定）。
4. 新增 flush 方法并在 `_snapshot_pipeline` L6737 后调用：
   ```python
   def _flush_search_tracer(self):  # [Phase2]
       try:
           store = getattr(self, "_state_store", None)
           tracer = getattr(self, "_search_tracer", None)
           if store is None or tracer is None:
               return
           store.save_artifact("search_calls", tracer.to_dict())
       except Exception as e:
           logger.warning(f"[搜索调用追溯] 落盘失败(不影响主流程): {e}")
   ```
   `_snapshot_pipeline` 末尾（L6737 `})` 之后）加 `self._flush_search_tracer()  # [Phase2]`。阶段快照在 plan/search/gap/outline 后多次触发，同名 artifact 被累计全量记录原子覆盖，与 `materials.json` 落盘模式一致。
5. 不为 tracer 另开文件 IO、不改 `_save_materials`、不改 `pipeline.json`。

### 3.7 行为保持矩阵（评审与 Step 13 核查依据）

| 场景 | Phase 1 终态行为 | Phase 2 后必须一致/预期 |
| --- | --- | --- |
| 既有全部测试（696） | 全绿 | 不修改既有测试（Step 10 可选包除外，仅追加/移动 fixture）仍全绿；新增失败只允许来自新文件 |
| `SearchManager(...)` 既有构造（含 `tests/` 与 `deep_scraper.py` 的位置参数构造） | 无 tracer | `tracer` 默认 None → helper 立即 return；搜索结果、缓存、预算、去重、守卫、返回类型逐字不变 |
| `FakeSearcher.multi_search(queries, max_results, workers, aggressive)`（test_guards） | engine 预算测试通过 | engine 直接调用不传 `_trace_ctx`，fake 签名不被触碰；测试原样通过 |
| `execute_search_batches` 真实批/迭代 | 调 multi_search→search，本地 `max_iterations` 轮次 | 仅多传一个内部可选 ctx；查询序列、sleep、TERMINATE、返回聚合不变；记录额外携带 batch_index/iteration |
| 历史计划书（4 样本） | 旧解析器 0 命中标题→宏/中/微兜底→落盘 3 批 | 旧方法一行不改（测试 21 锁定）；新 parser 旁路产出 4/3/3/3 有效批次视图与 `decomposition_plan.json`；`self.search_batches` 仍由旧方法+`_limit_search_batches` 决定 |
| 无 `_state_store` 的独立 engine 测试/脚本 | snapshot 直接 return | `_record_decomposition_plan`/`_flush_search_tracer` 均 getattr+None 防御，不产生新异常 |
| tracer 自身抛错 | 不存在 | helper 全 try/except + debug 日志，搜索主流程不受影响（测试 16） |
| 真实网络/密钥 | Phase 1 后离线测试 | Phase 2 测试全部合成；Stage A/B 不发起任何新网络调用；不读密钥文件 |
| Git/HEAD | HEAD=14675748，9 路径未提交 | 仍为同一 HEAD；Phase 2 改动在同一工作区叠加，Step 0/13 双快照区分阶段 |

### 3.8 测试增量与文件清单（预估，执行后以 JUnit 实数替换；禁止编造结果）

| 测试文件 | Stage | 函数数 | 覆盖 |
| --- | --- | --- | --- |
| `tests/test_phase2_decomposition_plan.py` | A | 24 | 模型 7 + 解析/快照/兼容 15 + engine 旁路 2（名称见 Step 2） |
| `tests/test_phase2_search_trace.py` | B | 20 | tracer 7 + SearchManager 埋点 11 + engine 落盘 2（名称见 Step 6） |
| `tests/test_phase1_provider_unification.py` 追加（H1，可选） | 加固 | +2 | caplog 前缀 + bocha 桌面包装映射 |
| `tests/test_phase2_provider_credential_consistency.py`（H2，可选） | 加固 | +1 | 四源 provider→凭据 env 一致 |
| `tests/conftest.py` + `test_third_round_search_security.py` fixture 移动（H3，可选） | 加固 | 0 新增 | 仅 fixture 提升，全量复跑验证 |
| **合计** |  | **44（批准 H1+H2 后 47）** | 全量 passed 预期：696 → 约 720（Stage A 后）→ 约 740（Stage B 后）→ 约 743（含 H1+H2）；JUnit tests 属性含 4 skipped 与 subtests，Step 验证以 `failures+errors=0`、`skipped=4`、总数下限为准，passed 实数在 Step 11/12 填写 |

## 4. 改动文件白名单（Step 13 据此做 diff 核查，超出白名单即不合格）

### 4.1 新增（worktree 内，Phase 2）

- `shared/planning/__init__.py`
- `shared/planning/model.py`
- `shared/planning/parser.py`
- `shared/observability/__init__.py`
- `shared/observability/search_trace.py`
- `tests/test_phase2_decomposition_plan.py`
- `tests/test_phase2_search_trace.py`
- `tests/fixtures/plan_snapshots/historical_plans.json`
- `tests/test_phase2_provider_credential_consistency.py`（仅 H2 批准时）
- `tests/conftest.py`（仅 H3 批准时；根目录当前无 conftest）

### 4.2 修改（worktree 内，仅加法式 Phase 2 块，带 `# [Phase2]` 标记）

- `调研工具/engine.py`（Phase 1 未改此文件，Phase 2 是它在本堆叠中的首个阶段改动；仅第 3.3/3.6 节：`__init__` 属性/tracer 构造/传参、`generate_plan` 末尾 1 行、两个新方法、`run()` bind 1 行、`_snapshot_pipeline` 末尾 flush 1 行）
- `调研工具/search.py`（**Phase 1 已在 9 路径内**；Phase 2 仅第 3.5 节：尾部 tracer 参数、`_trace_search` helper、7 出口各 1 行、`search/multi_search/execute_search_batches` 的尾部可选 ctx 贯穿；禁止改动 Phase 1 的 provider 注册表/装配/密钥逻辑 hunk）
- `tests/test_phase1_provider_unification.py`（仅 H1 批准时**追加** 2 个测试函数，不改既有 15 个）
- `tests/test_third_round_search_security.py`（仅 H3 批准时移除本地 `fernet_env` 并改为由根 conftest 提供，纯 fixture 移动，不改测试意图）

### 4.3 明确禁止修改

- `third_party/**`、`gptr_service/**`（含 `gptr_service/api/routes.py`、`gptr_service/core/worker.py`、`gptr_service/config/settings.py`）——D-SERVER-TRACE 未单独批准前零变更；
- `shared/search/**` 下既有文件（尤其 `shared/search/models.py`、`shared/search/manager.py`、`shared/search/providers.py`、`shared/search/__init__.py`）——Phase 2 新能力放两个新包；
- `调研工具/config.py`、`调研工具/cli.py`、`调研工具/main.py`、`调研工具/gui*.py`（若有）、`eval/**`、`docs/**`（主检出本计划文件的复选框勾选除外；worktree 内无 docs）；
- `research_config.json`、`.env*`、`*.key`、`调研工具/research_config.json`；
- `C:\deepsearch\baseline_runs\**`（只读语料源）、`C:\deepsearch\experiment_runs\attribution_20261218\**` 与 `phase1_provider_20261218\phase1_locked_snapshot\**`（只读上游证据；Phase 2 只能写自己的 `phase2_decomposition_trace_20261218\`）；
- 任何 git 写操作（除 Step 14 人工门明确授权的白名单 checkpoint add/commit）。

### 4.4 阶段 diff 可区分性（同一文件堆叠的管理办法）

`调研工具/search.py` 同时含 Phase 1（已在锁定 patch）与 Phase 2 hunk，文件级白名单无法区分阶段。管理手段：①Step 0 把 Phase 1 锁定 patch 与 9 文件副本复制进 `$EVD\phase1_boundary\` 作为阶段起点；②Phase 2 对 `search.py`/`engine.py` 的所有插入带 `# [Phase2]` 标记，评审可按标记与 hunk 识别；③Step 13 生成 `$EVD\phase2_locked_snapshot\phase2_full.patch`（Phase 1+2 全量）与 `phase2_vs_phase1_files\` 副本，并在 `phase2_verification.md` 第 3 节给出「Phase 2 独有变更」清单（新增文件全文 + 两个修改文件中带 `[Phase2]` 标记的块）；④若 Step 14 授权 checkpoint commit，建议 Phase 2 仅 add 第 4.1/4.2 节路径，且由评审 agent 先核对 `git diff -- 调研工具/search.py` 中不含 Phase 1 未解释改动（Phase 1 hunk 已在 `phase1_tracked.patch` 锁定，可做归一化包含比对）。

## 5. 执行步骤

> 命令默认在 Shell 工具中以 cwd=`C:\deepsearch\worktrees\provider-unification` 执行 pytest；复杂校验用 PowerShell here-string。每步完成后勾选对应 `[ ]` 为 `[x]`（由执行 agent 在主检出本文件操作）。

- [x] **Step 0: 阶段边界校验、Phase 2 证据目录与启动快照**（2026-12-18 实跑：卫生脚本 HYGIENE_OK；verify_phase1_boundary.py 退出码 0，PHASE1_BOUNDARY_OK head=14675748dc0c diff_bytes=17541 files=9；phase1_boundary/ 与 snapshots/phase2_start_* 已落盘）

action: ①先复跑 Phase 1 卫生脚本确认堆叠起点未被污染：`$env:PYTHONIOENCODING='utf-8'; python C:\deepsearch\experiment_runs\phase1_provider_20261218\scripts\phase1_hygiene_check.py`（必须末行 `HYGIENE_OK`；若失败立即停止并报告主编排者，不得继续）。②创建目录：`New-Item -ItemType Directory -Force C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\red, C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\junit, C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\scripts, C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\snapshots, C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\reports | Out-Null`。③在 `$EVD\scripts\verify_phase1_boundary.py` 写入下面完整脚本并运行 `python C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\scripts\verify_phase1_boundary.py`（脚本只读 git/快照、只在 `$EVD` 内写 `phase1_boundary\` 与启动状态文件）：

```python
# -*- coding: utf-8 -*-
"""Phase 2 Step 0：校验 Phase 1 锁定边界未被破坏，并固化 Phase 2 启动状态。仅标准库。"""
import subprocess, sys, shutil, pathlib, datetime

WT = pathlib.Path(r"C:\deepsearch\worktrees\provider-unification")
P1 = pathlib.Path(r"C:\deepsearch\experiment_runs\phase1_provider_20261218")
EVD = pathlib.Path(r"C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218")
NINE = [
    "shared/search/providers.py", "shared/search/__init__.py",
    "tests/test_phase1_provider_unification.py",
    "tests/fixtures/provider_responses/bocha_web_search.json",
    "tests/fixtures/provider_responses/deepseek_search.json",
    "tests/test_third_round_gptr.py",
    "调研工具/config.py", "调研工具/search.py", "gptr_service/core/worker.py",
]

def git_bytes(*args):
    return subprocess.run(["git", "-c", "core.quotepath=false", "-C", str(WT)] + list(args),
                          capture_output=True).stdout

def main():
    hyg = subprocess.run([sys.executable, str(P1 / "scripts" / "phase1_hygiene_check.py")],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert hyg.returncode == 0 and "HYGIENE_OK" in hyg.stdout, hyg.stdout[-2000:]
    cur = git_bytes("diff").replace(b"\r\n", b"\n")
    locked = (P1 / "phase1_locked_snapshot" / "phase1_tracked.patch").read_bytes().replace(b"\r\n", b"\n")
    assert cur == locked, ("tracked diff 与 phase1 锁定 patch 归一化不一致", len(cur), len(locked))
    root = P1 / "phase1_locked_snapshot" / "files"
    bad = []
    for rel in NINE:
        a = (root / rel).read_bytes()
        b = (WT / rel).read_bytes()
        if a != b:
            bad.append(rel)
    assert not bad, ("锁定文件副本不一致", bad)
    bdir = EVD / "phase1_boundary"
    bdir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(P1 / "phase1_locked_snapshot" / "phase1_tracked.patch", bdir / "phase1_tracked.patch")
    shutil.copy2(P1 / "phase1_locked_snapshot" / "git_status.txt", bdir / "phase1_git_status.txt")
    shutil.copy2(P1 / "phase1_locked_snapshot" / "head.txt", bdir / "phase1_head.txt")
    (EVD / "snapshots").mkdir(exist_ok=True)
    (EVD / "snapshots" / "phase2_start_status.txt").write_text(
        subprocess.run(["git", "-c", "core.quotepath=false", "-C", str(WT), "status", "--porcelain", "-uall"],
                       capture_output=True, text=True, encoding="utf-8").stdout, encoding="utf-8")
    head = git_bytes("rev-parse", "HEAD").decode().strip()
    assert head.startswith("14675748"), head
    (EVD / "snapshots" / "phase2_start_head.txt").write_text(head + "\n", encoding="utf-8")
    print("PHASE1_BOUNDARY_OK head=%s diff_bytes=%d files=%d" % (head[:12], len(cur), len(NINE)))

if __name__ == "__main__":
    main()
```

loop: until 脚本退出码 0 并打印 `PHASE1_BOUNDARY_OK`
max_iterations: 2
verify:
  type: shell
  command: python C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\scripts\verify_phase1_boundary.py

- [x] **Step 1: Phase 2 基线 JUnit 复跑（696 基线留证）**（2026-12-18 实跑 cwd=$WT：696 passed, 4 skipped, 17 warnings, 2 subtests passed in 28.76s；verify ET 断言通过：junit/baseline_phase2.xml tests=702 skipped=4 failures+errors=0）

action: 以 `$WT` 为 cwd 运行 `$env:PYTHONIOENCODING='utf-8'; python -m pytest tests 调研工具 -q --junitxml=C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\junit\baseline_phase2.xml`；预期 0 failed/0 error、4 skipped、passed=696（与编制时一致；若出现失败，按 Phase 1 Step 2 同样纪律分类：环境/密钥类失败不得复制密钥，停止并报告；不得修改测试制造绿基线）。
loop: until 基线 0 failure/error 或人工确认环境性失败
max_iterations: 2
verify:
  type: shell
  command: python -c "import xml.etree.ElementTree as ET; p=r'C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\junit\baseline_phase2.xml'; r=ET.parse(p).getroot(); ss=[r] if r.tag=='testsuite' else r.findall('testsuite'); f=sum(int(s.get('failures',0))+int(s.get('errors',0)) for s in ss); t=sum(int(s.get('tests',0)) for s in ss); sk=sum(int(s.get('skipped',0)) for s in ss); assert f==0, f; assert sk==4, sk; assert t>=700, t; print('phase2 baseline green: tests=%d skipped=%d'%(t,sk))"

- [x] **Step 2: Stage A RED——历史语料抽取脚本、快照夹具与 24 个失败测试**（2026-12-18 实跑：extract_plan_corpus.py 退出码 0，扫描 30 个 pipeline.json/14 非空/4 唯一，sample 1ddc03d5/384a4bab/7f583921/83fbb7bd 标题预算 4/3/3/0、副本 10/1/2/1，无 SECRET_SUSPECT；夹具 tests/fixtures/plan_snapshots/historical_plans.json 28316B + snapshots/corpus_manifest.json；RED 实跑 22 failed, 2 passed in 1.30s（rc=1），失败为 shared.planning ModuleNotFoundError 与测试23 AttributeError `_record_decomposition_plan`；日志 red/red_step2_stage_a.txt 17113B；verify 输出 STAGE_A_RED_OK samples=4 tests=24 rc=1）

action: ①创建 `$EVD\scripts\extract_plan_corpus.py`（仅标准库；扫描第 1.3 节三个根下所有 `pipeline.json`，取非空 `plan_text`，按 sha1 去重；内置 `sk-[A-Za-z0-9]{20,}`/`Bearer [A-Za-z0-9_-]{20,}` 扫描，命中即退出码 2；按 3.2 节 schema 写 `$WT\tests\fixtures\plan_snapshots\historical_plans.json`，并写 `$EVD\snapshots\corpus_manifest.json`）。运行它并人工/脚本确认 `samples` 长度=4、sample_id 集合恰为 `{1ddc03d5,7f583921,384a4bab,83fbb7bd}`。②创建 `$WT\tests\test_phase2_decomposition_plan.py`：文件头 sys.path 处理复制 `tests/test_search_budget.py` L19-L27（插入 ROOT 与 `调研工具`）；顶层只允许 import 标准库、`pytest`、`pathlib`、`json`、`hashlib`，以及**已存在**的 `import engine`（用于测试 21 的旧解析器表征；若 import engine 引发重依赖问题，改为 `from engine import FusionResearchBot` 并以既有 `tests/test_engine.py` 的 sys.path 写法为准）；**禁止**在顶层 import `shared.planning`（Step 3 才创建，保证 RED 是收集/导入失败而非语法错误），测试体内用 `importlib.import_module("shared.planning")` 延迟导入或在函数内 `from shared.planning import ...`。夹具路径用 `pathlib.Path(__file__).parent / "fixtures" / "plan_snapshots" / "historical_plans.json"`。③24 个测试函数名称逐字固定：

1. `test_plan_id_format_and_uniqueness`
2. `test_batch_and_query_ids_follow_plan_prefix`
3. `test_plan_to_dict_from_dict_roundtrip_ignores_unknown`
4. `test_validate_flags_missing_batches`
5. `test_layer_inferred_from_titles`
6. `test_iteration_naming_fields_distinct_and_serialized`
7. `test_plan_json_is_utf8_safe`
8. `test_corpus_fixture_has_four_unique_samples_with_hashes`
9. `test_sample_1ddc03d5_parses_four_batches_with_layers`
10. `test_sample_7f583921_parses_three_batches`
11. `test_sample_384a4bab_parses_bold_headings_and_local_rounds`
12. `test_sample_83fbb7bd_truncated_uses_fallback`
13. `test_sample_1_first_batch_queries_verbatim`
14. `test_query_cap_is_eight_per_batch`
15. `test_query_line_forms_accepted`
16. `test_non_query_prose_and_headings_ignored`
17. `test_parse_metadata_hash_and_parser_version`
18. `test_empty_text_fallback_without_raise`
19. `test_max_batches_parameter_truncates`
20. `test_to_legacy_search_batches_shape`
21. `test_legacy_engine_parser_characterization_all_fallback`
22. `test_new_parser_coverage_not_below_legacy_on_corpus`
23. `test_record_decomposition_plan_writes_artifact`
24. `test_record_decomposition_plan_failure_is_non_fatal`

关键断言意图（执行时实现细节可调整，意图不得弱化）：测试 9 断言 4 批、index 1-4、layer 序列含 macro/meso/micro/cross；测试 10 断言 3 批 macro/meso/micro；测试 11 断言加粗标题被剥星号识别 3 批且 `plan.local_query_rounds == 2`、`plan.gptr_iterations is None`；测试 12 断言 `parse_status=="fallback"` 且 3 个占位批次 layer 为 macro/meso/micro；测试 13 断言样本 `1ddc03d5` 首批前 3 条 query 逐字等于 `2025年 中国无糖茶饮料 零售额 市场规模 增速`、`2019-2025 无糖茶 市场规模 历史 数据 尼尔森 欧睿`、`无糖茶 无糖纯茶 无糖调味茶 品类 占比 增速 2025`（以夹具逐字为准，若抽取后发现原文空格差异，以夹具实际值更新断言并在 RED 证据说明，不得改夹具文本）；测试 21 用 `bot = object.__new__(FusionResearchBot); bot.cfg={}; bot.topic_keywords=["无糖茶","饮料"]; bot._inject_business_terms_into_batches=lambda batches: batches`，对 4 份文本调 `FusionResearchBot._parse_search_batches(bot, text)`，断言每份返回 3 批且 `[b["description"] for b in ...] == ["宏观层","中观层","微观层"]`、每批 2 条 query（锁定旧兜底；若实际 `_inject`/属性依赖导致无法这样构造，可改用 `tests/test_engine.py` 既有 fixture 构造真实 bot，但不得修改生产代码来方便测试）；测试 22 对每样本断言 `len(new_plan.batches) >= len(legacy_batches) == 3`；测试 23/24 按第 3.3 节用真实 `TaskStateStore(tmp_path/"out", "t1")` 与 `object.__new__` 轻量 bot（手工赋 `plan_text`/`_state_store`/`decomposition_plan`），23 断言 `store.load_artifact("decomposition_plan")["batches"]` 长度 4 且含 `plan_id`，24 用 monkeypatch 令 parser 抛错并断言方法不抛、`bot.decomposition_plan is None`。④运行 RED 并存证：`$env:PYTHONIOENCODING='utf-8'; python -m pytest tests/test_phase2_decomposition_plan.py -q 2>&1 | Tee-Object -FilePath C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\red\red_step2_stage_a.txt`，必须非 0 且失败指向 `shared.planning` 缺失或 `_record_decomposition_plan` 缺失（测试 23/24 在 Step 4 前也预期失败）；若意外全绿必须补强断言。
loop: until 夹具 4 样本齐全且 RED 退出码非 0、失败原因正确
max_iterations: 2
verify:
  type: shell
  command: @'
import json, pathlib, subprocess, sys
wt = pathlib.Path(r"C:\deepsearch\worktrees\provider-unification")
fx = wt/"tests"/"fixtures"/"plan_snapshots"/"historical_plans.json"
assert fx.is_file(), "fixture missing"
data = json.loads(fx.read_text(encoding="utf-8"))
ids = {s["sample_id"] for s in data["samples"]}
assert ids == {"1ddc03d5","7f583921","384a4bab","83fbb7bd"}, ids
tf = wt/"tests"/"test_phase2_decomposition_plan.py"
txt = tf.read_text(encoding="utf-8")
names = ["test_plan_id_format_and_uniqueness","test_batch_and_query_ids_follow_plan_prefix","test_plan_to_dict_from_dict_roundtrip_ignores_unknown","test_validate_flags_missing_batches","test_layer_inferred_from_titles","test_iteration_naming_fields_distinct_and_serialized","test_plan_json_is_utf8_safe","test_corpus_fixture_has_four_unique_samples_with_hashes","test_sample_1ddc03d5_parses_four_batches_with_layers","test_sample_7f583921_parses_three_batches","test_sample_384a4bab_parses_bold_headings_and_local_rounds","test_sample_83fbb7bd_truncated_uses_fallback","test_sample_1_first_batch_queries_verbatim","test_query_cap_is_eight_per_batch","test_query_line_forms_accepted","test_non_query_prose_and_headings_ignored","test_parse_metadata_hash_and_parser_version","test_empty_text_fallback_without_raise","test_max_batches_parameter_truncates","test_to_legacy_search_batches_shape","test_legacy_engine_parser_characterization_all_fallback","test_new_parser_coverage_not_below_legacy_on_corpus","test_record_decomposition_plan_writes_artifact","test_record_decomposition_plan_failure_is_non_fatal"]
missing = [n for n in names if n not in txt]
assert not missing, missing
r = subprocess.run([sys.executable,"-m","pytest",str(tf),"-q"],cwd=str(wt),capture_output=True,text=True,encoding="utf-8",errors="replace")
assert r.returncode != 0, "Stage A tests unexpectedly green"
out = (r.stdout or "")+(r.stderr or "")
assert ("shared.planning" in out) or ("ImportError" in out) or ("AttributeError" in out) or ("ModuleNotFoundError" in out), out[-1200:]
print("STAGE_A_RED_OK samples=4 tests=%d rc=%s" % (len(names), r.returncode))
'@ | python -

- [x] **Step 3: Stage A GREEN-1——实现 shared/planning 模型与解析器（测试 1–22）**（2026-12-18 实跑：首跑 21 passed/1 failed（纯空白文本未报 empty_plan_text），修正 parser 空输入分支 source_char_count=0 后复跑 `22 passed, 2 deselected in 0.69s`；`python -m py_compile shared/planning/__init__.py model.py parser.py` 退出码 0）

action: 按第 3.1/3.2 节新增 `shared/planning/__init__.py`、`model.py`、`parser.py`（纯标准库）；不碰 engine.py/search.py。先跑 `$env:PYTHONIOENCODING='utf-8'; python -m pytest tests/test_phase2_decomposition_plan.py -q -k "not record_decomposition_plan"`（选中测试 1–22；名称含 `record_decomposition_plan` 的只有 23/24），循环修复直到全绿；再 `python -m py_compile shared/planning/__init__.py shared/planning/model.py shared/planning/parser.py`。若测试 21 因 engine 导入副作用失败，优先按其注释改用 `tests/test_engine.py` 既有构造方式，不得改 `_parse_search_batches` 生产逻辑。
loop: until `-k "not record_decomposition_plan"` 退出码 0 且 py_compile 通过
max_iterations: 3
verify:
  - type: shell
    command: python -m pytest tests/test_phase2_decomposition_plan.py -q -k "not record_decomposition_plan"
  - type: shell
    command: python -m py_compile shared/planning/__init__.py shared/planning/model.py shared/planning/parser.py

- [x] **Step 4: Stage A GREEN-2——engine 旁路 decomposition_plan artifact（测试 23–24 + engine 回归）**（2026-12-18 实跑：engine.py 三处 `[Phase2]` 加法——__init__ L272 `self.decomposition_plan=None`、generate_plan 末尾 L1164 调用、L1166-L1185 新增 `_record_decomposition_plan`；`pytest tests/test_phase2_decomposition_plan.py -q` → 24 passed in 1.01s；回归子集命令退出码 0，113 passed in 1.29s（test_query_guard_v123 34 + test_search_budget 22 + test_third_round_search_security 46 + test_guards 11；调研工具/test_engine.py 的 EngineTestSuite 不匹配 pytest Test* 类模式，既存 0 收集，独立脚本不在本阶段白名单）；engine.py/测试/py_compile 退出 0）

action: 按第 3.3 节在 `调研工具/engine.py` 做三处加法（`__init__` 的 `self.decomposition_plan = None`、`generate_plan` 末尾 1 行调用、新增 `_record_decomposition_plan` 方法，均带 `# [Phase2]`）；不改 `_parse_search_batches`、不改 `_snapshot_pipeline`（flush 是 Stage B 的 Step 9）。运行 `python -m pytest tests/test_phase2_decomposition_plan.py -q`（24 个全绿）；再跑 engine/守卫/预算/安全/查询守卫回归子集：`python -m pytest 调研工具/test_engine.py 调研工具/test_guards.py tests/test_search_budget.py tests/test_third_round_search_security.py tests/test_query_guard_v123.py -q`。
loop: until 两条 verify 均退出码 0
max_iterations: 3
verify:
  - type: shell
    command: python -m pytest tests/test_phase2_decomposition_plan.py -q
  - type: shell
    command: python -m pytest 调研工具/test_engine.py 调研工具/test_guards.py tests/test_search_budget.py tests/test_third_round_search_security.py tests/test_query_guard_v123.py -q

- [x] **Step 5: Stage A 全量回归与 JUnit（预期约 720 passed）**（2026-12-18 实跑：`pytest tests 调研工具 -q --junitxml=...\junit\stage_a_full.xml` → **720 passed, 4 skipped, 17 warnings, 2 subtests passed in 28.87s**（696+24，增量恰为 24）；ET verify 退出 0：`stage A full green: tests=726 skipped=4`（failures=0/errors=0；726 含 2 subtests），suite time=28.867s；`junit/stage_a_full.xml` 与别名 `junit/phase2_stageA.xml` 同内容 105954B；5 文件 py_compile 退出 0；范围=G0 Stage A，Step 6–14 未执行。报告 `experiment_runs/phase2_decomposition_trace_20261218/reports/stage_a_report.md`）

action: cwd=`$WT` 运行 `$env:PYTHONIOENCODING='utf-8'; python -m pytest tests 调研工具 -q --junitxml=C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\junit\stage_a_full.xml`；目标 0 failed/0 error、skipped=4、passed≈720（696+24；以实数为准，若增量不是 24 必须在报告解释）。失败则回对应 Step 修复，最多 3 轮；不得修改既有测试断言迁就实现。随后 `python -m py_compile shared/planning/__init__.py shared/planning/model.py shared/planning/parser.py 调研工具/engine.py tests/test_phase2_decomposition_plan.py`。**范围检查点**：若 G0 批准范围为 A（仅 Stage A），本 Step 完成后跳到 Step 11（改用 Stage A 口径：无 Stage B 文件时全量仍约 720）、Step 12 报告（章节按 A 范围填写）、Step 13 卫生（允许集合不含 Stage B 路径）、Step 14 评审；若批准 C/B，继续 Step 6（B 从 Step 6 开始；纯 B 范围下 Step 2–5 标记跳过且白名单不含 planning）。
loop: until 全量 0 failure/error 且 py_compile 通过
max_iterations: 3
verify:
  type: shell
  command: python -c "import xml.etree.ElementTree as ET; p=r'C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\junit\stage_a_full.xml'; r=ET.parse(p).getroot(); ss=[r] if r.tag=='testsuite' else r.findall('testsuite'); f=sum(int(s.get('failures',0))+int(s.get('errors',0)) for s in ss); t=sum(int(s.get('tests',0)) for s in ss); sk=sum(int(s.get('skipped',0)) for s in ss); assert f==0, ('f/e=%d'%f); assert sk==4, sk; assert t>=724, t; print('stage A full green: tests=%d skipped=%d'%(t,sk))"

- [x] **Step 6: Stage B RED——20 个 search trace 失败测试**（2026-12-18 实跑 cwd=$WT：`19 failed, 1 passed in 1.27s`，rc=1；18 个 ModuleNotFoundError: shared.observability + 测试 8 AttributeError: tracer；唯一通过为测试 18 旧 multi_search 形态兼容表征（基线已存在，同 Stage A RED 22f/2p 口径，未删测试）；verify_step6_red.py 输出 `STAGE_B_RED_OK tests=20 rc=1 tail=19 failed, 1 passed`；日志 `red/red_step6_stage_b.txt`（18497 B）、`red/red_step6_verify.txt`）

action: 创建 `$WT\tests\test_phase2_search_trace.py`，sys.path 同 Step 2；顶层不 import `shared.observability`（函数内延迟导入）；SearchManager 构造参考 `tests/test_search_budget.py` 的 `make_manager`（cfg `{"enable_search_cache": True, "output_dir": "", "enable_browser_enhance": False}`、`llm=SimpleNamespace(available=False)`、`budget=` 可选），用合成 FakeAdapter（返回 shared `SearchResult` 或桌面 `SearchResult` 均可，后者经 config 再导出）；缓存用例 monkeypatch `manager.cache.get` 返回 `[result.to_dict()]`，去重/预算用例 monkeypatch `should_skip`/`reserve_external_query`。20 个函数名称逐字固定：

1. `test_call_id_format_and_uniqueness`
2. `test_record_carries_nullable_foreign_keys`
3. `test_tracer_concurrent_records_are_thread_safe`
4. `test_bind_task_and_plan_propagate_to_new_records`
5. `test_to_dict_schema_is_json_serializable`
6. `test_record_timestamps_and_nonnegative_latency`
7. `test_tracer_records_provider_fields`
8. `test_manager_default_tracer_none_behavior_unchanged`
9. `test_success_records_call_with_material_ids`
10. `test_invalid_query_records_outcome_and_reason`
11. `test_guard_blocked_records_outcome`
12. `test_cache_hit_records_outcome_without_adapter_call`
13. `test_dedup_skip_records_outcome`
14. `test_budget_skip_records_outcome`
15. `test_empty_results_records_outcome`
16. `test_tracer_exception_never_breaks_search`
17. `test_batch_iteration_context_propagates_through_workers`
18. `test_multi_search_without_ctx_keeps_legacy_call_shape`
19. `test_flush_search_tracer_writes_search_calls_artifact`
20. `test_snapshot_pipeline_flushes_search_calls`

断言意图：1 断言 `call_id.startswith("sc_")` 且 100 条唯一；2 断言空外键默认 `""` 且记录可 JSON 序列化；3 并发 20×25 后 `len(records)==500` 且 id 唯一；4 bind 后新记录带新 task/plan、旧记录不回填；5 信封 `schema=="search_calls.v1"` 且含 `record_count`；6 时间戳 ISO 字符串、`latency_ms>=0`；7 requested/effective provider 字段存在且默认 manager 下 requested=`deepseek`；8 不设 tracer 时 search 行为与返回不变（FakeAdapter 结果数一致）；9 成功路径恰好 1 条 outcome=`success`、`material_ids==[结果 material_id]`、result_count=1；10 空串 outcome=`invalid_query` 且 guard_reason 非空；11 monkeypatch `_allow_external_query`→False 得 `guard_blocked`；12 cache.get 返回合成缓存得 `cache_hit` 且 adapter search 调用计数 0；13 `should_skip`→True 得 `dedup_skip`；14 `reserve_external_query`→False 得 `budget_skip`；15 FakeAdapter 返回 `[]` 得 `empty_results`；16 tracer.record 被 monkeypatch 为抛 RuntimeError 时 search 仍正常返回；17 按第 3.5 节构造 2 批×max_iterations=2、monkeypatch `_generate_refined_queries` 返回 `["q-refined"]`，收集记录的 `(batch_index, iteration)` 集合覆盖 `(0,0)/(0,1)/(1,0)/(1,1)`（允许 cache/dedup outcome，但 ctx 必须在所有出口透传）；18 直接 `manager.multi_search(["q"])` 不传 ctx 不报错（兼容旧调用形态）；19 用真实 `TaskStateStore(tmp_path/"out","t2")` + `object.__new__` bot 赋 `_state_store`/`_search_tracer`（预放 1 条 record），调 `FusionResearchBot._flush_search_tracer(bot)`，`load_artifact("search_calls")["record_count"]==1`；20 按第 1.4 节 `_snapshot_pipeline` 字典键用轻量 stub 赋齐 `raw_task/refined_task/plan_text/plan_directions/plan_core_questions/plan_coverage/search_batches/outline/zero_draft/chapters_md/_material_assessment`、`state=SimpleNamespace(search_budget=20,search_spent=1)`、`_outline_version=lambda:"h"`、`_state_store`、`_search_tracer`，调 `_snapshot_pipeline()` 后 `load_artifact("pipeline")` 与 `load_artifact("search_calls")` 均存在。运行 RED：`$env:PYTHONIOENCODING='utf-8'; python -m pytest tests/test_phase2_search_trace.py -q 2>&1 | Tee-Object -FilePath C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\red\red_step6_stage_b.txt`，必须非 0 且指向 `shared.observability`/tracer 缺失。
loop: until RED 退出码非 0 且失败原因正确
max_iterations: 2
verify:
  type: shell
  command: @'
import pathlib, subprocess, sys
wt = pathlib.Path(r"C:\deepsearch\worktrees\provider-unification")
tf = wt/"tests"/"test_phase2_search_trace.py"
txt = tf.read_text(encoding="utf-8")
names = ["test_call_id_format_and_uniqueness","test_record_carries_nullable_foreign_keys","test_tracer_concurrent_records_are_thread_safe","test_bind_task_and_plan_propagate_to_new_records","test_to_dict_schema_is_json_serializable","test_record_timestamps_and_nonnegative_latency","test_tracer_records_provider_fields","test_manager_default_tracer_none_behavior_unchanged","test_success_records_call_with_material_ids","test_invalid_query_records_outcome_and_reason","test_guard_blocked_records_outcome","test_cache_hit_records_outcome_without_adapter_call","test_dedup_skip_records_outcome","test_budget_skip_records_outcome","test_empty_results_records_outcome","test_tracer_exception_never_breaks_search","test_batch_iteration_context_propagates_through_workers","test_multi_search_without_ctx_keeps_legacy_call_shape","test_flush_search_tracer_writes_search_calls_artifact","test_snapshot_pipeline_flushes_search_calls"]
missing=[n for n in names if n not in txt]
assert not missing, missing
r = subprocess.run([sys.executable,"-m","pytest",str(tf),"-q"],cwd=str(wt),capture_output=True,text=True,encoding="utf-8",errors="replace")
assert r.returncode != 0
out=(r.stdout or "")+(r.stderr or "")
assert ("shared.observability" in out) or ("ImportError" in out) or ("AttributeError" in out) or ("ModuleNotFoundError" in out), out[-1200:]
print("STAGE_B_RED_OK tests=%d rc=%s" % (len(names), r.returncode))
'@ | python -

- [x] **Step 7: Stage B GREEN-1——实现 shared/observability trace 模块（测试 1–7）**（2026-12-18 实跑：`7 passed, 13 deselected in 0.70s`；`python -m py_compile shared/observability/__init__.py shared/observability/search_trace.py` rc=0；日志 `green/step7_tracer_green.txt`）

action: 按第 3.4 节新增 `shared/observability/__init__.py`、`search_trace.py`（仅标准库 dataclasses/threading/uuid/datetime/json）；运行 `python -m pytest tests/test_phase2_search_trace.py -q -k "call_id or foreign_keys or concurrent or bind_task or to_dict_schema or timestamps or provider_fields"` 转绿；`python -m py_compile shared/observability/__init__.py shared/observability/search_trace.py`。
loop: until 选中 7 测试全绿且 py_compile 通过
max_iterations: 3
verify:
  - type: shell
    command: python -m pytest tests/test_phase2_search_trace.py -q -k "call_id or foreign_keys or concurrent or bind_task or to_dict_schema or timestamps or provider_fields"
  - type: shell
    command: python -m py_compile shared/observability/__init__.py shared/observability/search_trace.py

- [x] **Step 8: Stage B GREEN-2——SearchManager 加法埋点与 ctx 贯穿（测试 8–18 + 搜索回归）**（2026-12-18 实跑：Stage B `-k` 11 项 `11 passed, 9 deselected in 4.68s`；计划指定搜索回归 7 文件 `163 passed in 2.89s` rc=0（tests/test_search_budget、third/fourth_round_search_security、query_guard_v123、phase1_provider_unification、调研工具/test_deepseek_adapters、test_guards）；日志 `green/step8_manager_green.txt`、`green/step8_search_regression.txt`。计划文字校正 1 处：search() 顶部时间戳改为仅 tracer 存在时采集，兼容 test_query_guard_v123 对 search_module.datetime 的轻量 fake）

action: 按第 3.5 节修改 `调研工具/search.py`（全部带 `# [Phase2]`）：尾部 `tracer=None`、`_trace_search` helper（严格只传 `SearchCallRecord` 已定义字段，不写示意中的占位键）、`search()` 尾部 `_trace_ctx` 参数与计时、7 返回点记录、`multi_search` 尾部 ctx 与 submit 透传、`execute_search_batches` L1905 调用 ctx。先跑测试 8–18（用 `-k` 表达式：`manager_default or success_records or invalid_query_records or guard_blocked or cache_hit_records or dedup_skip or budget_skip or empty_results or tracer_exception or batch_iteration or multi_search_without_ctx`）；再跑搜索/预算/安全/Phase1 provider 回归：`python -m pytest tests/test_search_budget.py tests/test_third_round_search_security.py tests/test_fourth_round_search_security.py tests/test_query_guard_v123.py tests/test_phase1_provider_unification.py 调研工具/test_deepseek_adapters.py 调研工具/test_guards.py -q`。若触发第 3.5 节降级预案，按预案撤销 ctx 贯穿并在 verification 记录，测试 17 意图相应改为无 ctx 记录成立（仅此一个新测试可在证据充分时调整，须在报告中说明，既有测试一律不动）。
loop: until 两条 verify 退出码 0
max_iterations: 3
verify:
  - type: shell
    command: python -m pytest tests/test_phase2_search_trace.py -q -k "manager_default or success_records or invalid_query_records or guard_blocked or cache_hit_records or dedup_skip or budget_skip or empty_results or tracer_exception or batch_iteration or multi_search_without_ctx"
  - type: shell
    command: python -m pytest tests/test_search_budget.py tests/test_third_round_search_security.py tests/test_fourth_round_search_security.py tests/test_query_guard_v123.py tests/test_phase1_provider_unification.py 调研工具/test_deepseek_adapters.py 调研工具/test_guards.py -q

- [x] **Step 9: Stage B GREEN-3——engine 绑定 tracer 与 search_calls artifact（测试 19–20 + engine 回归）**（2026-12-18 实跑：`tests/test_phase2_search_trace.py` 全量 `20 passed in 4.78s` rc=0；计划指定 engine 回归 `tests/test_phase2_decomposition_plan.py 调研工具/test_engine.py 调研工具/test_guards.py tests/test_search_budget.py` → `57 passed in 1.32s` rc=0（24+0+11+22；test_engine.py 类名不收集同 Stage A）；额外全量安全回归 `python -m pytest tests 调研工具 -q` → `740 passed, 4 skipped, 2 subtests passed in 33.46s` rc=0（无 JUnit，仅文本 `green/step9_full_safety.txt`）；离线端到端样例 `scripts/demo_search_calls_artifact.py` → `reports/stage_b_demo_artifact.txt` 与 `sample_output/任务状态/demo-task/artifacts/search_calls.json`（3 记录，schema search_calls.v1）。计划文字校正：bind_plan 改 getattr 防御，兼容 Stage A object.__new__ 夹具无 `_search_tracer`）

action: 按第 3.6 节修改 `调研工具/engine.py`：`__init__` 先构造 `self._search_tracer` 并向 SearchManager 传 `tracer=`；`run()` L7621 后 `bind_task(effective_id)`；`_record_decomposition_plan` 内成功解析后 `bind_plan(plan.plan_id)`；新增 `_flush_search_tracer` 并在 `_snapshot_pipeline` 末尾调用。运行 `python -m pytest tests/test_phase2_search_trace.py -q`（20 全绿）与 `python -m pytest 调研工具/test_engine.py 调研工具/test_guards.py tests/test_search_budget.py -q`；`python -m py_compile 调研工具/engine.py 调研工具/search.py tests/test_phase2_search_trace.py`。
loop: until 两条 pytest 与 py_compile 均退出码 0
max_iterations: 3
verify:
  - type: shell
    command: python -m pytest tests/test_phase2_search_trace.py -q
  - type: shell
    command: python -m pytest 调研工具/test_engine.py 调研工具/test_guards.py tests/test_search_budget.py -q

- [x] **Step 10: 可选加固包（仅 G0 批准的 H1/H2/H3；未批准则整步跳过并在报告注明）**（2026-12-18 B2 实跑，D-HARDEN=H1+H2+H3 全量：H1 在 `tests/test_phase1_provider_unification.py` 末尾追加 2 测试（L312 `test_phase2_caplog_locks_deepseek_guard_reject_prefix`、L326 `test_phase2_desktop_shared_bocha_wrapper_maps_material_id`，既有 15 测试未改），单文件 `17 passed in 0.62s`；H2 新建 `tests/test_phase2_provider_credential_consistency.py`（105 行）单测试对齐 ProviderSpec.credential_env/SEARCH_KEY_ENV_BY_PROVIDER/DESKTOP_SUPPORTED_PROVIDERS/apply_config_to_env 四事实源（tavily 不入 worker 映射、config 归一回退 deepseek），计划 verify 两文件 `18 passed in 0.72s`；H3 经 G0 明确授权新建 `tests/conftest.py`（25 行，合成 Fernet key 的 fernet_env），`tests/test_third_round_search_security.py` 删本地 fixture（numstat 1+/5-）改引用 conftest、断言语义不变，该文件 `46 passed in 0.78s`；测试增量 H1/H2/H3=+2/+1/0；证据 `green/step10_h1_phase1_file.txt`、`green/step10_h1_h2_verify.txt`、`green/step10_h3_security_after_move.txt`。白名单复核：计划 §4.1 L379/§4.2 L386 已条件列出 conftest 与安全测试，G0 全量批准即激活，无白名单外路径；无需 `调研工具/conftest.py`，唯一使用方在 tests/ 子树）

action:
- **H1（推荐）**：在 `$WT\tests\test_phase1_provider_unification.py` **末尾追加** 2 个测试（不改既有 15 个）：`test_phase2_caplog_locks_deepseek_guard_reject_prefix`：构造 `search_module.SharedProviderAdapter("deepseek", api_key="k")`（或直接用 `search_module.DeepSeekAdapter("k")`，其 `log_label=="DeepSeekAdapter"`），用会被守卫拒绝的 query（参考既有守卫测试中的非法/空查询构造）调 `.search(...)`，以 `caplog.at_level(logging.INFO, logger=...)` 断言日志记录含逐字前缀 `[查询守卫拒绝] DeepSeekAdapter reason=`；若 logger 名不好捕获，可对 `search_module.logger` 用 `caplog.at_level(logging.INFO)`。`test_phase2_desktop_shared_bocha_wrapper_maps_material_id`：mock `shared.search.providers` 注册表或 `shared.search.adapters.requests.post` 返回 `tests/fixtures/provider_responses/bocha_web_search.json`（沿用 Phase 1 测试 6 的 patch 路径），调 `search_module.SharedProviderAdapter("bocha", api_key="test-bocha-key").search("储能电芯", 5)`，断言返回的桌面 `SearchResult` 列表非空、首条 `material_id` 为 `mat_` 前缀非空字符串、`source` 相关映射为 bocha（以 `_shared_to_search_result` 实际字段为准）。运行 `python -m pytest tests/test_phase1_provider_unification.py -q`（17 个全绿）。
- **H2（推荐）**：新建 `$WT\tests\test_phase2_provider_credential_consistency.py`（sys.path 同既有 worker 测试；导入 `shared.search.providers`、`search.DESKTOP_SUPPORTED_PROVIDERS`，并按 `tests/test_third_round_gptr.py` 的方式导入 `gptr_service.core.worker` 的 `SEARCH_KEY_ENV_BY_PROVIDER`；若 gptr 导入需要桩，复用该文件顶部的 `sys.modules`/path 处理）。单测试 `test_provider_credential_env_facts_are_consistent` 断言：deepseek 在三处（ProviderSpec.credential_env、worker 映射、config 归一白名单可通过 `import config` 后检查其归一函数/常量——若 config 无独立常量则断言 `config.apply_config_to_env` 对 `search_provider="deepseek"` 写入 `DEEPSEEK_API_KEY`，用 monkeypatch env）均指向 `DEEPSEEK_API_KEY`；bocha 均指向 `BOCHA_API_KEY`；`DESKTOP_SUPPORTED_PROVIDERS` 含二者。运行该文件转绿。
- **H3（缓行，默认不做）**：仅当用户明确批准：新建 `$WT\tests\conftest.py`，把 `tests/test_third_round_search_security.py` 约 L46-L49 的 `fernet_env` fixture（含 `XIAOZUI_ENCRYPTION_KEY` 合成密钥与必要 env/临时 HOME 处理）上移为根 conftest 的 `@pytest.fixture`；原文件删除本地定义、保留用例名；随后**必须全量** `python -m pytest tests 调研工具 -q` 确认 fixture 提升未影响其他收集（预期仍 0 失败）。
verify:
  type: shell
  command: python -m pytest tests/test_phase1_provider_unification.py tests/test_phase2_provider_credential_consistency.py -q

- [x] **Step 11: Phase 2 全量回归、JUnit 与编译核查**（2026-12-18 B2 实跑：cwd=WT 全量 `python -m pytest tests 调研工具 -q --junitxml=C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\junit\phase2_full.xml` → `743 passed, 4 skipped, 17 warnings, 2 subtests passed in 32.81s` rc=0（`green/step11_full_regression.txt`）；`junit/phase2_full.xml` 根 testsuites 含单 testsuite：**tests=749 failures=0 errors=0 skipped=4 time=32.801**，计划 L658 ET 断言（未设 PHASE2_MIN_TESTS，默认 low=744）复跑输出 `phase2 full green: tests=749 skipped=4 low=744`（`reports/step11_junit_verify.txt`）；CLI passed 增量链 696→720(+24 StageA)→740(+20 StageB)→743(+2 H1 +1 H2；H3 +0)，JUnit tests 链 702→726(+24)→749(+23=20+3，含 4 skipped+2 subtests)；4 skipped 与 17 条 test_third_round_cli_packaging.py:405 既有 DeprecationWarning 同基线；编译核查 `scripts/phase2_compile_check.py` 以 `git status -uall` 实际 18 个 .py 为准全部 py_compile OK：`PHASE2_COMPILE_OK files=18`（`green/step11_py_compile.txt`））

action: cwd=`$WT` 运行 `$env:PYTHONIOENCODING='utf-8'; python -m pytest tests 调研工具 -q --junitxml=C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\junit\phase2_full.xml`；目标 0 failed/0 error、skipped=4；passed 实数按批准范围填写（C 无加固预期约 740；C+H1+H2 约 743；A 约 720；允许 subtests 计数小幅差异，以 failures/errors=0 与下限断言为准）。失败回对应 Step 修复，最多 3 轮；不得修改或删除既有测试断言（Step 8 已记录的降级例外与 H3 fixture 移动除外，且必须在 verification 说明）。运行 `python -m py_compile shared/planning/__init__.py shared/planning/model.py shared/planning/parser.py shared/observability/__init__.py shared/observability/search_trace.py 调研工具/engine.py 调研工具/search.py tests/test_phase2_decomposition_plan.py tests/test_phase2_search_trace.py`（H2/H3 批准时追加对应文件）。**范围 A 注意**：本 Step 默认下限 744 对应方案 C；若 G0 批准范围为 A（仅 Stage A，24 个新测试，收集总数 700→724），运行 verify 前先在同一 Shell 调用中设 `$env:PHASE2_MIN_TESTS='724';`（PowerShell 中作为命令前缀与 pytest 命令用 `;` 分隔），verify 脚本读取该环境变量作为下限；方案 C 不设置时默认 744（C+H1+H2 实际约 747，仍满足）。
loop: until 全量 0 failure/error 且 py_compile 通过
max_iterations: 3
verify:
  type: shell
  command: python -c "import os, xml.etree.ElementTree as ET; p=r'C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\junit\phase2_full.xml'; r=ET.parse(p).getroot(); ss=[r] if r.tag=='testsuite' else r.findall('testsuite'); f=sum(int(s.get('failures',0))+int(s.get('errors',0)) for s in ss); t=sum(int(s.get('tests',0)) for s in ss); sk=sum(int(s.get('skipped',0)) for s in ss); low=int(os.environ.get('PHASE2_MIN_TESTS','744')); assert f==0, ('failures/errors=%d'%f); assert sk==4, sk; assert t>=low, ('tests=%d low=%d'%(t,low)); print('phase2 full green: tests=%d skipped=%d low=%d'%(t,sk,low))"

- [x] **Step 12: 编写 phase2_verification.md（七个固定二级标题）**（2026-12-18 B2 实跑：`C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\phase2_verification.md` 已写入（中文，34206 字符），含逐字七标题 §1 执行环境/范围门/worktree、§2 测试结果、§3 变更清单与阶段边界、§4 验收门核对、§5 Phase0 合同与 Phase1 评审处置、§6 限制/降级/遗留、§7 未执行事项与 Phase3 建议；计划 L674 断言 rc=0：`phase2 verification ok chars= 34206`，输出存 `reports/step12_verify.txt`）

action: 写 `C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\phase2_verification.md`（中文），必须包含以下二级标题（逐字）：

1. `## 1. 执行环境、范围门与 worktree`（记录 G0 实际批准的 D-SCOPE/D-NAMING/D-ENGINE/D-HARDEN/D-COMMIT/D-SERVER-TRACE 选择、日期、HEAD、同一堆叠 worktree）
2. `## 2. 测试结果（Phase 1 基线 vs Stage A vs Phase 2 终态）`（用 baseline_phase2.xml/stage_a_full.xml/phase2_full.xml 的实数填 tests/passed/failures/errors/skipped/耗时；禁止编造；记录新增测试函数实数与 H1/H2/H3 处置）
3. `## 3. 变更清单与阶段边界`（逐文件说明；列 Phase 2 新增文件、`engine.py`/`search.py` 的 `# [Phase2]` 块位置与意图；引用 `phase1_boundary/` 与 Step 13 的 `phase2_locked_snapshot/`；说明 search.py 中 Phase 1/2 hunk 区分方式）
4. `## 4. 设计文档 Phase 2 验收门逐条核对`（历史解析成功率：4/3/3/0 标题批次、旧解析器 3 兜底表征、新解析覆盖 ≥ 旧；可人工审阅：`decomposition_plan.json` 与 `search_calls.json` 的 schema/示例路径；零新增真实搜索调用：全部测试离线、Stage A 不接执行；Q-ITER 命名冻结 N1/N2 实际选择与未决部分）
5. `## 5. Phase 0 埋点合同与 Phase 1 评审项处置`（合同第 5 节 9 项中本 Phase 落地的第 7 项及 `batch_index/iteration/provider/material_id/timestamps` 字段，明确未覆盖项与原因；P2-1 双 provider 字段落地；P2-2/P3-1/P3-2 按 H1/H2/H3 实际批准记录）
6. `## 6. 已知限制、降级与遗留观察`（至少含：无服务端/GPTR 端到端 trace、`phase` 阶段标签粗粒度、JSON 非 JSONL、Q-ITER 默认值/UI 未决、两套 SearchManager 未合并、未读密钥文件、行号漂移；若触发 Step 8 降级必须逐字记录）
7. `## 7. 未执行事项与 Phase 3 准入建议`（未做真实 API/花费、未 commit 或记录 Step 14 授权结果、未做 Phase 3 编排/Phase 4 账本/Phase 5 GUI；给出 Phase 3 启动前建议：独立评审通过、checkpoint 策略、trace 字段在探针中的使用方式、Q-MAP/Q-ITER/Q-SERVICE 决策状态）

verify:
  type: shell
  command: python -c "from pathlib import Path; p=Path(r'C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\phase2_verification.md'); t=p.read_text(encoding='utf-8'); hs=['## 1. 执行环境、范围门与 worktree','## 2. 测试结果（Phase 1 基线 vs Stage A vs Phase 2 终态）','## 3. 变更清单与阶段边界','## 4. 设计文档 Phase 2 验收门逐条核对','## 5. Phase 0 埋点合同与 Phase 1 评审项处置','## 6. 已知限制、降级与遗留观察','## 7. 未执行事项与 Phase 3 准入建议']; miss=[h for h in hs if h not in t]; assert not miss, miss; print('phase2 verification ok chars=',len(t))"

- [x] **Step 13: phase2 卫生脚本与锁定快照固化**（2026-12-18 B2 实跑：`scripts/phase2_hygiene_check.py` 白名单精确对账 **21 路径=P1 九+P2 十二**（7 M+14 ??），HEAD `14675748dc0c...`，禁径检查通过，密钥正则扫 `git diff` 30214 字符+14 个未跟踪文本无命中，research_config.json/.env 未跟踪，末行 `PHASE2_HYGIENE_OK`（`reports/step13_hygiene.txt`，含 `whitelist_total=21 (phase1_nine=9 + phase2_only=12)`）；`scripts/phase2_hygiene_selftest.py` → `PHASE2_HYGIENE_SELFTEST_OK`；`scripts/snapshot_phase2.py` 产出 `phase2_locked_snapshot/`：`phase2_full.patch` 33475 B、`git_status.txt` 806 B、`head.txt` 42 B、`whitelist.txt` 812 B、`files/` 21 路径副本共 727233 B；`scripts/verify_phase2_snapshot.py` → `PHASE2_SNAPSHOT_VERIFY_OK files=21 patch_bytes=33475`（`snapshots/phase2_snapshot_verify.txt`，status/patch CRLF 归一一致、21 文件逐字节）；另附 `scripts/compare_phase1_locked_final.py` → `PHASE1_NINE_FINAL_OK identical=7 authorized_drift=2`（`reports/step12_phase1_nine_compare.txt`））

action: ①创建 `$EVD\scripts\phase2_hygiene_check.py`（镜像 `phase1_hygiene_check.py`，仅标准库）：硬编码 `WT`、`EVD`、`BASELINE_HEAD_PREFIX="14675748"`；`ALLOWED_PATHS` = Phase 1 九路径 ∪ 第 4.1 节 Phase 2 新增 8 个必选路径（H2/H3 文件按实际批准动态加入或在脚本中以注释说明可选）∪ 第 4.2 节两个修改文件（engine.py 新进入；search.py 已在九路径）；注意 Phase 1 卫生脚本要求九路径全部仍处于变更状态（本 Phase 不 commit，故仍成立），Phase 2 脚本的允许集合是**超集**并同样断言「白名单路径都在 status 中」时要把 Phase 2 未批准的可选路径从「必须存在」中排除（建议脚本分 `REQUIRED_PATHS` 与 `OPTIONAL_PATHS`，后者出现时必须在允许集合内）；`FORBIDDEN` 复用并扩充第 4.3 节（`third_party/`、`gptr_service/`、`shared/search/` 既有文件、`调研工具/config.py`、`cli.py`、`main.py`、`eval/`、`baseline_runs` 写入不适用 git 扫描但可在脚本中检查本 EVD 之外无写入——git 扫描只覆盖 worktree）；密钥扫描对象 = `git diff` 全文 + 全部 Phase 2 新增文件（含 `historical_plans.json`，历史计划书可能含数字但不应匹配密钥正则）；`git ls-files`/status 不得出现 `research_config.json`/`.env`；HEAD 必须仍以 `14675748` 开头；末行打印 `PHASE2_HYGIENE_OK`（并保留对 Phase 1 九路径仍存在的检查）。运行 `python C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\scripts\phase2_hygiene_check.py` 转绿。②创建并运行 `$EVD\scripts\snapshot_phase2.py`（可复制 `phase1_provider_20261218\scripts\snapshot_phase1.py` 改 `DEST=...\phase2_locked_snapshot` 与 `ALLOWED` 为全量 Phase1+2 路径），产出 `phase2_full.patch`（注意原脚本写的是 `phase1_tracked.patch` 文件名，Phase 2 版改名为 `phase2_full.patch`）、`git_status.txt`、`head.txt`、`files/<全部白名单路径>` 副本；再用 here-string 归一化脚本校验 `phase2_full.patch` 与当前 `git diff`（quotepath=false、CRLF 归一）一致、文件副本逐字节一致，并把校验输出存 `$EVD\snapshots\phase2_snapshot_verify.txt`。
loop: until 卫生脚本打印 PHASE2_HYGIENE_OK 且快照归一化校验通过
max_iterations: 2
verify:
  type: shell
  command: python C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\scripts\phase2_hygiene_check.py

- [x] **Step 14: 人工评审门：评审包、独立评审与用户决定（含可选 checkpoint commit）**（2026-12-18 用户：批准 Phase 2；继续暂不提交；DeepSeek 冒烟授权进程内读取应用配置 key；授权起草 Phase 3 计划。独立评审经修复轮后 RECHECK_VERDICT=通过，769 passed。逐字决定见 `C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218\phase2_review_decision.md`）

action: ①执行 agent 生成 `$EVD\phase2_review_packet.md`（中文）：范围门实际选择、HEAD/双快照、`git diff --stat` 与新增文件行数、测试计数（696→Stage A→终态实数）、44/47 个新测试清单、卫生与密钥扫描结果、设计文档验收门核对、行为保持矩阵、回滚步骤（**Stage A 回滚**：删除 `shared/planning/`、`tests/test_phase2_decomposition_plan.py`、夹具目录与 `engine.py` 中 3 个 `[Phase2]` 块即可，engine.py 在 Phase 1 未被改过，经用户确认后可用 `git -C $WT restore -- 调研工具/engine.py` 整文件还原（该命令属 git 写操作，仅在用户明确要求回滚时由用户授权执行）；**Stage B 回滚**：删除 `shared/observability/`、`tests/test_phase2_search_trace.py` 与 `search.py`/`engine.py` 中全部 `[Phase2]` 块，因 search.py 含 Phase 1 hunk，**禁止**整文件 `git restore`，只能按标记手工反删；运行期产物 `decomposition_plan.json`/`search_calls.json` 为纯新增 artifact，删除不影响 `pipeline.json`/`materials.json`；全量回滚后树回到 Phase 1 终态 696 基线）、需用户决定事项（范围是否与 G0 一致、Q-ITER 命名是否确认、H1/H2/H3、是否授权 checkpoint commit 及其确切 add 列表与建议 message、是否同意进入 Phase 3 计划/探针）。②由主编排者另起独立评审子 agent（执行 agent 不自评通过），产出 `$EVD\phase2_code_review.md`（镜像 `phase1_code_review.md`：VERDICT、P0/P1/P2/P3、文件与行号证据、回归建议）。③收到用户答复后写 `$EVD\phase2_review_decision.md`，逐字记录日期 2026-12-18、用户对范围/命名/加固/commit/Phase 3 准入的原文答复；若授权 checkpoint commit，仅 `git -C C:\deepsearch\worktrees\provider-unification add` 第 4.1/4.2 节中经评审确认的 Phase 2 路径（建议两个 commit：`feat(planning): add decomposition plan model with legacy snapshot compatibility` 对应 planning+fixture+test+engine 的 Stage A 块；`feat(observability): add search call trace ids and artifact sink` 对应 observability+trace test+search.py/engine.py 的 Stage B 块——但 engine.py 同时含两 Stage 块，无法按文件拆 commit 时合并为一个 commit 并在 message 正文列两 Stage，**不得**用 `git add -p` 交互式拆分（本机不支持交互），可用 `git add` 整文件并在 message 说明；Phase 1 九路径是否纳入由用户另行明确，默认不纳入）；提交后记录 `git rev-parse HEAD` 与 `git status --short`；不 push、不 merge、不删 worktree。④在主检出本 workflow 文件勾选 Step 14 复选框。
gate: human
verify:
  type: shell
  command: python -c "from pathlib import Path; e=Path(r'C:\deepsearch\experiment_runs\phase2_decomposition_trace_20261218'); p=e/'phase2_review_packet.md'; r=e/'phase2_code_review.md'; assert p.is_file() and p.stat().st_size>500, p; assert r.is_file() and r.stat().st_size>500, r; t=p.read_text(encoding='utf-8'); assert '回滚' in t and '14675748' in t; print('phase2 review gate artifacts ok')"

## 6. 自检记录（编制者 2026-12-18 已完成）

- **调研充分性**：编制者已读 Phase 0 全部决策/合同/调用点摘要、设计文档关键章节（§1.2 双底座 L38-L44、术语 L113-L119、§7 L240-L278、§9.1/§9.2/Q-*）、Phase 1 workflow 全文 388 行、Phase 1 验证报告与评审决定；本计划中的代码锚点均在编制会话中用 Read/Grep 重新核实（未盲信交接摘要，并更正了「桌面 SearchResult 定义在 config.py」一处说法——实际 config.py L1037 从 shared 再导出，唯一定义在 `shared/search/models.py`）。
- **实跑证据（编制时，只读）**：①Phase 1 卫生脚本复跑 `HYGIENE_OK`（9 路径、HEAD 14675748dc0c）；②全量 `python -m pytest tests 调研工具 -q` 复跑 `696 passed, 4 skipped, 17 warnings, 2 subtests passed in 27.95s`；③Step 0 所用归一化比对脚本已实跑：`normalized equal: True 17541 17541`、9 文件副本 `mismatch=[]`；④历史语料独立复扫：14 个非空 plan_text pipeline、4 个去重样本，标题命中 4/3/3/0、旧正则命中全 0、落盘均为宏/中/微兜底 3 批；⑤本计划所用 here-string 管道、subprocess bytes 归一化比对、语料正则扫描与 `pytest --collect-only` 均在编制机实跑验证；Step 1/5/11 的 ET JUnit 断言因证据 XML 尚未生成而未运行（语法与 Phase 1 已验证的同类断言一致，执行时以真实 XML 为准）；**新测试与新模块尚不存在，未运行、也未预演 RED 之后步骤**。
- **步骤粒度**：Step 0–1 为边界/基线（只读），Step 2–5 为 Stage A（RED→GREEN→集成→回归），Step 6–9 为 Stage B（同节奏），Step 10 可选加固，Step 11–14 为全量回归/报告/卫生快照/人工评审；每个实现 Step 带可复制 PowerShell verify 与循环上限，风格镜像 Phase 1。
- **验证覆盖**：每个新行为先 RED 后 GREEN（Step 2/6 的校验脚本断言测试文件含全部固定函数名、pytest 退出码非 0 且失败指向缺失模块/符号，RED 原始输出要求 Tee 存证）；Step 3/7 验证纯模块子集，Step 4/8/9 验证热点集成与既有回归子集，Step 5/11 跑 `tests 调研工具` 全量并落 JUnit；基线收集数已实跑 `pytest --collect-only -q` 确认为 **700 tests collected**（696 passed + 4 skipped），故 Stage A 后收集下限 724、方案 C 终态下限 744、C+H1+H2 约 747，Step 11 用 `PHASE2_MIN_TESTS` 兼容范围 A。
- **回滚路径**：Stage A 纯新模块+新夹具+新测试，回滚=删 `shared/planning/`、`tests/test_phase2_decomposition_plan.py`、`tests/fixtures/plan_snapshots/` 与 `engine.py` 中 3 个 `[Phase2]` 加法块（engine.py 在 Phase 1 未被修改，整文件还原不影响 Phase 1）；Stage B 回滚=删 `shared/observability/`、`tests/test_phase2_search_trace.py` 与 `search.py`/`engine.py` 中 `[Phase2]` 块（search.py 含 Phase 1 hunk，只能按标记手工反删，禁止整文件 restore）；运行期新增 artifact 可直接删除，不影响 pipeline.json/materials.json；详见 Step 14 评审包要求。
- **必须用户批准点（已在第 0.9 与 2.4 节前置）**：D-SCOPE（A/B/C，推荐 C）、D-NAMING（N1/N2 双迭代字段命名，推荐 N1）、D-ENGINE（是否授权加法改 engine.py/search.py）、D-HARDEN（H1/H2/H3，推荐 H1+H2、H3 缓行）、D-COMMIT（是否授权 checkpoint commit 及范围，推荐暂不提交）、D-SERVER-TRACE（是否纳入 GPTR 服务端透传，推荐不做）。未获 G0 确认时执行 agent 只允许 Step 0–1。
- **无占位符/无臆造成果**：本文件所有路径、行号、计数、哈希、正则、命令均来自编制会话实读/实跑；测试数量与「约 720/740/743」均标注为**预期**，执行阶段必须以 JUnit 实数替换，不得在 verification 或勾选记录中编造结果；文中 `<uuid4hex...>`、`<sha1[:8]>` 等尖括号仅为 ID/哈希格式记法，不是待填任务槽位；唯一允许执行阶段填写的是证据目录内的实测产物与 Step 14 用户决定。
- **只读调研局限**：编制者未运行任何 Phase 2 新代码（模块/测试尚不存在）、未执行本计划的写文件/RED 之后动作、未联网、未读取 `research_config.json`/`.env`/`*.key`；行号基于 2026-12-18 未提交工作区，执行时若漂移以符号名（`generate_plan`/`_parse_search_batches`/`SearchManager.search`/`_snapshot_pipeline`/`TaskStateStore.save_artifact` 等）为准并在 verification 记录实际行号；`tests/test_phase2_*` 中对 engine 轻量 stub 的属性赋齐以执行时 `_snapshot_pipeline` 方法体实际引用为准（计划已按编制时 L6717-L6737 逐键列出）；本计划文件是编制 agent 唯一写入，未改动 worktree 与主检出任何其他文件，未做 git 写操作。
