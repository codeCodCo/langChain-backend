"""
上下文压缩器。

实现分层压缩策略:
1. 归档旧消息到持久化存储
2. 生成摘要替换归档内容
3. 截断工作内存中的长消息
"""

from typing import Sequence, Optional
from langchain_core.messages import (
    BaseMessage,
    HumanMessage,
    AIMessage,
    SystemMessage,
    ToolMessage,
)

from .tokenizer import TokenCounter


class ContextCompressor:
    """
    上下文压缩器 - 分层压缩策略。

    压缩策略:
    1. Tier 1: 归档旧消息 (保留最近 N 条)
    2. Tier 2: 生成摘要替换归档内容
    3. Tier 3: 截断工作内存中的长消息

    截断阈值:
    - 工具输出: 2000 字符 (最近 2 条: 3000 字符)
    - 用户消息: 4000 字符
    - 助手消息: 2000 字符

    Example:
        ```python
        from src.core.agent.context import ContextCompressor, TokenCounter

        counter = TokenCounter("gpt-4o")
        compressor = ContextCompressor(counter)

        compressed, tokens = await compressor.compress(
            messages,
            target_tokens=100000,
        )
        ```
    """

    # 截断阈值 (字符数)
    TOOL_OUTPUT_LIMIT = 2000
    TOOL_OUTPUT_RECENT_LIMIT = 3000
    USER_MESSAGE_LIMIT = 4000
    ASSISTANT_MESSAGE_LIMIT = 2000

    def __init__(
        self,
        token_counter: TokenCounter,
        min_working_memory: int = 2,
        max_working_memory: int = 6,
        summary_model: Optional[str] = None,
    ):
        """
        初始化压缩器。

        Args:
            token_counter: Token 计数器
            min_working_memory: 最小工作内存消息数
            max_working_memory: 最大工作内存消息数
            summary_model: 用于生成摘要的模型 (可选)
        """
        self.token_counter = token_counter
        self.min_working_memory = min_working_memory
        self.max_working_memory = max_working_memory
        self.summary_model = summary_model

    async def compress(
        self,
        messages: Sequence[BaseMessage],
        target_tokens: int,
        system_prompt: Optional[str] = None,
    ) -> tuple[list[BaseMessage], int]:
        """
        压缩消息以适应目标 Token 数。

        Args:
            messages: 消息列表
            target_tokens: 目标 Token 数
            system_prompt: 系统提示 (可选)

        Returns:
            (压缩后的消息列表, 新的 Token 数)
        """
        messages = list(messages)

        # 如果消息数太少，直接截断工作内存
        if len(messages) <= self.min_working_memory + 3:
            compressed = self._truncate_working_memory(messages)
            tokens = await self.token_counter.count(compressed)
            return compressed, tokens

        # Tier 1: 分离工作内存和待归档消息
        working_memory, to_archive = self._split_messages(messages)

        # Tier 2: 生成摘要
        summary = None
        if to_archive:
            summary = await self._generate_summary(to_archive)

        # 构建压缩后的消息
        if summary:
            compressed = [summary] + working_memory
        else:
            compressed = working_memory

        # Tier 3: 截断工作内存
        compressed = self._truncate_working_memory(compressed)

        # 计算 Token
        tokens = await self.token_counter.count(compressed)

        return compressed, tokens

    def _split_messages(
        self,
        messages: list[BaseMessage],
    ) -> tuple[list[BaseMessage], list[BaseMessage]]:
        """
        分离工作内存和待归档消息。

        Args:
            messages: 消息列表

        Returns:
            (工作内存消息, 待归档消息)
        """
        total = len(messages)

        if total <= self.min_working_memory + 3:
            return messages, []

        # 计算工作内存大小
        working_size = min(self.max_working_memory, total - 3)
        split_idx = total - working_size

        # 避免在 tool 消息中间分割
        while split_idx > 3 and isinstance(messages[split_idx], ToolMessage):
            split_idx -= 1

        return messages[split_idx:], messages[:split_idx]

    async def _generate_summary(
        self,
        messages: list[BaseMessage],
    ) -> Optional[HumanMessage]:
        """
        生成摘要消息。

        Args:
            messages: 待归档的消息

        Returns:
            摘要消息
        """
        if not messages:
            return None

        # 简单摘要: 统计信息
        human_count = sum(1 for m in messages if isinstance(m, HumanMessage))
        ai_count = sum(1 for m in messages if isinstance(m, AIMessage))
        tool_count = sum(1 for m in messages if isinstance(m, ToolMessage))

        # 提取关键信息
        key_points = []
        for msg in messages:
            if isinstance(msg, HumanMessage):
                content = str(msg.content)[:200]
                if content:
                    key_points.append(f"用户: {content}")
            elif isinstance(msg, AIMessage):
                content = str(msg.content)[:200]
                if content and not msg.tool_calls:
                    key_points.append(f"助手: {content}")

        summary_content = (
            f"[归档摘要]\n"
            f"共 {len(messages)} 条消息 (用户: {human_count}, 助手: {ai_count}, 工具: {tool_count})\n"
            f"关键内容:\n" + "\n".join(key_points[:5])
        )

        return HumanMessage(
            content=summary_content,
            additional_kwargs={"_is_summary": True},
        )

    def _truncate_working_memory(
        self,
        messages: list[BaseMessage],
    ) -> list[BaseMessage]:
        """
        截断工作内存中的长消息。

        Args:
            messages: 消息列表

        Returns:
            截断后的消息列表
        """
        result = []

        # 找出工具消息的索引
        tool_indices = [
            i for i, m in enumerate(messages)
            if isinstance(m, ToolMessage)
        ]

        for i, msg in enumerate(messages):
            if isinstance(msg, ToolMessage):
                # 工具输出截断
                limit = (
                    self.TOOL_OUTPUT_RECENT_LIMIT
                    if i in tool_indices[-2:]
                    else self.TOOL_OUTPUT_LIMIT
                )
                content = self._truncate_content(str(msg.content), limit)
                result.append(ToolMessage(
                    content=content,
                    tool_call_id=msg.tool_call_id,
                    name=msg.name,
                ))

            elif isinstance(msg, HumanMessage):
                # 用户消息截断
                is_summary = msg.additional_kwargs.get("_is_summary", False)
                if is_summary:
                    result.append(msg)
                else:
                    content = self._truncate_content(
                        str(msg.content), self.USER_MESSAGE_LIMIT
                    )
                    result.append(HumanMessage(
                        content=content,
                        additional_kwargs=msg.additional_kwargs,
                    ))

            elif isinstance(msg, AIMessage):
                # 助手消息截断
                content = self._truncate_content(
                    str(msg.content), self.ASSISTANT_MESSAGE_LIMIT
                )
                result.append(AIMessage(
                    content=content,
                    tool_calls=msg.tool_calls,
                    additional_kwargs=msg.additional_kwargs,
                ))

            else:
                result.append(msg)

        return result

    @staticmethod
    def _truncate_content(content: str, limit: int) -> str:
        """
        截断内容，保留首尾。

        Args:
            content: 原始内容
            limit: 字符限制

        Returns:
            截断后的内容
        """
        if len(content) <= limit:
            return content

        # 保留首尾
        keep = limit - 100
        start = keep // 2
        end = keep - start

        return (
            content[:start]
            + f"\n\n... ({len(content) - keep} chars truncated) ...\n\n"
            + content[-end:]
        )
