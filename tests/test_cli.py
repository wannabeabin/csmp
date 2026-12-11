"""部署脚本验收测试（M17）。

这些测试不对应业务需求 ID（291 条之外的交付闭环），函数名用描述性小写，
不会被 tools/check_coverage.py 当成需求用例收集。
覆盖：start 七步与幂等/回滚、start-stop-status 真实 smoke、backup 命名/轮转、
restore 快照与成对识别、check 只读、deps 哈希、reset-admin 审计、F-05、F-20。
"""
from __future__ import annotations

import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import urllib.request
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.db import connection
from django.test import SimpleTestCase, TestCase

import cli
from csmp.models import BusinessType, OperationLog, User

ROOT = Path(__file__).resolve().parent.parent

EXPECTED_TABLES = {
    "car_projects", "bike_projects",
    "car_contracts", "bike_contracts",
    "car_settlements", "bike_settlements",
    "car_project_investments", "bike_project_investments",
    "car_project_files", "bike_project_files",
    "misc_records", "business_partners", "business_types", "operation_logs",
    "user_profiles", "password_reset_requests", "auth_user",
}


# ----------------------------------------------------------------- 公共小工具


def capture(func, *args, **kwargs) -> str:
    buffer = StringIO()
    with redirect_stdout(buffer):
        func(*args, **kwargs)
    return buffer.getvalue()


class TempMixin:
    """给每个测试一个临时目录当「服务器根目录」，统一清理。"""

    def temp(self, **env) -> tuple[cli.Context, Path]:
        tmp = Path(tempfile.mkdtemp(prefix="csmp-cli-"))
        (tmp / "media").mkdir()
        ctx = cli.Context(
            root=ROOT,
            env={
                "CSMP_CONFIG_FILE": str(tmp / "csmp.env"),
                "CSMP_BACKUP_DIR": str(tmp / "backups"),
                "CSMP_MEDIA_ROOT": str(tmp / "media"),
                "CSMP_STATIC_ROOT": str(tmp / "staticfiles"),
                "CSMP_LOG_FILE": str(tmp / "server.log"),
                "CSMP_PID_FILE": str(tmp / ".csmp.pid"),
                "CSMP_DEPS_HASH_FILE": str(tmp / ".deps.sha256"),
                **env,
            },
        )
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        return ctx, tmp


def mark_deps_synced(ctx: cli.Context) -> None:
    """模拟「依赖已同步」：写入与 requirements.txt 一致的哈希，避免测试里真的 pip。"""
    ctx.deps_hash_file.write_text(
        cli.requirements_hash(ctx.requirements_path) + "\n", encoding="utf-8"
    )


def make_sqlite_db(path: Path, value: str = "备份前") -> None:
    """造一个带 operation_logs 的 SQLite 库，用于真实备份/恢复。"""
    conn = sqlite3.connect(str(path))
    try:
        conn.execute(
            "CREATE TABLE operation_logs (id INTEGER PRIMARY KEY, action TEXT,"
            " table_name TEXT, record_id INTEGER, username TEXT)"
        )
        conn.execute("CREATE TABLE drill (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute(
            "INSERT INTO operation_logs (action, table_name, record_id, username)"
            " VALUES ('update', 'auth_user', 1, '部署脚本')"
        )
        conn.execute("INSERT INTO drill (name) VALUES (?)", (value,))
        conn.commit()
    finally:
        conn.close()


def read_drill(path: Path) -> str:
    conn = sqlite3.connect(str(path))
    try:
        return conn.execute("SELECT name FROM drill").fetchone()[0]
    finally:
        conn.close()


def write_drill(path: Path, value: str) -> None:
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("UPDATE drill SET name = ?", (value,))
        conn.commit()
    finally:
        conn.close()


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


# --------------------------------------------------------------- start 准备阶段


