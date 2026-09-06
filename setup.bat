@echo off
chcp 65001 >nul 2>&1
REM ============================================
REM 首次部署初始化脚本 (Windows)
REM 用途：安装依赖、构建前端、迁移数据库、创建管理员
REM ============================================

cd /d "%~dp0"

echo ============================================
echo   首次部署初始化
echo ============================================
echo.

REM 检查 Python
where python >nul 2>&1
if %errorlevel% neq 0 (
    echo ✗ 未找到 Python，请先安装 Python 3.10+
    pause
    exit /b 1
)
python --version

REM 检查 Node
where npm >nul 2>&1
if %errorlevel% neq 0 (
    echo ✗ 未找到 npm，请先安装 Node.js 18+
    pause
    exit /b 1
)
node --version
echo.

REM 安装 Python 依赖
echo [1/5] 安装 Python 依赖...
python -m pip install -r requirements.txt
echo.

REM 构建前端
echo [2/5] 构建前端...
cd frontend
call npm install
call npx vite build
cd ..
echo.

REM 数据库迁移
echo [3/5] 数据库迁移...
python manage.py migrate
echo.

REM 收集静态文件
echo [4/5] 收集静态文件...
python manage.py collectstatic --noinput
echo.

REM 创建管理员
echo [5/5] 创建管理员账号...
python manage.py createsuperuser

echo.
echo ============================================
echo   初始化完成！
echo   运行 start.bat 启动系统
echo ============================================
pause
