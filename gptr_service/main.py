#!/usr/bin/env python3
"""
GPT-Researcher Service - 主入口

功能：
- FastAPI Web 服务
- 任务队列管理
- 保活机制
- 优雅关闭
"""
import os
import sys
import asyncio
import logging
from contextlib import asynccontextmanager

# 脚本式启动需要服务目录中的顶层 api/core/config；包模式必须避免污染
# 桌面 CLI 的同名顶层 config 模块。
_SERVICE_DIR = os.path.dirname(os.path.abspath(__file__))
if not __package__:
    sys.path.insert(0, _SERVICE_DIR)
# 添加 third_party/gpt_researcher（完整补丁版源码带你的修改）。
# 源码运行必须命中该目录；wheel 运行则校验随包发布的 vendor_manifest.json。
_VENDOR_DIST = os.path.abspath(os.path.join(
    _SERVICE_DIR, '..', 'third_party', 'gpt_researcher'))
if os.path.isdir(os.path.join(_VENDOR_DIST, 'gpt_researcher')):
    sys.path.insert(0, _VENDOR_DIST)
    if __package__:
        from .core.vendor_guard import validate_vendored_gptr
    else:
        from core.vendor_guard import validate_vendored_gptr
    validate_vendored_gptr(
        search_paths=[_VENDOR_DIST],
        expected_package=os.path.join(_VENDOR_DIST, 'gpt_researcher'),
    )
else:
    if __package__:
        from .core.vendor_guard import validate_vendored_gptr
    else:
        from core.vendor_guard import validate_vendored_gptr
    validate_vendored_gptr()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

if __package__:
    from .api.routes import router, validate_bind_security
    from .core.queue import queue
    from .core.worker import worker
    from .core.keepalive import keepalive, system_keepalive
    from .config.settings import config
else:
    from api.routes import router, validate_bind_security
    from core.queue import queue
    from core.worker import worker
    from core.keepalive import keepalive, system_keepalive
    from config.settings import config


# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('gptr_service.log', encoding='utf-8')
    ]
)
logger = logging.getLogger("main")


async def worker_loop():
    """工作线程循环"""
    await queue.start_worker(worker.execute)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    # 启动
    logger.info("=" * 50)
    logger.info("GPT-Researcher Service 启动中...")
    logger.info("=" * 50)
    
    # 固定独立启动环境快照（进程环境优先，其次服务 .env），供 reload 使用。
    env_path = os.path.join(_SERVICE_DIR, ".env")
    try:
        from dotenv import load_dotenv
        load_dotenv(env_path, override=False)
    except ImportError:
        pass
    config.capture_startup_env(env_path)

    # 加载配置
    config.from_env()
    validate_bind_security(config.service.host)
    config.apply_to_env()
    queue.configure(
        config.service.max_concurrent_tasks,
        max_pending=config.service.max_pending_tasks,
        queue_timeout=config.service.queue_timeout,
    )

    # 探测本地 embedding 能力，自动确定安全分块长度（失败则降级为词面筛选）
    if __package__:
        from .core.embedding_check import probe_embedding
    else:
        from core.embedding_check import probe_embedding
    probe = await probe_embedding(config.ollama.host, config.ollama.model, config.ollama.enabled)
    if not probe["enabled"]:
        # 同步回配置，避免任务级 apply_to_env()/reload 又把 embedding 打开
        config.ollama.enabled = False
        config._embedding_probe_disabled = True

    logger.info(f"[Config] LLM: {config.llm.smart_model}/{config.llm.fast_model}")
    logger.info(f"[Config] Search: {config.search.provider}")
    logger.info(f"[Config] Max Concurrent: {config.service.max_concurrent_tasks}")
    
    # 启动保活
    keepalive.port = config.service.port
    keepalive.start()
    system_keepalive.prevent_sleep()
    logger.info("[KeepAlive] 保活机制已启动")
    
    # 启动工作线程
    worker_task = asyncio.create_task(worker_loop())
    logger.info("[Worker] 工作线程已启动")
    
    logger.info(f"[Server] 服务已启动: http://{config.service.host}:{config.service.port}")
    
    try:
        yield
    finally:
        # 关闭
        logger.info("=" * 50)
        logger.info("GPT-Researcher Service 关闭中...")
        logger.info("=" * 50)
        
        # 停止保活
        keepalive.stop()
        system_keepalive.allow_sleep()
        logger.info("[KeepAlive] 保活机制已停止")
        
        # 优雅关闭队列
        worker_task.cancel()
        await asyncio.gather(worker_task, return_exceptions=True)
        await queue.shutdown()
        logger.info("[Queue] 任务队列已关闭")
        
        logger.info("[Server] 服务已关闭")


# 创建 FastAPI 应用
app = FastAPI(
    title="GPT-Researcher Service",
    description="统一 GPT-Researcher 微服务 - 支持并行调研、超时控制、故障恢复",
    version="1.2.2",
    lifespan=lifespan
)

# CORS 中间件（从 allow_origins=["*"] 收紧为环境变量配置）
_allowed_origins = os.environ.get("GPTR_CORS_ORIGINS", "http://localhost:8000,http://localhost:3000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(router, prefix="/api/v1")


@app.get("/")
async def root():
    """根路径"""
    return {
        "service": "GPT-Researcher Service",
        "version": "1.2.1",
        "docs": "/docs",
        "health": "/api/v1/health"
    }


if __name__ == "__main__":
    import uvicorn
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(_SERVICE_DIR, ".env"), override=False)
    except ImportError:
        pass

    # 绑定端口前先加载 .env/环境变量，避免 SERVICE_PORT 被忽略
    config.from_env()
    validate_bind_security(config.service.host)
    uvicorn.run(
        "gptr_service.main:app" if __package__ else "main:app",
        host=config.service.host,
        port=config.service.port,
        log_level=config.service.log_level.lower(),
        reload=False
    )
