"""类型字典验收测试：每个函数对应一条 BT 需求编号。"""
from __future__ import annotations

import json
from datetime import date
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.db.models import ProtectedError
from django.test import TestCase
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from csmp.api.types import is_deposit_type, validate_business_type
from csmp.auth import issue_token
from csmp.models import (
    BikeContract,
    BikeProject,
    BikeProjectFile,
    BikeProjectInvestment,
    BikeSettlement,
    BusinessType,
    CarContract,
    CarProject,
    CarProjectFile,
    CarProjectInvestment,
    CarSettlement,
    MiscRecord,
    OperationLog,
    User,
)


class BusinessTypeTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user("bt-user", "Pass#2026")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")
        self.type_seq = 0

    def make_type(self, **overrides):
        self.type_seq += 1
        values = {
            "name": f"类型{self.type_seq}",
            "scope": "settlement",
            "sort_order": self.type_seq,
            "is_active": True,
        }
        values.update(overrides)
        return BusinessType.objects.create(**values)

    def make_project(self, model, suffix):
        return model.objects.create(project_id=f"BT-{suffix}", project_name=f"项目{suffix}")

    def attachments(self):
        return {
            "file_name": "bt.txt",
            "file_path": "bt/bt.txt",
            "file_size": 1,
            "file_uploaded_at": "2026-12-10T00:00:00Z",
        }

    def full_payload(self, item, **overrides):
        data = {
            "name": item.name,
            "scope": item.scope,
            "sort_order": item.sort_order,
            "is_active": item.is_active,
            "remark": item.remark,
        }
        data.update(overrides)
        return data

    def test_BT_01(self):
        response = self.client.post("/api/business-types/", {"name": "  电费  "}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["name"], "电费")
        self.assertEqual(response.json()["scope"], "settlement")

        for value in (None, "", "   ", "x" * 31, 123):
            response = self.client.post("/api/business-types/", {"name": value}, format="json")
            self.assertEqual(response.status_code, 400)
            self.assertIn("name", response.json())
        response = self.client.post("/api/business-types/", {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.json())
        self.assertEqual(BusinessType.objects.count(), 1)

    def test_BT_02(self):
        original = self.make_type(name="电费", scope="settlement")
        response = self.client.post(
            "/api/business-types/", {"name": " 电费 ", "scope": "settlement"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.json())
        original.refresh_from_db()
        self.assertEqual(original.name, "电费")

        other = self.make_type(name="服务费", scope="settlement")
        response = self.client.patch(
            f"/api/business-types/{other.pk}/", {"name": "电费"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        other.refresh_from_db()
        self.assertEqual(other.name, "服务费")

        response = self.client.post(
            "/api/business-types/", {"name": "电费", "scope": "investment"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        response = self.client.post("/api/business-types/", {"name": "电费"}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_BT_02a(self):
        misc = self.make_type(name="框架合同", scope="misc")
        contract = self.make_type(name="框架合同", scope="contract")
        self.assertNotEqual(misc.pk, contract.pk)

        response = self.client.patch(
            f"/api/business-types/{misc.pk}/", {"name": "公司框架", "is_active": False}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        contract.refresh_from_db()
        self.assertEqual(contract.name, "框架合同")
        self.assertTrue(contract.is_active)

        self.assertEqual(self.client.delete(f"/api/business-types/{misc.pk}/").status_code, 204)
        self.assertTrue(BusinessType.objects.filter(pk=contract.pk, name="框架合同").exists())

    def test_BT_03(self):
        for value in (None, "", "unknown", [], {}):
            response = self.client.post(
                "/api/business-types/", {"name": f"范围{value}", "scope": value}, format="json"
            )
            self.assertEqual(response.status_code, 400)
            self.assertIn("scope", response.json())

        item = self.make_type(scope="investment")
        response = self.client.patch(
            f"/api/business-types/{item.pk}/", {"scope": "misc"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["scope"], ["适用范围创建后不可修改"])
        response = self.client.patch(
            f"/api/business-types/{item.pk}/", {"scope": "investment"}, format="json"
        )
        self.assertEqual(response.status_code, 200)

        response = self.client.put(
            f"/api/business-types/{item.pk}/", self.full_payload(item), format="json"
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.put(
            f"/api/business-types/{item.pk}/", self.full_payload(item, scope="misc"), format="json"
        )
        self.assertEqual(response.status_code, 400)
        missing_scope = self.full_payload(item)
        del missing_scope["scope"]
        response = self.client.put(f"/api/business-types/{item.pk}/", missing_scope, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("scope", response.json())

    def test_BT_04(self):
        output = StringIO()
        call_command("init_business_types", stdout=output)
        expected = [
            ("settlement", "电费", 1),
            ("settlement", "服务费", 2),
            ("settlement", "场地费", 3),
            ("settlement", "押金", 4),
            ("investment", "施工费", 1),
            ("investment", "资源费", 2),
            ("project_file", "结算表单", 1),
            ("misc", "框架合同", 1),
            ("contract", "项目合同", 1),
            ("contract", "框架合同", 2),
        ]
        actual = list(BusinessType.objects.values_list("scope", "name", "sort_order"))
        self.assertEqual(actual, expected)
        self.assertEqual(BusinessType.objects.filter(is_active=True).count(), 10)
        self.assertEqual(OperationLog.objects.count(), 0)

        BusinessType.objects.first().delete()
        call_command("init_business_types", stdout=output)
        self.assertEqual(BusinessType.objects.count(), 9)
        self.assertEqual(OperationLog.objects.count(), 0)

    def test_BT_05(self):
        later = self.make_type(name="后项", scope="settlement", sort_order=2)
        first = self.make_type(name="前项", scope="settlement", sort_order=1)
        self.make_type(name="停用项", scope="settlement", sort_order=0, is_active=False)
        self.make_type(name="其他范围", scope="misc", sort_order=0)

        for query in ("", "?scope=", "?scope=bad"):
            response = self.client.get(f"/api/meta/business-types/{query}")
            self.assertEqual(response.status_code, 400)
            self.assertIn("scope", response.json())
        response = self.client.get("/api/meta/business-types/?scope=settlement")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "items": [{"id": first.pk, "name": "前项"}, {"id": later.pk, "name": "后项"}],
                "truncated": False,
            },
        )
        self.assertTrue(all(set(item) == {"id", "name"} for item in response.json()["items"]))
        self.assertEqual(
            self.client.get("/api/meta/business-types/?scope=settlement&page=1").status_code, 400
        )

        BusinessType.objects.bulk_create(
            BusinessType(name=f"批量{i}", scope="investment", sort_order=i, is_active=True)
            for i in range(501)
        )
        response = self.client.get("/api/meta/business-types/?scope=investment")
        self.assertEqual(len(response.json()["items"]), 200)
        self.assertTrue(response.json()["truncated"])
        response = self.client.get("/api/meta/business-types/?scope=investment&search=批量")
        self.assertEqual(len(response.json()["items"]), 500)
        self.assertTrue(response.json()["truncated"])

    def test_BT_06(self):
        deposit = self.make_type(name="押金", scope="settlement")
        create_log = OperationLog.objects.create(
            username="snapshot", action="create", table_name="business_types", record_id=deposit.pk,
            record_desc="押金", changes="null"
        )
        response = self.client.patch(
            f"/api/business-types/{deposit.pk}/", {"name": "场地押金"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        deposit.refresh_from_db()
        self.assertFalse(is_deposit_type(deposit))
        create_log.refresh_from_db()
        self.assertEqual(create_log.record_desc, "押金")

        response = self.client.post(
            "/api/business-types/", {"name": "押金", "scope": "settlement"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        current = BusinessType.objects.get(pk=response.json()["id"])
        self.assertTrue(is_deposit_type(current))
        response = self.client.delete(f"/api/business-types/{current.pk}/")
        self.assertEqual(response.status_code, 204)

    def test_BT_07(self):
        disabled = self.make_type(name="停用", scope="settlement", is_active=False)
        active = self.make_type(name="启用", scope="settlement", is_active=True)
        with self.assertRaises(ValidationError) as caught:
            validate_business_type(
                disabled.pk, scope="settlement", field="fee_type", label="结算费用"
            )
        self.assertIn("fee_type", caught.exception.detail)
        self.assertIn("已停用", str(caught.exception.detail))

        # 编辑保留原类型时最先放行，即使它已停用。
        self.assertEqual(
            validate_business_type(
                disabled.pk, scope="settlement", field="fee_type", label="结算费用", current_id=disabled.pk
            ),
            disabled,
        )
        with self.assertRaises(ValidationError):
            validate_business_type(
                disabled.pk, scope="settlement", field="fee_type", label="结算费用", current_id=active.pk
            )

        with self.assertRaises(ValidationError) as caught:
            validate_business_type(
                active.pk, scope="investment", field="investment_type", label="投入"
            )
        self.assertIn("还没有可用的投入类型", str(caught.exception.detail))
        self.make_type(scope="investment")
        with self.assertRaises(ValidationError) as caught:
            validate_business_type(
                active.pk, scope="investment", field="investment_type", label="投入"
            )
        self.assertIn("该类型不适用于投入", str(caught.exception.detail))

    def test_BT_08(self):
        item = self.make_type()
        project = self.make_project(CarProject, "DELETE")
        CarSettlement.objects.create(
            project=project, fee_type=item, period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
        )
        response = self.client.delete(f"/api/business-types/{item.pk}/")
        self.assertEqual(response.status_code, 400)
        self.assertIn("该类型已被 1 条记录使用，请改为停用", response.json()["error"])
        self.assertIn("汽车结算", response.json()["error"])
        self.assertTrue(BusinessType.objects.filter(pk=item.pk).exists())
        self.assertFalse(OperationLog.objects.filter(action="delete").exists())

    def test_BT_09(self):
        item = self.make_type()
        response = self.client.delete(f"/api/business-types/{item.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(response.content)
        self.assertFalse(BusinessType.objects.filter(pk=item.pk).exists())

    def test_BT_10(self):
        item = self.make_type()
        with patch.object(BusinessType, "delete", autospec=True, side_effect=ProtectedError("并发引用", [])):
            response = self.client.delete(f"/api/business-types/{item.pk}/")
        self.assertEqual(response.status_code, 400)
        self.assertIn("请改为停用", response.json()["error"])
        self.assertTrue(BusinessType.objects.filter(pk=item.pk).exists())
        self.assertFalse(OperationLog.objects.filter(action="delete").exists())

    def test_BT_11(self):
        item = self.make_type()
        car = self.make_project(CarProject, "CAR")
        bike = self.make_project(BikeProject, "BIKE")
        car_contract = CarContract.objects.create(
            project=car, contract_code="CAR-1", contract_type=item, **self.attachments()
        )
        bike_contract = BikeContract.objects.create(
            project=bike, contract_code="BIKE-1", contract_type=item, **self.attachments()
        )
        CarSettlement.objects.create(
            project=car, contract=car_contract, fee_type=item,
            period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
        )
        BikeSettlement.objects.create(
            project=bike, contract=bike_contract, fee_type=item,
            period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
        )
        CarProjectInvestment.objects.create(project=car, investment_type=item)
        BikeProjectInvestment.objects.create(project=bike, investment_type=item)
        CarProjectFile.objects.create(
            project=car, file_type=item, title="汽车文件", **self.attachments()
        )
        BikeProjectFile.objects.create(
            project=bike, file_type=item, title="单车文件", **self.attachments()
        )
        MiscRecord.objects.create(record_type=item, title="杂项", **self.attachments())

        response = self.client.get("/api/business-types/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["used_count"], 9)
        response = self.client.get(f"/api/business-types/{item.pk}/")
        self.assertEqual(response.json()["used_count"], 9)

        for method, path in (
            ("post", "/api/business-types/"),
            ("put", f"/api/business-types/{item.pk}/"),
            ("patch", f"/api/business-types/{item.pk}/"),
        ):
            response = getattr(self.client, method)(path, {"used_count": 0}, format="json")
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()["used_count"], ["只读字段"])

    def test_BT_12(self):
        response = self.client.post(
            "/api/business-types/", {"name": "审计类型", "remark": "初始"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        item = BusinessType.objects.get(pk=response.json()["id"])
        create_log = OperationLog.objects.get(action="create", table_name="business_types", record_id=item.pk)
        self.assertEqual(create_log.record_desc, "审计类型")
        self.assertEqual(create_log.username, self.user.username)
        self.assertEqual(
            json.loads(create_log.changes)["name"], {"old": None, "new": "审计类型"}
        )

        response = self.client.patch(f"/api/business-types/{item.pk}/", {"name": "审计改名"}, format="json")
        self.assertEqual(response.status_code, 200)
        rename_log = OperationLog.objects.get(action="update", record_id=item.pk)
        changes = json.loads(rename_log.changes)
        self.assertEqual(changes["name"], {"old": "审计类型", "new": "审计改名"})
        self.assertEqual(rename_log.record_desc, "审计改名")

        response = self.client.patch(f"/api/business-types/{item.pk}/", {"is_active": False}, format="json")
        self.assertEqual(response.status_code, 200)
        status_log = OperationLog.objects.filter(action="update", record_id=item.pk).latest("id")
        self.assertEqual(json.loads(status_log.changes)["is_active"], {"old": True, "new": False})

        log_count = OperationLog.objects.count()
        response = self.client.patch(f"/api/business-types/{item.pk}/", {"name": "审计改名"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(OperationLog.objects.count(), log_count)

        response = self.client.delete(f"/api/business-types/{item.pk}/")
        self.assertEqual(response.status_code, 204)
        delete_log = OperationLog.objects.get(action="delete", record_id=item.pk)
        self.assertEqual(delete_log.table_name, "business_types")
        self.assertEqual(delete_log.record_desc, "审计改名")
        self.assertEqual(json.loads(delete_log.changes)["name"], {"old": "审计改名", "new": None})
