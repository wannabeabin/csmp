"""到期预警验收测试：每个函数对应一条 WN 需求编号（WN-01 ~ WN-05）。

F-12 的交叉断言落在本文件：杂项备查（`misc_records`）没有 project / contract
外键，却也有 `valid_until`；若有人把它并进预警范围，`total_count` 会多出来。
`test_WN_01` 用一条落在窗口内的杂项记录锁住这一点。

分页「必须在数据库侧完成」无法靠返回值区分（内存切片也能返回正确的一页），
`test_WN_04` 用捕获 SQL 断言分页语句带 LIMIT / OFFSET 来兜住。
"""
from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from csmp.auth import issue_token
from csmp.models import (
    BikeContract,
    BikeProject,
    BusinessType,
    CarContract,
    CarProject,
    MiscRecord,
    OperationLog,
    User,
    UserProfile,
)

WARNING_URL = "/api/warning/contract-expiry/"

# 8.5 声明的 list 元素字段：多一个少一个都算违约（铁律 12）。
ITEM_KEYS = {
    "vehicle_type",
    "project_id",
    "project_name",
    "contract_code",
    "contract_name",
    "contract_type_name",
    "end_date",
    "remaining_days",
    "status",
    "party_b",
}


class WarningTestBase(TestCase):
    """共享夹具：登录客户端、两条线的小区与合同、杂项备查。"""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user("wn-user", "Pass#2026")
        UserProfile.objects.create(user=self.user, real_name="预警处理员")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")

        self.contract_type = BusinessType.objects.create(
            name="项目合同", scope="contract", sort_order=1, is_active=True
        )
        self.misc_type = BusinessType.objects.create(
            name="框架合同", scope="misc", sort_order=1, is_active=True
        )
        self.today = timezone.localdate()
        self.seq = 0

    # --- 夹具 -------------------------------------------------------------

    def make_project(self, model=CarProject, project_id=None, project_name=None):
        self.seq += 1
        return model.objects.create(
            project_id=project_id or f"WN-{self.seq:03d}",
            project_name=project_name or f"小区{self.seq}",
            owner=self.user,
        )

    def make_contract(
        self,
        project,
        code,
        end_date,
        *,
        model=CarContract,
        status="进行中",
        name=None,
        party_b="乙方单位",
    ):
        return model.objects.create(
            project=project,
            contract_code=code,
            contract_name=name,
            contract_type=self.contract_type,
            status=status,
            end_date=end_date,
            party_b=party_b,
            file_name="合同.pdf",
            file_path=f"contracts/wn-{project.project_id}-{code}.pdf",
            file_size=4,
            file_uploaded_at=timezone.now(),
        )

    def make_misc(self, valid_until):
        return MiscRecord.objects.create(
            record_type=self.misc_type,
            title="公司级框架协议",
            valid_until=valid_until,
            file_name="框架协议.pdf",
            file_path="misc_records/wn.pdf",
            file_size=4,
            file_uploaded_at=timezone.now(),
        )

    # --- 请求工具 ---------------------------------------------------------

    def fetch(self, **params):
        return self.client.get(WARNING_URL, params)


