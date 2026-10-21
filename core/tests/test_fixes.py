"""回归测试：覆盖本轮修复的越权、口径与导入导出问题

每一项都对应一个曾经可复现的缺陷，改回旧实现会让对应用例失败。
"""
import io

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook
from rest_framework.test import APITestCase

from core.models import (
    BusinessPartner,
    CarContract,
    CarProject,
    CarSettlement,
    OperationLog,
    Role,
    UserProfile,
)


class FixBaseTests(APITestCase):
    def _user(self, username, department=None):
        user = User.objects.create_user(username, password='Passw0rd!x')
        UserProfile.objects.create(user=user, department=department)
        return user

    def _role(self, code, permissions):
        return Role.objects.create(code=code, name=code, permissions=permissions)

    def _assign(self, user, role):
        profile = user.profile
        profile.roles.set([role])
        profile.rbac_enabled = True
        profile.save()
        return user

    def _as(self, user):
        self.client.force_authenticate(user=user)
        return self.client


class ScopeCrossModuleTests(FixBaseTests):
    """业务表范围必须用本模块的配置，不能被项目模块的权限带偏"""

    def setUp(self):
        self.mine = self._user('fix_mine')
        self.other = self._user('fix_other')
        CarProject.objects.create(project_id='F1', project_name='我的', owner=self.mine)
        CarProject.objects.create(project_id='F2', project_name='别人的', owner=self.other)
        CarContract.objects.create(project_id='F1', contract_code='F-A')
        CarContract.objects.create(project_id='F2', contract_code='F-B')

    def test_own_scope_does_not_leak_when_project_is_all(self):
        """合同配「本人」、项目配「全部」时，不能看到别人的合同"""
        role = self._role('fix_r1', {
            'car_contracts.view': 'own',
            'car_projects.view': 'all',
        })
        self._assign(self.mine, role)
        response = self._as(self.mine).get('/api/car-contracts/')
        self.assertEqual(response.status_code, 200)
        codes = [row['contract_code'] for row in response.data['results']]
        self.assertEqual(codes, ['F-A'])

    def test_update_own_scope_allows_own_project(self):
        """合同配「本人」、项目只有查看权限时，仍应能改自己项目的合同"""
        role = self._role('fix_r2', {
            'car_contracts.view': 'own',
            'car_contracts.update': 'own',
            'car_projects.view': 'own',
        })
        self._assign(self.mine, role)
        contract = CarContract.objects.get(contract_code='F-A')
        response = self._as(self.mine).patch(
            f'/api/car-contracts/{contract.id}/', {'remark': '改成自己的'}, format='json',
        )
        self.assertEqual(response.status_code, 200)
        contract.refresh_from_db()
        self.assertEqual(contract.remark, '改成自己的')

    def test_batch_update_cannot_touch_out_of_scope_rows(self):
        """批量更新必须基于裁剪后的查询集，不能按编号改掉别人的合同"""
        CarContract.objects.create(project_id='F2', contract_code='F-SAME')
        CarContract.objects.create(project_id='F1', contract_code='F-SAME')
        role = self._role('fix_r3', {
            'car_contracts.view': 'all',
            'car_contracts.update': 'own',
            'car_projects.view': 'all',
        })
        self._assign(self.mine, role)

        response = self._as(self.mine).put('/api/car-contracts/batch-update/', {
            'contract_code': 'F-SAME',
            'update_all': True,
            'data': {'remark': '批量改'},
        }, format='json')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['updated_count'], 1)
        outside = CarContract.objects.get(project_id='F2', contract_code='F-SAME')
        self.assertIsNone(outside.remark)


