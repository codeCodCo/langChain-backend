"""
文本块表模型

存储文档解析后的文本块，保留位置信息用于原文定位
"""

from typing import TYPE_CHECKING

from sqlalchemy import Column, Text
from sqlalchemy.dialects.sqlite import JSON
from sqlmodel import Field, Relationship

from src.api.models.db.base import BaseSqlModel

if TYPE_CHECKING:
    from src.api.models.db.documents import Documents


class TextBlocks(BaseSqlModel, table=True):
    """
    文本块表 - 存储文档解析后的文本块（保留位置信息）
    """

    __tablename__ = "text_blocks"
    __table_args__ = {"comment": "文本块表 - 存储文档解析后的文本块及位置信息"}

    # 关联文档
    document_id: int = Field(
        ...,
        description="关联文档ID",
        foreign_key="documents.id",
        index=True,
        sa_column_kwargs={"comment": "关联文档ID"}
    )

    # 位置信息
    block_id: str = Field(
        ...,
        description="块唯一标识",
        max_length=50,
        index=True,
        sa_column_kwargs={"comment": "块唯一标识"}
    )
    page_number: int = Field(
        ...,
        description="页码（从1开始）",
        sa_column_kwargs={"comment": "页码"}
    )
    paragraph_index: int = Field(
        ...,
        description="段落索引",
        sa_column_kwargs={"comment": "段落索引"}
    )
    line_index: int = Field(
        default=0,
        description="行索引",
        sa_column_kwargs={"comment": "行索引"}
    )
    bbox: dict = Field(
        sa_column=Column(JSON, nullable=False, default={}, comment="边界框坐标"),
        description="边界框坐标 {x, y, width, height}",
    )

    # 内容
    content: str = Field(
        sa_column=Column(Text, nullable=False, comment="文本内容"),
        description="文本内容",
    )
    block_type: str = Field(
        default="text",
        description="块类型: text/title/table/list",
        max_length=20,
        sa_column_kwargs={"comment": "块类型"}
    )

    # 关联关系
    document: "Documents" = Relationship(back_populates="text_blocks")

    class Config:
        json_schema_extra = {
            "example": {
                "document_id": 1,
                "block_id": "doc_abc123_block_0",
                "page_number": 1,
                "paragraph_index": 0,
                "line_index": 0,
                "content": "甲方：某某建筑公司",
                "block_type": "text",
                "bbox": {"x": 100, "y": 200, "width": 300, "height": 20},
            }
        }
