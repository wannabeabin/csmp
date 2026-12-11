"""项目文件验收测试：每个函数对应一条 PF 需求编号。

14 条需求 = PF-01 ~ PF-14，与 spec/requirements.csv 的 test_name 列一一对应
（覆盖门禁 tools/check_coverage.py 按该列比对）。
"""
from __future__ import annotations

import json
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from csmp.auth import issue_token
from csmp.models import (
    BikeProject,
    BikeProjectFile,
    BusinessType,
    CarProject,
    CarProjectFile,
    OperationLog,
    User,
    UserProfile,
)

CAR_LIST = "/api/car-project-files/"
BIKE_LIST = "/api/bike-project-files/"


class ProjectFileTestMixin:
    """共享的 setUp、夹具与请求工具（TestCase 直接复用）。"""

    @classmethod
    def setUpClass(cls):
        cls._media_dir = tempfile.mkdtemp(prefix="csmp-pf-media-")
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
        self.user = User.objects.create_user("pf-user", "Pass#2026")
        UserProfile.objects.create(user=self.user, real_name="档案员")
        self.other_user = User.objects.create_user("pf-other", "Pass#2026")
        UserProfile.objects.create(user=self.other_user, real_name="接手人")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")
        self.seq = 0

        self.file_type = BusinessType.objects.create(
            name="产权证", scope="project_file", sort_order=1, is_active=True
        )
        self.contract_copy_type = BusinessType.objects.create(
            name="合同复印件", scope="project_file", sort_order=2, is_active=True
        )
        self.disabled_file_type = BusinessType.objects.create(
            name="停用文件性质", scope="project_file", sort_order=9, is_active=False
        )
        self.settlement_type = BusinessType.objects.create(
            name="电费", scope="settlement", sort_order=1, is_active=True
        )
        self.investment_type = BusinessType.objects.create(
            name="施工费", scope="investment", sort_order=1, is_active=True
        )
        self.misc_type = BusinessType.objects.create(name="会议纪要", scope="misc", sort_order=1, is_active=True)
        self.contract_type = BusinessType.objects.create(
            name="项目合同", scope="contract", sort_order=1, is_active=True
        )

    # --- 夹具 -------------------------------------------------------------

    def make_project(self, model=CarProject, **overrides):
        self.seq += 1
        values = {"project_id": f"PF-{self.seq:03d}", "project_name": f"小区{self.seq}"}
        values.update(overrides)
        return model.objects.create(**values)

    def make_withdrawn_project(self, model=CarProject, **overrides):
        values = {
            "status": "已撤场",
            "end_at": timezone.now(),
        }
        values.update(overrides)
        return self.make_project(model=model, **values)

    def make_pdf(self, name="产权证.pdf", content=b"%PDF-1.4 pf-test"):
        return SimpleUploadedFile(name, content, content_type="application/pdf")

    def make_file(self, project, model=CarProjectFile, title="产权证", **overrides):
        self.seq += 1
        values = {
            "project": project,
            "file_type": self.file_type,
            "title": title,
            "file_name": f"{title}.pdf",
            "file_path": f"project_files/fixture-{self.seq}.pdf",
            "file_size": 15,
            "file_uploaded_at": timezone.now(),
        }
        values.update(overrides)
        return model.objects.create(**values)

    # --- 请求工具 ---------------------------------------------------------

    def create_data(self, project, **overrides):
        data = {
            "project_id": project.project_id,
            "file_type": str(self.file_type.pk),
            "title": "产权证",
            "file": self.make_pdf(),
        }
        data.update(overrides)
        return data

    def create_file(self, project, url=CAR_LIST, **overrides):
        return self.client.post(url, self.create_data(project, **overrides), format="multipart")

    def full_put_payload(self, item):
        return {
            "project_id": item.project.project_id,
            "file_type": item.file_type_id,
            "title": item.title,
            "file_no": item.file_no,
            "party_a": item.party_a,
            "party_b": item.party_b,
            "party_c": item.party_c,
            "file_date": item.file_date.isoformat() if item.file_date else None,
            "valid_until": item.valid_until.isoformat() if item.valid_until else None,
            "remark": item.remark,
        }


