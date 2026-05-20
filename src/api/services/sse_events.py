"""
SSE 事件工具

用于合同审查的 SSE 流式输出
"""

import json
from typing import Any


class SSEEventType:
    """SSE 事件类型常量"""
    # 流程事件
    ERROR = "ERROR"                             # error
    STARTED = "started"                         # 审查开始
    THINKING = "think"                          # 思考内容
    ANSWER = "answer"                           # 回答内容
    TOOL_CALL = "tool_call"                     # 工具调用
    TOOL_RESULT = "tool_result"                 # 工具结果
    THINKING_CHUNK = "thinking_chunk"           # 思考内容流式片段
    COMPLETED = "completed"                     # completed
    RISK_DETECTED = "risk_detected"             # 发现问题
    REVIEW_FAILED = "review_failed"             # 审查失败

    # 结束标记
    DONE = "done"


def format_sse_event(event: str, data: Any) -> str:
    """
    格式化 SSE 事件

    参照项目现有 agent_service.py 的实现方式

    Args:
        event: 事件类型
        data: 事件数据（任意可JSON序列化的对象）

    Returns:
        str: JSON 格式的事件字符串
    """
    return json.dumps({"event": event, "data": data}, ensure_ascii=False, default=str)


class SSEEventData:
    """SSE 事件数据构建器"""

    @staticmethod
    def review_started(
        review_task_id: int,
        document_id: int,
        filename: str,
        dimensions: list[str],
    ) -> dict:
        """审查开始事件数据"""
        return {
            "review_task_id": review_task_id,
            "document_id": document_id,
            "filename": filename,
            "dimensions": dimensions,
        }

    @staticmethod
    def document_parsed(
        total_pages: int,
        total_blocks: int,
        parse_time_ms: int,
    ) -> dict:
        """文档解析完成事件数据"""
        return {
            "total_pages": total_pages,
            "total_blocks": total_blocks,
            "parse_time_ms": parse_time_ms,
        }

    @staticmethod
    def document_structure(
        document_id: int,
        filename: str,
        total_pages: int,
        total_blocks: int,
        page_structure: list[dict] | None = None,
    ) -> dict:
        """
        文档结构事件数据

        Args:
            document_id: 文档ID
            filename: 文件名
            total_pages: 总页数
            total_blocks: 总文本块数
            page_structure: 页面结构信息（每页的文本块统计）

        Returns:
            dict: 文档结构数据
        """
        return {
            "document_id": document_id,
            "filename": filename,
            "total_pages": total_pages,
            "total_blocks": total_blocks,
            "page_structure": page_structure or [],
        }

    @staticmethod
    def dimension_started(dimension: str, description: str) -> dict:
        """维度审查开始事件数据"""
        return {
            "dimension": dimension,
            "description": description,
        }

    @staticmethod
    def issue_found(issue: dict, progress: int) -> dict:
        """发现问题事件数据"""
        return {
            "issue": issue,
            "progress": progress,
        }

    @staticmethod
    def dimension_completed(
        dimension: str,
        issue_count: int,
        summary: str,
    ) -> dict:
        """维度审查完成事件数据"""
        return {
            "dimension": dimension,
            "issue_count": issue_count,
            "summary": summary,
        }

    @staticmethod
    def review_completed(
        review_task_id: int,
        total_issues: int,
        high_count: int,
        medium_count: int,
        low_count: int,
        overall_summary: str = "",
    ) -> dict:
        """整体审查完成事件数据"""
        return {
            "review_task_id": review_task_id,
            "total_issues": total_issues,
            "high_count": high_count,
            "medium_count": medium_count,
            "low_count": low_count,
            "overall_summary": overall_summary,
        }

    @staticmethod
    def review_failed(error: str, detail: str = "") -> dict:
        """审查失败事件数据"""
        return {
            "error": error,
            "detail": detail,
        }