class ContractExpiryWarningTests(WarningTestBase):
    def test_WN_01(self):
        """合并汽/单两线；默认 60 天；days 0~3650；计数按合同-小区副本行。"""
        for _ in range(3):
            self.make_contract(
                self.make_project(), "HT-COPY", self.today + timedelta(days=5)
            )
        bike_project = self.make_project(BikeProject)
        self.make_contract(
            bike_project, "HT-BIKE", self.today + timedelta(days=10), model=BikeContract
        )
        self.make_contract(
            self.make_project(), "HT-EDGE60", self.today + timedelta(days=60)
        )
        self.make_contract(
            self.make_project(), "HT-OUT61", self.today + timedelta(days=61)
        )
        # F-12：窗口内的杂项记录不得进入预警计数
        self.make_misc(self.today + timedelta(days=5))

        body = self.fetch().json()
        self.assertEqual(body["warning_days"], 60)
        # 一份合同覆盖 3 个小区 = 3 行、计 3 次，不去重
        self.assertEqual(body["total_count"], 5)
        self.assertEqual(body["car_count"], 4)
        self.assertEqual(body["bike_count"], 1)
        self.assertEqual(body["total_count"], body["car_count"] + body["bike_count"])

        codes = [row["contract_code"] for row in body["list"]]
        self.assertEqual(codes.count("HT-COPY"), 3)
        self.assertIn("HT-EDGE60", codes)      # end_date == 今天+N 也在范围内
        self.assertNotIn("HT-OUT61", codes)    # 今天+N+1 不在范围内
        # F-12 交叉断言：杂项不参与 total_count，也不出现在 list 里
        self.assertNotIn("公司级框架协议", [row["contract_name"] for row in body["list"]])
        self.assertEqual(len(body["list"]), body["total_count"])

        # days 边界：0 / 3650 / 3651
        self.assertEqual(self.fetch(days=60).json()["total_count"], 5)
        self.assertEqual(self.fetch(days=3650).json()["total_count"], 6)
        self.assertEqual(self.fetch(days="3650").json()["warning_days"], 3650)
        zero = self.fetch(days=0).json()
        self.assertEqual(zero["total_count"], 0)
        self.assertEqual(zero["warning_days"], 0)

        # 非法 days 一律 400，并按 AP-06 第一种形状指出参数名
        for bad in ("3651", "-1", "abc", "1.5", "", "60.0", " "):
            resp = self.fetch(days=bad)
            self.assertEqual(resp.status_code, 400, bad)
            self.assertIn("days", resp.json(), bad)
            self.assertIsInstance(resp.json()["days"], list)

        # 未声明的筛选参数同样 400（AP-18）
        resp = self.fetch(vehicle_type="汽车")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("vehicle_type", resp.json())

        # total_count 是筛选后全量，list 是当页
        extra_project = self.make_project()
        for index in range(20):
            self.make_contract(
                extra_project, f"HT-FULL-{index:02d}", self.today + timedelta(days=1)
            )
        full = self.fetch().json()
        self.assertEqual(full["total_count"], 25)
        self.assertEqual(len(full["list"]), 20)

        # 只读：预警不写审计日志
        self.assertEqual(OperationLog.objects.count(), 0)

    def test_WN_02(self):
        """判定条件只有两条：status=进行中、end_date 非空且 <= 今天+N；不设下界。"""
        project = self.make_project()
        self.make_contract(project, "HT-EXPIRED", self.today - timedelta(days=30))
        self.make_contract(project, "HT-INSIDE", self.today + timedelta(days=59))
        self.make_contract(project, "HT-EDGE", self.today + timedelta(days=60))
        self.make_contract(project, "HT-OUTSIDE", self.today + timedelta(days=61))
        # 已终止：结束日期再近也不出现
        self.make_contract(
            project, "HT-TERM-TODAY", self.today, status="已终止"
        )
        self.make_contract(
            project, "HT-TERM-PAST", self.today - timedelta(days=100), status="已终止"
        )

        body = self.fetch().json()
        codes = {row["contract_code"] for row in body["list"]}
        self.assertEqual(codes, {"HT-EXPIRED", "HT-INSIDE", "HT-EDGE"})
        self.assertEqual(body["total_count"], 3)
        self.assertTrue(all(row["status"] == "进行中" for row in body["list"]))

        expired = next(r for r in body["list"] if r["contract_code"] == "HT-EXPIRED")
        self.assertEqual(expired["remaining_days"], -30)   # 已过期但仍在进行中 → 必须出现

        # 放宽到 3650 天也不会把「已终止」放进来
        wide = {r["contract_code"] for r in self.fetch(days=3650).json()["list"]}
        self.assertNotIn("HT-TERM-PAST", wide)
        self.assertNotIn("HT-TERM-TODAY", wide)
        self.assertIn("HT-EXPIRED", wide)

    def test_WN_03(self):
        """排序：剩余天数升序（负的最前）→ 车辆类型（汽在前）→ 合同编号 → 小区ID。"""
        project_aaa = self.make_project(project_id="AAA")
        project_zzz = self.make_project(project_id="ZZZ")
        project_mix = self.make_project(project_id="MIX")
        mix_name = project_mix.project_name
        project_bike = self.make_project(BikeProject, project_id="BIKE-1")

        self.make_contract(project_aaa, "P-EX2", self.today - timedelta(days=2))
        self.make_contract(project_aaa, "P-EX5", self.today - timedelta(days=5))
        self.make_contract(
            project_bike, "P-EX5", self.today - timedelta(days=5), model=BikeContract
        )
        self.make_contract(project_mix, "Q-02", self.today + timedelta(days=3))
        self.make_contract(project_mix, "Q-01", self.today + timedelta(days=3))
        self.make_contract(project_zzz, "R-01", self.today + timedelta(days=4))
        self.make_contract(project_aaa, "R-01", self.today + timedelta(days=4))
        self.make_contract(
            project_bike, "S-01", self.today + timedelta(days=4), model=BikeContract
        )

        body = self.fetch(page_size=200).json()
        expected = [
            ("汽车", "P-EX5"),   # 剩余 -5，汽车在前
            ("单车", "P-EX5"),   # 剩余 -5，同天数按车辆类型
            ("汽车", "P-EX2"),   # 剩余 -2
            ("汽车", "Q-01"),    # 剩余 3，合同编号升序
            ("汽车", "Q-02"),
            ("汽车", "R-01"),    # 剩余 4，同编号按小区ID：AAA 先于 ZZZ
            ("汽车", "R-01"),
            ("单车", "S-01"),
        ]
        self.assertEqual(
            [(row["vehicle_type"], row["contract_code"]) for row in body["list"]], expected
        )
        self.assertEqual(
            [row["project_id"] for row in body["list"] if row["contract_code"] == "R-01"],
            ["AAA", "ZZZ"],
        )
        self.assertEqual(
            [row["remaining_days"] for row in body["list"]],
            [-5, -5, -2, 3, 3, 4, 4, 4],
        )

        # 每条字段齐全，且只有 8.5 声明的字段
        for row in body["list"]:
            self.assertEqual(set(row), ITEM_KEYS)
        sample = next(r for r in body["list"] if r["contract_code"] == "Q-01")
        self.assertEqual(sample["contract_type_name"], "项目合同")
        self.assertEqual(sample["project_name"], mix_name)
        self.assertEqual(sample["end_date"], (self.today + timedelta(days=3)).isoformat())
        self.assertEqual(sample["party_b"], "乙方单位")
        self.assertEqual(sample["status"], "进行中")

        # 翻页稳定：逐页拼接必须与全量顺序完全一致
        paged = []
        for page in (1, 2, 3):
            paged.extend(self.fetch(page_size=3, page=page).json()["list"])
        self.assertEqual(paged, body["list"])

    def test_WN_04(self):
        """分页默认 20、上限 200；非法参数 400；空结果第一页 200 空 list；分页在数据库侧。"""
        project = self.make_project()
        for index in range(45):
            self.make_contract(
                project, f"HT-{index:03d}", self.today + timedelta(days=1)
            )

        first = self.fetch().json()
        self.assertEqual(first["page"], 1)
        self.assertEqual(first["page_size"], 20)
        self.assertEqual(first["total_count"], 45)
        self.assertEqual(len(first["list"]), 20)

        second = self.fetch(page=2).json()
        self.assertEqual(second["page"], 2)
        self.assertEqual(len(second["list"]), 20)
        third = self.fetch(page=3).json()
        self.assertEqual(len(third["list"]), 5)

        seen = [
            row["contract_code"]
            for row in first["list"] + second["list"] + third["list"]
        ]
        self.assertEqual(len(seen), 45)
        self.assertEqual(len(set(seen)), 45)   # 翻页不重不漏

        self.assertEqual(len(self.fetch(page_size=200).json()["list"]), 45)
        for bad in (0, -1, 201, 500, "abc", "20.5"):
            resp = self.fetch(page_size=bad)
            self.assertEqual(resp.status_code, 400, bad)
            self.assertIn("page_size", resp.json(), bad)
        for bad in (0, -1, 4, "abc"):
            resp = self.fetch(page=bad)
            self.assertEqual(resp.status_code, 400, bad)
            self.assertIn("page", resp.json(), bad)

        # 空结果：page=1 返回 200 与空 list；page>1 仍按越界 400
        empty = self.fetch(days=0).json()
        self.assertEqual(empty["total_count"], 0)
        self.assertEqual(empty["car_count"], 0)
        self.assertEqual(empty["bike_count"], 0)
        self.assertEqual(empty["list"], [])
        self.assertEqual(empty["page"], 1)
        self.assertEqual(self.fetch(days=0, page=2).status_code, 400)

        # 分页必须在数据库侧完成：SQL 里必须有 LIMIT / OFFSET
        with CaptureQueriesContext(connection) as captured:
            self.fetch(page=2)
        sql = " ".join(query["sql"].upper() for query in captured.captured_queries)
        self.assertIn("LIMIT", sql)
        self.assertIn("OFFSET", sql)

    def test_WN_05(self):
        """「今天」取本地日期；剩余天数 = end_date - 今天，可以为负。"""
        fixed_today = date(2026, 3, 1)
        project = self.make_project()
        self.make_contract(project, "HT-TODAY", fixed_today)
        self.make_contract(project, "HT-EXPIRED", fixed_today - timedelta(days=4))
        self.make_contract(project, "HT-FUTURE", fixed_today + timedelta(days=9))
        self.make_contract(project, "HT-EDGE60", fixed_today + timedelta(days=60))
        self.make_contract(project, "HT-OUT61", fixed_today + timedelta(days=61))

        # 只替换「今天」，截点必须跟着它走（今天+N 也用 localdate）
        with patch("django.utils.timezone.localdate", return_value=fixed_today):
            body = self.fetch().json()

        rows = {row["contract_code"]: row for row in body["list"]}
        self.assertEqual(rows["HT-TODAY"]["remaining_days"], 0)      # 到期当天出现
        self.assertEqual(rows["HT-TODAY"]["end_date"], "2026-03-01")
        self.assertEqual(rows["HT-EXPIRED"]["remaining_days"], -4)   # 负数不截断、不取绝对值
        self.assertEqual(rows["HT-FUTURE"]["remaining_days"], 9)
        self.assertEqual(rows["HT-EDGE60"]["remaining_days"], 60)
        self.assertNotIn("HT-OUT61", rows)
        self.assertEqual(body["warning_days"], 60)
        self.assertEqual(body["total_count"], 4)

        for row in body["list"]:
            self.assertIsInstance(row["remaining_days"], int)
        self.assertEqual(
            sorted(row["remaining_days"] for row in body["list"]), [-4, 0, 9, 60]
        )
