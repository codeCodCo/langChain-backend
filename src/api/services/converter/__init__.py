"""
文档转换服务模块

支持将 DOC/DOCX 等 Office 文档转换为 PDF
"""

from src.api.services.converter.gotenberg_service import (
    GotenbergService,
    GotenbergError,
    get_gotenberg_service,
)

__all__ = [
    "GotenbergService",
    "GotenbergError",
    "get_gotenberg_service",
]
