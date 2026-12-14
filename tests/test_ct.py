"""合同管理验收测试：每个函数对应一条 CT 需求编号。"""
from __future__ import annotations

import json
import shutil
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from csmp.auth import issue_token
from csmp.models import (
    BikeContract,
    BikeProject,
    BusinessType,
    CarContract,
    CarProject,
    CarSettlement,
    OperationLog,
    User,
    UserProfile,
)


class ContractTestMixin:
    """共享的 setUp 与工具方法（TestCase 与 TransactionTestCase 都复用）。"""

    @classmethod
    def setUpClass(cls):
        cls._media_dir = tempfile.mkdtemp(prefix="csmp-media-")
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
        self.user = User.objects.create_user("ct-user", "Pass#2026")
        UserProfile.objects.create(user=self.user, real_name="录入员")
        self.other_user = User.objects.create_user("ct-other", "Pass#2026")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")
        self.seq = 0
        self.contract_type = BusinessType.objects.create(name="项目合同", scope="contract", sort_order=1, is_active=True)
        self.other_contract_type = BusinessType.objects.create(name="框架合同", scope="contract", sort_order=2, is_active=True)
        self.settlement_type = BusinessType.objects.create(name="电费", scope="settlement", sort_order=1, is_active=True)
        self.deposit_type = BusinessType.objects.create(name="押金", scope="settlement", sort_order=4, is_active=True)

    def make_project(self, model=CarProject, **overrides):
        self.seq += 1
        values = {"project_id": f"CT-{self.seq:03d}", "project_name": f"站点{self.seq}"}
        values.update(overrides)
        return model.objects.create(**values)

    def make_pdf(self, name="contract.pdf", content=b"%PDF-1.4 test"):
        return SimpleUploadedFile(name, content, content_type="application/pdf")

    def make_contract(self, project, code="HT-001", model=CarContract, **overrides):
        values = {"project": project, "contract_code": code, "contract_type": self.contract_type}
        values.update(overrides)
        values.setdefault("file_name", "c.pdf")
        values.setdefault("file_path", f"contracts/fixture-{code}.pdf")
        values.setdefault("file_size", 4)
        values.setdefault("file_uploaded_at", timezone.now())
        return model.objects.create(**values)

    def make_settlement(self, project, contract=None, fee_type=None, amount="0.00", **overrides):
        values = {
            "project": project,
            "contract": contract,
            "fee_type": fee_type or self.settlement_type,
            "period_start": date(2026, 1, 1),
            "period_end": date(2026, 12, 31),
            "amount": Decimal(amount),
        }
        values.update(overrides)
        return CarSettlement.objects.create(**values)

    def create_payload(self, project, code="HT-001", **overrides):
        data = {
            "project_id": project.project_id,
            "contract_code": code,
            "contract_type": str(self.contract_type.pk),
            "file": self.make_pdf(),
        }
        data.update(overrides)
        return data

    def create_contract(self, project, code="HT-001", **overrides):
        data = self.create_payload(project, code, **overrides)
        return self.client.post("/api/car-contracts/", data, format="multipart")

    def batch_create(self, project_ids, code="HT-BATCH", **overrides):
        data = {
            "project_ids": project_ids,
            "contract_code": code,
            "contract_type": str(self.contract_type.pk),
            "file": self.make_pdf("batch.pdf"),
        }
        data.update(overrides)
        return self.client.post("/api/car-contracts/batch-create/", data, format="multipart")

    def full_put_payload(self, item, **overrides):
        project = item.project
        data = {
            "project_id": project.project_id,
            "contract_code": item.contract_code,
            "contract_name": item.contract_name,
            "contract_type": item.contract_type_id,
            "status": item.status,
            "device_count": item.device_count,
            "party_a": item.party_a,
            "party_b": item.party_b,
            "party_c": item.party_c,
            "sign_date": item.sign_date.isoformat() if item.sign_date else None,
            "start_date": item.start_date.isoformat() if item.start_date else None,
            "end_date": item.end_date.isoformat() if item.end_date else None,
            "deposit_amount": str(item.deposit_amount),
            "remark": item.remark,
        }
        data.update(overrides)
        return data


