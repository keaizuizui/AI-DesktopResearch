---
design_type: initiative
created_at: 2026-12-18
status: approved
approved_at: 2026-12-18
baseline_commit: 14675748dc0c53430c2f879a790e3e4c7b1b69e9
owner: 产品作者（用户）+ AI 协作
locked_decisions:
  - "D1：执行层合并为统一查询分解引擎；产品层维持三模式，行业搜索内提供分解模板（2026-12-18 用户拍板）"
related_docs:
  - "AGENTS.md（本地工作宪章，被 .gitignore 忽略，不入库）"
  - "c:/deepsearch/experiment_runs/git_archaeology_20261217/archaeology_report.md"
  - "docs/WIKI.md（第六、八、11.4 节）"
  - "docs/调研工具_全链路.md（第五节）"
---

# 目标检索架构设计：GPTR 中心编排、统一分解计划与可替换 Provider

> **文档状态**：initiative 级战略设计，已于 2026-12-18 经用户批准。Phase 0 可执行计划：[2026-12-18-phase-0-readonly-attribution-workflow.md](../plans/2026-12-18-phase-0-readonly-attribution-workflow.md)。各 Phase 施工前仍按第 8.3 节门禁逐项确认。
> **核查基线**：`main = origin/main = 14675748dc0c53430c2f879a790e3e4c7b1b69e9`（2026-12-17）。行号会随代码漂移，正文以“文件 + 符号名”引用为主。
> **本文性质**：第 1.1 节记录产品作者的原始意图；第 1.2 节是当前代码事实；第 5 节起是**已于 2026-12-18 获批准的目标提案**，但仍不是已实现功能，也不是性能承诺；每个 Phase 的具体施工以另行批准的 workflow 为准。

---

## 1. 背景与问题

### 1.1 产品作者的原始设计意图（2026-12-18 口述）

完整原文已固化在仓库根 `AGENTS.md` 第 1 节，此处只列纲要：

1. GPTR 是唯一主要搜索引擎与搜索入口；缺失信源交给补搜。
2. GPTR 与补搜默认都使用 DeepSeek 搜索接口；保留更换 Bocha、海外 Tavily 的可能，未来支持按外部请求切换不同接口。
3. “批次搜索”的批次与迭代参数应当被分解并传递给 GPTR。
4. 超深度模式把 GPTR 按**宏观 / 中观 / 微观拆成 3 次**研究；原始数字示例为“原定 2 批次 × 每批 3 迭代”，在超深度下展开为宏、中、微各一份“2 批次 × 3 迭代”。
5. 超深度一般在报告 40 页以上才启动。
6. “行业搜索”原本是“广度搜索”的别名，原设计是拆分企业关键词逐个喂给 GPTR；后来又生长出产业链、产业规模等行业级需求。需要决定两个模式分开还是合并检索策略。

### 1.2 当前实现的关键事实（代码核查 + Git 考古）

- **实际是双底座，而非 GPTR 单入口**：`调研工具/engine.py` 的 `FusionResearchBot.depth_search()` 先调用一次 GPTR 主研究（`SearchManager.deep_research()` → `GPTRResearcherAdapter` → `gptr_service`），随后在同一方法内执行本地批次搜索（`SearchManager.execute_search_batches()` → `multi_search()`），之后还有计划级、章节级、去噪、最终缺口等多类补搜。
- **批次/迭代没有传给 GPTR**：`gptr_service` 的 `ResearchRequest` 只有 `query/report_type/tone/config/priority/timeout/callback_url`；worker 仅把模型、`max_search_results`、`search_provider`、`search_api_key` 等映射进任务环境。项目侧的 `search_batches`、`max_iterations` 只在本地搜索循环生效。
- **超深度当前不是“3 次 GPTR”**：一次深度研究只提交 1 个 GPTR 任务。宏观/中观/微观是本地批次在 `search_batches < 4` 时使用的提示词模板；超深度的真实差异是 V15 框架涌现、框架实体组批次、`v15_mode_forced=True` 与独立的 `_run_v15_full_pipeline()`，并提前返回、不经常规 `outline_confirm`。
- **隐藏的广度能力**：当 `search_batches >= 4` 时，引擎进入“实体 × 维度”矩阵模板，并可由 `_prefetch_entity_list()` 预取实体、生成 `entity_list_hint` 注入 **planner**（不是 GPTR）。GUI 批次控件长期限定 1–3，正常界面路径无法触发；`deliverables.compile_brief(mode="breadth")` 的页数档没有生产调用方。
- **GUI 三模式自初始提交未变**：`quick` 常规报告 / `deep` 超深度 / `industry` 行业搜索。行业搜索当前语义是“至少 3 批 + 自动补搜、**不逐企业展开**”，与“逐企业广度”是两条不同的分解轴。
- **Provider 碎片化**：
  - GPTR 内 vendored `third_party/gpt_researcher/.../retrievers/deepseek/deepseek.py` 直连 `POST https://api.deepseek.com/v1/tools/search`（query 限 128 字符、count 限 1–50，计费口径见文件注释），只从 `DEEPSEEK_API_KEY` 取密钥；同目录另有 `bocha` retriever。
  - 桌面侧 `调研工具/search.py` 的 `DeepSeekAdapter` 使用同一端点；`SearchManager` 当前只挂载 DeepSeek 适配器。
  - `shared/search/adapters.py` 已有 DeepSeek/Bocha/DDG/知乎/XNG/Meili/GPTR 等适配器，但未全部接入主链路；Tavily 无适配器实现，仅在成本枚举与“移除 Tavily”注释中留名。
  - `gptr_service/core/worker.py` 用进程内 `asyncio.Lock` 把“改写 `os.environ`（含 `RETRIEVER`、`DEEPSEEK_API_KEY` 等）+ 构造 GPTR + 整个研究过程”串行化，源码注释明确“执行吞吐降为 1”；任务级 `search_api_key` 当前只映射为 `DEEPSEEK_API_KEY`，未映射 Bocha 等其他提供商密钥。
