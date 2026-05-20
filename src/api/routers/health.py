"""
健康检查路由

提供服务状态检查端点。
"""

from fastapi import APIRouter

from src.api.models import HealthResponse
from src.core.config import settings

router = APIRouter(prefix="/health", tags=["health"])


@router.get("", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """
    健康检查端点

    Returns:
        HealthResponse: 服务健康状态
    """
    return HealthResponse(
        status="healthy",
        version="0.1.0",
        environment=settings.environment,
    )

