#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CSMP 充电桩合同与结算管理系统 - 服务管理脚本
跨平台支持：Windows / Linux / macOS

用法:
    python cli.py start      启动服务
    python cli.py stop       停止服务
    python cli.py restart    重启服务
    python cli.py status     查看状态
    python cli.py backup     备份数据库（自动停止→备份→恢复运行）
"""

import os
import sys
import time
import subprocess
from pathlib import Path

# ---------- 基础配置 ----------
BASE_DIR = Path(__file__).resolve().parent
PID_FILE = BASE_DIR / '.service.pid'
DB_FILE = BASE_DIR / 'db.sqlite3'
BACKUP_DIR = BASE_DIR / 'backups'
LOG_FILE = BASE_DIR / 'service.log'
PORT = 8000


# ---------- 工具函数 ----------
def _info(msg):
    print(f'\033[36m[INFO]\033[0m  {msg}')

def _ok(msg):
    print(f'\033[32m[OK]\033[0m    {msg}')

def _warn(msg):
    print(f'\033[33m[WARN]\033[0m  {msg}')

def _err(msg):
    print(f'\033[31m[ERROR]\033[0m {msg}')


def _is_windows():
    return sys.platform.startswith('win')


def _check_python():
    """检查 Python 和 Django 是否可用"""
    try:
        import django  # noqa: F401
        return True, None
    except ImportError:
        return False, 'Django 未安装'


def _is_running():
    """检查服务是否在运行，返回 (是否运行, PID)"""
    if not PID_FILE.exists():
        return False, None

    try:
        pid = int(PID_FILE.read_text().strip())
    except (ValueError, OSError):
        PID_FILE.unlink(missing_ok=True)
        return False, None

    # 检查进程是否存活
    if _is_windows():
        try:
            result = subprocess.run(
                ['tasklist', '/fi', f'PID eq {pid}', '/fo', 'csv', '/nh'],
                capture_output=True, text=True
            )
            if str(pid) in result.stdout:
                return True, pid
        except Exception:
            pass
    else:
        try:
            os.kill(pid, 0)
            return True, pid
        except (OSError, ProcessLookupError):
            pass

    # 进程不存在，清理 PID 文件
    PID_FILE.unlink(missing_ok=True)
    return False, None


def _install_deps():
    """安装 Python 依赖"""
    _info('安装依赖...')
    req_file = BASE_DIR / 'requirements.txt'
    if not req_file.exists():
        _err('找不到 requirements.txt')
        return False

    result = subprocess.run(
        [sys.executable, '-m', 'pip', 'install', '-r', str(req_file)],
        cwd=str(BASE_DIR)
    )
    if result.returncode != 0:
        _err('依赖安装失败，请检查网络连接')
        return False
    return True


def _build_frontend():
    """构建前端"""
    dist_dir = BASE_DIR / 'frontend' / 'dist'
    src_dir = BASE_DIR / 'frontend' / 'src'
    dist_index = dist_dir / 'index.html'

    # 判断是否需要构建
    need_build = not dist_index.exists()
    if not need_build and src_dir.exists():
        # 检查源码是否比 dist 新
        dist_mtime = dist_index.stat().st_mtime
        for root, _, files in os.walk(src_dir):
            for f in files:
                if f.endswith(('.vue', '.js', '.ts', '.css')):
                    fpath = Path(root) / f
                    if fpath.stat().st_mtime > dist_mtime:
                        need_build = True
                        break
            if need_build:
                break

    if not need_build:
        return True

    _info('构建前端...')
    frontend_dir = BASE_DIR / 'frontend'
    if not frontend_dir.exists():
        _warn('找不到 frontend 目录，跳过前端构建')
        return True

    # 检查 node
    try:
        subprocess.run(['node', '--version'], capture_output=True, check=True)
    except (FileNotFoundError, subprocess.CalledProcessError):
        _err('未找到 Node.js，请先安装 Node.js 18+')
        return False

    # 安装依赖（如果需要）
    node_modules = frontend_dir / 'node_modules'
    if not node_modules.exists():
        _info('安装前端依赖...')
        result = subprocess.run(
            ['npm', 'install'],
            cwd=str(frontend_dir)
        )
        if result.returncode != 0:
            _err('前端依赖安装失败')
            return False

    # 构建
    result = subprocess.run(
        ['npx', 'vite', 'build'],
        cwd=str(frontend_dir)
    )
    if result.returncode != 0:
        _err('前端构建失败')
        return False
    return True


def _run_migrations():
    """执行数据库迁移"""
    _info('数据库迁移...')
    result = subprocess.run(
        [sys.executable, 'manage.py', 'migrate', '--noinput'],
        cwd=str(BASE_DIR),
        capture_output=True, text=True
    )
    if result.returncode != 0:
        _err('数据库迁移失败')
        print(result.stderr, file=sys.stderr)
        return False
    return True


def _collect_static():
    """收集静态文件"""
    _info('收集静态文件...')
    result = subprocess.run(
        [sys.executable, 'manage.py', 'collectstatic', '--noinput'],
        cwd=str(BASE_DIR),
        capture_output=True, text=True
    )
    if result.returncode != 0:
        _warn('静态文件收集失败（不影响运行）')
    return True


def _prepare():
    """环境准备：检查依赖、构建前端、迁移数据库"""
    # 检查 Django
    ok, reason = _check_python()
    if not ok:
        _info(f'{reason}，开始安装依赖...')
        if not _install_deps():
            return False

    # 构建前端
    if not _build_frontend():
        return False

    # 数据库迁移
    if not _run_migrations():
        return False

    # 收集静态文件
    _collect_static()

    return True


# ---------- 命令实现 ----------
def cmd_start():
    """启动服务"""
    running, pid = _is_running()
    if running:
        _warn(f'服务已在运行中 (PID: {pid})')
        cmd_status()
        return

    # 准备环境
    if not _prepare():
        sys.exit(1)

    _info(f'启动服务 (端口 {PORT})...')

    # 启动 Django
    log_f = open(LOG_FILE, 'w')
    cmd = [
        sys.executable, 'manage.py', 'runserver',
        f'0.0.0.0:{PORT}', '--noreload'
    ]

    if _is_windows():
        # Windows: 使用 DETACHED_PROCESS 让进程独立运行
        DETACHED_PROCESS = 0x00000008
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        proc = subprocess.Popen(
            cmd,
            cwd=str(BASE_DIR),
            stdout=log_f,
            stderr=subprocess.STDOUT,
            creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
        )
    else:
        # Linux/macOS: 使用 start_new_session
        proc = subprocess.Popen(
            cmd,
            cwd=str(BASE_DIR),
            stdout=log_f,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )

    # 写入 PID
    PID_FILE.write_text(str(proc.pid))

    # 等待启动
    time.sleep(2)

    running, pid = _is_running()
    if running:
        print()
        print('=' * 44)
        _ok('系统已启动！')
        print()
        print(f'  访问地址: http://localhost:{PORT}')
        print(f'  管理后台: http://localhost:{PORT}/admin/')
        print(f'  运行日志: {LOG_FILE}')
        print('=' * 44)
    else:
        _err(f'服务启动失败，请查看日志: {LOG_FILE}')
        if LOG_FILE.exists():
            print(LOG_FILE.read_text())
        sys.exit(1)


def cmd_stop():
    """停止服务"""
    running, pid = _is_running()
    if not running:
        _warn('服务未在运行')
        return

    _info(f'停止服务 (PID: {pid})...')

    if _is_windows():
        subprocess.run(['taskkill', '/pid', str(pid), '/f'], capture_output=True)
    else:
        try:
            os.kill(pid, 15)  # SIGTERM
            # 等待 5 秒
            for _ in range(50):
                try:
                    os.kill(pid, 0)
                    time.sleep(0.1)
                except (OSError, ProcessLookupError):
                    break
            else:
                # 还没死，强杀
                os.kill(pid, 9)  # SIGKILL
                time.sleep(1)
        except (OSError, ProcessLookupError):
            pass

    PID_FILE.unlink(missing_ok=True)
    _ok('服务已停止')


def cmd_restart():
    """重启服务"""
    _info('重启服务...')
    cmd_stop()
    time.sleep(1)
    cmd_start()


def cmd_status():
    """查看状态"""
    print()
    print('=' * 44)
    print('  CSMP 服务状态')
    print('=' * 44)

    running, pid = _is_running()
    if running:
        _ok('运行状态: 正在运行')
        print(f'  PID:     {pid}')
        print(f'  端口:    {PORT}')
        print(f'  访问:    http://localhost:{PORT}')

        # 简单 HTTP 检查
        try:
            import urllib.request
            req = urllib.request.Request(f'http://localhost:{PORT}/')
            resp = urllib.request.urlopen(req, timeout=3)
            _ok(f'HTTP 响应: 正常 ({resp.status})')
        except Exception:
            _warn('HTTP 响应: 异常')
    else:
        _err('运行状态: 已停止')

    # 数据库信息
    if DB_FILE.exists():
        size = DB_FILE.stat().st_size
        mtime = time.strftime('%Y-%m-%d %H:%M', time.localtime(DB_FILE.stat().st_mtime))
        print(f'  数据库:  {size:,} bytes (最后修改: {mtime})')
    else:
        _warn('数据库:  未找到 db.sqlite3')

    # 备份信息
    if BACKUP_DIR.exists():
        backups = sorted(BACKUP_DIR.glob('*.sqlite3'), key=lambda p: p.stat().st_mtime, reverse=True)
        print(f'  备份数:  {len(backups)} 份')
        if backups:
            latest = backups[0]
            size = latest.stat().st_size
            print(f'  最新:    {latest.name} ({size:,} bytes)')
    else:
        print(f'  备份数:  0 份')

    print('=' * 44)
    print()


def cmd_backup():
    """备份数据库"""
    _info('开始数据库备份...')

    BACKUP_DIR.mkdir(exist_ok=True)

    was_running = False
    running, pid = _is_running()
    if running:
        _warn('服务正在运行，先停止服务以防止数据库文件损坏...')
        cmd_stop()
        was_running = True
        time.sleep(1)

    if not DB_FILE.exists():
        _err(f'数据库文件不存在: {DB_FILE}')
        if was_running:
            _info('恢复服务运行...')
            cmd_start()
        sys.exit(1)

    # 生成备份文件
    timestamp = time.strftime('%Y%m%d_%H%M%S')
    backup_file = BACKUP_DIR / f'db_{timestamp}.sqlite3'

    import shutil
    shutil.copy2(DB_FILE, backup_file)

    size = backup_file.stat().st_size
    print()
    print('=' * 44)
    _ok('数据库备份成功！')
    print(f'  备份路径: {backup_file}')
    print(f'  文件大小: {size:,} bytes')
    print('=' * 44)

    # 清理旧备份（保留 30 份）
    backups = sorted(BACKUP_DIR.glob('*.sqlite3'), key=lambda p: p.stat().st_mtime, reverse=True)
    if len(backups) > 30:
        _info(f'清理旧备份（保留最近 30 份）...')
        for old in backups[30:]:
            old.unlink()

    # 如果之前在运行，恢复
    if was_running:
        _info('恢复服务运行...')
        cmd_start()


# ---------- 主入口 ----------
COMMANDS = {
    'start': cmd_start,
    'stop': cmd_stop,
    'restart': cmd_restart,
    'status': cmd_status,
    'backup': cmd_backup,
}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print()
        print('CSMP 充电桩合同与结算管理系统 - 服务管理')
        print()
        print('用法: python cli.py <命令>')
        print()
        print('命令:')
        print('  start     启动服务（自动检查依赖、构建前端、迁移数据库）')
        print('  stop      停止服务')
        print('  restart   重启服务')
        print('  status    查看服务运行状态、数据库信息、备份信息')
        print('  backup    备份数据库（自动停止→备份→恢复运行）')
        print()
        sys.exit(0 if len(sys.argv) < 2 else 1)

    cmd = sys.argv[1]
    COMMANDS[cmd]()


if __name__ == '__main__':
    main()
