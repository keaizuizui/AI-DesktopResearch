---
intent: >-
  Phase 0（只读归因与契约冻结）：在不修改任何生产代码、不发起网络请求、不读取密钥文件的前提下，
  复跑基线测试，基于真实任务产物（任务状态目录、pipeline/materials/claims/budget JSON、run.log、
  历史回放指标）量化搜索与补搜调用点、调用次数、墙钟、token、GPTR 会话成本口径、素材到引用的回流，
  以及 final_gap_check 的实际花费与素材去向；产出可复算的仓库外归因报告与后续 A/B 固定任务集、
  指标口径；最后通过人工评审门决定 D5 默认策略倾向以及是否授权进入 Phase 1。
success_criteria:
  - '基线测试以 python -m pytest tests 调研工具 -q --junitxml 复跑，pytest_summary.json 记录真实 passed/failed/skipped；若 failures+errors 大于 0，停止后续分析步骤并交人工，不改代码'
  - 'attribution.md 的每个关键数字都带落盘证据指针（文件路径 + 行号或 JSON 字段路径），无法从产物得到的数字显式列入 unavailable，不臆造'
  - '不修改 AI-DesktopResearch 下任何被 Git 跟踪的文件；仓库内唯一允许新增的是 docs/plans/ 下本 workflow；所有脚本、中间产物、报告写入 C:\deepsearch\experiment_runs\attribution_20261218\'
  - '归因脚本仅使用 Python 标准库，禁止 requests/httpx/aiohttp/socket/urllib.request；输出中密钥形态字符串脱敏；全过程不读取 research_config.json 与任何 .env 文件'
  - 'evaluation_contract.md 冻结固定任务 cli_20261216_212334_048ae1df78 的输入与三种引用口径（口径A 素材引用覆盖率、口径B 不含参考文献、口径B-ref 含参考文献），并写明同一形态重复 2-3 次、单次 E2E 不得作为结论'
  - 'Step 10 人工评审门审阅 attribution.md，并在 phase0_review_decision.md 记录用户对 D5 三选一的倾向与是否批准 Phase 1'
risk_level: low
auto_approve: true
branch: main
worktree: false
dirty_worktree: allow
---

# Phase 0 执行计划：只读归因与契约冻结（2026-12-18）

