"""费用类型字典：可配置、停用、删除保护"""
from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from core.models import (
    CarProject,
    CarSettlement,
    Role,
    SettlementFeeType,
    UserProfile,
)


class FeeTypeBaseTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('ft_admin', 'a@a.com', 'Passw0rd!x')
        CarProject.objects.create(project_id='FT1', project_name='费用类型小区')

    def _user(self, username, permissions):
        user = User.objects.create_user(username, password='Passw0rd!x')
        profile = UserProfile.objects.create(user=user, rbac_enabled=True)
        role = Role.objects.create(
            code=f'r_{username}', name=username, permissions=permissions,
        )
        profile.roles.set([role])
        return user

    def _as(self, user):
        self.client.force_authenticate(user=user)
        return self.client

    def _settlement_payload(self, fee_type):
        return {
            'project_id': 'FT1',
            'period_start': '2026-01-01',
            'period_end': '2026-01-31',
            'fee_type': fee_type,
            'amount': 100,
        }


class FeeTypeCrudTests(FeeTypeBaseTests):
    def test_default_types_seeded(self):
        names = set(SettlementFeeType.objects.values_list('name', flat=True))
        for name in ('电费', '服务费', '场地费', '分成', '押金', '其他'):
            self.assertIn(name, names)

    def test_new_type_can_be_created_and_used(self):
        client = self._as(self.admin)
        response = client.post(
            '/api/fee-types/', {'name': '水费', 'sort_order': 70}, format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)

        response = client.post(
            '/api/car-settlements/', self._settlement_payload('水费'), format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(CarSettlement.objects.get().fee_type, '水费')

    def test_unknown_type_rejected(self):
        response = self._as(self.admin).post(
            '/api/car-settlements/', self._settlement_payload('不存在的费用'), format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('fee_type', response.data)

    def test_inactive_type_rejected_for_new_record(self):
        fee = SettlementFeeType.objects.get(name='押金')
        fee.is_active = False
        fee.save(update_fields=['is_active'])

        response = self._as(self.admin).post(
            '/api/car-settlements/', self._settlement_payload('押金'), format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('fee_type', response.data)

    def test_existing_record_keeps_inactive_type(self):
        """停用后，历史单据仍可编辑（不能因此锁死）"""
        fee = SettlementFeeType.objects.get(name='押金')
        settlement = CarSettlement.objects.create(
            project_id='FT1', period_start='2026-01-01', period_end='2026-01-31',
            fee_type='押金', amount=100,
        )
        fee.is_active = False
        fee.save(update_fields=['is_active'])

        response = self._as(self.admin).patch(
            f'/api/car-settlements/{settlement.id}/', {'remark': '补备注'}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)

    def test_used_type_cannot_be_deleted(self):
        settlement = CarSettlement.objects.create(
            project_id='FT1', period_start='2026-01-01', period_end='2026-01-31',
            fee_type='电费', amount=100,
        )
        self.assertTrue(settlement.id)

        fee = SettlementFeeType.objects.get(name='电费')
        response = self._as(self.admin).delete(f'/api/fee-types/{fee.id}/')
        self.assertEqual(response.status_code, 400)
        self.assertTrue(SettlementFeeType.objects.filter(id=fee.id).exists())

    def test_unused_type_can_be_deleted(self):
        fee = SettlementFeeType.objects.create(name='临时类型', sort_order=999)
        response = self._as(self.admin).delete(f'/api/fee-types/{fee.id}/')
        self.assertEqual(response.status_code, 204)
        self.assertFalse(SettlementFeeType.objects.filter(id=fee.id).exists())

    def test_name_cannot_be_changed(self):
        fee = SettlementFeeType.objects.get(name='分成')
        response = self._as(self.admin).patch(
            f'/api/fee-types/{fee.id}/', {'name': '分成（旧）'}, format='json',
        )
        self.assertEqual(response.status_code, 400)
        fee.refresh_from_db()
        self.assertEqual(fee.name, '分成')

    def test_options_endpoint_only_returns_active(self):
        fee = SettlementFeeType.objects.get(name='场地费')
        fee.is_active = False
        fee.save(update_fields=['is_active'])

        response = self._as(self.admin).get('/api/meta/settlement-fee-types/')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('场地费', response.data['fee_types'])
        self.assertIn('电费', response.data['fee_types'])


class FeeTypePermissionTests(FeeTypeBaseTests):
    def test_create_requires_settings_permission(self):
        user = self._user('ft_viewer', {
            'settings.view': 'all',
            'car_settlements.view': 'all',
            'car_projects.view': 'all',
        })
        response = self._as(user).post(
            '/api/fee-types/', {'name': '水费'}, format='json',
        )
        self.assertEqual(response.status_code, 403)

    def test_view_permission_can_list(self):
        user = self._user('ft_list', {'settings.view': 'all'})
        response = self._as(user).get('/api/fee-types/')
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(response.data['count'], 6)
