"""项目投入验收测试：每个函数对应一条 IV 需求编号。

17 条需求 = IV-01 ~ IV-14 + IV-14a / IV-14b / IV-14c，
与 spec/requirements.csv 的 test_name 列一一对应（覆盖门禁按该列比对）。
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import FieldDoesNotExist
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from csmp.auth import issue_token
from csmp.models import (
    BikeProject,
    BusinessType,
    CarProject,
    CarProjectInvestment,
    OperationLog,
    User,
    UserProfile,
)

CAR_LIST = "/api/car-investments/"
BIKE_LIST = "/api/bike-investments/"


class InvestmentTestMixin:
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user("iv-user", "Pass#2026")
        UserProfile.objects.create(user=self.user, real_name="投入录入")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")
        self.seq = 0
        self.build_type = BusinessType.objects.create(
            name="施工费", scope="investment", sort_order=1, is_active=True
        )
        self.device_type = BusinessType.objects.create(
            name="设备采购", scope="investment", sort_order=2, is_active=True
        )
        self.disabled_type = BusinessType.objects.create(
            name="停用投入", scope="investment", sort_order=9, is_active=False
        )
        self.settlement_type = BusinessType.objects.create(
            name="电费", scope="settlement", sort_order=1, is_active=True
        )

    def make_project(self, model=CarProject, **overrides):
        self.seq += 1
        values = {"project_id": f"IV-{self.seq:03d}", "project_name": f"小区{self.seq}"}
        values.update(overrides)
        return model.objects.create(**values)

    def make_investment(self, project, investment_type=None, amount="0.00", **overrides):
        values = {
            "project": project,
            "investment_type": investment_type or self.build_type,
            "amount": Decimal(amount),
        }
        values.update(overrides)
        return CarProjectInvestment.objects.create(**values)

    def create_payload(self, project, **overrides):
        data = {
            "project_id": project.project_id,
            "investment_type": str(self.build_type.pk),
        }
        data.update(overrides)
        return data

    def create_investment(self, project, **overrides):
        return self.client.post(CAR_LIST, self.create_payload(project, **overrides), format="json")

    def full_put_payload(self, item):
        return {
            "project_id": item.project.project_id,
            "investment_type": item.investment_type_id,
            "amount": str(item.amount),
            "paid_date": item.paid_date.isoformat() if item.paid_date else None,
            "payee_name": item.payee_name,
            "payee_bank_name": item.payee_bank_name,
            "payee_bank_account": item.payee_bank_account,
            "payer_name": item.payer_name,
            "payer_bank_name": item.payer_bank_name,
            "payer_bank_account": item.payer_bank_account,
            "payment_method": item.payment_method,
            "payment_reference": item.payment_reference,
            "remark": item.remark,
        }


class InvestmentTests(InvestmentTestMixin, TestCase):
    def test_IV_01(self):
        """project_id 必填、必须存在于同线项目表。"""
        project = self.make_project()

        resp = self.client.post(CAR_LIST, {"investment_type": str(self.build_type.pk)}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["project_id"], ["该字段必填"])

        resp = self.create_investment(project, project_id="NO-SUCH")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["project_id"], ["项目不存在，请先在项目表中创建该项目"])

        resp = self.create_investment(project, project_id="null")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["project_id"], ["必须是合法字符串"])

        resp = self.create_investment(project)
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["project_id"], project.project_id)

        # 两条线物理隔离：单车接口不认汽车项目（GL-01）。
        resp = self.client.post(
            BIKE_LIST,
            {"project_id": project.project_id, "investment_type": str(self.build_type.pk)},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("project_id", resp.json())

        bike_project = self.make_project(model=BikeProject)
        resp = self.client.post(
            BIKE_LIST,
            {"project_id": bike_project.project_id, "investment_type": str(self.build_type.pk)},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["project_id"], bike_project.project_id)

    def test_IV_02(self):
        """investment_type 必填、存在且 scope=investment；与结算费用不串台。"""
        project = self.make_project()

        resp = self.client.post(CAR_LIST, {"project_id": project.project_id}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["investment_type"], ["请选择投入类型"])

        resp = self.create_investment(project, investment_type="999999")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["investment_type"], ["类型不存在，请先在类型字典中创建"])

        resp = self.create_investment(project, investment_type=str(self.settlement_type.pk))
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["investment_type"], ["该类型不适用于投入"])

        resp = self.create_investment(project, investment_type=str(self.build_type.pk))
        self.assertEqual(resp.status_code, 201)
        body = resp.json()
        self.assertEqual(body["investment_type"], self.build_type.pk)
        self.assertEqual(body["investment_type_name"], "施工费")

        # 反向：结算接口不得接受投入类型。
        resp = self.client.post(
            "/api/car-settlements/",
            {
                "project_id": project.project_id,
                "period_start": "2026-01-01",
                "period_end": "2026-01-31",
                "fee_type": str(self.build_type.pk),
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["fee_type"], ["该类型不适用于结算"])

    def test_IV_03(self):
        """新建/更换类型必须启用；编辑保留原类型时停用也放行。"""
        project = self.make_project()

        resp = self.create_investment(project, investment_type=str(self.disabled_type.pk))
        self.assertEqual(resp.status_code, 400)
        self.assertIn("该类型已停用", resp.json()["investment_type"][0])

        resp = self.create_investment(project)
        self.assertEqual(resp.status_code, 201)
        pk = resp.json()["id"]

        # 原类型停用后：保留原类型的 PATCH / PUT 仍可编辑。
        self.build_type.is_active = False
        self.build_type.save()

        resp = self.client.patch(f"{CAR_LIST}{pk}/", {"remark": "停用后补录"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["remark"], "停用后补录")

        item = CarProjectInvestment.objects.get(pk=pk)
        payload = self.full_put_payload(item)
        payload["amount"] = "123.45"
        resp = self.client.put(f"{CAR_LIST}{pk}/", payload, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["amount"], "123.45")

        # 更换到一个停用类型 → 拒绝；更换到启用类型 → 放行。
        resp = self.client.patch(
            f"{CAR_LIST}{pk}/", {"investment_type": self.disabled_type.pk}, format="json"
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("该类型已停用", resp.json()["investment_type"][0])

        resp = self.client.patch(f"{CAR_LIST}{pk}/", {"investment_type": self.device_type.pk}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["investment_type_name"], "设备采购")

    def test_IV_04(self):
        """字典中没有投入类型时给出指路提示。"""
        project = self.make_project()
        BusinessType.objects.filter(scope="investment").delete()

        resp = self.create_investment(project, investment_type=str(self.settlement_type.pk))
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(
            resp.json()["investment_type"],
            ["还没有可用的投入类型，请先在类型字典中新增（适用范围选投入）"],
        )

    def test_IV_05(self):
        """amount 非负 Decimal 字符串，缺省 0；负数与非法格式 400。"""
        project = self.make_project()

        resp = self.create_investment(project)
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["amount"], "0.00")
        pk = resp.json()["id"]

        resp = self.create_investment(project, amount="-1.00")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["amount"], ["金额不能为负数"])

        resp = self.create_investment(project, amount=8000)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["amount"], ["金额请用字符串"])

        resp = self.create_investment(project, amount="8000.001")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["amount"], ["金额最多两位小数"])

        resp = self.create_investment(project, amount="12345678901")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["amount"], ["金额超出范围"])

        resp = self.create_investment(project, amount="")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["amount"], ["该字段不能为空，请给出值或省略"])

        resp = self.create_investment(project, amount="8000.5")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["amount"], "8000.50")

        resp = self.create_investment(project, amount="9999999999.99")
        self.assertEqual(resp.status_code, 201)

        # PUT 漏传 amount → 400，不得静默置 0（AP-07b、E-16）。
        item = CarProjectInvestment.objects.get(pk=pk)
        payload = self.full_put_payload(item)
        del payload["amount"]
        resp = self.client.put(f"{CAR_LIST}{pk}/", payload, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("amount", resp.json())

        resp = self.client.patch(f"{CAR_LIST}{pk}/", {"remark": "只改备注"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["amount"], "0.00")

    def test_IV_06(self):
        """paid_date 可空，仅用于现金流与对账。"""
        project = self.make_project()

        resp = self.create_investment(project)
        self.assertEqual(resp.status_code, 201)
        self.assertIsNone(resp.json()["paid_date"])
        pk = resp.json()["id"]

        resp = self.create_investment(project, paid_date="2026-03-05")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["paid_date"], "2026-03-05")

        resp = self.create_investment(project, paid_date="2026-13-01")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["paid_date"], ["日期格式不正确"])

        # 清空：显式 null 与空串都落 NULL（AP-11）。
        resp = self.client.patch(f"{CAR_LIST}{pk}/", {"paid_date": None}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(resp.json()["paid_date"])

        resp = self.client.patch(f"{CAR_LIST}{pk}/", {"paid_date": "2026-04-09"}, format="json")
        self.assertEqual(resp.json()["paid_date"], "2026-04-09")
        resp = self.client.patch(f"{CAR_LIST}{pk}/", {"paid_date": ""}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(resp.json()["paid_date"])

    def test_IV_07(self):
        """回本分析起点是项目 built_at，不是 paid_date；本期不提供回本接口。"""
        project = self.make_project(built_at=timezone.now() - timedelta(days=400))
        resp = self.create_investment(project, paid_date="2020-01-01", amount="100.00")
        self.assertEqual(resp.status_code, 201)
        body = resp.json()

        # 响应里不得出现任何由 paid_date 派生的回本/回收期字段。
        for key in body:
            self.assertNotIn("payback", key.lower())
            self.assertNotIn("recover", key.lower())
        self.assertNotIn("payback_period", body)
        self.assertNotIn("recovery_period", body)

        # 本期不提供回本/回收期接口，任何这类路径都是 404（AP-03a）。
        for path in (
            f"{CAR_LIST}payback/",
            f"{CAR_LIST}payback-period/",
            f"{CAR_LIST}recovery-period/",
            f"{CAR_LIST}1/payback/",
        ):
            self.assertEqual(self.client.get(path).status_code, 404)

    def test_IV_08(self):
        """收付方六列全部可空、彼此独立、纯文本，规则与结算一致。"""
        project = self.make_project()

        resp = self.create_investment(
            project,
            payee_name="甲方",
            payee_bank_name="工行",
            payee_bank_account="6222",
            payer_name="乙方",
            payer_bank_name="建行",
            payer_bank_account="6333",
        )
        self.assertEqual(resp.status_code, 201)
        pk = resp.json()["id"]

        # 只改账号，名称与开户行不受影响。
        resp = self.client.patch(f"{CAR_LIST}{pk}/", {"payee_bank_account": "NEW-ACC"}, format="json")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["payee_bank_account"], "NEW-ACC")
        self.assertEqual(body["payee_name"], "甲方")
        self.assertEqual(body["payee_bank_name"], "工行")

        # 只清空名称，其余三列保持。
        resp = self.client.patch(f"{CAR_LIST}{pk}/", {"payee_name": None}, format="json")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertIsNone(body["payee_name"])
        self.assertEqual(body["payee_bank_name"], "工行")
        self.assertEqual(body["payer_name"], "乙方")

        # 只填付款方也合法。
        resp = self.create_investment(project, payer_name="只填付款方")
        self.assertEqual(resp.status_code, 201)
        body = resp.json()
        self.assertEqual(body["payer_name"], "只填付款方")
        self.assertIsNone(body["payee_name"])

        # 纯文本快照：格式不校验，空格/横线/字母原样保留。
        resp = self.create_investment(project, payee_bank_account="6222 0202-ABC-def")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["payee_bank_account"], "6222 0202-ABC-def")

        # 长度上限与结算一致。
        resp = self.create_investment(project, payee_bank_account="6" * 51)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["payee_bank_account"], ["最长 50 字"])
        resp = self.create_investment(project, payer_name="名" * 201)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["payer_name"], ["最长 200 字"])

        # 空串落 NULL，不存空串（E-06）。
        resp = self.create_investment(project, payee_bank_name="")
        self.assertEqual(resp.status_code, 201)
        self.assertIsNone(resp.json()["payee_bank_name"])

    def test_IV_09(self):
        """created_by 创建时写入当前用户，之后只读；列表返回 created_by_name。

        顺带覆盖任务卡的通用契约：审计 create/update/delete，无变化不写，
        changes 用小区ID/类型名称/金额等业务值。
        """
        project = self.make_project()

        resp = self.create_investment(project)
        self.assertEqual(resp.status_code, 201)
        pk = resp.json()["id"]
        self.assertEqual(resp.json()["created_by"], self.user.pk)
        self.assertEqual(resp.json()["created_by_name"], "投入录入")

        resp = self.create_investment(project, created_by=self.user.pk)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["created_by"], ["只读字段"])

        resp = self.create_investment(project, created_by_name="别人")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["created_by_name"], ["只读字段"])

        resp = self.client.get(CAR_LIST)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["results"][0]["created_by_name"], "投入录入")

        other = User.objects.create_user("iv-other", "Pass#2026")
        resp = self.client.patch(f"{CAR_LIST}{pk}/", {"created_by": other.pk}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["created_by"], ["只读字段"])

        resp = self.client.patch(f"{CAR_LIST}{pk}/", {"remark": "改备注"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["created_by"], self.user.pk)
        self.assertEqual(CarProjectInvestment.objects.get(pk=pk).created_by_id, self.user.pk)

        # 审计：create 一条，changes 用业务值而不是外键 id。
        create_log = OperationLog.objects.get(
            action="create", table_name="car_project_investments", record_id=pk
        )
        create_changes = json.loads(create_log.changes)
        self.assertEqual(create_log.record_desc, f"{project.project_name} - 施工费")
        self.assertEqual(create_changes["project_id"], {"old": None, "new": project.project_id})
        self.assertEqual(create_changes["investment_type"], {"old": None, "new": "施工费"})
        self.assertEqual(create_changes["amount"], {"old": None, "new": "0.00"})

        # PUT 全量提交但值都没变 → 不写 update 日志。
        update_count = OperationLog.objects.filter(action="update", record_id=pk).count()
        payload = self.full_put_payload(CarProjectInvestment.objects.get(pk=pk))
        resp = self.client.put(f"{CAR_LIST}{pk}/", payload, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(OperationLog.objects.filter(action="update", record_id=pk).count(), update_count)

        # 真实修改 → 一条 update，changes 仍是业务值。
        resp = self.client.patch(f"{CAR_LIST}{pk}/", {"amount": "88.80"}, format="json")
        self.assertEqual(resp.status_code, 200)
        update_log = OperationLog.objects.filter(action="update", record_id=pk).latest("id")
        self.assertEqual(json.loads(update_log.changes)["amount"], {"old": "0.00", "new": "88.80"})
        self.assertEqual(update_log.record_desc, f"{project.project_name} - 施工费")

        # 删除留 delete 日志，旧值用业务值。
        resp = self.client.delete(f"{CAR_LIST}{pk}/")
        self.assertEqual(resp.status_code, 204)
        delete_log = OperationLog.objects.get(action="delete", record_id=pk)
        self.assertEqual(json.loads(delete_log.changes)["project_id"]["old"], project.project_id)
        self.assertEqual(delete_log.table_name, "car_project_investments")

    def test_IV_10(self):
        """默认 paid_date 降序、created_at 降序；筛选、搜索、排序按 AP-17。"""
        p1 = self.make_project(project_id="ORD-1", project_name="东部小区")
        p2 = self.make_project(project_id="ORD-2", project_name="西部小区")
        mar = self.make_investment(p1, amount="100.00", paid_date=date(2026, 3, 1), payment_reference="WX-AAA")
        jan = self.make_investment(
            p1, investment_type=self.device_type, amount="200.00", paid_date=date(2026, 1, 15)
        )
        nodate = self.make_investment(p2, amount="300.00", remark="未付款待对账")
        feb = self.make_investment(p2, amount="400.00", paid_date=date(2026, 2, 10))

        resp = self.client.get(CAR_LIST)
        self.assertEqual(resp.status_code, 200)
        # paid_date 降序，未填日期的排最后（nulls_last）；id 升序兜底。
        self.assertEqual([r["id"] for r in resp.json()["results"]], [mar.pk, feb.pk, jan.pk, nodate.pk])

        # 同一 paid_date 时按 created_at 降序。
        same_a = self.make_investment(p1, amount="10.00", paid_date=date(2026, 5, 1))
        same_b = self.make_investment(p1, amount="20.00", paid_date=date(2026, 5, 1))
        CarProjectInvestment.objects.filter(pk=same_a.pk).update(
            created_at=timezone.now() - timedelta(days=2)
        )
        resp = self.client.get(CAR_LIST)
        ids = [r["id"] for r in resp.json()["results"]]
        self.assertLess(ids.index(same_b.pk), ids.index(same_a.pk))

        resp = self.client.get(f"{CAR_LIST}?investment_type={self.device_type.pk}")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {jan.pk})

        resp = self.client.get(f"{CAR_LIST}?project_id={p2.project_id}")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {nodate.pk, feb.pk})

        # 闭区间：两端都含（AP-17）。
        resp = self.client.get(f"{CAR_LIST}?paid_date_from=2026-02-10")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {mar.pk, feb.pk, same_a.pk, same_b.pk})
        resp = self.client.get(f"{CAR_LIST}?paid_date_to=2026-02-10")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {jan.pk, feb.pk})
        resp = self.client.get(f"{CAR_LIST}?paid_date_from=2026-02-01&paid_date_to=2026-02-28")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {feb.pk})

        resp = self.client.get(f"{CAR_LIST}?paid_date_from=2026-02-30")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("paid_date_from", resp.json())

        # 搜索覆盖小区名称/ID、备注、付款流水号。
        resp = self.client.get(f"{CAR_LIST}?search=东部")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {mar.pk, jan.pk, same_a.pk, same_b.pk})
        resp = self.client.get(f"{CAR_LIST}?search={p2.project_id}")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {nodate.pk, feb.pk})
        resp = self.client.get(f"{CAR_LIST}?search=待对账")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {nodate.pk})
        resp = self.client.get(f"{CAR_LIST}?search=WX-AAA")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {mar.pk})

        resp = self.client.get(f"{CAR_LIST}?ordering=amount")
        amounts = [Decimal(r["amount"]) for r in resp.json()["results"]]
        self.assertEqual(amounts, sorted(amounts))
        resp = self.client.get(f"{CAR_LIST}?ordering=-amount")
        amounts = [Decimal(r["amount"]) for r in resp.json()["results"]]
        self.assertEqual(amounts, sorted(amounts, reverse=True))

        resp = self.client.get(f"{CAR_LIST}?ordering=remark")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["ordering"], ["非法排序字段"])

    def test_IV_11(self):
        """summary 只含 count 与 total_amount，按筛选后全量、Decimal 相加。"""
        project = self.make_project()
        self.make_investment(project, amount="0.10")
        self.make_investment(project, amount="0.20")
        self.make_investment(project, investment_type=self.device_type, amount="100.05")

        resp = self.client.get(CAR_LIST)
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        summary = body["summary"]
        self.assertEqual(set(summary.keys()), {"count", "total_amount"})
        self.assertEqual(summary["count"], 3)
        self.assertEqual(summary["total_amount"], "100.35")
        self.assertEqual(body["count"], summary["count"])

        # 分页不影响合计口径（GL-10）。
        resp = self.client.get(f"{CAR_LIST}?page_size=1")
        body = resp.json()
        self.assertEqual(len(body["results"]), 1)
        self.assertEqual(body["summary"], {"count": 3, "total_amount": "100.35"})

        # 随筛选变化。
        resp = self.client.get(f"{CAR_LIST}?investment_type={self.device_type.pk}")
        self.assertEqual(resp.json()["summary"], {"count": 1, "total_amount": "100.05"})

        resp = self.client.get(f"{CAR_LIST}?project_id=NO-SUCH")
        self.assertEqual(resp.json()["summary"], {"count": 0, "total_amount": "0.00"})

    def test_IV_12(self):
        """投入没有 is_paid，也没有结算周期；三个名字不得出现在参数、字段与响应里。"""
        project = self.make_project()

        for query in ("is_paid=true", "period_start=2026-01-01", "period_end=2026-01-31"):
            resp = self.client.get(f"{CAR_LIST}?{query}")
            self.assertEqual(resp.status_code, 400)
            self.assertIn(query.split("=")[0], resp.json())

        for field, value in (
            ("is_paid", True),
            ("period_start", "2026-01-01"),
            ("period_end", "2026-01-31"),
        ):
            resp = self.create_investment(project, **{field: value})
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(resp.json()[field], ["未知字段"])

        resp = self.create_investment(project)
        self.assertEqual(resp.status_code, 201)
        body = resp.json()
        for field in ("is_paid", "period_start", "period_end"):
            self.assertNotIn(field, body)
        pk = body["id"]

        payload = self.full_put_payload(CarProjectInvestment.objects.get(pk=pk))
        payload["is_paid"] = True
        resp = self.client.put(f"{CAR_LIST}{pk}/", payload, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["is_paid"], ["未知字段"])

        # 模型层同样不得有这三列。
        field_names = {field.name for field in CarProjectInvestment._meta.get_fields()}
        for field in ("is_paid", "period_start", "period_end"):
            self.assertNotIn(field, field_names)

    def test_IV_13(self):
        """撤场闸门：新建 400；迁入、迁出 400；保留原项目仍可编辑。"""
        withdrawn = self.make_project(
            project_id="IV-WD", project_name="已撤小区", status="已撤场", end_at=timezone.now()
        )
        operating = self.make_project(project_id="IV-OP")

        resp = self.create_investment(withdrawn)
        self.assertEqual(resp.status_code, 400)
        message = resp.json()["project_id"][0]
        self.assertIn("已撤场", message)
        self.assertIn("已撤小区", message)
        self.assertIn("不能新增投入", message)

        # 保留在原撤场项目下的历史记录仍可编辑。
        historical = self.make_investment(withdrawn)
        resp = self.client.patch(f"{CAR_LIST}{historical.pk}/", {"remark": "撤场后补录备注"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["remark"], "撤场后补录备注")

        payload = self.full_put_payload(CarProjectInvestment.objects.get(pk=historical.pk))
        payload["amount"] = "66.60"
        resp = self.client.put(f"{CAR_LIST}{historical.pk}/", payload, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["amount"], "66.60")

        # 迁出：源已撤场 → 400。
        resp = self.client.patch(
            f"{CAR_LIST}{historical.pk}/", {"project_id": operating.project_id}, format="json"
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("不能迁出投入", resp.json()["project_id"][0])

        # 迁入：目标已撤场 → 400。
        moving = self.make_investment(operating)
        resp = self.client.patch(
            f"{CAR_LIST}{moving.pk}/", {"project_id": withdrawn.project_id}, format="json"
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("不能迁入投入", resp.json()["project_id"][0])

        # 源与目标均已撤场时先报源（迁出，CS-02）。
        withdrawn2 = self.make_project(
            project_id="IV-WD2", project_name="另一撤场小区", status="已撤场", end_at=timezone.now()
        )
        resp = self.client.patch(
            f"{CAR_LIST}{historical.pk}/", {"project_id": withdrawn2.project_id}, format="json"
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("不能迁出投入", resp.json()["project_id"][0])

        # 两端均运营中 → 允许迁移。
        target = self.make_project(project_id="IV-OP2")
        resp = self.client.patch(f"{CAR_LIST}{moving.pk}/", {"project_id": target.project_id}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["project_id"], target.project_id)

    def test_IV_14(self):
        """投入不关联合同：无 contract 字段、无 contract_code 参数，请求体出现即 400。"""
        project = self.make_project()

        for field in ("contract", "contract_code"):
            resp = self.create_investment(project, **{field: "HT-001"})
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(resp.json()[field], ["未知字段"])

        resp = self.create_investment(project)
        self.assertEqual(resp.status_code, 201)
        self.assertNotIn("contract_code", resp.json())
        self.assertNotIn("contract", resp.json())

        resp = self.client.get(f"{CAR_LIST}?contract_code=HT-001")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["contract_code"], ["未声明的查询参数"])

        with self.assertRaises(FieldDoesNotExist):
            CarProjectInvestment._meta.get_field("contract")
        field_names = {field.name for field in CarProjectInvestment._meta.get_fields()}
        self.assertNotIn("contract", field_names)
        self.assertNotIn("contract_id", field_names)

    def test_IV_14a(self):
        """「按合同算成本」「按合同算毛利」明确不支持：既无端点，也无合同维度参数。"""
        project = self.make_project()
        resp = self.create_investment(project, amount="100.00")
        self.assertEqual(resp.status_code, 201)

        for path in (
            f"{CAR_LIST}by-contract/",
            f"{CAR_LIST}contract-cost/",
            f"{CAR_LIST}contract-profit/",
            f"{CAR_LIST}gross-profit/",
            f"{BIKE_LIST}by-contract/",
        ):
            self.assertEqual(self.client.get(path).status_code, 404)

        # 也不能借筛选参数绕出合同维度。
        for query in ("contract_code=HT-1", "contract=1"):
            resp = self.client.get(f"{CAR_LIST}?{query}")
            self.assertEqual(resp.status_code, 400)
            self.assertIn(query.split("=")[0], resp.json())

        # 合计不含任何合同维度分组。
        resp = self.client.get(CAR_LIST)
        self.assertEqual(set(resp.json()["summary"].keys()), {"count", "total_amount"})

    def test_IV_14b(self):
        """归类维度固定为小区 + 投入类型 + 付款日期，不引入合同维度。"""
        p1 = self.make_project(project_id="DIM-1")
        p2 = self.make_project(project_id="DIM-2")
        a = self.make_investment(p1, amount="100.00", paid_date=date(2026, 1, 10))
        b = self.make_investment(p2, investment_type=self.device_type, amount="200.00", paid_date=date(2026, 2, 10))

        # 三个维度各自可筛，且可组合。
        resp = self.client.get(f"{CAR_LIST}?project_id={p1.project_id}")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {a.pk})
        resp = self.client.get(f"{CAR_LIST}?investment_type={self.device_type.pk}")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {b.pk})
        resp = self.client.get(f"{CAR_LIST}?paid_date_from=2026-02-01&paid_date_to=2026-02-28")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {b.pk})
        resp = self.client.get(f"{CAR_LIST}?project_id={p1.project_id}&paid_date_from=2026-01-01")
        self.assertEqual({r["id"] for r in resp.json()["results"]}, {a.pk})
        resp = self.client.get(f"{CAR_LIST}?project_id={p2.project_id}&investment_type={self.device_type.pk}")
        self.assertEqual(resp.json()["summary"], {"count": 1, "total_amount": "200.00"})

        # 合同维度以外的「顺手加的」维度同样不认：收付方六列不提供筛选（CS-11）。
        for param in ("contract_code", "contract", "payee_name", "payer_name", "business_partner"):
            resp = self.client.get(f"{CAR_LIST}?{param}=x")
            self.assertEqual(resp.status_code, 400)
            self.assertIn(param, resp.json())

    def test_IV_14c(self):
        """投入是项目成本台账，不是采购管理：端点与字段都只有成本口径。"""
        project = self.make_project()
        resp = self.create_investment(project)
        self.assertEqual(resp.status_code, 201)
        pk = resp.json()["id"]

        # 采购管理类端点不存在。
        for path in (
            f"{CAR_LIST}purchase-orders/",
            f"{CAR_LIST}purchase/",
            f"{CAR_LIST}orders/",
            f"{CAR_LIST}suppliers/",
        ):
            self.assertEqual(self.client.get(path).status_code, 404)

        # 详情只支持 GET/PUT/PATCH/DELETE，POST 到详情是 405（AP-07）。
        resp = self.client.post(f"{CAR_LIST}{pk}/", {}, format="json")
        self.assertEqual(resp.status_code, 405)

        # 响应字段精确等于 5.4 + 派生列：没有采购单号、供应商、合同等采购概念。
        body = self.client.get(f"{CAR_LIST}{pk}/").json()
        self.assertEqual(
            set(body.keys()),
            {
                "id",
                "project_id",
                "project_name",
                "investment_type",
                "investment_type_name",
                "amount",
                "paid_date",
                "payee_name",
                "payee_bank_name",
                "payee_bank_account",
                "payer_name",
                "payer_bank_name",
                "payer_bank_account",
                "payment_method",
                "payment_reference",
                "remark",
                "created_by",
                "created_by_name",
                "created_at",
                "updated_at",
            },
        )
