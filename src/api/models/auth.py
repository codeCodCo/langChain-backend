"""认证相关请求/响应模型"""

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    """登录请求"""

    code: str = Field(..., description="用户编码")
    password: str = Field(..., description="密码")


class UserCreate(BaseModel):
    """创建用户请求"""

    name: str = Field(..., description="用户名")
    code: str = Field(..., description="用户编码")
    password: str = Field(..., description="密码")


class UserUpdate(BaseModel):
    """更新用户请求"""

    name: str | None = Field(None, description="用户名")


class PasswordUpdate(BaseModel):
    """修改密码请求"""

    old_password: str = Field(..., description="原密码")
    new_password: str = Field(..., description="新密码")


class UserResponse(BaseModel):
    """用户信息响应"""

    id: int = Field(..., description="用户 ID")
    name: str = Field(..., description="用户名")
    code: str = Field(..., description="用户编码")


class LoginResponse(BaseModel):
    """登录响应"""

    token: str = Field(..., description="JWT Token")
    user: UserResponse = Field(..., description="用户信息")