> **执行边界（HOTL Governance Contract 的 Phase 0 落地）**：本 Phase 全程只读分析，不修改 `C:\deepsearch\AI-DesktopResearch` 下任何被 Git 跟踪的文件，不 commit/push，不发起任何真实搜索或 LLM 请求。脚本与产物全部落在仓库外 `C:\deepsearch\experiment_runs\attribution_20261218\`。
> **为何固定在当前主检出（`branch: main` + `worktree: false`）**：Phase 0 不改生产代码，且基线测试需要与历史一致的本机 Python 环境与未跟踪配置；在独立 worktree 复跑反而可能因缺少 gitignore 的本机文件产生非解释性差异。`dirty_worktree: allow` 仅覆盖既有的未跟踪文档（`docs/designs/`）与被忽略的 `AGENTS.md`，执行者不得借故修改其他文件。
> **Shell 约定**：Windows PowerShell 5，命令用 `;` 分隔，不使用 `&&`/`||`；中文路径与中文输出统一用 UTF-8（写文件用 Write 工具或 `Out-File -Encoding utf8`，读取带 BOM 文件用 `utf-8-sig`）。

## Steps

- [x] **Step 1: 建立实验目录并冻结环境基线**
action: 用 PowerShell 执行 `New-Item -ItemType Directory -Force -Path 'C:\deepsearch\experiment_runs\attribution_20261218\evidence','C:\deepsearch\experiment_runs\attribution_20261218\scripts'`；随后在仓库根 `C:\deepsearch\AI-DesktopResearch` 采集只读环境信息并写入 `C:\deepsearch\experiment_runs\attribution_20261218\env_baseline.txt`，逐行包含 `captured_at=`（`Get-Date -Format o`）、`HEAD=`（`git rev-parse HEAD`）、`BRANCH=`（`git rev-parse --abbrev-ref HEAD`）、`PYTHON=`（`python --version 2>&1`）、`PYTEST=`（`python -m pytest --version 2>&1`）、`PS=`（`$PSVersionTable.PSVersion.ToString()`），用 `Out-File -Encoding utf8` 写盘；再把 `git status --short` 输出存入 `evidence\git_status_before.txt`，把 `git --no-pager log -1 --format='%H %cI %s'` 存入 `evidence\head_commit.txt`；禁止读取 `调研工具\research_config.json` 与任何 `.env` 文件。
loop: false
verify:
  - type: artifact
    path: C:\deepsearch\experiment_runs\attribution_20261218\env_baseline.txt
    assert:
      kind: exists
  - type: shell
    command: >-
      python -c "from pathlib import Path; t=Path(r'C:\deepsearch\experiment_runs\attribution_20261218\env_baseline.txt').read_text(encoding='utf-8-sig'); assert '14675748dc0c53430c2f879a790e3e4c7b1b69e9' in t; assert 'pytest 9.0.3' in t; assert 'BRANCH=main' in t; print('env baseline ok')"

- [x] **Step 2: 全量复跑基线测试并产出 JUnit XML**
action: 在仓库根运行 `python -m pytest tests 调研工具 -q --junitxml=C:\deepsearch\experiment_runs\attribution_20261218\pytest_baseline.xml`；不添加 `--collect-only`，不修改任何测试、源码或 pytest 配置；该命令预计 1-3 分钟，若被执行工具转入后台则记录 command_id 并等待完成通知，不得重复启动第二次 pytest；控制台摘要以执行工具输出为准，结构化结论以 JUnit XML 为准；若 pytest 进程非零退出，仍保留 XML 与控制台输出并进入 Step 3 汇总，由 Step 3 的停止条件决定是否继续。
loop: false
verify:
  - type: artifact
    path: C:\deepsearch\experiment_runs\attribution_20261218\pytest_baseline.xml
    assert:
      kind: exists
  - type: shell
    command: >-
      python -c "import xml.etree.ElementTree as ET; root=ET.parse(r'C:\deepsearch\experiment_runs\attribution_20261218\pytest_baseline.xml').getroot(); s=root if root.tag=='testsuite' else root.find('testsuite'); n=int(s.get('tests')); assert n>=600, n; print('junit tests=%s failures=%s errors=%s skipped=%s' % (s.get('tests'), s.get('failures'), s.get('errors'), s.get('skipped')))"

- [x] **Step 3: 生成 pytest_summary.json 并执行红基线停止条件**
action: 用 Write 工具创建 `C:\deepsearch\experiment_runs\attribution_20261218\scripts\summarize_pytest.py`（UTF-8，仅用标准库 xml.etree.ElementTree/json/pathlib/datetime），解析 Step 2 的 `pytest_baseline.xml`：汇总 `totals`（tests/failures/errors/skipped 四个整数）；按每个 testcase 的 classname 前缀分组，`tests.` 归入 `by_scope.tests`，`调研工具.` 或 `research_tool.` 归入 `by_scope.research_tool`，classname 缺失时用 testcase 的 file 属性前缀兜底，两组各输出 tests/failures/errors/skipped；失败与错误用例输出到 `failed_cases` 数组（每项含 name/classname/message，message 取 failure/error 子节点文本前 500 字符）；结果写入 `C:\deepsearch\experiment_runs\attribution_20261218\pytest_summary.json`，顶层键固定为 `generated_at/source_xml/totals/by_scope/failed_cases`，并在 stdout 打印 totals 与 research_tool 分组计数；然后运行 `python C:\deepsearch\experiment_runs\attribution_20261218\scripts\summarize_pytest.py`。若 `totals.failures + totals.errors > 0`，执行者不得运行 Step 4 至 Step 9，直接跳到 Step 10 人工门，在汇报中列出 failed_cases 与 `pytest_baseline.xml` 路径并等待用户指示；禁止修改源码或测试来使基线变绿。
loop: false
verify:
  - type: artifact
    path: C:\deepsearch\experiment_runs\attribution_20261218\pytest_summary.json
    assert:
      kind: exists
  - type: shell
    command: >-
      python -c "import json; d=json.load(open(r'C:\deepsearch\experiment_runs\attribution_20261218\pytest_summary.json', encoding='utf-8')); t=d['totals']; assert t['tests']>=600, t; assert d['by_scope']['research_tool']['tests']>=50, d['by_scope']; print('summary ok', t, 'research_tool=', d['by_scope']['research_tool']['tests'])"

- [x] **Step 4: 盘点真实任务产物与历史回放目录，生成 artifact_inventory**
action: 用 Write 创建 `C:\deepsearch\experiment_runs\attribution_20261218\scripts\discover_artifacts.py`（仅标准库 os/json/pathlib/datetime），扫描根固定为 `C:\deepsearch\baseline_runs`、`C:\deepsearch\experiment_runs`、`C:\deepsearch\AI-DesktopResearch\output`、以及 `os.path.expanduser('~/Desktop/docs')`（不存在的根记录为 missing，不报错）；跳过 `.git`、`third_party`、`node_modules`、`__pycache__` 目录；固定任务 ID 为 `cli_20261216_212334_048ae1df78`，中文状态目录名为 `任务状态`。脚本必须：①查找任意深度下名为该 ID 的目录与所有 `任务状态` 目录中的 `task.json`；②枚举含 `run_metadata.json` 或 `run.log` 或 `metrics.json` 的 run 目录，记录路径、最后修改时间、白名单文件（后缀 `.json/.jsonl/.log/.md` 以及固定文件名 task.json/pipeline.json/materials.json/claims.json/budget.json/chapter_manifest.json/outline.json）的相对路径与字节大小，对 `.docx/.png/.xlsx/.pdf` 只记录存在与大小不读取内容；③对每个任务状态目录标记 `task.json`、`artifacts/pipeline.json`、`artifacts/materials.json`、`artifacts/claims.json`、`artifacts/budget.json`、`artifacts/chapter_manifest.json`、`artifacts/outline.json`、`chapters/`、`report.md` 的存在性；④从每个 `run_metadata.json` 仅提取 `started_at/commit/task/pages/mode/model/variable/task_id` 字段与 `env` 中 `OLLAMA_ENABLED`、`GPTR_DISABLE_EMBEDDING` 两个键的值，其他 env 键只保留键名；⑤绝对禁止打开或读取名为 `research_config.json`、`.env`、扩展名为 `.key` 的文件，禁止任何网络库导入；输出 `C:\deepsearch\experiment_runs\attribution_20261218\artifact_inventory.json`（机器可读，含 scanned_roots/missing_roots/task_state_dirs/run_dirs）与 `artifact_inventory.md`（中文清单表格）。已由人工预先核实的两个任务状态目录必须被脚本识别：`C:\deepsearch\baseline_runs\nogptr_20261216\任务状态\cli_20261216_212334_048ae1df78`（含 artifacts 与 chapters\01.md 至 09.md）与 `C:\deepsearch\experiment_runs\quality_fixes_e2e_20261217\任务状态\cli_20261216_212334_048ae1df78`；创建后运行该脚本。
loop: false
verify:
  - type: artifact
    path: C:\deepsearch\experiment_runs\attribution_20261218\artifact_inventory.json
    assert:
      kind: exists
  - type: shell
    command: >-
      python -c "import json, pathlib; d=json.load(open(r'C:\deepsearch\experiment_runs\attribution_20261218\artifact_inventory.json', encoding='utf-8')); s=json.dumps(d, ensure_ascii=False); assert 'cli_20261216_212334_048ae1df78' in s; p=pathlib.Path(r'C:\deepsearch\baseline_runs\nogptr_20261216\任务状态\cli_20261216_212334_048ae1df78\artifacts\materials.json'); assert p.exists() and p.stat().st_size>100000; m=pathlib.Path(r'C:\deepsearch\experiment_runs\attribution_20261218\artifact_inventory.md'); assert m.exists() and 'cli_20261216_212334_048ae1df78' in m.read_text(encoding='utf-8'); print('inventory ok')"

- [x] **Step 5: 固化搜索与补搜调用点地图 call_sites.md**
action: 只用 Grep/Read 做只读代码核查，用 Write 产出 `C:\deepsearch\experiment_runs\attribution_20261218\call_sites.md`，每个条目必须包含“文件相对路径#符号名、行号区间、触发条件（读符号前后约 20 行确认）、是否扣减 ResearchState.search_budget（是/否/不经过桌面预算）、搜索产物去向（回写章节/仅入素材池/仅日志）”；必须覆盖：①`调研工具\engine.py` 的 `depth_search`、`_run_v15_full_pipeline`、计划覆盖粗判与 `auto_supplement_for_gaps` 对应方法（以 Grep 真实符号名为准）、章节 EXPAND 定向补搜（日志 `[写作]` 与“定向补搜重写”对应代码）、TTD-DR 去噪补搜（`[TTD-DR去噪]`）、`final_gap_check`（已核实位于约 L4724-L4787，真实日志标记为 `[最终缺口检查]` 与 `[缺口补搜] 第x/y轮`）、素材入池方法 `_append_materials`、实体预取 `_prefetch_entity_list` 与 `entity_list_hint` 注入 `generate_plan` 的位置；②`调研工具\search.py` 的 `DeepSeekAdapter`、`GPTRResearcherAdapter` 与 `_gptr_request_config` 请求体、`SearchManager` 的 route 配置与 GPTR adapter 实例化、`multi_search`、`execute_search_batches`、`deep_research`；③`gptr_service\api\routes.py` 的 `ResearchRequest` 字段与提交入口、`gptr_service\core\worker.py` 的 `asyncio.Lock` 串行锁、`RETRIEVER` 与 `DEEPSEEK_API_KEY` 任务级环境映射、`MAX_SEARCH_RESULTS_PER_QUERY`；④`third_party\gpt_researcher\gpt_researcher\retrievers\deepseek\deepseek.py`（端点 `https://api.deepseek.com/v1/tools/search`、密钥仅取 `DEEPSEEK_API_KEY`、query 128 字符截断、count 1-50）与 `...\retrievers\bocha\bocha.py`（端点与密钥环境变量名），只记录代码事实，不打印任何真实密钥；⑤文档末尾给出“日志事件标记 → 代码位置”对照表，至少包含已在 `C:\deepsearch\baseline_runs\nogptr_20261216\run.log` 核实的 `[搜索矩阵]`、`[搜索批次]`、`[批次搜索]`、`[自动补搜]`、`[写作]`+“定向补搜重写”、`[TTD-DR去噪]`，以及 `[最终缺口检查]`、`[缺口补搜]` 和从 `search.py`/`gptr_service` 源码 Grep 到的 GPTR 提交/完成/失败真实日志字符串；若某标记在代码中不存在，在表中写“代码未找到”并给出实际近似标记，不得照搬猜测。
loop: false
verify:
  - type: artifact
    path: C:\deepsearch\experiment_runs\attribution_20261218\call_sites.md
    assert:
      kind: exists
  - type: shell
    command: >-
      python -c "from pathlib import Path; t=Path(r'C:\deepsearch\experiment_runs\attribution_20261218\call_sites.md').read_text(encoding='utf-8'); markers=['execute_search_batches','final_gap_check','GPTRResearcherAdapter','ResearchRequest','asyncio.Lock','DEEPSEEK_API_KEY','定向补搜重写','缺口补搜']; missing=[m for m in markers if m not in t]; assert not missing, missing; print('call sites ok, chars=', len(t))"

