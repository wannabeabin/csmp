"""密码重置、结算单生成、模板引擎三组用例"""
import io
import os

from django.contrib.auth.models import User
from django.core.cache import cache
from openpyxl import load_workbook
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from core import template_engine
from core.models import (
    CarProject,
    CarSettlement,
    PasswordResetRequest,
    Role,
    UserProfile,
)
from core.settlement_sheet_api import META_PATH


class PasswordResetTests(APITestCase):
    def setUp(self):
        cache.clear()  # 限流按 IP 计数，避免用例间互相影响
        self.admin = User.objects.create_superuser('pr_admin', 'a@a.com', 'Passw0rd!x')
        self.target = User.objects.create_user('pr_target', password='OldPassw0rd!')
        UserProfile.objects.create(user=self.target, real_name='待重置用户')

    def _request_reset(self):
        return self.client.post(
            '/api/password-reset/request/',
            {'username': 'pr_target', 'reason': '忘记密码'},
            format='json',
        )

    def test_request_creates_pending_record(self):
        r = self._request_reset()
        self.assertEqual(r.status_code, 200)
        record = PasswordResetRequest.objects.get(requester=self.target)
        self.assertEqual(record.status, 'pending')

    def test_unknown_username_does_not_leak(self):
        """不存在的用户名也返回成功，避免被用来枚举账号"""
        r = self.client.post(
            '/api/password-reset/request/',
            {'username': 'not_exist_user', 'reason': ''},
            format='json',
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(PasswordResetRequest.objects.count(), 0)

    def test_non_admin_cannot_list_requests(self):
        self._request_reset()
        self.client.force_authenticate(user=self.target)
        r = self.client.get('/api/password-reset/list/')
        self.assertEqual(r.status_code, 403)

    def test_admin_approve_resets_password_and_kills_token(self):
        self._request_reset()
        record = PasswordResetRequest.objects.get(requester=self.target)
        Token.objects.create(user=self.target)

        self.client.force_authenticate(user=self.admin)
        r = self.client.post(
            f'/api/password-reset/{record.id}/handle/',
            {'action': 'approve', 'remark': '已核实'},
            format='json',
        )
        self.assertEqual(r.status_code, 200)

        temp_password = r.data.get('temp_password')
        self.assertTrue(temp_password)

        self.target.refresh_from_db()
        self.assertTrue(self.target.check_password(temp_password))
        # 旧令牌必须被清除，否则原持有者仍能继续登录
        self.assertFalse(Token.objects.filter(user=self.target).exists())

        record.refresh_from_db()
        self.assertEqual(record.status, 'approved')

    def test_admin_reject_keeps_password(self):
        self._request_reset()
        record = PasswordResetRequest.objects.get(requester=self.target)

        self.client.force_authenticate(user=self.admin)
        r = self.client.post(
            f'/api/password-reset/{record.id}/handle/',
            {'action': 'reject', 'remark': '身份不符'},
            format='json',
        )
        self.assertEqual(r.status_code, 200)

        self.target.refresh_from_db()
        self.assertTrue(self.target.check_password('OldPassw0rd!'))
        record.refresh_from_db()
        self.assertEqual(record.status, 'rejected')

    def test_non_admin_cannot_handle_request(self):
        self._request_reset()
        record = PasswordResetRequest.objects.get(requester=self.target)

        self.client.force_authenticate(user=self.target)
        r = self.client.post(
            f'/api/password-reset/{record.id}/handle/',
            {'action': 'approve'},
            format='json',
        )
        self.assertEqual(r.status_code, 403)


class SettlementSheetTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('ss_admin', 'a@a.com', 'Passw0rd!x')
        self.project = CarProject.objects.create(
            project_id='SS1', project_name='结算单测试小区',
        )
        CarSettlement.objects.create(
            project_id='SS1', period_start='2026-01-01', period_end='2026-01-31',
            fee_type='电费', amount='1000.00',
            previous_reading='100', current_reading='200', usage_amount='100',
            electricity_unit_price='0.8', electricity_amount='800.00',
        )
        self.client.force_authenticate(user=self.user)

    def test_generate_settlement_sheet(self):
        r = self.client.get(
            '/api/car-settlements/settlement-sheet/',
            {'project_id': 'SS1', 'template_id': 'electricity_meter'},
        )
        self.assertEqual(r.status_code, 200)
        self.assertIn(
            'spreadsheetml', r.get('Content-Type', ''),
        )
        self.assertGreater(len(r.content), 1000)

    def test_invalid_template_rejected(self):
        r = self.client.get(
            '/api/car-settlements/settlement-sheet/',
            {'project_id': 'SS1', 'template_id': 'not_exists'},
        )
        self.assertEqual(r.status_code, 400)

    def test_missing_project_rejected(self):
        r = self.client.get(
            '/api/car-settlements/settlement-sheet/',
            {'template_id': 'electricity_meter'},
        )
        self.assertEqual(r.status_code, 400)

    def test_scope_outside_project_rejected(self):
        """范围外的项目不能导出结算单"""
        Role.objects.create(
            code='ss_limited', name='空范围',
            permissions={'car_settlements.view': 'none'},
        )
        role = Role.objects.get(code='ss_limited')
        limited = User.objects.create_user('ss_limited_user', password='Passw0rd!x')
        profile = UserProfile.objects.create(user=limited, rbac_enabled=True)
        profile.roles.set([role])

        self.client.force_authenticate(user=limited)
        r = self.client.get(
            '/api/car-settlements/settlement-sheet/',
            {'project_id': 'SS1', 'template_id': 'electricity_meter'},
        )
        self.assertEqual(r.status_code, 403)


class TemplateEngineTests(APITestCase):
    def test_replace_single_placeholder(self):
        result = template_engine._replace_placeholders(
            '项目：{{project_name}}，日期：{{send_date}}',
            {'project_name': '测试小区', 'send_date': '2026-01-01'},
        )
        self.assertEqual(result, '项目：测试小区，日期：2026-01-01')

    def test_missing_value_becomes_empty(self):
        result = template_engine._replace_placeholders('名称：{{unknown}}', {})
        self.assertEqual(result, '名称：')

    def test_list_templates(self):
        templates = template_engine.list_templates(META_PATH)
        self.assertGreaterEqual(len(templates), 4)
        ids = [t['id'] for t in templates]
        self.assertIn('electricity_meter', ids)

    def test_get_template_path(self):
        path = template_engine.get_template_path('electricity_meter', META_PATH)
        self.assertTrue(path)
        self.assertTrue(os.path.exists(path))

    def test_unknown_template_returns_none(self):
        self.assertIsNone(
            template_engine.get_template_path('not_exists', META_PATH)
        )

    def test_fill_template_produces_clean_workbook(self):
        path = template_engine.get_template_path('electricity_meter', META_PATH)
        buffer = template_engine.fill_template(
            path,
            {'project_name': '测试小区', 'send_date': '2026-01-01', 'fee_type_label': '电费'},
            [
                {
                    'previous_reading': 100,
                    'current_reading': 200,
                    'usage_amount': 100,
                    'electricity_unit_price': 0.8,
                    'electricity_amount': 800,
                }
            ],
        )
        self.assertIsInstance(buffer, io.BytesIO)

        wb = load_workbook(buffer)
        ws = wb[wb.sheetnames[0]]

        texts = [
            str(cell.value)
            for row in ws.iter_rows()
            for cell in row
            if cell.value is not None
        ]
        joined = ' '.join(texts)
        # 占位符应全部被替换或清理，成品里不残留 {{ }}
        self.assertNotIn('{{', joined)
        self.assertIn('测试小区', joined)
