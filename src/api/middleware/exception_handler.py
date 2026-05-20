"""
全局异常处理器

统一处理应用中的所有异常，返回标准化的错误响应。
"""

import traceback
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

from src.api.models.response import BusinessError, ErrorResponse
from src.core.config import settings, logger

# 错误代码映射
ERROR_CODES = {
    # 业务错误
    "biz_error": "BIZ_ERROR",
    # 验证错误
    "validation_error": "VALIDATION_ERROR",
    "validation_missing_field": "VALIDATION_MISSING_FIELD",
    "validation_invalid_type": "VALIDATION_INVALID_TYPE",
    "validation_invalid_value": "VALIDATION_INVALID_VALUE",
    # HTTP 错误
    "http_bad_request": "HTTP_BAD_REQUEST",
    "http_unauthorized": "HTTP_UNAUTHORIZED",
    "http_forbidden": "HTTP_FORBIDDEN",
    "http_not_found": "HTTP_NOT_FOUND",
    "http_method_not_allowed": "HTTP_METHOD_NOT_ALLOWED",
    "http_conflict": "HTTP_CONFLICT",
    "http_unprocessable_entity": "HTTP_UNPROCESSABLE_ENTITY",
    "http_too_many_requests": "HTTP_TOO_MANY_REQUESTS",
    # 服务器错误
    "internal_error": "INTERNAL_ERROR",
    "database_error": "DATABASE_ERROR",
    "external_service_error": "EXTERNAL_SERVICE_ERROR",
}



def create_error_response(
    message: str,
    error_code: str,
    status_code: int,
    error_detail: str | None = None,
) -> Response:
    """
    创建标准化的错误响应

    Args:
        message: 用户友好的错误消息
        error_code: 错误代码标识
        status_code: HTTP状态码
        error_detail: 详细错误信息（生产环境可能隐藏）

    Returns:
        Response: FastAPI 响应对象
    """
    # 在生产环境中隐藏详细的错误信息
    detail = error_detail if settings.is_development else None

    error_response = ErrorResponse(
        success=False,
        code=status_code,
        message=message,
        error_code=error_code,
        error_detail=detail,
    )

    return Response(
        content=error_response.model_dump_json(),
        status_code=status_code,
        media_type="application/json",
    )


def register_exception_handlers(app: FastAPI) -> None:
    """
    注册所有异常处理器到 FastAPI 应用

    Args:
        app: FastAPI 应用实例
    """

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> Response:
        """处理请求验证错误"""
        errors = exc.errors()
        error_details: list[dict[str, Any]] = []

        for error in errors:
            error_details.append(
                {
                    "field": ".".join(str(loc) for loc in error["loc"]),
                    "message": error["msg"],
                    "type": error["type"],
                }
            )

        logger.error(f"请求验证错误: {request.url} - 错误详情: {error_details}")

        return create_error_response(
            message="请求参数验证失败",
            error_code=ERROR_CODES["validation_error"],
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            error_detail=str(errors),
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> Response:
        """处理 HTTP 异常"""
        # 根据状态码映射错误代码
        error_code_map = {
            status.HTTP_400_BAD_REQUEST: ERROR_CODES["http_bad_request"],
            status.HTTP_401_UNAUTHORIZED: ERROR_CODES["http_unauthorized"],
            status.HTTP_403_FORBIDDEN: ERROR_CODES["http_forbidden"],
            status.HTTP_404_NOT_FOUND: ERROR_CODES["http_not_found"],
            status.HTTP_405_METHOD_NOT_ALLOWED: ERROR_CODES["http_method_not_allowed"],
            status.HTTP_409_CONFLICT: ERROR_CODES["http_conflict"],
            status.HTTP_422_UNPROCESSABLE_ENTITY: ERROR_CODES["http_unprocessable_entity"],
            status.HTTP_429_TOO_MANY_REQUESTS: ERROR_CODES["http_too_many_requests"],
        }

        error_code = error_code_map.get(exc.status_code, ERROR_CODES["internal_error"])

        logger.error(f"HTTP异常: {exc.status_code} - {exc.detail} - {request.url}")

        return create_error_response(
            message=str(exc.detail),
            error_code=error_code,
            status_code=exc.status_code,
        )

    @app.exception_handler(ValidationError)
    async def pydantic_validation_error_handler(
        request: Request, exc: ValidationError
    ) -> Response:
        """处理 Pydantic 模型验证错误"""
        errors = exc.errors()
        error_details: list[dict[str, Any]] = []

        for error in errors:
            error_details.append(
                {
                    "field": ".".join(str(loc) for loc in error["loc"]),
                    "message": error["msg"],
                    "type": error["type"],
                }
            )

        logger.error(f"Pydantic 验证错误: {request.url} - 错误详情: {error_details}")

        return create_error_response(
            message="数据验证失败",
            error_code=ERROR_CODES["validation_error"],
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            error_detail=str(errors),
        )

    @app.exception_handler(BusinessError)
    async def business_exception_handler(
        request: Request, exc: BusinessError
    ) -> Response:
        """处理自定义业务异常"""
        logger.error(
            f"业务异常: {exc.status_code} - {exc.detail} - {request.url} - 额外信息: {exc.extra_data}"
        )

        return create_error_response(
            message=exc.detail,
            error_code=ERROR_CODES["biz_error"],
            status_code=exc.status_code,
        )

    @app.exception_handler(Exception)
    async def general_exception_handler(request: Request, exc: Exception) -> Response:
        """处理通用异常（兜底处理器）"""
        # 记录详细的错误日志
        logger.error(
            f"未捕获的异常: {request.url}\n"
            f"异常类型: {type(exc).__name__}\n"
            f"异常信息: {str(exc)}\n"
            f"堆栈跟踪:\n{traceback.format_exc()}"
        )

        return create_error_response(
            message="服务器内部错误",
            error_code=ERROR_CODES["internal_error"],
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_detail=f"{type(exc).__name__}: {str(exc)}",
        )

    logger.info("全局异常处理器注册完成")
