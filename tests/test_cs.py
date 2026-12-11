"""横切规则验收测试：每个函数对应一条 CS 需求编号（CS-01 ~ CS-21，含 04a / 15a）。

这些用例直接锁「规则本身」：撤场闸门的四模块一致性与文案、类型闸门的三步顺序、
收付方六列的同构、附件三表统一、合同编号的唯一范围与批量语义、四条写入路径的一致性。
凡是「同一处实现」的条款，既断言行为一致，也断言模块引用的是同一个函数对象——
只靠行为断言，两个各自演化的副本在初期也能同时通过（E-03）。
"""
from __future__ import annotations

import importlib
import json
import shutil
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, models
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from csmp.api import (
    attachments,
    contracts,
    fields as fields_module,
    gates,
    investments,
    misc_records,
    project_files,
    settlements,
    types,
)
from csmp.api.attachments import path_referenced_by_others
from csmp.auth import issue_token
from csmp.models import (
    BikeContract,
    BikeProject,
    BusinessPartner,
    BusinessType,
    CarContract,
    CarProject,
    CarProjectFile,
    CarProjectInvestment,
    CarSettlement,
    MiscRecord,
    User,
    UserProfile,
)

CONTRACT_URL = "/api/car-contracts/"
SETTLEMENT_URL = "/api/car-settlements/"
INVESTMENT_URL = "/api/car-investments/"
PROJECT_FILE_URL = "/api/car-project-files/"
MISC_URL = "/api/misc-records/"

# CS-09 / CS-10：结算与投入共有的收付方六列。
PARTY_COLUMNS = (
    "payee_name",
    "payee_bank_name",
    "payee_bank_account",
    "payer_name",
    "payer_bank_name",
    "payer_bank_account",
)


class CrossCuttingTestMixin:
    """四个业务模块共用同一套夹具：项目、五种类型、四条新增路径。"""

    def setUp(self):
        self.media_root = Path(tempfile.mkdtemp(prefix="csmp-media-"))
        self.override = override_settings(MEDIA_ROOT=str(self.media_root))
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.addCleanup(shutil.rmtree, self.media_root, True)

        self.client = APIClient()
        self.user = User.objects.create_user("cs-user", "Pass#2026")
        UserProfile.objects.create(user=self.user, real_name="横切测试")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")
        self.seq = 0

        self.settlement_type = BusinessType.objects.create(
            name="电费", scope="settlement", sort_order=1, is_active=True
        )
        self.investment_type = BusinessType.objects.create(
            name="施工费", scope="investment", sort_order=1, is_active=True
        )
        self.file_type = BusinessType.objects.create(
            name="产权证", scope="project_file", sort_order=1, is_active=True
        )
        self.misc_type = BusinessType.objects.create(
            name="框架协议", scope="misc", sort_order=1, is_active=True
        )
        self.contract_type = BusinessType.objects.create(
            name="项目合同", scope="contract", sort_order=1, is_active=True
        )

    # ---------- 夹具 ----------

    def next_code(self, prefix="HT") -> str:
        self.seq += 1
        return f"{prefix}-{self.seq:03d}"

    def make_project(self, model=CarProject, **overrides):
        self.seq += 1
        values = {"project_id": f"CS-{self.seq:03d}", "project_name": f"小区{self.seq}"}
        values.update(overrides)
        return model.objects.create(**values)

    def withdrawn_project(self, **overrides):
        values = {"status": "已撤场", "end_at": timezone.now()}
        values.update(overrides)
        return self.make_project(**values)

    def make_pdf(self, name="附件.pdf", content=b"%PDF-1.4 cs"):
        return SimpleUploadedFile(name, content, content_type="application/pdf")

    def make_contract(self, project, code=None, model=CarContract, **overrides):
        code = code or self.next_code()
        values = {"project": project, "contract_code": code, "contract_type": self.contract_type}
        values.update(overrides)
        values.setdefault("file_name", "合同.pdf")
        values.setdefault("file_path", f"contracts/fixture-{code}.pdf")
        values.setdefault("file_size", 4)
        values.setdefault("file_uploaded_at", timezone.now())
        return model.objects.create(**values)

    def make_settlement(self, project, **overrides):
        values = {
            "project": project,
            "fee_type": self.settlement_type,
            "period_start": date(2026, 1, 1),
            "period_end": date(2026, 12, 31),
            "amount": Decimal("0.00"),
        }
        values.update(overrides)
        return CarSettlement.objects.create(**values)

    def make_investment(self, project, **overrides):
        values = {
            "project": project,
            "investment_type": self.investment_type,
            "amount": Decimal("0.00"),
        }
        values.update(overrides)
        return CarProjectInvestment.objects.create(**values)

    def make_file(self, project, **overrides):
        values = {
            "project": project,
            "file_type": self.file_type,
            "title": "产权证",
            "file_name": "产权证.pdf",
            "file_path": f"project_files/fixture-{self.next_code('PF')}.pdf",
            "file_size": 4,
            "file_uploaded_at": timezone.now(),
        }
        values.update(overrides)
        return CarProjectFile.objects.create(**values)

    def make_misc(self, **overrides):
        values = {
            "record_type": self.misc_type,
            "title": "框架协议",
            "file_name": "框架协议.pdf",
            "file_path": f"misc_records/fixture-{self.next_code('MS')}.pdf",
            "file_size": 4,
            "file_uploaded_at": timezone.now(),
        }
        values.update(overrides)
        return MiscRecord.objects.create(**values)

    # ---------- 四条新增路径 ----------

    def create_contract(self, project, code=None, **overrides):
        code = code or self.next_code()
        payload = {
            "project_id": project.project_id,
            "contract_code": code,
            "contract_type": str(self.contract_type.pk),
            "file": self.make_pdf(),
        }
        payload.update(overrides)
        return self.client.post(CONTRACT_URL, payload, format="multipart")

    def create_settlement(self, project, **overrides):
        payload = {
            "project_id": project.project_id,
            "period_start": "2026-01-01",
            "period_end": "2026-01-31",
            "fee_type": str(self.settlement_type.pk),
        }
        payload.update(overrides)
        return self.client.post(SETTLEMENT_URL, payload, format="json")

    def create_investment(self, project, **overrides):
        payload = {
            "project_id": project.project_id,
            "investment_type": str(self.investment_type.pk),
        }
        payload.update(overrides)
        return self.client.post(INVESTMENT_URL, payload, format="json")

    def create_file(self, project, **overrides):
        payload = {
            "project_id": project.project_id,
            "file_type": str(self.file_type.pk),
            "title": "产权证",
            "file": self.make_pdf(),
        }
        payload.update(overrides)
        return self.client.post(PROJECT_FILE_URL, payload, format="multipart")

    def create_misc(self, **overrides):
        payload = {
            "record_type": str(self.misc_type.pk),
            "title": "框架协议",
            "file": self.make_pdf(),
        }
        payload.update(overrides)
        return self.client.post(MISC_URL, payload, format="multipart")

    def batch_create(self, project_ids, code, **overrides):
        payload = {
            "project_ids": json.dumps(project_ids),
            "contract_code": code,
            "contract_type": str(self.contract_type.pk),
            "file": self.make_pdf("批量.pdf"),
        }
        payload.update(overrides)
        return self.client.post(f"{CONTRACT_URL}batch-create/", payload, format="multipart")

    def batch_update(self, code, data, **overrides):
        payload = {"contract_code": code, "data": data}
        payload.update(overrides)
        return self.client.put(f"{CONTRACT_URL}batch-update/", payload, format="json")

    def resource_cases(self):
        """四个受撤场闸门约束的资源：业务名词、模型、ORM 造数与接口地址。"""
        return [
            {
                "business": "合同",
                "model": CarContract,
                "create": lambda project: self.create_contract(project),
                "make": lambda project: self.make_contract(project),
                "url": lambda item: f"{CONTRACT_URL}{item.pk}/",
            },
            {
                "business": "结算",
                "model": CarSettlement,
                "create": lambda project: self.create_settlement(project),
                "make": lambda project: self.make_settlement(project),
                "url": lambda item: f"{SETTLEMENT_URL}{item.pk}/",
            },
            {
                "business": "投入",
                "model": CarProjectInvestment,
                "create": lambda project: self.create_investment(project),
                "make": lambda project: self.make_investment(project),
                "url": lambda item: f"{INVESTMENT_URL}{item.pk}/",
            },
            {
                "business": "文件",
                "model": CarProjectFile,
                "create": lambda project: self.create_file(project),
                "make": lambda project: self.make_file(project),
                "url": lambda item: f"{PROJECT_FILE_URL}{item.pk}/",
            },
        ]


