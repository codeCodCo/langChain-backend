"""
PDF 批注生成器

在 PDF 文档上添加高亮和注释
"""

from pathlib import Path
from typing import List, Dict, Any

import fitz  # PyMuPDF

from src.core.config.logger import logger


class PDFAnnotator:
    """PDF 批注生成器"""

    # 风险等级配置
    LEVEL_CONFIG = {
        "critical": {
            "label": "严重",
            "color": (1, 0.3, 0.3),        # 浅红色
            "icon": "❗",
        },
        "high": {
            "label": "高风险",
            "color": (1, 0.3, 0.3),        # 浅红色
            "icon": "⚠️",
        },
        "medium": {
            "label": "中风险",
            "color": (1, 1, 0.5),          # 浅黄色
            "icon": "⚡",
        },
        "warning": {
            "label": "警告",
            "color": (1, 1, 0.5),          # 浅黄色
            "icon": "⚡",
        },
        "low": {
            "label": "低风险",
            "color": (0.5, 1, 0.5),        # 浅绿色
            "icon": "💡",
        },
        "info": {
            "label": "提示",
            "color": (0.8, 0.8, 1),        # 浅蓝色
            "icon": "ℹ️",
        },
    }

    def _get_level_config(self, level: str) -> dict:
        """获取风险等级配置"""
        level_lower = level.lower()
        return self.LEVEL_CONFIG.get(level_lower, self.LEVEL_CONFIG["info"])

    def generate_marked_pdf(
        self,
        original_file_path: str,
        risks: List[Dict[str, Any]],
        output_path: str,
    ) -> str:
        """
        生成带批注的 PDF 文档

        Args:
            original_file_path: 原始 PDF 文件路径
            risks: 风险列表，每个风险包含：
                - level: 风险等级
                - title: 问题标题
                - description: 问题描述
                - suggestion: 修改建议
                - anchor: {page_number, bbox, text_snippet} 或列表
            output_path: 输出文件路径

        Returns:
            生成的文件路径
        """
        if not Path(original_file_path).exists():
            raise FileNotFoundError(f"原始文件不存在: {original_file_path}")

        doc = fitz.open(original_file_path)

        try:
            for risk in risks:
                # 处理 anchor 字段：可能是 dict 或 list
                anchor = risk.get("anchor", {})
                if isinstance(anchor, list):
                    anchor = anchor[0] if anchor else {}

                page_number = anchor.get("page_number")

                if page_number is None or page_number < 1:
                    continue

                page_idx = page_number - 1  # fitz 使用 0-based 索引
                if page_idx >= len(doc):
                    continue

                page = doc[page_idx]
                self._add_risk_annotation(page, risk, anchor)

            doc.save(output_path)
            logger.info(f"带批注 PDF 已生成: {output_path}")
            return output_path

        finally:
            doc.close()

    def _add_risk_annotation(self, page: fitz.Page, risk: Dict[str, Any], anchor: Dict[str, Any]):
        """
        在页面上添加风险注释

        优先使用文本搜索精确定位高亮区域，避免方块效果
        """
        level = risk.get("level", "info")
        level_config = self._get_level_config(level)

        # 构建注释内容
        comment_content = (
            f"{level_config['icon']} 【{risk.get('title', '风险问题')}】\n"
            f"风险等级：{level_config['label']}\n"
            f"问题描述：{risk.get('description', '')}\n"
            f"修改建议：{risk.get('suggestion', '')}"
        )
        if risk.get("legal_basis"):
            comment_content += f"\n法律依据：{risk.get('legal_basis')}"

        # 获取文本内容用于搜索
        text_snippet = risk.get("original_text", "") or anchor.get("text_snippet", "")
        bbox = anchor.get("bbox")

        # 优先使用文本搜索精确定位（避免方块效果）
        highlight_rects = None
        if text_snippet:
            highlight_rects = self._search_text_rects(page, text_snippet)

        # 如果文本搜索失败，尝试使用 bbox
        if not highlight_rects and bbox:
            highlight_rects = self._parse_bbox_to_rects(page, bbox)

        # 如果仍然没有找到位置，跳过
        if not highlight_rects:
            logger.warning(f"无法定位风险，跳过: {risk.get('title')}")
            return

        # 获取颜色
        highlight_color = level_config["color"]

        try:
            # 使用第一个矩形作为注释位置参考
            first_rect = highlight_rects[0]

            # 1. 添加文字高亮（使用 search_for 返回的精确矩形列表）
            highlight = page.add_highlight_annot(highlight_rects)
            highlight.set_colors(stroke=highlight_color)

            # 2. 绑定弹窗到高亮注释
            popup_rect = fitz.Rect(
                first_rect.x1 + 5,
                first_rect.y0,
                min(first_rect.x1 + 200, page.rect.width - 10),
                first_rect.y0 + 80,
            )

            # 如果右侧空间不足，放到左侧
            if popup_rect.x1 > page.rect.width - 30:
                popup_rect = fitz.Rect(
                    max(first_rect.x0 - 200, 10),
                    first_rect.y0,
                    first_rect.x0 - 5,
                    first_rect.y0 + 80,
                )

            highlight.set_popup(popup_rect)
            highlight.set_info(
                title="AI审查助手",
                content=comment_content,
            )
            highlight.set_open(False)  # 默认关闭，点击高亮时显示
            highlight.update()

            logger.debug(f"已添加文字高亮+弹窗注释: {risk.get('title')}")

        except Exception as e:
            logger.warning(f"添加注释失败: {e}")

    def _search_text_rects(self, page: fitz.Page, text: str) -> list[fitz.Rect] | None:
        """
        通过文本搜索获取精确的矩形区域列表

        Args:
            page: PDF 页面
            text: 要搜索的文本

        Returns:
            矩形列表，用于精确文字高亮
        """
        if not text or len(text.strip()) < 3:
            return None

        # 截取前 80 个字符进行搜索（提高匹配率）
        search_text = text[:80].strip()

        try:
            # 使用 search_for 搜索文本，返回精确的矩形区域
            instances = page.search_for(search_text)
            if instances:
                logger.debug(f"文本搜索成功，找到 {len(instances)} 个匹配区域")
                return instances

            # 如果精确搜索失败，尝试搜索关键词
            # 取前几个连续字符作为搜索词
            for length in [50, 30, 20, 10]:
                if len(search_text) >= length:
                    sub_text = search_text[:length]
                    instances = page.search_for(sub_text)
                    if instances:
                        logger.debug(f"关键词搜索成功: '{sub_text[:20]}...'")
                        return instances

            # 最后尝试：搜索不包含标点的连续文字
            import re
            clean_text = re.sub(r'[^\w\u4e00-\u9fff]', '', search_text)
            if clean_text and len(clean_text) >= 5:
                for length in [40, 20, 10]:
                    if len(clean_text) >= length:
                        sub_text = clean_text[:length]
                        instances = page.search_for(sub_text)
                        if instances:
                            logger.debug(f"清理后搜索成功: '{sub_text[:15]}...'")
                            return instances

        except Exception as e:
            logger.warning(f"文本搜索失败: {e}")

        return None

    def _parse_bbox_to_rects(self, page: fitz.Page, bbox: Any) -> list[fitz.Rect] | None:
        """
        解析 bbox 并转换为矩形列表

        处理可能的坐标系差异（某些系统使用左上角为原点）
        """
        rect = None

        if isinstance(bbox, (list, tuple)) and len(bbox) >= 4:
            # 列表格式：[x1, y1, x2, y2] 或 [x, y, width, height]
            if len(bbox) == 4:
                x1, y1, x2, y2 = bbox
                # 如果看起来像 width/height 格式（x2, y2 相对较小）
                if x2 < 1000 and y2 < 1000 and x2 > 0 and y2 > 0:
                    # 可能是 [x, y, width, height] 格式
                    rect = fitz.Rect(x1, y1, x1 + x2, y1 + y2)
                else:
                    # [x1, y1, x2, y2] 格式
                    rect = fitz.Rect(x1, y1, x2, y2)

        elif isinstance(bbox, dict):
            # 字典格式：{x, y, width, height}
            x = bbox.get("x", 0)
            y = bbox.get("y", 0)
            width = bbox.get("width", 100)
            height = bbox.get("height", 20)
            rect = fitz.Rect(x, y, x + width, y + height)

        if rect:
            # 确保矩形在页面范围内
            page_rect = page.rect
            if rect.x0 < page_rect.x0 or rect.y0 < page_rect.y0:
                # 可能需要坐标转换（左上角 vs 左下角）
                # 尝试翻转 Y 坐标
                rect = fitz.Rect(
                    rect.x0,
                    page_rect.height - rect.y1,
                    rect.x1,
                    page_rect.height - rect.y0
                )
            return [rect]

        return None


# 全局实例
pdf_annotator = PDFAnnotator()
