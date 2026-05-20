from typing import Any

from sqlalchemy import Column, Text, JSON as SA_JSON
from sqlmodel import Field

from src.api.models.db.base import BaseSqlModel


class ChatMessage(BaseSqlModel, table=True):
    """
    对话消息模型
    """
    # 对话内容
    role: str = Field(default="", description="对话角色")
    content: str = Field(default="", sa_column=Column(Text), description="对话内容")
    session_id: int = Field(default=0, description="审查id", index=True)

    # 响应ID（用于上下文缓存）
    response_id: str = Field(default="", description="LLM返回的对话ID")

    # token等使用信息
    extra_info: dict[str, Any] = Field(default={}, sa_column=Column(SA_JSON), description="LLM返回的额外信息")

