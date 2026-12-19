---
intent: >-
  在不改变默认行为、不新增真实 API 花费的前提下，为“LLM/框架拆解 → GPTR 子研究”补上
  人话任务书翻译层，治理 GPTR 自带的摘要/信源尾巴（吸纳结构化证据与用量、停止重复生产
  整篇报告），并修复超深度三层 GPTR 产出未进入素材池的断点。
success_criteria: >-
  翻译层输出不超过 1500 字（提示软目标 1000）、无内部工程术语的自然语言研究任务书（企业按家给问题清单）；
  GPTR 按请求返回结构化尾巴且不调用 write_report；超深度三层 GPTR 产出经结构化解析进入
  素材池并可追溯 substudy_id/layer；默认开关关闭时全量测试无新增失败；真实 A/B 另行批准。
risk_level: high
auto_approve: false
branch: hotl/phase-6-gptr-brief
worktree: host
---

## Steps

- [x] **Step 1: 隔离 worktree 基线核验**
action: 确认当前位于 `C:\deepsearch\worktrees\phase6-gptr-brief`（分支 `hotl/phase-6-gptr-brief`，基线 `987769efc3f107b911f7cfadbd1c8131b0e482ea`），`git status --short` 干净；创建证据目录 `C:\deepsearch\experiment_runs\phase6_gptr_brief_20261219\junit`；运行全量测试并把 JUnit 落盘；记录 passed/failed/skipped 与 JUnit 的 tests 属性（tests 含 subtest，不得把 tests 当 passed）。
loop: false
verify: python -m pytest tests 调研工具 -q --junitxml=C:/deepsearch/experiment_runs/phase6_gptr_brief_20261219/junit/baseline.xml
gate: auto

- [x] **Step 2: 翻译层契约测试（先写测试）**
action: 新建 `tests/test_phase6_brief_translator.py`，目标模块 `shared.planning.brief_translator`。必须覆盖：① fake LLM 返回含“研究目标/必须回答的问题/必须找到的数据点/重点对象与范围/排除项/建议信源”的合规文本时，`translate_research_unit` 返回 `ok=True`、`fallback=False`、文本以 `【研究任务书】` 开头且 `validate_brief` 无问题；② fake LLM 首次返回含 `batch_id`/`macro` 的文本，第二次合规，断言重试后成功且 `attempts==2`；③ 连续失败断言 `ok=False`、`fallback=True`，回退文本不含 `【超深度子研究简报】`/`模板角色`/`join`/`batch_id`/`macro` 且不超过 `max_chars`；④ 企业单元 `unit_kind="entity"`、`entities=["甲企业","乙企业"]` 的 prompt 同时含两家企业名并要求逐家问题清单；⑤ `validate_brief` 拒绝空串、超长、禁词；⑥ `sanitize_fallback_brief` 去掉工程行并截断到上限。全部离线 fake，不联网。
loop: false
verify:
  type: artifact
  path: tests/test_phase6_brief_translator.py
  assert:
    kind: exists
gate: auto

- [x] **Step 3: 实现翻译层**
action: 新建 `shared/planning/brief_translator.py`（纯标准库，不 import 桌面、不读密钥）。实现：常量 `GPTR_BRIEF_PREFIX="【研究任务书】"`、`DEFAULT_BRIEF_MAX_CHARS=990`；`ResearchUnit`（task_text、unit_kind、title、layer、template_role、entities、batch_titles、queries、plan_text、focus、max_chars）；`TranslationResult`（text、ok、fallback、reasons、attempts）；`build_translation_prompt(unit)`；`validate_brief(text, max_chars=990)`（返回问题列表：空、超长、禁词）；`sanitize_fallback_brief(text, max_chars=990)`；`translate_research_unit(unit, llm_call, max_attempts=2)`（调用 `llm_call(messages)`；剥代码围栏；校验；失败重试；最终失败回退清洗文本并置 fallback）；`build_research_unit_from_layer(layer_run, task_text="", plan_text="", entities=None, max_chars=990)`（从 duck-typed layer_run 提取 title/layer/template_role/matrix batches 标题与 queries；entities 优先用参数或 `stats.get("members")`）。禁词至少含 `macro`、`meso`、`micro`、`宏观`、`中观`、`微观`、`【超深度子研究简报】`、`模板角色`、`batch_id`、`plan_id`、`substudy_id`、`ultra_plan_id`、`层级=`、`跨产物 join`、`resume 比对`。任务书 prompt 明确：用自然语言写研究任务书；企业单元逐家列出具体问题与必查数据点；不输出 JSON/解释；总长不超过 max_chars。
loop: until tests pass
max_iterations: 3
verify: python -m pytest tests/test_phase6_brief_translator.py -q
gate: auto