class StartPrepareTests(TempMixin, TestCase):
    def test_start_prepare_creates_types_and_first_superuser(self):
        ctx, tmp = self.temp()
        mark_deps_synced(ctx)
        static = tmp / "staticfiles"
        ctx.env["CSMP_STATIC_ROOT"] = str(static)
        with self.settings(STATIC_ROOT=str(static)):
            steps = cli.prepare_start(ctx)

        self.assertEqual(
            steps,
            ["config", "deps", "migrate", "init_business_types", "superuser", "collectstatic"],
        )
        self.assertEqual(BusinessType.objects.count(), 10)
        self.assertEqual(User.objects.count(), 1)
        admin = User.objects.get(username="admin")
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.is_active)
        self.assertTrue(admin.check_password("123456"))
        # 初始化数据只有 10 条类型 + 首个超管，且部署动作不写审计（LG-01）
        self.assertEqual(OperationLog.objects.count(), 0)
        # 空库建出 17 张业务表
        tables = set(connection.introspection.table_names())
        self.assertTrue(EXPECTED_TABLES <= tables, EXPECTED_TABLES - tables)
        # 配置文件与静态资源
        self.assertTrue(Path(ctx.env["CSMP_CONFIG_FILE"]).exists())
        self.assertTrue(static.exists())

    def test_start_prepare_repeat_does_not_duplicate(self):
        ctx, tmp = self.temp()
        mark_deps_synced(ctx)
        static = tmp / "staticfiles"
        with self.settings(STATIC_ROOT=str(static)):
            cli.prepare_start(ctx)
            out = capture(cli.prepare_start, ctx)

        self.assertEqual(BusinessType.objects.count(), 10)
        self.assertEqual(User.objects.count(), 1)
        self.assertIn("已存在超管，跳过创建", out)
        self.assertIn("类型字典非空，跳过初始化", out)

    def test_start_prepare_rolls_back_types_when_init_fails(self):
        ctx, tmp = self.temp()
        mark_deps_synced(ctx)
        static = tmp / "staticfiles"
        with (
            self.settings(STATIC_ROOT=str(static)),
            patch(
                "csmp.management.commands.init_business_types.BusinessType.objects.bulk_create",
                side_effect=RuntimeError("写类型失败"),
            ),
            self.assertRaises(cli.CliError) as raised,
        ):
            cli.prepare_start(ctx)

        self.assertIn("类型字典", str(raised.exception))
        # 整批回滚：表保持为空；第 5~7 步不执行
        self.assertEqual(BusinessType.objects.count(), 0)
        self.assertEqual(User.objects.count(), 0)
        self.assertFalse(static.exists())

    def test_start_prepare_aborts_before_superuser_when_types_fail(self):
        ctx, tmp = self.temp()
        mark_deps_synced(ctx)
        order: list[str] = []
        with (
            patch.object(cli, "sync_deps", lambda ctx: order.append("deps")),
            patch.object(cli, "step_migrate", lambda: order.append("migrate")),
            patch.object(cli, "step_init_types", side_effect=cli.CliError("类型失败")),
            patch.object(cli, "step_superuser", lambda ctx: order.append("superuser")),
            patch.object(cli, "step_collectstatic", lambda ctx: order.append("collectstatic")),
            self.assertRaises(cli.CliError),
        ):
            cli.prepare_start(ctx)

        self.assertEqual(order, ["deps", "migrate"])
        self.assertEqual(User.objects.count(), 0)

    def test_start_prepare_step_order(self):
        ctx, tmp = self.temp()
        mark_deps_synced(ctx)
        order: list[str] = []
        with (
            patch.object(cli, "sync_deps", lambda ctx: order.append("deps")),
            patch.object(cli, "step_migrate", lambda: order.append("migrate")),
            patch.object(cli, "step_init_types", lambda: order.append("init_business_types")),
            patch.object(cli, "step_superuser", lambda ctx: order.append("superuser")),
            patch.object(cli, "step_collectstatic", lambda ctx: order.append("collectstatic")),
        ):
            cli.prepare_start(ctx)
        self.assertEqual(
            order, ["deps", "migrate", "init_business_types", "superuser", "collectstatic"]
        )

    def test_start_prepare_refuses_without_required_config(self):
        ctx, tmp = self.temp()
        Path(ctx.env["CSMP_CONFIG_FILE"]).write_text("CSMP_PORT=8000\n", encoding="utf-8")
        with self.assertRaises(cli.CliError) as raised:
            cli.prepare_start(ctx)
        message = str(raised.exception)
        self.assertIn("CSMP_SECRET_KEY", message)
        self.assertIn("CSMP_ALLOWED_HOSTS", message)
        self.assertIn("CSMP_CORS_ORIGINS", message)
        self.assertEqual(User.objects.count(), 0)

    def test_ensure_config_generates_required_keys(self):
        ctx, tmp = self.temp(CSMP_PORT="18999")
        self.assertTrue(cli.ensure_config(ctx))
        values = cli.parse_env_file(Path(ctx.env["CSMP_CONFIG_FILE"]))
        for key in cli.REQUIRED_CONFIG_KEYS:
            self.assertTrue(values.get(key), key)
        self.assertEqual(values["CSMP_PORT"], "18999")
        self.assertEqual(values["CSMP_ADMIN_USERNAME"], "admin")
        # 再次调用不重写
        self.assertFalse(cli.ensure_config(ctx))


