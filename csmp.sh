#!/bin/bash
# ============================================
# CSMP 充电桩合同与结算管理系统 - 服务管理脚本 (Linux/macOS)
# 用法:
#   ./csmp.sh start    启动服务
#   ./csmp.sh stop     停止服务
#   ./csmp.sh restart  重启服务
#   ./csmp.sh status   查看状态
#   ./csmp.sh backup   备份数据库（自动停止→备份→重启）
# ============================================

set -e

# 进入项目根目录
cd "$(dirname "$0")"
PROJECT_DIR="$(pwd)"
PID_FILE="$PROJECT_DIR/.service.pid"
DB_FILE="$PROJECT_DIR/db.sqlite3"
BACKUP_DIR="$PROJECT_DIR/backups"
PORT=8000

# 颜色输出
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

info()  { echo -e "${CYAN}[INFO]${NC}  $1"; }
ok()    { echo -e "${GREEN}[OK]${NC}    $1"; }
warn()  { echo -e "${YELLOW}[WARN]${NC}  $1"; }
err()   { echo -e "${RED}[ERROR]${NC} $1"; }

# ---------- 检查环境 ----------
check_env() {
    if command -v python3 &> /dev/null; then
        PYTHON=python3
    elif command -v python &> /dev/null; then
        PYTHON=python
    else
        err "未找到 Python，请先安装 Python 3.10+"
        exit 1
    fi
}

# ---------- 检查服务是否在运行 ----------
is_running() {
    if [ -f "$PID_FILE" ]; then
        local pid=$(cat "$PID_FILE")
        if kill -0 "$pid" 2>/dev/null; then
            return 0
        fi
    fi
    # 清理失效的 PID 文件
    rm -f "$PID_FILE"
    return 1
}

get_pid() {
    if [ -f "$PID_FILE" ]; then
        cat "$PID_FILE"
    fi
}

# ---------- 安装依赖并构建 ----------
prepare() {
    info "检查依赖..."
    $PYTHON -m pip install -r requirements.txt -q 2>&1 | grep -v "already satisfied" || true

    # 构建前端（仅在 dist 不存在或源码更新时）
    if [ ! -f "frontend/dist/index.html" ] || [ "$(find frontend/src -newer frontend/dist/index.html -print -quit 2>/dev/null)" ]; then
        info "构建前端..."
        cd frontend
        if [ ! -d "node_modules" ]; then
            npm install 2>&1 | tail -3
        fi
        npx vite build 2>&1 | tail -3
        cd "$PROJECT_DIR"
    fi

    info "数据库迁移..."
    $PYTHON manage.py migrate 2>&1 | grep -E "Applying|Operations|No migrations" || true

    info "收集静态文件..."
    $PYTHON manage.py collectstatic --noinput 2>&1 || true
}

# ---------- 启动服务 ----------
start_service() {
    if is_running; then
        warn "服务已在运行中 (PID: $(get_pid))"
        print_status
        return 0
    fi

    check_env
    info "准备环境..."
    prepare

    info "启动服务 (端口 $PORT)..."
    nohup $PYTHON manage.py runserver 0.0.0.0:$PORT > "$PROJECT_DIR/service.log" 2>&1 &
    echo $! > "$PID_FILE"
    sleep 2

    if is_running; then
        echo ""
        echo "============================================"
        ok "系统已启动！"
        echo ""
        echo "  访问地址: http://localhost:$PORT"
        echo "  管理后台: http://localhost:$PORT/admin/"
        echo "  运行日志: $PROJECT_DIR/service.log"
        echo "============================================"
    else
        err "服务启动失败，请查看日志: $PROJECT_DIR/service.log"
        tail -20 "$PROJECT_DIR/service.log" 2>/dev/null || true
        exit 1
    fi
}

# ---------- 停止服务 ----------
stop_service() {
    if ! is_running; then
        warn "服务未在运行"
        return 0
    fi

    local pid=$(get_pid)
    info "停止服务 (PID: $pid)..."
    kill "$pid" 2>/dev/null || true

    # 等待进程退出（最多5秒）
    for i in $(seq 1 5); do
        if ! kill -0 "$pid" 2>/dev/null; then
            break
        fi
        sleep 1
    done

    # 如果还没退出，强制杀掉
    if kill -0 "$pid" 2>/dev/null; then
        warn "进程未响应，强制终止..."
        kill -9 "$pid" 2>/dev/null || true
        sleep 1
    fi

    rm -f "$PID_FILE"
    ok "服务已停止"
}

