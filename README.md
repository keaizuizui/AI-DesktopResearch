# 小醉桌面研究 v1.3.0

> 让AI成为代码的粘合剂，一条受控的工程流水线：人负责需求，AI负责提问、规划、写作和复核，代码负责边界、预算、证据和交付。

小醉桌面研究是一个针对 GPT Researcher 优化的单人桌面调研工具，主要推荐用在商业场景桌面调研工作，专注拯救文员的调研困境（例如发癫企业的每周调研安排、超 50 页调研需求等）。你要写的报告越长，查的资料越多，效果越好，性价比越高。【推荐25页报告起步开始使用本项目，单次跑完预计30分钟，50页在峰时大概在8元；成本为估算，非账单】

只需要输入需求，确定调研规划页码数量，该软件就会完成澄清反问、调研规划、多轮搜索、素材评估、章节扩写、缺口补搜、质量复核，最后生成带来源附录的 Word 报告、Excel 数据附录、图表和精炼版。

**【请注意】** 在本项目当前开放阶段，更推荐使用 `deepseek-flash` + DeepSeek 搜索 API 接口；未来如产生更好的 AI 模型和接口，推荐用户自行改造。

![主界面](docs/assets/gui-main.png)

## 这是什么

- **一个桌面调研工作台**：Python 撰写的桌面 GUI 调研工作台，本地运行（不能断网，否则无法查询网络信息），单任务交互。
- **一条有边界的 Agent 流水线**：AI 只在澄清、规划、写作、复核等节点工作，不能自由决定搜索预算、阶段顺序和交付格式。
- **一份可追溯的报告产物**：正文带 `[n]` 来源编号，附加来源附录、声明账本、质量评分和任务状态。
- **一个可恢复的任务系统**：核心阶段失败会保留素材、大纲和已写章节，支持从失败阶段重试。

它**不是**：

- 不是聊天机器人，也不是“给一句话就全自动跑完”的黑盒 Agent；
- 不是私有知识库/RAG，不接收本地文件上传，只研究互联网公开信息；
- 不保证事实绝对正确。质量评分是自检参考，关键数据仍需人工复核。

## 为什么是“管控 AI”的架构

在 2026 年即将过完之际，仍有很多人对 Agent 的理解是所谓的“自主规范”，却完全忽视了借助工程框架完全规训 AI 的优势。

把现在市面上大多数所谓的 Agent 拆开来看，其实只有三件事：

- 写一段 system prompt，定义角色和规则；
- 注册几个 tool 和 skill（查数据、写报告）；
- 用户输入一句话，模型挑一个或几个 tool 调用，再把结果组织成回答。

本质上，它只是一个“用自然语言触发函数调用”的工具。这种模式看起来自由，实际会带来三类典型的失控：

- 预算失控：模型觉得“信息还不够”就无限地再搜一轮；
- 流程失控：模型擅自跳过该做的步骤或改变交付结构；
- 内容失控：在没有素材支撑的情况下编造数据、品牌和案例。

本项目想指出的正是深度 Agent 的未来方向：不是让模型多接几个工具，而是由工程代码承载流程、预算、证据与交付边界。

这在针对一个具体的专业任务时，具有极大的不可控性。本项目把 AI 当作**有创造力的执行者**，而不是系统的主宰。工程代码负责把 AI 放在一个明确范围内，让它提供人味、结构和表达，但不让它越过证据、预算和流程边界。

未来 AI 或许上下文更多、工具更智能，但它的调研流程和规范仍是不可控的，本项目旨在指出可控的方案。

| 层 | 负责什么 | 是否使用 AI |
|---|---|---|
| 桌面 GUI | 输入需求、展示澄清/计划/骨架、日志、最终报告、重试 | 否 |
| 编排引擎 `engine.py` | 固定阶段、搜索矩阵、预算、断点、重试、交付 | 否 |
| 工具层 `search.py` / `memory.py` / `deliverables.py` | 搜索、抓取、去重、BM25/向量检索、Word/Excel/图表 | 否 |
| AI 节点 | 澄清问题、调研计划、章节写作、事实核查、统编、质量评估 | 是，受结构化输出和提示约束 |
| 证据层 `ClaimLedger` / `QualityGate` | 声明与来源、质量门禁、过程日志 | 部分 LLM 抽取 + 规则校验 |
| 人 | 回答澄清、确认计划、确认骨架、控制面修改、决定是否重试 | 人 |

在很多 Agent 项目中，用户只是任务的发起者和结果的接收者，这导致人的无所适从。本项目把人明确设计为流水线中的环节：回答澄清问题、确认调研计划、确认报告骨架、在控制面上提出修改意见、决定失败后是否重试。让人在每一步及时注入自身需求，帮助 AI 回归正确。

### AI 的权限边界

AI 可以：

- 判断哪些澄清问题必须问，哪些可以从需求中推断；
- 提出调研方向、核心追问和搜索批次；
- 在给定素材和骨架下扩写章节；
- 对章节做事实核查、批评和改写；
- 对全篇做统稿、去噪和模式提炼。

AI 不可以：

- 自行增加搜索预算或跳过阶段；
- 在没有素材支撑时编造数据、品牌或案例；
- 改变章节数量、标题和交付结构；
- 在质量检查失败时静默通过；
- 把未完成的阶段当成成功。

### “人味和创意”从哪里来

写作节点会拿到章节骨架、素材列表、前文核心事实和写作约束。AI 在这个范围内决定叙事顺序、段落节奏、表格组织、案例讲法和标题表达；代码则用来源编号、数据密度、章节完整性和质量门禁把结果拉回可交付范围。

一句话：**AI 负责写得像人，代码负责不让它写飞。**

## GPT Researcher + TTD-DR 框架

本项目可以简述为 GPT Researcher + TTD-DR 框架。

GPT Researcher 负责完成主要素材的抓取工作。素材抓取完成后，进行去重、分级、评估、聚类，随后生成扩写骨架。

