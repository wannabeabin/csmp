"""回归测试：覆盖本轮修复的越权、口径与导入导出问题

每一项都对应一个曾经可复现的缺陷，改回旧实现会让对应用例失败。
"""
import io

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook
from rest_framework.test import APITestCase

from core.models import (
    BusinessPartner,
    CarContract,
    CarProject,
    CarSettlement,
    OperationLog,
    Role,
    SettlementFeeType,
    UserProfile,
)

def _fee(name='电费', scope='settlement'):
    """费用类型与投入类型都从字典取，scope 区分适用范围"""
    obj, _ = SettlementFeeType.objects.get_or_create(
        name=name, scope=scope, defaults={'sort_order': 900},
    )
    return obj



class FixBaseTests(APITestCase):
    def _user(self, username, department=None):
        user = User.objects.create_user(username, password='Passw0rd!x')
        UserProfile.objects.create(user=user, department=department)
        return user

    def _role(self, code, permissions):
        return Role.objects.create(code=code, name=code, permissions=permissions)

    def _assign(self, user, role):
        profile = user.profile
        profile.roles.set([role])
        profile.rbac_enabled = True
        profile.save()
        return user

    def _as(self, user):
        self.client.force_authenticate(user=user)
        return self.client


class ScopeCrossModuleTests(FixBaseTests):
    """业务表范围必须用本模块的配置，不能被项目模块的权限带偏"""

    def setUp(self):
        self.mine = self._user('fix_mine')
        self.other = self._user('fix_other')
        CarProject.objects.create(project_id='F1', project_name='我的', owner=self.mine)
        CarProject.objects.create(project_id='F2', project_name='别人的', owner=self.other)
        CarContract.objects.create(project_id='F1', contract_code='F-A')
        CarContract.objects.create(project_id='F2', contract_code='F-B')

    def test_own_scope_does_not_leak_when_project_is_all(self):
        """合同配「本人」、项目配「全部」时，不能看到别人的合同"""
        role = self._role('fix_r1', {
            'car_contracts.view': 'own',
            'car_projects.view': 'all',
        })
        self._assign(self.mine, role)
        response = self._as(self.mine).get('/api/car-contracts/')
        self.assertEqual(response.status_code, 200)
        codes = [row['contract_code'] for row in response.data['results']]
        self.assertEqual(codes, ['F-A'])

    def test_update_own_scope_allows_own_project(self):
        """合同配「本人」、项目只有查看权限时，仍应能改自己项目的合同"""
        role = self._role('fix_r2', {
            'car_contracts.view': 'own',
            'car_contracts.update': 'own',
            'car_projects.view': 'own',
        })
        self._assign(self.mine, role)
        contract = CarContract.objects.get(contract_code='F-A')
        response = self._as(self.mine).patch(
            f'/api/car-contracts/{contract.id}/', {'remark': '改成自己的'}, format='json',
        )
        self.assertEqual(response.status_code, 200)
        contract.refresh_from_db()
        self.assertEqual(contract.remark, '改成自己的')

    def test_batch_update_cannot_touch_out_of_scope_rows(self):
        """批量更新必须基于裁剪后的查询集，不能按编号改掉别人的合同"""
        CarContract.objects.create(project_id='F2', contract_code='F-SAME')
        CarContract.objects.create(project_id='F1', contract_code='F-SAME')
        role = self._role('fix_r3', {
            'car_contracts.view': 'all',
            'car_contracts.update': 'own',
            'car_projects.view': 'all',
        })
        self._assign(self.mine, role)

        response = self._as(self.mine).put('/api/car-contracts/batch-update/', {
            'contract_code': 'F-SAME',
            'update_all': True,
            'data': {'remark': '批量改'},
        }, format='json')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['updated_count'], 1)
        outside = CarContract.objects.get(project_id='F2', contract_code='F-SAME')
        self.assertIsNone(outside.remark)


