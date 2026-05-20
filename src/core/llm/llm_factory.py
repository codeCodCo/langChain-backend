from typing import Union, Optional

from langchain_anthropic import ChatAnthropic
from langchain_deepseek import ChatDeepSeek
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

from src.core.config import settings, LLMProvider, logger

def create_llm_service(
    provider: Union[LLMProvider, str],
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    api_base: Optional[str] = None,
    thinking: Optional[bool] = False,
    stream: Optional[bool] = True,
    json_mode: Optional[bool] = False,
    **kwargs
):
    """
    工厂函数：创建 LLM 服务实例。

    Args:
        provider: LLM 提供商 (openai, anthropic, deepseek, ollama)
        model: 模型名称
        api_key: API 密钥
        api_base: API 基础 URL
        thinking: 是否深度思考
        json_mode: 是否强制输出 JSON 格式（仅支持 OpenAI 兼容 API）
        **kwargs: 额外的配置参数
    :return:
    """

    # 转换字符串为枚举
    if isinstance(provider, str):
        try:
            provider = LLMProvider(provider)
        except ValueError:
            raise ValueError(f"不支持的 LLM 提供商: {provider}")

    # 如果启用 JSON 模式，设置 response_format
    if json_mode:
        # OpenAI 兼容 API 支持 response_format
        existing_extra = kwargs.get("extra_body", {})
        kwargs["extra_body"] = {**existing_extra, "response_format": {"type": "json_object"}}
        logger.info("启用 JSON 输出模式")

    # 根据 provider 创建相应的 LLM 实例
    match provider:
        case LLMProvider.OPENAI:
            llm = _create_openai(model, api_key, api_base, thinking, stream, **kwargs)

        case LLMProvider.ANTHROPIC:
            llm = _create_anthropic(model, api_key, thinking, **kwargs)

        case LLMProvider.DEEPSEEK:
            llm = _create_deepseek(model, api_key, api_base, thinking, **kwargs)

        case LLMProvider.OLLAMA:
            llm = _create_ollama(model, thinking, **kwargs)

        case LLMProvider.VOLCENGINE:
            # 先确保 extra_body 存在(# 不存在则创建空字典，存在则不改动)，再设置 reasoning.enabled
            # kwargs.setdefault("extra_body", {})["reasoning"] = {"enabled": True if thinking else False}
            kwargs.setdefault("extra_body", {})["reasoning"] = {"effort": "medium" if thinking else "minimal"}
            model = model if model else settings.volcengine_model
            llm = _create_openai(model, settings.volcengine_api_key, settings.volcengine_api_base, thinking, stream, **kwargs)

        # 通义千问 参数
        case LLMProvider.QWEN:
            return _create_openai(model, api_key, api_base, thinking, stream, **kwargs)

        # 智谱 参数
        case LLMProvider.ZHIPU:
            kwargs.setdefault("extra_body", {})["thinking"] = {"type": "enabled" if thinking else "disabled"}
            return _create_openai(model, api_key, api_base, thinking, stream, **kwargs)

        # OpenAI 兼容接口
        case LLMProvider.BAIDU | LLMProvider.OTHER:
            logger.info(f"使用 OpenAI 兼容接口创建 LLM: provider={provider}")
            return _create_openai(model, api_key, api_base, thinking, stream, **kwargs)

        case _:
            raise ValueError(f"不支持的 LLM 提供商: {provider}")
    logger.info(f"创建 LLM 服务: {provider.value}")
    return llm


def _create_openai(
    model: Optional[str],
    api_key: Optional[str],
    api_base: Optional[str],
    thinking: Optional[bool],
    stream: Optional[bool],
    **kwargs
) -> ChatOpenAI:
    """创建 OpenAI 聊天模型。"""
    # 流式模式下启用 token 使用统计
    # OpenAI 兼容 API 需要 stream_options.include_usage=True
    extra_body = kwargs.get("extra_body", {})
    extra_body.setdefault("stream_options", {"include_usage": True})
    kwargs["extra_body"] = extra_body

    return ChatOpenAI(
        model=model or settings.openai_model,
        api_key=api_key or settings.openai_api_key or "missing-api-key",
        base_url=api_base or settings.openai_api_base,
        temperature=kwargs.get("temperature", settings.temperature),
        max_tokens=kwargs.get("max_tokens", settings.max_tokens),
        streaming=stream,
        **kwargs
    )

def _create_anthropic(
    model: Optional[str],
    api_key: Optional[str],
    thinking: Optional[bool],
    **kwargs
) -> ChatAnthropic:
    """创建 Anthropic 聊天模型。"""
    if thinking:
        reasoning = {"type": "enabled", "budget_tokens": 10_000}
    else:
        reasoning = {"type": "disabled"}
    return ChatAnthropic(
        model_name=model or settings.anthropic_model,
        api_key=api_key or settings.anthropic_api_key or "missing-api-key",
        temperature=kwargs.get("temperature", settings.temperature),
        thinking=reasoning,
        max_tokens_to_sample=kwargs.get("max_tokens", settings.max_tokens),
        **kwargs
    )


def _create_deepseek(
    model: Optional[str],
    api_key: Optional[str],
    api_base: Optional[str],
    thinking: Optional[bool],
    **kwargs
) -> ChatDeepSeek:
    """创建 DeepSeek 聊天模型。"""
    if thinking:
        model = "deepseek-reasoner"
        kwargs["extra_body"] = {"reasoning": {"enabled": True}}
    else:
        model = "deepseek-chat"
    return ChatDeepSeek(
        model=model or settings.deepseek_model,
        api_key=api_key or settings.deepseek_api_key or "missing-api-key",
        api_base=api_base or settings.deepseek_api_base,
        temperature=kwargs.get("temperature", settings.temperature),
        max_tokens=kwargs.get("max_tokens", settings.max_tokens),
        **kwargs
    )

def _create_ollama(
    model: Optional[str],
    thinking: Optional[bool],
    **kwargs
) -> ChatOllama:
    """创建 Ollama 聊天模型。"""
    if thinking:
        kwargs["reasoning"] = True
    return ChatOllama(
        model=model or settings.ollama_model,
        base_url=kwargs.get("base_url", settings.ollama_base_url),
        temperature=kwargs.get("temperature", settings.temperature),
        **kwargs
    )


def create_default_llm_service(json_mode: bool = False, **kwargs):
    """
    创建默认配置的 LLM 服务。

    从环境变量读取默认提供商配置。

    Args:
        json_mode: 是否强制输出 JSON 格式

    Returns:
        LLMService 实例
    """
    return create_llm_service(
        provider=settings.default_llm_provider,
        json_mode=json_mode,
        **kwargs
    )
