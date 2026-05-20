"""
施工方案审查系统 API 路由

提供文档上传、审查任务发起、SSE流式审查、审查结果查询等功能
"""
from typing import AsyncGenerator, Optional
import math

from sse_starlette import EventSourceResponse

from src.api.models import QueryRequest
from src.api.models.dto.schemas import PlanReviewStartRequest
from src.api.models import success_response, BusinessError
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, and_
from sqlmodel import select

from src.api.models.db.documents import Documents
from src.api.models.db.review_task import ReviewTask
from src.api.models.db.review_result import ReviewResult
from src.api.models.enums.enums import (
    PlanCategory,
    PlanType,
    ReviewStatus,
    DocumentBizType, ProjectType, ReviewDimension,
)
from src.api.services.construction.plan_review_service import PlanReviewService

from src.core.config.logger import logger
from src.core.db.database import db_session

router = APIRouter(prefix="/construction", tags=["construction"])


# ============ 枚举接口 ============

@router.get("/project_type")
async def get_project_type():
    """获取施工方案项目类型枚举"""
    return success_response(
        data={"project_type": [
            {"value": item.value, "label": item.label_name}
            for item in ProjectType
        ]}
    )


@router.get("/plan-categories")
async def get_plan_categories():
    """获取施工方案分类枚举"""
    return success_response(
        data={"plan_categories": [
            {"value": item.value, "label": item.label_name}
            for item in PlanCategory
        ]}
    )


@router.get("/plan-types")
async def get_plan_types():
    """获取施工方案类型枚举"""
    return success_response(
        data={"plan_types": [
            {"value": item.value, "label": item.label_name}
            for item in PlanType
        ]}
    )


# ============ 审查任务接口 ============