- **预算是两套口径**（见 `docs/WIKI.md` 6.4）：桌面 `ResearchState.search_budget` 约束本地每条查询（标准路线初始 20、深度预设 40）；GPTR 会话提交前不检查、不占用该预算，GPTR 内部子查询也不计入，成本需按服务日志/账单单独核算。
- **预设与页数**：常规 2 批 × 2 迭代、TopK 5/10、自动补搜默认关；深度 3 批 × 3 迭代、TopK 10/15、补搜默认开、补搜轮次 3。GUI 页数范围 5–100、默认 15，没有“超深度 ≥40 页”的联动或门禁。页数是写作预算（正文约 600 字/页、精炼约 800 字/页），没有 Word 渲染后回测。
- **最终缺口的设计张力**：`final_gap_check()` 在章节定稿后列最多 3 个缺口并自动搜索、素材入池；`docs/WIKI.md` 8.4 明确说明“不会自动回头重写已定稿章节，用于收尾补证和给人工复核提供线索”。因此它不是单纯的实现 bug，而是一个**默认自动花搜索预算、产物却默认不进入正文**的策略选择，需要在 Phase 4 重新确认默认策略。
- **已知结构债务**（WIKI 11.4）：`engine.py` 单体；`search.py` 承担主搜索/抓取/GPTR 生命周期；`shared/search/manager.py` 是未统一的另一套实现，主链路不得绕过桌面侧预算、去重与安全预留直接使用；超深度提前返回导致章节结构约束偏弱。

### 1.3 考古证据边界

Git 考古覆盖本机可达的 46 个提交、17 个本地分支、`origin/main`、7 个 tag、全部 linked worktree 指向提交、reflog、2 个 dangling blob 与 477 个文本 blob 的双编码扫描；报告与可复跑脚本在 `c:\deepsearch\experiment_runs\git_archaeology_20261217\archaeology_report.md`。

“企业名单注入 GPTR”“超深度三拆 GPTR”等未在本机可达 Git 对象中发现实现，但**不能排除** clone 前未推送且未进入本地对象库的远端历史、其他仓库或仅停留在口头/草稿的设计。本文把它们作为“待建的原始意图”，而非“被删除的回归”。

---

## 2. 愿景、目标与非目标

### 2.1 愿景

形成一条以 **GPTR 为主要研究与信源入口**、由统一的**查询分解计划**驱动、可在多搜索 Provider 间配置切换、缺口可追踪可闭环的桌面研究流水线；同时保留现有系统在预算、去重、任务恢复、密钥加密和报告交付上的成熟资产。

### 2.2 目标（完成时可验证）

- G-ARCH-1：存在统一的“模式 → 分解模板 → 分解计划 → GPTR 子研究/补搜任务”编译层，行业全景与逐企业广度共用同一执行底座（对应已锁定决策 D1）。
- G-ARCH-2：批次、层级、迭代与子研究之间有唯一定义和可追踪的映射；每次 GPTR 子研究的 query、provider、密钥来源、预算/成本、素材归属可在日志与任务产物中追溯。
- G-ARCH-3：搜索 Provider 实现统一协议与注册表；DeepSeek 路径行为保持兼容，Bocha 可通过配置切换，Tavily 有明确的接入时点或被显式推迟。
- G-ARCH-4：超深度的“宏/中/微三拆”有可运行的实验实现与重复测量数据；是否作为默认由数据决定。
- G-ARCH-5：写作期补搜（章节 EXPAND、去噪、最终缺口）进入统一缺口账本；补到的素材要么被章节消费，要么被显式标记为 `deferred/仅供人工复核`，不再存在“静默花预算且无消费/无标记”的灰色状态。
- G-ARCH-6：现有测试基线（基线提交记录为 `679 passed, 4 skipped, 2 subtests passed`，改动前需在干净 worktree 复跑确认）不发生未解释的回归；任务恢复、配置兼容、密钥不明文落盘不被破坏。

### 2.3 非目标（本期明确不做）

- 不重写或大规模重构 vendored GPT Researcher 上游；对 `third_party/` 的修改保持最小补丁并记录到 `vendor_manifest.json`。
- 不引入多用户、分布式任务队列或云端调度；仍是单机桌面应用 + 本地/远程 GPTR 服务。
- 不提前建设复杂的“按 query 智能路由多家 Provider”规则引擎；本期只保留 provider 字段与路由表扩展点。
- 不在没有 A/B 证据时直接删除本地批次搜索或把 GPTR 改成唯一物理调用。
- 不改变报告写作脊柱（章节生成、三层复核、编辑器、交付格式）的主体架构；缺口回配只做受限、可回滚的定点重写。
- 不承诺未经实测的质量提升或成本数字；不根据单次端到端运行下稳定性结论。
- 不调查未联网 fetch 的远端历史与 19 个 worktree 中的未提交内容，除非用户另行授权。

