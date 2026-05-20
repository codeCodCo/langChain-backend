"""
Agent 审查服务

基于 AI Agent 的施工合同智能审查核心逻辑

支持异步执行机制：
- 查询时若任务已完成，直接返回完整审查结果
- 查询时若任务仍在执行中，返回当前已生成的部分结果（流式/增量输出）
- 后台任务模式：多个客户端可以同时监听同一个审查任务
"""

import asyncio
import json
import uuid
import os
import re
import jieba

import tempfile
from typing import AsyncGenerator, Any

from sqlalchemy.ext.asyncio.session import AsyncSession
from sqlmodel import select

from src.core.db.database import get_background_session
from src.api.services.contract.review_agent_service import ContractAgentService
from src.api.models import QueryRequest
from src.api.models.db.documents import Documents
from src.api.models.db.review_result import ReviewResult
from src.api.models.db.review_task import ReviewTask
from src.api.models.db.text_block import TextBlocks
from src.api.models.enums.enums import ReviewDimension, ReviewStatus
from src.api.services.sse_events import (
    format_sse_event,
    SSEEventType,
    SSEEventData,
)
from src.core.config import logger


class AgentReviewService:
    """基于 Agent 的合同审查服务"""

    # 默认审查维度
    DEFAULT_DIMENSIONS = [
        ReviewDimension.TEXTUAL.value,
        ReviewDimension.LEGALITY.value,
        ReviewDimension.SUBJECT.value,
        ReviewDimension.PROJECT.value,
        ReviewDimension.COST.value,
    ]

    # 类级别的任务管理（所有实例共享）
    _active_tasks: dict[int, asyncio.Task] = {}
    _listeners: dict[int, list[asyncio.Queue]] = {}

    def __init__(self, session: AsyncSession, request: QueryRequest):
        self._db = session
        self._request = request
        # 文本块位置索引: {page_number: {bbox, content}}
        self._text_block_index: dict[tuple[int, int], dict] = {}
        # OCR 图像尺寸索引: {page_number: {width, height}}
        self._page_ocr_sizes: dict[int, dict] = {}

    async def _build_text_block_index(self, document_id: int) -> dict[tuple[int, int], dict]:
        """
        构建文本块位置索引

        Args:
            document_id: 文档ID

        Returns:
            dict: 以 page_number 为键，bbox 为值的字典
        """
        statement = (
            select(TextBlocks)
            .where(TextBlocks.document_id == document_id, TextBlocks.block_type != "number", TextBlocks.block_type != "header")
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
                # 转换为集合进行操作，避免类型错误
                block_content = block_data.get("content") or ""
                block_words = set(clean_special_chars(block_content))
                agent_words = set(clean_special_chars(original_text)) if original_text else set()

                # 计算交集
                logger.info(f"paragraph_index查找计算交集: agent_words={agent_words}, block_words={block_words}")
                score = calc_common_words_score(agent_words, block_words)
                # 判断是否匹配（子集或足够多的共同词）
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
                matched_block, paragraph_index = self._find_block_by_text(page_number, original_text)
                if matched_block:
                    anchor["bbox"] = matched_block.get("bbox")
                    anchor["paragraph_index"] = paragraph_index
                    if not anchor["text_snippet"]:
                        anchor["text_snippet"] = matched_block.get("content", "")[:100]
                    return anchor

                # 降级方案1：使用合并文本块匹配（支持跨块文本）
                # merged_block = self._find_block_by_text_merged(page_number, original_text)
                # if merged_block:
                #     anchor["bbox"] = merged_block.get("bbox")
                #     if not anchor["text_snippet"]:
                #         anchor["text_snippet"] = merged_block.get("content", "")[:100]
                #     return anchor
        return anchor

    def _find_block_by_text(self, page_number: int, text: str) -> tuple[dict, int] | None:
        """
        通过文本内容查找对应的文本块

        Args:
            page_number: 页码
            text: 要匹配的文本

        Returns:
            dict: 匹配的文本块数据，包含 bbox 和 content
            int: 匹配到的段落索引(paragraph_index)
        """
        if not text:
            return None

        # 获取该页所有文本块的索引
        text_lower = clean_special_chars(text.lower())
        best_match = None
        paragraph_index = 0
        best_score = 0
        is_miss = True

        for key, block_data in self._text_block_index.items():
            if key[0] != page_number:
                continue

            content = block_data.get("content", "")
            if not content:
                continue

            # 计算匹配分数：检查文本块是否包含原文的关键部分
            content_lower = clean_special_chars(content.lower())

            # 方案1：原文是否包含在文本块中
            if text_lower in content_lower:
                score = len(text)
                if score > best_score:
                    best_score = score
                    best_match = block_data
                    paragraph_index = key[1]
                continue

            # 方案2：文本块是否包含在原文中
            if content_lower in text_lower:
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
            # text_words = set(text_lower)
            # content_words = set(content_lower)
            # common_words = text_words & content_words
            # logger.info(f"文本匹配: common_words={common_words}")
            # # 规则1：共同词数量阈值 → 按长度较短的文本的比例定
            # min_common_ratio = 0.5  # 至少匹配50%的content_words
            # threshold_content = content_words if len(content_words) <= len(text_words) else text_words
            # min_common_count = max(1, int(len(threshold_content) * min_common_ratio))  # 最少1个
            # if len(common_words) >= min_common_count:
            #     # 得分 = 共同词数 / threshold_content总数（以短文本为基准）
            #     score = len(common_words) / len(threshold_content) if threshold_content else 0.0
            #     # 规则2：阈值按content的匹配率定（至少60%重叠）
            #     if score > best_score and score >= 0.6:
            #         best_score = score
            #         best_match = block_data

        if best_match:
            is_miss = False
            logger.info(f"文本匹配成功: page={page_number}, paragraph_index={paragraph_index}, score={best_score:.2f}")

        return best_match, paragraph_index

    def _find_block_by_text_merged(self, page_number: int, text: str) -> dict | None:
        """
        通过合并相邻文本块进行匹配（支持跨块文本）

        解决 Agent 返回的 original_text 跨越多个 OCR 文本块的问题。

        Args:
            page_number: 页码
            text: 要匹配的文本

        Returns:
            dict: 匹配的合并文本块数据，包含 bbox 和 content
        """
        if not text:
            return None

        # 1. 获取该页所有文本块
        page_blocks = [
            block for key, block in self._text_block_index.items()
            if key[0] == page_number
        ]

        if not page_blocks:
            return None

        # 2. 按 Y 坐标分组（同一行/相近行的块）
        lines = self._group_blocks_by_y(page_blocks)

        # 3. 每行内按 X 坐标排序（从左到右）
        for line in lines:
            line.sort(key=lambda b: b.get("bbox", [0])[0])

        # 4. 创建合并段落（单行 + 跨行）
        merged_segments = self._create_merged_segments(lines, max_lines=3)

        # 5. 在合并后的段落中匹配
        text_lower = text.lower()
        best_match = None
        best_score = 0

        for segment in merged_segments:
            content_lower = segment["content"].lower()

            # 完全包含匹配
            if text_lower in content_lower:
                score = len(text)
                if score > best_score:
                    best_score = score
                    best_match = segment

        if best_match:
            logger.info(
                f"合并文本块匹配成功: page={page_number}, "
                f"matched_len={len(best_match['content'])}, score={best_score}"
            )

        return best_match

    def _group_blocks_by_y(self, blocks: list[dict]) -> list[list[dict]]:
        """
        按 Y 坐标将文本块分组

        Y 坐标相近的块视为同一行，用于后续合并。

        Args:
            blocks: 文本块列表

        Returns:
            list[list[dict]]: 分组后的行列表
        """
        if not blocks:
            return []

        # 过滤掉没有 bbox 的块
        valid_blocks = [b for b in blocks if b.get("bbox")]
        if not valid_blocks:
            return []

        # 按块的顶部 Y 坐标排序
        sorted_blocks = sorted(valid_blocks, key=lambda b: b.get("bbox", [0, 0, 0, 0])[1])

        lines = []
        current_line = []
        last_y = None

        # 动态计算阈值：使用平均行高
        heights = [b.get("bbox", [0, 0, 0, 0])[3] - b.get("bbox", [0, 0, 0, 0])[1] for b in sorted_blocks]
        avg_height = sum(heights) / len(heights) if heights else 20
        threshold = avg_height * 0.5  # 行高的一半作为阈值

        for block in sorted_blocks:
            bbox = block.get("bbox", [0, 0, 0, 0])
            y = bbox[1]  # 顶部 Y 坐标

            if last_y is None or abs(y - last_y) <= threshold:
                current_line.append(block)
            else:
                if current_line:
                    lines.append(current_line)
                current_line = [block]

            last_y = y

        if current_line:
            lines.append(current_line)

        return lines

    def _create_merged_segments(
        self,
        lines: list[list[dict]],
        max_lines: int = 3
    ) -> list[dict]:
        """
        创建合并段落

        生成单行段落和跨行合并段落，用于匹配跨块文本。

        Args:
            lines: 分组后的行列表
            max_lines: 最多合并的行数

        Returns:
            list[dict]: 合并段落列表，每个包含 content 和 bbox
        """
        segments = []

        # 单行段落
        for line_blocks in lines:
            if not line_blocks:
                continue
            segment = self._merge_line_blocks(line_blocks)
            if segment:
                segments.append(segment)

        # 跨行段落（2行到 max_lines 行）
        for span in range(2, max_lines + 1):
            for i in range(len(lines) - span + 1):
                combined_lines = lines[i:i + span]
                # 展平所有块
                all_blocks = []
                for line in combined_lines:
                    all_blocks.extend(line)

                if all_blocks:
                    segment = self._merge_line_blocks(all_blocks)
                    if segment:
                        segments.append(segment)

        return segments

    def _merge_line_blocks(self, blocks: list[dict]) -> dict | None:
        """
        合并一行内的文本块

        Args:
            blocks: 同一行的文本块列表

        Returns:
            dict: 合并后的段落，包含 content 和 bbox
        """
        if not blocks:
            return None

        # 按 X 坐标排序
        sorted_blocks = sorted(blocks, key=lambda b: b.get("bbox", [0])[0])

        # 合并文本（用空格连接）
        contents = [b.get("content", "") for b in sorted_blocks]
        content = " ".join(c for c in contents if c)

        if not content:
            return None

        # 合并 bbox（取所有块的外接矩形）
        bboxes = [b.get("bbox", [0, 0, 0, 0]) for b in sorted_blocks]
        x1 = min(b[0] for b in bboxes)
        y1 = min(b[1] for b in bboxes)
        x2 = max(b[2] for b in bboxes)
        y2 = max(b[3] for b in bboxes)

        return {
            "content": content,
            "bbox": [x1, y1, x2, y2],
        }

    async def create_review_task(
        self,
        document: Documents,
        dimensions: list[str] | None = None,
    ) -> ReviewTask:
        """
        创建审查任务

        Args:
            document: 文档对象
            dimensions: 审查维度列表

        Returns:
            ReviewTask: 审查任务对象
        """
        if dimensions is None:
            dimensions = self.DEFAULT_DIMENSIONS

        task = ReviewTask(
            document_id=document.id,
            status=ReviewStatus.PENDING.value,
            dimensions=dimensions,
            total_issues=0,
            high_count=0,
            medium_count=0,
            low_count=0,
            error_message="",
        )

        self._db.add(task)
        await self._db.commit()
        await self._db.refresh(task)

        logger.info(f"创建审查任务: task_id={task.id}, document_id={document.id}")

        return task

    async def stream_review(
        self,
        review_id: int,
        custom_rules: str = "",
    ) -> AsyncGenerator[str, None]:
        """
        流式执行审查，生成 SSE 事件

        支持异步执行机制：
        - 若任务已完成，直接从数据库返回完整结果
        - 若任务执行中，监听现有后台任务
        - 若任务待执行，启动后台任务并监听

        Args:
            review_id: 审查任务id
            custom_rules: 自定义规则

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

        # 1. 发送审查开始事件
        yield format_sse_event(
            SSEEventType.STARTED,
            SSEEventData.review_started(
                review_task_id=task.id,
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

        # 2. 发送已存在的审查结果
        statement = (
            select(ReviewResult)
            .where(ReviewResult.review_task_id == task.id)
            .where(ReviewResult.is_ignored == False)  # noqa: E712
            .order_by(ReviewResult.id)
        )
        existing_results = (await self._db.execute(statement)).scalars().all()

        for result in existing_results:
            # 获取包含 bbox 的锚点信息
            anchor = result.anchor
            if not anchor:
                anchor = self._get_anchor_with_bbox(
                    page_number=result.anchor.get('page_number'),
                    paragraph_index=result.anchor.get('paragraph_index'),
                    original_text=result.original_text,
                )
            issue_data = {
                "issue_id": result.issue_id,
                "dimension": result.dimension,
                "level": result.level,
                "title": result.title,
                "description": result.description,
                "original_text": result.original_text,
                "suggestion": result.suggestion,
                "legal_basis": result.legal_basis,
                "page_number": anchor["page_number"],
                "bbox": anchor["bbox"],
                "ocr_size": anchor["ocr_size"],
            }
            yield format_sse_event(SSEEventType.RISK_DETECTED, issue_data)

        # 3. 若任务已完成，发送完成事件并退出
        if task.status == ReviewStatus.COMPLETED.value:
            logger.info(f"任务已完成，从数据库读取结果: task_id={review_id}")
            completion_data = SSEEventData.review_completed(
                review_task_id=task.id,
                total_issues=task.total_issues,
                high_count=task.high_count,
                medium_count=task.medium_count,
                low_count=task.low_count,
            )
            yield format_sse_event(SSEEventType.COMPLETED, completion_data)
            yield format_sse_event(SSEEventType.DONE, "DONE")
            return

        # 4. 若任务失败，发送错误事件并退出
        if task.status == ReviewStatus.FAILED.value:
            logger.info(f"任务已失败: task_id={review_id}, error={task.error_message}")
            yield format_sse_event(
                SSEEventType.REVIEW_FAILED,
                SSEEventData.review_failed(task.error_message or "任务执行失败")
            )
            return

        # 5. 监听或启动后台任务
        queue = asyncio.Queue()
        if review_id not in self._listeners:
            self._listeners[review_id] = []
        self._listeners[review_id].append(queue)

        # 检查是否已有后台任务在运行
        if review_id not in self._active_tasks or self._active_tasks[review_id].done():
            logger.info(f"启动后台审查任务: review_id={review_id}")
            # 从 task_info 获取审查参数
            task_info = task.task_info or {}
            review_depth = task_info.get("review_depth", "standard")
            contract_type = task_info.get("contract_type", "通用合同")

            bg_task = asyncio.create_task(
                self._run_background_review(
                    task_id=task.id,
                    document_id=document.id,
                    review_depth=review_depth,
                    contract_type=contract_type,
                )
            )
            self._active_tasks[review_id] = bg_task
        else:
            logger.info(f"监听现有后台审查任务: review_id={review_id}")

        # 6. 消费队列事件
        try:
            while True:
                event = await queue.get()
                logger.debug(f"收到队列事件: review_id={review_id}, event={event}")

                # 收到结束信号
                if event is None:
                    break

                yield event

        except asyncio.CancelledError:
            logger.info(f"客户端断开连接: review_id={review_id}")
        finally:
            # 清理监听器
            if review_id in self._listeners:
                if queue in self._listeners[review_id]:
                    self._listeners[review_id].remove(queue)
                if not self._listeners[review_id]:
                    del self._listeners[review_id]

    async def _run_background_review(
        self,
        task_id: int,
        document_id: int,
        review_depth: str,
        contract_type: str,
    ) -> None:
        """
        后台运行审查任务并广播事件

        使用独立的数据库会话，不受 HTTP 请求生命周期影响。

        Args:
            task_id: 审查任务ID
            document_id: 文档ID
            review_depth: 审查深度
            contract_type: 合同类型
        """
        review_id = task_id  # 使用 task_id 作为 review_id

        async with get_background_session() as session:
            try:
                # 更新任务状态为处理中
                task = await session.get(ReviewTask, task_id)
                if task:
                    task.status = ReviewStatus.PROCESSING.value
                    session.add(task)
                    await session.commit()

                logger.info(f"开始后台审查: task_id={task_id}")

                # 获取文档
                document = await session.get(Documents, document_id)
                if not document:
                    await self._broadcast_event(review_id, format_sse_event(
                        SSEEventType.ERROR,
                        SSEEventData.review_failed("文档不存在")
                    ))
                    return

                # 调用 Agent 进行审查
                agent_service = ContractAgentService(self._request)
                completion_data = None

                async for event in agent_service.stream_review(
                    task=task,
                    document=document,
                    review_depth=review_depth,
                    contract_type=contract_type,
                    db_session=session,
                ):
                    # 解析事件，提取问题数据并增量存储
                    try:
                        event_data = json.loads(event)
                        event_type = event_data.get('event')
                        data = event_data.get('data')

                        if event_type == SSEEventType.RISK_DETECTED:
                            # 增量存储每个发现的问题
                            if isinstance(data, dict):
                                # 先保存结果
                                result = await self._save_single_result(
                                    task_id, document_id, data, session=session
                                )

                                # 增强 issue_data 添加 bbox 和 ocr_size 信息
                                anchor = result.anchor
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

                    # 广播事件给所有监听者
                    await self._broadcast_event(review_id, event)

                # 更新任务统计和状态
                await self._update_task_completion(task_id, completion_data, session=session)

                # 生成报告文件
                files_data = await self._generate_review_files(
                    task_id=task_id,
                    document=document,
                    session=session,
                )
                if files_data:
                    # 广播文件生成事件
                    await self._broadcast_event(review_id, format_sse_event(
                        "files_generated",
                        files_data
                    ))

                logger.info(
                    f"后台审查完成: task_id={task_id}, "
                    f"total={task.total_issues if task else 0}"
                )

            except Exception as e:
                logger.error(f"后台审查失败: task_id={task_id}, error={str(e)}", exc_info=True)

                # 更新任务状态为失败
                task = await session.get(ReviewTask, task_id)
                if task:
                    task.status = ReviewStatus.FAILED.value
                    task.error_message = str(e)
                    await session.commit()
                    await session.refresh(task)

                # 广播错误事件
                await self._broadcast_event(review_id, format_sse_event(
                    SSEEventType.REVIEW_FAILED,
                    SSEEventData.review_failed(str(e))
                ))

            finally:
                # 发送结束信号给所有监听者
                await self._broadcast_event(review_id, None)
                # 移除活动任务
                if review_id in self._active_tasks:
                    del self._active_tasks[review_id]

    async def _broadcast_event(self, review_id: int, event: Any) -> None:
        """
        广播事件给所有监听者

        Args:
            review_id: 审查任务ID
            event: 事件数据（None 表示结束信号）
        """
        if review_id in self._listeners:
            for queue in self._listeners[review_id]:
                await queue.put(event)
            logger.debug(
                f"广播事件给 {len(self._listeners[review_id])} 个监听者: "
                f"review_id={review_id}, event_type={event[:50] if event else 'None'}"
            )
        else:
            logger.debug(f"没有监听者: review_id={review_id}")

    async def _save_single_result(
        self,
        task_id: int,
        document_id: int,
        issue_data: dict,
        session: AsyncSession | None = None,
    ) -> ReviewResult:
        """
        增量存储单个审查结果

        Args:
            task_id: 审查任务ID
            document_id: 文档ID
            issue_data: 问题数据
            session: 可选的数据库会话（后台任务使用独立会话时传入）

        Returns:
            ReviewResult: 保存的审查结果
        """
        db = session or self._db

        logger.info(f"llm审查结果:{issue_data}")

        # 获取包含 bbox 的锚点信息
        anchor_data = self._get_anchor_with_bbox(
            page_number=issue_data.get('page_number') or issue_data.get('anchor', {}).get('page_number'),
            paragraph_index=issue_data.get('paragraph_index') or issue_data.get('anchor', {}).get('paragraph_index'),
            original_text=issue_data.get('original_text', ''),
        )

        result = ReviewResult(
            review_task_id=task_id,
            document_id=document_id,
            issue_id=issue_data.get('issue_id') or f"iss_{uuid.uuid4().hex[:8]}",
            dimension=issue_data.get('dimension', ''),
            level=issue_data.get('level', 'low'),
            title=issue_data.get('title', ''),
            description=issue_data.get('description', ''),
            original_text=issue_data.get('original_text', ''),
            suggestion=issue_data.get('suggestion', ''),
            legal_basis=issue_data.get('legal_basis', ''),
            anchor=anchor_data,
        )
        db.add(result)
        await db.commit()
        await db.refresh(result)

        logger.debug(f"增量存储审查结果: task_id={task_id}, issue_id={result.issue_id}")

        return result

    async def _update_task_completion(
        self,
        task_id: int,
        completion_data: dict | None,
        session: AsyncSession | None = None,
    ) -> None:
        """
        更新任务完成状态和统计

        Args:
            task_id: 审查任务ID
            completion_data: 完成事件数据
            session: 可选的数据库会话（后台任务使用独立会话时传入）
        """
        db = session or self._db

        task = await db.get(ReviewTask, task_id)
        if not task:
            return

        # 查询实际存储的结果数量
        statement = select(ReviewResult).where(ReviewResult.review_task_id == task_id)
        results = (await db.execute(statement)).scalars().all()

        # 使用 completion_data 或实际统计
        if completion_data:
            task.total_issues = completion_data.get('total_issues', len(results))
            task.high_count = completion_data.get('high_count', 0)
            task.medium_count = completion_data.get('medium_count', 0)
            task.low_count = completion_data.get('low_count', 0)

            # 保存 token 使用和耗时信息到 task_info
            usage_data = completion_data.get('usage', {})
            summary = completion_data.get('summary', {})
            if usage_data:
                task.task_info = {
                    **task.task_info,
                    "summary": summary,
                    "usage": usage_data,
                }
        else:
            # 降级：从实际存储的结果计算
            task.total_issues = len(results)
            task.high_count = sum(1 for r in results if r.level == 'high')
            task.medium_count = sum(1 for r in results if r.level == 'medium')
            task.low_count = sum(1 for r in results if r.level == 'low')

        task.status = ReviewStatus.COMPLETED.value
        db.add(task)
        await db.commit()

    async def get_review_task(self, task_id: int) -> ReviewTask | None:
        """获取审查任务"""
        return await self._db.get(ReviewTask, task_id)

    async def get_review_results(self, task_id: int) -> list[ReviewResult]:
        """获取审查结果"""
        statement = (
            select(ReviewResult)
            .where(ReviewResult.review_task_id == task_id)
            .order_by(ReviewResult.id)
        )
        return list((await self._db.execute(statement)).scalars().all())

    async def get_document(self, document_id: int) -> Documents | None:
        """获取文档"""
        return await self._db.get(Documents, document_id)

    async def _generate_review_files(
        self,
        task_id: int,
        document: Documents,
        session: AsyncSession,
    ) -> dict | None:
        """
        生成审查报告和带批注文档

        Args:
            task_id: 审查任务ID
            document: 文档对象
            session: 数据库会话

        Returns:
            dict: 包含文件下载链接的字典，失败返回 None
        """
        import tempfile
        import os
        from pathlib import Path

        from src.api.services.document import docx_generator, pdf_annotator
        from src.core.db.minio_client import get_minio_service

        try:
            # 获取所有审查结果
            statement = (
                select(ReviewResult)
                .where(ReviewResult.review_task_id == task_id)
                .where(ReviewResult.is_ignored == False)  # noqa: E712
            )
            results = (await session.execute(statement)).scalars().all()

            # 如果没有风险，不生成文件
            if not results:
                logger.info(f"任务无风险结果，跳过文件生成: task_id={task_id}")
                return None

            # 转换为字典列表，处理 anchor 可能是列表的情况
            risks = []
            for r in results:
                # 处理 anchor 字段：可能是 dict 或 list
                anchor_data = r.anchor if r.anchor else {}
                if isinstance(anchor_data, list):
                    # 如果是列表，取第一个元素或转换为空字典
                    anchor_data = anchor_data[0] if anchor_data else {}

                risks.append({
                    "dimension": r.dimension,
                    "level": r.level,
                    "title": r.title,
                    "description": r.description,
                    "original_text": r.original_text,
                    "suggestion": r.suggestion,
                    "legal_basis": r.legal_basis,
                    "anchor": anchor_data,
                })

            # 获取任务信息（合同类型等）
            task = await session.get(ReviewTask, task_id)
            contract_info = {
                "文件名": document.filename,
                "审查维度": ", ".join(task.dimensions) if task else "",
            }
            if task and task.task_info:
                contract_info.update({
                    "合同类型": task.task_info.get("contract_type", ""),
                    "审查深度": task.task_info.get("review_depth", ""),
                })

            # 构建文件名前缀（包含原文档名）
            doc_name = document.filename or "合同"
            safe_doc_name = "".join(c for c in doc_name if c.isalnum() or c in ('-', '_'))[:30]

            # 创建临时目录
            with tempfile.TemporaryDirectory() as tmp_dir:
                # 1. 生成审查报告 (始终生成 DOCX)
                report_filename = f"风险总结_{safe_doc_name}_{task_id}.docx"
                report_path = os.path.join(tmp_dir, report_filename)
                await asyncio.to_thread(
                    docx_generator.generate_report,
                    "合同审查报告",
                    risks,
                    contract_info,
                    report_path,
                )

                # 2. 生成带批注文档
                marked_file_type = "docx"  # 默认
                marked_path = ""

                if document.original_format == "docx" and document.original_path:
                    # DOCX: 下载原始文件并添加 Word 批注
                    marked_filename = f"风险批注_{safe_doc_name}_{task_id}.docx"
                    marked_path = os.path.join(tmp_dir, marked_filename)
                    try:
                        minio = get_minio_service()
                        original_content = await minio.download_file(document.original_path)

                        # 保存原始文件到临时目录
                        tmp_original_path = os.path.join(tmp_dir, "original.docx")
                        with open(tmp_original_path, "wb") as f:
                            f.write(original_content)

                        # 生成带批注 DOCX
                        await asyncio.to_thread(
                            docx_generator.generate_marked_docx,
                            tmp_original_path,
                            risks,
                            marked_path,
                        )
                        marked_file_type = "docx"
                    except Exception as e:
                        logger.warning(f"生成带批注 DOCX 失败: {e}")
                        marked_path = ""

                elif document.original_format == "pdf" or not document.original_path:
                    # PDF: 下载 PDF 并添加注释
                    marked_filename = f"风险批注_{safe_doc_name}_{task_id}.pdf"
                    marked_path = os.path.join(tmp_dir, marked_filename)
                    # try:
                    minio = get_minio_service()
                    pdf_content = await minio.download_file(document.file_path)

                    # 保存 PDF 到临时目录
                    tmp_pdf_path = os.path.join(tmp_dir, "original.pdf")
                    with open(tmp_pdf_path, "wb") as f:
                        f.write(pdf_content)

                    # 生成带批注 PDF
                    await asyncio.to_thread(
                        pdf_annotator.generate_marked_pdf,
                        tmp_pdf_path,
                        risks,
                        marked_path,
                    )
                    marked_file_type = "pdf"
                    # except Exception as e:
                    #     logger.warning(f"生成带批注 PDF 失败: {e}")
                    #     marked_path = ""

                # 3. 上传文件到 MinIO
                minio = get_minio_service()

                # 从 document.file_path 提取日期目录
                # 格式: contracts/2024/01/15/xxx.pdf
                file_path_parts = document.file_path.split("/")
                if len(file_path_parts) >= 4:
                    date_dir = "/".join(file_path_parts[1:4])  # 2024/01/15
                else:
                    date_dir = ""

                # 构建存储路径
                folder_prefix = f"{date_dir}/{task_id}" if date_dir else f"reviews/{task_id}"

                # 上传报告
                with open(report_path, "rb") as f:
                    report_content = f.read()
                report_upload = await minio.upload_file(
                    file_content=report_content,
                    filename=report_filename,
                    folder=f"contracts/{folder_prefix}",
                    content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    use_date_path=False,
                )

                # 上传带批注文档
                marked_upload = None
                if marked_path and os.path.exists(marked_path):
                    with open(marked_path, "rb") as f:
                        marked_content = f.read()
                    marked_upload = await minio.upload_file(
                        file_content=marked_content,
                        filename=f"风险批注_{safe_doc_name}_{task_id}.{marked_file_type}",
                        folder=f"contracts/{folder_prefix}",
                        content_type="application/pdf" if marked_file_type == "pdf"
                            else "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        use_date_path=False,
                    )

                # 4. 更新 task_info 保存文件路径
                task = await session.get(ReviewTask, task_id)
                if task:
                    task.task_info = {
                        **task.task_info,
                        "files": {
                            "report_path": report_upload.object_path,
                            "marked_path": marked_upload.object_path if marked_upload else "",
                            "marked_type": marked_file_type,
                        },
                    }
                    session.add(task)
                    await session.commit()

                # 5. 返回下载链接
                return {
                    "report_url": f"/api/v1/contract/review/{task_id}/download/report",
                    "marked_doc_url": f"/api/v1/contract/review/{task_id}/download/marked" if marked_upload else "",
                }

        except Exception as e:
            logger.error(f"生成审查报告失败: task_id={task_id}, error={e}", exc_info=True)
            return None

def clean_special_chars(s):
    """正则匹配并移除所有非中文字符、非数字的符号并分词"""
    # return re.sub(r'[^\u4e00-\u9fa50-9]', '', s)
    clean = re.sub(r'[^\u4e00-\u9fa50-9]', '', s)
    # jieba分词
    return jieba.lcut(clean)

def calc_common_words_score(text_lower, content_lower):
    """
    匹配公共文本
    :param text_lower:
    :param content_lower:
    :return:
    """
    text_words = set(text_lower)
    content_words = set(content_lower)
    common_words = text_words & content_words
    score = 0.0

    # 规则1：共同词数量阈值 → 按长度较短的文本的比例定
    min_common_ratio = 0.5  # 至少匹配50%的文本
    threshold_content = content_words if len(content_words) <= len(text_words) else text_words
    min_common_count = max(1, int(len(threshold_content) * min_common_ratio))
    if len(common_words) >= min_common_count:
        # 得分 = 共同词数 / threshold_content总数（以短文本为基准）
        score = len(common_words) / len(threshold_content) if threshold_content else 0.0
        logger.info(f"文本匹配: common_words={common_words}, score={score}")
    return score
