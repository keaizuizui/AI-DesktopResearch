#!/usr/bin/env python3
"""
FastAPI 路由定义
"""
import hmac
import ipaddress
import logging
import os
import time
from typing import List, Optional
from datetime import datetime

from fastapi import APIRouter, HTTPException, BackgroundTasks, Depends, Request
from pydantic import BaseModel, Field

if __package__ and __package__.split(".")[0] == "gptr_service":
    from ..core.queue import queue, TaskStatus, TaskPriority, ResearchTask, QueueFullError
    from ..core.worker import worker
    from ..core.keepalive import keepalive
    from ..config.settings import config, validate_task_llm_config, TaskCredentialError
else:  # 兼容从 gptr_service 目录直接启动
    from core.queue import queue, TaskStatus, TaskPriority, ResearchTask, QueueFullError
    from core.worker import worker
    from core.keepalive import keepalive
    from config.settings import config, validate_task_llm_config, TaskCredentialError


logger = logging.getLogger("api")
SERVICE_STARTED_AT = time.time()
LOOPBACK_HOSTS = {"localhost"}


def _configured_api_token() -> str:
    return os.getenv("GPTR_API_TOKEN", "")


def _is_loopback_host(host: str) -> bool:
    host = (host or "").strip().lower()
    if host in LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def validate_bind_security(host: str):
    """无令牌时只允许本机绑定，避免把无认证研究接口暴露到网络。"""
    if not _configured_api_token() and not _is_loopback_host(host):
        raise RuntimeError(
            "未设置 GPTR_API_TOKEN 时，SERVICE_HOST/GPTR_HOST 必须为 loopback "
            "（127.0.0.1、::1 或 localhost）；非 loopback 绑定请先设置 GPTR_API_TOKEN"
        )


async def require_api_token(request: Request):
    """除公开健康检查外的 API 均要求 X-API-Token。"""
    route = request.scope.get("route")
    route_path = getattr(route, "path", "")
    if route_path.rstrip("/") in ("/health", "/api/v1/health"):
        return
    expected = _configured_api_token()
    supplied = request.headers.get("X-API-Token", "")
    if expected:
        if hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
            return
        raise HTTPException(
            status_code=401,
            detail="无效或缺失的 X-API-Token",
            headers={"WWW-Authenticate": "X-API-Token"},
        )
    client_host = request.client.host if request.client else ""
    if _is_loopback_host(client_host):
        return
    raise HTTPException(
        status_code=403,
        detail="未配置 GPTR_API_TOKEN 时仅允许本机客户端访问",
    )


router = APIRouter(dependencies=[Depends(require_api_token)])


# ============ 请求/响应模型 ============

class ResearchRequest(BaseModel):
    """研究任务请求"""
    query: str = Field(..., min_length=1, max_length=1500, description="研究查询")
    report_type: str = Field(
        default="research_report",
        description="报告类型: research_report/resource_report/outline_report/custom_report/detailed_report/subtopic_report/summary_report/deep",
    )
    custom_prompt: str = Field(
        default="", max_length=2000,
        description="自定义报告提示词（仅 report_type=custom_report 时生效）",
    )
    report_format: str = Field(default="markdown", max_length=32, description="报告格式（GPTR report_format）")
    report_source: str = Field(default="web", max_length=32, description="数据源（GPTR report_source）")
    tone: str = Field(default="Objective", description="语气（Objective/Formal/Analytical 等）")
    config: dict = Field(default_factory=dict, description="任务级配置覆盖")
    priority: int = Field(default=2, ge=1, le=4, description="优先级 1-4")
    timeout: int = Field(default=600, ge=60, le=3600, description="获得执行锁后的研究超时秒数")
    queue_timeout: Optional[int] = Field(
        default=None, ge=0, le=86400,
        description="排队/等待执行锁超时秒数；0=不限制，缺省使用服务配置",
    )
    callback_url: Optional[str] = Field(default=None, description="完成回调URL")


class BatchResearchRequest(BaseModel):
    """批量研究任务请求"""
    tasks: List[ResearchRequest]
    max_concurrent: int = Field(default=3, ge=1, le=10)


class ResearchResponse(BaseModel):
    """研究任务响应"""
    task_id: str
    status: str
    message: str = "任务已提交"


class TaskStatusResponse(BaseModel):
    """任务状态响应"""
    task_id: str
    status: str
    progress: int
    stage: str
    created_at: float
    started_at: Optional[float]
    completed_at: Optional[float]
    elapsed: Optional[float]
    result: Optional[str]
    error: Optional[str]
    artifacts: Optional[dict] = None


class ServiceStatusResponse(BaseModel):
    """服务状态响应"""
    status: str
    version: str = "1.2.4"
    uptime: float
    tasks: dict
    config: dict


# ============ 路由定义 ============

@router.post("/research", response_model=ResearchResponse)
async def submit_research(request: ResearchRequest, background_tasks: BackgroundTasks):
    """
    提交研究任务
    
    - **query**: 研究查询内容
    - **report_type**: 报告类型 (research_report/deep_report等)
    - **tone**: 语气 (Objective/Formal/Informal等)
    - **priority**: 优先级 1=低 2=正常 3=高 4=紧急
    - **timeout**: 超时时间（秒）
    """
    keepalive.record_request()
    
    if request.callback_url:
        raise HTTPException(status_code=400, detail="callback_url 暂不支持，请使用任务状态轮询")
    try:
        validate_task_llm_config(request.config)
    except TaskCredentialError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    priority = TaskPriority(request.priority)
    try:
        task_id = await queue.submit(
            query=request.query,
            report_type=request.report_type,
            tone=request.tone,
            report_format=request.report_format,
            report_source=request.report_source,
            custom_prompt=request.custom_prompt,
            config=request.config,
            priority=priority,
            timeout=request.timeout,
            queue_timeout=request.queue_timeout,
            callback_url=request.callback_url
        )
    except QueueFullError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    
    logger.info(f"[API] 提交任务 {task_id}")
    
    return ResearchResponse(
        task_id=task_id,
        status="pending",
        message="任务已提交，请通过 /research/{task_id} 查询状态"
    )


