"""
Agent 安全管控层（轻量级实现）

参考 agent-governance-toolkit 的设计，提供：
1. 策略执行（域名白名单、API调用限制）
2. 审计日志（记录每次Agent决策）
3. 敏感信息过滤

不依赖外部包，纯Python实现。
"""

import os
import re
import json
import hashlib
import ipaddress
import logging
import socket
from urllib.parse import urlsplit
from typing import Callable, Dict, Iterable, List, Optional, Tuple
from datetime import datetime
from dataclasses import dataclass, asdict

logger = logging.getLogger(__name__)


def _is_forbidden_ip(address) -> bool:
    """拒绝本机、内网及不可公网路由地址；IPv4-mapped IPv6 按 v4 判定。"""
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        address = mapped
    return bool(
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address.is_unspecified
        or not address.is_global
    )


def _parse_ip_literal(host: str):
    """识别标准 IPv6/IPv4 及 inet_aton 的整数、八进制、点分简写。"""
    candidate = host.strip().strip("[]").rstrip(".")
    try:
        return ipaddress.ip_address(candidate)
    except ValueError:
        pass
    # IPv6 必须由 ipaddress 正常解析；此处只处理 IPv4 的非标准数字写法。
    if ":" in candidate or not re.fullmatch(r"[0-9a-fA-FxX.]+", candidate):
        return None

    def parse_part(part: str) -> Optional[int]:
        if not part:
            return None
        try:
            if part.lower().startswith("0x"):
                return int(part[2:], 16)
            if len(part) > 1 and part.startswith("0"):
                return int(part, 8)
            return int(part, 10)
        except ValueError:
            return None

    parts = candidate.split(".")
    numbers = [parse_part(part) for part in parts]
    if not numbers or any(number is None for number in numbers):
        return None
    try:
        if len(numbers) == 1:
            number = numbers[0]
        elif 2 <= len(numbers) <= 4:
            # inet_aton: 最后一段承接剩余字节，前段各占 8 位。
            if any(number > 0xFF for number in numbers[:-1]):
                return None
            remaining_bits = 8 * (5 - len(numbers))
            if numbers[-1] >= (1 << remaining_bits):
                return None
            number = 0
            for part in numbers[:-1]:
                number = (number << 8) | part
            number = (number << remaining_bits) | numbers[-1]
        else:
            return None
        if 0 <= number <= 0xFFFFFFFF:
            return ipaddress.ip_address(number)
    except (ValueError, OverflowError):
        return None
    return None


