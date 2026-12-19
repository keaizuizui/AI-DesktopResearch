---
intent: 在不改变默认 DeepSeek 搜索行为的前提下，把桌面搜索与 GPTR 服务的 Provider 选择统一到 shared 注册表/协议；正式接通 Bocha 可选通道（桌面适配器 + 任务级密钥映射 + 配置加密），为 Tavily 预留注册表名称与能力位（本期不实现适配器、不发真实网络）；补齐离线契约测试与 worker 密钥映射测试。
success_criteria:
  - 默认配置（search_provider=deepseek）下桌面装配的仍是 DeepSeekAdapter、GPTR 请求 search_provider=deepseek 且密钥解析/环境变量映射与基线完全一致，既有 679 passed/4 skipped 全部保持绿色（新增测试后只增不减）。
  - search_provider=bocha 时桌面装配 shared BochaAdapter（经查询守卫与统一结果映射），GPTR 任务 config 携带 search_provider=bocha 与 bocha 密钥，worker 把任务密钥写入 BOCHA_API_KEY 而非 DEEPSEEK_API_KEY，且环境在任务结束后完整恢复。
  - tavily 在注册表中为 reserved：直接创建抛出明确的 ReservedProviderError；桌面配置误填 tavily/未知值时记录 warning 并回退 deepseek，不导致 SearchManager 构造失败。
  - 所有新增测试离线运行（mock requests / FakeResearcher / tmp_path），不访问网络、不读取或打印真实 research_config.json 与 .env。
  - 改动文件限定在第 3 节白名单内；不 commit、不 push、不 merge，最终由用户在人工评审门决定提交授权。
risk_level: medium
auto_approve: false
branch: hotl/phase-1-provider-unification
---

# Phase 1：搜索 Provider 统一层（行为保持）可执行 Workflow

> 编制日期：2026-12-18
> 上游依据：已批准设计文档 `docs/designs/2026-12-18-search-architecture-design.md` 第 5.5 节（Provider 抽象与凭据）、第 7 节 Phase 1、第 8 节治理契约；Phase 0 产物 `C:\deepsearch\experiment_runs\attribution_20261218\`（`phase0_review_decision.md` 用户已批准「先写 Phase 1 workflow」、D5=advise-only、不补充历史任务）。
> 语义身份（slug）：`phase-1-provider-unification`；执行分支：`hotl/phase-1-provider-unification`。

## 0. 执行约定（执行前必读）

1. **执行模式**：本机无 hotl-rt/jq/bash（`C:\WINDOWS\system32\bash.exe` 为损坏 WSL 占位），本计划按 **inline 模式 + Windows PowerShell 5.1** 执行：逐步执行、逐步勾选本文件复选框、不依赖 `.hotl/state`。若将来在具备 HOTL 运行时的机器上用 loop-execution 执行，其默认隔离 worktree/分支机制替代 Step 1 的手动 worktree 创建，`$WT` 替换为 HOTL 执行根。
2. **固定变量**：
   - 主仓库（authoring checkout，main 分支，HEAD=`14675748dc0c53430c2f879a790e3e4c7b1b69e9`）：`C:\deepsearch\AI-DesktopResearch`
   - 隔离 worktree（沿用本机既有 `C:\deepsearch\worktrees\<slug>` 约定）：`C:\deepsearch\worktrees\provider-unification`
   - 分支：`hotl/phase-1-provider-unification`（基于 `14675748dc0c53430c2f879a790e3e4c7b1b69e9` 创建）
   - 证据目录（仓库外）：`C:\deepsearch\experiment_runs\phase1_provider_20261218\`
3. **命令环境**：每个跑 Python/pytest 的 Shell 调用先设 `$env:PYTHONIOENCODING='utf-8'`；PowerShell 5.1 禁止 `&&`/`||`，顺序执行用 `;`，条件用上一条退出码 `$LASTEXITCODE`；禁止 bash 语法。所有 pytest 命令的工作目录为 `$WT`（用 Shell 工具 `cwd` 参数或在命令内 `Set-Location`，不要用 `cd ... &&`）。
4. **密钥红线**：绝不读取、打印、复制 `调研工具\research_config.json`、任何 `.env`、`*.key`；测试一律使用合成假密钥（如 `test-deepseek-key`、`task-bocha-key`、`bocha-plain-test`），报告中真实密钥形态统一脱敏为 `sk-***REDACTED***`、`Bearer ***REDACTED***`。不得把真实 `research_config.json` 复制进 worktree。
5. **Git 纪律**：本 workflow 执行期间**不执行 `git commit`/`push`/`merge`/`reset --hard`/`clean -f`**；Step 10 人工评审门后由用户明确授权提交范围；分支与 worktree 的删除也必须经用户确认。
6. **手术式修改**：只改第 3 节白名单文件；不重命名既有类/函数、不调整无关格式、不清理既有 dead code（发现只在评审包「遗留观察」中记录）。
7. **TDD 节奏**：先在 Step 3 写夹具与失败测试（RED 证据），再在 Step 4–7 逐文件实现转绿；每步验证命令必须真实退出码为 0 才算完成。
8. **行为保持总原则**：默认配置路径（deepseek）的类、请求字段、环境变量名、回退顺序、查询守卫、预算/缓存/去重逻辑一律不变；Bocha 是新增可选分支，不改变任何默认输入输出。

## 1. 事实基线（编制时已逐行核实，行号基于 HEAD 14675748）

| 事实 | 位置 | 说明 |
| --- | --- | --- |
| 桌面 DeepSeek 适配器 | `调研工具\search.py#L57-L83` | `DeepSeekAdapter.__init__(api_key, endpoint="")` 内部持有 `self._adapter = SharedDeepSeek(...)`；`search()` 先过 `query_sanitizer`（缺省用 `sanitize_search_query`），拒绝返回 `[]`，再调 shared 实现并用 `_shared_to_search_result`（L86-L120）映射为本地 `SearchResult`。 |
| 桌面 SearchManager 装配 | `调研工具\search.py#L1396-L1457` | 签名 `SearchManager(cfg, llm, cost_callback=None, route="deepseek_standard", budget=None, on_reserve=None)`；L1419-L1421 从 `RouteDispatcher.get_route(route)` 取 `gptr_retriever`；L1439-L1443 无条件 `self.adapters.append(DeepSeekAdapter(cfg.get("search_api_key","") or cfg.get("llm_api_key",""), cfg.get("search_api_endpoint","")))`；L1444-L1445 给每个 adapter 挂 `query_sanitizer=self.sanitize_query`。 |
| GPTR 请求配置 | `调研工具\search.py#L774-L789` | `GPTRResearcherAdapter._gptr_request_config()` 固定 `"search_provider": self.gptr_retriever`，仅当 `cfg["search_api_key"]` 非空时写入 `config["search_api_key"]`（**不**回退 llm key 作为 GPTR 线搜索 key）。 |
| GPTR 失败回退 | `调研工具\search.py#L868-L903` | L878 另有一处 `DeepSeekAdapter(...)` 构造，是 `gptr_fallback_to_deepseek=True` 时的显式 DeepSeek 回退，语义上就是 deepseek 专用；**本期不改**。 |
| shared 适配器 | `shared\search\adapters.py` | `BaseSearchAdapter`（L29 起，`search(query, max_results=10)`、`search_async`）；`DeepSeekSearchAdapter(api_key, endpoint=默认 DeepSeek search URL)`（L29-L130，解析 `results`，异常/401 返回 `[]`）；`BochaAdapter(api_key="", endpoint="https://api.bochaai.com/v1/web-search")`（L142-L199，`name="bocha"`，Bearer 鉴权，解析 `data.webPages.value` 再回退 `results`，空 key 直接 `[]`，429 指数退避，异常返回 `[]`）。 |
| shared 统一模型 | `shared\search\models.py` | `SearchResult` 字段（title/url/content/source/grade/tier/snippet/query/material_id 等），无需修改。 |
| shared 导出 | `shared\search\__init__.py#L33-L50` | 当前导出 models/manager/scorer；**未**导出 adapters 与任何注册表。注意 `shared\search\manager.py#L83-L148` 存在另一套 shared `SearchManager`（硬编码注册 deepseek/gptr/meili），桌面实际用的是 `调研工具\search.py` 的同名类；**本期不合并这两套管理器**（超出行为保持范围），只新增轻量注册表供桌面与未来阶段复用。 |
| 桌面配置默认值 | `调研工具\config.py#L428-L434` | `search_api_key=""`、`search_api_endpoint="https://api.deepseek.com/v1/tools/search"`、`search_provider="deepseek"`；**无** `bocha_api_key` 键。 |
| 配置解密/环境兜底 | `调研工具\config.py#L614-L625` | 解密键元组 `("llm_api_key", "search_api_key")`；空 `llm_api_key` 兜底 `OPENAI_API_KEY`，空 `search_api_key` 兜底 `DEEPSEEK_API_KEY`。 |
| 配置保存加密 | `调研工具\config.py#L636-L672` | `save_config` 对 `("llm_api_key", "search_api_key")` 非空值统一 `encrypt_api_key(decrypt_api_key(value))` 后落盘，`chmod 0o600`；`get_config_path()` 固定为 `调研工具\research_config.json`（L585-L588），测试必须 monkeypatch 该函数到 tmp_path。 |
| 配置→进程环境 | `调研工具\config.py#L674-L706` | `apply_config_to_env` 硬编码 `RETRIEVER=deepseek`、`SEARCH_PROVIDER=deepseek`、`DEEPSEEK_API_KEY=<search_key 或 llm_key 或 env>`、`DEEPSEEK_SEARCH_ENDPOINT`；L691-L696 是本期 provider 化位置。 |
| worker 任务环境 | `gptr_service\core\worker.py#L90-L128` | `_task_environment` 备份 `dict(os.environ)` → `config.apply_to_env()`（gptr_service 自己的 settings）→ 任务覆盖：`search_provider` 同时写 `RETRIEVER`/`SEARCH_PROVIDER`（L98-L100）；任务 `search_api_key` 无条件写 `DEEPSEEK_API_KEY`（L110-L113，注释明确「搜索 Key 独立，绝不用 LLM Key 覆盖」）；`finally` 中 `os.environ.clear(); os.environ.update(previous)` 完整恢复。 |
| worker 旧路径 | `gptr_service\core\worker.py#L130-L145` | `_apply_config` 同样硬编码 `DEEPSEEK_API_KEY`（L141-L142），需同步修改保持两条路径语义一致。 |
| GPTR retriever 注册表 | `third_party\gpt_researcher\gpt_researcher\retrievers\__init__.py` | 已导出 `DeepSeekSearch`、`BoChaSearch`；`BOCHA_API_KEY` 是 vendored BoCha retriever 的既有环境变量约定（本期只做注入与测试，不改动 third_party）。 |
| 桌面路由表 | `shared\billing\router.py#L15-L53` | 所有 route（含 `bocha_standard`/`xng_standard` 兼容键）当前 `gptr_retriever` 均为 `deepseek`，默认 route `deepseek_standard`。本期**不改路由表**；Provider 选择以 `cfg["search_provider"]` 为显式开关，route 仅作为缺省回退。 |
| 现有测试基线 | 仓库根无 pytest.ini/conftest.py/setup.cfg；`pyproject.toml` 无 `[tool.pytest]` 配置 | 基线命令（仓库根）：`python -m pytest tests 调研工具 -q` → Phase 0 实测 **679 passed, 4 skipped, 0 failed/error**（30.41s；JUnit testsuite tests=685 含 2 个 subtest；顶层 testcase 683）。 |
| 关键既有测试（必须保持绿） | `调研工具\test_deepseek_adapters.py`（89 行，mock `shared.search.adapters.requests.post`，含 DeepSeek 响应映射/401/route 断言）；`tests\test_search_budget.py`（L24-L27 插入 ROOT 与 `调研工具` 到 sys.path，L30 起 `FakeAdapter`，L289 `monkeypatch.setattr(search_module, "DeepSeekAdapter", lambda *a, **k: adapter)`）；`tests\test_third_round_search_security.py` L527 同样 patch `DeepSeekAdapter`；`tests\test_engine.py` L336-L341 import 并替换 `DeepSeekAdapter`；`调研工具\test_p1_p5_parity.py` L525 调 `manager._gptr_request_config()`；`tests\test_post_merge_correctness.py` L266 断言其 `strategic_model`；`tests\test_third_round_gptr.py` L222-L302 两个 worker 环境隔离测试（`FakeResearcher` 注入 `sys.modules["gpt_researcher"]`，monkeypatch `config.search.deepseek_api_key`）。 | 工厂必须在**调用时经 `search` 模块全局名解析** DeepSeek 适配器，确保上述 monkeypatch 仍然生效；不得在模块顶层 `from search import DeepSeekAdapter as ...` 后绕开模块属性。 |