# --------------------------------------------------- start / stop / status smoke


class StartStopSmokeTests(TempMixin, SimpleTestCase):
    """真实拉起 waitress 再停掉：临时目录 + 临时端口。"""

    def test_start_stop_status_smoke(self):
        ctx, tmp = self.temp()
        mark_deps_synced(ctx)
        port = free_port()
        env = dict(os.environ)
        env.update(ctx.env)
        env.update(
            {
                "CSMP_DB_ENGINE": "sqlite3",
                "CSMP_DB_PATH": str(tmp / "db.sqlite3"),
                "CSMP_PORT": str(port),
                "CSMP_DEBUG": "0",
                "PYTHONIOENCODING": "utf-8",
            }
        )

        def run_cli(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run(
                [sys.executable, "cli.py", *args],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
            )

        try:
            started = run_cli("start")
            self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
            self.assertIn("服务已启动", started.stdout)

            state = cli.read_state(ctx)
            self.assertIsNotNone(state)
            pid = int(state["pid"])
            self.assertTrue(cli.pid_alive(pid))
            self.assertEqual(int(state["port"]), port)

            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/api/health/", timeout=10
            ) as response:
                self.assertEqual(response.status, 200)

            db_path = tmp / "db.sqlite3"
            self.assertTrue(db_path.exists())
            conn = sqlite3.connect(str(db_path))
            try:
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM business_types").fetchone()[0], 10
                )
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM auth_user WHERE is_superuser = 1").fetchone()[0],
                    1,
                )
            finally:
                conn.close()

            again = run_cli("start")
            self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
            self.assertIn("服务已在运行", again.stdout)
            self.assertEqual(int(cli.read_state(ctx)["pid"]), pid)

            status = run_cli("status")
            self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
            self.assertIn("运行中", status.stdout)
            self.assertIn(str(port), status.stdout)
            self.assertIn("常规备份", status.stdout)
            self.assertIn("数据库", status.stdout)

            stopped = run_cli("stop")
            self.assertEqual(stopped.returncode, 0, stopped.stdout + stopped.stderr)
            self.assertIn("服务已停止", stopped.stdout)
            self.assertFalse(cli.pid_alive(pid))
            self.assertFalse(ctx.pid_file.exists())

            # 未运行时 stop 提示即可，不算失败
            again_stop = run_cli("stop")
            self.assertEqual(again_stop.returncode, 0)
            self.assertIn("未在运行", again_stop.stdout)
        finally:
            run_cli("stop")


# ------------------------------------------------------------------------ backup


