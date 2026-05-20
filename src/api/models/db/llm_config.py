"""
LLM 大模型配置表模型

存储大模型配置信息，支持多模型管理
"""

from typing import TYPE_CHECKING

from sqlmodel import Field, Relationship

from src.api.models.db.base import BaseSqlModel

if TYPE_CHECKING:
    from src.api.models.db.user import User


class LLMConfig(BaseSqlModel, table=True):
    """
    LLM 大模型配置表 - 存储大模型配置信息

    Attributes:
        id: 主键ID
        name: 模型显示名称，如 "GPT-4o"
        provider: 模型提供商：openai / anthropic / ollama
        model_id: 模型标识，如 gpt-4o、claude-sonnet-4-6
        api_key: API密钥（加密存储）
        base_url: API基础URL，用于私有部署
        is_active: 是否启用
        is_default: 是否为默认模型
        created_by: 创建者用户ID
    """

    __tablename__ = "llm_config"
    __table_args__ = {"comment": "LLM大模型配置表"}

    name: str = Field(
        ...,
        description="模型显示名称",
        max_length=100,
        sa_column_kwargs={"comment": "模型显示名称"}
    )
    provider: str = Field(
        ...,
        description="模型提供商",
        max_length=50,
        sa_column_kwargs={"comment": "模型提供商: openai/anthropic/ollama"}
    )
    model_id: str = Field(
        ...,
        description="模型标识",
        max_length=100,
        sa_column_kwargs={"comment": "模型标识"}
    )
    api_key: str = Field(
        ...,
        description="API密钥",
        sa_column_kwargs={"comment": "API密钥(加密存储)"}
    )
    base_url: str | None = Field(
        default=None,
        description="API基础URL",
        max_length=500,
        sa_column_kwargs={"comment": "API基础URL(私有部署用)", "nullable": True}
    )
    is_active: bool = Field(
        default=True,
        description="是否启用",
        sa_column_kwargs={"comment": "是否启用"}
    )
    is_default: bool = Field(
        default=False,
        description="是否为默认模型",
        sa_column_kwargs={"comment": "是否为默认模型"}
    )
    created_by: int = Field(
        ...,
        foreign_key="user.id",
        description="创建者用户ID",
        sa_column_kwargs={"comment": "创建者用户ID"}
    )

    # 关联关系
    creator: "User" = Relationship()

    class Config:
        json_schema_extra = {
            "example": {
                "name": "GPT-4o",
                "provider": "openai",
                "model_id": "gpt-4o",
                "api_key": "sk-xxx",
                "base_url": None,
                "is_active": True,
                "is_default": True,
                "created_by": 1,
            }
        }
