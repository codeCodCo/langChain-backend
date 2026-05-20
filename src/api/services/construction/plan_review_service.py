"""
施工方案审查服务

基于 AI Agent 的施工方案智能审查核心逻辑
支持基坑工程、模板工程及支撑体系工程等分类

复用现有的 documents、review_result、review_task 表
"""

import asyncio
import json
import re
import uuid

import jieba
from typing import AsyncGenerator, Any

from sqlalchemy.ext.asyncio.session import AsyncSession
from sqlmodel import select

from src.api.models import QueryRequest
from src.api.models import BusinessError
from src.api.models.dto.schemas import PlanReviewStartRequest
from src.core.db.database import get_background_session
from src.api.models.db.documents import Documents
from src.api.models.db.review_result import ReviewResult
from src.api.models.db.review_task import ReviewTask
from src.api.models.db.text_block import TextBlocks
from src.api.models.enums.enums import (
    PlanReviewDimension,
    PlanCategory,
    PlanType,
    ProjectType,
    ReviewStatus,
    DocumentBizType, ReviewDimension,
)
from src.api.services.sse_events import (
    format_sse_event,
    SSEEventType,
    SSEEventData,
)
from src.api.services.construction.plan_review_coordinator import PlanReviewCoordinator
from src.api.services.llmconfig.llm_config_service import create_llm_from_request
from src.core.config.logger import logger


def clean_special_chars(s):
    """正则匹配并移除所有非中文字符、非数字的符号并分词"""
    clean = re.sub(r'[^\u4e00-\u9fa50-9]', '', s)
    return jieba.lcut(clean)


def calc_common_words_score(text_lower, content_lower):
    """计算公共词汇匹配分数"""
    text_words = set(text_lower)
    content_words = set(content_lower)
    common_words = text_words & content_words
    score = 0.0

    min_common_ratio = 0.5
    threshold_content = content_words if len(content_words) <= len(text_words) else text_words
    min_common_count = max(1, int(len(threshold_content) * min_common_ratio))
    if len(common_words) >= min_common_count:
        score = len(common_words) / len(threshold_content) if threshold_content else 0.0
        logger.info(f"文本匹配: common_words={common_words}, score={score}")
    return score