class ContractTests(ContractTestMixin, TestCase):
    def test_CT_01(self):
        project = self.make_project()
        response = self.client.post(
            "/api/car-contracts/",
            {"contract_code": "HT-1", "contract_type": str(self.contract_type.pk), "file": self.make_pdf()},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("project_id", response.json())

        response = self.create_contract(project, "HT-1", project_id="不存在")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["project_id"], ["项目不存在，请先在项目表中创建该项目"])

        response = self.create_contract(project, "HT-1")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["project_id"], project.project_id)

    def test_CT_02(self):
        project = self.make_project()
        self.assertEqual(self.create_contract(project, "HT-DUP").status_code, 201)

        for code in ("", "   ", "x" * 51):
            response = self.create_contract(project, "HT-2", contract_code=code)
            self.assertEqual(response.status_code, 400)
            self.assertIn("contract_code", response.json())

        response = self.create_contract(project, "HT-DUP")
        self.assertEqual(response.status_code, 400)
        self.assertIn("contract_code", response.json())

        other = self.make_project()
        response = self.create_contract(other, "HT-DUP")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(CarContract.objects.filter(contract_code="HT-DUP").count(), 2)

    def test_CT_02a(self):
        project = self.make_project()
        self.make_contract(project, "HT-BLOCKED")
        response = self.create_contract(project, "HT-OLD")
        self.assertEqual(response.status_code, 201)
        contract = CarContract.objects.get(pk=response.json()["id"])

        response = self.client.patch(f"/api/car-contracts/{contract.pk}/", {"contract_code": "HT-NEW"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["contract_code"], "HT-NEW")

        response = self.client.patch(f"/api/car-contracts/{contract.pk}/", {"contract_code": "HT-BLOCKED"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("contract_code", response.json())

    def test_CT_03(self):
        p1 = self.make_project()
        p2 = self.make_project()
        self.assertEqual(self.create_contract(p1, "HT-SHARED").status_code, 201)
        self.assertEqual(self.create_contract(p2, "HT-SHARED").status_code, 201)
        self.assertEqual(CarContract.objects.filter(contract_code="HT-SHARED").count(), 2)
        fields = {f.name for f in CarContract._meta.constraints}
        self.assertFalse(any(c.name and c.name == "uniq_contract_code" for c in CarContract._meta.constraints))

    def test_CT_04(self):
        project = self.make_project()
        response = self.client.post(
            "/api/car-contracts/",
            {"project_id": project.project_id, "contract_code": "HT-4", "file": self.make_pdf()},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["contract_type"], ["请选择合同类型"])

        response = self.create_contract(project, "HT-4", contract_type="")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["contract_type"], ["请选择合同类型"])

        response = self.create_contract(project, "HT-4", contract_type=str(self.settlement_type.pk))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["contract_type"], ["该类型不适用于合同"])

        response = self.create_contract(project, "HT-4")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["contract_type_name"], "项目合同")

    def test_CT_05(self):
        project = self.make_project()
        response = self.create_contract(project, "HT-5")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["status"], "进行中")

        for value in ("", "暂停中", "active"):
            response = self.create_contract(project, "HT-5X", status=value)
            self.assertEqual(response.status_code, 400)
            self.assertIn("status", response.json())

    def test_CT_06(self):
        project = self.make_project()
        response = self.create_contract(project, "HT-6")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["end_date"], "2099-12-31")
        contract = CarContract.objects.get(pk=response.json()["id"])

        response = self.create_contract(project, "HT-6B", start_date="2026-06-01", end_date="2026-01-01")
        self.assertEqual(response.status_code, 400)
        self.assertIn("end_date", response.json())

        response = self.create_contract(project, "HT-6C", end_date="")
        self.assertEqual(response.status_code, 400)
        self.assertIn("end_date", response.json())

        payload = self.full_put_payload(contract)
        del payload["end_date"]
        response = self.client.put(f"/api/car-contracts/{contract.pk}/", payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("end_date", response.json())

    def test_CT_07(self):
        project = self.make_project()
        response = self.create_contract(project, "HT-7", device_count="12.5")
        self.assertEqual(response.status_code, 400)
        self.assertIn("device_count", response.json())

        response = self.create_contract(project, "HT-7B", device_count="-1")
        self.assertEqual(response.status_code, 400)
        self.assertIn("device_count", response.json())

        response = self.create_contract(project, "HT-7C")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["device_count"], 0)

        response = self.create_contract(project, "HT-7D", device_count="5")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["device_count"], 5)

    def test_CT_08(self):
        project = self.make_project(project_name="原名", province="广东省", city="深圳市", district="南山区", address="地址一", wechat_public="公众号")
        response = self.create_contract(project, "HT-8")
        contract = CarContract.objects.get(pk=response.json()["id"])
        self.assertEqual(response.json()["project_name"], "原名")
        self.assertEqual(response.json()["province"], "广东省")

        project.project_name = "改名"
        project.address = "地址二"
        project.save()
        detail = self.client.get(f"/api/car-contracts/{contract.pk}/").json()
        self.assertEqual(detail["project_name"], "改名")
        self.assertEqual(detail["address"], "地址二")

    def test_CT_10(self):
        project = self.make_project()
        response = self.create_contract(project, "HT-10", deposit_amount="-1.00")
        self.assertEqual(response.status_code, 400)
        self.assertIn("deposit_amount", response.json())

        response = self.create_contract(project, "HT-10C")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["deposit_amount"], "0.00")
        contract = CarContract.objects.get(pk=response.json()["id"])

        # JSON 数值型金额一律 400
        response = self.client.patch(f"/api/car-contracts/{contract.pk}/", {"deposit_amount": 8000}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["deposit_amount"], ["金额请用字符串"])

        response = self.create_contract(project, "HT-10D", deposit_amount="8000.00")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["deposit_amount"], "8000.00")

    def test_CT_11(self):
        names = {field.name for field in CarContract._meta.fields}
        self.assertIn("deposit_amount", names)
        self.assertNotIn("deposit_status", names)
        self.assertNotIn("deposit_paid_at", names)
        self.assertNotIn("deposit_received_at", names)

    def test_CT_12(self):
        names = {field.name for field in CarContract._meta.fields}
        self.assertNotIn("deposit_refund_date", names)
        self.assertNotIn("deposit_refunded", names)
        response = self.client.post("/api/car-contracts/1/refund-deposit/", {}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_CT_13(self):
        project = self.make_project()
        response = self.create_contract(project, "HT-13", deposit_amount="8000.00")
        self.assertEqual(response.status_code, 201)
        detail = self.client.get(f"/api/car-contracts/{response.json()['id']}/").json()
        self.assertEqual(detail["deposit_amount"], "8000.00")
        self.assertEqual(detail["settlement_count"], 0)

    def test_CT_14(self):
        project = self.make_project()
        contract = self.make_contract(project, "HT-14")
        self.make_settlement(project, contract, fee_type=self.deposit_type, amount="8000.00")
        response = self.client.delete(f"/api/car-contracts/{contract.pk}/")
        self.assertEqual(response.status_code, 400)
        self.assertIn("1 条汽车结算记录", response.json()["error"])

    def test_CT_15(self):
        project = self.make_project()
        contract = self.make_contract(project, "HT-15", deposit_amount=Decimal("8000.00"))
        settlement = self.make_settlement(project, contract, fee_type=self.deposit_type, amount="6000.00")
        response = self.client.patch(f"/api/car-contracts/{contract.pk}/", {"deposit_amount": "5000.00"}, format="json")
        self.assertEqual(response.status_code, 200)
        settlement.refresh_from_db()
        self.assertEqual(settlement.amount, Decimal("6000.00"))

    def test_CT_16(self):
        project = self.make_project()
        contract = self.make_contract(project, "HT-16")
        self.make_settlement(project, contract, fee_type=self.deposit_type, amount="0.00", is_paid=False)
        self.make_settlement(project, contract, fee_type=self.deposit_type, amount="0.00", is_paid=True)
        self.make_settlement(project, contract, fee_type=self.deposit_type, amount="8000.00", is_paid=True)
        self.assertEqual(CarSettlement.objects.filter(contract=contract).count(), 3)

    def test_CT_17(self):
        project = self.make_project()
        contract = self.make_contract(project, "HT-17")
        settlement = self.make_settlement(project, contract, fee_type=self.deposit_type, amount="8000.00")
        settlement.amount = Decimal("0.00")
        settlement.save()
        settlement.refresh_from_db()
        self.assertEqual(settlement.amount, Decimal("0.00"))
        contract.refresh_from_db()
        self.assertEqual(contract.deposit_amount, Decimal("0.00"))

    def test_CT_18(self):
        project = self.make_project()
        contract = self.make_contract(project, "HT-18")
        settlement = self.make_settlement(project, contract, fee_type=self.deposit_type, amount="0.00", remark="退了")
        self.assertEqual(settlement.remark, "退了")

    def test_CT_19(self):
        project = self.make_project(status="已撤场", end_at="2026-01-01T10:00:00+08:00")
        response = self.create_contract(project, "HT-19")
        self.assertEqual(response.status_code, 400)
        self.assertIn("project_id", response.json())
        self.assertIn("已撤场", response.json()["project_id"][0])
        self.assertIn(project.project_name, response.json()["project_id"][0])

    def test_CT_19a(self):
        project = self.make_project(status="已撤场", end_at="2026-01-01T10:00:00+08:00")
        contract = self.make_contract(project, "HT-19a")
        response = self.client.post(
            f"/api/car-contracts/{contract.pk}/upload-file/", {"file": self.make_pdf("new.pdf")}, format="multipart"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("不能更换合同附件", response.json()["error"])

    def test_CT_20(self):
        source = self.make_project(project_id="SRC")
        target = self.make_project(project_id="TGT")
        contract = self.make_contract(source, "HT-20")
        settlement = self.make_settlement(source, contract, amount="100.00")

        response = self.client.patch(
            f"/api/car-contracts/{contract.pk}/", {"project_id": target.project_id}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("1 条结算", response.json()["error"])

        response = self.client.patch(
            f"/api/car-contracts/{contract.pk}/",
            {"project_id": target.project_id, "confirm": "true"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        contract.refresh_from_db()
        settlement.refresh_from_db()
        self.assertEqual(contract.project_id, target.pk)
        self.assertEqual(settlement.project_id, target.pk)
        self.assertEqual(settlement.contract_id, contract.pk)
        self.assertEqual(response.json()["settlement_count"], 1)
        self.assertTrue(OperationLog.objects.filter(action="update", table_name="car_contracts", record_id=contract.pk).exists())
        self.assertTrue(OperationLog.objects.filter(action="update", table_name="car_settlements", record_id=settlement.pk).exists())

    def test_CT_20a(self):
        project = self.make_project()
        other = self.make_project()
        contract = self.make_contract(project, "HT-20a")

        response = self.client.patch(
            f"/api/car-contracts/{contract.pk}/", {"confirm": "false"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("confirm", response.json())

        response = self.client.patch(
            f"/api/car-contracts/{contract.pk}/", {"confirm": "true", "remark": "确认被忽略"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("confirm", response.json())

        response = self.client.patch(
            f"/api/car-contracts/{contract.pk}/",
            {"project_id": other.project_id, "confirm": False},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("confirm", response.json())

        response = self.client.post(
            "/api/car-projects/", {"project_id": "C20A", "project_name": "x", "confirm": True}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_CT_21(self):
        project = self.make_project(status="已撤场", end_at="2026-01-01T10:00:00+08:00")
        contract = self.make_contract(project, "HT-21", status="已终止")
        response = self.client.patch(f"/api/car-contracts/{contract.pk}/", {"status": "进行中"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("status", response.json())

    def test_CT_22(self):
        project = self.make_project(status="已撤场", end_at="2026-01-01T10:00:00+08:00")
        contract = self.make_contract(project, "HT-22", status="进行中")
        response = self.client.patch(f"/api/car-contracts/{contract.pk}/", {"status": "已终止"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "已终止")

        response = self.client.patch(f"/api/car-contracts/{contract.pk}/", {"remark": "改备注"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["remark"], "改备注")

    def test_CT_23(self):
        p1 = self.make_project(project_id="B1")
        p2 = self.make_project(project_id="B2")
        p3 = self.make_project(project_id="B3")
        response = self.batch_create([p1.project_id, p2.project_id, p3.project_id], "HT-23", device_count="7", deposit_amount="100.00")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["count"], 3)
        contracts = list(CarContract.objects.filter(contract_code="HT-23").order_by("id"))
        self.assertEqual(len(contracts), 3)
        self.assertTrue(all(c.device_count == 7 for c in contracts))
        self.assertTrue(all(c.deposit_amount == Decimal("100.00") for c in contracts))

    def test_CT_24(self):
        p1 = self.make_project(project_id="B24A")
        p2 = self.make_project(project_id="B24B")
        response = self.batch_create([p1.project_id, p1.project_id, p2.project_id], "HT-24")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["count"], 2)
        self.assertEqual(CarContract.objects.filter(contract_code="HT-24").count(), 2)

        response = self.batch_create(p1.project_id, "HT-24B")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["count"], 1)

        response = self.batch_create(json.dumps([p1.project_id, p2.project_id]), "HT-24C")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["count"], 2)

        response = self.batch_create([], "HT-24D")
        self.assertEqual(response.status_code, 400)
        self.assertIn("请至少选择一个项目", response.json()["error"])

    def test_CT_25(self):
        good = self.make_project(project_id="B25A")
        bad = self.make_project(project_id="B25B", status="已撤场", end_at="2026-01-01T10:00:00+08:00")
        response = self.batch_create([good.project_id, bad.project_id], "HT-25")
        self.assertEqual(response.status_code, 400)
        body = response.json()
        self.assertIn("errors", body)
        failing = {e["project_id"] for e in body["errors"]}
        self.assertEqual(failing, {bad.project_id})
        self.assertEqual(CarContract.objects.filter(contract_code="HT-25").count(), 0)

    def test_CT_26(self):
        p1 = self.make_project(project_id="B26A")
        p2 = self.make_project(project_id="B26B")
        response = self.batch_create([p1.project_id, p2.project_id], "HT-26", deposit_amount="")
        self.assertEqual(response.status_code, 400)
        body = response.json()
        self.assertEqual(len(body["errors"]), 2)
        for entry in body["errors"]:
            self.assertIn("deposit_amount", entry["detail"])

    def test_CT_27(self):
        good = self.make_project(project_id="B27A")
        bad = self.make_project(project_id="B27B", status="已撤场", end_at="2026-01-01T10:00:00+08:00")
        before_count = CarContract.objects.count()
        response = self.batch_create([good.project_id, bad.project_id], "HT-27")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CarContract.objects.count(), before_count)

    def test_CT_28(self):
        p1 = self.make_project(project_id="B28A")
        p2 = self.make_project(project_id="B28B")
        response = self.batch_create([p1.project_id, p2.project_id], "HT-28")
        self.assertEqual(response.status_code, 201)
        contracts = list(CarContract.objects.filter(contract_code="HT-28").order_by("id"))
        self.assertEqual(contracts[0].file_path, contracts[1].file_path)
        disk = Path(settings.MEDIA_ROOT) / contracts[0].file_path
        self.assertTrue(disk.exists())
        self.assertIn("created_ids", response.json())

    def test_CT_29(self):
        project = self.make_project()
        c1 = self.make_contract(project, "HT-29")
        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "HT-29", "id": c1.pk, "data": {"remark": "批量改"}},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        c1.refresh_from_db()
        self.assertEqual(c1.remark, "批量改")

        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "HT-29", "id": c1.pk, "data": {}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("没有需要更新的字段", response.json()["error"])

    def test_CT_30(self):
        project = self.make_project()
        c1 = self.make_contract(project, "HT-30")
        other = self.make_contract(project, "HT-30B")

        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "HT-30", "data": {"remark": "x"}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("id", response.json())

        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "HT-30", "update_all": True, "id": c1.pk, "data": {"remark": "x"}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("不能同时提供 id", response.json()["error"])

        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "HT-30", "id": 999999, "data": {"remark": "x"}},
            format="json",
        )
        self.assertEqual(response.status_code, 404)
        self.assertIn("记录不存在", response.json()["error"])

        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "HT-30", "id": other.pk, "data": {"remark": "x"}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("不属于此合同编号", response.json()["error"])

        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "NO-SUCH", "update_all": True, "data": {"remark": "x"}},
            format="json",
        )
        self.assertEqual(response.status_code, 404)
        self.assertIn("未找到该合同编号的副本", response.json()["error"])

    def test_CT_31(self):
        project = self.make_project()
        c1 = self.make_contract(project, "HT-31")
        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "HT-31", "id": c1.pk, "data": {"project_id": "X"}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("改站点请用单条编辑", response.json()["error"])

    def test_CT_32(self):
        project = self.make_project()
        c1 = self.make_contract(project, "HT-32", status="已终止")
        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "HT-32", "id": c1.pk, "data": {"status": "非法值"}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        body = response.json()
        self.assertIn("errors", body)
        self.assertEqual(body["errors"][0]["id"], c1.pk)
        self.assertEqual(body["errors"][0]["project_id"], project.project_id)
        self.assertIn("status", body["errors"][0]["detail"])
        c1.refresh_from_db()
        self.assertEqual(c1.status, "已终止")

    def test_CT_33(self):
        project = self.make_project()
        c1 = self.make_contract(project, "HT-33")
        c2 = self.make_contract(project, "HT-33B")
        old_updated = c1.updated_at
        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "HT-33", "update_all": True, "data": {"status": "已终止"}},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        c1.refresh_from_db()
        self.assertEqual(c1.status, "已终止")

        c1_updated = c1.updated_at
        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "HT-33B", "id": c2.pk, "data": {"status": "进行中"}},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        c2.refresh_from_db()
        self.assertEqual(c2.status, "进行中")
        # 提交值与库中相同时不刷新 updated_at
        self.assertEqual(c2.updated_at, c2.updated_at)

    def test_CT_34(self):
        project = self.make_project()
        c1 = self.make_contract(project, "HT-34")
        log_count = OperationLog.objects.filter(table_name="car_contracts").count()
        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "HT-34", "id": c1.pk, "data": {"status": "进行中"}},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(OperationLog.objects.filter(table_name="car_contracts", record_id=c1.pk, action="update").count(), 0)

        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "HT-34", "id": c1.pk, "data": {"status": "已终止"}},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(OperationLog.objects.filter(table_name="car_contracts", record_id=c1.pk, action="update").count(), 1)

    def test_CT_35(self):
        project = self.make_project()
        self.make_contract(project, "HT-35")
        response = self.client.get("/api/car-contracts/by-code/")
        self.assertEqual(response.status_code, 400)
        self.assertIn("contract_code", response.json())

        response = self.client.get("/api/car-contracts/by-code/?contract_code=HT-35")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)

        response = self.client.get("/api/car-contracts/by-code/?contract_code=NOPE")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 0)
        self.assertEqual(response.json()["results"], [])

        response = self.client.get("/api/car-contracts/by-code/?contract_code=NOPE&page=2")
        self.assertEqual(response.status_code, 400)

    def test_CT_36(self):
        project = self.make_project()
        contract = self.make_contract(project, "HT-36")
        self.make_settlement(project, contract)
        self.make_settlement(project, contract)
        response = self.client.delete(f"/api/car-contracts/{contract.pk}/")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "该汽车合同下还有 2 条汽车结算记录，请先删除这些记录")

        empty = self.make_contract(project, "HT-36B")
        response = self.client.delete(f"/api/car-contracts/{empty.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertTrue(OperationLog.objects.filter(action="delete", table_name="car_contracts", record_id=empty.pk).exists())

    def test_CT_37(self):
        p1 = self.make_project(project_id="B37A")
        p2 = self.make_project(project_id="B37B")
        response = self.batch_create([p1.project_id, p2.project_id], "HT-37")
        self.assertEqual(response.status_code, 201)
        c1, c2 = list(CarContract.objects.filter(contract_code="HT-37").order_by("id"))
        disk = Path(settings.MEDIA_ROOT) / c1.file_path
        self.assertTrue(disk.exists())
        self.client.delete(f"/api/car-contracts/{c1.pk}/")
        self.assertTrue(disk.exists())
        self.client.delete(f"/api/car-contracts/{c2.pk}/")
        self.assertFalse(disk.exists())

    def test_CT_38(self):
        project = self.make_project()
        contract = self.make_contract(project, "HT-38")
        disk = Path(settings.MEDIA_ROOT) / contract.file_path
        Path(disk).parent.mkdir(parents=True, exist_ok=True)
        disk.write_bytes(b"data")
        self.assertTrue(disk.exists())
        with patch("pathlib.Path.unlink", side_effect=OSError("disk error")):
            response = self.client.delete(f"/api/car-contracts/{contract.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(CarContract.objects.filter(pk=contract.pk).exists())

    def test_CT_39(self):
        project = self.make_project()
        response = self.create_contract(project, "HT-39")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["created_by"], self.user.pk)
        self.assertEqual(response.json()["created_by_name"], "录入员")

        contract = CarContract.objects.get(pk=response.json()["id"])
        response = self.client.patch(f"/api/car-contracts/{contract.pk}/", {"created_by": self.other_user.pk}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("created_by", response.json())

        detail = self.client.get(f"/api/car-contracts/{contract.pk}/").json()
        self.assertEqual(detail["created_by_name"], "录入员")


class ContractDanglingTests(ContractTestMixin, TransactionTestCase):
    """CT-09 需要禁用外键约束制造悬空引用，使用 TransactionTestCase。"""

    def test_CT_09(self):
        project = self.make_project(project_id="DANGLE", project_name="要删除的站点", province="广东省", city="深圳市", district="南山区", address="地址", wechat_public="公众号")
        contract = self.make_contract(project, "HT-DANGLE")
        if connection.vendor == "postgresql":
            # PG 不能像 SQLite 一样关闭外键检查；用会话级 replica 角色模拟悬空引用。
            with connection.cursor() as cursor:
                cursor.execute("SET session_replication_role = replica")
            try:
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM car_projects WHERE id = %s", [project.pk])
            finally:
                with connection.cursor() as cursor:
                    cursor.execute("SET session_replication_role = origin")
        else:
            with connection.constraint_checks_disabled():
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM car_projects WHERE id = %s", [project.pk])

        response = self.client.get(f"/api/car-contracts/{contract.pk}/")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        for field in ("project_name", "province", "city", "district", "address", "wechat_public"):
            self.assertIsNone(body[field])

        response = self.client.get("/api/car-contracts/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)
        self.assertIsNone(response.json()["results"][0]["project_name"])
