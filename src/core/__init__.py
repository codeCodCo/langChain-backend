"""
核心模块
"""
__all__ = [
    "llm",
    "agent",
    "db",
]

# 延迟导入以避免循环依赖
def __getattr__(name: str):
    import importlib
    import os
    # 使用正确的模块路径
    full_module_name = f"core.{name}"
    # 规范化路径（处理 Windows 路径分隔符）
    full_module_name = full_module_name.replace("\\", ".")
    module = importlib.import_module(full_module_name)
    return module