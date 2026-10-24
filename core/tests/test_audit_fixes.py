"""本轮模块审计发现问题的回归测试

覆盖三处校验缺口：
- 合同批量更新用 project 主键/附件字段绕过校验
- 合同与项目文件编辑时把记录挪到已撤场项目
- 结算费用类型不校验适用范围
- 密码重置只看 users.view 就能重置他人密码
"""
from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from core.import_export_api import _resolve_fee_type
from core.models import (
    BusinessType, CarContract, CarProject, CarProjectFile, PasswordResetRequest,
    Role, UserProfile,
)


class AuditBaseTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('audit_admin', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(self.admin)
        self.live = CarProject.objects.create(
            project_id='AU1', project_name='运营中小区', owner=self.admin,
        )
        self.archived = CarProject.objects.create(
            project_id='AU2', project_name='已撤场小区',
            status='已撤场', owner=self.admin,
        )
        self.contract = CarContract.objects.create(
            project=self.live, contract_code='AU-HT1', device_count=1,
            start_date='2026-01-01', end_date='2026-12-31',
        )
        self.file_type = BusinessType.objects.filter(scope='project_file').first()
        self.settlement_type = BusinessType.objects.filter(scope='settlement').first()
        self.investment_type = BusinessType.objects.filter(scope='investment').first()

    def _batch_update(self, data):
        return self.client.put(
            '/api/car-contracts/batch-update/',
            {
                'contract_code': self.contract.contract_code,
                'update_all': True,
                'data': data,
            },
            format='json',
        )


class ContractBatchUpdateGuardTests(AuditBaseTests):
    def test_project_primary_key_rejected(self):
        """project 是主键名，不能绕过 project_id 的三项校验"""
        response = self._batch_update({'project': self.archived.id})
        self.assertEqual(response.status_code, 400)
        self.assertIn('不支持的字段', str(response.data))
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.project_id, 'AU1')

    def test_attachment_fields_rejected(self):
        response = self._batch_update({'file_name': 'hack.exe', 'file_size': 999})
        self.assertEqual(response.status_code, 400)
        self.assertIn('不支持的字段', str(response.data))

    def test_cannot_move_to_archived_project(self):
        response = self._batch_update({'project_id': 'AU2'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('已撤场', str(response.data))
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.project_id, 'AU1')

    def test_date_order_checked(self):
        response = self._batch_update({'end_date': '2025-01-01'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('结束日期', str(response.data))

    def test_normal_update_still_works(self):
        response = self._batch_update({'device_count': 5})
        self.assertEqual(response.status_code, 200, response.data)
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.device_count, 5)


class ArchivedProjectMoveTests(AuditBaseTests):
    def test_contract_cannot_move_to_archived(self):
        response = self.client.put(
            f'/api/car-contracts/{self.contract.id}/',
            {'project_id': 'AU2', 'contract_code': 'AU-HT1'},
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('已撤场', str(response.data))
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.project_id, 'AU1')

    def test_contract_on_archived_project_still_editable(self):
        """历史合同留在原撤场项目下必须能改，否则撤场后无法终止"""
        contract = CarContract.objects.create(
            project=self.archived, contract_code='AU-HT2', status='进行中',
        )
        response = self.client.put(
            f'/api/car-contracts/{contract.id}/',
            {'project_id': 'AU2', 'contract_code': 'AU-HT2', 'status': '已终止'},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)

    def test_project_file_cannot_move_to_archived(self):
        record = CarProjectFile.objects.create(
            project=self.live, file_type=self.file_type, title='产权证',
        )
        response = self.client.put(
            f'/api/car-project-files/{record.id}/',
            {'project_id': 'AU2', 'file_type': self.file_type.id, 'title': '产权证'},
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('已撤场', str(response.data))


class SettlementTypeScopeTests(AuditBaseTests):
    def test_settlement_rejects_investment_type(self):
        response = self.client.post('/api/car-settlements/', {
            'project_id': 'AU1',
            'period_start': '2026-01-01', 'period_end': '2026-01-31',
            'fee_type': self.investment_type.id, 'amount': 100,
        }, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('不适用于结算', str(response.data))

    def test_settlement_accepts_settlement_type(self):
        response = self.client.post('/api/car-settlements/', {
            'project_id': 'AU1',
            'period_start': '2026-01-01', 'period_end': '2026-01-31',
            'fee_type': self.settlement_type.id, 'amount': 100,
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)

    def test_import_resolves_type_in_settlement_scope(self):
        """两组都有「其他」时，导入结算必须取结算组那一条"""
        settlement_other = BusinessType.objects.create(name='其他', scope='settlement')
        BusinessType.objects.create(name='其他', scope='investment')
        self.assertEqual(_resolve_fee_type('其他'), settlement_other.id)


class PasswordResetPermissionTests(AuditBaseTests):
    def setUp(self):
        super().setUp()
        self.target = User.objects.create_user('audit_target', password='Passw0rd!x')
        UserProfile.objects.get_or_create(user=self.target)
        self.request_row = PasswordResetRequest.objects.create(
            requester=self.target, reason='忘记密码',
        )

    def _user_with(self, username, permissions):
        role = Role.objects.create(
            code=f'audit_{username}', name=username, permissions=permissions,
        )
        user = User.objects.create_user(username, password='Passw0rd!x')
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.roles.set([role])
        profile.rbac_enabled = True
        profile.save(update_fields=['rbac_enabled'])
        return user

    def test_non_superuser_cannot_see_or_handle(self):
        """用户管理权限收归超管：非超管列表、处理都拿不到"""
        viewer = self._user_with('audit_viewer', {'users.view': 'all'})
        self.client.force_authenticate(viewer)
        self.assertEqual(
            self.client.get('/api/password-reset/list/').status_code, 403,
        )
        response = self.client.post(
            f'/api/password-reset/{self.request_row.pk}/handle/',
            {'action': 'approve'}, format='json',
        )
        self.assertEqual(response.status_code, 403)
        self.request_row.refresh_from_db()
        self.assertEqual(self.request_row.status, 'pending')

    def test_superuser_can_handle(self):
        """处理密码重置需要 users.update，运行时只留给超管"""
        response = self.client.post(
            f'/api/password-reset/{self.request_row.pk}/handle/',
            {'action': 'reject'}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.request_row.refresh_from_db()
        self.assertEqual(self.request_row.status, 'rejected')

    def test_role_with_update_flag_cannot_handle(self):
        """角色矩阵里配了 users.update 的非超管同样被拒"""
        manager = self._user_with(
            'audit_manager', {'users.view': 'all', 'users.update': 'all'},
        )
        self.client.force_authenticate(manager)
        response = self.client.post(
            f'/api/password-reset/{self.request_row.pk}/handle/',
            {'action': 'approve'}, format='json',
        )
        self.assertEqual(response.status_code, 403)
        self.request_row.refresh_from_db()
        self.assertEqual(self.request_row.status, 'pending')


class BatchUploadFilenameTests(AuditBaseTests):
    def test_long_filename_truncated(self):
        """批量新增与单条上传口径一致，不能把超长文件名直接写库"""
        from django.core.files.uploadedfile import SimpleUploadedFile

        uploaded = SimpleUploadedFile('x' * 300 + '.pdf', b'%PDF-1.4')
        response = self.client.post(
            '/api/car-contracts/batch-create/',
            {
                'contract_code': 'AU-HT3',
                'project_ids': '["AU1"]',
                'contract_type': '项目合同',
                'file': uploaded,
            },
            format='multipart',
        )
        self.assertEqual(response.status_code, 201, response.data)
        contract = CarContract.objects.get(contract_code='AU-HT3')
        self.assertEqual(len(contract.file_name), 255)
        self.assertTrue(contract.file_name.endswith('.pdf'))


class LegacySettlementExportTests(AuditBaseTests):
    """/api/{type}/export/ 旧导出接口——结算页「按筛选导出」按钮的入口"""

    def setUp(self):
        super().setUp()
        from core.models import BikeProject, CarSettlement, BikeSettlement

        CarSettlement.objects.create(
            project=self.live, fee_type=self.settlement_type,
            amount=88, period_start='2026-01-01', period_end='2026-01-31',
        )
        bike = BikeProject.objects.create(project_id='AU1', project_name='单车AU1')
        BikeSettlement.objects.create(
            project=bike, fee_type=self.settlement_type,
            amount=66, period_start='2026-02-01', period_end='2026-02-28',
        )

    def _export(self, data_type):
        import io

        from openpyxl import load_workbook

        response = self.client.get(f'/api/{data_type}/export/')
        self.assertEqual(response.status_code, 200)
        ws = load_workbook(io.BytesIO(response.content)).active
        return [cell.value for cell in ws[1]], [cell.value for cell in ws[2]]

    def test_car_settlement_export_writes_type_name(self):
        headers, first_row = self._export('car-settlements')
        self.assertIn('费用类型', headers)
        # fee_type 是外键，导出列必须是类型名称而不是模型实例
        self.assertEqual(first_row[headers.index('费用类型')], '电费')
        self.assertEqual(first_row[headers.index('金额')], 88)

    def test_bike_settlement_export_writes_type_name(self):
        headers, first_row = self._export('bike-settlements')
        self.assertEqual(first_row[headers.index('费用类型')], '电费')

    def test_empty_queryset_export_still_ok(self):
        from core.models import BikeSettlement

        BikeSettlement.objects.all().delete()
        response = self.client.get('/api/bike-settlements/export/')
        self.assertEqual(response.status_code, 200)


class ExportPermissionTests(AuditBaseTests):
    """export-excel 与 /export/ 同口径：全局开关之外还要有模块导出权"""

    def _user_with_logs_export_only(self):
        from core.models import Role, UserProfile

        role = Role.objects.create(
            code='logs_only', name='仅日志导出',
            permissions={'logs.view': 'all', 'logs.export': 'all'},
        )
        user = User.objects.create_user('logs_only', password='Passw0rd!x')
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.roles.set([role])
        profile.rbac_enabled = True
        profile.save(update_fields=['rbac_enabled'])
        return user

    def test_business_export_requires_module_permission(self):
        """动作级权限按 export 校验，没有该模块导出权连入口都进不去"""
        user = self._user_with_logs_export_only()
        self.client.force_authenticate(user)
        response = self.client.get('/api/car-contracts/export-excel/')
        self.assertEqual(response.status_code, 403)

    def test_logs_export_still_works(self):
        user = self._user_with_logs_export_only()
        self.client.force_authenticate(user)
        response = self.client.get('/api/operation-logs/export-excel/')
        self.assertEqual(response.status_code, 200)


class BatchCreateDateTests(AuditBaseTests):
    def test_batch_create_rejects_date_order(self):
        """batch-create 只收 multipart，JSON 请求会 415；顺带覆盖日期校验"""
        response = self.client.post(
            '/api/car-contracts/batch-create/',
            {
                'contract_code': 'AU-HT-DATE',
                'project_ids': '["AU1"]',
                'start_date': '2026-06-01',
                'end_date': '2026-01-01',
            },
            format='multipart',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('结束日期', str(response.data))

    def test_batch_create_normal_dates_ok(self):
        response = self.client.post(
            '/api/car-contracts/batch-create/',
            {
                'contract_code': 'AU-HT-DATE2',
                'project_ids': '["AU1"]',
                'start_date': '2026-01-01',
                'end_date': '2026-06-01',
            },
            format='multipart',
        )
        self.assertEqual(response.status_code, 201, response.data)
