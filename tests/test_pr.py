"""项目管理验收测试：每个函数对应一条 PR 需求编号。"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone as dt_timezone
from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from csmp.audit import write_log as original_write_log
from csmp.auth import issue_token
from csmp.models import (
    BikeProject,
    BusinessType,
    CarContract,
    CarProject,
    CarProjectFile,
    CarProjectInvestment,
    CarSettlement,
    OperationLog,
    User,
    UserProfile,
)


class ProjectTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user("pr-user", "Pass#2026")
        UserProfile.objects.create(user=self.user, real_name="真实负责人")
        self.other_user = User.objects.create_user("other-owner", "Pass#2026")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")
        self.seq = 0
        self.contract_type = BusinessType.objects.create(
            name="项目合同", scope="contract", sort_order=1, is_active=True
        )
        self.fee_type = BusinessType.objects.create(
            name="电费", scope="settlement", sort_order=1, is_active=True
        )
        self.investment_type = BusinessType.objects.create(
            name="施工费", scope="investment", sort_order=1, is_active=True
        )
        self.file_type = BusinessType.objects.create(
            name="结算表单", scope="project_file", sort_order=1, is_active=True
        )

    def make_project(self, model=CarProject, **overrides):
        self.seq += 1
        values = {
            "project_id": f"PR-{self.seq:03d}",
            "project_name": f"项目{self.seq}",
            "owner": self.user,
        }
        values.update(overrides)
        return model.objects.create(**values)

    def full_payload(self, item, **overrides):
        data = {
            "project_id": item.project_id,
            "project_name": item.project_name,
            "platform_tag": item.platform_tag,
            "cooperation_mode": item.cooperation_mode,
            "wechat_public": item.wechat_public,
            "operating_company": item.operating_company,
            "province": item.province,
            "city": item.city,
            "district": item.district,
            "address": item.address,
            "status": item.status,
            "built_at": item.built_at.isoformat() if item.built_at else None,
            "end_at": item.end_at.isoformat() if item.end_at else None,
            "owner": item.owner_id,
            "remark": item.remark,
        }
        data.update(overrides)
        return data

    def attachments(self):
        return {
            "file_name": "pr.txt",
            "file_path": "pr/pr.txt",
            "file_size": 8,
            "file_uploaded_at": datetime(2026, 1, 1, tzinfo=dt_timezone.utc),
        }

    def make_contract(self, project, code="HT-001", status="进行中"):
        return CarContract.objects.create(
            project=project,
            contract_code=code,
            contract_type=self.contract_type,
            status=status,
            **self.attachments(),
        )

    def make_settlement(self, project, contract=None):
        return CarSettlement.objects.create(
            project=project,
            contract=contract,
            fee_type=self.fee_type,
            period_start=date(2026, 1, 1),
            period_end=date(2026, 12, 31),
        )

    def make_investment(self, project):
        return CarProjectInvestment.objects.create(
            project=project,
            investment_type=self.investment_type,
            paid_date=date(2026, 2, 1),
        )

    def make_file(self, project):
        return CarProjectFile.objects.create(
            project=project,
            file_type=self.file_type,
            title="项目文件",
            **self.attachments(),
        )

    def withdraw_payload(self, item, end_at, **overrides):
        data = {"status": "已撤场", "end_at": end_at}
        data.update(overrides)
        return data

    def test_PR_01(self):
        response = self.client.post(
            "/api/car-projects/",
            {"project_id": "  CAR-001  ", "project_name": "一号小区"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["project_id"], "CAR-001")

        for value in (None, "", "   ", 123, "x" * 51):
            response = self.client.post(
                "/api/car-projects/", {"project_id": value, "project_name": "校验"}, format="json"
            )
            self.assertEqual(response.status_code, 400)
            self.assertIn("project_id", response.json())
        response = self.client.post("/api/car-projects/", {"project_name": "缺编号"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("project_id", response.json())
        self.assertEqual(CarProject.objects.count(), 1)

    def test_PR_02(self):
        self.make_project(project_id="SAME-ID")
        response = self.client.post(
            "/api/car-projects/", {"project_id": " SAME-ID ", "project_name": "重复"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["project_id"], ["该小区ID已存在"])

        response = self.client.post(
            "/api/bike-projects/", {"project_id": "SAME-ID", "project_name": "另一线"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(CarProject.objects.filter(project_id="SAME-ID").count(), 1)
        self.assertEqual(BikeProject.objects.filter(project_id="SAME-ID").count(), 1)

        other = self.make_project(project_id="OTHER-ID")
        response = self.client.patch(
            f"/api/car-projects/{other.pk}/", {"project_id": "SAME-ID"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["project_id"], ["该小区ID已存在"])

    def test_PR_03(self):
        project = self.make_project(project_id="OLD-ID")
        contract = self.make_contract(project, "HT-OLD")
        settlement = self.make_settlement(project, contract)
        contract_updated_at = contract.updated_at
        settlement_updated_at = settlement.updated_at

        response = self.client.patch(
            f"/api/car-projects/{project.pk}/", {"project_id": " NEW-ID "}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        project.refresh_from_db()
        contract.refresh_from_db()
        settlement.refresh_from_db()
        self.assertEqual(project.project_id, "NEW-ID")
        self.assertEqual(contract.project_id, project.pk)
        self.assertEqual(settlement.project_id, project.pk)
        self.assertEqual(contract.updated_at, contract_updated_at)
        self.assertEqual(settlement.updated_at, settlement_updated_at)
        rename_log = OperationLog.objects.get(action="update", table_name="car_projects", record_id=project.pk)
        changes = json.loads(rename_log.changes)
        self.assertEqual(changes["project_id"], {"old": "OLD-ID", "new": "NEW-ID"})
        self.assertEqual(rename_log.record_desc, f"NEW-ID - {project.project_name}")

        second = self.make_project(project_id="PUT-OLD")
        response = self.client.put(
            f"/api/car-projects/{second.pk}/",
            self.full_payload(second, project_id="PUT-NEW"),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        second.refresh_from_db()
        self.assertEqual(second.project_id, "PUT-NEW")

        log_count = OperationLog.objects.count()
        response = self.client.put(
            f"/api/car-projects/{second.pk}/", self.full_payload(second), format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(OperationLog.objects.count(), log_count)

    def test_PR_04(self):
        for value in (None, "", "   ", "名" * 101, 123):
            response = self.client.post(
                "/api/car-projects/", {"project_id": f"NAME-{value}", "project_name": value},
                format="json",
            )
            self.assertEqual(response.status_code, 400)
            self.assertIn("project_name", response.json())
        self.assertEqual(CarProject.objects.count(), 0)

        for project_id in ("NAME-A", "NAME-B"):
            response = self.client.post(
                "/api/car-projects/", {"project_id": project_id, "project_name": "允许重名"},
                format="json",
            )
            self.assertEqual(response.status_code, 201)
        self.assertEqual(CarProject.objects.filter(project_name="允许重名").count(), 2)

    def test_PR_05(self):
        response = self.client.post(
            "/api/car-projects/", {"project_id": "STATUS-1", "project_name": "默认状态"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["status"], "运营中")

        for value in (None, "", "暂停中", "active", 1):
            response = self.client.post(
                "/api/car-projects/",
                {"project_id": "STATUS-X", "project_name": "非法状态", "status": value},
                format="json",
            )
            self.assertEqual(response.status_code, 400)
            self.assertIn("status", response.json())

        project = self.make_project()
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/", {"status": "已停用"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("status", response.json())

    def test_PR_06(self):
        response = self.client.post(
            "/api/car-projects/",
            {
                "project_id": "TIME-1",
                "project_name": "时间校验",
                "built_at": "2026-01-10T10:00:00+08:00",
                "end_at": "2026-01-10T10:00:00+08:00",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("end_at", response.json())

        project = self.make_project(built_at="2026-01-10T10:00:00+08:00")
        project.built_at = project.built_at
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            {
                "status": "已撤场",
                "end_at": "2026-01-09T09:59:59+08:00",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("end_at", response.json())
        project.refresh_from_db()
        self.assertEqual(project.status, "运营中")

        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            {
                "status": "已撤场",
                "end_at": "2026-01-10T10:00:00+08:00",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)

    def test_PR_07(self):
        response = self.client.post(
            "/api/car-projects/",
            {
                "project_id": "TAG-1",
                "project_name": "标识",
                "platform_tag": "未设置",
                "cooperation_mode": "   ",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        project = CarProject.objects.get(project_id="TAG-1")
        self.assertIsNone(project.platform_tag)
        self.assertIsNone(project.cooperation_mode)
        self.assertEqual(response.json()["platform_tag"], "未设置")
        self.assertEqual(response.json()["cooperation_mode"], "未设置")

        response = self.client.post(
            "/api/car-projects/",
            {
                "project_id": "TAG-2",
                "project_name": "任意内容",
                "platform_tag": "A/B_测试",
                "cooperation_mode": "任意合作方式",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["platform_tag"], "A/B_测试")

        for field, limit in (("platform_tag", 51), ("cooperation_mode", 31)):
            response = self.client.post(
                "/api/car-projects/",
                {
                    "project_id": f"TAG-{field}",
                    "project_name": "超长",
                    field: "x" * limit,
                },
                format="json",
            )
            self.assertEqual(response.status_code, 400)
            self.assertIn(field, response.json())

    def test_PR_08(self):
        response = self.client.post(
            "/api/car-projects/",
            {
                "project_id": "ATTR-1",
                "project_name": "属性",
                "wechat_public": " 公众号原名 ",
                "operating_company": "运营公司A",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["wechat_public"], " 公众号原名 ")
        self.assertEqual(response.json()["operating_company"], "运营公司A")
        self.assertFalse(any(field.name == "wechat_public" for field in CarContract._meta.fields))
        self.assertFalse(any(field.name == "operating_company" for field in CarContract._meta.fields))

        project = CarProject.objects.get(project_id="ATTR-1")
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/", {"wechat_public": "", "operating_company": None},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        project.refresh_from_db()
        self.assertIsNone(project.wechat_public)
        self.assertIsNone(project.operating_company)
        self.assertIsNone(response.json()["wechat_public"])

    def test_PR_09(self):
        response = self.client.post(
            "/api/car-projects/",
            {
                "project_id": "ADDR-1",
                "project_name": "地址",
                "province": "广东省",
                "city": "深圳市",
                "district": "南山区",
                "address": "科技园 1 号",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["province"], "广东省")
        self.assertEqual(response.json()["city"], "深圳市")
        self.assertEqual(response.json()["district"], "南山区")
        self.assertEqual(response.json()["address"], "科技园 1 号")

        for model in (CarSettlement, CarProjectInvestment, CarProjectFile):
            names = {field.name for field in model._meta.fields}
            self.assertFalse({"province", "city", "district", "address", "wechat_public"} & names)

    def test_PR_10(self):
        response = self.client.post(
            "/api/car-projects/", {"project_id": "OWNER-1", "project_name": "默认负责人"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["owner"], self.user.pk)

        response = self.client.post(
            "/api/car-projects/",
            {"project_id": "OWNER-2", "project_name": "空负责人", "owner": None},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["owner"])

        response = self.client.post(
            "/api/car-projects/",
            {"project_id": "OWNER-3", "project_name": "指定负责人", "owner": self.other_user.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["owner"], self.other_user.pk)

        for value in (999999, "abc", True):
            response = self.client.post(
                "/api/car-projects/",
                {"project_id": "OWNER-X", "project_name": "非法负责人", "owner": value},
                format="json",
            )
            self.assertEqual(response.status_code, 400)
            self.assertIn("owner", response.json())
        response = self.client.get("/api/car-projects/?owner=1")
        self.assertEqual(response.status_code, 400)
        self.assertIn("owner", response.json())

    def test_PR_11(self):
        with_real_name = self.make_project(project_id="NAME-1", owner=self.user)
        UserProfile.objects.create(user=self.other_user, real_name="")
        fallback = self.make_project(project_id="NAME-2", owner=self.other_user)
        empty = self.make_project(project_id="NAME-3", owner=None)

        self.assertEqual(self.client.get(f"/api/car-projects/{with_real_name.pk}/").json()["owner_name"], "真实负责人")
        self.assertEqual(self.client.get(f"/api/car-projects/{fallback.pk}/").json()["owner_name"], "other-owner")
        self.assertEqual(self.client.get(f"/api/car-projects/{empty.pk}/").json()["owner_name"], "")

    def test_PR_12(self):
        response = self.client.post(
            "/api/car-projects/",
            {"project_id": "W-1", "project_name": "缺撤场时间", "status": "已撤场"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("end_at", response.json())
        self.assertFalse(CarProject.objects.filter(project_id="W-1").exists())

        project = self.make_project(status="已撤场", end_at="2026-01-01T10:00:00+08:00")
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/", {"end_at": None}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("end_at", response.json())
        project.refresh_from_db()
        self.assertEqual(project.status, "已撤场")
        self.assertIsNotNone(project.end_at)

        operating = self.make_project(project_id="W-2")
        response = self.client.patch(
            f"/api/car-projects/{operating.pk}/", {"end_at": None}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("end_at", response.json())

    def test_PR_13(self):
        response = self.client.post(
            "/api/car-projects/",
            {
                "project_id": "DIRECT-W",
                "project_name": "直接撤场",
                "status": "已撤场",
                "end_at": "2026-01-01T10:00:00+08:00",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["status"], "已撤场")
        self.assertIsNotNone(response.json()["end_at"])

        response = self.client.post(
            "/api/car-projects/",
            {
                "project_id": "DIRECT-BAD",
                "project_name": "运营中带撤场时间",
                "end_at": "2026-01-01T10:00:00+08:00",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("end_at", response.json())

    def test_PR_14(self):
        project = self.make_project(project_id="GUARD-1", remark="原备注")
        self.make_contract(project, "HT-RUN", status="进行中")
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            self.withdraw_payload(project, "2026-01-02T10:00:00+08:00", remark="不应写入"),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())
        project.refresh_from_db()
        self.assertEqual(project.status, "运营中")
        self.assertEqual(project.remark, "原备注")
        self.assertIsNone(project.end_at)

    def test_PR_15(self):
        project = self.make_project(project_id="GUARD-2")
        for index in range(6):
            self.make_contract(project, f"HT-{index + 1:03d}", status="进行中")
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            self.withdraw_payload(project, "2026-01-02T10:00:00+08:00"),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        message = response.json()["error"]
        self.assertIn("6", message)
        for index in range(5):
            self.assertIn(f"HT-{index + 1:03d}", message)
        self.assertNotIn("HT-006", message)
        self.assertIn("等", message)

    def test_PR_16(self):
        with_terminated = self.make_project(project_id="OK-1")
        self.make_contract(with_terminated, "HT-DONE", status="已终止")
        response = self.client.patch(
            f"/api/car-projects/{with_terminated.pk}/",
            self.withdraw_payload(with_terminated, "2026-01-02T10:00:00+08:00"),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "已撤场")

        empty = self.make_project(project_id="OK-2")
        response = self.client.patch(
            f"/api/car-projects/{empty.pk}/",
            self.withdraw_payload(empty, "2026-01-03T10:00:00+08:00"),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "已撤场")

    def test_PR_17(self):
        project = self.make_project(
            project_id="BACK-1", status="已撤场", end_at="2026-01-01T10:00:00+08:00"
        )
        contract = self.make_contract(project, "HT-DONE", status="已终止")
        self.make_settlement(project, contract)
        self.make_investment(project)
        self.make_file(project)

        response = self.client.patch(
            f"/api/car-projects/{project.pk}/", {"status": "运营中"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "运营中")

    def test_PR_17a(self):
        project = self.make_project(project_id="ONE-WAY")
        self.make_contract(project, "HT-ACTIVE", status="进行中")
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/", {"status": "已撤场"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

        project.status = "已撤场"
        project.end_at = "2026-01-01T10:00:00+08:00"
        project.save()
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/", {"status": "运营中"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "运营中")

    def test_PR_17b(self):
        old_end = "2026-01-01T10:00:00+08:00"
        project = self.make_project(project_id="KEEP-END", status="已撤场", end_at=old_end)
        project.refresh_from_db()
        before = project.end_at
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/", {"status": "运营中"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        project.refresh_from_db()
        self.assertEqual(project.status, "运营中")
        self.assertEqual(project.end_at, before)
        self.assertIsNotNone(response.json()["end_at"])

    def test_PR_17b_1(self):
        old_end = "2026-01-01T10:00:00+08:00"
        project = self.make_project(project_id="CANCEL", status="已撤场", end_at=old_end)
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            {"status": "运营中", "end_at": None},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        project.refresh_from_db()
        self.assertEqual(project.status, "运营中")
        self.assertIsNone(project.end_at)
        log = OperationLog.objects.get(action="update", table_name="car_projects", record_id=project.pk)
        changes = json.loads(log.changes)
        self.assertEqual(changes["status"], {"old": "已撤场", "new": "运营中"})
        self.assertIn("end_at", changes)
        self.assertIsNone(changes["end_at"]["new"])

    def test_PR_17b_2(self):
        project = self.make_project(project_id="CLEAR", status="已撤场", end_at="2026-01-01T10:00:00+08:00")
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/", {"end_at": None}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        project.refresh_from_db()
        self.assertEqual(project.status, "已撤场")
        self.assertIsNotNone(project.end_at)

        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            {"status": "运营中", "end_at": None},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["end_at"])
        self.assertEqual(self.client.get("/api/car-projects/cancel-withdrawal/").status_code, 404)

    def test_PR_17c(self):
        project = self.make_project(project_id="LOOP")
        first_end = "2026-01-01T10:00:00+08:00"
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            self.withdraw_payload(project, first_end),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/", {"status": "运营中"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        project.refresh_from_db()
        self.make_investment(project)

        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            self.withdraw_payload(project, "2026-01-02T10:00:00+08:00"),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "已撤场")

    def test_PR_17d(self):
        project = self.make_project(
            project_id="AGAIN", status="已撤场", end_at="2026-01-01T10:00:00+08:00"
        )
        self.assertEqual(
            self.client.patch(f"/api/car-projects/{project.pk}/", {"status": "运营中"}, format="json").status_code,
            200,
        )
        for value in ("2026-01-01T09:00:00+08:00", "2026-01-01T10:00:00+08:00"):
            response = self.client.patch(
                f"/api/car-projects/{project.pk}/",
                self.withdraw_payload(project, value),
                format="json",
            )
            self.assertEqual(response.status_code, 400)
            self.assertIn("撤场时间必须晚于上次撤场时间", response.json()["error"])

        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            self.withdraw_payload(project, "2026-01-01T11:00:00+08:00"),
            format="json",
        )
        self.assertEqual(response.status_code, 200)

        project.refresh_from_db()
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            {"status": "运营中", "end_at": "2026-01-01T12:00:00+08:00"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("end_at", response.json())

    def test_PR_17e(self):
        project = self.make_project(
            project_id="RE-GUARD", status="已撤场", end_at="2026-01-01T10:00:00+08:00"
        )
        self.assertEqual(
            self.client.patch(f"/api/car-projects/{project.pk}/", {"status": "运营中"}, format="json").status_code,
            200,
        )
        project.refresh_from_db()
        self.make_contract(project, "HT-NEW-RUN", status="进行中")
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            self.withdraw_payload(project, "2026-01-02T10:00:00+08:00"),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("HT-NEW-RUN", response.json()["error"])

    def test_PR_17f(self):
        project = self.make_project(project_id="SAME", end_at="2026-01-01T10:00:00+08:00")
        self.make_contract(project, "HT-RUN", status="进行中")
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            {"status": "运营中", "remark": "普通修改"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["remark"], "普通修改")

        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            {"status": "运营中", "end_at": "2026-01-02T10:00:00+08:00"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("end_at", response.json())

    def test_PR_21(self):
        project = self.make_project(project_id="DEL-4")
        contract = self.make_contract(project)
        self.make_settlement(project, contract)
        self.make_investment(project)
        self.make_file(project)
        response = self.client.delete(f"/api/car-projects/{project.pk}/")
        self.assertEqual(response.status_code, 400)
        message = response.json()["error"]
        for label in ("合同 1 条", "结算 1 条", "投入 1 条", "项目文件 1 条"):
            self.assertIn(label, message)
        self.assertTrue(CarProject.objects.filter(pk=project.pk).exists())

    def test_PR_22(self):
        project = self.make_project(project_id="DEL-FILE")
        self.make_file(project)
        response = self.client.delete(f"/api/car-projects/{project.pk}/")
        self.assertEqual(response.status_code, 400)
        message = response.json()["error"]
        self.assertIn("文件", message)
        self.assertIn("合同 0 条", message)
        self.assertIn("结算 0 条", message)
        self.assertIn("投入 0 条", message)

    def test_PR_23(self):
        blocked = self.make_project(project_id="DEL-BLOCK")
        self.make_file(blocked)
        response = self.client.delete(f"/api/car-projects/{blocked.pk}/")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(OperationLog.objects.filter(action="delete", record_id=blocked.pk).exists())

        project = self.make_project(project_id="DEL-LOG")
        import csmp.api.projects as projects_api

        exists_when_logged = []

        def spy_write_log(**kwargs):
            exists_when_logged.append(CarProject.objects.filter(pk=project.pk).exists())
            return original_write_log(**kwargs)

        with patch.object(projects_api, "write_log", side_effect=spy_write_log):
            response = self.client.delete(f"/api/car-projects/{project.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(exists_when_logged, [False])
        delete_log = OperationLog.objects.get(action="delete", record_id=project.pk)
        self.assertEqual(delete_log.record_desc, f"DEL-LOG - {project.project_name}")

    def test_PR_24(self):
        project = self.make_project(project_id="DEL-OK")
        other = self.make_project(project_id="DEL-KEEP")
        response = self.client.delete(f"/api/car-projects/{project.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(response.content)
        self.assertFalse(CarProject.objects.filter(pk=project.pk).exists())
        self.assertTrue(CarProject.objects.filter(pk=other.pk).exists())

    def test_PR_25(self):
        response = self.client.post(
            "/api/car-projects/", {"project_id": "ACTIVE-1", "project_name": "默认启用"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["status"], "运营中")
        self.assertNotIn("is_active", response.json())

        response = self.client.post(
            "/api/car-projects/",
            {
                "project_id": "ACTIVE-2",
                "project_name": "默认停用",
                "status": "已撤场",
                "end_at": "2026-01-01T10:00:00+08:00",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["status"], "已撤场")
        response = self.client.post(
            "/api/car-projects/",
            {"project_id": "ACTIVE-3", "project_name": "第二开关", "is_active": False},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_PR_25a(self):
        field_names = {field.name for field in CarProject._meta.fields}
        self.assertNotIn("is_active", field_names)
        project = self.make_project(project_id="NO-ACTIVE")
        response = self.client.get(f"/api/car-projects/{project.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("is_active", response.json())
        response = self.client.get("/api/car-projects/?is_active=true")
        self.assertEqual(response.status_code, 400)
        self.assertIn("is_active", response.json())
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/", {"is_active": False}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_PR_25b(self):
        response = self.client.post(
            "/api/car-projects/",
            {"project_id": "HIDE-1", "project_name": "隐藏", "status": "暂停中"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("status", response.json())
        project = self.make_project(project_id="HIDE-2")
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/", {"hidden": True}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("hidden", response.json())

    def test_PR_26(self):
        operating = self.make_project(
            project_id="OPT-1", project_name="运营小区", province="广东省", city="深圳市",
            district="南山区", address="地址一",
        )
        withdrawn = self.make_project(
            project_id="OPT-2", project_name="撤场小区", status="已撤场",
            end_at="2026-01-01T10:00:00+08:00", province="浙江省", city="杭州市",
            district="西湖区", address="地址二",
        )
        response = self.client.get("/api/car-projects/options/")
        self.assertEqual(response.status_code, 200)
        items = {item["project_id"]: item for item in response.json()["items"]}
        self.assertEqual(items["OPT-1"]["status"], "运营中")
        self.assertEqual(items["OPT-2"]["status"], "已撤场")
        self.assertEqual(
            set(items["OPT-2"]),
            {"project_id", "project_name", "province", "city", "district", "address", "status"},
        )
        self.assertEqual(items["OPT-2"]["project_name"], withdrawn.project_name)
        self.assertEqual(items["OPT-1"]["project_name"], operating.project_name)

    def test_PR_26a(self):
        self.make_project(
            project_id="OLD-SEARCH", project_name="已结束小区", status="已撤场",
            end_at="2026-01-01T10:00:00+08:00",
        )
        for keyword in ("OLD-SEARCH", "已结束小区"):
            response = self.client.get(f"/api/car-projects/options/?search={keyword}")
            self.assertEqual(response.status_code, 200)
            self.assertEqual([item["project_id"] for item in response.json()["items"]], ["OLD-SEARCH"])
            self.assertEqual(response.json()["items"][0]["status"], "已撤场")

    def test_PR_26b(self):
        self.make_project(project_id="CODE-88", project_name="完全无关")
        self.make_project(project_id="OTHER-1", project_name="名称含目标")
        self.make_project(model=BikeProject, project_id="CODE-88", project_name="另一线")

        response = self.client.get("/api/car-projects/options/?search=CODE-88")
        self.assertEqual([item["project_id"] for item in response.json()["items"]], ["CODE-88"])
        response = self.client.get("/api/car-projects/options/?search=目标")
        self.assertEqual([item["project_id"] for item in response.json()["items"]], ["OTHER-1"])
        response = self.client.get("/api/bike-projects/options/?search=CODE-88")
        self.assertEqual([item["project_id"] for item in response.json()["items"]], ["CODE-88"])

    def test_PR_26c(self):
        CarProject.objects.bulk_create(
            CarProject(project_id=f"PAGE-{index:03d}", project_name=f"批量{index}")
            for index in range(201)
        )
        response = self.client.get("/api/car-projects/options/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["items"]), 200)
        self.assertTrue(response.json()["truncated"])
        ids = [item["project_id"] for item in response.json()["items"]]
        self.assertEqual(ids, sorted(ids))

        CarProject.objects.bulk_create(
            CarProject(project_id=f"SEARCH-{index:03d}", project_name=f"搜索{index}")
            for index in range(501)
        )
        response = self.client.get("/api/car-projects/options/?search=SEARCH-")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["items"]), 500)
        self.assertTrue(response.json()["truncated"])

    def test_PR_26d(self):
        project = self.make_project(
            project_id="GRAY-1", project_name="置灰项目", status="已撤场",
            end_at="2026-01-01T10:00:00+08:00",
        )
        response = self.client.get("/api/car-projects/options/")
        self.assertEqual(response.status_code, 200)
        item = next(row for row in response.json()["items"] if row["project_id"] == "GRAY-1")
        self.assertEqual(item["status"], "已撤场")
        self.assertNotIn("disabled", item)
        self.assertNotIn("selectable", item)
        self.assertEqual(self.client.get(f"/api/car-projects/{project.pk}/").status_code, 200)

    def test_PR_26e(self):
        project = self.make_project(
            project_id="DETAIL-NAME", project_name="历史单据回显名", status="已撤场",
            end_at="2026-01-01T10:00:00+08:00",
        )
        response = self.client.get("/api/car-projects/options/?search=不存在")
        self.assertEqual(response.json()["items"], [])
        response = self.client.get(f"/api/car-projects/{project.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["project_name"], "历史单据回显名")

    def test_PR_27(self):
        self.make_project(project_id="CHECK-1", project_name="浏览项目")
        self.make_project(
            project_id="CHECK-2", project_name="撤场检索", status="已撤场",
            end_at="2026-01-01T10:00:00+08:00",
        )
        response = self.client.get("/api/car-projects/options/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"items", "truncated"})
        self.assertEqual(len(response.json()["items"]), 2)
        self.assertTrue(all("status" in item for item in response.json()["items"]))

        response = self.client.get("/api/car-projects/options/?search=CHECK-2")
        self.assertEqual([item["project_id"] for item in response.json()["items"]], ["CHECK-2"])
        response = self.client.get("/api/car-projects/options/?search=撤场检索")
        self.assertEqual([item["project_id"] for item in response.json()["items"]], ["CHECK-2"])
        response = self.client.get("/api/car-projects/options/?page=1")
        self.assertEqual(response.status_code, 400)
        response = self.client.get("/api/car-projects/options/?is_active=true")
        self.assertEqual(response.status_code, 400)