@router.get("/reviews")
async def get_review_list(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页条数"),
    plan_category: Optional[str] = Query(None, description="方案分类筛选"),
    plan_type: Optional[str] = Query(None, description="方案类型筛选"),
    filename: Optional[str] = Query(None, description="文件名模糊搜索"),
    status: Optional[str] = Query(None, description="状态筛选"),
    session: AsyncSession = Depends(db_session),
):
    """
    分页查询施工方案审查记录列表

    支持按方案分类、方案类型、文件名、状态筛选
    """
    # 构建基础查询 - 关联 ReviewTask 和 Documents
    base_query = (
        select(ReviewTask, Documents)
        .join(Documents, ReviewTask.document_id == Documents.id, isouter=False)
        .where(ReviewTask.biz_type == DocumentBizType.CONSTRUCTION_PLAN.value)
    )

    # 构建筛选条件
    conditions = []

    # 按方案分类筛选
    if plan_category:
        conditions.append(
            ReviewTask.task_info.op('->>')('plan_category') == plan_category
        )

    # 按方案类型筛选
    if plan_type:
        conditions.append(
            ReviewTask.task_info.op('->>')('plan_type') == plan_type
        )

    # 按文件名模糊搜索
    if filename:
        conditions.append(Documents.filename.ilike(f"%{filename}%"))

    # 按状态筛选
    if status:
        conditions.append(ReviewTask.status == status)

    # 应用筛选条件
    if conditions:
        base_query = base_query.where(and_(*conditions))

    # 查询总数
    count_query = select(func.count()).select_from(base_query.subquery())
    total = (await session.execute(count_query)).scalar() or 0

    # 分页和排序（按 created_at 倒序）
    offset = (page - 1) * page_size
    paginated_query = (
        base_query
        .order_by(ReviewTask.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )

    # 执行查询
    results = (await session.execute(paginated_query)).all()

    # 计算总页数
    total_pages = math.ceil(total / page_size) if total > 0 else 1

    # 构建返回数据
    items = []
    for task, document in results:
        task_info = task.task_info or {}
        items.append({
            "review_task_id": task.id,
            "document_id": task.document_id,
            "filename": document.filename,
            "plan_category": task_info.get("plan_category", ""),
            "plan_category_label": PlanCategory.get_label_name(
                task_info.get("plan_category", "")
            ),
            "plan_type": task_info.get("plan_type", ""),
            "plan_type_label": PlanType.get_label_name(
                task_info.get("plan_type", "")
            ),
            "status": task.status,
            "status_label": ReviewStatus.get_label_name(task.status),
            "total_issues": task.total_issues,
            "high_count": task.high_count,
            "medium_count": task.medium_count,
            "low_count": task.low_count,
            "created_at": task.created_at.isoformat() if task.created_at else None,
        })

    return success_response(
        data={
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }
    )


@router.post("/review/start")
async def start_review(
    request: PlanReviewStartRequest,
    session: AsyncSession = Depends(db_session),
):
    """
    基于已上传文档创建施工方案审查任务

    返回任务ID和SSE接口URL
    """
    # 创建审查服务
    review_service = PlanReviewService(session)

    # 启动审查任务
    task_id = await review_service.start_review(request)

    return success_response(
        message="审查任务创建成功",
        data={
            "review_task_id": task_id,
            "document_id": request.document_id,
            "status": ReviewStatus.PENDING.value,
            "sse_url": f"/construction/review/{task_id}/stream",
        }
    )


@router.get("/review/{review_id}/stream")
async def stream_review(
    review_id: int,
    custom_rules: str = "",
    enable_thinking: bool = Query(False, description="是否启用深度思考"),
    session: AsyncSession = Depends(db_session),
):
    """
    SSE 流式审查接口

    返回 Server-Sent Events 流，包含审查进度和结果
    :param custom_rules:
    :param review_id:
    :param enable_thinking:
    :param session:
    :return:
    """
    # 创建审查服务
    review_service = PlanReviewService(session)

    async def event_generator() -> AsyncGenerator[str, None]:
        async for event in review_service.stream_review(review_id=review_id):
            yield event

    return EventSourceResponse(event_generator())


@router.get("/review/{task_id}")
async def get_review_task(
    task_id: int,
    session: AsyncSession = Depends(db_session),
):
    """获取审查任务状态"""
    task = await session.get(ReviewTask, task_id)
    if not task:
        raise BusinessError("任务不存在")

    task_info = task.task_info or {}
    return success_response(
        data={
            "id": task.id,
            "document_id": task.document_id,
            "status": task.status,
            "plan_category": task_info.get("plan_category"),
            "plan_type": task_info.get("plan_type"),
            "review_depth": task_info.get("review_depth"),
            "total_issues": task.total_issues,
            "high_count": task.high_count,
            "medium_count": task.medium_count,
            "low_count": task.low_count,
            "error_message": task.error_message,
            "created_at": task.created_at,
            "updated_at": task.updated_at,
        }
    )


@router.get("/review/{task_id}/results")
async def get_review_results(
    task_id: int,
    include_ignored: bool = Query(False, description="是否包含已忽略的问题"),
    dimension: Optional[str] = Query(None, description="按维度过滤"),
    level: Optional[str] = Query(None, description="按风险等级过滤"),
    session: AsyncSession = Depends(db_session),
):
    """获取审查结果列表"""
    task = await session.get(ReviewTask, task_id)
    if not task:
        raise BusinessError("任务不存在")

    # 构建查询
    statement = select(ReviewResult).where(ReviewResult.review_task_id == task_id)

    # 过滤已忽略的问题
    if not include_ignored:
        statement = statement.where(ReviewResult.is_ignored == False)

    # 按维度过滤
    if dimension:
        statement = statement.where(ReviewResult.dimension == dimension)

    # 按风险等级过滤
    if level:
        statement = statement.where(ReviewResult.level == level)

    statement = statement.order_by(ReviewResult.id)
    results = (await session.execute(statement)).scalars().all()

    return success_response(
        data={
            "task_id": task_id,
            "total_issues": len(results),
            "results": [
                {
                    "id": result.id,
                    "issue_id": result.issue_id,
                    "dimension": result.dimension,
                    "level": result.level,
                    "title": result.title,
                    "description": result.description,
                    "original_text": result.original_text,
                    "suggestion": result.suggestion,
                    "legal_basis": result.legal_basis,
                    "anchor": result.anchor,
                    "is_ignored": result.is_ignored,
                }
                for result in results
            ]
        }
    )


@router.patch("/review/{task_id}/issues/{issue_id}/ignore")
async def toggle_issue_ignore(
    task_id: int,
    issue_id: str,
    ignored: bool = Query(True, description="true=忽略, false=取消忽略"),
    session: AsyncSession = Depends(db_session),
):
    """
    忽略/取消忽略审查问题
    """
    # 验证任务存在
    task = await session.get(ReviewTask, task_id)
    if not task:
        raise BusinessError("任务不存在")

    # 查找问题
    statement = select(ReviewResult).where(
        ReviewResult.review_task_id == task_id,
        ReviewResult.issue_id == issue_id,
    )
    result = (await session.execute(statement)).scalar_one_or_none()

    if not result:
        raise BusinessError("问题不存在")

    # 更新忽略状态
    result.is_ignored = ignored
    session.add(result)
    await session.commit()

    return success_response(
        message=f"已{'忽略' if ignored else '取消忽略'}该问题",
        data={
            "issue_id": issue_id,
            "is_ignored": ignored,
        }
    )