class BackupTests(TempMixin, TestCase):
    def test_backup_writes_pair_with_same_timestamp(self):
        ctx, tmp = self.temp()
        db_path = tmp / "db.sqlite3"
        make_sqlite_db(db_path)
        (tmp / "media" / "attachments").mkdir()
        (tmp / "media" / "attachments" / "a.txt").write_text("附件", encoding="utf-8")
        db = cli.DbSpec(engine="sqlite3", name=str(db_path))

        result = cli.run_backup(ctx, db)

        self.assertRegex(result.db_path.name, r"^db_\d{8}_\d{6}\.sqlite3$")
        self.assertEqual(result.db_path.name, f"db_{result.timestamp}.sqlite3")
        self.assertEqual(result.media_path.name, f"media_{result.timestamp}.tar.gz")
        self.assertTrue(result.db_path.exists())
        self.assertTrue(result.media_path.exists())
        # 存 backups/，不在 MEDIA_ROOT 内
        self.assertNotIn(str(ctx.media_root), str(result.db_path))

    def test_backup_covers_operation_logs(self):
        ctx, tmp = self.temp()
        db_path = tmp / "db.sqlite3"
        make_sqlite_db(db_path)
        db = cli.DbSpec(engine="sqlite3", name=str(db_path))

        result = cli.run_backup(ctx, db, files_only=False)

        conn = sqlite3.connect(str(result.db_path))
        try:
            rows = conn.execute("SELECT username FROM operation_logs").fetchall()
        finally:
            conn.close()
        self.assertEqual(rows, [("部署脚本",)])

    def test_backup_db_only_and_files_only(self):
        ctx, tmp = self.temp()
        db_path = tmp / "db.sqlite3"
        make_sqlite_db(db_path)
        db = cli.DbSpec(engine="sqlite3", name=str(db_path))

        db_only = cli.run_backup(ctx, db, db_only=True)
        self.assertIsNotNone(db_only.db_path)
        self.assertIsNone(db_only.media_path)
        self.assertEqual(len(list(ctx.backups_dir.glob("media_*.tar.gz"))), 0)

        files_only = cli.run_backup(ctx, db, files_only=True)
        self.assertIsNone(files_only.db_path)
        self.assertIsNotNone(files_only.media_path)
        self.assertEqual(len(list(ctx.backups_dir.glob("db_*.sqlite3"))), 1)

    def test_backup_rotates_regular_to_30_and_keeps_snapshots(self):
        ctx, tmp = self.temp()
        db_path = tmp / "db.sqlite3"
        make_sqlite_db(db_path)
        db = cli.DbSpec(engine="sqlite3", name=str(db_path))
        ctx.backups_dir.mkdir(parents=True)
        for index in range(31):
            ts = f"20260101_0000{index:02d}"
            (ctx.backups_dir / f"db_{ts}.sqlite3").write_bytes(b"")
            (ctx.backups_dir / f"media_{ts}.tar.gz").write_bytes(b"")
        for index in range(3):
            (ctx.backups_dir / f"db_pre_restore_2025010{index}_000000.sqlite3").write_bytes(b"")

        cli.run_backup(ctx, db)

        self.assertEqual(len(list(ctx.backups_dir.glob("db_*.sqlite3"))) - len(list(ctx.backups_dir.glob("db_pre_restore_*"))), 30)
        self.assertEqual(len(list(ctx.backups_dir.glob("media_*.tar.gz"))) - len(list(ctx.backups_dir.glob("media_pre_restore_*"))), 30)
        self.assertEqual(len(list(ctx.backups_dir.glob("db_pre_restore_*"))), 3)

    def test_backup_refuses_backups_inside_media_root(self):
        ctx, tmp = self.temp()
        ctx.env["CSMP_BACKUP_DIR"] = str(tmp / "media" / "backups")
        db_path = tmp / "db.sqlite3"
        make_sqlite_db(db_path)
        with self.assertRaises(cli.CliError) as raised:
            cli.run_backup(ctx, cli.DbSpec("sqlite3", str(db_path)))
        self.assertIn("MEDIA_ROOT", str(raised.exception))


# ----------------------------------------------------------------------- restore


