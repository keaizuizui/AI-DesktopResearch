#!/usr/bin/env python3
"""
GPT-Researcher Service 统一配置管理（移除Tavily）
"""
import ipaddress
import os
from pathlib import Path
from urllib.parse import urlsplit
from typing import Dict, Any, Optional, Union
from dataclasses import dataclass, field


class TaskCredentialError(ValueError):
    """任务试图让服务端凭据发送到未受信任的 LLM 端点。"""


def _normalize_base_url(value: str) -> str:
    raw = (value or "").strip()
    parsed = urlsplit(raw)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise TaskCredentialError("llm_base_url 必须是有效的 http(s) URL")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise TaskCredentialError("llm_base_url 不得包含用户信息、查询参数或片段")
    host = parsed.hostname.lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = parsed.port
    default_port = (parsed.scheme == "http" and port == 80) or (
        parsed.scheme == "https" and port == 443
    )
    netloc = host if port is None or default_port else f"{host}:{port}"
    path = parsed.path.rstrip("/")
    return f"{parsed.scheme.lower()}://{netloc}{path}"


def _is_loopback_host(host: str) -> bool:
    host = (host or "").strip("[]").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def validate_task_llm_config(task_config: Optional[Dict[str, Any]]) -> None:
    """未显式携带 Key 的任务只能把全局 Key 发往受信任端点。"""
    task_config = task_config or {}
    base_url = task_config.get("llm_base_url")
    explicit_key = bool((task_config.get("llm_api_key") or "").strip())
    if not base_url or explicit_key:
        return

    requested = _normalize_base_url(str(base_url))
    requested_parts = urlsplit(requested)
    trusted_urls = [config.llm.base_url, *getattr(config.llm, "allowed_base_urls", [])]
    for trusted in trusted_urls:
        if not trusted:
            continue
        normalized = _normalize_base_url(trusted)
        if requested == normalized or requested.startswith(normalized + "/"):
            return
    if getattr(config.llm, "allow_loopback_base_urls", False) and _is_loopback_host(
        requested_parts.hostname or ""
    ):
        return
    raise TaskCredentialError(
        "自定义 llm_base_url 不受信任；使用服务端 OPENAI_API_KEY 时仅允许全局可信地址"
        "（或 GPTR_LLM_ALLOWED_BASE_URLS / GPTR_LLM_ALLOW_LOOPBACK 明确放行的地址），"
        "如确需使用该地址，请在任务 config 中显式提供 llm_api_key"
    )


@dataclass
class LLMConfig:
    """LLM 配置"""
    api_key: str = ""
    base_url: str = "https://api.deepseek.com"
    provider: str = "openai"
    smart_model: str = "deepseek-flash"
    fast_model: str = "deepseek-flash"
    strategic_model: str = "deepseek-flash"
    temperature: float = 0.7
    # 额外允许复用服务端 Key 的端点；全局 base_url 始终隐含可信。
    allowed_base_urls: list = field(default_factory=list)
    allow_loopback_base_urls: bool = False


@dataclass
class SearchConfig:
    """搜索配置（DeepSeek 官方 Search API）"""
    provider: str = "deepseek"
    deepseek_api_key: str = ""
    deepseek_endpoint: str = "https://api.deepseek.com/v1/tools/search"
    # 兼容旧部署：仅在显式开关下允许全局 LLM Key 兼作搜索 Key。
    deepseek_fallback_to_llm: bool = False
    max_results_per_query: int = 10
    max_scraper_workers: int = 15


@dataclass
class OllamaConfig:
    """本地 Ollama 配置"""
    host: str = "http://localhost:11434"
    model: str = "EntropyYue/jina-embeddings-v2-base-zh"
    enabled: bool = True  # 关闭后压缩改用词面筛选，不再调用 embedding
    embed_max_chunks: int = 20  # 每个子查询参与 embedding 精排的候选块上限


@dataclass
class ServiceConfig:
    """服务运行配置"""
    host: str = "127.0.0.1"
    port: int = 8000
    max_concurrent_tasks: int = 3
    max_pending_tasks: int = 100
    max_batch_tasks: int = 20
    task_timeout: int = 600
    queue_timeout: int = 1800
    keepalive_interval: int = 30
    log_level: str = "INFO"
    min_report_chars: int = 200  # 报告最少字符数，低于此值视为空上下文


