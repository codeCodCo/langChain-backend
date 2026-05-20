"""Checkpointer 工厂模块。

提供多种后端的 Checkpointer 创建功能，支持内存和 PostgreSQL 持久化。
"""
from typing import Optional
from psycopg_pool import AsyncConnectionPool
from src.core.config import logger, settings

# 延迟导入，避免未安装依赖时报错
_AsyncPostgresSaver = None
_AsyncConnectionPool = None


def _import_postgres_deps():
    """延迟导入 PostgreSQL 依赖。"""
    global _AsyncPostgresSaver, _AsyncConnectionPool
    if _AsyncPostgresSaver is None:
        try:
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
            from psycopg_pool import AsyncConnectionPool
            _AsyncPostgresSaver = AsyncPostgresSaver
            _AsyncConnectionPool = AsyncConnectionPool
        except ImportError as e:
            raise ImportError(
                "PostgreSQL checkpointer requires 'langgraph-checkpoint-postgres' and 'psycopg-pool'. "
                "Install with: pip install langgraph-checkpoint-postgres psycopg-pool"
            ) from e
    return _AsyncPostgresSaver, _AsyncConnectionPool


class CheckpointerFactory:
    """
    Checkpointer 工厂类。

    根据配置创建不同后端的 Checkpointer 实例。
    支持 memory（默认）和 postgres 两种后端。
    """

    _pool: Optional[AsyncConnectionPool] = None
    _checkpointer: Optional[object] = None

    @classmethod
    async def create_postgres_checkpointer(cls):
        """
        创建 PostgreSQL Checkpointer。

        使用连接池管理数据库连接，支持复用。
        Returns:
            AsyncPostgresSaver 实例
        """
        async_postgres_saver, async_connection_pool = _import_postgres_deps()

        if cls._pool is None:
            cls._pool = async_connection_pool(
                conninfo=settings.database_url,
                max_size=settings.postgres_pool_size,
                kwargs={"autocommit": True, "prepare_threshold": 0},
                open=False,
            )
            await cls._pool.open()
            await cls._pool.wait()
            logger.info("PostgreSQL connection pool created")

        if cls._checkpointer is None:
            cls._checkpointer = async_postgres_saver(cls._pool)
            await cls._checkpointer.setup()
            logger.info("PostgreSQL checkpointer initialized")

        return cls._checkpointer

    @classmethod
    async def close(cls) -> None:
        """
        关闭连接池。

        应在应用关闭时调用，释放数据库连接资源。
        """
        if cls._pool is not None:
            await cls._pool.close()
            cls._pool = None
            cls._checkpointer = None
            logger.info("PostgreSQL connection pool closed")

    @classmethod
    def get_checkpointer(cls):
        """
        获取当前的 Checkpointer 实例。

        Returns:
            当前 Checkpointer 实例，如果未初始化则返回 None
        """
        return cls._checkpointer


async def get_checkpointer():
    """
    获取 Checkpointer 实例的便捷函数。

    根据配置自动选择后端。

    Returns:
        Checkpointer 实例
    """
    return await CheckpointerFactory.create_postgres_checkpointer()
