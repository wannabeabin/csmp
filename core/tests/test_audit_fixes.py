"""本轮模块审计发现问题的回归测试

覆盖三处校验缺口：
- 合同批量更新用 project 主键/附件字段绕过校验
- 合同与项目文件编辑时把记录挪到已撤场项目
- 结算费用类型不校验适用范围
- 密码重置只看 users.view 就能重置他人密码
"""
import json

from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from core.imports.service import resolve_fee_type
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
        self.assertEqual(resolve_fee_type('其他'), settlement_other.id)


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
    """结算导出：列由列表的 EXPORT_COLUMNS 决定，与列表同一条查询链路"""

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

        response = self.client.get(f'/api/{data_type}/export-excel/')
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
        response = self.client.get('/api/bike-settlements/export-excel/')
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


class BatchValidationParityTests(AuditBaseTests):
    """批量入口与单条共用同一套序列化器，校验不再漂移

    历史上批量新增/更新各自维护字段清单与校验，押金自洽规则只在单条
    生效：批量能建出「已退还但没有日期」「已支付但金额为 0」的合同。
    现在两条入口都走单条序列化器，这组用例锁住一致性。
    """

    def _batch_create(self, **extra):
        payload = {
            'contract_code': 'AU-HT-PARITY',
            'project_ids': json.dumps(['AU1']),
        }
        payload.update(extra)
        return self.client.post(
            '/api/car-contracts/batch-create/', payload, format='multipart',
        )

    def test_batch_create_rejects_refund_without_dates(self):
        response = self._batch_create(
            deposit_status='已退还', deposit_amount=100,
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('deposit_paid_date', str(response.data))
        self.assertFalse(
            CarContract.objects.filter(contract_code='AU-HT-PARITY').exists(),
        )

    def test_batch_create_rejects_zero_deposit_when_paid(self):
        response = self._batch_create(
            deposit_status='已支付', deposit_amount=0,
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('deposit_amount', str(response.data))

    def test_batch_create_names_the_failing_project(self):
        response = self._batch_create(
            project_ids=json.dumps(['AU1', 'NO-SUCH']),
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('NO-SUCH', str(response.data))

    def test_batch_create_rejects_unknown_field(self):
        response = self._batch_create(device_cout=3)
        self.assertEqual(response.status_code, 400)
        self.assertIn('不支持的字段', str(response.data))

    def test_batch_update_rejects_deposit_without_paid_date(self):
        self.contract.deposit_amount = 100
        self.contract.save(update_fields=['deposit_amount'])

        response = self._batch_update({'deposit_status': '已支付'})
        self.assertEqual(response.status_code, 400)
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.deposit_status, '未支付')
        self.assertIsNone(self.contract.deposit_paid_date)

    def test_batch_update_is_all_or_nothing(self):
        """同编号一条合法一条不合法：整批拒绝，两条都不能动"""
        other = CarContract.objects.create(
            project=self.live, contract_code='AU-HT1', deposit_amount=100,
        )
        self.contract.deposit_amount = 100
        self.contract.deposit_status = '已支付'
        self.contract.deposit_paid_date = '2026-01-01'
        self.contract.save()

        response = self._batch_update({'deposit_status': '已支付'})
        self.assertEqual(response.status_code, 400)
        other.refresh_from_db()
        self.assertEqual(other.deposit_status, '未支付')