GPTR 的召回质量直接决定素材量：长 query 会被当成整句处理而不拆子查询，所以系统只传「任务主体 + 最多 3 个方向标题」的精简查询；GPTR 参数已在桌面配置中补齐：`report_type`（默认 `research_report`；可选 `research_report/resource_report/outline_report/custom_report/detailed_report/subtopic_report/deep`，支持 `深度报告`/`信源报告` 等别名；摘要报告不对外提供，`summary_report` 支持已移除，传入 `summary_report`/`摘要报告`/`摘要`/`summary` 均回退 `research_report`；常规与深度报告用 `research_report`；`resource_report` 可作为主报告类型，或在默认开启的 `gptr_resource_report_enabled` 下作为同会话额外信源评估（见下））、`report_tone`（默认 `Objective`，支持 `客观`/`理性` 等中文别名，服务端转成 GPTR `Tone` 枚举）、`gptr_report_format`、`gptr_report_source`、`gptr_max_iterations`、`gptr_max_subtopics`、`gptr_deep_research_breadth/depth/concurrency`、`gptr_temperature`、`gptr_reasoning_effort`；服务端 worker 按任务 `config` 覆盖该任务实例的 `researcher.cfg` 属性（不写全局 env，不同任务互不影响），未传时沿用服务端启动 env 或 GPTR 默认值；`report_type` 是任务级单值构造参数；PDF 抓取保留，使用 MIT 的 pdfplumber 替代 AGPL 的 PyMuPDFLoader；返回的原始报告按 3000 字分片解析（最多 30000 字，上限 60 条），解析调用关闭推理预算避免 `reasoning_tokens` 挤占输出配额；若 JSON 仍被截断，会从残缺数组中恢复已完整闭合的素材条目；同一来源页面的多条事实会用唯一 URL 片段（`#gptr-N`）保留，避免入库时按 URL 去重被吞掉。报告生成开关：`gptr_write_report_enabled` 默认 `false`，仅当任务 `config.write_report is True` 时 worker 在 `conduct_research()` 后调用 `write_report()` 并返回报告文本（异常或空结果回退 context，旧客户端不受影响）；`gptr_total_words` 默认 3000（服务端接受 500-6000，任务级覆盖实例 cfg，修复 GPTR 默认 1200 导致报告偏短）；`detailed_report` 已补上通用研究报告 prompt 映射，不再触发 `Invalid report type` 警告。真实开/关冒烟已执行（同主题 `research_report`、3000 字）：off 141.8s/21,021 字/10 URL，on 210.8s/14,928 字/26 个标题/8 URL；经 `parse_research_to_materials` 解析素材从 60 条降至 50 条，因此 `gptr_write_report_enabled` 保持默认 `false`，不默认替换素材上下文。改用骨架通道：`gptr_skeleton_enabled` 默认 `true`，超时联动 `gptr_skeleton_timeout` 默认 1200（避免检索+写报告超过默认 600s），桌面请求联动 `write_report=true`、`report_in_artifacts=true`、`return_artifacts=true`、`report_timeout_sec=120`；worker 保持 `result` 为原始检索上下文，报告脱敏后写入 `artifacts.report_text`，桌面保存 `后台调试/gptr_report.md` 并解析为 ≤1800 字结构候选（标题树 + URL→本地素材全局编号绑定）注入大纲提示词；无本地素材绑定的候选章节不新增，未绑定数字会从 `thesis/points` 剥离并记录到 `后台调试/gptr_skeleton_audit.json`；报告过短/异常/超时自动回退旧链路，超深度三层路径 V1 不接入。另修复聚类简报（素材 ≥10 条）缺少素材编号导致大纲 `material_idxs` 猜编号、章节素材绑定失锚的问题，简报现在输出与 `all_materials` 全局 1 起始一致的“可引用素材编号”。超深度模式页数低于 40 时，GUI 选择超深度或开始前会自动抬升到 40 并明确提示，engine 低页数门禁会输出明确 warning（40 页门禁不取消）。

**GPTR 信源评估（`resource_report`）消费链**：`gptr_resource_report_enabled` 默认 `true`。主报告不是 `resource_report` 时，服务端 worker 在同一研究上下文里额外调用一次 `write_report` 生成信源评估报告（只多一次写作、不重复检索），脱敏后经 `artifacts.resource_report_text` 返回；`gptr_resource_report_words` 默认 1200（服务端接受 300-3000），`gptr_resource_report_timeout` 默认 120 秒（服务端 1-600），失败或超时只记录 `resource_report_error`，不影响主报告。主 `report_type=resource_report` 时直接复用主报告，不重复生成。桌面端落盘 `后台调试/gptr_resource_report.md` 与结构化 `后台调试/gptr_resource_sources.json`（URL/标题/来源类型/可靠性/推荐星级/相关性/贡献/风险/口径提示/缺口；超深度按宏观/中观/微观三层合并去重），并形成消费链：≤800 字信源推荐摘要注入大纲提示词；章节写作按主题匹配注入“本章推荐信源”（仅作选材与可信度参考，不是素材）；按 URL（忽略 scheme/query 的宽松指纹）或标题匹配素材，按推荐星级提升 `llm_score/tier/reliability/confidence`（只升不降、不删除）并用于章节素材稳定重排。关闭开关时请求不新增任何键；恢复/回炉场景从磁盘懒加载，超深度层缓存新增 `resource_report_text` 字段并兼容旧缓存。

TTD-DR 框架基于骨架分层注入素材，扩写当前章节；最终所有章节按大纲顺序，注入前层认知串行完成。同时设定写作者、项目经理、审稿者三视角审查产出物，以保证跨章上下文一致。

另设计了噪音识别功能：对无数据支撑的论断、缺案例的泛泛而谈和缺来源的数据，安排补搜或重写。

## 主要功能

- 智能澄清：3–5 个高信息增益问题；借助推理引擎，引入世界模型概念进行问题评估，不问用户无意义的问题。
- 调研规划：方向、核心追问、搜索批次、覆盖度预检。
- 搜索矩阵：批次数 × 迭代数 × Top K × 预算；常规/超深度/行业搜索三套策略。
- 多源检索：GPT Researcher 为主搜引擎，DeepSeek Search 补搜接口；Playwright 为补充抓取，失败后切 DeepSeek Fetch。
- 素材治理：去重、来源分级、相关性评分、主题聚类、分层注入；软文不整篇丢弃，只提取可核验事实并标注「企业自述」，同品牌多篇合并为一个信源。
- 逐章扩写：素材不足时定向补搜；事实核查、批评改写、全篇统稿。
- 缺口补搜：计划级、章节级、最终缺口三层补搜，受预算硬约束。
- 质量复核：数据防坑与跨章修正、越界引用标记、来源多样性、数据密度、章节均衡、声明账本、引用支持率、确定性质量门禁。
- 交付：Word 报告、Excel 数据附录、图表、Dashboard、精炼版、溯源附录。
- 任务恢复：阶段状态落盘；失败后从失败阶段重试，不重复写作。

