"""
合同审查工具集

为 LangChain Agent 提供专业化的审查工具。
工具只提供辅助信息，由 LLM 进行实际判断。
"""

from typing import Optional
from pydantic import BaseModel, Field

from langchain_core.tools import tool
from langgraph.types import Command

from src.core.config import logger


# ==================== 输入模型 ====================

class TextualReviewInput(BaseModel):
    """文字符号审查输入"""
    text: str = Field(description="要审查的文本内容")


class LegalityReviewInput(BaseModel):
    """合法条款审查输入"""
    clause_text: str = Field(description="条款原文")
    clause_type: str = Field(description="条款类型")


class SubjectReviewInput(BaseModel):
    """主体审查输入"""
    party_info: str = Field(description="当事人的全部信息")


class ProjectReviewInput(BaseModel):
    """项目审查输入"""
    project_clause: str = Field(description="项目相关条款内容")


class CostReviewInput(BaseModel):
    """成本审查输入"""
    cost_clause: str = Field(description="成本/付款相关条款")


class IssueReportInput(BaseModel):
    """问题报告输入"""
    issue_id: str = Field(description="问题ID，格式：risk_001")
    title: str = Field(description="问题标题")
    dimension: str = Field(description="审查维度：textual/legality/subject/project/cost")
    level: str = Field(description="风险等级：high/medium/low")
    original_text: str = Field(description="原文内容")
    description: str = Field(description="问题描述")
    suggestion: str = Field(description="修改建议")
    legal_basis: Optional[str] = Field(None, description="法律依据")
    page_number: int = Field(description="页码")
    paragraph_index: int = Field(description="段落索引")


# ==================== 审查工具 ====================

@tool(args_schema=TextualReviewInput)
def review_textual(text: str) -> str:
    """
    文字符号审查工具。

    提供文字符号审查的要点和注意事项，帮助你判断文本是否存在问题。

    Args:
        text: 要审查的文本内容

    Returns:
        审查指导信息
    """
    logger.info(f"文字符号审查工具调用，文本长度: {len(text)}")

    return """## 文字符号审查指导

请检查以下内容：

### 1. 错别字检查
- 是否有明显错别字（如：帐号→账号，签定→签订）
- 用词是否准确（如：定金vs订金法律含义不同）

### 2. 标点符号
- 是否有连续重复标点
- 中文文本中是否混用英文标点
- 引号、书名号是否成对使用

### 3. 数字书写
- 金额是否同时有阿拉伯数字和中文大写
- 日期格式是否统一
- 百分比表述是否清晰

### 4. 格式一致性
- 同类信息格式是否一致
- 编号是否连续
- 缩进是否统一

请根据上述要点，结合你看到的文本内容进行判断。如发现问题，使用 report_issue 工具报告。"""


