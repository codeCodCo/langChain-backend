"""
PaddleOCR API 客户端

封装 PaddleOCR 服务化 API 调用，支持文档版面解析和多页重构
"""

import base64
from typing import Dict, Any, List, Optional
from pathlib import Path
import requests

from src.core.config import logger
from src.core.config import settings


class PaddleOCRClientError(Exception):
    """PaddleOCR 客户端异常"""
    pass


class PaddleOCRClient:
    """
    PaddleOCR API 客户端

    封装对 PaddleOCR 服务的调用，提供：
    1. 文档版面解析（layout-parsing）
    2. 多页文档重构（restructure-pages）
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        timeout: int = 300,
        max_retries: int = 3
    ):
        """
        初始化 PaddleOCR 客户端

        Args:
            base_url: PaddleOCR 服务基础 URL，默认从配置读取
            timeout: 请求超时时间（秒）
            max_retries: 最大重试次数
        """
        self.base_url = base_url or getattr(settings, "PADDLEOCR_API_URL", "")
        self.timeout = timeout
        self.max_retries = max_retries

    def _encode_file_to_base64(self, file_path: str) -> str:
        """
        将文件编码为 Base64

        Args:
            file_path: 文件路径

        Returns:
            Base64 编码的字符串
        """
        with open(file_path, "rb") as f:
            file_bytes = f.read()
        return base64.b64encode(file_bytes).decode("ascii")

    def _make_request(
        self,
        endpoint: str,
        payload: Dict[str, Any],
        method: str = "POST"
    ) -> Dict[str, Any]:
        """
        发起 HTTP 请求（带重试）

        Args:
            endpoint: API 端点路径
            payload: 请求负载
            method: HTTP 方法

        Returns:
            响应 JSON 数据

        Raises:
            PaddleOCRClientError: 请求失败
        """
        url = f"{self.base_url}{endpoint}"

        for attempt in range(self.max_retries):
            try:
                if method.upper() == "POST":
                    response = requests.post(
                        url,
                        json=payload,
                        timeout=self.timeout
                    )
                else:
                    response = requests.get(
                        url,
                        params=payload,
                        timeout=self.timeout
                    )

                if response.status_code == 200:
                    return response.json()
                else:
                    error_msg = f"API 返回错误状态码: {response.status_code}, 响应: {response.text}"
                    logger.warning(f"{error_msg} (尝试 {attempt + 1}/{self.max_retries})")
                    if attempt == self.max_retries - 1:
                        raise PaddleOCRClientError(error_msg)

            except requests.Timeout:
                error_msg = f"请求超时 (超过 {self.timeout} 秒)"
                logger.warning(f"{error_msg} (尝试 {attempt + 1}/{self.max_retries})")
                if attempt == self.max_retries - 1:
                    raise PaddleOCRClientError(error_msg)

            except requests.RequestException as e:
                error_msg = f"请求异常: {str(e)}"
                logger.warning(f"{error_msg} (尝试 {attempt + 1}/{self.max_retries})")
                if attempt == self.max_retries - 1:
                    raise PaddleOCRClientError(error_msg)

        raise PaddleOCRClientError("达到最大重试次数")

    def parse_layout(
        self,
        file_path: str,
        file_type: int = 0
    ) -> Dict[str, Any]:
        """
        解析文档版面

        Args:
            file_path: 文件路径
            file_type: 文件类型，0=PDF，1=图像

        Returns:
            版面解析结果，包含 layoutParsingResults
            {
                "result": {
                    "layoutParsingResults": [
                        {
                            "prunedResult": "...",
                            "markdown": {
                                "text": "...",
                                "images": {...}
                            },
                            "outputImages": {...}
                        },
                        ...
                    ]
                }
            }
        """
        logger.info(f"开始版面解析: {file_path}")

        # 编码文件
        file_data = self._encode_file_to_base64(file_path)

        required_payload = {
            "file": file_data,
            "fileType": file_type,
        }
        optional_payload = {
            "markdownIgnoreLabels": [
                "header",
                "header_image",
                "footer",
                "footer_image",
                "number",
                "footnote",
                "aside_text"
            ],
            "useDocOrientationClassify": False,
            "useDocUnwarping": False,
            "useLayoutDetection": True,
            "useChartRecognition": False,
            "useSealRecognition": True,
            "useOcrForImageBlock": False,
            "mergeTables": True,
            "relevelTitles": True,
            "layoutShapeMode": "auto",
            "promptLabel": "ocr",
            "repetitionPenalty": 1,
            "temperature": 0,
            "topP": 1,
            "minPixels": 147384,
            "maxPixels": 2822400,
            "layoutNms": True,
            "restructurePages": True
        }
        payload = {**required_payload, **optional_payload}

        # 调用版面解析 API
        result = self._make_request("/layout-parsing", payload)

        logger.info(f"版面解析完成，共 {len(result.get('result', {}).get('layoutParsingResults', []))} 页")

        return result

    def restructure_pages(
        self,
        pages_data: List[Dict[str, Any]],
        concatenate: bool = True
    ) -> Dict[str, Any]:
        """
        重构多页文档

        Args:
            pages_data: 页面数据列表，每页包含：
                {
                    "prunedResult": "净化后的文本",
                    "markdownImages": {...}  # 可选
                }
            concatenate: 是否合并多页

        Returns:
            重构后的文档结构
            {
                "result": {
                    "layoutParsingResults": [
                        {
                            "prunedResult": "...",
                            "markdown": {
                                "text": "...",
                                "images": {...}
                            }
                        }
                    ]
                }
            }
        """
        logger.info(f"开始重构 {len(pages_data)} 页文档")

        payload = {
            "pages": pages_data,
            "concatenatePages": concatenate,
        }

        result = self._make_request("/restructure-pages", payload)

        logger.info("文档重构完成")

        return result

    def parse_document(
        self,
        file_path: str,
        file_type: int = 0,
        concatenate_pages: bool = True
    ) -> Dict[str, Any]:
        """
        完整解析文档（版面解析 + 重构）

        Args:
            file_path: 文件路径
            file_type: 文件类型，0=PDF，1=图像
            concatenate_pages: 是否合并多页

        Returns:
            完整解析结果
        """
        # 第一步：版面解析
        parse_result = self.parse_layout(file_path, file_type)

        # 提取页面数据
        layout_results = parse_result.get("result", {}).get("layoutParsingResults", [])

        # 准备重构数据
        pages_data = []
        pruned_results = []
        # 提取纯文本
        title = []
        txt = []
        for res in layout_results:
            # 如果有图片信息，去除
            if "markdown" in res:
                # 公式识别问题，会重复$$,去除一个$
                res["markdown"]["text"] = res["markdown"]["text"].replace("$$", "$")
                if "images" in res["markdown"]:
                    # TODO 保存识别的图片上传
                    # img_path.write_bytes(base64.b64decode(img))
                    del res["markdown"]["images"]
            # outputImages、inputImage也去除
            if "outputImages" in res:
                del res["outputImages"]
            if "inputImage" in res:
                del res["inputImage"]

            #  prunedResult --> parsing_res_list[] --> "block_label": "paragraph_title", "block_content": "1. 编制说明"
            pruned_result = res.get("prunedResult", "")
            pruned_results.append(pruned_result)
            parsing_res_list = pruned_result.get("parsing_res_list", [])
            logger.info(f"第 {len(pages_data)} 页，共 {len(parsing_res_list)} 个段落")

            for item in parsing_res_list:
                if item.get("block_label") == "paragraph_title":
                    title.append(item.get("block_content", ""))

        # 合并结果返回
        return {
            "layout_parse": parse_result,
            "title": title,
            # "restructure": restructure_result,
        }

    def save_output_images(
        self,
        layout_result: Dict[str, Any],
        output_dir: str
    ) -> List[str]:
        """
        保存 OCR 输出的图片到指定目录

        Args:
            layout_result: 版面解析结果
            output_dir: 输出目录

        Returns:
            保存的图片路径列表
        """
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        saved_paths = []
        layout_results = layout_result.get("result", {}).get("layoutParsingResults", [])

        for page_idx, res in enumerate(layout_results):
            output_images = res.get("outputImages", {})
            for img_name, img_b64 in output_images.items():
                img_path = output_path / f"{img_name}_{page_idx}.jpg"
                with open(img_path, "wb") as f:
                    f.write(base64.b64decode(img_b64))
                saved_paths.append(str(img_path))
                logger.debug(f"保存图片: {img_path}")

        return saved_paths

    def save_markdown(
        self,
        restructure_result: Dict[str, Any],
        output_dir: str,
        filename: str = "doc.md"
    ) -> str:
        """
        保存 Markdown 文档

        Args:
            restructure_result: 重构结果
            output_dir: 输出目录
            filename: 文件名

        Returns:
            保存的 Markdown 文件路径
        """
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        # 获取 Markdown 文本
        layout_results = restructure_result.get("result", {}).get("layoutParsingResults", [])
        if not layout_results:
            raise PaddleOCRClientError("重构结果中没有 Markdown 内容")

        markdown_text = layout_results[0].get("markdown", {}).get("text", "")
        md_file_path = output_path / filename

        with open(md_file_path, "w", encoding="utf-8") as f:
            f.write(markdown_text)

        logger.info(f"保存 Markdown: {md_file_path}")

        # 保存图片
        images = layout_results[0].get("markdown", {}).get("images", {})
        for img_rel_path, img_b64 in images.items():
            img_full_path = output_path / img_rel_path
            img_full_path.parent.mkdir(parents=True, exist_ok=True)
            with open(img_full_path, "wb") as f:
                f.write(base64.b64decode(img_b64))
            logger.debug(f"保存 Markdown 图片: {img_full_path}")

        return str(md_file_path)


# 创建全局客户端实例
_paddle_ocr_client: Optional[PaddleOCRClient] = None


def get_paddle_ocr_client() -> PaddleOCRClient:
    """获取全局 PaddleOCR 客户端实例"""
    global _paddle_ocr_client
    if _paddle_ocr_client is None:
        _paddle_ocr_client = PaddleOCRClient()
    return _paddle_ocr_client