---

## 3. 干系人与典型场景

| 干系人/场景 | 核心诉求 | 目标形态要点 |
|---|---|---|
| 产品作者（本人） | 原始设计被准确实现，成本与质量可估量 | 设计决策有记录、实验有数据、模式语义与文档一致 |
| 常规报告用户 | 快、稳、便宜，结论可用 | 少量 GPTR 研究 + 受控补搜；默认参数不膨胀 |
| 超深度报告用户（40 页以上） | 宏观/中观/微观覆盖完整，可支撑长报告 | 三层分解、更多 GPTR 子研究与更高预算；40 页软门禁 |
| 行业研究用户 | 产业链结构、市场规模、政策、竞争格局 | “行业全景”模板，按主题层级分解，不强制逐企业 |
| 企业/竞品广度用户 | 一批企业逐家画像与横向对比 | “逐企业广度”模板：实体清单 + 企业分组 × 维度 |
| 混合研究用户 | 既要行业全景，也要重点企业 | “混合”模板：主题层 + 若干重点企业组 |
| 离线/评测流程（CLI/eval） | 可复现、可回放、可统计 | 计划与编排可离线快照；实验脚本与产物在仓库外 |
| 未来 Provider 扩展 | 换 Bocha/Tavily/自建接口不改主流程 | 统一协议、注册表、凭据映射与契约测试 |

---

## 4. 统一语言与核心概念

为消除“批次/迭代/深度/广度”混用，建议在代码与文档中冻结以下术语（名称可在实施计划中微调，语义不变）：

| 术语 | 定义 |
|---|---|
| **ResearchMode（产品模式）** | GUI/CLI 暴露的 `quick / deep / industry` 三模式；决定默认预算、页数、确认环节与模板候选。 |
| **DecompositionTemplate（分解模板）** | 模式下的查询分解策略：`sector-panorama`（行业全景：宏/中/微主题）、`entity-matrix`（逐企业：实体 × 维度）、`hybrid`（混合）、`generic-levels`（常规通用层级）。 |
| **DecompositionPlan（分解计划）** | 结构化的研究计划产物：研究目标、层级、实体、维度、批次、每批种子 query、迭代上限、预期缺口与预算估计；由 planner 生成，兼容从旧文本计划书解析。 |
| **Level（层级）** | 宏观 / 中观 / 微观，或行业全景中的“产业链层 / 市场规模层 / 政策环境层 / 竞争格局层”等主题分组。 |
| **Batch（搜索批次）** | 计划内的一组同类查询/子研究单元；是预算、缓存、归因与并发控制的基本单位。 |
| **Iteration（迭代）** | 有两种必须区分的含义：①GPTR 内部研究迭代（受其配置如 `MAX_ITERATIONS` 影响）；②桌面侧查询扩展轮次（现有 `max_iterations`）。文档、UI、日志必须分别命名（如 `gptr_iterations` 与 `local_query_rounds`），不得共用一个数字。 |
| **GPTR Sub-Study（子研究）** | 一次独立的 GPTR `ResearchRequest` 及其会话产物；拥有独立 `task_id`、provider、预算/成本口径、缓存与素材标签。 |
| **Material（素材）** | 统一证据对象：在现有字段上增加 `source_provider / gptr_session_id / level / entity / dimension / batch_id / chapter_id / need_id` 等可空归因标签。 |
| **GapNeed（缺口项）** | 统一缺口账本条目：`need_id`、来源阶段、缺口描述、建议 query、状态、预算预留、关联素材、消费状态。 |
| **SearchProvider** | 搜索接口统一协议：接收 query/count/选项，返回规范化结果；声明能力（正文内容、域名过滤、分页等）与凭据要求。 |

---

## 5. 目标架构（待批准提案）

### 5.1 分层总览

```text
┌──────────────────────────────────────────────────────────────┐
│ 交互层  GUI(main.py) / CLI(cli.py) / eval                     │
│ 模式预设 quick · deep · industry（页数软门禁、预算、确认门）      │
│ 行业模板  sector-panorama · entity-matrix · hybrid             │
├──────────────────────────────────────────────────────────────┤
│ 计划层  DecompositionPlanner                                   │
│  结构化 DecompositionPlan（层级/实体/维度/批次/种子query/迭代）    │
│  兼容旧文本计划书解析与人工确认                                   │
├──────────────────────────────────────────────────────────────┤
│ 编排层  ResearchOrchestrator（新，绞杀者包裹旧 depth_search）     │
│  计划编译为 GPTR 子研究图 · 并发上限 · 预算/缓存/取消/恢复         │
│  子研究素材打标 → 统一素材池 → 规范化URL+语义去重                 │
├──────────────────────────────────────────────────────────────┤
│ 搜索层  SearchProvider Registry（统一协议）                     │
│  DeepSeek（默认） · Bocha（可切换） · Tavily（后置）             │
│  ├─ GPTR 路径：gptr_service → vendored retriever               │
│  └─ 补搜路径：桌面侧补搜/批次（过渡期保留，受同一预算与去重约束）   │
├──────────────────────────────────────────────────────────────┤
│ 证据层  Material 归因 · GapLedger 缺口账本 · 回配/受限重写       │
├──────────────────────────────────────────────────────────────┤
│ 写作与交付层（基本不动） 大纲/骨架/章节/复核/denoise/Word/精炼    │
└──────────────────────────────────────────────────────────────┘
```