## 2. 总体设计（最小实现，不合并两套 SearchManager）

### 2.1 新增 `shared/search/providers.py`（注册表 + 工厂，约 70–100 行，仅标准库 + 现有 adapters）

定义并导出：

- 异常层级：`ProviderError(ValueError)`；`ProviderNotFoundError(ProviderError)`（未知名称）；`ReservedProviderError(ProviderError)`（名称存在但本期未接入，如 tavily）。
- 不可变规格 `@dataclass(frozen=True) ProviderSpec`：字段 `name: str`、`adapter_cls: Optional[type]`、`credential_env: str`、`status: str = "active"`（`active|reserved`）、`notes: str = ""`。
- 内置注册表（模块级 dict，名称一律 `.strip().lower()` 归一）：
  - `"deepseek"` → `ProviderSpec("deepseek", DeepSeekSearchAdapter, "DEEPSEEK_API_KEY", "active")`
  - `"bocha"` → `ProviderSpec("bocha", BochaAdapter, "BOCHA_API_KEY", "active")`
  - `"tavily"` → `ProviderSpec("tavily", None, "TAVILY_API_KEY", "reserved", "名称与凭据位已预留；适配器在后续独立 Phase 接入")`
- 函数：
  - `normalize_provider_name(name) -> str`：`str(name or "").strip().lower()`。
  - `available_provider_names(include_reserved: bool = False) -> list[str]`：active 名称（默认 `["bocha","deepseek"]` 排序或注册顺序均可，测试只断言集合相等）；`include_reserved=True` 额外含 `"tavily"`。
  - `get_provider_spec(name) -> ProviderSpec`：归一后查不到抛 `ProviderNotFoundError`，错误消息包含收到的原始名称与可用名称集合；reserved 也返回 spec（由创建函数决定语义）。
  - `create_provider(name, api_key: str = "", endpoint: Optional[str] = None)`：取 spec；`status=="reserved"` 抛 `ReservedProviderError`（消息含 provider 名与「未接入」）；`adapter_cls is None` 同样抛 `ReservedProviderError`；构造参数统一为 `api_key=api_key`，仅当 `endpoint` 非空时传 `endpoint=endpoint`（两个 active 适配器构造签名均兼容）。