## 为什么不是又一个网页 Agent

网页版深度调研 Agent 已经把“一句话生成报告”做到了极致。但当你真要把那份报告交出去时，问题才刚开始：数据从哪来？哪一句是编的？跑到一半失败了怎么办？这次到底搜了多少轮、花了多少钱？

这个项目不试图让模型更聪明，它想让流程更可靠：**让 AI 写出来的东西，敢签字。**

- **它交付的是文件，不是聊天记录。** Word 主报告、Excel 数据附录、图表、Dashboard、精炼版、S/A/B/C 溯源表，一次出齐。
- **它允许你在过程中插手。** 澄清、计划、骨架三道确认；不满意可以回炉，也可以指定某个方向补搜，而不是等一个黑盒跑完再后悔。
- **它把桌面侧查询预算写死在代码里。** 批次、迭代、回退和补搜共用硬上限；不存在“模型觉得还不够，就再搜十轮”。GPTR 主研究是独立会话，单独核算。
- **它记得自己走到哪一步。** 阶段、素材、大纲、章节逐段落盘，失败从断点续跑，已经写完的章节不重写。
- **它的每句话都能回到来源。** `[n]` 编号、S/A/B/C 信源分级、声明账本、来源附录；一条素材都没拿到时直接失败，而不是硬写。
- **它是开源的，也是可替换的。** 模型、提示词、搜索源、降级策略都在你手里；不满意可以改，而不是等厂商更新。

如果只是想随手问一下，网页 Agent 更快、更便宜、更省事，这一点没必要回避。但如果你要的是一份能交给客户、能过评审、出了事能追溯到来源的报告，这个项目的价值才真正开始。

**AI 负责写得像人，代码负责不让它写飞。**

## 它是怎么做到的

### 先问清楚，再动手

同一个题目，范围不同会导出完全不同的报告。GUI 会给出 3–5 个澄清问题，每个都说明“为什么问”和“回答后影响什么”。更关键的是，问题生成后还有一层推演引擎：能搜到的、能算出来的、能用默认假设覆盖的，一律不问；只有涉及你的预算、资源、偏好和独特定位的，才列为必问。全部可推理时，系统给你一页推断摘要，确认即可。

### 计划是一份合同

计划包含调研方向、核心追问和搜索批次，但不允许规定“第一章几页”。章节结构必须由素材决定。风险提醒不再固定出现：只有需求明确涉及风险、合规或下行压力时才写，且不单独成章；检索计划与搜索批次也不进报告目录。计划确认后，搜索批次 × 迭代数给出查询计划，桌面侧 DeepSeek 查询、回退、转载和补搜受 `ResearchState` 预算硬上限约束；默认值和路线上限由代码控制，用户在策略页显式设置的预算优先。**GPTR 主研究按独立研究会话运行，刻意不占用这个查询预算，也不受 `max_search_budget=0` 限制**；其内部检索轮数与费用由 GPTR 服务和模型配置决定，应单独估算。后面补什么、大纲够不够，都对照这份计划判断。

### 缺什么补什么，但绝不失控

缺口分三层暴露：计划方向没覆盖、某章素材不足、定稿后仍有子话题缺失。三层补搜共用同一个预算池，扣完即停；停止条件只有四个：预算耗尽、开关关闭、没有可执行的查询、补搜无结果。不存在“AI 觉得还不够就继续搜”的路径。

### 写作不是一次生成，是十条纪律

每章依次经过：复用检查 → 取素材 → 不足补搜 → 聚类分层注入 → 生成 → 事实核查 → 双向审稿 → 编造检测 → 更新跨章上下文 → 立即落盘。双向审稿会把段落顺序颠倒再审一遍，降低位置偏见；重写前做 embedding 相似度检测，防止模型在原地打转。

### 失败了，从断点继续

阶段状态、素材、大纲、章节全部落盘。任务中断后，GUI 的“重试上次任务”会带上 `resume_task_id`，引擎跳过已完成阶段，已写章节直接复用。瞬时错误自动重试 2 次，退避 5 秒和 15 秒；非瞬时错误立即失败，不浪费重试。

### 测试与回归

- 四套自检：`test_guards.py`（11 项规则守卫）、`test_regression.py`（22 项综合回归）、`test_engine.py --quick`（7 项引擎）、`test_audit_fixes.py`（14 项审计修复）。
- 节点资料库：`output/e2e_gui_review/测试资料库/` 把一次完整任务的过程产物按节点固化（计划书、批次、主题词、素材、骨架、章节、报告），用 `replay.py --node batches|materials|chapters` 离线回放下游逻辑，不必重跑 LLM 与搜索。

更细的机制、阈值和代码位置见 [Wiki](docs/WIKI.md)。

## 快速开始

### 1. 环境

- Python **3.10+**（推荐 3.11–3.13）
- Windows 10/11（主支持平台；macOS/Linux 可运行，但 GUI 主题以 Windows 为主）
- 一个 DeepSeek API Key

### 2. 安装

```powershell
git clone <your-repo-url>
cd AI-DesktopResearch

python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -r requirements-research.txt
```