实施采用**绞杀者模式**：新编排层先以 feature flag 与旧 `depth_search()` 并存，离线回放与小矩阵 A/B 达标后再切换默认；旧本地批次路径在观察期内保留，不立即删除。

### 5.2 模式—模板—计划—子研究的关系

- 产品层维持三个模式（已锁定 D1），不新增第五个 GUI 单选；“广度”以行业搜索下的模板或高级选项显式化。
- 模式决定**默认预算、页数门槛、确认环节、可用模板集合**；模板决定**查询分解轴**（主题层级 vs 实体 × 维度）；计划是模板实例化后的**合同**；编排层把计划编译为 GPTR 子研究与补搜任务。
- 计划仍需人工确认（沿用现有 `plan_confirm`），但确认界面应能展示结构化的“层级—批次—预计 GPTR 会话数/预算”，让用户在花钱前看到规模。

### 5.3 各运行形态的目标编排规格（提案）

> 表中“GPTR 子研究数”是**目标编译形态**，不是当前行为；具体映射存在待评审的核心决策 Q-MAP（见 5.4 与第 9 节），Phase 3 探针后冻结。

| 形态 | 模板 | 分解结构 | 目标 GPTR 编排（待 Q-MAP 与探针确认） | 补搜定位 |
|---|---|---|---|---|
| 常规报告 | `generic-levels` | 少量综合方向 | 1 个综合 GPTR 子研究；迭代参数经确认的配置白名单传递 | 计划级 + 章节级受控补搜；本地批次在 A/B 证明可替代后收缩 |
| 超深度（≥40 页软提示） | `sector-panorama` 深化版 | 宏观 / 中观 / 微观三层，每层含批次×迭代 | 贴近原始心智的首选：**3 个层级 GPTR 子研究**，层内批次/迭代通过种子 query 与配置影响；若无法确定性承载，退化为“每批次 1 个子研究”（示例为 3×2=6 个）并重新校准成本 | 缺口账本驱动的多层补搜，预算上限随深度预设提高 |
| 行业搜索·行业全景（默认） | `sector-panorama` | 产业链、市场规模、政策、竞争格局等主题层级 | 按主题层编译 2–4 个 GPTR 子研究（层数由计划与预算决定，不硬编码） | 行业数据/规模类缺口优先补搜，保留来源多样性检查 |
| 行业搜索·逐企业广度 | `entity-matrix` | 实体清单（用户自带或预取 ≤30）→ 梯队/分组 → 实体 × 维度 | 按**企业组**提交若干 GPTR 子研究（建议每组 3–5 家起步，避免 30 家=30 会话），每组携带实体×维度种子 query | 企业事实/数据缺口按 `entity/need_id` 定点补搜 |
| 行业搜索·混合 | `hybrid` | 主题层 + 重点企业组 | 行业全景子研究 + 有限企业组子研究，共享素材池与去重 | 统一缺口账本 |

GUI 呈现建议（细节在 Phase 5 计划冻结）：行业模式下增加“调研视角”选择——`行业全景（推荐默认）/ 逐企业广度 / 混合`；当用户任务文本被识别为“编号企业清单/企业后缀密集”时，可提示切换到逐企业模板，但不静默切换。CLI 对应增加模板参数（如 `--sector-template panorama|entity|hybrid`）；是否保留 `--mode breadth` 作为 `industry + entity` 的兼容别名由评审决定。

### 5.4 核心设计分叉：“批次 × 迭代”如何映射给 GPTR（Q-MAP）

当前一次 GPTR 请求只有单 `query`，其内部自行做查询规划与研究迭代；项目侧的“批次/迭代”是本地概念。要落实用户原始设计，有三条候选路线：

- **路线 A（贴近口述，优先实验）：层级 = GPTR 子研究。** 宏/中/微各 1 个 `ResearchRequest`，通过扩展请求 `config`（或服务支持的种子 query/上下文参数）把该层的批次方向与迭代上限传给 GPTR。优点是会话数=3，符合“拆 3 次”的直觉；难点是现有服务协议不接受结构化批次，需要小改 `gptr_service` 配置白名单/请求模型，并验证 GPTR 是否能稳定遵循种子结构。
- **路线 B（归因最清晰，成本更高）：批次 = GPTR 子研究。** 每个批次 1 个 `ResearchRequest`（携带该批多条种子 query 与迭代上限），层级作为分组标签。用户示例“3 层 × 2 批”对应 6 个会话。优点是预算、缓存、失败重试、素材归因都以批次为单位，最容易与现有 `ResearchState` 和缺口账本对齐；缺点是成本与墙钟显著上升，且受 worker 全局锁限制当前近乎串行。
- **路线 C（最小改动，先验证价值）：仍只发 1 个 GPTR 请求，但把层级/批次/迭代编码进压缩 query 与 config。** 改动最小，但历史已证明压缩 query 有长度上限（任务主体 + 方向标题约 150 字），无法可靠承载完整矩阵，可能重蹈“提示词写了但执行不可控”的问题。仅适合作为探针基线，不建议作为目标架构。

