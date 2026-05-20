"""
Token 计数器。

使用 tiktoken 进行准确的 Token 估算。
"""

from typing import Sequence
import tiktoken
from langchain_core.messages import BaseMessage


class TokenCounter:
    """
    Token 计数器 - 使用 tiktoken 进行 Token 估算。

    支持多种编码:
    - cl100k_base: GPT-4, GPT-4o, text-embedding-ada-002
    - o200k_base: GPT-3.5 Turbo, GPT-4o-mini
    - p50k_base: GPT-3 (legacy models)

    Example:
        ```python
        from src.core.agent.context import TokenCounter

        counter = TokenCounter("gpt-4o")
        tokens = await counter.count([HumanMessage(content="Hello!")])
        ```
    """

    # 模型到编码的映射
    MODEL_ENCODING_MAP = {
        # OpenAI
        "gpt-4o": "cl100k_base",
        "gpt-4o-mini": "o200k_base",
        "gpt-4-turbo": "cl100k_base",
        "gpt-4-turbo-preview": "cl100k_base",
        "gpt-4": "cl100k_base",
        "gpt-3.5-turbo": "cl100k_base",
        "gpt-3.5-turbo-0125": "cl100k_base",
        "text-embedding-ada-002": "cl100k_base",
        "text-embedding-3-small": "cl100k_base",
        "text-embedding-3-large": "cl100k_base",

        # Anthropic (使用 cl100k_base 作为近似)
        "claude-3-opus": "cl100k_base",
        "claude-3-sonnet": "cl100k_base",
        "claude-3-haiku": "cl100k_base",
        "claude-3-5-sonnet": "cl100k_base",
        "claude-3-5-haiku": "cl100k_base",
        "claude-3-5-sonnet-20241022": "cl100k_base",

        # DeepSeek
        "deepseek-chat": "cl100k_base",
        "deepseek-coder": "cl100k_base",
        "deepseek-reasoner": "cl100k_base",

        # 默认
        "default": "cl100k_base",
    }

    # 模型到上下文窗口的映射
    MODEL_CONTEXT_WINDOW = {
        "gpt-4o": 128_000,
        "gpt-4o-mini": 128_000,
        "gpt-4-turbo": 128_000,
        "gpt-4-turbo-preview": 128_000,
        "gpt-4": 8_192,
        "gpt-3.5-turbo": 16_385,
        "claude-3-opus": 200_000,
        "claude-3-sonnet": 200_000,
        "claude-3-haiku": 200_000,
        "claude-3-5-sonnet": 200_000,
        "claude-3-5-haiku": 200_000,
        "deepseek-chat": 64_000,
        "deepseek-coder": 16_000,
        "deepseek-reasoner": 64_000,
        "default": 8_192,
    }

    def __init__(self, model_name: str = "default"):
        """
        初始化 Token 计数器。

        Args:
            model_name: 模型名称，用于选择编码
        """
        self.model_name = model_name
        self.encoding_name = self._get_encoding(model_name)
        self._encoding = None

    def _get_encoding(self, model_name: str) -> str:
        """获取模型对应的编码名称"""
        # 精确匹配
        if model_name in self.MODEL_ENCODING_MAP:
            return self.MODEL_ENCODING_MAP[model_name]

        # 模糊匹配
        model_lower = model_name.lower()
        for key, encoding in self.MODEL_ENCODING_MAP.items():
            if key in model_lower or model_lower in key:
                return encoding

        return self.MODEL_ENCODING_MAP["default"]

    @property
    def encoding(self):
        """延迟加载编码器"""
        if self._encoding is None:
            try:
                self._encoding = tiktoken.get_encoding(self.encoding_name)
            except Exception:
                self._encoding = tiktoken.get_encoding("cl100k_base")
        return self._encoding

    def count_text(self, text: str) -> int:
        """
        计算文本的 Token 数。

        Args:
            text: 要计算的文本

        Returns:
            Token 数量
        """
        if not text:
            return 0
        try:
            return len(self.encoding.encode(text))
        except Exception:
            # 估算: 平均每 4 个字符约 1 个 Token
            return len(text) // 4

    async def count(self, messages: Sequence[BaseMessage]) -> int:
        """
        计算消息列表的 Token 数。

        Args:
            messages: 消息列表

        Returns:
            总 Token 数量
        """
        total = 0

        for message in messages:
            # 计算内容
            content = message.content
            if isinstance(content, str):
                total += self.count_text(content)
            elif isinstance(content, list):
                # 多模态内容
                for block in content:
                    if isinstance(block, dict):
                        if block.get("type") == "text":
                            total += self.count_text(block.get("text", ""))
                        elif block.get("type") == "image_url":
                            # 图像 Token 估算 (低分辨率: 85, 高分辨率: 1105)
                            total += 85
                    elif isinstance(block, str):
                        total += self.count_text(block)
                    else:
                        total += self.count_text(str(block))

            # 计算工具调用
            if hasattr(message, "tool_calls") and message.tool_calls:
                for tool_call in message.tool_calls:
                    total += self.count_text(tool_call.get("name", ""))
                    total += self.count_text(str(tool_call.get("args", {})))

            # 消息格式开销 (每个消息约 4 个 Token)
            total += 4

        return total

    def get_context_window(self, model_name: str | None = None) -> int:
        """
        获取模型的上下文窗口大小。

        Args:
            model_name: 模型名称 (可选，默认使用初始化时的模型)

        Returns:
            上下文窗口大小
        """
        name = model_name or self.model_name

        # 精确匹配
        if name in self.MODEL_CONTEXT_WINDOW:
            return self.MODEL_CONTEXT_WINDOW[name]

        # 模糊匹配
        name_lower = name.lower()
        for key, window in self.MODEL_CONTEXT_WINDOW.items():
            if key in name_lower or name_lower in key:
                return window

        return self.MODEL_CONTEXT_WINDOW["default"]

    def get_safety_threshold(self, ratio: float = 0.7) -> int:
        """
        获取安全阈值。

        Args:
            ratio: 安全比例 (默认 0.7)

        Returns:
            安全阈值 Token 数
        """
        context_window = self.get_context_window()
        return int(context_window * ratio)