macOS / Linux：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-research.txt
# Linux 如缺少 tkinter：sudo apt install python3-tk
```

> `requirements-research.txt` 只是桌面最小依赖，不含 GPTR 服务运行所需的 langchain / pdfplumber / fastapi 等。使用默认的 GPTR 主搜索时，源码运行请再执行 `python -m pip install -e ".[gptr]"`；使用 GitHub Release 的 wheel 请直接安装带 `[gptr]` 扩展的 wheel（见下文「GPT Researcher 服务」）。不需要也不应另行安装 PyPI `gpt-researcher`，本项目使用仓库内补丁版 GPTR。

### 3. 配置

```powershell
Copy-Item 调研工具\research_config.example.json 调研工具\research_config.json
notepad 调研工具\research_config.json
```

至少填写：

```json
{
  "llm_api_key": "sk-你的-deepseek-key",
  "llm_base_url": "https://api.deepseek.com/v1",
  "plan_model": "deepseek-flash",
  "write_model": "deepseek-flash",
  "output_dir": "output"
}
```

常用字段：

| 字段 | 必填 | 说明 |
|---|---|---|
| `llm_api_key` | 是 | DeepSeek Key；GUI 保存后加密写入 `research_config.json`，也可用 `OPENAI_API_KEY` 注入 |
| `llm_base_url` | 是 | 默认 DeepSeek；兼容 OpenAI 协议的服务可替换 |
| `plan_model` / `write_model` | 是 | 规划与写作模型；默认 `deepseek-flash`，可换成账号可用模型 |
| `search_api_key` | 否 | 桌面侧 DeepSeek 搜索 Key；留空时由桌面端复用 `llm_api_key`。独立部署的 GPTR 服务默认不做这一隐式回退，需显式配置 `DEEPSEEK_API_KEY`，或设置 `GPTR_DEEPSEEK_FALLBACK_TO_LLM=1` |
| `search_api_endpoint` | 否 | 默认 `https://api.deepseek.com/v1/tools/search` |
| `output_dir` | 否 | 报告、图表、Excel 输出目录，默认 `output` |
| `gptr_auto_start` | 否 | 默认 `true`；本机 GPTR 服务未启动时自动拉起 |
| `gptr_service_url` | 否 | 默认 `http://127.0.0.1:8000/api/v1` |
| `gptr_service_path` | 否 | GPTR 服务目录；留空时使用仓库内 `gptr_service/` |
| `gptr_custom_prompt` | 否 | 自定义报告提示词，默认空、限长 2000 字；仅当 `report_type=custom_report` 时由 GPTR 使用，其他报告类型忽略 |
| `ollama_host` / `ollama_model` | 否 | 本地 embedding；不装 Ollama 会自动回退 BM25 |
| `batch_search_targeted` | 否 | 默认 `true`；批次搜索只补 GPTR 未覆盖的查询，避免重复搜索 |
| `deep_scrape_selection_strategy` | 否 | 默认 `need_full_gptr`（正文短/摘要级 + GPTR 优先）；可选 `llm_score` 旧行为或 `storm_rerank` 实验 |
| `deep_scrape_precheck_robots` | 否 | 默认 `true`；深爬选 Top N 前先做安全+robots 预检，拒绝页不占名额 |
| `original_library_enabled` / `original_library_ttl_days` | 否 | 默认开启、3 天 TTL；深爬原文写入本地原文库，默认仅当前任务可检索（测试复测或原素材重写才跨任务） |
| `original_library_meili_enabled` | 否 | 默认 `false`；开启后同步写入 Meilisearch `research_sources` 索引 |
| `original_library_retrieval_enabled` / `original_library_retrieval_top_k` | 否 | 默认开启、Top 3；章节素材不足时从原文库检索片段补面 |
| `enable_storm_debate` | 否 | 默认 `false`；STORM 多角度查询（主搜索），会产生额外查询 |
| `enable_storm_review` | 否 | 默认 `false`；STORM 三视角审稿，质量检查阶段生成审稿问题写入 `storm_review.json`，不自动改正文 |

GUI 的【配置】页与这些字段一一对应。保存后，配置会同步到环境变量，供 GPTR 服务读取。

GPTR 服务无需单独填 Key：调研工具提交任务时会把 `llm_api_key` 透传给服务。只有手动启动 `gptr_service` 并绕过 GUI 直接调用 API 时，才需要复制 `gptr_service/.env.example` 为 `.env` 并填写。

`research_config.json` 已被 `.gitignore` 忽略，不会进入仓库。v1.2.1 起，GUI 保存的 Key 会使用本机随机密钥加密，密钥保存在 `~/.xiaozui_enc_key`；请同时备份该密钥，丢失后已加密配置无法解密。历史明文配置仍可读取，并在下次保存时自动加密。不要提交真实 Key。

GPTR 服务默认仅监听 `127.0.0.1`，本机访问无需 token。若配置 `GPTR_API_TOKEN`，桌面端进程也需要设置同一个值；将服务暴露到非本机地址前必须设置该 token。

### 4. 运行

```powershell
python 调研工具\main.py
```

在左侧输入调研需求，选择页数和报告模式，点击【开始生成】。后续按界面提示完成澄清回答、计划确认和骨架确认。

命令行运行（无 GUI）：

```powershell
# 单个任务
python cli.py run "分析中国无糖茶市场" --pages 30

# 只校验配置，不调用模型
python cli.py run "分析中国无糖茶市场" --dry-run

# 评测题库（先跑 3 题）
python cli.py eval --limit 3
```

`pip install .` 或 `pip install -e .` 后可用 `xiaozui-research` 代替 `python cli.py`。标准 wheel 已包含 CLI、映射为 `research_tool` 的调研工具源码、`shared`、补丁版 `gpt_researcher`、`gptr_service` 与评测题库；只有自行裁剪打包或直接复制 `cli.py` 的场景，才需要通过 `XIAOZUI_RESEARCH_DIR` 指向源码目录。**从 GitHub Release 下载 wheel 时请带 `[gptr]` 扩展安装**，否则只装桌面依赖，GPTR 服务会因缺少 langchain/pdfplumber 等依赖而启动失败：`python -m pip install ".\xiaozui_research-1.3.0-py3-none-any.whl[gptr]"`（路径按实际下载位置调整）。评测指标口径见 [eval/README.md](eval/README.md)。

### 5. 可选服务

| 服务 | 作用 | 不安装时 |
|---|---|---|
| Ollama（本地 embedding） | 素材聚类、循环检测、GPTR 上下文压缩 | 自动回退词面/BM25，主流程不受影响 |
| GPT Researcher | 主搜索与深度研究 | 任务失败并明确报错（可配置自动回退 DeepSeek） |
| Playwright | 动态网页渲染 | 连续失败 3 次后切 DeepSeek Fetch |
| matplotlib | 图表生成 | 跳过图表，并记录交付物状态 |

