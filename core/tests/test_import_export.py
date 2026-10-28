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


def contract_headers(data_type):
    """某个类型的完整表头（与模板下载到的完全一致）"""
    from core.exports.contracts import get_config

    return get_config(data_type).headers


def _align_to_contract(headers, rows):
    """把只写了部分列的表头补齐成契约的完整表头

    生产环境要求上传文件的表头与模板完全一致（导入会核对），测试里只想
    声明关心的列，由这里补空——否则每个用例都要写十几个空字符串。
    """
    from core.exports.contracts import DATA_TYPES

    header_set = set(headers)
    for config in DATA_TYPES.values():
        full = config.headers
        if header_set <= set(full):
            position = {label: index for index, label in enumerate(headers)}
            aligned = [
                [
                    row[position[label]]
                    if label in position and position[label] < len(row) else ''
                    for label in full
                ]
                for row in rows
            ]
            return full, aligned
    return headers, rows


def build_raw_xlsx(headers, rows):
    """按传入的表头原样写出，用于测试表头核对"""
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


def build_xlsx(headers, rows):
    return build_raw_xlsx(*_align_to_contract(headers, rows))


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

    def test_reimport_skips_existing_project(self):
        """导入只新增：重复的小区ID 整行弃用，已有数据一个字都不改"""
        first = build_xlsx(
            PROJECT_HEADERS,
            [['P701', '第一次', '未设置', '未设置', '66物联', '广州帝兴科技有限公司',
              '', '', '', '', '运营中', '', '', '']],
        )
        self._upload(first)

        again = build_xlsx(
            PROJECT_HEADERS,
            [['P701', '第二次改名', '未设置', '未设置', '66好运', '广州帝能云科技股份有限公司',
              '', '', '', '', '已撤场', '', '2024-06-01 00:00:00', '']],
        )
        response = self._upload(again)

        self.assertEqual(response.data['created_count'], 0)
        self.assertEqual(response.data['skipped_count'], 1)
        self.assertEqual(response.data['error_count'], 0)
        # 提示带行号与判重依据，用户能定位到是哪一行没进去
        self.assertIn('第3行', response.data['skipped'][0])
        self.assertIn('P701', response.data['skipped'][0])

        self.assertEqual(CarProject.objects.filter(project_id='P701').count(), 1)
        project = CarProject.objects.get(project_id='P701')
        self.assertEqual(project.project_name, '第一次')
        self.assertEqual(project.status, '运营中')
        self.assertEqual(project.wechat_public, '66物联')
        self.assertEqual(project.operating_company, '广州帝兴科技有限公司')

    def test_duplicate_rows_inside_one_batch(self):
        """同一个文件里重复的行也只进第一条，其余弃用"""
        content = build_xlsx(
            PROJECT_HEADERS,
            [
                ['P702', '第一条', '未设置', '未设置', '', '', '', '', '', '', '运营中', '', '', ''],
                ['P702', '第二条', '未设置', '未设置', '', '', '', '', '', '', '运营中', '', '', ''],
            ],
        )
        response = self._upload(content)

        self.assertEqual(response.data['created_count'], 1)
        self.assertEqual(response.data['skipped_count'], 1)
        self.assertEqual(CarProject.objects.filter(project_id='P702').count(), 1)
        self.assertEqual(CarProject.objects.get(project_id='P702').project_name, '第一条')
        # 第二条在 Excel 的第 4 行
        self.assertIn('第4行', response.data['skipped'][0])

    def test_trimmed_template_rejected_whole_batch(self):
        """删掉列的旧模板整批拒绝：列对不上时继续解析只会写错列"""
        trimmed = [
            '小区ID', '小区名称', '标识', '合作模式', '省份', '城市', '区县',
            '详细地址', '状态', '建站时间', '撤场时间', '备注',
        ]
        content = build_raw_xlsx(
            trimmed,
            [['P703', '旧模板小区', '未设置', '未设置', '云南省', '昆明市', '五华区',
              '某路1号', '运营中', '', '', '']],
        )
        r = self._upload(content)
        self.assertEqual(r.status_code, 400)
        self.assertIn('表头与模板不一致', r.data['error'])
        self.assertIn('公众号', r.data['error'])
        self.assertFalse(CarProject.objects.filter(project_id='P703').exists())

    def test_import_row_limit(self):
        """上限按非空行计算：5001 行真实数据才拒绝，全空行不算"""
        rows = [
            [f'RL{i}', f'行数小区{i}'] + [''] * (len(PROJECT_HEADERS) - 2)
            for i in range(5001)
        ]
        r = self._upload(build_xlsx(PROJECT_HEADERS, rows))
        self.assertEqual(r.status_code, 400)
        self.assertIn('5000', r.data['error'])

    def test_all_blank_rows_reports_no_data(self):
        rows = [[''] * len(PROJECT_HEADERS) for _ in range(10)]
        r = self._upload(build_xlsx(PROJECT_HEADERS, rows))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data['error'], '文件中没有数据')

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
        r = self.client.get('/api/car-contracts/export-excel/')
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
            ['小区ID', '设备数量', '合同编号'],
            [['DC1', device_value, 'DC-HT1']],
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


