#!/usr/bin/env python
"""CSMP 部署与运维脚本（原文第 15 章）。

子命令：start / stop / restart / status / backup / restore / deps / check / reset-admin。
无参运行弹出交互菜单。

定位：运维工具，不是业务功能。这里不实现任何业务规则——
- 类型字典只调用既有的 `init_business_types` 管理命令，不另写 10 条预设；
- 审计只调用 `csmp.audit.write_log`，不另写一份落库逻辑；
- 不提供 HTTP 入口，启动时不打开 DEBUG / admin / 接口文档 / 可浏览 API。

环境差异全部走环境变量：优先取进程环境，其次取配置文件 `csmp.env`。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tarfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent

CONFIG_FILE = "csmp.env"
PID_FILE = ".csmp.pid"
DEPS_HASH_FILE = ".deps.sha256"
REQUIREMENTS_FILE = "requirements.txt"
BACKUP_DIR = "backups"
LOG_FILE = Path("var") / "server.log"
STATIC_DIR = "staticfiles"

DEFAULT_PORT = 8000
DEFAULT_HOST = "127.0.0.1"
DEFAULT_ADMIN = "admin"

REGULAR_KEEP = 30
PRE_RESTORE_KEEP = 10

MIN_PYTHON = (3, 11)

#: 配置文件必须写全的键：缺密钥 / 允许主机 / CORS 允许源，服务直接拒绝启动。
CONFIG_KEYS = (
    "CSMP_SECRET_KEY",
    "CSMP_ALLOWED_HOSTS",
    "CSMP_CORS_ORIGINS",
    "CSMP_PORT",
    "CSMP_ADMIN_USERNAME",
)
REQUIRED_CONFIG_KEYS = ("CSMP_SECRET_KEY", "CSMP_ALLOWED_HOSTS", "CSMP_CORS_ORIGINS")

TS_FORMAT = "%Y%m%d_%H%M%S"
TS_RE = re.compile(r"^(db|media)_(pre_restore_)?(\d{8}_\d{6})")


class CliError(RuntimeError):
    """脚本层面的可预期失败：打印消息后以非零码退出。"""


# --------------------------------------------------------------------------- 环境


def parse_env_file(path: Path) -> dict[str, str]:
    """读 KEY=VALUE 配置；忽略空行与 # 注释，不解析引号。"""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return values


def generate_config(path: Path, port: int = DEFAULT_PORT) -> dict[str, str]:
    """生成配置文件。密钥随机；允许主机与 CORS 只写本机占位，部署时按需改。"""
    import secrets

    values = {
        "CSMP_SECRET_KEY": secrets.token_urlsafe(48),
        "CSMP_ALLOWED_HOSTS": "localhost,127.0.0.1",
        "CSMP_CORS_ORIGINS": f"http://localhost:{port}",
        "CSMP_PORT": str(port),
        "CSMP_ADMIN_USERNAME": DEFAULT_ADMIN,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# CSMP 部署配置（由 python cli.py start 首次生成，可按需修改）",
        "# 进程环境变量优先于本文件；缺密钥 / 允许主机 / CORS 允许源时 start 拒绝启动。",
    ]
    lines += [f"{key}={value}" for key, value in values.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return values


@dataclass
class Context:
    """一次调用的运行上下文：根目录 + 合并后的环境 + 由此派生的路径。"""

    root: Path
    env: dict[str, str] = field(default_factory=dict)

    # -- 路径 ---------------------------------------------------------------
    @property
    def config_path(self) -> Path:
        return self._path("CSMP_CONFIG_FILE", CONFIG_FILE)

    @property
    def pid_file(self) -> Path:
        return self._path("CSMP_PID_FILE", PID_FILE)

    @property
    def log_file(self) -> Path:
        return self._path("CSMP_LOG_FILE", LOG_FILE)

    @property
    def deps_hash_file(self) -> Path:
        return self._path("CSMP_DEPS_HASH_FILE", DEPS_HASH_FILE)

    @property
    def requirements_path(self) -> Path:
        return self._path("CSMP_REQUIREMENTS_FILE", REQUIREMENTS_FILE)

    @property
    def backups_dir(self) -> Path:
        return self._path("CSMP_BACKUP_DIR", BACKUP_DIR)

    @property
    def media_root(self) -> Path:
        explicit = self.env.get("CSMP_MEDIA_ROOT")
        if explicit:
            return Path(explicit)
        return self._settings_path("MEDIA_ROOT", "media")

    @property
    def static_root(self) -> Path:
        explicit = self.env.get("CSMP_STATIC_ROOT")
        if explicit:
            return Path(explicit)
        return self._settings_path("STATIC_ROOT", STATIC_DIR)

    # -- 配置 ---------------------------------------------------------------
    @property
    def port(self) -> int:
        return int(self.env.get("CSMP_PORT") or DEFAULT_PORT)

    @property
    def admin_username(self) -> str:
        return self.env.get("CSMP_ADMIN_USERNAME") or DEFAULT_ADMIN

    def _path(self, key: str, default: str) -> Path:
        value = self.env.get(key)
        return Path(value) if value else self.root / default

    def _settings_path(self, name: str, default: str) -> Path:
        settings = _loaded_settings()
        if settings is not None:
            value = getattr(settings, name, None)
            if value:
                return Path(value)
        return self.root / default


def _loaded_settings():
    try:
        from django.conf import settings

        if settings.configured:
            return settings
    except Exception:  # noqa: BLE001 - 未安装 / 未配置时按默认路径处理
        return None
    return None


def build_context(root: Path | None = None, environ: dict[str, str] | None = None) -> Context:
    """合并进程环境与配置文件：进程环境优先（便于临时目录演练与测试覆盖）。"""
    root = Path(root) if root is not None else ROOT
    ambient = dict(environ if environ is not None else os.environ)
    config_path = Path(ambient.get("CSMP_CONFIG_FILE") or root / CONFIG_FILE)
    merged = parse_env_file(config_path)
    merged.update(ambient)
    return Context(root=root, env=merged)


def ensure_config(ctx: Context) -> bool:
    """不存在则生成配置文件；返回是否新建。缺关键项一律拒绝。"""
    created = False
    if not ctx.config_path.exists():
        generate_config(ctx.config_path, ctx.port)
        ctx.env.update(parse_env_file(ctx.config_path))
        created = True
    missing = [key for key in REQUIRED_CONFIG_KEYS if not ctx.env.get(key)]
    if missing:
        raise CliError(
            "配置文件缺少关键项："
            + ", ".join(missing)
            + f"（{ctx.config_path}）；请补齐后重试，服务拒绝启动。"
        )
    return created


def bootstrap_django(ctx: Context) -> None:
    """按合并后的环境初始化 Django（必须在导入 settings 之前调用）。"""
    for key, value in ctx.env.items():
        if key.startswith("CSMP_") or key == "DJANGO_SETTINGS_MODULE":
            os.environ.setdefault(key, value)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    if str(ctx.root) not in sys.path:
        sys.path.insert(0, str(ctx.root))
    import django

    django.setup()


# ------------------------------------------------------------------- 依赖与哈希


def requirements_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def deps_synced(ctx: Context) -> bool:
    """依赖是否与 requirements.txt 同步：只比内容哈希，不维护第二份包名清单。"""
    req = ctx.requirements_path
    if not req.exists():
        return False
    if not ctx.deps_hash_file.exists():
        return False
    try:
        recorded = ctx.deps_hash_file.read_text(encoding="utf-8").strip()
    except OSError:
        return False
    return recorded == requirements_hash(req)


def sync_deps(ctx: Context, *, force: bool = False) -> bool:
    """按 requirements.txt 安装依赖；哈希未变则跳过。返回是否真的执行了安装。"""
    req = ctx.requirements_path
    if not req.exists():
        raise CliError(f"依赖清单不存在：{req}")
    digest = requirements_hash(req)
    if not force and deps_synced(ctx):
        print(f"依赖已同步（{req.name} 哈希 {digest[:12]}），跳过安装")
        return False
    print(f"安装依赖：{req}")
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-r", str(req)]
    proc = subprocess.run(cmd, cwd=str(ctx.root), env=dict(ctx.env), capture_output=True, text=True)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-15:]
        raise CliError("依赖安装失败：\n" + "\n".join(tail))
    ctx.deps_hash_file.parent.mkdir(parents=True, exist_ok=True)
    ctx.deps_hash_file.write_text(digest + "\n", encoding="utf-8")
    print("依赖安装完成，哈希已记录")
    return True


