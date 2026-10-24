"""收付信息：账户快照与「一单一次收付」约束

结算与投入的收款方/支付方账户在保存时固化，往来单位后续改账户
不影响历史单据；一张单据只能记录一笔收付，收付双方不能同时填。
"""
from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from core.models import (
    BusinessPartner,
    CarProject,
    CarProjectInvestment,
    CarSettlement,
    SettlementFeeType,
)


class PartnerSnapshotBaseTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            'snap_admin', 'a@a.com', 'Passw0rd!x',
        )
        self.client.force_authenticate(self.admin)
        CarProject.objects.create(project_id='SP1', project_name='快照测试')
        self.fee = SettlementFeeType.objects.get(name='电费', scope='settlement')
        self.investment_type = SettlementFeeType.objects.get(
            name='施工费', scope='investment',
        )
        self.payee = BusinessPartner.objects.create(
            name='甲公司', bank_name='工商银行', bank_account='6222001111',
        )
        self.payer = BusinessPartner.objects.create(
            name='乙公司', bank_name='建设银行', bank_account='6227002222',
        )

    def _settlement_payload(self, **extra):
        payload = {
            'project_id': 'SP1',
            'period_start': '2026-01-01',
            'period_end': '2026-01-31',
            'fee_type': self.fee.id,
            'amount': 100,
        }
        payload.update(extra)
        return payload


class SettlementSnapshotTests(PartnerSnapshotBaseTests):
    def test_snapshot_written_on_create(self):
        response = self.client.post(
            '/api/car-settlements/',
            self._settlement_payload(payee_partner=self.payee.id),
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['payee_bank_name'], '工商银行')
        self.assertEqual(response.data['payee_bank_account'], '6222001111')

    def test_partner_account_change_does_not_affect_history(self):
        created = self.client.post(
            '/api/car-settlements/',
            self._settlement_payload(payee_partner=self.payee.id),
            format='json',
        )
        sid = created.data['id']

        self.payee.bank_account = '9999999999'
        self.payee.bank_name = '工商银行（新）'
        self.payee.save(update_fields=['bank_account', 'bank_name'])

        response = self.client.get(f'/api/car-settlements/{sid}/')
        self.assertEqual(response.data['payee_bank_name'], '工商银行')
        self.assertEqual(response.data['payee_bank_account'], '6222001111')

    def test_edit_without_changing_partner_keeps_snapshot(self):
        created = self.client.post(
            '/api/car-settlements/',
            self._settlement_payload(payee_partner=self.payee.id),
            format='json',
        )
        sid = created.data['id']

        self.payee.bank_account = '8888888888'
        self.payee.save(update_fields=['bank_account'])

        response = self.client.put(
            f'/api/car-settlements/{sid}/',
            self._settlement_payload(payee_partner=self.payee.id, remark='改备注'),
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['payee_bank_account'], '6222001111')

    def test_changing_partner_refreshes_snapshot(self):
        created = self.client.post(
            '/api/car-settlements/',
            self._settlement_payload(payee_partner=self.payee.id),
            format='json',
        )
        sid = created.data['id']

        response = self.client.put(
            f'/api/car-settlements/{sid}/',
            self._settlement_payload(payee_partner=self.payer.id),
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['payee_bank_name'], '建设银行')
        self.assertEqual(response.data['payee_bank_account'], '6227002222')

    def test_payee_and_payer_cannot_coexist(self):
        response = self.client.post(
            '/api/car-settlements/',
            self._settlement_payload(
                payee_partner=self.payee.id, payer_partner=self.payer.id,
            ),
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('不能同时选择', str(response.data))
        self.assertFalse(CarSettlement.objects.exists())

    def test_payer_only_is_allowed(self):
        response = self.client.post(
            '/api/car-settlements/',
            self._settlement_payload(payer_partner=self.payer.id),
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIsNone(response.data['payee_bank_account'])
        self.assertEqual(response.data['payer_bank_account'], '6227002222')

    def test_clearing_partner_clears_snapshot(self):
        created = self.client.post(
            '/api/car-settlements/',
            self._settlement_payload(payee_partner=self.payee.id),
            format='json',
        )
        sid = created.data['id']

        response = self.client.put(
            f'/api/car-settlements/{sid}/',
            self._settlement_payload(payee_partner=None),
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(response.data['payee_bank_name'])
        self.assertIsNone(response.data['payee_bank_account'])


class InvestmentSnapshotTests(PartnerSnapshotBaseTests):
    def test_investment_snapshot_and_exclusive_partner(self):
        payload = {
            'project_id': 'SP1',
            'investment_type': self.investment_type.id,
            'amount': 5000,
            'payee_partner': self.payee.id,
        }
        response = self.client.post('/api/car-investments/', payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['payee_bank_account'], '6222001111')

        response = self.client.post(
            '/api/car-investments/',
            dict(payload, payer_partner=self.payer.id),
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('不能同时选择', str(response.data))
        self.assertEqual(CarProjectInvestment.objects.count(), 1)
