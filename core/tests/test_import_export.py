"""Excel 导入导出行为测试"""
import io

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook
from rest_framework.test import APITestCase

from core.models import CarProject, CarContract, UserProfile

PROJECT_HEADERS = [
    '小区ID', '小区名称', '标识', '合作模式', '公众号', '运营公司',
    '省份', '城市', '区县', '详细地址', '状态', '建站时间', '撤场时间', '备注',
]

CONTRACT_HEADERS = [
    '小区ID', '设备数量', '甲方', '乙方', '丙方',
    '合同编号', '合同名称', '合同类型', '状态', '签订日期', '开始日期', '结束日期',
    '押金金额', '押金状态', '押金支付日期', '押金退还日期', '备注',
]


def build_xlsx(headers, rows):
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    ws.append([''] * len(headers))  # 必填标记行，导入时跳过
    for row in rows:
        ws.append(row)
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer.getvalue()


class ProjectImportTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('imp_admin', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(self.user)

    def _upload(self, content):
        f = SimpleUploadedFile('projects.xlsx', content)
        return self.client.post('/api/car-projects/import/', {'file': f}, format='multipart')

    def test_template_download(self):
        r = self.client.get('/api/car-projects/template/')
        self.assertEqual(r.status_code, 200)
        ws = load_workbook(io.BytesIO(r.content)).active
        self.assertEqual(ws.cell(row=1, column=2).value, '小区名称')
        # 只有表头与必填标记两行，示例写在批注里，避免被当成数据导入
        self.assertEqual(ws.max_row, 2)
        self.assertIsNotNone(ws.cell(row=1, column=1).comment)

    def test_import_project_with_platform_time(self):
        content = build_xlsx(
            PROJECT_HEADERS,
            [['P700', '导入小区', '未设置', '未设置', '66物联', '广州帝兴科技有限公司',
              '云南省', '昆明市', '五华区', '某路1号', '运营中', '2023-12-09 09:38:47', '', '']],
        )
        r = self._upload(content)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['success_count'], 1)

        project = CarProject.objects.get(project_id='P700')
        self.assertEqual(str(project.built_at.astimezone().strftime('%Y-%m-%d %H:%M:%S')),
                         '2023-12-09 09:38:47')
        self.assertEqual(project.wechat_public, '66物联')
        self.assertEqual(project.operating_company, '广州帝兴科技有限公司')
        # 「未设置」入库为 NULL
        self.assertIsNone(project.platform_tag)
        self.assertIsNone(project.cooperation_mode)

    def test_reimport_updates_instead_of_duplicating(self):
        content = build_xlsx(
            PROJECT_HEADERS,
            [['P701', '第一次', '未设置', '未设置', '66物联', '广州帝兴科技有限公司',
              '', '', '', '', '运营中', '', '', '']],
        )
        self._upload(content)

        content = build_xlsx(
            PROJECT_HEADERS,
            [['P701', '第二次改名', '未设置', '未设置', '66好运', '广州帝能云科技股份有限公司',
              '', '', '', '', '已撤场', '', '2024-06-01 00:00:00', '']],
        )
        self._upload(content)

        self.assertEqual(CarProject.objects.filter(project_id='P701').count(), 1)
        project = CarProject.objects.get(project_id='P701')
        self.assertEqual(project.project_name, '第二次改名')
        self.assertEqual(project.status, '已撤场')
        self.assertEqual(project.wechat_public, '66好运')
        self.assertEqual(project.operating_company, '广州帝能云科技股份有限公司')

    def test_old_template_without_new_columns_still_works(self):
        """旧模板少两列时按表头匹配，省份不会被错写进公众号"""
        old_headers = [
            '小区ID', '小区名称', '标识', '合作模式', '省份', '城市', '区县',
            '详细地址', '状态', '建站时间', '撤场时间', '备注',
        ]
        content = build_xlsx(
            old_headers,
            [['P703', '旧模板小区', '未设置', '未设置', '云南省', '昆明市', '五华区',
              '某路1号', '运营中', '', '', '']],
        )
        r = self._upload(content)
        self.assertEqual(r.status_code, 200)

        project = CarProject.objects.get(project_id='P703')
        self.assertEqual(project.province, '云南省')
        self.assertIsNone(project.wechat_public)
        self.assertIsNone(project.operating_company)

    def test_import_row_limit(self):
        rows = [[''] * len(PROJECT_HEADERS) for _ in range(5001)]
        r = self._upload(build_xlsx(PROJECT_HEADERS, rows))
        self.assertEqual(r.status_code, 400)
        self.assertIn('5000', r.data['error'])

    def test_import_missing_name_rejected(self):
        content = build_xlsx(
            PROJECT_HEADERS,
            [['P702', '', '未设置', '未设置', '', '', '', '', '', '', '运营中', '', '', '']],
        )
        r = self._upload(content)
        self.assertEqual(r.data['success_count'], 0)
        self.assertFalse(CarProject.objects.filter(project_id='P702').exists())


class ContractImportExportTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('imp_admin2', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(self.user)
        CarProject.objects.create(project_id='P800', project_name='导入小区')

    def _upload(self, rows):
        content = build_xlsx(CONTRACT_HEADERS, rows)
        f = SimpleUploadedFile('contracts.xlsx', content)
        return self.client.post('/api/car-contracts/import/', {'file': f}, format='multipart')

    def test_import_rejects_invalid_status(self):
        r = self._upload([[
            'P800', '', '', '', '', 'HT-IMP1', '', '项目合同', '已到期',
            '', '', '', 0, '未支付', '', '', '',
        ]])
        self.assertEqual(r.data['success_count'], 0)
        self.assertFalse(CarContract.objects.filter(contract_code='HT-IMP1').exists())

    def test_import_rejects_archived_project(self):
        """已撤场项目的行单独报错，其余行不受影响"""
        CarProject.objects.filter(project_id='P800').update(status='已撤场')
        r = self._upload([[
            'P800', '', '', '', '', 'HT-ARC', '', '项目合同', '进行中',
            '', '', '', 0, '未支付', '', '', '',
        ]])
        self.assertEqual(r.data['success_count'], 0)
        self.assertFalse(CarContract.objects.filter(contract_code='HT-ARC').exists())

    def test_import_rejects_unknown_project(self):
        r = self._upload([[
            'P999', '', '', '', '', 'HT-IMP2', '', '项目合同', '进行中',
            '', '', '', 0, '未支付', '', '', '',
        ]])
        self.assertEqual(r.data['success_count'], 0)
        self.assertFalse(CarContract.objects.filter(contract_code='HT-IMP2').exists())

    def test_import_rejects_negative_amount(self):
        content = build_xlsx(
            ['小区ID', '结算开始日期', '结算结束日期', '费用类型',
             '金额', '是否已付(是/否)', '付款日期', '备注'],
            [['P800', '2024-01-01', '2024-01-31', '电费', -5, '否', '', '']],
        )
        f = SimpleUploadedFile('settlements.xlsx', content)
        r = self.client.post('/api/car-settlements/import/', {'file': f}, format='multipart')
        self.assertEqual(r.data['success_count'], 0)

    def test_export_contains_project_name(self):
        CarContract.objects.create(project_id='P800', contract_code='HT-EXP')
        r = self.client.get('/api/car-contracts/export/')
        self.assertEqual(r.status_code, 200)

        ws = load_workbook(io.BytesIO(r.content)).active
        headers = [cell.value for cell in ws[1]]
        self.assertIn('小区名称', headers)
        project_col = headers.index('小区名称') + 1
        self.assertEqual(ws.cell(row=2, column=project_col).value, '导入小区')

    def test_import_requires_business_line_edit_permission(self):
        limited = User.objects.create_user('import_only', password='Passw0rd!x')
        profile = UserProfile.objects.create(user=limited, can_import=True)
        for field in UserProfile._meta.concrete_fields:
            if field.name.startswith('can_'):
                setattr(profile, field.name, field.name == 'can_import')
        profile.save()

        client = self.client_class()
        client.force_authenticate(limited)
        content = build_xlsx(PROJECT_HEADERS, [])
        f = SimpleUploadedFile('x.xlsx', content)
        r = client.post('/api/car-projects/import/', {'file': f}, format='multipart')
        self.assertEqual(r.status_code, 403)


class DeviceCountImportTests(APITestCase):
    """设备数量在 Excel 里填小数要明确报错，不能静默截断"""

    def setUp(self):
        self.admin = User.objects.create_superuser('dc_admin', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(self.admin)
        CarProject.objects.create(project_id='DC1', project_name='数量小区')

    def _import(self, device_value):
        content = build_xlsx(
            ['小区ID', '小区名称', '设备数量', '合同编号'],
            [['DC1', '数量小区', device_value, 'DC-HT1']],
        )
        from django.core.files.uploadedfile import SimpleUploadedFile

        return self.client.post(
            '/api/car-contracts/import/',
            {'file': SimpleUploadedFile('dc.xlsx', content)},
            format='multipart',
        )

    def test_decimal_device_count_rejected(self):
        response = self._import(12.5)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['success_count'], 0)
        self.assertTrue(any('设备数量应为整数' in e for e in response.data['errors']))

    def test_integer_device_count_accepted(self):
        response = self._import(12)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['success_count'], 1)
