"""
文档服务模块

提供文档生成和批注功能
"""

from src.api.services.document.docx_generator import docx_generator, DocxGenerator
from src.api.services.document.pdf_annotator import pdf_annotator, PDFAnnotator

__all__ = [
    "docx_generator",
    "DocxGenerator",
    "pdf_annotator",
    "PDFAnnotator",
]
