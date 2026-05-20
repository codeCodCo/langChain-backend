"""
合同审查系统 API 路由

提供文档上传、审查任务发起、SSE流式审查、审查结果查询、报告导出等功能
"""
from typing import AsyncGenerator, Optional
from urllib.parse import quote
import math

from sse_starlette import EventSourceResponse

from src.api.models import success_response, QueryRequest
from fastapi import APIRouter, Depends, UploadFile, File, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, and_, cast, Text
from sqlmodel import select

from src.api.services import DocumentService
from src.api.models.db.documents import Documents
from src.api.models.db.review_task import ReviewTask
from src.api.models.db.review_result import ReviewResult
from src.api.models.enums import (
    ContractType, ReviewDimension, ReviewStatus, IssueLevel,
    DocumentBizType
)
from src.api.models.response import BusinessError
from src.api.models.dto.schemas import ReviewStartRequest
from src.api.services.contract.review_service import AgentReviewService

from src.core.config.logger import logger
from src.core.db.database import db_session
from src.core.db import minio_service

router = APIRouter(prefix="/contract", tags=["contract"])


# ============ 枚举接口 ============

@router.get("/types")
async def get_contract_types():
    """获取审查合同类型枚举"""
    return success_response(
        data={"contract_types": [
            {"value": item.value, "label": item.label_name}
            for item in ContractType
        ]}
    )


@router.get("/risk-levels")
async def get_risk_levels():
    """获取合同风险级别枚举"""
    return success_response(
        data={"risk_levels": [
            {"value": item.value, "label": item.label_name}
            for item in IssueLevel
        ]}
    )


@router.get("/dimensions")
async def get_review_dimensions():
    """获取审查维度枚举"""
    return success_response(
        data={"dimensions": [
            {"value": item.value, "label": item.label_name}
            for item in ReviewDimension
        ]}
    )


# ============ 审查任务接口 ============

