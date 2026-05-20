"""
用户认证 API 路由

提供登录、用户管理等功能
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from src.api.models import success_response
from src.api.models.response import BusinessError
from src.api.models.db.user import User
from src.api.models.auth import (
    LoginRequest,
    LoginResponse,
    UserResponse,
    UserCreate,
    UserUpdate,
    PasswordUpdate,
)
from src.core.auth.jwt_handler import create_token
from src.core.auth.deps import get_current_user
from src.core.db.database import db_session
from src.core.config.logger import logger

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
async def login(
    request: LoginRequest,
    session: AsyncSession = Depends(db_session),
):
    """
    用户登录

    使用用户编码和密码登录，成功返回 JWT Token
    """
    # 查询用户
    result = await session.execute(select(User).where(User.code == request.code))
    user = result.scalar_one_or_none()

    if not user:
        raise BusinessError("用户不存在", 400)

    # 验证密码
    if not user.verify_password(request.password):
        raise BusinessError("密码错误", 400)

    # 生成 Token
    token = create_token(user.id)

    logger.info(f"用户登录成功: code={user.code}")

    return success_response(
        data={
            "token": token,
            "user": UserResponse(id=user.id, name=user.name, code=user.code),
        }
    )


@router.get("/me")
async def get_current_user_info(current_user: User = Depends(get_current_user)):
    """获取当前登录用户信息"""
    return success_response(
        data=UserResponse(id=current_user.id, name=current_user.name, code=current_user.code)
    )


@router.get("/users")
async def get_users(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """获取用户列表"""
    result = await session.execute(
        select(User.id, User.name, User.code).order_by(User.id)
    )
    rows = result.all()

    users = [UserResponse(id=row.id, name=row.name, code=row.code) for row in rows]

    return success_response(data={"items": users, "total": len(users)})


@router.post("/users")
async def create_user(
    request: UserCreate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """创建用户"""
    # 检查 code 是否已存在
    result = await session.execute(select(User).where(User.code == request.code))
    if result.scalar_one_or_none():
        raise BusinessError("用户编码已存在", 400)

    # 创建用户
    hashed_password = User.hash_password(request.password)
    user = User(
        name=request.name,
        code=request.code,
        hashed_password=hashed_password,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)

    logger.info(f"创建用户成功: code={user.code}, by={current_user.code}")

    return success_response(
        message="用户创建成功",
        data=UserResponse(id=user.id, name=user.name, code=user.code),
    )


@router.put("/users/{user_id}")
async def update_user(
    user_id: int,
    request: UserUpdate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """更新用户信息"""
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise BusinessError("用户不存在", 400)

    if request.name is not None:
        user.name = request.name

    await session.commit()
    await session.refresh(user)

    logger.info(f"更新用户成功: code={user.code}, by={current_user.code}")

    return success_response(
        message="用户信息更新成功",
        data=UserResponse(id=user.id, name=user.name, code=user.code),
    )


@router.put("/users/{user_id}/password")
async def update_password(
    user_id: int,
    request: PasswordUpdate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """修改密码"""
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise BusinessError("用户不存在", 400)

    # 验证原密码
    if not user.verify_password(request.old_password):
        raise BusinessError("原密码错误", 400)

    # 更新密码
    user.hashed_password = User.hash_password(request.new_password)
    await session.commit()

    logger.info(f"修改密码成功: code={user.code}, by={current_user.code}")

    return success_response(message="密码修改成功")