- [x] **Step 4: 尾巴模块契约测试（先写测试）**
action: 新建 `tests/test_phase6_gptr_tail.py`，目标模块 `shared.observability.gptr_tail`。覆盖：① `normalize_gptr_envelope("Source: https://a.example/x\nTitle: A\nContent: 内容A")` 返回 `schema=="gptr_tail.v1"`、解析出 1 条 source、`meta["legacy"] is True`、`usage["status"]=="not_recorded"`；② 新 dict 输入（result + artifacts.visited_urls/usage/meta）合并解析、按 URL 去重、过滤非 http(s)、snippet 截断到 `snippet_chars`；③ `parse_gptr_context_sources` 支持多块 `Source:/Title:/Content:` 与单行 `Source: url | Title: t | Content: c`；④ `sources_to_materials` 输出含 `url/title/content/source_type=="gptr_source"/claim_nature=="未知"` 与 `task_id/plan_id/substudy_id/layer` 外键，按 URL 去重、受 `max_items` 限制；⑤ 缺失 usage 不填 0，状态为 `not_recorded`。
loop: false
verify:
  type: artifact
  path: tests/test_phase6_gptr_tail.py
  assert:
    kind: exists
gate: auto

- [x] **Step 5: 实现尾巴模块**
action: 新建 `shared/observability/gptr_tail.py`（纯标准库）。实现 `normalize_gptr_envelope(raw, max_sources=200, snippet_chars=500)`：raw 为 str 时按旧 context 文本解析并标记 legacy；raw 为 dict 时读取 result/context、artifacts.visited_urls、artifacts.usage、artifacts.meta；合并 sources（context 解析出的 title/snippet 优先，visited_urls 补缺）；usage 缺失或非法统一 `{"status": "not_recorded"}`，有数值才 `{"status": "reported", ...}`；`report_generated` 保持 False。实现 `parse_gptr_context_sources(text, max_sources=200, snippet_chars=500)` 与 `sources_to_materials(sources, task_id="", plan_id="", substudy_id="", layer="", max_items=50)`。不调用 LLM、不联网、不读密钥。
loop: until tests pass
max_iterations: 3
verify: python -m pytest tests/test_phase6_gptr_tail.py -q
gate: auto

- [x] **Step 6: GPTR 服务尾巴测试（先写测试）**
action: 新建 `tests/test_phase6_gptr_service_tail.py`。用 fake researcher/替身验证：① `task.config` 未带 `return_artifacts` 时 `_execute` 不收集，`task.artifacts is None`，返回文本与旧行为一致，且不调用 `write_report`；② `return_artifacts=True` 时收集 `visited_urls`、`get_costs()`、`agent/role`、耗时到 `task.artifacts`，`meta.report_generated is False`，返回文本仍为 str；③ `ResearchTask.to_dict()` 含 `artifacts` 键；④ `TaskStatusResponse` 的 `artifacts` 可选且 `get_task_status` 能带出；⑤ `GPTResearcherClient.submit_with_meta` 在响应含 artifacts 时放入 `meta["artifacts"]`，响应无该键时 meta 与旧版一致（用 fake HTTP 替身，不联网）。
loop: false
verify:
  type: artifact
  path: tests/test_phase6_gptr_service_tail.py
  assert:
    kind: exists
gate: auto

- [x] **Step 7: 实现 GPTR 服务尾巴**
action: 修改 `gptr_service/core/worker.py`：`_execute` 检查 `task.config.get("return_artifacts")`；为真时在研究完成后只读收集 `visited_urls`、`researcher.get_costs()`、`agent/role`、耗时、`report_generated=False` 写入 `task.artifacts`（schema `gptr_tail.v1`），不调用 `write_report`，返回值保持 str；为假时完全不收集。修改 `gptr_service/core/queue.py`：`ResearchTask` 增加 `artifacts: Optional[Dict[str, Any]] = None`，`to_dict` 加该键。修改 `gptr_service/api/routes.py`：`TaskStatusResponse` 增加可选 `artifacts: Optional[dict] = None`，`get_task_status` 传 `task.artifacts`。修改 `gptr_service/client.py`：`submit_with_meta` 仅当响应显式含非空 artifacts 时写入 `meta["artifacts"]`。默认请求不带 `return_artifacts`，旧响应/旧客户端行为不变。
loop: until tests pass
max_iterations: 3
verify: python -m pytest tests/test_phase6_gptr_service_tail.py tests/test_fourth_round_gptr_runtime.py -q
gate: auto