class PlanReviewService:
    """施工方案审查服务"""

    # 默认审查维度
    DEFAULT_DIMENSIONS = [
        PlanReviewDimension.TECHNICAL.value,
        PlanReviewDimension.SAFETY.value,
        PlanReviewDimension.COMPLIANCE.value,
        PlanReviewDimension.RESOURCE.value,
        PlanReviewDimension.SCHEDULE.value,
    ]

    # 类级别的任务管理（所有实例共享）
    _active_tasks: dict[int, asyncio.Task] = {}
    _listeners: dict[int, list[asyncio.Queue]] = {}

    def __init__(self, session: AsyncSession):
        self._db = session
        self._request: QueryRequest | None = None
        # 文本块位置索引: {(page_number, paragraph_index): {bbox, content}}
        self._text_block_index: dict[tuple[int, int], dict] = {}
        # OCR 图像尺寸索引: {page_number: {width, height}}
        self._page_ocr_sizes: dict[int, dict] = {}

    async def _build_text_block_index(self, document_id: int) -> dict[tuple[int, int], dict]:
        """
        构建文本块位置索引

        Args:
            document_id: 文档ID

        Returns:
            dict: 以 (page_number, paragraph_index) 为键的字典
        """
        statement = (
            select(TextBlocks)
            .where(
                TextBlocks.document_id == document_id,
                TextBlocks.block_type != "number",
                TextBlocks.block_type != "header"
            )
            .order_by(TextBlocks.page_number, TextBlocks.paragraph_index)
        )
        text_blocks = (await self._db.execute(statement)).scalars().all()

        index: dict[tuple[int, int], dict] = {}
        for block in text_blocks:
            key = (block.page_number, block.paragraph_index)
            index[key] = {
                "bbox": block.bbox,
                "content": block.content,
                "block_type": block.block_type,
            }

        logger.info(f"构建文本块索引: document_id={document_id}, blocks={len(index)}")
        return index

    def _get_page_ocr_size(self, page_number: int) -> dict | None:
        """获取页面的 OCR 图像尺寸"""
        return self._page_ocr_sizes.get(page_number)

    def _get_anchor_with_bbox(
        self,
        page_number: int | None,
        paragraph_index: int | None,
        original_text: str = "",
    ) -> dict:
        """
        获取包含 bbox 的锚点信息

        优先使用 original_text 进行文本匹配，而不是依赖 paragraph_index

        Args:
            page_number: 页码
            paragraph_index: 段落索引（可能不准确）
            original_text: 原文内容

        Returns:
            dict: 包含 page_number, bbox, text_snippet, ocr_size 的锚点字典
        """
        anchor = {
            "page_number": page_number or 0,
            "paragraph_index": paragraph_index or 0,
            "bbox": None,
            "text_snippet": original_text[:100] if original_text else "",
            "ocr_size": None,
        }

        if page_number is None:
            return anchor

        # 获取 OCR 图像尺寸
        ocr_size = self._get_page_ocr_size(page_number)
        if ocr_size:
            anchor["ocr_size"] = ocr_size

        # 使用 paragraph_index 查找
        is_miss = True
        if paragraph_index is not None:
            key = (page_number, paragraph_index)
            block_data = self._text_block_index.get(key)
            if block_data:
                anchor["bbox"] = block_data.get("bbox")
                block_content = block_data.get("content") or ""
                block_words = set(clean_special_chars(block_content))
                agent_words = set(clean_special_chars(original_text)) if original_text else set()

                # 计算交集
                logger.info(f"paragraph_index查找计算交集: agent_words={agent_words}, block_words={block_words}")
                score = calc_common_words_score(agent_words, block_words)
                # 判断是否匹配
                if (agent_words.issubset(block_words) or
                    block_words.issubset(agent_words) or
                    score >= 0.7):
                    is_miss = False
                    anchor["bbox"] = block_data.get("bbox")

                if not anchor["text_snippet"]:
                    anchor["text_snippet"] = block_content[:100]

        if is_miss:
            # 降级方案：使用 original_text 进行模糊匹配
            if original_text:
                logger.info(f"降级方案查找计算交集")
                matched_block, matched_paragraph_index = self._find_block_by_text(page_number, original_text)
                if matched_block:
                    anchor["bbox"] = matched_block.get("bbox")
                    anchor["paragraph_index"] = matched_paragraph_index
                    if not anchor["text_snippet"]:
                        anchor["text_snippet"] = matched_block.get("content", "")[:100]
                    return anchor

        return anchor

    def _find_block_by_text(self, page_number: int, text: str) -> tuple[dict, int] | None:
        """
        通过文本内容查找对应的文本块

        Args:
            page_number: 页码
            text: 要匹配的文本

        Returns:
            tuple: (匹配的文本块数据, 段落索引)
        """
        if not text:
            return None

        text_lower = clean_special_chars(text.lower())
        best_match = None
        paragraph_index = 0
        best_score = 0

        for key, block_data in self._text_block_index.items():
            if key[0] != page_number:
                continue

            content = block_data.get("content", "")
            if not content:
                continue

            content_lower = clean_special_chars(content.lower())

            # 方案1：原文是否包含在文本块中
            text_lower_str = "".join(text_lower) if isinstance(text_lower, list) else text_lower
            content_lower_str = "".join(content_lower) if isinstance(content_lower, list) else content_lower

            if text_lower_str in content_lower_str:
                score = len(text)
                if score > best_score:
                    best_score = score
                    best_match = block_data
                    paragraph_index = key[1]
                continue

            # 方案2：文本块是否包含在原文中
            if content_lower_str in text_lower_str:
                score = len(content)
                if score > best_score:
                    best_score = score
                    best_match = block_data
                    paragraph_index = key[1]
                continue

            # 方案3：计算单词重叠率
            score = calc_common_words_score(text_lower, content_lower)
            if score > best_score:
                best_score = score
                best_match = block_data
                paragraph_index = key[1]

        if best_match:
            logger.info(f"文本匹配成功: page={page_number}, paragraph_index={paragraph_index}, score={best_score:.2f}")

        return best_match, paragraph_index

    async def start_review(
        self,
        request: PlanReviewStartRequest
    ) -> int:
        """
        启动施工方案审查任务

        Args:
            request: 审查入参
        Returns:
            int: 审查任务ID
        """
        project_type = request.project_type
        plan_category = request.plan_category
        plan_type = request.plan_type
        review_depth = request.review_depth

        # 验证项目分类
        valid_project_types = [pt.value for pt in ProjectType]
        if project_type not in valid_project_types:
            raise ValueError(f"不支持的项目分类: {project_type}")

        # 验证方案分类
        valid_plan_category = [pt.value for pt in PlanCategory]
        if plan_category not in valid_plan_category:
            raise ValueError(f"不支持的方案分类: {plan_category}")

        # 验证方案类型
        valid_plan_type = [pt.value for pt in PlanType]
        if plan_type not in valid_plan_type:
            raise ValueError(f"不支持的方案类型: {plan_type}")

        # 验证文档存在
        document = await self._db.get(Documents, request.document_id)
        if not document:
            raise BusinessError("文档不存在")

        # 获取审查维度
        dimensions = request.dimensions or self.DEFAULT_DIMENSIONS

        # 创建审查任务（将施工方案特定信息存储到 task_info）
        task = ReviewTask(
            document_id=document.id,
            status=ReviewStatus.PENDING.value,
            biz_type=DocumentBizType.CONSTRUCTION_PLAN.value,
            dimensions=dimensions,
            llm_config_id=request.llm_config_id,
            task_info={
                "project_type": project_type,
                "plan_category": plan_category,
                "plan_type": plan_type,
                "review_depth": review_depth,
            },
        )
        self._db.add(task)
        await self._db.commit()
        await self._db.refresh(task)

        logger.info(
            f"创建施工方案审查任务: task_id={task.id}, "
            f"document_id={request.document_id}, project_type={project_type}, plan_category={plan_category}"
        )

        return task.id

    async def stream_review(
        self,
        review_id: int,
    ) -> AsyncGenerator[str, None]:
        """
        流式执行施工方案审查，生成 SSE 事件

        Args:
            review_id: 审查任务ID
            enable_thinking: 是否启用深度思考模式

        Yields:
            str: JSON 格式的 SSE 事件字符串
        """
        task = await self._db.get(ReviewTask, review_id)
        if not task:
            yield format_sse_event(SSEEventType.ERROR, SSEEventData.review_failed("任务不存在"))
            return

        document = await self._db.get(Documents, task.document_id)
        if not document:
            yield format_sse_event(SSEEventType.ERROR, SSEEventData.review_failed("文档不存在"))
            return

        await self._init_request(task)

        # 从 task_info 获取施工方案特定信息
        task_info = task.task_info or {}
        plan_category = task_info.get("plan_category", PlanCategory.FOUNDATION_PIT.value)
        review_depth = task_info.get("review_depth", "standard")

        # 1. 发送审查开始事件
        yield format_sse_event(
            SSEEventType.STARTED,
            SSEEventData.review_started(
                review_task_id=review_id,
                document_id=document.id,
                filename=document.filename,
                dimensions=task.dimensions,
            )
        )

        # 1.1 构建文本块位置索引（用于锚点定位）
        self._text_block_index = await self._build_text_block_index(document.id)

        # 1.2 从文档 meta_data 中提取 OCR 图像尺寸
        page_ocr_sizes = document.meta_data.get("page_ocr_sizes", {})
        for page_str, size in page_ocr_sizes.items():
            self._page_ocr_sizes[int(page_str)] = size
        logger.info(f"加载 OCR 图像尺寸: document_id={document.id}, pages={len(self._page_ocr_sizes)}")

        # 2. 检查任务状态
        if task.status == ReviewStatus.COMPLETED.value:
            # 任务已完成，返回存储的结果
            results = await self._get_stored_results(review_id)
            for result in results:
                yield format_sse_event(SSEEventType.RISK_DETECTED, result)
            completion_data = format_sse_event(
                SSEEventType.COMPLETED,
                SSEEventData.review_completed(
                    review_task_id=review_id,
                    total_issues=len(results),
                    high_count=sum(1 for r in results if r.get("level") == "high"),
                    medium_count=sum(1 for r in results if r.get("level") == "medium"),
                    low_count=sum(1 for r in results if r.get("level") == "low"),
                )
            )
            yield format_sse_event(SSEEventType.COMPLETED, completion_data)
            yield format_sse_event(SSEEventType.DONE, "DONE")
            return

        # 3. 检查是否已有后台任务在运行
        if review_id in self._active_tasks:
            async for event in self._listen_to_task(review_id):
                yield event
            return

        # 4. 启动后台任务
        queue: asyncio.Queue = asyncio.Queue()
        if review_id not in self._listeners:
            self._listeners[review_id] = []
        self._listeners[review_id].append(queue)

        # 启动后台审查（使用从 task_info 获取的参数）
        background_task = asyncio.create_task(
            self._run_background_review(
                task_id=review_id,
                document_id=task.document_id,
                plan_category=plan_category,
                review_depth=review_depth,
            )
        )
        self._active_tasks[review_id] = background_task

        # 5. 监听后台任务事件
        try:
            while True:
                event = await queue.get()
                yield event

                try:
                    event_data = json.loads(event)
                    if event_data.get("event") in [SSEEventType.COMPLETED, SSEEventType.ERROR]:
                        break
                except json.JSONDecodeError:
                    pass
        finally:
            if review_id in self._listeners:
                self._listeners[review_id] = [q for q in self._listeners[review_id] if q != queue]

    async def _init_request(self, task: type[ReviewTask]):
        request = QueryRequest(
            messages="",
            stream=True,
            temperature=0.1,
            enable_thinking=task.task_info.get("enable_thinking", False),
            session_id=f"plan-review-{task.id}",
            llm_config_id=task.llm_config_id,
        )
        self._request = request

    async def _run_background_review(
        self,
        task_id: int,
        document_id: int,
        plan_category: str,
        review_depth: str,
    ) -> None:
        """
        后台运行施工方案审查任务并广播事件

        Args:
            task_id: 审查任务ID
            document_id: 文档ID
            plan_category: 方案分类
            review_depth: 审查深度
            enable_thinking: 是否启用深度思考模式
        """
        async with get_background_session() as session:
            try:
                # 更新任务状态为处理中
                task = await session.get(ReviewTask, task_id)
                if task:
                    task.status = ReviewStatus.PROCESSING.value
                    session.add(task)
                    await session.commit()

                logger.info(f"开始后台施工方案审查: task_id={task_id}")

                # 获取文档
                document = await session.get(Documents, document_id)
                if not document:
                    await self._broadcast_event(task_id, format_sse_event(
                        SSEEventType.ERROR,
                        SSEEventData.review_failed("文档不存在")
                    ))
                    return

                # 获取文档内容
                document = await session.get(Documents, document_id)
                plan_content = document.raw_markdown
                if not plan_content:
                    await self._broadcast_event(task_id, format_sse_event(
                        SSEEventType.ERROR,
                        SSEEventData.review_failed("文档不存在")
                    ))
                    return

                # 初始化 LLM 和协调器
                llm, provider = await create_llm_from_request(
                    llm_config_id=self._request.llm_config_id,
                    enable_thinking=self._request.enable_thinking,
                    stream=self._request.stream,
                    db_session=session,
                )
                coordinator = PlanReviewCoordinator(
                    llm=llm,
                    plan_category=plan_category,
                    enable_thinking=self._request.enable_thinking,
                    provider=provider,
                )

                completion_data = None

                # 执行协调器审查流程
                async for event in coordinator.execute_review(plan_content, review_depth):
                    # 解析事件，提取风险数据并增量存储
                    try:
                        event_data = json.loads(event)
                        event_type = event_data.get("event")
                        data = event_data.get("data")

                        if event_type == SSEEventType.RISK_DETECTED:
                            # 增量存储风险
                            if isinstance(data, dict):
                                result = await self._save_single_result(
                                    task_id, document_id, data, session=session
                                )
                                # 增强 issue_data 添加 bbox 和 ocr_size 信息
                                anchor = result.anchor or {}
                                enhanced_data = {
                                    **data,
                                    "issue_id": result.issue_id,
                                    "page_number": anchor.get("page_number", 0),
                                    "paragraph_index": anchor.get("paragraph_index"),
                                    "bbox": anchor.get("bbox"),
                                    "ocr_size": anchor.get("ocr_size"),
                                }
                                # 重新格式化事件
                                event = format_sse_event(SSEEventType.RISK_DETECTED, enhanced_data)

                        elif event_type == SSEEventType.COMPLETED:
                            completion_data = data

                    except json.JSONDecodeError:
                        pass

                    # 广播事件
                    await self._broadcast_event(task_id, event)

                # 更新任务统计和状态
                if completion_data:
                    await self._update_task_completion(task_id, completion_data, session=session)

                logger.info(f"后台施工方案审查完成: task_id={task_id}")

            except Exception as e:
                logger.error(f"后台施工方案审查失败: task_id={task_id}, error={str(e)}", exc_info=True)

                task = await session.get(ReviewTask, task_id)
                if task:
                    task.status = ReviewStatus.FAILED.value
                    task.error_message = str(e)
                    await session.commit()

                await self._broadcast_event(task_id, format_sse_event(
                    SSEEventType.ERROR,
                    SSEEventData.review_failed(str(e))
                ))

            finally:
                if task_id in self._active_tasks:
                    del self._active_tasks[task_id]

    async def _get_document_content(self, document: Documents, session: AsyncSession) -> str | None:
        """获取文档内容（从文本块构建）"""
        result = await session.execute(
            select(TextBlocks)
            .where(TextBlocks.document_id == document.id)
            .order_by(TextBlocks.page_number, TextBlocks.block_index)
        )
        text_blocks = result.scalars().all()

        if not text_blocks:
            return None

        content_parts = []
        current_page = 0

        for block in text_blocks:
            if block.page_number != current_page:
                current_page = block.page_number
                content_parts.append(f"\n--- 第 {current_page} 页 ---\n")
            content_parts.append(block.content or "")

        return "\n".join(content_parts)

    async def _save_single_result(
        self,
        task_id: int,
        document_id: int,
        issue_data: dict,
        session: AsyncSession,
    ) -> ReviewResult:
        """保存单个审查结果"""
        logger.info(f"LLM审查结果: {issue_data}")

        # 获取包含 bbox 的锚点信息
        anchor_data = self._get_anchor_with_bbox(
            page_number=issue_data.get("page_number") or issue_data.get("anchor", {}).get("page_number"),
            paragraph_index=issue_data.get("paragraph_index") or issue_data.get("anchor", {}).get("paragraph_index"),
            original_text=issue_data.get("original_text", ""),
        )

        result = ReviewResult(
            review_task_id=task_id,
            document_id=document_id,
            issue_id=issue_data.get("risk_id") or issue_data.get("issue_id") or f"iss_{uuid.uuid4().hex[:8]}",
            dimension=issue_data.get("dimension", ""),
            level=issue_data.get("level", "low"),
            title=issue_data.get("title", ""),
            description=issue_data.get("description", ""),
            original_text=issue_data.get("original_text", ""),
            suggestion=issue_data.get("suggestion", ""),
            legal_basis=issue_data.get("legal_basis") or issue_data.get("regulation_reference", ""),
            anchor=anchor_data,
        )
        session.add(result)
        await session.commit()
        await session.refresh(result)

        logger.debug(f"增量存储审查结果: task_id={task_id}, issue_id={result.issue_id}")

        return result

    async def _update_task_completion(
        self,
        task_id: int,
        completion_data: dict,
        session: AsyncSession,
    ) -> None:
        """更新任务完成状态"""
        task = await session.get(ReviewTask, task_id)
        if not task:
            return

        # 查询实际存储的结果数量
        statement = select(ReviewResult).where(ReviewResult.review_task_id == task_id)
        results = (await session.execute(statement)).scalars().all()

        # 使用 completion_data 或实际统计
        if completion_data:
            task.total_issues = completion_data.get("total_issues", len(results))
            task.high_count = completion_data.get("high_count", 0)
            task.medium_count = completion_data.get("medium_count", 0)
            task.low_count = completion_data.get("low_count", 0)

            # 保存 token 使用和耗时信息到 task_info
            usage_data = completion_data.get("usage", {})
            summary = completion_data.get('summary', {})
            if usage_data:
                task.task_info = {
                    **(task.task_info or {}),
                    "summary": summary,
                    "usage": usage_data,
                }
        else:
            # 降级：从实际存储的结果计算
            task.total_issues = len(results)
            task.high_count = sum(1 for r in results if r.level == "high")
            task.medium_count = sum(1 for r in results if r.level == "medium")
            task.low_count = sum(1 for r in results if r.level == "low")

        task.status = ReviewStatus.COMPLETED.value
        session.add(task)
        await session.commit()

    async def _get_stored_results(self, task_id: int) -> list[dict]:
        """获取已存储的审查结果"""
        result = await self._db.execute(
            select(ReviewResult).where(ReviewResult.review_task_id == task_id)
        )
        results = result.scalars().all()

        return [
            {
                "issue_id": r.issue_id,
                "dimension": r.dimension,
                "level": r.level,
                "title": r.title,
                "description": r.description,
                "original_text": r.original_text,
                "suggestion": r.suggestion,
                "legal_basis": r.legal_basis,
                "page_number": r.anchor.get("page_number", 1) if r.anchor else 1,
                "paragraph_index": r.anchor.get("paragraph_index", 0) if r.anchor else 0,
                "bbox": r.anchor.get("bbox") if r.anchor else None,
                "ocr_size": r.anchor.get("ocr_size") if r.anchor else None,
            }
            for r in results
        ]

    async def _broadcast_event(self, task_id: int, event: str) -> None:
        """广播事件给所有监听者"""
        if task_id in self._listeners:
            for queue in self._listeners[task_id]:
                try:
                    await queue.put(event)
                except Exception as e:
                    logger.warning(f"广播事件失败: {e}")

    async def _listen_to_task(self, task_id: int) -> AsyncGenerator[str, None]:
        """监听正在运行的任务"""
        queue: asyncio.Queue = asyncio.Queue()
        if task_id not in self._listeners:
            self._listeners[task_id] = []
        self._listeners[task_id].append(queue)

        try:
            while True:
                event = await queue.get()
                yield event

                try:
                    event_data = json.loads(event)
                    if event_data.get("event") in [SSEEventType.COMPLETED, SSEEventType.ERROR]:
                        break
                except json.JSONDecodeError:
                    pass
        finally:
            if task_id in self._listeners:
                self._listeners[task_id] = [q for q in self._listeners[task_id] if q != queue]