- [x] **Step 6: 核对真实产物 schema 并写 schema_notes.md**
action: 用 Read 工具或 `python -c` 只打印键结构的方式检查 Step 4 确认存在的代表文件（大文件禁止整文件打印），并用 Write 产出 `C:\deepsearch\experiment_runs\attribution_20261218\schema_notes.md`，必须含六个固定二级标题 `## task.json`、`## pipeline.json`、`## materials.json`、`## claims.json`、`## budget.json`、`## run.log`，另有 `## gptr_service.log` 与 `## 其他回放指标文件`；每个标题下记录实际顶层类型与键路径、列表元素的字段名（例如 materials 单条素材的 id/url/title/source/phase/batch/iteration 实际名称，pipeline 事件的时间戳与阶段字段，claims 的引用关联字段，budget 的已用/剩余字段）、run.log 的行正则 `^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}) (\w+) ([\w.]+) (.*)$` 与事件标记集合；检查对象固定为 `C:\deepsearch\baseline_runs\nogptr_20261216\任务状态\cli_20261216_212334_048ae1df78\` 下的 task.json 与 artifacts 内五个 JSON、`C:\deepsearch\baseline_runs\nogptr_20261216\run.log`，以及至少一个 GPTR 启用 run（优先 `C:\deepsearch\baseline_runs\gptr_noembed_20261216\run.log`，若不存在则用 `C:\deepsearch\experiment_runs\quality_fixes_e2e_20261217\run.log`，实际选择要在“其他回放指标文件”小节写明）和 `C:\deepsearch\AI-DesktopResearch\gptr_service\gptr_service.log`（若存在；读取后所有写出内容必须先做密钥脱敏：`sk-[A-Za-z0-9_-]{8,}` 替换为 `sk-***REDACTED***`，`Bearer\s+[A-Za-z0-9._-]+` 替换为 `Bearer ***REDACTED***`，键名含 key/token/authorization 的字符串值替换为 `***REDACTED***`）；任一文件族在所有盘点目录均不存在时，保留对应标题并写 `NOT_FOUND` 与已搜索的根目录列表，禁止臆造字段。
loop: false
verify:
  - type: artifact
    path: C:\deepsearch\experiment_runs\attribution_20261218\schema_notes.md
    assert:
      kind: exists
  - type: shell
    command: >-
      python -c "from pathlib import Path; t=Path(r'C:\deepsearch\experiment_runs\attribution_20261218\schema_notes.md').read_text(encoding='utf-8'); hs=['## task.json','## pipeline.json','## materials.json','## claims.json','## budget.json','## run.log']; missing=[h for h in hs if h not in t]; assert not missing, missing; assert 'REDACTED' in t or 'gptr_service.log' not in t; print('schema notes ok')"

- [x] **Step 7: 编写只读归因脚本 attribution.py**
action: 用 Write 创建 `C:\deepsearch\experiment_runs\attribution_20261218\scripts\attribution.py`（UTF-8），仅允许标准库 json/re/os/sys/argparse/datetime/collections/pathlib/urllib.parse（禁止 import requests/httpx/aiohttp/socket/urllib.request）；命令行参数固定为 `--inventory`（默认 `C:\deepsearch\experiment_runs\attribution_20261218\artifact_inventory.json`）与 `--out-dir`（默认 `C:\deepsearch\experiment_runs\attribution_20261218`）；脚本读取 inventory 中任务状态目录的 JSON 与各 run 目录的 run.log，按 Step 6 记录的真实 schema 与 Step 5 的标记对照完成七类统计，且每条统计值都要能在输出的 evidence 字段中给出文件路径加行号或 JSON 字段路径：①`search_calls_by_phase` 把搜索事件归入 `gptr_main/local_batch/plan_gap_supplement/chapter_expand/denoise/final_gap/unknown`，local_batch 再按宏观/中观/微观与迭代 n/m 计数，每类附 query 列表（每条截断 200 字符）；②`timing` 从 run_metadata.json 的 stages 与日志时间戳计算 search、gap_check、writing 阶段墙钟（秒，浮点），缺失写 null 并登记 unavailable；③`tokens_and_cost` 汇总 budget.json、各 run 的 metrics.json 与 llm_call_analysis.json（若存在）中的 token/调用/成本字段，GPTR 内部子查询与独立费用无落盘来源时输出 `"gptr_cost": "not_recorded_in_artifacts"`，禁止用单价臆算；④`materials` 输出 materials.json 总条数、按真实 phase/batch/iteration/source 字段分组（字段不存在归入 unknown 并计数）、URL 规范化（小写 host、去 fragment、去 utm_ 开头参数）后的第一批与第二批条数、跨批重复 URL 数、补搜素材与初始批次的重复数；⑤`citations` 优先用 claims.json 与 chapters 引用关联复算每条素材被引次数，若关联字段不可用则用 report.md 与 chapters/*.md 中的规范化 URL 对 materials.url 匹配，并在 method 字段写明实际方法；输出被引素材数、引用出现总次数与 Top20 素材；同时计算口径 A `cited_materials/total_materials`、口径 B 正文中参考文献章节标题（`## 参考文献`/`## 参考资料`）之前的引用标记数或 claim 支持率（按 Step 6 实际字段选择并写明公式）、口径 B-ref 含参考文献章节的同口径数值；若已有 `integrity_audit.json`/`ab_comparison.json` 历史数值，仅作为 `historical_external_metrics` 原样摘录并附来源路径，不得与本次复算值合并；⑥`final_gap` 统计 `[最终缺口检查]`、`[缺口补搜]` 事件数、自动补搜轮次与 query、新增素材条数，并依据 pipeline.json 事件顺序、chapters 文件 mtime 与章节内是否出现新素材 URL 判断 final-gap 后是否发生章节重写，证据不足时输出 `"chapter_rewrite_after_final_gap": "undetermined"` 并列出缺失证据；⑦`gptr_sessions` 从 run.log、gptr_service.log 与 run_metadata 统计 GPTR 提交/成功/失败数与任务 id，`gptr_network_attempts=0` 或出现“[无GPTR对照组] 跳过 GPTR”的 run 必须计为 0；所有写出字符串先经过脱敏函数（`sk-[A-Za-z0-9_-]{8,}`、`Bearer\s+[A-Za-z0-9._-]+`、以及递归处理 dict 中键名含 key/token/authorization 的字符串值）；产出 `attribution.json`（顶层键固定为 generated_at/baseline_commit/evidence/search_calls_by_phase/timing/tokens_and_cost/materials/citations/final_gap/gptr_sessions/unavailable）与中文 `attribution.md`（固定二级标题 `## 1. 数据来源与证据边界` 至 `## 9. 不可得字段与后续埋点建议`，顺序为 1 数据来源与证据边界、2 基线测试、3 搜索调用地图与分阶段次数、4 墙钟 token 与 GPTR 成本口径、5 素材回流去重与引用、6 final_gap_check 花费与素材去向、7 两种引用支持率口径、8 对 Phase 1-5 的输入、9 不可得字段与后续埋点建议）；stdout 最后打印 `ATTRIBUTION_WRITTEN <json绝对路径> <md绝对路径>`。
loop: false
verify:
  - type: shell
    command: >-
      python -m py_compile C:\deepsearch\experiment_runs\attribution_20261218\scripts\attribution.py
  - type: shell
    command: >-
      python -c "from pathlib import Path; s=Path(r'C:\deepsearch\experiment_runs\attribution_20261218\scripts\attribution.py').read_text(encoding='utf-8'); banned=['import requests','import httpx','import aiohttp','import socket','urllib.request']; hit=[b for b in banned if b in s]; assert not hit, hit; print('offline-only imports ok')"

