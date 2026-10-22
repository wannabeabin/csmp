#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CSMP 充电桩合同与结算管理系统 - 服务管理脚本
跨平台支持：Windows / Linux / macOS

用法：
  双击运行          →  显示交互式菜单，输入数字选择功能
  命令行运行        →  python cli.py start
                    →  python cli.py stop
                    →  python cli.py restart
                    →  python cli.py status
                    →  python cli.py backup
"""

import os
import pathlib
import sys
import time
import shutil
import secrets
import string
import subprocess
import urllib.request
from pathlib import Path

# ---------- 基础配置 ----------
BASE_DIR = Path(__file__).resolve().parent
PID_FILE = BASE_DIR / '.service.pid'
DB_FILE = pathlib.Path(os.environ.get('SQLITE_PATH') or (BASE_DIR / 'db.sqlite3'))
BACKUP_DIR = BASE_DIR / 'backups'
LOG_FILE = BASE_DIR / 'service.log'
try:
    PORT = int(os.environ.get('PORT', '8000'))
except (ValueError, TypeError):
    PORT = 8000


# ---------- 终端颜色支持 ----------
def _enable_ansi_colors():
    """在 Windows 上启用 ANSI 转义码支持"""
    if sys.platform.startswith('win'):
        try:
            import ctypes
            from ctypes import wintypes
            kernel32 = ctypes.windll.kernel32
            STD_OUTPUT_HANDLE = wintypes.DWORD(-11)
            ENABLE_VIRTUAL_TERMINAL_PROCESSING = wintypes.DWORD(0x0004)

            # 设置函数签名，避免 64 位 handle 被截断为 32 位
            kernel32.GetStdHandle.restype = wintypes.HANDLE
            kernel32.GetStdHandle.argtypes = [wintypes.DWORD]
            kernel32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
            kernel32.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]

            h_stdout = kernel32.GetStdHandle(STD_OUTPUT_HANDLE)
            mode = wintypes.DWORD()
            if kernel32.GetConsoleMode(h_stdout, ctypes.byref(mode)):
                kernel32.SetConsoleMode(
                    h_stdout,
                    wintypes.DWORD(mode.value | ENABLE_VIRTUAL_TERMINAL_PROCESSING.value)
                )
        except Exception:
            pass


_enable_ansi_colors()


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


def _resolve_cmd(cmd):
    """解析命令的完整路径，处理 Windows 下 .cmd/.bat 后缀问题"""
    resolved = shutil.which(cmd)
    return resolved if resolved else cmd


def _run_cmd(args, cwd):
    """执行外部命令。Windows 下 .cmd/.bat 需经 cmd /c 运行，否则 CreateProcess 会报 WinError 193"""
    exe = _resolve_cmd(args[0])
    if _is_windows() and exe.lower().endswith(('.cmd', '.bat')):
        return subprocess.run(['cmd', '/c', exe] + args[1:], cwd=str(cwd))
    return subprocess.run([exe] + args[1:], cwd=str(cwd))


def _pause_before_exit():
    """交互模式或命令行失败时，退出前等待用户按键，防止窗口一闪而过"""
    print()
    try:
        input('按回车键退出...')
    except (EOFError, KeyboardInterrupt):
        pass


def _has_gunicorn():
    """当前 Python 环境是否安装了 gunicorn"""
    try:
        subprocess.run(
            [sys.executable, '-c', 'import gunicorn'],
            capture_output=True, check=True,
        )
        return True
    except (subprocess.CalledProcessError, OSError):
        return False


def _check_python():
    """检查 Python 和 Django 是否可用"""
    try:
        import django  # noqa: F401
        return True, None
    except Exception as e:
        return False, f'Django 未安装 ({e})'


# requirements.txt 中的顶层导入名 → pip 包名
# 只检查 Django 是不够的：从旧机器迁移环境、或项目升级新增依赖时，
# Django 在、新依赖不在，cli.py 会跳过安装，直到跑 migrate 才抛
# ModuleNotFoundError（现场看到的就是「数据库迁移失败」）。
REQUIRED_IMPORTS = {
    'django': 'Django',
    'rest_framework': 'djangorestframework',
    'drf_spectacular': 'drf-spectacular',
    'corsheaders': 'django-cors-headers',
    'django_filters': 'django-filter',
    'openpyxl': 'openpyxl',
    'psutil': 'psutil',
    'dotenv': 'python-dotenv',
}


def _missing_deps():
    """返回缺失依赖的 pip 包名列表，用于启动前补装"""
    import importlib.util

    missing = []
    for module, package in REQUIRED_IMPORTS.items():
        try:
            if importlib.util.find_spec(module) is None:
                missing.append(package)
        except (ImportError, ValueError):
            missing.append(package)
    return missing


def _get_psutil():
    """获取 psutil 模块，未安装则返回 None"""
    try:
        import psutil
        return psutil
    except ImportError:
        return None


def _is_running():
    """检查服务是否在运行，返回 (是否运行, PID)"""
    if not PID_FILE.exists():
        return False, None

    try:
        pid = int(PID_FILE.read_text().strip())
    except (ValueError, OSError):
        PID_FILE.unlink(missing_ok=True)
        return False, None

    if pid <= 0:
        PID_FILE.unlink(missing_ok=True)
        return False, None

    # 检查进程是否存活（优先用 psutil，跨平台统一）
    psutil = _get_psutil()
    if psutil is not None:
        try:
            proc = psutil.Process(pid)
            # 验证是不是我们的 Django 进程（检查命令行含 manage.py runserver）
            try:
                cmdline = proc.cmdline()
                cmdline_str = ' '.join(cmdline).lower()
                # 兼容两种启动方式：runserver（Windows/未装 gunicorn）与 gunicorn
                is_runserver = 'manage.py' in cmdline_str and 'runserver' in cmdline_str
                is_gunicorn = 'gunicorn' in cmdline_str and 'config.wsgi' in cmdline_str
                if is_runserver or is_gunicorn:
                    return True, pid
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                # 拿不到命令行就降级用进程名判断
                name = proc.name().lower()
                if 'python' in name:
                    return True, pid
        except psutil.NoSuchProcess:
            # 进程不存在，继续往下清理 PID 文件
            pass
        except psutil.AccessDenied:
            # 无权限查看，但进程肯定存在，不删 PID 文件
            return True, pid
    else:
        # psutil 未安装时的降级方案
        if not _is_windows():
            # Linux/macOS 用 os.kill 检测
            try:
                os.kill(pid, 0)
                return True, pid
            except ProcessLookupError:
                # 进程不存在，继续往下清理
                pass
            except OSError:
                # 其他错误（如权限），保守认为进程还在
                return True, pid
        else:
            # Windows 下没有 psutil 无法可靠检测进程
            # 保守认为进程可能还在，不删 PID 文件
            return True, pid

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

    base_cmd = [sys.executable, '-m', 'pip', 'install', '-r', str(req_file)]

    # 先尝试带 --break-system-packages（pip 23.0+ / PEP 668 环境），失败则降级
    result = subprocess.run(base_cmd + ['--break-system-packages'], cwd=str(BASE_DIR))
    if result.returncode == 0:
        return True

    # 降级：不带标志重试（老版本 pip 或 Windows 不需要此标志）
    _warn('带 --break-system-packages 安装失败，降级重试...')
    result = subprocess.run(base_cmd, cwd=str(BASE_DIR))
    if result.returncode == 0:
        return True

    _err('依赖安装失败，请检查网络连接')
    return False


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
    node_cmd = _resolve_cmd('node')
    try:
        subprocess.run([node_cmd, '--version'], capture_output=True, check=True)
    except (FileNotFoundError, subprocess.CalledProcessError):
        _err('未找到 Node.js，请先安装 Node.js 18+')
        return False

    # 安装依赖 / 构建：仓库统一用 pnpm（pnpm-lock.yaml），
    # 用 npm 会另生成 package-lock.json，并按另一套解析结果装包
    pnpm_cmd = shutil.which('pnpm')
    node_modules = frontend_dir / 'node_modules'
    if not node_modules.exists():
        _info('安装前端依赖...')
        try:
            if pnpm_cmd:
                result = _run_cmd(['pnpm', 'install'], frontend_dir)
            else:
                _warn('未找到 pnpm，回退到 npm 安装')
                result = _run_cmd(['npm', 'install'], frontend_dir)
        except FileNotFoundError:
            _err('未找到包管理器，请确保 Node.js 已正确安装')
            return False
        if result.returncode != 0:
            _err('前端依赖安装失败')
            return False

    # 构建
    try:
        if pnpm_cmd:
            result = _run_cmd(['pnpm', 'exec', 'vite', 'build'], frontend_dir)
        else:
            result = _run_cmd(['npx', 'vite', 'build'], frontend_dir)
    except FileNotFoundError:
        _err('未找到 npx/pnpm，请确保 Node.js 已正确安装')
        return False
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
        detail = f'{result.stdout or ""}{result.stderr or ""}'
        # 缺依赖的报错长得很像迁移失败（都在 Django 启动阶段抛出），
        # 这里单独点出来，避免用户去翻迁移文件和数据库
        if 'ModuleNotFoundError' in detail:
            import re
            match = re.search(r"No module named '([^']+)'", detail)
            name = match.group(1) if match else '未知模块'
            _warn(f'实际原因是缺少 Python 依赖：{name}')
            _warn('这不是迁移脚本的问题，请先执行：pip install -r requirements.txt')
        if result.stdout:
            print(result.stdout)
        if result.stderr:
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
        if result.stderr:
            print(result.stderr, file=sys.stderr)
    return True


def _generate_password(length=16):
    """生成随机初始密码（去掉易混淆的 0/O/1/l/I）"""
    alphabet = ''.join(
        c for c in (string.ascii_letters + string.digits) if c not in '0O1lI'
    )
    return ''.join(secrets.choice(alphabet) for _ in range(length))


def _ensure_admin():
    """首次部署时创建超级管理员

    用户名取 CSMP_ADMIN_USERNAME（默认 admin），密码取 CSMP_ADMIN_PASSWORD。
    未提供密码时随机生成并只打印一次 —— 不再使用 admin123 这类固定默认口令，
    否则任何知道项目的人都能在首次部署后直接登录超管。
    """
    username = os.environ.get('CSMP_ADMIN_USERNAME', 'admin')
    password = os.environ.get('CSMP_ADMIN_PASSWORD') or _generate_password()

    env = os.environ.copy()
    env['DJANGO_SUPERUSER_PASSWORD'] = password
    result = subprocess.run(
        [sys.executable, 'manage.py', 'createsuperuser', '--noinput',
         '--username', username, '--email', os.environ.get('CSMP_ADMIN_EMAIL', 'admin@example.com')],
        cwd=str(BASE_DIR), env=env, capture_output=True, text=True,
    )
    if result.returncode == 0:
        print()
        print('=' * 52)
        _warn(f'已创建超级管理员：{username}')
        _warn(f'初始密码：{password}')
        _warn('该密码只显示这一次，请登录后立即修改')
        print('=' * 52)


def _prepare():
    """环境准备：检查依赖、构建前端、迁移数据库"""
    # 逐个核对关键依赖，缺任意一个就整体补装一次
    missing = _missing_deps()
    if missing:
        _info(f'缺少依赖：{", ".join(missing)}，开始安装...')
        if not _install_deps():
            return False

    ok, reason = _check_python()
    if not ok:
        _err(f'{reason}，依赖安装后仍无法导入，请检查 Python 环境')
        return False

    # 构建前端
    if not _build_frontend():
        return False

    # 数据库迁移
    if not _run_migrations():
        return False

    # 首次部署确保默认管理员存在
    _ensure_admin()

    # 收集静态文件
    _collect_static()

    return True


# ---------- 命令实现 ----------
def cmd_start(skip_prepare=False):
    """启动服务。返回 True 表示成功，False 表示失败"""
    running, pid = _is_running()
    if running:
        _warn(f'服务已在运行中 (PID: {pid})')
        cmd_status()
        return True

    # 准备环境
    if not skip_prepare:
        if not _prepare():
            return False

    _info(f'启动服务 (端口 {PORT})...')

    # 二次检查：写 PID 前再确认一次，防止竞态
    running, _ = _is_running()
    if running:
        _warn('服务刚刚已被启动')
        cmd_status()
        return True

    # 启动服务：Linux/macOS 优先 gunicorn，Windows 回退 runserver
    if _is_windows():
        cmd = [sys.executable, 'manage.py', 'runserver', f'0.0.0.0:{PORT}', '--noreload']
    elif _has_gunicorn():
        try:
            workers = int(os.environ.get('GUNICORN_WORKERS', '2'))
        except (ValueError, TypeError):
            workers = 2
        _info(f'使用 gunicorn 启动（workers={max(workers, 1)}）')
        cmd = [
            sys.executable, '-m', 'gunicorn', 'config.wsgi:application',
            '--bind', f'0.0.0.0:{PORT}',
            '--workers', str(max(workers, 1)),
            '--timeout', '120',
            '--access-logfile', '-',
            '--error-logfile', '-',
        ]
    else:
        _warn('未安装 gunicorn，回退到 runserver（不建议生产使用）')
        _warn('安装后可获得多进程与超时保护：pip install gunicorn')
        cmd = [sys.executable, 'manage.py', 'runserver', f'0.0.0.0:{PORT}', '--noreload']

    proc = None
    log_f = None
    try:
        log_f = open(LOG_FILE, 'w', encoding='utf-8')
        if _is_windows():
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
            proc = subprocess.Popen(
                cmd,
                cwd=str(BASE_DIR),
                stdout=log_f,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

        # 写入 PID（进程已启动，立即写入）
        PID_FILE.write_text(str(proc.pid))
    except Exception as e:
        _err(f'启动进程失败: {e}')
        # 如果进程已启动但 PID 文件写入失败，尝试清理孤儿进程
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if LOG_FILE.exists():
            try:
                print(LOG_FILE.read_text(encoding='utf-8', errors='replace'))
            except Exception:
                pass
        return False
    finally:
        # 父进程关闭文件句柄，避免资源泄漏
        if log_f is not None:
            log_f.close()

    # 稍等一下再检查，确保进程没有瞬间崩溃
    time.sleep(2)

    # 验证启动成功：PID 匹配且进程存活
    running, pid = _is_running()
    if running and pid == proc.pid:
        print()
        print('=' * 44)
        _ok('系统已启动！')
        print()
        print(f'  访问地址: http://localhost:{PORT}')
        print(f'  管理后台: http://localhost:{PORT}/admin/')
        print(f'  运行日志: {LOG_FILE}')
        print('=' * 44)
        return True
    else:
        # 启动失败，清理 PID 文件（如果还是我们写的那个）
        try:
            if PID_FILE.exists():
                current_pid = int(PID_FILE.read_text().strip())
                if current_pid == proc.pid:
                    PID_FILE.unlink(missing_ok=True)
        except (ValueError, OSError):
            pass
        _err(f'服务启动失败，请查看日志: {LOG_FILE}')
        if LOG_FILE.exists():
            try:
                print(LOG_FILE.read_text(encoding='utf-8', errors='replace'))
            except Exception:
                pass
        return False


def cmd_stop():
    """停止服务。返回 True 表示成功停止，False 表示服务未在运行"""
    running, pid = _is_running()
    if not running:
        _warn('服务未在运行')
        return False

    _info(f'停止服务 (PID: {pid})...')

    psutil = _get_psutil()
    if psutil is not None:
        # 使用 psutil 优雅停止（先 SIGTERM，超时则 SIGKILL）
        try:
            proc = psutil.Process(pid)
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except psutil.TimeoutExpired:
                _warn('进程未响应，强制终止...')
                try:
                    proc.kill()
                    proc.wait(timeout=3)
                except psutil.TimeoutExpired:
                    # SIGKILL 后仍不退出（不可中断睡眠/僵尸态）
                    _err('进程无法终止，可能处于不可中断睡眠状态')
                    _warn('请手动终止进程后重试')
                    return False
                except psutil.NoSuchProcess:
                    pass
        except psutil.NoSuchProcess:
            pass
        except psutil.AccessDenied:
            _warn('无权限终止进程，请手动停止')
            return False
    else:
        # psutil 未安装时的降级方案
        if _is_windows():
            _warn('psutil 未安装，无法在 Windows 下停止服务，请先安装依赖')
            return False
        else:
            try:
                os.kill(pid, 15)  # SIGTERM
                for _ in range(50):
                    try:
                        os.kill(pid, 0)
                        time.sleep(0.1)
                    except (OSError, ProcessLookupError):
                        break
                else:
                    os.kill(pid, 9)  # SIGKILL
                    time.sleep(1)
                    # SIGKILL 后再验证进程是否真的死了
                    try:
                        os.kill(pid, 0)
                        _err('进程无法终止，可能处于不可中断睡眠状态')
                        _warn('请手动终止进程后重试')
                        return False
                    except (OSError, ProcessLookupError):
                        pass
            except (OSError, ProcessLookupError):
                pass

    PID_FILE.unlink(missing_ok=True)
    _ok('服务已停止')
    return True


def cmd_restart():
    """重启服务。返回 True 表示成功"""
    _info('重启服务...')
    running, _ = _is_running()
    if running:
        if not cmd_stop():
            _err('停止服务失败，无法重启')
            return False
        time.sleep(1)
    else:
        _info('服务未在运行，直接启动...')
    return cmd_start()


def cmd_status():
    """查看状态。返回 True"""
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
            req = urllib.request.Request(f'http://localhost:{PORT}/')
            resp = urllib.request.urlopen(req, timeout=3)
            if resp.status < 400:
                _ok(f'HTTP 响应: 正常 ({resp.status})')
            else:
                _warn(f'HTTP 响应: 异常 ({resp.status})')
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
        print('  备份数:  0 份')

    print('=' * 44)
    print()
    return True


def _backup_sqlite(timestamp):
    """SQLite 在线备份 —— 用 backup API，服务无需停机"""
    if not DB_FILE.exists():
        _err(f'数据库文件不存在: {DB_FILE}')
        return False

    backup_file = BACKUP_DIR / f'db_{timestamp}.sqlite3'
    try:
        import sqlite3
        src = sqlite3.connect(str(DB_FILE))
        dst = sqlite3.connect(str(backup_file))
        try:
            with dst:
                src.backup(dst)
        finally:
            dst.close()
            src.close()
    except Exception as e:
        _err(f'数据库备份失败: {e}')
        backup_file.unlink(missing_ok=True)
        return False

    return _report_backup(backup_file)


def _backup_postgres(timestamp):
    """PostgreSQL —— pg_dump 自定义格式，可用 pg_restore 还原"""
    if not shutil.which('pg_dump'):
        _err('未找到 pg_dump，请先安装 PostgreSQL 客户端工具')
        return False

    backup_file = BACKUP_DIR / f'db_{timestamp}.dump'
    env = os.environ.copy()
    env.setdefault('PGPASSWORD', os.environ.get('DB_PASSWORD', ''))
    cmd = [
        'pg_dump',
        '-h', os.environ.get('DB_HOST', 'localhost'),
        '-p', os.environ.get('DB_PORT', '5432'),
        '-U', os.environ.get('DB_USER', 'csmp'),
        '-Fc', '-f', str(backup_file),
        os.environ.get('DB_NAME', 'csmp'),
    ]
    result = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        _err(f'pg_dump 失败: {(result.stderr or "").strip()[:300]}')
        backup_file.unlink(missing_ok=True)
        return False

    return _report_backup(backup_file)


def _backup_mysql(timestamp):
    """MySQL / MariaDB —— mysqldump 一致性快照"""
    if not shutil.which('mysqldump'):
        _err('未找到 mysqldump，请先安装 MySQL 客户端工具')
        return False

    backup_file = BACKUP_DIR / f'db_{timestamp}.sql'
    env = os.environ.copy()
    # 密码走环境变量而不是命令行，避免出现在进程列表里
    env['MYSQL_PWD'] = os.environ.get('DB_PASSWORD', '')
    cmd = [
        'mysqldump',
        '-h', os.environ.get('DB_HOST', 'localhost'),
        '-P', os.environ.get('DB_PORT', '3306'),
        '-u', os.environ.get('DB_USER', 'csmp'),
        '--single-transaction', '--routines', '--triggers',
        os.environ.get('DB_NAME', 'csmp'),
    ]
    with open(backup_file, 'wb') as f:
        result = subprocess.run(cmd, env=env, stdout=f, stderr=subprocess.PIPE)

    if result.returncode != 0:
        _err(f'mysqldump 失败: {result.stderr.decode("utf-8", "replace").strip()[:300]}')
        backup_file.unlink(missing_ok=True)
        return False

    return _report_backup(backup_file)


def _report_backup(backup_file):
    """打印备份结果并清理超出保留数量的旧备份"""
    size = backup_file.stat().st_size
    print()
    print('=' * 44)
    _ok('数据库备份成功！')
    print(f'  备份路径: {backup_file}')
    print(f'  文件大小: {size:,} bytes')
    print('=' * 44)

    backups = sorted(
        BACKUP_DIR.glob('db_*'), key=lambda p: p.stat().st_mtime, reverse=True,
    )
    if len(backups) > 30:
        _info('清理旧备份（保留最近 30 份）...')
        for old in backups[30:]:
            try:
                old.unlink(missing_ok=True)
            except OSError:
                _warn(f'清理旧备份失败: {old.name}')
    return True


def cmd_backup():
    """备份数据库 —— 按当前数据库类型选择备份方式"""
    engine = os.environ.get('DB_ENGINE', 'sqlite').lower()
    _info(f'开始数据库备份（{engine}）...')
    BACKUP_DIR.mkdir(exist_ok=True)
    timestamp = time.strftime('%Y%m%d_%H%M%S')

    if engine in ('postgres', 'postgresql', 'psql'):
        return _backup_postgres(timestamp)
    if engine in ('mysql', 'mariadb'):
        return _backup_mysql(timestamp)
    return _backup_sqlite(timestamp)


def _restore_sqlite(source):
    """用 sqlite backup API 反向覆盖当前库，无需删除文件"""
    import sqlite3

    if Path(source).resolve() == DB_FILE.resolve():
        _err('备份文件与当前数据库是同一个文件，已取消')
        return False

    try:
        src = sqlite3.connect(str(source))
        dst = sqlite3.connect(str(DB_FILE))
        try:
            with dst:
                src.backup(dst)
        finally:
            src.close()
            dst.close()
    except Exception as e:
        _err(f'恢复失败: {e}')
        return False

    # 恢复后清掉 WAL/SHM 残留：旧日志页可能与新库不匹配，
    # 带着它们启动会读到已不属于当前库的事务
    for suffix in ('-wal', '-shm'):
        leftover = Path(str(DB_FILE) + suffix)
        if leftover.exists():
            try:
                leftover.unlink()
            except OSError:
                _warn(f'未能清理残留文件: {leftover.name}')
    return True


def _restore_postgres(source):
    if not shutil.which('pg_restore'):
        _err('未找到 pg_restore，请先安装 PostgreSQL 客户端工具')
        return False

    env = os.environ.copy()
    env.setdefault('PGPASSWORD', os.environ.get('DB_PASSWORD', ''))
    cmd = [
        'pg_restore',
        '-h', os.environ.get('DB_HOST', 'localhost'),
        '-p', os.environ.get('DB_PORT', '5432'),
        '-U', os.environ.get('DB_USER', 'csmp'),
        '-d', os.environ.get('DB_NAME', 'csmp'),
        '--clean', '--if-exists', '--no-owner',
        str(source),
    ]
    result = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        _err(f'pg_restore 失败: {(result.stderr or "").strip()[:300]}')
        return False
    return True


def _restore_mysql(source):
    if not shutil.which('mysql'):
        _err('未找到 mysql 客户端，请先安装 MySQL 客户端工具')
        return False

    env = os.environ.copy()
    env['MYSQL_PWD'] = os.environ.get('DB_PASSWORD', '')
    cmd = [
        'mysql',
        '-h', os.environ.get('DB_HOST', 'localhost'),
        '-P', os.environ.get('DB_PORT', '3306'),
        '-u', os.environ.get('DB_USER', 'csmp'),
        os.environ.get('DB_NAME', 'csmp'),
    ]
    with open(source, 'rb') as handle:
        result = subprocess.run(cmd, env=env, stdin=handle, capture_output=True)
    if result.returncode != 0:
        _err(f'mysql 恢复失败: {result.stderr.decode("utf-8", "replace").strip()[:300]}')
        return False
    return True


def _pick_backup():
    """交互式选择要恢复的备份文件"""
    backups = sorted(
        BACKUP_DIR.glob('db_*'), key=lambda p: p.stat().st_mtime, reverse=True,
    )
    if not backups:
        _err(f'没有找到备份文件（目录: {BACKUP_DIR}）')
        return None

    print()
    print('可用备份：')
    for i, path in enumerate(backups[:15], 1):
        size = path.stat().st_size
        print(f'  {i}. {path.name}  ({size:,} bytes)')

    try:
        choice = input('\n请输入序号（直接回车取消）: ').strip()
    except (EOFError, KeyboardInterrupt):
        return None
    if not choice.isdigit() or not (1 <= int(choice) <= min(15, len(backups))):
        _warn('已取消')
        return None
    return backups[int(choice) - 1]


def cmd_restore(source=None):
    """从备份恢复数据库 —— 危险操作，会覆盖当前全部数据"""
    if source is None and len(sys.argv) > 2:
        source = sys.argv[2]

    BACKUP_DIR.mkdir(exist_ok=True)
    if source is None:
        source = _pick_backup()
        if source is None:
            return False

    source = pathlib.Path(source)
    if not source.exists():
        _err(f'备份文件不存在: {source}')
        return False

    print()
    _warn('即将用该备份覆盖当前数据库，现有数据将全部丢失！')
    print(f'  备份文件: {source}')
    print(f'  数据库:   {os.environ.get("DB_ENGINE", "sqlite")}')
    try:
        confirm = input('\n确认请输入 RESTORE（其他任意输入取消）: ').strip()
    except (EOFError, KeyboardInterrupt):
        confirm = ''
    if confirm != 'RESTORE':
        _warn('已取消，未做任何修改')
        return False

    # 恢复前先把当前库另存一份，操作失误还能回退
    engine = os.environ.get('DB_ENGINE', 'sqlite').lower()
    timestamp = time.strftime('%Y%m%d_%H%M%S')
    _info('先备份当前数据库...')
    if engine in ('postgres', 'postgresql', 'psql'):
        _backup_postgres(f'pre_restore_{timestamp}')
    elif engine in ('mysql', 'mariadb'):
        _backup_mysql(f'pre_restore_{timestamp}')
    else:
        if DB_FILE.exists():
            import sqlite3
            snapshot = BACKUP_DIR / f'db_pre_restore_{timestamp}.sqlite3'
            src = sqlite3.connect(str(DB_FILE))
            dst = sqlite3.connect(str(snapshot))
            try:
                with dst:
                    src.backup(dst)
            finally:
                src.close()
                dst.close()
            _ok(f'当前库已备份: {snapshot.name}')
        else:
            _warn(f'当前库不存在，跳过备份: {DB_FILE}')

    # 服务运行中恢复会因文件占用失败，先停服务
    running, _ = _is_running()
    if running:
        _info('停止服务...')
        cmd_stop()
        time.sleep(1)

    _info('开始恢复...')
    if engine in ('postgres', 'postgresql', 'psql'):
        ok = _restore_postgres(source)
    elif engine in ('mysql', 'mariadb'):
        ok = _restore_mysql(source)
    else:
        ok = _restore_sqlite(source)

    if not ok:
        _err('恢复失败，请检查备份文件与服务状态')
        return False

    print()
    print('=' * 44)
    _ok('数据库恢复完成')
    print('  请执行启动命令验证：python cli.py start')
    print('=' * 44)
    return True


# ---------- 交互式菜单 ----------
MENU_ITEMS = [
    ('启动服务', cmd_start),
    ('停止服务', cmd_stop),
    ('重启服务', cmd_restart),
    ('查看状态', cmd_status),
    ('备份数据库', cmd_backup),
    ('恢复数据库', cmd_restore),
    ('退出', None),
]


def show_menu():
    """显示交互式菜单"""
    while True:
        print()
        print('=' * 44)
        print('  CSMP 充电桩合同与结算管理系统')
        print('  服务管理')
        print('=' * 44)

        # 显示当前状态
        running, pid = _is_running()
        if running:
            print(f'  当前状态: \033[32m运行中\033[0m (PID: {pid})')
        else:
            print('  当前状态: \033[31m已停止\033[0m')

        print('-' * 44)

        for i, (name, _) in enumerate(MENU_ITEMS, 1):
            print(f'  {i}. {name}')

        print('=' * 44)

        try:
            choice = input('\n请输入选项数字: ').strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not choice.isdigit():
            _warn('请输入数字')
            try:
                input('按回车键继续...')
            except (EOFError, KeyboardInterrupt):
                break
            continue

        idx = int(choice)
        if idx < 1 or idx > len(MENU_ITEMS):
            _warn(f'请输入 1-{len(MENU_ITEMS)} 之间的数字')
            try:
                input('按回车键继续...')
            except (EOFError, KeyboardInterrupt):
                break
            continue

        name, func = MENU_ITEMS[idx - 1]

        if func is None:
            # 退出
            print()
            _ok('再见！')
            break

        print()
        print(f'--- {name} ---')
        print()

        try:
            func()
        except Exception as e:
            _err(f'发生异常: {e}')

        print()
        try:
            input('按回车键返回菜单...')
        except (EOFError, KeyboardInterrupt):
            break


# ---------- 命令行模式 ----------
COMMANDS = {
    'start': cmd_start,
    'stop': cmd_stop,
    'restart': cmd_restart,
    'status': cmd_status,
    'backup': cmd_backup,
    'restore': cmd_restore,
}


def main():
    # 无参数 → 交互模式
    if len(sys.argv) < 2:
        show_menu()
        return

    # 有参数 → 命令行模式
    cmd = sys.argv[1]
    if cmd not in COMMANDS:
        print()
        print('CSMP 充电桩合同与结算管理系统 - 服务管理')
        print()
        print('用法:')
        print('  python cli.py           交互式菜单（推荐双击运行）')
        print('  python cli.py start     启动服务')
        print('  python cli.py stop      停止服务')
        print('  python cli.py restart   重启服务')
        print('  python cli.py status    查看状态')
        print('  python cli.py backup    备份数据库')
        print('  python cli.py restore [备份文件]  从备份恢复（危险操作）')
        print()
        _pause_before_exit()
        sys.exit(1)

    try:
        result = COMMANDS[cmd]()
    except Exception as e:
        _err(f'执行命令时发生未预期异常: {e}')
        _pause_before_exit()
        sys.exit(1)

    # 命令行模式下，失败时暂停再退出（防止双击运行时窗口一闪而过）
    if result is False:
        _pause_before_exit()
        sys.exit(1)


if __name__ == '__main__':
    main()
