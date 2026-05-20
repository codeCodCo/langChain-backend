"""对话相关请求/响应模型"""

from datetime import datetime

from pydantic import BaseModel, Field


class ChatSessionCreate(BaseModel):
    """创建会话请求"""

    review_task_id: int | None = Field(None, description="关联的审查任务ID")
    name: str | None = Field(None, description="会话名称", max_length=200)
    llm_config_id: int | None = Field(None, description="使用的模型配置ID")


class ChatSessionUpdate(BaseModel):
    """更新会话请求"""

    name: str | None = Field(None, description="会话名称", max_length=200)


class ChatMessageSend(BaseModel):
    """发送消息请求"""

    content: str = Field(..., description="消息内容")
    enable_thinking: bool = Field(False, description="是否启用思考")


class ChatSessionResponse(BaseModel):
    """会话响应"""

    id: int = Field(..., description="会话ID")
    user_id: int = Field(..., description="用户ID")
    review_task_id: int | None = Field(None, description="关联的审查任务ID")
    name: str = Field(..., description="会话名称")
    thread_id: str | None = Field(None, description="LangGraph线程ID")
    llm_config_id: int | None = Field(None, description="使用的模型配置ID")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")


class ChatMessageResponse(BaseModel):
    """消息响应"""

    id: int = Field(..., description="消息ID")
    session_id: int = Field(..., description="会话ID")
    role: str = Field(..., description="角色: user/assistant")
    content: str = Field(..., description="消息内容")
    created_at: datetime = Field(..., description="创建时间")


class ChatSessionListResponse(BaseModel):
    """会话列表响应"""

    items: list[ChatSessionResponse] = Field(..., description="会话列表")
    total: int = Field(..., description="总数")


class ChatMessageListResponse(BaseModel):
    """消息列表响应"""

    items: list[ChatMessageResponse] = Field(..., description="消息列表")
    total: int = Field(..., description="总数")
