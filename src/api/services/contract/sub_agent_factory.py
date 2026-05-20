"""
子 Agent 工厂

创建和管理各类子 Agent 实例
支持流式思考输出
"""

import asyncio
from typing import Any, Callable, AsyncGenerator, Optional
from dataclasses import dataclass

from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage, AIMessageChunk

from src.api.models.dto.multi_agent_schemas import (
    InitialCheckResult,
    KeyElementsResult,
    RiskAssessmentResult,
    ComplianceCheckResult,
    RiskLevel,
    CheckStatus,
)
from src.core.config.logger import logger
from src.core.prompt.contract_review_templates import (
    CONTRACT_INITIAL_CHECK_PROMPT,
    CONTRACT_KEY_ELEMENTS_PROMPT,
    CONTRACT_RISK_ASSESSMENT_PROMPT,
    CONTRACT_COMPLIANCE_CHECK_PROMPT,
)


# 思考回调类型：接收 agent_name, thinking_content
ThinkingCallback = Callable[[str, str], Any]


@dataclass
class AgentResult:
    """Agent 执行结果，包含结构化输出和 token 使用量"""
    output: Any  # 结构化输出
    token_usage: dict  # {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}


class SubAgentFactory:
    """子 Agent 工厂"""

    def __init__(
        self,
        llm: BaseChatModel,
        stream: bool = True,
        enable_thinking: bool = False,
        thinking_callback: Optional[ThinkingCallback] = None,
        provider: str = None,
    ):
        """
        初始化子 Agent 工厂

        Args:
            llm: 基础 LLM 实例
            stream: 是否流式输出
            enable_thinking: 是否启用思考模式
            thinking_callback: 思考内容回调函数，接收 (agent_name, thinking_chunk)
            provider: LLM 提供商（用于特殊处理，如 qwen 不支持 tool_choice）
        """
        self.llm = llm
        self.stream = stream
        self.enable_thinking = enable_thinking
        self.thinking_callback = thinking_callback
        self.provider = provider
        self._agents: dict[str, Any] = {}
        self._last_token_usage: dict = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}

    def _is_qwen_provider(self) -> bool:
        """检查是否为 qwen provider"""
        return self.provider and self.provider.lower() == "qwen"

    async def _invoke_agent(
        self,
        agent: Any,
        messages: list,
        schema_type: type,
    ) -> Any:
        """
        统一调用 Agent，区分 qwen 和普通模式

        Args:
            agent: Agent 实例（可能是 Agent 或 structured_llm）
            messages: 消息列表
            schema_type: 输出 Schema 类型

        Returns:
            结构化输出实例
        """
        # qwen 模式：structured_llm 直接返回结构化对象
        if self._is_qwen_provider():
            # qwen 要求 messages 中必须包含 "json" 这个词才能使用 json_object 模式
            # 在最后一条消息中添加 json 提示
            qwen_messages = messages.copy()
            if qwen_messages and hasattr(qwen_messages[-1], 'content'):
                last_msg = qwen_messages[-1]
                qwen_messages[-1] = HumanMessage(
                    content=last_msg.content + "\n\n请以 json 格式返回结果。"
                )

            # 调试日志：输出最终发送的 messages
            logger.info(f"[qwen 模式] 调用 agent，schema={schema_type.__name__}")
            for i, msg in enumerate(qwen_messages):
                content_preview = str(msg.content)[:500] + "..." if len(str(msg.content)) > 500 else str(msg.content)
                logger.info(f"  Message[{i}] ({type(msg).__name__}): {content_preview}")

            result = await agent.ainvoke(qwen_messages)
            # with_structured_output 直接返回 schema 实例
            if isinstance(result, schema_type):
                return result
            # 兼容 dict 返回
            if isinstance(result, dict):
                try:
                    return schema_type(**result)
                except Exception as e:
                    logger.warning(f"结构化输出转换失败: {e}")
            return None

        # 普通 Agent 模式
        raw_result = await agent.ainvoke({"messages": messages})
        return self._extract_structured_output(raw_result, schema_type)

    def _create_sub_agent(
        self,
        output_schema: type,
        system_prompt: str,
        agent_key: str,
    ) -> Any:
        """
        创建子 Agent

        Args:
            output_schema: 输出 Schema
            system_prompt: 系统提示词
            agent_key: Agent 缓存键

        Returns:
            Agent 实例
        """
        if agent_key not in self._agents:
            # qwen 不支持 tool_choice，使用 with_structured_output 替代
            if self._is_qwen_provider():
                structured_llm = self.llm.with_structured_output(output_schema)
                self._agents[agent_key] = structured_llm
                logger.info(f"创建子 Agent (llm 模式): {agent_key}")
            else:
                self._agents[agent_key] = create_agent(
                    model=self.llm,
                    tools=[],
                    response_format=ToolStrategy(
                        schema=output_schema,
                        handle_errors=True,
                        tool_message_content=f"{agent_key} 正在处理...",
                    ),
                )
                logger.info(f"创建子 Agent: {agent_key}")
        return self._agents[agent_key]

    def get_initial_check_agent(self) -> Any:
        """获取初审 Agent"""
        return self._create_sub_agent(
            InitialCheckResult,
            CONTRACT_INITIAL_CHECK_PROMPT,
            "initial_check",
        )

    def get_key_elements_agent(self) -> Any:
        """获取要素提取 Agent"""
        return self._create_sub_agent(
            KeyElementsResult,
            CONTRACT_KEY_ELEMENTS_PROMPT,
            "key_elements",
        )

    def get_risk_assessment_agent(self) -> Any:
        """获取风险评估 Agent"""
        return self._create_sub_agent(
            RiskAssessmentResult,
            CONTRACT_RISK_ASSESSMENT_PROMPT,
            "risk_assessment",
        )

    def get_compliance_agent(self) -> Any:
        """获取合规检查 Agent"""
        return self._create_sub_agent(
            ComplianceCheckResult,
            CONTRACT_COMPLIANCE_CHECK_PROMPT,
            "compliance",
        )

    async def run_initial_check(self, contract_content: str) -> InitialCheckResult:
        """
        执行初审

        Args:
            contract_content: 合同内容

        Returns:
            初审结果
        """
        agent = self.get_initial_check_agent()
        messages = [
            SystemMessage(content=CONTRACT_INITIAL_CHECK_PROMPT),
            HumanMessage(content=f"请审查以下合同：\n\n{contract_content}"),
        ]

        if self.stream:
            # 流式执行
            result = await self._run_agent_with_thinking(
                agent, messages, "初审", InitialCheckResult
            )
            if result:
                return result
        else:
            # 非流式执行
            result = await self._invoke_agent(agent, messages, InitialCheckResult)
            if result:
                return result

        # 降级：返回默认结果
        return InitialCheckResult(
            status=CheckStatus.WARNING,
            summary="初审未能完成结构化输出",
        )

    async def run_key_elements(self, contract_content: str) -> KeyElementsResult:
        """
        执行要素提取

        Args:
            contract_content: 合同内容

        Returns:
            关键要素结果
        """
        agent = self.get_key_elements_agent()
        messages = [
            SystemMessage(content=CONTRACT_KEY_ELEMENTS_PROMPT),
            HumanMessage(content=f"请从以下合同中提取关键要素：\n\n{contract_content}"),
        ]

        if self.stream:
            # 流式执行
            result = await self._run_agent_with_thinking(
                agent, messages, "要素提取", KeyElementsResult
            )
            if result:
                return result
        else:
            # 非流式执行 - 使用统一调用方法
            result = await self._invoke_agent(agent, messages, KeyElementsResult)
            if result:
                return result

        return KeyElementsResult()

    async def run_risk_assessment(
        self,
        contract_content: str,
        key_elements: KeyElementsResult | None = None,
    ) -> RiskAssessmentResult:
        """
        执行风险评估

        Args:
            contract_content: 合同内容
            key_elements: 关键要素（可选，用于增强分析）

        Returns:
            风险评估结果
        """
        agent = self.get_risk_assessment_agent()

        # 构建增强提示
        prompt = f"请对以下合同进行风险评估：\n\n{contract_content}"
        if key_elements and key_elements.parties:
            parties_str = ", ".join([
                f"{p.role}: {p.name}"
                for p in key_elements.parties
            ])
            prompt = f"合同当事人: {parties_str}\n\n{prompt}"

        messages = [
            SystemMessage(content=CONTRACT_RISK_ASSESSMENT_PROMPT),
            HumanMessage(content=prompt),
        ]

        if self.stream:
            # 流式执行
            result = await self._run_agent_with_thinking(
                agent, messages, "风险评估", RiskAssessmentResult
            )
            if result:
                return result
        else:
            # 非流式执行 - 使用统一调用方法
            result = await self._invoke_agent(agent, messages, RiskAssessmentResult)
            if result:
                return result

        return RiskAssessmentResult(
            overall_risk_level=RiskLevel.LOW,
            summary="风险评估未能完成结构化输出",
        )

    async def run_compliance_check(
        self,
        contract_content: str,
        key_elements: KeyElementsResult | None = None,
    ) -> ComplianceCheckResult:
        """
        执行合规检查

        Args:
            contract_content: 合同内容
            key_elements: 关键要素（可选）

        Returns:
            合规检查结果
        """
        agent = self.get_compliance_agent()

        prompt = f"请对以下合同进行合规检查：\n\n{contract_content}"
        if key_elements and key_elements.parties:
            parties_str = ", ".join([
                f"{p.role}: {p.name}"
                for p in key_elements.parties
            ])
            prompt = f"合同当事人: {parties_str}\n\n{prompt}"

        messages = [
            SystemMessage(content=CONTRACT_COMPLIANCE_CHECK_PROMPT),
            HumanMessage(content=prompt),
        ]

        if self.stream:
            # 流式执行
            result = await self._run_agent_with_thinking(
                agent, messages, "合规检查", ComplianceCheckResult
            )
            if result:
                return result
        else:
            # 非流式执行 - 使用统一调用方法
            result = await self._invoke_agent(agent, messages, ComplianceCheckResult)
            if result:
                return result

        return ComplianceCheckResult(
            summary="合规检查未能完成结构化输出",
        )

    def get_token_usage(self) -> dict:
        """获取累计的 token 使用量"""
        return self._last_token_usage.copy()

    async def _run_agent_with_thinking(
        self,
        agent: Any,
        messages: list,
        agent_name: str,
        schema_type: type,
    ) -> Any:
        """
        执行 Agent 并支持流式思考输出

        Args:
            agent: Agent 实例
            messages: 消息列表
            agent_name: Agent 名称
            schema_type: 输出 Schema 类型

        Returns:
            结构化输出结果
        """
        if self.stream:
            # 流式执行，发送思考内容
            result = {"messages": []}
            full_content = ""
            thinking_content = ""

            logger.info(f"开始流式执行 Agent: {agent_name}")

            async for stream_mode, chunk in agent.astream(
                {"messages": messages},
                stream_mode=["messages", "updates"],
            ):
                if stream_mode == "messages":
                    token, metadata = chunk
                    logger.info(f"{"-"*20}token: {token}")
                    if isinstance(token, AIMessageChunk):
                        # 提取思考内容（reasoning_content）
                        reasoning = token.additional_kwargs.get("reasoning_content", "")
                        if reasoning:
                            thinking_content += reasoning
                            logger.info(f"{"="*20}思考内容1: {reasoning}")
                            # 通过回调发送思考片段
                            await self._emit_thinking(agent_name, reasoning)
                            # yield 控制权给事件循环，让队列消费端有机会处理
                            await asyncio.sleep(0)

                        # 提取普通内容
                        for block in token.content_blocks:
                            if block and block.get("type") != "tool_call_chunk":
                                reasoning_val = block.get("reasoning", "")
                                logger.info(f"{"=" * 20}思考内容2: {reasoning_val}")
                                text_val = block.get("text", "")
                                if reasoning_val:
                                    thinking_content += reasoning_val
                                    await self._emit_thinking(agent_name, reasoning_val)
                                    # yield 控制权给事件循环
                                    await asyncio.sleep(0)
                                elif text_val:
                                    full_content += text_val

                elif stream_mode == "updates":
                    # 收集更新结果
                    logger.info(f"收到 updates: {list(chunk.keys())}")
                    for source, update in chunk.items():
                        if "messages" in update:
                            result["messages"].extend(update["messages"])
                            # 调试日志
                            for msg in update["messages"]:
                                logger.debug(f"消息类型: {type(msg).__name__}")
                                if hasattr(msg, "tool_calls"):
                                    logger.debug(f"tool_calls: {msg.tool_calls}")
                                if hasattr(msg, "artifact"):
                                    logger.debug(f"artifact: {msg.artifact}")

            # 如果没有收集到消息，构建一个默认结果
            if not result["messages"] and full_content:
                from langchain_core.messages import AIMessage
                result["messages"].append(AIMessage(content=full_content))

            logger.debug(f"流式执行完成: messages_count={len(result['messages'])}, content_length={len(full_content)}")

            # 提取结构化输出
            structured = self._extract_structured_output(result, schema_type)
            if structured:
                return structured

            # 降级：尝试从内容解析
            return self._fallback_parse(full_content or thinking_content, schema_type)
        else:
            # 非流式执行
            result = await agent.ainvoke({"messages": messages})
            return self._extract_structured_output(result, schema_type)

    async def _emit_thinking(self, agent_name: str, chunk: str):
        """发送思考片段（仅在 enable_thinking=True 时）"""
        if self.enable_thinking and self.thinking_callback:
            try:
                result = self.thinking_callback(agent_name, chunk)
                # 支持异步回调
                if hasattr(result, '__await__'):
                    await result
            except Exception as e:
                logger.warning(f"发送思考片段失败: {e}")

    def _fallback_parse(self, content: str, schema_type: type) -> Any:
        """
        降级解析：尝试从内容中提取结构化数据

        Args:
            content: 文本内容
            schema_type: 目标 Schema 类型

        Returns:
            结构化输出实例或 None
        """
        import json
        import re

        if not content:
            return None

        # 尝试方式1: 直接提取 JSON 块
        try:
            start = content.find('{')
            end = content.rfind('}') + 1
            if start >= 0 and end > start:
                json_str = content[start:end]
                data = json.loads(json_str)
                return schema_type(**data)
        except Exception as e:
            logger.debug(f"JSON 解析失败 (方式1): {e}")

        # 尝试方式2: 从 markdown 代码块中提取
        try:
            # 匹配 ```json ... ``` 或 ``` ... ```
            pattern = r'```(?:json)?\s*\n(.*?)\n```'
            matches = re.findall(pattern, content, re.DOTALL)
            for match in matches:
                try:
                    data = json.loads(match)
                    return schema_type(**data)
                except Exception:
                    continue
        except Exception as e:
            logger.debug(f"Markdown 代码块解析失败 (方式2): {e}")

        # 尝试方式3: 查找多个 JSON 对象
        try:
            # 查找所有 {...} 模式
            depth = 0
            json_start = -1
            for i, char in enumerate(content):
                if char == '{':
                    if depth == 0:
                        json_start = i
                    depth += 1
                elif char == '}':
                    depth -= 1
                    if depth == 0 and json_start >= 0:
                        json_str = content[json_start:i+1]
                        try:
                            data = json.loads(json_str)
                            # 验证数据是否符合 schema
                            return schema_type(**data)
                        except Exception:
                            pass
                        json_start = -1
        except Exception as e:
            logger.debug(f"多层 JSON 解析失败 (方式3): {e}")

        return None

    def _extract_token_usage(self, result: dict) -> dict:
        """
        从 Agent 结果中提取 token 使用量

        Args:
            result: Agent 执行结果

        Returns:
            token 使用量字典
        """
        usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}

        # 方式1: 从 messages 中的 AIMessage 获取 usage_metadata
        messages = result.get("messages", [])
        for msg in reversed(messages):  # 从最后一条消息开始查找
            if hasattr(msg, "usage_metadata") and msg.usage_metadata:
                meta = msg.usage_metadata
                usage["input_tokens"] = meta.get("input_tokens", 0)
                usage["output_tokens"] = meta.get("output_tokens", 0)
                usage["total_tokens"] = meta.get("total_tokens", 0)
                return usage

            # 方式2: 从 response_metadata 获取
            if hasattr(msg, "response_metadata") and msg.response_metadata:
                token_usage = msg.response_metadata.get("token_usage", {})
                if token_usage:
                    usage["input_tokens"] = token_usage.get("prompt_tokens", 0)
                    usage["output_tokens"] = token_usage.get("completion_tokens", 0)
                    usage["total_tokens"] = token_usage.get("total_tokens", 0)
                    return usage

        logger.debug(f"未能提取 token 使用量: {result.keys()}")
        return usage

    def _extract_structured_output(
        self,
        result: dict,
        schema_type: type,
    ) -> Any | None:
        """
        从 Agent 结果中提取结构化输出

        Args:
            result: Agent 执行结果
            schema_type: 目标 Schema 类型

        Returns:
            结构化输出实例，或 None
        """
        # 方式1: 直接获取 structured_response
        structured = result.get("structured_response")
        if structured:
            if isinstance(structured, schema_type):
                return structured
            if isinstance(structured, dict):
                try:
                    return schema_type(**structured)
                except Exception as e:
                    logger.warning(f"结构化输出转换失败: {e}")

        # 方式2: 从 messages 中获取
        messages = result.get("messages", [])
        if messages:
            # 从后向前遍历消息，找到包含结构化输出的消息
            for message in reversed(messages):
                # 调试日志
                logger.debug(f"检查消息类型: {type(message).__name__}")

                # 检查 tool_calls
                if hasattr(message, "tool_calls") and message.tool_calls:
                    for tool_call in message.tool_calls:
                        logger.debug(f"tool_call: {tool_call}")
                        if tool_call.get("args"):
                            try:
                                return schema_type(**tool_call["args"])
                            except Exception as e:
                                logger.warning(f"tool_call 转换失败: {e}")

                # 检查 artifact（确保不为 None）
                if hasattr(message, "artifact"):
                    logger.debug(f"artifact: {message.artifact}")
                    if message.artifact is not None:
                        try:
                            return schema_type(**message.artifact)
                        except Exception as e:
                            logger.warning(f"artifact 转换失败: {e}")

                # 检查 content 中的 JSON
                if hasattr(message, "content") and message.content:
                    content = message.content
                    if isinstance(content, str):
                        parsed = self._fallback_parse(content, schema_type)
                        if parsed:
                            logger.info(f"从内容中成功解析结构化输出: {schema_type.__name__}")
                            return parsed

        logger.warning(f"未能提取结构化输出: schema={schema_type.__name__}")
        return None
