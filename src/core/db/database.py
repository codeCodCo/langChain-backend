
import json
import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator, Optional

from sqlalchemy import AsyncAdaptedQueuePool, text
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine, AsyncEngine
)
from sqlalchemy.ext.declarative import declarative_base
from sqlmodel import SQLModel

from src.core.config import settings, logger

# 配置 SQLAlchemy 日志，使用 echo_pool 代替 echo 以避免重复日志
# 并确保日志传播到根 logger
# _sqlalchemy_logger = logging.getLogger("sqlalchemy.engine")
# _sqlalchemy_logger.handlers.clear()
# _sqlalchemy_logger.propagate = True

_engine: Optional[AsyncEngine] = None
_session_factory: Optional[async_sessionmaker[AsyncSession]] = None
Base = declarative_base()

async def init_db() -> None:
    global _engine, _session_factory
    if _engine is not None:
        return

    _engine = create_async_engine(
        settings.database_url_async,
        poolclass=AsyncAdaptedQueuePool,
        pool_size=settings.postgres_pool_size,
        max_overflow=settings.postgres_max_overflow,
        pool_pre_ping=True,
        echo=settings.is_development,
        # 配置 JSON 序列化器，确保 Unicode 字符不被转义
        json_serializer=lambda obj: json.dumps(obj, ensure_ascii=False),
        json_deserializer=lambda obj: json.loads(obj),
    )

    # SQLAlchemy echo=True 会自动添加 handler，需要清除以避免重复日志
    # _sqlalchemy_logger.handlers.clear()

    _session_factory = async_sessionmaker(_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)

    # 第一次初始化
    # await init_tables()


async def init_tables():
    async with _engine.begin() as conn:
        # 启用pgvector扩展
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        # 创建所有表
        await conn.run_sync(SQLModel.metadata.create_all)
    logger.info("数据库初始化完成")


async def close_db() -> None:
    global _engine, _session_factory
    if _engine:
        await _engine.dispose()
        _engine = None
        _session_factory = None
    logger.info("Database connection closed")


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI 依赖注入用的数据库会话生成器。

    用于 Depends(get_db_session)，不要直接调用。

    Yields:
        AsyncSession: 异步数据库会话
    """
    if _session_factory is None:
        await init_db()

    async with _session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise

@asynccontextmanager
async def get_background_session() -> AsyncGenerator[AsyncSession, None]:
    """
    后台任务专用的数据库会话上下文管理器。
    """
    if _session_factory is None:
        await init_db()

    async with _session_factory() as session:
        try:
            yield session
        except InvalidRequestError as e:
            # 数据已经提交，只是会话关闭时机问题
            if "close()" in str(e) and "commit()" in str(e):
                logger.debug(f"后台会话状态冲突（已忽略）: {e}")
            else:
                await session.rollback()
                raise
        except Exception:
            await session.rollback()
            raise

# FastAPI 依赖注入使用
db_session = get_session