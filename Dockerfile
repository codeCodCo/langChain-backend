# 后端服务 Dockerfile
# 基于 Python 3.12-slim，使用 uv 管理依赖

FROM python:3.12-slim

WORKDIR /app

# 设置环境变量
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_SYSTEM_PYTHON=1 \
    UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple

# 安装系统依赖和 uv
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple uv

# 复制依赖文件
COPY pyproject.toml uv.lock ./

# 安装依赖（生产环境，不包含开发依赖）
RUN uv sync --frozen --no-dev

# 复制源代码
COPY src/ ./src/

# 暴露端口
EXPOSE 8000

# 启动命令（使用 uv run 确保在虚拟环境中执行）
CMD uv run uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --workers ${UVICORN_WORKERS:-4}
