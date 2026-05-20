import uuid
from datetime import datetime
from typing import Optional

from pydantic import field_validator
from sqlmodel import Field, SQLModel


def generate_uuid() -> str:
    """生成UUID字符串"""
    return str(uuid.uuid4())

class BaseSqlModel(SQLModel):
    """通用基础模型 - 包含主键、创建时间、更新时间，仅作为父类被继承"""
    id: Optional[int] = Field(
        default=None,
        primary_key=True,
        description="主键ID",
        sa_column_kwargs={"comment": "主键ID"}
    )
    created_at: datetime = Field(
        default_factory=datetime.now,
        description="创建时间",
        sa_column_kwargs={"comment": "创建时间"}
    )
    updated_at: datetime = Field(
        default_factory=datetime.now,
        description="更新时间",
        sa_column_kwargs={"comment": "更新时间"}
    )

    @field_validator("updated_at", mode="before")
    @classmethod
    def set_updated_at(cls, v):
        return v or datetime.now()