# ---------------------------------------------------------------- 进程与状态文件


def read_state(ctx: Context) -> dict | None:
    path = ctx.pid_file
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("pid"):
        return None
    return data


def write_state(ctx: Context, pid: int, port: int) -> None:
    payload = {
        "pid": int(pid),
        "port": int(port),
        "started_at": datetime.now().isoformat(timespec="seconds"),
    }
    ctx.pid_file.parent.mkdir(parents=True, exist_ok=True)
    ctx.pid_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def clear_state(ctx: Context) -> None:
    try:
        ctx.pid_file.unlink()
    except FileNotFoundError:
        pass


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)) == 0:
                return False
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def terminate(pid: int, timeout: float = 10.0) -> str:
    """先按 PID 终止，超时强杀。返回 graceful / forced / gone。"""
    if not pid_alive(pid):
        return "gone"
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not pid_alive(pid):
            return "graceful"
        time.sleep(0.2)
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, text=True)
    else:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if not pid_alive(pid):
            return "forced"
        time.sleep(0.2)
    return "failed"


# ---------------------------------------------------------------------- 数据库


@dataclass
class DbSpec:
    engine: str  # sqlite3 / postgresql / mysql
    name: str
    user: str = ""
    password: str = ""
    host: str = ""
    port: str = ""

    @property
    def extension(self) -> str:
        return {"sqlite3": ".sqlite3", "postgresql": ".dump", "mysql": ".sql"}.get(
            self.engine, f".{self.engine}"
        )

    @property
    def path(self) -> Path | None:
        """SQLite 为文件路径；内存库（含 Django 测试库的 file: URI）返回 None。"""
        if self.engine != "sqlite3":
            return None
        if not self.name or self.name.startswith("file:") or ":memory:" in self.name:
            return None
        return Path(self.name)

    def describe(self) -> str:
        if self.engine == "sqlite3":
            return f"sqlite3 {self.name}"
        return f"{self.engine} {self.name}@{self.host or '127.0.0.1'}:{self.port or '5432'}"


def db_from_settings() -> DbSpec:
    """数据库参数取自 settings（唯一真源），脚本不另算一份连接配置。"""
    from django.conf import settings

    cfg = settings.DATABASES["default"]
    engine = str(cfg.get("ENGINE", "")).rsplit(".", 1)[-1]
    return DbSpec(
        engine=engine,
        name=str(cfg.get("NAME") or ""),
        user=str(cfg.get("USER") or ""),
        password=str(cfg.get("PASSWORD") or ""),
        host=str(cfg.get("HOST") or ""),
        port=str(cfg.get("PORT") or ""),
    )