@router.get("/reviews")
async def get_review_list(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页条数"),
    contract_type: Optional[str] = Query(None, description="合同类型筛选"),
    filename: Optional[str] = Query(None, description="文件名模糊搜索"),
    status: Optional[str] = Query(None, description="状态筛选"),
    session: AsyncSession = Depends(db_session),
):
    """
    分页查询审查记录列表

    支持按合同类型、文件名、状态筛选
    """
    # 构建基础查询 - 关联 ReviewTask 和 Documents
    base_query = (
        select(ReviewTask, Documents)
        .join(Documents, ReviewTask.document_id == Documents.id, isouter=False)
        .where(ReviewTask.biz_type == DocumentBizType.CONTRACT.value)
    )

    # 构建筛选条件
    conditions = []

    # 按合同类型筛选（从 task_info JSON 字段获取）
    if contract_type:
        conditions.append(
            ReviewTask.task_info.op('->>')('contract_type') == contract_type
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
        # 从 task_info 获取合同类型
        contract_type_value = task.task_info.get("contract_type", "")
        items.append({
            "review_task_id": task.id,
            "document_id": task.document_id,
            "filename": document.filename,
            "contract_type": contract_type_value,
            "contract_type_label": ContractType.get_label_name(contract_type_value),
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
async def start_review_by_document(
    request: ReviewStartRequest,
    session: AsyncSession = Depends(db_session),
):
    """
    基于已上传文档创建审查任务

    返回任务ID和SSE接口URL，客户端应通过 SSE 接口获取审查进度
    """
    # 验证文档存在
    document = await session.get(Documents, request.document_id)
    if not document:
        raise BusinessError("文档不存在")

    # 获取审查维度
    dimensions = request.dimensions or [
        ReviewDimension.TEXTUAL.value,
        ReviewDimension.LEGALITY.value,
        ReviewDimension.SUBJECT.value,
        ReviewDimension.PROJECT.value,
        ReviewDimension.COST.value,
    ]

    # 创建审查任务
    task = ReviewTask(
        document_id=document.id,
        status=ReviewStatus.PENDING.value,
        biz_type=DocumentBizType.CONTRACT.value,
        dimensions=dimensions,
        llm_config_id=request.llm_config_id,
        task_info={
            "contract_type": request.contract_type,
            "role": request.role,
            "review_depth": request.review_depth,
            "enable_thinking": request.enable_thinking,
        },
        total_issues=0,
        high_count=0,
        medium_count=0,
        low_count=0,
        error_message="",
    )
    session.add(task)
    await session.commit()
    await session.refresh(task)

    logger.info(f"审查任务创建成功: task_id={task.id}, document_id={document.id}")

    return success_response(
        message="审查任务创建成功",
        data={
            "review_task_id": task.id,
            "document_id": document.id,
            "status": task.status,
            "sse_url": f"/contract/review/{task.id}/stream",
        }
    )


@router.get("/review/{review_id}/stream")
async def stream_review(
    review_id: int,
    custom_rules: str = "",
    enable_thinking: Optional[bool] = None,
    session: AsyncSession = Depends(db_session),
):
    """
    SSE 流式审查接口

    返回 Server-Sent Events 流，包含审查进度和结果

    参数：
    - review_id: 审查任务ID
    - review_depth: 审查深度 (basic/standard/deep)
    - custom_rules: 自定义审查规则
    - enable_thinking: 是否启用深度思考（可选，未指定时从任务配置读取）
    """
    # 获取任务以读取 enable_thinking 配置
    task = await session.get(ReviewTask, review_id)
    if not task:
        raise BusinessError("任务不存在")

    # 优先使用查询参数，否则从任务配置读取
    if enable_thinking is None:
        enable_thinking = task.task_info.get("enable_thinking", False)

    async def event_generator() -> AsyncGenerator[str, None]:
        # 创建查询请求及 agent
        task_info = task.task_info or {}
        llm_config_id = task.llm_config_id
        request = QueryRequest(
            messages="",
            stream=True,
            temperature=0.1,
            enable_thinking=enable_thinking,
            session_id=f"review-{review_id}",
            llm_config_id=task.llm_config_id,
        )
        review_service = AgentReviewService(session, request)

        # 执行审查
        async for event in review_service.stream_review(
            review_id=review_id,
            custom_rules=custom_rules,
        ):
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

    return success_response(
        data={
            "id": task.id,
            "document_id": task.document_id,
            "status": task.status,
            "dimensions": task.dimensions,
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


# ============ 导出接口 ============

@router.get("/review/{task_id}/download/{file_type}")
async def download_review_file(
    task_id: int,
    file_type: str,
    session: AsyncSession = Depends(db_session),
):
    """
    下载审查生成的文件

    - file_type: 'report' (审查报告) | 'marked' (带批注合同)
    """
    task = await session.get(ReviewTask, task_id)
    if not task:
        raise BusinessError("审查任务不存在")

    if task.status != ReviewStatus.COMPLETED.value:
        raise BusinessError("任务尚未完成，无法下载")

    # 获取原文档名
    document = await session.get(Documents, task.document_id)
    doc_name = document.filename if document else f"合同_{task_id}"
    safe_doc_name = "".join(c for c in doc_name if c.isalnum() or c in ('-', '_'))[:30]

    # 从 task_info 获取文件路径
    files_info = task.task_info.get("files", {})
    if file_type == "report":
        file_path = files_info.get("report_path", "")
        download_name = f"风险总结_{safe_doc_name}_{task_id}.docx"
        content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif file_type == "marked":
        file_path = files_info.get("marked_path", "")
        marked_type = files_info.get("marked_type", "pdf")
        download_name = f"风险批注_{safe_doc_name}_{task_id}.{marked_type}"
        if marked_type == "pdf":
            content_type = "application/pdf"
        else:
            content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        raise BusinessError("无效的文件类型，支持: report, marked")

    if not file_path:
        raise BusinessError("文件尚未生成")

    # 从 MinIO 下载文件
    try:
        file_content = await minio_service.download_file(file_path)
    except Exception as e:
        logger.error(f"下载文件失败: {e}", exc_info=True)
        raise BusinessError(f"文件下载失败: {str(e)}")

    # 处理中文文件名
    encoded_filename = quote(download_name)

    return Response(
        content=file_content,
        media_type=content_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_filename}",
        }
    )

