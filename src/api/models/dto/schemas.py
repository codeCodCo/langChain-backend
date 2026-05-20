"""
Pydantic Schemas for API Request/Response

用于 API 请求和响应的 Pydantic 模型（非数据库模型）
"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from src.api.models.enums.enums import (
    IssueLevelLiteral,
    ReviewDimensionLiteral,
    ReviewStatusLiteral,
)


class AnchorPosition(BaseModel):
    """原文锚点位置"""

    page_number: int = Field(..., description="页码")
    paragraph_index: int = Field(..., description="段落索引")
    line_index: Optional[int] = Field(None, description="行索引")
    text_snippet: str = Field(..., description="文本片段（前后20字符）")
    start_offset: int = Field(..., description="片段起始偏移量")
    end_offset: int = Field(..., description="片段结束偏移量")


# ==================== Agent ToolStrategy 模型 ====================


class AgentReviewIssue(BaseModel):
    """Agent 审查问题（用于 ToolStrategy 结构化输出）- 简化版，无嵌套"""

    issue_id: str = Field(description="问题ID，格式：risk_001")
    title: str = Field(description="问题标题")
    dimension: str = Field(description="审查维度：textual/legality/subject/project/cost")
    level: str = Field(description="风险等级：high/medium/low")
    original_text: str = Field(description="原文内容（必须精确匹配）")
    description: str = Field(description="问题描述")
    suggestion: str = Field(description="修改建议")
    legal_basis: Optional[str] = Field(default="", description="法律依据")
    # 展平 anchor 字段，减少嵌套复杂度
    page_number: int = Field(description="页码（第几页，从1开始）", ge=1)
    paragraph_index: int = Field(description="段落索引（第几行，从0开始）", ge=0)

    @field_validator('dimension')
    @classmethod
    def validate_dimension(cls, v):
        valid = ['textual', 'legality', 'subject', 'project', 'cost']
        if v not in valid:
            raise ValueError(f'dimension 必须是 {valid} 之一')
        return v

    @field_validator('level')
    @classmethod
    def validate_level(cls, v):
        valid = ['high', 'medium', 'low']
        if v not in valid:
            raise ValueError(f'level 必须是 {valid} 之一')
        return v


class AgentReviewResult(BaseModel):
    """Agent 合同审查结果（用于 ToolStrategy 结构化输出）"""

    # 兼容某些 LLM 返回的 properties 包装格式
    properties: Optional[dict] = Field(
        default=None,
        description="兼容 properties 包装格式（某些 LLM 会使用此格式）"
    )
    issues: list[AgentReviewIssue] = Field(
        default_factory=list,
        description="发现的问题列表（必须包含所有发现的问题）"
    )
    summary: str = Field(default="", description="审查总结")

    def model_post_init(self, __context__):
        """处理 properties 包装格式和 issues 字典列表"""
        # 1. 处理 properties 包装格式
        if self.properties and isinstance(self.properties, dict):
            if "issues" in self.properties:
                issues_data = self.properties["issues"]
                self.issues = [
                    self._parse_issue(issue) for issue in issues_data
                ]
            if "summary" in self.properties:
                self.summary = self.properties["summary"]

        # 2. 确保 issues 中的字典被转换为 AgentReviewIssue 对象
        if self.issues:
            self.issues = [
                self._parse_issue(issue) if isinstance(issue, dict) else issue
                for issue in self.issues
            ]

    def _parse_issue(self, issue_data: dict) -> AgentReviewIssue:
        """解析单个问题数据，处理嵌套的 anchor 格式"""
        # 如果有嵌套的 anchor，展平到顶层
        # if "anchor" in issue_data and isinstance(issue_data["anchor"], dict):
        #     anchor = issue_data["anchor"]
        #     issue_data = {
        #         **issue_data,
        #         "page_number": anchor.get("page_number", 1)
        #     }
        #     del issue_data["anchor"]
        return AgentReviewIssue(**issue_data)


class TextBlockBase(BaseModel):
    """文本块基础模型"""

    block_id: str = Field(..., description="块唯一标识")
    content: str = Field(..., description="文本内容")
    page_number: int = Field(..., description="页码（从1开始）")
    paragraph_index: int = Field(..., description="段落索引")
    line_index: int = Field(default=0, description="行索引")
    block_type: str = Field(default="text", description="块类型")

# ==================== API 请求/响应模型 ====================

class ReviewStartRequest(BaseModel):
    """发起审查请求（基于已上传文档）"""
    document_id: int = Field(..., description="已上传文档ID")
    dimensions: Optional[list[str]] = Field(
        default=None,
        description="审查维度列表，为空则使用默认维度"
    )
    review_depth: str = Field(
        default="standard",
        description="审查深度: basic/standard/deep"
    )
    contract_type: Optional[str] = Field(
        default=None,
        description="合同类型: general_contracting/subcontracting/labor/lease/purchasing"
    )
    role: Optional[str] = Field("甲方", description="角色: 甲方/乙方")
    enable_thinking: bool = Field(
        default=False,
        description="是否启用深度思考模式"
    )
    llm_config_id: Optional[int] = Field(
        default=None,
        description="LLM模型配置ID，为空则使用默认模型"
    )

class PlanReviewStartRequest(BaseModel):
    """发起方案审查请求（基于已上传文档）"""
    document_id: int = Field(..., description="已上传文档ID")
    dimensions: Optional[list[str]] = Field(
        default=None,
        description="审查维度列表，为空则使用默认维度"
    )
    review_depth: str = Field(
        default="standard",
        description="审查深度: basic/standard/deep"
    )
    project_type: Optional[str] = Field(
        ...,
        description="项目分类"
    )
    plan_category: Optional[str] = Field(
        ...,
        description="方案分类"
    )
    plan_type: Optional[str] = Field(
        ...,
        description="方案类型"
    )
    enable_thinking: bool = Field(
        default=False,
        description="是否启用深度思考模式"
    )
    llm_config_id: Optional[int] = Field(
        default=None,
        description="LLM模型配置ID，为空则使用默认模型"
    )


# ==================== 请求模型 ====================


class DocumentUploadOptions(BaseModel):
    """文档上传选项"""

    extract_images: bool = Field(default=False, description="是否提取图片")


class ReviewExportRequest(BaseModel):
    """导出审查报告请求"""

    format: str = Field(default="pdf", description="导出格式: pdf/docx")
    include_suggestions: bool = Field(default=True, description="是否包含修改建议")
    include_legal_basis: bool = Field(default=True, description="是否包含法律依据")


# ==================== 响应模型 ====================


class DocumentUploadResponse(BaseModel):
    """文档上传响应"""

    document_id: int = Field(..., description="文档ID")
    filename: str = Field(..., description="原始文件名")
    document_type: str = Field(..., description="文档类型")
    file_size: int = Field(..., description="文件大小（字节）")
    file_hash: str = Field(..., description="文件哈希值")
    upload_time: datetime = Field(..., description="上传时间")


class DocumentInfoResponse(BaseModel):
    """文档信息响应"""

    document_id: int = Field(..., description="文档ID")
    filename: str = Field(..., description="原始文件名")
    document_type: str = Field(..., description="文档类型")
    total_pages: int = Field(..., description="总页数")
    file_size: int = Field(..., description="文件大小（字节）")
    created_at: datetime = Field(..., description="创建时间")


class ReviewStartResponse(BaseModel):
    """发起审查响应"""

    review_id: str = Field(..., description="审查任务ID")
    document_id: int = Field(..., description="文档ID")
    status: ReviewStatusLiteral = Field(..., description="任务状态")
    dimensions: list[ReviewDimensionLiteral] = Field(..., description="审查维度列表")
    sse_url: str = Field(..., description="SSE流式接口URL")


class IssueResponse(BaseModel):
    """问题响应"""

    issue_id: str = Field(..., description="问题唯一标识")
    dimension: ReviewDimensionLiteral = Field(..., description="审查维度")
    level: IssueLevelLiteral = Field(..., description="问题级别")
    title: str = Field(..., description="问题标题")
    description: str = Field(..., description="问题描述")
    original_text: str = Field(..., description="原文内容")
    suggestion: Optional[str] = Field(None, description="修改建议")
    legal_basis: Optional[str] = Field(None, description="法律依据")
    anchor: AnchorPosition = Field(..., description="原文锚点")


class DimensionResultResponse(BaseModel):
    """单个维度审查结果响应"""

    dimension: ReviewDimensionLiteral = Field(..., description="审查维度")
    status: str = Field(..., description="审查状态")
    issue_count: int = Field(default=0, description="问题数量")
    summary: Optional[str] = Field(None, description="维度总结")
    issues: list[IssueResponse] = Field(default_factory=list, description="问题列表")


class ReviewResultResponse(BaseModel):
    """审查结果响应"""

    review_id: str = Field(..., description="审查任务ID")
    document_id: int = Field(..., description="文档ID")
    status: ReviewStatusLiteral = Field(..., description="任务状态")
    dimensions: dict[ReviewDimensionLiteral, DimensionResultResponse] = Field(
        default_factory=dict, description="各维度审查结果"
    )
    issues: list[IssueResponse] = Field(default_factory=list, description="所有问题列表")
    total_issues: int = Field(default=0, description="问题总数")
    critical_count: int = Field(default=0, description="严重问题数")
    warning_count: int = Field(default=0, description="警告问题数")
    info_count: int = Field(default=0, description="提示数")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")


class ReviewExportResponse(BaseModel):
    """审查报告导出响应"""

    download_url: str = Field(..., description="下载URL")
    filename: str = Field(..., description="文件名")
    format: str = Field(..., description="文件格式")
    expires_at: Optional[datetime] = Field(None, description="下载链接过期时间")


# ==================== 分页模型 ====================


class PaginationParams(BaseModel):
    """分页参数"""

    page: int = Field(default=1, ge=1, description="页码")
    page_size: int = Field(default=20, ge=1, le=100, description="每页数量")


class PaginatedResponse(BaseModel):
    """分页响应基类"""

    total: int = Field(..., description="总数")
    page: int = Field(..., description="当前页码")
    page_size: int = Field(..., description="每页数量")
    total_pages: int = Field(..., description="总页数")
