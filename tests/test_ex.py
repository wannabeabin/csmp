"""数据导出验收测试：每个函数对应一条 EX 需求编号（EX-01 ~ EX-14）。

导出是二进制 xlsx，测试统一用 openpyxl 读回单元格，既校验值也校验单元格类型
（EX-04 要求金额是数值单元格，不是文本）。
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from unittest import mock
from urllib.parse import unquote

from django.test import TestCase
from django.utils import timezone
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from rest_framework.test import APIClient

from csmp.api import exports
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
    User,
    UserProfile,
)

XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

EXPORT_URLS = {
    "car-projects": "/api/car-projects/export-excel/",
    "bike-projects": "/api/bike-projects/export-excel/",
    "car-contracts": "/api/car-contracts/export-excel/",
    "bike-contracts": "/api/bike-contracts/export-excel/",
    "car-settlements": "/api/car-settlements/export-excel/",
    "bike-settlements": "/api/bike-settlements/export-excel/",
    "car-investments": "/api/car-investments/export-excel/",
    "bike-investments": "/api/bike-investments/export-excel/",
    "car-project-files": "/api/car-project-files/export-excel/",
    "bike-project-files": "/api/bike-project-files/export-excel/",
    "misc-records": "/api/misc-records/export-excel/",
    "business-partners": "/api/business-partners/export-excel/",
    "operation-logs": "/api/operation-logs/export-excel/",
}

LIST_URLS = {key: url.replace("export-excel/", "") for key, url in EXPORT_URLS.items()}


class ExportTestBase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user("ex-user", "Pass#2026")
        UserProfile.objects.create(user=self.user, real_name="导出员")
        self.admin = User.objects.create_superuser("ex-admin", "Pass#2026")
        UserProfile.objects.create(user=self.admin, real_name="超管")
        self.login_member()
        self.seq = 0

        self.contract_type = BusinessType.objects.create(
            name="项目合同", scope="contract", sort_order=1, is_active=True
        )
        self.fee_type = BusinessType.objects.create(
            name="服务费", scope="settlement", sort_order=2, is_active=True
        )
        self.investment_type = BusinessType.objects.create(
            name="施工费", scope="investment", sort_order=1, is_active=True
        )
        self.file_type = BusinessType.objects.create(
            name="合同文件", scope="project_file", sort_order=1, is_active=True
        )
        self.misc_type = BusinessType.objects.create(
            name="框架合同", scope="misc", sort_order=1, is_active=True
        )

    # ---------- 登录态 ----------

    def login_member(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")

    def login_admin(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.admin)}")

    # ---------- 造数 ----------

    def make_project(self, model=CarProject, **overrides):
        self.seq += 1
        values = {
            "project_id": f"EX-{self.seq:03d}",
            "project_name": f"站点{self.seq}",
            "province": "浙江省",
            "city": "杭州市",
            "district": "西湖区",
            "address": "文一西路 1 号",
            "wechat_public": "csmp-public",
            "owner": self.user,
        }
        values.update(overrides)
        return model.objects.create(**values)

    def make_contract(self, project, code="HT-001", model=CarContract, **overrides):
        values = {
            "project": project,
            "contract_code": code,
            "contract_name": f"合同{code}",
            "contract_type": self.contract_type,
            "party_a": "甲方公司",
            "party_b": "乙方公司",
            "sign_date": date(2026, 1, 5),
            "start_date": date(2026, 1, 10),
            "end_date": date(2026, 12, 31),
            "device_count": 12,
            "deposit_amount": Decimal("8000.50"),
            "created_by": self.user,
            "file_name": f"{code}.pdf",
            "file_path": f"contracts/{code}.pdf",
            "file_size": 8,
            "file_uploaded_at": timezone.now(),
        }
        values.update(overrides)
        return model.objects.create(**values)

    def make_settlement(self, project, contract=None, model=CarSettlement, **overrides):
        values = {
            "project": project,
            "contract": contract,
            "fee_type": self.fee_type,
            "period_start": date(2026, 1, 1),
            "period_end": date(2026, 1, 31),
            "amount": Decimal("2023.57"),
            "payee_name": "收款方甲",
            "payee_bank_name": "工商银行",
            "payee_bank_account": "6222020000000001",
            "is_paid": True,
            "paid_date": date(2026, 2, 1),
            "payer_name": "付款方乙",
            "payer_bank_name": "建设银行",
            "payer_bank_account": "6227000000000002",
            "payment_method": "转账",
            "payment_reference": "LS-0001",
            "created_by": self.user,
        }
        values.update(overrides)
        return model.objects.create(**values)

    def make_investment(self, project, model=CarProjectInvestment, **overrides):
        values = {
            "project": project,
            "investment_type": self.investment_type,
            "amount": Decimal("5000.00"),
            "paid_date": date(2026, 3, 1),
            "payee_name": "施工方",
            "created_by": self.user,
        }
        values.update(overrides)
        return model.objects.create(**values)

    def make_project_file(self, project, model=CarProjectFile, **overrides):
        values = {
            "project": project,
            "file_type": self.file_type,
            "title": "租赁合同扫描件",
            "file_no": "WJ-001",
            "party_a": "甲方公司",
            "file_date": date(2026, 1, 5),
            "valid_until": date(2026, 12, 31),
            "created_by": self.user,
            "file_name": "租赁合同扫描件.pdf",
            "file_path": "project_files/pf-001.pdf",
            "file_size": 9,
            "file_uploaded_at": timezone.now(),
        }
        values.update(overrides)
        return model.objects.create(**values)

    def make_misc(self, **overrides):
        values = {
            "record_type": self.misc_type,
            "title": "框架协议",
            "record_no": "ZX-001",
            "party_a": "甲方公司",
            "sign_date": date(2026, 1, 5),
            "valid_until": date(2026, 12, 31),
            "created_by": self.user,
            "file_name": "框架协议.pdf",
            "file_path": "misc_records/zx-001.pdf",
            "file_size": 10,
            "file_uploaded_at": timezone.now(),
        }
        values.update(overrides)
        return MiscRecord.objects.create(**values)

    def make_partner(self, **overrides):
        values = {"name": "往来单位甲", "bank_account": "6222000011112222", "is_active": True}
        values.update(overrides)
        return BusinessPartner.objects.create(**values)

    def make_log(self, **overrides):
        values = {
            "username": "ex-user",
            "action": "update",
            "table_name": "car_settlements",
            "record_id": 1,
            "record_desc": "站点1 - 服务费",
            "changes": json.dumps({"amount": {"old": "1.00", "new": "2.00"}}, ensure_ascii=False),
            "ip_address": "127.0.0.1",
        }
        values.update(overrides)
        return OperationLog.objects.create(**values)

    def make_every_resource(self):
        """13 个端点各造一条数据，供列契约与文件名测试共用。"""
        car_project = self.make_project(project_name="汽车站点")
        bike_project = self.make_project(model=BikeProject, project_name="单车站点")
        car_contract = self.make_contract(car_project, code="CAR-HT-1")
        bike_contract = self.make_contract(bike_project, code="BIKE-HT-1", model=BikeContract)
        self.make_settlement(car_project, contract=car_contract)
        self.make_settlement(bike_project, contract=bike_contract, model=BikeSettlement)
        self.make_investment(car_project)
        self.make_investment(bike_project, model=BikeProjectInvestment)
        self.make_project_file(car_project)
        self.make_project_file(bike_project, model=BikeProjectFile)
        self.make_misc()
        self.make_partner()
        self.make_log()

    # ---------- 读表 ----------

    def export_response(self, key, *, admin=False, **params):
        if admin:
            self.login_admin()
        response = self.client.get(EXPORT_URLS[key], params or None)
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response

    def sheet(self, key, *, admin=False, **params):
        response = self.export_response(key, admin=admin, **params)
        workbook = load_workbook(BytesIO(response.content))
        return workbook.active, response

    def header(self, worksheet):
        return [cell.value for cell in worksheet[1]]

    def row(self, worksheet, index=1):
        values = list(worksheet.iter_rows(min_row=index + 1, max_row=index + 1, values_only=True))[0]
        return dict(zip(self.header(worksheet), values))

    def rows(self, worksheet):
        return list(worksheet.iter_rows(min_row=2, values_only=True))

    def response_filename(self, response) -> str:
        disposition = response["Content-Disposition"]
        encoded = disposition.split("filename*=UTF-8''", 1)[1].strip()
        return unquote(encoded)


class ExportTests(ExportTestBase):
    # ---------- EX-01 数据源 ----------

    def test_EX_01(self):
        """导出与列表同一个查询集：同筛选、同排序、不受分页影响；需登录；未知参数 400。"""
        for index in range(25):
            self.make_project(status="已撤场" if index % 5 == 0 else "运营中")

        list_body = self.client.get("/api/car-projects/?page_size=200").json()
        self.assertEqual(list_body["count"], 25)

        sheet, _response = self.sheet("car-projects")
        header = self.header(sheet)
        project_id_column = header.index("站点ID")
        exported_ids = [row[project_id_column] for row in self.rows(sheet)]
        listed_ids = [item["project_id"] for item in list_body["results"]]
        self.assertEqual(exported_ids, listed_ids)  # 一条不少、一条不多、顺序一致

        # 默认分页只看得到 20 条，导出不受 page_size 影响。
        first_page = self.client.get("/api/car-projects/?page_size=20").json()
        self.assertEqual(len(first_page["results"]), 20)
        self.assertEqual(len(exported_ids), 25)

        # 同一套筛选：列表能筛到的，导出一条不少。
        filtered = self.client.get("/api/car-projects/?status=已撤场&page_size=200").json()
        filtered_sheet, _response = self.sheet("car-projects", status="已撤场")
        self.assertEqual(len(self.rows(filtered_sheet)), filtered["count"])
        self.assertEqual(filtered["count"], 5)

        # 同一套搜索与排序。
        searched = self.client.get("/api/car-projects/?search=站点1&ordering=project_name&page_size=200").json()
        searched_sheet, _response = self.sheet(
            "car-projects", search="站点1", ordering="project_name"
        )
        self.assertEqual(
            [row[project_id_column] for row in self.rows(searched_sheet)],
            [item["project_id"] for item in searched["results"]],
        )

        # 未声明的筛选参数一律 400（AP-18），不得静默忽略。
        response = self.client.get("/api/car-projects/export-excel/?bogus=1")
        self.assertEqual(response.status_code, 400)
        self.assertIn("bogus", response.json())

        # 导出只读、需登录：匿名 401，且不写操作日志。
        log_count = OperationLog.objects.count()
        self.client.credentials()
        self.assertEqual(self.client.get("/api/car-projects/export-excel/").status_code, 401)
        self.login_member()
        self.sheet("car-projects")
        self.assertEqual(OperationLog.objects.count(), log_count)

    # ---------- EX-02 上限 ----------

    def test_EX_02(self):
        """筛选后超过 50000 行返回 400（含实际行数与上限）；恰好 50000 允许。"""
        self.make_project()
        with mock.patch("csmp.api.exports._row_count", return_value=50001):
            response = self.client.get("/api/car-projects/export-excel/")
        self.assertEqual(response.status_code, 400)
        message = response.json()["error"]
        self.assertIn("50001", message)
        self.assertIn("50000", message)
        self.assertIn("缩小", message)

        with mock.patch("csmp.api.exports._row_count", return_value=50000):
            response = self.client.get("/api/car-projects/export-excel/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], XLSX_CONTENT_TYPE)

        # 上限判定看的是筛选后的查询集，不是整表。
        with mock.patch("csmp.api.exports._row_count", return_value=50000) as counted:
            self.client.get("/api/car-projects/export-excel/?status=已撤场")
        self.assertEqual(counted.call_count, 1)

        # F-49：5 万行合同导出时，项目/类型的 IN 必须分批，避免 SQLite 变量上限。
        from csmp.api import contracts

        batches = list(contracts._chunked(range(33000)))
        self.assertTrue(all(len(batch) <= contracts.QUERY_CHUNK_SIZE for batch in batches))
        self.assertEqual(sum(len(batch) for batch in batches), 33000)

    # ---------- EX-03 取值来自接口输出 ----------

    def test_EX_03(self):
        """每列取接口输出的字段值：类型名、负责人、布尔与列表完全一致，不直接读库。"""
        project = self.make_project(project_name="取值站点")
        self.make_contract(project, code="CAR-HT-3")

        listing = self.client.get("/api/car-contracts/?page_size=1").json()["results"][0]
        sheet, _response = self.sheet("car-contracts")
        exported = self.row(sheet)
        header = self.header(sheet)
        keys = exports.column_keys(exports.CONTRACT_DOMAIN, listing)
        self.assertEqual(header, [exports.CONTRACT_DOMAIN.labels[key] for key in keys])

        for key in keys:
            source = exports.FOREIGN_KEY_NAME_FIELDS.get(key, key)
            expected = listing[source]
            if key in exports.MONEY_FIELDS:
                expected = float(Decimal(expected))
            elif key in exports.INTEGER_FIELDS:
                expected = int(expected)
            elif key in exports.BOOLEAN_FIELDS:
                expected = None if expected is None else ("是" if expected else "否")
            self.assertEqual(exported[exports.CONTRACT_DOMAIN.labels[key]], expected, key)

        # 类型名来自 *_name 回显，不是 id；负责人取展示名。
        self.assertEqual(exported["合同类型"], "项目合同")
        project_sheet, _response = self.sheet("car-projects")
        self.assertEqual(self.row(project_sheet)["项目负责人"], "导出员")

    # ---------- EX-04 数值单元格 ----------

    def test_EX_04(self):
        """金额、设备数量、押金金额写成数值单元格，可直接求和。"""
        project = self.make_project()
        self.make_contract(project, code="CAR-HT-4", device_count=12, deposit_amount=Decimal("8000.50"))
        self.make_settlement(project, amount=Decimal("2023.57"))
        self.make_settlement(project, amount=Decimal("1000.43"))

        contract_sheet, _response = self.sheet("car-contracts")
        header = self.header(contract_sheet)
        row = self.row(contract_sheet)
        self.assertNotIsInstance(row["设备数量"], str)
        self.assertEqual(row["设备数量"], 12)
        self.assertNotIsInstance(row["押金金额"], str)
        self.assertAlmostEqual(row["押金金额"], 8000.50, places=2)

        cells = contract_sheet[2]
        for label in ("设备数量", "押金金额"):
            cell = cells[header.index(label)]
            self.assertEqual(cell.data_type, "n", label)  # 数值单元格，不是文本

        settlement_sheet, _response = self.sheet("car-settlements")
        settlement_header = self.header(settlement_sheet)
        amounts = [row[settlement_header.index("金额")] for row in self.rows(settlement_sheet)]
        self.assertTrue(all(not isinstance(value, str) for value in amounts))
        self.assertAlmostEqual(sum(amounts), 3024.00, places=2)
        for row in settlement_sheet.iter_rows(min_row=2):
            cell = row[settlement_header.index("金额")]
            self.assertEqual(cell.data_type, "n")
            self.assertNotIn(",", str(cell.value))  # 无千分位
            self.assertNotIn("¥", str(cell.value))  # 无货币符号

    # ---------- EX-05 公式注入 ----------

    def test_EX_05(self):
        """文本以 = + - @ 开头时前置单引号按文本写入；数值列不受影响。"""
        dangerous = '=HYPERLINK("http://example.com","点我")'
        project = self.make_project(
            project_name=dangerous, remark="+备注以加号开头", address="@地址", platform_tag="-1"
        )
        self.make_contract(project, code="CAR-HT-5", deposit_amount=Decimal("123.45"))

        sheet, _response = self.sheet("car-projects")
        header = self.header(sheet)
        row = self.row(sheet)
        for label, original in (
            ("站点名称", dangerous),
            ("备注", "+备注以加号开头"),
            ("详细地址", "@地址"),
            ("标识", "-1"),
        ):
            value = row[label]
            self.assertTrue(value.startswith("'"), label)
            self.assertEqual(value[1:], original, label)
            cell = sheet.cell(row=2, column=header.index(label) + 1)
            self.assertEqual(cell.data_type, "s", label)  # 按文本写入，不是公式

        contract_sheet, _response = self.sheet("car-contracts")
        contract_header = self.header(contract_sheet)
        amount_cell = contract_sheet.cell(row=2, column=contract_header.index("押金金额") + 1)
        self.assertEqual(amount_cell.data_type, "n")
        self.assertAlmostEqual(amount_cell.value, 123.45, places=2)

    # ---------- EX-06 布尔 ----------

    def test_EX_06(self):
        """布尔导出「是 / 否」，空值为空单元格。"""
        project = self.make_project()
        self.make_settlement(project, amount=Decimal("1.00"), is_paid=True)
        self.make_settlement(
            project, amount=Decimal("2.00"), is_paid=False, paid_date=None
        )
        self.make_partner(name="停用单位", bank_account="6222000033334444", is_active=False)
        self.make_partner(name="启用单位", bank_account="6222000055556666", is_active=True)

        settlement_sheet, _response = self.sheet("car-settlements")
        paid_values = [self.row(settlement_sheet, index)["是否已付"] for index in (1, 2)]
        self.assertEqual(sorted(paid_values), ["否", "是"])
        for value in paid_values:
            self.assertNotIn(value, ("True", "False", "1", "0"))

        partner_sheet, _response = self.sheet("business-partners")
        active_values = {
            self.row(partner_sheet, index)["公司名称"]: self.row(partner_sheet, index)["启用"]
            for index in (1, 2)
        }
        self.assertEqual(active_values, {"启用单位": "是", "停用单位": "否"})

        # 空值导出为空单元格（布尔字段本身非空，这里直接校验写入规则）。
        workbook = exports.build_workbook(
            exports.PARTNER_DOMAIN,
            "往来单位",
            [
                {
                    "name": "空布尔",
                    "credit_code": None,
                    "bank_name": None,
                    "bank_account": None,
                    "address": None,
                    "phone": None,
                    "contact_person": None,
                    "remark": None,
                    "is_active": None,
                }
            ],
        )
        sheet = workbook.active
        header = [cell.value for cell in sheet[1]]
        self.assertIsNone(sheet.cell(row=2, column=header.index("启用") + 1).value)

    # ---------- EX-07 枚举 ----------

    def test_EX_07(self):
        """枚举导出中文值；项目「标识」「合作模式」为空时导出「未设置」。"""
        self.make_project(
            project_name="未设置站点", platform_tag=None, cooperation_mode=None, status="运营中"
        )
        project = self.make_project(project_name="有标识站点", platform_tag="微信", cooperation_mode="直营")
        self.make_contract(project, code="CAR-HT-7", status="已终止")

        sheet, _response = self.sheet("car-projects")
        rows = {self.row(sheet, index)["站点名称"]: self.row(sheet, index) for index in (1, 2)}
        self.assertEqual(rows["未设置站点"]["标识"], "未设置")
        self.assertEqual(rows["未设置站点"]["合作模式"], "未设置")
        self.assertEqual(rows["有标识站点"]["标识"], "微信")
        self.assertEqual(rows["有标识站点"]["状态"], "运营中")

        contract_sheet, _response = self.sheet("car-contracts")
        self.assertEqual(self.row(contract_sheet)["状态"], "已终止")

    # ---------- EX-08 空结果 ----------

    def test_EX_08(self):
        """查询结果为空时 200 + 只有表头，不得 404/500。"""
        self.login_admin()
        for key in EXPORT_URLS:
            sheet, response = self.sheet(key, admin=True)
            self.assertEqual(response.status_code, 200, key)
            self.assertEqual(sheet.max_row, 1, key)  # 只有表头
            self.assertGreater(len(self.header(sheet)), 0, key)
            self.assertTrue(all(self.header(sheet)), key)  # 表头没有空列

    # ---------- EX-09 文件名 ----------

    def test_EX_09(self):
        """文件名 `{资源}导出_{YYYYMMDDHHMMSS}.xlsx`，时间戳取本地时间、精确到秒，中文不乱码。"""
        self.login_admin()
        for key, url in EXPORT_URLS.items():
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, key)
            self.assertEqual(response["Content-Type"], XLSX_CONTENT_TYPE, key)
            self.assertTrue(
                response["Content-Disposition"].startswith("attachment;"), key
            )
            name = self.response_filename(response)
            match = re.fullmatch(
                rf"{re.escape(exports.RESOURCES[key].name)}导出_(\d{{14}})\.xlsx", name
            )
            self.assertIsNotNone(match, f"{key}: {name}")
            stamp = datetime.strptime(match.group(1), "%Y%m%d%H%M%S")
            self.assertLessEqual(
                abs((stamp - timezone.localtime().replace(tzinfo=None)).total_seconds()),
                120,
                key,
            )

        # 时间戳来自本地时间（GL-07），不是 UTC；精确到秒，不再只到日。
        name = exports.export_filename("汽车项目")
        match = re.fullmatch(r"汽车项目导出_(\d{14})\.xlsx", name)
        self.assertIsNotNone(match)
        stamp = datetime.strptime(match.group(1), "%Y%m%d%H%M%S")
        self.assertLessEqual(
            abs((stamp - timezone.localtime().replace(tzinfo=None)).total_seconds()), 5
        )

    # ---------- EX-10 表头样式 ----------

    def test_EX_10(self):
        """表头有底色且加粗；列宽默认 18，账号列更宽。"""
        self.make_every_resource()
        self.login_admin()
        for key in EXPORT_URLS:
            sheet, _response = self.sheet(key, admin=True)
            for cell in sheet[1]:
                self.assertTrue(cell.font.bold, f"{key} 表头未加粗：{cell.value}")
                self.assertEqual(cell.fill.patternType, "solid", f"{key} 表头无底色：{cell.value}")

            header = self.header(sheet)
            for index, label in enumerate(header, start=1):
                width = sheet.column_dimensions[get_column_letter(index)].width
                self.assertIsNotNone(width, f"{key} 列宽未设置：{label}")
                self.assertGreaterEqual(width, 18, f"{key} 列宽小于 18：{label}")

            for index, label in enumerate(header, start=1):
                width = sheet.column_dimensions[get_column_letter(index)].width
                if label in ("账号", "收款方账号", "付款方账号"):
                    self.assertGreater(width, 18, f"{key} 账号列不够宽：{label}")

    # ---------- EX-11 列契约 ----------

    def test_EX_11(self):
        """列由 payload 键推导：标签集中登记、顺序固定、无重复、不得是英文字段名。"""
        self.make_every_resource()
        self.login_admin()
        for key, list_url in LIST_URLS.items():
            listing = self.client.get(f"{list_url}?page_size=1").json()["results"][0]
            spec = exports.RESOURCES[key]
            expected_keys = exports.column_keys(spec.domain, listing)
            expected_labels = [spec.domain.labels[column] for column in expected_keys]

            sheet, _response = self.sheet(key, admin=True)
            header = self.header(sheet)
            self.assertEqual(header, expected_labels, key)
            self.assertEqual(len(header), len(set(header)), f"{key} 有重复列名")
            for label in header:
                self.assertNotRegex(label, r"^[a-z_]+$", f"{key} 表头是英文字段名：{label}")
            # 登记表与 payload 派生结果必须一致：少一列或多一列都要红。
            self.assertEqual(list(expected_keys), list(spec.domain.order), key)

        # 新增 payload 字段却没登记标签 → 必须报错，不得静默丢列。
        payload = dict(self.client.get(f"{LIST_URLS['car-contracts']}?page_size=1").json()["results"][0])
        payload["brand_new_field"] = "x"
        with self.assertRaises(exports.ExportSchemaError):
            exports.column_keys(exports.CONTRACT_DOMAIN, payload)

        # 登记的列缺中文名同样报错。
        broken = exports.Domain(
            order=("name", "ghost"), labels={"name": "公司名称"}, excluded=frozenset()
        )
        with self.assertRaises(exports.ExportSchemaError):
            exports.column_keys(broken, {"name": "甲", "ghost": "x"})

    # ---------- EX-12 排除与映射 ----------

    def test_EX_12(self):
        """排除系统字段；外键取名称；项目派生字段只随项目；三张附件表导出文件名。"""
        project = self.make_project(project_name="映射站点")
        contract = self.make_contract(project, code="CAR-HT-12")
        self.make_settlement(project, contract=contract)
        self.make_project_file(project)
        self.make_misc()
        self.make_log()
        self.login_admin()

        contract_sheet, _response = self.sheet("car-contracts", admin=True)
        headers = self.header(contract_sheet)
        for absent in (
            "ID",
            "创建时间",
            "更新时间",
            "录入人",
            "文件路径",
            "文件大小",
            "上传时间",
            "结算数",
            "记录ID",
            "项目名称",
            "省",
            "市",
            "区县",
            "详细地址",
            "公众号",
        ):
            self.assertNotIn(absent, headers, absent)
        self.assertIn("文件名", headers)
        self.assertIn("站点ID", headers)
        self.assertIn("合同类型", headers)
        self.assertNotIn("合同类型ID", headers)
        self.assertEqual(self.row(contract_sheet)["合同类型"], "项目合同")

        # 项目资源自己的派生字段照常导出。
        project_sheet, _response = self.sheet("car-projects", admin=True)
        project_headers = self.header(project_sheet)
        for present in ("站点名称", "省", "市", "区县", "详细地址", "公众号", "项目负责人"):
            self.assertIn(present, project_headers, present)

        # 结算：费用类型取名称、收付双方文本快照原样导出，不出现项目派生字段。
        settlement_sheet, _response = self.sheet("car-settlements", admin=True)
        settlement_headers = self.header(settlement_sheet)
        settlement_row = self.row(settlement_sheet)
        self.assertEqual(settlement_row["费用类型"], "服务费")
        self.assertEqual(settlement_row["收款方名称"], "收款方甲")
        self.assertEqual(settlement_row["付款方名称"], "付款方乙")
        self.assertEqual(settlement_row["收款方开户行"], "工商银行")
        for absent in ("项目名称", "省", "市", "区县", "详细地址", "公众号", "记录ID"):
            self.assertNotIn(absent, settlement_headers, absent)

        # 三张附件表都导出「文件名」。
        for key in ("car-contracts", "car-project-files", "misc-records"):
            sheet, _response = self.sheet(key, admin=True)
            self.assertIn("文件名", self.header(sheet), key)

    # ---------- EX-13 结算含合同编号 ----------

    def test_EX_13(self):
        """结算导出必须含「合同编号」，取 contract_code，不用合同名称。"""
        project = self.make_project()
        contract = self.make_contract(project, code="CAR-HT-13", contract_name="不该出现的合同名称")
        self.make_settlement(project, contract=contract)
        self.make_settlement(project, contract=None, amount=Decimal("9.00"))

        sheet, _response = self.sheet("car-settlements")
        header = self.header(sheet)
        self.assertIn("合同编号", header)
        codes = [row[header.index("合同编号")] for row in self.rows(sheet)]
        self.assertIn("CAR-HT-13", codes)
        self.assertIn(None, codes)  # 未关联合同时为空单元格
        self.assertNotIn("不该出现的合同名称", codes)

    # ---------- EX-14 404 与操作日志导出 ----------

    def test_EX_14(self):
        """类型字典、用户、密码重置不提供导出（404）；操作日志可导出全部业务字段。"""
        self.login_admin()
        for path in (
            "/api/business-types/export-excel/",
            "/api/users/export-excel/",
            "/api/password-reset/export-excel/",
            "/api/password-reset/list/export-excel/",
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 404, path)

        log = self.make_log(username="历史账号", ip_address="10.0.0.8")
        sheet, _response = self.sheet("operation-logs", admin=True)
        header = self.header(sheet)
        self.assertEqual(
            header,
            ["操作人用户名", "操作类型", "表名", "记录描述", "变更内容", "IP地址", "操作时间"],
        )
        row = self.row(sheet)
        self.assertEqual(row["操作人用户名"], "历史账号")
        self.assertEqual(row["操作类型"], "修改")  # 中文，不是 update
        self.assertEqual(row["表名"], "car_settlements")
        self.assertEqual(row["记录描述"], "站点1 - 服务费")
        # Q-09：原样 JSON 字符串，可与库内文本逐字比对。
        self.assertEqual(row["变更内容"], log.changes)
        self.assertEqual(json.loads(row["变更内容"]), {"amount": {"old": "1.00", "new": "2.00"}})
        self.assertEqual(row["IP地址"], "10.0.0.8")
        self.assertTrue(row["操作时间"].startswith(str(timezone.localdate().year)))
        for absent in ("ID", "操作人", "记录ID"):
            self.assertNotIn(absent, header, absent)

        # 操作日志导出仍仅超管可用。
        self.login_member()
        self.assertEqual(self.client.get("/api/operation-logs/export-excel/").status_code, 403)