- 不做动态插件发现、不做 entry-point、不读环境变量、不发请求（简洁至上；未来需要时再扩展）。

### 2.2 修改 `shared/search/__init__.py`（仅追加导出）

在现有 import 区追加 `from shared.search.providers import (...)`，并把 `ProviderError/ProviderNotFoundError/ReservedProviderError/ProviderSpec/normalize_provider_name/available_provider_names/get_provider_spec/create_provider` 加入 `__all__`；**不改动**既有 models/manager/scorer 导出顺序与名称。

### 2.3 修改 `调研工具/search.py`（桌面统一装配，保持符号与 monkeypatch 兼容）

1. 新增通用委托适配器（放在 `DeepSeekAdapter` 之前或之后；若放之后需注意运行时解析，类体内引用在方法调用时才发生，无前向问题）：

   ```python
   class SharedProviderAdapter(BaseSearchAdapter):
       """通用桌面适配器：委托 shared 注册表中的 provider 实现，
       复用查询守卫与 _shared_to_search_result 映射。"""
       def __init__(self, provider_name: str, api_key: str = "", endpoint: str = ""):
           from shared.search.providers import create_provider
           self.provider_name = provider_name
           self._adapter = create_provider(
               provider_name, api_key=api_key, endpoint=(endpoint or None)
           )
       def search(self, query: str, max_results: int = 5):
           sanitizer = getattr(self, "query_sanitizer", None)
           result = (sanitizer(query) if callable(sanitizer)
                     else sanitize_search_query(query))
           if not result.valid:
               logger.info("[查询守卫拒绝] %s reason=%s query=%r",
                           self.provider_name, result.reason, (query or "")[:160])
               return []
           results = self._adapter.search(result.query, max_results)
           return [_shared_to_search_result(r) for r in results]
   ```

2. 把 `DeepSeekAdapter` 改为薄兼容子类，**保持类名、构造签名、模块全局符号不变**（现有 patch/import 全部继续有效）：

   ```python
   class DeepSeekAdapter(SharedProviderAdapter):
       def __init__(self, api_key: str, endpoint: str = ""):
           super().__init__("deepseek", api_key=api_key, endpoint=endpoint)
   ```

   注意：原 `DeepSeekAdapter.search` 中日志前缀 `[查询守卫拒绝] DeepSeekAdapter` 变为 `[查询守卫拒绝] deepseek`；已有测试未断言该日志文本（实施时若发现断言旧文本，保留 `DeepSeekAdapter` 类内覆写 search 或在通用类加 `log_label="DeepSeekAdapter"`，以测试全绿为准，不得修改测试去迁就日志，除非该测试就是本期新增）。

3. 新增模块级解析/工厂函数（供 SearchManager 与测试使用；**必须在调用时引用模块全局 `DeepSeekAdapter`**，使 monkeypatch 生效）：

   ```python
   DESKTOP_SUPPORTED_PROVIDERS = ("deepseek", "bocha")

   def resolve_search_provider(cfg: dict, route_config: dict | None = None) -> str:
       raw = str((cfg or {}).get("search_provider") or "").strip().lower()
       if not raw:
           raw = str((route_config or {}).get("gptr_retriever") or "deepseek").strip().lower()
       if raw in DESKTOP_SUPPORTED_PROVIDERS:
           return raw
       logger.warning("[Provider] 不支持或预留的 search_provider=%r，回退 deepseek", raw)
       return "deepseek"

   def build_desktop_search_adapter(provider: str, api_key: str, endpoint: str = ""):
       # 通过模块全局名构造，保留测试对 search.DeepSeekAdapter 的 monkeypatch。
       if provider == "deepseek":
           return DeepSeekAdapter(api_key, endpoint)
       if provider == "bocha":
           return SharedProviderAdapter("bocha", api_key=api_key)
       raise ProviderNotFoundError(provider)  # 正常路径已被 resolve 拦截
   ```

   （`ProviderNotFoundError` 从 `shared.search.providers` 导入；若 `dict | None` 语法与文件既有风格不符，改用 `Optional[dict]`，文件已 import Optional。）

4. 修改 `SearchManager.__init__`（L1418-L1445 区域）：
   - L1421 之后增加：`self.search_provider = resolve_search_provider(cfg, self.route_config)`，并把 `self.gptr_retriever` 由 route 值改为 `self.search_provider`（默认 deepseek 时字面值不变；route 表当前也只有 deepseek，故默认行为零变化）。保留 `self.route`/`self.route_config` 赋值不动。
   - 替换 L1439-L1443 的硬编码装配为按 provider 取凭据并经工厂构造：
     - `deepseek`：key = `cfg.get("search_api_key","") or cfg.get("llm_api_key","")`，endpoint = `cfg.get("search_api_endpoint","")`（与现状逐字一致）。
     - `bocha`：key = `cfg.get("bocha_api_key","") or os.environ.get("BOCHA_API_KEY","")`，endpoint 传 `""`（用 shared Bocha 默认 URL；不新增 bocha endpoint 配置键，避免未被要求的灵活性）。
     - 构造后仍执行 L1444-L1445 的 `for adapter in self.adapters: adapter.query_sanitizer = self.sanitize_query`，一行不动。
5. 修改 `GPTRResearcherAdapter._gptr_request_config`（L774-L789）：`"search_provider"` 已取自 `self.gptr_retriever`（第 4 点保证为解析后的 provider）；把末尾 key 段改为按 provider 选择线密钥：

   ```python
   if self.gptr_retriever == "bocha":
       search_key = self.cfg.get("bocha_api_key", "") or os.environ.get("BOCHA_API_KEY", "")
   else:
       search_key = self.cfg.get("search_api_key", "")
   if search_key:
       config["search_api_key"] = search_key
   ```

   deepseek 分支必须保持「只取 `search_api_key`、不回退 llm key」的现有安全语义。
6. **不改** L878 的 GPTR DeepSeek 回退适配器、不改缓存/预算/去重/并发逻辑、不改 engine.py、cli.py、main.py（GUI 控件属于 Phase 5；本期 bocha 通过配置文件/环境变量驱动）。

### 2.4 修改 `调研工具/config.py`（新增可空配置键 + 加密 + 环境兜底 + env 下发）

1. `DEFAULT_CONFIG` 在 L432 `"search_api_key": "",` 与 L433 之间或之后新增一行：`"bocha_api_key": "",`（默认空，不影响既有配置文件加载——`load_config` 以 DEFAULT_CONFIG 为底再 `cfg.update(loaded)`）。
2. L614 解密元组改为 `for key in ("llm_api_key", "search_api_key", "bocha_api_key"):`；L624-L625 后新增：

   ```python
   if not cfg["bocha_api_key"]:
       cfg["bocha_api_key"] = os.environ.get("BOCHA_API_KEY", "")
   ```

3. L653 保存加密元组同步改为 `("llm_api_key", "search_api_key", "bocha_api_key")`（空值跳过，行为与现有键一致）。
4. `apply_config_to_env`（L691-L696 区域）：保留 L691-L696 deepseek 全部行为不变（`RETRIEVER/SEARCH_PROVIDER` 不再硬编码而改用解析值，但默认仍为 `"deepseek"`；`DEEPSEEK_API_KEY` 与 endpoint 行保留）：

   ```python
   search_provider = str(cfg.get("search_provider", "deepseek") or "deepseek").strip().lower()
   if search_provider not in ("deepseek", "bocha"):
       search_provider = "deepseek"
   os.environ["RETRIEVER"] = search_provider
   os.environ["SEARCH_PROVIDER"] = search_provider
   os.environ["DEEPSEEK_API_KEY"] = search_key          # 原 L693 保留
   os.environ["DEEPSEEK_SEARCH_ENDPOINT"] = ...         # 原 L694-L696 保留
   bocha_key = (decrypt_api_key(cfg.get("bocha_api_key", ""))
                or os.environ.get("BOCHA_API_KEY", ""))
   if bocha_key:
       os.environ["BOCHA_API_KEY"] = bocha_key
   ```

   注意 `search_key` 变量在原函数 L682-L683 已定义，直接复用；不得改变其 `or llm_key` 回退顺序。

