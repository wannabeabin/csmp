# ---------- 前端构建 ----------
FROM node:20-alpine AS frontend-builder

# 与开发环境保持一致，用 pnpm 解析依赖；
# npm 10 在解析这套依赖（xlsx / element-plus 等）时会报 edgesOut 异常。
RUN npm install -g pnpm@10

WORKDIR /build

COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

COPY frontend/ ./
RUN pnpm build


# ---------- 运行时 ----------
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY . .
COPY --from=frontend-builder /build/dist ./frontend/dist

# 收集静态文件到 STATIC_ROOT：生产环境 /static/ 由这里提供，
# 漏了这步 admin 后台会完全没有样式（只有前端 dist 的 JS/CSS）
RUN python manage.py collectstatic --noinput

RUN mkdir -p /app/data /app/media /app/logs /app/backups

EXPOSE 8000

# 用 Python 内置库探活，避免为 curl 引入 apt 层
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health/', timeout=3).status == 200 else 1)"

# 启动前自动迁移，避免容器起来了但表不存在
CMD ["sh", "-c", "python manage.py migrate --noinput && exec python -m gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers ${GUNICORN_WORKERS:-2} --timeout 120 --access-logfile - --error-logfile -"]
