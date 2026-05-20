import json
from collections.abc import AsyncIterator
from typing import Any

from langchain_core.messages import HumanMessage, AIMessage, ToolMessage, AIMessageChunk
from langchain_core.runnables import RunnableConfig
from langgraph.graph.state import CompiledStateGraph

from src.api.services import SSEEventType, format_sse_event
from src.api.models import QueryRequest
from src.core.agent.simple_agent import get_simple_agent
from src.core.config import logger


class AgentService:
    @classmethod
    async def create_agent(cls, request: QueryRequest):
        # 获取模型
        simple_agent = await get_simple_agent(request.provider, request.enable_thinking)
        agent = await simple_agent.init()
        return agent

    """
    Agent 服务。

    提供 Agent 的创建、运行、停止、查询等功能。
    """
    @classmethod
    async def invoke_formatter(cls, request: QueryRequest):
        """
        执行简单回答
        :param request: 问答请求
        :return: 格式化后的回答
        """

        config: RunnableConfig = {"configurable": {"thread_id": request.session_id}}
        agent = await cls.create_agent(request)
        yield json.dumps({'event': 'sessionId', 'data': request.session_id}, ensure_ascii=False)
        messages = [HumanMessage(content=request.messages)]

        resp = await agent.ainvoke(input={"messages": messages}, config=config)
        logger.info(f"llm回答type: {type(resp)}")
        for block in resp['messages']:
            if isinstance(block, AIMessage):
                logger.info(f"llm回答信息: {block}")
                if request.enable_thinking and block.additional_kwargs.get("reasoning_content"):
                    yield json.dumps({'event': 'think', 'data': block.additional_kwargs.get("reasoning_content")}, ensure_ascii=False)
                yield json.dumps({'event': 'answer', 'data': block.content}, ensure_ascii=False)
            elif isinstance(block, ToolMessage):
                logger.debug(f"invoke工具调用: {block}")

        yield json.dumps({'event': 'done', 'data': 'DONE'}, ensure_ascii=False)

    @classmethod
    async def stream_formatter(cls, request: QueryRequest):
        """
        执行流式回答
        :param request: 问答请求
        :return: 格式化后的回答
        """
        config: RunnableConfig = {"configurable": {"thread_id": request.session_id}}
        agent = await cls.create_agent(request)
        yield json.dumps({'event': 'sessionId', 'data': request.session_id}, ensure_ascii=False)
        messages = [HumanMessage(content=request.messages)]

        async for stream_mode, chunk in agent.astream(input={"messages": messages}, config=config, context=request, stream_mode=["updates", "messages", "custom"]):
            if stream_mode == "messages":
                async for item in _handle_message_chunk(chunk):
                    yield item
            elif stream_mode == "updates":
                async for item in _handle_updates_chunk(chunk):
                    yield item
            elif stream_mode == "custom":
                logger.debug(f"自定义-chunk：{chunk}")

        yield json.dumps({'event': 'done', 'data': 'DONE'}, ensure_ascii=False)

    @classmethod
    async def format_message(cls, res: AsyncIterator[dict[str, Any] | Any]):
        """
        格式化llm信息
        :param res: llm回答
        :return: 格式化后的回答
        """
        async for stream_mode, chunk in res:
            if stream_mode == "messages":
                async for item in _handle_message_chunk(chunk):
                    yield item
            elif stream_mode == "updates":
                async for item in _handle_updates_chunk(chunk):
                    yield item
            elif stream_mode == "custom":
                logger.debug(f"自定义-chunk：{chunk}")


async def _handle_message_chunk(chunk):
    # 文本信息，元数据
    token, metadata = chunk

    # 如果是AI消息
    if isinstance(token, AIMessageChunk):
        reasoning_content = token.additional_kwargs.get("reasoning_content")
        has_reasoning = False
        if reasoning_content:
            has_reasoning = True
            logger.debug(f"深度思考信息: {reasoning_content}")
            yield format_sse_event(SSEEventType.THINKING, reasoning_content)
            # yield json.dumps({'event': 'think', 'data': reasoning_content}, ensure_ascii=False)

        for block in token.content_blocks:
            # 调用工具的内容，这一部分不需要显示
            if not block or block['type'] == "tool_call_chunk":
                continue
            else:
                reasoning_value = block.get('reasoning', '')
                content_value = block.get('text', '')
                if reasoning_value:
                    if not has_reasoning:
                        logger.debug(f"深度思考信息: {reasoning_value}")
                        # yield json.dumps({'event': 'think', 'data': reasoning_value}, ensure_ascii=False)
                        yield format_sse_event(SSEEventType.THINKING, reasoning_value)
                else:
                    logger.debug(f"llm回答信息: {content_value}")
                    yield format_sse_event(SSEEventType.ANSWER, content_value)
                    # yield json.dumps({'event': 'answer', 'data': content_value}, ensure_ascii=False)
    # 如果是工具调用信息
    elif isinstance(token, ToolMessage):
        logger.debug(f"工具调用信息: {token}")
    # 其他类型的消息
    else:
        logger.warning(f"未知类型的消息: {type(token)}。\nToken具体内容：{token}\nMetadata：{metadata}")


async def _handle_updates_chunk(chunk):
    for source, update in chunk.items():
        # 是模型或者工具
        if source in ("model", "tools"):
            message = update["messages"][-1]
            # 说明准备要调用
            if isinstance(message, AIMessage) and message.tool_calls:
                # yield json.dumps({'event': 'tool_call', 'data': message.tool_calls}, ensure_ascii=False)
                yield format_sse_event(SSEEventType.TOOL_CALL, message.tool_calls)
            elif isinstance(message, ToolMessage):
                # 调用工具完成
                # yield json.dumps({'event': 'tool_result', 'data': message.content_blocks}, ensure_ascii=False)
                yield format_sse_event(SSEEventType.TOOL_RESULT, message.content_blocks)

