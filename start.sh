#!/bin/bash
# ============================================
# 充电桩合同与结算管理系统 - 一键启动脚本 (Linux/macOS)
# ============================================

set -e

# 进入项目根目录
cd "$(dirname "$0")"
PROJECT_DIR="$(pwd)"
cd "$PROJECT_DIR"

echo "============================================"
echo "  充电桩合同与结算管理系统"
echo "============================================"
echo ""

# ---------- 1. 检查 Python ----------
echo "[1/6] 检查 Python 环境..."
if command -v python3 &> /dev/null; then
    PYTHON=python3
elif command -v python &> /dev/null; then
    PYTHON=python
else
    echo "  ✗ 未找到 Python，请先安装 Python 3.10+"
    exit 1
fi
echo "  ✓ Python: $($PYTHON --version 2>&1)"

# ---------- 2. 安装 Python 依赖 ----------
echo ""
echo "[2/6] 安装 Python 依赖..."
if [ -f "requirements.txt" ]; then
    $PYTHON -m pip install -r requirements.txt -q 2>&1 | grep -v "already satisfied" || true
    echo "  ✓ Python 依赖安装完成"
else
    echo "  ✗ 未找到 requirements.txt"
    exit 1
fi

# ---------- 3. 安装前端依赖并构建 ----------
echo ""
echo "[3/6] 构建前端..."
if command -v npm &> /dev/null; then
    cd frontend
    if [ ! -d "node_modules" ]; then
        echo "  安装前端依赖..."
        npm install 2>&1 | tail -5
    fi
    echo "  构建前端资源..."
    npx vite build 2>&1 | tail -3
    cd "$PROJECT_DIR"
    echo "  ✓ 前端构建完成"
else
    echo "  ✗ 未找到 npm，请先安装 Node.js 18+"
    exit 1
fi

# ---------- 4. 数据库迁移 ----------
echo ""
echo "[4/6] 数据库迁移..."
$PYTHON manage.py migrate 2>&1 | grep -E "Applying|Operations|No migrations" || true
echo "  ✓ 数据库迁移完成"

# ---------- 5. 收集静态文件 ----------
echo ""
echo "[5/6] 收集静态文件..."
$PYTHON manage.py collectstatic --noinput -q 2>&1 || true
echo "  ✓ 静态文件收集完成"

# ---------- 6. 启动服务 ----------
echo ""
echo "[6/6] 启动服务..."
echo ""
echo "============================================"
echo "  系统已启动！"
echo ""
echo "  访问地址: http://localhost:8000"
echo "  管理后台: http://localhost:8000/admin/"
echo ""
echo "  按 Ctrl+C 停止服务"
echo "============================================"
echo ""

$PYTHON manage.py runserver 0.0.0.0:8000