def pg_tool(ctx: Context, name: str) -> str:
    """定位 pg_dump / pg_restore：显式目录 > PATH > 仓库自带的便携版。"""
    explicit = ctx.env.get("CSMP_PG_BIN")
    if explicit:
        candidate = Path(explicit) / (name + (".exe" if os.name == "nt" else ""))
        if candidate.exists():
            return str(candidate)
    found = shutil.which(name)
    if found:
        return found
    portable = ctx.root / "var" / "pg17" / "pgsql" / "bin" / (name + (".exe" if os.name == "nt" else ""))
    if portable.exists():
        return str(portable)
    raise CliError(f"未找到 {name}，请安装 PostgreSQL 客户端或用 CSMP_PG_BIN 指定 bin 目录")


def _pg_env(db: DbSpec) -> dict[str, str]:
    env = dict(os.environ)
    if db.password:
        env["PGPASSWORD"] = db.password
    return env


def _pg_conn_args(db: DbSpec) -> list[str]:
    args: list[str] = []
    if db.host:
        args += ["-h", db.host]
    if db.port:
        args += ["-p", db.port]
    if db.user:
        args += ["-U", db.user]
    return args


def db_size(db: DbSpec) -> int | None:
    if db.engine == "sqlite3":
        path = db.path
        if path is None or not path.exists():
            return None
        return path.stat().st_size
    if db.engine == "postgresql":
        import psycopg

        try:
            with psycopg.connect(
                dbname=db.name,
                user=db.user or None,
                password=db.password or None,
                host=db.host or "127.0.0.1",
                port=db.port or "5432",
                connect_timeout=3,
            ) as conn, conn.cursor() as cur:
                cur.execute("SELECT pg_database_size(current_database())")
                row = cur.fetchone()
                return int(row[0]) if row else None
        except Exception:  # noqa: BLE001 - 体积拿不到不影响其它信息
            return None
    return None


def probe_database(db: DbSpec) -> tuple[bool, str]:
    """只读探测：SQLite 用只读 URI（不会因连接而建库），PG 只跑 SELECT 1。"""
    if db.engine == "sqlite3":
        path = db.path
        if path is None:
            return True, "SQLite 内存库（测试环境）"
        if not path.exists():
            return False, f"数据库文件不存在：{path}"
        try:
            uri = f"file:{path.as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=3)
            try:
                conn.execute("SELECT 1").fetchone()
            finally:
                conn.close()
        except sqlite3.Error as exc:
            return False, f"无法连接：{exc}"
        return True, f"{path}（{_human_size(path.stat().st_size)}）"
    if db.engine == "postgresql":
        try:
            import psycopg

            conn = psycopg.connect(
                dbname=db.name,
                user=db.user or None,
                password=db.password or None,
                host=db.host or "127.0.0.1",
                port=db.port or "5432",
                connect_timeout=3,
            )
        except Exception as exc:  # noqa: BLE001
            return False, f"无法连接：{type(exc).__name__}: {exc}"
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_database_size(current_database())")
                row = cur.fetchone()
            size = _human_size(int(row[0])) if row else "未知"
            return True, f"{db.name}（{size}）"
        except Exception as exc:  # noqa: BLE001
            return False, f"连接后可查询失败：{exc}"
        finally:
            conn.close()
    return False, f"不支持的数据库类型：{db.engine}"


def _human_size(size: int | None) -> str:
    if size is None:
        return "未知"
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.2f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.2f} GB"


# ---------------------------------------------------------------------- 备份


def _now_ts(backups_dir: Path | None = None) -> str:
    """生成不与现有备份重名的时间戳：同一秒内连续备份时等到下一秒，避免覆盖。"""
    while True:
        ts = datetime.now().strftime(TS_FORMAT)
        if backups_dir is None or not _timestamp_taken(backups_dir, ts):
            return ts
        time.sleep(0.2)


def _timestamp_taken(backups_dir: Path, ts: str) -> bool:
    if not backups_dir.exists():
        return False
    for path in backups_dir.iterdir():
        match = TS_RE.match(path.name)
        if path.is_file() and match and match.group(3) == ts:
            return True
    return False


def _assert_outside_media(backups_dir: Path, media_root: Path) -> None:
    try:
        backups_dir.resolve().relative_to(media_root.resolve())
    except ValueError:
        return
    raise CliError(f"备份目录不能在 MEDIA_ROOT 内：{backups_dir}（否则下次备份会把自己打包进去）")


@dataclass
class BackupResult:
    timestamp: str
    db_path: Path | None = None
    media_path: Path | None = None

    def paths(self) -> list[Path]:
        return [p for p in (self.db_path, self.media_path) if p is not None]


