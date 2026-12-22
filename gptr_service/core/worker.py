#!/usr/bin/env python3
"""
GPT-Researcher 工作器 - 实际执行研究任务
"""
import asyncio
import contextlib
import json
import os
import time
import warnings
import logging
from typing import Optional

try:
    from shared.observability.search_trace import scrub_secret_text
except Exception:  # pragma: no cover - 服务独立部署时回退到等价擦洗
    import re as _re

    _SECRET_PATTERNS = (
        _re.compile(r"sk-[A-Za-z0-9]{20,}", _re.IGNORECASE),
        _re.compile(r"Bearer\s+[A-Za-z0-9._\-]{20,}", _re.IGNORECASE),
    )

    def scrub_secret_text(value):
        text = "" if value is None else str(value)
        for pattern in _SECRET_PATTERNS:
            text = pattern.sub("***REDACTED***", text)
        return text

if __package__ and __package__.split(".")[0] == "gptr_service":
    from .queue import ResearchTask, TaskStatus
    from ..config.settings import config, validate_task_llm_config
else:  # python main.py / uvicorn main:app（服务目录在 sys.path）
    from core.queue import ResearchTask, TaskStatus
    from config.settings import config, validate_task_llm_config


# 搜索 Provider → 该 retriever 读取的密钥环境变量。
# 未知 provider 不做映射，避免把一个厂商的 Key 串写到另一个厂商的变量。
SEARCH_KEY_ENV_BY_PROVIDER = {
    "deepseek": "DEEPSEEK_API_KEY",
    "bocha": "BOCHA_API_KEY",
}


def search_key_env_name(provider: Optional[str]) -> Optional[str]:
    """返回 provider 对应的搜索密钥环境变量名；未知 provider 返回 None。"""
    return SEARCH_KEY_ENV_BY_PROVIDER.get(str(provider or "").strip().lower())


# GPTR 的 Config 是每个 GPTResearcher 实例独立构造的；不同任务需要不同研究
# 参数时，直接覆盖实例 researcher.cfg 属性，避免改全局 env 造成任务间串号。
# 服务端启动 env（MAX_ITERATIONS 等）仍作为未传任务参数时的默认值。
RESEARCH_PARAM_LIMITS = (
    ("max_iterations", 1, 100),
    ("max_subtopics", 1, 20),
    ("deep_research_breadth", 1, 20),
    ("deep_research_depth", 1, 10),
    ("deep_research_concurrency", 1, 20),
    ("total_words", 500, 6000),
)
RESEARCH_FLOAT_PARAM_LIMITS = (("temperature", 0.0, 2.0),)
RESEARCH_ENUM_PARAMS = {"reasoning_effort": ("none", "low", "medium", "high")}

# GPTR ReportType 合法值（gpt_researcher/utils/enum.py）
REPORT_TYPE_VALUES = (
    "research_report", "resource_report", "outline_report", "custom_report",
    "detailed_report", "subtopic_report", "deep",
)
REPORT_TYPE_ALIASES = {
    "research": "research_report",
    "研究报告": "research_report",
    "resource": "resource_report",
    "资源报告": "resource_report",
    "信源报告": "resource_report",
    "outline": "outline_report",
    "大纲报告": "outline_report",
    "custom": "custom_report",
    "detailed": "detailed_report",
    "详细报告": "detailed_report",
    "subtopic": "subtopic_report",
    "deep_report": "deep",
    "deep_research": "deep",
    "深度报告": "deep",
    "深度研究": "deep",
}

# GPTR Tone 枚举名（gpt_researcher/utils/enum.py）
TONE_NAMES = (
    "Objective", "Formal", "Analytical", "Persuasive", "Informative",
    "Explanatory", "Descriptive", "Critical", "Comparative", "Speculative",
    "Reflective", "Narrative", "Humorous", "Optimistic", "Pessimistic",
    "Simple", "Casual",
)
TONE_ALIASES = {
    "客观": "Objective", "中立": "Objective",
    "理性": "Analytical", "分析": "Analytical", "分析型": "Analytical",
    "正式": "Formal", "学术": "Formal",
    "说服": "Persuasive", "劝服": "Persuasive",
    "信息": "Informative", "信息型": "Informative",
    "解释": "Explanatory", "说明": "Explanatory",
    "描述": "Descriptive", "描述性": "Descriptive",
    "批判": "Critical", "批评": "Critical",
    "比较": "Comparative", "对比": "Comparative",
    "推测": "Speculative", "思辨": "Speculative",
    "反思": "Reflective",
    "叙事": "Narrative", "故事": "Narrative",
    "幽默": "Humorous", "轻松": "Humorous",
    "乐观": "Optimistic",
    "悲观": "Pessimistic",
    "简单": "Simple", "通俗": "Simple",
    "随意": "Casual", "口语": "Casual",
}


