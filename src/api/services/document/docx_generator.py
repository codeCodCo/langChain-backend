"""
Word 文档生成器

用于生成审查报告和带批注的合同文档
"""

from pathlib import Path
from typing import List, Dict, Any

from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml.ns import qn

from src.core.config.logger import logger


class DocxGenerator:
    """Word 文档生成器"""

    # 风险等级配置
    LEVEL_CONFIG = {
        "critical": {
            "label": "严重",
            "color": RGBColor(255, 0, 0),      # 红色
            "highlight": WD_COLOR_INDEX.RED,
        },
        "high": {
            "label": "高风险",
            "color": RGBColor(255, 0, 0),      # 红色
            "highlight": WD_COLOR_INDEX.RED,
        },
        "medium": {
            "label": "中风险",
            "color": RGBColor(255, 165, 0),    # 橙色
            "highlight": WD_COLOR_INDEX.YELLOW,
        },
        "warning": {
            "label": "警告",
            "color": RGBColor(255, 165, 0),    # 橙色
            "highlight": WD_COLOR_INDEX.YELLOW,
        },
        "low": {
            "label": "低风险",
            "color": RGBColor(0, 128, 0),      # 绿色
            "highlight": WD_COLOR_INDEX.BRIGHT_GREEN,
        },
        "info": {
            "label": "提示",
            "color": RGBColor(100, 100, 100),  # 灰色
            "highlight": WD_COLOR_INDEX.BRIGHT_GREEN,
        },
    }

    # 维度中文名称映射
    DIMENSION_LABELS = {
        "textual": "文字符号",
        "legality": "合法条款",
        "subject": "主体审查",
        "project": "项目审查",
        "cost": "成本审查",
    }

    def __init__(self):
        self.font_name = "微软雅黑"

    def _set_chinese_font(self, run, size: int = 11):
        """设置中文字体"""
        run.font.name = self.font_name
        run.font.size = Pt(size)
        # 设置东亚字体
        try:
            r = run._element
            if r.rPr is not None and r.rPr.rFonts is not None:
                r.rPr.rFonts.set(qn('w:eastAsia'), self.font_name)
        except Exception:
            pass

    def _get_level_config(self, level: str) -> dict:
        """获取风险等级配置"""
        level_lower = level.lower()
        return self.LEVEL_CONFIG.get(level_lower, self.LEVEL_CONFIG["info"])

    def _get_dimension_label(self, dimension: str) -> str:
        """获取维度中文名称"""
        return self.DIMENSION_LABELS.get(dimension, dimension)

    def generate_report(
        self,
        title: str,
        risks: List[Dict[str, Any]],
        contract_info: Dict[str, Any],
        output_path: str,
    ) -> str:
        """
        生成审查报告 Word 文档

        Args:
            title: 报告标题
            risks: 风险列表，每个风险包含：
                - dimension: 审查维度
                - level: 风险等级
                - title: 问题标题
                - description: 问题描述
                - original_text: 原文内容
                - suggestion: 修改建议
                - legal_basis: 法律依据
            contract_info: 合同基本信息
            output_path: 输出文件路径

        Returns:
            生成的文件路径
        """
        doc = Document()

        # 设置默认字体
        style = doc.styles['Normal']
        style.font.name = self.font_name
        style.font.size = Pt(11)

        # 标题
        title_heading = doc.add_heading(title, 0)
        for run in title_heading.runs:
            run.font.size = Pt(18)
            run.font.bold = True
            self._set_chinese_font(run, 18)

        # 合同基本信息
        if contract_info:
            doc.add_heading("1. 合同基本信息", level=1)
            for key, value in contract_info.items():
                if value:
                    p = doc.add_paragraph()
                    label_run = p.add_run(f"{key}: ")
                    label_run.bold = True
                    self._set_chinese_font(label_run)

                    value_run = p.add_run(str(value))
                    self._set_chinese_font(value_run)

        # 风险统计
        doc.add_heading("2. 审查结果概览", level=1)
        self._add_risk_summary(doc, risks)

        # 风险详情
        doc.add_heading("3. 审查结果详情", level=1)

        if not risks:
            p = doc.add_paragraph("未发现显著风险。")
            self._set_chinese_font(p.runs[0] if p.runs else p.add_run())
        else:
            # 按维度分组
            risks_by_dimension: Dict[str, List] = {}
            for risk in risks:
                dim = risk.get("dimension", "other")
                if dim not in risks_by_dimension:
                    risks_by_dimension[dim] = []
                risks_by_dimension[dim].append(risk)

            # 输出各维度风险
            for dimension, dimension_risks in risks_by_dimension.items():
                dim_label = self._get_dimension_label(dimension)
                heading = doc.add_heading(f"3.{list(risks_by_dimension.keys()).index(dimension) + 1} {dim_label}维度", level=2)
                for run in heading.runs:
                    self._set_chinese_font(run)

                for risk in dimension_risks:
                    self._add_risk_item(doc, risk)

        doc.save(output_path)
        logger.info(f"审查报告已生成: {output_path}")
        return output_path

    def _add_risk_summary(self, doc: Document, risks: List[Dict[str, Any]]):
        """添加风险统计摘要"""
        # 统计各级别风险数量
        level_counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
        for risk in risks:
            level = risk.get("level", "info").lower()
            if level in level_counts:
                level_counts[level] += 1
            elif level == "warning":
                level_counts["medium"] += 1

        # 创建统计表格
        table = doc.add_table(rows=2, cols=5)
        table.style = 'Table Grid'

        # 表头
        headers = ["严重", "高风险", "中风险", "低风险", "提示"]
        for i, header in enumerate(headers):
            cell = table.rows[0].cells[i]
            cell.text = header
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.bold = True
                    self._set_chinese_font(run)

        # 数值
        counts = [
            level_counts["critical"],
            level_counts["high"],
            level_counts["medium"],
            level_counts["low"],
            level_counts["info"],
        ]
        for i, count in enumerate(counts):
            cell = table.rows[1].cells[i]
            cell.text = str(count)
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    self._set_chinese_font(run)
                    # 高风险标红
                    if i < 2 and count > 0:
                        run.font.color.rgb = RGBColor(255, 0, 0)

        # 添加总计数
        p = doc.add_paragraph()
        total_run = p.add_run(f"\n共发现 {len(risks)} 个问题")
        total_run.bold = True
        self._set_chinese_font(total_run)

    def _add_risk_item(self, doc: Document, risk: Dict[str, Any]):
        """添加单个风险项"""
        level = risk.get("level", "info")
        level_config = self._get_level_config(level)

        # 风险标题
        p = doc.add_paragraph()
        level_label = level_config["label"]
        title_run = p.add_run(f"[{level_label}] {risk.get('title', '未知问题')}")
        title_run.bold = True
        title_run.font.color.rgb = level_config["color"]
        self._set_chinese_font(title_run)

        # 问题描述
        description = risk.get("description", "")
        if description:
            p_desc = doc.add_paragraph()
            label_run = p_desc.add_run("问题描述: ")
            label_run.bold = True
            self._set_chinese_font(label_run)
            content_run = p_desc.add_run(description)
            self._set_chinese_font(content_run)

        # 修改建议
        suggestion = risk.get("suggestion", "")
        if suggestion:
            p_sugg = doc.add_paragraph()
            label_run = p_sugg.add_run("修改建议: ")
            label_run.bold = True
            self._set_chinese_font(label_run)
            content_run = p_sugg.add_run(suggestion)
            self._set_chinese_font(content_run)

        # 原文引用
        original_text = risk.get("original_text", "")
        if original_text:
            p_quote = doc.add_paragraph()
            quote_text = original_text[:200] + "..." if len(original_text) > 200 else original_text
            content_run = p_quote.add_run(f"原文: {quote_text}")
            content_run.font.color.rgb = RGBColor(100, 100, 100)
            content_run.font.size = Pt(9)
            content_run.italic = True
            self._set_chinese_font(content_run, 9)

        # 法律依据
        legal_basis = risk.get("legal_basis", "")
        if legal_basis:
            p_legal = doc.add_paragraph()
            label_run = p_legal.add_run("法律依据: ")
            label_run.bold = True
            self._set_chinese_font(label_run)
            content_run = p_legal.add_run(legal_basis)
            self._set_chinese_font(content_run)

        # 空行分隔
        doc.add_paragraph()

    def generate_marked_docx(
        self,
        original_file_path: str,
        risks: List[Dict[str, Any]],
        output_path: str,
    ) -> str:
        """
        生成带批注的合同文档

        Args:
            original_file_path: 原始 DOCX 文件路径
            risks: 风险列表
            output_path: 输出文件路径

        Returns:
            生成的文件路径
        """
        if not Path(original_file_path).exists():
            raise FileNotFoundError(f"原始文件不存在: {original_file_path}")

        doc = Document(original_file_path)

        for risk in risks:
            # 处理 anchor 字段：可能是 dict 或 list
            anchor = risk.get("anchor", {})
            if isinstance(anchor, list):
                anchor = anchor[0] if anchor else {}

            page_number = anchor.get("page_number")
            paragraph_index = anchor.get("paragraph_index")
            original_text = risk.get("original_text", "")

            if page_number is None or paragraph_index is None:
                continue

            level = risk.get("level", "info")
            level_config = self._get_level_config(level)

            # 构建批注内容
            comment_content = (
                f"【{risk.get('title', '风险问题')}】\n"
                f"风险等级：{level_config['label']}\n"
                f"问题描述：{risk.get('description', '')}\n"
                f"修改建议：{risk.get('suggestion', '')}"
            )
            if risk.get("legal_basis"):
                comment_content += f"\n法律依据：{risk.get('legal_basis')}"

            try:
                # 尝试通过段落索引定位
                if paragraph_index < len(doc.paragraphs):
                    paragraph = doc.paragraphs[paragraph_index]
                    self._add_comment_to_paragraph(
                        doc, paragraph, original_text, comment_content, level_config["highlight"]
                    )
            except (ValueError, IndexError) as e:
                logger.warning(f"跳过风险批注，定位失败: {e}")
                continue

        doc.save(output_path)
        logger.info(f"带批注文档已生成: {output_path}")
        return output_path

    def _add_comment_to_paragraph(
        self,
        doc: Document,
        paragraph,
        original_text: str,
        comment_content: str,
        highlight_color,
    ):
        """在段落中添加批注"""
        full_text = paragraph.text

        # 查找原文位置
        if original_text and original_text in full_text:
            start_idx = full_text.find(original_text)
            end_idx = start_idx + len(original_text)

            # 清空段落并重建 Runs
            pre_text = full_text[:start_idx]
            target_text = full_text[start_idx:end_idx]
            post_text = full_text[end_idx:]

            paragraph.clear()

            if pre_text:
                run = paragraph.add_run(pre_text)
                self._set_chinese_font(run)

            # 目标文本 Run（高亮）
            target_run = paragraph.add_run(target_text)
            target_run.font.highlight_color = highlight_color
            self._set_chinese_font(target_run)

            # 添加批注
            self._add_native_comment(doc, target_run, comment_content)

            if post_text:
                run = paragraph.add_run(post_text)
                self._set_chinese_font(run)
        else:
            # 降级：批注整个段落
            if not paragraph.runs:
                paragraph.add_run()

            target_run = paragraph.runs[0]
            target_run.font.highlight_color = highlight_color
            self._add_native_comment(doc, target_run, comment_content)

    def _add_native_comment(self, doc: Document, run, comment_text: str):
        """添加原生 Word 批注"""
        try:
            # 使用 python-docx 的 add_comment 方法
            doc.add_comment(run, comment_text, author="AI审查助手", initials="AI")
        except Exception as e:
            logger.warning(f"添加批注失败: {e}")


# 全局实例
docx_generator = DocxGenerator()