- [x] **Step 8: 运行归因脚本并完成三项独立交叉复核**
action: 先运行 `python C:\deepsearch\experiment_runs\attribution_20261218\scripts\attribution.py` 并确认 stdout 出现 `ATTRIBUTION_WRITTEN`；然后执行者独立于该脚本做三项复核并用 Write 写 `C:\deepsearch\experiment_runs\attribution_20261218\cross_checks.md`：复核 A 用 Grep 工具统计 `C:\deepsearch\baseline_runs\nogptr_20261216\run.log` 中 `迭代[0-9]/[0-9]` 的命中行数，与 attribution.json 中该 run 的 local_batch 迭代事件总数比较；复核 B 运行 `python -c "import json; d=json.load(open(r'C:\deepsearch\baseline_runs\nogptr_20261216\任务状态\cli_20261216_212334_048ae1df78\artifacts\materials.json', encoding='utf-8')); print(len(d) if isinstance(d, list) else len(d.get('materials', d)))"` 得到素材容器长度，与 attribution.json 对应任务 materials.total 比较；复核 C 用 Grep 统计同一 run.log 中 `自动补搜` 与 `定向补搜重写` 各自命中数，与 attribution.json 的 plan_gap_supplement、chapter_expand 分类计数比较；cross_checks.md 必须逐行给出 `CHECK_A=MATCH` 或 `CHECK_A=MISMATCH`（B、C 同格式）、双方数值、使用的命令或 Grep pattern、证据行号；若出现 MISMATCH，只允许修改 `scripts\attribution.py`（不得改任何仓库内文件）修正解析规则后重跑，并在 cross_checks.md 追加 `## 重跑 n` 小节记录差异原因，最多迭代 3 轮。
loop: until cross_checks.md 中 CHECK_A、CHECK_B、CHECK_C 均为 MATCH
max_iterations: 3
verify:
  - type: artifact
    path: C:\deepsearch\experiment_runs\attribution_20261218\attribution.json
    assert:
      kind: exists
  - type: artifact
    path: C:\deepsearch\experiment_runs\attribution_20261218\attribution.md
    assert:
      kind: exists
  - type: shell
    command: >-
      python -c "from pathlib import Path; t=Path(r'C:\deepsearch\experiment_runs\attribution_20261218\cross_checks.md').read_text(encoding='utf-8'); assert all(('CHECK_'+x+'=MATCH') in t for x in 'ABC'); assert '=MISMATCH' not in t; print('cross checks ok')"