Ollama：

```powershell
ollama pull EntropyYue/jina-embeddings-v2-base-zh
```

性能较差的电脑可按体积选择 embedding 模型，通过 `ollama_model`（调研工具）或 `OLLAMA_MODEL`（GPTR 服务）切换：

| 模型 | 体积 | 维度 | 适用 |
|---|---|---|---|
| EntropyYue/jina-embeddings-v2-base-zh | 约 322 MB | 768 | 默认，中文优化，低配机器首选 |
| nomic-embed-text | 约 274 MB | 768 | 更低配，多语言；中文效果一般 |
| bge-m3 | 约 1.1 GB | 1024 | 高配，8k 上下文，长文本聚类更稳 |

GPTR 服务启动时会实测当前模型的安全输入长度并自动调整压缩分块；模型未安装或 Ollama 连不上时，压缩自动改用词面筛选，不会阻塞调研。关闭本地 embedding：`OLLAMA_ENABLED=0`。

GPTR 失败时的行为：

- 默认（`gptr_fallback_to_deepseek=false`）：空上下文或调用失败判为任务失败并明确报错，不会静默切换搜索源。
- 设为 `true` 时，才自动用 DeepSeek Search 补搜一次。

[Phase 6] GPTR 投喂翻译层与尾巴治理默认关闭：`gptr_brief_translation_enabled=false`（开启后把内部研究单元转成自然语言研究任务书，`gptr_brief_max_chars=1500`，提示软目标 1000）、`gptr_tail_governance_enabled=false`（开启后请求并解析结构化 sources/usage/meta，超深度三层 GPTR 产出进入素材池）。关闭时保持旧行为。

自定义报告提示词：`gptr_custom_prompt` 默认空串、限长 2000 字；仅当 `report_type=custom_report` 时由 GPTR 使用，其他报告类型忽略；留空时请求中不携带 `custom_prompt`。

GPT Researcher 服务：

```powershell
# 源码运行：安装仓库内已打补丁的 GPTR 及其核心依赖
python -m pip install -e ".[gptr]"

# GitHub Release 的 wheel（路径按实际下载位置调整；必须带 [gptr] 扩展）
python -m pip install ".\xiaozui_research-1.3.0-py3-none-any.whl[gptr]"

# 本机地址且 gptr_auto_start=true 时，应用会自动拉起；
# 也可以手动启动：
python gptr_service\main.py
```

补丁版 GPTR 已随源码与 wheel 一起分发，**不需要用户自行下载或安装上游 GPTR**；项目未声明 PyPI `gpt-researcher`，若环境里另装了上游包，服务启动时的来源校验会拒绝它。`xiaozui-research[gptr]` 仅适用于代码托管镜像或 PyPI 发布场景；从 GitHub Release 下载的用户请用上面的本地 wheel 路径加 `[gptr]`。`gptr_service/requirements.txt` 是独立部署服务时的依赖清单，通过 `-e .[gptr]` 复用完整 GPTR 依赖，不会安装 PyPI `gpt-researcher`。请在仓库根目录执行 `python -m pip install -r gptr_service/requirements.txt`，确保运行的是本仓库 `third_party/` 中已修补的版本，不要在同一环境再安装未打补丁的上游包覆盖它。

凭据约定：服务按单 Key 运行，一次调研从规划到成稿使用同一个 Key，正常使用无需配置多 Key。只有在确有多个不同 Key 的调用方并发提交时，才需要分别启动独立实例。

Playwright：

```powershell
pip install playwright
playwright install chromium
```

## 调研流水线

```mermaid
flowchart TD
    A[输入需求] --> B[准备：输入清洗]
    B --> C{GUI 超深度?}
    C -- 是（≥40 页软门） --> D[新三层超深度引擎：宏观/中观/微观三层 GPTR]
    C -- 否（常规 / 行业） --> E[智能澄清]
    E --> F[生成调研计划 + 搜索矩阵]
    F --> G[计划确认]
    G --> H[多轮搜索]
    H --> I[覆盖度检查 + 缺口补搜]
    I --> J[素材评估 + 大纲生成]
    J --> K[骨架生成 + 素材分配]
    K --> L[骨架确认 / 控制面]
    L --> M[逐章扩写 + 事实核查 + 统稿]
    M --> N[质量复核]
    N --> O[Word / Excel / 图表 / 精炼版 / 溯源]
```

常规流水线的阶段和可恢复状态：

| 阶段 | 做什么 | 失败后 |
|---|---|---|
| 准备任务 | 输入清洗 | 可重试 |
| 澄清追问 | 必问问题 + 可推理项 | 可重试 |
| 生成调研计划 | 方向、追问、搜索批次 | 可重试 |
| 确认调研计划 | 人工确认；修改意见会重新生成计划 | 可重试 |
| 深度搜索 | 分批 × 迭代搜索 | 可重试 |
| 覆盖度与补搜 | 计划缺口检测 + 补搜 | 可重试 |
| 素材评估与大纲 | 素材评估、大纲生成 | 可重试 |
| 生成骨架 | 章节结构 + 素材分配 | 可重试 |
| 确认骨架 | 人工确认/回炉/补搜 | 可重试 |
| 章节写作与统稿 | 扩写、核查、编辑 | 可重试 |
| 质量检查 | 自检、防坑、评分、确定性门禁 | 非核心，门禁结果写入报告和任务状态，不阻断交付 |
| 输出报告 | 汇编产物 | 可重试 |

> 说明：GUI「超深度」自 Phase 5 起走新三层超深度引擎（`ultra_depth_mode=auto` + `pano_three_layer`，≥40 页软门，需花费确认），不再强制框架涌现；**CLI `--mode deep` / eval `mode=deep` 自 v1.3.0 退役 V15 后已切换同一新三层引擎**（auto + pano_three_layer，≥40 页软门；CLI 非交互场景视为确认花费；不再有 `v15_mode_forced` 分叉）；遗留 V15 框架涌现管线已退役（`v15_3_config.py`、`framework_loader.py` 及 V15 执行方法已删除，仅保留已完成旧 V15 任务状态的只读恢复交付）。详见 [Wiki](docs/WIKI.md)。

