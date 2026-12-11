"""附件验收测试：每个函数对应一条 FL 需求编号（FL-01 ~ FL-12，含 11a/11b/11c）。

三张表（合同、项目文件、杂项备查）共用 `csmp.api.attachments` 一套实现，
因此凡涉及「三张表一致」的条款都在同一个用例里逐表跑一遍（FL-05、FL-10、FL-11、FL-11b、FL-11c）。
"""
from __future__ import annotations

import importlib
import json
import shutil
import tempfile
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import get_resolver
from django.urls.resolvers import URLPattern, URLResolver
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from csmp.api import attachments
from csmp.api.attachments import MAX_FILE_SIZE, store_uploaded_file
from csmp.auth import issue_token
from csmp.models import (
    BusinessType,
    CarContract,
    CarProject,
    CarProjectFile,
    MiscRecord,
    OperationLog,
    User,
    UserProfile,
)

CONTRACT_LIST_URL = "/api/car-contracts/"
PROJECT_FILE_LIST_URL = "/api/car-project-files/"
MISC_LIST_URL = "/api/misc-records/"

# 三张带附件的表：接口前缀、模型、审计表名
KINDS = (
    ("contract", "car-contracts", CarContract, "car_contracts"),
    ("project_file", "car-project-files", CarProjectFile, "car_project_files"),
    ("misc", "misc-records", MiscRecord, "misc_records"),
)


class FakeUpload:
    """只报大小、按块吐字节的假上传对象：为 66MB 边界值取证而不必真的分配 66MB 内存。"""

    def __init__(self, name: str, size: int, filler: bytes = b"\0"):
        self.name = name
        self.size = size
        self._filler = filler

    def chunks(self, chunk_size: int = 64 * 1024):
        remaining = self.size
        while remaining > 0:
            step = min(chunk_size, remaining)
            yield self._filler * step
            remaining -= step


