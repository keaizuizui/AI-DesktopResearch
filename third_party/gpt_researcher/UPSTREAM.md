# GPT Researcher vendored 来源与本地维护说明

本目录是上游 [GPT Researcher](https://github.com/assafelovic/gpt-researcher) 的修改后快照，随项目源码和 wheel 一起分发。运行时不依赖 PyPI `gpt-researcher`，也不允许在 vendored 目录缺失时静默回退到未打补丁的上游包。

## 已确认的来源信息

| 项目 | 记录 |
|---|---|
| 上游仓库 | `assafelovic/gpt-researcher` |
| 相近发布版 | **0.14.8 / 0.15.0** |
| 精确上游版本 | **尚未确认**；不能把本快照标成 0.13.0、0.14.8 或 0.15.0 原包 |
| 精确上游 commit | **未知** |
| 比对结果 | 104 个共同 Python 文件中，86 个与 0.14.8、0.15.0 均逐字节相同；其余共同文件存在本地修改或版本差异 |
| 本地身份 | `gpt_researcher/vendor_manifest.json`，含文件 SHA-256 清单 |
| 0.14.8 wheel SHA-256 | `04023a78cf63eb5666fa9fe298231d68b6920a230605a4bd8c86c00fcba23ad1` |
| 0.15.0 wheel SHA-256 | `d1837da2030b42bb422516dc1a35e5a3e97f63423c73f39e62352b9b91b711d4` |

原先 `gptr_service/requirements.txt` 的 `gpt-researcher>=0.13.0` **不是**本快照版本证据。与 0.13.0 相比，本目录已有 MCP、图片生成、BoCha/DeepSeek、限流器等后续模块，因此不能继续沿用“0.13.0 快照”的说法。

## License 注意事项（分发前必须保留）

- 0.13.0 和 0.14.8 的 PyPI 元数据均写有 `License: MIT`，classifier 也含 MIT。
- 但这两个发布包内实际附带的 `LICENSE` 都是 **Apache License 2.0**；上游 `master` 当前 LICENSE 同样是 Apache-2.0 文本。
- 目前无法仅凭仓库历史判定哪一个才是上游预期的唯一授权口径。

本目录保留从 0.14.8 wheel 中取得的 [LICENSE](LICENSE) 原文，**不删除、不改写**。这不是对上游授权矛盾的法律裁定；正式商业分发前应由权利人/法务确认，必要时向上游核实。根目录的双轨授权不适用于本目录的第三方代码，根 `LICENSE` 第四部分也明确了这一点。

## 运行时来源守卫

`gptr_service/core/vendor_guard.py` 提供两层检查：

1. `validate_vendored_gptr()`：确认实际导入的 `gpt_researcher` 带有 `vendor_manifest.json`；普通 PyPI 上游包没有该清单，会直接报错。源码启动还会确认导入路径就是 `third_party/gpt_researcher/gpt_researcher`，防止被其他 `sys.path` 项遮蔽。
2. `verify_vendor_files()`：校验清单内每个 Python 文件的 SHA-256，并发现未登记的新增 Python 文件。用于发布审计和测试，不在每次任务启动时扫描全部文件。

`gptr_service/requirements.txt` 与 `pyproject.toml` 的基础/GPTR extra 均不声明 `gpt-researcher`，避免额外安装一个可能遮蔽本地补丁的上游发行包。

## 当前本地修改范围

相对相近上游版本，已知包含但不限于：

- DeepSeek Search retriever、默认 `RETRIEVER=deepseek`、任务级结果数传递；
- 首次检索通过 `asyncio.to_thread` 执行，避免同步 requests 阻塞事件循环；
- BeautifulSoup 逐跳 URL 安全校验；
- PDF 解析改用 `pdfplumber`，并保留 `patches/pdfplumber_loader.py`；
- embedding 分块、超时、熔断和词面降级；
- GPTR 服务任务级配置隔离、队列和来源校验；
- 2026-12-15：移除无仓内引用的 `utils/tools.py`（317 行）和 `actions/utils.py` 中无调用的 WebSocket 费用回调链（约 146 行）；`utils/validators.py` 仍被 `utils/llm.py` 使用，**没有删除**；
- 2026-12-15：文档加载、向量库、上下文压缩、图片生成和 scraper 改为按需导入，并保留公开导出的懒加载兼容层。

完整文件差异仍应在确定精确上游 commit 后重新生成。当前 SHA-256 清单用于识别“本发行包是否被意外改动”，不是上游 diff。

## gptr_service 依赖的接口

升级后至少确认：

```python
from gpt_researcher import GPTResearcher

researcher = GPTResearcher(query=..., report_type=..., tone=...)
text = await researcher.conduct_research()
```

以及配置注入：

- `researcher.cfg.smart_llm_model` / `fast_llm_model`
- `smart_llm_provider` / `fast_llm_provider` / `llm_provider`
- `researcher.cfg.openai_api_key` / `openai_api_base`
- `max_search_results_per_query`

## 升级步骤

1. 记录目标上游 tag、commit、发布日期和 wheel SHA-256，不要只写 `>=` 版本范围。
2. 在临时目录解包目标版本，与当前目录逐文件比较，先导出本地补丁 diff。
3. 替换上游代码，逐项回放 DeepSeek、安全、PDF、embedding、运行时隔离和懒加载补丁。
4. 更新 `vendor_manifest.json` 的来源字段并重新生成文件指纹；如新增非 Python 运行时资源，也要纳入清单。
5. 保留 `LICENSE`，核对目标版本的上游许可证及 NOTICE（如有）。
6. 运行：

   ```bash
   python -m pytest -q tests
   python 调研工具/test_engine.py
   python 调研工具/test_regression.py
   python 调研工具/test_guards.py
   python 调研工具/test_audit_fixes.py
   ```

7. 构建 wheel，并在与源码目录隔离的临时环境验证 `gpt_researcher` 来自 wheel，而不是任何预装上游包。
8. 启动 `gptr_service`，确认健康检查、来源守卫和一次小样本研究均通过；记录耗时、素材数、引用支持率和错误日志。

## 版本记录

| 日期 | 上游版本 / commit | 操作 | 验证结果 |
|---|---|---|---|
| 2026-12-15 | 接近 0.14.8 / 0.15.0；精确 commit 未知 | 补来源清单、LICENSE、依赖边界与懒加载；删除无引用 tools.py 与费用回调链 | 350 项 pytest、guards 11/11、综合回归 22/22、引擎 9/9；独立 wheel 安装后 109 个文件指纹校验及 `gptr_service.main` 导入通过 |
