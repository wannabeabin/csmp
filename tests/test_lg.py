"""操作日志验收测试：每个函数对应一条 LG 需求编号（LG-01 ~ LG-13，含 01a 与 06a~06d）。

覆盖口径：
- 日志的**写入**在业务模块里完成（`csmp.audit.write_log`），本文件通过真实接口调用取证；
- 日志的**读取**只走 M14 注册的三个只读端点（`/api/operation-logs/`、`/{id}/` 与 `/api/meta/log-tables/`）；
- F-24（下载不写日志）、F-19（multipart 新增只写 `create`）两处已批准的口径在这里固定。
"""
from __future__ import annotations

import json
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from csmp.api.operation_logs import (
    ACTION_CHOICES,
    LOG_TABLE_CHOICES,
    LOG_TABLES,
    RESOURCE_TABLES,
)
from csmp.audit import RECORD_DESC_MAX, write_log
from csmp.auth import issue_token
from csmp.models import (
    BusinessPartner,
    BusinessType,
    CarContract,
    CarProject,
    MiscRecord,
    OperationLog,
    User,
    UserProfile,
)

LIST_URL = "/api/operation-logs/"


def detail_url(pk: int) -> str:
    return f"{LIST_URL}{pk}/"


class OperationLogTestBase(TransactionTestCase):
    def setUp(self):
        # 每个用例独占一个 MEDIA_ROOT：附件动作会写盘，不能污染仓库 media/。
        self.media_root = Path(tempfile.mkdtemp(prefix="csmp-lg-media-"))
        self.override = override_settings(MEDIA_ROOT=str(self.media_root))
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.addCleanup(shutil.rmtree, self.media_root, True)

        self.client = APIClient()
        self.admin = User.objects.create_superuser("lg-admin", "Pass#2026")
        UserProfile.objects.create(user=self.admin, real_name="审计管理员")
        self.member = User.objects.create_user("lg-member", "Pass#2026")
        UserProfile.objects.create(user=self.member, real_name="普通账号")
        self.login(self.admin)

        # 夹具用 ORM 造，不产生日志：setUp 里的日志会让每个用例的计数失真。
        self.project = CarProject.objects.create(project_id="LG-001", project_name="日志站点")
        self.settlement_type = BusinessType.objects.create(name="电费", scope="settlement")
        self.investment_type = BusinessType.objects.create(name="施工费", scope="investment")
        self.file_type = BusinessType.objects.create(name="产权证", scope="project_file")
        self.misc_type = BusinessType.objects.create(name="框架协议", scope="misc")
        self.contract_type = BusinessType.objects.create(name="项目合同", scope="contract")

    # ---------- 客户端 ----------

    def login(self, user: User) -> None:
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(user)}")

    def logout(self) -> None:
        self.client.credentials()

    # ---------- 造数据（走真实接口，写操作会留痕） ----------

    def create_project(self, project_id: str, name: str, **extra):
        payload = {"project_id": project_id, "project_name": name}
        payload.update(extra)
        response = self.client.post("/api/car-projects/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.content.decode())
        return response.json()

    def create_contract(self, code: str = "LG-HT-01", *, file_name="合同附件.pdf", content=b"contract", **extra):
        payload = {
            "project_id": self.project.project_id,
            "contract_code": code,
            "contract_type": self.contract_type.pk,
            "file": SimpleUploadedFile(file_name, content),
        }
        payload.update(extra)
        response = self.client.post("/api/car-contracts/", payload, format="multipart")
        self.assertEqual(response.status_code, 201, response.content.decode())
        return response.json()

    def create_settlement(self, **extra):
        payload = {
            "project_id": self.project.project_id,
            "period_start": "2026-01-01",
            "period_end": "2026-01-31",
            "fee_type": self.settlement_type.pk,
        }
        payload.update(extra)
        response = self.client.post("/api/car-settlements/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.content.decode())
        return response.json()

    def create_investment(self, **extra):
        payload = {"project_id": self.project.project_id, "investment_type": self.investment_type.pk}
        payload.update(extra)
        response = self.client.post("/api/car-investments/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.content.decode())
        return response.json()

    def create_project_file(self, title: str = "产权证", **extra):
        payload = {
            "project_id": self.project.project_id,
            "file_type": self.file_type.pk,
            "title": title,
            "file": SimpleUploadedFile(f"{title}.pdf", b"file"),
        }
        payload.update(extra)
        response = self.client.post("/api/car-project-files/", payload, format="multipart")
        self.assertEqual(response.status_code, 201, response.content.decode())
        return response.json()

    def create_misc(self, title: str = "公司级框架合同", **extra):
        payload = {
            "record_type": self.misc_type.pk,
            "title": title,
            "file": SimpleUploadedFile("杂项附件.pdf", b"misc"),
        }
        payload.update(extra)
        response = self.client.post("/api/misc-records/", payload, format="multipart")
        self.assertEqual(response.status_code, 201, response.content.decode())
        return response.json()

    def create_partner(self, name: str = "甲供应方", **extra):
        payload = {"name": name}
        payload.update(extra)
        response = self.client.post("/api/business-partners/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.content.decode())
        return response.json()

    def create_type(self, name: str = "临时类型", scope: str = "settlement", **extra):
        payload = {"name": name, "scope": scope}
        payload.update(extra)
        response = self.client.post("/api/business-types/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.content.decode())
        return response.json()

    def create_user(self, username: str = "lg-new-user", password: str = "Pass#2026", **extra):
        payload = {"username": username, "password": password}
        payload.update(extra)
        response = self.client.post("/api/users/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.content.decode())
        return response.json()

    # ---------- 取证 ----------

    def logs(self, **filters):
        return OperationLog.objects.filter(**filters)

    def last_log(self, **filters) -> OperationLog:
        return self.logs(**filters).order_by("-id").first()

    def changes_of(self, log: OperationLog) -> dict:
        return json.loads(log.changes)

    def download(self, url: str):
        """下载并释放句柄：Windows 上未关闭的句柄会让后续删盘失败（F-20）。"""
        response = self.client.get(url)
        body = b"".join(response.streaming_content) if response.streaming else response.content
        response.close()
        return response, body

    # ---------- LG-01 ----------

    def test_LG_01(self):
        """九类业务对象的增删改都写一条日志；日志表名清单固定为 15 张；
        密码重置申请的「提交」属部署/申请动作，不写日志。"""
        project = self.create_project("LG-101", "日志站点二")
        contract = self.create_contract("LG-HT-101")
        settlement = self.create_settlement()
        investment = self.create_investment()
        project_file = self.create_project_file()
        misc = self.create_misc()
        partner = self.create_partner()
        business_type = self.create_type()
        user = self.create_user("lg-target-01")

        response = self.client.patch(
            f"/api/car-projects/{project['id']}/", {"remark": "改备注"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content.decode())
        response = self.client.delete(f"/api/misc-records/{misc['id']}/")
        self.assertEqual(response.status_code, 204, response.content.decode())

        expected = {
            ("create", "car_projects", project["id"]),
            ("update", "car_projects", project["id"]),
            ("create", "car_contracts", contract["id"]),
            ("create", "car_settlements", settlement["id"]),
            ("create", "car_project_investments", investment["id"]),
            ("create", "car_project_files", project_file["id"]),
            ("create", "misc_records", misc["id"]),
            ("delete", "misc_records", misc["id"]),
            ("create", "business_partners", partner["id"]),
            ("create", "business_types", business_type["id"]),
            ("create", "auth_user", user["id"]),
        }
        actual = {(log.action, log.table_name, log.record_id) for log in OperationLog.objects.all()}
        self.assertTrue(expected <= actual, expected - actual)

        # LG-01：日志表名共 15 张，多一张少一张都是缺陷。
        self.assertEqual(len(LOG_TABLE_CHOICES), 15)
        self.assertEqual({value for value, _label in LOG_TABLE_CHOICES}, set(LOG_TABLES))
        self.assertEqual({log.table_name for log in OperationLog.objects.all()} - LOG_TABLES, set())

        # 清单里的每张表都必须真实存在，登记与建表不能各走各的（LG-13）。
        with connection.cursor() as cursor:
            tables = set(connection.introspection.table_names(cursor))
        self.assertEqual(set(LOG_TABLES) - tables, set())

        # 资源类型固定：站点 / 合同 / 结算 / 投入 / 项目文件 / 杂项 / 用户（另有往来单位、类型字典）。
        for label in ("站点", "合同", "结算", "投入", "项目文件", "杂项", "用户"):
            self.assertIn(label, RESOURCE_TABLES)
        for tables_of in RESOURCE_TABLES.values():
            self.assertEqual(set(tables_of) - LOG_TABLES, set())

        # 密码重置申请的提交本身不写日志（LG-01 例外②）。
        before = OperationLog.objects.count()
        self.logout()
        response = self.client.post(
            "/api/password-reset/request/", {"username": "lg-member"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertEqual(OperationLog.objects.count(), before)

    # ---------- LG-01a ----------

    def test_LG_01a(self):
        """用户账号的日志一律落在 auth_user、record_id 取用户 id；
        建用户、改档案、改密码、停用是同一条时间线，不记 user_profiles。"""
        created = self.create_user("lg-target-01a")
        user_id = created["id"]
        log = self.last_log(table_name="auth_user", record_id=user_id, action="create")
        self.assertIsNotNone(log)
        self.assertEqual(log.record_desc, "lg-target-01a")

        base = {"email": "1a@example.com", "phone": None, "department": None, "is_active": True}
        response = self.client.put(
            f"/api/users/{user_id}/", {**base, "real_name": "改名后"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content.decode())

        response = self.client.put(
            f"/api/users/{user_id}/",
            {**base, "real_name": "改名后", "password": "Another#2026"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content.decode())

        response = self.client.put(
            f"/api/users/{user_id}/",
            {"email": "1a@example.com", "phone": None, "department": None, "is_active": False, "real_name": "改名后"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content.decode())

        actions = set(
            self.logs(table_name="auth_user", record_id=user_id).values_list("action", flat=True)
        )
        self.assertEqual(actions, {"create", "update"})
        self.assertEqual(self.logs(table_name="user_profiles").count(), 0)
        # 同一条时间线的三次 update 都挂在同一个 record_id 上（LG-01a）。
        self.assertGreaterEqual(self.logs(table_name="auth_user", record_id=user_id, action="update").count(), 3)

    # ---------- LG-02 ----------

    def test_LG_02(self):
        """附件动作：一次上传只记一条 upload；新增随单上传不额外记 upload（F-19）；
        下载不写日志（F-24）；动作词表里没有 remove_file。"""
        contract = self.create_contract("LG-HT-02")
        contract_logs = self.logs(table_name="car_contracts", record_id=contract["id"])
        self.assertEqual([log.action for log in contract_logs], ["create"])

        response = self.client.post(
            f"/api/car-contracts/{contract['id']}/upload-file/",
            {"file": SimpleUploadedFile("替换附件.pdf", b"two")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertEqual(
            self.logs(action="upload", table_name="car_contracts", record_id=contract["id"]).count(), 1
        )

        # 下载是只读动作，不写 download 日志（F-24，原文 E-14）。
        OperationLog.objects.all().delete()
        response, body = self.download(f"/api/car-contracts/{contract['id']}/download-file/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body, b"two")
        self.assertEqual(OperationLog.objects.count(), 0)
        self.assertFalse(self.logs(action="download").exists())

        # 动作词表固定：没有 remove_file，也没有永远不会被写入的取值。
        self.assertEqual(set(ACTION_CHOICES), {"create", "update", "delete", "upload", "download"})
        self.assertNotIn("remove_file", ACTION_CHOICES)
        # 移除附件的端点不注册（FL-10、E-17）。
        response = self.client.post(
            f"/api/car-contracts/{contract['id']}/remove-file/",
            {"file": SimpleUploadedFile("x.pdf", b"x")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 404)

    # ---------- LG-03 ----------

    def test_LG_03(self):
        """record_desc 按对象业务标识拼接，跳过空值；超长按模型上限截断（5.9 Char(200)）。"""
        project = self.create_project("LG-103", "描述站点")
        contract = self.create_contract("LG-HT-103")
        settlement = self.create_settlement()
        investment = self.create_investment()
        project_file = self.create_project_file("产权证")
        misc = self.create_misc("公司级框架合同")
        partner = self.create_partner("甲供应方")
        business_type = self.create_type("描述类型")
        user = self.create_user("lg-desc-user")

        def desc(table: str, record_id: int) -> str:
            return self.logs(action="create", table_name=table, record_id=record_id).get().record_desc

        self.assertEqual(desc("car_projects", project["id"]), "LG-103 - 描述站点")
        self.assertEqual(desc("car_contracts", contract["id"]), "LG-HT-103 - 日志站点")
        self.assertEqual(desc("car_settlements", settlement["id"]), "日志站点 - 电费")
        self.assertEqual(desc("car_project_investments", investment["id"]), "日志站点 - 施工费")
        self.assertEqual(desc("car_project_files", project_file["id"]), "日志站点 - 产权证")
        self.assertEqual(desc("misc_records", misc["id"]), "公司级框架合同 - 框架协议")
        self.assertEqual(desc("business_partners", partner["id"]), "甲供应方")
        self.assertEqual(desc("business_types", business_type["id"]), "描述类型")
        self.assertEqual(desc("auth_user", user["id"]), "lg-desc-user")

        # 描述超长时按 5.9 的 Char(200) 截断，不因超长把整条日志丢掉。
        long_title = "长" * 200
        truncated = self.create_misc(long_title)
        log = self.logs(action="create", table_name="misc_records", record_id=truncated["id"]).get()
        self.assertEqual(RECORD_DESC_MAX, 200)
        self.assertEqual(len(log.record_desc), RECORD_DESC_MAX)
        self.assertEqual(log.record_desc, f"{long_title} - 框架协议"[:RECORD_DESC_MAX])

    # ---------- LG-04 ----------

    def test_LG_04(self):
        """create 记全部可写字段（old 为 null）、update 只含变化项、删除记快照；
        排除 auto_now 字段；password 以 *** 代值；last_active_at 不参与快照。"""
        partner = self.create_partner("快照供应方")
        log = self.logs(action="create", table_name="business_partners", record_id=partner["id"]).get()
        changes = self.changes_of(log)
        self.assertEqual(
            set(changes),
            {
                "name",
                "credit_code",
                "bank_name",
                "bank_account",
                "address",
                "phone",
                "contact_person",
                "remark",
                "is_active",
            },
        )
        for key, entry in changes.items():
            self.assertIsNone(entry["old"], key)
        self.assertEqual(changes["name"]["new"], "快照供应方")

        # auto_now / auto_now_add 字段一律不进快照。
        for forbidden in ("created_at", "updated_at"):
            self.assertNotIn(forbidden, changes)

        response = self.client.patch(
            f"/api/business-partners/{partner['id']}/", {"remark": "改一次"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content.decode())
        update_changes = self.changes_of(
            self.logs(action="update", table_name="business_partners", record_id=partner["id"]).get()
        )
        self.assertEqual(update_changes, {"remark": {"old": None, "new": "改一次"}})

        # 删除记被删对象的快照（old 为删除前值，new 为 null）。
        response = self.client.delete(f"/api/misc-records/{self.create_misc('删除快照')['id']}/")
        self.assertEqual(response.status_code, 204)
        delete_log = self.logs(action="delete", table_name="misc_records").get()
        delete_changes = self.changes_of(delete_log)
        self.assertEqual(delete_changes["title"], {"old": "删除快照", "new": None})
        self.assertEqual(delete_changes["record_type"], {"old": "框架协议", "new": None})

        # 密码：old / new 都是 ***，既不写哈希也不写明文。
        target = self.create_user("lg-pwd-user")
        response = self.client.put(
            f"/api/users/{target['id']}/",
            {
                "real_name": None,
                "email": "",
                "phone": None,
                "department": None,
                "is_active": True,
                "password": "Changed#2026",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content.decode())
        password_log = self.logs(action="update", table_name="auth_user", record_id=target["id"]).get()
        self.assertEqual(self.changes_of(password_log), {"password": {"old": "***", "new": "***"}})
        stored_user = User.objects.get(pk=target["id"])
        self.assertNotIn(stored_user.password, password_log.changes)

        # last_active_at 是系统心跳，不参与快照比对（AC-17）。
        # 仅改 real_name 时也必须写日志（F-33：views.py 的 profile 与
        # select_related 缓存不同步）。
        self.admin.last_active_at = timezone.now()
        self.admin.save(update_fields=["last_active_at"])
        response = self.client.put(
            f"/api/users/{self.member.pk}/",
            {
                "real_name": "普通账号",
                "email": "member@example.com",
                "phone": None,
                "department": None,
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content.decode())
        member_changes = self.changes_of(
            self.logs(action="update", table_name="auth_user", record_id=self.member.pk).get()
        )
        self.assertEqual(member_changes, {"email": {"old": "", "new": "member@example.com"}})

        response = self.client.put(
            f"/api/users/{self.member.pk}/",
            {
                "real_name": "改名后",
                "email": "member@example.com",
                "phone": None,
                "department": None,
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content.decode())
        rename_log = self.logs(
            action="update", table_name="auth_user", record_id=self.member.pk
        ).latest("id")
        self.assertEqual(
            self.changes_of(rename_log),
            {"real_name": {"old": "普通账号", "new": "改名后"}},
        )
        self.assertNotIn("last_active_at", member_changes)

        # changes 永远是 JSON 对象（LG-17）。
        for item in OperationLog.objects.all():
            self.assertIsInstance(json.loads(item.changes), dict)

    # ---------- LG-05 ----------

    def test_LG_05(self):
        """changes 记业务值：项目记站点ID、类型记名称；record_id 记主键 id 而不是业务编号。"""
        settlement = self.create_settlement()
        log = self.logs(action="create", table_name="car_settlements", record_id=settlement["id"]).get()
        changes = self.changes_of(log)
        self.assertEqual(changes["project_id"]["new"], "LG-001")
        self.assertEqual(changes["fee_type"]["new"], "电费")
        self.assertNotIn("fee_type_id", changes)
        self.assertNotIn("project_ref", changes)
        # record_id 是被操作记录主键（5.9），不是站点ID、也不是类型 id。
        self.assertEqual(log.record_id, settlement["id"])
        self.assertNotIn("id", changes)
        self.assertIn("fee_type", changes)

        project = self.create_project("LG-105", "业务值站点")
        project_log = self.logs(action="create", table_name="car_projects", record_id=project["id"]).get()
        self.assertEqual(self.changes_of(project_log)["project_id"]["new"], "LG-105")

    # ---------- LG-06 ----------

    def test_LG_06(self):
        """update 的 changes 只含发生变化的字段。"""
        misc = self.create_misc("只改一项")
        response = self.client.patch(
            f"/api/misc-records/{misc['id']}/", {"remark": "只改备注"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content.decode())

        changes = self.changes_of(
            self.logs(action="update", table_name="misc_records", record_id=misc["id"]).get()
        )
        self.assertEqual(changes, {"remark": {"old": None, "new": "只改备注"}})
        for untouched in ("title", "record_type", "file_name", "party_a"):
            self.assertNotIn(untouched, changes)

        response = self.client.patch(
            f"/api/misc-records/{misc['id']}/", {"remark": "再改", "party_a": "甲方"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content.decode())
        second = self.last_log(action="update", table_name="misc_records", record_id=misc["id"])
        self.assertEqual(set(self.changes_of(second)), {"remark", "party_a"})

    # ---------- LG-06a ----------

    def test_LG_06a(self):
        """全量提交但值都没变（D-07）：合法 200，不写 update 日志。"""
        misc = self.create_misc("无变化")
        body = self.client.get(f"/api/misc-records/{misc['id']}/").json()
        payload = {
            key: body[key]
            for key in (
                "record_type",
                "title",
                "record_no",
                "party_a",
                "party_b",
                "party_c",
                "sign_date",
                "valid_until",
                "remark",
            )
        }
        before = self.logs(action="update").count()
        response = self.client.put(f"/api/misc-records/{misc['id']}/", payload, format="json")
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertEqual(self.logs(action="update").count(), before)

        # PATCH 提交同值也是 200（AP-07c），同样不写日志。
        response = self.client.patch(
            f"/api/misc-records/{misc['id']}/", {"title": "无变化"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertEqual(self.logs(action="update").count(), before)

    # ---------- LG-06b ----------

    def test_LG_06b(self):
        """null 与空串归一后相同、只改 updated_at，都不算「有变化」。"""
        misc = self.create_misc("空值归一")
        self.assertIsNone(MiscRecord.objects.get(pk=misc["id"]).remark)

        before = self.logs(action="update").count()
        response = self.client.patch(
            f"/api/misc-records/{misc['id']}/", {"remark": ""}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertIsNone(MiscRecord.objects.get(pk=misc["id"]).remark)
        self.assertEqual(self.logs(action="update").count(), before)

        # 反向：已清空再提交 null，同样不写日志。
        response = self.client.patch(
            f"/api/misc-records/{misc['id']}/", {"remark": None}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertEqual(self.logs(action="update").count(), before)

        # 只改 updated_at（绕过 save 的心跳式写入）不产生 update 日志。
        item = MiscRecord.objects.get(pk=misc["id"])
        item.save(update_fields=["updated_at"])
        self.assertEqual(self.logs(action="update").count(), before)

    # ---------- LG-06c ----------

    def test_LG_06c(self):
        """批量更新逐条判定：改了 5 条、3 条本来就等于新值，只写 2 条日志。"""
        for index in range(5):
            project = CarProject.objects.create(
                project_id=f"LG-B{index}", project_name=f"批量站点{index}"
            )
            CarContract.objects.create(
                project=project,
                contract_code="LG-BATCH",
                contract_type=self.contract_type,
                remark="批量备注" if index < 3 else None,
                file_name="批量附件.pdf",
                file_path=f"contracts/batch-{index}.pdf",
                file_size=1,
                file_uploaded_at=timezone.now(),
            )

        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "LG-BATCH", "update_all": True, "data": {"remark": "批量备注"}},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertEqual(len(response.json()), 5)
        self.assertEqual(self.logs(action="update", table_name="car_contracts").count(), 2)
        for log in self.logs(action="update", table_name="car_contracts"):
            self.assertEqual(self.changes_of(log), {"remark": {"old": None, "new": "批量备注"}})

    # ---------- LG-06d ----------

    def test_LG_06d(self):
        """附件动作日志不依赖字段差异：替换成同名文件仍记一条 upload。"""
        contract = self.create_contract("LG-HT-06D", file_name="同名.pdf", content=b"one")
        before = self.logs(action="upload", record_id=contract["id"]).count()
        self.assertEqual(before, 0)

        response = self.client.post(
            f"/api/car-contracts/{contract['id']}/upload-file/",
            {"file": SimpleUploadedFile("同名.pdf", b"two")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200, response.content.decode())
        logs = self.logs(action="upload", table_name="car_contracts", record_id=contract["id"])
        self.assertEqual(logs.count(), 1)
        changes = self.changes_of(logs.get())
        self.assertEqual(changes["file_name"], {"old": "同名.pdf", "new": "同名.pdf"})
        self.assertEqual(changes["file_size"], {"old": 3, "new": 3})

    # ---------- LG-07 ----------

    def test_LG_07(self):
        """先删数据再写日志：删除成功才有 delete 日志，快照取删除前值；
        被引用拦下的删除不得留下「已删除」的假日志。"""
        misc = self.create_misc("待删除杂项")
        response = self.client.delete(f"/api/misc-records/{misc['id']}/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(MiscRecord.objects.filter(pk=misc["id"]).exists())
        log = self.logs(action="delete", table_name="misc_records", record_id=misc["id"]).get()
        self.assertEqual(log.record_desc, "待删除杂项 - 框架协议")
        self.assertEqual(self.changes_of(log)["title"], {"old": "待删除杂项", "new": None})

        # 项目名下有合同：删除被引用保护拦下（400），不得留 delete 日志。
        self.create_contract("LG-HT-07")
        before = self.logs(action="delete", table_name="car_projects").count()
        response = self.client.delete(f"/api/car-projects/{self.project.pk}/")
        self.assertEqual(response.status_code, 400, response.content.decode())
        self.assertTrue(CarProject.objects.filter(pk=self.project.pk).exists())
        self.assertEqual(self.logs(action="delete", table_name="car_projects").count(), before)

    # ---------- LG-08 ----------

    def test_LG_08(self):
        """日志写入失败被吞掉并记 warning，业务接口照常返回成功（E-04）。"""
        with self.assertLogs("csmp.audit", level="WARNING") as captured:
            with mock.patch.object(
                OperationLog.objects, "create", side_effect=RuntimeError("日志表坏了")
            ):
                response = self.client.post(
                    "/api/misc-records/",
                    {
                        "record_type": self.misc_type.pk,
                        "title": "日志故障",
                        "file": SimpleUploadedFile("故障.pdf", b"fault"),
                    },
                    format="multipart",
                )
        self.assertEqual(response.status_code, 201, response.content.decode())
        self.assertTrue(MiscRecord.objects.filter(title="日志故障").exists())
        self.assertFalse(OperationLog.objects.exists())
        self.assertTrue(any("审计" in message for message in captured.output))

    # ---------- LG-09 ----------

    def test_LG_09(self):
        """操作人取当前请求用户，IP 取 REMOTE_ADDR（未配置可信代理时不认 XFF）；
        不经 HTTP 的写入 username 记「匿名」、ip 记 NULL。"""
        project = self.create_project("LG-109", "操作人站点")
        log = self.logs(action="create", table_name="car_projects", record_id=project["id"]).get()
        self.assertEqual(log.user_id, self.admin.pk)
        self.assertEqual(log.username, "lg-admin")
        self.assertEqual(log.ip_address, "127.0.0.1")

        # 客户端伪造 XFF 不起作用：默认 TRUSTED_PROXY_COUNT=0，只信 REMOTE_ADDR。
        self.client.post(
            "/api/car-projects/",
            {"project_id": "LG-109B", "project_name": "伪造IP站点"},
            format="json",
            HTTP_X_FORWARDED_FOR="1.2.3.4, 5.6.7.8",
        )
        forged = self.logs(action="create", table_name="car_projects").order_by("-id").first()
        self.assertEqual(forged.ip_address, "127.0.0.1")

        # 本地命令/无请求上下文：user 为空、username「匿名」、ip NULL（5.9、LG-09）。
        write_log(action="update", table_name="auth_user", record_id=self.admin.pk, changes={"password": {}})
        anonymous = OperationLog.objects.order_by("-id").first()
        self.assertIsNone(anonymous.user_id)
        self.assertEqual(anonymous.username, "匿名")
        self.assertIsNone(anonymous.ip_address)

    # ---------- LG-10 ----------

    def test_LG_10(self):
        """日志接口只读、仅超管：普通账号 403、匿名 401；写方法一律 405；
        未提供 by-table / export-excel / 元数据日志表名下端点。"""
        self.create_project("LG-110", "只读站点")

        self.login(self.member)
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, 403)
        self.assertIn("error", response.json())

        self.logout()
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, 401)

        self.login(self.admin)
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, 200)
        log_id = response.json()["results"][0]["id"]
        response = self.client.get(detail_url(log_id))
        self.assertEqual(response.status_code, 200)

        # 只读：任何写方法与清理入口都是 405，且错误体是 AP-06 的第二种形状。
        for method in ("post", "put", "patch", "delete"):
            response = getattr(self.client, method)(LIST_URL, {}, format="json")
            self.assertEqual(response.status_code, 405, method)
            self.assertIn("error", response.json())
            response = getattr(self.client, method)(detail_url(log_id), {}, format="json")
            self.assertEqual(response.status_code, 405, method)
            self.assertIn("error", response.json())

        # 8.5 / LG-12：by-table 与列表同构、只读，缺参数 400；导出由 M10 提供（EX-14）。
        self.assertEqual(self.client.get(f"{LIST_URL}by-table/").status_code, 400)
        for method in ("post", "put", "patch", "delete"):
            response = getattr(self.client, method)(f"{LIST_URL}by-table/", {}, format="json")
            self.assertEqual(response.status_code, 405, method)
            self.assertIn("error", response.json())
        self.assertEqual(self.client.get(f"{LIST_URL}export-excel/").status_code, 200)

        # 8.5 / LG-13：日志表名下拉仅超管、只读，只认 search（AP-18）。
        meta_url = "/api/meta/log-tables/"
        response = self.client.get(meta_url)
        self.assertEqual(response.status_code, 200, response.content.decode())
        body = response.json()
        self.assertEqual(
            [item["value"] for item in body["items"]], [value for value, _label in LOG_TABLE_CHOICES]
        )
        self.assertFalse(body["truncated"])
        self.assertEqual(self.client.get(f"{meta_url}?foo=1").status_code, 400)
        for method in ("post", "put", "patch", "delete"):
            response = getattr(self.client, method)(meta_url, {}, format="json")
            self.assertEqual(response.status_code, 405, method)
            self.assertIn("error", response.json())

        # 详情不存在返回 404，不是 500。
        response = self.client.get(detail_url(999999))
        self.assertEqual(response.status_code, 404)

        self.login(self.member)
        self.assertEqual(self.client.get(meta_url).status_code, 403)
        self.assertEqual(self.client.get(f"{LIST_URL}by-table/").status_code, 403)
        self.logout()
        self.assertEqual(self.client.get(meta_url).status_code, 401)
        self.assertEqual(self.client.get(f"{LIST_URL}by-table/").status_code, 401)

    # ---------- LG-11 ----------

    def test_LG_11(self):
        """列表筛选、搜索、默认排序与分页；未声明的参数一律 400。"""
        project = self.create_project("LG-111", "筛选站点")
        misc = self.create_misc("筛选杂项")
        self.client.patch(f"/api/misc-records/{misc['id']}/", {"remark": "改一次"}, format="json")
        self.client.delete(f"/api/misc-records/{misc['id']}/")

        def ids(params: str) -> list[int]:
            response = self.client.get(f"{LIST_URL}?{params}")
            self.assertEqual(response.status_code, 200, response.content.decode())
            return [item["id"] for item in response.json()["results"]]

        # 多值 action、table_name、resource_type、user、operator、target_desc
        both = ids("action=create,delete")
        self.assertEqual(
            set(both),
            set(ids("action=create")) | set(ids("action=delete")),
        )
        self.assertEqual(set(ids("table_name=misc_records")), set(ids("resource_type=杂项")))
        self.assertEqual(
            set(ids(f"user={self.admin.pk}")), set(ids("table_name=car_projects")) | set(ids("table_name=misc_records"))
        )
        self.assertEqual(len(ids("operator=lg-ad")), OperationLog.objects.count())
        self.assertEqual(ids("operator=nobody"), [])
        self.assertEqual(len(ids("target_desc=筛选站点")), 1)
        self.assertEqual(ids("target_desc=不存在的描述"), [])

        # created_at 区间：今天含全部；明天起为空。
        today = timezone.localdate().isoformat()
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        self.assertEqual(len(ids(f"created_at_from={today}&created_at_to={today}")), OperationLog.objects.count())
        self.assertEqual(ids(f"created_at_from={tomorrow}"), [])

        # 搜索覆盖用户名、描述、IP。
        self.assertEqual(len(ids("search=127.0.0.1")), OperationLog.objects.count())

        # 非法取值与未知参数都是 400，且指出参数名。
        for params, field in (
            ("action=remove_file", "action"),
            ("action=create,,delete", "action"),
            ("resource_type=不存在", "resource_type"),
            ("table_name=not_a_table", "table_name"),
            ("user=abc", "user"),
            ("created_at_from=not-a-date", "created_at_from"),
            ("created_at_to=2026-13-40", "created_at_to"),
            ("ordering=username", "ordering"),
            ("unknown_param=1", "unknown_param"),
        ):
            response = self.client.get(f"{LIST_URL}?{params}")
            self.assertEqual(response.status_code, 400, params)
            self.assertIn(field, response.json(), params)

        # 默认排序：created_at 降序、id 降序（LG-09 / 8.4）。
        payload = self.client.get(LIST_URL).json()
        all_ids = [item["id"] for item in payload["results"]]
        self.assertEqual(all_ids, sorted(all_ids, reverse=True))
        self.assertEqual(payload["count"], OperationLog.objects.count())
        # 时间按北京时间输出，带偏移（AP-09、LG-08）。
        self.assertTrue(payload["results"][0]["created_at"].endswith("+08:00"))

        # 分页默认 1 / 20，上限 200；越界与非法值都 400。
        self.assertEqual(self.client.get(f"{LIST_URL}?page_size=201").status_code, 400)
        self.assertEqual(self.client.get(f"{LIST_URL}?page_size=0").status_code, 400)
        self.assertEqual(self.client.get(f"{LIST_URL}?page=0").status_code, 400)
        self.assertEqual(self.client.get(f"{LIST_URL}?page=99").status_code, 400)

    # ---------- LG-12 ----------

    def test_LG_12(self):
        """按表 + 记录查历史必须同时给 table_name 与 record_id（列表参数与 by-table 两条路径）；
        record_id 必须是 64 位有符号正整数，非法值 400 而不是 500；结果分页。"""
        misc = self.create_misc("按记录查")
        self.client.patch(f"/api/misc-records/{misc['id']}/", {"remark": "第一次"}, format="json")
        self.client.patch(f"/api/misc-records/{misc['id']}/", {"remark": "第二次"}, format="json")

        response = self.client.get(f"{LIST_URL}?table_name=misc_records&record_id={misc['id']}")
        self.assertEqual(response.status_code, 200, response.content.decode())
        body = response.json()
        self.assertEqual(body["count"], 3)
        self.assertTrue(all(item["record_id"] == misc["id"] for item in body["results"]))
        self.assertTrue(all(item["table_name"] == "misc_records" for item in body["results"]))
        self.assertIsNone(body["next"])

        # 分页：3 条、每页 2 条 → 第一页 2 条、next 不为空。
        response = self.client.get(
            f"{LIST_URL}?table_name=misc_records&record_id={misc['id']}&page_size=2"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["results"]), 2)
        self.assertIsNotNone(response.json()["next"])

        # 只给 record_id 不给 table_name：400。
        response = self.client.get(f"{LIST_URL}?record_id={misc['id']}")
        self.assertEqual(response.status_code, 400)
        self.assertIn("record_id", response.json())

        # 非数字、零、负数、小数、超出 64 位有符号范围：一律 400，不得让数据库抛 500。
        for bad in ("abc", "0", "-1", "1.5", "9223372036854775808", "９"):
            response = self.client.get(f"{LIST_URL}?table_name=misc_records&record_id={bad}")
            self.assertEqual(response.status_code, 400, bad)
            self.assertIn("record_id", response.json(), bad)

        # 表名同样不许乱传（LG-01 的 15 张清单是唯一口径）。
        response = self.client.get(f"{LIST_URL}?table_name=not_a_table&record_id=1")
        self.assertEqual(response.status_code, 400)
        self.assertIn("table_name", response.json())

        # 8.5：by-table 与列表同一结构，只认 table_name / record_id / 分页。
        response = self.client.get(f"{LIST_URL}by-table/?table_name=misc_records&record_id={misc['id']}")
        self.assertEqual(response.status_code, 200, response.content.decode())
        by_table = response.json()
        self.assertEqual(by_table["count"], 3)
        listed = self.client.get(f"{LIST_URL}?table_name=misc_records&record_id={misc['id']}").json()
        self.assertEqual(
            [item["id"] for item in by_table["results"]],
            [item["id"] for item in listed["results"]],
        )
        response = self.client.get(
            f"{LIST_URL}by-table/?table_name=misc_records&record_id={misc['id']}&page_size=2"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["results"]), 2)
        self.assertIsNotNone(response.json()["next"])

        # 必填、非法表名、非法记录 id、未声明的额外参数：一律 400 并指出参数名。
        for query, field in (
            ("", "table_name"),
            ("?table_name=misc_records", "record_id"),
            (f"?record_id={misc['id']}", "table_name"),
            (f"?table_name=not_a_table&record_id={misc['id']}", "table_name"),
            (f"?table_name=misc_records&record_id=abc", "record_id"),
            (f"?table_name=misc_records&record_id={misc['id']}&action=create", "action"),
            (f"?table_name=misc_records&record_id={misc['id']}&ordering=-created_at", "ordering"),
        ):
            response = self.client.get(f"{LIST_URL}by-table/{query}")
            self.assertEqual(response.status_code, 400, query)
            self.assertIn(field, response.json(), query)

    # ---------- LG-13 ----------

    def test_LG_13(self):
        """日志表名清单是唯一登记处：15 张、顺序固定、全部真实存在；
        每一类业务的写入都落在清单内的表上。"""
        self.assertEqual(len(LOG_TABLE_CHOICES), 15)
        values = [value for value, _label in LOG_TABLE_CHOICES]
        self.assertEqual(values[0], "car_projects")
        self.assertEqual(values[-1], "password_reset_requests")
        # 顺序固定，不按名称重排（LG-13、8.5）。
        self.assertNotEqual(values, sorted(values))
        self.assertEqual(len(set(values)), len(values))
        self.assertEqual(set(values), set(LOG_TABLES))

        with connection.cursor() as cursor:
            tables = set(connection.introspection.table_names(cursor))
        self.assertEqual(set(values) - tables, set())

        # 每一类资源的写入都落在登记过的表名上，日志里不会出现野表名。
        self.create_project("LG-113", "登记站点")
        self.create_contract("LG-HT-113")
        self.create_settlement()
        self.create_investment()
        self.create_project_file()
        self.create_misc()
        self.create_partner()
        self.create_type("登记类型")
        self.create_user("lg-target-13")
        written = {log.table_name for log in OperationLog.objects.all()}
        self.assertTrue(written)
        self.assertEqual(written - LOG_TABLES, set())

        # 资源类型映射与表名清单一致，新增业务表必须同时登记到两处。
        for label, tables_of in RESOURCE_TABLES.items():
            self.assertEqual(set(tables_of) - LOG_TABLES, set(), label)
        self.assertEqual(
            set().union(*[set(tables) for tables in RESOURCE_TABLES.values()]), set(LOG_TABLES)
        )

        # 8.5 / LG-13：元数据接口按登记顺序下发，search 同时匹配物理表名与中文标签。
        body = self.client.get("/api/meta/log-tables/").json()
        self.assertEqual(
            [(item["value"], item["label"]) for item in body["items"]], list(LOG_TABLE_CHOICES)
        )
        self.assertFalse(body["truncated"])
        by_table = self.client.get("/api/meta/log-tables/?search=misc_records").json()["items"]
        self.assertEqual([item["value"] for item in by_table], ["misc_records"])
        by_label = self.client.get("/api/meta/log-tables/?search=杂项备查").json()["items"]
        self.assertEqual([item["value"] for item in by_label], ["misc_records"])
