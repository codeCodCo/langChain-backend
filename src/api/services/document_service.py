import hashlib
import tempfile
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.ext.asyncio.session import AsyncSession
from sqlmodel import select

from src.core.db.minio_client import MinIOService, UploadResult
from src.api.models.db.documents import Documents
from src.api.models.db.text_block import TextBlocks
from src.api.models.enums import DocumentBizType
from src.api.models.response import BusinessError
from src.api.services.ocr.paddle_service import get_paddle_ocr_client
from src.api.services.converter import get_gotenberg_service, GotenbergError
from src.core.config.logger import logger


class DocumentService:
    """
    文档服务

    负责文档上传、OCR 解析、文本块存储
    """

    def __init__(self, db: AsyncSession, minio: MinIOService):
        self._db = db
        self._minio = minio
        self._ocr_client = get_paddle_ocr_client()

    async def upload_document(
        self,
        file: UploadFile,
        folder: str,
        document_biz_type: str,
    ) -> dict:
        """
        上传合同文档到 MinIO 并解析文本

        支持 PDF、DOCX 格式（DOCX 自动转换为 PDF）

        Args:
            file: 上传的文件
            folder: 存储文件夹
            document_biz_type: 业务类型

        Returns:
            dict: 包含 document_id, filename, file_url, document_type
        """
        # 验证文件类型
        allowed_types = [
            "application/pdf",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/msword",  # .doc
        ]
        if file.content_type not in allowed_types:
            raise BusinessError("仅支持 PDF 和 DOCX 格式")

        # 验证文件大小 (10MB)
        original_content = await file.read()
        if len(original_content) > 10 * 1024 * 1024:
            raise BusinessError("文件大小不能超过 10MB")

        # 计算原始文件哈希（用于去重）
        original_file_hash = hashlib.sha256(original_content).hexdigest()

        # 检查是否已存在（基于原始文件哈希）
        statement = select(Documents).where(
            Documents.file_hash == original_file_hash,
            Documents.document_biz_type == document_biz_type
        )
        existing = (await self._db.execute(statement)).scalar_one_or_none()
        if existing:
            return {
                "document_id": existing.id,
                "filename": existing.filename,
                "file_url": existing.file_path,
                "document_type": existing.document_type,
                "document_biz_type": existing.document_biz_type,
            }

        # DOCX/DOC 转换为 PDF
        original_filename = file.filename or "document"
        is_docx = file.content_type != "application/pdf"
        content = original_content  # 默认使用原始内容（PDF 直接使用）
        converted_filename = original_filename
        original_content_bytes = original_content  # 保存原始内容用于后续存储

        if is_docx:
            try:
                gotenberg = get_gotenberg_service()
                if not await gotenberg.is_available():
                    raise BusinessError("文档转换服务暂不可用，请联系管理员")

                logger.info(f"开始转换 DOCX 文档: {original_filename}")
                content = await gotenberg.convert_to_pdf(original_content, original_filename)
                # 更新文件名扩展名
                converted_filename = Path(original_filename).stem + ".pdf"
                logger.info(f"文档转换完成: {original_filename} -> {converted_filename}")

            except GotenbergError as e:
                logger.error(f"文档转换失败: {e}", exc_info=True)
                raise BusinessError(f"文档转换失败: {str(e)}")

        # 上传到 MinIO（使用转换后的内容）
        upload_result = await self._minio.upload_file(
            file_content=content,
            filename=converted_filename,
            folder=folder,
            content_type="application/pdf",  # 转换后统一为 PDF
            use_date_path=True,
        )

        # 如果是 DOCX，额外保存原始文件（用于生成带批注文档）
        original_path = ""
        if is_docx:
            try:
                original_upload = await self._minio.upload_file(
                    file_content=original_content_bytes,
                    filename=original_filename,
                    folder=folder,
                    content_type=file.content_type or "application/octet-stream",
                    use_date_path=True,
                )
                original_path = original_upload.object_path
                logger.info(f"原始 DOCX 已保存: {original_path}")
            except Exception as e:
                logger.warning(f"保存原始文件失败（不影响主流程）: {e}")

        # 创建文档记录（使用原始文件哈希）
        document = await self._save_document(
            document_biz_type=document_biz_type,
            file_hash=original_file_hash,
            upload_result=upload_result,
            original_format="docx" if is_docx else "pdf",
            original_path=original_path,
        )
        await self._db.commit()
        await self._db.refresh(document)

        # OCR 解析文档
        await self._parse_and_save_text_blocks(document, content)
        await self._db.commit()

        logger.info(f"文档上传成功: document_id={document.id}, object_path={upload_result.object_path}")
        return {
            "document_id": document.id,
            "filename": document.filename,
            "file_url": document.file_path,
            "document_type": document.document_type,
            "document_biz_type": document_biz_type,
        }

    async def _parse_and_save_text_blocks(self, document: Documents, file_content: bytes) -> None:
        """
        解析文档并保存文本块

        Args:
            document: 文档记录
            file_content: 文件二进制内容
        """
        # 创建临时文件供 OCR 解析
        suffix = Path(document.filename).suffix
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp_file:
            tmp_file.write(file_content)
            tmp_path = tmp_file.name

        try:
            # 调用 OCR 解析
            file_type = 1 if suffix.lower() in [".png", ".jpg", ".jpeg"] else 0
            parse_result = self._ocr_client.parse_document(tmp_path, file_type)

            # 提取解析结果
            layout_results = parse_result.get("layout_parse", {}).get("result", {}).get("layoutParsingResults", [])
            total_pages = len(layout_results)

            # 构建完整 markdown 文本
            all_markdown = []
            text_blocks = []
            # 存储每页的 OCR 图像尺寸 {page_number: {width, height}}
            page_ocr_sizes: dict[str, dict] = {}

            for page_idx, page_result in enumerate(layout_results):
                page_number = page_idx + 1
                # 公式识别问题，会重复$$,去除一个$
                page_result["markdown"]["text"] = page_result["markdown"]["text"].replace("$$", "$")
                markdown_text = page_result.get("markdown", {}).get("text", "")
                if markdown_text:
                    all_markdown.append(f"\n--- 第 {page_number} 页 ---\n")
                    all_markdown.append(markdown_text)
                    # TODO 保存识别图片
                    if "images" in page_result["markdown"]:
                        del page_result["markdown"]["images"]
                # outputImages、inputImage也去除 加快后续识别速度
                if "outputImages" in page_result:
                    del page_result["outputImages"]
                if "inputImage" in page_result:
                    del page_result["inputImage"]

                # 从 prunedResult 提取文本块
                pruned_result = page_result.get("prunedResult", {})
                parsing_res_list = pruned_result.get("parsing_res_list", [])

                # 保存 OCR 图像尺寸（用于前端坐标转换）
                ocr_width = pruned_result.get("width", 0)
                ocr_height = pruned_result.get("height", 0)
                if ocr_width and ocr_height:
                    page_ocr_sizes[str(page_number)] = {
                        "width": ocr_width,
                        "height": ocr_height,
                    }
                    logger.debug(f"OCR 图像尺寸: page={page_number}, {ocr_width}x{ocr_height}")

                for para_idx, item in enumerate(parsing_res_list):
                    block_content = item.get("block_content", "")
                    block_label = item.get("block_label", "text")
                    block_order = item.get("block_order", 0)

                    if not block_content.strip():
                        continue

                    # 提取边界框
                    bbox = item.get("block_bbox", {})
                    if not bbox:
                        bbox = {"x": 0, "y": 0, "width": 0, "height": 0}

                    text_block = TextBlocks(
                        document_id=document.id,
                        block_id=f"doc_{document.id}_p{page_number}_b{para_idx}",
                        page_number=page_number,
                        paragraph_index=para_idx,
                        line_index=block_order,
                        content=block_content,
                        block_type=block_label,
                        bbox=bbox,
                    )
                    text_blocks.append(text_block)

            # 批量保存文本块
            if text_blocks:
                self._db.add_all(text_blocks)

            # 更新文档记录（包含 OCR 图像尺寸）
            document.total_pages = total_pages
            document.raw_markdown = "\n".join(all_markdown)
            document.meta_data = {
                **document.meta_data,
                "page_ocr_sizes": page_ocr_sizes,
            }
            self._db.add(document)

            logger.info(
                f"OCR 解析完成: document_id={document.id}, "
                f"pages={total_pages}, blocks={len(text_blocks)}"
            )

        except Exception as e:
            logger.error(f"OCR 解析失败: document_id={document.id}, error={e}", exc_info=True)
            # 解析失败不影响文档上传，只记录错误
            document.total_pages = 0
            document.raw_markdown = ""
            self._db.add(document)

        finally:
            # 清理临时文件
            Path(tmp_path).unlink(missing_ok=True)

    async def _save_document(
        self,
        document_biz_type: str,
        file_hash: str,
        upload_result: UploadResult,
        original_format: str = "pdf",
        original_path: str = "",
    ) -> Documents:
        """
        保存文档记录

        Args:
            document_biz_type: 业务类型
            file_hash: 文件哈希
            upload_result: 上传结果
            original_format: 原始格式 (pdf/docx)
            original_path: 原始文件路径（DOCX 时保存）
        """
        # 保存文件名（不含扩展名）
        filename_without_ext = Path(upload_result.original_filename).stem
        document = Documents(
            filename=filename_without_ext,
            file_path=upload_result.file_url,
            file_hash=file_hash,
            file_size=upload_result.file_size,
            document_type=upload_result.document_type,
            document_biz_type=document_biz_type,
            original_format=original_format,
            original_path=original_path,
            total_pages=0,
            raw_markdown="",
        )
        self._db.add(document)
        return document