class ImportRowCollectionTests(APITestCase):
    """导入行收集：空行不占额度、行号保持真实"""

    def setUp(self):
        self.user = User.objects.create_superuser('row_admin', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(self.user)

    def _upload(self, content):
        return self.client.post(
            '/api/car-projects/import/',
            {'file': SimpleUploadedFile('projects.xlsx', content)},
            format='multipart',
        )

    def test_trailing_blank_rows_not_counted(self):
        """Excel 格式残留的空行不能把 3 行数据顶成「超过 5000 行」"""
        from unittest import mock

        headers = contract_headers('car-projects')
        wb = Workbook()
        ws = wb.active
        ws.append(headers)
        ws.append([''] * len(headers))  # 必填标记行
        for i in range(3):
            row = [''] * len(headers)
            row[0], row[1] = f'RB{i}', f'空行小区{i}'
            ws.append(row)
        # 模拟格式残留：空单元格也带上样式，max_row 被撑到 30
        for row in range(6, 31):
            ws.cell(row=row, column=1).value = None
            ws.cell(row=row, column=2).value = None
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        # 把上限压到 5，空行若仍计数会得到 26 行而整批拒绝
        with mock.patch('core.imports.service.MAX_IMPORT_ROWS', 5):
            response = self._upload(buffer.getvalue())
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['success_count'], 3)

    def test_error_row_number_keeps_excel_position(self):
        """跳过空行后，报错行号仍是 Excel 中的真实行号"""
        headers = contract_headers('car-projects')
        ws = Workbook().active
        ws.append(headers)
        ws.append([None] * len(headers))          # 第 2 行空
        ws.append([''] * len(headers))            # 第 3 行空
        ws.append(['RW1'] + [''] * (len(headers) - 1))   # 第 4 行缺小区名称
        buffer = io.BytesIO()
        ws.parent.save(buffer)
        buffer.seek(0)

        response = self._upload(buffer.getvalue())
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn('第4行', response.data['errors'][0])


