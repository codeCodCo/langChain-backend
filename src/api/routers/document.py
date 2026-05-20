from io import BytesIO
from urllib.parse import quote

from sqlalchemy.ext.asyncio.session import AsyncSession
from starlette.responses import Response

from src.api.models import success_response
from src.api.services import DocumentService
from src.api.models import BusinessError
from src.api.models.db import Documents
from src.core.db.database import db_session
from src.core.db import minio_service
from fastapi import APIRouter, Depends, UploadFile, File

router = APIRouter(prefix="/document", tags=["document"])

@router.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    document_biz_type: str = File(...),
    session: AsyncSession = Depends(db_session),
):
    """
    上传施工方案文档到 MinIO

    支持 PDF、DOCX 格式
    """
    document_service = DocumentService(session, minio_service)
    file_data = await document_service.upload_document(
        file, document_biz_type, document_biz_type
    )

    return success_response(
        message="文件上传成功",
        data=file_data
    )

@router.get("/{document_id}/download")
async def get_document(
    document_id: int,
    session: AsyncSession = Depends(db_session),
):
    """获取文档信息"""
    document = await session.get(Documents, document_id)
    if not document:
        raise BusinessError("文档不存在")

    # 从MinIO下载文件
    file_content = await minio_service.download_file(document.file_path)
    mime_type = minio_service.MIME_TYPES.get(document.document_type)

    # 处理中文文件名
    encoded_filename = quote(document.filename)

    # 返回流式响应
    return Response(
        content=file_content,
        media_type=mime_type or "application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_filename}",
        }
    )