- [x] **Step 9: 冻结固定评测任务集与指标口径**
action: 用 Write 生成 `C:\deepsearch\experiment_runs\attribution_20261218\fixed_task.json`，从 `C:\deepsearch\baseline_runs\nogptr_20261216\run_metadata.json` 提取并固定字段 `task_id`（值为 `cli_20261216_212334_048ae1df78`）、`query`（其 task 字段：分析 2025 年中国无糖茶饮料市场规模、增速与主要品牌竞争格局）、`clarification_answers`（其 answers 字段原文）、`nominal_pages`（25）、`mode_at_capture`（regular）、`model_at_capture`（deepseek-flash）、`source_run_metadata`（该 run_metadata.json 的绝对路径）、`source_task_json`（`C:\deepsearch\baseline_runs\nogptr_20261216\任务状态\cli_20261216_212334_048ae1df78\task.json`）、`frozen_at`（当天日期）；并读取 source_task_json 核对 query，不一致时两个值都保留并加 `"query_conflict": true`；随后只读 `C:\deepsearch\AI-DesktopResearch\eval\questions.json` 与 `C:\deepsearch\AI-DesktopResearch\eval\README.md`，用 Write 生成 `C:\deepsearch\experiment_runs\attribution_20261218\evaluation_contract.md`，内容固定为：①主回放任务身份与完整产物目录路径；②题库现状（questions.json 中题目的 id/主题清单与复用建议，不修改 eval 目录）；③指标定义，必须包含三个逐字标记小节 `口径A：素材引用覆盖率`（被至少一个章节以规范化 URL 引用的素材数 / 素材总数）、`口径B：正文引用支持率（不含参考文献）`（排除参考文献章节后的可核验引用/主张比值，公式按 Step 7 实际字段写明）、`口径B-ref：正文引用支持率（含参考文献）`（含参考文献章节的同口径值），以及辅助指标（分阶段搜索次数、GPTR 会话数、墙钟秒、桌面 token、URL 去重率、层级/实体覆盖率、失败率）；④测量纪律：同一编排形态重复 2-3 次并报告区间，固定素材离线回放优先，单次真实端到端运行不得作为质量或稳定性结论，并记录已知波动背景（同一修复主体两次完整运行支持率约 0.46 与 0.35，旧口径含参考文献）；⑤Phase 3 前需补的埋点清单（GPTR 会话 id、子 query、provider、起止时间、子研究层级/批次标签、token 与费用字段）；本步骤不修改仓库内任何文件。
loop: false
verify:
  - type: artifact
    path: C:\deepsearch\experiment_runs\attribution_20261218\fixed_task.json
    assert:
      kind: exists
  - type: artifact
    path: C:\deepsearch\experiment_runs\attribution_20261218\evaluation_contract.md
    assert:
      kind: exists
  - type: shell
    command: >-
      python -c "import json; from pathlib import Path; d=json.load(open(r'C:\deepsearch\experiment_runs\attribution_20261218\fixed_task.json', encoding='utf-8')); assert d['task_id']=='cli_20261216_212334_048ae1df78'; assert '无糖茶' in d['query']; t=Path(r'C:\deepsearch\experiment_runs\attribution_20261218\evaluation_contract.md').read_text(encoding='utf-8'); ms=['口径A：素材引用覆盖率','口径B：正文引用支持率（不含参考文献）','口径B-ref：正文引用支持率（含参考文献）','重复 2-3 次']; missing=[m for m in ms if m not in t]; assert not missing, missing; print('evaluation contract ok')"