class PartnerDropdownTests(FixBaseTests):
    """往来单位下拉不能泄露银行账号，也不能绕过模块权限"""

    def setUp(self):
        BusinessPartner.objects.create(
            name='某公司', bank_name='工商银行', bank_account='6222001234567890',
        )

    def test_active_without_permission_returns_empty(self):
        user = self._user('fix_misc')
        self._assign(user, self._role('fix_r4', {'misc.view': 'all'}))
        response = self._as(user).get('/api/business-partners/active/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_active_includes_bank_info_for_viewers(self):
        """有 partners.view 的用户需要带出账号（结算表单自动填充）"""
        user = self._user('fix_partner')
        self._assign(user, self._role('fix_r5', {'partners.view': 'all'}))
        response = self._as(user).get('/api/business-partners/active/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['bank_account'], '6222001234567890')

    def test_active_hides_bank_info_without_partner_permission(self):
        """只给结算权限、没有往来单位权限时不能拿到银行账号"""
        user = self._user('fix_settle_only')
        self._assign(user, self._role('fix_r5b', {
            'car_settlements.view': 'all',
            'partners.view': 'none',
        }))
        # partners.view 显式为 none 时下拉应为空
        response = self._as(user).get('/api/business-partners/active/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_list_requires_view_permission(self):
        user = self._user('fix_nopartner')
        self._assign(user, self._role('fix_r6', {'misc.view': 'all'}))
        response = self._as(user).get('/api/business-partners/')
        self.assertEqual(response.status_code, 403)


class PartnerMasterDataTests(FixBaseTests):
    """往来单位：不可删除、公司名+账号唯一、停用不可被新单引用"""

    def setUp(self):
        self.admin = User.objects.create_superuser(
            'fix_bp_admin', 'a@a.com', 'Passw0rd!x',
        )
        CarProject.objects.create(project_id='BPX', project_name='往来测试')

    def _post_partner(self, **payload):
        return self._as(self.admin).post(
            '/api/business-partners/', payload, format='json',
        )

    def _settlement_payload(self, partner_id, **extra):
        payload = {
            'project_id': 'BPX',
            'period_start': '2026-01-01',
            'period_end': '2026-01-31',
            'fee_type': _fee().id,
            'amount': 100,
            'payee_partner': partner_id,
        }
        payload.update(extra)
        return payload

    def test_delete_is_forbidden(self):
        """往来单位只允许停用：删除会把历史单据的收付方清空"""
        partner = BusinessPartner.objects.create(
            name='不可删公司', bank_account='6222001',
        )
        response = self._as(self.admin).delete(
            f'/api/business-partners/{partner.id}/',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('不允许删除', str(response.data))
        self.assertTrue(BusinessPartner.objects.filter(id=partner.id).exists())

    def test_same_name_different_account_allowed(self):
        """同一公司可以有多个账户"""
        first = self._post_partner(name='某某物业', bank_account='6222001')
        second = self._post_partner(name='某某物业', bank_account='6222002')
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(second.status_code, 201, second.data)

    def test_same_name_same_account_rejected(self):
        self._post_partner(name='某某物业', bank_account='6222001')
        response = self._post_partner(name='某某物业', bank_account='6222001')
        self.assertEqual(response.status_code, 400)
        self.assertIn('同一公司下该账号已存在', str(response.data))

    def test_same_name_without_account_rejected(self):
        """都不填账号时无法区分，只允许一条"""
        self._post_partner(name='无账号公司')
        response = self._post_partner(name='无账号公司')
        self.assertEqual(response.status_code, 400)

    def test_inactive_partner_rejected_in_new_settlement(self):
        partner = BusinessPartner.objects.create(name='已停用公司', is_active=False)
        response = self._as(self.admin).post(
            '/api/car-settlements/', self._settlement_payload(partner.id),
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('已停用', str(response.data))

    def test_inactive_partner_kept_on_existing_settlement(self):
        """历史单据仍要能编辑：原单位后来停用，保存不能被拦"""
        partner = BusinessPartner.objects.create(name='先启用后停用')
        created = self._as(self.admin).post(
            '/api/car-settlements/', self._settlement_payload(partner.id),
            format='json',
        )
        self.assertEqual(created.status_code, 201, created.data)

        partner.is_active = False
        partner.save(update_fields=['is_active'])

        response = self._as(self.admin).put(
            f"/api/car-settlements/{created.data['id']}/",
            self._settlement_payload(partner.id, remark='停用后备注'),
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)

    def test_inactive_partner_rejected_in_new_investment(self):
        partner = BusinessPartner.objects.create(name='停用施工方', is_active=False)
        response = self._as(self.admin).post(
            '/api/car-investments/', {
                'project_id': 'BPX',
                'investment_type': _fee('施工费', 'investment').id,
                'amount': 1000,
                'payee_partner': partner.id,
            },
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('已停用', str(response.data))

    def test_export_excludes_removed_columns(self):
        BusinessPartner.objects.create(name='导出公司', bank_account='6222009')
        response = self._as(self.admin).get('/api/business-partners/export-excel/')
        ws = load_workbook(io.BytesIO(response.content)).active
        headers = [cell.value for cell in ws[1]]
        self.assertNotIn('简称', headers)
        self.assertNotIn('账户标签', headers)
        self.assertIn('账号', headers)


class ExportPermissionTests(FixBaseTests):
    """导出是模块级动作，不能用全局开关放行其他业务线"""

    def test_export_denied_without_module_permission(self):
        user = self._user('fix_export')
        self._assign(user, self._role('fix_r7', {
            'car_projects.view': 'all',
            'car_projects.export': 'all',
            'car_contracts.view': 'all',
        }))
        response = self._as(user).get('/api/car-contracts/export/')
        self.assertEqual(response.status_code, 403)


class ProjectDeleteAuditTests(FixBaseTests):
    """删除被引用项目失败时，不能留下「已删除」的假日志"""

    def test_failed_delete_writes_no_log(self):
        user = self._user('fix_del')
        self._assign(user, self._role('fix_r8', {
            'car_projects.view': 'all',
            'car_projects.delete': 'all',
            'car_contracts.view': 'all',
            'car_contracts.create': 'all',
        }))
        project = CarProject.objects.create(project_id='FD1', project_name='被引用')
        CarContract.objects.create(project_id='FD1', contract_code='FD-C')

        response = self._as(user).delete(f'/api/car-projects/{project.id}/')

        self.assertEqual(response.status_code, 400)
        self.assertTrue(CarProject.objects.filter(id=project.id).exists())
        self.assertFalse(
            OperationLog.objects.filter(
                table_name='car_projects', action='delete', record_id=project.id,
            ).exists()
        )


class SettlementListTests(FixBaseTests):
    """结算列表：全量合计 + 周期筛选"""

    def setUp(self):
        self.user = self._user('fix_settle')
        role = self._role('fix_r9', {
            'car_settlements.view': 'all',
            'car_projects.view': 'all',
        })
        self._assign(self.user, role)
        CarProject.objects.create(project_id='FS1', project_name='结算小区')
        for index in range(25):
            CarSettlement.objects.create(
                project_id='FS1',
                period_start=f'2026-01-{(index % 28) + 1:02d}',
                period_end=f'2026-02-{(index % 28) + 1:02d}',
                fee_type=_fee(),
                amount=100,
            )

    def test_summary_covers_all_rows_not_current_page(self):
        response = self._as(self.user).get('/api/car-settlements/?page_size=10')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['results']), 10)
        self.assertEqual(response.data['count'], 25)
        self.assertEqual(response.data['summary']['total_amount'], 2500.0)

    def test_period_filter_narrows_result(self):
        CarSettlement.objects.create(
            project_id='FS1', period_start='2025-01-01', period_end='2025-01-31',
            fee_type=_fee(), amount=999,
        )
        response = self._as(self.user).get(
            '/api/car-settlements/?period_start=2025-01-01&period_end=2025-01-31'
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['summary']['total_amount'], 999.0)


class ProjectImportTests(FixBaseTests):
    """导入：表头行自适应 + 非法金额不再静默归零"""

    HEADERS = [
        '小区ID', '小区名称', '标识', '合作模式', '公众号', '运营公司',
        '省份', '城市', '区县', '详细地址', '状态', '建站时间', '撤场时间', '备注',
    ]

    def _client_with_import(self):
        user = self._user('fix_import')
        self._assign(user, self._role('fix_r10', {
            'car_projects.view': 'all',
            'car_projects.create': 'all',
            'car_projects.update': 'all',
            'car_projects.import': 'all',
        }))
        return user

    def _upload(self, rows):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(self.HEADERS)
        for row in rows:
            sheet.append(row)
        buffer = io.BytesIO()
        workbook.save(buffer)
        buffer.seek(0)
        return SimpleUploadedFile(
            'data.xlsx', buffer.read(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

    def test_single_header_row_is_imported(self):
        """用户删掉第 2 行「*必填」后，数据不能被整段跳过"""
        user = self._client_with_import()
        payload = ['9001', '自建表小区', '', '', '', '', '', '', '', '', '运营中', '', '', '']
        response = self._as(user).post(
            '/api/car-projects/import/', {'file': self._upload([payload])}, format='multipart',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['success_count'], 1)
        self.assertTrue(CarProject.objects.filter(project_id='9001').exists())


class ExcelExportValueTests(FixBaseTests):
    """通用导出：金额列按数值写入，才能直接求和"""

    def test_amount_column_is_numeric(self):
        from openpyxl import load_workbook

        user = self._user('fix_excel')
        self._assign(user, self._role('fix_r11', {
            'car_settlements.view': 'all',
            'car_settlements.export': 'all',
            'car_projects.view': 'all',
        }))
        CarProject.objects.create(project_id='FX1', project_name='导出小区')
        CarSettlement.objects.create(
            project_id='FX1', period_start='2026-03-01', period_end='2026-03-31',
            fee_type=_fee(), amount=1234.56,
        )

        response = self._as(user).get('/api/car-settlements/export-excel/')
        self.assertEqual(response.status_code, 200)

        workbook = load_workbook(io.BytesIO(response.content))
        sheet = workbook.active
        headers = [cell.value for cell in sheet[1]]
        column = headers.index('金额') + 1
        self.assertIsInstance(sheet.cell(row=2, column=column).value, (int, float))


class PaginationTests(FixBaseTests):
    """page_size 必须真正生效（DRF 默认分页类不认这个参数）"""

    def test_page_size_query_param_works(self):
        user = self._user('fix_page')
        self._assign(user, self._role('fix_r14', {
            'car_projects.view': 'all',
            'car_projects.create': 'all',
        }))
        for index in range(12):
            CarProject.objects.create(project_id=f'PG{index}', project_name=f'小区{index}')

        response = self._as(user).get('/api/car-projects/?page_size=5')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['results']), 5)
        self.assertEqual(response.data['count'], 12)


class InvestmentFilterTests(FixBaseTests):
    """投入页的日期区间筛选此前被后端静默忽略"""

    def setUp(self):
        from core.models import CarProjectInvestment

        self.user = self._user('fix_inv')
        self._assign(self.user, self._role('fix_r15', {
            'car_investments.view': 'all',
            'car_projects.view': 'all',
        }))
        CarProject.objects.create(project_id='FI1', project_name='投入小区')
        CarProjectInvestment.objects.create(
            project_id='FI1', investment_type=_fee('施工费', 'investment'), amount=1000,
            paid_date='2025-06-01',
        )
        CarProjectInvestment.objects.create(
            project_id='FI1', investment_type=_fee('资源费', 'investment'), amount=500,
            paid_date='2026-06-01',
        )

    def test_date_range_filter_applies(self):
        response = self._as(self.user).get(
            '/api/car-investments/?paid_date__gte=2026-01-01'
            '&paid_date__lte=2026-12-31'
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['summary']['total_amount'], 500.0)


class RoleMutationTests(FixBaseTests):
    """非超管管理员不能静默摘掉他人的管理员角色"""

    def _operator(self):
        user = self._user('fix_op_admin')
        self._assign(user, self._role('fix_r16', {
            'users.view': 'all',
            'users.update': 'all',
        }))
        return user

    def test_cannot_grant_user_management_role(self):
        operator = self._operator()
        target = self._user('fix_target')
        admin_role = Role.objects.get(code='admin')

        response = self._as(operator).put(f'/api/users/{target.id}/', {
            'real_name': '新名字',
            'role_ids': [admin_role.id],
        }, format='json')

        self.assertEqual(response.status_code, 403)
        self.assertFalse(target.profile.roles.exists())

    def test_editing_existing_admin_keeps_role(self):
        """编辑资料时回传现有管理员角色，不能被静默移除"""
        operator = self._operator()
        target = self._user('fix_target2')
        admin_role = Role.objects.get(code='admin')
        target.profile.roles.set([admin_role])
        target.profile.rbac_enabled = True
        target.profile.save()

        response = self._as(operator).put(f'/api/users/{target.id}/', {
            'real_name': '只改姓名',
            'role_ids': [admin_role.id],
        }, format='json')

        self.assertEqual(response.status_code, 200)
        target.profile.refresh_from_db()
        self.assertEqual(
            list(target.profile.roles.values_list('code', flat=True)), ['admin'],
        )


class ImportScopeTests(FixBaseTests):
    """只有导入权限、没有新增权限的用户，导入不能被范围校验拦住"""

    def test_import_uses_import_scope(self):
        user = self._user('fix_imp_scope')
        self._assign(user, self._role('fix_r17', {
            'car_contracts.view': 'all',
            'car_contracts.import': 'all',
            'car_projects.view': 'all',
        }))
        CarProject.objects.create(project_id='IS1', project_name='导入小区')

        workbook = Workbook()
        sheet = workbook.active
        sheet.append(['小区ID', '设备数量', '甲方', '乙方', '丙方', '合同编号'])
        sheet.append(['IS1', 5, '甲方公司', '乙方公司', '', 'IMP-001', ])
        buffer = io.BytesIO()
        workbook.save(buffer)
        buffer.seek(0)
        upload = SimpleUploadedFile(
            'c.xlsx', buffer.read(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

        response = self._as(user).post(
            '/api/car-contracts/import/', {'file': upload}, format='multipart',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['success_count'], 1, response.data.get('errors'))
        self.assertTrue(CarContract.objects.filter(contract_code='IMP-001').exists())


class DocumentLinkScopeTests(FixBaseTests):
    """文件不能挂到范围外的项目上"""

    def test_cannot_link_out_of_scope_project(self):
        mine = self._user('fix_doc_mine')
        other = self._user('fix_doc_other')
        CarProject.objects.create(project_id='DS1', project_name='我的', owner=mine)
        CarProject.objects.create(project_id='DS2', project_name='别人的', owner=other)
        self._assign(mine, self._role('fix_r18', {
            'documents.view': 'own',
            'documents.create': 'own',
            'car_projects.view': 'all',
        }))

        response = self._as(mine).post('/api/project-documents/', {
            'document_name': '越界文件',
            'project_links_input': [{'business_line': 'car', 'project_id': 'DS2'}],
        }, format='json')

        self.assertEqual(response.status_code, 400)
        from core.models import ProjectDocumentMain
        self.assertFalse(ProjectDocumentMain.objects.filter(document_name='越界文件').exists())


class ContractEnumTests(FixBaseTests):
    """批量接口不能绕过枚举约束"""

    def setUp(self):
        self.user = self._user('fix_enum')
        self._assign(self.user, self._role('fix_r19', {
            'car_contracts.view': 'all',
            'car_contracts.create': 'all',
            'car_contracts.update': 'all',
            'car_projects.view': 'all',
        }))
        CarProject.objects.create(project_id='EN1', project_name='枚举小区')
        CarContract.objects.create(
            project_id='EN1', contract_code='EN-1', status='进行中',
        )

    def test_batch_update_rejects_invalid_status(self):
        response = self._as(self.user).put('/api/car-contracts/batch-update/', {
            'contract_code': 'EN-1',
            'update_all': True,
            'data': {'status': '已到期'},
        }, format='json')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            CarContract.objects.get(contract_code='EN-1').status, '进行中',
        )

    def test_batch_create_rejects_invalid_status(self):
        response = self._as(self.user).post('/api/car-contracts/batch-create/', {
            'contract_code': 'EN-2',
            'project_ids': ['EN1'],
            'status': '已到期',
        }, format='multipart')

        self.assertEqual(response.status_code, 400)
        self.assertFalse(CarContract.objects.filter(contract_code='EN-2').exists())


class ProjectUnsetFieldTests(FixBaseTests):
    """标识/合作模式留空应存 NULL，而不是空字符串"""

    def test_blank_tag_stored_as_null(self):
        user = self._user('fix_unset')
        self._assign(user, self._role('fix_r20', {
            'car_projects.view': 'all',
            'car_projects.create': 'all',
        }))

        response = self._as(user).post('/api/car-projects/', {
            'project_id': 'UN1',
            'project_name': '空标识小区',
            'platform_tag': '',
            'cooperation_mode': '',
        }, format='json')

        self.assertEqual(response.status_code, 201)
        project = CarProject.objects.get(project_id='UN1')
        self.assertIsNone(project.platform_tag)
        self.assertIsNone(project.cooperation_mode)


class ImportDateTests(FixBaseTests):
    """导入日期应兼容斜杠/点号写法，非法值要报错而不是静默丢弃"""

    HEADERS = [
        '小区ID', '合同编号', '签订日期', '开始日期', '结束日期', '设备数量',
    ]

    def _upload(self, rows):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(self.HEADERS)
        for row in rows:
            sheet.append(row)
        buffer = io.BytesIO()
        workbook.save(buffer)
        buffer.seek(0)
        return SimpleUploadedFile(
            'd.xlsx', buffer.read(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

    def _importer(self):
        user = self._user('fix_date_imp')
        self._assign(user, self._role('fix_r21', {
            'car_contracts.view': 'all',
            'car_contracts.import': 'all',
            'car_projects.view': 'all',
        }))
        CarProject.objects.create(project_id='DT1', project_name='日期小区')
        return user

    def test_slash_date_is_parsed(self):
        user = self._importer()
        response = self._as(user).post('/api/car-contracts/import/', {
            'file': self._upload([['DT1', 'DT-1', '2026/7/1', '2026/7/1', '2027/6/30', 5]]),
        }, format='multipart')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['success_count'], 1, response.data.get('errors'))
        contract = CarContract.objects.get(contract_code='DT-1')
        self.assertEqual(str(contract.sign_date), '2026-07-01')

    def test_invalid_date_reports_row_error(self):
        user = self._importer()
        response = self._as(user).post('/api/car-contracts/import/', {
            'file': self._upload([['DT1', 'DT-2', '不是日期', '', '', 5]]),
        }, format='multipart')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['success_count'], 0)
        self.assertIn('日期格式不正确', response.data['errors'][0])


class ResetPasswordCommandTests(FixBaseTests):
    """运维重置密码后，旧令牌必须失效"""

    def test_reset_invalidates_existing_token(self):
        from django.core.management import call_command
        from rest_framework.authtoken.models import Token

        user = self._user('fix_reset')
        Token.objects.create(user=user)

        call_command('reset_admin_password', 'fix_reset', 'NewPass!2345', verbosity=0)

        self.assertFalse(Token.objects.filter(user=user).exists())
        user.refresh_from_db()
        self.assertTrue(user.check_password('NewPass!2345'))


class ContractLinkTests(FixBaseTests):
    """结算/投入的 contract_id 是软关联，必须校验存在性与归属"""

    def setUp(self):
        self.user = self._user('fix_link')
        self._assign(self.user, self._role('fix_r22', {
            'car_settlements.view': 'all',
            'car_settlements.create': 'all',
            'car_projects.view': 'all',
        }))
        CarProject.objects.create(project_id='LK1', project_name='本项目')
        CarProject.objects.create(project_id='LK2', project_name='别的项目')
        self.contract = CarContract.objects.create(
            project_id='LK1', contract_code='LK-C1',
        )
        self.other_contract = CarContract.objects.create(
            project_id='LK2', contract_code='LK-C2',
        )

    def _payload(self, contract_id):
        return {
            'project_id': 'LK1',
            'period_start': '2026-01-01',
            'period_end': '2026-01-31',
            'fee_type': _fee().id,
            'amount': 100,
            'contract_id': contract_id,
        }

    def test_missing_contract_rejected(self):
        response = self._as(self.user).post(
            '/api/car-settlements/', self._payload(999999), format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('contract_id', response.data)

    def test_contract_of_other_project_rejected(self):
        response = self._as(self.user).post(
            '/api/car-settlements/', self._payload(self.other_contract.id), format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('contract_id', response.data)

    def test_matching_contract_accepted(self):
        response = self._as(self.user).post(
            '/api/car-settlements/', self._payload(self.contract.id), format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)


class BuiltinRoleProtectionTests(FixBaseTests):
    """内置角色只能由超管修改，避免「改 viewer 再分配给自己」提权"""

    def test_non_superuser_cannot_edit_builtin_role(self):
        user = self._user('fix_role_mgr')
        self._assign(user, self._role('fix_r23', {
            'users.view': 'all',
            'users.update': 'all',
        }))
        viewer = Role.objects.get(code='viewer')

        response = self._as(user).patch(
            f'/api/roles/{viewer.id}/',
            {'permissions': {'car_contracts.create': 'all'}},
            format='json',
        )

        self.assertEqual(response.status_code, 403)
        viewer.refresh_from_db()
        self.assertNotIn('car_contracts.create', viewer.permissions)


class WeakPasswordTests(FixBaseTests):
    """新建账号也要过密码强度校验"""

    def test_weak_password_rejected_on_create(self):
        user = self._user('fix_pwd_admin')
        self._assign(user, self._role('fix_r24', {
            'users.view': 'all',
            'users.create': 'all',
        }))

        response = self._as(user).post('/api/users/', {
            'username': 'weak_user',
            'password': '123456',
        }, format='json')

        self.assertEqual(response.status_code, 400)
        from django.contrib.auth.models import User as AuthUser
        self.assertFalse(AuthUser.objects.filter(username='weak_user').exists())


class ApiMetadataTests(FixBaseTests):
    """options 下拉不能占用 DRF 的 APIView.options"""

    def test_http_options_returns_metadata_not_list(self):
        user = self._user('fix_opt')
        self._assign(user, self._role('fix_r12', {'car_projects.view': 'all'}))
        CarProject.objects.create(project_id='FO1', project_name='元数据小区')

        response = self._as(user).options('/api/car-projects/')

        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.data, dict)
        self.assertIn('name', response.data)

    def test_options_action_still_serves_dropdown(self):
        user = self._user('fix_opt2')
        self._assign(user, self._role('fix_r13', {'car_projects.view': 'all'}))
        CarProject.objects.create(project_id='FO2', project_name='下拉小区')

        response = self._as(user).get('/api/car-projects/options/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[0]['project_id'], 'FO2')
