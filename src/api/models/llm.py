"""LLM 配置相关请求/响应模型"""

from datetime import datetime

from pydantic import BaseModel, Field


class LLMConfigCreate(BaseModel):
    """创建 LLM 配置请求"""

    name: str = Field(..., description="模型显示名称", max_length=100)
    provider: str = Field(..., description="模型提供商", max_length=50)
    model_id: str = Field(..., description="模型标识", max_length=100)
    api_key: str | None = Field(None, description="API密钥（Ollama 本地模型无需填写）")
    base_url: str | None = Field(None, description="API基础URL", max_length=500)
    is_default: bool = Field(False, description="是否设为默认模型")


class LLMConfigUpdate(BaseModel):
    """更新 LLM 配置请求"""

    name: str | None = Field(None, description="模型显示名称", max_length=100)
    provider: str | None = Field(None, description="模型提供商", max_length=50)
    model_id: str | None = Field(None, description="模型标识", max_length=100)
    api_key: str | None = Field(None, description="API密钥")
    base_url: str | None = Field(None, description="API基础URL", max_length=500)
    is_active: bool | None = Field(None, description="是否启用")


class LLMConfigResponse(BaseModel):
    """LLM 配置响应"""

    id: int = Field(..., description="配置ID")
    name: str = Field(..., description="模型显示名称")
    provider: str = Field(..., description="模型提供商")
    model_id: str = Field(..., description="模型标识")
    base_url: str | None = Field(None, description="API基础URL")
    is_active: bool = Field(..., description="是否启用")
    is_default: bool = Field(..., description="是否为默认模型")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")

    # API Key 返回时隐藏中间部分
    api_key_masked: str = Field(..., description="API密钥(脱敏)")


class LLMConfigListResponse(BaseModel):
    """LLM 配置列表响应"""

    items: list[LLMConfigResponse] = Field(..., description="配置列表")
    total: int = Field(..., description="总数")


class LLMTestConnectionRequest(BaseModel):
    """测试 LLM 连接请求"""

    provider: str = Field(..., description="模型提供商", max_length=50)
    model_id: str = Field(..., description="模型标识", max_length=100)
    api_key: str | None = Field(None, description="API密钥（Ollama 本地模型无需填写，编辑时可留空使用已保存的密钥）")
    base_url: str | None = Field(None, description="API基础URL", max_length=500)
    config_id: int | None = Field(None, description="配置ID（编辑模式下传入，用于获取已保存的API密钥）")


class LLMTestConnectionResponse(BaseModel):
    """测试 LLM 连接响应"""

    success: bool = Field(..., description="是否连接成功")
    message: str = Field(..., description="连接结果消息")
    latency_ms: int | None = Field(None, description="响应延迟（毫秒）")
