@echo off
REM ============================================
REM CSMP 充电桩合同与结算管理系统 - 服务管理脚本 (Windows)
REM 用法:
REM   csmp.bat start    启动服务
REM   csmp.bat stop     停止服务
REM   csmp.bat restart  重启服务
REM   csmp.bat status   查看状态
REM   csmp.bat backup   备份数据库（自动停止→备份→重启）
REM ============================================

cd /d "%~dp0"
set "PROJECT_DIR=%cd%"
set "PID_FILE=%PROJECT_DIR%\.service.pid"
set "DB_FILE=%PROJECT_DIR%\db.sqlite3"
set "BACKUP_DIR=%PROJECT_DIR%\backups"
set "PORT=8000"
set "PYTHON=python"

REM ---------- 检查 Python 环境 ----------
:check_env
%PYTHON% --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] 未找到 Python，请先安装 Python 3.10+ 并添加到 PATH
    pause
    exit /b 1
)

REM 检查 Django 是否已安装
%PYTHON% -c "import django; print(django.VERSION)" >nul 2>&1
if %errorlevel% neq 0 (
    set "NEED_INSTALL=1"
) else (
    set "NEED_INSTALL="
)
goto :eof

if "%1"=="" goto :usage
if "%1"=="start" goto :start
if "%1"=="stop" goto :stop
if "%1"=="restart" goto :restart
if "%1"=="status" goto :status
if "%1"=="backup" goto :backup
goto :usage

REM ============================================
REM 检查服务是否在运行
REM ============================================
:check_running
if not exist "%PID_FILE%" (
    set "RUNNING=0"
    goto :eof
)
set /p PID=<"%PID_FILE%"
tasklist /fi "PID eq %PID%" 2>nul | findstr "%PID%" >nul
if %errorlevel% neq 0 (
    del /f /q "%PID_FILE%" 2>nul
    set "RUNNING=0"
    goto :eof
)
set "RUNNING=1"
goto :eof

REM ============================================
REM 安装依赖并构建
REM ============================================
:prepare
if defined NEED_INSTALL (
    echo [INFO]  安装依赖...
    %PYTHON% -m pip install -r requirements.txt
    if %errorlevel% neq 0 (
        echo [ERROR] 依赖安装失败，请检查网络连接或手动执行：pip install -r requirements.txt
        pause
        exit /b 1
    )
    set "NEED_INSTALL="
) else (
    echo [INFO]  检查依赖...
    %PYTHON% -m pip install -r requirements.txt -q >nul 2>&1
)

if not exist "frontend\dist\index.html" (
    echo [INFO]  构建前端...
    pushd frontend
    if not exist "node_modules" call npm install 2>nul
    call npx vite build 2>nul
    popd
) else (
    REM 检查源码是否比 dist 新
    for /f "delims=" %%i in ('dir /b /s frontend\src\*.vue frontend\src\*.js 2^>nul ^| findstr /v node_modules') do (
        if "%%~ti" GTR "frontend\dist\index.html" (
            set "NEED_BUILD=1"
        )
    )
    if defined NEED_BUILD (
        echo [INFO]  源码已更新，重新构建前端...
        pushd frontend
        call npx vite build 2>nul
        popd
        set "NEED_BUILD="
    )
)

echo [INFO]  数据库迁移...
%PYTHON% manage.py migrate 2>nul
echo [INFO]  收集静态文件...
%PYTHON% manage.py collectstatic --noinput 2>nul
goto :eof

REM ============================================
REM 启动服务
REM ============================================
:start
call :check_running
if "%RUNNING%"=="1" (
    echo [WARN]  服务已在运行中 ^(PID: %PID%^)
    goto :status
)

call :check_env
call :prepare

echo [INFO]  启动服务 ^(端口 %PORT%^)...
start /b "" %PYTHON% manage.py runserver 0.0.0.0:%PORT > "%PROJECT_DIR%\service.log" 2>&1

REM 获取最新启动的 python 进程 PID
for /f "tokens=2" %%i in ('tasklist /fi "imagename eq python.exe" /fo list 2^>nul ^| findstr "PID"') do (
    set "PID=%%i"
)
echo %PID%> "%PID_FILE%"
timeout /t 3 /nobreak >nul

call :check_running
if "%RUNNING%"=="1" (
    echo.
    echo ============================================
    echo [OK]    系统已启动！
    echo.
    echo   访问地址: http://localhost:%PORT%
    echo   管理后台: http://localhost:%PORT%/admin/
    echo   运行日志: %PROJECT_DIR%\service.log
    echo ============================================
) else (
    echo [ERROR] 服务启动失败，请查看日志: %PROJECT_DIR%\service.log
    type "%PROJECT_DIR%\service.log" 2>nul
)
goto :eof

