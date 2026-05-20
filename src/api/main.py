"""
企业级 LangChain 1.0 + FastAPI 框架 - 应用入口

运行方式:
    uvicorn src.main:app --reload
    或
    python -m src.main
"""
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from src.api.middleware.request_interceptor import RequestInterceptor
from src.core.db.database import init_db, close_db
from src.api.routers import health, agent, contract, auth, llm, chat, construction, document
from src.core.config import settings

from src.core.config.logger import logger


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """应用生命周期管理"""
    # 启动时执行
    logger.info("应用启动中...")
    logger.info(f"环境: {settings.environment.value}")
    logger.info(f"监听地址: {settings.host}:{settings.port}")
    logger.info(f"API 文档: http://{settings.host}:{settings.port}/docs")
    logger.info(f"日志等级: {settings.log_level}")

    # 数据库连接初始化
    await init_db()

    yield

    # 数据库连接关闭
    await close_db()
    logger.info("数据库连接已关闭")

    # 关闭时执行
    logger.info("应用关闭")


def create_app() -> FastAPI:
    """创建 FastAPI 应用实例"""
    # 创建应用
    _app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Enterprise LangChain 1.0 + FastAPI Framework",
        debug=settings.debug,
        lifespan=lifespan,
    )

    # 配置 CORS
    _app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=settings.cors_allow_credentials,
        allow_methods=settings.cors_allow_methods_list,
        allow_headers=settings.cors_allow_headers_list,
    )

    # 注册路由
    _app.include_router(health.router, prefix="/api/v1")
    _app.include_router(agent.router, prefix="/api/v1")
    _app.include_router(contract.router, prefix="/api/v1")
    _app.include_router(auth.router, prefix="/api/v1")
    _app.include_router(llm.router, prefix="/api/v1")
    _app.include_router(chat.router, prefix="/api/v1")
    _app.include_router(document.router, prefix="/api/v1")
    _app.include_router(construction.router, prefix="/api/v1")

    # 注册全局异常处理器
    from src.api.middleware.exception_handler import register_exception_handlers
    register_exception_handlers(_app)
    _app.add_middleware(RequestInterceptor)

    logger.info("应用创建完成")
    return _app


# 创建应用实例
app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "src.api.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        log_level=settings.log_level.lower(),
    )
