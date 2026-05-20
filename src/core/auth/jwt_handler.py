"""JWT Token 生成和验证"""

from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt

from src.core.config import settings


def create_token(user_id: int) -> str:
    """
    生成 JWT Token

    Args:
        user_id: 用户 ID

    Returns:
        JWT Token 字符串
    """
    payload = {
        "sub": str(user_id),
        "exp": datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes),
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def verify_token(token: str) -> int | None:
    """
    验证 JWT Token

    Args:
        token: JWT Token 字符串

    Returns:
        用户 ID，无效返回 None
    """
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
        user_id = payload.get("sub")
        if user_id is None:
            return None
        return int(user_id)
    except (JWTError, ValueError, TypeError):
        return None
