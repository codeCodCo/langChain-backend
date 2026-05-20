"""
多 Agent 协同审查数据模型

用于 LangGraph 多子 Agent 协同架构的结构化输出
"""

from typing import Optional
from enum import Enum
from pydantic import BaseModel, Field


# ==================== 枚举定义 ====================

class CheckStatus(str, Enum):
    """检查状态"""
    PASS = "pass"
    WARNING = "warning"
    FAIL = "fail"


class RiskLevel(str, Enum):
    """风险等级"""
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class RiskDimension(str, Enum):
    """风险维度"""
    TEXTUAL = "textual"
    LEGALITY = "legality"
    SUBJECT = "subject"
    PROJECT = "project"
    COST = "cost"


class ComplianceCategory(str, Enum):
    """合规类别"""
    STATUTORY = "statutory"      # 法定要求
    INDUSTRY = "industry"        # 行业规范
    COMPANY = "company"          # 公司政策


# ==================== 初审结果 ====================

class FormatIssue(BaseModel):
    """格式问题"""
    issue_type: str = Field(description="问题类型: encoding/format/completeness")
    description: str = Field(description="问题描述")
    location: str = Field(default="", description="问题位置")


class InitialCheckResult(BaseModel):
    """初审结果"""
    status: CheckStatus = Field(default=CheckStatus.PASS, description="检查状态")
    is_complete: bool = Field(default=True, description="合同是否完整")
    page_count: int = Field(default=0, description="页数")
    format_issues: list[FormatIssue] = Field(default_factory=list, description="格式问题列表")
    missing_sections: list[str] = Field(default_factory=list, description="缺失章节")
    summary: str = Field(default="", description="初审总结")


# ==================== 关键要素提取 ====================

class Party(BaseModel):
    """当事人信息"""
    name: str = Field(default="", description="名称")
    role: str = Field(default="", description="角色: 甲方/乙方/丙方")
    credit_code: Optional[str] = Field(default=None, description="统一社会信用代码")
    legal_representative: Optional[str] = Field(default=None, description="法定代表人")


class PaymentStage(BaseModel):
    """付款阶段"""
    stage_name: str = Field(default="", description="阶段名称")
    amount: Optional[float] = Field(default=None, description="金额")
    percentage: Optional[float] = Field(default=None, description="百分比")
    due_date: Optional[str] = Field(default=None, description="付款时间")


class PaymentTerms(BaseModel):
    """付款条款"""
    total_amount: Optional[float] = Field(default=None, description="总金额")
    currency: str = Field(default="CNY", description="币种")
    payment_stages: list[PaymentStage] = Field(default_factory=list, description="付款阶段")
    payment_method: Optional[str] = Field(default=None, description="付款方式")


class ProjectScope(BaseModel):
    """项目范围"""
    project_name: str = Field(default="", description="项目名称")
    location: Optional[str] = Field(default=None, description="项目地点")
    scope_description: str = Field(default="", description="范围描述")
    start_date: Optional[str] = Field(default=None, description="开工日期")
    end_date: Optional[str] = Field(default=None, description="竣工日期")


class KeyElementsResult(BaseModel):
    """关键要素提取结果"""
    parties: list[Party] = Field(default_factory=list, description="当事人")
    contract_number: Optional[str] = Field(default=None, description="合同编号")
    signing_date: Optional[str] = Field(default=None, description="签订日期")
    project_scope: Optional[ProjectScope] = Field(default=None, description="项目范围")
    payment_terms: Optional[PaymentTerms] = Field(default=None, description="付款条款")
    quality_standard: Optional[str] = Field(default=None, description="质量标准")
    warranty_period: Optional[str] = Field(default=None, description="保修期")
    dispute_resolution: Optional[str] = Field(default=None, description="争议解决方式")


# ==================== 风险评估 ====================

class RiskItem(BaseModel):
    """风险项"""
    risk_id: str = Field(description="风险ID")
    dimension: str = Field(description="风险维度")
    level: str = Field(description="风险等级")
    title: str = Field(description="风险标题")
    description: str = Field(description="风险描述")
    original_text: str = Field(default="", description="原文引用")
    suggestion: str = Field(description="修改建议")
    legal_basis: Optional[str] = Field(default=None, description="法律依据")
    page_number: int = Field(default=1, description="页码")
    paragraph_index: int = Field(default=0, description="段落索引")


class RiskAssessmentResult(BaseModel):
    """风险评估结果"""
    risks: list[RiskItem] = Field(default_factory=list, description="风险列表")
    high_count: int = Field(default=0, description="高风险数量")
    medium_count: int = Field(default=0, description="中风险数量")
    low_count: int = Field(default=0, description="低风险数量")
    overall_risk_level: RiskLevel = Field(default=RiskLevel.LOW, description="整体风险等级")
    summary: str = Field(default="", description="风险评估总结")


# ==================== 合规检查 ====================

class ComplianceItem(BaseModel):
    """合规项"""
    item_id: str = Field(description="合规项ID")
    category: ComplianceCategory = Field(description="合规类别")
    regulation_name: str = Field(description="法规/政策名称")
    requirement: str = Field(description="合规要求")
    status: CheckStatus = Field(description="合规状态")
    evidence: Optional[str] = Field(default=None, description="合规证据")
    gap: Optional[str] = Field(default=None, description="合规差距")


class ComplianceCheckResult(BaseModel):
    """合规检查结果"""
    items: list[ComplianceItem] = Field(default_factory=list, description="合规项列表")
    compliant_count: int = Field(default=0, description="合规项数量")
    non_compliant_count: int = Field(default=0, description="不合规项数量")
    warning_count: int = Field(default=0, description="警告项数量")
    summary: str = Field(default="", description="合规检查总结")


# ==================== 最终报告 ====================

class FinalReviewReport(BaseModel):
    """最终审查报告"""
    # 基本信息
    contract_id: str = Field(default="", description="合同ID")
    review_time: str = Field(default="", description="审查时间")

    # 各子 Agent 结果汇总
    initial_check: Optional[InitialCheckResult] = Field(default=None, description="初审结果")
    key_elements: Optional[KeyElementsResult] = Field(default=None, description="关键要素")
    risk_assessment: Optional[RiskAssessmentResult] = Field(default=None, description="风险评估")
    compliance_check: Optional[ComplianceCheckResult] = Field(default=None, description="合规检查")

    # 汇总统计
    total_issues: int = Field(default=0, description="总问题数")
    high_risk_count: int = Field(default=0, description="高风险数")
    medium_risk_count: int = Field(default=0, description="中风险数")
    low_risk_count: int = Field(default=0, description="低风险数")

    # 结论
    recommendation: str = Field(default="", description="审查建议: pass/conditional_pass/reject")
    summary: str = Field(default="", description="审查总结")


# ==================== 子 Agent 执行状态 ====================

class SubAgentStatus(str, Enum):
    """子 Agent 执行状态"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class SubAgentProgress(BaseModel):
    """子 Agent 执行进度"""
    agent_name: str = Field(description="Agent 名称")
    status: SubAgentStatus = Field(default=SubAgentStatus.PENDING, description="执行状态")
    start_time: Optional[str] = Field(default=None, description="开始时间")
    end_time: Optional[str] = Field(default=None, description="结束时间")
    message: str = Field(default="", description="当前消息")
    error: Optional[str] = Field(default=None, description="错误信息")
