"""
多 Agent 协调服务

协调多个子 Agent 并行/串行执行合同审查任务
支持流式思考输出
"""

import asyncio
import json
import time
from collections import deque
from datetime import datetime
from typing import AsyncGenerator, Any, Callable, Awaitable

from langchain_core.language_models import BaseChatModel

from src.api.models.dto.multi_agent_schemas import (
    FinalReviewReport,
    InitialCheckResult,
    KeyElementsResult,
    RiskAssessmentResult,
    ComplianceCheckResult,
    RiskLevel,
    SubAgentProgress,
    SubAgentStatus,
    RiskItem,
    CheckStatus,
)
from src.api.models.dto.schemas import AgentReviewIssue, AgentReviewResult
from src.api.services.contract.sub_agent_factory import SubAgentFactory
from src.api.services.sse_events import format_sse_event, SSEEventType
from src.core.config.logger import logger


class MultiAgentCoordinator:
    """多 Agent 协调器"""

    def __init__(
        self,
        llm: BaseChatModel,
        stream: bool = True,
        enable_thinking: bool = False,
        provider: str = None,
    ):
        """
        初始化协调器

        Args:
            llm: 基础 LLM 实例
            stream: 是否流式输出
            enable_thinking: 是否启用思考模式
            provider: LLM 提供商（用于特殊处理，如 qwen 不支持 tool_choice）
        """
        self.llm = llm
        self.stream = stream
        self.enable_thinking = enable_thinking
        self.provider = provider
        self.progress: dict[str, SubAgentProgress] = {}
        self._thinking_buffer: list[str] = []
        self._last_sent_length = 0
        self._thinking_queue: deque = deque()  # 思考内容队列
        self._factory: SubAgentFactory | None = None

    def _create_thinking_callback(self) -> Callable[[str, str], Awaitable[None]]:
        """
        创建思考内容回调函数

        Returns:
            异步回调函数
        """
        async def callback(agent_name: str, chunk: str):
            self._thinking_queue.append((agent_name, chunk))

        return callback

    def _get_factory(self) -> SubAgentFactory:
        """获取或创建 SubAgentFactory"""
        if self._factory is None:
            self._factory = SubAgentFactory(
                llm=self.llm,
                stream=self.stream,
                enable_thinking=self.enable_thinking,
                thinking_callback=self._create_thinking_callback() if self.enable_thinking else None,
                provider=self.provider,
            )
        return self._factory

    @property
    def factory(self) -> SubAgentFactory:
        """兼容旧代码的属性访问"""
        return self._get_factory()

    def _update_progress(
        self,
        agent_name: str,
        status: SubAgentStatus,
        message: str = "",
        error: str | None = None,
    ) -> SubAgentProgress:
        """
        更新 Agent 进度

        Args:
            agent_name: Agent 名称
            status: 状态
            message: 消息
            error: 错误信息

        Returns:
            进度对象
        """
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
        logger.info(f"Agent 进度更新: {agent_name} -> {status.value}, {message}")
        return progress

    async def execute_parallel_review(
        self,
        contract_content: str,
        contract_type: str = "通用合同",
        review_depth: str = "standard",
    ) -> AsyncGenerator[str, None]:
        """
        执行多 Agent 审查

        执行流程:
        1. 初审 (串行)
        2. 要素提取 + 风险评估 + 合规检查 (并行或串行，取决于 enable_thinking)
        3. 汇总结果

        Args:
            contract_content: 合同内容
            contract_type: 合同类型
            review_depth: 审查深度

        Yields:
            SSE 事件字符串
        """
        start_time = time.time()

        # 发送开始事件
        yield format_sse_event(
            SSEEventType.THINKING,
            f"开始多 Agent 协同审查（{contract_type}）{'[深度思考模式]' if self.enable_thinking else ''}..."
        )

        try:
            if self.enable_thinking:
                # 深度思考模式：串行执行，支持流式思考输出
                async for event in self._execute_with_thinking_stream(
                    contract_content, contract_type, review_depth, start_time
                ):
                    yield event
            else:
                # 快速模式：并行执行
                async for event in self._execute_parallel(
                    contract_content, contract_type, review_depth, start_time
                ):
                    yield event

        except Exception as e:
            logger.error(f"多 Agent 协调执行失败: {e}", exc_info=True)
            yield format_sse_event(SSEEventType.ERROR, {"error": str(e)})

    async def _execute_with_thinking_stream(
        self,
        contract_content: str,
        contract_type: str,
        review_depth: str,
        start_time: float,
    ) -> AsyncGenerator[str, None]:
        """
        深度思考模式：串行执行，支持流式思考输出

        Args:
            contract_content: 合同内容
            contract_type: 合同类型
            review_depth: 审查深度
            start_time: 开始时间

        Yields:
            SSE 事件字符串
        """
        factory = self._get_factory()

        # ==================== Phase 1: 初审 ====================
        self._update_progress("initial_check", SubAgentStatus.RUNNING, "正在执行初审...")
        yield format_sse_event(
            SSEEventType.THINKING,
            "【初审 Agent】检查合同基本完整性和格式规范..."
        )

        # 执行初审并流式输出思考内容
        initial_result = None
        async for item in self._run_agent_with_thinking_output(
            "初审",
            lambda: factory.run_initial_check(contract_content)
        ):
            if isinstance(item, str):
                yield item  # 思考片段事件
            else:
                initial_result = item  # 最终结果

        if initial_result is None:
            initial_result = InitialCheckResult(status=CheckStatus.WARNING, summary="初审未能完成")

        self._update_progress("initial_check", SubAgentStatus.COMPLETED, f"初审完成: {initial_result.summary}")
        yield format_sse_event(
            SSEEventType.THINKING,
            f"【初审完成】状态: {initial_result.status.value}, 页数: {initial_result.page_count}"
        )

        # ==================== Phase 2: 串行执行（支持思考流） ====================
        # 要素提取
        self._update_progress("key_elements", SubAgentStatus.RUNNING, "提取关键要素...")
        yield format_sse_event(SSEEventType.THINKING, "【要素提取 Agent】正在提取关键信息...")

        key_elements_result = None
        async for item in self._run_agent_with_thinking_output(
            "要素提取",
            lambda: factory.run_key_elements(contract_content)
        ):
            if isinstance(item, str):
                yield item
            else:
                key_elements_result = item

        if key_elements_result is None:
            key_elements_result = KeyElementsResult()
        self._update_progress("key_elements", SubAgentStatus.COMPLETED, "要素提取完成")

        # 风险评估
        self._update_progress("risk_assessment", SubAgentStatus.RUNNING, "风险评估中...")
        yield format_sse_event(SSEEventType.THINKING, "【风险评估 Agent】正在识别潜在风险...")

        risk_result = None
        async for item in self._run_agent_with_thinking_output(
            "风险评估",
            lambda: factory.run_risk_assessment(contract_content, key_elements_result)
        ):
            if isinstance(item, str):
                yield item
            else:
                risk_result = item

        if risk_result is None:
            risk_result = RiskAssessmentResult(summary="风险评估未能完成")
        self._update_progress("risk_assessment", SubAgentStatus.COMPLETED, f"发现 {len(risk_result.risks)} 个风险")

        # 合规检查
        self._update_progress("compliance", SubAgentStatus.RUNNING, "合规检查中...")
        yield format_sse_event(SSEEventType.THINKING, "【合规检查 Agent】正在检查法规合规性...")

        compliance_result = None
        async for item in self._run_agent_with_thinking_output(
            "合规检查",
            lambda: factory.run_compliance_check(contract_content, key_elements_result)
        ):
            if isinstance(item, str):
                yield item
            else:
                compliance_result = item

        if compliance_result is None:
            compliance_result = ComplianceCheckResult(summary="合规检查未能完成")
        self._update_progress("compliance", SubAgentStatus.COMPLETED,
            f"合规项: {compliance_result.compliant_count}/{compliance_result.non_compliant_count}")

        # ==================== Phase 3: 汇总结果 ====================
        yield format_sse_event(SSEEventType.THINKING, "【汇总】整合各子 Agent 审查结果...")

        # 生成最终报告
        final_report = self._generate_final_report(
            initial_result=initial_result,
            key_elements_result=key_elements_result,
            risk_result=risk_result,
            compliance_result=compliance_result,
        )

        # 转换为兼容格式并发送结果
        async for event in self._send_review_results(risk_result, final_report, start_time):
            yield event

    async def _execute_parallel(
        self,
        contract_content: str,
        contract_type: str,
        review_depth: str,
        start_time: float,
    ) -> AsyncGenerator[str, None]:
        """
        快速模式：并行执行（不支持流式思考输出）

        Args:
            contract_content: 合同内容
            contract_type: 合同类型
            review_depth: 审查深度
            start_time: 开始时间

        Yields:
            SSE 事件字符串
        """
        factory = self._get_factory()

        # ==================== Phase 1: 初审 ====================
        self._update_progress("initial_check", SubAgentStatus.RUNNING, "正在执行初审...")
        yield format_sse_event(
            SSEEventType.THINKING,
            "【初审 Agent】检查合同基本完整性和格式规范..."
        )

        initial_result = await factory.run_initial_check(contract_content)
        self._update_progress("initial_check", SubAgentStatus.COMPLETED, f"初审完成: {initial_result.summary}")

        yield format_sse_event(
            SSEEventType.THINKING,
            f"【初审完成】状态: {initial_result.status.value}, 页数: {initial_result.page_count}"
        )

        # ==================== Phase 2: 并行执行 ====================
        self._update_progress("key_elements", SubAgentStatus.RUNNING, "提取关键要素...")
        self._update_progress("risk_assessment", SubAgentStatus.RUNNING, "风险评估中...")
        self._update_progress("compliance", SubAgentStatus.RUNNING, "合规检查中...")

        yield format_sse_event(
            SSEEventType.THINKING,
            "【并行执行】要素提取 + 风险评估 + 合规检查..."
        )

        # 创建并行任务
        tasks = {
            "key_elements": asyncio.create_task(factory.run_key_elements(contract_content)),
            "risk_assessment": asyncio.create_task(factory.run_risk_assessment(contract_content)),
            "compliance": asyncio.create_task(factory.run_compliance_check(contract_content)),
        }

        # 初始化结果
        key_elements_result = KeyElementsResult()
        risk_result = RiskAssessmentResult()
        compliance_result = ComplianceCheckResult()

        # 使用 wait 逐个获取完成的任务，实时输出进度
        pending = set(tasks.values())
        while pending:
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for completed_task in done:
                # 找到对应的任务名称
                task_name = None
                for name, task in tasks.items():
                    if task == completed_task:
                        task_name = name
                        break

                try:
                    result = completed_task.result()
                    if task_name == "key_elements":
                        key_elements_result = result if result else KeyElementsResult()
                        self._update_progress("key_elements", SubAgentStatus.COMPLETED, "要素提取完成")
                        yield format_sse_event(SSEEventType.THINKING, "【要素提取完成】")
                    elif task_name == "risk_assessment":
                        risk_result = result if result and not isinstance(result, Exception) else RiskAssessmentResult()
                        self._update_progress("risk_assessment", SubAgentStatus.COMPLETED,
                            f"发现 {len(risk_result.risks)} 个风险")
                        yield format_sse_event(SSEEventType.THINKING, f"【风险评估完成】发现 {len(risk_result.risks)} 个风险")
                    elif task_name == "compliance":
                        compliance_result = result if result and not isinstance(result, Exception) else ComplianceCheckResult()
                        self._update_progress("compliance", SubAgentStatus.COMPLETED,
                            f"合规项: {compliance_result.compliant_count}/{compliance_result.non_compliant_count}")
                        yield format_sse_event(SSEEventType.THINKING, "【合规检查完成】")
                except Exception as e:
                    logger.error(f"并行任务执行失败: {task_name}, error={e}")
                    if task_name == "key_elements":
                        self._update_progress("key_elements", SubAgentStatus.FAILED, "", str(e))
                    elif task_name == "risk_assessment":
                        self._update_progress("risk_assessment", SubAgentStatus.FAILED, "", str(e))
                    elif task_name == "compliance":
                        self._update_progress("compliance", SubAgentStatus.FAILED, "", str(e))
                    yield format_sse_event(SSEEventType.THINKING, f"【{task_name}执行出错】{str(e)}")

        # ==================== Phase 3: 汇总结果 ====================
        yield format_sse_event(SSEEventType.THINKING, "【汇总】整合各子 Agent 审查结果...")

        # 生成最终报告
        final_report = self._generate_final_report(
            initial_result=initial_result,
            key_elements_result=key_elements_result,
            risk_result=risk_result,
            compliance_result=compliance_result,
        )

        # 转换为兼容格式并发送结果
        async for event in self._send_review_results(risk_result, final_report, start_time):
            yield event

    async def _run_agent_with_thinking_output(
        self,
        agent_name: str,
        task_func: Callable[[], Any],
    ) -> AsyncGenerator[Any, None]:
        """
        执行 Agent 任务并实时发送思考内容

        Args:
            agent_name: Agent 名称
            task_func: 任务函数

        Yields:
            思考片段事件或最终结果（最后一个 yield）
        """
        # 清空思考队列
        self._thinking_queue.clear()

        # 创建并行任务：执行 Agent + 消费思考队列
        task = asyncio.create_task(task_func())

        # 等待任务完成，同时消费思考队列
        while not task.done():
            # 发送队列中的思考内容
            while self._thinking_queue:
                agent, chunk = self._thinking_queue.popleft()
                yield format_sse_event(SSEEventType.THINKING_CHUNK, {
                    "agent": agent,
                    "content": chunk,
                })
            await asyncio.sleep(0.01)  # 短暂等待

        # 发送剩余的思考内容
        while self._thinking_queue:
            agent, chunk = self._thinking_queue.popleft()
            yield format_sse_event(SSEEventType.THINKING_CHUNK, {
                "agent": agent,
                "content": chunk,
            })

        # 返回任务结果（作为最后一个 yield）
        yield task.result()

    async def _send_review_results(
        self,
        risk_result: RiskAssessmentResult,
        final_report: FinalReviewReport,
        start_time: float,
    ) -> AsyncGenerator[str, None]:
        """
        发送审查结果

        Args:
            risk_result: 风险评估结果
            final_report: 最终报告
            start_time: 开始时间

        Yields:
            SSE 事件字符串
        """
        factory = self._get_factory()

        # 转换为兼容格式
        agent_review_result = self._convert_to_agent_review_result(
            risk_result=risk_result,
            final_report=final_report,
        )

        # 计算耗时
        duration_seconds = time.time() - start_time

        # 逐个发送发现的问题
        for issue in agent_review_result.issues:
            issue_data = issue.model_dump()
            yield format_sse_event(SSEEventType.RISK_DETECTED, issue_data)

        # 发送完成事件
        completion_data = {
            "total_issues": len(agent_review_result.issues),
            "high_count": sum(1 for i in agent_review_result.issues if i.level == "high"),
            "medium_count": sum(1 for i in agent_review_result.issues if i.level == "medium"),
            "low_count": sum(1 for i in agent_review_result.issues if i.level == "low"),
            "summary": agent_review_result.summary,
            "usage": {
                "input_tokens": factory.get_token_usage()["input_tokens"],
                "output_tokens": factory.get_token_usage()["output_tokens"],
                "total_tokens": factory.get_token_usage()["total_tokens"],
                "duration_seconds": round(duration_seconds, 2),
            }
        }
        yield format_sse_event(SSEEventType.COMPLETED, completion_data)

    def _generate_final_report(
        self,
        initial_result: InitialCheckResult,
        key_elements_result: KeyElementsResult,
        risk_result: RiskAssessmentResult,
        compliance_result: ComplianceCheckResult,
    ) -> FinalReviewReport:
        """
        生成最终审查报告

        Args:
            initial_result: 初审结果
            key_elements_result: 关键要素结果
            risk_result: 风险评估结果
            compliance_result: 合规检查结果

        Returns:
            最终审查报告
        """
        # 计算风险统计
        high_count = risk_result.high_count or sum(1 for r in risk_result.risks if r.level == "high")
        medium_count = risk_result.medium_count or sum(1 for r in risk_result.risks if r.level == "medium")
        low_count = risk_result.low_count or sum(1 for r in risk_result.risks if r.level == "low")

        # 确定整体风险等级
        if high_count > 0:
            overall_level = RiskLevel.HIGH
        elif medium_count > 0:
            overall_level = RiskLevel.MEDIUM
        else:
            overall_level = RiskLevel.LOW

        # 确定建议
        if overall_level == RiskLevel.HIGH:
            recommendation = "reject"
        elif overall_level == RiskLevel.MEDIUM:
            recommendation = "conditional_pass"
        else:
            recommendation = "pass"

        # 生成总结
        summary = self._generate_summary(
            initial_result=initial_result,
            risk_result=risk_result,
            compliance_result=compliance_result,
            high_count=high_count,
            medium_count=medium_count,
            low_count=low_count,
        )

        return FinalReviewReport(
            contract_id="",
            review_time=datetime.now().isoformat(),
            initial_check=initial_result,
            key_elements=key_elements_result,
            risk_assessment=risk_result,
            compliance_check=compliance_result,
            total_issues=len(risk_result.risks),
            high_risk_count=high_count,
            medium_risk_count=medium_count,
            low_risk_count=low_count,
            recommendation=recommendation,
            summary=summary,
        )

    def _generate_summary(
        self,
        initial_result: InitialCheckResult,
        risk_result: RiskAssessmentResult,
        compliance_result: ComplianceCheckResult,
        high_count: int,
        medium_count: int,
        low_count: int,
    ) -> str:
        """
        生成审查总结

        Args:
            initial_result: 初审结果
            risk_result: 风险评估结果
            compliance_result: 合规检查结果
            high_count: 高风险数
            medium_count: 中风险数
            low_count: 低风险数

        Returns:
            审查总结文本
        """
        parts = []

        # 初审总结
        if initial_result.format_issues:
            parts.append(f"格式问题 {len(initial_result.format_issues)} 处")

        # 风险总结
        risk_parts = []
        if high_count > 0:
            risk_parts.append(f"高风险 {high_count} 项")
        if medium_count > 0:
            risk_parts.append(f"中风险 {medium_count} 项")
        if low_count > 0:
            risk_parts.append(f"低风险 {low_count} 项")

        if risk_parts:
            parts.append("、".join(risk_parts))

        # 合规总结
        if compliance_result.non_compliant_count > 0:
            parts.append(f"合规问题 {compliance_result.non_compliant_count} 项")

        if not parts:
            return "合同审查通过，未发现明显问题"

        return f"本次审查发现：{'；'.join(parts)}。建议根据风险等级进行相应修改。"

    def _convert_to_agent_review_result(
        self,
        risk_result: RiskAssessmentResult,
        final_report: FinalReviewReport,
    ) -> AgentReviewResult:
        """
        将风险评估结果转换为兼容的 AgentReviewResult 格式

        Args:
            risk_result: 风险评估结果
            final_report: 最终报告

        Returns:
            AgentReviewResult 实例
        """
        issues = []

        for risk in risk_result.risks:
            issue = AgentReviewIssue(
                issue_id=risk.risk_id,
                title=risk.title,
                dimension=risk.dimension,
                level=risk.level,
                original_text=risk.original_text,
                description=risk.description,
                suggestion=risk.suggestion,
                legal_basis=risk.legal_basis or "",
                page_number=risk.page_number,
                paragraph_index=risk.paragraph_index,
            )
            issues.append(issue)

        return AgentReviewResult(
            issues=issues,
            summary=final_report.summary,
        )

    async def execute_sequential_review(
        self,
        contract_content: str,
        contract_type: str = "通用合同",
        review_depth: str = "standard",
    ) -> AsyncGenerator[str, None]:
        """
        串行执行多 Agent 审查（降级方案）

        当并行执行不稳定时使用此方法

        Args:
            contract_content: 合同内容
            contract_type: 合同类型
            review_depth: 审查深度

        Yields:
            SSE 事件字符串
        """
        start_time = time.time()

        yield format_sse_event(
            SSEEventType.THINKING,
            f"开始串行多 Agent 审查（{contract_type}）..."
        )

        try:
            # 1. 初审
            yield format_sse_event(SSEEventType.THINKING, "【初审】检查合同完整性...")
            initial_result = await self.factory.run_initial_check(contract_content)

            # 2. 要素提取
            yield format_sse_event(SSEEventType.THINKING, "【要素提取】提取关键信息...")
            key_elements = await self.factory.run_key_elements(contract_content)

            # 3. 风险评估
            yield format_sse_event(SSEEventType.THINKING, "【风险评估】识别潜在风险...")
            risk_result = await self.factory.run_risk_assessment(
                contract_content,
                key_elements=key_elements,
            )

            # 4. 合规检查
            yield format_sse_event(SSEEventType.THINKING, "【合规检查】检查法规合规性...")
            compliance_result = await self.factory.run_compliance_check(
                contract_content,
                key_elements=key_elements,
            )

            # 5. 汇总
            yield format_sse_event(SSEEventType.THINKING, "【汇总】生成审查报告...")

            final_report = self._generate_final_report(
                initial_result=initial_result,
                key_elements_result=key_elements,
                risk_result=risk_result,
                compliance_result=compliance_result,
            )

            agent_review_result = self._convert_to_agent_review_result(
                risk_result=risk_result,
                final_report=final_report,
            )

            duration_seconds = time.time() - start_time

            # 发送问题
            for issue in agent_review_result.issues:
                yield format_sse_event(SSEEventType.RISK_DETECTED, issue.model_dump())

            # 发送完成
            completion_data = {
                "total_issues": len(agent_review_result.issues),
                "high_count": sum(1 for i in agent_review_result.issues if i.level == "high"),
                "medium_count": sum(1 for i in agent_review_result.issues if i.level == "medium"),
                "low_count": sum(1 for i in agent_review_result.issues if i.level == "low"),
                "summary": agent_review_result.summary,
                "usage": {
                    "input_tokens": self.factory.get_token_usage()["input_tokens"],
                    "output_tokens": self.factory.get_token_usage()["output_tokens"],
                    "total_tokens": self.factory.get_token_usage()["total_tokens"],
                    "duration_seconds": round(duration_seconds, 2),
                }
            }
            yield format_sse_event(SSEEventType.COMPLETED, completion_data)

        except Exception as e:
            logger.error(f"串行审查失败: {e}", exc_info=True)
            yield format_sse_event(SSEEventType.ERROR, {"error": str(e)})