- [ ] **Step 10: 人工评审门——归因报告、D5 策略与 Phase 1 授权**
action: 执行者用中文向用户汇报以下内容并等待明确答复，不得自行开始 Phase 1 编码或修改任何仓库内被跟踪文件：①Step 1-3 的环境与基线测试结果（含真实 passed/failed/skipped，若红基线则先报告 failed_cases 并等待修复指示）；②`attribution.md` 第 3-7 节关键数字（分阶段搜索次数、GPTR 会话、墙钟/token 口径、素材回流与两种引用口径、final_gap 花费与去向）；③三项交叉复核结论；④`attribution.md` 第 9 节 unavailable 中最重要的至多 3 项数据缺口；⑤全部产物的绝对路径清单；然后请用户对三件事给出决定：D5/final_gap 默认策略在 `advise-only`（只输出缺口与建议 query，不自动搜索）、`append-only`（维持自动搜索入池但标记为“未入正文补证包”）、`staged-rewrite`（预算/轮次受限的定点章节回写）中选择倾向（也可给出不同意见，Phase 4 前允许再细化）；是否批准进入 Phase 1（搜索 Provider 统一层，行为保持，将另写 Phase 1 workflow 并在隔离 worktree 与 `hotl/phase-1-provider-unification` 分支施工）；是否需要补充其他历史任务 output_dir 或任务 id 纳入归因（不提供则以 Step 9 冻结任务集为准）。
loop: false
verify:
  - type: artifact
    path: C:\deepsearch\experiment_runs\attribution_20261218\attribution.md
    assert:
      kind: exists
  - type: human-review
    instructions: 等待用户对基线结果、归因报告、D5 倾向与 Phase 1 授权给出明确中文决定；未得到答复前流程停在本步骤。
