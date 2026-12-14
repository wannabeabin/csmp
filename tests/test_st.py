"""结算管理验收测试：每个函数对应一条 ST 需求编号。"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db.models import CharField
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from csmp.auth import issue_token
from csmp.models import (
    BusinessType,
    CarContract,
    CarProject,
    CarSettlement,
    User,
    UserProfile,
)


class SettlementTestMixin:
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user("st-user", "Pass#2026")
        UserProfile.objects.create(user=self.user, real_name="录入员")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")
        self.seq = 0
        self.settlement_type = BusinessType.objects.create(name="电费", scope="settlement", sort_order=1, is_active=True)
        self.service_type = BusinessType.objects.create(name="服务费", scope="settlement", sort_order=2, is_active=True)
        self.deposit_type = BusinessType.objects.create(name="押金", scope="settlement", sort_order=4, is_active=True)
        self.investment_type = BusinessType.objects.create(name="施工费", scope="investment", sort_order=1, is_active=True)
        self.contract_type = BusinessType.objects.create(name="项目合同", scope="contract", sort_order=1, is_active=True)

    def make_project(self, model=CarProject, **overrides):
        self.seq += 1
        values = {"project_id": f"ST-{self.seq:03d}", "project_name": f"站点{self.seq}"}
        values.update(overrides)
        return model.objects.create(**values)

    def make_contract(self, project, code="HT-001", model=CarContract, **overrides):
        values = {"project": project, "contract_code": code, "contract_type": self.contract_type}
        values.update(overrides)
        values.setdefault("file_name", "c.pdf")
        values.setdefault("file_path", f"contracts/fixture-{code}.pdf")
        values.setdefault("file_size", 4)
        values.setdefault("file_uploaded_at", timezone.now())
        return model.objects.create(**values)

    def make_settlement(self, project, contract=None, fee_type=None, amount="0.00", model=CarSettlement, **overrides):
        values = {
            "project": project,
            "contract": contract,
            "fee_type": fee_type or self.settlement_type,
            "period_start": date(2026, 1, 1),
            "period_end": date(2026, 12, 31),
            "amount": Decimal(amount),
        }
        values.update(overrides)
        return model.objects.create(**values)

    def create_payload(self, project, **overrides):
        data = {
            "project_id": project.project_id,
            "period_start": "2026-01-01",
            "period_end": "2026-01-31",
            "fee_type": str(self.settlement_type.pk),
        }
        data.update(overrides)
        return data

    def create_settlement(self, project, **overrides):
        return self.client.post("/api/car-settlements/", self.create_payload(project, **overrides), format="json")

    def full_put_payload(self, item):
        project = item.project
        contract = item.contract
        return {
            "project_id": project.project_id if project else None,
            "contract_code": contract.contract_code if contract else None,
            "period_start": item.period_start.isoformat(),
            "period_end": item.period_end.isoformat(),
            "fee_type": item.fee_type_id,
            "amount": str(item.amount),
            "payee_name": item.payee_name,
            "payee_bank_name": item.payee_bank_name,
            "payee_bank_account": item.payee_bank_account,
            "is_paid": item.is_paid,
            "paid_date": item.paid_date.isoformat() if item.paid_date else None,
            "payer_name": item.payer_name,
            "payer_bank_name": item.payer_bank_name,
            "payer_bank_account": item.payer_bank_account,
            "payment_method": item.payment_method,
            "payment_reference": item.payment_reference,
            "remark": item.remark,
        }


class SettlementTests(SettlementTestMixin, TestCase):
    def test_ST_01(self):
        project = self.make_project()
        resp = self.client.post(
            "/api/car-settlements/",
            {"project_id": project.project_id, "period_end": "2026-01-31", "fee_type": str(self.settlement_type.pk)},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("period_start", resp.json())

        resp = self.client.post(
            "/api/car-settlements/",
            {"project_id": project.project_id, "period_start": "2026-01-01", "fee_type": str(self.settlement_type.pk)},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("period_end", resp.json())

        resp = self.create_settlement(project, period_start="2026-06-01", period_end="2026-01-01")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("period_end", resp.json())

        resp = self.create_settlement(project)
        self.assertEqual(resp.status_code, 201)

    def test_ST_02(self):
        project = self.make_project()
        resp = self.create_settlement(project)
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["amount"], "0.00")
        pk = resp.json()["id"]

        resp = self.create_settlement(project, amount="-1.00")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("amount", resp.json())

        resp = self.create_settlement(project, amount=8000)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["amount"], ["金额请用字符串"])

        resp = self.create_settlement(project, amount="8000.001")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("amount", resp.json())

        resp = self.create_settlement(project, amount="8000.00")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["amount"], "8000.00")

        item = CarSettlement.objects.get(pk=pk)
        payload = self.full_put_payload(item)
        del payload["amount"]
        resp = self.client.put(f"/api/car-settlements/{pk}/", payload, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("amount", resp.json())

        resp = self.client.patch(f"/api/car-settlements/{pk}/", {"remark": "只改备注"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["amount"], "0.00")

        # 押金未付金额必须为 0（CT-11）
        resp = self.create_settlement(project, fee_type=str(self.deposit_type.pk), amount="8000.00")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("amount", resp.json())
        resp = self.create_settlement(project, fee_type=str(self.deposit_type.pk), amount="0.00")
        self.assertEqual(resp.status_code, 201)
        resp = self.create_settlement(
            project, fee_type=str(self.deposit_type.pk), amount="8000.00", is_paid="true", paid_date="2026-01-15"
        )
        self.assertEqual(resp.status_code, 201)

    def test_ST_03(self):
        project = self.make_project()
        self.assertEqual(self.create_settlement(project).status_code, 201)
        self.assertEqual(self.create_settlement(project).status_code, 201)
        self.assertEqual(self.create_settlement(project).status_code, 201)
        self.assertEqual(CarSettlement.objects.count(), 3)
        self.assertEqual(len(CarSettlement._meta.constraints), 0)

    def test_ST_04(self):
        project = self.make_project()
        resp = self.client.post(
            "/api/car-settlements/",
            {"project_id": project.project_id, "period_start": "2026-01-01", "period_end": "2026-01-31"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["fee_type"], ["请选择费用类型"])

        resp = self.create_settlement(project, fee_type="999999")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["fee_type"], ["类型不存在，请先在类型字典中创建"])

    def test_ST_05(self):
        project = self.make_project()
        resp = self.create_settlement(project, fee_type=str(self.investment_type.pk))
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["fee_type"], ["该类型不适用于结算"])

    def test_ST_06(self):
        project = self.make_project()
        disabled = BusinessType.objects.create(name="停用费", scope="settlement", is_active=False)
        resp = self.create_settlement(project, fee_type=str(disabled.pk))
        self.assertEqual(resp.status_code, 400)
        self.assertIn("该类型已停用", resp.json()["fee_type"][0])

    def test_ST_07(self):
        project = self.make_project()
        resp = self.create_settlement(project)
        self.assertEqual(resp.status_code, 201)
        pk = resp.json()["id"]

        self.settlement_type.is_active = False
        self.settlement_type.save()

        resp = self.client.patch(f"/api/car-settlements/{pk}/", {"remark": "补录"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["remark"], "补录")

        item = CarSettlement.objects.get(pk=pk)
        payload = self.full_put_payload(item)
        payload["remark"] = "再改"
        resp = self.client.put(f"/api/car-settlements/{pk}/", payload, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["remark"], "再改")

    def test_ST_08(self):
        project = self.make_project()
        BusinessType.objects.filter(scope="settlement").delete()
        resp = self.create_settlement(project, fee_type=str(self.investment_type.pk))
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(
            resp.json()["fee_type"],
            ["还没有可用的结算费用类型，请先在类型字典中新增（适用范围选结算）"],
        )

    def test_ST_09(self):
        project = self.make_project()
        resp = self.create_settlement(
            project,
            payee_name="甲方", payee_bank_name="工行", payee_bank_account="6222",
            payer_name="乙方", payer_bank_name="建行", payer_bank_account="6333",
        )
        self.assertEqual(resp.status_code, 201)
        pk = resp.json()["id"]

        resp = self.client.patch(f"/api/car-settlements/{pk}/", {"payee_bank_account": "NEW-ACC"}, format="json")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["payee_bank_account"], "NEW-ACC")
        self.assertEqual(body["payee_name"], "甲方")
        self.assertEqual(body["payee_bank_name"], "工行")

        resp = self.client.patch(f"/api/car-settlements/{pk}/", {"payee_name": None}, format="json")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertIsNone(body["payee_name"])
        self.assertEqual(body["payee_bank_name"], "工行")

    def test_ST_10(self):
        project = self.make_project()
        resp = self.create_settlement(project, payee_name="甲方")
        self.assertEqual(resp.status_code, 201)
        body = resp.json()
        self.assertNotIn("payee_partner", body)
        self.assertNotIn("payer_account_tail", body)
        self.assertIsInstance(CarSettlement._meta.get_field("payee_name"), CharField)

    def test_ST_11(self):
        project = self.make_project()
        resp = self.create_settlement(project, payee_bank_account="6222 0202-ABC-def")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["payee_bank_account"], "6222 0202-ABC-def")

    def test_ST_12(self):
        project = self.make_project()
        resp = self.create_settlement(project, payment_method="微信", payment_reference="WX-12345")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["payment_method"], "微信")
        self.assertEqual(resp.json()["payment_reference"], "WX-12345")

    def test_ST_13(self):
        project = self.make_project()
        resp = self.create_settlement(project)
        self.assertEqual(resp.status_code, 201)
        self.assertFalse(resp.json()["is_paid"])
        self.assertIsNone(resp.json()["paid_date"])

        resp = self.create_settlement(project, is_paid="true")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("paid_date", resp.json())

        resp = self.create_settlement(project, is_paid="true", paid_date="2026-01-15")
        self.assertEqual(resp.status_code, 201)
        self.assertTrue(resp.json()["is_paid"])
        self.assertEqual(resp.json()["paid_date"], "2026-01-15")

        resp = self.create_settlement(project, is_paid="false", paid_date="2026-01-15")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("paid_date", resp.json())

    def test_ST_14(self):
        project = self.make_project()
        resp = self.create_settlement(project)
        self.assertEqual(resp.status_code, 201)
        self.assertIsNone(resp.json()["contract_code"])

        resp = self.create_settlement(project, fee_type=str(self.deposit_type.pk))
        self.assertEqual(resp.status_code, 201)
        self.assertIsNone(resp.json()["contract_code"])

        self.make_contract(project, "HT-14")
        resp = self.create_settlement(project, contract_code="HT-14")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["contract_code"], "HT-14")

    def test_ST_15(self):
        p1 = self.make_project(project_id="CAR-A")
        p2 = self.make_project(project_id="CAR-B")
        c1 = self.make_contract(p1, "HT-SHARED")
        c2 = self.make_contract(p2, "HT-SHARED")

        resp = self.create_settlement(p1, contract_code="HT-SHARED")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(CarSettlement.objects.get(pk=resp.json()["id"]).contract_id, c1.pk)

        resp = self.create_settlement(p2, contract_code="HT-SHARED")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(CarSettlement.objects.get(pk=resp.json()["id"]).contract_id, c2.pk)

    def test_ST_16(self):
        p1 = self.make_project(project_id="CAR-A")
        p2 = self.make_project(project_id="CAR-B")
        self.make_contract(p2, "HT-ONLY-P2")

        resp = self.create_settlement(p1, contract_code="HT-ONLY-P2")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["contract_code"], ["合同 HT-ONLY-P2 不属于所选项目，请检查站点与合同编号"])

        resp = self.create_settlement(p1, contract_code="NO-SUCH")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["contract_code"], ["合同不存在"])

    def test_ST_17(self):
        project = self.make_project()
        self.make_contract(project, "HT-17")
        resp = self.create_settlement(project, contract_code="HT-17")
        self.assertEqual(resp.status_code, 201)
        pk = resp.json()["id"]

        resp = self.client.patch(f"/api/car-settlements/{pk}/", {"remark": "改备注"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["contract_code"], "HT-17")

        resp = self.client.patch(f"/api/car-settlements/{pk}/", {"contract_code": None}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(resp.json()["contract_code"])
        self.assertIsNone(CarSettlement.objects.get(pk=pk).contract_id)

        resp = self.client.patch(f"/api/car-settlements/{pk}/", {"contract_code": "HT-17"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["contract_code"], "HT-17")

        item = CarSettlement.objects.get(pk=pk)
        payload = self.full_put_payload(item)
        del payload["contract_code"]
        resp = self.client.put(f"/api/car-settlements/{pk}/", payload, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("contract_code", resp.json())

    def test_ST_17a(self):
        withdrawn = self.make_project(status="已撤场", end_at=timezone.now())
        resp = self.create_settlement(withdrawn)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("project_id", resp.json())
        self.assertIn("已撤场", resp.json()["project_id"][0])
        self.assertIn(withdrawn.project_name, resp.json()["project_id"][0])
        self.assertIn("不能新增结算", resp.json()["project_id"][0])

        op = self.make_project(project_id="OP-1")
        st = self.make_settlement(withdrawn)
        resp = self.client.patch(f"/api/car-settlements/{st.pk}/", {"project_id": op.project_id}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("不能迁出结算", resp.json()["project_id"][0])

        st2 = self.make_settlement(op)
        resp = self.client.patch(f"/api/car-settlements/{st2.pk}/", {"project_id": withdrawn.project_id}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("不能迁入结算", resp.json()["project_id"][0])

        resp = self.client.patch(f"/api/car-settlements/{st.pk}/", {"remark": "改备注"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["remark"], "改备注")

        # 带合同的结算迁到另一个运营中项目：未重新指定合同时必须 400（ST-16）。
        move_target = self.make_project(project_id="OP-MOVE")
        move_contract = self.make_contract(op, "HT-MOVE")
        move_settlement = self.make_settlement(op, contract=move_contract)
        resp = self.client.patch(
            f"/api/car-settlements/{move_settlement.pk}/",
            {"project_id": move_target.project_id},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("contract_code", resp.json())

    def test_ST_18(self):
        project = self.make_project()
        self.make_contract(project, "HT-TERMINATED", status="已终止")
        resp = self.create_settlement(project, contract_code="HT-TERMINATED")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["contract_code"], "HT-TERMINATED")

    def test_ST_19(self):
        p1 = self.make_project(project_id="ORD-1")
        p2 = self.make_project(project_id="ORD-2")
        s1 = self.make_settlement(p1, fee_type=self.settlement_type, period_end=date(2026, 3, 31), amount="100.00")
        s2 = self.make_settlement(
            p1, fee_type=self.service_type, period_end=date(2026, 1, 31), amount="200.00",
            is_paid=True, paid_date=date(2026, 2, 1),
        )
        s3 = self.make_settlement(p2, fee_type=self.settlement_type, period_end=date(2026, 2, 28), amount="300.00")

        resp = self.client.get("/api/car-settlements/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([r["id"] for r in resp.json()["results"]], [s1.pk, s3.pk, s2.pk])

        resp = self.client.get(f"/api/car-settlements/?fee_type={self.settlement_type.pk}")
        self.assertEqual(resp.json()["count"], 2)

        resp = self.client.get("/api/car-settlements/?is_paid=true")
        self.assertEqual(resp.json()["count"], 1)
        self.assertEqual(resp.json()["results"][0]["id"], s2.pk)

        resp = self.client.get(f"/api/car-settlements/?project_id={p1.project_id}")
        self.assertEqual(resp.json()["count"], 2)

    def test_ST_20(self):
        project = self.make_project()
        jan = self.make_settlement(project, period_start=date(2026, 1, 1), period_end=date(2026, 1, 31), amount="100.00")
        feb = self.make_settlement(project, period_start=date(2026, 2, 1), period_end=date(2026, 2, 28), amount="200.00")
        mar = self.make_settlement(project, period_start=date(2026, 3, 1), period_end=date(2026, 3, 31), amount="300.00")
        cross = self.make_settlement(project, period_start=date(2026, 1, 15), period_end=date(2026, 3, 15), amount="400.00")

        resp = self.client.get("/api/car-settlements/?period_start=2026-02-01")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {feb.pk, mar.pk, cross.pk})

        resp = self.client.get("/api/car-settlements/?period_end=2026-02-28")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {jan.pk, feb.pk, cross.pk})

        resp = self.client.get("/api/car-settlements/?period_start=2026-02-01&period_end=2026-02-28")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {feb.pk, cross.pk})

    def test_ST_21(self):
        project = self.make_project()
        self.make_settlement(project, amount="100.00", is_paid=False)
        self.make_settlement(project, amount="200.00", is_paid=True, paid_date=date(2026, 1, 15))
        self.make_settlement(project, amount="50.00", is_paid=True, paid_date=date(2026, 1, 20))

        resp = self.client.get("/api/car-settlements/")
        body = resp.json()
        summary = body["summary"]
        self.assertEqual(summary["count"], 3)
        self.assertEqual(summary["total_amount"], "350.00")
        self.assertEqual(summary["paid_amount"], "250.00")
        self.assertEqual(summary["unpaid_amount"], "100.00")
        self.assertEqual(body["count"], summary["count"])
        self.assertEqual(
            Decimal(summary["paid_amount"]) + Decimal(summary["unpaid_amount"]),
            Decimal(summary["total_amount"]),
        )

        resp = self.client.get("/api/car-settlements/?project_id=NO-SUCH")
        self.assertEqual(
            resp.json()["summary"],
            {"count": 0, "total_amount": "0.00", "paid_amount": "0.00", "unpaid_amount": "0.00"},
        )

        resp = self.client.get("/api/car-settlements/?is_paid=true")
        s = resp.json()["summary"]
        self.assertEqual(s["count"], 2)
        self.assertEqual(s["paid_amount"], "250.00")
        self.assertEqual(s["unpaid_amount"], "0.00")