class ExportSearchParityTests(APITestCase):
    """旧导出接口的搜索口径与列表一致"""

    def setUp(self):
        self.user = User.objects.create_superuser('exp_admin', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(self.user)
        self.project = CarProject.objects.create(
            project_id='EX-P1', project_name='导出搜索小区',
        )
        from core.models import BusinessType, CarSettlement

        fee = BusinessType.objects.filter(scope='settlement').first()
        CarSettlement.objects.create(
            project=self.project, fee_type=fee, amount=100,
            period_start='2026-01-01', period_end='2026-01-31',
        )

    def _export_rows(self, data_type, search):
        response = self.client.get(f'/api/{data_type}/export-excel/', {'search': search})
        self.assertEqual(response.status_code, 200)
        return load_workbook(io.BytesIO(response.content)).active.max_row - 1

    def test_settlement_export_search_by_project_id(self):
        """列表按小区ID能搜到，导出也必须能"""
        listed = self.client.get('/api/car-settlements/', {'search': 'EX-P1'})
        self.assertEqual(listed.data['count'], 1)
        self.assertEqual(self._export_rows('car-settlements', 'EX-P1'), 1)

    def test_project_export_search_by_platform_tag(self):
        CarProject.objects.filter(pk=self.project.pk).update(platform_tag='TAG-9')
        self.assertEqual(self._export_rows('car-projects', 'TAG-9'), 1)


class ImportOnlyRoleTests(APITestCase):
    """只有 import 权限的角色：能新增、能下载模板，重复行只跳过不报权限错"""

    def setUp(self):
        from core.models import Role, UserProfile

        CarProject.objects.create(project_id='IO1', project_name='导入专用小区')
        role = Role.objects.create(
            code='import_only', name='仅导入',
            permissions={'car_projects.view': 'all', 'car_projects.import': 'all'},
        )
        user = User.objects.create_user('import_only', password='Passw0rd!x')
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.roles.add(role)
        profile.rbac_enabled = True
        profile.save()
        self.client.force_authenticate(user)

    def _upload(self, rows):
        return self.client.post(
            '/api/car-projects/import/',
            {'file': SimpleUploadedFile('p.xlsx', build_xlsx(PROJECT_HEADERS[:2], rows))},
            format='multipart',
        )

    def test_import_only_role_can_create(self):
        response = self._upload([['IO2', '导入新建']])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['created_count'], 1, response.data['errors'])
        self.assertTrue(CarProject.objects.filter(project_id='IO2').exists())

    def test_import_only_role_skips_duplicate_without_permission_error(self):
        """重复行走弃用分支，不经过 update 权限判断，不会被范围挡成 403"""
        response = self._upload([['IO1', '导入改名后']])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['created_count'], 0)
        self.assertEqual(response.data['skipped_count'], 1)
        self.assertEqual(response.data['error_count'], 0)
        self.assertEqual(
            CarProject.objects.get(project_id='IO1').project_name, '导入专用小区',
        )


class TemplatePermissionTests(APITestCase):
    """模板是为导入服务的：只有 import 权也应能下载"""

    def setUp(self):
        from core.models import Role, UserProfile

        role = Role.objects.create(
            code='template_import_only', name='仅导入',
            permissions={'car_projects.import': 'all'},
        )
        user = User.objects.create_user('template_import_only', password='Passw0rd!x')
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.roles.add(role)
        profile.rbac_enabled = True
        profile.save()
        self.client.force_authenticate(user)

    def test_import_only_can_download_template(self):
        response = self.client.get('/api/car-projects/template/')
        self.assertEqual(response.status_code, 200)

    def test_import_only_still_cannot_list(self):
        self.assertEqual(self.client.get('/api/car-projects/').status_code, 403)


