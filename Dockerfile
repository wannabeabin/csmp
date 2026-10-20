# ---------- 前端构建 ----------
FROM node:20-alpine AS frontend-builder

# 与开发环境保持一致，用 pnpm 解析依赖；
# npm 10 在解析这套依赖（xlsx / element-plus 等）时会报 edgesOut 异常。
RUN npm install -g pnpm@9

WORKDIR /build

COPY frontend/package.json ./
RUN pnpm install --no-frozen-lockfile

COPY frontend/ ./
RUN pnpm build


# ---------- 运行时 ----------
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# curl 用于容器健康检查
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY . .
COPY --from=frontend-builder /build/dist ./frontend/dist

RUN mkdir -p /app/data /app/media /app/logs /app/backups

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/health/ || exit 1

# 启动前自动迁移，避免容器起来了但表不存在
CMD ["sh", "-c", "python manage.py migrate --noinput && exec python -m gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers ${GUNICORN_WORKERS:-2} --timeout 120 --access-logfile - --error-logfile -"]
