# 运行镜像：Linux + python3 + pymongo（web/server.py 只用标准库，额外只装 pymongo）
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# 唯一第三方依赖：官方 MongoDB Driver
RUN pip install "pymongo==4.10.1"

# 只拷运行需要的目录（docs/report/SYNC 等不进镜像，见 .dockerignore）
COPY data/ data/
COPY db/ db/
COPY server/ server/
COPY web/ web/
COPY tests/ tests/
COPY deploy/ deploy/

RUN chmod +x deploy/docker-entrypoint.sh

EXPOSE 8080

# 启动：等 MongoDB 就绪 -> 空库则导入数据并建索引 -> 起网关（live 模式）
ENTRYPOINT ["sh", "deploy/docker-entrypoint.sh"]