### 2.5 修改 `gptr_service/core/worker.py`（任务级 provider→密钥环境变量映射）

1. 在模块级（类外、import 之后）新增常量与纯函数，便于单测直接断言：

   ```python
   SEARCH_KEY_ENV_BY_PROVIDER = {
       "deepseek": "DEEPSEEK_API_KEY",
       "bocha": "BOCHA_API_KEY",
   }

   def search_key_env_name(provider: str):
       return SEARCH_KEY_ENV_BY_PROVIDER.get(str(provider or "").strip().lower())
   ```

2. `_task_environment`（L98-L113 区域）：保留 provider→`RETRIEVER/SEARCH_PROVIDER` 写入；把 L110-L113 的密钥段替换为「按最终 provider 决定目标环境变量」：

   ```python
   provider_name = str(
       overrides.get("SEARCH_PROVIDER")
       or task_config.get("search_provider")
       or "deepseek"
   ).strip().lower()
   search_key = task_config.get("search_api_key")
   key_env = search_key_env_name(provider_name)
   if search_key and key_env:
       overrides[key_env] = str(search_key)
   ```

   语义：无 provider 时默认 deepseek → 与现状逐字一致（写 `DEEPSEEK_API_KEY`）；bocha → 写 `BOCHA_API_KEY`，**不**再覆盖 `DEEPSEEK_API_KEY`；未知 provider → 不写任何密钥变量（避免跨厂商凭据串写），但 `RETRIEVER/SEARCH_PROVIDER` 仍透传（由 GPTR 侧暴露 retriever 错误，测试用 FakeResearcher 不触发真实加载）。
3. `_apply_config`（L130-L145）做同构修改：先算 `provider_name = str(task_config.get("search_provider") or os.environ.get("SEARCH_PROVIDER") or "deepseek")...`，再用 `search_key_env_name` 决定写哪个环境变量；保持该旧方法「不负责恢复环境」的既有契约。
4. **不改** `gptr_service/config/settings.py` 与 `gptr_service/api/routes.py`：全局 env 路径 `SEARCH_PROVIDER/RETRIEVER` 已被 settings 读取，`os.environ.update` 不会清除未列出的 `BOCHA_API_KEY`；任务级覆盖已满足本期需求。若 Step 6 测试证明 settings 层会删除 BOCHA 变量，才允许最小补丁并在评审包说明原因（此为条件性例外，不是默认动作）。

### 2.6 新增离线测试与夹具（全部 mock，禁止真实网络）

**夹具目录（新建）**：`tests/fixtures/provider_responses/`

1. `deepseek_search.json`：合成响应，结构 `{"results": [{"title": "无糖茶市场测试标题", "url": "https://example.com/deepseek/a?utm_source=x#frag", "snippet": "短摘要", "summary": "2025 年市场规模测试正文", "content": "", "date": "2026-01-02T03:04:05+00:00", "authority": 3, "rerank_score": 2.4}]}`，不得含真实密钥/真实抓取内容。
2. `bocha_web_search.json`：合成响应，结构 `{"code": 200, "data": {"webPages": {"value": [{"name": "博查测试标题", "url": "https://example.com/bocha/b", "snippet": "博查摘要正文"}]}}}`。

**新测试文件 `tests/test_phase1_provider_unification.py`**：文件头 sys.path 处理复制 `tests/test_search_budget.py` L19-L27（插入 ROOT 与 `调研工具`）。**导入时序约束（保证 Step 3 RED 与 Step 4 可分步转绿）**：模块顶层只允许 `import os, json, logging, pathlib, pytest`、`import search as search_module`、`import config as desktop_config`、以及 `from shared.search.providers import ProviderError, ProviderNotFoundError, ReservedProviderError, ProviderSpec, normalize_provider_name, available_provider_names, get_provider_spec, create_provider`、`from shared.search.adapters import DeepSeekSearchAdapter, BochaAdapter`（二者当前已存在）；**禁止**在顶层 `from search import SharedProviderAdapter/resolve_search_provider/build_desktop_search_adapter`（这些符号 Step 5 才存在，顶层导入会让 Step 4 的注册表测试在收集期 ImportError）。测试体内统一用 `search_module.SearchManager`、`search_module.DeepSeekAdapter`、`search_module.SharedProviderAdapter`、`search_module.resolve_search_provider`、`search_module.build_desktop_search_adapter` 延迟解析（`DeepSeekAdapter` 虽已存在也走模块属性，顺带保持与 monkeypatch 同一解析路径）。用 `unittest.mock.patch` mock `shared.search.adapters.requests.post`（参考 `调研工具/test_deepseek_adapters.py` L21-L64 的 `FakeResponse`），用 `monkeypatch` 处理 env 与 `desktop_config.get_config_path`。**必须包含以下 15 个测试函数（名称逐字固定，供 `-k` 选择与计数）**：