# ---------- 重启服务 ----------
restart_service() {
    info "重启服务..."
    stop_service
    sleep 1
    start_service
}

# ---------- 查看状态 ----------
print_status() {
    echo ""
    echo "============================================"
    echo "  CSMP 服务状态"
    echo "============================================"

    if is_running; then
        local pid=$(get_pid)
        ok "运行状态: 正在运行"
        echo "  PID:     $pid"
        echo "  端口:    $PORT"
        echo "  访问:    http://localhost:$PORT"

        # 检查端口是否可访问
        if command -v curl &> /dev/null; then
            local code=$(curl -s -o /dev/null -w "%{http_code}" "http://localhost:$PORT/" --max-time 3 2>/dev/null || echo "000")
            if [ "$code" = "200" ]; then
                ok "HTTP 响应: 正常 ($code)"
            else
                warn "HTTP 响应: 异常 ($code)"
            fi
        fi
    else
        err "运行状态: 已停止"
    fi

    # 数据库文件信息
    if [ -f "$DB_FILE" ]; then
        local size=$(du -h "$DB_FILE" | cut -f1)
        local mtime=$(stat -c '%y' "$DB_FILE" 2>/dev/null | cut -d'.' -f1 || stat -f '%Sm' "$DB_FILE" 2>/dev/null || echo "未知")
        echo "  数据库:  $size (最后修改: $mtime)"
    else
        warn "数据库:  未找到 db.sqlite3"
    fi

    # 备份文件信息
    if [ -d "$BACKUP_DIR" ]; then
        local count=$(ls -1 "$BACKUP_DIR"/*.sqlite3 2>/dev/null | wc -l)
        if [ "$count" -gt 0 ]; then
            local latest=$(ls -t "$BACKUP_DIR"/*.sqlite3 2>/dev/null | head -1)
            local latest_name=$(basename "$latest")
            local latest_size=$(du -h "$latest" | cut -f1)
            echo "  备份数:  $count 份 (最新: $latest_name, $latest_size)"
        else
            echo "  备份数:  0 份"
        fi
    else
        echo "  备份数:  0 份"
    fi

    echo "============================================"
    echo ""
}

# ---------- 备份数据库 ----------
backup_db() {
    info "开始数据库备份..."

    # 创建备份目录
    mkdir -p "$BACKUP_DIR"

    local was_running=false
    if is_running; then
        warn "服务正在运行，先停止服务以防止数据库文件损坏..."
        stop_service
        was_running=true
        sleep 1
    fi

    local timestamp=$(date +"%Y%m%d_%H%M%S")
    local backup_file="$BACKUP_DIR/db_${timestamp}.sqlite3"

    if [ -f "$DB_FILE" ]; then
        cp "$DB_FILE" "$backup_file"
        local size=$(du -h "$backup_file" | cut -f1)
        echo ""
        echo "============================================"
        ok "数据库备份成功！"
        echo "  备份路径: $backup_file"
        echo "  文件大小: $size"
        echo "============================================"
    else
        err "数据库文件不存在: $DB_FILE"
    fi

    # 清理旧备份（保留最近 30 份）
    local count=$(ls -1 "$BACKUP_DIR"/*.sqlite3 2>/dev/null | wc -l)
    if [ "$count" -gt 30 ]; then
        info "清理旧备份（保留最近 30 份）..."
        ls -t "$BACKUP_DIR"/*.sqlite3 | tail -n +31 | xargs rm -f
    fi

    # 如果之前在运行，自动重启
    if [ "$was_running" = true ]; then
        info "恢复服务运行..."
        start_service
    fi
}

# ---------- 主入口 ----------
case "$1" in
    start)
        echo ""
        check_env
        start_service
        ;;
    stop)
        stop_service
        ;;
    restart)
        check_env
        restart_service
        ;;
    status)
        print_status
        ;;
    backup)
        backup_db
        ;;
    *)
        echo ""
        echo "CSMP 充电桩合同与结算管理系统 - 服务管理"
        echo ""
        echo "用法: ./csmp.sh <命令>"
        echo ""
        echo "命令:"
        echo "  start     启动服务（自动检查依赖、构建前端、迁移数据库）"
        echo "  stop      停止服务"
        echo "  restart   重启服务"
        echo "  status    查看服务运行状态、数据库信息、备份信息"
        echo "  backup    备份数据库（自动停止→备份→恢复运行）"
        echo ""
        ;;
esac