- [x] **Step 8: 桌面配置与搜索接线测试（先写测试）**
action: 新建 `tests/test_phase6_search_wiring.py`。覆盖：① `DEFAULT_CONFIG` 含 `gptr_brief_translation_enabled is False`、`gptr_tail_governance_enabled is False`、`gptr_brief_max_chars == 990`；② `_build_enriched_query` 对以 `【研究任务书】` 开头的多行文本原样返回（≤1000），不被 150 字截断；③ `_prepare_gptr_query` 对任务书放行多行并限制 1000 字、擦洗形如 `sk-` 的密钥串；④ `_gptr_request_config` 默认键集合不含 `return_artifacts`，尾巴开关开启时含 `return_artifacts=True`；⑤ `_research_round` 的 query 截断上限对任务书为 1000（用 fake client 记录收到的 query）。
loop: false
verify:
  type: artifact
  path: tests/test_phase6_search_wiring.py
  assert:
    kind: exists
gate: auto

- [x] **Step 9: 实现桌面配置与搜索接线**
action: 修改 `调研工具/config.py`：在 `DEFAULT_CONFIG` 增加 `gptr_brief_translation_enabled: False`、`gptr_tail_governance_enabled: False`、`gptr_brief_max_chars: 990`（注释注明默认关闭、Phase 6）。修改 `调研工具/research_config.example.json`：补这三个键的示例值（默认 false/false/990）。修改 `调研工具/search.py`：导入 `GPTR_BRIEF_PREFIX`；`_build_enriched_query` 识别任务书前缀原样 `[:1000]`；`_prepare_gptr_query` 对任务书前缀做密钥擦洗/控制字符清理并 `[:1000]`；`_research_round` 的 `query_cap` 对超深度简报或任务书用 1000；`_gptr_request_config` 在 `gptr_tail_governance_enabled` 为真时加 `return_artifacts=True`。默认关闭时请求键与行为不变。
loop: until tests pass
max_iterations: 3
verify: python -m pytest tests/test_phase6_search_wiring.py tests/test_phase3_engine_wiring.py -q
gate: auto

- [x] **Step 10: 超深度翻译与尾巴入池测试（先写测试）**
action: 新建 `tests/test_phase6_engine_wiring.py`。覆盖：① `_EngineGptrPort(searcher, llm=fake_llm, cfg={翻译开关 True}, task_text="研究主题")` 的 `submit` 把 `【研究任务书】` 文本传给 `searcher.deep_research`，不含禁词，且 `collected_briefs` 记录 substudy_id/layer/ok/fallback；② 翻译开关关闭时传给 searcher 的仍是原 `layer_run.gptr_query`；③ 翻译连续失败时回退清洗文本且 `collected_briefs` 标 fallback；④ `_adopt_ultra_result` 在尾巴开关开启且 `collected_tail_materials` 非空时调用 `_append_materials` 并保留 `substudy_id/layer`，关闭时不入池、只写 `L1_raw_report.md`；⑤ 尾巴开关开启时 `_EngineGptrPort.submit` 把 `normalize_gptr_envelope` + `sources_to_materials` 结果存入 `collected_tail_materials`；⑥ 常规 `depth_search` 在尾巴开关开启且 meta 有结构化尾巴时优先使用结构化素材，否则回退旧 `parse_research_to_materials`。全部 fake，不联网。
loop: false
verify:
  type: artifact
  path: tests/test_phase6_engine_wiring.py
  assert:
    kind: exists
gate: auto