class PartnerDropdownTests(FixBaseTests):
    """往来单位下拉不能泄露银行账号，也不能绕过模块权限"""

    def setUp(self):
        BusinessPartner.objects.create(
            name='某公司', bank_name='工商银行', bank_account='6222001234567890',
        )

    def test_active_without_permission_returns_empty(self):
        user = self._user('fix_misc')
        self._assign(user, self._role('fix_r4', {'misc.view': 'all'}))
        response = self._as(user).get('/api/business-partners/active/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_active_never_exposes_bank_account(self):
        user = self._user('fix_partner')
        self._assign(user, self._role('fix_r5', {'partners.view': 'all'}))
        response = self._as(user).get('/api/business-partners/active/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertNotIn('bank_account', response.data[0])
        self.assertNotIn('bank_name', response.data[0])

    def test_list_requires_view_permission(self):
        user = self._user('fix_nopartner')
        self._assign(user, self._role('fix_r6', {'misc.view': 'all'}))
        response = self._as(user).get('/api/business-partners/')
        self.assertEqual(response.status_code, 403)


class ExportPermissionTests(FixBaseTests):
    """导出是模块级动作，不能用全局开关放行其他业务线"""

    def test_export_denied_without_module_permission(self):
        user = self._user('fix_export')
        self._assign(user, self._role('fix_r7', {
            'car_projects.view': 'all',
            'car_projects.export': 'all',
            'car_contracts.view': 'all',
        }))
        response = self._as(user).get('/api/car-contracts/export/')
        self.assertEqual(response.status_code, 403)


class ProjectDeleteAuditTests(FixBaseTests):
    """删除被引用项目失败时，不能留下「已删除」的假日志"""

    def test_failed_delete_writes_no_log(self):
        user = self._user('fix_del')
        self._assign(user, self._role('fix_r8', {
            'car_projects.view': 'all',
            'car_projects.delete': 'all',
            'car_contracts.view': 'all',
            'car_contracts.create': 'all',
        }))
        project = CarProject.objects.create(project_id='FD1', project_name='被引用')
        CarContract.objects.create(project_id='FD1', contract_code='FD-C')

        response = self._as(user).delete(f'/api/car-projects/{project.id}/')

        self.assertEqual(response.status_code, 400)
        self.assertTrue(CarProject.objects.filter(id=project.id).exists())
        self.assertFalse(
            OperationLog.objects.filter(
                table_name='car_projects', action='delete', record_id=project.id,
            ).exists()
        )


class SettlementListTests(FixBaseTests):
    """结算列表：全量合计 + 周期筛选"""

    def setUp(self):
        self.user = self._user('fix_settle')
        role = self._role('fix_r9', {
            'car_settlements.view': 'all',
            'car_projects.view': 'all',
        })
        self._assign(self.user, role)
        CarProject.objects.create(project_id='FS1', project_name='结算小区')
        for index in range(25):
            CarSettlement.objects.create(
                project_id='FS1',
                period_start=f'2026-01-{(index % 28) + 1:02d}',
                period_end=f'2026-02-{(index % 28) + 1:02d}',
                fee_type='电费',
                amount=100,
            )

    def test_summary_covers_all_rows_not_current_page(self):
        response = self._as(self.user).get('/api/car-settlements/?page_size=10')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['results']), 10)
        self.assertEqual(response.data['count'], 25)
        self.assertEqual(response.data['summary']['total_amount'], 2500.0)

    def test_period_filter_narrows_result(self):
        CarSettlement.objects.create(
            project_id='FS1', period_start='2025-01-01', period_end='2025-01-31',
            fee_type='电费', amount=999,
        )
        response = self._as(self.user).get(
            '/api/car-settlements/?period_start=2025-01-01&period_end=2025-01-31'
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['summary']['total_amount'], 999.0)