**推荐**：Phase 3 先实现 C 作为基线、A 作为首选实验、B 作为对照，在固定任务上比较“GPTR 会话数、墙钟、独立成本、层级/企业覆盖率、引用支持率、重复素材率”，再冻结 Q-MAP。在数据出来前，不把任何路线写成默认实现。

### 5.5 Provider 抽象与凭据

- 在 `shared/search/`（或经评审确定的位置）定义统一 `SearchProvider` 协议与注册表：`name`、`search(query, count, options) -> NormalizedResult[]`、能力声明、凭据字段名；统一结果字段（`title/url/snippet/content/source_provider/published_at/raw`）。
- 桌面侧 `DeepSeekAdapter` 改为协议实现，`SearchManager` 依赖注册表而非具体类；现有预算预留、查询规范化、安全策略、缓存键与软文合并逻辑保持不变。
- GPTR 侧保持“服务 + vendored retriever”边界：
  - 短期：扩展 `worker._task_environment()` 的 provider→环境变量/密钥映射，使任务级 `search_provider=bocha` 时能注入对应密钥；维持执行锁与环境隔离。
  - 中期（可选）：让 vendored retriever 支持显式配置传入密钥/端点，减少对进程级 `os.environ` 与全局锁的依赖；该改动属于 `third_party/` 最小补丁，需单独评审并更新 `vendor_manifest.json`。
- 配置沿用 `调研工具/config.py` 的加密体系：配置文件只存密钥引用或密文，日志/文档/测试不得出现明文；`research_config.json` 与 `gptr_service/.env` 不读取、不打印、不提交。
- Tavily：先在注册表中预留名称与能力位；真正接入时新写适配器（响应结构与 DeepSeek 不同）并补契约测试，是否进入首期取决于用户是否有实际 key 与使用计划。

### 5.6 素材归因、去重与缺口账本

- 统一素材池写入时补齐归因标签；跨 GPTR 子研究、本地批次、补搜的 URL 继续走现有规范化去重，叠加语义去重与同品牌软文合并。
- 新建轻量 `GapLedger`（建议放在 `shared/` 或 `调研工具/` 内聚模块，Phase 4 设计），统一三个写作期入口：章节 EXPAND 补搜、denoise 补搜、`final_gap_check`；计划级覆盖缺口可作为账本的上游来源。
- 每条缺口必须有终态：`resolved`（补到素材并被对应章节/附录消费）、`deferred`（证据不足/预算不足，进入人工复核清单）或 `rejected`（查询无结果/重复）。
- 回配采用受限定点重写：只重写关联 `chapter_id/need_id` 的段落或章节，限制重写轮次与 token 预算，并保留章节快照与回滚；不允许因一个最终缺口触发全文无限重写。
- 针对 `final_gap_check` 提出三选一策略，**Phase 0 归因后由用户拍板默认值**：
  1. `advise-only`：只输出缺口与建议 query，不自动搜索（最省、最可控，AI 倾向作为候选默认）；
  2. `append-only + 人工线索包`：维持自动搜索入池，但产物明确进入“未入正文的补证包”，在报告/UI 中可见，不再静默；
  3. `staged-rewrite`：在预算与轮次限制内做定点回写重写，闭环最完整但成本与回归风险最高。

### 5.7 与现有代码的映射（绞杀者迁移）

| 现有资产 | 目标架构中的位置 | 迁移方式 |
|---|---|---|
| `FusionResearchBot.depth_search()` / `run()` 阶段机 | 写作脊柱与阶段编排外壳 | 保留；搜索段逐步委托给 `ResearchOrchestrator`，用 flag 切换 |
| `SearchManager`、`GPTRResearcherAdapter` | Provider 注册表 + GPTR 子研究客户端 | 先抽协议、不改行为；再增加多子研究方法 |
| `execute_search_batches()` / `multi_search()` | 过渡期本地执行器与补搜执行器 | A/B 达标前保留；后续收缩为补搜/兜底 |
| `generate_plan()` 与文本批次解析 | `DecompositionPlanner` | 结构化计划与旧文本解析并存，旧解析作为兜底 |
| `check_plan_coverage()` / `auto_supplement_for_gaps()` | 计划级缺口来源 | 接入 `GapLedger`，保留覆盖度算法 |
| 章节 EXPAND / denoise / `final_gap_check` | 账本驱动的补搜与回配 | Phase 4 统一入口与终态 |
| `task_state.py` 断点恢复 | 子研究/缺口状态持久化 | 新增状态向后兼容，旧任务缺字段时可恢复 |
| `deliverables.compile_brief(mode=...)` | 页数档 | 产品化广度模板时接通 `breadth` 档或显式模板档 |
| `docs/WIKI.md`、全链路文档、README | 与最终实现对齐 | 每个 Phase 完成后同步更新，避免再次“两套命名” |

---

## 6. 关键决策记录

