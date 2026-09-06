#!/bin/bash
# ============================================
# 首次部署初始化脚本 (Linux/macOS)
# 用途：安装依赖、构建前端、迁移数据库、创建管理员
# ============================================

set -e
cd "$(dirname "$0")"
PROJECT_DIR="$(pwd)"

echo "============================================"
echo "  首次部署初始化"
echo "============================================"
echo ""

# 检查 Python
if command -v python3 &> /dev/null; then
    PYTHON=python3
elif command -v python &> /dev/null; then
    PYTHON=python
else
    echo "✗ 未找到 Python，请先安装 Python 3.10+"
    exit 1
fi
echo "✓ Python: $($PYTHON --version 2>&1)"

# 检查 Node
if ! command -v npm &> /dev/null; then
    echo "✗ 未找到 npm，请先安装 Node.js 18+"
    exit 1
fi
echo "✓ Node: $(node --version 2>&1)"
echo ""

# 安装 Python 依赖
echo "[1/5] 安装 Python 依赖..."
$PYTHON -m pip install -r requirements.txt
echo ""

# 构建前端
echo "[2/5] 构建前端..."
cd frontend
npm install
npx vite build
cd "$PROJECT_DIR"
echo ""

# 数据库迁移
echo "[3/5] 数据库迁移..."
$PYTHON manage.py migrate
echo ""

# 收集静态文件
echo "[4/5] 收集静态文件..."
$PYTHON manage.py collectstatic --noinput
echo ""

# 创建管理员
echo "[5/5] 创建管理员账号..."
$PYTHON manage.py createsuperuser

echo ""
echo "============================================"
echo "  初始化完成！"
echo "  运行 ./start.sh 启动系统"
echo "============================================"
