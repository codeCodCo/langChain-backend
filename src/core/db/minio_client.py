"""
MinIO 存储服务

提供文件上传、下载、删除等功能
支持异步操作，避免阻塞事件循环
"""

import asyncio
import hashlib
import io
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from functools import lru_cache

from minio import Minio
from minio.error import S3Error

from src.api.models.response import BusinessError
from src.core.config import settings
from src.core.config.logger import logger


@dataclass
class UploadResult:
    """上传结果"""
    object_path: str          # MinIO 对象路径
    file_url: str             # 访问 URL
    file_size: int            # 文件大小
    file_hash: str            # SHA256 哈希
    mime_type: str            # MIME 类型
    document_type: str        # 附件 类型
    original_filename: str    # 原始文件名


class MinIOService:
    """MinIO 存储服务"""

    _instance: Optional["MinIOService"] = None
    _client: Optional[Minio] = None

    # MIME 类型映射
    MIME_TYPES = {
        ".txt": "text/plain",
        ".pdf": "application/pdf",
        ".doc": "application/msword",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".xls": "application/vnd.ms-excel",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".ppt": "application/vnd.ms-powerpoint",
        ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".svg": "image/svg+xml",
        ".json": "application/json",
        ".xml": "application/xml",
        ".zip": "application/zip",
        ".csv": "text/csv",
        ".md": "text/markdown",
    }

    def __new__(cls):
        """单例模式"""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        """初始化 MinIO 客户端"""
        if self._client is None:
            # 解析端点，移除协议前缀
            endpoint = settings.MINIO_ENDPOINT.replace("http://", "").replace("https://", "")

            self._client = Minio(
                endpoint,
                access_key=settings.MINIO_ACCESS_KEY,
                secret_key=settings.MINIO_SECRET_KEY,
                secure=settings.MINIO_SECURE,
            )
            self._bucket_name = settings.MINIO_BUCKET_NAME
            self._base_url = settings.MINIO_BASE_URL
            self._ensure_bucket_exists()
            logger.info(
                "MinIO 客户端初始化完成",
                extra={"endpoint": settings.MINIO_ENDPOINT, "bucket": self._bucket_name}
            )

    def _ensure_bucket_exists(self) -> None:
        """确保存储桶存在"""
        try:
            if not self._client.bucket_exists(self._bucket_name):
                self._client.make_bucket(self._bucket_name)
                logger.info(f"创建存储桶: {self._bucket_name}")
            else:
                logger.debug(f"存储桶已存在: {self._bucket_name}")
        except S3Error as e:
            logger.error(f"检查/创建存储桶失败: {e}")
            raise

    def _generate_object_path(
        self,
        filename: str,
        folder: str = "contracts",
        use_date_path: bool = True,
    ) -> str:
        """
        生成对象存储路径

        Args:
            filename: 文件名
            folder: 存储文件夹
            use_date_path: 是否使用日期路径 (YYYY/MM/DD/)

        Returns:
            str: 对象路径
        """
        if use_date_path:
            # 按日期组织目录，便于管理和清理
            date_dir = datetime.now().strftime("%Y/%m/%d")
            return f"{folder}/{date_dir}/{filename}"
        return f"{folder}/{filename}"

    @staticmethod
    def generate_filename(original_filename: str) -> str:
        """
        生成唯一文件名

        Args:
            original_filename: 原始文件名

        Returns:
            str: 唯一文件名
        """
        ext = Path(original_filename).suffix
        unique_id = uuid.uuid4().hex[:12]
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        return f"{timestamp}_{unique_id}{ext}"

    @staticmethod
    def calculate_hash(content: bytes) -> str:
        """
        计算文件 SHA256 哈希

        Args:
            content: 文件内容

        Returns:
            str: 哈希值
        """
        return hashlib.sha256(content).hexdigest()

    def get_mime_type(self, filename: str) -> str:
        """
        根据文件名获取 MIME 类型

        Args:
            filename: 文件名

        Returns:
            str: MIME 类型
        """
        ext = Path(filename).suffix.lower()
        return self.MIME_TYPES.get(ext, "application/octet-stream")

    def get_public_url(self, object_path: str) -> str:
        """
        获取公开访问 URL

        Args:
            object_path: 对象路径

        Returns:
            str: 相对路径 URL
        """
        # return f"{self._base_url}/{self._bucket_name}/{object_path}"
        return f"{object_path}"

    async def upload_file(
        self,
        file_content: bytes,
        filename: str,
        folder: str = "contracts",
        content_type: Optional[str] = None,
        use_date_path: bool = True,
    ) -> UploadResult:
        """
        上传文件到 MinIO

        Args:
            file_content: 文件内容（字节）
            filename: 文件名
            folder: 存储文件夹
            content_type: 内容类型（可选，自动检测）
            use_date_path: 是否使用日期路径

        Returns:
            UploadResult: 上传结果
        """
        # 计算哈希和大小
        file_size = len(file_content)
        file_hash = self.calculate_hash(file_content)

        # 检测 MIME 类型
        ext = Path(filename).suffix.lower()
        if content_type is None:
            content_type = self.get_mime_type(filename)

        # 生成唯一文件名和路径
        unique_filename = self.generate_filename(filename)
        object_path = self._generate_object_path(unique_filename, folder, use_date_path)

        try:
            # 使用 asyncio.to_thread 包装同步操作，避免阻塞事件循环
            await asyncio.to_thread(
                self._client.put_object,
                self._bucket_name,
                object_path,
                io.BytesIO(file_content),
                file_size,
                content_type=content_type,
            )

            file_url = self.get_public_url(object_path)

            logger.info(
                "文件上传成功",
                extra={
                    "object_path": object_path,
                    "bucket": self._bucket_name,
                    "size": file_size,
                    "mime_type": content_type,
                }
            )

            return UploadResult(
                object_path=object_path,
                file_url=file_url,
                file_size=file_size,
                file_hash=file_hash,
                mime_type=content_type,
                document_type=ext,
                original_filename=filename,
            )

        except S3Error as e:
            logger.error(
                "文件上传失败",
                extra={"filename": filename, "error": str(e)}
            )
            raise

    async def upload_file_from_path(
        self,
        file_path: str | Path,
        folder: str = "contracts",
        use_date_path: bool = True,
    ) -> UploadResult:
        """
        从本地路径上传文件

        Args:
            file_path: 本地文件路径
            folder: 存储文件夹
            use_date_path: 是否使用日期路径

        Returns:
            UploadResult: 上传结果
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")

        # 读取文件内容
        with open(file_path, "rb") as f:
            file_content = f.read()

        return await self.upload_file(
            file_content=file_content,
            filename=file_path.name,
            folder=folder,
            use_date_path=use_date_path,
        )

    async def download_file(self, object_path: str) -> bytes:
        """
        下载文件

        Args:
            object_path: 对象路径（如 contracts/2024/01/15/xxx.pdf）

        Returns:
            bytes: 文件内容
        """
        try:
            # 验证是否存在
            exists = await self.file_exists(object_path)
            if not exists:
                raise BusinessError(detail = "文件不存在")

            # 使用 asyncio.to_thread 包装同步操作
            response = await asyncio.to_thread(
                self._client.get_object,
                self._bucket_name,
                object_path,
            )

            content = response.read()
            response.close()
            response.release_conn()

            logger.info(
                "文件下载成功",
                extra={"object_path": object_path, "size": len(content)}
            )

            return content

        except S3Error as e:
            logger.error(
                "文件下载失败",
                extra={"object_path": object_path, "error": str(e)}
            )
            raise

    async def delete_file(self, object_path: str) -> bool:
        """
        删除文件

        Args:
            object_path: 对象路径

        Returns:
            bool: 是否删除成功
        """
        try:
            await asyncio.to_thread(
                self._client.remove_object,
                self._bucket_name,
                object_path,
            )

            logger.info("文件删除成功", extra={"object_path": object_path})
            return True

        except S3Error as e:
            logger.error(
                "文件删除失败",
                extra={"object_path": object_path, "error": str(e)}
            )
            return False

    async def file_exists(self, object_path: str) -> bool:
        """
        检查文件是否存在

        Args:
            object_path: 对象路径

        Returns:
            bool: 是否存在
        """
        try:
            await asyncio.to_thread(
                self._client.stat_object,
                self._bucket_name,
                object_path,
            )
            return True
        except S3Error:
            return False

    def get_presigned_url(
        self,
        object_path: str,
        expires: timedelta = timedelta(hours=1),
    ) -> str:
        """
        获取预签名 URL

        Args:
            object_path: 对象路径
            expires: 过期时间

        Returns:
            str: 预签名 URL
        """
        try:
            url = self._client.presigned_get_object(
                bucket_name=self._bucket_name,
                object_name=object_path,
                expires=expires,
            )
            return url

        except S3Error as e:
            logger.error(
                "获取预签名 URL 失败",
                extra={"object_path": object_path, "error": str(e)}
            )
            raise


@lru_cache
def get_minio_service() -> MinIOService:
    """获取 MinIO 服务实例"""
    return MinIOService()


minio_service = get_minio_service()