| ID | 决策 | 状态 | 备选/备注 |
|---|---|---|---|
| D1 | 执行层合并为统一查询分解引擎；产品层维持三模式，行业模式内含全景/广度/混合模板 | **已锁定（2026-12-18）** | 曾评估“新增第四模式”与“仅隐藏开关探针”；后者作为 Phase 3 实验手段保留 |
| D2 | 多 GPTR 能力优先在编排层通过多次 HTTP 子研究实现，不首先改造 vendored GPTR 内部 | 提案，待批准 | 中期为解除全局锁可最小修改 retriever 凭据注入 |
| D3 | Provider 先统一 DeepSeek + Bocha 与凭据映射；Tavily 后置到有真实需求/Key 时 | 提案，待批准 | 注册表先留扩展点，不提前写路由规则引擎 |
| D4 | “超深度 ≥40 页”采用可配置软门禁（提示 + 用户确认），不做硬阻断 | 提案，待批准 | 硬门禁可能诱发注水；阈值 `deep_min_pages` 默认 40 |
| D5 | 最终缺口默认策略在 Phase 0 归因后三选一（建议 advise-only 作为候选） | 待数据与用户决策 | 现状 append-only 且不回写，需消除“静默花费” |
| D6 | 迁移采用绞杀者 + feature flag + 离线回放/重复 A/B，达标后才切换默认 | 提案，待批准 | 旧路径观察期保留，不做一次性大爆炸重写 |
| D7 | AGENTS.md 保留为本地文件（`.gitignore` 第 54 行已忽略），不强制入库 | **已锁定（2026-12-18）** | 正式设计以本文（`docs/designs/`）入库评审 |

---

## 7. 分阶段计划与验证门

> 每个 Phase 启动前另写具体执行计划（任务粒度、文件、测试、回滚），并经用户确认；下表是路线图，不是已批准的施工令。

### Phase 0：只读归因与契约冻结（不改生产行为，建议首选）

- 复跑基线测试，记录真实 passed/failed/skipped。
- 基于最近任务产物与日志，梳理所有搜索/补搜调用点、调用次数、墙钟、token、GPTR 会话成本口径、素材→引用回流；量化 `final_gap_check` 的实际搜索花费与素材去向。
- 产出仓库外归因报告（执行目录 `c:\deepsearch\experiment_runs\attribution_20261218\`；旧 `attribution_20261217` 未生成。可执行计划：`docs/plans/2026-12-18-phase-0-readonly-attribution-workflow.md`）。
- **验证门**：数字可由落盘日志/脚本复算；不修改生产代码；形成后续 A/B 的固定任务集与指标口径（含/不含参考文献两种引用支持率口径）。

### Phase 1：搜索 Provider 统一层（行为保持）

- 定义协议/注册表/统一结果模型；桌面 DeepSeek 迁移到协议；补契约测试与录制响应（不打真实网络）。
- 接通 Bocha：桌面适配器注册 + GPTR worker 的 provider/密钥映射；配置兼容与密钥检查。
- **验证门**：现有搜索预算、去重、缓存键、安全守卫测试全绿；同一 query 在默认 DeepSeek 下行为无未解释变化；切换 provider 仅靠配置。
- **回滚**：flag/配置切回旧 `SearchManager` 装配；新模块独立，不影响任务状态。

### Phase 2：结构化分解计划（只产出，不接执行）

- 定义 `DecompositionPlan` 数据模型与 planner 输出 schema；用历史计划书/真实任务做离线快照与解析兼容测试；旧文本解析保留为兜底。
- 明确“批次/迭代/层级/子研究”字段与 UI/日志命名。
- **验证门**：历史计划书解析成功率不低于旧解析器；结构化结果可人工审阅；此阶段不增加任何真实搜索调用。

### Phase 3：GPTR 多子研究编排探针（高风险，需单独授权真实花费）

- 新建 `ResearchOrchestrator` 最小实现与 feature flag；支持路线 C/A/B 实验形态、子研究素材打标、统一去重、预算/缓存/取消/断点状态。
- 在仓库外脚本 + 固定任务集上跑小矩阵：`1×GPTR 基线`、`宏/中/微 3 子研究`、`批次级 6 子研究（可选）`、`实体矩阵`；每格重复 2–3 次。
- **验证门**：给出墙钟、GPTR 会话数与独立成本、桌面预算/token、层级/企业覆盖率、去重率、引用支持率（两种口径）、失败率；数据决定 Q-MAP 与默认形态，不允许单次结果定案。
- **治理门**：每次真实 API 花费运行前向用户确认范围与预算；遵守 gptr_service 当前串行锁约束，不并发改写同一服务进程环境。

### Phase 4：统一缺口账本与素材回配

- 落地 `GapLedger` 与三入口统一；素材按 `chapter_id/need_id` 回配；实现受限定点重写与 `final_gap_check` 三策略。
- 先补离线表征测试（开环补搜、重复缺口、预算耗尽、回写轮次上限、任务恢复）。
- **验证门**：每条补搜素材有消费/终态标记；定点重写不造成章节无限循环；固定素材回放指标不劣化。
- **默认策略**：依据 Phase 0 归因由用户选择 D5。

### Phase 5：模式模板产品化与文档对齐

- GUI 行业模式“调研视角”选择、任务识别提示、计划确认页展示子研究规模；CLI/eval 参数；预设与配置迁移；40 页软门禁；`compile_brief` 页数档；任务恢复兼容。
- 同步更新 `docs/WIKI.md`、`docs/调研工具_全链路.md`、README 与 AGENTS.md 现状节。
- **验证门**：三模式 × 三模板的离线/冒烟矩阵通过；旧配置与旧任务可打开可恢复；文档术语与代码一致。

---

## 8. HOTL 契约

### 8.1 Intent Contract

```yaml
intent: >-
  在不破坏现有报告质量、预算、任务恢复与密钥安全的前提下，把检索架构迁移到
  “GPTR 为主要研究入口、统一分解计划驱动多子研究、Provider 可插拔、缺口可追踪闭环”
  的目标态，并以可重复测量决定每一步默认行为的切换。
