"""杂项备查验收测试：每个函数对应一条 MS 需求编号。

10 条需求 = MS-01 ~ MS-10，与 spec/requirements.csv 的 test_name 列一一对应
（覆盖门禁 tools/check_coverage.py 按该列比对）。

MS-09 的「同构」断言直接拿项目文件的响应与行为做对照：两张表共用同一套附件
底座与审计口径，若出现分叉应当红在这里，而不是靠人工比对代码。
"""
from __future__ import annotations

import json
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from csmp.auth import issue_token
from csmp.models import (
    BusinessType,
    CarProject,
    CarProjectFile,
    MiscRecord,
    OperationLog,
    User,
    UserProfile,
)

MISC_LIST = "/api/misc-records/"
PROJECT_FILE_LIST = "/api/car-project-files/"


class MiscRecordTestMixin:
    """共享的 setUp、夹具与请求工具（TestCase 直接复用）。"""

    @classmethod
    def setUpClass(cls):
        cls._media_dir = tempfile.mkdtemp(prefix="csmp-ms-media-")
        cls._media_override = override_settings(MEDIA_ROOT=cls._media_dir)
        cls._media_override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._media_override.disable()
        shutil.rmtree(cls._media_dir, ignore_errors=True)

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user("ms-user", "Pass#2026")
        UserProfile.objects.create(user=self.user, real_name="档案员")
        self.other_user = User.objects.create_user("ms-other", "Pass#2026")
        UserProfile.objects.create(user=self.other_user, real_name="接手人")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")
        self.seq = 0

        self.misc_type = BusinessType.objects.create(
            name="框架合同", scope="misc", sort_order=1, is_active=True
        )
        self.misc_type_2 = BusinessType.objects.create(
            name="会议纪要", scope="misc", sort_order=2, is_active=True
        )
        self.disabled_misc_type = BusinessType.objects.create(
            name="停用杂项类型", scope="misc", sort_order=9, is_active=False
        )
        self.settlement_type = BusinessType.objects.create(
            name="电费", scope="settlement", sort_order=1, is_active=True
        )
        self.investment_type = BusinessType.objects.create(
            name="施工费", scope="investment", sort_order=1, is_active=True
        )
        self.project_file_type = BusinessType.objects.create(
            name="产权证", scope="project_file", sort_order=1, is_active=True
        )
        self.contract_type = BusinessType.objects.create(
            name="项目合同", scope="contract", sort_order=1, is_active=True
        )

    # --- 夹具 -------------------------------------------------------------

    def make_pdf(self, name="框架合同.pdf", content=b"%PDF-1.4 ms-test"):
        return SimpleUploadedFile(name, content, content_type="application/pdf")

    def make_record(self, **overrides):
        self.seq += 1
        values = {
            "record_type": self.misc_type,
            "title": f"框架协议{self.seq}",
            "file_name": "框架合同.pdf",
            "file_path": f"misc_records/fixture-{self.seq}.pdf",
            "file_size": 12,
            "file_uploaded_at": timezone.now(),
        }
        values.update(overrides)
        return MiscRecord.objects.create(**values)

    def write_disk(self, file_path: str, content: bytes = b"disk-bytes") -> Path:
        disk = Path(settings.MEDIA_ROOT) / file_path
        disk.parent.mkdir(parents=True, exist_ok=True)
        disk.write_bytes(content)
        return disk

    # --- 请求工具 ---------------------------------------------------------

    def create_payload(self, **overrides):
        data = {
            "record_type": str(self.misc_type.pk),
            "title": "框架协议",
            "file": self.make_pdf(),
        }
        data.update(overrides)
        return data

    def create_record(self, **overrides):
        return self.client.post(MISC_LIST, self.create_payload(**overrides), format="multipart")

    def full_put_payload(self, item: MiscRecord) -> dict:
        return {
            "record_type": item.record_type_id,
            "title": item.title,
            "record_no": item.record_no,
            "party_a": item.party_a,
            "party_b": item.party_b,
            "party_c": item.party_c,
            "sign_date": item.sign_date.isoformat() if item.sign_date else None,
            "valid_until": item.valid_until.isoformat() if item.valid_until else None,
            "remark": item.remark,
        }