- [x] **Step 11: 实现超深度翻译与尾巴入池**
action: 修改 `调研工具/engine.py`：`_EngineGptrPort.__init__(self, searcher, llm=None, cfg=None, task_text="")`，新增 `collected_briefs`/`collected_tail_materials`；`submit` 在 `gptr_brief_translation_enabled` 为真且 llm 可用时调用 `build_research_unit_from_layer` + `translate_research_unit`（llm 调用用 `llm.plan(messages, max_tokens=1600)`），用返回文本作为 query，记录 brief 审计；在 `gptr_tail_governance_enabled` 为真时用 `normalize_gptr_envelope` + `sources_to_materials` 生成带 substudy_id/layer 外键的素材；`_maybe_run_ultra_depth` 构造 `_EngineGptrPort` 时传 `llm=self.llm, cfg=self.cfg, task_text=self.refined_task`；`_adopt_ultra_result` 在尾巴开关开启时 `_append_materials(collected_tail_materials)`，并在开关开启时把 `collected_briefs` 写 `artifact_dir/gptr_brief_audit.json`；`depth_search` 常规路径在尾巴开关开启时先尝试从 `searcher` 的 `last_meta`/`gptr.last_meta` 取 artifacts 生成结构化素材，非空则用，空则回退旧 `parse_research_to_materials`。默认关闭时完全走旧路径。
loop: until tests pass
max_iterations: 3
verify: python -m pytest tests/test_phase6_engine_wiring.py tests/test_phase3_engine_wiring.py -q
gate: auto

- [x] **Step 12: 全量测试与默认关闭回归**
action: 运行全量测试并落 JUnit；与 Step 1 基线比较 passed/failed/skipped；检查 `git diff --name-only` 只包含 Phase 6 相关文件；确认默认配置两个开关为 false；确认测试未访问真实网络、未读取密钥文件。
loop: false
verify: python -m pytest tests 调研工具 -q --junitxml=C:/deepsearch/experiment_runs/phase6_gptr_brief_20261219/junit/final.xml
gate: auto

- [x] **Step 13: 文档与文档测试**
action: 更新 `docs/WIKI.md`、`docs/调研工具_全链路.md`、`README.md` 的必要段落，说明 GPTR 投喂翻译层与尾巴治理默认关闭、两个开关名与作用；新建 `tests/test_phase6_docs.py` 断言上述三份文档与 `调研工具/research_config.example.json` 含 `gptr_brief_translation_enabled`、`gptr_tail_governance_enabled` 且默认值为 false。不写长文、不改无关段落。
loop: until tests pass
max_iterations: 3
verify: python -m pytest tests/test_phase6_docs.py -q
gate: auto

- [x] **Step 14: 独立评审与修复**
action: 按 `hotl:code-review` 或独立只读评审检查 Phase 6 改动：默认关闭是否逐字节保持旧行为、任务书禁词/长度/回退、尾巴解析去重与 URL 安全、GPTR 服务旧响应兼容、超深度外键与入池去重、无密钥泄漏/无真实网络；修复 P0/P1 并复审；把评审记录写入 `C:\deepsearch\experiment_runs\phase6_gptr_brief_20261219\reports\phase6_review.md`。
loop: false
verify:
  type: artifact
  path: C:/deepsearch/experiment_runs/phase6_gptr_brief_20261219/reports/phase6_review.md
  assert:
    kind: exists
gate: auto

- [x] **Step 15: 真实 A/B 花费门（默认不执行）**
action: 仅在用户书面批准后执行“模板简报投喂 vs LLM 任务书投喂”同任务同页数对比；运行前按当期单价与预估 token/搜索次数报用户；每 arm 至少重复 2-3 次；脚本与产物放仓库外。本步骤当前不执行，只登记待批准状态与预估口径。
loop: false
verify:
  type: human-review
  check: 用户批准记录与花费预估已落盘到证据目录
evidence: 用户批准后已执行 40 页 A/B 及 990 上限 B 复跑；报告见 `C:\deepsearch\experiment_runs\phase6_gptr_brief_20261219\reports\phase6_ab_experiment_report.md`。
gate: human

- [x] **Step 16: 提交与合并（默认不执行）**
action: 仅在用户明确授权后 commit/push/merge；默认保留在 `hotl/phase-6-gptr-brief` worktree，不提交、不推送、不合并主分支。
loop: false
verify:
  type: human-review
  check: 用户明确授权记录存在
evidence: 用户明确授权后合并 `hotl/phase-6-gptr-brief` 到 main 并推送（`1a5a794`），后续课题修复提交见 main 最新提交。
gate: human
