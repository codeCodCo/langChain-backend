"""
配置管理模块
使用 pydantic-settings 管理环境变量和多环境配置
"""
from enum import Enum
from functools import lru_cache
from urllib.parse import unquote, quote

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(str, Enum):
    """环境枚举"""
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class LLMProvider(str, Enum):
    """LLM 提供商枚举"""
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    VOLCENGINE = "volcengine"
    QWEN = "qwen"
    ZHIPU = "zhipu"
    BAIDU = "baidu"
    DEEPSEEK = "deepseek"
    OLLAMA = "ollama"
    OTHER = "other"

    @property
    def label(self) -> str:
        """获取提供商显示名称"""
        labels = {
            LLMProvider.OPENAI: "OpenAI",
            LLMProvider.ANTHROPIC: "Anthropic",
            LLMProvider.VOLCENGINE: "火山引擎",
            LLMProvider.QWEN: "通义千问",
            LLMProvider.ZHIPU: "智谱AI",
            LLMProvider.BAIDU: "百度文心",
            LLMProvider.DEEPSEEK: "DeepSeek",
            LLMProvider.OLLAMA: "Ollama",
            LLMProvider.OTHER: "其他",
        }
        return labels.get(self, self.value)

    @property
    def description(self) -> str:
        """获取提供商描述"""
        descriptions = {
            LLMProvider.OPENAI: "GPT-4、GPT-4o 等模型",
            LLMProvider.ANTHROPIC: "Claude 系列模型",
            LLMProvider.VOLCENGINE: "字节跳动云服务，豆包等模型",
            LLMProvider.QWEN: "阿里云通义千问系列",
            LLMProvider.ZHIPU: "GLM 系列模型",
            LLMProvider.BAIDU: "文心一言系列模型",
            LLMProvider.DEEPSEEK: "深度求索大模型",
            LLMProvider.OLLAMA: "本地部署模型",
            LLMProvider.OTHER: "OpenAI 兼容接口",
        }
        return descriptions.get(self, "")

    @property
    def all_base_url(self) -> dict[str, str] | None:
        """获取所有提供商默认 base_url"""
        base_urls = {
            LLMProvider.OPENAI: "https://api.openai.com/v1",
            LLMProvider.ANTHROPIC: None,
            LLMProvider.VOLCENGINE: "https://ark.cn-beijing.volces.com/api/v3",
            LLMProvider.QWEN: "https://dashscope.aliyuncs.com/compatible-mode/v1",
            LLMProvider.ZHIPU: "https://open.bigmodel.cn/api/paas/v4",
            LLMProvider.BAIDU: "https://aip.baidubce.com/rpc/2.0/ai_custom/v1/wenxinworkshop",
            LLMProvider.DEEPSEEK: "https://api.deepseek.com/v1",
            LLMProvider.OLLAMA: "http://localhost:11434/v1",
            LLMProvider.OTHER: None,
        }
        return base_urls

    @property
    def default_base_url(self) -> str | None:
        """获取提供商默认 base_url"""
        return self.all_base_url.get(self)

    @classmethod
    def get_base_url_by_provider(cls, provider: str) -> str | None:
        """获取提供商默认 base_url"""
        for enum_member in cls:
            if provider == enum_member.value:
                return enum_member.default_base_url
        return None

    @classmethod
    def get_all_providers(cls) -> list[dict]:
        """获取所有提供商的信息列表"""
        return [
            {
                "value": provider.value,
                "label": provider.label,
                "description": provider.description,
                "default_base_url": provider.default_base_url,
            }
            for provider in cls
        ]