@router.post("/research/batch", response_model=List[ResearchResponse])
async def submit_batch_research(request: BatchResearchRequest):
    """批量提交研究任务"""
    keepalive.record_request()

    if not request.tasks:
        raise HTTPException(status_code=400, detail="tasks 不能为空")
    if len(request.tasks) > config.service.max_batch_tasks:
        raise HTTPException(
            status_code=400,
            detail=f"单批最多提交 {config.service.max_batch_tasks} 个任务",
        )

    task_ids = []
    responses = []
    
    # 先校验整批，避免第一条已提交后才因后续 callback_url 返回 400
    for task_req in request.tasks:
        if task_req.callback_url:
            raise HTTPException(status_code=400, detail="callback_url 暂不支持，请使用任务状态轮询")
        try:
            validate_task_llm_config(task_req.config)
        except TaskCredentialError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    pending_count = len(queue.get_pending_tasks())
    capacity = max(0, queue.max_pending - pending_count)
    if len(request.tasks) > capacity:
        raise HTTPException(
            status_code=429,
            detail=f"等待队列剩余容量为 {capacity}，本批 {len(request.tasks)} 个任务无法全部接纳",
        )

    for task_req in request.tasks:
        priority = TaskPriority(task_req.priority)
        try:
            task_id = await queue.submit(
                query=task_req.query,
                report_type=task_req.report_type,
                tone=task_req.tone,
                report_format=task_req.report_format,
                report_source=task_req.report_source,
                custom_prompt=task_req.custom_prompt,
                config=task_req.config,
                priority=priority,
                timeout=task_req.timeout,
                queue_timeout=task_req.queue_timeout,
                callback_url=task_req.callback_url
            )
        except QueueFullError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        task_ids.append(task_id)
        responses.append(ResearchResponse(
            task_id=task_id,
            status="pending"
        ))
    
    logger.info(f"[API] 批量提交 {len(task_ids)} 个任务")
    return responses


@router.get("/research/{task_id}", response_model=TaskStatusResponse)
async def get_task_status(task_id: str):
    """获取任务状态和结果"""
    keepalive.record_request()
    
    task = queue.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    
    elapsed = None
    if task.started_at:
        end_time = task.completed_at or datetime.now().timestamp()
        elapsed = end_time - task.started_at
    
    return TaskStatusResponse(
        task_id=task.task_id,
        status=task.status.value,
        progress=task.progress,
        stage=task.stage,
        created_at=task.created_at,
        started_at=task.started_at,
        completed_at=task.completed_at,
        elapsed=elapsed,
        result=task.result if task.status == TaskStatus.COMPLETED else None,
        artifacts=task.artifacts if task.status == TaskStatus.COMPLETED else None,
        error=task.error if task.status in [
            TaskStatus.FAILED, TaskStatus.TIMEOUT, TaskStatus.QUEUE_TIMEOUT,
            TaskStatus.CANCELLED,
        ] else None
    )


@router.delete("/research/{task_id}")
async def cancel_task(task_id: str):
    """取消任务"""
    keepalive.record_request()
    
    success = await queue.cancel(task_id)
    if not success:
        raise HTTPException(status_code=400, detail="任务不存在或无法取消")
    
    return {"task_id": task_id, "status": "cancelled"}


@router.get("/research", response_model=List[TaskStatusResponse])
async def list_tasks(status: Optional[str] = None, limit: int = 50):
    """
    列出所有任务
    
    - **status**: 按状态过滤 (pending/running/completed/failed)
    - **limit**: 返回数量限制（1-500）
    """
    keepalive.record_request()
    
    limit = max(1, min(int(limit), 500))
    tasks = queue.get_all_tasks()
    
    if status:
        tasks = [t for t in tasks if t.status.value == status]
    
    tasks = sorted(tasks, key=lambda t: t.created_at, reverse=True)[:limit]
    
    return [
        TaskStatusResponse(
            task_id=t.task_id,
            status=t.status.value,
            progress=t.progress,
            stage=t.stage,
            created_at=t.created_at,
            started_at=t.started_at,
            completed_at=t.completed_at,
            elapsed=None,
            result=None,
            error=t.error
        )
        for t in tasks
    ]


@router.get("/health")
async def health_check():
    """公开健康检查：只暴露进程存活状态，不泄露配置、任务或模型信息。"""
    return {"status": "healthy"}


@router.post("/config/reload")
async def reload_config():
    """从独立启动快照重建配置；与任务执行共用环境锁。"""
    keepalive.record_request()

    async with worker._execution_lock:
        config.reset()
        config.reload_from_startup()
        queue.configure(
            config.service.max_concurrent_tasks,
            max_pending=config.service.max_pending_tasks,
            queue_timeout=config.service.queue_timeout,
        )
    
    return {
        "status": "success",
        "message": "配置已重新加载",
        "config": {
            "llm_provider": config.llm.provider,
            "search_provider": config.search.provider,
            "max_concurrent": config.service.max_concurrent_tasks
        }
    }