class ProjectImportTests(FixBaseTests):
    """导入：表头行自适应 + 非法金额不再静默归零"""

    HEADERS = [
        '小区ID', '小区名称', '标识', '合作模式', '公众号', '运营公司',
        '省份', '城市', '区县', '详细地址', '状态', '建站时间', '撤场时间', '备注',
    ]

    def _client_with_import(self):
        user = self._user('fix_import')
        self._assign(user, self._role('fix_r10', {
            'car_projects.view': 'all',
            'car_projects.create': 'all',
            'car_projects.update': 'all',
            'car_projects.import': 'all',
        }))
        return user

    def _upload(self, rows):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(self.HEADERS)
        for row in rows:
            sheet.append(row)
        buffer = io.BytesIO()
        workbook.save(buffer)
        buffer.seek(0)
        return SimpleUploadedFile(
            'data.xlsx', buffer.read(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

    def test_single_header_row_is_imported(self):
        """用户删掉第 2 行「*必填」后，数据不能被整段跳过"""
        user = self._client_with_import()
        payload = ['9001', '自建表小区', '', '', '', '', '', '', '', '', '运营中', '', '', '']
        response = self._as(user).post(
            '/api/car-projects/import/', {'file': self._upload([payload])}, format='multipart',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['success_count'], 1)
        self.assertTrue(CarProject.objects.filter(project_id='9001').exists())


class ExcelExportValueTests(FixBaseTests):
    """通用导出：金额列按数值写入，才能直接求和"""

    def test_amount_column_is_numeric(self):
        from openpyxl import load_workbook

        user = self._user('fix_excel')
        self._assign(user, self._role('fix_r11', {
            'car_settlements.view': 'all',
            'car_settlements.export': 'all',
            'car_projects.view': 'all',
        }))
        CarProject.objects.create(project_id='FX1', project_name='导出小区')
        CarSettlement.objects.create(
            project_id='FX1', period_start='2026-03-01', period_end='2026-03-31',
            fee_type='电费', amount=1234.56,
        )

        response = self._as(user).get('/api/car-settlements/export-excel/')
        self.assertEqual(response.status_code, 200)

        workbook = load_workbook(io.BytesIO(response.content))
        sheet = workbook.active
        headers = [cell.value for cell in sheet[1]]
        column = headers.index('金额') + 1
        self.assertIsInstance(sheet.cell(row=2, column=column).value, (int, float))


class PaginationTests(FixBaseTests):
    """page_size 必须真正生效（DRF 默认分页类不认这个参数）"""

    def test_page_size_query_param_works(self):
        user = self._user('fix_page')
        self._assign(user, self._role('fix_r14', {
            'car_projects.view': 'all',
            'car_projects.create': 'all',
        }))
        for index in range(12):
            CarProject.objects.create(project_id=f'PG{index}', project_name=f'小区{index}')

        response = self._as(user).get('/api/car-projects/?page_size=5')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['results']), 5)
        self.assertEqual(response.data['count'], 12)


class InvestmentFilterTests(FixBaseTests):
    """投入页的日期区间筛选此前被后端静默忽略"""

    def setUp(self):
        from core.models import CarProjectInvestment

        self.user = self._user('fix_inv')
        self._assign(self.user, self._role('fix_r15', {
            'car_investments.view': 'all',
            'car_projects.view': 'all',
        }))
        CarProject.objects.create(project_id='FI1', project_name='投入小区')
        CarProjectInvestment.objects.create(
            project_id='FI1', investment_type='设备采购', amount=1000,
            investment_date='2025-06-01',
        )
        CarProjectInvestment.objects.create(
            project_id='FI1', investment_type='安装施工', amount=500,
            investment_date='2026-06-01',
        )

    def test_date_range_filter_applies(self):
        response = self._as(self.user).get(
            '/api/car-investments/?investment_date__gte=2026-01-01'
            '&investment_date__lte=2026-12-31'
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['summary']['total_amount'], 500.0)


class ApiMetadataTests(FixBaseTests):
    """options 下拉不能占用 DRF 的 APIView.options"""

    def test_http_options_returns_metadata_not_list(self):
        user = self._user('fix_opt')
        self._assign(user, self._role('fix_r12', {'car_projects.view': 'all'}))
        CarProject.objects.create(project_id='FO1', project_name='元数据小区')

        response = self._as(user).options('/api/car-projects/')

        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.data, dict)
        self.assertIn('name', response.data)

    def test_options_action_still_serves_dropdown(self):
        user = self._user('fix_opt2')
        self._assign(user, self._role('fix_r13', {'car_projects.view': 'all'}))
        CarProject.objects.create(project_id='FO2', project_name='下拉小区')

        response = self._as(user).get('/api/car-projects/options/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[0]['project_id'], 'FO2')