def normalize_report_type(value) -> str:
    """把任务报告类型归一化为 GPTR ReportType 合法值；未知值回退 research_report。"""
    raw = str(value or "").strip()
    lowered = raw.lower()
    if lowered in REPORT_TYPE_VALUES:
        return lowered
    mapped = REPORT_TYPE_ALIASES.get(raw) or REPORT_TYPE_ALIASES.get(lowered)
    return mapped or "research_report"


def normalize_tone(value):
    """把任务语气归一化为 GPTR Tone 枚举；枚举不可导入时返回规范名称字符串。"""
    if value is not None and value.__class__.__name__ == "Tone":
        return value
    raw = str(value or "").strip()
    name = TONE_ALIASES.get(raw, raw)
    for candidate in TONE_NAMES:
        if name.lower() == candidate.lower() or name.lower().startswith(candidate.lower() + " ("):
            name = candidate
            break
    else:
        name = "Objective"
    try:
        from gpt_researcher.utils.enum import Tone
        return Tone[name]
    except Exception:
        return name


def remaining_task_budget(task, started_at: float) -> Optional[float]:
    """返回外层任务剩余执行预算（秒）；无超时限制返回 None。"""
    try:
        timeout = float(getattr(task, "timeout", None) or config.service.task_timeout or 600)
    except (TypeError, ValueError):
        timeout = 600.0
    if timeout <= 0:
        return None
    return timeout - max(0.0, time.monotonic() - started_at)


def research_param_overrides(task_config: dict) -> dict:
    """从任务 config 提取合法的 GPTR 研究参数（实例级覆盖，非法值忽略）。"""
    overrides = {}
    task_config = task_config or {}
    for attr, low, high in RESEARCH_PARAM_LIMITS:
        value = task_config.get(attr)
        if value is None or isinstance(value, bool):
            continue
        try:
            ivalue = int(value)
        except (TypeError, ValueError):
            continue
        if low <= ivalue <= high:
            overrides[attr] = ivalue
    for attr, low, high in RESEARCH_FLOAT_PARAM_LIMITS:
        value = task_config.get(attr)
        if value is None or isinstance(value, bool):
            continue
        try:
            fvalue = float(value)
        except (TypeError, ValueError):
            continue
        if low <= fvalue <= high:
            overrides[attr] = fvalue
    for attr, allowed in RESEARCH_ENUM_PARAMS.items():
        value = task_config.get(attr)
        if value is None:
            continue
        text = str(value).strip().lower()
        if text in allowed:
            overrides[attr] = text
    return overrides


