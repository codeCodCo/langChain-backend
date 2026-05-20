"""
上下文管理器。

整合 Token 计数和压缩功能，提供统一的上下文管理接口。
"""

from typing import Sequence, Optional
from langchain_core.messages import BaseMessage, SystemMessage

from .tokenizer import TokenCounter
from .compressor import ContextCompressor


class ContextManager:
    """
    上下文管理器 - 统一的上下文管理接口。

    职责:
    - 消息历史加载
    - Token 估算
    - 上下文压缩
    - 系统提示管理

    Example:
        ```python
        from src.core.agent.context import ContextManager

        manager = ContextManager("gpt-4o")

        # 准备消息
        prepared, tokens, compressed = await manager.prepare(
            messages,
            system_prompt="You are a helpful assistant.",
        )
        ```
    """

    # 默认安全比例
    DEFAULT_SAFETY_RATIO = 0.7
    DEFAULT_MODEL = 'default'

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        safety_ratio: float = DEFAULT_SAFETY_RATIO,
        token_counter: Optional[TokenCounter] = None,
        compressor: Optional[ContextCompressor] = None,
    ):
        """
        初始化上下文管理器。

        Args:
            model_name: 模型名称
            safety_ratio: 安全比例 (默认 0.7)
            token_counter: 自定义 Token 计数器
            compressor: 自定义压缩器
        """
        self.model_name = model_name
        self.safety_ratio = safety_ratio
        self.token_counter = token_counter or TokenCounter(model_name)
        self.compressor = compressor or ContextCompressor(self.token_counter)

    async def prepare(
        self,
        messages: Sequence[BaseMessage],
        system_prompt: Optional[str] = None,
        max_tokens: Optional[int] = None,
    ) -> tuple[list[BaseMessage], int, bool]:
        """
        准备发送给 LLM 的消息。

        Args:
            messages: 消息历史
            system_prompt: 系统提示 (可选)
            max_tokens: 最大 Token 数 (可选，默认使用安全阈值)

        Returns:
            (处理后的消息列表, Token 数, 是否进行了压缩)
        """
        messages = list(messages)
        compressed = False

        # 添加系统提示
        if system_prompt:
            messages = [SystemMessage(content=system_prompt)] + messages

        # 计算当前 Token 数
        current_tokens = await self.token_counter.count(messages)

        # 确定目标 Token 数
        if max_tokens is None:
            context_window = self.token_counter.get_context_window()
            target_tokens = int(context_window * self.safety_ratio)
        else:
            target_tokens = max_tokens

        # 检查是否需要压缩
        if current_tokens <= target_tokens:
            return messages, current_tokens, False

        # 执行压缩
        compressed_messages, new_tokens = await self.compressor.compress(
            messages,
            target_tokens=target_tokens,
            system_prompt=system_prompt,
        )

        return compressed_messages, new_tokens, True

    async def count_tokens(
        self,
        messages: Sequence[BaseMessage],
    ) -> int:
        """
        计算消息的 Token 数。

        Args:
            messages: 消息列表

        Returns:
            Token 数
        """
        return await self.token_counter.count(messages)

    def get_context_window(self) -> int:
        """获取模型的上下文窗口大小"""
        return self.token_counter.get_context_window()

    def get_safety_threshold(self) -> int:
        """获取安全阈值"""
        return int(self.get_context_window() * self.safety_ratio)

    def get_token_budget(self, messages: Sequence[BaseMessage]) -> dict:
        """
        获取 Token 预算信息。

        Args:
            messages: 消息列表

        Returns:
            Token 预算信息字典
        """
        context_window = self.get_context_window()
        safety_threshold = self.get_safety_threshold()

        return {
            "context_window": context_window,
            "safety_threshold": safety_threshold,
            "usage_ratio": 0.0,  # 需要异步计算
        }
