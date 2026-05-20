from typing import Optional

from src.core.llm.llm_factory import create_llm_service
from src.core.config import LLMProvider
from src.core.config import settings
from src.core.config import logger
from src.api.models.db.llm_config import LLMConfig
from sqlalchemy import select


# ============ 统一 LLM 创建入口 ============
async def create_llm_from_request(
    llm_config_id: Optional[int] = None,
    enable_thinking: bool = False,
    stream: bool = True,
    db_session=None,
    **kwargs,
) -> tuple:
    """
    统一 LLM 创建入口 - 支持多种配置来源

    Args:
        llm_config_id: 数据库中的 LLM 配置 ID
        enable_thinking: 是否启用思考模式
        stream: 是否启用流式输出
        db_session: 数据库会话（异步）
        **kwargs: 额外参数（temperature, max_tokens 等）
    Returns:
        tuple: (BaseChatModel 实例, provider 字符串)
    """
    config = None

    # 优先级 1: 从 llm_config_id 加载配置
    if llm_config_id and db_session:
        config = await load_llm_config_by_id(db_session, llm_config_id)
        if config:
            logger.info(f"从数据库加载 LLM 配置: id={llm_config_id}, provider={config['provider']}")

    # 优先级 2: 如果没有 llm_config_id，尝试加载默认配置
    if not config and db_session:
        config = await load_default_llm_config(db_session)
        if config:
            logger.info(f"使用默认 LLM 配置: id={config.get('id')}, provider={config['provider']}")

    # 构建最终参数
    if config:
        # 以数据库配置为基础
        final_provider = config["provider"]
        final_model = config["model_id"]
        final_api_key = config["api_key"]
        final_base_url = config.get("base_url")
        logger.info(f"使用数据库配置: provider={final_provider}, model={final_model}, final_base_url={final_base_url}")
    else:
        # 使用 settings 环境变量
        final_provider = settings.default_llm_provider.value
        llm_enum = LLMProvider(final_provider)
        final_model = None
        final_api_key = None
        final_base_url = llm_enum.default_base_url
        logger.info(f"使用系统默认配置: provider={final_provider}, final_base_url={final_base_url}")

    # 根据 provider 类型选择创建方式
    llm = create_llm_service(
        provider=final_provider,
        model=final_model,
        api_key=final_api_key,
        api_base=final_base_url,
        thinking=enable_thinking,
        stream=stream,
        **kwargs,
    )
    return llm, final_provider

async def load_llm_config_by_id(db_session, config_id: int) -> Optional[dict]:
    """
    根据 ID 从数据库加载 LLM 配置

    Args:
        db_session: 数据库会话
        config_id: 配置 ID

    Returns:
        配置字典或 None
    """
    try:
        result = await db_session.execute(
            select(LLMConfig).where(LLMConfig.id == config_id, LLMConfig.is_active == True)
        )
        config = result.scalar_one_or_none()
        if config:
            return {
                "id": config.id,
                "provider": config.provider,
                "model_id": config.model_id,
                "api_key": config.api_key,
                "base_url": config.base_url,
            }
    except Exception as e:
        logger.error(f"加载 LLM 配置失败: id={config_id}, error={e}")

    return None


async def load_default_llm_config(db_session) -> Optional[dict]:
    """
    从数据库加载默认 LLM 配置（is_default=True）

    Args:
        db_session: 数据库会话

    Returns:
        配置字典或 None
    """
    from sqlalchemy import select

    try:
        result = await db_session.execute(
            select(LLMConfig).where(LLMConfig.is_default == True, LLMConfig.is_active == True)
        )
        config = result.scalar_one_or_none()
        if config:
            return {
                "id": config.id,
                "provider": config.provider,
                "model_id": config.model_id,
                "api_key": config.api_key,
                "base_url": config.base_url,
            }
    except Exception as e:
        logger.error(f"加载默认 LLM 配置失败: {e}")

    return None