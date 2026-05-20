"""
对话会话表模型

存储用户对话会话信息
"""

from typing import TYPE_CHECKING

from sqlmodel import (
    Field,
    Relationship,
)

from src.api.models.db.base import BaseSqlModel

if TYPE_CHECKING:
    from src.api.models.db.user import User
    from src.api.models.db.review_task import ReviewTask
    from src.api.models.db.llm_config import LLMConfig


class ChatSession(BaseSqlModel, table=True):
    """
    对话会话表 - 存储用户对话会话信息

    Attributes:
        id: 主键ID
        user_id: 用户ID
        review_task_id: 关联的审查任务ID（可选）
        name: 会话名称
        thread_id: LangGraph会话线程ID
        llm_config_id: 使用的模型配置ID（可选）
        created_at: 创建时间
        updated_at: 更新时间
    """

    __tablename__ = "chat_session"
    __table_args__ = {"comment": "对话会话表"}

    user_id: int = Field(
        ...,
        foreign_key="user.id",
        description="用户ID",
        index=True,
        sa_column_kwargs={"comment": "用户ID"}
    )
    review_task_id: int | None = Field(
        default=None,
        foreign_key="review_task.id",
        description="关联的审查任务ID",
        index=True,
        sa_column_kwargs={"comment": "关联的审查任务ID", "nullable": True}
    )
    name: str = Field(
        default="",
        description="会话名称",
        max_length=200,
        sa_column_kwargs={"comment": "会话名称"}
    )
    thread_id: str | None = Field(
        default=None,
        description="LangGraph会话线程ID",
        max_length=100,
        sa_column_kwargs={"comment": "LangGraph会话线程ID", "nullable": True}
    )
    llm_config_id: int | None = Field(
        default=None,
        foreign_key="llm_config.id",
        description="使用的模型配置ID",
        sa_column_kwargs={"comment": "使用的模型配置ID", "nullable": True}
    )

    # 关联关系
    user: "User" = Relationship(back_populates="sessions")
    review_task: "ReviewTask" = Relationship()
    llm_config: "LLMConfig" = Relationship()