constraints:
  - 未经用户批准不写实现代码；不擅自 commit/push/merge
  - 主工作区保持干净，代码改动在隔离 worktree；实验脚本与产物放仓库外
  - 不读取/打印/提交 research_config.json、.env 等含密钥文件；报告中不出现真实 Key
  - Windows PowerShell 5 不使用 && / ||；中文 Git 检索用 UTF-8 Python subprocess 脚本
  - 手术式修改；旧搜索/批次路径在 A/B 达标前保留，不做一次性删除
  - third_party/gpt_researcher 保持最小补丁并更新 vendor_manifest.json
  - 单次真实端到端运行不得作为质量/稳定性结论
success_criteria:
  - 基线测试复跑无未解释回归；新增契约/快照/表征测试随 Phase 落地并通过
  - DeepSeek 默认路径行为兼容；Bocha 可配置切换；Tavily 接入时点明确
  - 分解计划、GPTR 子研究、素材归因、缺口账本可在日志与任务产物中追溯
  - 超深度三拆与广度模板有重复测量报告，默认选择由数据 + 用户批准决定
  - 所有补搜素材具有“被消费 / deferred / rejected”终态，final_gap 不再静默花费
risk_level: high   # 涉及付费外部 API、核心流水线重构、配置与可能的 vendored 改动
```

### 8.2 Verification Contract

```yaml
verify_steps:
  - 基线核验: 在干净 worktree 复跑 python -m pytest tests 调研工具 -q（以实际可运行为准），记录基线
  - 离线测试: 每个 Phase 的协议契约、计划快照、缺口表征、预算/去重/恢复测试
  - 回放评估: 固定素材回放，比较引用支持率（含/不含参考文献两种口径）、覆盖率、token、耗时
  - 真实探针: Phase 3 经单独授权后运行小矩阵，每形态重复 2-3 次，产物落仓库外目录
  - 静态核查: provider/密钥映射、feature flag 默认值、配置向后兼容、无明文密钥、无未授权文件
  - 文档一致性: WIKI/全链路/README/AGENTS.md 与最终术语、模式、参数一致
confirm:
  - 测试输出与归因报告可复算、可追溯
  - 用户在每个 Phase 评审点明确批准后才进入下一 Phase
```

### 8.3 Governance Contract

```yaml
approval_gates:
  - 本 initiative 设计文档整体批准
  - 每个 Phase 的执行计划批准（writing-plans 产物）
  - Phase 3 每次产生真实 API 费用的探针范围与预算批准
  - 任何默认编排切换、GUI/CLI 模式变更、配置不兼容迁移、third_party 补丁
  - final_gap_check 默认策略（D5）与 40 页门禁形态（D4）
rollback:
  - 新能力全部位于 feature flag 后，关闭 flag 即恢复旧 depth_search 路径
  - 代码在独立 worktree/分支，弃用分支即可；不向主分支做未授权合并
  - 配置变更保留旧字段与读取兼容；任务状态新增字段允许缺省恢复
  - 探针与实验产物在仓库外，删除实验目录不影响主仓库
ownership:
  - 产品语义、成本容忍度、模式分合与默认策略：用户最终负责
  - 架构方案、证据采集、测试与实施：AI 协作负责，结论需可核验
