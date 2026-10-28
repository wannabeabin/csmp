"""导入导出契约一致性

导入导出最容易出的不是逻辑错，而是**契约漂移**：模板列改了、导入不认；
模型字段改名了、导出那一列永远是空。这些都不报错，只是数据悄悄变少。

本模块把三条硬约束变成测试：

1. 契约里的字段名都真实存在于模型 —— 写错字段名不会静默失效
2. 导出声明的列都存在于序列化器 —— 写错列名不会导出一列空
3. 模板表头 == 契约表头 —— 导入核对与模板生成读的是同一份数据
"""

import re
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

import core.views as views_module
from core.exports.contracts import DATA_TYPES, get_config
from core.views import __all__ as VIEW_NAMES


def _model_field_names(model):
    """模型的可用字段名

    外键的 ``name`` 是关系名（project），``attname`` 才是数据库列名
    （project_id）——契约里写的是后者，因为导入表填的就是小区ID。
    """
    names = set()
    for field in model._meta.concrete_fields:
        names.add(field.name)
        if field.is_relation:
            names.add(field.attname)
    return names


def _exporting_viewsets():
    for name in VIEW_NAMES:
        viewset = getattr(views_module, name)
        if getattr(viewset, 'EXPORT_COLUMNS', None):
            yield name, viewset


class ContractFieldTests(SimpleTestCase):
    """契约字段必须与模型真实字段对得上"""

    def test_field_names_exist_on_model(self):
        for key, config in DATA_TYPES.items():
            actual = _model_field_names(config.model)
            for spec in config.fields:
                with self.subTest(type=key, field=spec.name):
                    self.assertIn(
                        spec.name, actual,
                        f'{key} 的「{spec.label}」指向不存在的字段 {spec.name}',
                    )

    def test_labels_are_unique(self):
        for key, config in DATA_TYPES.items():
            labels = config.headers
            with self.subTest(type=key):
                self.assertEqual(
                    len(labels), len(set(labels)),
                    f'{key} 的模板列名有重复，导入会按名称错配',
                )

    def test_duplicate_fields_are_declared(self):
        for key, config in DATA_TYPES.items():
            declared = {spec.name for spec in config.fields}
            for name in config.duplicate_fields:
                with self.subTest(type=key, field=name):
                    self.assertIn(name, declared, f'{key} 的判重字段 {name} 不在契约里')

    def test_desc_fields_are_readable(self):
        for key, config in DATA_TYPES.items():
            for name in config.desc_fields:
                with self.subTest(type=key, field=name):
                    self.assertTrue(
                        hasattr(config.model, name),
                        f'{key} 的审计描述字段 {name} 在模型上不存在',
                    )


class ExportColumnTests(SimpleTestCase):
    """导出列必须能被序列化器取到值"""

    def test_export_columns_exist_on_serializer(self):
        checked = 0
        for name, viewset in _exporting_viewsets():
            serializer_class = getattr(viewset, 'serializer_class', None)
            if serializer_class is None:
                continue
            available = set(serializer_class().fields)
            for field_name, label in viewset.EXPORT_COLUMNS:
                with self.subTest(viewset=name, column=label):
                    self.assertIn(
                        field_name, available,
                        f'{name} 导出列「{label}」({field_name}) 不在序列化器里，'
                        '这一列会永远为空',
                    )
            checked += 1
        self.assertGreater(checked, 5, '没有检查到任何带导出列的 ViewSet')

    def test_export_columns_not_duplicated(self):
        for name, viewset in _exporting_viewsets():
            names = [field for field, _ in viewset.EXPORT_COLUMNS]
            with self.subTest(viewset=name):
                self.assertEqual(len(names), len(set(names)), f'{name} 导出列有重复')


class TemplateMatchesContractTests(APITestCase):
    """模板表头必须就是契约表头，导入核对读的是同一份"""

    def setUp(self):
        from django.contrib.auth.models import User

        self.user = User.objects.create_superuser(
            'contract_admin', 'a@a.com', 'Passw0rd!x',
        )
        self.client.force_authenticate(self.user)

    def test_template_headers_match_contract(self):
        import io

        from openpyxl import load_workbook

        for key, config in DATA_TYPES.items():
            response = self.client.get(f'/api/{key}/template/')
            with self.subTest(type=key):
                self.assertEqual(response.status_code, 200)
                sheet = load_workbook(io.BytesIO(response.content)).active
                headers = [cell.value for cell in sheet[1]]
                self.assertEqual(headers, config.headers)
                # 第 2 行是必填标记，示例不能单独占数据行
                markers = [cell.value or '' for cell in sheet[2]]
                self.assertEqual(
                    markers,
                    ['*必填' if spec.required else '' for spec in config.fields],
                )
                self.assertEqual(sheet.max_row, 2)

    def test_template_roundtrip_imports_cleanly(self):
        """下载模板 → 填必填列 → 导入，必须一次通过（列名与核对同源）"""
        import io

        from openpyxl import load_workbook

        from .helpers import build_upload

        response = self.client.get('/api/car-projects/template/')
        sheet = load_workbook(io.BytesIO(response.content)).active
        self.assertEqual(
            [cell.value for cell in sheet[1]], get_config('car-projects').headers,
        )

        upload = build_upload(
            'car-projects', [{'小区ID': 'RT1', '小区名称': '同源小区'}],
        )
        result = self.client.post(
            '/api/car-projects/import/', {'file': upload}, format='multipart',
        )
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data['success_count'], 1)


class RewriteGuideHeaderTests(SimpleTestCase):
    """重写指南里的表头清单要逐字等于契约

    那三行是给「用别的语言重写」的人抄的样板。抄错了不会报错，只会在
    新系统上线后才发现导入收不了旧模板——所以让测试盯着。
    """

    GUIDE = Path(settings.BASE_DIR) / 'docs' / 'rewrite-guide.md'
    LABELS = {'项目': 'car-projects', '合同': 'car-contracts', '结算': 'car-settlements'}

    def test_headers_match_contract(self):
        text = self.GUIDE.read_text(encoding='utf-8')
        # 只看「3.4 导入表头」这一节：正文别处也有「- 合同：……」的清单
        start = text.index('### 3.4 导入表头')
        section = text[start:].split('\n## ', 1)[0]
        for label, key in self.LABELS.items():
            with self.subTest(label=label):
                line = next(
                    (item for item in section.splitlines()
                     if item.startswith(f'- {label}：')),
                    None,
                )
                self.assertIsNotNone(line, f'rewrite-guide.md 缺少「{label}」表头行')
                headers = re.findall(r'`([^`]+)`', line)
                self.assertEqual(headers, get_config(key).headers)


class RegistryIntegrityTests(SimpleTestCase):
    """注册表本身不能有空缺：新增类型必须配齐模型、序列化器与权限模块"""

    def test_every_type_is_complete(self):
        for key, config in DATA_TYPES.items():
            with self.subTest(type=key):
                self.assertTrue(config.model)
                self.assertTrue(config.serializer)
                self.assertTrue(config.fields)
                self.assertTrue(config.module)
                self.assertTrue(config.log_table)
                self.assertTrue(config.label)
                self.assertEqual(config.key, key)

    def test_models_are_registered(self):
        for key, config in DATA_TYPES.items():
            with self.subTest(type=key):
                self.assertTrue(
                    apps.is_installed(config.model._meta.app_label),
                    f'{key} 的模型不在已安装应用里',
                )
