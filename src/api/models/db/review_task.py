"""
审查任务表模型

存储审查任务信息及统计结果
"""

from typing import TYPE_CHECKING, Any

from sqlalchemy import Column, Text
from sqlalchemy.dialects.sqlite import JSON
from sqlmodel import Field, Relationship

from src.api.models.db.base import BaseSqlModel

if TYPE_CHECKING:
    from src.api.models.db.documents import Documents
    from src.api.models.db.review_result import ReviewResult
    from src.api.models.db.llm_config import LLMConfig


class ReviewTask(BaseSqlModel, table=True):
    """
    审查任务表 - 存储审查任务信息

    Attributes:
        id: 主键ID
        document_id: 关联文档ID
        llm_config_id: 使用的模型配置ID（可选）
        status: 任务状态
        dimensions: 审查维度列表
        task_info: 任务基本信息
        total_issues: 问题总数
        high_count: 高风险问题数
        medium_count: 中风险问题数
        low_count: 低风险问题数
        error_message: 错误信息
    """

    __tablename__ = "review_task"
    __table_args__ = {"comment": "审查任务表 - 存储审查任务信息及统计结果"}

    # 关联文档
    document_id: int = Field(
        ...,
        description="关联文档ID",
        foreign_key="documents.id",
        index=True,
        sa_column_kwargs={"comment": "关联文档ID"}
    )

    # 使用的模型配置
    llm_config_id: int | None = Field(
        default=None,
        foreign_key="llm_config.id",
        description="使用的模型配置ID",
        sa_column_kwargs={"comment": "使用的模型配置ID", "nullable": True}
    )

    # 任务状态
    status: str = Field(
        default="pending",
        description="任务状态: pending/processing/completed/failed",
        max_length=20,
        sa_column_kwargs={"comment": "任务状态"}
    )
    # 任务状态
    biz_type: str = Field(
        default="contract",
        description="业务类型: contract: 合同审查; construction_plan：施工方案审查",
        sa_column_kwargs={"comment": "业务类型"}
    )
    dimensions: list[str] = Field(
        sa_column=Column(JSON, nullable=False, default=[], comment="审查维度列表"),
        description="审查维度列表",
    )

    task_info: dict = Field(
        sa_column=Column(JSON, nullable=False, default={}, comment="任务基本信息"),
        description="任务基本信息"
    )

    # 统计信息
    total_issues: int = Field(
        default=0,
        description="问题总数",
        sa_column_kwargs={"comment": "问题总数"}
    )
    high_count: int = Field(
        default=0,
        description="高风险数",
        sa_column_kwargs={"comment": "高风险问题数"}
    )
    medium_count: int = Field(
        default=0,
        description="中风险数",
        sa_column_kwargs={"comment": "中风险问题数"}
    )
    low_count: int = Field(
        default=0,
        description="低风险数",
        sa_column_kwargs={"comment": "低风险问题数"}
    )

    # 错误信息
    error_message: str = Field(
        sa_column=Column(Text, nullable=False, default="", comment="错误信息"),
        description="错误信息（失败时）",
    )

    # 关联关系
    review_result: list["ReviewResult"] = Relationship(back_populates="review_task")
    llm_config: "LLMConfig" = Relationship()

    class Config:
        json_schema_extra = {
            "example": {
                "review_id": "review_xyz789",
                "document_id": 1,
                "status": "completed",
                "dimensions": ["text_symbol", "legal_clause", "subject", "project", "cost"],
                "total_issues": 23,
                "critical_count": 3,
                "warning_count": 12,
                "info_count": 8,
            }
        }