1. `test_registry_lists_deepseek_bocha_and_reserves_tavily`：`available_provider_names()` 集合 `== {"deepseek","bocha"}`；`available_provider_names(include_reserved=True)` 额外含 `"tavily"`；`get_provider_spec("TAVILY").status == "reserved"`（大小写归一）。
2. `test_registry_creates_deepseek_and_bocha_adapters`：`create_provider("deepseek", "k")` 是 `DeepSeekSearchAdapter`；`create_provider("bocha", "k")` 是 `BochaAdapter`；空 key 也可构造（不发请求）。
3. `test_registry_create_tavily_raises_reserved_error`：`pytest.raises(ReservedProviderError)`，消息含 `tavily`。
4. `test_registry_unknown_provider_raises_not_found`：`pytest.raises(ProviderNotFoundError)`，消息含不存在名称与 `deepseek`。
5. `test_deepseek_contract_fixture_normalizes_fields`：patch post 返回夹具 JSON（用 `json.loads` 读夹具文件），调 `create_provider("deepseek","test-deepseek-key").search("无糖茶 市场规模", 10)`；断言 1 条结果、title、url 原样（适配器层不做 URL 规范化，规范化发生在引用统计侧，勿在此断言去 fragment）、`source=="deepseek"`、`grade.value=="A"`（authority=3）、content 取 summary；并断言请求 `headers["Authorization"]=="Bearer test-deepseek-key"`（若实现用 json= 而非 headers 传 key 则按实际 deepseek 适配器实现断言其 payload/headers，实施时先读 `shared/search/adapters.py` L29-L130 确认，不得为让测试通过而改测试意图）。
6. `test_bocha_contract_fixture_normalizes_fields`：patch `shared.search.adapters.requests.post` 返回 bocha 夹具；`create_provider("bocha","test-bocha-key").search("储能电芯", 5)`；断言 title=`博查测试标题`、url、content=`博查摘要正文`、`source=="bocha"`；断言调用 URL 为默认 bocha endpoint、`headers["Authorization"]=="Bearer test-bocha-key"`、json payload 含 `query` 与 `count==5`。
7. `test_resolve_provider_defaults_to_deepseek`：`resolve_search_provider({}, {"gptr_retriever":"deepseek"}) == "deepseek"`；`resolve_search_provider({"search_provider":""}, None) == "deepseek"`。
8. `test_resolve_provider_uses_config_bocha`：`resolve_search_provider({"search_provider":"BOCHA"}, {"gptr_retriever":"deepseek"}) == "bocha"`（cfg 优先于 route，且大小写归一）。
9. `test_resolve_provider_tavily_and_unknown_fall_back_with_warning`：分别对 `"tavily"`、`"not-a-provider"` 断言返回 `"deepseek"`，并用 `caplog`（`caplog.at_level(logging.WARNING)`）断言产生含原 provider 名的 warning。
10. `test_search_manager_default_assembly_is_deepseek`：用最小 cfg 构造（参考 `tests/test_search_budget.py` 的 manager 构造：`cfg={"output_dir":"", "enable_search_cache": False, "search_api_key":"", "llm_api_key":"", "search_provider":"deepseek", "enable_browser_enhance": False}`，`llm=SimpleNamespace(available=False)`，不传 budget/route）；断言 `manager.search_provider=="deepseek"`、`manager.gptr_retriever=="deepseek"`、`len(manager.adapters)==1`、`isinstance(manager.adapters[0], DeepSeekAdapter)`；`manager._gptr_request_config()["search_provider"]=="deepseek"` 且不含 `search_api_key`（两个 key 均空）。
11. `test_search_manager_bocha_assembly_and_request_key_routing`：cfg 同结构但 `search_provider="bocha"`、`bocha_api_key="task-bocha-key"`；构造后断言 `manager.search_provider=="bocha"`、`manager.gptr_retriever=="bocha"`、适配器为 `SharedProviderAdapter` 且 `provider_name=="bocha"`；`manager._gptr_request_config()` 的 `search_provider=="bocha"`、`search_api_key=="task-bocha-key"`；同时断言 `manager._gptr_request_config()` 不含 deepseek 专用字段泄漏（只断言上述两键即可）。
12. `test_search_manager_bocha_env_key_fallback`：`monkeypatch.setenv("BOCHA_API_KEY","env-bocha-key")`，cfg 中 `bocha_api_key=""`；断言 `manager._gptr_request_config()["search_api_key"]=="env-bocha-key"`（构造方式同测试 11，provider=bocha）。
13. `test_gptr_request_config_deepseek_does_not_use_llm_key`：provider=deepseek，cfg 仅设 `llm_api_key="llm-only-key"`、`search_api_key=""`；断言 `_gptr_request_config()` 中**没有** `search_api_key` 键（保持「搜索 key 独立」安全语义）。
14. `test_config_bocha_key_encrypted_roundtrip`：`tmp_path` 下 `cfg_path = tmp_path/"research_config.json"`；`monkeypatch.setattr(desktop_config, "get_config_path", lambda: str(cfg_path))`；`cfg = dict(desktop_config.DEFAULT_CONFIG)`；`cfg["bocha_api_key"]="bocha-plain-test"`；`cfg["output_dir"]=str(tmp_path)`；断言 `desktop_config.save_config(cfg) is True`；落盘文本 `cfg_path.read_text(encoding="utf-8")` 不含 `"bocha-plain-test"`；重新 `loaded = desktop_config.load_config()`（get_config_path 已 patch）后 `loaded["bocha_api_key"]=="bocha-plain-test"` 且 `loaded["search_provider"]=="deepseek"`；测试结束不得删除/修改真实配置（因路径已重定向）。
15. `test_apply_config_to_env_routes_bocha`：用 `monkeypatch.setenv` 预先占住 `RETRIEVER/SEARCH_PROVIDER/BOCHA_API_KEY/DEEPSEEK_API_KEY`（便于 monkeypatch 自动恢复），构造 `cfg={"search_provider":"bocha","bocha_api_key":"bocha-env-test","search_api_key":"deepseek-env-test","llm_api_key":"","llm_base_url":"","search_api_endpoint":"https://api.deepseek.com/v1/tools/search"}` 调 `desktop_config.apply_config_to_env(cfg)`；断言 `os.environ["RETRIEVER"]=="bocha"`、`os.environ["SEARCH_PROVIDER"]=="bocha"`、`os.environ["BOCHA_API_KEY"]=="bocha-env-test"`、`os.environ["DEEPSEEK_API_KEY"]=="deepseek-env-test"`（deepseek 行保持原回退结果：search_api_key 非空时用它）。

**追加到 `tests/test_third_round_gptr.py` 的 2 个 worker 测试**（插入位置：`test_worker_does_not_replace_search_key_with_task_llm_key` 结束于 L302 之后、`def test_reload_rebuilds_from_startup_snapshot` L305 之前；复用文件已有的 `os/sys/types/asyncio/pytest/config/ResearchTask/GPTRWorker` 导入与 FakeResearcher 模式）：

16. `test_worker_maps_bocha_task_key_to_bocha_env_and_restores`：`monkeypatch.setenv("DEEPSEEK_API_KEY","global-deepseek")`、`monkeypatch.setenv("BOCHA_API_KEY","global-bocha")`，并按 L228-L231 模式 patch `config.llm.api_key/base_url`、`config.search.deepseek_api_key`、`config.service.min_report_chars`；FakeResearcher 的 `conduct_research` 捕获 `BOCHA_API_KEY/DEEPSEEK_API_KEY/RETRIEVER/SEARCH_PROVIDER`；`ResearchTask(config={"search_provider":"bocha","search_api_key":"task-bocha"}, timeout=5)` 经 `asyncio.run(GPTRWorker().execute(task))` 执行；断言捕获值 `bocha=="task-bocha"`、`deepseek=="global-deepseek"`（未被任务 key 覆盖）、`retriever=="bocha"`、`search_provider_env=="bocha"`；执行后断言两个环境变量恢复为 global 值。
17. `test_worker_unknown_provider_does_not_cross_map_key`：同样 FakeResearcher 捕获 `DEEPSEEK_API_KEY/BOCHA_API_KEY`；任务 config `{"search_provider":"future-x","search_api_key":"task-x"}`，预置两个全局 env；断言执行中 `DEEPSEEK_API_KEY=="global-deepseek"`、`BOCHA_API_KEY=="global-bocha"`（任务 key 不写入任何已知变量），`RETRIEVER=="future-x"`；执行后环境恢复。

### 2.7 行为保持矩阵（评审与 Step 8 核查依据）

| 场景 | 基线行为 | 本期后必须一致/预期 |
| --- | --- | --- |
| 默认 cfg（无 search_provider 或 deepseek） | 桌面 DeepSeekAdapter + shared DeepSeek；GPTR `search_provider=deepseek`；任务 search key→DEEPSEEK_API_KEY；配置键加密；env RETRIEVER=deepseek | 完全一致（仅类继承结构与函数拆分变化，对外可观察行为不变） |
| cfg `search_provider="bocha"` + `bocha_api_key` | 基线无此接线（route 兼容键也指向 deepseek） | 桌面走 BochaAdapter（含守卫/映射）；GPTR 请求与 worker 走 bocha 与 BOCHA_API_KEY；env 下发 bocha |
| `search_provider="tavily"`/未知 | 基线会把原值透传给 GPTR（潜在无效 retriever） | 桌面 warning+回退 deepseek 保证可用；注册表直接创建报 Reserved/NotFound；GPTR 侧仍透传原值（本期不改 routes/校验），由 worker 不串写密钥兜底 |
| GPTR 不可用且 `gptr_fallback_to_deepseek=True` | L878 构造 DeepSeekAdapter 回退 | 不改，行为一致 |
| 既有 monkeypatch `search_module.DeepSeekAdapter` 的测试 | 替换装配适配器 | 工厂调用时解析模块全局，patch 仍生效 |

