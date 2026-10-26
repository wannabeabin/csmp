"""cli.py 的备份/恢复与依赖判定测试

CLI 平时通过子进程与真实目录工作，这里只测纯函数与「数据库 + 文件库」
的备份恢复流程：把 BASE_DIR / BACKUP_DIR / MEDIA_DIR / DB_FILE 全部
指到临时目录，不碰真实数据。
"""
import builtins
import io
import os
import sqlite3
import tarfile
import tempfile
import shutil
import unittest
from pathlib import Path
from unittest import mock

import cli


class CliBackupBaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='csmp-cli-test-'))
        self.backup_dir = self.tmp / 'backups'
        self.media_dir = self.tmp / 'media'
        self.db_file = self.tmp / 'db.sqlite3'
        self.backup_dir.mkdir()
        self.media_dir.mkdir()
        (self.media_dir / 'contracts').mkdir()
        (self.media_dir / 'contracts' / 'a.pdf').write_bytes(b'old-media')

        conn = sqlite3.connect(self.db_file)
        conn.execute('create table t(x)')
        conn.execute("insert into t values ('db-old')")
        conn.commit()
        conn.close()

        self.patches = [
            mock.patch.object(cli, 'BASE_DIR', self.tmp),
            mock.patch.object(cli, 'BACKUP_DIR', self.backup_dir),
            mock.patch.object(cli, 'MEDIA_DIR', self.media_dir),
            mock.patch.object(cli, 'DB_FILE', self.db_file),
            mock.patch.object(cli, 'PID_FILE', self.tmp / '.service.pid'),
            mock.patch.object(cli, 'DEPS_STATE_FILE', self.tmp / '.deps_state'),
            mock.patch.dict(os.environ, {'DB_ENGINE': 'sqlite'}),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _db_value(self):
        conn = sqlite3.connect(self.db_file)
        try:
            return conn.execute('select x from t').fetchone()[0]
        finally:
            conn.close()

    def _set_db_value(self, value):
        conn = sqlite3.connect(self.db_file)
        conn.execute('delete from t')
        conn.execute('insert into t values (?)', (value,))
        conn.commit()
        conn.close()

    def _answer(self, *values):
        """按顺序替换 input() 返回值"""
        answers = iter(values)
        return mock.patch.object(builtins, 'input', lambda *a, **k: next(answers))


class BackupTests(CliBackupBaseTests):
    def test_backup_creates_matching_db_and_media_files(self):
        self.assertTrue(cli.cmd_backup())

        groups = cli._backup_sets()
        self.assertEqual(len(groups), 1)
        self.assertTrue(groups[0]['db'])
        self.assertTrue(groups[0]['media'])
        self.assertEqual(groups[0]['db'].name, f"db_{groups[0]['ts']}.sqlite3")
        self.assertEqual(
            groups[0]['media'].name, f"media_{groups[0]['ts']}.tar.gz",
        )

    def test_db_only_backup_skips_media(self):
        self.assertTrue(cli.cmd_backup(db_only=True))
        self.assertEqual(len(cli._backup_files()), 1)
        self.assertEqual(len(cli._media_backup_files()), 0)

    def test_files_only_backup_skips_database(self):
        self.assertTrue(cli.cmd_backup(files_only=True))
        self.assertEqual(len(cli._backup_files()), 0)
        self.assertEqual(len(cli._media_backup_files()), 1)

    def test_conflicting_flags_rejected(self):
        self.assertFalse(cli.cmd_backup(db_only=True, files_only=True))

    def test_retention_keeps_latest(self):
        with mock.patch.object(cli, 'BACKUP_KEEP', 2):
            for _ in range(3):
                self.assertTrue(cli.cmd_backup())
        self.assertEqual(len(cli._backup_files()), 2)
        self.assertEqual(len(cli._media_backup_files()), 2)


class RestoreTests(CliBackupBaseTests):
    def setUp(self):
        super().setUp()
        self.assertTrue(cli.cmd_backup())

    def test_restore_both_database_and_media(self):
        self._set_db_value('db-new')
        (self.media_dir / 'contracts' / 'a.pdf').write_bytes(b'changed')
        (self.media_dir / 'extra.pdf').write_bytes(b'extra')

        with self._answer('1', 'RESTORE'):
            self.assertTrue(cli.cmd_restore())

        self.assertEqual(self._db_value(), 'db-old')
        self.assertEqual(
            (self.media_dir / 'contracts' / 'a.pdf').read_bytes(), b'old-media',
        )
        self.assertFalse((self.media_dir / 'extra.pdf').exists())

    def test_restore_files_only_keeps_database(self):
        self._set_db_value('db-new')
        (self.media_dir / 'contracts' / 'a.pdf').write_bytes(b'changed')

        with self._answer('1', 'RESTORE'):
            self.assertTrue(cli.cmd_restore(files_only=True))

        self.assertEqual(self._db_value(), 'db-new')
        self.assertEqual(
            (self.media_dir / 'contracts' / 'a.pdf').read_bytes(), b'old-media',
        )

    def test_restore_db_only_keeps_media(self):
        self._set_db_value('db-new')
        (self.media_dir / 'contracts' / 'a.pdf').write_bytes(b'changed')

        with self._answer('1', 'RESTORE'):
            self.assertTrue(cli.cmd_restore(db_only=True))

        self.assertEqual(self._db_value(), 'db-old')
        self.assertEqual(
            (self.media_dir / 'contracts' / 'a.pdf').read_bytes(), b'changed',
        )

    def test_restore_creates_pre_restore_snapshots(self):
        self._set_db_value('db-new')
        with self._answer('1', 'RESTORE'):
            self.assertTrue(cli.cmd_restore())

        self.assertTrue(
            any(p.name.startswith('db_pre_restore_') for p in cli._backup_files()),
        )
        self.assertTrue(any(
            p.name.startswith('media_pre_restore_')
            for p in cli._media_backup_files()
        ))

    def test_wrong_confirmation_cancels(self):
        self._set_db_value('db-new')
        with self._answer('1', 'no'):
            self.assertFalse(cli.cmd_restore())
        self.assertEqual(self._db_value(), 'db-new')


class SafeExtractTests(CliBackupBaseTests):
    def _tar_with(self, name, payload=b'x'):
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode='w:gz') as tar:
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
        buffer.seek(0)
        return tarfile.open(fileobj=buffer, mode='r:gz')

    def test_rejects_path_traversal(self):
        with self._tar_with('../evil.txt') as tar:
            with self.assertRaises(ValueError):
                cli._safe_extract_tar(tar, self.media_dir)

    def test_rejects_symlink(self):
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode='w:gz') as tar:
            info = tarfile.TarInfo('link')
            info.type = tarfile.SYMTYPE
            info.linkname = '/etc/passwd'
            tar.addfile(info)
        buffer.seek(0)
        with tarfile.open(fileobj=buffer, mode='r:gz') as tar:
            with self.assertRaises(ValueError):
                cli._safe_extract_tar(tar, self.media_dir)


class DependencyStateTests(CliBackupBaseTests):
    def test_hash_changes_when_requirements_change(self):
        req = self.tmp / 'requirements.txt'
        req.write_text('Django>=5.2\n', encoding='utf-8')
        first = cli._requirements_hash()
        self.assertIsNotNone(first)

        cli.DEPS_STATE_FILE.write_text(first, encoding='utf-8')
        self.assertTrue(cli._deps_synced())

        req.write_text('Django>=5.2\nopenpyxl>=3.1\n', encoding='utf-8')
        self.assertFalse(cli._deps_synced())
        self.assertNotEqual(cli._requirements_hash(), first)

    def test_missing_state_is_not_synced(self):
        (self.tmp / 'requirements.txt').write_text('Django>=5.2\n', encoding='utf-8')
        self.assertFalse(cli._deps_synced())
