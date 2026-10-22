"""密码重置相关用例"""
from django.contrib.auth.models import User
from django.core.cache import cache
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from core.models import PasswordResetRequest, UserProfile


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
