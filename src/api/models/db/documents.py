"""
文档表模型

存储上传的合同文档信息
"""

from typing import TYPE_CHECKING

from sqlalchemy import Column, Text
from sqlalchemy.dialects.sqlite import JSON
from sqlmodel import Field, Relationship

from src.api.models.db.base import BaseSqlModel

if TYPE_CHECKING:
    from src.api.models.db.review_result import ReviewResult
    from src.api.models.db.review_task import ReviewTask
    from src.api.models.db.text_block import TextBlocks


class Documents(BaseSqlModel, table=True):
    """
    文档表 - 存储上传的合同文档信息
    """

    __tablename__ = "documents"
    __table_args__ = {"comment": "文档表 - 存储上传的合同文档信息"}

    # 业务字段
    filename: str = Field(
        ...,
        description="原始文件名",
        max_length=255,
        sa_column_kwargs={"comment": "原始文件名"}
    )
    document_type: str = Field(
        ...,
        description="文档类型",
        max_length=100,
        sa_column_kwargs={"comment": "文档类型"}
    )
    document_biz_type: str = Field(
        ...,
        description="业务类型: construct：合同、construction_plan：施工方案 等",
        max_length=50,
        sa_column_kwargs={"comment": "业务类型"}
    )
    total_pages: int = Field(
        default=1,
        description="总页数",
        sa_column_kwargs={"comment": "总页数"}
    )
    file_size: int = Field(
        default=0,
        description="文件大小（字节）",
        sa_column_kwargs={"comment": "文件大小（字节）"}
    )
    file_path: str = Field(
        ...,
        description="文件存储路径",
        max_length=500,
        sa_column_kwargs={"comment": "文件存储路径"}
    )
    file_hash: str = Field(
        ...,
        description="文件哈希值",
        max_length=64,
        sa_column_kwargs={"comment": "文件哈希值（SHA256）"}
    )
    # 原始文件信息（用于生成带批注文档）
    original_format: str = Field(
        default="pdf",
        description="原始文件格式: pdf/docx",
        max_length=10,
        sa_column_kwargs={"comment": "原始文件格式"}
    )
    original_path: str = Field(
        default="",
        description="原始文件路径（DOCX转换PDF时保留原文件）",
        max_length=500,
        sa_column_kwargs={"comment": "原始文件路径"}
    )

    # 解析结果 - 使用 SQLAlchemy Column 以支持 Text 类型
    raw_markdown: str = Field(
        sa_column=Column(Text, nullable=False, default="", comment="原始Markdown内容"),
        description="原始Markdown内容",
    )
    meta_data: dict = Field(
        sa_column=Column(JSON, nullable=False, default={}, comment="文档元数据"),
        description="文档元数据",
    )

    # 关联关系
    text_blocks: list["TextBlocks"] = Relationship(back_populates="document")

    class Config:
        json_schema_extra = {
            "example": {
                "filename": "施工合同.docx",
                "document_type": ".docx",
                "document_biz_type": "dto",
                "total_pages": 15,
                "file_size": 1024000,
                "file_path": "/uploads/doc_abc123.docx",
                "file_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
                "raw_markdown": "# 合同内容...",
                "meta_data": {"structure": [{"id": "p_1", "type": "paragraph", "index": 1, "content": "合同编号："}]},
            }
        }