def check_fetch_url(
    url: str,
    resolver: Optional[Callable[[str], Iterable[str]]] = None,
    blocked_domains: Optional[Iterable[str]] = None,
) -> Tuple[bool, str]:
    """检查由本机直接抓取的 HTTP(S) URL，不套用搜索域名白名单。

    - 拒绝 userinfo、非标 scheme、缺失/畸形主机和端口；
    - 拒绝 localhost 及保留/私有/环回/链路本地/非全局 IP；
    - 如主机名需要 DNS，则所有 A/AAAA 答案都必须是公网地址。

    resolver 可注入用于离线测试。真实使用时在抓取前同步解析一次；
    它不能消除解析后重绑定（DNS rebinding）与实际连接之间的 TOCTOU，
    因此 HTTP 重定向和浏览器每个请求/最终 URL 仍需逐跳检查。
    """
    if not isinstance(url, str) or not url.strip():
        return False, "URL 为空"
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in url):
        return False, "URL 含控制字符"
    try:
        parsed = urlsplit(url.strip())
        if parsed.scheme.lower() not in ("http", "https"):
            return False, "仅允许 http/https URL"
        if parsed.username is not None or parsed.password is not None:
            return False, "URL 不得包含用户信息"
        host = parsed.hostname
        if not host:
            return False, "URL 缺少有效主机"
        # 访问 .port 可触发 ValueError；同时拒绝超出范围/非数字端口。
        port = parsed.port
        if port is not None and not (1 <= port <= 65535):
            return False, "URL 端口非法"
    except (ValueError, UnicodeError) as exc:
        return False, f"URL 解析失败: {exc}"

    host_lower = host.lower().rstrip(".")
    if host_lower == "localhost" or host_lower.endswith(".localhost"):
        return False, "localhost 主机不允许直接抓取"
    for blocked in blocked_domains or []:
        if domain_matches(host_lower, str(blocked)):
            return False, f"域名命中黑名单: {blocked}"

    literal = _parse_ip_literal(host)
    if literal is not None:
        if _is_forbidden_ip(literal):
            return False, f"非公网 IP 不允许直接抓取: {host}"
        return True, "公网 IP 通过"
    if re.fullmatch(r"[0-9a-fA-FxX.]+", host) and any(char.isdigit() for char in host):
        # 形似数字 IP 却无法按 inet_aton 解析时，不留给 DNS/浏览器做歧义解释。
        return False, "无法解析的数字 IP 主机"

    # 主机名不允许明显畸形的标签；IDNA 编码失败时直接拒绝。
    try:
        ascii_host = host_lower.encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        return False, "主机名 IDNA 解析失败"
    if len(ascii_host) > 253 or any(
        not label or len(label) > 63 or not re.fullmatch(r"[a-z0-9-]+", label)
        or label.startswith("-") or label.endswith("-")
        for label in ascii_host.split(".")
    ):
        return False, "主机名标签非法"

    resolve = resolver
    if resolve is None:
        def resolve(hostname: str):
            infos = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
            return [info[4][0] for info in infos]

    try:
        answers = list(resolve(ascii_host))
    except Exception as exc:
        return False, f"DNS 解析失败，拒绝抓取: {exc}"
    if not answers:
        return False, "DNS 无可用地址，拒绝抓取"
    for answer in answers:
        answer_text = str(answer).split("%", 1)[0]
        answer_ip = _parse_ip_literal(answer_text)
        if answer_ip is None or _is_forbidden_ip(answer_ip):
            return False, f"DNS 答案不是公网 IP: {answer}"
    return True, "主机与 DNS 地址通过"


def install_playwright_url_guard(page, resolver=None,
                                 blocked_domains=None) -> List[str]:
    """给 Playwright page 安装逐请求 URL 守卫，返回被阻止的 URL 列表。

    同步/异步 page.route 均只是注册回调；返回的列表供调用方在 goto 异常后
    判断是否因安全拦截而中止，避免把被阻止的内网跳转改送到外部 Fetch。
    """
    blocked_hops: List[str] = []

    def handle_route(route, request=None):
        try:
            request_url = route.request.url
        except Exception:
            request_url = getattr(request, "url", "")
        allowed, reason = check_fetch_url(
            request_url, resolver=resolver, blocked_domains=blocked_domains)
        if not allowed:
            blocked_hops.append(request_url)
            logger.info("[URL治理] 已阻止浏览器请求: %s (%s)", request_url, reason)
            try:
                route.abort("blockedbyclient")
            except Exception:
                logger.debug("[URL治理] route.abort 失败", exc_info=True)
            return
        try:
            route.continue_()
        except Exception:
            logger.debug("[URL治理] route.continue_ 失败", exc_info=True)

    page.route("**/*", handle_route)
    return blocked_hops


def domain_matches(host: str, blocked: str) -> bool:
    """域名标签边界匹配：example.com 匹配自身和子域，不匹配 evil-example.com。"""
    if not host or not blocked:
        return False
    host = host.lower().rstrip(".")
    blocked = blocked.lower().rstrip(".")
    try:
        host = host.encode("idna").decode("ascii")
        blocked = blocked.encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        return False
    return host == blocked or host.endswith("." + blocked)


@dataclass
class SecurityPolicy:
    """安全策略"""
    name: str
    description: str
    # 域名白名单（空列表=允许所有）
    allowed_domains: List[str]
    # 域名黑名单
    blocked_domains: List[str]
    # API调用频率限制（每分钟）
    rate_limit_per_minute: int
    # 敏感信息模式
    sensitive_patterns: List[str]
    # 允许的操作类型
    allowed_actions: List[str]


