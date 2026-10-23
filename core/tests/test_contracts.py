"""合同、结算与项目关联的接口行为测试"""
import json

from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from core.models import (
    CarProject, CarContract, CarSettlement, CarProjectInvestment,
    OperationLog, SettlementFeeType,
)

def _fee(name='电费', scope='settlement'):
    """费用类型与投入类型都从字典取，scope 区分适用范围"""
    obj, _ = SettlementFeeType.objects.get_or_create(
        name=name, scope=scope, defaults={'sort_order': 900},
    )
    return obj



class ContractApiTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('contract_admin', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(self.user)
        self.project = CarProject.objects.create(
            project_id='P100', project_name='钱江花园', city='杭州',
        )

    def test_contract_requires_existing_project(self):
        r = self.client.post(
            '/api/car-contracts/',
            {'project_id': 'NOT_EXIST', 'contract_code': 'HT-001'},
            format='json',
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn('project_id', r.data)

    def test_contract_returns_flattened_project_fields(self):
        r = self.client.post(
            '/api/car-contracts/',
            {'project_id': 'P100', 'contract_code': 'HT-002'},
            format='json',
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data['project_name'], '钱江花园')
        self.assertEqual(r.data['city'], '杭州')
        self.assertEqual(r.data['status'], '进行中')

    def test_contract_reads_wechat_public_from_project(self):
        CarProject.objects.filter(project_id='P100').update(wechat_public='66物联')
        r = self.client.post(
            '/api/car-contracts/',
            {'project_id': 'P100', 'contract_code': 'HT-WX'},
            format='json',
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data['wechat_public'], '66物联')

    def test_invalid_status_rejected(self):
        """状态只接受「进行中 / 已终止」，其他值一律拒绝"""
        r = self.client.post(
            '/api/car-contracts/',
            {'project_id': 'P100', 'contract_code': 'HT-003', 'status': '已到期'},
            format='json',
        )
        self.assertEqual(r.status_code, 400)

    def test_end_date_before_start_date_rejected(self):
        r = self.client.post(
            '/api/car-contracts/',
            {
                'project_id': 'P100',
                'contract_code': 'HT-004',
                'start_date': '2025-01-01',
                'end_date': '2024-01-01',
            },
            format='json',
        )
        self.assertEqual(r.status_code, 400)

    def test_archived_project_rejects_new_contract(self):
        """已撤场项目不再接受新合同"""
        self.project.status = '已撤场'
        self.project.save(update_fields=['status'])

        r = self.client.post(
            '/api/car-contracts/',
            {'project_id': 'P100', 'contract_code': 'HT-ARC-1'},
            format='json',
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn('已撤场', str(r.data))
        self.assertFalse(CarContract.objects.filter(contract_code='HT-ARC-1').exists())

    def test_archived_project_allows_editing_existing_contract(self):
        """撤场后仍要把存续合同置为已终止，编辑不能被拦"""
        r = self.client.post(
            '/api/car-contracts/',
            {'project_id': 'P100', 'contract_code': 'HT-ARC-2'},
            format='json',
        )
        cid = r.data['id']
        self.project.status = '已撤场'
        self.project.save(update_fields=['status'])

        r = self.client.patch(
            f'/api/car-contracts/{cid}/', {'status': '已终止'}, format='json',
        )
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['status'], '已终止')

    def test_archived_project_rejected_in_batch_create(self):
        """批量新增与单条新增同口径，不能成为绕过入口"""
        self.project.status = '已撤场'
        self.project.save(update_fields=['status'])

        # 批量新增只接受 multipart（要与合同文件一起提交）
        r = self.client.post('/api/car-contracts/batch-create/', {
            'project_ids': json.dumps(['P100']),
            'contract_code': 'HT-ARC-3',
        }, format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertIn('已撤场', str(r.data))

    def test_cannot_reopen_contract_in_archived_project(self):
        """项目已撤场是终态，合同不能从「已终止」恢复为「进行中」"""
        r = self.client.post(
            '/api/car-contracts/',
            {'project_id': 'P100', 'contract_code': 'HT-RE-1'},
            format='json',
        )
        cid = r.data['id']
        self.client.patch(f'/api/car-contracts/{cid}/', {'status': '已终止'}, format='json')
        self.project.status = '已撤场'
        self.project.save(update_fields=['status'])

        r = self.client.patch(
            f'/api/car-contracts/{cid}/', {'status': '进行中'}, format='json',
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn('已撤场', str(r.data))
        self.assertEqual(CarContract.objects.get(id=cid).status, '已终止')

    def test_batch_update_cannot_reopen_contract_in_archived_project(self):
        """批量更新不能成为绕过栈式约束的入口"""
        self.client.post(
            '/api/car-contracts/',
            {'project_id': 'P100', 'contract_code': 'HT-RE-2', 'status': '已终止'},
            format='json',
        )
        self.project.status = '已撤场'
        self.project.save(update_fields=['status'])

        r = self.client.put('/api/car-contracts/batch-update/', {
            'contract_code': 'HT-RE-2',
            'update_all': True,
            'data': {'status': '进行中'},
        }, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('已撤场', str(r.data))

    def test_batch_create_dedupes_projects(self):
        p2 = CarProject.objects.create(project_id='P101', project_name='西溪里')
        r = self.client.post(
            '/api/car-contracts/batch-create/',
            {
                'contract_code': 'HT-BATCH',
                'project_ids': json.dumps(['P100', 'P100', 'P101']),
            },
            format='multipart',
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data['count'], 2)
        self.assertEqual(
            CarContract.objects.filter(contract_code='HT-BATCH').count(), 2,
        )
        self.assertTrue(p2.project_id)

    def test_batch_create_rejects_unknown_project(self):
        r = self.client.post(
            '/api/car-contracts/batch-create/',
            {
                'contract_code': 'HT-BATCH2',
                'project_ids': json.dumps(['P100', 'MISSING']),
            },
            format='multipart',
        )
        self.assertEqual(r.status_code, 400)
        self.assertFalse(CarContract.objects.filter(contract_code='HT-BATCH2').exists())

    def test_batch_update_accepts_project_id(self):
        CarContract.objects.create(project_id='P100', contract_code='HT-B5')
        new_project = CarProject.objects.create(project_id='P102', project_name='新项目')

        r = self.client.put(
            '/api/car-contracts/batch-update/',
            {
                'contract_code': 'HT-B5',
                'update_all': True,
                'data': {'project_id': 'P102'},
            },
            format='json',
        )
        self.assertEqual(r.status_code, 200)
        contract = CarContract.objects.get(contract_code='HT-B5')
        self.assertEqual(contract.project_id, new_project.project_id)

    def test_batch_update_rejects_unknown_project(self):
        CarContract.objects.create(project_id='P100', contract_code='HT-B6')
        r = self.client.put(
            '/api/car-contracts/batch-update/',
            {'contract_code': 'HT-B6', 'data': {'project_id': 'NOPE'}},
            format='json',
        )
        self.assertEqual(r.status_code, 400)


class SettlementApiTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('settle_admin', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(self.user)
        CarProject.objects.create(project_id='P200', project_name='结算小区')

    def _payload(self, **kwargs):
        payload = {
            'project_id': 'P200',
            'period_start': '2024-01-01',
            'period_end': '2024-01-31',
            'fee_type': _fee().id,
            'amount': '100.00',
        }
        payload.update(kwargs)
        return payload

    def test_create_settlement(self):
        r = self.client.post('/api/car-settlements/', self._payload(), format='json')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data['project_name'], '结算小区')
        self.assertIsNotNone(r.data['created_by'])

    def test_negative_amount_rejected(self):
        r = self.client.post(
            '/api/car-settlements/', self._payload(amount='-1'), format='json',
        )
        self.assertEqual(r.status_code, 400)

    def test_period_end_before_start_rejected(self):
        r = self.client.post(
            '/api/car-settlements/',
            self._payload(period_start='2024-02-01', period_end='2024-01-01'),
            format='json',
        )
        self.assertEqual(r.status_code, 400)

    def test_unknown_project_rejected(self):
        r = self.client.post(
            '/api/car-settlements/', self._payload(project_id='NOPE'), format='json',
        )
        self.assertEqual(r.status_code, 400)

    def test_search_by_project_name(self):
        CarSettlement.objects.create(
            project_id='P200', period_start='2024-01-01', period_end='2024-01-31',
            fee_type=_fee(), amount='10.00',
        )
        r = self.client.get('/api/car-settlements/?search=结算小区')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['count'], 1)


class ContractDeleteGuardTests(APITestCase):
    """合同被结算或投入引用时不允许删除，避免 contract_id 悬空"""

    def setUp(self):
        self.user = User.objects.create_superuser('cdg_admin', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(self.user)
        CarProject.objects.create(project_id='CDG1', project_name='删除保护小区')
        self.contract = CarContract.objects.create(
            project_id='CDG1', contract_code='CDG-HT1',
        )

    def test_delete_blocked_by_settlement(self):
        CarSettlement.objects.create(
            project_id='CDG1', contract_id=self.contract.id,
            period_start='2026-01-01', period_end='2026-01-31',
            fee_type=_fee(), amount='100.00',
        )

        r = self.client.delete(f'/api/car-contracts/{self.contract.id}/')
        self.assertEqual(r.status_code, 400)
        self.assertIn('结算', str(r.data))
        self.assertTrue(CarContract.objects.filter(id=self.contract.id).exists())

    def test_delete_blocked_by_investment(self):
        CarProjectInvestment.objects.create(
            project_id='CDG1', contract_id=self.contract.id,
            investment_type=_fee('设备采购', 'investment'), amount='5000.00',
            paid_date='2026-01-01',
        )

        r = self.client.delete(f'/api/car-contracts/{self.contract.id}/')
        self.assertEqual(r.status_code, 400)
        self.assertTrue(CarContract.objects.filter(id=self.contract.id).exists())

    def test_delete_allowed_without_references(self):
        r = self.client.delete(f'/api/car-contracts/{self.contract.id}/')
        self.assertEqual(r.status_code, 204)
        self.assertFalse(CarContract.objects.filter(id=self.contract.id).exists())

    def test_failed_delete_does_not_write_log(self):
        """引用检查在写审计之前，失败时不应留下「已删除」的假日志"""
        CarSettlement.objects.create(
            project_id='CDG1', contract_id=self.contract.id,
            period_start='2026-01-01', period_end='2026-01-31',
            fee_type=_fee(), amount='100.00',
        )

        self.client.delete(f'/api/car-contracts/{self.contract.id}/')
        self.assertFalse(
            OperationLog.objects.filter(
                table_name='car_contracts', record_id=self.contract.id, action='delete',
            ).exists()
        )
