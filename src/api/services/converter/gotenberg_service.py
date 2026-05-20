"""
Gotenberg 文档转换服务

通过 Gotenberg API 将 DOC/DOCX 文档转换为 PDF
Gotenberg 是基于 LibreOffice 的 Docker 化文档转换服务
"""

import tempfile
from pathlib import Path
from typing import Optional

import httpx

from src.core.config import settings
from src.core.config.logger import logger


class GotenbergError(Exception):
    """Gotenberg 转换异常"""
    pass


class GotenbergService:
    """
    Gotenberg 文档转换服务

    支持将 Office 文档（DOC、DOCX、ODT 等）转换为 PDF
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        timeout: int = 60
    ):
        """
        初始化 Gotenberg 服务

        Args:
            base_url: Gotenberg 服务地址，默认从配置读取
            timeout: 请求超时时间（秒）
        """
        self.base_url = base_url or settings.gotenberg_api_url.rstrip("/")
        self.timeout = timeout

    async def convert_to_pdf(
        self,
        file_content: bytes,
        filename: str,
        output_path: Optional[str] = None
    ) -> bytes:
        """
        将文档转换为 PDF

        Args:
            file_content: 文件二进制内容
            filename: 原始文件名（用于判断文件类型）
            output_path: 输出路径（可选，用于调试）

        Returns:
            PDF 文件二进制内容

        Raises:
            GotenbergError: 转换失败
        """
        logger.info(f"开始转换文档: {filename}")

        # 构建请求
        files = {
            "files": (filename, file_content),
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/forms/libreoffice/convert",
                    files=files,
                )

                if response.status_code != 200:
                    error_msg = f"Gotenberg 转换失败: {response.status_code} - {response.text}"
                    logger.error(error_msg)
                    raise GotenbergError(error_msg)

                pdf_content = response.content
                logger.info(f"文档转换成功: {filename}, 大小: {len(pdf_content)} bytes")

                # 可选：保存到文件
                if output_path:
                    Path(output_path).write_bytes(pdf_content)
                    logger.debug(f"PDF 已保存到: {output_path}")

                return pdf_content

        except httpx.TimeoutException:
            error_msg = f"Gotenberg 请求超时 (超过 {self.timeout} 秒)"
            logger.error(error_msg)
            raise GotenbergError(error_msg)
        except httpx.RequestException as e:
            error_msg = f"Gotenberg 请求异常: {str(e)}"
            logger.error(error_msg)
            raise GotenbergError(error_msg)

    async def convert_file_to_pdf(self, file_path: str) -> bytes:
        """
        将本地文件转换为 PDF

        Args:
            file_path: 本地文件路径

        Returns:
            PDF 文件二进制内容
        """
        path = Path(file_path)
        if not path.exists():
            raise GotenbergError(f"文件不存在: {file_path}")

        file_content = path.read_bytes()
        return await self.convert_to_pdf(file_content, path.name)

    async def is_available(self) -> bool:
        """
        检查 Gotenberg 服务是否可用

        Returns:
            服务是否可用
        """
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                response = await client.get(f"{self.base_url}/health")
                return response.status_code == 200
        except Exception as e:
            logger.warning(f"Gotenberg 服务不可用: {e}")
            return False


# 创建全局服务实例
_gotenberg_service: Optional[GotenbergService] = None


def get_gotenberg_service() -> GotenbergService:
    """获取全局 Gotenberg 服务实例"""
    global _gotenberg_service
    if _gotenberg_service is None:
        _gotenberg_service = GotenbergService()
    return _gotenberg_service
