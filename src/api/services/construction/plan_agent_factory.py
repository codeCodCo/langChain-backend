"""
施工方案审查子 Agent 工厂

创建和管理各类施工方案审查子 Agent 实例
支持流式思考输出
"""

import asyncio
from typing import Any, Callable, Optional
from dataclasses import dataclass

from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage, AIMessageChunk

from src.api.models.dto.plan_review_schemas import (
    PlanInitialCheckResult,
    PlanKeyElementsResult,
    PlanRiskAssessmentResult,
    PlanComplianceCheckResult,
    RiskLevel,
    CheckStatus,
)
from src.core.config.logger import logger
from src.core.prompt.plan_review_templates import get_plan_prompts


# 思考回调类型：接收 agent_name, thinking_content
ThinkingCallback = Callable[[str, str], Any]


@dataclass
class AgentResult:
    """Agent 执行结果，包含结构化输出和 token 使用量"""
    output: Any  # 结构化输出
    token_usage: dict  # {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}


class PlanAgentFactory:
    """施工方案审查子 Agent 工厂"""

    def __init__(
        self,
        llm: BaseChatModel,
        plan_category: str,
        enable_thinking: bool = False,
        thinking_callback: Optional[ThinkingCallback] = None,
        provider: str | None = None,
        stream: bool = True,
    ):
        """
        初始化施工方案审查子 Agent 工厂

        Args:
            llm: 基础 LLM 实例
            plan_category: 方案分类 (foundation_pit/formwork_system)
            enable_thinking: 是否启用流式思考输出
            thinking_callback: 思考内容回调函数
            provider: LLM 提供商（用于兼容性处理）
            stream: 是否流式输出
        """
        self.llm = llm
        self.plan_category = plan_category
        self.enable_thinking = enable_thinking
        self.thinking_callback = thinking_callback
        self.provider = provider
        self.stream = stream
        self._agents: dict[str, Any] = {}
        self._prompts = get_plan_prompts(plan_category)
        self._last_token_usage: dict = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}

    def _is_qwen_provider(self) -> bool:
        """检查是否为 qwen 提供商"""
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
            qwen_messages = messages.copy()
            if qwen_messages and hasattr(qwen_messages[-1], 'content'):
                last_msg = qwen_messages[-1]
                qwen_messages[-1] = HumanMessage(
                    content=last_msg.content + "\n\n请以 json 格式返回结果。"
                )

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
                logger.info(f"创建施工方案审查子 Agent (llm 模式): {agent_key}")
            else:
                # 其他提供商使用 ToolStrategy
                self._agents[agent_key] = create_agent(
                    model=self.llm,
                    tools=[],
                    response_format=ToolStrategy(
                        schema=output_schema,
                        handle_errors=True,
                        tool_message_content=f"{agent_key} 正在处理...",
                    ),
                )
                logger.info(f"创建施工方案审查子 Agent: {agent_key}")
        return self._agents[agent_key]

    def get_initial_check_agent(self) -> Any:
        """获取初审 Agent"""
        return self._create_sub_agent(
            PlanInitialCheckResult,
            self._prompts["initial_check"],
            "plan_initial_check",
        )

    def get_key_elements_agent(self) -> Any:
        """获取要素提取 Agent"""
        return self._create_sub_agent(
            PlanKeyElementsResult,
            self._prompts["key_elements"],
            "plan_key_elements",
        )

    def get_risk_assessment_agent(self) -> Any:
        """获取风险评估 Agent"""
        return self._create_sub_agent(
            PlanRiskAssessmentResult,
            self._prompts["risk_assessment"],
            "plan_risk_assessment",
        )

    def get_compliance_agent(self) -> Any:
        """获取合规检查 Agent"""
        return self._create_sub_agent(
            PlanComplianceCheckResult,
            self._prompts["compliance_check"],
            "plan_compliance",
        )

    async def run_initial_check(self, plan_content: str) -> PlanInitialCheckResult:
        """
        执行初审

        Args:
            plan_content: 施工方案内容

        Returns:
            初审结果
        """
        agent = self.get_initial_check_agent()
        messages = [
            SystemMessage(content=self._prompts["initial_check"]),
            HumanMessage(content=f"请审查以下施工方案：\n\n{plan_content}"),
        ]

        if self.enable_thinking and self.thinking_callback:
            result = await self._run_agent_with_thinking(
                agent, messages, "方案初审", PlanInitialCheckResult
            )
            if result:
                return result
        else:
            raw_result = await agent.ainvoke({"messages": messages})
            usage = self._extract_token_usage(raw_result)
            self._last_token_usage["input_tokens"] += usage.get("input_tokens", 0)
            self._last_token_usage["output_tokens"] += usage.get("output_tokens", 0)
            self._last_token_usage["total_tokens"] += usage.get("total_tokens", 0)
            structured = self._extract_structured_output(raw_result, PlanInitialCheckResult)
            if structured:
                return structured

        return PlanInitialCheckResult(
            status=CheckStatus.WARNING,
            summary="初审未能完成结构化输出",
        )

    async def run_key_elements(self, plan_content: str) -> PlanKeyElementsResult:
        """
        执行要素提取

        Args:
            plan_content: 施工方案内容

        Returns:
            关键要素结果
        """
        agent = self.get_key_elements_agent()
        messages = [
            SystemMessage(content=self._prompts["key_elements"]),
            HumanMessage(content=f"请从以下施工方案中提取关键要素：\n\n{plan_content}"),
        ]

        if self.enable_thinking and self.thinking_callback:
            result = await self._run_agent_with_thinking(
                agent, messages, "要素提取", PlanKeyElementsResult
            )
            if result:
                return result
        else:
            raw_result = await agent.ainvoke({"messages": messages})
            usage = self._extract_token_usage(raw_result)
            self._last_token_usage["input_tokens"] += usage.get("input_tokens", 0)
            self._last_token_usage["output_tokens"] += usage.get("output_tokens", 0)
            self._last_token_usage["total_tokens"] += usage.get("total_tokens", 0)
            structured = self._extract_structured_output(raw_result, PlanKeyElementsResult)
            if structured:
                return structured

        return PlanKeyElementsResult()

    async def run_risk_assessment(
        self,
        plan_content: str,
        key_elements: PlanKeyElementsResult | None = None,
    ) -> PlanRiskAssessmentResult:
        """
        执行风险评估

        Args:
            plan_content: 施工方案内容
            key_elements: 关键要素（可选）

        Returns:
            风险评估结果
        """
        agent = self.get_risk_assessment_agent()

        prompt = f"请对以下施工方案进行风险评估：\n\n{plan_content}"
        if key_elements and key_elements.project_name:
            prompt = f"项目名称: {key_elements.project_name}\n方案名称: {key_elements.plan_name}\n\n{prompt}"

        messages = [
            SystemMessage(content=self._prompts["risk_assessment"]),
            HumanMessage(content=prompt),
        ]

        if self.enable_thinking and self.thinking_callback:
            result = await self._run_agent_with_thinking(
                agent, messages, "风险评估", PlanRiskAssessmentResult
            )
            if result:
                return result
        else:
            raw_result = await agent.ainvoke({"messages": messages})
            usage = self._extract_token_usage(raw_result)
            self._last_token_usage["input_tokens"] += usage.get("input_tokens", 0)
            self._last_token_usage["output_tokens"] += usage.get("output_tokens", 0)
            self._last_token_usage["total_tokens"] += usage.get("total_tokens", 0)
            structured = self._extract_structured_output(raw_result, PlanRiskAssessmentResult)
            if structured:
                return structured

        return PlanRiskAssessmentResult(
            overall_risk_level=RiskLevel.LOW,
            summary="风险评估未能完成结构化输出",
        )

    async def run_compliance_check(
        self,
        plan_content: str,
        key_elements: PlanKeyElementsResult | None = None,
    ) -> PlanComplianceCheckResult:
        """
        执行合规检查

        Args:
            plan_content: 施工方案内容
            key_elements: 关键要素（可选）

        Returns:
            合规检查结果
        """
        agent = self.get_compliance_agent()

        prompt = f"请对以下施工方案进行合规检查：\n\n{plan_content}"
        if key_elements and key_elements.project_name:
            prompt = f"项目名称: {key_elements.project_name}\n\n{prompt}"

        messages = [
            SystemMessage(content=self._prompts["compliance_check"]),
            HumanMessage(content=prompt),
        ]

        if self.enable_thinking and self.thinking_callback:
            result = await self._run_agent_with_thinking(
                agent, messages, "合规检查", PlanComplianceCheckResult
            )
            if result:
                return result
        else:
            raw_result = await agent.ainvoke({"messages": messages})
            usage = self._extract_token_usage(raw_result)
            self._last_token_usage["input_tokens"] += usage.get("input_tokens", 0)
            self._last_token_usage["output_tokens"] += usage.get("output_tokens", 0)
            self._last_token_usage["total_tokens"] += usage.get("total_tokens", 0)
            structured = self._extract_structured_output(raw_result, PlanComplianceCheckResult)
            if structured:
                return structured

        return PlanComplianceCheckResult(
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
        """执行 Agent 并支持流式思考输出"""
        if self.enable_thinking and self.thinking_callback:
            result = {"messages": []}
            full_content = ""
            thinking_content = ""

            logger.info(f"开始流式执行施工方案审查 Agent: {agent_name}")

            async for stream_mode, chunk in agent.astream(
                {"messages": messages},
                stream_mode=["messages", "updates"],
            ):
                if stream_mode == "messages":
                    token, metadata = chunk
                    if isinstance(token, AIMessageChunk):
                        reasoning = token.additional_kwargs.get("reasoning_content", "")
                        if reasoning:
                            thinking_content += reasoning
                            await self._emit_thinking(agent_name, reasoning)
                            await asyncio.sleep(0)

                        for block in token.content_blocks:
                            if block and block.get("type") != "tool_call_chunk":
                                reasoning_val = block.get("reasoning", "")
                                text_val = block.get("text", "")
                                if reasoning_val:
                                    thinking_content += reasoning_val
                                    await self._emit_thinking(agent_name, reasoning_val)
                                    await asyncio.sleep(0)
                                elif text_val:
                                    full_content += text_val

                elif stream_mode == "updates":
                    for source, update in chunk.items():
                        if "messages" in update:
                            result["messages"].extend(update["messages"])

            if not result["messages"] and full_content:
                from langchain_core.messages import AIMessage
                result["messages"].append(AIMessage(content=full_content))

            structured = self._extract_structured_output(result, schema_type)
            if structured:
                return structured

            return self._fallback_parse(full_content or thinking_content, schema_type)
        else:
            result = await agent.ainvoke({"messages": messages})
            return self._extract_structured_output(result, schema_type)

    async def _emit_thinking(self, agent_name: str, chunk: str):
        """发送思考片段"""
        if self.thinking_callback:
            try:
                result = self.thinking_callback(agent_name, chunk)
                if hasattr(result, '__await__'):
                    await result
            except Exception as e:
                logger.warning(f"发送思考片段失败: {e}")

    def _fallback_parse(self, content: str, schema_type: type) -> Any:
        """降级解析"""
        import json
        import re

        if not content:
            return None

        try:
            start = content.find('{')
            end = content.rfind('}') + 1
            if start >= 0 and end > start:
                json_str = content[start:end]
                data = json.loads(json_str)
                return schema_type(**data)
        except Exception as e:
            logger.debug(f"JSON 解析失败: {e}")

        try:
            pattern = r'```(?:json)?\s*\n(.*?)\n```'
            matches = re.findall(pattern, content, re.DOTALL)
            for match in matches:
                try:
                    data = json.loads(match)
                    return schema_type(**data)
                except Exception:
                    continue
        except Exception as e:
            logger.debug(f"Markdown 代码块解析失败: {e}")

        return None

    def _extract_token_usage(self, result: dict) -> dict:
        """从 Agent 结果中提取 token 使用量"""
        usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}

        messages = result.get("messages", [])
        for msg in reversed(messages):
            if hasattr(msg, "usage_metadata") and msg.usage_metadata:
                meta = msg.usage_metadata
                usage["input_tokens"] = meta.get("input_tokens", 0)
                usage["output_tokens"] = meta.get("output_tokens", 0)
                usage["total_tokens"] = meta.get("total_tokens", 0)
                return usage

            if hasattr(msg, "response_metadata") and msg.response_metadata:
                token_usage = msg.response_metadata.get("token_usage", {})
                if token_usage:
                    usage["input_tokens"] = token_usage.get("prompt_tokens", 0)
                    usage["output_tokens"] = token_usage.get("completion_tokens", 0)
                    usage["total_tokens"] = token_usage.get("total_tokens", 0)
                    return usage

        return usage

    def _extract_structured_output(
        self,
        result: dict,
        schema_type: type,
    ) -> Any | None:
        """从 Agent 结果中提取结构化输出"""
        structured = result.get("structured_response")
        if structured:
            if isinstance(structured, schema_type):
                return structured
            if isinstance(structured, dict):
                try:
                    return schema_type(**structured)
                except Exception as e:
                    logger.warning(f"结构化输出转换失败: {e}")

        messages = result.get("messages", [])
        if messages:
            for message in reversed(messages):
                if hasattr(message, "tool_calls") and message.tool_calls:
                    for tool_call in message.tool_calls:
                        if tool_call.get("args"):
                            try:
                                return schema_type(**tool_call["args"])
                            except Exception as e:
                                logger.warning(f"tool_call 转换失败: {e}")

                if hasattr(message, "artifact"):
                    if message.artifact is not None:
                        try:
                            return schema_type(**message.artifact)
                        except Exception as e:
                            logger.warning(f"artifact 转换失败: {e}")

                if hasattr(message, "content") and message.content:
                    content = message.content
                    if isinstance(content, str):
                        parsed = self._fallback_parse(content, schema_type)
                        if parsed:
                            return parsed

        logger.warning(f"未能提取结构化输出: schema={schema_type.__name__}")
        return None