@tool(args_schema=LegalityReviewInput)
def review_legality(clause_text: str, clause_type: str) -> str:
    """
    合法条款审查工具。

    提供相关法律依据和审查要点，帮助你判断条款是否存在法律风险。

    Args:
        clause_text: 条款原文
        clause_type: 条款类型（如：违约责任、付款条款、保修条款等）

    Returns:
        相关法律依据和审查指导
    """
    logger.info(f"合法性审查工具调用，条款类型: {clause_type}")

    # 法律依据库
    legal_basis = {
        "违约责任": """《民法典》第577条：当事人一方不履行合同义务或者履行合同义务不符合约定的，应当承担继续履行、采取补救措施或者赔偿损失等违约责任。

审查要点：
- 违约责任是否明确具体
- 违约金数额或计算方式是否约定
- 双方违约责任是否对等""",

        "付款条款": """《民法典》第626条：买受人应当按照约定的数额和支付方式支付价款。

审查要点：
- 付款金额是否明确
- 付款方式和时间节点是否清晰
- 是否有付款条件或前提""",

        "保修条款": """《建设工程质量管理条例》第40条：
- 基础设施和主体结构：设计使用年限
- 屋面防水：5年
- 供热供冷系统：2个采暖期/供冷期
- 电气管线、给排水、装修：2年

审查要点：
- 保修期限是否符合法定最低标准
- 保修范围是否明确
- 保修责任和维修程序是否清晰""",

        "工期条款": """《民法典》第770条：承揽人应当按照约定的期限完成工作。

审查要点：
- 开工日期和竣工日期是否明确
- 工期计算方式是否合理
- 是否有工期顺延条款""",

        "质量条款": """《民法典》第771条：承揽人交付的工作成果不符合质量要求的，定作人可以请求修理、重作、减少报酬、赔偿损失。

审查要点：
- 质量标准是否明确
- 是否引用国家或行业标准
- 质量不合格的处理方式""",

        "争议解决": """《仲裁法》和《民事诉讼法》相关规定。

审查要点：
- 仲裁或诉讼选择是否明确
- 管辖法院是否约定
- 仲裁机构是否明确""",

        "免责条款": """《民法典》第506条：造成对方人身损害的、因故意或重大过失造成对方财产损失的免责条款无效。

审查要点：
- 是否存在不公平的免责条款
- 是否有限制责任的条款
- 免责条款是否违反法律强制性规定""",

        "必备条款": """《民法典》第470条：合同一般包括：
(一) 当事人名称和住所
(二) 标的
(三) 数量
(四) 质量
(五) 价款或报酬
(六) 履行期限、地点和方式
(七) 违约责任
(八) 争议解决方法

审查要点：检查合同是否具备以上必备条款"""
    }

    # 获取相关法律依据
    law_info = legal_basis.get(clause_type, """请根据《民法典》、《建筑法》等相关法律法规进行审查。

一般审查要点：
- 条款是否违反法律强制性规定
- 权利义务是否对等
- 是否存在不公平条款""")

    return f"""## 合法性审查指导

### 条款类型：{clause_type}

### 条款原文：
{clause_text}

### 相关法律依据：
{law_info}

请根据以上法律依据，结合你的法律知识判断该条款是否存在问题。如发现问题，使用 report_issue 工具报告。"""


@tool(args_schema=SubjectReviewInput)
def review_subject(party_info: str) -> str:
    """
    主体审查工具。

    提供主体信息审查要点，帮助你判断当事人信息是否完整合规。

    Args:
        party_info: 当事人的全部信息

    Returns:
        审查指导信息
    """
    logger.info(f"主体审查工具调用，信息长度: {len(party_info)}")

    return f"""## 主体审查指导

### 当事人信息：
{party_info}

### 审查要点：

#### 1. 基本信息
- 主体名称是否完整准确（应包含公司类型，如"有限公司"）
- 统一社会信用代码/营业执照号是否提供
- 住所/地址是否明确

#### 2. 法定代表人
- 法定代表人或负责人姓名是否提供
- 身份证号或职务是否注明

#### 3. 联系方式
- 电话、传真等联系方式是否提供
- 通讯地址是否明确

#### 4. 资质要求（针对施工企业）
- 是否具备相应资质等级
- 资质证书是否在有效期内
- 是否超越资质等级承接工程

#### 5. 签约权限
- 签约人是否有权代表公司签字
- 是否需要授权委托书

请根据以上要点进行判断。如发现问题，使用 report_issue 工具报告。"""


@tool(args_schema=ProjectReviewInput)
def review_project(project_clause: str) -> str:
    """
    项目审查工具。

    提供项目相关条款审查要点，帮助你判断工程范围、工期、质量等是否明确合理。

    Args:
        project_clause: 项目相关条款内容

    Returns:
        审查指导信息
    """
    logger.info(f"项目审查工具调用，内容长度: {len(project_clause)}")

    return f"""## 项目审查指导

### 条款内容：
{project_clause}

### 审查要点：

#### 1. 工程范围
- 是否明确具体，避免"等相关工程"等模糊表述
- 工程内容描述是否详细
- 是否有工程量清单或图纸编号

#### 2. 工期
- 开工日期是否明确（绝对日期或相对条件）
- 竣工日期是否明确
- 工期总天数是否计算正确
- 是否有工期顺延条款及触发条件

#### 3. 质量标准
- 是否明确质量等级要求（合格/优良）
- 是否引用具体的国家或行业标准
- 质量不符合要求的处理方式

#### 4. 验收标准
- 验收程序是否明确
- 验收标准是否具体
- 隐蔽工程验收是否有专门规定
- 竣工验收的流程和文件要求

#### 5. 安全文明施工
- 安全责任是否明确
- 是否有安全措施费用

请根据以上要点进行判断。如发现问题，使用 report_issue 工具报告。"""


