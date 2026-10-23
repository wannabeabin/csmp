"""费用类型字典：可配置、可改名、停用、删除保护

结算表通过外键引用字典，测试要点是「传 id、展示名称、改名自动跟随」。
"""
from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from core.models import (
    CarProject,
    CarProjectInvestment,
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

    def _fee(self, name, scope='settlement'):
        # 投入类型不再预置，测试里按需创建；结算项命中迁移写入的初始数据
        obj, _ = SettlementFeeType.objects.get_or_create(
            name=name, scope=scope, defaults={'sort_order': 900},
        )
        return obj

    def _settlement_payload(self, fee_type_id):
        return {
            'project_id': 'FT1',
            'period_start': '2026-01-01',
            'period_end': '2026-01-31',
            'fee_type': fee_type_id,
            'amount': 100,
        }


class FeeTypeCrudTests(FeeTypeBaseTests):
    def test_default_types_seeded(self):
        """结算预置四项，投入预置施工费、资源费，两套互不影响"""
        settlement = set(
            SettlementFeeType.objects.filter(scope='settlement')
            .values_list('name', flat=True)
        )
        investment = set(
            SettlementFeeType.objects.filter(scope='investment')
            .values_list('name', flat=True)
        )
        self.assertEqual(settlement, {'电费', '服务费', '场地费', '押金'})
        self.assertEqual(investment, {'施工费', '资源费'})

    def test_new_type_can_be_created_and_used(self):
        client = self._as(self.admin)
        response = client.post(
            '/api/fee-types/', {'name': '水费', 'sort_order': 70}, format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        fee_id = response.data['id']

        response = client.post(
            '/api/car-settlements/', self._settlement_payload(fee_id), format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['fee_type'], fee_id)
        self.assertEqual(response.data['fee_type_name'], '水费')
        self.assertEqual(CarSettlement.objects.get().fee_type.name, '水费')

    def test_unknown_type_rejected(self):
        response = self._as(self.admin).post(
            '/api/car-settlements/', self._settlement_payload(999999), format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('fee_type', response.data)

    def test_inactive_type_rejected_for_new_record(self):
        fee = self._fee('押金')
        fee.is_active = False
        fee.save(update_fields=['is_active'])

        response = self._as(self.admin).post(
            '/api/car-settlements/', self._settlement_payload(fee.id), format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('fee_type', response.data)

    def test_existing_record_keeps_inactive_type(self):
        """停用后，历史单据仍可编辑（不能因此锁死）"""
        fee = self._fee('押金')
        settlement = CarSettlement.objects.create(
            project_id='FT1', period_start='2026-01-01', period_end='2026-01-31',
            fee_type=fee, amount=100,
        )
        fee.is_active = False
        fee.save(update_fields=['is_active'])

        response = self._as(self.admin).patch(
            f'/api/car-settlements/{settlement.id}/', {'remark': '补备注'}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)

    def test_rename_applies_to_history(self):
        """改名后历史单据自动跟随：结算表存的是外键，不是名称"""
        fee = self._fee('电费')
        settlement = CarSettlement.objects.create(
            project_id='FT1', period_start='2026-01-01', period_end='2026-01-31',
            fee_type=fee, amount=100,
        )

        response = self._as(self.admin).patch(
            f'/api/fee-types/{fee.id}/', {'name': '电费（含损耗）'}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)

        response = self._as(self.admin).get(f'/api/car-settlements/{settlement.id}/')
        self.assertEqual(response.data['fee_type_name'], '电费（含损耗）')

    def test_rename_to_existing_name_rejected(self):
        fee = self._fee('押金')
        response = self._as(self.admin).patch(
            f'/api/fee-types/{fee.id}/', {'name': '电费'}, format='json',
        )
        self.assertEqual(response.status_code, 400)
        fee.refresh_from_db()
        self.assertEqual(fee.name, '押金')

    def test_used_type_cannot_be_deleted(self):
        settlement = CarSettlement.objects.create(
            project_id='FT1', period_start='2026-01-01', period_end='2026-01-31',
            fee_type=self._fee('电费'), amount=100,
        )
        self.assertTrue(settlement.id)

        fee = self._fee('电费')
        response = self._as(self.admin).delete(f'/api/fee-types/{fee.id}/')
        self.assertEqual(response.status_code, 400)
        self.assertTrue(SettlementFeeType.objects.filter(id=fee.id).exists())

    def test_unused_type_can_be_deleted(self):
        fee = SettlementFeeType.objects.create(name='临时类型', sort_order=999)
        response = self._as(self.admin).delete(f'/api/fee-types/{fee.id}/')
        self.assertEqual(response.status_code, 204)
        self.assertFalse(SettlementFeeType.objects.filter(id=fee.id).exists())

    def test_options_endpoint_only_returns_active(self):
        fee = self._fee('场地费')
        fee.is_active = False
        fee.save(update_fields=['is_active'])

        response = self._as(self.admin).get('/api/meta/settlement-fee-types/')
        self.assertEqual(response.status_code, 200)
        items = response.data['fee_types']
        names = [item['name'] for item in items]
        self.assertNotIn('场地费', names)
        self.assertIn('电费', names)
        # 表单要用 id 提交
        self.assertTrue(all('id' in item for item in items))


class InvestmentTypeTests(FeeTypeBaseTests):
    """投入类型与结算费用类型共用字典，靠 scope 隔离"""

    def _investment_payload(self, type_id, amount=1000):
        return {
            'project_id': 'FT1',
            'investment_type': type_id,
            'amount': amount,
            'paid_date': '2026-03-01',
        }

    def test_options_split_by_scope(self):
        client = self._as(self.admin)
        settlement = client.get('/api/meta/settlement-fee-types/').data['fee_types']
        investment = client.get('/api/meta/settlement-fee-types/?scope=investment').data['fee_types']

        self.assertEqual([x['name'] for x in settlement], ['电费', '服务费', '场地费', '押金'])
        self.assertEqual([x['name'] for x in investment], ['施工费', '资源费'])

    def test_investment_rejects_unknown_type(self):
        """不存在的类型 id 要报「类型不存在」并指路到费用类型页"""
        response = self._as(self.admin).post(
            '/api/car-investments/', {
                'project_id': 'FT1', 'investment_type': 999999, 'amount': 100,
            },
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('费用类型', str(response.data))

    def test_investment_blocked_without_types(self):
        """类型表被清空时，报错要说清「还没有可用的投入类型」"""
        SettlementFeeType.objects.filter(scope='investment').delete()
        response = self._as(self.admin).post(
            '/api/car-investments/', {
                'project_id': 'FT1', 'investment_type': 1, 'amount': 100,
            },
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('还没有可用的投入类型', str(response.data))

    def test_investment_rejects_settlement_type(self):
        """结算类型不能用在投入上，否则两个下拉会串台"""
        response = self._as(self.admin).post(
            '/api/car-investments/', self._investment_payload(self._fee('电费').id),
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('investment_type', response.data)

    def test_investment_uses_dict_and_returns_name(self):
        fee = self._fee('施工费', 'investment')
        response = self._as(self.admin).post(
            '/api/car-investments/', self._investment_payload(fee.id), format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['investment_type'], fee.id)
        self.assertEqual(response.data['investment_type_name'], '施工费')

    def test_rename_investment_type_applies_to_records(self):
        fee = self._fee('施工费', 'investment')
        investment = CarProjectInvestment.objects.create(
            project_id='FT1', investment_type=fee, amount=1000,
        )

        response = self._as(self.admin).patch(
            f'/api/fee-types/{fee.id}/', {'name': '施工费（含改造）'}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)

        response = self._as(self.admin).get(f'/api/car-investments/{investment.id}/')
        self.assertEqual(response.data['investment_type_name'], '施工费（含改造）')

    def test_type_used_by_investment_cannot_be_deleted(self):
        fee = self._fee('资源费', 'investment')
        CarProjectInvestment.objects.create(
            project_id='FT1', investment_type=fee, amount=500,
        )
        response = self._as(self.admin).delete(f'/api/fee-types/{fee.id}/')
        self.assertEqual(response.status_code, 400)
        self.assertIn('已被', str(response.data))

    def test_scope_cannot_be_changed(self):
        fee = self._fee('施工费', 'investment')
        response = self._as(self.admin).patch(
            f'/api/fee-types/{fee.id}/', {'scope': 'settlement'}, format='json',
        )
        self.assertEqual(response.status_code, 400)
        fee.refresh_from_db()
        self.assertEqual(fee.scope, 'investment')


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
        self.assertEqual(response.data['count'], 6)  # 结算 4 项 + 投入 2 项
