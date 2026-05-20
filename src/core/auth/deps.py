"""认证依赖注入"""

from fastapi import Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from src.core.auth.jwt_handler import verify_token
from src.core.db.database import db_session
from src.api.models.db.user import User
from src.api.models.response import BusinessError

security = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    session: AsyncSession = Depends(db_session),
) -> User:
    """
    获取当前登录用户

    用于 API 路由依赖注入，验证 Token 并返回用户对象

    Raises:
        BusinessError: 401 - 未提供 Token、Token 无效或用户不存在

    Returns:
        User: 当前登录用户
    """
    if not credentials:
        raise BusinessError("未提供认证令牌", 401)

    token = credentials.credentials
    user_id = verify_token(token)

    if not user_id:
        raise BusinessError("无效的认证令牌", 401)

    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise BusinessError("用户不存在", 401)

    return user