class RestoreTests(TempMixin, TestCase):
    def setUp(self):
        self.ctx, self.tmp = self.temp()
        self.db_path = self.tmp / "db.sqlite3"
        make_sqlite_db(self.db_path)
        self.db = cli.DbSpec(engine="sqlite3", name=str(self.db_path))
        (self.tmp / "media" / "attachments").mkdir()
        (self.tmp / "media" / "attachments" / "a.txt").write_text("附件", encoding="utf-8")

    def test_restore_recovers_data_and_writes_snapshot(self):
        backup = cli.run_backup(self.ctx, self.db)
        write_drill(self.db_path, "被改坏")
        (self.tmp / "media" / "attachments" / "a.txt").unlink()

        result = cli.run_restore(
            self.ctx, self.db, backup.db_path, yes=True, ask=lambda prompt: "y"
        )

        self.assertTrue(result.db_restored)
        self.assertEqual(read_drill(self.db_path), "备份前")
        self.assertEqual(len(result.snapshots), 2)
        self.assertTrue((self.ctx.backups_dir / f"db_pre_restore_{backup.timestamp}.sqlite3").exists())
        self.assertTrue((self.ctx.backups_dir / f"media_pre_restore_{backup.timestamp}.tar.gz").exists())
        # 快照抓的是「恢复前」的坏数据
        self.assertEqual(read_drill(self.ctx.backups_dir / f"db_pre_restore_{backup.timestamp}.sqlite3"), "被改坏")

    def test_find_counterpart_keeps_regular_and_snapshot_classes_apart(self):
        ts = "20260101_000000"
        self.ctx.backups_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.backups_dir / f"db_{ts}.sqlite3").write_bytes(b"")
        (self.ctx.backups_dir / f"media_{ts}.tar.gz").write_bytes(b"")
        (self.ctx.backups_dir / f"db_pre_restore_{ts}.sqlite3").write_bytes(b"")
        (self.ctx.backups_dir / f"media_pre_restore_{ts}.tar.gz").write_bytes(b"")

        regular = cli.find_counterpart(self.ctx.backups_dir, "media", ts)
        snapshot = cli.find_counterpart(self.ctx.backups_dir, "media", ts, pre_restore=True)

        self.assertEqual(regular.name, f"media_{ts}.tar.gz")
        self.assertEqual(snapshot.name, f"media_pre_restore_{ts}.tar.gz")

    def test_restore_asks_about_counterpart_and_restores_both(self):
        backup = cli.run_backup(self.ctx, self.db)
        write_drill(self.db_path, "被改坏")
        (self.tmp / "media" / "attachments" / "a.txt").unlink()
        prompts: list[str] = []

        def ask(prompt: str) -> str:
            prompts.append(prompt)
            return "y" if "一并恢复" in prompt else "yes"

        result = cli.run_restore(self.ctx, self.db, backup.db_path, ask=ask)

        self.assertTrue(result.db_restored)
        self.assertTrue(result.media_restored)
        self.assertTrue(any("一并恢复" in p for p in prompts))
        self.assertEqual(read_drill(self.db_path), "备份前")
        self.assertTrue((self.tmp / "media" / "attachments" / "a.txt").exists())

    def test_restore_without_confirmation_does_nothing(self):
        backup = cli.run_backup(self.ctx, self.db)
        write_drill(self.db_path, "被改坏")
        with self.assertRaises(cli.CliError) as raised:
            cli.run_restore(self.ctx, self.db, backup.db_path, ask=lambda prompt: "no")
        self.assertIn("已取消", str(raised.exception))
        self.assertEqual(read_drill(self.db_path), "被改坏")

    def test_restore_treats_eof_as_cancel(self):
        backup = cli.run_backup(self.ctx, self.db)
        write_drill(self.db_path, "被改坏")

        def no_input(prompt: str) -> str:
            raise EOFError

        with self.assertRaises(cli.CliError) as raised:
            cli.run_restore(self.ctx, self.db, backup.db_path, ask=no_input)
        self.assertIn("已取消", str(raised.exception))
        self.assertEqual(read_drill(self.db_path), "被改坏")

    def test_restore_yes_restores_pair_without_prompting(self):
        backup = cli.run_backup(self.ctx, self.db)
        write_drill(self.db_path, "被改坏")

        def no_input(prompt: str) -> str:
            raise EOFError

        result = cli.run_restore(self.ctx, self.db, backup.db_path, yes=True, ask=no_input)
        self.assertTrue(result.db_restored)
        self.assertTrue(result.media_restored)
        self.assertEqual(read_drill(self.db_path), "备份前")

    def test_restore_aborts_when_snapshot_fails(self):
        backup = cli.run_backup(self.ctx, self.db)
        write_drill(self.db_path, "被改坏")
        # 文件库路径变成一个文件 → media 快照失败
        broken = self.tmp / "broken-media"
        broken.write_text("不是目录", encoding="utf-8")
        self.ctx.env["CSMP_MEDIA_ROOT"] = str(broken)

        with self.assertRaises(cli.CliError) as raised:
            cli.run_restore(self.ctx, self.db, backup.db_path, yes=True, ask=lambda p: "y")
        self.assertIn("快照失败", str(raised.exception))
        # 中止且没覆盖现有数据
        self.assertEqual(read_drill(self.db_path), "被改坏")

    def test_restore_keeps_10_pre_restore_snapshots(self):
        backup = cli.run_backup(self.ctx, self.db)
        self.ctx.backups_dir.mkdir(parents=True, exist_ok=True)
        for index in range(12):
            ts = f"2025010{index // 10}_0000{index:02d}"
            (self.ctx.backups_dir / f"db_pre_restore_{ts}.sqlite3").write_bytes(b"")
            (self.ctx.backups_dir / f"media_pre_restore_{ts}.tar.gz").write_bytes(b"")

        cli.run_restore(self.ctx, self.db, backup.db_path, yes=True, ask=lambda p: "y")

        self.assertEqual(len(list(self.ctx.backups_dir.glob("db_pre_restore_*"))), 10)
        self.assertEqual(len(list(self.ctx.backups_dir.glob("media_pre_restore_*"))), 10)
        # 常规备份不会被预恢复轮转清掉
        self.assertTrue(backup.db_path.exists())

    def test_restore_files_only_keeps_database(self):
        backup = cli.run_backup(self.ctx, self.db)
        write_drill(self.db_path, "被改坏")
        (self.tmp / "media" / "attachments" / "a.txt").unlink()

        result = cli.run_restore(
            self.ctx, self.db, backup.media_path, files_only=True, yes=True, ask=lambda p: "y"
        )

        self.assertTrue(result.media_restored)
        self.assertFalse(result.db_restored)
        self.assertEqual(read_drill(self.db_path), "被改坏")
        self.assertTrue((self.tmp / "media" / "attachments" / "a.txt").exists())