_MANAGED_ENV_KEYS = {
    "OPENAI_API_KEY", "LLM_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_BASE", "LLM_BASE_URL",
    "SMART_LLM", "SMART_LLM_MODEL", "FAST_LLM", "FAST_LLM_MODEL",
    "STRATEGIC_LLM", "LLM_PROVIDER", "TEMPERATURE",
    "DEEPSEEK_API_KEY", "GPTR_DEEPSEEK_FALLBACK_TO_LLM",
    "SEARCH_PROVIDER", "RETRIEVER", "DEEPSEEK_SEARCH_ENDPOINT",
    "MAX_SEARCH_RESULTS_PER_QUERY", "MAX_SCRAPER_WORKERS", "MAX_ITERATIONS",
    "MAX_SUBTOPICS", "DEEP_RESEARCH_BREADTH", "DEEP_RESEARCH_DEPTH",
    "DEEP_RESEARCH_CONCURRENCY",
    "SERVICE_HOST", "GPTR_HOST", "SERVICE_PORT", "GPTR_PORT",
    "MAX_CONCURRENT_TASKS", "GPTR_MAX_PENDING_TASKS", "GPTR_MAX_BATCH_TASKS",
    "GPTR_QUEUE_TIMEOUT", "GPTR_LLM_ALLOWED_BASE_URLS", "GPTR_LLM_ALLOW_LOOPBACK",
    "OLLAMA_BASE_URL", "OLLAMA_HOST", "OLLAMA_MODEL", "OLLAMA_ENABLED",
    "GPTR_DISABLE_EMBEDDING", "EMBED_MAX_CHUNKS", "EMBEDDING", "LANGUAGE", "REPORT_TYPE",
    "REPORT_TONE", "DOC_PATH",
}