gate: human

- [x] **Step 11: 固化 Phase 0 评审决定**
action: 收到用户答复后，用 Write 创建 `C:\deepsearch\experiment_runs\attribution_20261218\phase0_review_decision.md`（UTF-8），逐字记录评审日期、基线测试结论、用户对 D5 选择的原文（必须包含 `advise-only`/`append-only`/`staged-rewrite` 中至少一个英文选项标记或用户的明确替代方案）、用户对“是否批准 Phase 1”的原文答复、补充任务（若有）、以及用户其他约束；若用户批准 Phase 1，下一步是使用 writing-plans 技能基于 `docs/designs/2026-12-18-search-architecture-design.md` 第 7 节 Phase 1 与本文件的归因结论编写 Phase 1 workflow，而不是直接改代码；若未批准，流程结束并保留全部产物。
loop: false
verify:
  - type: artifact
    path: C:\deepsearch\experiment_runs\attribution_20261218\phase0_review_decision.md
    assert:
      kind: exists
  - type: shell
    command: >-
      python -c "from pathlib import Path; t=Path(r'C:\deepsearch\experiment_runs\attribution_20261218\phase0_review_decision.md').read_text(encoding='utf-8'); assert 'D5' in t and 'Phase 1' in t; assert ('advise-only' in t or 'append-only' in t or 'staged-rewrite' in t or '替代方案' in t); print('decision recorded')"