@dataclass
class AuditRecord:
    """审计记录"""
    timestamp: str
    agent_id: str
    action: str
    target: str
    decision: str  # "allow" / "deny" / "warn"
    reason: str
    policy_name: str
    context: Dict


class AgentSecurityGuard:
    """Agent 安全守卫

    为调研工具、洞察工具等提供安全管控。
    """

    # 默认策略：营销调研场景
    DEFAULT_POLICY = SecurityPolicy(
        name="marketing_research",
        description="营销调研安全策略",
        allowed_domains=[
            "baidu.com", "bing.com", "google.com",
            "zhihu.com", "weibo.com", "xiaohongshu.com",
            "toutiao.com", "36kr.com", "iheima.com",
            "sec.gov", "reuters.com", "bloomberg.com",
            "github.com", "pypi.org",
        ],
        blocked_domains=[
            "localhost", "127.0.0.1", "0.0.0.0",
            "192.168.", "10.0.", "172.16.",
        ],
        rate_limit_per_minute=60,
        sensitive_patterns=[
            r"api[_-]?key\s*[:=\s]\s*['\"]?[\w-]+",
            r"password\s+is\s+['\"]?[\w-]+",
            r"password\s*[:=]\s*['\"]?[\w-]+",
            r"token\s*[:=]\s*['\"]?[\w-]+",
            r"secret\s*[:=]\s*['\"]?[\w-]+",
        ],
        allowed_actions=["search", "fetch", "analyze", "report"],
    )

    def __init__(self, policy: SecurityPolicy = None, audit_dir: str = None):
        """初始化安全守卫

        Args:
            policy: 安全策略（默认营销调研策略）
            audit_dir: 审计日志目录
        """
        self.policy = policy or self.DEFAULT_POLICY
        self.audit_dir = audit_dir or os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "data", "audit_logs"
        )
        os.makedirs(self.audit_dir, exist_ok=True)

        # 调用频率控制
        self._call_history: List[float] = []

        logger.info(f"[AgentSecurity] 初始化完成 | 策略: {self.policy.name}")

    def check_url(self, url: str, agent_id: str = "default") -> Tuple[bool, str]:
        """检查URL是否允许访问

        Returns:
            (allowed, reason)
        """
        # 严格解析真实 hostname；拒绝 userinfo，避免 @ 前后的主机混淆。
        try:
            parsed = urlsplit(url)
            if parsed.scheme.lower() not in ("http", "https") or parsed.username is not None:
                raise ValueError("scheme/userinfo")
            domain = parsed.hostname or ""
            if not domain:
                raise ValueError("empty host")
        except (ValueError, UnicodeError):
            self._audit(agent_id, "check_url", url, "deny", "无法解析域名")
            return False, "无法解析URL域名"

        # 检查黑名单（标签边界匹配，避免 evil-baidu.com 绕过 baidu.com）
        for blocked in self.policy.blocked_domains:
            if domain_matches(domain, blocked):
                self._audit(agent_id, "check_url", url, "deny", f"命中黑名单: {blocked}")
                return False, f"域名在黑名单中: {blocked}"

        # 自定义策略可能没有默认的网段前缀；真实私网/保留 IP 始终拒绝。
        ip_literal = _parse_ip_literal(domain)
        if ip_literal is not None and _is_forbidden_ip(ip_literal):
            reason = f"非公网 IP: {domain}"
            self._audit(agent_id, "check_url", url, "deny", reason)
            return False, reason

        # 检查白名单（如果配置了）
        if self.policy.allowed_domains:
            allowed = any(domain_matches(domain, allowed) for allowed in self.policy.allowed_domains)
            if not allowed:
                self._audit(agent_id, "check_url", url, "deny", "不在白名单中")
                return False, f"域名不在白名单中: {domain}"

        self._audit(agent_id, "check_url", url, "allow", "通过检查")
        return True, "通过"

    def check_rate_limit(self, agent_id: str = "default") -> Tuple[bool, str]:
        """检查是否超过频率限制

        Returns:
            (allowed, reason)
        """
        now = datetime.now().timestamp()
        # 清理1分钟前的记录
        self._call_history = [t for t in self._call_history if now - t < 60]

        if len(self._call_history) >= self.policy.rate_limit_per_minute:
            self._audit(agent_id, "rate_limit", "", "deny", "超过频率限制")
            return False, f"超过频率限制: {self.policy.rate_limit_per_minute}次/分钟"

        self._call_history.append(now)
        return True, "通过"

    def check_sensitive_info(self, text: str, agent_id: str = "default") -> Tuple[bool, str, List[str]]:
        """检查是否包含敏感信息

        Returns:
            (clean, reason, found_patterns)
        """
        found = []
        for pattern in self.policy.sensitive_patterns:
            matches = re.findall(pattern, text, re.IGNORECASE)
            found.extend(matches)

        if found:
            # 打码处理
            masked_text = text
            for match in found:
                masked = match[:4] + "****" + match[-4:] if len(match) > 8 else "****"
                masked_text = masked_text.replace(match, masked)

            self._audit(agent_id, "sensitive_check", "", "warn", f"发现{len(found)}处敏感信息")
            return False, f"发现敏感信息（已打码）", found

        return True, "无敏感信息", []

    def check_action(self, action: str, agent_id: str = "default") -> Tuple[bool, str]:
        """检查操作是否允许

        Returns:
            (allowed, reason)
        """
        if action not in self.policy.allowed_actions:
            self._audit(agent_id, "check_action", action, "deny", "不允许的操作类型")
            return False, f"不允许的操作: {action}"

        self._audit(agent_id, "check_action", action, "allow", "允许的操作")
        return True, "通过"

    def govern_search(self, query: str, url: str = None, agent_id: str = "research") -> Tuple[bool, str, Dict]:
        """治理搜索请求（组合检查）

        Returns:
            (allowed, reason, audit_info)
        """
        checks = []

        # 1. 操作类型检查
        ok, reason = self.check_action("search", agent_id)
        checks.append({"check": "action", "ok": ok, "reason": reason})
        if not ok:
            return False, reason, {"checks": checks}

        # 2. 频率限制检查
        ok, reason = self.check_rate_limit(agent_id)
        checks.append({"check": "rate_limit", "ok": ok, "reason": reason})
        if not ok:
            return False, reason, {"checks": checks}

        # 3. URL检查（如果有）
        if url:
            ok, reason = self.check_url(url, agent_id)
            checks.append({"check": "url", "ok": ok, "reason": reason})
            if not ok:
                return False, reason, {"checks": checks}

        # 4. 敏感信息检查
        ok, reason, found = self.check_sensitive_info(query, agent_id)
        checks.append({"check": "sensitive", "ok": ok, "reason": reason, "found": found})
        if not ok:
            # masked_text 未从 check_sensitive_info 传出，不能把原查询继续送去搜索。
            return False, f"搜索被安全策略拒绝：{reason}", {"checks": checks}

        return True, "所有检查通过", {"checks": checks}

    def _audit(self, agent_id: str, action: str, target: str, decision: str, reason: str):
        """记录审计日志"""
        record = AuditRecord(
            timestamp=datetime.now().isoformat(),
            agent_id=agent_id,
            action=action,
            target=target,
            decision=decision,
            reason=reason,
            policy_name=self.policy.name,
            context={},
        )

        # 写入日志文件
        log_file = os.path.join(self.audit_dir, f"audit_{datetime.now().strftime('%Y%m%d')}.jsonl")
        with open(log_file, 'a', encoding='utf-8') as f:
            f.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")

        # 同时输出到logger
        if decision == "deny":
            logger.warning(f"[AgentSecurity] 拒绝: {action} | {target} | {reason}")
        elif decision == "warn":
            logger.warning(f"[AgentSecurity] 警告: {action} | {target} | {reason}")


# 全局单例
_security_guard_instance: Optional[AgentSecurityGuard] = None


def get_security_guard() -> AgentSecurityGuard:
    """获取安全守卫单例"""
    global _security_guard_instance
    if _security_guard_instance is None:
        _security_guard_instance = AgentSecurityGuard()
    return _security_guard_instance