# ------------------------------------------------------------------------- check


class CheckTests(TempMixin, TestCase):
    def test_check_is_read_only_and_reports_all_sections(self):
        ctx, tmp = self.temp()
        cli.generate_config(Path(ctx.env["CSMP_CONFIG_FILE"]), 8000)
        mark_deps_synced(ctx)
        (tmp / "media" / "a.txt").write_text("x", encoding="utf-8")
        before = sorted(p.name for p in (tmp / "media").rglob("*"))

        out = capture(cli.cmd_check, ctx)

        for section in ("Python：", "Django：", "配置：", "依赖：", "数据库：", "文件库：", "备份："):
            self.assertIn(section, out)
        self.assertEqual(sorted(p.name for p in (tmp / "media").rglob("*")), before)
        self.assertFalse((tmp / "backups").exists())
        self.assertEqual(BusinessType.objects.count(), 0)
        self.assertEqual(User.objects.count(), 0)

    def test_check_warns_on_python_below_minimum_without_crashing(self):
        ctx, tmp = self.temp()
        cli.generate_config(Path(ctx.env["CSMP_CONFIG_FILE"]), 8000)
        mark_deps_synced(ctx)
        with patch.object(sys, "version_info", (3, 10, 0, "final", 0)), patch.object(
            cli.platform, "python_version", return_value="3.10.0"
        ):
            out = capture(cli.cmd_check, ctx)
        self.assertIn("[WARN]", out)
        self.assertIn("3.11", out)

    def test_check_accepts_python_above_minimum(self):
        ctx, tmp = self.temp()
        cli.generate_config(Path(ctx.env["CSMP_CONFIG_FILE"]), 8000)
        mark_deps_synced(ctx)
        with patch.object(sys, "version_info", (3, 13, 0, "final", 0)), patch.object(
            cli.platform, "python_version", return_value="3.13.0"
        ):
            out = capture(cli.cmd_check, ctx)
        self.assertNotIn("[WARN] 最低支持", out)
        self.assertIn("3.13.0", out)

    def test_check_reports_deps_out_of_sync(self):
        ctx, tmp = self.temp()
        cli.generate_config(Path(ctx.env["CSMP_CONFIG_FILE"]), 8000)
        out = capture(cli.cmd_check, ctx)
        self.assertIn("依赖：与清单不同步", out)


