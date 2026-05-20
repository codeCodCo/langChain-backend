"""
审查结果表模型

存储每个审查问题的详细信息
"""

from typing import TYPE_CHECKING, Any

from sqlalchemy import Column, Text
from sqlalchemy.dialects.sqlite import JSON
from sqlmodel import Field, Relationship

from src.api.models.db.base import BaseSqlModel

if TYPE_CHECKING:
    from src.api.models.db.documents import Documents
    from src.api.models.db.review_task import ReviewTask


class ReviewResult(BaseSqlModel, table=True):
    """
    审查结果表 - 存储每个审查问题
    """

    __tablename__ = "review_result"
    __table_args__ = {"comment": "审查结果表 - 存储每个审查问题的详细信息"}

    # 关联任务
    review_task_id: int = Field(
        ...,
        description="关联审查任务ID",
        foreign_key="review_task.id",
        index=True,
        sa_column_kwargs={"comment": "关联审查任务ID"}
    )
    review_task: "ReviewTask" = Relationship(back_populates="review_result")

    # 关联文档（冗余存储，便于查询）
    document_id: int = Field(
        ...,
        description="关联文档ID",
        foreign_key="documents.id",
        index=True,
        sa_column_kwargs={"comment": "关联文档ID"}
    )

    # 问题信息
    issue_id: str = Field(
        ...,
        description="问题唯一标识",
        max_length=50,
        index=True,
        sa_column_kwargs={"comment": "问题唯一标识"}
    )
    dimension: str = Field(
        ...,
        description="审查维度",
        max_length=20,
        index=True,
        sa_column_kwargs={"comment": "审查维度"}
    )
    level: str = Field(
        ...,
        description="问题级别: critical/warning/info",
        max_length=10,
        index=True,
        sa_column_kwargs={"comment": "问题级别"}
    )

    # 问题详情
    title: str = Field(
        ...,
        description="问题标题",
        max_length=200,
        sa_column_kwargs={"comment": "问题标题"}
    )
    description: str = Field(
        sa_column=Column(Text, nullable=False, comment="问题描述"),
        description="问题描述"
    )
    original_text: str = Field(
        sa_column=Column(Text, nullable=False, comment="原文内容"),
        description="原文内容"
    )
    suggestion: str = Field(
        sa_column=Column(Text, nullable=False, default="", comment="修改建议"),
        description="修改建议"
    )
    legal_basis: str = Field(
        sa_column=Column(Text, nullable=False, default="", comment="法律依据"),
        description="法律依据"
    )

    # 锚点位置 - JSON 存储 AnchorPosition 结构
    anchor: dict[str, Any] = Field(
        sa_column=Column(JSON, nullable=False, comment="原文锚点位置信息"),
        description="原文锚点位置信息",
    )

    # 忽略状态
    is_ignored: bool = Field(
        default=False,
        description="是否被忽略",
        sa_column_kwargs={"comment": "是否被忽略"}
    )

    class Config:
        json_schema_extra = {
            "example": {
                "review_task_id": 1,
                "document_id": 1,
                "issue_id": "iss_abc12345",
                "dimension": "text_symbol",
                "level": "warning",
                "title": "标点符号使用不规范",
                "description": "第3页第2段使用了英文逗号",
                "original_text": "甲方,乙方",
                "suggestion": "建议使用中文逗号：甲方，乙方",
                "legal_basis": "",
                "anchor": {
                    "page_number": 3,
                    "paragraph_index": 2,
                    "line_index": 0,
                    "text_snippet": "...甲方,乙方...",
                    "start_offset": 10,
                    "end_offset": 16,
                },
            }
        }
