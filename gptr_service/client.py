#!/usr/bin/env python3
"""
GPT-Researcher Service HTTP 客户端
供调研工具、方案工具、洞察工具调用
"""
import asyncio
import logging
import os
import time
from typing import Optional, Dict, Any

import httpx


logger = logging.getLogger("gptr_client")


class GPTResearcherClient:
    """
    GPT-Researcher 微服务 HTTP 客户端
    
    替代原有的直接 import gpt_researcher 调用方式，
    通过 HTTP 请求与 GPT-Researcher Service 通信。
    """
    
    def __init__(self, base_url: str = "http://127.0.0.1:8000/api/v1",
                 api_token: Optional[str] = None):
        self.base_url = base_url.rstrip("/")
        self.api_token = os.getenv("GPTR_API_TOKEN", "") if api_token is None else api_token
        self.timeout = httpx.Timeout(connect=10.0, read=600.0, write=10.0, pool=10.0)
        self._client: Optional[httpx.AsyncClient] = None

    def _default_headers(self) -> Dict[str, str]:
        return {"X-API-Token": self.api_token} if self.api_token else {}

    async def _get_client(self) -> httpx.AsyncClient:
        """获取或创建 HTTP 客户端"""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.timeout,
                headers=self._default_headers(),
            )
        return self._client
    
    async def close(self):
        """关闭客户端"""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
    
    async def submit(
        self,
        query: str,
        report_type: str = "research_report",
        tone: str = "Objective",
        config: Optional[Dict[str, Any]] = None,
        priority: int = 2,
        timeout: int = 600,
        queue_timeout: Optional[int] = None,
    ) -> str:
        """旧同步入口：保持「只返回 report 字符串」的契约；实现委托 submit_with_meta。"""
        report, _meta = await self.submit_with_meta(
            query=query,
            report_type=report_type,
            tone=tone,
            config=config,
            priority=priority,
            timeout=timeout,
            queue_timeout=queue_timeout,
        )
        return report

    async def submit_with_meta(
        self,
        query: str,
        report_type: str = "research_report",
        tone: str = "Objective",
        config: Optional[Dict[str, Any]] = None,
        priority: int = 2,
        timeout: int = 600,
        queue_timeout: Optional[int] = None,
    ) -> "tuple[str, Dict[str, Any]]":
        """
        提交研究任务并等待结果（同步模式）
        
        Args:
            query: 研究查询
            report_type: 报告类型
            tone: 语气
            config: 任务级配置覆盖
            priority: 优先级 1-4
            timeout: 超时秒数
            
        Returns:
            研究报告文本
        """
        client = await self._get_client()
        
        # 提交任务
        resp = await client.post("/research", json={
            "query": query,
            "report_type": report_type,
            "tone": tone,
            "config": config or {},
            "priority": priority,
            "timeout": timeout,
            "queue_timeout": queue_timeout,
        })
        resp.raise_for_status()
        # [Phase3 Step9 G3-SESSION] 真实提交响应字段为 task_id（见
        # gptr_service/api/routes.py 的 ResearchResponse）；额外容错 id 别名
        # 形态，但不臆造服务端不存在的 session 字段。
        submit_data = resp.json()
        task_id = submit_data.get("task_id") or submit_data.get("id") or ""
        submitted_session_id = submit_data.get("session_id") or ""
        logger.info(f"[GPTR Client] 任务已提交: {task_id}")

        # 轮询等待结果（用单调时钟覆盖 HTTP 请求耗时）。
        # timeout 是“开始研究后”的执行预算，不能从 submit 起就吃掉完整的
        # 服务端排队预算；总兜底仍有上限，避免 queue_timeout=0/轮询异常时
        # 无限等待。服务端默认 queue_timeout=1800；显式 0（不限制排队）在
        # 客户端仍使用同一保守兜底值。
        remote_terminal = False
        try:
            poll_interval = 3
            execution_budget = max(0.0, float(timeout))
            if execution_budget <= 0:
                total_budget = 0.0
            else:
                if queue_timeout is None:
                    queue_budget = 1800.0
                else:
                    queue_budget = max(0.0, float(queue_timeout)) or 1800.0
                # 轮询间隔 + 少量 HTTP/调度余量；执行超时本身仍由服务端判定。
                total_budget = execution_budget + queue_budget + poll_interval + 5.0
            submitted_at = time.monotonic()
            deadline = submitted_at + total_budget
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                await asyncio.sleep(min(poll_interval, remaining))
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break

                try:
                    resp = await asyncio.wait_for(
                        client.get(f"/research/{task_id}"),
                        timeout=remaining,
                    )
                except asyncio.TimeoutError:
                    break
                resp.raise_for_status()
                task = resp.json()

                status = task["status"]
                if status == "completed":
                    elapsed = time.monotonic() - submitted_at
                    logger.info(f"[GPTR Client] 任务完成: {task_id}, 耗时 {elapsed:.0f}s")
                    # [Phase3 Step9] 执行期核实 TaskStatusResponse 并无
                    # session_id 字段（api/routes.py），故真实协议下
                    # gptr_session_id 恒为 ""；仅当响应显式携带 session_id/id
                    # （异构/未来形态）时才读取，绝不编造。
                    final_task_id = task.get("task_id") or task.get("id") or task_id
                    session_id = (
                        task.get("session_id") or submitted_session_id or ""
                    )
                    meta = {
                        "gptr_task_id": final_task_id or "",
                        "gptr_session_id": session_id or "",
                    }
                    artifacts = task.get("artifacts")
                    if isinstance(artifacts, dict) and artifacts:
                        meta["artifacts"] = artifacts
                    return task["result"], meta
                elif status in ("failed", "timeout", "queue_timeout", "cancelled"):
                    remote_terminal = True
                    error = task.get("error", "未知错误")
                    logger.error(f"[GPTR Client] 任务失败: {task_id}, 原因: {error}")
                    raise RuntimeError(f"GPT-Researcher 任务失败: {error}")
                # running / pending → 继续等待
        except (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException) as exc:
            await self._best_effort_cancel(task_id)
            if isinstance(exc, (asyncio.TimeoutError, httpx.TimeoutException)):
                raise TimeoutError(f"GPT-Researcher 任务超时: {task_id}") from exc
            raise
        except asyncio.CancelledError:
            await self._best_effort_cancel(task_id)
            raise
        except Exception:
            # 远端已进入失败/取消终态时无需 DELETE；其他轮询异常要清理远端任务。
            if not remote_terminal:
                await self._best_effort_cancel(task_id)
            raise

        # 本地轮询截止且未观察到终态。
        await self._best_effort_cancel(task_id)
        raise TimeoutError(f"GPT-Researcher 任务超时: {task_id}")

    async def _best_effort_cancel(self, task_id: str):
        """短截止、shield 的远端取消；不覆盖调用方原始异常。"""
        try:
            cancel_task = asyncio.create_task(self.cancel(task_id))
        except RuntimeError:
            return

        def _consume_exception(done):
            try:
                done.exception()
            except (asyncio.CancelledError, Exception):
                pass

        cancel_task.add_done_callback(_consume_exception)
        try:
            await asyncio.wait_for(asyncio.shield(cancel_task), timeout=3.0)
        except asyncio.CancelledError:
            # 调用方仍在取消：让后台取消请求继续，不等待它而掩盖原始取消。
            logger.debug("[GPTR Client] 调用方取消中断了等待远端取消确认: %s", task_id)
        except Exception:
            logger.debug("[GPTR Client] 中止后的远端取消失败: %s", task_id)
    
    async def submit_async(
        self,
        query: str,
        report_type: str = "research_report",
        tone: str = "Objective",
        config: Optional[Dict[str, Any]] = None,
        priority: int = 2,
        timeout: int = 600,
        queue_timeout: Optional[int] = None,
    ) -> str:
        """
        提交研究任务（异步模式，只返回 task_id）
        
        Returns:
            task_id: 任务ID
        """
        client = await self._get_client()
        
        resp = await client.post("/research", json={
            "query": query,
            "report_type": report_type,
            "tone": tone,
            "config": config or {},
            "priority": priority,
            "timeout": timeout,
            "queue_timeout": queue_timeout,
        })
        resp.raise_for_status()
        task_id = resp.json()["task_id"]
        logger.info(f"[GPTR Client] 异步任务已提交: {task_id}")
        return task_id
    
    async def get_status(self, task_id: str) -> Dict[str, Any]:
        """查询任务状态"""
        client = await self._get_client()
        resp = await client.get(f"/research/{task_id}")
        resp.raise_for_status()
        return resp.json()
    
    async def cancel(self, task_id: str) -> bool:
        """取消任务"""
        client = await self._get_client()
        try:
            resp = await client.delete(f"/research/{task_id}")
            return resp.status_code == 200
        except Exception:
            return False
    
    async def health(self) -> Dict[str, Any]:
        """健康检查"""
        client = await self._get_client()
        resp = await client.get("/health")
        resp.raise_for_status()
        return resp.json()


# 全局客户端实例
# 修复: 使用懒加载避免资源泄漏，提供atexit关闭
gptr_client: Optional[GPTResearcherClient] = None

def get_gptr_client() -> GPTResearcherClient:
    """获取全局GPTR客户端实例（懒加载）"""
    global gptr_client
    if gptr_client is None:
        gptr_client = GPTResearcherClient()
    return gptr_client

async def close_gptr_client():
    """关闭全局GPTR客户端"""
    global gptr_client
    if gptr_client:
        await gptr_client.close()
        gptr_client = None

# 注册程序退出时关闭
import atexit
def _cleanup():
    """清理资源（atexit 无运行中的事件循环）。"""
    try:
        if gptr_client and gptr_client._client and not gptr_client._client.is_closed:
            asyncio.run(gptr_client._client.aclose())
    except Exception as e:
        logger.debug("退出时关闭客户端失败（已忽略）: %s", e)

atexit.register(_cleanup)