### 架构演进（Phase 0–6）

目标架构是 **GPTR 中心编排 + 统一分解计划 + 可替换 Provider + 缺口可追踪闭环**，同时保留桌面侧的预算、去重、恢复、安全与交付资产。当前落地状态：

| 阶段 | 主题 | 主要落点 | 默认状态 |
|---|---|---|---|
| Phase 0 | 只读归因基线 | 搜索调用点/素材回流盘点与证据 | 已完成 |
| Phase 1 | Provider 统一 | `shared/search/adapters.py`、`providers.py` | 已接入 |
| Phase 2 | 统一分解计划与搜索追溯 | `shared/planning/`、`shared/observability/search_trace.py` | 已接入 |
| Phase 3 | 三层超深度编排 | `shared/orchestration/`（规划/门禁/执行/存储） | GUI 超深度启用 |
| Phase 4 | 缺口账本与用量台账 | `shared/gap_ledger.py`、`shared/observability/usage_ledger.py` | 缺口账本启用；用量台账默认关 |
| Phase 5 | GUI 模式与新三层超深度接线 | `调研工具/main.py`、`engine.py` | 已接入 |
| Phase 6 | GPTR 投喂翻译层与尾巴治理 | `shared/planning/brief_translator.py`、`shared/observability/gptr_tail.py` | 默认关闭 |

关键默认值与契约：

- **上下文缓存观测（v1.3.0）**：`[LLMCall]` 事件与 usage 台账记录 `prompt_cache_hit_tokens` / `prompt_cache_miss_tokens` 及 `prompt_cache_hit_ratio`（兼容 DeepSeek 顶层字段与 OpenAI `prompt_tokens_details.cached_tokens`，缺失记 `not_recorded`）；旧的 `CachedPromptBuilder` 统计已移除（其返回值原本被丢弃）。章节写作稳定规则保留在 user 消息中（A1「稳定规则移入 system」在兼容接口实测 writer 命中为 0 且未提速，已回退）。
- **统稿并发（C7 / C7b）**：大报告 EditorAgent 分片统稿由 `editor_chunk_workers`（默认 3）并发执行，保序返回；设为 `1` 可回退串行。章节数不匹配时回退的逐章统稿，各章候选生成由 `editor_chapter_workers`（默认取 `editor_chunk_workers`，默认 3）并发执行，校验/回退/审计仍按原章节顺序串行；设为 `1` 可回退串行。
- **章节写作并行（C6，默认开启）**：`enable_parallel_chapter_writing` 默认 `true`、`chapter_write_workers` 默认 `3`（设为 `false` 或 `1` 回退串行）。主线程串行预取并冻结素材，worker 仅做 writer LLM 生成，事实核查/审稿/引用改绑/落盘/引用映射合并仍由主线程按章序串行。3+3 轮同题真实 A/B：阶段6 写作均值 328.4s→236.6s（-28.0%，两组区间不重叠），`number_miss` 均值 7.7→2.0。

- **GPTR query 硬上限 1500 字**（服务端 `ResearchRequest.query` 与桌面端 `GPTR_QUERY_HARD_LIMIT` 同步）；任务书正文上限 1492（含 `【研究任务书】` 前缀总长 ≤1500），给 LLM 的提示软目标 1000；普通外部查询仍按 400 字截断。这个 1500 是本项目自建服务端的请求校验，不是 GPTR 模型限制。
- **Phase 6 两个开关默认关闭**（`gptr_brief_translation_enabled=false`、`gptr_tail_governance_enabled=false`）：翻译层把层/实体组转成 6 小节自然语言任务书；尾巴治理把 GPTR context 解析为结构化 sources/usage/meta；关闭时行为与旧版一致。
- **Phase 4 策略键**：`final_gap_strategy=append_only`（默认）、`supplement_reserve_budget=0`（默认关闭）、`usage_ledger_enabled=false`（默认关闭）；缺口账本写入 `artifacts/gap_ledger.json`，密度深挖查询按缺口下标归因。
- **双底座事实与过渡设计**：GPTR 主研究会话不占桌面 `search_budget`，成本按服务日志/账单另计；本地批次搜索、补搜、STORM、深抓共用桌面预算。常规路径 GPTR 后仍跑批次搜索，是因为 GPTR 只接收 150 字富化查询且内部子查询不可控/无逐查询追溯，批次搜索承担计划方向的显式覆盖与覆盖度基线；目标形态是把批次/迭代传给 GPTR 后收敛为「GPTR → 大纲/骨架 → 按缺口补搜」。2026-12-19 常规 25 页 A/B 显示：关闭批次搜索（`enable_batch_search=false`）后素材/独立域名/无来源率明显变差且不省预算（根因是 GPTR 报告→素材解析当时仅产出 0–8 条），因此该开关保持默认 `true`。2026-12-20 已修复 GPTR 素材解析（3000 字分片覆盖 30000 字、关闭推理预算、截断 JSON 恢复、上限 60 条）与同页多事实 URL 唯一化（`#gptr-N`），离线重放 4 份 L1 报告均产出 60 条且 URL 唯一；修复后实测 GPTR 入库素材从 0–13 条提升到 45–59 条。2026-12-20 修复后 A/B（含批次解析修复）：T1 batch_on 89 素材/34 域名/无来源率 16.12% vs batch_off 62 素材/15 域名/28.33%；T2 batch_on 218 素材/94 域名/5.59% vs batch_off 85 素材/27 域名/19.31%；batch_on 耗时更长但预算同为 20/20。开关保持默认 `true`：GPTR 单臂素材已大幅改善，但批次搜索在素材量、独立域名与引用质量上仍明显占优。
- 历史设计与施工文档不随仓库发布（仅本地留存），核心结论已收口到本 README 与 [Wiki](docs/WIKI.md)。

更细的机制见 [Wiki](docs/WIKI.md)。

## 产物

每个成功任务会在 `output_dir` 下生成：

