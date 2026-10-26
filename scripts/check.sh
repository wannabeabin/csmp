#!/usr/bin/env bash
# 一键质量检查：后端系统检查、迁移一致性、单元测试 + 前端 lint 与构建
set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> 后端系统检查"
python3 manage.py check

echo "==> 迁移一致性（模型改动是否漏了 makemigrations）"
python3 manage.py makemigrations --check --dry-run

echo "==> 文档同步（模型改动是否漏了 schema.json / database.md）"
python3 scripts/docs.py check

echo "==> 后端单元测试"
python3 manage.py test --verbosity 1

echo "==> 前端 ESLint"
(cd frontend && pnpm lint)

echo "==> 前端构建"
(cd frontend && pnpm build)

echo "全部检查通过"
