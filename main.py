import uvicorn

from src.core.config import settings

def main() -> None:
    """启动 API 服务"""
    uvicorn.run(
        "src.api.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        reload_includes=["src/"],
        access_log=True,
        log_level=settings.log_level.lower(),
        log_config=None,  # 使用项目日志配置，错误会写入 error.log
    )


if __name__ == "__main__":
    main()
