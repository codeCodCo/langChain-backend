"""
统一API响应模型

定义所有API端点的标准响应格式。
"""

from datetime import datetime
from typing import Any, Generic, TypeVar, Optional
from uuid import uuid4

from pydantic import BaseModel, Field

T = TypeVar("T")

# 业务异常类
class BusinessError(Exception):
    def __init__(self, detail: str, status_code: Optional[int] = None, extra_data: dict = None):
        self.status_code = status_code if status_code is not None else 500
        self.detail = detail
        self.extra_data = extra_data or {}

class BaseResponse(BaseModel, Generic[T]):
    """
    通用响应模型

    所有成功API响应的基础模型。

    Attributes:
        success: 请求是否成功
        code: HTTP状态码，成功时为200
        message: 响应消息
        data: 响应数据，使用泛型支持任意类型
        timestamp: 响应时间戳
    """

    success: bool = Field(..., description="请求是否成功")
    code: int = Field(..., description="HTTP状态码")
    message: str = Field(..., description="响应消息")
    data: T | None = Field(None, description="响应数据")
    timestamp: int = Field(
        default_factory=lambda: int(datetime.now().timestamp()),
        description="响应时间戳",
    )


class ErrorResponse(BaseModel):
    """
    错误响应模型

    所有错误响应的统一格式。

    Attributes:
        success: 固定为False
        code: HTTP错误状态码
        message: 错误消息
        error_code: 错误代码标识，用于程序化处理
        error_detail: 详细错误信息（生产环境可能隐藏）
        request_id: 用于追踪请求的唯一标识
        timestamp: 响应时间戳
    """

    success: bool = Field(False, description="请求是否成功")
    code: int = Field(..., description="HTTP错误状态码")
    message: str = Field(..., description="错误消息")
    error_code: str = Field(..., description="错误代码标识")
    error_detail: str | None = Field(None, description="详细错误信息")
    request_id: str = Field(
        default_factory=lambda: str(uuid4()), description="请求追踪ID"
    )
    timestamp: int = Field(
        default_factory=lambda: int(datetime.now().timestamp()),
        description="响应时间戳",
    )

# 健康检查响应模型
class HealthResponse(BaseModel):
    """健康检查响应模型"""
    status: str = Field(..., description="服务状态")
    version: str = Field(..., description="版本号")
    environment: str = Field(..., description="运行环境")
    timestamp: datetime = Field(default_factory=datetime.now)

    class Config:
        json_schema_extra = {
            "example": {
                "status": "healthy",
                "version": "1.0.0",
                "environment": "production",
                "timestamp": "2024-01-01T00:00:00"
            }
        }

# 预定义的成功响应工厂函数
def success_response(
    data: Any | None = None,
    message: str = "操作成功",
    code: int = 200,
) -> BaseResponse[Any]:
    """
    创建成功响应

    Args:
        data: 响应数据
        message: 响应消息
        code: HTTP状态码

    Returns:
        BaseResponse: 成功响应对象
    """
    return BaseResponse[Any](
        success=True,
        code=code,
        message=message,
        data=data,
    )


# 预定义的错误响应工厂函数
def error_response(
    message: str,
    error_code: str,
    code: int = 500,
    error_detail: str | None = None,
) -> ErrorResponse:
    """
    创建错误响应

    Args:
        message: 错误消息
        error_code: 错误代码标识
        code: HTTP状态码
        error_detail: 详细错误信息

    Returns:
        ErrorResponse: 错误响应对象
    """
    return ErrorResponse(
        success=False,
        code=code,
        message=message,
        error_code=error_code,
        error_detail=error_detail,
    )


