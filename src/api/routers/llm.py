"""
LLM 配置管理 API 路由

提供模型配置的增删改查功能
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from src.api.models import success_response, error_response
from src.api.models.response import BusinessError
from src.api.models.db.user import User
from src.api.models.db.llm_config import LLMConfig
from src.api.models.llm import (
    LLMConfigCreate,
    LLMConfigUpdate,
    LLMConfigResponse,
    LLMConfigListResponse,
    LLMTestConnectionRequest,
)
from src.core.auth.deps import get_current_user
from src.core.db.database import db_session
from src.core.config.logger import logger

router = APIRouter(prefix="/llm", tags=["llm"])

# Admin 用户编码（硬编码）
ADMIN_USER_CODES = ["admin", "administrator"]

# 支持的模型提供商列表
LLM_PROVIDERS = [
    {"value": "openai", "label": "OpenAI", "description": "GPT-4、GPT-4o 等模型", "default_base_url": "https://api.openai.com/v1"},
    {"value": "anthropic", "label": "Anthropic", "description": "Claude 系列模型", "default_base_url": None},
    {"value": "volcengine", "label": "火山引擎", "description": "字节跳动云服务，豆包等模型", "default_base_url": "https://ark.cn-beijing.volces.com/api/v3"},
    {"value": "doubao", "label": "豆包", "description": "字节跳动大模型", "default_base_url": "https://ark.cn-beijing.volces.com/api/v3"},
    {"value": "qwen", "label": "通义千问", "description": "阿里云通义千问系列", "default_base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1"},
    {"value": "zhipu", "label": "智谱AI", "description": "GLM 系列模型", "default_base_url": "https://open.bigmodel.cn/api/paas/v4"},
    {"value": "baidu", "label": "百度文心", "description": "文心一言系列模型", "default_base_url": "https://aip.baidubce.com/rpc/2.0/ai_custom/v1/wenxinworkshop"},
    {"value": "deepseek", "label": "DeepSeek", "description": "深度求索大模型", "default_base_url": "https://api.deepseek.com/v1"},
    {"value": "ollama", "label": "Ollama", "description": "本地部署模型", "default_base_url": "http://localhost:11434/v1"},
    {"value": "other", "label": "其他", "description": "OpenAI 兼容接口", "default_base_url": None},
]


def get_default_base_url(provider: str) -> str | None:
    """获取提供商的默认 base_url"""
    for p in LLM_PROVIDERS:
        if p["value"] == provider:
            return p.get("default_base_url")
    return None


def is_admin(user: User) -> bool:
    """检查用户是否为管理员"""
    return user.code.lower() in ADMIN_USER_CODES


def mask_api_key(api_key: str) -> str:
    """脱敏 API Key"""
    if len(api_key) <= 8:
        return "****"
    return api_key[:4] + "****" + api_key[-4:]


def config_to_response(config: LLMConfig) -> LLMConfigResponse:
    """将数据库模型转换为响应模型"""
    return LLMConfigResponse(
        id=config.id,
        name=config.name,
        provider=config.provider,
        model_id=config.model_id,
        base_url=config.base_url,
        is_active=config.is_active,
        is_default=config.is_default,
        created_at=config.created_at,
        updated_at=config.updated_at,
        api_key_masked=mask_api_key(config.api_key),
    )


@router.get("/configs")
async def get_llm_configs(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """获取模型配置列表"""
    result = await session.execute(
        select(LLMConfig).where(LLMConfig.is_active == True).order_by(LLMConfig.is_default.desc(), LLMConfig.id)
    )
    configs = result.scalars().all()

    items = [config_to_response(c) for c in configs]

    return success_response(data={"items": items, "total": len(items)})


@router.post("/configs")
async def create_llm_config(
    request: LLMConfigCreate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """创建模型配置（仅管理员）"""
    if not is_admin(current_user):
        raise BusinessError("无权限操作", 403)

    # Ollama 本地模型不需要 API Key，其他提供商需要
    if request.provider != "ollama" and not request.api_key:
        raise BusinessError("API Key 不能为空", 400)

    # 如果设为默认，先取消其他默认
    if request.is_default:
        result = await session.execute(
            select(LLMConfig).where(LLMConfig.is_default == True)
        )
        for old_default in result.scalars().all():
            old_default.is_default = False

    config = LLMConfig(
        name=request.name,
        provider=request.provider,
        model_id=request.model_id,
        api_key=request.api_key,
        base_url=request.base_url,
        is_default=request.is_default,
        created_by=current_user.id,
    )
    session.add(config)
    await session.commit()
    await session.refresh(config)

    logger.info(f"创建 LLM 配置成功: name={config.name}, by={current_user.code}")

    return success_response(
        message="模型配置创建成功",
        data=config_to_response(config),
    )


@router.put("/configs/{config_id}")
async def update_llm_config(
    config_id: int,
    request: LLMConfigUpdate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """更新模型配置（仅管理员）"""
    if not is_admin(current_user):
        raise BusinessError("无权限操作", 403)

    result = await session.execute(select(LLMConfig).where(LLMConfig.id == config_id))
    config = result.scalar_one_or_none()

    if not config:
        raise BusinessError("配置不存在", 404)

    # 更新字段
    if request.name is not None:
        config.name = request.name
    if request.provider is not None:
        config.provider = request.provider
    if request.model_id is not None:
        config.model_id = request.model_id
    if request.api_key is not None:
        config.api_key = request.api_key
    if request.base_url is not None:
        config.base_url = request.base_url
    if request.is_active is not None:
        config.is_active = request.is_active

    await session.commit()
    await session.refresh(config)

    logger.info(f"更新 LLM 配置成功: id={config.id}, by={current_user.code}")

    return success_response(
        message="模型配置更新成功",
        data=config_to_response(config),
    )


@router.delete("/configs/{config_id}")
async def delete_llm_config(
    config_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """删除模型配置（仅管理员）"""
    if not is_admin(current_user):
        raise BusinessError("无权限操作", 403)

    result = await session.execute(select(LLMConfig).where(LLMConfig.id == config_id))
    config = result.scalar_one_or_none()

    if not config:
        raise BusinessError("配置不存在", 404)

    # 软删除：设置为不活跃
    config.is_active = False
    await session.commit()

    logger.info(f"删除 LLM 配置成功: id={config.id}, by={current_user.code}")

    return success_response(message="模型配置删除成功")


@router.post("/configs/{config_id}/set-default")
async def set_default_llm_config(
    config_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """设为默认模型（仅管理员）"""
    if not is_admin(current_user):
        raise BusinessError("无权限操作", 403)

    result = await session.execute(select(LLMConfig).where(LLMConfig.id == config_id))
    config = result.scalar_one_or_none()

    if not config:
        raise BusinessError("配置不存在", 404)

    if not config.is_active:
        raise BusinessError("无法将已禁用的模型设为默认", 400)

    # 取消其他默认
    result = await session.execute(
        select(LLMConfig).where(LLMConfig.is_default == True)
    )
    for old_default in result.scalars().all():
        old_default.is_default = False

    # 设置新默认
    config.is_default = True
    await session.commit()

    logger.info(f"设置默认模型: id={config.id}, name={config.name}, by={current_user.code}")

    return success_response(
        message="已设为默认模型",
        data=config_to_response(config),
    )


@router.get("/providers")
async def get_llm_providers():
    """获取支持的模型提供商列表"""
    return success_response(data={"items": LLM_PROVIDERS})


@router.get("/configs/default")
async def get_default_llm_config(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """获取默认模型配置"""
    result = await session.execute(
        select(LLMConfig).where(LLMConfig.is_default == True, LLMConfig.is_active == True)
    )
    config = result.scalar_one_or_none()

    if not config:
        return success_response(data=None)

    return success_response(data=config_to_response(config))


@router.post("/test-connection")
async def test_llm_connection(
    request: LLMTestConnectionRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(db_session),
):
    """测试 LLM 连接（仅管理员）"""
    import time

    from langchain_core.messages import HumanMessage

    if not is_admin(current_user):
        raise BusinessError("无权限操作", 403)

    api_key = request.api_key
    base_url = request.base_url

    # 如果没有传入 API Key，尝试从数据库获取
    if not api_key and request.config_id:
        result = await session.execute(select(LLMConfig).where(LLMConfig.id == request.config_id))
        config = result.scalar_one_or_none()
        if config:
            api_key = config.api_key
            if not base_url:
                base_url = config.base_url

    # Ollama 本地模型不需要 API Key，其他提供商需要
    if request.provider != "ollama" and not api_key:
        raise BusinessError("API Key 不能为空", 400)

    try:
        start_time = time.time()

        if request.provider == "anthropic":
            from langchain_anthropic import ChatAnthropic

            llm = ChatAnthropic(
                model=request.model_id,
                api_key=api_key,
                max_tokens=10,
            )
        elif request.provider == "ollama":
            from langchain_ollama import ChatOllama
            llm = ChatOllama(
                model=request.model_id,
                base_url=base_url,
                max_tokens=10,
            )
        else:
            from langchain_openai import ChatOpenAI
            final_base_url = base_url or get_default_base_url(request.provider)
            final_api_key = api_key
            llm = ChatOpenAI(
                model=request.model_id,
                api_key=final_api_key,
                base_url=final_base_url,
                max_tokens=10,
            )

        # 发送简单的测试消息
        async for chunk in llm.astream([HumanMessage(content="Hi")]):
            logger.info(f"llm 测试:{chunk}")
            break

        latency_ms = int((time.time() - start_time) * 1000)
        logger.info(f"LLM 连接测试成功: provider={request.provider}, model={request.model_id}, latency={latency_ms}ms")
        return success_response(
            data={
                "success": True,
                "message": f"连接成功，响应时间 {latency_ms}ms",
                "latency_ms": latency_ms,
            }
        )

    except Exception as e:
        logger.error(f"LLM 连接测试失败: provider={request.provider}, error={e}")
        raise BusinessError(f"连接失败: {str(e)}", 500)
