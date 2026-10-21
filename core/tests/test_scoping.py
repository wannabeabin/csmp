"""数据范围过滤测试：own / dept / all / none"""
from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from core.models import (
    CarProject,
    CarContract,
    Role,
    UserProfile,
)


class ScopeBaseTests(APITestCase):
    def setUp(self):
        self.owner_a = self._user('scope_a', '华东')
        self.owner_b = self._user('scope_b', '华北')
        self.owner_c = self._user('scope_c', '华东')

        self.p_a = CarProject.objects.create(
            project_id='SA1', project_name='A 的小区', owner=self.owner_a,
        )
        self.p_b = CarProject.objects.create(
            project_id='SB1', project_name='B 的小区', owner=self.owner_b,
        )
        self.p_c = CarProject.objects.create(
            project_id='SC1', project_name='C 的小区', owner=self.owner_c,
        )

        self.c_a = CarContract.objects.create(project_id='SA1', contract_code='HT-A')
        self.c_b = CarContract.objects.create(project_id='SB1', contract_code='HT-B')
        self.c_c = CarContract.objects.create(project_id='SC1', contract_code='HT-C')

        self.own_role = Role.objects.create(
            code='own_role',
            name='本人范围',
            permissions={
                'car_projects.view': 'own',
                'car_projects.create': 'own',
                'car_projects.update': 'own',
                'car_projects.delete': 'own',
                'car_contracts.view': 'own',
                'car_contracts.create': 'own',
                'car_contracts.update': 'own',
                'car_contracts.delete': 'own',
                'car_contracts.import': 'own',
                'car_contracts.export': 'own',
                'car_settlements.view': 'own',
                'dashboard.view': 'own',
            },
        )
        self.dept_role = Role.objects.create(
            code='dept_role',
            name='部门范围',
            permissions={
                'car_projects.view': 'dept',
                'car_contracts.view': 'dept',
                'car_settlements.view': 'dept',
                'dashboard.view': 'dept',
            },
        )
        self.all_role = Role.objects.get(code='viewer')

    def _user(self, username, department=None):
        user = User.objects.create_user(username, password='Passw0rd!x')
        UserProfile.objects.create(user=user, department=department)
        return user

    def _assign(self, user, role):
        profile = user.profile
        profile.roles.set([role])
        profile.rbac_enabled = True
        profile.save()
        return user

    def _as(self, user):
        self.client.force_authenticate(user=user)
        return self.client