class Settings(BaseSettings):
    """
    应用配置类
    从环境变量和 .env 文件加载配置
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ==================== 应用基础配置 ====================
    app_name: str = Field(default="LangChain Enterprise API")
    app_version: str = Field(default="1.0.0")
    environment: Environment = Field(default=Environment.DEVELOPMENT)
    debug: bool = Field(default=False)

    # API 服务器配置
    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8000)
    workers: int = Field(default=1)

    # ===================== API 验证 ========================
    api_key_header: str = Field(default="X-API-Key")
    api_keys: str = Field(default="")  # 逗号分隔的字符串
    rate_limit_requests: int = Field(default=100)
    rate_limit_window: int = Field(default=60)

    # ===================== CORS 配置 =======================
    cors_origins: str = Field(default="*")
    cors_allow_credentials: bool = Field(default=True)
    cors_allow_methods: str = Field(default="*")
    cors_allow_headers: str = Field(default="*")

    # ===================== JWT 认证配置 =====================
    jwt_secret_key: str | None = Field(
        default=None,
        description="JWT 密钥，必须通过环境变量设置"
    )
    jwt_algorithm: str = Field(default="HS256", description="JWT 加密算法")
    jwt_expire_minutes: int = Field(default=10080, description="JWT 过期时间（分钟），默认 7 天")

    # ===================== 日志配置 ========================
    log_level: str = Field(default="INFO")
    log_path: str | None = Field(default=None)

    # ===================== LLM 通用配置 =====================
    default_llm_provider: LLMProvider = Field(default=LLMProvider.VOLCENGINE)
    max_tokens: int = Field(default=4096)
    temperature: float = Field(default=0.7)

    # ===================== OpenAI 配置 ======================
    openai_api_key: str | None = Field(default=None)
    openai_api_base: str = Field(default="https://api.openai.com/v1")
    openai_model: str = Field(default="gpt-4o-mini")

    # ===================== Anthropic 配置 ===================
    anthropic_api_key: str | None = Field(default=None)
    anthropic_model: str = Field(default="claude-3-5-sonnet-20241022")

    # ===================== DeepSeek 配置 ====================
    deepseek_api_key: str | None = Field(default=None)
    deepseek_api_base: str = Field(default="https://api.deepseek.com/v1")
    deepseek_model: str = Field(default="deepseek-chat")

    # ===================== 火山引擎配置 ======================
    volcengine_api_key: str | None = Field(default=None)
    volcengine_api_base: str = Field(default="https://ark.cn-beijing.volces.com/api/v3")
    volcengine_model: str = Field(default="doubao-seed-1-6-flash-250828")

    # ===================== Ollama 配置 =======================
    ollama_base_url: str = Field(default="http://localhost:11434")
    ollama_model: str = Field(default="qwen3:8b")

    # ========== 数据库配置 (PostgreSQL + pgvector) ==========
    postgres_host: str = Field(default="localhost")
    postgres_port: int = Field(default="5432")
    postgres_db: str = Field(default="agent_db")
    postgres_user: str = Field(default="postgres")
    postgres_password: str = Field(default="")
    postgres_pool_size: int = Field(default=20)
    postgres_max_overflow: int = Field(default=10)

    # ===================== Redis 配置 =======================
    redis_url: str | None = Field(default=None)
    
    # ===================== MinIO 配置 ==========================
    MINIO_ENDPOINT: str = Field(default="localhost:9000", description="MinIO服务端点")
    MINIO_ACCESS_KEY: str | None = Field(default=None, description="MinIO访问密钥")
    MINIO_SECRET_KEY: str | None = Field(default=None, description="MinIO秘密密钥")
    MINIO_BUCKET_NAME: str = Field(default="ai-agent", description="MinIO存储桶名称")
    MINIO_SECURE: bool = Field(default=False, description="是否使用HTTPS")
    MINIO_BASE_URL: str | None = Field(default=None, description="MinIO基础URL，用于生成图片访问URL")

    # ===================== Gotenberg 配置 ====================
    gotenberg_api_url: str = Field(
        default="http://localhost:3000",
        description="Gotenberg 文档转换服务 URL"
    )

    # ==================== Properties ========================
    @property
    def database_url(self) -> str:
        """获取数据库连接 URL（同步）"""
        encoded_password = self.encode_password()
        return (
            f"postgresql://{self.postgres_user}:{encoded_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def database_url_async(self) -> str:
        """获取数据库连接 URL（异步）"""
        encoded_password = self.encode_password()
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{encoded_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    def encode_password(self) -> str:
        decoded_password = self.postgres_password
        while '%' in decoded_password:
            new_decoded = unquote(decoded_password)
            if new_decoded == decoded_password:
                break
            decoded_password = new_decoded
        encoded_password = quote(decoded_password, safe='')
        return encoded_password

    @property
    def is_production(self) -> bool:
        """是否为生产环境"""
        return self.environment == Environment.PRODUCTION

    @property
    def is_development(self) -> bool:
        """是否为开发环境"""
        return self.environment == Environment.DEVELOPMENT

    @property
    def cors_origins_list(self) -> list[str]:
        """解析 CORS origins 为列表"""
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def cors_allow_methods_list(self) -> list[str]:
        """解析 CORS methods 为列表"""
        if self.cors_allow_methods.strip() == "*":
            return ["*"]
        return [method.strip() for method in self.cors_allow_methods.split(",") if method.strip()]

    @property
    def cors_allow_headers_list(self) -> list[str]:
        """解析 CORS headers 为列表"""
        if self.cors_allow_headers.strip() == "*":
            return ["*"]
        return [header.strip() for header in self.cors_allow_headers.split(",") if header.strip()]

    @property
    def api_keys_list(self) -> list[str]:
        """解析 API Keys 为列表"""
        if not self.api_keys:
            return []
        return [key.strip() for key in self.api_keys.split(",") if key.strip()]

    def get_llm_config(self, provider: LLMProvider | None = None) -> dict:
        """
        获取指定 LLM 提供商的配置
        Args:
            provider: LLM 提供商，None 则使用默认配置
        Returns:
            包含 api_key, base_url, model 的配置字典
        """
        provider = provider or self.default_llm_provider

        configs = {
            LLMProvider.OPENAI: {
                "api_key": self.openai_api_key,
                "base_url": self.openai_api_base,
                "model": self.openai_model,
            },
            LLMProvider.ANTHROPIC: {
                "api_key": self.anthropic_api_key,
                "model": self.anthropic_model,
            },
            LLMProvider.DEEPSEEK: {
                "api_key": self.deepseek_api_key,
                "base_url": self.deepseek_api_base,
                "model": self.deepseek_model,
            },
            LLMProvider.VOLCENGINE: {
                "api_key": self.volcengine_api_key,
                "base_url": self.volcengine_api_base,
                "model": self.volcengine_model,
            },
            LLMProvider.OLLAMA: {
                "base_url": self.ollama_base_url,
                "model": self.ollama_model,
            },
        }

        return configs.get(provider, {})


@lru_cache
def get_settings() -> Settings:
    """
    获取配置实例（单例模式）
    使用 lru_cache 确保配置只加载一次
    """
    return Settings()


# 便捷访问
settings = get_settings()
