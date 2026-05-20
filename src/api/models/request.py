# web_app/langchain_demo/schemas/query_schema.py
import uuid
from typing import Any, Union

from pydantic import BaseModel, Field

from src.core.config import LLMProvider


class QueryRequest(BaseModel):
    """问答请求的业务模型
    temperature推荐设置：
        数据分析：1.0
        通用对话：1.3
        创意写作/创作：1.5
    """
    messages: str = Field(..., description="用户的提问字符串")
    session_id: str = Field(default_factory=lambda: uuid.uuid4().hex, description="会话ID，用于区分不同用户/会话")
    model: str | None = Field(default=None, description="模型名称")
    provider: Union[LLMProvider, str] = Field(default = LLMProvider.VOLCENGINE, description="LLM 提供商")
    temperature: float | None = Field(default=1.3, ge=0, le=2, description="温度参数")
    max_tokens: int | None = Field(default=120000, ge=1, le=200000, description="最大令牌数")
    stream: bool = Field(True, description="是否流式输出")
    enable_thinking: bool = Field(False, description="是否深度思考")
    llm_config_id: int | None = Field(default=None, description="LLM模型配置ID，为空则使用默认模型")
    # 其他字段：user_id（用户ID）、tools_enabled（是否启用工具）等


class ChatRequest(BaseModel):
    """聊天请求模型"""
    messages: list[dict[str, Any]] = Field(..., description="消息列表")
    model: str | None = Field(None, description="模型名称")
    provider: LLMProvider | None = Field(None, description="LLM 提供商")
    temperature: float | None = Field(None, ge=0, le=2, description="温度参数")
    max_tokens: int | None = Field(None, ge=1, le=100000, description="最大令牌数")
    stream: bool = Field(False, description="是否流式输出")
    enable_thinking: bool = Field(False, description="是否深度思考")

    class Config:
        json_schema_extra = {
            "example": {
                "messages": [
                    {"role": "user", "content": "你好"}
                ],
                "model": "gpt-4o",
                "provider": "openai",
                "temperature": 0.7,
                "max_tokens": 4096,
                "stream": False,
                "enable_thinking": False,
            }
        }
