"""往来单位验收测试：每个函数对应一条 BP 需求编号（BP-01 ~ BP-10）。"""
from __future__ import annotations

import json

from django.test import TestCase
from rest_framework.test import APIClient

from csmp.auth import issue_token
from csmp.models import (
    BusinessPartner,
    BusinessType,
    CarProject,
    CarSettlement,
    OperationLog,
    User,
)

LIST_URL = "/api/business-partners/"
ACTIVE_URL = "/api/business-partners/active/"


def detail_url(pk: int) -> str:
    return f"/api/business-partners/{pk}/"


class BusinessPartnerTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user("bp-user", "Pass#2026")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")
        self.seq = 0

    def make_partner(self, **overrides):
        self.seq += 1
        values = {"name": f"单位{self.seq}", "bank_account": f"6222{self.seq:04d}"}
        values.update(overrides)
        return BusinessPartner.objects.create(**values)

    def create_partner(self, **payload):
        return self.client.post(LIST_URL, payload, format="json")

    def patch_partner(self, pk: int, **payload):
        return self.client.patch(detail_url(pk), payload, format="json")

    def full_payload(self, item: BusinessPartner, **overrides) -> dict:
        data = {
            "name": item.name,
            "credit_code": item.credit_code,
            "bank_name": item.bank_name,
            "bank_account": item.bank_account,
            "address": item.address,
            "phone": item.phone,
            "contact_person": item.contact_person,
            "remark": item.remark,
            "is_active": item.is_active,
        }
        data.update(overrides)
        return data

    def make_project(self):
        self.seq += 1
        return CarProject.objects.create(
            project_id=f"BP-{self.seq:03d}", project_name=f"小区{self.seq}"
        )

    def make_settlement(self, project, fee_type, **overrides):
        self.seq += 1
        values = {
            "project": project,
            "fee_type": fee_type,
            "period_start": "2026-01-01",
            "period_end": "2026-01-31",
        }
        values.update(overrides)
        return CarSettlement.objects.create(**values)

    def test_BP_01(self):
        """name 必填、去首尾空白；空或纯空白 400「请输入公司名称」。"""
        response = self.create_partner(name="  杭州甲公司  ", bank_account="  6222  ")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["name"], "杭州甲公司")
        self.assertEqual(response.json()["bank_account"], "6222")

        for value in ("", "   "):
            response = self.create_partner(name=value)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()["name"], ["请输入公司名称"])

        for value in (None, 123, [], {}):
            response = self.create_partner(name=value)
            self.assertEqual(response.status_code, 400)
            self.assertIn("name", response.json())

        response = self.create_partner()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["name"], ["请输入公司名称"])

        response = self.create_partner(name="x" * 201)
        self.assertEqual(response.status_code, 400)
        self.assertIn("最长 200 字", response.json()["name"][0])

        response = self.create_partner(name="x" * 200)
        self.assertEqual(response.status_code, 201)

        # PUT 是完整快照，漏传 name 即 400（AP-07b）
        item = self.make_partner(name="丁公司")
        payload = self.full_payload(item)
        del payload["name"]
        response = self.client.put(detail_url(item.pk), payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["name"], ["该字段必填"])

        # 校验失败一律不落库
        self.assertEqual(BusinessPartner.objects.filter(name="丁公司").count(), 1)
        self.assertFalse(BusinessPartner.objects.filter(name="").exists())

    def test_BP_02(self):
        """bank_account 可空、去首尾空白；空串落 NULL，不存空字符串。"""
        response = self.create_partner(name="乙公司", bank_account="  6222  ")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["bank_account"], "6222")
        item = BusinessPartner.objects.get(pk=response.json()["id"])
        self.assertEqual(item.bank_account, "6222")

        for name, payload in (("丙公司", {}), ("丁公司", {"bank_account": ""}), ("戊公司", {"bank_account": "   "})):
            response = self.create_partner(name=name, **payload)
            self.assertEqual(response.status_code, 201)
            self.assertIsNone(response.json()["bank_account"])
            self.assertIsNone(BusinessPartner.objects.get(name=name).bank_account)

        self.assertFalse(BusinessPartner.objects.filter(bank_account="").exists())
        self.assertEqual(BusinessPartner.objects.filter(bank_account__isnull=True).count(), 3)

        # PATCH：空串与 null 都是清空，写入仍是 NULL
        response = self.patch_partner(item.pk, bank_account="")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["bank_account"])
        self.assertIsNone(BusinessPartner.objects.get(pk=item.pk).bank_account)

        response = self.patch_partner(item.pk, bank_account="  999  ")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["bank_account"], "999")

        response = self.patch_partner(item.pk, bank_account=None)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["bank_account"])

        # 只读字段出现在请求体一律 400，未知字段同样 400（AP-16、GL-16）
        response = self.patch_partner(item.pk, updated_at="2026-01-01T00:00:00+08:00")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["updated_at"], ["只读字段"])
        response = self.create_partner(name="己公司", id=1)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["id"], ["只读字段"])
        response = self.patch_partner(item.pk, bank_acount="6222")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["bank_acount"], ["未知字段"])
        response = self.patch_partner(item.pk, bank_account="x" * 51)
        self.assertEqual(response.status_code, 400)
        self.assertIn("最长 50 字", response.json()["bank_account"][0])

    def test_BP_03(self):
        """同一公司名 + 同一账号只允许一条，重复 400「同一公司下该账号已存在」。"""
        response = self.create_partner(name="甲公司", bank_account="6222001")
        self.assertEqual(response.status_code, 201)
        item = BusinessPartner.objects.get(pk=response.json()["id"])

        # 首尾空白归一后仍算同一条（GL-26）
        response = self.create_partner(name=" 甲公司 ", bank_account=" 6222001 ")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["bank_account"], ["同一公司下该账号已存在"])
        self.assertEqual(BusinessPartner.objects.filter(name="甲公司").count(), 1)

        # 账号区分大小写：ABC 与 abc 是两个账号
        self.assertEqual(self.create_partner(name="乙公司", bank_account="ABC").status_code, 201)
        self.assertEqual(self.create_partner(name="乙公司", bank_account="abc").status_code, 201)

        # 编辑撞到已有组合同样 400（PUT 与 PATCH 都是同一条规则）
        other = self.make_partner(name="丙公司", bank_account="777")
        response = self.patch_partner(other.pk, name="甲公司", bank_account="6222001")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["bank_account"], ["同一公司下该账号已存在"])
        other.refresh_from_db()
        self.assertEqual((other.name, other.bank_account), ("丙公司", "777"))

        payload = self.full_payload(item, bank_account="999")
        response = self.client.put(detail_url(item.pk), payload, format="json")
        self.assertEqual(response.status_code, 200)
        response = self.client.put(
            detail_url(other.pk), self.full_payload(other, name="甲公司", bank_account="999"), format="json"
        )
        self.assertEqual(response.status_code, 400)

        # 审计只有 create / update，且变更集为空不写日志（LG-06a）
        create_log = OperationLog.objects.get(action="create", table_name="business_partners", record_id=item.pk)
        self.assertEqual(create_log.record_desc, "甲公司")
        self.assertEqual(create_log.username, self.user.username)
        self.assertEqual(json.loads(create_log.changes)["name"], {"old": None, "new": "甲公司"})

        response = self.patch_partner(item.pk, remark="改一次")
        self.assertEqual(response.status_code, 200)
        update_log = OperationLog.objects.filter(action="update", record_id=item.pk).latest("id")
        self.assertEqual(json.loads(update_log.changes)["remark"], {"old": None, "new": "改一次"})

        log_count = OperationLog.objects.count()
        response = self.patch_partner(item.pk, remark="改一次")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(OperationLog.objects.count(), log_count)
        self.assertFalse(OperationLog.objects.filter(table_name="business_partners", action="delete").exists())

        # PATCH 空对象 400（AP-07c）
        response = self.client.patch(detail_url(item.pk), {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "没有需要更新的字段")

    def test_BP_04(self):
        """同一公司名 + 不同账号允许多条（同一公司多个账户）。"""
        first = self.make_partner(name="同一公司", bank_account="111")
        second = self.make_partner(name="同一公司", bank_account="222")
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(BusinessPartner.objects.filter(name="同一公司").count(), 2)

        response = self.create_partner(name="同一公司", bank_account="333")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(BusinessPartner.objects.filter(name="同一公司").count(), 3)

        # 同名不同账号的唯一约束只认组合，不给 name 加全局唯一
        response = self.client.get(LIST_URL, {"search": "同一公司"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 3)
        self.assertEqual([row["name"] for row in response.json()["results"]], ["同一公司"] * 3)

        # 下拉里同名多条也必须都在，且靠 id 兜底次序（BP-07）
        response = self.client.get(ACTIVE_URL, {"search": "同一公司"})
        rows = response.json()["items"]
        self.assertEqual(len(rows), 3)
        self.assertEqual([row["name"] for row in rows], ["同一公司"] * 3)
        ids = [row["id"] for row in rows]
        self.assertEqual(ids, sorted(ids))
        self.assertEqual(ids[0], first.pk)

    def test_BP_05(self):
        """同一公司名 + 两条都未填账号必须拒绝，提示补充账号以区分。"""
        response = self.create_partner(name="无账号公司")
        self.assertEqual(response.status_code, 201)
        first = BusinessPartner.objects.get(name="无账号公司")

        response = self.create_partner(name="无账号公司")
        self.assertEqual(response.status_code, 400)
        self.assertIn("请补充账号以区分", json.dumps(response.json(), ensure_ascii=False))
        response = self.create_partner(name="无账号公司", bank_account="")
        self.assertEqual(response.status_code, 400)
        response = self.create_partner(name=" 无账号公司 ", bank_account="   ")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(BusinessPartner.objects.filter(name="无账号公司").count(), 1)

        # 补上账号就能共存（BP-04）
        response = self.create_partner(name="无账号公司", bank_account="999")
        self.assertEqual(response.status_code, 201)
        with_account = BusinessPartner.objects.get(pk=response.json()["id"])

        # 编辑把账号清空会造出两条无法区分的同名记录，同样拒绝
        response = self.patch_partner(with_account.pk, bank_account="")
        self.assertEqual(response.status_code, 400)
        self.assertIn("请补充账号以区分", json.dumps(response.json(), ensure_ascii=False))
        with_account.refresh_from_db()
        self.assertEqual(with_account.bank_account, "999")

        # 反方向：把已有账号的记录改名成「只有一条空账号」的公司也必须拒绝
        bare = self.make_partner(name="另一公司", bank_account="888")
        response = self.patch_partner(bare.pk, name="无账号公司", bank_account="")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(BusinessPartner.objects.filter(name="无账号公司").count(), 2)
        self.assertEqual(BusinessPartner.objects.filter(name="无账号公司", bank_account=first.bank_account).count(), 1)

    def test_BP_06(self):
        """不允许删除：DELETE 返回 405「往来单位不允许删除；如不再合作，请编辑并停用」。"""
        item = self.make_partner(name="不允许删公司")
        response = self.client.delete(detail_url(item.pk))
        self.assertEqual(response.status_code, 405)
        message = response.json()["error"]
        self.assertIn("往来单位不允许删除", message)
        self.assertIn("请编辑并停用", message)
        self.assertTrue(BusinessPartner.objects.filter(pk=item.pk).exists())
        self.assertFalse(OperationLog.objects.filter(action="delete").exists())
        self.assertFalse(OperationLog.objects.filter(table_name="business_partners", action="delete").exists())

        # 方法不提供与目标是否存在无关：不存在的 id 同样是 405，不是 404
        self.assertEqual(self.client.delete(detail_url(999999)).status_code, 405)
        self.assertEqual(self.client.delete(LIST_URL).status_code, 405)

        # 停用是唯一的「不再合作」出口（BP-08）
        response = self.patch_partner(item.pk, is_active=False)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["is_active"])

        # 详情 404 走业务错误形状
        response = self.client.get(detail_url(999999))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"], "往来单位不存在")

    def test_BP_07(self):
        """下拉只返回启用项，按 name、id 升序，字段只 4 个；search 匹配名称与账号。"""
        first = self.make_partner(name="A公司", bank_account="100", bank_name="工行")
        self.make_partner(name="A公司", bank_account="200", is_active=False)
        second = self.make_partner(name="B公司", bank_account="300")
        third = self.make_partner(name="C公司", bank_account=None)

        response = self.client.get(ACTIVE_URL)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(set(body), {"items", "truncated"})
        self.assertFalse(body["truncated"])
        self.assertEqual([row["id"] for row in body["items"]], [first.pk, second.pk, third.pk])
        self.assertEqual([row["name"] for row in body["items"]], ["A公司", "B公司", "C公司"])
        self.assertTrue(all(set(row) == {"id", "name", "bank_name", "bank_account"} for row in body["items"]))
        self.assertEqual(body["items"][0], {
            "id": first.pk, "name": "A公司", "bank_name": "工行", "bank_account": "100",
        })

        # search 同时匹配名称与账号
        response = self.client.get(ACTIVE_URL, {"search": "A公司"})
        self.assertEqual([row["id"] for row in response.json()["items"]], [first.pk])
        response = self.client.get(ACTIVE_URL, {"search": "300"})
        self.assertEqual([row["id"] for row in response.json()["items"]], [second.pk])
        response = self.client.get(ACTIVE_URL, {"search": "不存在"})
        self.assertEqual(response.json()["items"], [])
        self.assertFalse(response.json()["truncated"])

        # 下拉不收分页参数，只收 search（AP-19）
        for param in ({"page": 1}, {"page_size": 10}, {"is_active": "false"}):
            response = self.client.get(ACTIVE_URL, param)
            self.assertEqual(response.status_code, 400)
            self.assertIn("未声明的查询参数", str(response.json()))

        # 上限两档：无 search 200、有 search 500
        BusinessPartner.objects.bulk_create(
            BusinessPartner(name=f"批量{i:03d}", bank_account=f"90{i:04d}", is_active=True)
            for i in range(501)
        )
        response = self.client.get(ACTIVE_URL)
        self.assertEqual(len(response.json()["items"]), 200)
        self.assertTrue(response.json()["truncated"])
        response = self.client.get(ACTIVE_URL, {"search": "批量"})
        self.assertEqual(len(response.json()["items"]), 500)
        self.assertTrue(response.json()["truncated"])

    def test_BP_08(self):
        """停用只影响下拉候选；手填已停用单位的名称仍必须能保存。"""
        partner = self.make_partner(name="已停用单位", bank_account="888")
        response = self.patch_partner(partner.pk, is_active=False)
        self.assertEqual(response.status_code, 200)

        response = self.client.get(ACTIVE_URL, {"search": "已停用单位"})
        self.assertEqual(response.json()["items"], [])
        self.assertEqual(self.client.get(ACTIVE_URL, {"search": "888"}).json()["items"], [])

        # 业务单据保存的是纯文本，停用不拦写入（BP-08、BP-09）
        project = self.make_project()
        fee_type = BusinessType.objects.create(name="电费", scope="settlement", sort_order=1)
        response = self.client.post(
            "/api/car-settlements/",
            {
                "project_id": project.project_id,
                "period_start": "2026-01-01",
                "period_end": "2026-01-31",
                "fee_type": str(fee_type.pk),
                "payee_name": "已停用单位",
                "payee_bank_name": "工行",
                "payee_bank_account": "888",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["payee_name"], "已停用单位")
        self.assertEqual(CarSettlement.objects.get(pk=response.json()["id"]).payee_name, "已停用单位")

        # 停用项在管理列表里仍看得到，可按 is_active=false 筛出来
        response = self.client.get(LIST_URL, {"is_active": "false"})
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual(response.json()["results"][0]["id"], partner.pk)
        response = self.client.get(LIST_URL, {"is_active": "true"})
        self.assertEqual(response.json()["count"], 0)
        response = self.client.get(LIST_URL, {"is_active": "可能"})
        self.assertEqual(response.status_code, 400)

    def test_BP_09(self):
        """改名、换开户行、换账号不得回写任何历史结算/投入单据。"""
        partner = self.make_partner(name="原名公司", bank_name="工行", bank_account="666")
        project = self.make_project()
        fee_type = BusinessType.objects.create(name="电费", scope="settlement", sort_order=1)
        settlement = self.make_settlement(
            project,
            fee_type,
            payee_name=partner.name,
            payee_bank_name=partner.bank_name,
            payee_bank_account=partner.bank_account,
        )

        response = self.patch_partner(partner.pk, name="改名公司", bank_name="建行", bank_account="777")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["name"], "改名公司")

        settlement.refresh_from_db()
        self.assertEqual(settlement.payee_name, "原名公司")
        self.assertEqual(settlement.payee_bank_name, "工行")
        self.assertEqual(settlement.payee_bank_account, "666")

        # 表间无外键：往来单位改不出来，也删不掉历史文本
        self.assertFalse([field for field in BusinessPartner._meta.get_fields() if field.is_relation])
        self.assertFalse(
            [field for field in CarSettlement._meta.get_fields() if field.is_relation and "partner" in field.name]
        )
        response = self.client.get(f"/api/car-settlements/{settlement.pk}/")
        self.assertEqual(response.json()["payee_name"], "原名公司")

    def test_BP_10(self):
        """不参与统计：无 summary、无按往来单位汇总、无导出，职责到「供表单选择」为止。"""
        self.make_partner(name="B公司", bank_account="222", credit_code="91330000AAAA")
        self.make_partner(name="A公司", bank_account="111")

        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(set(body), {"count", "next", "previous", "results"})
        self.assertNotIn("summary", body)
        self.assertEqual([row["name"] for row in body["results"]], ["A公司", "B公司"])
        self.assertIn("remark", body["results"][0])

        # 不新增汇总 / 对账端点；导出由 M10 统一提供（EX-14）。
        for path in (
            "/api/business-partners/summary/",
            "/api/business-partners/reconciliation/",
        ):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(
            self.client.get("/api/business-partners/export-excel/").status_code, 200
        )

        # 也不接受统计口径的字段
        response = self.create_partner(name="C公司", bank_account="333", total_amount="1.00")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["total_amount"], ["未知字段"])

        # 列表契约：search 覆盖名称、信用代码、账号
        for keyword in ("A公司", "91330000AAAA", "222"):
            response = self.client.get(LIST_URL, {"search": keyword})
            self.assertEqual(response.json()["count"], 1)
            self.assertIn(keyword, json.dumps(response.json()["results"][0], ensure_ascii=False))

        # ordering 只认 name 与 created_at，非法字段与非法参数一律 400（AP-17、AP-18）
        self.assertEqual(self.client.get(LIST_URL, {"ordering": "created_at"}).status_code, 200)
        self.assertEqual(self.client.get(LIST_URL, {"ordering": "-name"}).status_code, 200)
        response = self.client.get(LIST_URL, {"ordering": "bank_account"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["ordering"], ["非法排序字段"])
        response = self.client.get(LIST_URL, {"status": "进行中"})
        self.assertEqual(response.status_code, 400)
        response = self.client.get(LIST_URL, {"page_size": 201})
        self.assertEqual(response.status_code, 400)
        response = self.client.get(LIST_URL, {"page": 5})
        self.assertEqual(response.status_code, 400)