class MiscRecordTests(MiscRecordTestMixin, TestCase):
    def test_MS_01(self):
        """没有 project_id：不校验项目存在性、不按负责人过滤，任何登录账号可读写。"""
        response = self.create_record()
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["title"], "框架协议")
        # 响应里没有任何项目维度。
        self.assertNotIn("project_id", body)
        self.assertNotIn("project_name", body)
        self.assertNotIn("project", body)

        # 传 project_id 也不认：未知字段必须报错，不能静默忽略（GL-16、AP-18）。
        response = self.create_record(project_id="PRJ-001")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"project_id": ["未知字段"]})
        self.assertEqual(MiscRecord.objects.count(), 1)

        # 不校验项目存在性：即使项目表为空、编号纯属虚构，也只是「未知字段」。
        self.assertEqual(CarProject.objects.count(), 0)
        response = self.create_record(project_id="NOT-EXIST")
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("项目不存在", json.dumps(response.json(), ensure_ascii=False))

        # 不按项目负责人过滤：另一个普通账号同样能看到并新建。
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.other_user)}")
        response = self.client.get(MISC_LIST)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)
        response = self.create_record(title="接手人新建的框架协议")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["created_by"], self.other_user.pk)

        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")
        self.assertEqual(self.client.get(MISC_LIST).json()["count"], 2)

        # 匿名仍然 401，登录即全功能（GL-20、AP-03）。
        self.assertEqual(APIClient().get(MISC_LIST).status_code, 401)

        # 表里没有项目列，接口里没有项目参（结构层兜底）。
        field_names = {field.name for field in MiscRecord._meta.fields}
        self.assertNotIn("project", field_names)
        self.assertNotIn("project_ref", field_names)
        with connection.cursor() as cursor:
            columns = {
                column.name
                for column in connection.introspection.get_table_description(cursor, "misc_records")
            }
        for column in ("project_id", "project_ref", "contract_ref", "contract_id"):
            self.assertNotIn(column, columns)

    def test_MS_02(self):
        """record_type 必填、存在、scope=misc；停用只拦新建与更换，保留原类型放行。"""
        base = {"title": "框架协议", "file": self.make_pdf()}

        response = self.client.post(MISC_LIST, base, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"record_type": ["请选择类型"]})

        response = self.client.post(
            MISC_LIST, {**base, "record_type": ""}, format="multipart"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"record_type": ["请选择类型"]})

        response = self.client.post(
            MISC_LIST, {**base, "record_type": "999999"}, format="multipart"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"record_type": ["类型不存在，请先在类型字典中创建"]})

        response = self.client.post(
            MISC_LIST, {**base, "record_type": "not-a-number"}, format="multipart"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"record_type": ["必须是类型 id"]})

        # 其他 scope 一律「该类型不适用于杂项备查」，不得报「不存在」。
        for wrong_type in (
            self.settlement_type,
            self.investment_type,
            self.project_file_type,
            self.contract_type,
        ):
            response = self.create_record(record_type=str(wrong_type.pk))
            self.assertEqual(response.status_code, 400)
            message = response.json()["record_type"][0]
            self.assertEqual(message, "该类型不适用于杂项备查")
            self.assertNotIn("不存在", message)

        # 字典里没有 misc 类型时指路类型字典（CS-06）。
        BusinessType.objects.filter(scope="misc").delete()
        response = self.create_record(record_type=str(self.settlement_type.pk))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["record_type"],
            ["还没有可用的杂项类型，请先在类型字典中新增（适用范围选杂项备查）"],
        )
        self.misc_type = BusinessType.objects.create(
            name="框架合同", scope="misc", sort_order=1, is_active=True
        )
        self.misc_type_2 = BusinessType.objects.create(
            name="会议纪要", scope="misc", sort_order=2, is_active=True
        )
        self.disabled_misc_type = BusinessType.objects.create(
            name="停用杂项类型", scope="misc", sort_order=9, is_active=False
        )

        # 新建必须选启用的类型。
        response = self.create_record(record_type=str(self.disabled_misc_type.pk))
        self.assertEqual(response.status_code, 400)
        self.assertIn("该类型已停用", response.json()["record_type"][0])

        response = self.create_record()
        self.assertEqual(response.status_code, 201)
        pk = response.json()["id"]

        # 原类型停用后，保留原类型的编辑仍放行（CS-05 第 ① 步）。
        self.misc_type.is_active = False
        self.misc_type.save()
        response = self.client.patch(f"{MISC_LIST}{pk}/", {"remark": "停用后补备注"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["remark"], "停用后补备注")

        payload = self.full_put_payload(MiscRecord.objects.get(pk=pk))
        payload["title"] = "停用后改标题"
        response = self.client.put(f"{MISC_LIST}{pk}/", payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["title"], "停用后改标题")

        # 更换成停用类型 → 拒绝；更换成启用的 misc 类型 → 放行。
        response = self.client.patch(
            f"{MISC_LIST}{pk}/", {"record_type": self.disabled_misc_type.pk}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("该类型已停用", response.json()["record_type"][0])

        response = self.client.patch(
            f"{MISC_LIST}{pk}/", {"record_type": self.misc_type_2.pk}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["record_type"], self.misc_type_2.pk)
        self.assertEqual(response.json()["record_type_name"], "会议纪要")

        # 更换成其他 scope → 「不适用于杂项备查」。
        response = self.client.patch(
            f"{MISC_LIST}{pk}/", {"record_type": self.contract_type.pk}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["record_type"], ["该类型不适用于杂项备查"])

    def test_MS_03(self):
        """title 必填、最长 200；record_no 可空、最长 50。"""
        base = {"record_type": str(self.misc_type.pk), "file": self.make_pdf()}

        response = self.client.post(MISC_LIST, base, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"title": ["该字段必填"]})

        for blank in ("", "   "):
            response = self.client.post(MISC_LIST, {**base, "title": blank}, format="multipart")
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json(), {"title": ["该字段必填"]})

        response = self.client.post(MISC_LIST, {**base, "title": "文" * 201}, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"title": ["最长 200 字"]})

        response = self.client.post(MISC_LIST, {**base, "title": "文" * 200}, format="multipart")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(response.json()["title"]), 200)
        pk = response.json()["id"]

        # record_no 可空：省略、空串都落 NULL（GL-11）。
        response = self.create_record()
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["record_no"])
        self.assertIsNone(MiscRecord.objects.get(pk=response.json()["id"]).record_no)

        response = self.create_record(record_no="")
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["record_no"])
        self.assertIsNone(MiscRecord.objects.get(pk=response.json()["id"]).record_no)

        response = self.create_record(record_no="N" * 51)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["record_no"], ["最长 50 字"])

        response = self.create_record(record_no="N" * 50)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(response.json()["record_no"]), 50)

        # PUT 漏传 title 不得静默置空（AP-07b、E-16）。
        payload = self.full_put_payload(MiscRecord.objects.get(pk=pk))
        del payload["title"]
        response = self.client.put(f"{MISC_LIST}{pk}/", payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"title": ["该字段必填"]})

    def test_MS_04(self):
        """sign_date、valid_until 可空；同时存在时 valid_until 不得早于 sign_date。"""
        response = self.create_record()
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["sign_date"])
        self.assertIsNone(response.json()["valid_until"])
        pk = response.json()["id"]

        response = self.create_record(sign_date="2026-01-10")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["sign_date"], "2026-01-10")
        self.assertIsNone(response.json()["valid_until"])

        response = self.create_record(valid_until="2026-12-31")
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["sign_date"])
        self.assertEqual(response.json()["valid_until"], "2026-12-31")

        response = self.create_record(sign_date="2026-13-01")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["sign_date"], ["日期格式不正确"])

        response = self.create_record(valid_until="2026/01/01")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["valid_until"], ["日期格式不正确"])

        # 有效期早于签署日期 → 400。
        response = self.create_record(sign_date="2026-05-10", valid_until="2026-05-09")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"valid_until": ["有效期至不得早于签署日期"]})

        # 同一天允许。
        response = self.create_record(sign_date="2026-05-10", valid_until="2026-05-10")
        self.assertEqual(response.status_code, 201)

        # PATCH 只改一端时用另一端的历史值参与比较。
        response = self.client.patch(f"{MISC_LIST}{pk}/", {"sign_date": "2026-06-01"}, format="json")
        self.assertEqual(response.status_code, 200)

        response = self.client.patch(f"{MISC_LIST}{pk}/", {"valid_until": "2026-05-31"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"valid_until": ["有效期至不得早于签署日期"]})

        response = self.client.patch(f"{MISC_LIST}{pk}/", {"valid_until": "2026-06-30"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["valid_until"], "2026-06-30")

        # 清空后不再比较（AP-11）。
        response = self.client.patch(f"{MISC_LIST}{pk}/", {"valid_until": ""}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["valid_until"])

        response = self.client.patch(f"{MISC_LIST}{pk}/", {"sign_date": None}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["sign_date"])

        # 只给一端时不因「缺另一端」报错。
        response = self.client.patch(f"{MISC_LIST}{pk}/", {"valid_until": "2020-01-01"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["valid_until"], "2020-01-01")

    def test_MS_05(self):
        """甲、乙、丙三方均可空且彼此独立，不要求成对填写。"""
        response = self.create_record(party_a="甲方公司")
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["party_a"], "甲方公司")
        self.assertIsNone(body["party_b"])
        self.assertIsNone(body["party_c"])
        pk = body["id"]

        response = self.create_record(party_a="甲方公司", party_b="乙方公司")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["party_b"], "乙方公司")
        self.assertIsNone(response.json()["party_c"])

        # 只填乙方 / 只填丙方同样合法（不强制甲乙方成对）。
        response = self.create_record(party_b="只填乙方")
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["party_a"])
        self.assertEqual(response.json()["party_b"], "只填乙方")

        response = self.create_record(party_c="只填丙方")
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["party_a"])
        self.assertIsNone(response.json()["party_b"])
        self.assertEqual(response.json()["party_c"], "只填丙方")

        # 三者彼此独立：改一个不影响另外两个。
        response = self.client.patch(
            f"{MISC_LIST}{pk}/",
            {"party_a": None, "party_b": "乙方公司", "party_c": "丙方公司"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIsNone(body["party_a"])
        self.assertEqual(body["party_b"], "乙方公司")
        self.assertEqual(body["party_c"], "丙方公司")

        response = self.client.patch(f"{MISC_LIST}{pk}/", {"party_a": "重新填写"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["party_a"], "重新填写")
        self.assertEqual(response.json()["party_b"], "乙方公司")

        # 空串清空落 NULL。
        response = self.client.patch(f"{MISC_LIST}{pk}/", {"party_b": ""}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["party_b"])
        self.assertIsNone(MiscRecord.objects.get(pk=pk).party_b)

        # 每列上限 100。
        for field in ("party_a", "party_b", "party_c"):
            response = self.create_record(**{field: "方" * 101})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()[field], ["最长 100 字"])

    def test_MS_06(self):
        """附件必填：新增必须同一次请求带 multipart file，且只能替换、不能移除。"""
        payload = self.create_payload()
        payload.pop("file")
        response = self.client.post(MISC_LIST, payload, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"file": ["附件必填"]})

        # JSON 提交没有 file，同样 400（不得先登记元信息后补附件）。
        response = self.client.post(
            MISC_LIST, {"record_type": str(self.misc_type.pk), "title": "框架协议"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"file": ["附件必填"]})
        self.assertEqual(MiscRecord.objects.count(), 0)

        # 带文件 → 四件套由服务端生成。
        content = b"%PDF-1.4 with-file"
        response = self.create_record(file=self.make_pdf("框架合同原件.pdf", content))
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["file_name"], "框架合同原件.pdf")
        self.assertEqual(body["file_size"], len(content))
        self.assertTrue(body["file_path"].startswith("misc_records/"))
        self.assertNotIn("框架合同原件", body["file_path"])
        self.assertIsNotNone(body["file_uploaded_at"])
        pk = body["id"]

        disk = Path(settings.MEDIA_ROOT) / body["file_path"]
        self.assertTrue(disk.is_file())
        self.assertEqual(disk.read_bytes(), content)

        # 客户端不得直接提交四件套（AP-16）。
        response = self.create_record(file_name="我自己起的名字.pdf")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"file_name": ["只读字段"]})

        # 上传后只能替换、不能移除：没有 remove-file 之类的端点（FL-10、E-17）。
        for path in (
            f"{MISC_LIST}{pk}/remove-file/",
            f"{MISC_LIST}{pk}/delete-file/",
            f"{MISC_LIST}{pk}/files/",
            f"{MISC_LIST}{pk}/upload/",
        ):
            self.assertEqual(self.client.post(path, {}, format="json").status_code, 404)
            self.assertEqual(self.client.delete(path).status_code, 404)

        # 导出归 M10：列表导出已注册；详情级导出仍不存在（AP-03a）。
        self.assertEqual(self.client.get(f"{MISC_LIST}export-excel/").status_code, 200)
        self.assertEqual(self.client.get(f"{MISC_LIST}{pk}/export-excel/").status_code, 404)

        # 替换的唯一入口是 upload-file；缺文件 400。
        response = self.client.post(f"{MISC_LIST}{pk}/upload-file/", {}, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"file": ["附件必填"]})

        response = self.client.post(
            f"{MISC_LIST}{pk}/upload-file/",
            {"file": self.make_pdf("换一份.pdf", b"replacement")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"message": "操作成功"})
        item = MiscRecord.objects.get(pk=pk)
        self.assertEqual(item.file_name, "换一份.pdf")
        self.assertEqual(item.file_size, len(b"replacement"))
        self.assertFalse(disk.exists(), "替换后旧文件应被删除（FL-08）")
        self.assertTrue(Path(settings.MEDIA_ROOT, item.file_path).is_file())

        # 扩展名白名单同样适用（FL-02），走的是同一个底座。
        response = self.create_record(file=SimpleUploadedFile("坏文件.exe", b"MZ", content_type="x"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"file": ["不支持的文件类型"]})

    def test_MS_07(self):
        """created_by 创建时写入当前用户、之后只读；列表返回 created_by_name。"""
        response = self.create_record(sign_date="2026-01-01", valid_until="2026-12-31")
        self.assertEqual(response.status_code, 201)
        body = response.json()
        pk = body["id"]
        self.assertEqual(body["created_by"], self.user.pk)
        self.assertEqual(body["created_by_name"], "档案员")

        # 客户端不得写 created_by / created_by_name。
        response = self.create_record(created_by=self.other_user.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"created_by": ["只读字段"]})

        response = self.create_record(created_by_name="冒名")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"created_by_name": ["只读字段"]})

        response = self.client.patch(f"{MISC_LIST}{pk}/", {"created_by": self.other_user.pk}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"created_by": ["只读字段"]})

        # 列表返回 created_by_name。
        response = self.client.get(MISC_LIST)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["created_by_name"], "档案员")

        # 别人改这条记录，录入人不变（GL-14）。
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.other_user)}")
        response = self.client.patch(f"{MISC_LIST}{pk}/", {"remark": "接手人改的"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["created_by"], self.user.pk)
        self.assertEqual(response.json()["created_by_name"], "档案员")

        # 接手人用 PUT 全量提交也不能改录入人。
        payload = self.full_put_payload(MiscRecord.objects.get(pk=pk))
        payload["remark"] = "接手人改的"
        response = self.client.put(f"{MISC_LIST}{pk}/", payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["created_by"], self.user.pk)

        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")

        # 新建记录归当前登录用户，而不是原录入人。
        response = self.create_record()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["created_by"], self.user.pk)

    def test_MS_08(self):
        """默认 sign_date 降序、created_at 降序；record_type 筛选；搜索与排序按 AP-17。"""
        mar = self.make_record(title="框架协议", record_no="NO-AAA", party_a="甲方公司",
                               party_b="乙方公司", party_c="丙方公司", sign_date=date(2026, 3, 10))
        jan = self.make_record(title="补充协议", record_type=self.misc_type_2, record_no="NO-BBB",
                               sign_date=date(2026, 1, 15), valid_until=date(2026, 6, 30))
        nodate = self.make_record(title="备忘录", remark="待补签署日期")
        feb = self.make_record(title="补充说明", sign_date=date(2026, 2, 20))

        response = self.client.get(MISC_LIST)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(set(body), {"count", "next", "previous", "results"})
        # sign_date 降序，未填日期的排最后（nulls_last）；id 升序兜底。
        self.assertEqual([r["id"] for r in body["results"]], [mar.pk, feb.pk, jan.pk, nodate.pk])

        # 同一 sign_date 时按 created_at 降序。
        same_a = self.make_record(title="同日A", sign_date=date(2026, 5, 1))
        same_b = self.make_record(title="同日B", sign_date=date(2026, 5, 1))
        MiscRecord.objects.filter(pk=same_a.pk).update(created_at=timezone.now() - timedelta(days=2))
        ids = [r["id"] for r in self.client.get(MISC_LIST).json()["results"]]
        self.assertLess(ids.index(same_b.pk), ids.index(same_a.pk))
        self.assertEqual(ids[0], same_b.pk)

        # 筛选：record_type（传 id，AP-14）。
        response = self.client.get(f"{MISC_LIST}?record_type={self.misc_type_2.pk}")
        self.assertEqual({r["id"] for r in response.json()["results"]}, {jan.pk})

        response = self.client.get(f"{MISC_LIST}?record_type=abc")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"record_type": ["必须传类型 id"]})

        # 搜索：标题、编号、甲乙丙方、备注。
        for keyword, expected in (
            ("框架协议", {mar.pk}),
            ("NO-AAA", {mar.pk}),
            ("甲方公司", {mar.pk}),
            ("乙方公司", {mar.pk}),
            ("丙方公司", {mar.pk}),
            ("待补签署日期", {nodate.pk}),
        ):
            response = self.client.get(f"{MISC_LIST}?search={keyword}")
            self.assertEqual(response.status_code, 200)
            self.assertEqual({r["id"] for r in response.json()["results"]}, expected, keyword)

        # 排序字段只认 sign_date / valid_until / created_at。
        response = self.client.get(f"{MISC_LIST}?ordering=sign_date")
        dates = [r["sign_date"] for r in response.json()["results"]]
        self.assertEqual(dates, sorted(dates, key=lambda v: (v is None, v or "")))

        response = self.client.get(f"{MISC_LIST}?ordering=-valid_until")
        self.assertEqual(response.json()["results"][0]["id"], jan.pk)

        for illegal in ("title", "record_no", "project_id", "record_type_name"):
            response = self.client.get(f"{MISC_LIST}?ordering={illegal}")
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json(), {"ordering": ["非法排序字段"]})

        # 未声明的筛选参数一律 400，不得静默返回全量（AP-18）。
        for param in ("project_id", "is_active", "sign_date_from", "contract_code", "file_name"):
            response = self.client.get(f"{MISC_LIST}?{param}=x")
            self.assertEqual(response.status_code, 400)
            self.assertIn(param, response.json())

        # 分页按 AP-04。
        response = self.client.get(f"{MISC_LIST}?page_size=201")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"page_size": ["必须在 1 到 200 之间"]})
        response = self.client.get(f"{MISC_LIST}?page=0")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"page": ["必须是正整数"]})
        response = self.client.get(f"{MISC_LIST}?page=99")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"page": ["页码超出范围"]})

        response = self.client.get(f"{MISC_LIST}?page_size=2&page=2")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["results"]), 2)

    def test_MS_09(self):
        """结构、附件处理、审计与项目文件同构；PUT/PATCH 语义与错误文案逐条对齐。"""
        # --- 响应结构同构：字段集合只差项目管理与两处字段更名 ---
        project = CarProject.objects.create(project_id="PF-ISO", project_name="对照小区")
        car_file = CarProjectFile.objects.create(
            project=project,
            file_type=self.project_file_type,
            title="产权证",
            file_name="产权证.pdf",
            file_path="project_files/iso.pdf",
            file_size=7,
            file_uploaded_at=timezone.now(),
        )
        car_body = self.client.get(f"{PROJECT_FILE_LIST}{car_file.pk}/").json()

        response = self.create_record()
        self.assertEqual(response.status_code, 201)
        pk = response.json()["id"]
        misc_body = self.client.get(f"{MISC_LIST}{pk}/").json()

        renames = {
            "file_type": "record_type",
            "file_type_name": "record_type_name",
            "file_no": "record_no",
            "file_date": "sign_date",
        }
        car_keys = {renames.get(key, key) for key in car_body} - {"project_id", "project_name"}
        self.assertEqual(car_keys, set(misc_body))
        self.assertEqual(
            set(misc_body),
            {
                "id", "record_type", "record_type_name", "title", "record_no",
                "party_a", "party_b", "party_c", "sign_date", "valid_until",
                "file_name", "file_path", "file_size", "file_uploaded_at", "remark",
                "created_by", "created_by_name", "created_at", "updated_at",
            },
        )

        # --- 写入契约同构：错误形状与文案与项目文件逐条一致 ---
        item = MiscRecord.objects.get(pk=pk)
        payload = self.full_put_payload(item)
        del payload["remark"]
        response = self.client.put(f"{MISC_LIST}{pk}/", payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"remark": ["该字段必填"]})

        payload = self.full_put_payload(item)
        del payload["party_b"]
        response = self.client.put(f"{MISC_LIST}{pk}/", payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"party_b": ["该字段必填"]})

        response = self.client.patch(f"{MISC_LIST}{pk}/", {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"error": "没有需要更新的字段"})

        response = self.client.patch(f"{MISC_LIST}{pk}/", {"nonsense": 1}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"nonsense": ["未知字段"]})

        response = self.client.patch(f"{MISC_LIST}{pk}/", {"file_size": 1}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"file_size": ["只读字段"]})

        response = self.client.put(MISC_LIST, self.full_put_payload(item), format="json")
        self.assertEqual(response.status_code, 405)
        self.assertEqual(self.client.delete(MISC_LIST).status_code, 405)

        # --- 审计同构：业务值、记录描述、无变化不写 ---
        create_log = OperationLog.objects.get(action="create", table_name="misc_records", record_id=pk)
        changes = json.loads(create_log.changes)
        self.assertEqual(create_log.record_desc, "框架协议 - 框架合同")
        self.assertEqual(changes["record_type"], {"old": None, "new": "框架合同"})
        self.assertEqual(changes["title"], {"old": None, "new": "框架协议"})
        # 与项目文件同一口径：快照只含业务值，不含 id/created_by 等系统字段。
        self.assertNotIn("id", changes)
        self.assertNotIn("created_by", changes)
        self.assertEqual(create_log.username, "ms-user")

        update_count = OperationLog.objects.filter(
            action="update", table_name="misc_records", record_id=pk
        ).count()
        payload = self.full_put_payload(MiscRecord.objects.get(pk=pk))
        response = self.client.put(f"{MISC_LIST}{pk}/", payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            OperationLog.objects.filter(
                action="update", table_name="misc_records", record_id=pk
            ).count(),
            update_count,
            "值都没变不得写 update 日志（LG-06a、E-08）",
        )

        response = self.client.patch(
            f"{MISC_LIST}{pk}/", {"title": "新框架协议", "record_type": self.misc_type_2.pk}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        update_log = OperationLog.objects.filter(
            action="update", table_name="misc_records", record_id=pk
        ).latest("id")
        changes = json.loads(update_log.changes)
        self.assertEqual(changes["title"], {"old": "框架协议", "new": "新框架协议"})
        self.assertEqual(changes["record_type"], {"old": "框架合同", "new": "会议纪要"})
        self.assertEqual(update_log.record_desc, "新框架协议 - 会议纪要")

        # --- 附件处理同构：共享路径的删除与替换 ---
        response = self.create_record()
        self.assertEqual(response.status_code, 201)
        first = MiscRecord.objects.get(pk=response.json()["id"])
        disk = Path(settings.MEDIA_ROOT, first.file_path)
        self.assertTrue(disk.is_file())

        shared = self.make_record(
            title="共享件", file_path=first.file_path, file_name=first.file_name
        )
        response = self.client.delete(f"{MISC_LIST}{first.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertTrue(disk.is_file(), "还有别的记录引用同一路径，不得删盘")
        self.assertTrue(MiscRecord.objects.filter(pk=shared.pk).exists())

        response = self.client.delete(f"{MISC_LIST}{shared.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(disk.is_file(), "最后一个引用消失后才删盘")

        # 替换：写新 → 保存 → 删旧；共享时只改本条。
        response = self.create_record(file=self.make_pdf("旧版.pdf", b"old-bytes"))
        self.assertEqual(response.status_code, 201)
        target_pk = response.json()["id"]
        old_path = response.json()["file_path"]
        old_disk = Path(settings.MEDIA_ROOT, old_path)
        self.assertTrue(old_disk.is_file())

        twin = self.make_record(title="同路径副本", file_path=old_path, file_name="旧版.pdf")
        response = self.client.post(
            f"{MISC_LIST}{target_pk}/upload-file/",
            {"file": self.make_pdf("新版.pdf", b"new-bytes")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(old_disk.is_file(), "旧路径仍被同表另一条引用，不得删旧文件")

        upload_log = OperationLog.objects.filter(
            action="upload", table_name="misc_records", record_id=target_pk
        ).latest("id")
        self.assertEqual(
            json.loads(upload_log.changes)["file_name"], {"old": "旧版.pdf", "new": "新版.pdf"}
        )

        response = self.client.delete(f"{MISC_LIST}{twin.pk}/")
        self.assertEqual(response.status_code, 204)
        item = MiscRecord.objects.get(pk=target_pk)
        response = self.client.post(
            f"{MISC_LIST}{target_pk}/upload-file/",
            {"file": self.make_pdf("最终版.pdf", b"final-bytes")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            Path(settings.MEDIA_ROOT, item.file_path).exists(), "最后一个引用消失后替换才删旧盘"
        )

        # --- 下载同构：二进制、附件头、长度取磁盘实际大小 ---
        current = MiscRecord.objects.get(pk=target_pk)
        response = self.client.get(f"{MISC_LIST}{target_pk}/download-file/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"final-bytes")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Content-Length"], str(current.file_size))
        self.assertFalse(
            OperationLog.objects.filter(
                action="download", table_name="misc_records", record_id=target_pk
            ).exists()
        )

        # 磁盘文件丢了 → 404，不返回空文件，也不写 download 日志（FL-05、FL-12）。
        gone = self.make_record(title="丢文件", file_path="misc_records/not-exist.pdf")
        response = self.client.get(f"{MISC_LIST}{gone.pk}/download-file/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"error": "文件不存在"})
        self.assertFalse(
            OperationLog.objects.filter(
                action="download", table_name="misc_records", record_id=gone.pk
            ).exists()
        )

        # 删除时磁盘删除失败不得让请求失败（FL-11c）。
        failed = self.make_record(title="删盘失败")
        self.write_disk(failed.file_path, b"x")
        with patch("pathlib.Path.unlink", side_effect=OSError("disk error")):
            response = self.client.delete(f"{MISC_LIST}{failed.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(MiscRecord.objects.filter(pk=failed.pk).exists())

        # 删除留 delete 日志，旧值用业务值。
        response = self.client.delete(f"{MISC_LIST}{target_pk}/")
        self.assertEqual(response.status_code, 204)
        delete_log = OperationLog.objects.get(
            action="delete", table_name="misc_records", record_id=target_pk
        )
        delete_changes = json.loads(delete_log.changes)
        self.assertEqual(delete_changes["record_type"], {"old": "框架合同", "new": None})
        self.assertEqual(delete_log.record_desc, "框架协议 - 框架合同")
        self.assertEqual(self.client.get(f"{MISC_LIST}{target_pk}/").status_code, 404)

    def test_MS_10(self):
        """不参与项目、合同、结算的任何统计；到期预警与项目列表都不认它。"""
        # 结构层：没有指向项目/合同的外键，任何「按项目汇总」都无从挂靠。
        relation_names = {field.name for field in MiscRecord._meta.get_fields()}
        for forbidden in ("project", "project_ref", "contract", "contract_ref", "settlement"):
            self.assertNotIn(forbidden, relation_names)

        # 建一条「看起来会到期」的杂项，确认它不进任何项目侧统计。
        response = self.create_record(
            title="公司级框架合同",
            sign_date=timezone.localdate().isoformat(),
            valid_until=(timezone.localdate() + timedelta(days=1)).isoformat(),
        )
        self.assertEqual(response.status_code, 201)
        pk = response.json()["id"]

        project_urls = (
            "/api/car-projects/",
            "/api/bike-projects/",
            "/api/car-contracts/",
            "/api/bike-contracts/",
            "/api/car-settlements/",
            "/api/bike-settlements/",
            "/api/car-investments/",
            "/api/bike-investments/",
            "/api/car-project-files/",
            "/api/bike-project-files/",
        )
        for url in project_urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertEqual(response.json()["results"], [], url)
            self.assertEqual(response.json()["count"], 0, url)

        # 到期预警（F-23）：端点已由 M11 注册，接口恒为 200；杂项不是合同，
        # 既不进 total_count，也不出现在 list 里。
        warning = self.client.get("/api/warning/contract-expiry/")
        self.assertEqual(warning.status_code, 200)
        warning_body = warning.json()
        self.assertEqual(warning_body["total_count"], 0)
        self.assertEqual(warning_body["list"], [])
        self.assertNotIn("公司级框架合同", json.dumps(warning_body, ensure_ascii=False))

        # 列表不接受任何项目维度参数，也没有项目派生字段。
        for param in ("project_id", "project_name"):
            response = self.client.get(f"{MISC_LIST}?{param}=PRJ-001")
            self.assertEqual(response.status_code, 400)
            self.assertIn(param, response.json())

        body = self.client.get(f"{MISC_LIST}{pk}/").json()
        for key in ("project_id", "project_name", "province", "city", "district"):
            self.assertNotIn(key, body)

        # 项目侧删除/撤场与统计不受杂项影响：撤场项目仍然可删，杂项记录留在原处。
        project = CarProject.objects.create(project_id="PRJ-10", project_name="无关联小区")
        response = self.client.delete(f"/api/car-projects/{project.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertTrue(MiscRecord.objects.filter(pk=pk).exists())
        self.assertEqual(self.client.get(f"{MISC_LIST}{pk}/").status_code, 200)