class WithdrawalGateTests(CrossCuttingTestMixin, TestCase):
    """10.1 撤场闸门：一条规则，四个模块（CS-01 ~ CS-04a）。"""

    def test_CS_01(self):
        """四模块判定口径完全一致：同一处实现，新增/迁入/迁出看同一套结论。"""
        for module_name in (
            "csmp.api.contracts",
            "csmp.api.settlements",
            "csmp.api.investments",
            "csmp.api.project_files",
        ):
            module = importlib.import_module(module_name)
            self.assertIs(
                module.project_gate_violation, gates.project_gate_violation, module_name
            )

        for case in self.resource_cases():
            with self.subTest(business=case["business"]):
                withdrawn = self.withdrawn_project()
                withdrawn2 = self.withdrawn_project()
                operating = self.make_project()
                operating2 = self.make_project()

                # 新增：所属项目已撤场 → 拒绝；运营中 → 允许。
                self.assertEqual(case["create"](withdrawn).status_code, 400)
                self.assertEqual(case["create"](operating).status_code, 201)

                # 项目不变：不属于迁移，撤场也放行（CS-03）。
                historical = case["make"](withdrawn)
                response = self.client.patch(
                    case["url"](historical), {"remark": "撤场后补备注"}, format="json"
                )
                self.assertEqual(response.status_code, 200)

                # 迁出：源已撤场、目标运营中 → 拒绝。
                response = self.client.patch(
                    case["url"](historical), {"project_id": operating.project_id}, format="json"
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn("不能迁出", response.json()["project_id"][0])

                # 迁入：源运营中、目标已撤场 → 拒绝。
                incoming = case["make"](operating)
                response = self.client.patch(
                    case["url"](incoming), {"project_id": withdrawn2.project_id}, format="json"
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn("不能迁入", response.json()["project_id"][0])

                # 两端均撤场 → 先报源项目（迁出）。
                both = case["make"](withdrawn)
                response = self.client.patch(
                    case["url"](both), {"project_id": withdrawn2.project_id}, format="json"
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn("不能迁出", response.json()["project_id"][0])

                # 两端均运营中 → 允许迁移。
                movable = case["make"](operating)
                response = self.client.patch(
                    case["url"](movable), {"project_id": operating2.project_id}, format="json"
                )
                self.assertEqual(response.status_code, 200, response.content.decode())
                self.assertEqual(response.json()["project_id"], operating2.project_id)

    def test_CS_02(self):
        """拒绝文案统一形态：新增/迁入/迁出三句，只有业务名词不同。"""
        withdrawn_a = self.withdrawn_project(project_id="WD-A", project_name="撤场甲")
        withdrawn_b = self.withdrawn_project(project_id="WD-B", project_name="撤场乙")
        operating = self.make_project(project_id="OP-A", project_name="在营甲")
        operating_b = self.make_project(project_id="OP-B", project_name="在营乙")

        for case in self.resource_cases():
            business = case["business"]
            with self.subTest(business=business):
                body = case["create"](withdrawn_a).json()
                self.assertEqual(body["project_id"], [f"项目「撤场甲」已撤场，不能新增{business}"])

                outgoing = case["make"](withdrawn_a)
                body = self.client.patch(
                    case["url"](outgoing), {"project_id": operating.project_id}, format="json"
                ).json()
                self.assertEqual(body["project_id"], [f"项目「撤场甲」已撤场，不能迁出{business}"])

                incoming = case["make"](operating)
                body = self.client.patch(
                    case["url"](incoming), {"project_id": withdrawn_b.project_id}, format="json"
                ).json()
                self.assertEqual(body["project_id"], [f"项目「撤场乙」已撤场，不能迁入{business}"])

                # 源与目标都撤场：先报源（迁出），不报目标。
                both = case["make"](withdrawn_a)
                body = self.client.patch(
                    case["url"](both), {"project_id": withdrawn_b.project_id}, format="json"
                ).json()
                self.assertEqual(body["project_id"], [f"项目「撤场甲」已撤场，不能迁出{business}"])

                # 不得出现「不能再新增文件」这类句式不一致。
                self.assertNotIn("不能再", json.dumps(body, ensure_ascii=False))

                movable = case["make"](operating)
                response = self.client.patch(
                    case["url"](movable), {"project_id": operating_b.project_id}, format="json"
                )
                self.assertEqual(response.status_code, 200)

    def test_CS_03(self):
        """闸门只管新增与迁入迁出：撤场后普通编辑与删除照常，专属规则另行生效。"""
        withdrawn = self.withdrawn_project()
        for case in self.resource_cases():
            with self.subTest(business=case["business"]):
                item = case["make"](withdrawn)
                response = self.client.patch(
                    case["url"](item), {"remark": "撤场后补备注"}, format="json"
                )
                self.assertEqual(response.status_code, 200, case["business"])
                self.assertEqual(response.json()["remark"], "撤场后补备注")
                # 删除录错的单据不受撤场影响（仍受各实体引用保护，GL-19）。
                self.assertEqual(self.client.delete(case["url"](item)).status_code, 204)

        # 修改 project_id 不在豁免内（CS-01）。
        operating = self.make_project()
        settlement = self.make_settlement(withdrawn)
        response = self.client.patch(
            f"{SETTLEMENT_URL}{settlement.pk}/",
            {"project_id": operating.project_id},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("不能迁出结算", response.json()["project_id"][0])

        # 合同：撤场后可终止，但不得恢复为进行中（CT-21）。
        contract = self.make_contract(withdrawn, status="进行中")
        response = self.client.patch(
            f"{CONTRACT_URL}{contract.pk}/", {"status": "已终止"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.patch(
            f"{CONTRACT_URL}{contract.pk}/", {"status": "进行中"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["status"], ["项目已撤场，不能将合同恢复为进行中"])

        # 附件写入是专属例外：撤场后不得上传或替换（CT-19a、PF-02）。
        response = self.client.post(
            f"{CONTRACT_URL}{contract.pk}/upload-file/",
            {"file": self.make_pdf()},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "项目已撤场，不能更换合同附件")

        project_file = self.make_file(withdrawn)
        response = self.client.post(
            f"{PROJECT_FILE_URL}{project_file.pk}/upload-file/",
            {"file": self.make_pdf()},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("不能更换文件附件", response.json()["error"])

    def test_CS_04(self):
        """撤场前必须先终止全部进行中合同，否则「项目已退出、合同仍在执行」。"""
        project = self.make_project(project_id="WD-04", project_name="待撤场")
        self.make_contract(project, "HT-04A", status="进行中")
        self.make_contract(project, "HT-04B", status="进行中")
        self.make_contract(project, "HT-04C", status="已终止")

        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            {"status": "已撤场", "end_at": "2026-01-02T10:00:00+08:00"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        message = response.json()["error"]
        self.assertIn("2", message)
        self.assertIn("HT-04A", message)
        self.assertIn("HT-04B", message)

        # 被拒时不得留下半截写入（status / end_at 都不能动）。
        project.refresh_from_db()
        self.assertEqual(project.status, "运营中")
        self.assertIsNone(project.end_at)

        CarContract.objects.filter(project=project, status="进行中").update(status="已终止")
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            {"status": "已撤场", "end_at": "2026-01-02T10:00:00+08:00"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "已撤场")

    def test_CS_04a(self):
        """撤场可回退且回退不设守卫；首次撤场两道检查，再次撤场另加时间递增。"""
        project = self.make_project(project_id="WD-04a")

        # 首次撤场：end_at 必填。
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/", {"status": "已撤场"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("end_at", response.json())

        # 首次撤场：不得有进行中合同（CS-04）。
        self.make_contract(project, "HT-04a", status="进行中")
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            {"status": "已撤场", "end_at": "2026-01-01T10:00:00+08:00"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        CarContract.objects.filter(project=project).update(status="已终止")

        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            {"status": "已撤场", "end_at": "2026-01-01T10:00:00+08:00"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "已撤场")

        # 离开撤场不需要任何前置条件：带着结算/投入/文件/已终止合同照样能改回运营中。
        self.make_settlement(project)
        self.make_investment(project)
        self.make_file(project)
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/", {"status": "运营中"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "运营中")
        self.assertIsNotNone(response.json()["end_at"])  # 历史撤场时间保留

        # 再次撤场：撤场时间必须晚于上次（PR-17d）。
        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            {"status": "已撤场", "end_at": "2026-01-01T10:00:00+08:00"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("撤场时间必须晚于上次撤场时间", response.json()["error"])

        response = self.client.patch(
            f"/api/car-projects/{project.pk}/",
            {"status": "已撤场", "end_at": "2026-02-01T10:00:00+08:00"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "已撤场")


class TypeGateTests(CrossCuttingTestMixin, TestCase):
    """10.2 类型字典闸门：一条规则，五处校验（CS-05 ~ CS-08）。"""

    def test_CS_05(self):
        """第 ① 步在最前：原类型停用后，历史单据仍可改备注。"""
        project = self.make_project()
        settlement = self.make_settlement(project)
        self.settlement_type.is_active = False
        self.settlement_type.save()

        response = self.client.patch(
            f"{SETTLEMENT_URL}{settlement.pk}/", {"remark": "类型停用后改备注"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["remark"], "类型停用后改备注")

        # 金额也能改：不只是备注被放行。
        response = self.client.patch(
            f"{SETTLEMENT_URL}{settlement.pk}/", {"amount": "12.34"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["amount"], "12.34")

        contract = self.make_contract(project)
        self.contract_type.is_active = False
        self.contract_type.save()
        response = self.client.patch(
            f"{CONTRACT_URL}{contract.pk}/", {"remark": "合同类型停用后改备注"}, format="json"
        )
        self.assertEqual(response.status_code, 200)

        # 只有「换成另一个停用类型」才落到第 ③ 步。
        disabled = BusinessType.objects.create(
            name="停用费用", scope="settlement", sort_order=9, is_active=False
        )
        response = self.client.patch(
            f"{SETTLEMENT_URL}{settlement.pk}/",
            {"fee_type": str(disabled.pk)},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["fee_type"], ["该类型已停用，请选择其他类型或先在类型字典中启用"]
        )

    def test_CS_06(self):
        """两级提示必须区分：字典空要去建类型，选错类型要去换选项。"""
        project = self.make_project()

        # 结算：字典空（H-01 的逐字文案）。
        BusinessType.objects.filter(scope="settlement").delete()
        body = self.create_settlement(project, fee_type=str(self.investment_type.pk)).json()
        self.assertEqual(
            body["fee_type"],
            ["还没有可用的结算费用类型，请先在类型字典中新增（适用范围选结算）"],
        )
        # 结算：字典非空但选错类型。
        water_type = BusinessType.objects.create(name="水费", scope="settlement", is_active=True)
        body = self.create_settlement(project, fee_type=str(self.investment_type.pk)).json()
        self.assertEqual(body["fee_type"], ["该类型不适用于结算"])
        self.assertEqual(
            self.create_settlement(project, fee_type=str(water_type.pk)).status_code, 201
        )

        # 项目文件：空字典 vs 错类型。
        BusinessType.objects.filter(scope="project_file").delete()
        body = self.create_file(project, file_type=str(self.investment_type.pk)).json()
        self.assertEqual(
            body["file_type"],
            ["还没有可用的文件性质，请先在类型字典中新增（适用范围选文件性质）"],
        )
        rental_type = BusinessType.objects.create(name="租赁合同", scope="project_file", is_active=True)
        body = self.create_file(project, file_type=str(self.investment_type.pk)).json()
        self.assertEqual(body["file_type"], ["该类型不适用于项目文件"])
        self.assertEqual(self.create_file(project, file_type=str(rental_type.pk)).status_code, 201)

        # 杂项备查：空字典 vs 错类型。
        BusinessType.objects.filter(scope="misc").delete()
        body = self.create_misc(record_type=str(self.investment_type.pk)).json()
        self.assertEqual(
            body["record_type"],
            ["还没有可用的杂项类型，请先在类型字典中新增（适用范围选杂项备查）"],
        )
        supplement_type = BusinessType.objects.create(name="补充协议", scope="misc", is_active=True)
        body = self.create_misc(record_type=str(self.investment_type.pk)).json()
        self.assertEqual(body["record_type"], ["该类型不适用于杂项备查"])
        self.assertEqual(self.create_misc(record_type=str(supplement_type.pk)).status_code, 201)

        # 合同：空字典 vs 错类型（与另四类完全同构）。
        BusinessType.objects.filter(scope="contract").delete()
        body = self.create_contract(project, contract_type=str(self.investment_type.pk)).json()
        self.assertEqual(body["contract_type"], ["还没有可用的合同类型"])
        framework_type = BusinessType.objects.create(name="框架合同", scope="contract", is_active=True)
        body = self.create_contract(project, contract_type=str(self.investment_type.pk)).json()
        self.assertEqual(body["contract_type"], ["该类型不适用于合同"])
        self.assertEqual(
            self.create_contract(project, contract_type=str(framework_type.pk)).status_code, 201
        )

        # 投入：空字典 vs 错类型。
        BusinessType.objects.filter(scope="investment").delete()
        body = self.create_investment(project, investment_type=str(framework_type.pk)).json()
        self.assertEqual(
            body["investment_type"],
            ["还没有可用的投入类型，请先在类型字典中新增（适用范围选投入）"],
        )
        purchase_type = BusinessType.objects.create(name="设备采购", scope="investment", is_active=True)
        body = self.create_investment(project, investment_type=str(framework_type.pk)).json()
        self.assertEqual(body["investment_type"], ["该类型不适用于投入"])
        self.assertEqual(
            self.create_investment(project, investment_type=str(purchase_type.pk)).status_code,
            201,
        )

    def test_CS_07(self):
        """五处不得各自演化文案：同一个函数对象，同一条停用提示。"""
        for module in (contracts, settlements, investments, project_files, misc_records):
            self.assertIs(module.validate_business_type, types.validate_business_type, module.__name__)

        message = "该类型已停用，请选择其他类型或先在类型字典中启用"
        project = self.make_project()
        disabled_settlement = BusinessType.objects.create(
            name="停用结算", scope="settlement", is_active=False
        )
        disabled_investment = BusinessType.objects.create(
            name="停用投入", scope="investment", is_active=False
        )
        disabled_file = BusinessType.objects.create(
            name="停用性质", scope="project_file", is_active=False
        )
        disabled_misc = BusinessType.objects.create(
            name="停用杂项", scope="misc", is_active=False
        )
        disabled_contract = BusinessType.objects.create(
            name="停用合同", scope="contract", is_active=False
        )

        bodies = {
            "fee_type": self.create_settlement(
                project, fee_type=str(disabled_settlement.pk)
            ).json(),
            "investment_type": self.create_investment(
                project, investment_type=str(disabled_investment.pk)
            ).json(),
            "file_type": self.create_file(project, file_type=str(disabled_file.pk)).json(),
            "record_type": self.create_misc(record_type=str(disabled_misc.pk)).json(),
            "contract_type": self.create_contract(
                project, contract_type=str(disabled_contract.pk)
            ).json(),
        }
        for field, body in bodies.items():
            self.assertEqual(body[field], [message], field)

    def test_CS_08(self):
        """类型错误挂在对应字段上，不能只是 non_field_errors。"""
        project = self.make_project()
        cases = (
            (
                "fee_type",
                "结算",
                lambda: self.create_settlement(project, fee_type=str(self.investment_type.pk)),
            ),
            (
                "investment_type",
                "投入",
                lambda: self.create_investment(
                    project, investment_type=str(self.settlement_type.pk)
                ),
            ),
            (
                "file_type",
                "项目文件",
                lambda: self.create_file(project, file_type=str(self.investment_type.pk)),
            ),
            (
                "record_type",
                "杂项备查",
                lambda: self.create_misc(record_type=str(self.investment_type.pk)),
            ),
            (
                "contract_type",
                "合同",
                lambda: self.create_contract(
                    project, contract_type=str(self.investment_type.pk)
                ),
            ),
        )
        for field, label, call in cases:
            with self.subTest(field=field):
                response = call()
                self.assertEqual(response.status_code, 400)
                body = response.json()
                self.assertIn(field, body)
                self.assertNotIn("non_field_errors", body)
                self.assertEqual(body[field], [f"该类型不适用于{label}"])


class PartyColumnsTests(CrossCuttingTestMixin, TestCase):
    """10.3 收付双方六列：结算与投入的同一套快照（CS-09 ~ CS-11）。"""

    def test_CS_09(self):
        """两张表的六列完全同构：字段名、长度、可空性、校验规则一致。"""
        for name in PARTY_COLUMNS:
            settlement_field = CarSettlement._meta.get_field(name)
            investment_field = CarProjectInvestment._meta.get_field(name)
            self.assertIsInstance(settlement_field, models.CharField, name)
            self.assertIsInstance(investment_field, models.CharField, name)
            self.assertEqual(settlement_field.max_length, investment_field.max_length, name)
            self.assertTrue(settlement_field.null and investment_field.null, name)
            # 接口校验长度与库列长度同源（5.3 / 5.4）。
            self.assertEqual(settlement_field.max_length, settlements.TEXT_LIMITS[name], name)

        # 同一份长度表：任何一边单独加校验都会立刻不成立。
        self.assertIs(settlements.TEXT_LIMITS, investments.TEXT_LIMITS)
        self.assertIs(settlements.TEXT_LIMITS, fields_module.PARTY_BANK_LIMITS)

        project = self.make_project()
        too_long = "名" * 201
        for create in (self.create_settlement, self.create_investment):
            body = create(project, payee_name=too_long).json()
            self.assertEqual(body["payee_name"], ["最长 200 字"])
            body = create(project, payee_bank_account="账" * 51).json()
            self.assertEqual(body["payee_bank_account"], ["最长 50 字"])

        # 账号不校验格式：空格、横线、字母都接受，两张表一致。
        body = self.create_settlement(project, payee_bank_account="ABC 123-456").json()
        self.assertEqual(body["payee_bank_account"], "ABC 123-456")
        body = self.create_investment(project, payee_bank_account="ABC 123-456").json()
        self.assertEqual(body["payee_bank_account"], "ABC 123-456")

    def test_CS_10(self):
        """「选往来单位一次带出」只是填入助手：两表都是文本快照，与往来单位无外键。"""
        for model in (CarSettlement, CarProjectInvestment):
            for name in PARTY_COLUMNS:
                self.assertIsInstance(model._meta.get_field(name), models.CharField, name)
            self.assertFalse(
                [f.name for f in model._meta.get_fields() if f.name in {"payee_partner", "payer_partner"}]
            )

        project = self.make_project()
        partner = BusinessPartner.objects.create(
            name="甲公司", bank_name="工商银行", bank_account="6222"
        )
        settlement = self.create_settlement(
            project,
            payee_name=partner.name,
            payee_bank_name=partner.bank_name,
            payee_bank_account=partner.bank_account,
        ).json()
        self.assertEqual(settlement["payee_name"], "甲公司")
        self.assertEqual(settlement["payee_bank_account"], "6222")
        self.assertNotIn("payee_partner", settlement)

        # 投入行为完全一致：同样的三列、同样的文本快照。
        investment = self.create_investment(
            project,
            payee_name=partner.name,
            payee_bank_name=partner.bank_name,
            payee_bank_account=partner.bank_account,
        ).json()
        self.assertEqual(investment["payee_name"], "甲公司")

        # 往来单位改名、换账号不回写历史单据（不建立任何关联）。
        partner.name = "甲公司（改名）"
        partner.bank_account = "9999"
        partner.save()
        detail = self.client.get(f"{SETTLEMENT_URL}{settlement['id']}/").json()
        self.assertEqual(detail["payee_name"], "甲公司")
        self.assertEqual(detail["payee_bank_account"], "6222")
        detail = self.client.get(f"{INVESTMENT_URL}{investment['id']}/").json()
        self.assertEqual(detail["payee_name"], "甲公司")
        self.assertEqual(detail["payee_bank_account"], "6222")

    def test_CS_11(self):
        """六列不参与汇总统计，也不提供筛选：只用于显示与导出。"""
        project = self.make_project()
        settlement = self.create_settlement(
            project, payee_name="独特收款方XYZ", amount="10.00"
        ).json()
        self.create_investment(project, payee_name="独特收款方XYZ", amount="20.00")

        # AP-17 未登记的收付方参数按 AP-18 返回 400，不得静默忽略。
        for url in (SETTLEMENT_URL, INVESTMENT_URL):
            for param in ("payee_name", "payer_name", "payee_bank_account"):
                response = self.client.get(url, {param: "独特收款方XYZ"})
                self.assertEqual(response.status_code, 400, f"{url} {param}")
                self.assertIn(param, response.json())

        # 搜索不按收付方文字匹配（只覆盖小区、备注等已登记字段）。
        self.assertEqual(
            self.client.get(SETTLEMENT_URL, {"search": "独特收款方XYZ"}).json()["count"], 0
        )
        self.assertEqual(
            self.client.get(INVESTMENT_URL, {"search": "独特收款方XYZ"}).json()["count"], 0
        )

        # 汇总只有条数与金额，没有按收付方分组的任何字段。
        summary = self.client.get(SETTLEMENT_URL).json()["summary"]
        self.assertEqual(
            set(summary), {"count", "total_amount", "paid_amount", "unpaid_amount"}
        )
        self.assertEqual(summary["total_amount"], "10.00")
        summary = self.client.get(INVESTMENT_URL).json()["summary"]
        self.assertEqual(set(summary), {"count", "total_amount"})
        self.assertEqual(summary["total_amount"], "20.00")

        # 六列本身仍在详情里可见（只用于显示与导出）。
        detail = self.client.get(f"{SETTLEMENT_URL}{settlement['id']}/").json()
        self.assertEqual(detail["payee_name"], "独特收款方XYZ")


class AttachmentTests(CrossCuttingTestMixin, TestCase):
    """10.4 附件：三类表共用一套机制（CS-12 ~ CS-15a）。"""

    def test_CS_12(self):
        """附件是记录上的四个字段，不是独立表；一条记录最多一个槽位。"""
        model_names = {model.__name__ for model in apps.get_app_config("csmp").get_models()}
        self.assertFalse([name for name in model_names if "Attachment" in name], model_names)

        for model in (CarContract, CarProjectFile, MiscRecord):
            for field in ("file_name", "file_path", "file_size", "file_uploaded_at"):
                self.assertIsNotNone(model._meta.get_field(field), f"{model.__name__}.{field}")

        # 一个槽位：替换后仍是同一组四件套，不是列表、也不是多行。
        contract = self.create_contract(self.make_project()).json()
        response = self.client.post(
            f"{CONTRACT_URL}{contract['id']}/upload-file/",
            {"file": self.make_pdf("新附件.pdf", b"new-bytes")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200)
        detail = self.client.get(f"{CONTRACT_URL}{contract['id']}/").json()
        self.assertEqual(detail["file_name"], "新附件.pdf")
        self.assertIsInstance(detail["file_path"], str)
        self.assertEqual(CarContract.objects.filter(pk=contract["id"]).count(), 1)

    def test_CS_13(self):
        """批量新增共用一个文件：替换不删盘，删除只在最后一个引用消失时删盘。"""
        first_project = self.make_project(project_id="SH-1")
        second_project = self.make_project(project_id="SH-2")
        response = self.batch_create([first_project.project_id, second_project.project_id], "HT-13")
        self.assertEqual(response.status_code, 201)
        first, second = [CarContract.objects.get(pk=pk) for pk in response.json()["created_ids"]]
        shared_path = first.file_path
        self.assertEqual(second.file_path, shared_path)
        disk = Path(settings.MEDIA_ROOT) / shared_path
        self.assertTrue(disk.is_file())

        # 替换其中一条：只改本条，不删共享的旧文件。
        response = self.client.post(
            f"{CONTRACT_URL}{first.pk}/upload-file/",
            {"file": self.make_pdf("替换.pdf", b"replaced")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertNotEqual(first.file_path, shared_path)
        self.assertEqual(second.file_path, shared_path)
        self.assertTrue(disk.is_file())

        # 删除一条：还有别的记录引用，不删盘。
        self.assertEqual(self.client.delete(f"{CONTRACT_URL}{first.pk}/").status_code, 204)
        self.assertTrue(disk.is_file())

        # 删除最后一条：删盘。
        self.assertEqual(self.client.delete(f"{CONTRACT_URL}{second.pk}/").status_code, 204)
        self.assertFalse(disk.exists())

    def test_CS_14(self):
        """判断依据必须是「同表是否还有其他记录引用该路径」。"""
        project = self.make_project()
        contract = self.create_contract(project).json()
        shared_path = contract["file_path"]
        twin = self.make_contract(project, file_path=shared_path, file_name=contract["file_name"])
        disk = Path(settings.MEDIA_ROOT) / shared_path
        self.assertTrue(disk.is_file())

        self.assertTrue(
            path_referenced_by_others(CarContract, shared_path, exclude_pk=twin.pk)
        )
        # 同表：删掉一条后，另一条仍在引用。
        self.assertEqual(
            self.client.delete(f"{CONTRACT_URL}{contract['id']}/").status_code, 204
        )
        self.assertTrue(disk.is_file())
        self.assertFalse(
            path_referenced_by_others(CarContract, shared_path, exclude_pk=twin.pk)
        )
        # 只剩自己：删记录时盘上的文件随之删除。
        self.assertEqual(self.client.delete(f"{CONTRACT_URL}{twin.pk}/").status_code, 204)
        self.assertFalse(disk.exists())

        # 「同表」不是「同库」：另一张表引用同一路径不算引用，共享保护不跨表。
        other = self.create_contract(self.make_project()).json()
        cross_path = other["file_path"]
        cross_disk = Path(settings.MEDIA_ROOT) / cross_path
        self.make_file(project, file_path=cross_path, file_name=other["file_name"])
        self.assertTrue(cross_disk.is_file())
        self.assertTrue(path_referenced_by_others(CarProjectFile, cross_path))
        self.assertEqual(self.client.delete(f"{CONTRACT_URL}{other['id']}/").status_code, 204)
        self.assertFalse(cross_disk.exists())

    def test_CS_15(self):
        """共享检查对三张表一视同仁：同一个编排函数、同一套行为。"""
        self.assertIs(contracts.delete_with_attachment, attachments.delete_with_attachment)
        self.assertIs(project_files.delete_with_attachment, attachments.delete_with_attachment)
        self.assertIs(misc_records.delete_with_attachment, attachments.delete_with_attachment)
        self.assertIs(contracts.create_with_attachment, attachments.create_with_attachment)
        self.assertIs(project_files.create_with_attachment, attachments.create_with_attachment)
        self.assertIs(misc_records.create_with_attachment, attachments.create_with_attachment)

        project = self.make_project()
        # 项目文件：没有批量接口，但共享判定照跑（D-08）。
        file_item = self.create_file(project).json()
        file_disk = Path(settings.MEDIA_ROOT) / file_item["file_path"]
        file_twin = self.make_file(
            project, file_path=file_item["file_path"], file_name=file_item["file_name"]
        )
        self.assertEqual(
            self.client.delete(f"{PROJECT_FILE_URL}{file_item['id']}/").status_code, 204
        )
        self.assertTrue(file_disk.is_file())
        self.assertEqual(self.client.delete(f"{PROJECT_FILE_URL}{file_twin.pk}/").status_code, 204)
        self.assertFalse(file_disk.exists())

        # 杂项备查：同一套判定。
        misc_item = self.create_misc().json()
        misc_disk = Path(settings.MEDIA_ROOT) / misc_item["file_path"]
        misc_twin = self.make_misc(
            file_path=misc_item["file_path"], file_name=misc_item["file_name"]
        )
        self.assertEqual(self.client.delete(f"{MISC_URL}{misc_item['id']}/").status_code, 204)
        self.assertTrue(misc_disk.is_file())
        self.assertEqual(self.client.delete(f"{MISC_URL}{misc_twin.pk}/").status_code, 204)
        self.assertFalse(misc_disk.exists())

    def test_CS_15a(self):
        """三张表新增必带 file：缺文件统一 400「附件必填」，四件套不可提交。"""
        project = self.make_project()
        cases = (
            (
                "合同",
                lambda **extra: self.client.post(
                    CONTRACT_URL,
                    {
                        "project_id": project.project_id,
                        "contract_code": "HT-15a",
                        "contract_type": str(self.contract_type.pk),
                        **extra,
                    },
                    format="multipart",
                ),
            ),
            (
                "项目文件",
                lambda **extra: self.client.post(
                    PROJECT_FILE_URL,
                    {
                        "project_id": project.project_id,
                        "file_type": str(self.file_type.pk),
                        "title": "产权证",
                        **extra,
                    },
                    format="multipart",
                ),
            ),
            (
                "杂项备查",
                lambda **extra: self.client.post(
                    MISC_URL,
                    {"record_type": str(self.misc_type.pk), "title": "框架协议", **extra},
                    format="multipart",
                ),
            ),
        )

        for label, post in cases:
            with self.subTest(kind=label):
                # 缺文件：字段挂在 file，文案三表统一。
                response = post()
                self.assertEqual(response.status_code, 400, label)
                self.assertEqual(response.json(), {"file": ["附件必填"]}, label)
                # 客户端不得直接提交四件套（AP-16、GL-15）。
                response = post(file_name="我自己起的名字.pdf", file=self.make_pdf())
                self.assertEqual(response.status_code, 400, label)
                self.assertEqual(response.json(), {"file_name": ["只读字段"]}, label)
                # 文件校验与 upload-file 一致（FL-02）。
                response = post(file=self.make_pdf("程序.exe"))
                self.assertEqual(response.status_code, 400, label)
                self.assertEqual(response.json(), {"file": ["不支持的文件类型"]}, label)

        # JSON 提交没有 file 字段，同样 400：不得先登记元信息后补附件。
        for label, url, payload in (
            (
                "合同",
                CONTRACT_URL,
                {
                    "project_id": project.project_id,
                    "contract_code": "HT-15a-json",
                    "contract_type": str(self.contract_type.pk),
                },
            ),
            (
                "项目文件",
                PROJECT_FILE_URL,
                {
                    "project_id": project.project_id,
                    "file_type": str(self.file_type.pk),
                    "title": "产权证",
                },
            ),
            ("杂项备查", MISC_URL, {"record_type": str(self.misc_type.pk), "title": "框架协议"}),
        ):
            response = self.client.post(url, payload, format="json")
            self.assertEqual(response.status_code, 400, label)
            self.assertEqual(response.json(), {"file": ["附件必填"]}, label)

        self.assertEqual(CarContract.objects.count(), 0)
        self.assertEqual(CarProjectFile.objects.count(), 0)
        self.assertEqual(MiscRecord.objects.count(), 0)


class ContractMultiProjectTests(CrossCuttingTestMixin, TestCase):
    """10.5 一份合同覆盖多个小区（CS-16 ~ CS-18）。"""

    def test_CS_16(self):
        """合同编号同项目唯一、跨项目可重复；两条线互不影响。"""
        first = self.make_project(project_id="U-1")
        second = self.make_project(project_id="U-2")

        self.assertEqual(self.create_contract(first, "HT-SAME").status_code, 201)
        self.assertEqual(self.create_contract(second, "HT-SAME").status_code, 201)
        self.assertEqual(CarContract.objects.filter(contract_code="HT-SAME").count(), 2)

        response = self.create_contract(first, "HT-SAME")
        self.assertEqual(response.status_code, 400)
        message = response.json()["contract_code"][0]
        self.assertIn("HT-SAME", message)
        self.assertIn("U-1", message)

        # GL-01：同一个 project_id 字符串可以同时存在于两条线，编号也各自独立。
        bike_project = self.make_project(model=BikeProject, project_id="U-1")
        response = self.client.post(
            "/api/bike-contracts/",
            {
                "project_id": bike_project.project_id,
                "contract_code": "HT-SAME",
                "contract_type": str(self.contract_type.pk),
                "file": self.make_pdf(),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(BikeContract.objects.filter(contract_code="HT-SAME").count(), 1)

    def test_CS_17(self):
        """按编号查询天然返回多条，必须分页。"""
        projects = [self.make_project(project_id=f"BC-{index}") for index in range(3)]
        for project in projects:
            self.make_contract(project, "HT-BC")

        response = self.client.get(f"{CONTRACT_URL}by-code/", {"contract_code": "HT-BC"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(set(body), {"count", "next", "previous", "results"})
        self.assertEqual(body["count"], 3)
        self.assertEqual(len(body["results"]), 3)
        self.assertIsNone(body["next"])
        self.assertIsNone(body["previous"])

        first_page = self.client.get(
            f"{CONTRACT_URL}by-code/", {"contract_code": "HT-BC", "page_size": 2}
        ).json()
        self.assertEqual(len(first_page["results"]), 2)
        self.assertIsNotNone(first_page["next"])

        second_page = self.client.get(
            f"{CONTRACT_URL}by-code/", {"contract_code": "HT-BC", "page_size": 2, "page": 2}
        ).json()
        self.assertEqual(len(second_page["results"]), 1)
        self.assertIsNotNone(second_page["previous"])
        seen = [row["id"] for row in first_page["results"] + second_page["results"]]
        self.assertEqual(len(set(seen)), 3)

        # 分页只有一处实现：调用方给出已知总数时不再额外 COUNT（F-22）。
        # 预警端点的两条线各数一次，合并后的 UNION 不再数第三次，结果不变。
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get("/api/warning/contract-expiry/", {"days": 3650})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["total_count"], body["car_count"] + body["bike_count"])
        count_sql = [
            query["sql"] for query in captured.captured_queries if "COUNT(" in query["sql"].upper()
        ]
        self.assertEqual(len(count_sql), 2, count_sql)

    def test_CS_18(self):
        """批量更新默认只改单条；显式确认才改全部副本。"""
        projects = [self.make_project(project_id=f"BU-{index}") for index in range(3)]
        records = [self.make_contract(project, "HT-BU") for project in projects]

        response = self.batch_update("HT-BU", {"remark": "只改一条"}, id=records[0].pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["id"], records[0].pk)
        self.assertEqual(
            CarContract.objects.filter(contract_code="HT-BU", remark="只改一条").count(), 1
        )

        # update_all 默认是 false，缺省不得变成「全改」。
        response = self.batch_update("HT-BU", {"remark": "省略 update_all"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("id", response.json())

        response = self.batch_update(
            "HT-BU", {"remark": "全改"}, update_all=True
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 3)
        self.assertEqual(
            CarContract.objects.filter(contract_code="HT-BU", remark="全改").count(), 3
        )


class WritePathConsistencyTests(CrossCuttingTestMixin, TestCase):
    """10.6 写入路径一致性（CS-19 ~ CS-21）。"""

    def test_CS_19(self):
        """全部写入路径的校验结果一致：批量不另写一套字段规则。"""
        project = self.make_project()
        other = self.make_project()

        # 金额：单条与批量逐字一致。
        single = self.create_contract(project, deposit_amount="-1")
        self.assertEqual(single.status_code, 400)
        self.assertEqual(single.json()["deposit_amount"], ["金额不能为负数"])
        batch = self.batch_create([other.project_id], "HT-19", deposit_amount="-1")
        self.assertEqual(batch.status_code, 400)
        self.assertEqual(
            batch.json()["errors"][0]["detail"]["deposit_amount"], ["金额不能为负数"]
        )

        # 未知字段：单条与批量一致。
        single = self.create_contract(project, unknown_field="x")
        self.assertEqual(single.json()["unknown_field"], ["未知字段"])
        batch = self.batch_create([other.project_id], "HT-19B", unknown_field="x")
        self.assertEqual(batch.json()["errors"][0]["detail"]["unknown_field"], ["未知字段"])

        # 枚举：单条编辑与批量更新一致。
        record = self.make_contract(project, "HT-19C")
        single = self.client.patch(
            f"{CONTRACT_URL}{record.pk}/", {"status": "非法值"}, format="json"
        )
        self.assertEqual(single.json()["status"], ["状态只能是进行中或已终止"])
        batch = self.batch_update("HT-19C", {"status": "非法值"}, id=record.pk)
        self.assertEqual(batch.status_code, 400)
        self.assertEqual(
            batch.json()["errors"][0]["detail"]["status"], ["状态只能是进行中或已终止"]
        )

        # 批量失败整批回滚，零条落库（CT-27 的失败原子性，不是第二套字段规则）。
        self.assertEqual(CarContract.objects.filter(contract_code="HT-19").count(), 0)

        # 字段解析只有一处实现（F-10、F-14）：同一个值从任何入口进来都走同一批助手。
        shared_helpers = {
            "csmp.api.contracts": (
                "clean_date",
                "clean_decimal",
                "clean_optional_text",
                "form_data",
                "json_dict",
                "parse_bool",
            ),
            "csmp.api.settlements": (
                "clean_date",
                "clean_decimal",
                "clean_optional_text",
                "json_dict",
                "parse_bool",
                "parse_query_date",
            ),
            "csmp.api.investments": (
                "clean_date",
                "clean_decimal",
                "clean_optional_text",
                "json_dict",
            ),
            "csmp.api.project_files": (
                "clean_date",
                "clean_optional_text",
                "form_data",
                "json_dict",
            ),
            "csmp.api.misc_records": (
                "clean_date",
                "clean_optional_text",
                "form_data",
                "json_dict",
            ),
            "csmp.api.projects": ("clean_datetime", "clean_optional_text", "json_dict"),
            "csmp.api.types": ("json_dict", "parse_bool"),
            "csmp.api.business_partners": ("clean_optional_text", "json_dict", "parse_bool"),
        }
        for module_name, helper_names in shared_helpers.items():
            module = importlib.import_module(module_name)
            for helper in helper_names:
                self.assertIs(
                    getattr(module, helper), getattr(fields_module, helper), f"{module_name}.{helper}"
                )

    def test_CS_20(self):
        """批量层只做调用方式：目标展开、单事务、附件一次、逐条日志。"""
        project = self.make_project()

        # 只读字段：四条路径同一文案，批量不额外放行。
        single = self.create_contract(project, created_by=str(self.user.pk))
        self.assertEqual(single.json()["created_by"], ["只读字段"])
        batch = self.batch_create([project.project_id], "HT-20", created_by=str(self.user.pk))
        self.assertEqual(batch.json()["errors"][0]["detail"]["created_by"], ["只读字段"])

        record = self.make_contract(project, "HT-20B")
        batch = self.batch_update("HT-20B", {"file_name": "x.pdf"}, id=record.pk)
        self.assertEqual(batch.json()["errors"][0]["detail"]["file_name"], ["只读字段"])
        single = self.client.patch(
            f"{CONTRACT_URL}{record.pk}/", {"file_name": "x.pdf"}, format="json"
        )
        self.assertEqual(single.json()["file_name"], ["只读字段"])

        # 类型闸门也复用单条校验：停用类型在单条与批量下逐字一致。
        self.contract_type.is_active = False
        self.contract_type.save()
        message = "该类型已停用，请选择其他类型或先在类型字典中启用"
        single = self.create_contract(project)
        self.assertEqual(single.json()["contract_type"], [message])
        batch = self.batch_create([project.project_id], "HT-20C")
        self.assertEqual(batch.json()["errors"][0]["detail"]["contract_type"], [message])

        # 批量新增的目标展开只做去重，不改变每条的校验结果。
        self.contract_type.is_active = True
        self.contract_type.save()
        response = self.batch_create(
            [project.project_id, project.project_id], "HT-20D"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["count"], 1)

    def test_CS_21(self):
        """新增字段时，全部写入路径的可见性与可写性必须一致。"""
        project = self.make_project()
        other = self.make_project()

        # 可写字段 device_count：新增 / 批量新增 / 编辑 / 批量更新四条路径都认。
        single = self.create_contract(project, "HT-21A", device_count="7")
        self.assertEqual(single.status_code, 201)
        self.assertEqual(single.json()["device_count"], 7)

        batch = self.batch_create([other.project_id], "HT-21B", device_count="9")
        self.assertEqual(batch.status_code, 201)
        created = CarContract.objects.get(pk=batch.json()["created_ids"][0])
        self.assertEqual(created.device_count, 9)

        record_id = single.json()["id"]
        response = self.client.patch(
            f"{CONTRACT_URL}{record_id}/", {"device_count": 11}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["device_count"], 11)

        response = self.batch_update("HT-21B", {"device_count": 13}, id=created.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["device_count"], 13)

        # 只读字段 file_size：四条路径都不可写，且都挂在 file_size 上。
        self.assertEqual(
            self.create_contract(project, "HT-21C", file_size="1").json()["file_size"],
            ["只读字段"],
        )
        self.assertEqual(
            self.batch_create([other.project_id], "HT-21D", file_size="1").json()["errors"][0][
                "detail"
            ]["file_size"],
            ["只读字段"],
        )
        self.assertEqual(
            self.client.patch(
                f"{CONTRACT_URL}{record_id}/", {"file_size": 1}, format="json"
            ).json()["file_size"],
            ["只读字段"],
        )
        self.assertEqual(
            self.batch_update("HT-21A", {"file_size": 1}, id=record_id).json()["errors"][0][
                "detail"
            ]["file_size"],
            ["只读字段"],
        )

        # 可见性：列表与详情都带 device_count，不因入口不同而缺列。
        detail = self.client.get(f"{CONTRACT_URL}{record_id}/").json()
        self.assertEqual(detail["device_count"], 11)
        rows = self.client.get(CONTRACT_URL, {"search": "HT-21A"}).json()["results"]
        self.assertEqual(rows[0]["device_count"], 11)