# -------------------------------------------------------------------------- deps


class DepsTests(TempMixin, TestCase):
    def test_deps_skips_install_when_hash_unchanged(self):
        ctx, tmp = self.temp()
        mark_deps_synced(ctx)
        with patch("cli.subprocess.run") as run:
            changed = cli.sync_deps(ctx)
        self.assertFalse(changed)
        run.assert_not_called()

    def test_deps_runs_install_once_when_hash_changes(self):
        ctx, tmp = self.temp()
        ctx.deps_hash_file.write_text("stale-hash\n", encoding="utf-8")
        done = subprocess.CompletedProcess([], 0, stdout="ok", stderr="")
        with patch("cli.subprocess.run", return_value=done) as run:
            changed = cli.sync_deps(ctx)
        self.assertTrue(changed)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(
            ctx.deps_hash_file.read_text(encoding="utf-8").strip(),
            cli.requirements_hash(ctx.requirements_path),
        )

        with patch("cli.subprocess.run") as run_again:
            self.assertFalse(cli.sync_deps(ctx))
        run_again.assert_not_called()

    def test_deps_failure_raises_without_recording_hash(self):
        ctx, tmp = self.temp()
        failed = subprocess.CompletedProcess([], 1, stdout="", stderr="no network")
        with patch("cli.subprocess.run", return_value=failed):
            with self.assertRaises(cli.CliError) as raised:
                cli.sync_deps(ctx)
        self.assertIn("依赖安装失败", str(raised.exception))
        self.assertFalse(ctx.deps_hash_file.exists())


# ------------------------------------------------------------------- reset-admin


class ResetAdminTests(TempMixin, TestCase):
    def setUp(self):
        self.ctx, self.tmp = self.temp()

    def test_reset_admin_sets_initial_password_and_writes_audit(self):
        user = User.objects.create_superuser("admin", "Other#2026")
        out = capture(cli.cmd_reset_admin, self.ctx)

        user.refresh_from_db()
        self.assertTrue(user.check_password("123456"))
        self.assertIn("已重置", out)
        log = OperationLog.objects.get()
        self.assertEqual(log.action, "update")
        self.assertEqual(log.table_name, "auth_user")
        self.assertEqual(log.username, "部署脚本")
        self.assertEqual(log.record_id, user.pk)
        self.assertIsNone(log.user_id)
        self.assertIn("***", log.changes)
        self.assertNotIn("123456", log.changes)

    def test_reset_admin_skips_audit_when_password_already_initial(self):
        user = User.objects.create_superuser("admin", "123456")
        out = capture(cli.cmd_reset_admin, self.ctx)

        self.assertIn("无需重置", out)
        self.assertEqual(OperationLog.objects.count(), 0)
        user.refresh_from_db()
        self.assertTrue(user.check_password("123456"))

    def test_reset_admin_reports_missing_superuser(self):
        self.assertEqual(cli.cmd_reset_admin(self.ctx), 1)
        self.assertEqual(OperationLog.objects.count(), 0)

    def test_reset_admin_uses_configured_username(self):
        self.ctx.env["CSMP_ADMIN_USERNAME"] = "boss"
        User.objects.create_superuser("boss", "Other#2026")
        User.objects.create_superuser("admin", "Other#2026")

        cli.cmd_reset_admin(self.ctx)

        boss = User.objects.get(username="boss")
        admin = User.objects.get(username="admin")
        self.assertTrue(boss.check_password("123456"))
        self.assertTrue(admin.check_password("Other#2026"))