class AllBusinessFieldTests(APITestCase):
    """模板/导入/导出覆盖全部业务字段（系统字段除外）"""

    def setUp(self):
        self.admin = User.objects.create_superuser('field_admin', 'a@a.com', 'Passw0rd!x')
        self.other = User.objects.create_user('field_owner', password='Passw0rd!x')
        self.client.force_authenticate(self.admin)

    def _headers(self, data_type):
        response = self.client.get(f'/api/{data_type}/template/')
        self.assertEqual(response.status_code, 200)
        return [cell.value for cell in load_workbook(io.BytesIO(response.content)).active[1]]

    def _upload(self, data_type, headers, row):
        return self.client.post(
            f'/api/{data_type}/import/',
            {'file': SimpleUploadedFile('fields.xlsx', build_xlsx(headers, [row]))},
            format='multipart',
        )

    def test_project_template_has_owner_and_active(self):
        headers = self._headers('car-projects')
        self.assertIn('负责人(用户名)', headers)
        self.assertIn('启用(是/否)', headers)

    def test_settlement_template_has_payment_fields(self):
        headers = self._headers('car-settlements')
        self.assertIn('付款方式', headers)
        self.assertIn('付款流水号', headers)

    def test_project_import_sets_owner_by_username_and_active(self):
        headers = self._headers('car-projects')
        row = [
            'BF1', '全字段小区', '未设置', '未设置', '', '',
            '云南省', '昆明市', '五华区', '某路', '运营中', '', '',
            'field_owner', '否', '备注',
        ]
        response = self._upload('car-projects', headers, row)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['success_count'], 1, response.data['errors'])

        project = CarProject.objects.get(project_id='BF1')
        self.assertEqual(project.owner.username, 'field_owner')
        self.assertFalse(project.is_active)

    def test_unknown_owner_reported_per_row(self):
        headers = self._headers('car-projects')
        row = ['BF2', '坏负责人', '', '', '', '', '', '', '', '', '运营中', '', '',
               'no_such_user', '是', '']
        response = self._upload('car-projects', headers, row)
        self.assertEqual(response.data['success_count'], 0)
        self.assertIn('负责人「no_such_user」不存在', response.data['errors'][0])
        self.assertFalse(CarProject.objects.filter(project_id='BF2').exists())

    def test_project_export_writes_owner_username(self):
        CarProject.objects.create(
            project_id='BF3', project_name='导出负责人', owner=self.other,
            is_active=False,
        )
        response = self.client.get('/api/car-projects/export-excel/')
        self.assertEqual(response.status_code, 200)
        ws = load_workbook(io.BytesIO(response.content)).active
        headers = [cell.value for cell in ws[1]]
        values = [cell.value for cell in ws[2]]
        self.assertEqual(values[headers.index('项目负责人')], 'field_owner')
        self.assertEqual(values[headers.index('启用')], '否')

    def test_settlement_import_writes_payment_fields(self):
        from core.models import CarSettlement

        CarProject.objects.create(project_id='BF4', project_name='结算小区')
        headers = self._headers('car-settlements')
        row = [
            'BF4', '2026-01-01', '2026-01-31', '电费', 100,
            '', '', '', '', '', '',
            '是', '2026-02-01', '银行转账', 'LS-BF4', '备注',
        ]
        response = self._upload('car-settlements', headers, row)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['success_count'], 1, response.data['errors'])
        settlement = CarSettlement.objects.get(project_id='BF4')
        self.assertEqual(settlement.payment_method, '银行转账')
        self.assertEqual(settlement.payment_reference, 'LS-BF4')

    def test_own_scope_cannot_assign_owner_to_others(self):
        from core.models import Role, UserProfile

        role = Role.objects.create(
            code='field_own_import', name='本人导入',
            permissions={'car_projects.import': 'own', 'car_projects.view': 'own'},
        )
        user = User.objects.create_user('field_own', password='Passw0rd!x')
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.roles.add(role)
        profile.rbac_enabled = True
        profile.save()
        self.client.force_authenticate(user)

        headers = self._headers('car-projects')
        row = ['BF5', '指派他人', '', '', '', '', '', '', '', '', '运营中', '', '',
               'field_owner', '是', '']
        response = self._upload('car-projects', headers, row)
        self.assertEqual(response.data['success_count'], 0)
        self.assertIn('只能把负责人设为自己', response.data['errors'][0])


