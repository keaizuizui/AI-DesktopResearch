---
design_type: phase
phase: 6
created_at: 2026-12-19
status: implemented_offline
baseline_commit: 987769efc3f107b911f7cfadbd1c8131b0e482ea
owner: 产品作者（用户）+ AI 协作
related_docs:
  - docs/designs/2026-12-18-search-architecture-design.md
  - docs/plans/2026-12-19-phase-4-gap-ledger-and-usage-ledger-workflow.md
  - experiment_runs/phase5_gui_modes_20261219/ab40_strict_comparison_report.md
  - experiment_runs/phase5_gui_modes_20261219/v15_archaeology.md
---

# Phase 6 设计：GPTR 投喂翻译层、尾巴治理与超深度断点修复

> **背景（用户 2026-12-19 诊断）**：宏观/中观/微观这类内部拆解概念不能直接丢给 GPTR，企业搜索同理，需要 LLM 拆解后转译成 GPTR 能理解的研究任务；这正是 V15 涌现框架存在的意义。但过往版本没有处理“涌现拆解计划 → GPTR 投喂”的转译环节；同时 GPTR 自带的摘要报告与信源报告哪些该吸纳、哪些不再生产，也一直没有调整。
>
> **已核实的现状证据**：常规路径送给 GPTR 的查询被截成约 150 字的任务摘要加方向标题；超深度路径送给 GPTR 的是确定性模板简报（含层级、模板角色、批次矩阵、跨产物 join 纪律等工程文本）；超深度三层 GPTR 返回后只合并存档，不解析进素材池；GPTR worker 只返回 `context` 拼接文本，不调用 `write_report`，也未把 `visited_urls`、成本等结构化信息带回桌面。
>
> **本文性质**：Phase 6 的设计（形状），不是施工令；具体文件、测试命令与步骤由配套 workflow 计划给出。默认关闭、零真实花费；任何真实 A/B 运行前另行报预估花费并等用户批准。

## Intent Contract

```yaml
intent: >-
  在不改变默认行为、不新增真实 API 花费的前提下，为“LLM/框架拆解 → GPTR 子研究”补上
  人话任务书翻译层，治理 GPTR 自带的摘要/信源尾巴（吸纳结构化证据与用量、停止重复生产
  整篇报告），并修复超深度三层 GPTR 产出未进入素材池的断点。
constraints:
  - 新能力全部位于默认关闭的配置开关之后；开关关闭时现有常规与超深度路径行为不变
  - 不删除 V15 旧旁路、v15_3_config.py、CLI/GUI 现有模式；先做加法接线
  - 不新增真实 DeepSeek/GPTR/搜索调用；真实 A/B 须另行批准并在运行前报预估花费
  - 不读取/打印/提交 research_config.json、.env*、*.key；任务书与尾巴产物不得含密钥
  - 主工作区保持干净；产品代码在隔离 worktree；实验产物放仓库外
  - 手术式修改；third_party/gpt_researcher 仅最小补丁并登记 vendor manifest
success_criteria:
  - 翻译层能把层/实体组/批次单元转成不超过 1500 字（提示软目标 1000）的自然语言研究任务书；正文不含
    宏观/中观/微观标签、模板角色、batch_id/plan_id、join 纪律等内部术语；外键只留在元数据
  - 企业搜索按企业输出具体问题清单与必查数据点，不把“企业组N(k家)”模板标签当研究任务
  - GPTR 返回结构化尾巴（sources/usage/meta）；桌面能解析入素材池与审计；不再调用
    GPTR write_report 生产整篇摘要报告
  - 超深度三层 GPTR 产出经结构化解析进入素材池，可按 substudy_id/layer 追溯
  - 开关关闭时全量测试无新增失败；离线契约测试覆盖翻译、尾巴解析、入池、降级与兼容
  - 真实对比实验（模板简报投喂 vs LLM 任务书投喂）在用户批准后执行，同任务同页数重复测量
risk_level: high
```

## Verification Contract

```yaml
verify_steps:
  - run tests: 在隔离 worktree 复跑 python -m pytest tests 调研工具 -q，记录基线并落 JUnit
  - check: 翻译层契约测试（fake LLM 固定输出；禁词断言；长度上限；schema 校验；LLM 失败回退原简报）
  - check: 尾巴契约测试（fake researcher/worker；sources 去重/截断/URL 校验；旧字符串结果兼容；确认不调用 write_report）
  - check: 超深度入池测试（fake 三层 GPTR 结果 → 素材池带 substudy_id/layer；与本地批次去重；L1 存档不重复计数）
  - check: 默认关闭回归（开关 off 时现有测试与快照不变）
  - check: 真实 A/B 仅在用户书面批准后执行，报告同任务同页数、重复测量与花费
confirm:
  - 新增测试全绿且无未解释回归
  - 开关 off 行为不变；开关 on 仅在离线 fake/回放验证，真实运行有单独花费确认
  - 用户审阅设计/计划并批准进入真实实验
```

## Governance Contract

```yaml
approval_gates:
  - 本设计文档与 Phase 6 工作计划
  - 任何真实 API 花费（GPTR/DeepSeek/搜索）运行前报预估
  - 默认开关切换、GUI/CLI 行为变化、third_party 补丁、commit/push/merge
rollback:
  - 配置开关关闭即回到现有路径；新模块独立，不删旧路径
  - 隔离 worktree/分支；未批准不合并主分支
  - GPTR 服务响应新增字段均为可选，旧客户端忽略
ownership:
  - 产品语义与花费容忍度：用户
  - 设计、实现、测试与证据：AI 协作
```