class ProjectFileTests(ProjectFileTestMixin, TestCase):
    def test_PF_01(self):
        """project_id 必填且必须存在于同线项目表；缺参 400 指向 project_id。"""
        project = self.make_project()

        response = self.client.post(
            CAR_LIST,
            {
                "file_type": str(self.file_type.pk),
                "title": "产权证",
                "file": self.make_pdf(),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"project_id": ["该字段必填"]})

        response = self.create_file(project, project_id="NO-SUCH")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["project_id"], ["项目不存在，请先在项目表中创建该项目"])

        response = self.create_file(project, project_id="null")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["project_id"], ["必须是合法字符串"])

        response = self.create_file(project)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["project_id"], project.project_id)

        # GL-01：两条线物理隔离，单车接口不认汽车项目。
        response = self.create_file(project, url=BIKE_LIST)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["project_id"], ["项目不存在，请先在项目表中创建该项目"])

        bike_project = self.make_project(model=BikeProject)
        response = self.create_file(bike_project, url=BIKE_LIST)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["project_id"], bike_project.project_id)

    def test_PF_02(self):
        """撤场禁入：不能新建、不能补传/更换附件；文本字段仍可编辑；迁入迁出看两端。"""
        withdrawn = self.make_withdrawn_project(project_id="PF-WD", project_name="已撤小区")
        operating = self.make_project(project_id="PF-OP", project_name="在营小区")

        # 新建一律拒绝，文案含项目名称与业务名词。
        response = self.create_file(withdrawn)
        self.assertEqual(response.status_code, 400)
        message = response.json()["project_id"][0]
        self.assertEqual(message, "项目「已撤小区」已撤场，不能新增文件")

        # 保留在原撤场项目下的历史文件仍可编辑文本字段。
        historical = self.make_file(withdrawn)
        response = self.client.patch(f"{CAR_LIST}{historical.pk}/", {"remark": "撤场后补备注"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["remark"], "撤场后补备注")

        response = self.client.patch(
            f"{CAR_LIST}{historical.pk}/",
            {"party_a": "补登甲方", "file_date": "2026-02-01"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["party_a"], "补登甲方")
        self.assertEqual(response.json()["file_date"], "2026-02-01")

        payload = self.full_put_payload(historical)
        payload["title"] = "产权证（补正）"
        response = self.client.put(f"{CAR_LIST}{historical.pk}/", payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["title"], "产权证（补正）")

        # 附件四件套在撤场后不可写：补传 / 更换都 400。
        response = self.client.post(
            f"{CAR_LIST}{historical.pk}/upload-file/", {"file": self.make_pdf("new.pdf")}, format="multipart"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "项目「已撤小区」已撤场，不能更换文件附件")

        response = self.client.post(
            f"{CAR_LIST}{historical.pk}/upload-file/", {}, format="multipart"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("不能更换文件附件", response.json()["error"])

        # 迁出：源项目已撤场 → 400。
        response = self.client.patch(
            f"{CAR_LIST}{historical.pk}/", {"project_id": operating.project_id}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("不能迁出文件", response.json()["project_id"][0])

        # 迁入：目标项目已撤场 → 400。
        moving = self.make_file(operating)
        response = self.client.patch(
            f"{CAR_LIST}{moving.pk}/", {"project_id": withdrawn.project_id}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("不能迁入文件", response.json()["project_id"][0])

        # 源与目标均已撤场时先报源（迁出，CS-02）。
        withdrawn2 = self.make_withdrawn_project(project_id="PF-WD2", project_name="另一撤场小区")
        response = self.client.patch(
            f"{CAR_LIST}{historical.pk}/", {"project_id": withdrawn2.project_id}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["project_id"][0], "项目「已撤小区」已撤场，不能迁出文件"
        )

        # 两端均运营中 → 允许迁移。
        target = self.make_project(project_id="PF-OP2", project_name="另一在营小区")
        response = self.client.patch(f"{CAR_LIST}{moving.pk}/", {"project_id": target.project_id}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["project_id"], target.project_id)

        # 迁到撤场项目上同时补传附件也不行：PATCH 是 JSON，附件只能走 upload-file。
        response = self.client.patch(
            f"{CAR_LIST}{moving.pk}/", {"project_id": withdrawn.project_id, "file": "x"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_PF_03(self):
        """file_type 必填、存在且 scope=project_file；其他 scope 报「不适用于项目文件」。"""
        project = self.make_project()

        response = self.client.post(
            CAR_LIST, {"project_id": project.project_id, "title": "产权证", "file": self.make_pdf()},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["file_type"], ["请选择文件性质"])

        response = self.create_file(project, file_type="999999")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["file_type"], ["类型不存在，请先在类型字典中创建"])

        response = self.create_file(project, file_type="not-a-number")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["file_type"], ["必须是类型 id"])

        # 结算费用类型不得作为文件性质。
        response = self.create_file(project, file_type=str(self.settlement_type.pk))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["file_type"], ["该类型不适用于项目文件"])

        response = self.create_file(project)
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["file_type"], self.file_type.pk)
        self.assertEqual(body["file_type_name"], "产权证")

        # 反向：文件性质也不得当作结算费用类型（10.2 五处同一套判断）。
        response = self.client.post(
            "/api/car-settlements/",
            {
                "project_id": project.project_id,
                "period_start": "2026-01-01",
                "period_end": "2026-01-31",
                "fee_type": str(self.file_type.pk),
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["fee_type"], ["该类型不适用于结算"])

    def test_PF_04(self):
        """新建/更换性质必须启用；编辑历史记录保留原类型时停用也放行。"""
        project = self.make_project()

        response = self.create_file(project, file_type=str(self.disabled_file_type.pk))
        self.assertEqual(response.status_code, 400)
        self.assertIn("该类型已停用", response.json()["file_type"][0])

        response = self.create_file(project)
        self.assertEqual(response.status_code, 201)
        pk = response.json()["id"]

        # 原类型停用后：保留原类型的 PATCH / PUT 仍可编辑（CS-05 第 ① 步）。
        self.file_type.is_active = False
        self.file_type.save()

        response = self.client.patch(f"{CAR_LIST}{pk}/", {"remark": "停用后补录"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["remark"], "停用后补录")

        item = CarProjectFile.objects.get(pk=pk)
        payload = self.full_put_payload(item)
        payload["title"] = "停用后改标题"
        response = self.client.put(f"{CAR_LIST}{pk}/", payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["title"], "停用后改标题")

        # 更换到一个停用类型 → 拒绝；更换到启用类型 → 放行。
        response = self.client.patch(f"{CAR_LIST}{pk}/", {"file_type": self.disabled_file_type.pk}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("该类型已停用", response.json()["file_type"][0])

        response = self.client.patch(
            f"{CAR_LIST}{pk}/", {"file_type": self.contract_copy_type.pk}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["file_type_name"], "合同复印件")

    def test_PF_05(self):
        """选错 scope 时给「该类型不适用于项目文件」，不得报「该文件性质不存在」。"""
        project = self.make_project()
        record = self.make_file(project)

        for wrong_type in (
            self.settlement_type,
            self.investment_type,
            self.misc_type,
            self.contract_type,
        ):
            response = self.create_file(project, file_type=str(wrong_type.pk))
            self.assertEqual(response.status_code, 400)
            message = response.json()["file_type"][0]
            self.assertEqual(message, "该类型不适用于项目文件")
            self.assertNotIn("不存在", message)

            response = self.client.patch(f"{CAR_LIST}{record.pk}/", {"file_type": wrong_type.pk}, format="json")
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()["file_type"], ["该类型不适用于项目文件"])

        # 字典空与选错类型是两种提示：前者指路类型字典（CS-06）。
        record.delete()
        BusinessType.objects.filter(scope="project_file").delete()
        response = self.create_file(project, file_type=str(self.settlement_type.pk))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["file_type"],
            ["还没有可用的文件性质，请先在类型字典中新增（适用范围选文件性质）"],
        )

    def test_PF_06(self):
        """title 必填、最长 200；file_no 可空、最长 50；PUT 漏传 title 400。"""
        project = self.make_project()

        response = self.client.post(
            CAR_LIST,
            {"project_id": project.project_id, "file_type": str(self.file_type.pk), "file": self.make_pdf()},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["title"], ["该字段必填"])

        for blank in ("", "   "):
            response = self.create_file(project, title=blank)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()["title"], ["该字段必填"])

        response = self.create_file(project, title="文" * 201)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["title"], ["最长 200 字"])

        response = self.create_file(project, title="文" * 200)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(response.json()["title"]), 200)
        pk = response.json()["id"]

        # file_no 可空：省略、空串都落 NULL（GL-11）。
        response = self.create_file(project)
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["file_no"])

        response = self.create_file(project, file_no="")
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["file_no"])
        self.assertIsNone(CarProjectFile.objects.get(pk=response.json()["id"]).file_no)

        response = self.create_file(project, file_no="N" * 51)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["file_no"], ["最长 50 字"])

        response = self.create_file(project, file_no="N" * 50)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(response.json()["file_no"]), 50)

        # PUT 漏传 title → 400，不得静默（AP-07b、E-16）。
        payload = self.full_put_payload(CarProjectFile.objects.get(pk=pk))
        del payload["title"]
        response = self.client.put(f"{CAR_LIST}{pk}/", payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["title"], ["该字段必填"])

        # PATCH 空对象 400（AP-07c）。
        response = self.client.patch(f"{CAR_LIST}{pk}/", {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "没有需要更新的字段")

    def test_PF_07(self):
        """甲/乙/丙方全部可空且彼此独立，不强制要求乙方。"""
        project = self.make_project()

        # 单方文件只填甲方。
        response = self.create_file(project, party_a="甲方公司")
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["party_a"], "甲方公司")
        self.assertIsNone(body["party_b"])
        self.assertIsNone(body["party_c"])
        pk = body["id"]

        # 双方文件可填甲乙。
        response = self.create_file(project, party_a="甲方公司", party_b="乙方公司")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["party_b"], "乙方公司")
        self.assertIsNone(response.json()["party_c"])

        # 只填乙方 / 只填丙方同样合法。
        response = self.create_file(project, party_b="只填乙方")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["party_b"], "只填乙方")
        self.assertIsNone(response.json()["party_a"])

        response = self.create_file(project, party_c="只填丙方")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["party_c"], "只填丙方")

        # 三者彼此独立：清空甲不影响乙丙。
        response = self.client.patch(
            f"{CAR_LIST}{pk}/", {"party_a": None, "party_b": "乙方公司", "party_c": "丙方公司"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIsNone(body["party_a"])
        self.assertEqual(body["party_b"], "乙方公司")
        self.assertEqual(body["party_c"], "丙方公司")

        response = self.client.patch(f"{CAR_LIST}{pk}/", {"party_a": "重新填写"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["party_a"], "重新填写")
        self.assertEqual(response.json()["party_b"], "乙方公司")

        # 空串清空落 NULL。
        response = self.client.patch(f"{CAR_LIST}{pk}/", {"party_b": ""}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["party_b"])
        self.assertIsNone(CarProjectFile.objects.get(pk=pk).party_b)

        # 长度上限 100。
        response = self.create_file(project, party_a="甲" * 101)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["party_a"], ["最长 100 字"])
        response = self.create_file(project, party_b="乙" * 101)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["party_b"], ["最长 100 字"])
        response = self.create_file(project, party_c="丙" * 101)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["party_c"], ["最长 100 字"])

    def test_PF_08(self):
        """file_date、valid_until 可空；同时存在时 valid_until 不得早于 file_date。"""
        project = self.make_project()

        response = self.create_file(project)
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["file_date"])
        self.assertIsNone(response.json()["valid_until"])
        pk = response.json()["id"]

        response = self.create_file(project, file_date="2026-01-10")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["file_date"], "2026-01-10")
        self.assertIsNone(response.json()["valid_until"])

        response = self.create_file(project, valid_until="2026-12-31")
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["file_date"])
        self.assertEqual(response.json()["valid_until"], "2026-12-31")

        response = self.create_file(project, file_date="2026-13-01")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["file_date"], ["日期格式不正确"])

        # 有效期早于签署日期 → 400。
        response = self.create_file(project, file_date="2026-05-10", valid_until="2026-05-09")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["valid_until"], ["有效期至不得早于签署/出具日期"])

        # 同一天允许。
        response = self.create_file(project, file_date="2026-05-10", valid_until="2026-05-10")
        self.assertEqual(response.status_code, 201)

        # PATCH 只改一端时用另一端的历史值参与比较。
        response = self.client.patch(f"{CAR_LIST}{pk}/", {"file_date": "2026-06-01"}, format="json")
        self.assertEqual(response.status_code, 200)

        response = self.client.patch(f"{CAR_LIST}{pk}/", {"valid_until": "2026-05-31"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["valid_until"], ["有效期至不得早于签署/出具日期"])

        response = self.client.patch(f"{CAR_LIST}{pk}/", {"valid_until": "2026-06-30"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["valid_until"], "2026-06-30")

        # 清空后不再比较。
        response = self.client.patch(f"{CAR_LIST}{pk}/", {"valid_until": ""}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["valid_until"])

        response = self.client.patch(f"{CAR_LIST}{pk}/", {"file_date": None}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["file_date"])

    def test_PF_09(self):
        """附件必填：新增必须同一次请求带 multipart file，缺文件 400「附件必填」。"""
        project = self.make_project()

        response = self.client.post(
            CAR_LIST,
            {"project_id": project.project_id, "file_type": str(self.file_type.pk), "title": "产权证"},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"file": ["附件必填"]})

        # JSON 提交没有 file 字段，同样 400（不得先登记元信息后补附件）。
        response = self.client.post(
            CAR_LIST,
            {"project_id": project.project_id, "file_type": str(self.file_type.pk), "title": "产权证"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"file": ["附件必填"]})
        self.assertEqual(CarProjectFile.objects.count(), 0)

        # 带文件 → 四件套由服务端生成。
        content = b"%PDF-1.4 with-file"
        response = self.create_file(project, file=self.make_pdf("原件扫描件.pdf", content))
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["file_name"], "原件扫描件.pdf")
        self.assertEqual(body["file_size"], len(content))
        self.assertTrue(body["file_path"].startswith("project_files/"))
        self.assertNotIn("原件扫描件", body["file_path"])
        self.assertIsNotNone(body["file_uploaded_at"])

        disk = Path(settings.MEDIA_ROOT) / body["file_path"]
        self.assertTrue(disk.is_file())
        self.assertEqual(disk.read_bytes(), content)

        # 客户端不得直接提交四件套。
        response = self.create_file(project, file_name="我自己起的名字.pdf")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["file_name"], ["只读字段"])

        # 上传后只能替换、不能移除：没有 remove-file 端点（FL-10、E-17）。
        pk = body["id"]
        for path in (
            f"{CAR_LIST}{pk}/remove-file/",
            f"{CAR_LIST}{pk}/delete-file/",
            f"{CAR_LIST}{pk}/files/",
        ):
            self.assertEqual(self.client.post(path, {}, format="json").status_code, 404)
            self.assertEqual(self.client.delete(path).status_code, 404)

        # 替换的唯一入口是 upload-file。
        response = self.client.post(
            f"{CAR_LIST}{pk}/upload-file/", {"file": self.make_pdf("换一份.pdf")}, format="multipart"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"message": "操作成功"})
        self.assertEqual(CarProjectFile.objects.get(pk=pk).file_name, "换一份.pdf")
        self.assertTrue(Path(settings.MEDIA_ROOT, CarProjectFile.objects.get(pk=pk).file_path).is_file())

    def test_PF_10(self):
        """附件四件套只读：请求体出现即 400 并按字段名列出（AP-16）。"""
        project = self.make_project()
        response = self.create_file(project)
        self.assertEqual(response.status_code, 201)
        pk = response.json()["id"]
        current = CarProjectFile.objects.get(pk=pk)
        original_path = current.file_path
        disk = Path(settings.MEDIA_ROOT) / original_path
        disk.parent.mkdir(parents=True, exist_ok=True)
        disk.write_bytes(b"keep")

        for field, value in (
            ("file_name", "改个名字.pdf"),
            ("file_path", "project_files/other.pdf"),
            ("file_size", 999),
            ("file_uploaded_at", "2026-01-01T00:00:00+08:00"),
        ):
            response = self.client.patch(f"{CAR_LIST}{pk}/", {field: value}, format="json")
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json(), {field: ["只读字段"]})

        # 一次提交四个 → 四个都列出来。
        response = self.client.patch(
            f"{CAR_LIST}{pk}/",
            {
                "file_name": "x.pdf",
                "file_path": "p",
                "file_size": 1,
                "file_uploaded_at": "2026-01-01T00:00:00+08:00",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            set(response.json()), {"file_name", "file_path", "file_size", "file_uploaded_at"}
        )

        # 「传了但值没变」一样拒绝（不做值比较）。
        response = self.client.patch(f"{CAR_LIST}{pk}/", {"file_name": current.file_name}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"file_name": ["只读字段"]})

        # PUT 同样拒绝，且优先于「漏传可写字段」。
        response = self.client.put(f"{CAR_LIST}{pk}/", {"file_size": current.file_size}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"file_size": ["只读字段"]})

        payload = self.full_put_payload(CarProjectFile.objects.get(pk=pk))
        payload["file_path"] = "project_files/hack.pdf"
        response = self.client.put(f"{CAR_LIST}{pk}/", payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"file_path": ["只读字段"]})

        # 记录与磁盘文件都没有被改动。
        current.refresh_from_db()
        self.assertEqual(current.file_path, original_path)
        self.assertEqual(current.file_name, "产权证.pdf")
        self.assertTrue(disk.is_file())

    def test_PF_11(self):
        """created_by 创建时写入、之后只读；列表带 created_by_name；审计用业务值。"""
        project = self.make_project(project_id="PF-AUD", project_name="审计小区")

        response = self.create_file(project, file_date="2026-01-01", valid_until="2026-12-31")
        self.assertEqual(response.status_code, 201)
        body = response.json()
        pk = body["id"]
        self.assertEqual(body["created_by"], self.user.pk)
        self.assertEqual(body["created_by_name"], "档案员")

        # 客户端不得写 created_by / created_by_name。
        response = self.create_file(project, created_by=self.user.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["created_by"], ["只读字段"])

        response = self.create_file(project, created_by_name="冒名")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["created_by_name"], ["只读字段"])

        response = self.client.patch(f"{CAR_LIST}{pk}/", {"created_by": self.other_user.pk}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["created_by"], ["只读字段"])

        # 列表返回 created_by_name。
        response = self.client.get(CAR_LIST)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["created_by_name"], "档案员")

        # 别人改这条记录，创建人不变。
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.other_user)}")
        response = self.client.patch(f"{CAR_LIST}{pk}/", {"remark": "接手人改的"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["created_by"], self.user.pk)
        self.assertEqual(response.json()["created_by_name"], "档案员")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(self.user)}")

        # 审计：create 一条，changes 用业务值、record_desc 用「小区名称 - 文件名称」。
        create_log = OperationLog.objects.get(
            action="create", table_name="car_project_files", record_id=pk
        )
        changes = json.loads(create_log.changes)
        self.assertEqual(create_log.record_desc, "审计小区 - 产权证")
        self.assertEqual(changes["project_id"], {"old": None, "new": "PF-AUD"})
        self.assertEqual(changes["file_type"], {"old": None, "new": "产权证"})
        self.assertEqual(changes["file_date"], {"old": None, "new": "2026-01-01"})
        self.assertEqual(changes["title"], {"old": None, "new": "产权证"})
        self.assertEqual(create_log.username, "pf-user")

        # PUT 全量提交但值都没变 → 不写 update 日志（LG-06a、E-08）。
        update_count = OperationLog.objects.filter(action="update", record_id=pk).count()
        payload = self.full_put_payload(CarProjectFile.objects.get(pk=pk))
        payload["remark"] = "接手人改的"
        response = self.client.put(f"{CAR_LIST}{pk}/", payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(OperationLog.objects.filter(action="update", record_id=pk).count(), update_count)

        # 真实修改 → 一条 update，changes 仍是业务值。
        response = self.client.patch(f"{CAR_LIST}{pk}/", {"title": "新产权证"}, format="json")
        self.assertEqual(response.status_code, 200)
        update_log = OperationLog.objects.filter(action="update", record_id=pk).latest("id")
        self.assertEqual(json.loads(update_log.changes)["title"], {"old": "产权证", "new": "新产权证"})
        self.assertEqual(update_log.record_desc, "审计小区 - 新产权证")

        # 删除留 delete 日志，旧值用业务值。
        response = self.client.delete(f"{CAR_LIST}{pk}/")
        self.assertEqual(response.status_code, 204)
        delete_log = OperationLog.objects.get(action="delete", record_id=pk)
        changes = json.loads(delete_log.changes)
        self.assertEqual(changes["project_id"], {"old": "PF-AUD", "new": None})
        self.assertEqual(changes["file_type"], {"old": "产权证", "new": None})
        self.assertEqual(delete_log.record_desc, "审计小区 - 新产权证")
        self.assertEqual(delete_log.table_name, "car_project_files")

    def test_PF_12(self):
        """默认 file_date 降序、created_at 降序；筛选、搜索、排序按 AP-17。"""
        p1 = self.make_project(project_id="ORD-1", project_name="东部花园")
        p2 = self.make_project(project_id="ORD-2", project_name="西部花园")

        mar = self.make_file(
            p1, title="产权证", file_no="NO-AAA", party_a="甲方公司", party_b="乙方公司",
            party_c="丙方公司", file_date=date(2026, 3, 10),
        )
        jan = self.make_file(
            p1, title="检测报告", file_type=self.contract_copy_type, file_no="NO-BBB",
            file_date=date(2026, 1, 15), valid_until=date(2026, 6, 30),
        )
        nodate = self.make_file(p2, title="备案表", remark="待补日期")
        feb = self.make_file(p2, title="租赁凭证", file_date=date(2026, 2, 20))

        response = self.client.get(CAR_LIST)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(set(body), {"count", "next", "previous", "results"})
        # file_date 降序，未填日期的排最后（nulls_last）；id 升序兜底。
        self.assertEqual([r["id"] for r in body["results"]], [mar.pk, feb.pk, jan.pk, nodate.pk])

        # 同一 file_date 时按 created_at 降序。
        same_a = self.make_file(p1, title="同日A", file_date=date(2026, 5, 1))
        same_b = self.make_file(p1, title="同日B", file_date=date(2026, 5, 1))
        CarProjectFile.objects.filter(pk=same_a.pk).update(created_at=timezone.now() - timedelta(days=2))
        response = self.client.get(CAR_LIST)
        ids = [r["id"] for r in response.json()["results"]]
        self.assertLess(ids.index(same_b.pk), ids.index(same_a.pk))

        # 筛选：file_type / project_id。
        response = self.client.get(f"{CAR_LIST}?file_type={self.contract_copy_type.pk}")
        self.assertEqual({r["id"] for r in response.json()["results"]}, {jan.pk})

        response = self.client.get(f"{CAR_LIST}?project_id={p2.project_id}")
        self.assertEqual({r["id"] for r in response.json()["results"]}, {nodate.pk, feb.pk})

        response = self.client.get(f"{CAR_LIST}?file_type=abc")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["file_type"], ["必须传类型 id"])

        # 搜索：文件名称、编号、三方、小区名称/ID。
        response = self.client.get(f"{CAR_LIST}?search=检测")
        self.assertEqual({r["id"] for r in response.json()["results"]}, {jan.pk})
        response = self.client.get(f"{CAR_LIST}?search=NO-AAA")
        self.assertEqual({r["id"] for r in response.json()["results"]}, {mar.pk})
        response = self.client.get(f"{CAR_LIST}?search=丙方")
        self.assertEqual({r["id"] for r in response.json()["results"]}, {mar.pk})
        response = self.client.get(f"{CAR_LIST}?search=乙方")
        self.assertEqual({r["id"] for r in response.json()["results"]}, {mar.pk})
        response = self.client.get(f"{CAR_LIST}?search=西部花园")
        self.assertEqual({r["id"] for r in response.json()["results"]}, {nodate.pk, feb.pk})
        response = self.client.get(f"{CAR_LIST}?search=ORD-1")
        self.assertIn(mar.pk, {r["id"] for r in response.json()["results"]})

        # 排序字段只认 file_date / valid_until / created_at。
        response = self.client.get(f"{CAR_LIST}?ordering=file_date")
        dates = [r["file_date"] for r in response.json()["results"]]
        self.assertEqual(dates, sorted(dates, key=lambda v: (v is None, v or "")))

        response = self.client.get(f"{CAR_LIST}?ordering=-valid_until")
        self.assertEqual(response.json()["results"][0]["id"], jan.pk)

        for illegal in ("title", "file_size", "project_name"):
            response = self.client.get(f"{CAR_LIST}?ordering={illegal}")
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()["ordering"], ["非法排序字段"])

        # 未声明的筛选参数一律 400（AP-18）。
        for param in ("is_active", "file_date_from", "file_name", "party_a"):
            response = self.client.get(f"{CAR_LIST}?{param}=x")
            self.assertEqual(response.status_code, 400)
            self.assertIn(param, response.json())

    def test_PF_13(self):
        """删除按 FL-11 查同表引用；替换「写新 → 保存 → 删旧」；下载与磁盘处理。"""
        project = self.make_project(project_id="PF-DISK", project_name="磁盘小区")

        # --- 删除：最后一个引用消失才删盘 ---
        response = self.create_file(project)
        self.assertEqual(response.status_code, 201)
        first = CarProjectFile.objects.get(pk=response.json()["id"])
        disk = Path(settings.MEDIA_ROOT) / first.file_path
        self.assertTrue(disk.is_file())

        # 制造同表共享同一 file_path 的两条记录（CS-13 / CS-15 的统一逻辑）。
        shared = self.make_file(project, title="共享件", file_path=first.file_path, file_name=first.file_name)

        response = self.client.delete(f"{CAR_LIST}{first.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertTrue(disk.is_file(), "还有别的记录引用同一路径，不得删盘")
        self.assertTrue(CarProjectFile.objects.filter(pk=shared.pk).exists())

        response = self.client.delete(f"{CAR_LIST}{shared.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(disk.is_file(), "最后一个引用消失后才删盘")

        # --- 替换：写新 → 保存 → 删旧 ---
        response = self.create_file(project, file=self.make_pdf("旧版.pdf", b"old-bytes"))
        self.assertEqual(response.status_code, 201)
        pk = response.json()["id"]
        old_path = response.json()["file_path"]
        old_disk = Path(settings.MEDIA_ROOT) / old_path
        self.assertTrue(old_disk.is_file())

        response = self.client.post(
            f"{CAR_LIST}{pk}/upload-file/", {"file": self.make_pdf("新版.pdf", b"new-bytes-longer")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200)
        item = CarProjectFile.objects.get(pk=pk)
        self.assertEqual(item.file_name, "新版.pdf")
        self.assertEqual(item.file_size, len(b"new-bytes-longer"))
        new_disk = Path(settings.MEDIA_ROOT) / item.file_path
        self.assertTrue(new_disk.is_file())
        self.assertFalse(old_disk.exists(), "旧文件在保存后被删除")

        upload_log = OperationLog.objects.filter(action="upload", record_id=pk).latest("id")
        self.assertEqual(json.loads(upload_log.changes)["file_name"], {"old": "旧版.pdf", "new": "新版.pdf"})

        # 下载：二进制、附件头、长度取磁盘实际大小。
        response = self.client.get(f"{CAR_LIST}{pk}/download-file/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"new-bytes-longer")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Content-Length"], str(item.file_size))
        self.assertFalse(OperationLog.objects.filter(action="download", record_id=pk).exists())

        # --- 共享旧路径时替换不误删 ---
        shared_path = item.file_path
        twin = self.make_file(project, title="同路径副本", file_path=shared_path, file_name=item.file_name)
        response = self.client.post(
            f"{CAR_LIST}{twin.pk}/upload-file/", {"file": self.make_pdf("副本新版.pdf")}, format="multipart"
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Path(settings.MEDIA_ROOT, shared_path).is_file(), "仍被另一条记录引用，不得删旧文件")

        # --- 删除记录时磁盘删除失败不影响成功（FL-11c） ---
        failed = self.make_file(project, title="删盘失败")
        failed_disk = Path(settings.MEDIA_ROOT) / failed.file_path
        failed_disk.parent.mkdir(parents=True, exist_ok=True)
        failed_disk.write_bytes(b"x")
        with patch("pathlib.Path.unlink", side_effect=OSError("disk error")):
            response = self.client.delete(f"{CAR_LIST}{failed.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(CarProjectFile.objects.filter(pk=failed.pk).exists())

        # --- 磁盘文件丢失时下载 404，不返回空文件 ---
        gone = self.make_file(project, title="丢文件", file_path="project_files/not-exist.pdf")
        response = self.client.get(f"{CAR_LIST}{gone.pk}/download-file/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"], "文件不存在")
        self.assertFalse(OperationLog.objects.filter(action="download", record_id=gone.pk).exists())

    def test_PF_14(self):
        """两条线各一张文件表：同一 project_id 互不影响，汽车文件不出现在单车列表。"""
        bike_file = self.make_file(
            self.make_project(model=BikeProject, project_id="SHARED-1", project_name="共用小区"),
            model=BikeProjectFile,
            title="单车产权证",
        )
        shared_project = self.make_project(project_id="SHARED-1", project_name="共用小区")
        car_file = self.make_file(shared_project, title="汽车产权证")

        response = self.client.get(CAR_LIST)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual([r["id"] for r in response.json()["results"]], [car_file.pk])
        self.assertEqual(response.json()["results"][0]["project_id"], "SHARED-1")

        response = self.client.get(BIKE_LIST)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual([r["id"] for r in response.json()["results"]], [bike_file.pk])

        # 两表各自自增，同一 pk 在两条线上都可能有记录：跨线只能按「本线不存在」判定 404。
        response = self.create_file(shared_project, title="汽车新增")
        self.assertEqual(response.status_code, 201)
        car_new = CarProjectFile.objects.get(pk=response.json()["id"])
        self.assertEqual(self.client.get(f"{BIKE_LIST}{car_new.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"{BIKE_LIST}{car_new.pk}/download-file/").status_code, 404)
        self.assertEqual(self.client.get(f"{CAR_LIST}{car_new.pk}/").status_code, 200)

        # 汽车线新建的文件不落到单车表。
        self.assertEqual(BikeProjectFile.objects.count(), 1)
        self.assertEqual(CarProjectFile.objects.count(), 2)
        self.assertEqual(BikeProjectFile.objects.get(pk=bike_file.pk).title, "单车产权证")

        # 单车线新建的文件不落到汽车表。
        bike_project = BikeProject.objects.create(project_id="SHARED-2", project_name="单车独有小区")
        response = self.create_file(bike_project, url=BIKE_LIST, title="单车新增")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(CarProjectFile.objects.count(), 2)
        self.assertEqual(BikeProjectFile.objects.count(), 2)
        self.assertEqual(self.client.get(CAR_LIST).json()["count"], 2)
        self.assertEqual(self.client.get(BIKE_LIST).json()["count"], 2)