class BlankCellAndScopeRegressionTests(APITestCase):
    """空白单元格按模型默认值新增；重复行弃用；本人范围可以导入新项目"""

    def setUp(self):
        self.admin = User.objects.create_superuser('blank_admin', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(self.admin)

    def _headers(self, data_type):
        response = self.client.get(f'/api/{data_type}/template/')
        self.assertEqual(response.status_code, 200)
        return [cell.value for cell in load_workbook(io.BytesIO(response.content)).active[1]]

    def _upload(self, data_type, headers, row):
        return self.client.post(
            f'/api/{data_type}/import/',
            {'file': SimpleUploadedFile('blank.xlsx', build_xlsx(headers, [row]))},
            format='multipart',
        )

    def test_duplicate_import_keeps_existing_values(self):
        """重复行被弃用：库里的值不会被导入覆盖"""
        CarProject.objects.create(
            project_id='BL1', project_name='停用小区', is_active=False,
        )
        response = self._upload(
            'car-projects', ['小区ID', '小区名称', '启用(是/否)'],
            ['BL1', '停用小区改名', '是'],
        )
        self.assertEqual(response.data['created_count'], 0)
        self.assertEqual(response.data['skipped_count'], 1)
        project = CarProject.objects.get(project_id='BL1')
        self.assertEqual(project.project_name, '停用小区')
        self.assertFalse(project.is_active)

    def test_blank_column_creates_with_model_default(self):
        response = self._upload(
            'car-projects', ['小区ID', '小区名称', '启用(是/否)'],
            ['BL2', '新建小区', ''],
        )
        self.assertEqual(response.data['success_count'], 1, response.data['errors'])
        self.assertTrue(CarProject.objects.get(project_id='BL2').is_active)

    def test_duplicate_contract_row_skipped(self):
        """合同按「小区ID + 合同编号」判重，重复行弃用、不覆盖原记录"""
        CarProject.objects.create(project_id='BL3', project_name='合同小区')
        CarContract.objects.create(
            project_id='BL3', contract_code='BL-C1', device_count=20,
            status='进行中', contract_type='项目合同',
        )
        response = self._upload(
            'car-contracts', ['小区ID', '设备数量', '合同编号', '备注'],
            ['BL3', '99', 'BL-C1', '第二次导入'],
        )
        self.assertEqual(response.data['created_count'], 0)
        self.assertEqual(response.data['skipped_count'], 1)
        self.assertIn('合同编号 BL-C1', response.data['skipped'][0])
        contract = CarContract.objects.get(contract_code='BL-C1')
        self.assertEqual(contract.device_count, 20, '重复行不得改写已有设备数量')
        self.assertIsNone(contract.remark)

    def test_blank_amount_rejected_instead_of_written_as_zero(self):
        from core.models import BusinessType, CarSettlement

        CarProject.objects.create(project_id='BL4', project_name='结算小区')
        BusinessType.objects.get_or_create(name='电费', scope='settlement')
        response = self._upload(
            'car-settlements',
            ['小区ID', '结算开始日期', '结算结束日期', '费用类型', '金额'],
            ['BL4', '2026-01-01', '2026-01-31', '电费', ''],
        )
        self.assertEqual(response.data['success_count'], 0)
        self.assertIn('金额 不能为空', response.data['errors'][0])
        self.assertFalse(CarSettlement.objects.filter(project_id='BL4').exists())

    def test_own_scope_can_import_new_project(self):
        from core.models import Role, UserProfile

        role = Role.objects.create(
            code='own_create', name='本人新建',
            permissions={'car_projects.import': 'own', 'car_projects.view': 'own'},
        )
        user = User.objects.create_user('own_creator', password='Passw0rd!x')
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.roles.add(role)
        profile.rbac_enabled = True
        profile.save()
        self.client.force_authenticate(user)

        response = self._upload(
            'car-projects', ['小区ID', '小区名称', '负责人(用户名)'],
            ['BL5', '本人新建小区', 'own_creator'],
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['success_count'], 1, response.data['errors'])
        self.assertEqual(
            CarProject.objects.get(project_id='BL5').owner.username, 'own_creator',
        )

    def test_own_scope_import_of_others_project_is_skipped(self):
        """他人名下的项目已存在 → 该行弃用，不报错也改不动"""
        from core.models import Role, UserProfile

        CarProject.objects.create(
            project_id='BL6', project_name='他人小区', owner=self.admin,
        )
        role = Role.objects.create(
            code='own_overwrite', name='本人覆盖',
            permissions={'car_projects.import': 'own', 'car_projects.view': 'own'},
        )
        user = User.objects.create_user('own_writer', password='Passw0rd!x')
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.roles.add(role)
        profile.rbac_enabled = True
        profile.save()
        self.client.force_authenticate(user)

        response = self._upload(
            'car-projects', ['小区ID', '小区名称'], ['BL6', '被改名'],
        )
        self.assertEqual(response.data['created_count'], 0)
        self.assertEqual(response.data['skipped_count'], 1)
        self.assertEqual(response.data['error_count'], 0)
        self.assertEqual(CarProject.objects.get(project_id='BL6').project_name, '他人小区')

    def test_settlement_template_sample_follows_field_order(self):
        """模板示例按字段生成，任何错位都会在这里失败"""
        from core.exports.contracts import SETTLEMENT_FIELDS

        response = self.client.get('/api/car-settlements/template/')
        ws = load_workbook(io.BytesIO(response.content)).active
        comment = ws.cell(row=1, column=1).comment.text
        lines = [line.strip() for line in comment.splitlines() if '：' in line]
        for spec in SETTLEMENT_FIELDS:
            if not spec.sample:
                continue
            self.assertIn(f'{spec.label}：{spec.sample}', lines)


class HeaderContractTests(APITestCase):
    """表头核对：与模板不一致就整批拒绝，一行都不写"""

    def setUp(self):
        self.user = User.objects.create_superuser('hdr_admin', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(self.user)

    def _upload(self, headers, rows):
        return self.client.post(
            '/api/car-projects/import/',
            {'file': SimpleUploadedFile('h.xlsx', build_raw_xlsx(headers, rows))},
            format='multipart',
        )

    def _row(self, project_id='H1', name='表头小区'):
        row = [''] * len(contract_headers('car-projects'))
        row[0], row[1] = project_id, name
        return row

    def test_missing_required_column_rejected(self):
        headers = [label for label in contract_headers('car-projects') if label != '小区ID']
        row = self._row()[1:]          # 去掉被删掉的那一列
        response = self._upload(headers, [row])
        self.assertEqual(response.status_code, 400)
        self.assertIn('缺少必填列', response.data['error'])
        self.assertIn('小区ID', response.data['error'])
        self.assertFalse(CarProject.objects.filter(project_id='H1').exists())

    def test_missing_optional_column_rejected(self):
        headers = [label for label in contract_headers('car-projects') if label != '备注']
        row = self._row()[:-1]
        response = self._upload(headers, [row])
        self.assertEqual(response.status_code, 400)
        self.assertIn('缺少列：备注', response.data['error'])

    def test_unknown_column_rejected(self):
        headers = contract_headers('car-projects') + ['自造列']
        response = self._upload(headers, [self._row() + ['x']])
        self.assertEqual(response.status_code, 400)
        self.assertIn('模板之外的列：自造列', response.data['error'])

    def test_duplicate_column_rejected(self):
        headers = contract_headers('car-projects')
        response = self._upload(headers + ['小区ID'], [self._row() + ['H9']])
        self.assertEqual(response.status_code, 400)
        self.assertIn('重复的列：小区ID', response.data['error'])

    def test_reordered_columns_still_import(self):
        """只要求列名集合一致，调换顺序不影响：导入按列名取数"""
        headers = list(reversed(contract_headers('car-projects')))
        reversed_row = list(reversed(self._row('H2', '倒序小区')))
        response = self._upload(headers, [reversed_row])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['success_count'], 1)
        self.assertEqual(CarProject.objects.get(project_id='H2').project_name, '倒序小区')

    def test_rejected_batch_writes_nothing(self):
        """表头不对时，即使数据行完整也不能写进去任何一条"""
        headers = [label for label in contract_headers('car-projects') if label != '备注']
        rows = [self._row(f'H{i}', f'小区{i}')[:-1] for i in range(3)]
        response = self._upload(headers, rows)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CarProject.objects.filter(project_id__startswith='H').count(), 0)