## Scope

| 范围 | 内容 |
|---|---|
| In | 研究单元 → GPTR 人话任务书的翻译层（含企业逐家问题清单） |
| In | GPTR 尾巴治理：结构化 sources/usage/meta 返回、停止整篇摘要报告、信源结构化 |
| In | 桌面侧结构化尾巴解析入素材池（保留旧文本解析兜底） |
| In | 超深度三层 GPTR 产出经统一解析进入素材池，保留层/子研究外键 |
| In | 默认关闭开关、离线测试、必要文档说明与证据 |
| Out | 切换默认超深度/常规编排；删除 V15 旁路或 v15_3_config.py |
| Out | 真实 A/B 运行（另行批准）；并发/队列锁改造（Q-SERVICE） |
| Out | 合并 Phase 4 GapLedger/usage_ledger；重写 GPTR 内部 planner/sub-query |
| Out | 新增 provider；修复 V14 降级实现；GUI/CLI 模式分叉调整 |

## Decisions

| # | 决策 | 选择 | 放弃的替代 |
|---|---|---|---|
| D1 | 翻译层位置 | 独立纯模块，提交 GPTR 前由 engine 注入 LLM 生成任务书并留痕；planner 保持确定性 | 把层级标签直接拼进 query；在 planner 内调 LLM；只改 prompt 让 GPTR 自己拆 |
| D2 | 任务书形态 | 自然语言分节（研究目标、必须回答的问题、必查数据点、重点对象/范围、排除项、建议信源），≤1500 字（提示软目标 1000）；失败回退原简报并记事件 | 输出 JSON 喂 GPTR；无限长简报；失败即中断 |
| D3 | 企业搜索 | 每家企业一份具体问题清单与必查数据点；企业名/实体 id 留在元数据 | 把“企业组N(k家)”“商业模式”等模板标签当查询词 |
| D4 | GPTR 尾巴 | worker 返回兼容文本 + 结构化 artifacts（sources/usage/meta）；不调用 write_report；缺失用量记 not_recorded 不填 0 | 继续返回整篇摘要报告；只靠 LLM 解析 context 文本；臆造成本 |
| D5 | 桌面吸纳 | 优先结构化 sources 切块入池并带 substudy_id/layer；旧 context 文本解析保留兜底；L1 原始报告只存档不重复解析 | 丢弃 GPTR 结构化信源；重复解析同一报告 |
| D6 | 默认开关 | 新开关默认关闭；离线验证通过后由用户批准再灰度 | 直接改默认超深度路径；删旧路径 |
| D7 | V15 接入 | V15 涌现框架/计划产物作为翻译层输入之一；本 Phase 不改 CLI/GUI 分叉、不删旧旁路 | 立即重写 V15；在本 Phase 修 V14 降级 |

## Surface

- **翻译层模块**：纯逻辑，接收研究单元（层级/实体组/批次矩阵/任务上下文/已有计划文本）与可注入 LLM，输出受校验的任务书；不依赖桌面 GUI，不读写密钥。
- **尾巴模块**：纯逻辑，解析 GPTR 返回信封中的 sources/usage/meta，去重、截断、URL 校验，并映射为桌面素材条目；保留旧字符串结果的兼容路径。
- **GPTR 服务**：任务对象与状态响应增加可选 artifacts；worker 在现有研究调用后只读收集来源、成本、元信息，不改研究主流程；旧 `result` 字符串契约不变。
- **桌面接线**：超深度 GPTR 端口在开关开启时用任务书替换模板简报并携带外键；超深度结果采纳阶段把每层 GPTR 产出解析入池；常规深度路径保持原样，除非开关开启。
- **配置与文档**：新增默认关闭的开关与示例配置；WIKI/全链路/README 只补必要说明，明确默认关闭。

## Risks & Open Questions

- 翻译层增加一次 LLM 调用（每个子研究一次）的成本与延迟；任务书受 GPTR 服务 1500 字上限约束，压缩可能丢信息，需要用固定样例与真实 A/B 检验。
- GPTR 内部仍会自行生成子查询；翻译层只控制“研究任务书”，不等于直接控制 GPTR 内部检索词，效果必须靠同任务同页数对比测量。
- 结构化尾巴依赖 vendored GPTR 的 `visited_urls`/`context` 形态与 worker 改动；需最小补丁与 vendor manifest 登记，并注意 worker 串行锁约束。
- “不再生产 GPTR 摘要报告”符合当前 worker 只返回 context 的事实；若未来某场景需要 GPTR 自写摘要，保留开关而不是永久删除能力。
- 旧客户端、旧任务恢复与开关关闭路径必须兼容；Phase 4 未提交改动位于独立 worktree，后续合并可能需人工解冲突。
- V15 框架涌现调用曾因 token 预算被 reasoning 挤占而失败降级；本 Phase 先复用已有计划/框架文本作为翻译输入，该断点单列 follow-up，不在默认路径擅改模型参数。
- 真实 A/B 的重复次数、费用上限与判定口径需在运行前与用户确认；单次结果不作为结论。
