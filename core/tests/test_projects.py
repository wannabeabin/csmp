"""项目主数据的接口行为测试"""
import json

from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from core.models import CarProject, CarContract, OperationLog


class ProjectApiTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('proj_admin', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(self.user)

    def _create(self, **kwargs):
        payload = {'project_name': '阳光小区'}
        payload.update(kwargs)
        return self.client.post('/api/car-projects/', payload, format='json')

    def test_create_project_parses_platform_time(self):
        r = self._create(project_id='P001', city='杭州', built_at='2023-12-09 09:38:47')
        self.assertEqual(r.status_code, 201)
        # 平台给的是北京时间裸字符串，入库后应按 Asia/Shanghai 带时区
        self.assertIn('2023-12-09T09:38:47', r.data['built_at'])
        self.assertEqual(r.data['platform_tag'], '未设置')
        self.assertEqual(r.data['cooperation_mode'], '未设置')
        self.assertEqual(r.data['status'], '运营中')

    def test_create_project_with_platform_attributes(self):
        r = self._create(
            project_id='P010',
            wechat_public='66物联',
            operating_company='广州帝兴科技有限公司',
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data['wechat_public'], '66物联')
        self.assertEqual(r.data['operating_company'], '广州帝兴科技有限公司')

    def test_duplicate_project_id_rejected(self):
        CarProject.objects.create(project_id='P001', project_name='A')
        r = self._create(project_id='P001', project_name='B')
        self.assertEqual(r.status_code, 400)
        self.assertIn('project_id', r.data)

    def test_blank_project_id_rejected(self):
        """小区ID 是业务主键，必填且不能为空串

        合同/结算/投入/文件全靠 project_id 关联项目，允许为空会造出
        永远挂不上业务数据的孤立项目。
        """
        r = self._create(project_id='', project_name='A')
        self.assertEqual(r.status_code, 400)
        self.assertIn('project_id', r.data)
        self.assertFalse(CarProject.objects.filter(project_name='A').exists())

    def test_cannot_archive_project_with_active_contracts(self):
        """栈式退出：名下有进行中的合同，项目不能撤场"""
        r = self._create(project_id='PA1', project_name='待撤场小区')
        pid = r.data['id']
        CarContract.objects.create(project_id='PA1', contract_code='HT-PA1')

        r = self.client.patch(
            f'/api/car-projects/{pid}/',
            {'status': '已撤场', 'end_at': '2024-06-01 00:00:00'},
            format='json',
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn('进行中的合同', str(r.data))
        self.assertIn('HT-PA1', str(r.data))
        # 状态不能被改掉
        self.assertEqual(CarProject.objects.get(id=pid).status, '运营中')

    def test_can_archive_project_after_terminating_contracts(self):
        r = self._create(project_id='PA2', project_name='可撤场小区')
        pid = r.data['id']
        CarContract.objects.create(
            project_id='PA2', contract_code='HT-PA2', status='已终止',
        )

        r = self.client.patch(
            f'/api/car-projects/{pid}/',
            {'status': '已撤场', 'end_at': '2024-06-01 00:00:00'},
            format='json',
        )
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['status'], '已撤场')

    def test_can_archive_project_without_contracts(self):
        r = self._create(project_id='PA3', project_name='无合同小区')
        pid = r.data['id']
        r = self.client.patch(
            f'/api/car-projects/{pid}/',
            {'status': '已撤场', 'end_at': '2024-06-01 00:00:00'},
            format='json',
        )
        self.assertEqual(r.status_code, 200, r.data)

    def test_archive_without_end_date_rejected(self):
        """「已撤场」必须带撤场时间，否则报表无法按月份统计退出"""
        r = self._create(project_id='PA4', project_name='缺撤场时间小区')
        pid = r.data['id']
        r = self.client.patch(f'/api/car-projects/{pid}/', {'status': '已撤场'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('end_at', r.data)
        self.assertEqual(CarProject.objects.get(id=pid).status, '运营中')

    def test_unset_fields_roundtrip(self):
        r = self._create(project_id='P002', platform_tag='未设置', cooperation_mode='自营')
        self.assertEqual(r.status_code, 201)
        self.assertIsNone(CarProject.objects.get(pk=r.data['id']).platform_tag)
        self.assertEqual(r.data['platform_tag'], '未设置')
        self.assertEqual(r.data['cooperation_mode'], '自营')

    def test_end_before_built_rejected(self):
        r = self._create(
            project_id='P003',
            built_at='2024-01-01 00:00:00',
            end_at='2023-01-01 00:00:00',
        )
        self.assertEqual(r.status_code, 400)

    def test_delete_referenced_project_blocked(self):
        CarProject.objects.create(project_id='P900', project_name='被引用')
        CarContract.objects.create(project_id='P900', contract_code='HT-1')
        project = CarProject.objects.get(project_id='P900')

        r = self.client.delete(f'/api/car-projects/{project.id}/')
        self.assertEqual(r.status_code, 400)
        self.assertTrue(CarProject.objects.filter(pk=project.id).exists())

    def test_delete_unreferenced_project(self):
        project = CarProject.objects.create(project_id='P901', project_name='待删除')
        r = self.client.delete(f'/api/car-projects/{project.id}/')
        self.assertEqual(r.status_code, 204)
        self.assertFalse(CarProject.objects.filter(pk=project.id).exists())

    def test_options_only_returns_active(self):
        CarProject.objects.create(project_id='P1', project_name='启用项目')
        CarProject.objects.create(project_id='P2', project_name='停用项目', is_active=False)

        r = self.client.get('/api/car-projects/options/')
        self.assertEqual(r.status_code, 200)
        ids = [item['project_id'] for item in r.data]
        self.assertEqual(ids, ['P1'])


    def test_project_id_cannot_be_changed(self):
        """小区ID是业务主键，改了会让合同/结算/投入/文件整体悬空"""
        project = CarProject.objects.create(project_id='P100', project_name='锁定小区')
        r = self.client.put(
            f'/api/car-projects/{project.id}/',
            {'project_id': 'P101', 'project_name': '锁定小区'},
            format='json',
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn('project_id', r.data)
        self.assertIn('创建后不可修改', str(r.data))

        project.refresh_from_db()
        self.assertEqual(project.project_id, 'P100')

    def test_project_id_cannot_be_patched(self):
        project = CarProject.objects.create(project_id='P110', project_name='锁定小区')
        r = self.client.patch(
            f'/api/car-projects/{project.id}/', {'project_id': 'P111'}, format='json',
        )
        self.assertEqual(r.status_code, 400)
        project.refresh_from_db()
        self.assertEqual(project.project_id, 'P110')

    def test_other_fields_still_editable(self):
        """锁的只是编号，名称、状态、地址照常能改"""
        project = CarProject.objects.create(project_id='P120', project_name='旧名字')
        r = self.client.put(
            f'/api/car-projects/{project.id}/',
            {'project_id': 'P120', 'project_name': '新名字', 'city': '昆明'},
            format='json',
        )
        self.assertEqual(r.status_code, 200, r.data)
        project.refresh_from_db()
        self.assertEqual(project.project_name, '新名字')
        self.assertEqual(project.city, '昆明')

    def test_project_id_still_settable_on_create(self):
        r = self._create(project_id='P130', project_name='新建小区')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['project_id'], 'P130')


class LogMetaTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('log_admin', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(self.user)

    def test_log_table_options_include_projects(self):
        r = self.client.get('/api/meta/log-tables/')
        self.assertEqual(r.status_code, 200)
        values = [item['value'] for item in r.data]
        self.assertIn('car_projects', values)
        self.assertIn('bike_projects', values)
        self.assertIn('car_project_investments', values)
        self.assertEqual(len(values), len(OperationLog.TABLE_CHOICES))

    def test_update_log_records_project_id(self):
        CarProject.objects.create(project_id='L001', project_name='日志小区A')
        CarProject.objects.create(project_id='L002', project_name='日志小区B')
        contract = CarContract.objects.create(project_id='L001', contract_code='HT-LOG')

        r = self.client.patch(
            f'/api/car-contracts/{contract.id}/', {'project_id': 'L002'}, format='json',
        )
        self.assertEqual(r.status_code, 200)

        log = OperationLog.objects.filter(
            table_name='car_contracts', record_id=contract.id, action='update',
        ).first()
        self.assertIsNotNone(log)
        changes = json.loads(log.changes)
        self.assertEqual(changes['project_id']['new'], 'L002')