class AttachmentTestBase(TransactionTestCase):
    def setUp(self):
        # 每个用例独占一个 MEDIA_ROOT，避免污染仓库 media/ 与用例间互相干扰
        self.media_root = Path(tempfile.mkdtemp(prefix="csmp-media-"))
        self.override = override_settings(MEDIA_ROOT=str(self.media_root))
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.addCleanup(shutil.rmtree, self.media_root, True)

        self.client = APIClient()
        self.user = User.objects.create_user("fl-user", "Pass#2026")
        UserProfile.objects.create(user=self.user, real_name="附件测试")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")

        self.project = CarProject.objects.create(project_id="FL-P1", project_name="附件项目")
        self.project2 = CarProject.objects.create(project_id="FL-P2", project_name="附件项目二")
        self.contract_type = BusinessType.objects.create(name="采购合同", scope="contract")
        self.file_type = BusinessType.objects.create(name="证照", scope="project_file")
        self.misc_type = BusinessType.objects.create(name="框架协议", scope="misc")
        self.seq = 0

    # ---------- 构造数据 ----------

    def detail_url(self, kind: str, pk: int, action: str = "") -> str:
        prefix = next(prefix for key, prefix, _model, _table in KINDS if key == kind)
        return f"/api/{prefix}/{pk}/{action}"

    def post_create(self, kind: str, file, **extra):
        self.seq += 1
        if kind == "contract":
            url = CONTRACT_LIST_URL
            data = {
                "project_id": extra.pop("project_id", "FL-P1"),
                "contract_code": extra.pop("contract_code", f"FL-C-{self.seq}"),
                "contract_type": self.contract_type.pk,
            }
        elif kind == "project_file":
            url = PROJECT_FILE_LIST_URL
            data = {
                "project_id": extra.pop("project_id", "FL-P1"),
                "file_type": self.file_type.pk,
                "title": f"文件-{self.seq}",
            }
        else:
            url = MISC_LIST_URL
            data = {"record_type": self.misc_type.pk, "title": f"杂项-{self.seq}"}
        data.update(extra)
        data["file"] = file
        return self.client.post(url, data, format="multipart")

    def create(self, kind: str, file=None, **extra):
        if file is None:
            self.seq += 1
            file = SimpleUploadedFile(f"附件-{self.seq}.pdf", b"attachment-bytes")
        response = self.post_create(kind, file, **extra)
        self.assertEqual(response.status_code, 201, response.content.decode())
        model = next(model for key, _prefix, model, _table in KINDS if key == kind)
        return model.objects.get(pk=response.json()["id"])

    def duplicate(self, kind: str, item):
        """同表再造一条记录，引用同一个磁盘路径（模拟合同批量新增共享文件）。"""
        self.seq += 1
        common = {
            "file_name": item.file_name,
            "file_path": item.file_path,
            "file_size": item.file_size,
            "file_uploaded_at": item.file_uploaded_at,
        }
        if kind == "contract":
            return CarContract.objects.create(
                project=self.project,
                contract_code=f"FL-D-{self.seq}",
                contract_type=self.contract_type,
                **common,
            )
        if kind == "project_file":
            return CarProjectFile.objects.create(
                project=self.project,
                file_type=self.file_type,
                title=f"复制-{self.seq}",
                **common,
            )
        return MiscRecord.objects.create(
            record_type=self.misc_type, title=f"复制-{self.seq}", **common
        )

    def disk_of(self, item) -> Path:
        return self.media_root / item.file_path

    def download(self, kind: str, pk: int):
        """下载并释放文件句柄：Windows 上未关闭的句柄会让后续删盘失败。"""
        response = self.client.get(self.detail_url(kind, pk, "download-file/"))
        body = b"".join(response.streaming_content) if response.streaming else response.content
        response.close()
        return response, body

    # ---------- FL-01 ----------

    def test_FL_01(self):
        """单个附件上限 66MB：恰好允许；超过 400 并给出当前大小；单条与批量同一上限。"""
        exact = FakeUpload("恰好-66MB.pdf", MAX_FILE_SIZE)
        fields = store_uploaded_file(exact, subdir="contracts")
        self.assertEqual(fields["file_size"], MAX_FILE_SIZE)
        self.assertEqual((self.media_root / fields["file_path"]).stat().st_size, MAX_FILE_SIZE)

        over = FakeUpload("超过-66MB.pdf", MAX_FILE_SIZE + 1)
        with self.assertRaises(ValidationError) as ctx:
            store_uploaded_file(over, subdir="contracts")
        message = " ".join(str(x) for x in ctx.exception.detail["file"])
        self.assertIn(str(MAX_FILE_SIZE + 1), message)
        self.assertIn("66MB", message)

        # 单条与批量走同一校验入口：把上限调小后，两处的状态码与文案必须一致
        with mock.patch.object(attachments, "MAX_FILE_SIZE", 100):
            single_over = self.post_create("contract", SimpleUploadedFile("a.pdf", b"a" * 101))
            self.assertEqual(single_over.status_code, 400)
            single_message = single_over.json()["file"][0]
            self.assertIn("101", single_message)

            batch_over = self.client.post(
                f"{CONTRACT_LIST_URL}batch-create/",
                {
                    "project_ids": json.dumps(["FL-P1", "FL-P2"]),
                    "contract_code": "FL-BATCH-OVER",
                    "contract_type": self.contract_type.pk,
                    "file": SimpleUploadedFile("a.pdf", b"a" * 101),
                },
                format="multipart",
            )
            self.assertEqual(batch_over.status_code, 400)
            self.assertEqual(batch_over.json()["file"], [single_message])

            single_ok = self.post_create("contract", SimpleUploadedFile("a.pdf", b"a" * 100))
            self.assertEqual(single_ok.status_code, 201)

    # ---------- FL-02 ----------

    def test_FL_02(self):
        """扩展名白名单不区分大小写；无扩展名与 .html/.svg/.js/.exe 一律 400。"""
        allowed = self.post_create("contract", SimpleUploadedFile("报价单.PDF", b"data"))
        self.assertEqual(allowed.status_code, 201)
        record = CarContract.objects.get(pk=allowed.json()["id"])
        self.assertTrue(record.file_path.endswith(".pdf"), record.file_path)

        for name in ("页面.html", "图标.svg", "脚本.js", "程序.exe", "无扩展名"):
            response = self.post_create("project_file", SimpleUploadedFile(name, b"data"))
            self.assertEqual(response.status_code, 400, name)
            self.assertIn("file", response.json(), name)
        self.assertEqual(CarProjectFile.objects.count(), 0)

    # ---------- FL-03 ----------

    def test_FL_03(self):
        """磁盘名由系统生成（UUID + 原扩展名），与原始文件名分离，路径用 POSIX 分隔符。"""
        response = self.post_create("contract", SimpleUploadedFile("原始合同 V1.PDF", b"bytes"))
        self.assertEqual(response.status_code, 201)
        first = CarContract.objects.get(pk=response.json()["id"])

        self.assertEqual(first.file_name, "原始合同 V1.PDF")
        self.assertRegex(first.file_path, r"^contracts/[0-9a-f]{32}\.pdf$")
        self.assertNotIn("\\", first.file_path)
        self.assertNotIn("原始合同", first.file_path)
        self.assertTrue(self.disk_of(first).is_file())

        second = self.create("contract")
        self.assertNotEqual(first.file_path, second.file_path)

    # ---------- FL-04 ----------

    def test_FL_04(self):
        """原始文件名入库最长 255 字：超长截断且保留扩展名，不得 500。"""
        long_name = "合同" * 200 + ".pdf"  # 404 字
        response = self.post_create("misc", SimpleUploadedFile(long_name, b"bytes"))
        self.assertEqual(response.status_code, 201, response.content.decode())
        item = MiscRecord.objects.get(pk=response.json()["id"])
        self.assertEqual(len(item.file_name), 255)
        self.assertTrue(item.file_name.endswith(".pdf"))
        self.assertTrue(self.disk_of(item).is_file())

    # ---------- FL-05 ----------

    def test_FL_05(self):
        """下载时磁盘文件不存在 404，不得 200 空文件；三张表一致；file_path 为空也是 404。"""
        for kind, _prefix, model, _table in KINDS:
            item = self.create(kind)
            self.disk_of(item).unlink()

            response, _body = self.download(kind, item.pk)
            self.assertEqual(response.status_code, 404, kind)
            self.assertNotIn("attachment", response.get("Content-Disposition", ""), kind)

            # 脏数据：file_path 为空统一按「该记录未上传文件」404，不按资源分叉
            model.objects.filter(pk=item.pk).update(file_path="")
            response, _body = self.download(kind, item.pk)
            self.assertEqual(response.status_code, 404, kind)
            self.assertIn("该记录未上传文件", response.json()["error"], kind)

    # ---------- FL-06 ----------

    def test_FL_06(self):
        """下载路径解析后必须仍在 MEDIA_ROOT 内，越界 404；删除清理走同一校验。"""
        outside = self.media_root.parent / "fl-outside-secret.txt"
        outside.write_bytes(b"secret")
        self.addCleanup(lambda: outside.exists() and outside.unlink())

        item = self.create("contract")
        for escape in (f"../{outside.name}", "../../etc/passwd"):
            CarContract.objects.filter(pk=item.pk).update(file_path=escape)
            response, _body = self.download("contract", item.pk)
            self.assertEqual(response.status_code, 404, escape)

        CarContract.objects.filter(pk=item.pk).update(file_path=f"../{outside.name}")
        response = self.client.delete(self.detail_url("contract", item.pk))
        self.assertEqual(response.status_code, 204)
        self.assertTrue(outside.exists(), "清理不得删除 MEDIA_ROOT 之外的文件")

    # ---------- FL-07 ----------

    def test_FL_07(self):
        """Content-Length 取磁盘实际大小；中文文件名 UTF-8 编码不乱码不头注入；带 nosniff。"""
        content = b"%PDF-1.4 attachment-bytes"
        item = self.create(
            "contract", SimpleUploadedFile("合同扫描件.pdf", content), contract_code="FL-07"
        )
        # 库里 file_size 被改脏，不得影响 Content-Length
        CarContract.objects.filter(pk=item.pk).update(file_size=999999)

        response, body = self.download("contract", item.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Length"], str(len(content)))
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        disposition = response["Content-Disposition"]
        self.assertTrue(disposition.startswith("attachment"))
        self.assertIn("filename*=utf-8''", disposition)
        self.assertEqual(
            unquote(disposition.split("filename*=utf-8''", 1)[1]), "合同扫描件.pdf"
        )
        self.assertEqual(body, content)

        # 头注入：文件名带换行不得进入响应头
        CarContract.objects.filter(pk=item.pk).update(
            file_name="evil.pdf\r\nX-Injected: 1"
        )
        response, _body = self.download("contract", item.pk)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("X-Injected", dict(response.items()))
        self.assertNotIn("\r", response["Content-Disposition"])
        self.assertNotIn("\n", response["Content-Disposition"])

    # ---------- FL-08 ----------

    def test_FL_08(self):
        """替换顺序：写新文件 → 保存记录 → 删旧文件；保存失败时旧附件仍在、记录仍指旧路径。"""
        item = self.create("contract", SimpleUploadedFile("旧附件.pdf", b"old-bytes"))
        old_path = item.file_path
        old_disk = self.disk_of(item)

        with mock.patch.object(CarContract, "save", side_effect=RuntimeError("数据库故障")):
            response = self.client.post(
                self.detail_url("contract", item.pk, "upload-file/"),
                {"file": SimpleUploadedFile("新附件.pdf", b"new-bytes")},
                format="multipart",
            )
        self.assertEqual(response.status_code, 500, response.content.decode())

        item.refresh_from_db()
        self.assertEqual(item.file_path, old_path)
        self.assertEqual(item.file_name, "旧附件.pdf")
        self.assertTrue(old_disk.is_file(), "保存失败时旧附件必须仍在")
        self.assertEqual(
            sorted(path.name for path in old_disk.parent.iterdir()),
            [old_disk.name],
            "保存失败时新写的文件不应留下孤儿",
        )

    # ---------- FL-09 ----------

    def test_FL_09(self):
        """替换前查同表引用：旧路径被其他记录共享时只改本条、不删旧文件。"""
        response = self.client.post(
            f"{CONTRACT_LIST_URL}batch-create/",
            {
                "project_ids": json.dumps(["FL-P1", "FL-P2"]),
                "contract_code": "FL-SHARE",
                "contract_type": self.contract_type.pk,
                "file": SimpleUploadedFile("共享附件.pdf", b"shared-bytes"),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.content.decode())
        first, second = CarContract.objects.filter(
            pk__in=response.json()["created_ids"]
        ).order_by("pk")
        shared_path = first.file_path
        self.assertEqual(second.file_path, shared_path)
        shared_disk = self.disk_of(first)

        response = self.client.post(
            self.detail_url("contract", first.pk, "upload-file/"),
            {"file": SimpleUploadedFile("替换附件.pdf", b"new-bytes")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200)

        first.refresh_from_db()
        second.refresh_from_db()
        self.assertNotEqual(first.file_path, shared_path)
        self.assertEqual(second.file_path, shared_path)
        self.assertTrue(shared_disk.is_file(), "被共享的旧文件不得删除")

        response, body = self.download("contract", second.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body, b"shared-bytes")

    # ---------- FL-10 ----------

    def test_FL_10(self):
        """附件只能替换不能移除：不注册 remove-file，三张表调用都 404，也没有清空四件套的入口。"""
        for kind, _prefix, _model, _table in KINDS:
            item = self.create(kind)
            for method in ("get", "post", "put", "delete"):
                response = getattr(self.client, method)(
                    self.detail_url(kind, item.pk, "remove-file/")
                )
                self.assertEqual(response.status_code, 404, f"{kind} {method}")
            self.assertTrue(self.disk_of(item).is_file(), f"{kind} 附件仍在")

            # 普通编辑不得改写附件四件套（没有「清空」入口）
            response = self.client.patch(
                self.detail_url(kind, item.pk),
                {"file_path": None, "file_name": "", "file_size": 0},
                format="json",
            )
            self.assertEqual(response.status_code, 400, kind)
            self.assertIn("file_path", response.json(), kind)

        self.assertFalse(
            [route for route in self.route_patterns() if "remove-file" in route],
            "不得注册 remove-file 路由",
        )

    def route_patterns(self):
        def walk(patterns):
            for pattern in patterns:
                if isinstance(pattern, URLResolver):
                    yield from walk(pattern.url_patterns)
                elif isinstance(pattern, URLPattern):
                    yield str(pattern.pattern)

        yield from walk(get_resolver().url_patterns)

    # ---------- FL-11 ----------

    def test_FL_11(self):
        """删除记录前查同表引用：还有引用只删记录不删盘，最后一个引用消失才删盘；三表一致。"""
        for kind, _prefix, _model, _table in KINDS:
            first = self.create(kind)
            second = self.duplicate(kind, first)
            shared_disk = self.disk_of(first)

            response = self.client.delete(self.detail_url(kind, first.pk))
            self.assertEqual(response.status_code, 204, kind)
            self.assertTrue(shared_disk.is_file(), f"{kind} 还有引用时不得删盘")
            response, _body = self.download(kind, second.pk)
            self.assertEqual(response.status_code, 200, kind)

            response = self.client.delete(self.detail_url(kind, second.pk))
            self.assertEqual(response.status_code, 204, kind)
            self.assertFalse(shared_disk.exists(), f"{kind} 最后一个引用消失后必须删盘")

    # ---------- FL-11a ----------

    def test_FL_11a(self):
        """引用判定必须发生在删除记录之前：判定时本条记录仍在库里。"""
        for kind, module_name in (
            ("contract", "csmp.api.contracts"),
            ("project_file", "csmp.api.project_files"),
            ("misc", "csmp.api.misc_records"),
        ):
            first = self.create(kind)
            self.duplicate(kind, first)
            model = type(first)
            module = importlib.import_module(module_name)
            original = module.path_referenced_by_others
            record_alive_at_check = []

            def spy(model_arg, file_path, *, exclude_pk=None, _orig=original, _model=model, _pk=first.pk):
                record_alive_at_check.append(_model.objects.filter(pk=_pk).exists())
                return _orig(model_arg, file_path, exclude_pk=exclude_pk)

            with mock.patch.object(module, "path_referenced_by_others", spy):
                response = self.client.delete(self.detail_url(kind, first.pk))
            self.assertEqual(response.status_code, 204, kind)
            self.assertEqual(record_alive_at_check, [True], f"{kind} 判定时记录已消失")

    # ---------- FL-11b ----------

    def test_FL_11b(self):
        """三张表的差别只能是「同表不同」：引用检查与删盘是同一段代码，行为一致。"""
        for _kind, module_name in (
            ("contract", "csmp.api.contracts"),
            ("project_file", "csmp.api.project_files"),
            ("misc", "csmp.api.misc_records"),
        ):
            module = importlib.import_module(module_name)
            self.assertIs(
                module.path_referenced_by_others,
                attachments.path_referenced_by_others,
                module_name,
            )
            self.assertIs(
                module.create_with_attachment,
                attachments.create_with_attachment,
                module_name,
            )
            self.assertIs(
                module.delete_with_attachment,
                attachments.delete_with_attachment,
                module_name,
            )

        # 行为一致：三张表对「共享路径删一条」的处理结果必须相同
        kept = []
        for kind, _prefix, _model, _table in KINDS:
            first = self.create(kind)
            self.duplicate(kind, first)
            disk = self.disk_of(first)
            response = self.client.delete(self.detail_url(kind, first.pk))
            self.assertEqual(response.status_code, 204, kind)
            kept.append(disk.is_file())
        self.assertEqual(kept, [True, True, True])

    # ---------- FL-11c ----------

    def test_FL_11c(self):
        """磁盘删除失败不得让请求失败；记录还在而文件没了时下载 404，不得 500。"""
        for kind, _prefix, _model, _table in KINDS:
            item = self.create(kind)
            disk = self.disk_of(item)
            with mock.patch("pathlib.Path.unlink", side_effect=OSError("文件被占用")):
                response = self.client.delete(self.detail_url(kind, item.pk))
            self.assertEqual(response.status_code, 204, kind)
            self.assertFalse(type(item).objects.filter(pk=item.pk).exists(), kind)
            self.assertTrue(disk.is_file(), f"{kind} 最多留下孤儿文件")

        item = self.create("contract")
        self.disk_of(item).unlink()
        response, _body = self.download("contract", item.pk)
        self.assertEqual(response.status_code, 404)
        response = self.client.get(self.detail_url("contract", item.pk))
        self.assertEqual(response.status_code, 200)

    # ---------- FL-12 ----------

    def test_FL_12(self):
        """上传写一条审计（含文件名与大小）；下载不写日志（F-24）；日志失败不影响文件操作。"""
        item = self.create("contract", SimpleUploadedFile("审计附件.pdf", b"one"))
        OperationLog.objects.all().delete()

        response = self.client.post(
            self.detail_url("contract", item.pk, "upload-file/"),
            {"file": SimpleUploadedFile("替换附件.pdf", b"two")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200)
        log = OperationLog.objects.get(
            action="upload", table_name="car_contracts", record_id=item.pk
        )
        self.assertIn("替换附件.pdf", log.record_desc)
        changes = json.loads(log.changes)
        self.assertEqual(changes["file_name"]["new"], "替换附件.pdf")
        self.assertEqual(changes["file_size"]["new"], 3)

        # F-24（原文 E-14 裁决）：下载是只读动作，不写 download 日志。
        OperationLog.objects.all().delete()
        response, body = self.download("contract", item.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body, b"two")
        self.assertEqual(OperationLog.objects.count(), 0)

        # 下载文件不存在时同样是 404，且不写任何日志。
        item.refresh_from_db()
        self.disk_of(item).unlink()
        OperationLog.objects.all().delete()
        response, _body = self.download("contract", item.pk)
        self.assertEqual(response.status_code, 404)
        self.assertFalse(OperationLog.objects.filter(action="download").exists())

        # 日志写入失败不得影响文件操作
        item = self.create("contract")
        with mock.patch.object(
            OperationLog.objects, "create", side_effect=RuntimeError("日志表坏了")
        ):
            response = self.client.post(
                self.detail_url("contract", item.pk, "upload-file/"),
                {"file": SimpleUploadedFile("日志失败附件.pdf", b"three")},
                format="multipart",
            )
            self.assertEqual(response.status_code, 200)
            item.refresh_from_db()
            self.assertEqual(item.file_name, "日志失败附件.pdf")
            self.assertTrue(self.disk_of(item).is_file())

            response, _body = self.download("contract", item.pk)
            self.assertEqual(response.status_code, 200)