# ------------------------------------------------------------------------ status


class StatusTests(TempMixin, TestCase):
    def test_status_reports_pid_db_media_backups_and_log_tail(self):
        ctx, tmp = self.temp()
        (tmp / "media" / "x.bin").write_bytes(b"12345")
        ctx.backups_dir.mkdir(parents=True)
        (ctx.backups_dir / "db_20260101_000000.sqlite3").write_bytes(b"")
        (ctx.backups_dir / "db_20260102_000000.sqlite3").write_bytes(b"")
        (ctx.backups_dir / "media_20260101_000000.tar.gz").write_bytes(b"")
        Path(ctx.env["CSMP_LOG_FILE"]).write_text(
            "\n".join(f"line{index}" for index in range(1, 16)), encoding="utf-8"
        )

        out = capture(cli.cmd_status, ctx)

        self.assertIn("服务：", out)
        self.assertIn("端口：", out)
        self.assertIn("数据库：", out)
        self.assertIn("文件库：", out)
        self.assertIn("1 个文件", out)
        self.assertIn("常规备份：数据库 2 份，文件库 1 份", out)
        self.assertIn("日志末尾", out)
        self.assertIn("line15", out)
        self.assertNotIn("line5", out)

    def test_status_reports_running_pid(self):
        ctx, tmp = self.temp()
        ctx.pid_file.write_text(
            '{"pid": %d, "port": 18000}' % os.getpid(), encoding="utf-8"
        )
        out = capture(cli.cmd_status, ctx)
        self.assertIn("运行中", out)
        self.assertIn("18000", out)

    def test_status_reports_not_running(self):
        ctx, tmp = self.temp()
        out = capture(cli.cmd_status, ctx)
        self.assertIn("未运行", out)


# ------------------------------------------------------------------- 菜单与入口


class MenuTests(TempMixin, TestCase):
    def test_menu_lists_every_command(self):
        ctx, tmp = self.temp()
        with patch("builtins.input", return_value="q"):
            out = capture(cli.cmd_menu, ctx)
        for name, _ in cli.MENU_ITEMS:
            self.assertIn(name, out)
        self.assertIn("退出", out)

    def test_menu_dispatches_selected_command(self):
        ctx, tmp = self.temp()
        with patch("builtins.input", return_value="1"), patch.object(
            cli, "cmd_start", return_value=0
        ) as start:
            self.assertEqual(cli.cmd_menu(ctx), 0)
        start.assert_called_once()

    def test_menu_restore_prompts_for_backup_name(self):
        ctx, tmp = self.temp()
        with patch("builtins.input", side_effect=["6", "db_20260101_000000.sqlite3"]), patch.object(
            cli, "cmd_restore", return_value=0
        ) as restore:
            self.assertEqual(cli.cmd_menu(ctx), 0)
        restore.assert_called_once()
        self.assertEqual(restore.call_args[0][1], "db_20260101_000000.sqlite3")

    def test_menu_rejects_invalid_choice(self):
        ctx, tmp = self.temp()
        with patch("builtins.input", return_value="99"):
            self.assertEqual(cli.cmd_menu(ctx), 2)


# ----------------------------------------------------------------- F-20 句柄


class FileHandleTests(TempMixin, TestCase):
    def test_backup_and_restore_release_file_handles(self):
        ctx, tmp = self.temp()
        db_path = tmp / "db.sqlite3"
        make_sqlite_db(db_path)
        (tmp / "media" / "a.txt").write_text("x", encoding="utf-8")
        db = cli.DbSpec("sqlite3", str(db_path))

        backup = cli.run_backup(ctx, db)
        cli.run_restore(ctx, db, backup.db_path, yes=True, ask=lambda p: "y")

        # Windows 上句柄没释放会在这里抛 PermissionError
        shutil.rmtree(tmp)
        self.assertFalse(tmp.exists())