class GPTRWorker:
    """
    GPT-Researcher 执行器
    封装 gpt-researcher 包的调用，处理超时、异常、进度上报
    """
    
    def __init__(self):
        self.logger = logging.getLogger("gptr_worker")
        # GPTR/LLM/检索客户端会延迟读取进程环境变量。此锁把“应用任务配置 +
        # 创建 researcher + 整个研究过程”串行化，避免不同任务的 Key/BaseURL/
        # RETRIEVER 在同一进程内串用。这不是多租户隔离，代价是执行吞吐降为 1。
        self._execution_lock = asyncio.Lock()
        self._patch_json()
        self._suppress_warnings()
    
    def _patch_json(self):
        """补丁修复 json.dumps 中的 developer 角色问题。

        只在序列化副本上改 role，不修改调用方字典，避免副作用外溢。
        """
        import json as _json
        if getattr(_json.dumps, "_gptr_developer_role_patch", False):
            return
        _orig_json_dumps = _json.dumps
        
        def _normalized(obj):
            if isinstance(obj, dict):
                new_obj = {k: _normalized(v) for k, v in obj.items()}
                messages = new_obj.get('messages')
                if isinstance(messages, list):
                    new_obj['messages'] = [
                        {**msg, 'role': 'system'}
                        if isinstance(msg, dict) and msg.get('role') == 'developer'
                        else msg
                        for msg in messages
                    ]
                return new_obj
            if isinstance(obj, list):
                return [_normalized(item) for item in obj]
            return obj
        
        def _patched_json_dumps(obj, *args, **kwargs):
            return _orig_json_dumps(_normalized(obj), *args, **kwargs)
        
        _patched_json_dumps._gptr_developer_role_patch = True
        _patched_json_dumps._gptr_original_json_dumps = _orig_json_dumps
        _json.dumps = _patched_json_dumps
    
    def _suppress_warnings(self):
        """抑制 GPT-Researcher 的噪音日志；GPTR_LOG_LEVEL=INFO 可打开诊断日志。"""
        import os
        level_name = os.getenv("GPTR_LOG_LEVEL", "ERROR").upper()
        level = getattr(logging, level_name, logging.ERROR)
        logging.getLogger("gpt_researcher").setLevel(level)
        logging.getLogger("bs4").setLevel(logging.ERROR)
        try:
            from bs4 import XMLParsedAsHTMLWarning
            warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
        except ImportError:
            pass
    
    def _mock_langchain_mcp(self):
        """Mock langchain_mcp_adapters 避免导入错误"""
        from unittest.mock import MagicMock
        import sys
        if 'langchain_mcp_adapters' not in sys.modules:
            sys.modules['langchain_mcp_adapters'] = MagicMock()
            sys.modules['langchain_mcp_adapters.client'] = MagicMock()
    
    @contextlib.contextmanager
    def _task_environment(self, task_config: dict):
        """在执行锁内临时注入任务环境，退出（含异常/取消）后完整恢复。"""
        previous = dict(os.environ)
        try:
            config.apply_to_env()
            overrides = {}

            if task_config.get("search_provider"):
                overrides["RETRIEVER"] = str(task_config["search_provider"])
                overrides["SEARCH_PROVIDER"] = str(task_config["search_provider"])

            api_key = task_config.get("llm_api_key")
            base_url = task_config.get("llm_base_url")
            if api_key:
                overrides["OPENAI_API_KEY"] = str(api_key)
            if base_url:
                overrides["OPENAI_BASE_URL"] = str(base_url)
                overrides["OPENAI_API_BASE"] = str(base_url)

            # 搜索 Key 独立：未传时保留全局搜索 Key，绝不用 LLM Key 覆盖。
            # 按最终 provider 写入对应环境变量（bocha→BOCHA_API_KEY）；
            # 未知 provider 不映射，避免跨厂商凭据串写。
            provider_name = str(
                task_config.get("search_provider")
                or os.environ.get("SEARCH_PROVIDER")
                or "deepseek"
            ).strip().lower()
            search_key = task_config.get("search_api_key")
            key_env = search_key_env_name(provider_name)
            if search_key and key_env:
                overrides[key_env] = str(search_key)

            max_results = task_config.get("max_search_results")
            if max_results is not None:
                max_results = max(1, int(max_results))
                overrides["MAX_SEARCH_RESULTS_PER_QUERY"] = str(max_results)

            language = task_config.get("language")
            if language:
                overrides["LANGUAGE"] = str(language)

            os.environ.update(overrides)
            yield
        finally:
            os.environ.clear()
            os.environ.update(previous)

    def _apply_config(self, task_config: dict):
        """兼容旧调用：只应用任务覆盖，不负责恢复；新执行路径使用上下文。"""
        config.apply_to_env()
        if task_config.get("search_provider"):
            os.environ["RETRIEVER"] = str(task_config["search_provider"])
            os.environ["SEARCH_PROVIDER"] = str(task_config["search_provider"])
        if task_config.get("llm_api_key"):
            os.environ["OPENAI_API_KEY"] = str(task_config["llm_api_key"])
        if task_config.get("llm_base_url"):
            os.environ["OPENAI_BASE_URL"] = str(task_config["llm_base_url"])
            os.environ["OPENAI_API_BASE"] = str(task_config["llm_base_url"])
        provider_name = str(
            task_config.get("search_provider")
            or os.environ.get("SEARCH_PROVIDER")
            or "deepseek"
        ).strip().lower()
        if task_config.get("search_api_key"):
            key_env = search_key_env_name(provider_name)
            if key_env:
                os.environ[key_env] = str(task_config["search_api_key"])
        if task_config.get("max_search_results") is not None:
            value = max(1, int(task_config["max_search_results"]))
            os.environ["MAX_SEARCH_RESULTS_PER_QUERY"] = str(value)

    async def execute_unlocked(self, task: ResearchTask) -> str:
        """调用方持有 _execution_lock，且已完成 started/执行超时计时。"""
        return await self._execute(task)

    async def execute(self, task: ResearchTask) -> str:
        """串行执行含进程环境修改的完整研究过程。

        独立调用（非 queue observer）也遵守同一隔离原则：超时/取消只改变
        任务状态，不直接取消仍可能阻塞在 to_thread 中的底层执行；必须等
        _execute 退出并由其上下文管理器恢复环境后，才释放执行锁。
        """
        async with self._execution_lock:
            validate_task_llm_config(task.config)
            task.status = TaskStatus.RUNNING
            if task.started_at is None:
                import time
                task.started_at = time.time()
            timeout = float(task.timeout or config.service.task_timeout or 600)
            actual = asyncio.create_task(self._execute(task))
            timed_out = False
            cancelled = False
            try:
                if timeout > 0:
                    await asyncio.wait_for(asyncio.shield(actual), timeout=timeout)
                else:
                    await asyncio.shield(actual)
            except asyncio.TimeoutError:
                timed_out = True
                task.status = TaskStatus.TIMEOUT
                task.error = "Task execution timeout"
            except asyncio.CancelledError:
                cancelled = True
                task.status = TaskStatus.CANCELLED
                task.error = "Task was cancelled"
            except Exception:
                # 让 actual 结束并消费异常，最后由 actual.result() 原样抛出。
                pass

            # observer 被取消/超时不影响 actual；重复取消也不能提前离开。
            while not actual.done():
                try:
                    await asyncio.shield(actual)
                except asyncio.CancelledError:
                    continue
                except Exception:
                    break
            try:
                actual.exception()
            except (asyncio.CancelledError, Exception):
                pass

            if cancelled:
                raise asyncio.CancelledError()
            if timed_out:
                raise asyncio.TimeoutError("Task execution timeout")
            return actual.result()

    async def _execute(self, task: ResearchTask) -> str:
        """
        执行研究任务（调用方必须持有 _execution_lock）

        Args:
            task: 研究任务对象

        Returns:
            研究报告文本
        """
        self.logger.info(f"[Task {task.task_id}] 开始执行")
        started_at = time.monotonic()
        self._mock_langchain_mcp()

        # 从导入、构造到整个研究过程都使用同一任务环境；锁保证进程内不串号。
        with self._task_environment(task.config):
            from gpt_researcher import GPTResearcher

            normalized_report_type = normalize_report_type(task.report_type)
            researcher = GPTResearcher(
                query=task.query,
                report_type=normalized_report_type,
                report_format=str(
                    task.config.get("report_format")
                    or getattr(task, "report_format", "")
                    or "markdown"
                ),
                report_source=str(
                    task.config.get("report_source")
                    or getattr(task, "report_source", "")
                    or "web"
                ),
                tone=normalize_tone(task.tone),
            )

            if hasattr(researcher, 'cfg') and researcher.cfg is not None:
                cfg = researcher.cfg
                cfg.smart_llm_model = task.config.get("smart_model", config.llm.smart_model)
                cfg.fast_llm_model = task.config.get("fast_model", config.llm.fast_model)
                cfg.strategic_llm_model = task.config.get(
                    "strategic_model", config.llm.strategic_model)
                cfg.smart_llm_provider = "openai"
                cfg.fast_llm_provider = "openai"
                cfg.strategic_llm_provider = "openai"
                cfg.llm_provider = "openai"

                api_key = task.config.get("llm_api_key", config.llm.api_key)
                base_url = task.config.get("llm_base_url", config.llm.base_url)
                if api_key:
                    cfg.openai_api_key = api_key
                if base_url:
                    cfg.openai_api_base = base_url

                max_results = task.config.get("max_search_results")
                if max_results is not None:
                    cfg.max_search_results_per_query = max(1, int(max_results))

            # 任务级研究参数：覆盖实例 cfg，避免不同任务互相污染全局 env。
            params = research_param_overrides(task.config)
            if params:
                if hasattr(researcher, 'cfg') and researcher.cfg is not None:
                    for attr, value in params.items():
                        setattr(researcher.cfg, attr, value)
                if "max_subtopics" in params and hasattr(researcher, "max_subtopics"):
                    researcher.max_subtopics = params["max_subtopics"]
                deep_researcher = getattr(researcher, "deep_researcher", None)
                if deep_researcher is not None:
                    if "deep_research_breadth" in params:
                        deep_researcher.breadth = params["deep_research_breadth"]
                    if "deep_research_depth" in params:
                        deep_researcher.depth = params["deep_research_depth"]
                    if "deep_research_concurrency" in params:
                        deep_researcher.concurrency_limit = params["deep_research_concurrency"]

            task.stage = "researching"
            task.progress = 10

            try:
                # 执行超时由 queue/worker 外层统一计时，避免重复 wait_for。
                report = await researcher.conduct_research()
                text = report if isinstance(report, str) else (
                    json.dumps(report, ensure_ascii=False) if report else ""
                )
                generated_report = False
                # [GPTR骨架] 仅严格 is True 生效：报告进 artifacts 时 result 保持上下文。
                report_in_artifacts = task.config.get("report_in_artifacts") is True
                artifact_report_text = ""
                report_chars = 0
                report_error = None
                # [GPTR信源评估] 同会话额外生成 resource_report（共享研究上下文，仅多一次写作）。
                resource_report_enabled = task.config.get("resource_report_enabled") is True
                resource_report_text = ""
                resource_report_error = None
                min_chars = int(getattr(config.service, "min_report_chars", 200) or 200)
                if task.config.get("write_report") is True:
                    writer = getattr(researcher, "write_report", None)
                    if callable(writer):
                        timeout_sec = task.config.get("report_timeout_sec")
                        if (
                            isinstance(timeout_sec, bool)
                            or not isinstance(timeout_sec, int)
                            or not (1 <= timeout_sec <= 600)
                        ):
                            timeout_sec = None
                        write_kwargs = {}
                        if normalized_report_type == "custom_report":
                            raw_custom_prompt = task.config.get("custom_prompt")
                            if raw_custom_prompt in (None, ""):
                                raw_custom_prompt = getattr(task, "custom_prompt", "")
                            custom_prompt = scrub_secret_text(raw_custom_prompt).strip()[:2000]
                            if custom_prompt:
                                write_kwargs["custom_prompt"] = custom_prompt
                        try:
                            if timeout_sec:
                                written = await asyncio.wait_for(
                                    writer(**write_kwargs), timeout=float(timeout_sec))
                            else:
                                written = await writer(**write_kwargs)
                            written_text = written if isinstance(written, str) else ""
                            if written_text.strip():
                                scrubbed = scrub_secret_text(written_text)
                                if report_in_artifacts:
                                    # 骨架模式：报告过短按 empty 处理，result 保持上下文。
                                    if len(scrubbed.strip()) >= 300:
                                        artifact_report_text = scrubbed
                                        report_chars = len(scrubbed)
                                        generated_report = True
                                    else:
                                        report_error = "empty"
                                        self.logger.warning(
                                            f"[Task {task.task_id}] write_report 报告过短，回退研究上下文")
                                else:
                                    if len(written_text.strip()) >= min_chars:
                                        text = written_text
                                        report_chars = len(written_text)
                                        generated_report = True
                                    else:
                                        report_error = "short"
                                        self.logger.warning(
                                            f"[Task {task.task_id}] write_report 报告过短"
                                            f"（{len(written_text.strip())} < {min_chars} 字符），"
                                            "回退研究上下文")
                            else:
                                report_error = "empty"
                                self.logger.warning(
                                    f"[Task {task.task_id}] write_report 返回空文本，回退研究上下文")
                        except asyncio.TimeoutError:
                            report_error = "timeout"
                            self.logger.warning(
                                f"[Task {task.task_id}] write_report 超时，回退研究上下文")
                        except asyncio.CancelledError:
                            raise
                        except Exception:
                            report_error = "error"
                            self.logger.warning(
                                f"[Task {task.task_id}] write_report 失败，回退研究上下文",
                                exc_info=True)
                    else:
                        report_error = "error"
                        self.logger.warning(
                            f"[Task {task.task_id}] 当前 researcher 不支持 write_report，回退研究上下文")
                # [GPTR信源评估] 同会话额外生成 resource_report：主类型即资源报告时复用；
                # 否则临时切换 report_type 后写一次，不改变主报告/result 形态，失败不影响主流程。
                if resource_report_enabled:
                    reuse_main = False
                    if normalized_report_type == "resource_report":
                        if artifact_report_text:
                            resource_report_text = artifact_report_text
                            reuse_main = True
                        elif generated_report and len(text.strip()) >= 300:
                            resource_report_text = scrub_secret_text(text)
                            reuse_main = True
                    if not reuse_main:
                        writer = getattr(researcher, "write_report", None)
                        report_generator = getattr(researcher, "report_generator", None)
                        research_params = getattr(report_generator, "research_params", None)
                        remaining = remaining_task_budget(task, started_at)
                        if remaining is not None and remaining < 15.0:
                            resource_report_error = "budget"
                            self.logger.warning(
                                f"[Task {task.task_id}] 任务剩余预算不足（{remaining:.1f}s），跳过信源评估")
                        elif callable(writer) and isinstance(research_params, dict):
                            resource_words = task.config.get("resource_report_total_words")
                            if (
                                isinstance(resource_words, bool)
                                or not isinstance(resource_words, int)
                                or not (300 <= resource_words <= 3000)
                            ):
                                resource_words = 1200
                            resource_timeout = task.config.get("resource_report_timeout_sec")
                            if (
                                isinstance(resource_timeout, bool)
                                or not isinstance(resource_timeout, int)
                                or not (1 <= resource_timeout <= 600)
                            ):
                                fallback_timeout = task.config.get("report_timeout_sec")
                                resource_timeout = (
                                    fallback_timeout
                                    if isinstance(fallback_timeout, int)
                                    and not isinstance(fallback_timeout, bool)
                                    and 1 <= fallback_timeout <= 600
                                    else 120
                                )
                            if remaining is not None:
                                # 可选评估不得把已成功的任务拖成 TIMEOUT：预留收尾时间。
                                resource_timeout = max(
                                    1, min(resource_timeout, int(remaining - 10)))
                            previous_report_type = research_params.get("report_type")
                            previous_researcher_type = getattr(researcher, "report_type", None)
                            researcher_cfg = getattr(researcher, "cfg", None)
                            previous_total_words = (
                                getattr(researcher_cfg, "total_words", None)
                                if researcher_cfg is not None else None
                            )
                            try:
                                research_params["report_type"] = "resource_report"
                                # 同步实例属性，保证任何读取 researcher.report_type 的路径也选中资源报告 prompt。
                                try:
                                    researcher.report_type = "resource_report"
                                except Exception:
                                    pass
                                if researcher_cfg is not None:
                                    researcher_cfg.total_words = resource_words
                                written = await asyncio.wait_for(
                                    writer(), timeout=float(resource_timeout))
                                written_text = written if isinstance(written, str) else ""
                                scrubbed_resource = scrub_secret_text(written_text)
                                if len(scrubbed_resource.strip()) >= 300:
                                    resource_report_text = scrubbed_resource
                                else:
                                    resource_report_error = "empty"
                                    self.logger.warning(
                                        f"[Task {task.task_id}] resource_report 过短/为空，跳过信源评估")
                            except asyncio.TimeoutError:
                                resource_report_error = "timeout"
                                self.logger.warning(
                                    f"[Task {task.task_id}] resource_report 生成超时，跳过信源评估")
                            except asyncio.CancelledError:
                                raise
                            except Exception:
                                resource_report_error = "error"
                                self.logger.warning(
                                    f"[Task {task.task_id}] resource_report 生成失败，跳过信源评估",
                                    exc_info=True)
                            finally:
                                research_params["report_type"] = previous_report_type
                                if previous_researcher_type is not None:
                                    try:
                                        researcher.report_type = previous_researcher_type
                                    except Exception:
                                        pass
                                if researcher_cfg is not None:
                                    researcher_cfg.total_words = previous_total_words
                        else:
                            resource_report_error = "unsupported"
                            self.logger.warning(
                                f"[Task {task.task_id}] 当前 researcher 不支持同会话生成 resource_report")
                if len(text.strip()) < min_chars:
                    raise RuntimeError(f"GPTR 返回空上下文（{len(text.strip())} 字符），按失败处理")
                if (task.config.get("return_artifacts") is True
                        or report_in_artifacts
                        or resource_report_enabled):
                    try:
                        visited_urls = []
                        raw_visited = getattr(researcher, "visited_urls", None)
                        if isinstance(raw_visited, (list, tuple, set)):
                            # [Phase6 P3] API 侧 artifacts 同样擦洗 URL 中的密钥/令牌。
                            visited_urls = list(dict.fromkeys(
                                scrub_secret_text(str(url).strip())
                                for url in raw_visited if str(url).strip()))
                        cost = None
                        get_costs = getattr(researcher, "get_costs", None)
                        if callable(get_costs):
                            try:
                                cost = get_costs()
                            except Exception:
                                cost = None
                        if (
                            isinstance(cost, (int, float))
                            and not isinstance(cost, bool)
                            and cost > 0
                        ):
                            usage = {
                                "status": "reported",
                                "estimated_cost": float(cost),
                                "currency": "USD",
                            }
                        else:
                            usage = {"status": "not_recorded"}
                        meta = {
                            "agent": str(getattr(researcher, "agent", "") or ""),
                            "role": str(getattr(researcher, "role", "") or ""),
                            "elapsed_seconds": round(time.monotonic() - started_at, 3),
                            "report_generated": generated_report,
                            "report_chars": report_chars,
                        }
                        if report_error:
                            meta["report_error"] = report_error
                        if resource_report_enabled:
                            meta["resource_report_generated"] = bool(resource_report_text)
                            meta["resource_report_chars"] = len(resource_report_text)
                            if resource_report_error:
                                meta["resource_report_error"] = resource_report_error
                        sub_queries = getattr(researcher, "sub_queries", None)
                        if isinstance(sub_queries, (list, tuple)):
                            meta["sub_queries"] = [
                                str(q) for q in sub_queries if str(q).strip()]
                        artifacts = {
                            "schema": "gptr_tail.v1",
                            "visited_urls": visited_urls,
                            "usage": usage,
                            "meta": meta,
                        }
                        if artifact_report_text:
                            artifacts["report_text"] = artifact_report_text
                        if resource_report_text:
                            artifacts["resource_report_text"] = resource_report_text
                        task.artifacts = artifacts
                    except Exception:
                        # 只读收集失败不得影响研究主流程。
                        task.artifacts = None
                        self.logger.debug("artifacts 收集失败，已降级为 None", exc_info=True)
                task.progress = 100
                task.stage = "completed"
                self.logger.info(f"[Task {task.task_id}] 完成（{len(text)} 字符）")
                return text
            except asyncio.TimeoutError:
                self.logger.error(f"[Task {task.task_id}] 研究执行超时")
                raise
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.logger.exception(f"[Task {task.task_id}] 失败: {e}")
                raise
    
    async def execute_with_progress(self, task: ResearchTask, progress_callback) -> str:
        """
        执行研究任务，带进度回调
        
        Args:
            task: 研究任务对象
            progress_callback: 进度回调函数 (progress: int, stage: str) -> None
            
        Returns:
            研究报告文本
        """
        # 由于 GPT-Researcher 本身不支持进度回调，这里模拟进度
        # 实际进度需要通过 monkey-patch 或修改 GPT-Researcher 源码实现
        
        progress_callback(5, "initializing")
        
        try:
            report = await self.execute(task)
            progress_callback(100, "completed")
            return report
        except Exception as e:
            progress_callback(0, f"error: {e}")
            raise


# 全局 worker 实例
worker = GPTRWorker()
