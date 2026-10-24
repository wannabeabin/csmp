"""受控改号命令：项目编号与全部业务引用一次改到位"""
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from core.models import (
    BikeProject,
    BusinessType,
    CarContract,
    CarProject,
    CarProjectFile,
    CarProjectInvestment,
    CarSettlement,
    OperationLog,
)


class RenameProjectTests(TestCase):
    def setUp(self):
        self.project = CarProject.objects.create(
            project_id='P0010', project_name='误录小区',
        )
        self.settlement_type = BusinessType.objects.get(
            name='电费', scope='settlement',
        )
        self.investment_type = BusinessType.objects.get(
            name='施工费', scope='investment',
        )
        self.file_type = BusinessType.objects.get(scope='project_file')

        CarContract.objects.create(project=self.project, contract_code='HT-1')
        CarContract.objects.create(project=self.project, contract_code='HT-2')
        CarSettlement.objects.create(
            project=self.project, fee_type=self.settlement_type,
            period_start='2026-01-01', period_end='2026-01-31',
        )
        CarProjectInvestment.objects.create(
            project=self.project, investment_type=self.investment_type, amount=100,
        )
        CarProjectFile.objects.create(
            project=self.project, file_type=self.file_type, title='产权证',
        )

    def _run(self, *args, **kwargs):
        out = StringIO()
        call_command('rename_project', *args, stdout=out, **kwargs)
        return out.getvalue()

    def test_renames_project_and_all_references(self):
        output = self._run('P0010', 'P010', line='car')
        self.assertIn('合计', output)
        self.assertIn('5', output)

        self.assertTrue(CarProject.objects.filter(project_id='P010').exists())
        self.assertFalse(CarProject.objects.filter(project_id='P0010').exists())
        self.assertEqual(CarContract.objects.filter(project_id='P010').count(), 2)
        self.assertEqual(CarSettlement.objects.filter(project_id='P010').count(), 1)
        self.assertEqual(CarProjectInvestment.objects.filter(project_id='P010').count(), 1)
        self.assertEqual(CarProjectFile.objects.filter(project_id='P010').count(), 1)

        # 关联仍然读得到小区名，说明没有改漏
        self.assertEqual(CarProjectFile.objects.get().project_name, '误录小区')

    def test_other_line_untouched(self):
        """两条业务线号段独立，同号项目不能被牵连"""
        BikeProject.objects.create(project_id='P0010', project_name='单车同名小区')
        self._run('P0010', 'P010', line='car')
        self.assertTrue(BikeProject.objects.filter(project_id='P0010').exists())

    def test_dry_run_writes_nothing(self):
        self._run('P0010', 'P010', line='car', dry_run=True)
        self.assertTrue(CarProject.objects.filter(project_id='P0010').exists())
        self.assertEqual(CarContract.objects.filter(project_id='P0010').count(), 2)
        self.assertFalse(OperationLog.objects.exists())

    def test_rejects_missing_source(self):
        with self.assertRaises(CommandError):
            self._run('NOT-EXIST', 'P010', line='car')

    def test_rejects_existing_target(self):
        CarProject.objects.create(project_id='P010', project_name='已存在')
        with self.assertRaises(CommandError):
            self._run('P0010', 'P010', line='car')

    def test_rejects_same_id(self):
        with self.assertRaises(CommandError):
            self._run('P0010', 'P0010', line='car')

    def test_writes_audit_log(self):
        self._run('P0010', 'P010', line='car')
        log = OperationLog.objects.get(table_name='car_projects')
        self.assertEqual(log.username, '命令行')
        self.assertIn('P0010', log.record_desc)
        self.assertIn('P010', log.changes)
