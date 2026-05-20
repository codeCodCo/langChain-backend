"""
日志系统模块
实现结构化日志记录，包含请求追踪 ID
"""
import logging
import logging.handlers
import sys
from contextvars import ContextVar
from typing import Any
from pythonjsonlogger.json import JsonFormatter

from src.core.config.setting import settings



# 定义格式
DETAIL_FORMAT = '[%(asctime)s] [%(levelname)s] [%(name)s:%(lineno)d] - %(message)s'

# 上下文变量，用于存储请求追踪 ID
request_id_context: ContextVar[str | None] = ContextVar("request_id", default=None)


class RequestIdFilter(logging.Filter):
    """
    请求 ID 过滤器
    将请求 ID 添加到日志记录中
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """添加请求 ID 到日志记录"""
        record.request_id = request_id_context.get() or "N/A"
        return True


def setup_logging() -> logging.Logger:
    """
    设置日志系统
    根据配置选择 JSON 或文本格式
    """
    # 创建根日志记录器
    logger = logging.getLogger()
    logger.setLevel(getattr(logging, settings.log_level.upper()))

    # 清除现有的处理器
    logger.handlers.clear()

    # 控制台处理器
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(getattr(logging, settings.log_level.upper()))
    console_formatter = logging.Formatter(DETAIL_FORMAT)
    console_handler.setFormatter(console_formatter)
    console_handler.addFilter(RequestIdFilter())
    logger.addHandler(console_handler)

    # 配置第三方库的日志，避免重复输出
    # SQLAlchemy 在 echo=True 时会自己添加 handler，需要清除并统一使用根 logger
    for lib_name in ["sqlalchemy", "urllib3", "httpx", "httpcore"]:
        lib_logger = logging.getLogger(lib_name)
        lib_logger.handlers.clear()  # 清除自己的 handler
        lib_logger.propagate = False  # 传播到根 logger，由根 logger 统一处理

    # 如果配置了日志文件，添加文件处理器((按天轮转)
    if settings.log_path:
        from pathlib import Path
        log_path = Path(settings.log_path)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.TimedRotatingFileHandler(
            filename=log_path,
            when="midnight",  # 每天午夜轮转
            interval=1,
            backupCount=30,  # 保留最近30天
            encoding="utf-8",
            delay = True
        )
        file_handler.setLevel(logging.INFO)
        file_formatter = logging.Formatter(DETAIL_FORMAT)  # 文件里记详细点
        file_handler.setFormatter(file_formatter)
        file_handler.addFilter(RequestIdFilter())
        logger.addHandler(file_handler)

        # ---- 错误日志单独文件 ----
        error_file_handler = logging.handlers.RotatingFileHandler(
            filename=Path(log_path.parent) / "error.log",
            maxBytes=10 * 1024 * 1024,  # 10MB
            backupCount=5,
            encoding="utf-8",
            delay=True
        )
        error_file_handler.setLevel(logging.ERROR)  # 只记录ERROR及以上
        error_file_handler.setFormatter(logging.Formatter(DETAIL_FORMAT))
        logger.addHandler(error_file_handler)

    # 控制第三方库的日志噪音
    # 调整uvicorn日志
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    # 控制SQL日志
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

    return logger


class LazyLogger:
    """
    延迟日志记录器
    自动检测调用者的模块名，无需手动传递 __name__
    用法:
        from src.core.config import logger
        logger.info("message")  # 自动使用调用模块的名称

    性能优化：使用 sys._getframe() 代替 inspect.stack()，提升 10-20 倍
    """

    __slots__ = ()  # 减少 __dict__ 开销

    def _get_caller_info(self) -> tuple[logging.Logger, int]:
        """获取调用者的日志记录器和栈深度（高性能版本）"""
        # 从第 2 层开始查找（跳过 _get_caller_info 和 debug/info 等方法）
        frame = sys._getframe(2)
        stacklevel = 2

        while frame:
            module_name = frame.f_globals.get("__name__", "")
            if module_name and not module_name.startswith(("logging", "src.core.config.logger")):
                return logging.getLogger(module_name), stacklevel
            frame = frame.f_back
            stacklevel += 1

        return logging.getLogger("unknown"), 2

    def debug(self, msg: str, *args, **kwargs) -> None:
        logger_obj, stacklevel = self._get_caller_info()
        kwargs.setdefault('stacklevel', stacklevel)
        logger_obj.debug(msg, *args, **kwargs)

    def info(self, msg: str, *args, **kwargs) -> None:
        logger_obj, stacklevel = self._get_caller_info()
        kwargs.setdefault('stacklevel', stacklevel)
        logger_obj.info(msg, *args, **kwargs)

    def warning(self, msg: str, *args, **kwargs) -> None:
        logger_obj, stacklevel = self._get_caller_info()
        kwargs.setdefault('stacklevel', stacklevel)
        logger_obj.warning(msg, *args, **kwargs)

    def error(self, msg: str, *args, **kwargs) -> None:
        logger_obj, stacklevel = self._get_caller_info()
        kwargs.setdefault('stacklevel', stacklevel)
        logger_obj.error(msg, *args, **kwargs)

    def exception(self, msg: str, *args, **kwargs) -> None:
        logger_obj, stacklevel = self._get_caller_info()
        kwargs.setdefault('stacklevel', stacklevel)
        logger_obj.exception(msg, *args, **kwargs)

    def critical(self, msg: str, *args, **kwargs) -> None:
        logger_obj, stacklevel = self._get_caller_info()
        kwargs.setdefault('stacklevel', stacklevel)
        logger_obj.critical(msg, *args, **kwargs)


# 初始化日志系统
setup_logging()

# 全局日志记录器（自动检测调用模块名）
logger = LazyLogger()
