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
                    →  python cli.py backup [--db-only|--files-only]
                    →  python cli.py restore [文件] [--db-only|--files-only]
                    →  python cli.py deps / check
"""

import os
import pathlib
import re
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


def _load_env_file(env_path):
    """加载 .env，与 settings.py 使用同一份配置

    cli 负责端口、备份、恢复和超管创建，必须和 Django 读到同一套环境变量。
    否则 .env 里配了 DB_ENGINE=postgres 时，Django 连 PG，cli 却按 sqlite
    备份本地文件，还会提示「备份成功」。

    首次部署时 python-dotenv 可能还没安装（cli 自己负责装依赖），
    这里带一个最小解析兜底；已存在的真实环境变量优先，不覆盖。
    """
    if not env_path.exists():
        return

    try:
        from dotenv import load_dotenv
        load_dotenv(env_path, override=False)
        return
    except ImportError:
        pass

    # 依赖未安装时的最小解析：KEY=VALUE / export KEY=VALUE / # 注释
    try:
        content = env_path.read_text(encoding='utf-8')
    except OSError:
        return
    for raw in content.splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('export '):
            line = line[7:].lstrip()
        if '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        if not key:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        else:
            for marker in (' #', '\t#'):
                cut = value.find(marker)
                if cut != -1:
                    value = value[:cut].rstrip()
                    break
        os.environ.setdefault(key, value)


_load_env_file(BASE_DIR / '.env')

PID_FILE = BASE_DIR / '.service.pid'
# 与 settings.py 一致：SQLITE_PATH 支持 ~ 展开，否则备份/状态会去找字面量「~」目录。
# 相对路径按 BASE_DIR 解析：服务以 cwd=BASE_DIR 启动，否则从其他目录运行 cli
# 会备份/恢复到另一个文件上。
_db_path = Path(
    os.path.expanduser(os.environ.get('SQLITE_PATH') or str(BASE_DIR / 'db.sqlite3'))
)
DB_FILE = _db_path if _db_path.is_absolute() else BASE_DIR / _db_path
BACKUP_DIR = BASE_DIR / 'backups'
LOG_FILE = BASE_DIR / 'service.log'
LOG_MAX_BYTES = 5 * 1024 * 1024
# 与 settings.MEDIA_ROOT 保持一致
MEDIA_DIR = BASE_DIR / 'media'
# 只认这三种扩展名：backups/ 里同前缀的无关文件不能被计数，更不能被轮转删掉
BACKUP_SUFFIXES = ('.sqlite3', '.dump', '.sql')
MEDIA_BACKUP_PREFIX = 'media_'
MEDIA_BACKUP_SUFFIX = '.tar.gz'
PRE_RESTORE_PREFIX = 'db_pre_restore_'
MEDIA_PRE_RESTORE_PREFIX = 'media_pre_restore_'
BACKUP_KEEP = 30
PRE_RESTORE_KEEP = 10
# 依赖状态：requirements.txt 的哈希，变化时才重新 pip install
DEPS_STATE_FILE = BASE_DIR / '.deps_state'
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


def _db_engine():
    """当前数据库类型，判断口径与 settings.py 保持一致"""
    return os.environ.get('DB_ENGINE', 'sqlite').lower()


def _mtime(path):
    """文件修改时间；读不到时排在最后，避免排序时抛异常"""
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _backup_files():
    """backups/ 下的数据库备份，按修改时间倒序"""
    files = [
        p for p in BACKUP_DIR.glob('db_*')
        if p.is_file() and p.suffix.lower() in BACKUP_SUFFIXES
    ]
    return sorted(files, key=_mtime, reverse=True)


def _media_backup_files():
    """backups/ 下的文件库备份（media_*.tar.gz）"""
    if not BACKUP_DIR.exists():
        return []
    files = [
        p for p in BACKUP_DIR.glob(f'{MEDIA_BACKUP_PREFIX}*{MEDIA_BACKUP_SUFFIX}')
        if p.is_file()
    ]
    return sorted(files, key=_mtime, reverse=True)


def _media_stats():
    """media 目录的文件数与总大小，用于 status"""
    if not MEDIA_DIR.exists():
        return 0, 0
    count = 0
    size = 0
    for root, _, files in os.walk(MEDIA_DIR):
        for name in files:
            count += 1
            try:
                size += (Path(root) / name).stat().st_size
            except OSError:
                pass
    return count, size


def _backup_sets(include_snapshots=True):
    """把同一时间戳的数据库备份与文件备份配成一组

    返回 [{ts, db, media, snapshot}, ...]，普通备份在前、恢复前快照在后，
    各自按时间倒序。数据库与文件的备份在同一秒生成，时间戳相同。
    """
    groups = {}

    def add(prefix, suffix, kind, snapshot, path):
        ts = path.name[len(prefix):]
        if suffix:
            ts = ts[:-len(suffix)]
        key = (snapshot, ts)
        groups.setdefault(key, {'ts': ts, 'db': None, 'media': None, 'snapshot': snapshot})
        groups[key][kind] = path

    for path in _backup_files():
        snapshot = path.name.startswith(PRE_RESTORE_PREFIX)
        if snapshot and not include_snapshots:
            continue
        add(PRE_RESTORE_PREFIX if snapshot else 'db_', path.suffix, 'db', snapshot, path)

    for path in _media_backup_files():
        snapshot = path.name.startswith(MEDIA_PRE_RESTORE_PREFIX)
        if snapshot and not include_snapshots:
            continue
        add(
            MEDIA_PRE_RESTORE_PREFIX if snapshot else MEDIA_BACKUP_PREFIX,
            MEDIA_BACKUP_SUFFIX, 'media', snapshot, path,
        )

    regular = [g for (snapshot, _), g in groups.items() if not snapshot]
    snapshots = [g for (snapshot, _), g in groups.items() if snapshot]
    regular.sort(key=lambda g: g['ts'], reverse=True)
    snapshots.sort(key=lambda g: g['ts'], reverse=True)
    return regular + snapshots


def _timestamp():
    """备份文件名时间戳（带微秒），同一秒内的两次操作不会互相覆盖"""
    now = time.time()
    return (
        time.strftime('%Y%m%d_%H%M%S', time.localtime(now))
        + f'_{int(now * 1_000_000) % 1_000_000:06d}'
    )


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


def _print_log_tail(max_lines=100):
    """打印服务日志末尾若干行

    日志改为追加后可能包含历史启动记录，失败时整份刷屏没有意义。
    """
    try:
        lines = LOG_FILE.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return
    print('\n'.join(lines[-max_lines:]))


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


def _requirements_hash():
    """requirements.txt 的 SHA-256；文件不存在返回 None

    依赖清单只有 requirements.txt 一份，cli 不再维护第二份「必需包」表 ——
    那份表在新加依赖时不会自动更新，表现为「Django 还在，新包没装」，
    直到启动或迁移时才抛 ModuleNotFoundError。
    """
    req_file = BASE_DIR / 'requirements.txt'
    if not req_file.exists():
        return None
    import hashlib

    try:
        return hashlib.sha256(req_file.read_bytes()).hexdigest()
    except OSError:
        return None


def _deps_synced():
    """当前环境是否已按最新的 requirements.txt 安装过"""
    current = _requirements_hash()
    if current is None or not DEPS_STATE_FILE.exists():
        return False
    try:
        return DEPS_STATE_FILE.read_text(encoding='utf-8').strip() == current
    except OSError:
        return False


def _ensure_deps():
    """确保 Python 依赖与 requirements.txt 一致

    判断依据是文件哈希，不是「某个包能不能 import」：新增依赖但旧包都
    还在时，旧做法会跳过安装。哈希变化或状态文件缺失就重装一次。
    另外仍检查 Django 能否导入，防止有人手动卸载后状态文件还停在旧值。
    """
    req_file = BASE_DIR / 'requirements.txt'
    if not req_file.exists():
        _err('找不到 requirements.txt')
        return False

    current = _requirements_hash()
    if _deps_synced():
        try:
            import django  # noqa: F401
            return True
        except Exception:
            _warn('依赖状态显示已同步，但 Django 无法导入，重新安装...')
    else:
        _info('依赖清单有变化（或首次启动），安装 requirements.txt...')

    if not _install_deps():
        return False

    try:
        DEPS_STATE_FILE.write_text(current or '', encoding='utf-8')
    except OSError as e:
        _warn(f'写入依赖状态失败：{e}；下次启动会重新安装')
    return True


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
            # Windows 下没有 psutil：用 OpenProcess 探测 PID 是否真实存在。
            # 不能再无条件当成「在运行」——进程崩溃后 .service.pid 会一直
            # 挡住 start，而 stop 又没有 psutil 可用，只能手动删文件。
            try:
                import ctypes
                SYNCHRONIZE = 0x00100000
                kernel32 = ctypes.windll.kernel32
                handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
                if handle:
                    kernel32.CloseHandle(handle)
                    return True, pid
                # ERROR_ACCESS_DENIED：进程存在但当前用户无权打开，按在运行处理
                if kernel32.GetLastError() == 5:
                    return True, pid
            except Exception:
                # 探测本身失败时保守处理，保留 PID 文件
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


def _frontend_input_mtime(frontend_dir):
    """前端构建输入的最新修改时间（src 源码 + 构建配置 + public 资源）"""
    newest = 0.0
    source_exts = ('.vue', '.js', '.ts', '.jsx', '.tsx', '.css', '.scss', '.less')

    for name, exts in (('src', source_exts), ('public', None)):
        root_dir = frontend_dir / name
        if not root_dir.exists():
            continue
        for root, _, files in os.walk(root_dir):
            for f in files:
                if exts and not f.endswith(exts):
                    continue
                try:
                    newest = max(newest, (Path(root) / f).stat().st_mtime)
                except OSError:
                    pass

    # 只比 src 会漏掉代理配置、路径别名、入口 HTML 的改动，dist 会一直是旧的
    for name in (
        'index.html', 'package.json', 'pnpm-lock.yaml', 'package-lock.json',
        'vite.config.js', 'vite.config.ts', 'vite.config.mjs',
    ):
        fpath = frontend_dir / name
        try:
            if fpath.exists():
                newest = max(newest, fpath.stat().st_mtime)
        except OSError:
            pass
    return newest


def _node_version_ok(version_text):
    """Vite 8 要求 Node ^20.19.0 或 >= 22.12.0"""
    match = re.match(r'v?(\d+)\.(\d+)', (version_text or '').strip())
    if not match:
        return True  # 版本号解析不了时不拦截，交给构建阶段报错
    major, minor = int(match.group(1)), int(match.group(2))
    if major in (20, 22):
        return minor >= (19 if major == 20 else 12)
    return major > 22


def _build_frontend():
    """构建前端"""
    frontend_dir = BASE_DIR / 'frontend'
    dist_index = frontend_dir / 'dist' / 'index.html'

    # 判断是否需要构建
    need_build = not dist_index.exists()
    if not need_build:
        try:
            need_build = _frontend_input_mtime(frontend_dir) > dist_index.stat().st_mtime
        except OSError:
            need_build = True

    if not need_build:
        return True

    _info('构建前端...')
    if not frontend_dir.exists():
        _warn('找不到 frontend 目录，跳过前端构建')
        return True

    # 检查 node 及版本（Vite 8 不再支持 Node 18，提前拦下避免构建阶段报错）
    node_cmd = _resolve_cmd('node')
    try:
        node_version = subprocess.run(
            [node_cmd, '--version'], capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (FileNotFoundError, subprocess.CalledProcessError):
        _err('未找到 Node.js，请先安装 Node.js 20.19+（Vite 8 要求）')
        return False

    if not _node_version_ok(node_version):
        _err(f'Node.js 版本过低：{node_version}，Vite 8 需要 >= 20.19 或 >= 22.12')
        return False

    # 安装依赖 / 构建：仓库统一用 pnpm（pnpm-lock.yaml），
    # 用 npm 会另生成 package-lock.json，并按另一套解析结果装包
    pnpm_cmd = shutil.which('pnpm')
    node_modules = frontend_dir / 'node_modules'
    need_install = not node_modules.exists()
    if not need_install:
        # 锁文件比 node_modules 新，说明依赖清单变过，需要重装
        for lock_name in ('pnpm-lock.yaml', 'package-lock.json'):
            lock_file = frontend_dir / lock_name
            try:
                if lock_file.exists() and lock_file.stat().st_mtime > node_modules.stat().st_mtime:
                    need_install = True
                    break
            except OSError:
                need_install = True
                break

    if need_install:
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

    # 先探测用户名现状。createsuperuser 遇到同名账号只会抛 IntegrityError，
    # 和真正的创建失败（数据库权限、连接）混在一起；原先一律静默吞掉，
    # 部署后可能既没有超管、也没有任何提示。
    probe_env = os.environ.copy()
    probe_env['CSMP_ADMIN_PROBE'] = username
    probe_code = (
        'import os\n'
        'from django.contrib.auth.models import User\n'
        'u = User.objects.filter(username=os.environ["CSMP_ADMIN_PROBE"]).first()\n'
        'if u is None:\n'
        '    print("ABSENT")\n'
        'elif u.is_superuser:\n'
        '    print("EXISTS_SUPER")\n'
        'else:\n'
        '    print("EXISTS_USER")\n'
    )
    probe = subprocess.run(
        [sys.executable, 'manage.py', 'shell', '-c', probe_code],
        cwd=str(BASE_DIR), env=probe_env, capture_output=True, text=True,
    )
    state = ''
    if probe.returncode == 0:
        # shell -c 会额外打印「N objects imported automatically」，
        # 不能直接取最后一行，按标记反向匹配
        for line in reversed(probe.stdout.strip().splitlines()):
            if line in ('ABSENT', 'EXISTS_SUPER', 'EXISTS_USER'):
                state = line
                break

    if state == 'EXISTS_SUPER':
        return
    if state == 'EXISTS_USER':
        _warn(f'用户名 {username} 已被非超管账号占用，跳过超管创建；'
              '如需超管请把 CSMP_ADMIN_USERNAME 换成其他用户名')
        return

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
        return

    detail = f'{result.stdout or ""}{result.stderr or ""}'.strip()
    if 'UNIQUE constraint failed' in detail or 'already taken' in detail:
        # 探测与创建之间被其他进程抢先创建，属于正常情况
        return
    _err(f'创建超级管理员失败（返回码 {result.returncode}）')
    if detail:
        print(detail[-2000:], file=sys.stderr)
    _warn('请检查数据库连接/权限后重试，或手动执行：python manage.py createsuperuser')


def _ensure_env_file():
    """首次运行时生成 .env

    DEBUG 默认 False 后，没有 .env 的新部署会被启动校验拦下。CLI 是
    「开箱即用」入口，这里生成一份可运行的配置：随机密钥 + 生产模式
    + 允许所有主机（内网/局域网直接访问）。用户可随时编辑该文件。
    """
    env_path = BASE_DIR / '.env'
    if env_path.exists():
        return
    content = (
        '# 由 cli.py 首次启动自动生成，可按需修改\n'
        f'DJANGO_SECRET_KEY={secrets.token_urlsafe(50)}\n'
        'DJANGO_DEBUG=False\n'
        'ALLOWED_HOSTS=*\n'
        'CSMP_ADMIN_USERNAME=admin\n'
        'CSMP_ADMIN_EMAIL=admin@example.com\n'
        'PORT=8000\n'
    )
    try:
        env_path.write_text(content, encoding='utf-8')
        _info('未找到 .env，已自动生成（DEBUG=False，随机密钥）')
        # 让当前进程也拿到新配置，后续 _ensure_admin 等读取同一套值
        _load_env_file(env_path)
    except OSError as e:
        _warn(f'生成 .env 失败：{e}；请手动复制 .env.example 为 .env')


def _prepare():
    """环境准备：检查依赖、构建前端、迁移数据库"""
    # 首次运行先生成 .env，否则 DEBUG 默认 False 时服务会因缺少
    # 密钥/ALLOWED_HOSTS 拒绝启动
    _ensure_env_file()

    # 依赖清单变了（或首次部署）就安装；判断依据是
    # requirements.txt 的哈希，不再维护第二份包名清单
    if not _ensure_deps():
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

    # 启动服务：Linux/macOS 优先 gunicorn，Windows 回退 runserver。
    # runserver 一律带 -u：启动信息写在 stdout，重定向到文件后若是块缓冲，
    # SIGTERM 结束进程时这些日志会整段丢失，排查启动问题只剩空白。
    if _is_windows():
        cmd = [sys.executable, '-u', 'manage.py', 'runserver', f'0.0.0.0:{PORT}', '--noreload']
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
        cmd = [sys.executable, '-u', 'manage.py', 'runserver', f'0.0.0.0:{PORT}', '--noreload']

    proc = None
    log_f = None
    try:
        # 历史日志保留：超过 5MB 轮转一次，避免每次启动都抹掉上次崩溃现场
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > LOG_MAX_BYTES:
            try:
                LOG_FILE.replace(LOG_FILE.with_name(LOG_FILE.name + '.1'))
            except OSError:
                pass
        log_f = open(LOG_FILE, 'a', encoding='utf-8')
        log_f.write(f'\n===== {time.strftime("%Y-%m-%d %H:%M:%S")} 启动服务 =====\n')
        log_f.flush()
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
            _print_log_tail()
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
            _print_log_tail()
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
            # 用 taskkill 兜底：至少能停掉自己启动的服务，不必手动删 PID 文件
            result = subprocess.run(
                ['taskkill', '/PID', str(pid), '/F'],
                capture_output=True, text=True,
            )
            # 128 = 进程不存在，视为已经停止
            if result.returncode not in (0, 128):
                _err(f'停止进程失败: {(result.stderr or result.stdout or "").strip()[:300]}')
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

        # 简单 HTTP 检查；本地探活必须绕开系统代理，
        # 否则 HTTP_PROXY 存在且 NO_PROXY 未包含 localhost 时，正常服务也会被判成异常
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            req = urllib.request.Request(f'http://localhost:{PORT}/')
            with opener.open(req, timeout=3) as resp:
                if resp.status < 400:
                    _ok(f'HTTP 响应: 正常 ({resp.status})')
                else:
                    _warn(f'HTTP 响应: 异常 ({resp.status})')
        except Exception:
            _warn('HTTP 响应: 异常')
    else:
        _err('运行状态: 已停止')

    # 数据库信息（sqlite 看文件，其他数据库看连接参数）
    engine = _db_engine()
    if engine in ('postgres', 'postgresql', 'psql', 'mysql', 'mariadb'):
        default_port = '3306' if engine in ('mysql', 'mariadb') else '5432'
        host = os.environ.get('DB_HOST', 'localhost')
        port = os.environ.get('DB_PORT', default_port)
        name = os.environ.get('DB_NAME', 'csmp')
        print(f'  数据库:  {engine} ({name}@{host}:{port})')
    elif DB_FILE.exists():
        size = DB_FILE.stat().st_size
        mtime = time.strftime('%Y-%m-%d %H:%M', time.localtime(DB_FILE.stat().st_mtime))
        print(f'  数据库:  {DB_FILE} ({size:,} bytes, 最后修改: {mtime})')
    else:
        _warn(f'数据库:  未找到 {DB_FILE}')

    # 文件库（上传附件）
    if MEDIA_DIR.exists():
        count, size = _media_stats()
        print(f'  文件库:  {MEDIA_DIR} ({count:,} 个文件, {size:,} bytes)')
    else:
        _warn(f'文件库:  未找到 {MEDIA_DIR}')

    # 备份信息：数据库与文件库分开统计
    if BACKUP_DIR.exists():
        db_backups = _backup_files()
        db_regular = [p for p in db_backups if not p.name.startswith(PRE_RESTORE_PREFIX)]
        db_snapshots = [p for p in db_backups if p.name.startswith(PRE_RESTORE_PREFIX)]
        media_backups = _media_backup_files()
        media_regular = [
            p for p in media_backups
            if not p.name.startswith(MEDIA_PRE_RESTORE_PREFIX)
        ]
        media_snapshots = [
            p for p in media_backups
            if p.name.startswith(MEDIA_PRE_RESTORE_PREFIX)
        ]
        print(f'  数据库备份: {len(db_regular)} 份')
        if db_regular:
            latest = db_regular[0]
            print(f'    最新: {latest.name} ({latest.stat().st_size:,} bytes)')
        print(f'  文件库备份: {len(media_regular)} 份')
        if media_regular:
            latest = media_regular[0]
            print(f'    最新: {latest.name} ({latest.stat().st_size:,} bytes)')
        if db_snapshots or media_snapshots:
            print(
                f'  恢复前快照: 数据库 {len(db_snapshots)} 份 / '
                f'文件库 {len(media_snapshots)} 份（独立保留，不参与轮转）'
            )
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
        return None

    return backup_file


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
        return None

    return backup_file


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
        return None

    return backup_file


def _backup_database(timestamp):
    """按当前数据库类型生成备份文件，返回路径或 None"""
    engine = _db_engine()
    if engine in ('postgres', 'postgresql', 'psql'):
        return _backup_postgres(timestamp)
    if engine in ('mysql', 'mariadb'):
        return _backup_mysql(timestamp)
    return _backup_sqlite(timestamp)


def _backup_media(timestamp):
    """把 media 目录打包成 tar.gz，返回路径或 None

    归档内用相对路径（arcname='.'），恢复时解到当前 MEDIA_ROOT，
    这样换了部署目录也能还原。
    """
    if not MEDIA_DIR.exists():
        _warn(f'media 目录不存在，跳过文件备份: {MEDIA_DIR}')
        return None

    BACKUP_DIR.mkdir(exist_ok=True)
    backup_file = BACKUP_DIR / f'{MEDIA_BACKUP_PREFIX}{timestamp}{MEDIA_BACKUP_SUFFIX}'
    try:
        import tarfile
        with tarfile.open(backup_file, 'w:gz') as tar:
            tar.add(str(MEDIA_DIR), arcname='.')
    except Exception as e:
        _err(f'文件备份失败: {e}')
        backup_file.unlink(missing_ok=True)
        return None
    return backup_file


def _cleanup_backups():
    """清理超过保留数量的普通备份与恢复前快照

    数据库与文件分开计数但使用同一套额度；快照独立保留，
    避免误恢复后的唯一回退点被普通备份的轮转清掉。
    """
    regular_db = [p for p in _backup_files() if not p.name.startswith(PRE_RESTORE_PREFIX)]
    snapshot_db = [p for p in _backup_files() if p.name.startswith(PRE_RESTORE_PREFIX)]
    regular_media = [
        p for p in _media_backup_files()
        if not p.name.startswith(MEDIA_PRE_RESTORE_PREFIX)
    ]
    snapshot_media = [
        p for p in _media_backup_files()
        if p.name.startswith(MEDIA_PRE_RESTORE_PREFIX)
    ]

    for items, keep, label in (
        (regular_db, BACKUP_KEEP, '数据库备份'),
        (regular_media, BACKUP_KEEP, '文件库备份'),
        (snapshot_db, PRE_RESTORE_KEEP, '数据库恢复前快照'),
        (snapshot_media, PRE_RESTORE_KEEP, '文件库恢复前快照'),
    ):
        if len(items) <= keep:
            continue
        _info(f'清理旧{label}（保留最近 {keep} 份）...')
        for old in items[keep:]:
            try:
                old.unlink(missing_ok=True)
            except OSError:
                _warn(f'清理失败: {old.name}')


def _report_backup(db_file=None, media_file=None):
    """打印本次备份结果并清理旧备份"""
    print()
    print('=' * 44)
    if db_file:
        _ok(f'数据库备份成功！ {db_file.stat().st_size:,} bytes')
        print(f'  路径: {db_file}')
    if media_file:
        _ok(f'文件库备份成功！ {media_file.stat().st_size:,} bytes')
        print(f'  路径: {media_file}')
    if not db_file and not media_file:
        _err('本次没有任何备份生成')
        return False
    print('=' * 44)
    _cleanup_backups()
    return True


def cmd_backup(db_only=False, files_only=False):
    """备份数据库和/或文件库

    默认两者都备，同一时间戳；恢复时按时间戳自动配对。
    """
    if db_only and files_only:
        _err('--db-only 与 --files-only 不能同时使用')
        return False

    BACKUP_DIR.mkdir(exist_ok=True)
    timestamp = _timestamp()
    db_file = None
    media_file = None

    if not files_only:
        engine = _db_engine()
        _info(f'开始数据库备份（{engine}）...')
        db_file = _backup_database(timestamp)
        if db_file is None:
            return False

    if not db_only:
        _info('开始文件库备份（media）...')
        media_file = _backup_media(timestamp)
        if media_file is None and MEDIA_DIR.exists():
            # media 存在却打包失败，不能假装成功；数据库那份仍然保留
            _err('文件库备份失败')
            _report_backup(db_file=db_file)
            return False

    return _report_backup(db_file=db_file, media_file=media_file)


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


def _timestamp_from_db(path):
    """db_{ts}.sqlite3 / db_pre_restore_{ts}.dump → {ts} / pre_restore_{ts}"""
    return path.name[len('db_'):].rsplit('.', 1)[0]


def _timestamp_from_media(path):
    """media_{ts}.tar.gz / media_pre_restore_{ts}.tar.gz → 时间戳"""
    stem = path.name[len(MEDIA_BACKUP_PREFIX):]
    return stem[:-len(MEDIA_BACKUP_SUFFIX)]


def _find_media_for_db(db_path):
    """同一时间戳的文件库备份（没有则返回 None）"""
    candidate = BACKUP_DIR / f'{MEDIA_BACKUP_PREFIX}{_timestamp_from_db(db_path)}{MEDIA_BACKUP_SUFFIX}'
    return candidate if candidate.exists() else None


def _find_db_for_media(media_path):
    """同一时间戳的数据库备份（没有则返回 None）"""
    ts = _timestamp_from_media(media_path)
    for suffix in BACKUP_SUFFIXES:
        candidate = BACKUP_DIR / f'db_{ts}{suffix}'
        if candidate.exists():
            return candidate
    return None


def _safe_extract_tar(tar, dest):
    """解压前逐个成员校验，拒绝越界路径与链接/设备文件

    tar 条目可以写成 ../../etc/passwd，直接 extractall 会写到目标目录
    之外。备份通常是自己生成的，但恢复的是用户指定的文件，仍按不可信
    输入处理。
    """
    dest = Path(dest).resolve()
    for member in tar.getmembers():
        if member.issym() or member.islnk() or member.isdev() or member.isfifo():
            raise ValueError(f'备份包含不支持的文件类型: {member.name}')
        target = (dest / member.name).resolve()
        try:
            inside = os.path.commonpath([str(dest), str(target)]) == str(dest)
        except ValueError:
            inside = False
        if not inside:
            raise ValueError(f'备份包含越界路径: {member.name}')
    tar.extractall(dest)


def _restore_media(source):
    """把文件库备份解到 MEDIA_DIR，返回是否成功

    先解到临时目录，校验通过后再替换，避免解压失败时把现有文件
    清掉一半。容器里 media 常是挂载点，不能整体 rename，回退为
    「清空内容后逐个移动」。
    """
    import tarfile

    stamp = _timestamp()
    tmp = BASE_DIR / f'.media_restore_{stamp}'
    old = BASE_DIR / f'.media_old_{stamp}'

    try:
        tmp.mkdir(parents=True)
        with tarfile.open(source, 'r:gz') as tar:
            _safe_extract_tar(tar, tmp)
    except Exception as e:
        _err(f'文件备份解压失败: {e}')
        shutil.rmtree(tmp, ignore_errors=True)
        return False

    # 普通目录：整体换名；失败时尝试把旧目录换回来
    try:
        if MEDIA_DIR.exists():
            MEDIA_DIR.rename(old)
        try:
            tmp.rename(MEDIA_DIR)
        except Exception:
            if old.exists() and not MEDIA_DIR.exists():
                try:
                    old.rename(MEDIA_DIR)
                except OSError:
                    _err(f'旧文件库暂存于: {old}')
            raise
        shutil.rmtree(old, ignore_errors=True)
        return True
    except OSError:
        # 挂载点不能 rename，走内容替换
        pass

    try:
        if MEDIA_DIR.exists():
            for child in MEDIA_DIR.iterdir():
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child)
                else:
                    child.unlink()
        else:
            MEDIA_DIR.mkdir(parents=True)
        for child in tmp.iterdir():
            shutil.move(str(child), str(MEDIA_DIR / child.name))
    except Exception as e:
        _err(f'文件替换失败: {e}')
        _warn(f'未完成的内容保留在: {tmp}')
        return False

    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(old, ignore_errors=True)
    return True


def _pick_backup_set(require=None):
    """交互式选择一组备份（数据库 + 文件按时间戳配对）

    require='db'/'media' 时只列出包含该类型备份的组，避免只恢复文件
    却选到一组纯数据库备份。
    """
    groups = _backup_sets()
    if require == 'db':
        groups = [g for g in groups if g['db']]
    elif require == 'media':
        groups = [g for g in groups if g['media']]
    if not groups:
        _err(f'没有找到可用的备份文件（目录: {BACKUP_DIR}）')
        return None

    print()
    print('可用备份：')
    for i, group in enumerate(groups[:15], 1):
        parts = []
        if group['db']:
            parts.append(f"数据库 {group['db'].stat().st_size:,}B")
        if group['media']:
            parts.append(f"文件库 {group['media'].stat().st_size:,}B")
        label = '  [恢复前快照]' if group['snapshot'] else ''
        try:
            readable = time.strftime(
                '%Y-%m-%d %H:%M:%S',
                time.strptime(group['ts'][:15], '%Y%m%d_%H%M%S'),
            )
        except ValueError:
            readable = group['ts']
        print(f"  {i}. {readable}  {' + '.join(parts)}{label}")

    try:
        choice = input('\n请输入序号（直接回车取消）: ').strip()
    except (EOFError, KeyboardInterrupt):
        return None
    if not choice.isdigit() or not (1 <= int(choice) <= min(15, len(groups))):
        _warn('已取消')
        return None
    return groups[int(choice) - 1]


def cmd_restore(source=None, db_only=False, files_only=False):
    """从备份恢复数据库和/或文件库 —— 危险操作，会覆盖当前数据"""
    if db_only and files_only:
        _err('--db-only 与 --files-only 不能同时使用')
        return False

    BACKUP_DIR.mkdir(exist_ok=True)
    db_source = None
    media_source = None

    if source is None:
        require = 'db' if db_only else ('media' if files_only else None)
        group = _pick_backup_set(require)
        if group is None:
            return False
        db_source = group['db']
        media_source = group['media']
    else:
        source = pathlib.Path(source)
        if not source.exists():
            _err(f'备份文件不存在: {source}')
            return False
        if source.name.startswith(MEDIA_BACKUP_PREFIX):
            media_source = source
            db_source = _find_db_for_media(source)
        else:
            db_source = source
            media_source = _find_media_for_db(source)

    if db_only:
        media_source = None
    if files_only:
        db_source = None

    if db_source is None and media_source is None:
        _err('没有可恢复的内容')
        return False

    engine = _db_engine()
    print()
    _warn('即将用备份覆盖当前数据，现有内容将全部丢失！')
    if db_source:
        print(f'  数据库: {db_source}')
        print(f'  类型:   {engine}')
    if media_source:
        print(f'  文件库: {media_source}')
    if db_source is None:
        print('  注意:   本次只恢复文件库，数据库保持不动')
    if media_source is None and not db_only:
        print('  注意:   没有同时间戳的文件库备份，本次只恢复数据库')
    try:
        confirm = input('\n确认请输入 RESTORE（其他任意输入取消）: ').strip()
    except (EOFError, KeyboardInterrupt):
        confirm = ''
    if confirm != 'RESTORE':
        _warn('已取消，未做任何修改')
        return False

    # 恢复前先给当前状态留回退点，失败就不再继续
    timestamp = _timestamp()
    if db_source:
        _info('先备份当前数据库...')
        pre_db = _backup_database(f'pre_restore_{timestamp}')
        if pre_db is None:
            _err('恢复前数据库备份失败，已取消恢复')
            return False
        _ok(f'当前库已备份: {pre_db.name}')

    pre_media = None
    if media_source and MEDIA_DIR.exists():
        _info('先备份当前文件库...')
        pre_media = _backup_media(f'pre_restore_{timestamp}')
        if pre_media is None:
            _err('恢复前文件库备份失败，已取消恢复')
            return False
        _ok(f'当前文件库已备份: {pre_media.name}')

    # 服务运行中恢复会因文件占用/缓存不一致出问题
    running, _ = _is_running()
    if running:
        _info('停止服务...')
        if not cmd_stop():
            _err('服务停止失败，已取消恢复；请手动停止服务后重试')
            return False
        time.sleep(1)

    if db_source:
        _info('开始恢复数据库...')
        if engine in ('postgres', 'postgresql', 'psql'):
            ok = _restore_postgres(db_source)
        elif engine in ('mysql', 'mariadb'):
            ok = _restore_mysql(db_source)
        else:
            ok = _restore_sqlite(db_source)
        if not ok:
            _err('数据库恢复失败，请检查备份文件与服务状态')
            return False

    if media_source:
        _info('开始恢复文件库...')
        if not _restore_media(media_source):
            _err('文件库恢复失败')
            if pre_media:
                _warn(f'可用恢复前快照回退: {pre_media}')
            if db_source:
                _warn('数据库已恢复完成，文件库未恢复')
            return False

    print()
    print('=' * 44)
    if db_source and media_source:
        _ok('数据库与文件库恢复完成')
    elif db_source:
        _ok('数据库恢复完成')
    else:
        _ok('文件库恢复完成')
    print('  请执行启动命令验证：python cli.py start')
    print('=' * 44)
    return True


def cmd_deps():
    """检查并安装 Python 依赖（按 requirements.txt 的哈希判断）"""
    if _requirements_hash() is None:
        _err('找不到 requirements.txt')
        return False
    if _deps_synced():
        _ok('Python 依赖已与 requirements.txt 同步')
        return True
    _info('依赖未同步，开始安装...')
    return _ensure_deps()


def cmd_check():
    """只检查不修改：Python、依赖、Node、前端构建、数据库、文件库、备份"""
    ok = True
    print()
    print('=' * 44)
    print('  CSMP 环境检查')
    print('=' * 44)
    print(f'  Python:  {sys.version.split()[0]}')

    try:
        import django
        print(f'  Django:  {django.get_version()}')
    except Exception as e:
        _err(f'Django 无法导入: {e}')
        ok = False

    if _deps_synced():
        _ok('依赖状态: 与 requirements.txt 同步')
    else:
        _warn('依赖状态: 需要安装或更新（python cli.py deps）')

    node = shutil.which('node')
    if node:
        try:
            version = subprocess.run(
                [node, '--version'], capture_output=True, text=True, check=True,
            ).stdout.strip()
            print(f'  Node.js: {version}')
            if not _node_version_ok(version):
                _warn('Node.js 版本过低，Vite 8 需要 >= 20.19 或 >= 22.12')
        except (OSError, subprocess.CalledProcessError):
            _warn('Node.js 已找到但无法执行')
    else:
        _warn('未找到 Node.js（已有前端构建产物时不影响运行）')

    dist_index = BASE_DIR / 'frontend' / 'dist' / 'index.html'
    if dist_index.exists():
        built = time.strftime(
            '%Y-%m-%d %H:%M', time.localtime(dist_index.stat().st_mtime),
        )
        print(f'  前端产物: 已构建（{built}）')
    else:
        _warn('前端产物: 未构建（启动时会自动构建）')

    engine = _db_engine()
    if engine == 'sqlite':
        if DB_FILE.exists():
            print(f'  数据库:  sqlite {DB_FILE} ({DB_FILE.stat().st_size:,} bytes)')
        else:
            _warn(f'数据库:  未找到 {DB_FILE}')
    else:
        print(
            f"  数据库:  {engine} "
            f"({os.environ.get('DB_NAME', 'csmp')}@"
            f"{os.environ.get('DB_HOST', 'localhost')}:"
            f"{os.environ.get('DB_PORT', '')})"
        )

    count, size = _media_stats()
    if MEDIA_DIR.exists():
        print(f'  文件库:  {count:,} 个文件, {size:,} bytes')
    else:
        _warn(f'文件库:  未找到 {MEDIA_DIR}')

    db_count = len([
        p for p in _backup_files() if not p.name.startswith(PRE_RESTORE_PREFIX)
    ])
    media_count = len([
        p for p in _media_backup_files()
        if not p.name.startswith(MEDIA_PRE_RESTORE_PREFIX)
    ])
    print(f'  备份:    数据库 {db_count} 份 / 文件库 {media_count} 份')
    print('=' * 44)
    return ok


# ---------- 交互式菜单 ----------
def cmd_docs_sync():
    """从模型同步数据库文档与 schema.json

    改完 core/models.py 后运行；不会改动业务数据。
    """
    script = BASE_DIR / 'scripts' / 'docs.py'
    if not script.exists():
        _err(f'未找到 {script}')
        return False
    env = os.environ.copy()
    env.setdefault('PYTHONUTF8', '1')
    result = subprocess.run(
        [sys.executable, str(script), 'sync'],
        cwd=str(BASE_DIR), env=env,
    )
    if result.returncode == 0:
        _ok('文档已同步')
        return True
    _err(f'文档同步失败（退出码 {result.returncode}）')
    return False


MENU_ITEMS = [
    ('启动服务', cmd_start),
    ('停止服务', cmd_stop),
    ('重启服务', cmd_restart),
    ('查看状态', cmd_status),
    ('备份数据（数据库 + 文件库）', cmd_backup),
    ('恢复数据（数据库 + 文件库）', cmd_restore),
    ('安装 / 更新依赖', cmd_deps),
    ('检查环境', cmd_check),
    ('同步数据库文档', cmd_docs_sync),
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
    'deps': cmd_deps,
    'check': cmd_check,
    'docs': cmd_docs_sync,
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
        print('  python cli.py backup [--db-only|--files-only]')
        print('                          备份数据库与文件库')
        print('  python cli.py restore [备份文件] [--db-only|--files-only]')
        print('                          从备份恢复（危险操作）')
        print('  python cli.py deps      检查并安装 Python 依赖')
        print('  python cli.py check     只检查环境，不做修改')
        print('  python cli.py docs      从模型同步数据库文档')
        print()
        _pause_before_exit()
        sys.exit(1)

    args = sys.argv[2:]
    try:
        if cmd == 'backup':
            result = cmd_backup(
                db_only='--db-only' in args,
                files_only='--files-only' in args,
            )
        elif cmd == 'restore':
            source = next((a for a in args if not a.startswith('-')), None)
            result = cmd_restore(
                source,
                db_only='--db-only' in args,
                files_only='--files-only' in args,
            )
        else:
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