REM ============================================
REM 停止服务
REM ============================================
:stop
call :check_running
if "%RUNNING%"=="0" (
    echo [WARN]  服务未在运行
    goto :eof
)

echo [INFO]  停止服务 ^(PID: %PID%^)...
taskkill /pid %PID% /f 2>nul
timeout /t 2 /nobreak >nul

del /f /q "%PID_FILE%" 2>nul
echo [OK]    服务已停止
goto :eof

REM ============================================
REM 重启服务
REM ============================================
:restart
echo [INFO]  重启服务...
call :stop
timeout /t 1 /nobreak >nul
call :start
goto :eof

REM ============================================
REM 查看状态
REM ============================================
:status
echo.
echo ============================================
echo   CSMP 服务状态
echo ============================================

call :check_running
if "%RUNNING%"=="1" (
    echo [OK]    运行状态: 正在运行
    echo   PID:     %PID%
    echo   端口:    %PORT%
    echo   访问:    http://localhost:%PORT%

    REM 检查端口是否可访问
    powershell -command "try { $r = Invoke-WebRequest -Uri 'http://localhost:%PORT%/' -TimeoutSec 3 -UseBasicParsing; Write-Host '  HTTP 响应: 正常 ('$($r.StatusCode')' } catch { Write-Host '  HTTP 响应: 异常' }" 2>nul
) else (
    echo [ERROR] 运行状态: 已停止
)

REM 数据库文件信息
if exist "%DB_FILE%" (
    for %%A in ("%DB_FILE%") do (
        echo   数据库:  %%~zA bytes ^(最后修改: %%~tA^)
    )
) else (
    echo   数据库:  未找到 db.sqlite3
)

REM 备份文件信息
if exist "%BACKUP_DIR%" (
    dir /b "%BACKUP_DIR%\*.sqlite3" 2>nul | find /c /v "" > "%TEMP%\csmp_count.txt"
    set /p BACKUP_COUNT=<"%TEMP%\csmp_count.txt"
    del "%TEMP%\csmp_count.txt" 2>nul
    if "%BACKUP_COUNT%"=="" set "BACKUP_COUNT=0"
    echo   备份数:  %BACKUP_COUNT% 份
) else (
    echo   备份数:  0 份
)

echo ============================================
echo.
goto :eof

REM ============================================
REM 备份数据库
REM ============================================
:backup
echo [INFO]  开始数据库备份...

REM 创建备份目录
if not exist "%BACKUP_DIR%" mkdir "%BACKUP_DIR%"

set "WAS_RUNNING=0"
call :check_running
if "%RUNNING%"=="1" (
    echo [WARN]  服务正在运行，先停止服务以防止数据库文件损坏...
    call :stop
    set "WAS_RUNNING=1"
    timeout /t 1 /nobreak >nul
)

REM 生成备份文件名
for /f "tokens=2 delims==" %%a in ('wmic OS Get localdatetime ^| find "="') do set "datetime=%%a"
set "TIMESTAMP=%datetime:~0,8%_%datetime:~8,6%"
set "BACKUP_FILE=%BACKUP_DIR%\db_%TIMESTAMP%.sqlite3"

if exist "%DB_FILE%" (
    copy "%DB_FILE%" "%BACKUP_FILE%" >nul 2>&1
    for %%A in ("%BACKUP_FILE%") do set "BKP_SIZE=%%~zA"
    echo.
    echo ============================================
    echo [OK]    数据库备份成功！
    echo   备份路径: %BACKUP_FILE%
    echo   文件大小: %BKP_SIZE% bytes
    echo ============================================
) else (
    echo [ERROR] 数据库文件不存在: %DB_FILE%
)

REM 清理旧备份（保留最近30份）
for /f "skip=30 tokens=*" %%i in ('dir /b /o-d "%BACKUP_DIR%\*.sqlite3" 2^>nul') do (
    del /f /q "%BACKUP_DIR%\%%i" 2>nul
)

REM 如果之前在运行，自动重启
if "%WAS_RUNNING%"=="1" (
    echo [INFO]  恢复服务运行...
    call :start
)
goto :eof

REM ============================================
REM 用法说明
REM ============================================
:usage
echo.
echo CSMP 充电桩合同与结算管理系统 - 服务管理
echo.
echo 用法: csmp.bat ^<命令^>
echo.
echo 命令:
echo   start     启动服务（自动检查依赖、构建前端、迁移数据库）
echo   stop      停止服务
echo   restart   重启服务
echo   status    查看服务运行状态、数据库信息、备份信息
echo   backup    备份数据库（自动停止→备份→恢复运行）
echo.
goto :eof
