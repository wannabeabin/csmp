"""全局规范独立审计（GL-01 ~ GL-28，GL-20 由 test_ac 覆盖）。

这是一张只读审计卡的产物：断言直接来自原文第 6 章，不照抄各模块测试。
失败即审计结果——不为了让测试变绿而弱化断言，也不改生产代码。

每条用例都至少包含一个正向断言（规则成立时的形态）和一个边界/反向断言
（规则应拒绝、应区分、或不该越界的地方）。
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

from django.apps import apps
from django.core.cache import cache
from django.core.exceptions import FieldDoesNotExist
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, models, transaction
from django.db.models import ProtectedError
from django.test import TestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from csmp.api import (
    business_partners,
    contracts,
    exports,
    investments,
    misc_records,
    project_files,
    projects,
    settlements,
)
from csmp.api import gates, types as type_api
from csmp.audit import write_log as audit_write_log
from csmp.auth import issue_token
from csmp.models import (
    BikeContract,
    BikeProject,
    BikeProjectFile,
    BikeProjectInvestment,
    BikeSettlement,
    BusinessPartner,
    BusinessType,
    CarContract,
    CarProject,
    CarProjectFile,
    CarProjectInvestment,
    CarSettlement,
    MiscRecord,
    OperationLog,
    PasswordResetRequest,
    User,
    UserProfile,
)

BASE_DIR = Path(__file__).resolve().parent.parent

CAR_PROJECTS = "/api/car-projects/"
BIKE_PROJECTS = "/api/bike-projects/"
CAR_CONTRACTS = "/api/car-contracts/"
BIKE_CONTRACTS = "/api/bike-contracts/"
CAR_SETTLEMENTS = "/api/car-settlements/"
BIKE_SETTLEMENTS = "/api/bike-settlements/"
CAR_INVESTMENTS = "/api/car-investments/"
BIKE_INVESTMENTS = "/api/bike-investments/"
CAR_FILES = "/api/car-project-files/"
BIKE_FILES = "/api/bike-project-files/"
MISC = "/api/misc-records/"
PARTNERS = "/api/business-partners/"
TYPES = "/api/business-types/"


class _ParamRequest:
    """只暴露 query_params 的请求替身：审计「查询集是否显式排序」用。"""

    def __init__(self, params: dict | None = None):
        self.query_params = params or {}


class GlobalAuditBase(TestCase):
    def setUp(self):
        cache.clear()
        self.media_root = Path(tempfile.mkdtemp(prefix="csmp-gl-"))
        self.override = override_settings(MEDIA_ROOT=str(self.media_root))
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.addCleanup(shutil.rmtree, str(self.media_root), True)

        self.client = APIClient()
        self.user = User.objects.create_user("gl-user", "Pass#2026")
        UserProfile.objects.create(user=self.user, real_name="审计员")
        self.admin = User.objects.create_superuser("gl-admin", "Pass#2026")
        UserProfile.objects.create(user=self.admin, real_name="审计超管")
        self.other = User.objects.create_user("gl-other", "Pass#2026")
        UserProfile.objects.create(user=self.other, real_name="另一个人")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")
        self.seq = 0

        self.contract_type = BusinessType.objects.create(name="项目合同", scope="contract")
        self.fee_type = BusinessType.objects.create(name="电费", scope="settlement")
        self.investment_type = BusinessType.objects.create(name="施工费", scope="investment")
        self.file_type = BusinessType.objects.create(name="结算表单", scope="project_file")
        self.misc_type = BusinessType.objects.create(name="框架合同", scope="misc")

    # ------------------------------------------------------------------ 造数

    def make_project(self, model=CarProject, **overrides):
        self.seq += 1
        values = {
            "project_id": f"GL-{self.seq:03d}",
            "project_name": f"站点{self.seq}",
            "owner": self.user,
        }
        values.update(overrides)
        return model.objects.create(**values)

    def attachments(self, name: str = "gl.txt"):
        return {
            "file_name": name,
            "file_path": f"gl/{self.seq}-{name}",
            "file_size": 4,
            "file_uploaded_at": timezone.now(),
        }

    def make_contract(self, project, code="HT-GL", model=CarContract, **overrides):
        values = {
            "project": project,
            "contract_code": code,
            "contract_type": self.contract_type,
            "status": "进行中",
            "created_by": self.user,
            **self.attachments(f"{code}.pdf"),
        }
        values.update(overrides)
        return model.objects.create(**values)

    def make_settlement(self, project, model=CarSettlement, contract=None, **overrides):
        values = {
            "project": project,
            "contract": contract,
            "fee_type": self.fee_type,
            "period_start": date(2026, 1, 1),
            "period_end": date(2026, 1, 31),
            "amount": Decimal("10.00"),
            "created_by": self.user,
        }
        values.update(overrides)
        return model.objects.create(**values)

    def make_investment(self, project, model=CarProjectInvestment, **overrides):
        values = {
            "project": project,
            "investment_type": self.investment_type,
            "amount": Decimal("5.00"),
            "paid_date": date(2026, 2, 1),
            "created_by": self.user,
        }
        values.update(overrides)
        return model.objects.create(**values)

    def make_project_file(self, project, model=CarProjectFile, **overrides):
        values = {
            "project": project,
            "file_type": self.file_type,
            "title": "项目文件",
            "created_by": self.user,
            **self.attachments("pf.pdf"),
        }
        values.update(overrides)
        return model.objects.create(**values)

    def make_misc(self, model=MiscRecord, **overrides):
        values = {
            "record_type": self.misc_type,
            "title": "备查件",
            "created_by": self.user,
            **self.attachments("misc.pdf"),
        }
        values.update(overrides)
        return model.objects.create(**values)

    def upload(self, name="gl.txt", content=b"gl-data"):
        return SimpleUploadedFile(name, content, content_type="text/plain")

    def contract_multipart(self, project_id: str, code: str, *, _upload_name="gl.txt", **overrides) -> dict:
        data = {
            "project_id": project_id,
            "contract_code": code,
            "contract_type": self.contract_type.pk,
            "status": "进行中",
        }
        data.update(overrides)
        data["file"] = self.upload(_upload_name)
        return data

    def export_sheet(self, url: str):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        workbook = load_workbook(BytesIO(response.content))
        sheet = workbook.active
        headers = [cell.value for cell in sheet[1]]
        rows = [[cell.value for cell in row] for row in sheet.iter_rows(min_row=2)]
        return headers, rows


class GlobalAuditTests(GlobalAuditBase):
    # ---------------------------------------------------------------- 业务线隔离

    def test_GL_01(self):
        """两条线物理隔离：同一 project_id 可并存，列表/筛选/删除保护都不跨线。"""
        car_project = self.make_project(CarProject, project_id="GL01-SAME", project_name="汽车站点")
        bike_project = self.make_project(BikeProject, project_id="GL01-SAME", project_name="单车站点")
        car_contract = self.make_contract(car_project, "HT-GL01-CAR")
        bike_contract = self.make_contract(bike_project, "HT-GL01-BIKE", model=BikeContract)

        # 正向：同一编号在两线同时存在，各自按编号筛选只返回本线记录
        car_list = self.client.get(CAR_CONTRACTS, {"project_id": "GL01-SAME"}).json()
        bike_list = self.client.get(BIKE_CONTRACTS, {"project_id": "GL01-SAME"}).json()
        self.assertEqual([row["id"] for row in car_list["results"]], [car_contract.pk])
        self.assertEqual([row["id"] for row in bike_list["results"]], [bike_contract.pk])
        self.assertEqual(car_list["results"][0]["project_name"], "汽车站点")
        self.assertEqual(bike_list["results"][0]["project_name"], "单车站点")

        # 正向外键各指向本线的项目记录（同一编号，两条表各存各的 id）
        self.assertEqual(CarContract.objects.get(pk=car_contract.pk).project_id, car_project.pk)
        self.assertEqual(BikeContract.objects.get(pk=bike_contract.pk).project_id, bike_project.pk)
        self.assertEqual(CarProject.objects.get(project_id="GL01-SAME").project_name, "汽车站点")
        self.assertEqual(BikeProject.objects.get(project_id="GL01-SAME").project_name, "单车站点")

        # 反向：汽车项目的合同不得拦住同编号的单车项目删除（删除保护只看本线引用）
        free_car = self.make_project(CarProject, project_id="GL01-FREE", project_name="同名汽车")
        free_bike = self.make_project(BikeProject, project_id="GL01-FREE", project_name="同名单车")
        self.make_contract(free_car, "HT-GL01-FREE")
        response = self.client.delete(f"{BIKE_PROJECTS}{free_bike.pk}/")
        self.assertEqual(response.status_code, 204, response.content)
        self.assertTrue(CarProject.objects.filter(pk=free_car.pk).exists())

        # 反向：同一编号的汽车项目确实被本线合同引用，删除必须被拒
        response = self.client.delete(f"{CAR_PROJECTS}{free_car.pk}/")
        self.assertEqual(response.status_code, 400)
        self.assertIn("合同 1 条", response.json()["error"])

        # 反向：单车项目被本线合同引用时同样不能删（隔离不等于不设防）
        response = self.client.delete(f"{BIKE_PROJECTS}{bike_project.pk}/")
        self.assertEqual(response.status_code, 400)
        self.assertIn("合同 1 条", response.json()["error"])

    def test_GL_02(self):
        """编号是唯一纽带：接口收发 project_id，库里存 id。"""
        project = self.make_project(project_id="GL02-001", project_name="编号站点")
        response = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart("GL02-001", "HT-GL02"),
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()

        # 正向：出参用编号，并回显项目名称
        self.assertEqual(body["project_id"], "GL02-001")
        self.assertEqual(body["project_name"], "编号站点")

        # 正向：库里外键列存的是项目 id，不是业务编号
        with connection.cursor() as cursor:
            cursor.execute("SELECT project_ref FROM car_contracts WHERE id = %s", [body["id"]])
            raw_ref = cursor.fetchone()[0]
        self.assertEqual(raw_ref, project.pk)
        self.assertNotEqual(str(raw_ref), "GL02-001")

        # 正向：导出列取编号值，表头写「站点ID」
        headers, rows = self.export_sheet("/api/car-contracts/export-excel/")
        self.assertIn("站点ID", headers)
        self.assertIn("GL02-001", [row[headers.index("站点ID")] for row in rows])

        # 反向：筛选参数只认编号，传项目 id 不会命中
        by_id = self.client.get(CAR_CONTRACTS, {"project_id": str(project.pk)}).json()
        self.assertEqual(by_id["count"], 0)

    def test_GL_03(self):
        """改号只走项目编辑接口：子表外键不受影响，也不刷新子表 updated_at。"""
        project = self.make_project(project_id="GL03-OLD")
        contract = self.make_contract(project, "HT-GL03")
        frozen = datetime(2020, 1, 1, tzinfo=dt_timezone.utc)
        CarContract.objects.filter(pk=contract.pk).update(updated_at=frozen)

        response = self.client.patch(f"{CAR_PROJECTS}{project.pk}/", {"project_id": "GL03-NEW"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["project_id"], "GL03-NEW")

        contract.refresh_from_db()
        self.assertEqual(contract.project_id, project.pk)          # 外键仍指向 id
        self.assertEqual(contract.updated_at, frozen)               # 子表 updated_at 未被刷新
        detail = self.client.get(f"{CAR_CONTRACTS}{contract.pk}/").json()
        self.assertEqual(detail["project_id"], "GL03-NEW")          # 回显新编号

        # 反向：改号仍要过目标编号的必填/存在/唯一校验
        response = self.client.patch(
            f"{CAR_CONTRACTS}{contract.pk}/", {"project_id": "GL03-MISSING"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("project_id", response.json())

        second = self.make_project(project_id="GL03-TAKEN")
        response = self.client.patch(
            f"{CAR_PROJECTS}{second.pk}/", {"project_id": "GL03-NEW"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("project_id", response.json())

        # 反向：系统不提供专用改号命令
        self.assertEqual(self.client.post("/api/car-projects/rename/", {}, format="json").status_code, 404)

    def test_GL_04(self):
        """项目关联必须显式校验：字段级 400、四类引用逐一检查、业务规则不推给数据库。"""
        project = self.make_project(project_id="GL04-OK")

        # 正向：项目存在即可写入，且解析出外键 id
        response = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart("GL04-OK", "HT-GL04"),
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.content)

        # 反向：项目不存在 → 字段级 400，不是 500、不是 404
        response = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart("GL04-MISSING", "HT-GL04X"),
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("project_id", response.json())
        self.assertIn("项目不存在", response.json()["project_id"][0])

        # 正向：删除前显式检查四张引用表，逐一给数
        self.make_settlement(project)
        self.make_investment(project)
        self.make_project_file(project)
        response = self.client.delete(f"{CAR_PROJECTS}{project.pk}/")
        self.assertEqual(response.status_code, 400)
        message = response.json()["error"]
        for label, count in (("合同", 1), ("结算", 1), ("投入", 1), ("项目文件", 1)):
            self.assertIn(f"{label} {count} 条", message)

        # 反向：数据库只管「记录存在」，撤场这类业务规则仍由写入路径自己校验
        withdrawn = self.make_project(
            project_id="GL04-WITHDRAWN", project_name="已撤场站点", status="已撤场", end_at=timezone.now()
        )
        CarSettlement.objects.create(
            project=withdrawn,
            fee_type=self.fee_type,
            period_start=date(2026, 1, 1),
            period_end=date(2026, 1, 31),
            amount=Decimal("1.00"),
        )  # 数据库层允许，说明外键不能替代业务校验
        response = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart("GL04-WITHDRAWN", "HT-GL04W"),
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("已撤场", response.json()["project_id"][0])

    # -------------------------------------------------------------------- 时间

    def test_GL_05(self):
        """存储与解释分离：时间点 UTC 存、Asia/Shanghai 解释；纯日期不带时区。"""
        project = self.make_project(project_id="GL05-001")
        response = self.client.patch(
            f"{CAR_PROJECTS}{project.pk}/", {"built_at": "2023-12-09 09:38:47"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content)

        # 正向：接口按本地时区输出
        self.assertEqual(response.json()["built_at"], "2023-12-09T09:38:47+08:00")

        # 正向：库里存的是 UTC（同一瞬间的 01:38:47）
        stored = CarProject.objects.get(pk=project.pk).built_at
        self.assertEqual(stored.utcoffset(), dt_timezone.utc.utcoffset(None))
        self.assertEqual((stored.hour, stored.minute), (1, 38))

        # 反向：纯日期字段只存日期，不带时间与时区
        contract = self.make_contract(project, "HT-GL05", sign_date=date(2026, 1, 5))
        detail = self.client.get(f"{CAR_CONTRACTS}{contract.pk}/").json()
        self.assertEqual(detail["sign_date"], "2026-01-05")
        self.assertNotIn("T", detail["sign_date"])
        self.assertNotIn("+", detail["sign_date"])
        self.assertEqual(
            CarContract._meta.get_field("sign_date").get_internal_type(), "DateField"
        )

    def test_GL_06(self):
        """裸时间按本地解释：回读仍是同一墙上时间，不整体偏移 8 小时。"""
        response = self.client.post(
            CAR_PROJECTS,
            {"project_id": "GL06-NAIVE", "project_name": "裸时间", "built_at": "2023-12-09 09:38:47"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        pk = response.json()["id"]

        # 正向：写入与回读的墙上时间一致
        self.assertEqual(response.json()["built_at"], "2023-12-09T09:38:47+08:00")
        detail = self.client.get(f"{CAR_PROJECTS}{pk}/").json()
        self.assertEqual(detail["built_at"], "2023-12-09T09:38:47+08:00")
        wall = datetime.fromisoformat(detail["built_at"]).astimezone(timezone.get_current_timezone())
        self.assertEqual(wall.strftime("%Y-%m-%d %H:%M:%S"), "2023-12-09 09:38:47")

        # 反向：显式带时区的输入按瞬间解释（+00:00 的 09:38 是本地 17:38），不当地裸时间处理
        response = self.client.post(
            CAR_PROJECTS,
            {
                "project_id": "GL06-AWARE",
                "project_name": "带时区",
                "built_at": "2023-12-09T09:38:47+00:00",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["built_at"], "2023-12-09T17:38:47+08:00")

        # 反向：同一时间点的两种写法学到的瞬间必须差 8 小时（裸时间当本地、带偏移按瞬间）
        naive = CarProject.objects.get(project_id="GL06-NAIVE").built_at
        aware = CarProject.objects.get(project_id="GL06-AWARE").built_at
        self.assertEqual(aware - naive, timedelta(hours=8))

    def test_GL_07(self):
        """今天/本月/剩余天数用本地日期，不取 UTC 日期的日期部分。"""
        project = self.make_project(project_id="GL07-001")
        contract = self.make_contract(project, "HT-GL07", end_date=date(2026, 2, 5))

        # 正向：UTC 2026-01-31 17:00 = 北京时间 2026-02-01 01:00
        # 若取 UTC 日期，「今天」会早一天，剩余天数会多算 1 天
        with mock.patch(
            "django.utils.timezone.now",
            return_value=datetime(2026, 1, 31, 17, 0, tzinfo=dt_timezone.utc),
        ):
            body = self.client.get("/api/warning/contract-expiry/", {"days": "10"}).json()
            row = next(item for item in body["list"] if item["contract_code"] == "HT-GL07")
            self.assertEqual(row["remaining_days"], 4, body)
            self.assertEqual(body["total_count"], 1)

            # 本月/今天同源：导出文件名取本地日期
            response = self.client.get("/api/car-projects/export-excel/")
            self.assertEqual(response.status_code, 200)
            self.assertIn("20260201", unquote(response["Content-Disposition"]))

        # 反向：同一 UTC 日内（北京时间 23:00）本地日期与 UTC 日期一致，剩余天数不得凭空 +1
        with mock.patch(
            "django.utils.timezone.now",
            return_value=datetime(2026, 1, 31, 15, 0, tzinfo=dt_timezone.utc),
        ):
            body = self.client.get("/api/warning/contract-expiry/", {"days": "10"}).json()
            row = next(item for item in body["list"] if item["contract_code"] == "HT-GL07")
            self.assertEqual(row["remaining_days"], 5, body)
            response = self.client.get("/api/car-projects/export-excel/")
            self.assertIn("20260131", unquote(response["Content-Disposition"]))

        self.assertTrue(CarContract.objects.filter(pk=contract.pk).exists())

    # -------------------------------------------------------------------- 金额

    def test_GL_08(self):
        """金额是精确小数：非负、两位、Decimal 求和、负数拒绝而不是取绝对值。"""
        project = self.make_project(project_id="GL08-001")
        payload = {
            "project_id": "GL08-001",
            "period_start": "2026-01-01",
            "period_end": "2026-01-31",
            "fee_type": self.fee_type.pk,
            "amount": "2023.57",
        }
        response = self.client.post(CAR_SETTLEMENTS, payload, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["amount"], "2023.57")

        # 正向：库里是两位小数的 Decimal，不是 float
        stored = CarSettlement.objects.get(pk=response.json()["id"]).amount
        self.assertIsInstance(stored, Decimal)
        self.assertEqual(stored, Decimal("2023.57"))
        self.assertEqual(stored.as_tuple().exponent, -2)

        # 正向：精确相加（0.10 + 0.20 = 0.30，float 会给 0.30000000000000004）
        self.make_project(project_id="GL08-SUM")
        for amount in ("0.10", "0.20"):
            response = self.client.post(
                CAR_SETTLEMENTS,
                {**payload, "project_id": "GL08-SUM", "amount": amount},
                format="json",
            )
            self.assertEqual(response.status_code, 201, response.content)
        summary = self.client.get(CAR_SETTLEMENTS, {"project_id": "GL08-SUM"}).json()["summary"]
        self.assertEqual(summary["total_amount"], "0.30")
        self.assertEqual(summary["count"], 2)

        # 正向：12 位总长的上限值可以被接受
        response = self.client.post(
            CAR_SETTLEMENTS, {**payload, "amount": "9999999999.99"}, format="json"
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["amount"], "9999999999.99")

        # 反向：负数拒绝，且没有按绝对值落库
        response = self.client.post(CAR_SETTLEMENTS, {**payload, "amount": "-1.00"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("金额不能为负数", response.json()["amount"][0])
        self.assertFalse(CarSettlement.objects.filter(amount=Decimal("1.00")).exists())

        # 反向：三位小数、超范围、float 请求体都拒绝
        response = self.client.post(CAR_SETTLEMENTS, {**payload, "amount": "1.234"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("amount", response.json())
        response = self.client.post(
            CAR_SETTLEMENTS, {**payload, "amount": "12345678901.00"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("amount", response.json())
        response = self.client.post(CAR_SETTLEMENTS, {**payload, "amount": 2023.57}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("金额请用字符串", response.json()["amount"][0])

    def test_GL_09(self):
        """金额输出分场景：接口字符串，Excel 数值单元格，精度一处不降。"""
        project = self.make_project(project_id="GL09-001")
        response = self.client.post(
            CAR_SETTLEMENTS,
            {
                "project_id": "GL09-001",
                "period_start": "2026-01-01",
                "period_end": "2026-01-31",
                "fee_type": self.fee_type.pk,
                "amount": "2023.57",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)

        # 正向：单据与列表合计都是字符串
        detail = self.client.get(f"{CAR_SETTLEMENTS}{response.json()['id']}/").json()
        self.assertIsInstance(detail["amount"], str)
        self.assertEqual(detail["amount"], "2023.57")
        summary = self.client.get(CAR_SETTLEMENTS, {"project_id": "GL09-001"}).json()["summary"]
        self.assertIsInstance(summary["total_amount"], str)

        # 正向：导出写数值单元格，且值仍是正确舍入的两位小数
        response = self.client.get("/api/car-settlements/export-excel/")
        self.assertEqual(response.status_code, 200)
        sheet = load_workbook(BytesIO(response.content)).active
        headers = [cell.value for cell in sheet[1]]
        column = headers.index("金额")
        cell = sheet.cell(row=2, column=column + 1)
        self.assertEqual(cell.data_type, "n")           # 数值，不是文本
        self.assertEqual(cell.number_format, "0.00")
        self.assertEqual(Decimal(str(cell.value)), Decimal("2023.57"))

        # 反向：导出的数值求和不得与接口合计分叉（先转 float 再格式化就会分叉）
        self.assertEqual(Decimal(str(cell.value)), Decimal(summary["total_amount"]))
        self.assertNotIn("2023.5699", str(cell.value))
        self.assertEqual(sheet.max_row, 2)

    def test_GL_10(self):
        """列表合计口径是「筛选后全量」，不是当前页。"""
        first = self.make_project(project_id="GL10-A")
        second = self.make_project(project_id="GL10-B")
        for _ in range(25):
            self.make_settlement(first, amount=Decimal("1.00"))
        for _ in range(3):
            self.make_settlement(second, amount=Decimal("5.00"))

        # 正向：一页 20 行，合计仍是 25 条全量
        body = self.client.get(
            CAR_SETTLEMENTS, {"project_id": "GL10-A", "page": 1, "page_size": 20}
        ).json()
        self.assertEqual(len(body["results"]), 20)
        self.assertEqual(body["summary"]["count"], 25)
        self.assertEqual(body["summary"]["total_amount"], "25.00")

        # 反向：合计不得是当前页之和（20 行的合计是 20.00）
        page_sum = sum(Decimal(row["amount"]) for row in body["results"])
        self.assertEqual(page_sum, Decimal("20.00"))
        self.assertNotEqual(Decimal(body["summary"]["total_amount"]), page_sum)

        # 反向：翻页后合计不变，且筛选条件确实缩小口径
        page_two = self.client.get(
            CAR_SETTLEMENTS, {"project_id": "GL10-A", "page": 2, "page_size": 20}
        ).json()
        self.assertEqual(page_two["summary"]["count"], 25)
        self.assertEqual(page_two["summary"]["total_amount"], "25.00")
        filtered = self.client.get(
            CAR_SETTLEMENTS, {"project_id": "GL10-B"}
        ).json()["summary"]
        self.assertEqual(filtered["count"], 3)
        self.assertEqual(filtered["total_amount"], "15.00")

    # ---------------------------------------------------------------- 空值默认值

    def test_GL_11(self):
        """空值存 NULL；只有「标识」「合作模式」把 NULL 显示成「未设置」。"""
        response = self.client.post(
            CAR_PROJECTS,
            {
                "project_id": "GL11-001",
                "project_name": "空值站点",
                "platform_tag": "   ",
                "cooperation_mode": "未设置",
                "address": "",
                "city": "   ",
                "remark": "   ",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()

        # 正向：这两个字段回显「未设置」
        self.assertEqual(body["platform_tag"], "未设置")
        self.assertEqual(body["cooperation_mode"], "未设置")

        # 正向：两个字段的空值写法（空串 / 纯空白 / 「未设置」）一律落 NULL
        for field in ("platform_tag", "cooperation_mode"):
            for value in ("", "   ", "未设置"):
                self.seq += 1
                response = self.client.post(
                    CAR_PROJECTS,
                    {
                        "project_id": f"GL11-{field}-{self.seq}",
                        "project_name": "空值变体",
                        field: value,
                    },
                    format="json",
                )
                self.assertEqual(response.status_code, 201, (field, value, response.content))
                self.assertIsNone(
                    getattr(CarProject.objects.get(pk=response.json()["id"]), field),
                    (field, value),
                )
                self.assertEqual(response.json()[field], "未设置")

        # 反向：「未设置」不得扩散到地址、备注、市
        self.assertIsNone(body["address"])
        self.assertIsNone(body["remark"])
        self.assertIsNone(body["city"])

        # 正向：库里统一是 NULL，不是空字符串
        item = CarProject.objects.get(pk=body["id"])
        for field in ("platform_tag", "cooperation_mode", "address", "city", "remark"):
            self.assertIsNone(getattr(item, field), field)

        # 反向：其它表的可空文本空值输出 null（不是「未设置」）
        response = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart("GL11-001", "HT-GL11", party_b="", party_c="   "),
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.content)
        detail = response.json()
        self.assertIsNone(detail["party_b"])
        self.assertIsNone(detail["party_c"])
        self.assertIsNone(detail["remark"])
        stored_contract = CarContract.objects.get(pk=detail["id"])
        self.assertIsNone(stored_contract.party_b)
        self.assertIsNone(stored_contract.party_c)

        # 反向：每一张表的可空文本都按同一口径归一——纯空白也是 NULL
        partner = BusinessPartner.objects.create(name="口径公司", remark=None)
        response = self.client.patch(
            f"{PARTNERS}{partner.pk}/", {"remark": "   "}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIsNone(BusinessPartner.objects.get(pk=partner.pk).remark)
        self.assertIsNone(response.json()["remark"])

        # （类型字典的 remark 是这条规则的反例，见 docs/发现与待办.md F-41）
        response = self.client.patch(
            f"{TYPES}{self.fee_type.pk}/", {"remark": "   "}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content)
        type_remark = BusinessType.objects.get(pk=self.fee_type.pk).remark
        self.assertIsNone(type_remark, "类型字典 remark 纯空白应落 NULL（GL-11）")
        self.assertIsNone(response.json()["remark"])

    def test_GL_12(self):
        """空值不等于零值：省略走默认值，显式空必须报错而不是静默填 0/false。"""
        project = self.make_project(project_id="GL12-001")
        base = {
            "project_id": "GL12-001",
            "period_start": "2026-01-01",
            "period_end": "2026-01-31",
            "fee_type": self.fee_type.pk,
        }
        response = self.client.post(CAR_SETTLEMENTS, base, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        created = CarSettlement.objects.get(pk=response.json()["id"])

        # 正向：省略字段按文档化默认值落库（金额 0、is_paid false），文本空值是 NULL
        self.assertEqual(created.amount, Decimal("0.00"))
        self.assertFalse(created.is_paid)
        self.assertIsNone(created.remark)

        # 反向：显式空串不得被静默替换成 0 / false
        for payload in ({"amount": ""}, {"amount": None}, {"is_paid": ""}, {"is_paid": None}):
            response = self.client.patch(
                f"{CAR_SETTLEMENTS}{created.pk}/", payload, format="json"
            )
            self.assertEqual(response.status_code, 400, payload)
            created.refresh_from_db()
            self.assertEqual(created.amount, Decimal("0.00"))
            self.assertFalse(created.is_paid)

        # 正向：可空文本显式 null 是「清空」，允许
        response = self.client.patch(
            f"{CAR_SETTLEMENTS}{created.pk}/", {"remark": None}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["remark"])

        # 反向：PUT 必须提交全部可写字段，省略即 400（默认值不再兜底）
        response = self.client.put(
            f"{CAR_SETTLEMENTS}{created.pk}/",
            {"project_id": "GL12-001", "fee_type": self.fee_type.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("period_start", response.json())
        self.assertIn("amount", response.json())
        created.refresh_from_db()
        self.assertEqual(created.amount, Decimal("0.00"))

    def test_GL_13(self):
        """布尔按语义解析：false/0/no/off 是假；未提交不得被当成停用。"""
        project = self.make_project(project_id="GL13-001")
        settlement = self.make_settlement(project)

        # 正向：各种假值都解析为假
        for value in ("false", "0", "no", "off", "FALSE", " off "):
            response = self.client.patch(
                f"{CAR_SETTLEMENTS}{settlement.pk}/", {"is_paid": value}, format="json"
            )
            self.assertEqual(response.status_code, 200, (value, response.content))
            self.assertFalse(response.json()["is_paid"], value)

        # 正向：真值解析为真（同一字段的另一侧）
        response = self.client.patch(
            f"{CAR_SETTLEMENTS}{settlement.pk}/",
            {"is_paid": "true", "paid_date": "2026-02-01"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()["is_paid"])

        # 反向：认不出的布尔值 400，不静默当假
        response = self.client.patch(
            f"{CAR_SETTLEMENTS}{settlement.pk}/", {"is_paid": "maybe"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("is_paid", response.json())

        # 反向：未提交 is_active 不等于停用（新建默认启用）；显式 "false" 才停用
        response = self.client.post(
            TYPES, {"name": "默认启用类型", "scope": "settlement"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["is_active"])
        response = self.client.post(
            TYPES, {"name": "显式停用类型", "scope": "settlement", "is_active": "false"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.json()["is_active"])

        # 正向：查询串的 false 也是假，筛选结果只含未付
        paid = self.make_settlement(project, is_paid=True, paid_date=date(2026, 2, 1))
        unpaid = self.make_settlement(project)
        body = self.client.get(CAR_SETTLEMENTS, {"project_id": "GL13-001", "is_paid": "false"}).json()
        ids = {row["id"] for row in body["results"]}
        self.assertIn(unpaid.pk, ids)
        self.assertNotIn(paid.pk, ids)

    # ---------------------------------------------------------------- 写入只读

    def test_GL_14(self):
        """系统字段不可写：created_at/updated_at 系统维护，created_by 服务端写入。"""
        project = self.make_project(project_id="GL14-001")
        response = self.client.patch(
            f"{CAR_PROJECTS}{project.pk}/",
            {"created_at": "2020-01-01T00:00:00+08:00"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("created_at", response.json())

        # 正向：created_by 由服务端写入当前登录用户
        response = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart("GL14-001", "HT-GL14"),
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()
        self.assertEqual(body["created_by"], self.user.pk)
        self.assertEqual(body["created_by_name"], "审计员")

        # 反向：客户端不可写、不可改录入人
        response = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart("GL14-001", "HT-GL14B", created_by=self.other.pk),
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("created_by", response.json())
        response = self.client.patch(
            f"{CAR_CONTRACTS}{body['id']}/", {"created_by": self.other.pk}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("created_by", response.json())

        # 正向：普通编辑不改录入人，updated_at 由系统维护
        response = self.client.patch(
            f"{CAR_CONTRACTS}{body['id']}/", {"deposit_amount": "100.00"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content)
        stored = CarContract.objects.get(pk=body["id"])
        self.assertEqual(stored.created_by_id, self.user.pk)
        self.assertNotEqual(response.json()["updated_at"], body["updated_at"])

    def test_GL_15(self):
        """附件四件套只读：普通新增/编辑/批量更新都不接受，只有上传接口能写。"""
        project = self.make_project(project_id="GL15-001")

        # 反向：普通新增带 file_name → 400，不静默忽略
        response = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart(
                "GL15-001",
                "HT-GL15",
                _upload_name="uploaded.txt",
                file_name="hack.txt",
                file_path="x/hack.txt",
            ),
            format="multipart",
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("file_name", response.json())

        # 正向：不带四件套的新增成功，四件套由上传环节生成
        response = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart("GL15-001", "HT-GL15-OK", _upload_name="real.txt"),
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.content)
        created = response.json()
        self.assertEqual(created["file_name"], "real.txt")
        self.assertTrue(created["file_path"])
        self.assertGreater(created["file_size"], 0)

        # 反向：编辑接口拒收四件套
        for payload in ({"file_size": 1}, {"file_uploaded_at": "2020-01-01T00:00:00+08:00"}):
            response = self.client.patch(
                f"{CAR_CONTRACTS}{created['id']}/", payload, format="json"
            )
            self.assertEqual(response.status_code, 400, payload)
            self.assertIn(list(payload)[0], response.json())

        # 反向：批量更新 data 里也不接受
        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "HT-GL15-OK", "update_all": True, "data": {"file_path": "x/y"}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("file_path", json.dumps(response.json(), ensure_ascii=False))

        # 正向：上传接口是唯一允许写四件套的路径
        response = self.client.post(
            f"{CAR_CONTRACTS}{created['id']}/upload-file/",
            {"file": self.upload("replaced.txt")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(CarContract.objects.get(pk=created["id"]).file_name, "replaced.txt")

        # 反向：项目文件编辑同样拒绝附件字段
        project_file = self.make_project_file(project)
        response = self.client.patch(
            f"{CAR_FILES}{project_file.pk}/", {"file_name": "x.pdf"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("file_name", response.json())

    def test_GL_16(self):
        """未知字段必须拒绝：400 并列出字段名，不得静默保存。"""
        # 反向：拼错的字段名 400 且点名
        response = self.client.post(
            CAR_PROJECTS,
            {"project_id": "GL16-001", "project_name": "拼错", "project_idd": "typo"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("project_idd", response.json())
        self.assertFalse(CarProject.objects.filter(project_id="GL16-001").exists())

        # 反向：只读字段出现即 400，也点名
        project = self.make_project(project_id="GL16-002")
        response = self.client.patch(
            f"{CAR_PROJECTS}{project.pk}/", {"owner_name": "张三"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("owner_name", response.json())

        # 反向：编辑时未知字段不改变原值
        settlement = self.make_settlement(project, amount=Decimal("7.00"))
        response = self.client.patch(
            f"{CAR_SETTLEMENTS}{settlement.pk}/", {"amout": "99.00"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("amout", response.json())
        settlement.refresh_from_db()
        self.assertEqual(settlement.amount, Decimal("7.00"))

        # 正向：写对了字段名就能保存，说明拒绝只针对未声明字段
        response = self.client.patch(
            f"{CAR_SETTLEMENTS}{settlement.pk}/", {"amount": "8.00"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["amount"], "8.00")

    def test_GL_17(self):
        """绕过 save() 的更新必须刷新 updated_at；last_active_at 心跳是唯一例外。"""
        project = self.make_project(project_id="GL17-001")
        frozen = datetime(2020, 1, 1, tzinfo=dt_timezone.utc)
        CarProject.objects.filter(pk=project.pk).update(updated_at=frozen)

        # 正向：业务编辑会刷新 updated_at
        response = self.client.patch(
            f"{CAR_PROJECTS}{project.pk}/", {"remark": "改了备注"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content)
        refreshed = CarProject.objects.get(pk=project.pk).updated_at
        self.assertGreater(refreshed, frozen)

        # 反向/例外：心跳写入 last_active_at，不产生审计、不影响业务记录
        logs_before = OperationLog.objects.count()
        response = self.client.post(
            "/api/auth/login/", {"username": "gl-user", "password": "Pass#2026"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIsNotNone(User.objects.get(pk=self.user.pk).last_active_at)
        self.assertEqual(OperationLog.objects.count(), logs_before)

        # 反向：全仓库不得存在「绕过 save() 且不刷新 updated_at」的业务更新
        offenders = []
        for path in (BASE_DIR / "csmp").rglob("*.py"):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r"\.objects[^\n]*\.update\(", line) and "last_active_at" not in line:
                    offenders.append(f"{path.relative_to(BASE_DIR)}:{number}: {line.strip()}")
        self.assertEqual(
            offenders,
            [],
            "queryset.update() 必须显式写入 updated_at（last_active_at 心跳除外）：%s" % offenders,
        )

    # -------------------------------------------------------------------- 错误

    def test_GL_18(self):
        """用户输入错误一律 4xx + 中文可读原因，字段级错误指向具体字段。"""
        project = self.make_project(project_id="GL18-001")
        contract = self.make_contract(project, "HT-GL18")
        settlement = self.make_settlement(project)

        cases = [
            (
                "非法筛选枚举",
                lambda: self.client.get(CAR_PROJECTS, {"status": "不存在状态"}),
                "status",
            ),
            (
                "非法日期参数",
                lambda: self.client.get(CAR_SETTLEMENTS, {"period_start": "not-a-date"}),
                "period_start",
            ),
            (
                "非法分页",
                lambda: self.client.get(CAR_CONTRACTS, {"page": "abc"}),
                "page",
            ),
            (
                "金额类型错误",
                lambda: self.client.patch(
                    f"{CAR_SETTLEMENTS}{settlement.pk}/", {"amount": -1}, format="json"
                ),
                "amount",
            ),
            (
                "字段级必填",
                lambda: self.client.post(CAR_SETTLEMENTS, {"project_id": "GL18-001"}, format="json"),
                "fee_type",
            ),
            (
                "资源不存在",
                lambda: self.client.get(f"{CAR_CONTRACTS}999999/"),
                "error",
            ),
            (
                "非法时间点",
                lambda: self.client.post(
                    CAR_PROJECTS,
                    {
                        "project_id": "GL18-BADTIME",
                        "project_name": "坏时间",
                        "built_at": "2023-12-09 25:00:00",
                    },
                    format="json",
                ),
                "built_at",
            ),
        ]
        chinese = re.compile(r"[\u4e00-\u9fff]")
        for label, call, key in cases:
            response = call()
            self.assertGreaterEqual(response.status_code, 400, label)
            self.assertLess(response.status_code, 500, label)      # 不得用 500 暴露输入错误
            self.assertIn(key, response.json(), label)
            text = json.dumps(response.json(), ensure_ascii=False)
            self.assertTrue(chinese.search(text), (label, text))

        # 正向：合法输入正常 2xx，说明 4xx 判定没有过度触发
        response = self.client.patch(
            f"{CAR_SETTLEMENTS}{settlement.pk}/", {"amount": "1.00"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.client.get(f"{CAR_CONTRACTS}{contract.pk}/").status_code, 200)

        # 反向：错误体是 JSON，不返回 HTML
        response = self.client.get(CAR_PROJECTS, {"status": "nope"})
        self.assertIn("application/json", response["Content-Type"])
        self.assertNotIn(b"<html", response.content.lower())

    def test_GL_19(self):
        """拒绝要说清卡在哪：四类引用逐一给数、合同给结算数、类型给分布、撤场给前 5 个编号。"""
        # 正向：项目四类引用逐一给数
        project = self.make_project(project_id="GL19-001")
        contract = self.make_contract(project, "HT-GL19")
        self.make_settlement(project, contract=contract)
        self.make_investment(project)
        self.make_project_file(project)
        response = self.client.delete(f"{CAR_PROJECTS}{project.pk}/")
        self.assertEqual(response.status_code, 400)
        message = response.json()["error"]
        for label in ("合同", "结算", "投入", "项目文件"):
            self.assertIn(f"{label} 1 条", message)

        # 正向：合同删除被拒要给出结算条数
        response = self.client.delete(f"{CAR_CONTRACTS}{contract.pk}/")
        self.assertEqual(response.status_code, 400)
        self.assertIn("1 条", response.json()["error"])
        self.assertIn("结算", response.json()["error"])

        # 正向：类型删除被拒给出合计与分布
        response = self.client.delete(f"{TYPES}{self.fee_type.pk}/")
        self.assertEqual(response.status_code, 400)
        type_message = response.json()["error"]
        self.assertIn("1 条记录使用", type_message)
        self.assertIn("汽车结算", type_message)

        # 正向：撤场被拒给出进行中合同数量与前 5 个编号
        busy = self.make_project(project_id="GL19-BUSY")
        codes = [f"HT-GL19-{index}" for index in range(1, 7)]
        for code in codes:
            self.make_contract(busy, code)
        response = self.client.patch(
            f"{CAR_PROJECTS}{busy.pk}/",
            {"status": "已撤场", "end_at": "2026-06-01T00:00:00+08:00"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        withdraw_message = response.json()["error"]
        self.assertIn("6 份进行中合同", withdraw_message)
        for code in codes[:5]:
            self.assertIn(code, withdraw_message)
        self.assertNotIn(codes[5], withdraw_message)      # 只给前 5 个
        self.assertIn("等", withdraw_message)

        # 正向：「类型不存在」指路类型字典
        response = self.client.post(
            CAR_SETTLEMENTS,
            {
                "project_id": "GL19-001",
                "period_start": "2026-01-01",
                "period_end": "2026-01-31",
                "fee_type": 999999,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("类型字典", response.json()["fee_type"][0])

        # 反向：往来单位不提供删除，且拒绝文案说明「不能删、请停用」
        partner = BusinessPartner.objects.create(name="不给删的公司")
        response = self.client.delete(f"{PARTNERS}{partner.pk}/")
        self.assertEqual(response.status_code, 405)
        self.assertIn("停用", response.json()["error"])

        # 反向：被拒的 400 不得是「无上下文」的空错误
        for text in (message, type_message, withdraw_message):
            self.assertGreater(len(text), 8, text)

    # ---------------------------------------------------------------- 写入路径

    def test_GL_21(self):
        """批量等于单条 N 次调用：校验一致、整批原子；失败原子性不同不是第二套规则。"""
        first = self.make_project(project_id="GL21-A")
        second = self.make_project(project_id="GL21-B")

        # 反向：批量任一条失败 → 整批回滚、零条落库
        before = CarContract.objects.count()
        response = self.client.post(
            "/api/car-contracts/batch-create/",
            {
                **self.contract_multipart("GL21-A", "HT-GL21"),
                "project_ids": json.dumps(["GL21-A", "GL21-B", "GL21-MISSING"]),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(CarContract.objects.count(), before)

        # 正向：手工逐条则保留此前成功的记录（差异只在失败原子性）
        ok = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart("GL21-A", "HT-GL21"),
            format="multipart",
        )
        self.assertEqual(ok.status_code, 201, ok.content)
        bad = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart("GL21-MISSING", "HT-GL21"),
            format="multipart",
        )
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(CarContract.objects.filter(contract_code="HT-GL21").count(), 1)

        # 正向：同一个值两条路径校验结果完全相同（错误文案逐字一致）
        single = self.client.patch(
            f"{CAR_CONTRACTS}{ok.json()['id']}/", {"deposit_amount": "-1.00"}, format="json"
        )
        self.assertEqual(single.status_code, 400)
        single_message = single.json()["deposit_amount"][0]
        batch = self.client.put(
            "/api/car-contracts/batch-update/",
            {
                "contract_code": "HT-GL21",
                "update_all": True,
                "data": {"deposit_amount": "-1.00"},
            },
            format="json",
        )
        self.assertEqual(batch.status_code, 400)
        detail = batch.json()["errors"][0]["detail"]
        self.assertEqual(detail["deposit_amount"][0], single_message)

        # 正向：合法值两条路径结果相同
        batch_ok = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "HT-GL21", "update_all": True, "data": {"deposit_amount": "123.45"}},
            format="json",
        )
        self.assertEqual(batch_ok.status_code, 200, batch_ok.content)
        self.assertEqual(batch_ok.json()[0]["deposit_amount"], "123.45")
        other = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart("GL21-B", "HT-GL21B"),
            format="multipart",
        )
        self.assertEqual(other.status_code, 201)
        single_ok = self.client.patch(
            f"{CAR_CONTRACTS}{other.json()['id']}/", {"deposit_amount": "123.45"}, format="json"
        )
        self.assertEqual(single_ok.status_code, 200)
        self.assertEqual(single_ok.json()["deposit_amount"], "123.45")

        # 反向：批量更新 data 禁止 project_id（CT-31 是唯一允许的差异）
        response = self.client.put(
            "/api/car-contracts/batch-update/",
            {"contract_code": "HT-GL21", "update_all": True, "data": {"project_id": "GL21-B"}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("改站点请用单条编辑", json.dumps(response.json(), ensure_ascii=False))

        self.assertTrue(CarContract.objects.filter(project=first).exists())
        self.assertFalse(CarContract.objects.filter(project=second, contract_code="HT-GL21").exists())

    def test_GL_22(self):
        """一条规则只有一处落点：撤场闸门、类型 scope、审计写入都只有一份实现。"""
        # 正向：四个模块引用的是同一个函数对象
        for module in (contracts, settlements, investments, project_files):
            self.assertIs(module.project_gate_violation, gates.project_gate_violation, module.__name__)
            self.assertIs(module.validate_business_type, type_api.validate_business_type, module.__name__)
            self.assertIs(module.write_log, audit_write_log, module.__name__)
        self.assertIs(contracts.validate_project_gate, gates.validate_project_gate)

        # 反向：源码里这些规则只定义一次，没有第二份副本
        definitions = {
            "project_gate_violation": "gates.py",
            "validate_business_type": "types.py",
            "diff_changes": "audit.py",
        }
        for name, expected_file in definitions.items():
            homes = []
            for path in (BASE_DIR / "csmp").rglob("*.py"):
                if re.search(rf"^def {name}\(", path.read_text(encoding="utf-8"), re.MULTILINE):
                    homes.append(path.name)
            self.assertEqual(homes, [expected_file], f"{name} 应只有一处实现，实际 {homes}")

        # 正向：不同入口得到同一判定与同一文案骨架（只有业务名词不同）
        withdrawn = self.make_project(
            project_id="GL22-W", project_name="撤场站点", status="已撤场", end_at=timezone.now()
        )
        contract_resp = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart("GL22-W", "HT-GL22"),
            format="multipart",
        )
        settlement_resp = self.client.post(
            CAR_SETTLEMENTS,
            {
                "project_id": "GL22-W",
                "period_start": "2026-01-01",
                "period_end": "2026-01-31",
                "fee_type": self.fee_type.pk,
            },
            format="json",
        )
        self.assertEqual(contract_resp.status_code, 400)
        self.assertEqual(settlement_resp.status_code, 400)
        contract_message = contract_resp.json()["project_id"][0]
        settlement_message = settlement_resp.json()["project_id"][0]
        self.assertIn("项目「撤场站点」已撤场，不能新增", contract_message)
        self.assertIn("项目「撤场站点」已撤场，不能新增", settlement_message)
        self.assertIn("合同", contract_message)
        self.assertIn("结算", settlement_message)
        self.assertEqual(withdrawn.pk, CarProject.objects.get(project_id="GL22-W").pk)

    def test_GL_23(self):
        """is_active 只属于被候选引用的实体，且不与业务状态表达同一件事。"""
        # 正向：项目不需要 is_active（status 已表达可用性）
        project_fields = {field.name for field in CarProject._meta.get_fields()}
        self.assertNotIn("is_active", project_fields)
        with self.assertRaises(FieldDoesNotExist):
            CarProject._meta.get_field("is_active")
        self.assertIn("status", project_fields)

        # 正向：被引用为候选的实体有 is_active
        for model in (BusinessPartner, BusinessType, User):
            self.assertIn("is_active", {field.name for field in model._meta.get_fields()}, model.__name__)

        # 反向：项目出参与导出都不得凭空出现 is_active
        project = self.make_project(project_id="GL23-001")
        self.assertNotIn("is_active", self.client.get(f"{CAR_PROJECTS}{project.pk}/").json())
        headers, _rows = self.export_sheet("/api/car-projects/export-excel/")
        self.assertNotIn("启用", headers)

        # 正向：类型停用必须拦住新增
        fee_type = BusinessType.objects.create(name="停用费用", scope="settlement")
        response = self.client.patch(f"{TYPES}{fee_type.pk}/", {"is_active": "false"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        payload = {
            "project_id": "GL23-001",
            "period_start": "2026-01-01",
            "period_end": "2026-01-31",
            "fee_type": fee_type.pk,
        }
        response = self.client.post(CAR_SETTLEMENTS, payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("停用", response.json()["fee_type"][0])

        # 正向：重新启用后放行
        self.client.patch(f"{TYPES}{fee_type.pk}/", {"is_active": True}, format="json")
        self.assertEqual(self.client.post(CAR_SETTLEMENTS, payload, format="json").status_code, 201)

        # 反向：停用实体不再出现在候选下拉，但仍留在管理列表
        partner = BusinessPartner.objects.create(name="停用公司", is_active=False)
        active = self.client.get("/api/business-partners/active/").json()["items"]
        self.assertNotIn(partner.pk, [item["id"] for item in active])
        listed = self.client.get(PARTNERS).json()["results"]
        self.assertIn(partner.pk, [item["id"] for item in listed])

    # ------------------------------------------------------------ 职责边界/约束

    def test_GL_24(self):
        """业务台账不是财务系统：不做凭证、账龄、合并报表、按单位汇总、往来对账。"""
        finance_paths = (
            "/api/vouchers/",
            "/api/aging/",
            "/api/consolidated-reports/",
            "/api/reports/aging/",
            "/api/business-partners/summary/",
            "/api/reconciliation/",
        )
        # 反向：这些财务加工端点一律不存在（不注册即 404）
        for path in finance_paths:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 404, path)
            self.assertIn("error", response.json(), path)

        project = self.make_project(project_id="GL24-001")
        self.make_settlement(project, amount=Decimal("11.00"))

        # 反向：不得给列表加「按维度加总」的参数
        for params in ({"group_by": "payee_name"}, {"payee_name": "某公司"}):
            response = self.client.get(CAR_SETTLEMENTS, params)
            self.assertEqual(response.status_code, 400, params)
            self.assertIn(list(params)[0], response.json())

        # 正向：合计只有台账级四项，没有按单位/维度拆分
        summary = self.client.get(CAR_SETTLEMENTS, {"project_id": "GL24-001"}).json()["summary"]
        self.assertEqual(
            set(summary), {"count", "total_amount", "paid_amount", "unpaid_amount"}
        )

        # 正向：需要「按维度加总」时用导出，在系统外做
        response = self.client.get("/api/car-settlements/export-excel/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml", response["Content-Type"])

    def test_GL_25(self):
        """数据完整性由数据库约束兜底：外键必须是真的数据库约束。"""
        # 正向：每个外键列都能在数据库约束里找到
        models_to_check = [model for model in apps.get_models() if model._meta.app_label == "csmp"]
        missing = []
        with connection.cursor() as cursor:
            for model in models_to_check:
                table = model._meta.db_table
                constraints = connection.introspection.get_constraints(cursor, table)
                fk_columns = {
                    column
                    for info in constraints.values()
                    if info.get("foreign_key")
                    for column in info["columns"]
                }
                for field in model._meta.fields:
                    if field.is_relation and field.many_to_one:
                        if field.column not in fk_columns:
                            missing.append(f"{table}.{field.column}")
        self.assertEqual(missing, [], "以下外键只有模型声明、数据库没有约束：%s" % missing)

        # 正向：外键列名与业务编号分离（project_ref 指向 id）
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(cursor, "car_contracts")
        fk_targets = [info["foreign_key"] for info in constraints.values() if info.get("foreign_key")]
        self.assertIn(("car_projects", "id"), fk_targets)

        # 反向：绕过应用层直接造悬空引用，数据库必须拒绝
        # （测试连接把外键检查推迟到 check_constraints：SQLite 用 PRAGMA 校验，
        #   PostgreSQL 用 SET CONSTRAINTS ALL IMMEDIATE 当场暴露）
        project = self.make_project(project_id="GL25-001")
        settlement = self.make_settlement(project)
        rejected = False
        try:
            with transaction.atomic():
                CarSettlement.objects.filter(pk=settlement.pk).update(project_id=99999999)
                connection.check_constraints()
        except IntegrityError:
            rejected = True
        self.assertTrue(rejected, "数据库未拦截悬空的 project_ref")
        self.assertEqual(CarSettlement.objects.get(pk=settlement.pk).project_id, project.pk)

    def test_GL_25a(self):
        """指向系统用户表的 15 个外键一律 PROTECT。"""
        user_model = apps.get_model("csmp", "User")
        user_fks = []
        for model in apps.get_models():
            if model._meta.app_label != "csmp":
                continue
            for field in model._meta.get_fields():
                if isinstance(field, models.ForeignKey) and field.related_model is user_model:
                    user_fks.append((model, field))

        # 正向：数量恰为 15，且全部 PROTECT
        self.assertEqual(len(user_fks), 15, [f"{m.__name__}.{f.name}" for m, f in user_fks])
        for model, field in user_fks:
            self.assertIs(
                field.remote_field.on_delete,
                models.PROTECT,
                f"{model.__name__}.{field.name}",
            )

        # 反向：没有 SET_NULL / CASCADE 混入
        bad = [
            f"{model.__name__}.{field.name}"
            for model, field in user_fks
            if field.remote_field.on_delete in (models.SET_NULL, models.CASCADE)
        ]
        self.assertEqual(bad, [])

        # 反向：被单据引用的用户删不掉（数据库与 ORM 双向兜底）
        project = self.make_project(project_id="GL25A-001", owner=self.user)
        with self.assertRaises(ProtectedError):
            User.objects.filter(pk=self.user.pk).delete()
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())
        self.assertTrue(CarProject.objects.filter(pk=project.pk).exists())

    # ---------------------------------------------------------------- 唯一性

    def test_GL_26(self):
        """字符串唯一性区分大小写、先去首尾空白；唯一范围各不相同。"""
        # 正向：大小写不同是两条记录
        upper = self.client.post(
            CAR_PROJECTS, {"project_id": "SMOKE-CAR", "project_name": "大写"}, format="json"
        )
        lower = self.client.post(
            CAR_PROJECTS, {"project_id": "smoke-car", "project_name": "小写"}, format="json"
        )
        self.assertEqual(upper.status_code, 201, upper.content)
        self.assertEqual(lower.status_code, 201, lower.content)
        self.assertEqual(CarProject.objects.filter(project_id__in=["SMOKE-CAR", "smoke-car"]).count(), 2)

        # 反向：首尾空白先归一，归一后重复即拒
        response = self.client.post(
            CAR_PROJECTS, {"project_id": "  SMOKE-CAR  ", "project_name": "带空格"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("project_id", response.json())

        # 正向：合同编号按 (站点, 编号) 组合唯一——同编号跨站点合法
        first = self.make_project(project_id="GL26-A")
        second = self.make_project(project_id="GL26-B")
        for project, code in ((first, "HT-01"), (second, "HT-01")):
            response = self.client.post(
                CAR_CONTRACTS,
                self.contract_multipart(project.project_id, code),
                format="multipart",
            )
            self.assertEqual(response.status_code, 201, response.content)
        # 反向：同一站点同编号（区分大小写）——完全相同拒绝、大小写不同放行
        response = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart("GL26-B", "HT-01"),
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("contract_code", response.json())
        response = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart("GL26-B", "ht-01"),
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.content)
        response = self.client.post(
            CAR_CONTRACTS,
            self.contract_multipart("GL26-B", " HT-01 "),
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)

        # 正向：类型按 (name, scope)——同名不同适用范围合法
        type_a = self.client.post(TYPES, {"name": "Fee", "scope": "settlement"}, format="json")
        type_b = self.client.post(TYPES, {"name": "Fee", "scope": "investment"}, format="json")
        type_c = self.client.post(TYPES, {"name": "fee", "scope": "settlement"}, format="json")
        self.assertEqual((type_a.status_code, type_b.status_code, type_c.status_code), (201, 201, 201))
        # 反向：同名同适用范围（含首尾空白归一后）拒绝
        response = self.client.post(TYPES, {"name": " Fee ", "scope": "settlement"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.json())

        # 正向：往来单位按 (name, bank_account)——同名不同账号（区分大小写）合法
        cases = [("同名公司", "ABC"), ("同名公司", "abc"), ("同名公司", None)]
        for name, account in cases:
            payload = {"name": name} if account is None else {"name": name, "bank_account": account}
            response = self.client.post(PARTNERS, payload, format="json")
            self.assertEqual(response.status_code, 201, (payload, response.content))
        # 反向：同账号（去空白后）拒绝；同名的第二个空账号也拒绝
        response = self.client.post(PARTNERS, {"name": "同名公司", "bank_account": " ABC "}, format="json")
        self.assertEqual(response.status_code, 400)
        response = self.client.post(PARTNERS, {"name": "同名公司"}, format="json")
        self.assertEqual(response.status_code, 400)

    # -------------------------------------------------------------------- 排序

    def test_GL_27(self):
        """排序显式声明并追加 id 兜底，只保证同库稳定，不依赖数据库默认中文排序。"""
        audit_cases = (
            (projects.filtered_queryset, {"model": CarProject}),
            (projects.filtered_queryset, {"model": BikeProject}),
            (contracts.filtered_queryset, {"model": CarContract}),
            (settlements.filtered_queryset, {"model": CarSettlement}),
            (investments.filtered_queryset, {"model": CarProjectInvestment}),
            (project_files.filtered_queryset, {"model": CarProjectFile}),
            (misc_records.filtered_queryset, {}),
            (business_partners.filtered_queryset, {}),
        )
        # 正向：每个列表查询集都以 id 收尾，重复执行顺序一致
        for function, kwargs in audit_cases:
            queryset = function(_ParamRequest(), **kwargs)
            order_by = [str(item) for item in queryset.query.order_by]
            self.assertTrue(order_by, function.__module__)
            self.assertEqual(order_by[-1], "id", (function.__module__, order_by))

        # 正向：同 created_at 的记录靠 id 兜底——顺序可推导，不靠数据库默认 collation
        first = self.make_project(project_id="GL27-A", project_name="同名站点")
        second = self.make_project(project_id="GL27-B", project_name="同名站点")
        CarProject.objects.filter(pk__in=[first.pk, second.pk]).update(
            created_at=datetime(2026, 1, 1, tzinfo=dt_timezone.utc)
        )

        def expected_order(queryset):
            # 默认排序是 created_at 降序、id 升序
            return [
                item.pk
                for item in sorted(queryset, key=lambda p: (-p.created_at.timestamp(), p.pk))
            ]

        run_one = [row["id"] for row in self.client.get(CAR_PROJECTS, {"page_size": 200}).json()["results"]]
        run_two = [row["id"] for row in self.client.get(CAR_PROJECTS, {"page_size": 200}).json()["results"]]
        self.assertEqual(run_one, run_two)                                  # 重复执行一致
        self.assertEqual(len(run_one), len(set(run_one)))
        self.assertEqual(run_one, expected_order(CarProject.objects.all()))
        frozen_ids = [pk for pk in run_one if pk in (first.pk, second.pk)]
        self.assertEqual(frozen_ids, sorted(frozen_ids))                    # 同 created_at 时 id 升序

        # 正向：下拉也显式排序（按 project_id 再 id）
        expected = [
            item.project_id
            for item in sorted(CarProject.objects.all(), key=lambda p: (p.project_id, p.pk))
        ]
        options = self.client.get("/api/car-projects/options/").json()["items"]
        self.assertEqual([item["project_id"] for item in options], expected)

        # 反向：非法排序字段一律 400，不得静默回落到数据库默认顺序
        for params in ({"ordering": "name"}, {"ordering": ""}, {"ordering": "-"}, {"ordering": "project_name,-"}):
            response = self.client.get(CAR_PROJECTS, params)
            self.assertEqual(response.status_code, 400, params)
            self.assertIn("ordering", response.json(), params)

    # ---------------------------------------------------------------- 备注可见

    def _long_remark(self, tag: str) -> str:
        text = f"{tag}首行\n第二行  带连续空格 " + "长" * 60
        self.assertGreater(len(text), 50)
        return text

    def test_GL_28(self):
        """备注必须可见：列表、详情、可导出资源的导出里都要有完整原文。"""
        records = []
        project = self.make_project(project_id="GL28-001")
        bike_project = self.make_project(BikeProject, project_id="GL28-001")
        contract = self.make_contract(project, "HT-GL28")
        bike_contract = self.make_contract(bike_project, "HT-GL28", model=BikeContract)
        settlement = self.make_settlement(project)
        bike_settlement = self.make_settlement(bike_project, model=BikeSettlement)
        investment = self.make_investment(project)
        bike_investment = self.make_investment(bike_project, model=BikeProjectInvestment)
        project_file = self.make_project_file(project)
        bike_file = self.make_project_file(bike_project, model=BikeProjectFile)
        misc = self.make_misc()

        table = (
            ("项目", project, CAR_PROJECTS, "/api/car-projects/export-excel/", "项目"),
            ("单车项目", bike_project, BIKE_PROJECTS, "/api/bike-projects/export-excel/", "项目"),
            ("汽车合同", contract, CAR_CONTRACTS, "/api/car-contracts/export-excel/", "合同"),
            ("单车合同", bike_contract, BIKE_CONTRACTS, "/api/bike-contracts/export-excel/", "合同"),
            ("汽车结算", settlement, CAR_SETTLEMENTS, "/api/car-settlements/export-excel/", "结算"),
            ("单车结算", bike_settlement, BIKE_SETTLEMENTS, "/api/bike-settlements/export-excel/", "结算"),
            ("汽车投入", investment, CAR_INVESTMENTS, "/api/car-investments/export-excel/", "投入"),
            ("单车投入", bike_investment, BIKE_INVESTMENTS, "/api/bike-investments/export-excel/", "投入"),
            ("汽车项目文件", project_file, CAR_FILES, "/api/car-project-files/export-excel/", "文件"),
            ("单车项目文件", bike_file, BIKE_FILES, "/api/bike-project-files/export-excel/", "文件"),
            ("杂项备查", misc, MISC, "/api/misc-records/export-excel/", "备查"),
        )

        for label, record, list_url, export_url, tag in table:
            with self.subTest(label=label):
                text = self._long_remark(tag)
                type(record).objects.filter(pk=record.pk).update(remark=text)

                # 正向：列表给出完整原文，不截断
                body = self.client.get(list_url, {"page_size": 200}).json()
                listed = next(row for row in body["results"] if row["id"] == record.pk)
                self.assertEqual(listed["remark"], text, label)

                # 正向：详情与列表逐字相同
                detail = self.client.get(f"{list_url}{record.pk}/").json()
                self.assertEqual(detail["remark"], text, label)
                self.assertEqual(detail["remark"], listed["remark"], label)

                # 正向：可导出资源必须有备注列且值完整（换行原样保留）
                headers, rows = self.export_sheet(export_url)
                self.assertIn("备注", headers, label)
                column = headers.index("备注")
                values = [row[column] for row in rows]
                self.assertIn(text, values, label)

        # 正向：类型字典只在列表与详情展示（不提供导出）
        type_text = self._long_remark("类型")
        BusinessType.objects.filter(pk=self.fee_type.pk).update(remark=type_text)
        listed = next(
            row
            for row in self.client.get(TYPES, {"page_size": 200}).json()["results"]
            if row["id"] == self.fee_type.pk
        )
        self.assertEqual(listed["remark"], type_text)
        self.assertEqual(self.client.get(f"{TYPES}{self.fee_type.pk}/").json()["remark"], type_text)
        self.assertEqual(self.client.get("/api/business-types/export-excel/").status_code, 404)

        # 正向：密码重置申请的 handle_remark 也在列表与详情展示
        request_item = PasswordResetRequest.objects.create(requester=self.other, reason="忘记密码")
        handle_text = self._long_remark("处理")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.admin)}")
        response = self.client.post(
            f"/api/password-reset/{request_item.pk}/handle/",
            {"action": "reject", "handle_remark": handle_text},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        rows = self.client.get("/api/password-reset/list/").json()["results"]
        listed = next(row for row in rows if row["id"] == request_item.pk)
        self.assertEqual(listed["handle_remark"], handle_text)
        detail = self.client.get(f"/api/password-reset/{request_item.pk}/").json()
        self.assertEqual(detail["handle_remark"], handle_text)

        # 反向：备注为空时是 null（不是「无」「—」这类占位词）
        blank = self.make_misc(title="无备注备查")
        payload = self.client.get(f"{MISC}{blank.pk}/").json()
        self.assertIsNone(payload["remark"])
        self.assertNotIn(payload["remark"], ("无", "—", "未填写"))
