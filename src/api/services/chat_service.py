"""
对话服务

提供对话会话管理和 Agent 对话功能
"""
import json
import uuid
from typing import AsyncGenerator

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import HumanMessage, AIMessage, AIMessageChunk, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col

from src.api.services import SSEEventType
from src.api.services.agent_service import AgentService
from src.api.services.llmconfig.llm_config_service import create_llm_from_request
from src.api.models.chat import ChatSessionCreate, ChatMessageSend
from src.api.models.db.chat_session import ChatSession
from src.api.models.db.chat_message import ChatMessage
from src.api.models.db.llm_config import LLMConfig
from src.api.models.db.review_task import ReviewTask
from src.api.models.db.review_result import ReviewResult
from src.api.models.db.text_block import TextBlocks
from src.api.models.db.documents import Documents
from src.api.models.response import BusinessError
from src.core.agent.simple_agent import SimpleAgent, AgentConfig
from src.core.config import logger
from src.core.llm.llm_factory import create_llm_service


class ChatService:
    """对话服务类"""

    @classmethod
    async def create_session(
        cls,
        user_id: int,
        request: ChatSessionCreate,
        session: AsyncSession,
    ) -> ChatSession:
        """创建对话会话"""
        # 生成 thread_id
        thread_id = str(uuid.uuid4())

        # 生成会话名称
        name = request.name
        if not name and request.review_task_id:
            # 获取关联的文档名称
            result = await session.execute(
                select(Documents.filename)
                .join(ReviewTask, ReviewTask.document_id == Documents.id)
                .where(ReviewTask.id == request.review_task_id)
            )
            filename = result.scalar_one_or_none()
            name = f"关于「{filename or '审查任务'}」的对话"
        elif not name:
            name = "新对话"

        chat_session = ChatSession(
            user_id=user_id,
            review_task_id=request.review_task_id,
            name=name,
            thread_id=thread_id,
            llm_config_id=request.llm_config_id,
        )
        session.add(chat_session)
        await session.commit()
        await session.refresh(chat_session)

        logger.info(f"创建对话会话: id={chat_session.id}, thread_id={thread_id}")
        return chat_session

    @classmethod
    async def get_sessions(
        cls,
        user_id: int,
        review_task_id: int | None,
        session: AsyncSession,
    ) -> list[ChatSession]:
        """获取会话列表"""
        query = select(ChatSession).where(ChatSession.user_id == user_id)

        if review_task_id:
            query = query.where(ChatSession.review_task_id == review_task_id)

        query = query.order_by(col(ChatSession.updated_at).desc())
        result = await session.execute(query)
        return list(result.scalars().all())

    @classmethod
    async def get_messages(
        cls,
        session_id: int,
        user_id: int,
        db_session: AsyncSession,
    ) -> list[ChatMessage]:
        """获取会话消息"""
        # 验证会话归属
        result = await db_session.execute(
            select(ChatSession).where(
                and_(ChatSession.id == session_id, ChatSession.user_id == user_id)
            )
        )
        chat_session = result.scalar_one_or_none()
        if not chat_session:
            raise BusinessError("会话不存在", 404)

        # 获取消息
        result = await db_session.execute(
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(col(ChatMessage.created_at))
        )
        return list(result.scalars().all())

    @classmethod
    async def delete_session(
        cls,
        session_id: int,
        user_id: int,
        db_session: AsyncSession,
    ) -> None:
        """删除会话"""
        result = await db_session.execute(
            select(ChatSession).where(
                and_(ChatSession.id == session_id, ChatSession.user_id == user_id)
            )
        )
        chat_session = result.scalar_one_or_none()
        if not chat_session:
            raise BusinessError("会话不存在", 404)

        await db_session.delete(chat_session)
        await db_session.commit()
        logger.info(f"删除对话会话: id={session_id}")

    @classmethod
    async def stream_chat(
        cls,
        session_id: int,
        user_id: int,
        request: ChatMessageSend,
        db_session: AsyncSession,
    ) -> AsyncGenerator[dict, None]:
        """流式对话"""
        # 获取会话
        result = await db_session.execute(
            select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user_id)
        )
        chat_session = result.scalar_one_or_none()
        if not chat_session:
            raise BusinessError("会话不存在", 404)

        # 获取模型配置
        llm_config = None
        if chat_session.llm_config_id:
            result = await db_session.execute(
                select(LLMConfig).where(LLMConfig.id == chat_session.llm_config_id)
            )
            llm_config = result.scalar_one_or_none()

        # 获取审查结果作为上下文
        review_context = await cls._build_review_context(
            chat_session.review_task_id, db_session
        )

        # 创建 LLM
        llm_config_id = None
        if llm_config:
            llm_config_id = llm_config.id
        llm, final_provider = await create_llm_from_request(
            llm_config_id=llm_config_id,
            enable_thinking=request.enable_thinking,
            stream=True,
            db_session=db_session,
        )

        # 创建 Agent 工具
        tools = await cls._create_tools(chat_session.review_task_id, db_session)

        # 创建 Agent
        agent_config = AgentConfig(
            name="chat_agent",
            system_prompt=cls._build_system_prompt(review_context),
        )

        agent_instance = SimpleAgent(llm=llm, tools=tools, config=agent_config)
        agent = await agent_instance.init()

        # 保存用户消息
        user_message = ChatMessage(
            session_id=session_id,
            role="user",
            content=request.content,
        )
        db_session.add(user_message)
        await db_session.commit()

        # 发送会话ID
        yield {"event": "session_id", "data": str(session_id)}

        # 流式执行
        config: RunnableConfig = {"configurable": {"thread_id": chat_session.thread_id}}
        messages = [HumanMessage(content=request.content)]

        full_response = ""
        res = agent.astream(
            input={"messages": messages},
            config=config,
            stream_mode=["updates", "messages", "custom"],
        )
        async for item in AgentService.format_message(res):
            event_data = json.loads(item)
            if event_data.get("event") == SSEEventType.ANSWER:
                full_response += event_data.get("data", "")
            yield item
        # async for stream_mode, chunk in agent.astream(
        #     input={"messages": messages},
        #     config=config,
        #     stream_mode=["updates", "messages", "custom"],
        # ):
        #     if stream_mode == "messages":
        #         async for item in cls._handle_message_chunk(chunk):
        #             if item.get("event") == "answer":
        #                 full_response += item.get("data", "")
        #             yield item
        #     elif stream_mode == "updates":
        #         async for item in cls._handle_updates_chunk(chunk):
        #             yield item

        # 保存助手消息
        assistant_message = ChatMessage(
            session_id=session_id,
            role="assistant",
            content=full_response,
        )
        db_session.add(assistant_message)
        await db_session.commit()

        yield {"event": "done", "data": "DONE"}


    @classmethod
    async def _build_review_context(
        cls,
        review_task_id: int | None,
        db_session: AsyncSession,
    ) -> str:
        """构建审查结果上下文"""
        if not review_task_id:
            return ""

        # 获取审查结果
        result = await db_session.execute(
            select(ReviewResult).where(ReviewResult.review_task_id == review_task_id)
        )
        review_results = result.scalars().all()

        if not review_results:
            return ""

        # 构建上下文
        context_parts = ["以下是合同审查发现的问题：\n"]
        for i, r in enumerate(review_results, 1):
            page_number = r.anchor.get("page_number", "?") if r.anchor else "?"
            context_parts.append(
                f"{i}. [{r.level}] {r.title}\n"
                f"   位置: 第{page_number}页\n"
                f"   描述: {r.description}\n"
            )
            if r.suggestion:
                context_parts.append(f"   建议: {r.suggestion}\n")

        return "\n".join(context_parts)

    @classmethod
    async def _create_tools(
        cls,
        review_task_id: int | None,
        db_session: AsyncSession,
    ):
        """创建 Agent 工具"""
        from langchain_core.tools import tool

        @tool
        async def get_contract_paragraph(page_number: int, paragraph_index: int = 0) -> str:
            """获取合同指定页面的段落内容。

            Args:
                page_number: 页码（从1开始）
                paragraph_index: 段落索引（从0开始，可选）

            Returns:
                段落文本内容
            """
            if not review_task_id:
                return "无法获取合同内容：未关联审查任务"

            # 获取文档ID
            result = await db_session.execute(
                select(ReviewTask.document_id).where(ReviewTask.id == review_task_id)
            )
            document_id = result.scalar_one_or_none()
            if not document_id:
                return "无法获取合同内容：文档不存在"

            # 获取文本块
            if paragraph_index > 0:
                result = await db_session.execute(
                    select(TextBlocks).where(
                        and_(
                            TextBlocks.document_id == document_id,
                            TextBlocks.page_number == page_number,
                            TextBlocks.paragraph_index == paragraph_index,
                        )
                    )
                )
            else:
                # 获取整页内容
                result = await db_session.execute(
                    select(TextBlocks)
                    .where(
                        and_(
                            TextBlocks.document_id == document_id,
                            TextBlocks.page_number == page_number,
                        )
                    )
                    .order_by(col(TextBlocks.paragraph_index))
                )

            blocks = result.scalars().all()
            if not blocks:
                return f"未找到第{page_number}页的内容"

            return "\n\n".join([b.content for b in blocks])

        @tool
        async def search_contract_content(query: str) -> str:
            """搜索合同中与查询相关的内容。

            Args:
                query: 搜索关键词或问题

            Returns:
                相关段落列表
            """
            if not review_task_id:
                return "无法搜索合同内容：未关联审查任务"

            # 获取文档ID
            result = await db_session.execute(
                select(ReviewTask.document_id).where(ReviewTask.id == review_task_id)
            )
            document_id = result.scalar_one_or_none()
            if not document_id:
                return "无法搜索合同内容：文档不存在"

            # 简单的关键词搜索
            result = await db_session.execute(
                select(TextBlocks)
                .where(
                    and_(
                        TextBlocks.document_id == document_id,
                        TextBlocks.content.contains(query),
                    )
                )
                .limit(5)
            )
            blocks = result.scalars().all()

            if not blocks:
                return f"未找到与「{query}」相关的内容"

            results = []
            for b in blocks:
                results.append(f"[第{b.page_number}页] {b.content[:200]}...")

            return "\n\n".join(results)

        return [get_contract_paragraph, search_contract_content]

    @classmethod
    def _build_system_prompt(cls, review_context: str) -> str:
        """构建系统提示词"""
        base_prompt = """你是一个专业的合同审查助手。你的任务是帮助用户理解合同审查结果，回答关于合同内容的问题。

请遵循以下原则：
1. 回答要准确、专业、简洁
2. 引用具体条款时要标明位置（页码）
3. 如果需要查看合同原文，请使用工具获取
4. 不要编造或猜测合同内容

"""

        if review_context:
            return base_prompt + "\n" + review_context

        return base_prompt

    @classmethod
    async def _handle_message_chunk(cls, chunk) -> AsyncGenerator[dict, None]:
        """处理消息块"""
        token, metadata = chunk

        if isinstance(token, AIMessageChunk):
            for block in token.content_blocks:
                if not block or block.get("type") == "tool_call_chunk":
                    continue

                content_value = block.get("text", "")
                if content_value:
                    yield {"event": "answer", "data": content_value}

        elif isinstance(token, ToolMessage):
            logger.debug(f"工具调用结果: {token}")

    @classmethod
    async def _handle_updates_chunk(cls, chunk) -> AsyncGenerator[dict, None]:
        """处理更新块"""
        for source, update in chunk.items():
            if source in ("model", "tools"):
                message = update.get("messages", [])[-1] if update.get("messages") else None
                if message:
                    if isinstance(message, AIMessage) and message.tool_calls:
                        yield {
                            "event": "tool_call",
                            "data": [
                                {"name": tc["name"], "args": tc["args"]}
                                for tc in message.tool_calls
                            ],
                        }
                    elif isinstance(message, ToolMessage):
                        yield {"event": "tool_result", "data": "工具调用完成"}