def backup_database(db: DbSpec, target: Path, ctx: Context | None = None) -> Path:
    """SQLite 用 backup API 拷一致快照（整库，含 operation_logs）；PG 用 pg_dump -Fc。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    if db.engine == "sqlite3":
        source = db.path
        if source is None:
            raise CliError("SQLite 内存库无法备份，请指向实际数据库文件")
        if not source.exists():
            raise CliError(f"数据库文件不存在：{source}")
        src = sqlite3.connect(str(source))
        try:
            dst = sqlite3.connect(str(target))
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        return target
    if db.engine == "postgresql":
        ctx = ctx or Context(root=ROOT, env=dict(os.environ))
        cmd = [pg_tool(ctx, "pg_dump"), "-Fc", "-f", str(target)] + _pg_conn_args(db) + [db.name]
        proc = subprocess.run(cmd, capture_output=True, text=True, env=_pg_env(db))
        if proc.returncode != 0:
            target.unlink(missing_ok=True)
            raise CliError("pg_dump 失败：" + (proc.stderr or "").strip()[-2000:])
        return target
    raise CliError(f"暂不支持的数据库类型：{db.engine}")


def backup_media(media_root: Path, target: Path) -> Path:
    """把 MEDIA_ROOT 下全部文件打成 media_<时间戳>.tar.gz。"""
    media_root = Path(media_root)
    if not media_root.exists():
        raise CliError(f"文件库不存在：{media_root}")
    if not media_root.is_dir():
        raise CliError(f"文件库不是目录：{media_root}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(target, "w:gz") as tar:
        for item in sorted(media_root.rglob("*")):
            tar.add(str(item), arcname=str(item.relative_to(media_root)))
    return target


def list_backups(backups_dir: Path, kind: str, *, pre_restore: bool = False) -> list[Path]:
    """按时间倒序列出某一类备份；常规与预恢复快照分开计数。"""
    if not backups_dir.exists():
        return []
    found: list[Path] = []
    for path in backups_dir.iterdir():
        if not path.is_file():
            continue
        match = TS_RE.match(path.name)
        if not match or match.group(1) != kind:
            continue
        if bool(match.group(2)) != pre_restore:
            continue
        found.append(path)
    found.sort(key=lambda p: (TS_RE.match(p.name).group(3), p.name), reverse=True)
    return found


def rotate(backups_dir: Path, kind: str, keep: int, *, pre_restore: bool = False) -> list[Path]:
    """按时间倒序保留最近 keep 份，多余的删除。"""
    removed: list[Path] = []
    for path in list_backups(backups_dir, kind, pre_restore=pre_restore)[keep:]:
        try:
            path.unlink()
            removed.append(path)
        except OSError as exc:
            print(f"[WARN] 删除旧备份失败：{path}（{exc}）")
    return removed


def run_backup(
    ctx: Context,
    db: DbSpec,
    *,
    db_only: bool = False,
    files_only: bool = False,
    timestamp: str | None = None,
) -> BackupResult:
    """数据库与文件库各一份、同一时间戳；常规各自轮转 30 份。"""
    _assert_outside_media(ctx.backups_dir, ctx.media_root)
    if db_only and files_only:
        raise CliError("--db-only 与 --files-only 不能同时使用")
    ts = timestamp or _now_ts(ctx.backups_dir)
    result = BackupResult(timestamp=ts)
    if not files_only:
        result.db_path = backup_database(db, ctx.backups_dir / f"db_{ts}{db.extension}", ctx)
        print(f"数据库已备份：{result.db_path}")
    if not db_only:
        result.media_path = backup_media(ctx.media_root, ctx.backups_dir / f"media_{ts}.tar.gz")
        print(f"文件库已备份：{result.media_path}")
    for kind in ("db", "media"):
        removed = rotate(ctx.backups_dir, kind, REGULAR_KEEP)
        if removed:
            print(f"轮转 {kind} 备份，删除 {len(removed)} 份（保留最近 {REGULAR_KEEP} 份）")
    return result


# ---------------------------------------------------------------------- 恢复


def parse_backup_name(path: Path) -> tuple[str, str] | None:
    """从备份文件名解析 (kind, 时间戳)；预恢复快照同样可解析。"""
    match = TS_RE.match(path.name)
    if not match:
        return None
    return match.group(1), match.group(3)


def find_counterpart(
    backups_dir: Path, kind: str, timestamp: str, *, pre_restore: bool = False
) -> Path | None:
    """按同一时间戳、同一类别（常规 / 预恢复）找另一份，不跨类别配对。"""
    for path in list_backups(backups_dir, kind, pre_restore=pre_restore):
        if TS_RE.match(path.name).group(3) == timestamp:
            return path
    return None


def _confirm(prompt: str, ask) -> bool:
    """读一次确认；无输入（EOF / Ctrl+C）一律按「否」处理，不抛裸异常。"""
    try:
        answer = ask(prompt).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return answer in {"y", "yes"}


def snapshot_pre_restore(ctx: Context, db: DbSpec, ts: str) -> list[Path]:
    """恢复前强制快照：数据库 + 文件库。任一失败即中止（调用方负责不覆盖数据）。"""
    made: list[Path] = []
    db_target = ctx.backups_dir / f"db_pre_restore_{ts}{db.extension}"
    media_target = ctx.backups_dir / f"media_pre_restore_{ts}.tar.gz"
    made.append(backup_database(db, db_target, ctx))
    made.append(backup_media(ctx.media_root, media_target))
    return made


def _close_local_connection_if_target(path: Path) -> None:
    """本进程若正连着同一个 SQLite 文件，先断开，避免 Windows 上覆盖失败。

    只在与 settings 里的默认库一致时断开；测试用临时库不会误伤测试连接。
    """
    try:
        from django.db import connections

        default_name = str(connections["default"].settings_dict.get("NAME") or "")
        if not default_name or default_name.startswith("file:"):
            return
        if Path(default_name) != path:
            return
        connections.close_all()
    except Exception:  # noqa: BLE001 - 断连接是尽力而为
        return


def restore_database(db: DbSpec, source: Path, ctx: Context | None = None) -> None:
    if db.engine == "sqlite3":
        target = db.path
        if target is None:
            raise CliError("SQLite 内存库无法恢复")
        target.parent.mkdir(parents=True, exist_ok=True)
        _close_local_connection_if_target(target)
        for suffix in ("-wal", "-shm"):
            Path(str(target) + suffix).unlink(missing_ok=True)
        shutil.copyfile(str(source), str(target))
        return
    if db.engine == "postgresql":
        ctx = ctx or Context(root=ROOT, env=dict(os.environ))
        cmd = [pg_tool(ctx, "pg_restore"), "--clean", "--if-exists", "--no-owner", "-d", db.name]
        cmd += _pg_conn_args(db) + [str(source)]
        proc = subprocess.run(cmd, capture_output=True, text=True, env=_pg_env(db))
        if proc.returncode != 0:
            raise CliError("pg_restore 失败：" + (proc.stderr or "").strip()[-2000:])
        return
    raise CliError(f"暂不支持的数据库类型：{db.engine}")


def restore_media(archive: Path, media_root: Path) -> None:
    media_root = Path(media_root)
    if media_root.exists() and not media_root.is_dir():
        raise CliError(f"文件库不是目录：{media_root}")
    media_root.mkdir(parents=True, exist_ok=True)
    for child in media_root.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
    with tarfile.open(archive, "r:gz") as tar:
        try:
            tar.extractall(str(media_root), filter="data")
        except TypeError:  # Python < 3.11.4 没有 filter 参数
            tar.extractall(str(media_root))


@dataclass
class RestoreResult:
    timestamp: str
    db_restored: bool = False
    media_restored: bool = False
    snapshots: list[Path] = field(default_factory=list)


def run_restore(
    ctx: Context,
    db: DbSpec,
    target: Path,
    *,
    db_only: bool = False,
    files_only: bool = False,
    yes: bool = False,
    ask=None,
) -> RestoreResult:
    """从指定备份恢复。顺序：成对识别 → 二次确认 → 强制快照 → 覆盖 → 重建快照轮转。"""
    ask = ask or input
    _assert_outside_media(ctx.backups_dir, ctx.media_root)
    target = Path(target)
    if not target.exists():
        raise CliError(f"备份文件不存在：{target}")
    parsed = parse_backup_name(target)
    if parsed is None:
        raise CliError(f"备份文件名不认识（应为 db_<时间戳>.* 或 media_<时间戳>.tar.gz）：{target.name}")
    kind, ts = parsed
    is_snapshot = bool(TS_RE.match(target.name).group(2))
    if db_only and files_only:
        raise CliError("--db-only 与 --files-only 不能同时使用")
    if (db_only and kind != "db") or (files_only and kind != "media"):
        raise CliError(f"指定的备份是 {kind} 备份，与 --{'db-only' if db_only else 'files-only'} 不符")

    plan = {"db": kind == "db", "media": kind == "media"}
    names = {"db": "数据库", "media": "文件库"}
    other = "media" if kind == "db" else "db"
    counterpart = find_counterpart(ctx.backups_dir, other, ts, pre_restore=is_snapshot)
    if counterpart is not None and not db_only and not files_only:
        if yes:
            # --yes 是无交互模式：按「成对识别」的本意一并恢复
            plan[other] = True
            print(f"同一时间戳的{names[other]}备份 {counterpart.name} 一并恢复（--yes）")
        elif _confirm(
            f"找到同一时间戳的{names[other]}备份 {counterpart.name}，是否一并恢复？(y/N) ", ask
        ):
            plan[other] = True

    print(f"恢复计划：{', '.join(names[k] for k, v in plan.items() if v)}（时间戳 {ts}）")
    print(f"  数据库：{db.describe()}")
    print(f"  文件库：{ctx.media_root}")
    print("  恢复前将自动生成 db_pre_restore / media_pre_restore 快照")
    if not yes and not _confirm("确认恢复？现有数据会被覆盖，输入 yes 继续：(yes/no) ", ask):
        raise CliError("已取消恢复（未做任何改动）")

    result = RestoreResult(timestamp=ts)
    try:
        result.snapshots = snapshot_pre_restore(ctx, db, ts)
    except Exception as exc:  # noqa: BLE001 - 没有回退点就不覆盖
        raise CliError(f"恢复前快照失败，已中止恢复：{exc}") from exc
    print("恢复前快照：" + "、".join(p.name for p in result.snapshots))
    for kind_name in ("db", "media"):
        removed = rotate(ctx.backups_dir, kind_name, PRE_RESTORE_KEEP, pre_restore=True)
        if removed:
            print(f"轮转预恢复快照，删除 {len(removed)} 份（保留最近 {PRE_RESTORE_KEEP} 份）")

    if plan["db"]:
        db_source = target if kind == "db" else counterpart
        if db_source is None:
            raise CliError("未找到数据库备份文件")
        restore_database(db, Path(db_source), ctx)
        result.db_restored = True
        print(f"数据库已恢复：{Path(db_source).name}")
    if plan["media"]:
        media_source = target if kind == "media" else counterpart
        if media_source is None:
            raise CliError("未找到文件库备份文件")
        restore_media(Path(media_source), ctx.media_root)
        result.media_restored = True
        print(f"文件库已恢复：{Path(media_source).name}")
    print("恢复完成，请重启服务使其生效：python cli.py restart")
    return result


# ------------------------------------------------------------------ start 七步


def step_migrate() -> None:
    """建空库：只按当前表结构建表，不做任何存量数据迁移。"""
    from django.core.management import call_command

    call_command("migrate", "--noinput", verbosity=0)


def step_init_types() -> None:
    """类型字典：复用既有 init_business_types，脚本里不出现第二份 10 条清单。"""
    from django.core.management import call_command

    call_command("init_business_types", verbosity=0)


def _initial_password() -> str:
    """初始密码不在这里再写一遍：取 csmp.auth 里那一份（AC-15a / AC-15b）。"""
    from csmp.auth import INITIAL_PASSWORD

    return INITIAL_PASSWORD


def step_superuser(ctx: Context) -> bool:
    """仅在不存在超管时创建首个超管；已存在整体跳过。"""
    from csmp.models import User

    if User.objects.filter(is_superuser=True).exists():
        print("已存在超管，跳过创建")
        return False
    password = _initial_password()
    User.objects.create_superuser(username=ctx.admin_username, password=password)
    print(f"已创建首个超管：{ctx.admin_username}（初始密码 {password}，首次登录须改密）")
    return True


def step_collectstatic(ctx: Context) -> Path:
    from django.conf import settings
    from django.core.management import call_command

    target = Path(settings.STATIC_ROOT)
    target.mkdir(parents=True, exist_ok=True)
    call_command("collectstatic", "--noinput", verbosity=0)
    return target


def prepare_start(ctx: Context) -> list[str]:
    """启动前准备：配置 → 依赖 → 建表 → 类型字典 → 超管 → 静态资源。任一步失败即中止。"""
    steps: list[str] = []
    print("[1/7] 配置文件")
    created = ensure_config(ctx)
    print(("已生成配置文件：" if created else "配置文件就绪：") + str(ctx.config_path))
    bootstrap_django(ctx)
    steps.append("config")

    def run(label: str, action, step: str) -> None:
        nonlocal steps
        print(f"[{len(steps) + 1}/7] {label}")
        try:
            action()
        except CliError:
            raise
        except Exception as exc:  # noqa: BLE001 - 统一成脚本可读的失败
            raise CliError(f"{label} 失败，本次启动中止（服务未拉起）：{exc}") from exc
        steps.append(step)

    run("同步依赖", lambda: sync_deps(ctx), "deps")
    run("建表", step_migrate, "migrate")
    print("建表完成（空库，未写入任何业务数据）")
    run("初始化类型字典", step_init_types, "init_business_types")
    from csmp.models import BusinessType

    print(f"类型字典：{BusinessType.objects.count()} 条")
    run("创建首个超管", lambda: step_superuser(ctx), "superuser")
    target: list[Path] = []
    run("收集静态资源", lambda: target.append(step_collectstatic(ctx)), "collectstatic")
    print(f"静态资源已收集：{target[0] if target else ctx.static_root}")
    return steps


SERVER_BOOT = (
    "from waitress import serve\n"
    "from config.wsgi import application\n"
    "print('serving on %(host)s:%(port)d', flush=True)\n"
    "serve(application, host=%(host)r, port=%(port)d, threads=4)\n"
)


def wait_for_server(host: str, port: int, timeout: float, proc: subprocess.Popen) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        with socket.socket() as sock:
            sock.settimeout(0.5)
            if sock.connect_ex((host, port)) == 0:
                return True
        time.sleep(0.2)
    return False


def launch_server(ctx: Context, port: int) -> int:
    host = DEFAULT_HOST
    ctx.log_file.parent.mkdir(parents=True, exist_ok=True)
    child_env = dict(ctx.env)
    child_env["DJANGO_SETTINGS_MODULE"] = "config.settings"
    child_env["CSMP_DEBUG"] = "0"  # 部署脚本不得打开调试模式
    code = SERVER_BOOT % {"host": host, "port": port}
    log = ctx.log_file.open("a", encoding="utf-8")
    try:
        proc = subprocess.Popen(
            [sys.executable, "-c", code],
            cwd=str(ctx.root),
            env=child_env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    finally:
        log.close()
    write_state(ctx, proc.pid, port)
    if not wait_for_server(host, port, timeout=30.0, proc=proc):
        tail = tail_lines(ctx.log_file, 10)
        terminate(proc.pid, timeout=5.0)
        clear_state(ctx)
        raise CliError("服务未能启动，日志末尾：\n" + "\n".join(tail))
    return proc.pid


def tail_lines(path: Path, count: int = 10) -> list[str]:
    if not path.exists():
        return []
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        block = 4096
        data = b""
        while size > 0 and data.count(b"\n") <= count:
            step = min(block, size)
            size -= step
            handle.seek(size)
            data = handle.read(step) + data
    text = data.decode("utf-8", errors="replace")
    return text.splitlines()[-count:]


# --------------------------------------------------------------------- 命令


def cmd_start(ctx: Context) -> int:
    state = read_state(ctx)
    if state and pid_alive(int(state["pid"])):
        print(f"服务已在运行，PID {state['pid']}，端口 {state.get('port')}，状态 running")
        return 0
    if state:
        print("发现残留 PID 文件（进程已不存在），已清理")
        clear_state(ctx)
    prepare_start(ctx)
    print("[7/7] 拉起单进程服务（waitress）")
    pid = launch_server(ctx, ctx.port)
    print(f"服务已启动：PID {pid}，端口 {ctx.port}，日志 {ctx.log_file}")
    return 0


def cmd_stop(ctx: Context) -> int:
    state = read_state(ctx)
    if not state:
        print("服务未在运行")
        return 0
    pid = int(state["pid"])
    outcome = terminate(pid)
    if outcome == "failed":
        print(f"无法终止进程 PID {pid}，请手工检查")
        return 1
    clear_state(ctx)
    if outcome == "gone":
        print(f"服务已不在运行（清理残留 PID {pid}）")
    elif outcome == "forced":
        print(f"服务在超时后强制终止，PID {pid}")
    else:
        print(f"服务已停止，PID {pid}")
    return 0


def cmd_restart(ctx: Context) -> int:
    cmd_stop(ctx)
    return cmd_start(ctx)


def cmd_status(ctx: Context) -> int:
    state = read_state(ctx)
    running = bool(state) and pid_alive(int(state["pid"]))
    if running:
        print(f"服务：运行中（PID {state['pid']}，启动于 {state.get('started_at', '未知')}）")
        print(f"端口：{state.get('port', ctx.port)}")
    else:
        print("服务：未运行")
        print(f"端口：{ctx.port}（配置值）")
        if state:
            print(f"残留 PID 文件：{state['pid']}（进程已不存在）")

    try:
        bootstrap_django(ctx)
        db = db_from_settings()
        print(f"数据库：{db.describe()}，体积 {_human_size(db_size(db))}")
    except Exception as exc:  # noqa: BLE001 - 状态查询不应因配置问题崩掉
        print(f"数据库：无法读取配置（{exc}）")

    media = ctx.media_root
    if media.exists():
        files = 0
        total = 0
        for path in media.rglob("*"):
            if path.is_file():
                files += 1
                total += path.stat().st_size
        print(f"文件库：{media}，{files} 个文件，占用 {_human_size(total)}")
    else:
        print(f"文件库：{media} 不存在")

    db_regular = len(list_backups(ctx.backups_dir, "db"))
    media_regular = len(list_backups(ctx.backups_dir, "media"))
    db_snap = len(list_backups(ctx.backups_dir, "db", pre_restore=True))
    media_snap = len(list_backups(ctx.backups_dir, "media", pre_restore=True))
    print(f"常规备份：数据库 {db_regular} 份，文件库 {media_regular} 份（各保留 {REGULAR_KEEP} 份）")
    print(f"预恢复快照：数据库 {db_snap} 份，文件库 {media_snap} 份（各保留 {PRE_RESTORE_KEEP} 份）")

    lines = tail_lines(ctx.log_file, 10)
    if lines:
        print(f"日志末尾 {len(lines)} 行（{ctx.log_file}）：")
        for line in lines:
            print("  " + line)
    else:
        print(f"日志：{ctx.log_file} 暂无内容")
    return 0


def cmd_backup(ctx: Context, *, db_only: bool = False, files_only: bool = False) -> int:
    bootstrap_django(ctx)
    result = run_backup(ctx, db_from_settings(), db_only=db_only, files_only=files_only)
    print(f"备份完成，时间戳 {result.timestamp}，共 {len(result.paths())} 份 → {ctx.backups_dir}")
    return 0


def cmd_restore(ctx: Context, target: str, *, db_only: bool = False, files_only: bool = False, yes: bool = False) -> int:
    bootstrap_django(ctx)
    state = read_state(ctx)
    if state and pid_alive(int(state["pid"])):
        print(f"[WARN] 服务正在运行（PID {state['pid']}），建议先 python cli.py stop")
    run_restore(ctx, db_from_settings(), Path(target), db_only=db_only, files_only=files_only, yes=yes)
    return 0


def cmd_deps(ctx: Context) -> int:
    sync_deps(ctx)
    return 0


def cmd_check(ctx: Context) -> int:
    """只读自检：不建表、不初始化、不写业务数据。"""
    ok = True
    print("CSMP 环境自检（只读）")

    py_version = platform.python_version()
    print(f"Python：{py_version}（要求 {MIN_PYTHON[0]}.{MIN_PYTHON[1]} 及以上）")
    if sys.version_info[:2] < MIN_PYTHON:
        print(
            f"[WARN] 最低支持 Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}，"
            f"当前 {py_version}；请升级后再部署（F-05）"
        )
    try:
        import django

        print(f"Django：{django.get_version()}")
    except Exception as exc:  # noqa: BLE001
        ok = False
        print(f"Django：未安装（{exc}）")

    if ctx.config_path.exists():
        missing = [key for key in REQUIRED_CONFIG_KEYS if not ctx.env.get(key)]
        if missing:
            ok = False
            print(f"配置：{ctx.config_path} 缺少 {', '.join(missing)}")
        else:
            print(
                f"配置：{ctx.config_path} 就绪"
                f"（允许主机 {ctx.env.get('CSMP_ALLOWED_HOSTS')}；"
                f"CORS 允许源 {ctx.env.get('CSMP_CORS_ORIGINS')}；"
                f"端口 {ctx.port}；超管 {ctx.admin_username}）"
            )
    else:
        print(f"配置：{ctx.config_path} 不存在（start 会生成）")

    if not ctx.requirements_path.exists():
        ok = False
        print(f"依赖：{ctx.requirements_path} 不存在")
    elif deps_synced(ctx):
        print(f"依赖：已同步（{ctx.requirements_path.name} 哈希 {requirements_hash(ctx.requirements_path)[:12]}）")
    else:
        ok = False
        print("依赖：与清单不同步，请运行 python cli.py deps")

    media_existed = ctx.media_root.exists()
    try:
        bootstrap_django(ctx)
        db_ok, detail = probe_database(db_from_settings())
        print(f"数据库：{'可连接' if db_ok else '不可连接'}，{detail}")
        ok = ok and db_ok
    except Exception as exc:  # noqa: BLE001
        ok = False
        print(f"数据库：无法读取配置（{exc}）")

    if media_existed:
        files = sum(1 for p in ctx.media_root.rglob("*") if p.is_file())
        total = sum(p.stat().st_size for p in ctx.media_root.rglob("*") if p.is_file())
        print(f"文件库：存在（{ctx.media_root}，{files} 个文件，{_human_size(total)}）")
    else:
        print(f"文件库：不存在（{ctx.media_root}）")

    print(
        f"备份：常规 数据库 {len(list_backups(ctx.backups_dir, 'db'))} 份 / "
        f"文件库 {len(list_backups(ctx.backups_dir, 'media'))} 份；"
        f"预恢复快照 数据库 {len(list_backups(ctx.backups_dir, 'db', pre_restore=True))} 份 / "
        f"文件库 {len(list_backups(ctx.backups_dir, 'media', pre_restore=True))} 份"
    )
    print("自检结果：" + ("通过" if ok else "存在问题"))
    return 0 if ok else 1


def cmd_reset_admin(ctx: Context) -> int:
    """重置超管密码为 123456；写一条 update 审计（AC-15b）。"""
    bootstrap_django(ctx)
    from csmp.audit import write_log
    from csmp.models import User

    username = ctx.admin_username
    password = _initial_password()
    user = User.objects.filter(username=username).first()
    if user is None:
        print(f"未找到用户 {username}，请先运行 python cli.py start 创建首个超管")
        return 1
    if not user.is_superuser:
        print(f"用户 {username} 不是超管，拒绝重置")
        return 1
    if user.check_password(password):
        print(f"超管 {username} 当前密码已是初始密码，无需重置")
        return 0
    user.set_password(password)
    user.save(update_fields=["password"])
    write_log(
        action="update",
        table_name="auth_user",
        record_id=user.pk,
        record_desc=f"重置超管密码：{username}",
        changes={"password": {"old": "***", "new": "***"}},
        username="部署脚本",
    )
    print(f"超管 {username} 密码已重置为初始密码，请用新密码登录")
    return 0


# --------------------------------------------------------------------- 菜单

MENU_ITEMS = [
    ("start", "启动服务（准备 + 拉起单进程服务）"),
    ("stop", "停止服务"),
    ("restart", "重启服务（stop + start）"),
    ("status", "查看状态"),
    ("backup", "备份数据库与文件库"),
    ("restore", "从备份恢复（需输入备份文件名）"),
    ("deps", "同步依赖（按 requirements.txt 哈希判断）"),
    ("check", "环境自检（只读）"),
    ("reset-admin", "重置超管密码"),
]


def cmd_menu(ctx: Context) -> int:
    print("CSMP 部署与运维")
    for index, (name, desc) in enumerate(MENU_ITEMS, start=1):
        print(f"  {index}) {name:<12}{desc}")
    print("  q) 退出")
    try:
        choice = input("请选择：").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return 0
    if choice in {"q", "quit", "exit", ""}:
        return 0
    if not choice.isdigit() or not 1 <= int(choice) <= len(MENU_ITEMS):
        print(f"无效选择：{choice}")
        return 2
    name = MENU_ITEMS[int(choice) - 1][0]
    if name == "restore":
        try:
            path = input("备份文件名（backups/ 下或完整路径）：").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not path:
            print("未提供备份文件名")
            return 2
        return cmd_restore(ctx, path)
    return dispatch(ctx, name)


DISPATCH = {
    "start": lambda ctx: cmd_start(ctx),
    "stop": cmd_stop,
    "restart": cmd_restart,
    "status": cmd_status,
    "backup": lambda ctx: cmd_backup(ctx),
    "deps": cmd_deps,
    "check": cmd_check,
    "reset-admin": cmd_reset_admin,
}


def dispatch(ctx: Context, name: str) -> int:
    handler = DISPATCH.get(name)
    if handler is None:
        raise CliError(f"未知命令：{name}")
    return handler(ctx)


# --------------------------------------------------------------------- 入口


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cli.py",
        description="CSMP 部署与运维脚本（无参数运行弹出交互菜单）",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("start", help="启动服务")
    sub.add_parser("stop", help="停止服务")
    sub.add_parser("restart", help="重启服务")
    sub.add_parser("status", help="查看状态")
    sub.add_parser("deps", help="安装 / 更新依赖")
    sub.add_parser("check", help="环境自检（只读）")
    sub.add_parser("reset-admin", help="重置超管密码")

    backup = sub.add_parser("backup", help="备份数据库与文件库")
    backup.add_argument("--db-only", action="store_true", help="只备份数据库")
    backup.add_argument("--files-only", action="store_true", help="只备份文件库")

    restore = sub.add_parser("restore", help="从备份恢复")
    restore.add_argument("target", help="备份文件名（backups/ 下或完整路径）")
    restore.add_argument("--db-only", action="store_true", help="只恢复数据库")
    restore.add_argument("--files-only", action="store_true", help="只恢复文件库")
    restore.add_argument(
        "--yes", action="store_true", help="无交互：跳过确认，成对备份默认一并恢复"
    )
    return parser


def _resolve_target(ctx: Context, target: str) -> str:
    path = Path(target)
    if not path.exists() and not path.is_absolute():
        candidate = ctx.backups_dir / target
        if candidate.exists():
            return str(candidate)
    return str(path)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    ctx = build_context()
    try:
        if args.command is None:
            return cmd_menu(ctx)
        if args.command == "backup":
            return cmd_backup(ctx, db_only=args.db_only, files_only=args.files_only)
        if args.command == "restore":
            return cmd_restore(
                ctx,
                _resolve_target(ctx, args.target),
                db_only=args.db_only,
                files_only=args.files_only,
                yes=args.yes,
            )
        return dispatch(ctx, args.command)
    except CliError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n已中断")
        return 130


if __name__ == "__main__":
    sys.exit(main())