```

---

## 9. 风险与开放问题

### 9.1 主要风险与缓解

| 风险 | 影响 | 缓解 |
|---|---|---|
| 3/6 个 GPTR 子研究导致成本与墙钟成倍上升，且 worker 全局锁使任务近乎串行 | 超深度可用性下降、费用失控 | Phase 3 先测真实耗时与账单口径；并发/队列/取消与服务锁改造单列；设子研究数与总预算硬上限 |
| 多个 GPTR 子研究结果重复、结论冲突 | 素材冗余、报告自相矛盾 | 统一池去重、层级/实体标签、跨子研究冲突在大纲/编辑器阶段显式处理 |
| 结构化 planner 输出不稳定 | 计划解析失败或批次失控 | schema 校验 + 旧文本解析兜底 + 人工确认页展示规模 |
| Provider 响应结构/能力差异、密钥串用 | 搜索质量波动、凭据泄漏风险 | 统一协议与契约测试；worker 环境隔离；禁止密钥回退到无关 `OPENAI_API_KEY`（现有 DeepSeek retriever 已有此防护，需保持） |
| 40 页硬门槛诱发注水 | 报告变长但信息密度下降 | 采用软门禁；页数按写作预算估算，后续可做渲染后页数回测 |
| 缺口闭环触发多轮重写 | token 失控、章节漂移 | 定点/限章/限轮次重写 + 快照回滚；默认策略先保守 |
| 评测波动（同一修复两次支持率 0.46/0.35） | 错误决策 | 固定任务/素材回放、重复测量、报告区间而非单点 |
| 考古未覆盖 clone 前远端历史 | 误判“从未存在” | 所有历史结论带证据边界；需要时经授权联网 fetch 或按用户提供线索定点核查 |
| Windows/PowerShell 5 中文编码与脚本策略 | 考古/实验脚本假阴性或被拦截 | 用 UTF-8 Python `subprocess` list 参数；命令用 `;` 分隔；不要求修改执行策略 |

### 9.2 待用户/评审回答的开放问题

1. **Q-MAP**：超深度“批次 × 迭代”优先采用路线 A（3 个层级子研究）还是直接对照 B（批次级子研究）？是否接受 Phase 3 同时做 A/B/C 探针并按数据冻结？
2. **Q-ITER**：UI/日志中 `gptr_iterations` 与 `local_query_rounds` 如何呈现？默认数值是否沿用“深度 3 批 × 3 迭代”并重新映射？
3. **Q-ENTITY**：逐企业模板的名单来源（仅用户输入 / 自动预取 / 两者）、上限（现预取最多 30）、企业组大小（建议 3–5 家/子研究）是否认可？
4. **Q-SERVICE**：是否允许在 Phase 3 同步评估解除/弱化 `gptr_service` 全局锁的技术方案（任务级 provider/key 注入），还是先接受串行以降低风险？
5. **Q-FINAL-GAP**：最终缺口默认选 advise-only、append-only 线索包还是 staged-rewrite？是否先做 Phase 0 归因再决定？
6. **Q-40P**：40 页软门禁的触发方式（仅提示 / 要求二次确认 / 自动上调深度预设）与是否做成可配置项？
7. **Q-TAVILY**：是否已有 Tavily Key 与明确使用场景？若否则明确推迟到独立 Phase。
8. **Q-ENTRY**：行业模板在 GUI 用单选、下拉还是“自动识别 + 可改”？CLI 是否需要 `breadth` 兼容别名？

---

## 10. 评估与测量方案

- **离线优先**：用历史任务的计划、素材与章节快照构建固定回放集；新增分解计划快照测试、Provider 契约测试（录制响应）、缺口账本表征测试、任务恢复兼容测试。
- **探针矩阵（Phase 3，仓库外）**：

| 维度 | 取值 |
|---|---|
| 任务类型 | 常规主题 / 行业全景（产业链+规模）/ 逐企业清单 / 混合 / 超深度长报告 |
| 编排形态 | 1×GPTR 基线（C）· 宏中微 3 子研究（A）· 批次级子研究（B）· 实体矩阵 |
| 重复次数 | 每格至少 2–3 次，报告均值与离散程度，不使用单次结果 |
| 核心指标 | 墙钟、GPTR 会话数与服务侧成本、桌面预算/token、素材数、去重率、层级/实体覆盖率、章节素材回配率、引用支持率（含/不含参考文献两口径）、缺口闭环率、人工质量评分 |

- **产物纪律**：实验脚本、原始响应、日志、对比报告全部放 `c:\deepsearch\experiment_runs\<主题>_<日期>\`；仓库内只保留最终采纳的测试与代码；PowerShell 5 导出文件注意 BOM，不盲目 `git apply`。
- **成本纪律**：GPTR 会话成本与桌面搜索预算分账记录；DeepSeek 搜索按成功请求计费（retriever 注释给出的口径为 5 元/千次，实际以供应商账单为准）；探针前设定费用上限并经用户确认。

---

## 11. 证据与参考索引

- 本地工作宪章（原始设计 6 条全文、工作规则）：`AGENTS.md`（仓库根，Git 忽略）。
- Git 考古报告与可复跑脚本：`c:\deepsearch\experiment_runs\git_archaeology_20261217\archaeology_report.md`。
- 现有架构文档：`docs/WIKI.md`（6.1–6.5 计划与搜索矩阵、8.1–8.6 缺口补搜、11.4 已知债务、11.5 代码地图）、`docs/调研工具_全链路.md`（第五节搜索策略与预设表）。
- 关键源码（符号入口）：
  - `调研工具/main.py`：模式单选、模式切换、页数控件、`compile_brief` 调用。
  - `调研工具/engine.py`：`FusionResearchBot`、`depth_search()`、`generate_plan()`、`_prefetch_entity_list()`、`check_plan_coverage()`、`auto_supplement_for_gaps()`、章节 EXPAND/denoise 补搜、`final_gap_check()`、V15 管线。
  - `调研工具/search.py`：`DeepSeekAdapter`、`GPTRResearcherAdapter`、`SearchManager`、`multi_search()`、`execute_search_batches()`、`_gptr_request_config()`。
  - `gptr_service/core/worker.py`：`_execution_lock`、`_task_environment()`、`_execute()`；`gptr_service/api/routes.py`：`ResearchRequest`。
  - `third_party/gpt_researcher/gpt_researcher/retrievers/deepseek/deepseek.py`、`.../retrievers/bocha/bocha.py`。
  - `shared/search/adapters.py`、`shared/billing/router.py`、`调研工具/config.py`、`调研工具/task_state.py`、`调研工具/deliverables.py`、`cli.py`。
- 既有实验结论：默认第二轮本地搜索有独立引用贡献（不可直接砍）；证据化骨架 A/B 增加约 14.4s 与 6,200 tokens 且未证明质量提升（代码已回退）；端到端单次结果波动大，需重复测量。