> **【2026-12-18 Step 10 后独立评审勘误 P2-1】** 上表最后一行之前的「tavily/未知」行中「基线会把原值透传给 GPTR」「GPTR 侧仍透传原值」仅适用于**绕过桌面直连 gptr_service/worker** 的路径；桌面 `SearchManager` 路径在 `调研工具/search.py:141-153,1473-1474` 已把未知/预留 provider 归一为 `deepseek`，基线桌面请求也恒为 route 的 `deepseek`。两条边界的完整说明见 `phase1_verification.md` 第 5 节末勘误与 `phase1_code_review.md` P2-1。本行作为批准时原文保留，勘误以本注记为准。

## 3. 改动文件白名单（Step 9 据此做 diff 核查，超出白名单即不合格）

新增：

- `shared/search/providers.py`
- `tests/test_phase1_provider_unification.py`
- `tests/fixtures/provider_responses/deepseek_search.json`
- `tests/fixtures/provider_responses/bocha_web_search.json`

修改：

- `shared/search/__init__.py`（仅追加注册表导出）
- `调研工具/search.py`（第 2.3 节，共 5 处：新增通用类/改 DeepSeekAdapter/新增两个函数/SearchManager 装配/`_gptr_request_config` key 段）
- `调研工具/config.py`（第 2.4 节，共 4 处：DEFAULT_CONFIG、解密元组+env 兜底、保存元组、apply_config_to_env）
- `gptr_service/core/worker.py`（第 2.5 节，模块级 helper + 两个方法）
- `tests/test_third_round_gptr.py`（仅追加测试 16/17，不改既有测试）

明确**禁止修改**（除非 Step 6 出现第 2.5 节末的条件性例外并经评审包说明）：`gptr_service/config/settings.py`、`gptr_service/api/routes.py`、`调研工具/engine.py`、`调研工具/cli.py`、`调研工具/main.py`、`shared/search/manager.py`、`shared/search/models.py`、`shared/billing/router.py`、`third_party/**`、`eval/**`、`docs/**`（本 workflow 文件自身的复选框勾选除外）、Phase 0 产物目录。

## 4. 执行步骤

- [x] **Step 1: 创建隔离 worktree、分支与证据目录**

action: 在 PowerShell 中先运行 `git -C C:\deepsearch\AI-DesktopResearch worktree list` 确认 `C:\deepsearch\worktrees\provider-unification` 不存在；若不存在，运行 `git -C C:\deepsearch\AI-DesktopResearch worktree add C:\deepsearch\worktrees\provider-unification -b hotl/phase-1-provider-unification 14675748dc0c53430c2f879a790e3e4c7b1b69e9`（若提示分支已存在，则改用 `git -C C:\deepsearch\AI-DesktopResearch worktree add C:\deepsearch\worktrees\provider-unification hotl/phase-1-provider-unification`，且不得 reset 该分支）；然后 `New-Item -ItemType Directory -Force C:\deepsearch\experiment_runs\phase1_provider_20261218\junit, C:\deepsearch\experiment_runs\phase1_provider_20261218\red, C:\deepsearch\experiment_runs\phase1_provider_20261218\scripts | Out-Null`；确认 worktree 内 `docs\plans\2026-12-18-phase-1-provider-unification-workflow.md` 不存在是正常的（计划文件在主检出未跟踪，inline 执行以主检出路径为权威文本，所有代码改动只落在 `$WT`）。不得删除任何既有 worktree。
verify:
  type: shell
  command: python -c "import os,subprocess; wt=r'C:\deepsearch\worktrees\provider-unification'; assert os.path.isfile(os.path.join(wt,'.git')) or os.path.isdir(os.path.join(wt,'.git')); b=subprocess.check_output(['git','-C',wt,'rev-parse','--abbrev-ref','HEAD'],text=True).strip(); h=subprocess.check_output(['git','-C',wt,'rev-parse','HEAD'],text=True).strip(); assert b=='hotl/phase-1-provider-unification', b; assert h.startswith('14675748'), h; assert os.path.isdir(r'C:\deepsearch\experiment_runs\phase1_provider_20261218'); print('worktree ok', b, h[:12])"

- [x] **Step 2: 在干净 worktree 复跑基线并留存 JUnit**

action: 以 `C:\deepsearch\worktrees\provider-unification` 为工作目录运行 `$env:PYTHONIOENCODING='utf-8'; python -m pytest tests 调研工具 -q --junitxml=C:\deepsearch\experiment_runs\phase1_provider_20261218\junit\baseline_worktree.xml`；预期与 Phase 0 一致（679 passed/4 skipped，0 failed/error，允许因 worktree 缺少未跟踪的本地配置而出现差异——若出现失败，先按 Step 2 verify 的解析结果分类：若失败源于缺少真实 research_config.json/密钥或本机服务，**不得复制密钥文件**，停止执行并向用户报告失败用例与原因，等待指示；不得修改测试或代码制造绿基线）。
loop: until 基线 0 failure/error 或人工确认环境性失败
max_iterations: 2
verify:
  type: shell
  command: python -c "import xml.etree.ElementTree as ET; p=r'C:\deepsearch\experiment_runs\phase1_provider_20261218\junit\baseline_worktree.xml'; root=ET.parse(p).getroot(); suites=[root] if root.tag=='testsuite' else root.findall('testsuite'); f=sum(int(s.get('failures',0))+int(s.get('errors',0)) for s in suites); t=sum(int(s.get('tests',0)) for s in suites); sk=sum(int(s.get('skipped',0)) for s in suites); assert f==0, ('failures/errors=%d'%f); assert t>=683, t; print('baseline worktree green: tests=%d skipped=%d'%(t,sk))"

- [x] **Step 3: 写夹具与全部失败测试（RED），留存 RED 证据**

action: 按第 2.6 节创建 `tests/fixtures/provider_responses/deepseek_search.json`、`tests/fixtures/provider_responses/bocha_web_search.json` 与 `tests/test_phase1_provider_unification.py`（15 个函数，名称逐字按第 2.6 节），并在 `tests/test_third_round_gptr.py` L302 之后追加测试 16/17；本步骤**不写任何实现代码**（此时 `shared/search/providers.py` 尚不存在）。然后在 `$WT` 运行 `$env:PYTHONIOENCODING='utf-8'; python -m pytest tests/test_phase1_provider_unification.py -q 2>&1 | Tee-Object -FilePath C:\deepsearch\experiment_runs\phase1_provider_20261218\red\red_step3.txt`，确认退出码非 0（收集期 ImportError/AttributeError 即预期 RED）；若意外全绿，说明测试没有真正覆盖新行为，必须补强断言后重跑。
loop: until RED 退出码非 0 且失败原因指向缺失的 provider 注册表/新符号
max_iterations: 2
verify:
  type: shell
  command: python -c "import pathlib,subprocess,sys; wt=pathlib.Path(r'C:\deepsearch\worktrees\provider-unification'); f=wt/'tests'/'test_phase1_provider_unification.py'; assert f.exists(); fx=wt/'tests'/'fixtures'/'provider_responses'; assert (fx/'deepseek_search.json').exists() and (fx/'bocha_web_search.json').exists(); txt=f.read_text(encoding='utf-8'); names=['test_registry_lists_deepseek_bocha_and_reserves_tavily','test_registry_creates_deepseek_and_bocha_adapters','test_registry_create_tavily_raises_reserved_error','test_registry_unknown_provider_raises_not_found','test_deepseek_contract_fixture_normalizes_fields','test_bocha_contract_fixture_normalizes_fields','test_resolve_provider_defaults_to_deepseek','test_resolve_provider_uses_config_bocha','test_resolve_provider_tavily_and_unknown_fall_back_with_warning','test_search_manager_default_assembly_is_deepseek','test_search_manager_bocha_assembly_and_request_key_routing','test_search_manager_bocha_env_key_fallback','test_gptr_request_config_deepseek_does_not_use_llm_key','test_config_bocha_key_encrypted_roundtrip','test_apply_config_to_env_routes_bocha']; missing=[n for n in names if n not in txt]; assert not missing, missing; w=(wt/'tests'/'test_third_round_gptr.py').read_text(encoding='utf-8'); assert 'test_worker_maps_bocha_task_key_to_bocha_env_and_restores' in w and 'test_worker_unknown_provider_does_not_cross_map_key' in w; r=subprocess.run([sys.executable,'-m','pytest',str(f),'-q'],cwd=str(wt),capture_output=True,text=True,encoding='utf-8',errors='replace'); assert r.returncode!=0, 'new tests unexpectedly green before implementation'; out=(r.stdout or '')+(r.stderr or ''); assert ('providers' in out) or ('ImportError' in out) or ('AttributeError' in out), out[-800:]; print('RED confirmed, returncode=',r.returncode)"

