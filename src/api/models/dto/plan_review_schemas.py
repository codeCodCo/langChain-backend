"""
施工方案审查数据模型

用于施工方案 AI Agent 审查的结构化输出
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


# ==================== 初审结果 ====================

class FormatIssue(BaseModel):
    """格式问题"""
    issue_type: str = Field(description="问题类型: encoding/format/completeness")
    description: str = Field(description="问题描述")
    location: str = Field(default="", description="问题位置")


class PlanInitialCheckResult(BaseModel):
    """施工方案初审结果"""
    status: CheckStatus = Field(default=CheckStatus.PASS, description="检查状态")
    is_complete: bool = Field(default=True, description="方案是否完整")
    page_count: int = Field(default=0, description="页数")
    plan_category: str = Field(default="", description="方案分类: foundation_pit/formwork_system")
    plan_type: str = Field(default="", description="方案类型: major_hazard/hazard")
    format_issues: list[FormatIssue] = Field(default_factory=list, description="格式问题列表")
    missing_sections: list[str] = Field(default_factory=list, description="缺失章节")
    summary: str = Field(default="", description="初审总结")


# ==================== 关键要素提取 ====================

class SafetyMeasure(BaseModel):
    """安全措施"""
    category: str = Field(description="措施类别: 防护/监测/应急/培训")
    description: str = Field(description="措施描述")
    is_complete: bool = Field(default=True, description="是否完整")


class ResourceItem(BaseModel):
    """资源配置项"""
    resource_type: str = Field(description="资源类型: 人员/设备/材料")
    name: str = Field(description="名称")
    quantity: Optional[str] = Field(default=None, description="数量/规格")
    is_adequate: bool = Field(default=True, description="是否充足")


class ScheduleMilestone(BaseModel):
    """工期节点"""
    milestone_name: str = Field(description="节点名称")
    planned_date: Optional[str] = Field(default=None, description="计划日期")
    duration: Optional[str] = Field(default=None, description="持续时间")


class PlanKeyElementsResult(BaseModel):
    """施工方案关键要素提取结果"""
    # 基本信息
    project_name: str = Field(default="", description="项目名称")
    plan_name: str = Field(default="", description="方案名称")
    preparation_unit: str = Field(default="", description="编制单位")
    preparation_date: Optional[str] = Field(default=None, description="编制日期")
    approval_status: Optional[str] = Field(default=None, description="审批状态")

    # 方案分类
    plan_category: str = Field(default="", description="方案分类")
    plan_type: str = Field(default="", description="方案类型")

    # 技术方案
    construction_method: Optional[str] = Field(default=None, description="施工方法概述")
    technical_parameters: dict = Field(default_factory=dict, description="技术参数")

    # 安全措施
    safety_measures: list[SafetyMeasure] = Field(default_factory=list, description="安全措施列表")
    emergency_plan: Optional[str] = Field(default=None, description="应急预案")

    # 资源配置
    resources: list[ResourceItem] = Field(default_factory=list, description="资源配置列表")

    # 工期计划
    total_duration: Optional[str] = Field(default=None, description="总工期")
    milestones: list[ScheduleMilestone] = Field(default_factory=list, description="工期节点")

    # 质量措施
    quality_measures: list[str] = Field(default_factory=list, description="质量措施列表")
    quality_standards: list[str] = Field(default_factory=list, description="质量标准")


# ==================== 风险评估 ====================

class PlanRiskItem(BaseModel):
    """施工方案风险项"""
    risk_id: str = Field(description="风险ID")
    dimension: str = Field(description="风险维度: technical/safety/compliance/resource/schedule")
    level: str = Field(description="风险等级: high/medium/low")
    title: str = Field(description="风险标题")
    description: str = Field(description="风险描述")
    original_text: str = Field(default="", description="原文引用")
    suggestion: str = Field(description="修改建议")
    regulation_reference: Optional[str] = Field(default=None, description="规范依据")
    page_number: int = Field(default=1, description="页码")
    paragraph_index: int = Field(default=0, description="段落索引")


class PlanRiskAssessmentResult(BaseModel):
    """施工方案风险评估结果"""
    risks: list[PlanRiskItem] = Field(default_factory=list, description="风险列表")
    high_count: int = Field(default=0, description="高风险数量")
    medium_count: int = Field(default=0, description="中风险数量")
    low_count: int = Field(default=0, description="低风险数量")
    overall_risk_level: RiskLevel = Field(default=RiskLevel.LOW, description="整体风险等级")
    summary: str = Field(default="", description="风险评估总结")


# ==================== 合规检查 ====================

class ComplianceCategory(str, Enum):
    """合规类别"""
    STATUTORY = "statutory"      # 法定要求
    INDUSTRY = "industry"        # 行业规范
    COMPANY = "company"          # 公司政策


class PlanComplianceItem(BaseModel):
    """施工方案合规项"""
    item_id: str = Field(description="合规项ID")
    category: ComplianceCategory = Field(description="合规类别")
    regulation_name: str = Field(description="法规/规范名称")
    requirement: str = Field(description="合规要求")
    status: CheckStatus = Field(description="合规状态")
    evidence: Optional[str] = Field(default=None, description="合规证据")
    gap: Optional[str] = Field(default=None, description="合规差距")


class PlanComplianceCheckResult(BaseModel):
    """施工方案合规检查结果"""
    items: list[PlanComplianceItem] = Field(default_factory=list, description="合规项列表")
    compliant_count: int = Field(default=0, description="合规项数量")
    non_compliant_count: int = Field(default=0, description="不合规项数量")
    warning_count: int = Field(default=0, description="警告项数量")
    summary: str = Field(default="", description="合规检查总结")


# ==================== 最终报告 ====================

class PlanFinalReviewReport(BaseModel):
    """施工方案最终审查报告"""
    # 基本信息
    plan_id: str = Field(default="", description="方案ID")
    review_time: str = Field(default="", description="审查时间")

    # 各子 Agent 结果汇总
    initial_check: Optional[PlanInitialCheckResult] = Field(default=None, description="初审结果")
    key_elements: Optional[PlanKeyElementsResult] = Field(default=None, description="关键要素")
    risk_assessment: Optional[PlanRiskAssessmentResult] = Field(default=None, description="风险评估")
    compliance_check: Optional[PlanComplianceCheckResult] = Field(default=None, description="合规检查")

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
