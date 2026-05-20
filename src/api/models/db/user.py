"""定义用户表的数据库结构，并处理密码安全，这个对应数据库中的'user'表格"""

from typing import (
    TYPE_CHECKING,
)

import bcrypt  #专门用于哈希密码加密的库
from sqlmodel import (
    Field,
    Relationship,
)

from src.api.models.db.base import BaseSqlModel

if TYPE_CHECKING:
    from src.api.models.db.chat_session import ChatSession


class User(BaseSqlModel, table=True):
    """
    # 定义 User 类，继承自 BaseModel，并且设置 table=True 表示这是一个 SQLModel 的数据库表模型。
    # 文档字符串说明了模型的用途和各个属性：
    # - id: 主键，用户的唯一标识。
    # - email: 用户的邮箱，必须唯一。
    # - hashed_password: 经过 bcrypt 哈希加密后的密码（绝不存储明文密码）。
    # - created_at: 用户账户创建时间（从 BaseModel 继承而来）。
    # - sessions: 与该用户关联的所有聊天会话（一对多关系）。
    """

    name: str = Field(description="用户名")
    code: str = Field(description="用户编码", index=True)
    email: str = Field(description="用户邮箱")
    hashed_password: str# 存储经过 bcrypt 哈希后的密码字符串。注意：这里直接存储哈希值，而不是明文密码。
    # 定义与 Session 模型的一对多关系：
    sessions: list["ChatSession"] = Relationship(back_populates="user")

    def verify_password(self, password: str) -> bool:
        """用于验证用户输入的明文密码是否与存储的哈希值匹配"""
        return bcrypt.checkpw(password.encode("utf-8"), self.hashed_password.encode("utf-8"))

    @staticmethod
    def hash_password(password: str) -> str:
        """Hash a password using bcrypt."""
        salt = bcrypt.gensalt()
        return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")