- [x] **Step 4: 实现 shared 注册表与导出，转绿注册表/契约测试（1–6）**

action: 按第 2.1 节新增 `shared/search/providers.py`，按第 2.2 节在 `shared/search/__init__.py` 追加导出；不修改 adapters.py/models.py。在 `$WT` 运行 `$env:PYTHONIOENCODING='utf-8'; python -m pytest tests/test_phase1_provider_unification.py -q -k "registry or contract"` 并循环修复直到 6 个测试全绿；再运行 `python -m py_compile shared/search/providers.py shared/search/__init__.py`。
loop: until `-k "registry or contract"` 退出码 0 且 py_compile 通过
max_iterations: 3
verify:
  type: shell
  command: python -m pytest tests/test_phase1_provider_unification.py -q -k "registry or contract"

- [x] **Step 5: 桌面统一装配与 GPTR 请求密钥路由，转绿测试 7–13 与既有搜索回归**

action: 按第 2.3 节修改 `调研工具/search.py`：新增 `SharedProviderAdapter`、`DeepSeekAdapter` 改薄子类、新增 `resolve_search_provider`/`build_desktop_search_adapter`/`DESKTOP_SUPPORTED_PROVIDERS`、改 `SearchManager.__init__` L1421 与 L1439-L1445 装配、改 `_gptr_request_config` L786-L789 key 段；保持查询守卫挂载循环与 L878 回退不变。先跑新测试子集 `-k "resolve_provider or manager_default or manager_bocha or gptr_request_config"`（测试 7–13）转绿；再跑既有回归文件（含三处 DeepSeekAdapter monkeypatch 与 GPTR config 断言）。若 `[查询守卫拒绝]` 日志文本断言失败，按第 2.3 节第 2 点用 `log_label` 兼容，不得删改既有断言意图。
loop: until 两条 verify 命令均退出码 0
max_iterations: 3
verify:
  - type: shell
    command: python -m pytest tests/test_phase1_provider_unification.py -q -k "resolve_provider or manager_default or manager_bocha or gptr_request_config"
  - type: shell
    command: python -m pytest 调研工具/test_deepseek_adapters.py tests/test_search_budget.py tests/test_third_round_search_security.py 调研工具/test_p1_p5_parity.py tests/test_post_merge_correctness.py -q

- [x] **Step 6: worker provider→密钥映射与桌面配置加密/env 下发，转绿测试 14–17**

action: 按第 2.5 节修改 `gptr_service/core/worker.py`（模块级 `SEARCH_KEY_ENV_BY_PROVIDER`/`search_key_env_name` + `_task_environment` 与 `_apply_config` 两处同构修改）；按第 2.4 节修改 `调研工具/config.py` 四处；然后运行 worker 全文件（含两个既有环境隔离测试 + 新增 16/17）与新文件配置子集。若证实 `gptr_service/config/settings.py` 的 `apply_to_env` 会主动删除 `BOCHA_API_KEY`（非 update 覆盖而是 pop/clear），允许做最小保留补丁，并必须在 Step 8 评审包与 Step 9 白名单核查中显式列出该文件与原因；否则不得改 settings.py/routes.py。
loop: until 两条 verify 命令均退出码 0
max_iterations: 3
verify:
  - type: shell
    command: python -m pytest tests/test_third_round_gptr.py -q
  - type: shell
    command: python -m pytest tests/test_phase1_provider_unification.py -q -k "config_bocha_key_encrypted_roundtrip or apply_config_to_env_routes_bocha"

- [x] **Step 7: 全量回归并生成 Phase 1 JUnit 证据**

action: 在 `$WT` 运行 `$env:PYTHONIOENCODING='utf-8'; python -m pytest tests 调研工具 -q --junitxml=C:\deepsearch\experiment_runs\phase1_provider_20261218\junit\phase1_full.xml`；目标 0 failed/0 error、4 skipped、tests 总数相对基线 685 增加 17（约 702，允许 subtest 计数小幅差异，以 failures/errors=0 与 passed 不少于 696 为准：基线 679 passed + 17 新测试）。若有失败，回到对应 Step 修复（不得修改既有测试断言来迁就实现，除非能证明旧断言与新契约冲突且在评审包说明）；最多 3 轮修复循环。随后运行 `python -m py_compile shared/search/providers.py shared/search/__init__.py 调研工具/search.py 调研工具/config.py gptr_service/core/worker.py tests/test_phase1_provider_unification.py`。
loop: until 全量 0 failure/error 且 py_compile 通过
max_iterations: 3
verify:
  type: shell
  command: python -c "import xml.etree.ElementTree as ET; p=r'C:\deepsearch\experiment_runs\phase1_provider_20261218\junit\phase1_full.xml'; root=ET.parse(p).getroot(); suites=[root] if root.tag=='testsuite' else root.findall('testsuite'); f=sum(int(s.get('failures',0))+int(s.get('errors',0)) for s in suites); t=sum(int(s.get('tests',0)) for s in suites); sk=sum(int(s.get('skipped',0)) for s in suites); assert f==0, ('failures/errors=%d'%f); assert sk==4, sk; assert t>=700, t; print('phase1 full green: tests=%d skipped=%d'%(t,sk))"

- [x] **Step 8: 编写验证报告 phase1_verification.md**