class ConfigManager:
    """配置管理器 - 单例模式"""
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self.llm = LLMConfig()
        self.search = SearchConfig()
        self.ollama = OllamaConfig()
        self.service = ServiceConfig()
        self._startup_env: Optional[Dict[str, str]] = None
        self._embedding_probe_disabled = False
        self._initialized = True

    @staticmethod
    def _load_dotenv_values(path: Optional[Union[str, Path]]) -> Dict[str, str]:
        if not path:
            return {}
        try:
            from dotenv import dotenv_values
        except ImportError:
            return {}
        return {
            key: value for key, value in dotenv_values(str(path)).items()
            if value is not None
        }

    def capture_startup_env(self, env_file: Optional[Union[str, Path]] = None):
        """固定独立启动环境：进程启动变量优先，其次服务 .env 文件。

        快照不引用 os.environ；之后任务对 os.environ 的临时修改不会进入 reload。
        """
        file_values = self._load_dotenv_values(env_file)
        snapshot = dict(file_values)
        # 只在确有启动进程环境时覆盖 .env；capture 发生在任何任务执行之前。
        snapshot.update({key: value for key, value in os.environ.items() if value is not None})
        self._startup_env = snapshot
        return snapshot

    def reload_from_startup(self):
        """丢弃任务污染，从启动快照重新构建配置和受管环境。"""
        if self._startup_env is None:
            self.capture_startup_env()
        saved = dict(os.environ)
        current = {}
        applied_keys = set()
        try:
            os.environ.clear()
            os.environ.update(self._startup_env or {})
            self.from_env()
            self.apply_to_env()
            current = dict(os.environ)
            applied_keys = set(self.to_env_dict())
        finally:
            # 非受管变量原样保留；受管变量只能来自启动快照或本次明确生成的值，
            # 从而删除任务临时添加、但启动环境中不存在的键。
            os.environ.clear()
            os.environ.update({
                key: value for key, value in saved.items()
                if key not in _MANAGED_ENV_KEYS
            })
            os.environ.update({
                key: value for key, value in (self._startup_env or {}).items()
                if key in _MANAGED_ENV_KEYS
            })
            os.environ.update({
                key: value for key, value in current.items()
                if key in applied_keys
            })

    def from_dict(self, cfg: Dict[str, Any]):
        llm_cfg = cfg.get("llm", {})
        self.llm.api_key = llm_cfg.get("api_key", self.llm.api_key)
        self.llm.base_url = llm_cfg.get("base_url", self.llm.base_url)
        self.llm.smart_model = llm_cfg.get("smart_model", self.llm.smart_model)
        self.llm.fast_model = llm_cfg.get("fast_model", self.llm.fast_model)
        self.llm.strategic_model = llm_cfg.get(
            "strategic_model", self.llm.strategic_model)
        self.llm.temperature = llm_cfg.get("temperature", self.llm.temperature)

        search_cfg = cfg.get("search", {})
        self.search.provider = search_cfg.get("provider", self.search.provider)
        self.search.deepseek_api_key = search_cfg.get("deepseek_api_key", self.search.deepseek_api_key)
        self.search.deepseek_endpoint = search_cfg.get("deepseek_endpoint", self.search.deepseek_endpoint)

        ollama_cfg = cfg.get("ollama", {})
        self.ollama.host = ollama_cfg.get("host", self.ollama.host)
        self.ollama.model = ollama_cfg.get("model", self.ollama.model)
        self.ollama.enabled = ollama_cfg.get("enabled", self.ollama.enabled)

        svc_cfg = cfg.get("service", {})
        self.service.host = svc_cfg.get("host", self.service.host)
        self.service.port = svc_cfg.get("port", self.service.port)
        self.service.max_concurrent_tasks = svc_cfg.get("max_concurrent_tasks", self.service.max_concurrent_tasks)
        self.service.max_pending_tasks = svc_cfg.get("max_pending_tasks", self.service.max_pending_tasks)
        self.service.max_batch_tasks = svc_cfg.get("max_batch_tasks", self.service.max_batch_tasks)
        self.service.task_timeout = svc_cfg.get("task_timeout", self.service.task_timeout)
        self.service.min_report_chars = svc_cfg.get("min_report_chars", self.service.min_report_chars)

    def reset(self):
        """把各配置块恢复为默认值，避免 reload 沿用旧对象中的运行时覆盖。"""
        defaults = (LLMConfig(), SearchConfig(), OllamaConfig(), ServiceConfig())
        for current, fresh in zip(
            (self.llm, self.search, self.ollama, self.service), defaults
        ):
            for name, value in fresh.__dict__.items():
                setattr(current, name, value)

    def from_env(self):
        """
        从环境变量加载配置

        注入的环境变量名:
          OPENAI_API_KEY, OPENAI_BASE_URL, SMART_LLM, FAST_LLM,
          DEEPSEEK_API_KEY, SEARCH_PROVIDER 等

        兼容 .env 直接设置的变量名:
          LLM_API_KEY, LLM_BASE_URL, SMART_LLM_MODEL, FAST_LLM_MODEL 等
        """
        # LLM 配置（环境变量优先，旧变量兜底）
        self.llm.api_key = os.getenv("OPENAI_API_KEY") or os.getenv("LLM_API_KEY", self.llm.api_key)
        self.llm.base_url = os.getenv("OPENAI_BASE_URL") or os.getenv("OPENAI_API_BASE") or os.getenv("LLM_BASE_URL", self.llm.base_url)
        self.llm.allowed_base_urls = [
            item.strip() for item in os.getenv("GPTR_LLM_ALLOWED_BASE_URLS", "").split(",")
            if item.strip()
        ]
        self.llm.allow_loopback_base_urls = os.getenv(
            "GPTR_LLM_ALLOW_LOOPBACK", "0"
        ).strip().lower() in ("1", "true", "yes", "on")

        # 模型名：注入格式为 "provider:model"，需提取 model 部分
        smart_llm = os.getenv("SMART_LLM") or os.getenv("SMART_LLM_MODEL", "")
        if ":" in smart_llm:
            self.llm.smart_model = smart_llm.split(":", 1)[1]
        else:
            self.llm.smart_model = smart_llm or self.llm.smart_model

        fast_llm = os.getenv("FAST_LLM") or os.getenv("FAST_LLM_MODEL", "")
        if ":" in fast_llm:
            self.llm.fast_model = fast_llm.split(":", 1)[1]
        else:
            self.llm.fast_model = fast_llm or self.llm.fast_model

        strategic_llm = os.getenv("STRATEGIC_LLM") or os.getenv("STRATEGIC_LLM_MODEL", "")
        if ":" in strategic_llm:
            self.llm.strategic_model = strategic_llm.split(":", 1)[1]
        else:
            self.llm.strategic_model = strategic_llm or self.llm.strategic_model

        # 搜索 Key 默认独立于 LLM Key。旧部署如需复用全局 LLM Key，必须显式开启；
        # 任务级 LLM Key 永远不会进入这里（任务覆盖只写 OPENAI_API_KEY）。
        self.search.deepseek_fallback_to_llm = os.getenv(
            "GPTR_DEEPSEEK_FALLBACK_TO_LLM", "0"
        ).strip().lower() in ("1", "true", "yes", "on")
        self.search.deepseek_api_key = os.getenv("DEEPSEEK_API_KEY") or (
            self.llm.api_key if self.search.deepseek_fallback_to_llm else ""
        )
        self.search.deepseek_endpoint = os.getenv("DEEPSEEK_SEARCH_ENDPOINT", self.search.deepseek_endpoint)
        self.search.provider = os.getenv("SEARCH_PROVIDER") or os.getenv("RETRIEVER", self.search.provider)
        self.search.max_results_per_query = max(1, int(os.getenv(
            "MAX_SEARCH_RESULTS_PER_QUERY", self.search.max_results_per_query)))
        self.search.max_scraper_workers = max(1, int(os.getenv(
            "MAX_SCRAPER_WORKERS", self.search.max_scraper_workers)))

        # 服务配置
        self.service.host = os.getenv("SERVICE_HOST") or os.getenv("GPTR_HOST", self.service.host)
        self.service.port = int(os.getenv("SERVICE_PORT") or os.getenv("GPTR_PORT", self.service.port))
        self.service.max_concurrent_tasks = int(os.getenv("MAX_CONCURRENT_TASKS", self.service.max_concurrent_tasks))
        self.service.max_pending_tasks = max(0, int(os.getenv(
            "GPTR_MAX_PENDING_TASKS", self.service.max_pending_tasks)))
        self.service.max_batch_tasks = max(1, int(os.getenv(
            "GPTR_MAX_BATCH_TASKS", self.service.max_batch_tasks)))
        self.service.queue_timeout = max(0, int(os.getenv(
            "GPTR_QUEUE_TIMEOUT", self.service.queue_timeout)))
        self.service.task_timeout = max(1, int(os.getenv(
            "GPTR_TASK_TIMEOUT", self.service.task_timeout)))

        # 本地 embedding 开关与模型
        host = os.getenv("OLLAMA_BASE_URL") or os.getenv("OLLAMA_HOST", self.ollama.host)
        if host and not host.startswith(("http://", "https://")):
            # OLLAMA_HOST 常见写法是 127.0.0.1:11434，需要补协议头
            host = "http://" + host
        self.ollama.host = host
        self.ollama.model = os.getenv("OLLAMA_MODEL", self.ollama.model)
        self.ollama.embed_max_chunks = max(1, int(os.getenv(
            "EMBED_MAX_CHUNKS", self.ollama.embed_max_chunks)))
        enabled = os.getenv("OLLAMA_ENABLED")
        if enabled is not None:
            self.ollama.enabled = enabled.strip().lower() in ("1", "true", "yes", "on")
        if os.getenv("GPTR_DISABLE_EMBEDDING") == "1" or self._embedding_probe_disabled:
            self.ollama.enabled = False

    def to_env_dict(self) -> Dict[str, str]:
        env = {
            "OPENAI_API_KEY": self.llm.api_key,
            "OPENAI_API_BASE": self.llm.base_url,
            "OPENAI_BASE_URL": self.llm.base_url,
            "SMART_LLM": f"{self.llm.provider}:{self.llm.smart_model}",
            "FAST_LLM": f"{self.llm.provider}:{self.llm.fast_model}",
            "STRATEGIC_LLM": f"{self.llm.provider}:{self.llm.strategic_model}",
            "RETRIEVER": self.search.provider,
            "SEARCH_PROVIDER": self.search.provider,
            "DEEPSEEK_API_KEY": self.search.deepseek_api_key,
            "GPTR_DEEPSEEK_FALLBACK_TO_LLM": (
                "1" if self.search.deepseek_fallback_to_llm else "0"
            ),
            "DEEPSEEK_SEARCH_ENDPOINT": self.search.deepseek_endpoint,
            "OLLAMA_BASE_URL": self.ollama.host,
            "OLLAMA_MODEL": self.ollama.model,
            # GPTR 需要一个 embedding provider 才能初始化 Memory；
            # 关闭本地 embedding 时仅停用压缩调用，不影响对象创建。
            "EMBEDDING": f"ollama:{self.ollama.model}",
            "EMBED_MAX_CHUNKS": str(self.ollama.embed_max_chunks),
            "GPTR_DISABLE_EMBEDDING": "0" if self.ollama.enabled else "1",
            "MAX_SEARCH_RESULTS_PER_QUERY": str(self.search.max_results_per_query),
            "MAX_SCRAPER_WORKERS": str(self.search.max_scraper_workers),
            "TEMPERATURE": os.getenv("TEMPERATURE", str(self.llm.temperature)),
            "LANGUAGE": os.getenv("LANGUAGE", "chinese"),
            "REPORT_TYPE": os.getenv("REPORT_TYPE", "research_report"),
            "REPORT_TONE": os.getenv("REPORT_TONE", "Objective"),
        }
        return env

    def apply_to_env(self):
        for key, value in self.to_env_dict().items():
            os.environ[key] = value


config = ConfigManager()