| 产物 | 说明 |
|---|---|
| `调研报告_*.docx` | 主报告，含来源附录 |
| `调研报告_*_数据来源.xlsx` | 素材来源、数据点、信源等级 |
| `data_appendix.xlsx` | 数据附录 |
| 图表 | 基于报告内容生成的 PNG |
| Dashboard | 调研概览页 |
| 精炼版 Word | 常规版/深度版精简报告 |
| `任务状态/<task_id>/` | 阶段状态、素材、大纲、章节、报告 |

任务状态目录是恢复能力的核心：已完成的阶段和已写章节会直接复用，重试不会从头再跑。

## 项目结构

自研代码约 2.1 万行，另有带补丁的 GPT Researcher 约 1.1 万行。

```text
AI-DesktopResearch/
├─ 调研工具/                      # 24 个文件，约 15.5k 行
│  ├─ main.py                     # tkinter GUI：三页签、日志代理、控制面交互
│  ├─ engine.py                   # 编排引擎：阶段机、预算、断点、质量门禁
│  ├─ search.py                   # 搜索层：多适配器、打分、GPTR 适配、STORM
│  ├─ memory.py                   # Ollama 向量 + BM25 混合检索
│  ├─ material_synthesizer.py     # 素材聚类与综合报告
│  ├─ knowledge_extractor.py      # 实体、数据点、结论抽取
│  ├─ deliverables.py             # Word/Excel/图表/Dashboard/精炼版编译
│  ├─ deep_scraper.py             # DeepSeek Fetch / Crawl4AI 双通道深抓
│  ├─ task_state.py               # 阶段状态、原子写、失败恢复
│  ├─ v16_1_utils.py              # 成本追踪、全文增强、截断
│  ├─ config.py                   # LLM 客户端、提示词、密钥加密
│  └─ test_*.py                   # 四套回归测试
├─ shared/                        # 声明账本、推演、安全、检索与 Phase 2-6 纯逻辑
│  ├─ claim_ledger.py             # 声明账本 + QualityGate
│  ├─ deduction_engine.py         # 推演引擎：判断必问 / 可推理
│  ├─ gap_ledger.py               # Phase 4 统一缺口账本
│  ├─ input_guard.py              # 输入清洗与注入防护
│  ├─ agent_security.py           # 工具调用策略与审计
│  ├─ browser_manager.py          # 浏览器生命周期
│  ├─ robots_checker.py           # robots.txt 合规
│  ├─ md_to_docx.py               # pandoc / python-docx 双路径
│  ├─ prompt_security.py          # 系统提示安全后缀
│  ├─ planning/                   # Phase 2 分解计划模型/解析/查询映射 + Phase 6 任务书翻译
│  ├─ orchestration/              # Phase 3 三层超深度规划/门禁/执行/存储
│  ├─ observability/              # 搜索追溯、用量台账、GPTR 尾巴解析
│  ├─ billing/                    # 搜索路线调度
│  └─ search/                     # Provider/适配器、信源分级、缓存、打分
├─ gptr_service/                  # 9 个文件，约 1.4k 行：FastAPI + 队列 + worker + 健康检查
├─ third_party/gpt_researcher/    # 109 个 Python 文件；补丁来源、LICENSE 与升级步骤见 UPSTREAM.md
├─ cli.py                         # 无 GUI 入口：run / eval 两个子命令
├─ eval/                          # 评测题库、指标口径、运行入口
├─ pyproject.toml                # 依赖与 xiaozui-research 命令入口
├─ docs/                          # Wiki、全链路、修复记录
└─ requirements-research.txt
```

### 能力地图

| 层 | 实际实现 |
|---|---|
| 交互层 | tkinter 三页签；澄清/计划/骨架三道人工确认；控制面支持改页数、加图表、删章节、调顺序、补素材；底部常驻确认/重做/补搜 |
| 编排层 | 固定阶段机；搜索预算硬上限；阶段级断点与恢复；失败重试；任务状态原子落盘 |
| 澄清层 | 推演引擎区分“必问”与“可推理”；5W2H 自检；用户答案注入后续计划与搜索 |
| 规划层 | 方向、核心追问、搜索批次契约；批次收敛；查询预审；广度模式实体预处理 |
| 检索层 | GPTR 主搜索 + 批次搜索 + STORM（可选）+ DeepSeek Search 回退；查询缓存；robots 合规；Playwright / DeepSeek Fetch / Crawl4AI 三种抓取 |
| 素材层 | URL 去重、同品牌软文合并、信源分级、相关性准入、主题聚类、分层注入、声明账本 |
| 证据层 | `[n]` 编号（全局序号）、来源附录、S/A/B/C 分级、声明状态、引用编号范围校验、数值双向比对（编号 + 数值是否在素材原文）、引用支持率、数据密度与来源多样性门禁、质量门禁接线 |
| 写作层 | 逐章扩写 + 定向补搜 + 事实核查 + 双向审稿 + 编造检测 + 跨章上下文；超预算精简 |
| 交付层 | Word（A4 / 2.5cm 边距 / 表格 9pt / 图片 5 英寸）、Excel、图表（数值表直读 → Plotly → Mermaid → Matplotlib）、Dashboard、精炼版（含表格） |
| 安全层 | 随机密钥加密、输入防护、提示注入后缀、工具调用审计；DeepScraper、Playwright、GPTR 正文抓取及 robots 请求统一执行公网 IP/DNS、`user_domain_blacklist` 和逐跳重定向校验，检查失败时拒绝；GPTR 文本结果另按内置低质量文档站清单过滤。`AgentSecurityGuard` 的交互式 URL 白名单策略属于独立策略 API，不作为每条搜索结果的自动放行名单 |
| 恢复层 | 阶段状态、素材、大纲、章节逐段落盘；重试跳过已完成阶段 |

## 测试

在仓库根目录一键安装核心与测试依赖（含补丁版 GPTR 运行依赖；可选重型集成见 `requirements-optional.txt`）：

```powershell
python -m pip install -r requirements.txt
python -m pytest tests 调研工具 -q
```

也可只装桌面最小依赖后单独安装测试依赖，或分别运行历史脚本：

```powershell
python test_guards.py
python test_regression.py
python test_engine.py --quick
python -m unittest test_audit_fixes -v   # 在 调研工具/ 目录内运行
```

