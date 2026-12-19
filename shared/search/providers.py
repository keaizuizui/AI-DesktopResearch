"""搜索 Provider 注册表与统一工厂（Phase 1）。

职责仅限：
- 登记可用搜索 Provider 的名称、适配器类与凭据环境变量名；
- 名称归一化与按名构造；
- 为已留名但尚未接入的 Provider（如 tavily）抛出明确的预留错误。

不读环境变量、不发网络请求、不做智能路由；桌面 SearchManager 与 GPTR
worker 的凭据/环境映射由调用方按 ``credential_env`` 处理。
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Type

from shared.search.adapters import BaseSearchAdapter, BochaAdapter, DeepSeekSearchAdapter


class ProviderError(ValueError):
    """Provider 注册表相关错误的基类。"""


class ProviderNotFoundError(ProviderError):
    """请求了注册表中不存在的 Provider 名称。"""


class ReservedProviderError(ProviderError):
    """Provider 名称已预留，但适配器尚未在当前阶段接入。"""


@dataclass(frozen=True)
class ProviderSpec:
    """单个搜索 Provider 的静态描述。"""

    name: str
    adapter_cls: Optional[Type[BaseSearchAdapter]]
    credential_env: str
    status: str = "active"  # active | reserved
    notes: str = ""


_PROVIDERS: Dict[str, ProviderSpec] = {
    "deepseek": ProviderSpec(
        name="deepseek",
        adapter_cls=DeepSeekSearchAdapter,
        credential_env="DEEPSEEK_API_KEY",
        status="active",
        notes="DeepSeek 官方网页搜索（默认）",
    ),
    "bocha": ProviderSpec(
        name="bocha",
        adapter_cls=BochaAdapter,
        credential_env="BOCHA_API_KEY",
        status="active",
        notes="博查 Web Search",
    ),
    "tavily": ProviderSpec(
        name="tavily",
        adapter_cls=None,
        credential_env="TAVILY_API_KEY",
        status="reserved",
        notes="名称与凭据位已预留；适配器在后续独立 Phase 接入",
    ),
}


def normalize_provider_name(name: Optional[str]) -> str:
    """将任意输入归一为注册表键：去空白并转小写；None/空值返回空串。"""
    return str(name or "").strip().lower()


def available_provider_names(include_reserved: bool = False) -> List[str]:
    """返回已注册 Provider 名称；默认仅含 active，include_reserved 时含预留项。"""
    return [
        spec.name
        for spec in _PROVIDERS.values()
        if include_reserved or spec.status == "active"
    ]


def get_provider_spec(name: Optional[str]) -> ProviderSpec:
    """按名称（大小写/空白不敏感）取规格；不存在抛 ProviderNotFoundError。"""
    normalized = normalize_provider_name(name)
    spec = _PROVIDERS.get(normalized)
    if spec is None:
        raise ProviderNotFoundError(
            "未知的搜索 Provider: %r；可用名称: %s"
            % (name, ", ".join(available_provider_names(include_reserved=True)))
        )
    return spec


def create_provider(
    name: Optional[str],
    api_key: str = "",
    endpoint: Optional[str] = None,
) -> BaseSearchAdapter:
    """按名称构造适配器实例。

    reserved/未实现的 Provider 抛 ReservedProviderError；未知名称抛
    ProviderNotFoundError。endpoint 为空时使用适配器自身默认地址。
    """
    spec = get_provider_spec(name)
    if spec.status == "reserved" or spec.adapter_cls is None:
        raise ReservedProviderError(
            "搜索 Provider %r 已预留但尚未接入当前版本（%s）"
            % (spec.name, spec.notes or "reserved")
        )
    if endpoint:
        return spec.adapter_cls(api_key=api_key, endpoint=endpoint)
    return spec.adapter_cls(api_key=api_key)
