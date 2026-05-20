"""
合同审查系统枚举定义

所有枚举类型在代码中定义，不创建数据库表。
数据库字段使用 VARCHAR 存储，配合索引提高查询效率。
"""

from enum import Enum, StrEnum, auto
from typing import Literal, Optional, Dict, Any


class LabeledStrEnum(StrEnum):
    """带中文标签的字符串枚举基类"""
    def __new__(cls, value: Optional[str] = None, metadata: Optional[Dict[str, Any]] = None):
        """
        重写枚举实例创建逻辑,支持自动生成值和附加metadata
        :param value: 枚举值(不传则用auto()自动生成)
        :param metadata: 附加元数据(如label中文标签)
        """
        # 处理值：如果没传value，用auto()生成；传了就用指定值
        actual_value = value if value is not None else auto()
        obj = str.__new__(cls, actual_value)
        obj._value_ = actual_value
        # 绑定metadata
        obj.metadata = metadata or {}
        return obj

    @property
    def label_name(self) -> str:
        """获取中文标签（metadata中的label字段）"""
        return self.metadata.get("label", "未知")
    # 基于value获取label_name
    @classmethod
    def get_label_name(cls, value: str) -> str:
        """根据值获取中文标签"""
        try:
            return cls(value).label_name
        except ValueError:
            return "未知"
    # 基于label_name获取value
    @classmethod
    def get_value(cls, label_name: str) -> str:
        """根据中文标签获取值"""
        for item in cls:
            if item.label_name == label_name:
                return item.value
        raise ValueError(f"Label name '{label_name}' not found in {cls.__name__}")

class ReviewDepth(LabeledStrEnum):
    """审查深度"""
    BASIC = "basic", {"label": "基础审查"}
    STANDARD = "standard", {"label": "标准审查"}
    DEEP = "deep", {"label": "深度审查"}


class DocumentType(LabeledStrEnum):
    """文档类型"""

    PDF = "pdf", {"label": "pdf"}
    DOCX = "docx", {"label": "docx"}


class DocumentBizType(LabeledStrEnum):
    """文档业务类型"""

    CONTRACT = "contract", {"label": "合同文档"}
    CONSTRUCTION_PLAN = "construction_plan", {"label": "施工方案"}

# ============== 合同相关枚举 ==============
class ContractType(LabeledStrEnum):
    """合同类型"""
    GENERAL_CONTRACTING = "general_contracting", {"label": "施工总承包合同"}
    SUBCONTRACTING = "subcontracting", {"label": "专业分包合同"}
    LABOR = "labor", {"label": "劳务分包合同"}
    LEASE = "lease", {"label": "租赁合同"}
    PURCHASING = "purchasing", {"label": "采购合同"}


# ============== 施工方案相关枚举 ==============
class ProjectType(LabeledStrEnum):
    """项目类型"""
    PUBLIC_BUILDING = auto(), {"label": "公用建筑工程"}
    HIGHWAY = auto(), {"label": "公路工程"}
    HOUSE_BUILDING = auto(), {"label": "房屋建筑工程"}
    HYDROPOWER = auto(), {"label": "水利水电工程"}
    MUNICIPAL = auto(), {"label": "市政公用工程"}
    METALLURGY = auto(), {"label": "冶金工程"}
    OTHER = auto(), {"label": "其他"}

class PlanType(LabeledStrEnum):
    """方案类型"""
    MAJOR_HAZARD = auto(), {"label": "超过一定规模的危大方案"}
    HAZARD = auto(), {"label": "危大方案"}

class PlanCategory(LabeledStrEnum):
    """施工方案分类"""
    FOUNDATION_PIT = auto(), {"label": "基坑工程"}
    FORMWORK_SYSTEM = auto(), {"label": "模板工程及支撑体系工程"}
    # LIFTING = "lifting"  # 起重吊装及安装拆卸工程
    # SCAFFOLDING = "scaffolding"  # 脚手架工程
    # DEMOLITION = "demolition"  # 拆除工程
    # SUBSURFACE = "subsurface"  # 暗挖工程
    # CURTAIN_WALL = "curtain_wall"  # 建筑幕墙安装工程
    # MANUAL_PILE = "manual_pile"  # 人工挖孔桩工程
    # STEEL_STRUCTURE = "steel_structure"  # 钢结构安装工程
    # OTHER = "other"  # 其他


class IssueLevel(LabeledStrEnum):
    """问题级别"""

    HIGH = "high", {"label": "高风险"} # 高风险
    MEDIUM = "medium", {"label": "中风险"}  # 中风险
    LOW = "low", {"label": "低风险"} # 低风险


class ReviewDimension(LabeledStrEnum):
    """审查维度"""

    TEXTUAL = "textual", {"label": "文字符号审查"}  # 文字符号审查
    LEGALITY = "legality", {"label": "合法条款审查"}  # 合法条款审查
    SUBJECT = "subject", {"label": "主体审查"}  # 主体审查
    PROJECT = "project", {"label": "项目审查"}  # 项目审查
    COST = "cost", {"label": "成本审查"}  # 成本审查


class PlanReviewDimension(LabeledStrEnum):
    """施工方案审查维度"""
    TECHNICAL = "technical", {"label": "技术可行性审查"}  # 施工方法、技术方案
    SAFETY = "safety", {"label": "安全措施审查"}  # 安全防护、应急预案
    COMPLIANCE = "compliance", {"label": "规范符合性审查"}  # 技术规范、标准
    RESOURCE = "resource", {"label": "资源配置审查"}  # 人员、设备、材料
    SCHEDULE = "schedule", {"label": "工期计划审查"}  # 进度安排、节点


class ReviewStatus(LabeledStrEnum):
    """审查状态"""

    PENDING = "pending", {"label": "待处理"}  # 待处理
    PROCESSING = "processing", {"label": "处理中"}  # 处理中
    COMPLETED = "completed" , {"label": "已完成"} # 已完成
    FAILED = "failed", {"label": "失败"}  # 失败


class BlockType(LabeledStrEnum):
    """文本块类型"""

    TEXT = "text", {"label": "普通文本"}  # 普通文本
    TITLE = "title", {"label": "标题"}  # 标题
    TABLE = "table", {"label": "表格"}  # 表格
    LIST = "list", {"label": "列表"}  # 列表
    IMAGE = "image", {"label": "图片"}  # 图片
    FOOTER = "footer", {"label": "页脚"}  # 页脚
    HEADER = "header", {"label": "页眉"}  # 页眉


# 类型别名（用于类型注解，提供更好的类型提示）
DocumentTypeLiteral = Literal["pdf", "docx"]
IssueLevelLiteral = Literal["high", "medium", "low"]
ReviewDimensionLiteral = Literal[
    "textual", "legality", "subject", "project", "cost"
]
PlanReviewDimensionLiteral = Literal[
    "technical", "safety", "compliance", "resource", "schedule"
]
ReviewStatusLiteral = Literal["pending", "processing", "completed", "failed"]
BlockTypeLiteral = Literal["text", "title", "table", "list", "image", "footer", "header"]