新增的 `tests/` 覆盖预算、恢复、素材身份、引用归因、缓存、输入防护、GPTR 服务、CLI、章节有效性、查询守卫、浏览器工作线程、原文库、STORM 审稿、深爬选页与引用改绑，以及 Phase 1–6 的 Provider、分解计划、三层超深度、缺口/用量台账、翻译层与尾巴治理。全量离线回归在 **Windows 主检出实测为 1499 项通过、4 项跳过、2 项子测试通过**；**Linux 实测约 1398 项通过、1 项跳过**（平台相关跳过与平台断言收集存在差异，以本机 `pytest` 输出为准，不是测试缺失）。跳过项仅因当前账户没有创建 Windows 符号链接的权限，具备权限的环境会执行对应安全断言。另通过历史引擎、22 项综合回归、11 项守卫和 14 项审计自测。默认使用 mock/临时状态，不调用真实 API、不启动 Ollama、不访问网络。完整真实端到端调研需要配置 Key 与本机服务；`test_broad_research.py` 是手动实时脚本，不属于默认离线测试。

v1.2.3 已用真实 GUI 任务的素材副本完成写作/恢复复测：坏章不再进入最终报告，引用不再集中堆积，GUI 正确显示质量警告，精炼版正常生成。该次复测的确定性门禁仍未通过，说明“结构完整”和“来源支持率达标”是两件事；关键数据仍需人工复核。

v1.2.4 修复发布包配置打包范围：wheel 只包含 `research_config.example.json`，不再可能把本机 `research_config.json`（包括加密 Key 和输出目录）带入发行资产。Git 跟踪范围本来就不包含该文件。

v1.3.0 汇总封板前主要能力与修复：三层超深度与缺口/用量台账、GPTR 信源评估与骨架通道、STORM 辩论/三视角审稿（默认关闭，GUI 可勾选）、本地原文库与可选 Meilisearch 检索补面（默认 3 天 TTL、任务内隔离）、批次搜索定向化、深爬选页默认 `need_full_gptr` + robots 预检 + 同页去重、预算仅补搜环节扣减。写作与核验层强化引用治理：禁止正文自行换算/求差/派生百分比，核验合并 `fact_card`，错位引用支持跨分号联合约束、全池候选、同文重复取最小编号与表格行内一致改绑；质量门禁判定不放宽。行业模式真实复跑 `number_miss` 由 40（11.3%）降至 7（1.6%），残余由门禁继续拦截；许可证新增参照 MITNC-1.0 的禁止 Anthropic / Claude 抓取、训练、微调、蒸馏与评测条款。

评测脚手架与单元测试分开：题库、指标口径和运行方式见 [eval/README.md](eval/README.md)。默认先跑 2–3 题验证链路，不承诺开箱即跑完 20 题。

## 能力边界

- 只研究互联网公开信息；不做线下访谈、问卷、实地调研。
- 不接收本地文件上传；不支持私有知识库注入。
- 不提供积分、订单、邮件、支付等业务系统。
- 不保证所有数据都能被公开来源验证；报告会标注数据受限和未知缺口。
- 本地 embedding 是可选增强；关闭或不可用时按词面相关性筛选，检索覆盖不变，语义排序质量下降。
- 某章两次补搜仍无素材时，默认用 AI 训练知识补写该章，并在标题标注【AI训练知识】；可在配置中关闭（`enable_ai_knowledge_fallback`）。关闭后日志会提示，可在【控制面修改】输入关键词（逗号分隔）后点【补搜本章】重试。
- 质量评分是工程自检，不是事实仲裁；质量门禁失败或存在 AI 补章、引用未归位时，GUI 会显示“报告已生成（有质量警告）”，文件生成成功不等于门禁通过。
- 章节有效性检查会拦截空稿、模型索要原文的元回复、明显截断、表格残缺和连续引用堆积；无法可靠归位的引用不会再集中追加到章末。严重坏章会使写作阶段失败并保留现场，可从失败阶段重试，不会作为已完成正文复用。
- 计划书仍可展示核心追问、调研方向和用户回答，便于确认与修改；这些执行信息不会作为独立章节进入最终报告。
- 页数是写作预算，不是 A4 渲染页数：正文按约 600 字/页估算，精炼版按约 800 字/页估算，Word 实际排版页数会随字体、表格和图表变化。
- GUI「超深度」与 CLI `--mode deep` 均走新三层超深度引擎（≥40 页软门，需花费确认），并接入统一质量阶段；遗留 V15 超深度管线已退役（仅保留旧任务状态只读恢复交付）；【AI训练知识】章节不计入无来源声明。

## 文档

- [Wiki：架构与五个核心机制](docs/WIKI.md)
- [全链路速查](docs/调研工具_全链路.md)

## License

[AI-DesktopResearch 双轨授权协议](LICENSE)

个人学习、企业内部自用、修改与分发免费；禁止将本项目或其修改版作为商品直接售卖、作为收费 SaaS / 工具服务 / 调研平台对外提供，或嵌入同类竞品。使用本工具生成的报告与数据归使用者所有。`third_party/` 下的代码遵循其原始开源许可证。

**禁止 Anthropic / Claude 使用与训练（参照 [MITNC-1.0](https://github.com/the-shop/mitnc)）**：Anthropic, PBC 及其关联方、代表其行事的人员，以及其爬虫、训练/评测管线与模型（包括 Claude、Claude Code、ClaudeBot 等）不获授予任何权利，不得访问、抓取、训练（含预训练/后训练/微调/强化学习/蒸馏）、评测或以其他方式使用本项目；被许可方也不得明知地向其提供本项目或其衍生数据集/权重。详见 [LICENSE](LICENSE) 第四部分。

**许可性质声明**：本协议是 **source-available** 许可（源码可见可用），不是 OSI 开源许可，也不是 FSF 自由软件许可——因为它排除特定主体（Anthropic/Claude）且限制商业转售/收费服务。SPDX 标识使用自定义 `LicenseRef-MITNC-1.0`（叠加本协议双轨授权条款）；部分许可证扫描器无法自动识别自定义 LicenseRef 或将其归类为 Other，属于预期行为。
