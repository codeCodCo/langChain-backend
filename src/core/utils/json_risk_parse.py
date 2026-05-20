import json

from json_repair import repair_json

from src.core.config import logger


def parse_risk_json(content: str) -> list[dict]:
    """解析风险JSON，三层容错修复。"""
    # 清洗内容
    cleaned = _clean_json_content(content)

    # 第一层：标准解析
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # 第二层：json_repair自动修复
    try:
        repaired = repair_json(cleaned, ensure_ascii=False)
        if isinstance(repaired, str):
            data = json.loads(repaired)
        else:
            data = repaired
        return data if isinstance(data, list) else [data]
    except Exception as e:
        logger.error(f"json_repair失败: {e}")

    # 第三层：正则兜底，提取单个风险对象
    pattern = r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}'
    import re
    matches = re.findall(pattern, content, re.DOTALL)
    risks = []
    for match in matches:
        try:
            risk = json.loads(match)
            if"title"in risk and"level"in risk:
                risks.append(risk)
        except:
            continue
    return risks


def _clean_json_content(content: str) -> str:
    """清洗JSON内容，去除Markdown包装和无关文本。"""
    cleaned = content.strip()

    # 去除Markdown代码块包装
    cleaned = cleaned.replace("```json", "").replace("```", "").strip()

    # 智能提取：找到第一个'['和配对的最后一个']'
    # 处理模型在JSON前后添加说明文字的情况
    start_idx = cleaned.find("[")
    if start_idx != -1:
        bracket_count = 0
        end_idx = -1
        for i in range(start_idx, len(cleaned)):
            if cleaned[i] == "[":
                bracket_count += 1
            elif cleaned[i] == "]":
                bracket_count -= 1
                if bracket_count == 0:
                    end_idx = i + 1
                    break
        if end_idx > start_idx:
            cleaned = cleaned[start_idx:end_idx]

    return cleaned