action: 在 `C:\deepsearch\experiment_runs\phase1_provider_20261218\phase1_verification.md` 写中文报告，必须包含以下二级标题（逐字）：`## 1. 执行环境与 worktree`、`## 2. 测试结果（基线 vs Phase 1）`、`## 3. 新增测试清单与 RED/GREEN 证据`、`## 4. 文件级变更说明`、`## 5. 行为保持矩阵核对`、`## 6. 条件性例外与遗留观察`、`## 7. 未执行事项与后续 Phase`；第 2 节用 JUnit 实数填写 tests/failures/errors/skipped 与耗时（来自两个 xml，禁止编造），第 3 节列出 17 个测试函数名与所属文件并引用 `red\red_step3.txt`，第 4 节逐文件说明改动与对应本 workflow 章节，第 5 节逐行核对第 2.7 节矩阵，第 6 节若无例外写「无」，第 7 节明确：未做真实 API 调用、未接 GUI（Phase 5）、未实现 Tavily 适配器、未做三层超深度（Phase 3）、未补 search_call_id 埋点（Phase 2）、未提交 Git。
verify:
  type: shell
  command: python -c "from pathlib import Path; t=Path(r'C:\deepsearch\experiment_runs\phase1_provider_20261218\phase1_verification.md').read_text(encoding='utf-8'); hs=['## 1. 执行环境与 worktree','## 2. 测试结果（基线 vs Phase 1）','## 3. 新增测试清单与 RED/GREEN 证据','## 4. 文件级变更说明','## 5. 行为保持矩阵核对','## 6. 条件性例外与遗留观察','## 7. 未执行事项与后续 Phase']; miss=[h for h in hs if h not in t]; assert not miss, miss; print('verification report ok, chars=',len(t))"

- [x] **Step 9: 静态卫生与白名单核查（脚本化）**

action: 新建 `C:\deepsearch\experiment_runs\phase1_provider_20261218\scripts\phase1_hygiene_check.py`（仅标准库），脚本内硬编码：`WT=r'C:\deepsearch\worktrees\provider-unification'`、允许集合（第 3 节 9 个路径，注意 `调研工具` 在 git 输出中即该中文名）、禁止前缀/文件（`gptr_service/config/settings.py`、`gptr_service/api/routes.py`、`调研工具/engine.py`、`调研工具/cli.py`、`调研工具/main.py`、`shared/search/manager.py`、`shared/search/models.py`、`shared/billing/router.py`、`third_party/`、`eval/`）；用 `git -c core.quotepath=false -C WT status --porcelain` 与 `git -c core.quotepath=false -C WT diff --name-only`（**必须带 `-c core.quotepath=false`**，否则 `调研工具` 等中文路径会被转义成八进制引号串导致白名单误判；porcelain 已含 `??` 未跟踪文件）取变更路径，断言：①每个路径都在允许集合内（若 Step 6 发生 settings.py 条件性例外，脚本需从 `phase1_verification.md` 第 6 节读取已记录例外并在输出中标记 `EXCEPTION_RECORDED`，但不得自动放行未记录文件）；②禁止文件零变更；③对 `git -C WT diff` 与 4 个新增文件内容做正则扫描，禁止出现 `sk-[A-Za-z0-9]{20,}`、`Bearer [A-Za-z0-9_-]{20,}`（测试合成 key 如 `test-bocha-key` 不匹配该长度/形态；若误报需收紧正则而非加白名单）；④`git -C WT ls-files` 与 status 输出中不得出现 `research_config.json` 或 `.env`；⑤`git -C WT log --oneline -1` 必须仍为基线提交（证明未 commit）。运行 `python C:\deepsearch\experiment_runs\phase1_provider_20261218\scripts\phase1_hygiene_check.py`，末行打印 `HYGIENE_OK`。
loop: until 脚本退出码 0 并打印 HYGIENE_OK
max_iterations: 2
verify:
  type: shell
  command: python C:\deepsearch\experiment_runs\phase1_provider_20261218\scripts\phase1_hygiene_check.py

- [x] **Step 10: 人工评审门：提交 Phase 1 评审包并等待用户批准**（2026-12-18 用户决定：批准、暂不提交；授权 DeepSeek 冒烟；要求子 agent review 后推进 Phase 2/3/4，见 `phase1_review_decision.md`）

action: 生成 `C:\deepsearch\experiment_runs\phase1_provider_20261218\phase1_review_packet.md`（中文），内容包含：分支/worktree/基线 HEAD、`git -C WT diff --stat` 与新增文件行数摘要、Phase 1 测试前后计数、17 个新测试清单、白名单核查结果与密钥扫描结果、行为保持矩阵结论、风险与回滚步骤（回滚：未提交改动可由用户确认后 `git -C WT restore .` 与删除 worktree；配置回滚：`research_config.json` 中 `search_provider` 保持/改回 `"deepseek"` 即恢复旧装配，新增 `bocha_api_key` 留空即可，无配置 schema 破坏；main 分支与 origin/main 未移动）、以及需要用户决定的事项：①是否批准实现；②是否授权在 `hotl/phase-1-provider-unification` 分支按白名单路径 `git add` 并提交（提交信息建议 `feat(search): unify provider registry and wire optional bocha channel`，不 push）；③是否需要追加真实 DeepSeek/Bocha 联网冒烟（默认不做；若做须用户逐次授权并自行提供 key，冒烟脚本与产物放证据目录）。然后在会话中用中文向用户汇报并**停下等待明确答复**，不得自行 commit。
gate: human
verify:
  type: shell
  command: python -c "from pathlib import Path; p=Path(r'C:\deepsearch\experiment_runs\phase1_provider_20261218\phase1_review_packet.md'); assert p.is_file() and p.stat().st_size>500, p; t=p.read_text(encoding='utf-8'); assert 'hotl/phase-1-provider-unification' in t and '回滚' in t; print('review packet ok chars=',len(t))"

- [x] **Step 11: 固化 Phase 1 评审决定并按授权处置**（2026-12-18：决定已写入 `phase1_review_decision.md`；用户选择暂不提交，故无 git 写操作；冒烟与 review/后续阶段按用户附加指令执行）

action: 收到用户答复后写 `C:\deepsearch\experiment_runs\phase1_provider_20261218\phase1_review_decision.md`（UTF-8 中文），逐字记录评审日期 2026-12-18、用户对「是否批准 Phase 1 实现」「是否授权分支提交（含确切 add 路径与 commit 哈希，若执行）」「是否授权联网冒烟」三个问题的原文答复；若授权提交，仅 `git -C C:\deepsearch\worktrees\provider-unification add` 白名单 9 个路径（**禁止** `git add -A`/`git add .`，禁止 add research_config.json/.env/证据目录），提交后记录 `git rev-parse HEAD` 与 `git status --short`；不 push、不 merge、不删 worktree，除非用户在答复中另行明确授权。若用户要求修改，回到对应 Step 并在本文件追加修订轮次。最后在主检出的本 workflow 文件勾选 Step 10/11 复选框（inline 模式进度镜像）。
gate: human
verify:
  type: shell
  command: python -c "from pathlib import Path; t=Path(r'C:\deepsearch\experiment_runs\phase1_provider_20261218\phase1_review_decision.md').read_text(encoding='utf-8'); assert 'Phase 1' in t and ('批准' in t or '修改' in t or '暂停' in t or '不批准' in t); assert '提交' in t and ('授权' in t or '不授权' in t or '未授权' in t); print('phase1 decision recorded')"

## 5. 自检记录（编制者已完成）

- 步骤粒度：Step 1–9 为 2–15 分钟可执行单元（Step 2/7 全量测试约 30–60s），Step 10/11 为人工门。
- 无占位符：所有文件路径、符号名、测试函数名、验证命令、白名单、异常类名均已给出；唯一条件分支（settings.py 例外、worktree 分支已存在、基线环境性失败）均写明触发条件与禁止动作。
- 验证覆盖：每个实现步骤都有对应 pytest `-k`/全文件/全量 JUnit 验证；Step 9 脚本化白名单与密钥扫描；Step 10/11 人工门与产物断言。
- 回滚：分支隔离 + 配置仅新增可空键 + 默认 deepseek 行为不变；main 与 origin 零移动；提交需单独授权。
- 本计划不授权任何真实网络请求、真实 API 调用、密钥读取或 Git 提交。
