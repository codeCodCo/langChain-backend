"""
施工方案审查多 Agent 协调服务

协调多个子 Agent 并行/串行执行施工方案审查任务
支持流式思考输出
"""

import asyncio
import time
from collections import deque
from datetime import datetime
from typing import AsyncGenerator, Any, Callable, Awaitable

from langchain_core.language_models import BaseChatModel

from src.api.models.dto.plan_review_schemas import (
    PlanFinalReviewReport,
    PlanInitialCheckResult,
    PlanKeyElementsResult,
    PlanRiskAssessmentResult,
    PlanComplianceCheckResult,
    RiskLevel,
    SubAgentProgress,
    SubAgentStatus,
    PlanRiskItem,
)
from src.api.services.construction.plan_agent_factory import PlanAgentFactory
from src.api.services.sse_events import format_sse_event, SSEEventType
from src.core.config.logger import logger


class PlanReviewCoordinator:
    """施工方案审查多 Agent 协调器"""

    def __init__(
        self,
        llm: BaseChatModel,
        plan_category: str,
        enable_thinking: bool = False,
        provider: str | None = None,
    ):
        """
        初始化协调器

        Args:
            llm: 基础 LLM 实例
            plan_category: 方案分类 (foundation_pit/formwork_system)
            enable_thinking: 是否启用流式思考输出
            provider: LLM 提供商（用于兼容性处理）
        """
        self.llm = llm
        self.plan_category = plan_category
        self.enable_thinking = enable_thinking
        self.provider = provider
        self.progress: dict[str, SubAgentProgress] = {}
        self._thinking_buffer: list[str] = []
        self._last_sent_length = 0
        self._thinking_queue: deque = deque()
        self._factory: PlanAgentFactory | None = None

    def _create_thinking_callback(self) -> Callable[[str, str], Awaitable[None]]:
        """创建思考内容回调函数"""
        async def callback(agent_name: str, chunk: str):
            self._thinking_queue.append((agent_name, chunk))
        return callback

    def _get_factory(self) -> PlanAgentFactory:
        """获取或创建 PlanAgentFactory"""
        if self._factory is None:
            self._factory = PlanAgentFactory(
                llm=self.llm,
                plan_category=self.plan_category,
                enable_thinking=self.enable_thinking,
                thinking_callback=self._create_thinking_callback() if self.enable_thinking else None,
                provider=self.provider,
            )
        return self._factory

    @property
    def factory(self) -> PlanAgentFactory:
        """兼容旧代码的属性访问"""
        return self._get_factory()

    def _update_progress(
        self,
        agent_name: str,
        status: SubAgentStatus,
        message: str = "",
        error: str | None = None,
    ) -> SubAgentProgress:
        """更新 Agent 进度"""
        progress = SubAgentProgress(
            agent_name=agent_name,
            status=status,
            start_time=self.progress.get(agent_name, SubAgentProgress(agent_name=agent_name)).start_time,
            end_time=datetime.now().isoformat() if status in [SubAgentStatus.COMPLETED, SubAgentStatus.FAILED] else None,
            message=message,
            error=error,
        )
        if status == SubAgentStatus.RUNNING and not progress.start_time:
            progress.start_time = datetime.now().isoformat()

        self.progress[agent_name] = progress
        logger.info(f"施工方案审查 Agent 进度更新: {agent_name} -> {status.value}, {message}")
        return progress

    async def execute_review(
        self,
        plan_content: str,
        review_depth: str = "standard",
    ) -> AsyncGenerator[str, None]:
        """
        执行施工方案审查

        执行流程:
        1. 初审 (串行)
        2. 要素提取 + 风险评估 + 合规检查 (串行，支持思考流)
        3. 汇总结果

        Args:
            plan_content: 施工方案内容
            review_depth: 审查深度

        Yields:
            SSE 事件字符串
        """
        start_time = time.time()

        # 发送开始事件
        yield format_sse_event(
            SSEEventType.THINKING,
            f"开始施工方案审查（{self.plan_category}）{'[深度思考模式]' if self.enable_thinking else ''}..."
        )

        try:
            async for event in self._execute_with_thinking_stream(
                plan_content, review_depth, start_time
            ):
                yield event
        except Exception as e:
            logger.error(f"施工方案审查协调执行失败: {e}", exc_info=True)
            yield format_sse_event(SSEEventType.ERROR, {"error": str(e)})

    async def _execute_with_thinking_stream(
        self,
        plan_content: str,
        review_depth: str,
        start_time: float,
    ) -> AsyncGenerator[str, None]:
        """深度思考模式：串行执行，支持流式思考输出"""
        factory = self._get_factory()

        # ==================== Phase 1: 初审 ====================
        self._update_progress("initial_check", SubAgentStatus.RUNNING, "正在执行初审...")
        yield format_sse_event(
            SSEEventType.THINKING,
            "【初审 Agent】检查施工方案基本完整性和格式规范..."
        )

        initial_result = None
        async for item in self._run_agent_with_thinking_output(
            "初审",
            lambda: factory.run_initial_check(plan_content)
        ):
            if isinstance(item, str):
                yield item
            else:
                initial_result = item

        if initial_result is None:
            initial_result = PlanInitialCheckResult(summary="初审未能完成")

        self._update_progress("initial_check", SubAgentStatus.COMPLETED, f"初审完成: {initial_result.summary}")
        yield format_sse_event(
            SSEEventType.THINKING,
            f"【初审完成】状态: {initial_result.status.value}, 页数: {initial_result.page_count}"
        )

        # ==================== Phase 2: 要素提取 ====================
        self._update_progress("key_elements", SubAgentStatus.RUNNING, "提取关键要素...")
        yield format_sse_event(SSEEventType.THINKING, "【要素提取 Agent】正在提取施工方案关键信息...")

        key_elements_result = None
        async for item in self._run_agent_with_thinking_output(
            "要素提取",
            lambda: factory.run_key_elements(plan_content)
        ):
            if isinstance(item, str):
                yield item
            else:
                key_elements_result = item

        if key_elements_result is None:
            key_elements_result = PlanKeyElementsResult()
        self._update_progress("key_elements", SubAgentStatus.COMPLETED, "要素提取完成")

        # ==================== Phase 3: 风险评估 ====================
        self._update_progress("risk_assessment", SubAgentStatus.RUNNING, "风险评估中...")
        yield format_sse_event(SSEEventType.THINKING, "【风险评估 Agent】正在识别施工方案潜在风险...")

        risk_result = None
        async for item in self._run_agent_with_thinking_output(
            "风险评估",
            lambda: factory.run_risk_assessment(plan_content, key_elements_result)
        ):
            if isinstance(item, str):
                yield item
            else:
                risk_result = item

        if risk_result is None:
            risk_result = PlanRiskAssessmentResult(summary="风险评估未能完成")
        self._update_progress("risk_assessment", SubAgentStatus.COMPLETED, f"发现 {len(risk_result.risks)} 个风险")

        # 发送每个风险事件
        for risk in risk_result.risks:
            yield format_sse_event(SSEEventType.RISK_DETECTED, risk.model_dump())

        # ==================== Phase 4: 合规检查 ====================
        self._update_progress("compliance", SubAgentStatus.RUNNING, "合规检查中...")
        yield format_sse_event(SSEEventType.THINKING, "【合规检查 Agent】正在检查规范符合性...")

        compliance_result = None
        async for item in self._run_agent_with_thinking_output(
            "合规检查",
            lambda: factory.run_compliance_check(plan_content, key_elements_result)
        ):
            if isinstance(item, str):
                yield item
            else:
                compliance_result = item

        if compliance_result is None:
            compliance_result = PlanComplianceCheckResult(summary="合规检查未能完成")
        self._update_progress("compliance", SubAgentStatus.COMPLETED, f"合规检查完成: {compliance_result.summary}")

        # ==================== Phase 5: 汇总结果 ====================
        elapsed_time = time.time() - start_time
        token_usage = factory.get_token_usage()

        # 计算推荐
        recommendation = self._calculate_recommendation(risk_result)

        # 发送完成事件
        yield format_sse_event(
            SSEEventType.COMPLETED,
            {
                "total_issues": len(risk_result.risks),
                "high_count": risk_result.high_count,
                "medium_count": risk_result.medium_count,
                "low_count": risk_result.low_count,
                "recommendation": recommendation,
                "elapsed_time": round(elapsed_time, 2),
                "token_usage": token_usage,
                "summary": risk_result.summary,
            }
        )

        logger.info(
            f"施工方案审查完成: risks={len(risk_result.risks)}, "
            f"high={risk_result.high_count}, medium={risk_result.medium_count}, "
            f"low={risk_result.low_count}, elapsed={elapsed_time:.2f}s"
        )

    async def _run_agent_with_thinking_output(
        self,
        agent_name: str,
        agent_fn: Callable[[], Awaitable[Any]],
    ) -> AsyncGenerator[str | Any, None]:
        """
        执行 Agent 任务并实时发送思考内容

        参考合同审查模块的轮询队列模式实现

        Args:
            agent_name: Agent 名称
            agent_fn: Agent 执行函数

        Yields:
            str: 思考内容事件
            Any: 最终结果（最后一个 yield）
        """
        # 清空思考队列
        self._thinking_queue.clear()

        # 创建并行任务
        task = asyncio.ensure_future(agent_fn())

        # 等待任务完成，同时消费思考队列
        while not task.done():
            # 发送队列中的思考内容
            while self._thinking_queue:
                name, chunk = self._thinking_queue.popleft()
                if name == agent_name and chunk:
                    yield format_sse_event(SSEEventType.THINKING_CHUNK, {
                        "agent": agent_name,
                        "content": chunk,
                    })
            await asyncio.sleep(0.01)  # 短暂等待

        # 发送剩余的思考内容
        while self._thinking_queue:
            name, chunk = self._thinking_queue.popleft()
            if name == agent_name and chunk:
                yield format_sse_event(SSEEventType.THINKING_CHUNK, {
                    "agent": agent_name,
                    "content": chunk,
                })

        # 返回任务结果（作为最后一个 yield）
        yield task.result()

    def _calculate_recommendation(self, risk_result: PlanRiskAssessmentResult) -> str:
        """计算审查建议"""
        if risk_result.high_count > 0:
            return "reject"
        elif risk_result.medium_count > 3:
            return "conditional_pass"
        else:
            return "pass"

    def get_progress(self) -> dict[str, dict]:
        """获取所有 Agent 的进度"""
        return {
            name: {
                "status": progress.status.value,
                "message": progress.message,
                "start_time": progress.start_time,
                "end_time": progress.end_time,
            }
            for name, progress in self.progress.items()
        }
