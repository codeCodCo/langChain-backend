"""
合同审查 Agent 服务（多 Agent 协同架构）

使用 MultiAgentCoordinator 实现多子 Agent 并行审查
支持 astream_events 流式输出
"""

import json
import time

from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession

from src.api.models.db import Documents, ReviewTask
from src.api.models import QueryRequest
from src.api.services.sse_events import format_sse_event, SSEEventType
from src.api.services.llmconfig.llm_config_service import create_llm_from_request
from src.core.config.logger import logger
from src.api.services.contract.multi_agent_coordinator import MultiAgentCoordinator


class ContractAgentService:
    """合同审查 Agent 服务（多 Agent 协同架构）"""

    def __init__(self, request: QueryRequest):
        self._request = request
        self._coordinator = None
        self._llm = None
        self._provider = None

    async def _get_coordinator(self, db_session: AsyncSession | None):
        """获取或创建多 Agent 协调器"""
        if self._coordinator is None:
            # 使用统一的 LLM 创建入口，确保与 llm_factory.py 一致
            self._llm, self._provider = await create_llm_from_request(
                llm_config_id=self._request.llm_config_id,
                enable_thinking=self._request.enable_thinking,
                stream=self._request.stream,
                db_session=db_session,
            )

            self._coordinator = MultiAgentCoordinator(
                llm=self._llm,
                stream=self._request.stream,
                enable_thinking=self._request.enable_thinking,
                provider=self._provider,
            )

        return self._coordinator

    async def stream_review(
        self,
        task: ReviewTask,
        document: Documents,
        review_depth: str = "standard",
        contract_type: str = "通用合同",
        db_session: AsyncSession | None = None,
    ) -> AsyncGenerator[str, None]:
        """
        流式执行合同审查（多 Agent 协同模式）

        使用 MultiAgentCoordinator 实现多子 Agent 并行审查

        Args:
            task: 审查任务
            document: 文档对象
            review_depth: 审查深度
            contract_type: 合同类型
            db_session: 数据库会话（用于加载 LLM 配置）

        Yields:
            SSE 事件字符串
        """
        start_time = time.time()

        review_depth = task.task_info.get("review_depth", "standard")

        # 发送会话 ID
        yield json.dumps(
            {'event': 'sessionId', 'data': self._request.session_id},
            ensure_ascii=False
        )

        contract_content = document.raw_markdown
        total_pages = document.total_pages if document.total_pages > 0 else 0

        yield format_sse_event(
            SSEEventType.THINKING,
            f"开始多 Agent 协同审查（{contract_type}），共 {total_pages} 页..."
        )

        logger.info(f"开始合同审查: session={self._request.session_id}, pages={total_pages}, depth={review_depth}")

        try:
            coordinator = await self._get_coordinator(db_session)

            async for event in coordinator.execute_parallel_review(
                contract_content=contract_content,
                contract_type=contract_type,
                review_depth=review_depth,
            ):
                yield event

            duration_seconds = time.time() - start_time
            logger.info(f"多 Agent 审查完成: duration={duration_seconds:.2f}s")

        except Exception as e:
            logger.error(f"多 Agent 审查失败: {e}", exc_info=True)
            yield format_sse_event(SSEEventType.ERROR, {"error": str(e)})