class OwnScopeTests(ScopeBaseTests):
    def setUp(self):
        super().setUp()
        self._assign(self.owner_a, self.own_role)

    def test_list_only_returns_own_projects(self):
        r = self._as(self.owner_a).get('/api/car-projects/')
        self.assertEqual(r.status_code, 200)
        ids = [item['project_id'] for item in r.data['results']]
        self.assertEqual(ids, ['SA1'])

    def test_list_only_returns_own_contracts(self):
        r = self._as(self.owner_a).get('/api/car-contracts/')
        self.assertEqual(r.status_code, 200)
        codes = [item['contract_code'] for item in r.data['results']]
        self.assertEqual(codes, ['HT-A'])

    def test_cannot_read_others_detail(self):
        r = self._as(self.owner_a).get(f'/api/car-contracts/{self.c_b.id}/')
        self.assertEqual(r.status_code, 404)

    def test_cannot_update_others_contract(self):
        r = self._as(self.owner_a).patch(
            f'/api/car-contracts/{self.c_b.id}/',
            {'contract_name': '越权改名'},
            format='json',
        )
        self.assertEqual(r.status_code, 404)

    def test_cannot_create_contract_on_others_project(self):
        r = self._as(self.owner_a).post(
            '/api/car-contracts/',
            {'project_id': 'SB1', 'contract_code': 'HT-越权'},
            format='json',
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn('数据范围', str(r.data))

    def test_options_only_returns_own_projects(self):
        r = self._as(self.owner_a).get('/api/car-projects/options/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual([item['project_id'] for item in r.data], ['SA1'])

    def test_export_follows_scope(self):
        r = self._as(self.owner_a).get('/api/car-contracts/export/')
        self.assertEqual(r.status_code, 200)

        import io
        from openpyxl import load_workbook

        ws = load_workbook(io.BytesIO(r.content)).active
        headers = [cell.value for cell in ws[1]]
        col = headers.index('合同编号') + 1
        codes = [ws.cell(row=i, column=col).value for i in range(2, ws.max_row + 1)]
        self.assertIn('HT-A', codes)
        self.assertNotIn('HT-B', codes)

    def test_dashboard_counts_only_own(self):
        r = self._as(self.owner_a).get('/api/dashboard/?refresh=1')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['overview']['car']['total_contracts'], 1)

    def test_project_create_sets_owner(self):
        r = self._as(self.owner_a).post(
            '/api/car-projects/',
            {'project_id': 'SA9', 'project_name': '新建小区'},
            format='json',
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data['owner'], self.owner_a.id)

    def test_cannot_delete_others_project(self):
        r = self._as(self.owner_a).delete(f'/api/car-projects/{self.p_b.id}/')
        self.assertEqual(r.status_code, 404)


class DepartmentScopeTests(ScopeBaseTests):
    def test_dept_sees_same_department(self):
        self._assign(self.owner_a, self.dept_role)
        r = self._as(self.owner_a).get('/api/car-projects/')
        ids = sorted(item['project_id'] for item in r.data['results'])
        # A 与 C 都在华东，B 在华北
        self.assertEqual(ids, ['SA1', 'SC1'])

    def test_dept_without_department_sees_nothing(self):
        user = self._user('scope_no_dept', None)
        self._assign(user, self.dept_role)
        r = self._as(user).get('/api/car-projects/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['count'], 0)


class AllScopeTests(ScopeBaseTests):
    def test_all_sees_everything(self):
        self._assign(self.owner_a, self.all_role)
        r = self._as(self.owner_a).get('/api/car-contracts/')
        self.assertEqual(r.data['count'], 3)

    def test_superuser_sees_everything(self):
        admin = User.objects.create_superuser('scope_admin', 'a@a.com', 'Passw0rd!x')
        r = self._as(admin).get('/api/car-contracts/')
        self.assertEqual(r.data['count'], 3)


class ScopeFunctionTests(ScopeBaseTests):
    def test_project_in_scope(self):
        from core.scoping import project_in_scope

        self._assign(self.owner_a, self.own_role)
        self.assertTrue(project_in_scope(self.owner_a, 'car_contracts', 'SA1', 'view'))
        self.assertFalse(project_in_scope(self.owner_a, 'car_contracts', 'SB1', 'view'))

    def test_unsupported_scope_returns_empty(self):
        """没有项目归属的模块配了 own，应该看不到数据而不是看到全部"""
        role = Role.objects.create(
            code='partner_own', name='往来单位本人', permissions={'partners.view': 'own'},
        )
        self._assign(self.owner_a, role)
        r = self._as(self.owner_a).get('/api/business-partners/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['count'], 0)

    def test_visible_ids_all_returns_none(self):
        from core.scoping import visible_ids_by_module

        self._assign(self.owner_a, self.all_role)
        self.assertEqual(visible_ids_by_module(self.owner_a, 'dashboard'), (None, None))

    def test_visible_ids_own_returns_filtered(self):
        from core.scoping import visible_ids_by_module

        self._assign(self.owner_a, self.own_role)
        car_ids, bike_ids = visible_ids_by_module(self.owner_a, 'dashboard')
        self.assertEqual(car_ids, ['SA1'])
        self.assertEqual(bike_ids, [])


class ImportScopeTests(ScopeBaseTests):
    def test_import_contract_to_others_project_rejected(self):
        import io
        from openpyxl import Workbook
        from django.core.files.uploadedfile import SimpleUploadedFile

        self._assign(self.owner_a, self.own_role)

        headers = [
            '小区ID', '设备数量', '甲方', '乙方', '丙方', '合同编号', '合同名称',
            '合同类型', '状态', '签订日期', '开始日期', '结束日期', '电费结算标准',
            '场地费结算标准', '服务费结算标准', '结算规则说明', '分成模式', '分成形式',
            '分成比例', '押金金额', '押金状态', '押金支付日期', '押金退还日期',
            '业务员', '历史合同编号', '备注',
        ]
        wb = Workbook()
        ws = wb.active
        ws.append(headers)
        ws.append(['*必填'] + [''] * (len(headers) - 1))
        ws.append(['SB1', '', '', '', '', 'HT-IMP-X', '', '项目合同', '运营中',
                   '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', ''])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        upload = SimpleUploadedFile(
            'contract.xlsx', buf.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

        r = self._as(self.owner_a).post(
            '/api/car-contracts/import/', {'file': upload}, format='multipart',
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['success_count'], 0)
        self.assertGreaterEqual(r.data['error_count'], 1)


class WarningScopeTests(ScopeBaseTests):
    """到期预警必须与合同列表同源：先看业务线权限，再按范围过滤"""

    def setUp(self):
        super().setUp()
        from datetime import timedelta

        from django.utils import timezone

        from core.models import BikeProject, BikeContract

        soon = timezone.now().date() + timedelta(days=10)
        self.c_a.end_date = soon
        self.c_a.status = '运营中'
        self.c_a.save()
        self.c_b.end_date = soon
        self.c_b.status = '运营中'
        self.c_b.save()

        self.bike_project = BikeProject.objects.create(
            project_id='SW1', project_name='单车项目', owner=self.owner_b,
        )
        self.bike_contract = BikeContract.objects.create(
            project_id='SW1', contract_code='HT-BIKE', end_date=soon, status='运营中',
        )

    def test_warning_only_returns_own_and_permitted_business_line(self):
        self._assign(self.owner_a, self.own_role)
        r = self._as(self.owner_a).get('/api/warning/contract-expiry/')
        self.assertEqual(r.status_code, 200)

        codes = [item['contract_code'] for item in r.data['list']]
        self.assertIn('HT-A', codes)
        self.assertNotIn('HT-B', codes)
        # own_role 没有单车权限，单车合同不应出现
        self.assertNotIn('HT-BIKE', codes)
        self.assertEqual(r.data['bike_count'], 0)

    def test_warning_returns_all_for_all_scope(self):
        self._assign(self.owner_a, self.all_role)
        r = self._as(self.owner_a).get('/api/warning/contract-expiry/')
        codes = [item['contract_code'] for item in r.data['list']]
        self.assertIn('HT-A', codes)
        self.assertIn('HT-B', codes)
        self.assertIn('HT-BIKE', codes)