@tool(args_schema=CostReviewInput)
def review_cost(cost_clause: str) -> str:
    """
    成本审查工具。

    提供成本和付款相关条款审查要点，帮助你判断价格、付款等条款是否合理。

    Args:
        cost_clause: 成本/付款相关条款

    Returns:
        审查指导信息
    """
    logger.info(f"成本审查工具调用，内容长度: {len(cost_clause)}")

    return f"""## 成本审查指导

### 条款内容：
{cost_clause}

### 审查要点：

#### 1. 合同价款
- 金额是否同时用大写和小写表示
- 是否明确是含税价还是不含税价
- 计价方式是否明确（固定总价/单价/可调价格）

#### 2. 付款方式
- 付款节点和比例是否合理（预付款一般不超过30%）
- 每期付款的条件是否明确
- 付款方式（银行转账/支票等）是否约定

#### 3. 结算方式
- 结算依据是否明确
- 是否有变更价款的计算方式
- 竣工结算的程序和时限

#### 4. 保证金
- 履约保证金比例是否合理（一般不超过10%）
- 质量保证金比例（一般不超过3%）
- 保证金返还条件和时间

#### 5. 价格调整
- 是否有价格调整机制
- 调价条件是否明确（如材料价格波动）
- 调价计算方法是否约定

请根据以上要点进行判断。如发现问题，使用 report_issue 工具报告。"""


@tool(args_schema=IssueReportInput)
def report_issue(
    issue_id: str,
    title: str,
    dimension: str,
    level: str,
    original_text: str,
    description: str,
    suggestion: str,
    page_number: int,
    paragraph_index: int,
    legal_basis: Optional[str] = None,
) -> Command:
    """
    报告发现的审查问题。

    当你通过审查工具判断发现合同存在问题时，使用此工具进行记录。
    每个问题必须包含完整、准确的信息。

    Args:
        issue_id: 问题唯一标识
        title: 问题标题
        dimension: 审查维度
        level: 风险等级
        original_text: 原文内容
        description: 问题描述
        suggestion: 修改建议
        page_number: 页码
        paragraph_index: 段落索引
        legal_basis: 法律依据
    """
    logger.info(f"报告问题: [{level}] {dimension} - {title}")

    issue = {
        "issue_id": issue_id,
        "title": title,
        "dimension": dimension,
        "level": level,
        "original_text": original_text,
        "description": description,
        "suggestion": suggestion,
        "legal_basis": legal_basis or "",
        "anchor": {
            "page_number": page_number,
            "paragraph_index": paragraph_index,
            "text_snippet": original_text[:50] if len(original_text) > 50 else original_text,
            "start_offset": 0,
            "end_offset": len(original_text)
        }
    }

    return Command(update={"review_issues": issue})


@tool
def get_contract_page(page_number: int) -> str:
    """
    获取合同指定页的内容。

    在审查前，先使用此工具获取要审查的页面内容。

    Args:
        page_number: 页码（从1开始）
    """
    # 返回提示，Agent 会从上下文中获取实际内容
    return f"请获取合同第{page_number}页的内容进行审查。"


# ==================== 导出所有工具 ====================

REVIEW_TOOLS = [
    review_textual,
    review_legality,
    review_subject,
    review_project,
    review_cost,
    report_issue,
    get_contract_page,
]
