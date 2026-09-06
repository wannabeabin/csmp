@echo off
chcp 65001 >nul 2>&1
REM ============================================
REM 充电桩合同与结算管理系统 - 一键启动脚本 (Windows)
REM ============================================

cd /d "%~dp0"

echo ============================================
echo   充电桩合同与结算管理系统
echo ============================================
echo.

REM ---------- 1. 检查 Python ----------
echo [1/6] 检查 Python 环境...
where python >nul 2>&1
if %errorlevel% neq 0 (
    echo   ✗ 未找到 Python，请先安装 Python 3.10+
    pause
    exit /b 1
)
python --version
echo   ✓ Python 检查通过
echo.

REM ---------- 2. 安装 Python 依赖 ----------
echo [2/6] 安装 Python 依赖...
if exist "requirements.txt" (
    python -m pip install -r requirements.txt -q
    echo   ✓ Python 依赖安装完成
) else (
    echo   ✗ 未找到 requirements.txt
    pause
    exit /b 1
)
echo.

REM ---------- 3. 安装前端依赖并构建 ----------
echo [3/6] 构建前端...
where npm >nul 2>&1
if %errorlevel% neq 0 (
    echo   ✗ 未找到 npm，请先安装 Node.js 18+
    pause
    exit /b 1
)
cd frontend
if not exist "node_modules" (
    echo   安装前端依赖...
    call npm install
)
echo   构建前端资源...
call npx vite build
cd ..
echo   ✓ 前端构建完成
echo.

REM ---------- 4. 数据库迁移 ----------
echo [4/6] 数据库迁移...
python manage.py migrate
echo   ✓ 数据库迁移完成
echo.

REM ---------- 5. 收集静态文件 ----------
echo [5/6] 收集静态文件...
python manage.py collectstatic --noinput
echo   ✓ 静态文件收集完成
echo.

REM ---------- 6. 启动服务 ----------
echo [6/6] 启动服务...
echo.
echo ============================================
echo   系统已启动！
echo.
echo   访问地址: http://localhost:8000
echo   管理后台: http://localhost:8000/admin/
echo.
echo   按 Ctrl+C 停止服务
echo ============================================
echo.

python manage.py runserver 0.0.0.0:8000
pause
