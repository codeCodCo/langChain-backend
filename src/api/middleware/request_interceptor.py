import time
from urllib.parse import parse_qsl, urlencode

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from src.core.config import logger

class RequestInterceptor(BaseHTTPMiddleware):
    """
    请求拦截器
    """
    async def dispatch(self, request: Request, call_next):
        # 请求前处理
        start_time = time.time()

        response = await call_next(request)

        # 请求后处理：记录耗时
        process_time = time.time() - start_time
        logger.info(f"Request: {request.method} {request.url}, "
                    f"Status: {response.status_code}, Process Time: {process_time:.4f}s")
        response.headers["X-Process-Time"] = str(round(process_time, 4))

        return response


