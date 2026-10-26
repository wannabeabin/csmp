"""角色与动作级权限测试"""
from django.contrib.auth.models import User
from django.test import override_settings
from rest_framework.test import APITestCase

from core import rbac
from core.models import (
    CarProject, CarContract, OperationLog, Role, BusinessType, UserProfile,
)

def _fee(name='电费'):
    """结算的费用类型已改为外键，测试统一从这里取字典项"""
    obj, _ = BusinessType.objects.get_or_create(name=name)
    return obj



class RbacBaseTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('rbac_admin', 'a@a.com', 'Passw0rd!x')
        self.role_viewer = Role.objects.get(code='viewer')
        self.role_operator = Role.objects.get(code='operator')
        self.role_finance = Role.objects.get(code='finance')
        CarProject.objects.create(project_id='R001', project_name='权限测试小区')

    def _make_user(self, username, roles=(), rbac_enabled=True, **profile_fields):
        user = User.objects.create_user(username, password='Passw0rd!x')
        profile = UserProfile.objects.create(
            user=user, rbac_enabled=rbac_enabled, **profile_fields,
        )
        if roles:
            profile.roles.set(roles)
        return user

    def _client(self, user):
        self.client.force_authenticate(user=user)
        return self.client


class ActionPermissionTests(RbacBaseTests):
    def test_viewer_can_read_but_not_write(self):
        user = self._make_user('rbac_viewer', [self.role_viewer])
        client = self._client(user)

        self.assertEqual(client.get('/api/car-contracts/').status_code, 200)
        r = client.post(
            '/api/car-contracts/',
            {'project_id': 'R001', 'contract_code': 'RB-1'},
            format='json',
        )
        self.assertEqual(r.status_code, 403)

    def test_operator_can_create_but_not_delete(self):
        user = self._make_user('rbac_operator', [self.role_operator])
        client = self._client(user)

        created = client.post(
            '/api/car-contracts/',
            {'project_id': 'R001', 'contract_code': 'RB-2'},
            format='json',
        )
        self.assertEqual(created.status_code, 201)

        r = client.delete(f"/api/car-contracts/{created.data['id']}/")
        self.assertEqual(r.status_code, 403)

    def test_finance_can_edit_settlement_but_not_delete_contract(self):
        user = self._make_user('rbac_finance', [self.role_finance])
        client = self._client(user)

        r = client.post(
            '/api/car-settlements/',
            {
                'project_id': 'R001', 'period_start': '2026-01-01',
                'period_end': '2026-01-31', 'fee_type': _fee().id, 'amount': '100.00',
            },
            format='json',
        )
        self.assertEqual(r.status_code, 201)

        contract = CarContract.objects.create(project_id='R001', contract_code='RB-3')
        self.assertEqual(client.delete(f'/api/car-contracts/{contract.id}/').status_code, 403)

    def test_multiple_roles_take_union(self):
        """只读 + 结算编辑角色 → 合同只读、结算可写"""
        custom = Role.objects.create(
            code='settlement_editor',
            name='结算录入',
            permissions={
                'car_settlements.view': 'all',
                'car_settlements.create': 'all',
                'car_settlements.update': 'all',
            },
        )
        user = self._make_user('rbac_union', [self.role_viewer, custom])
        client = self._client(user)

        self.assertEqual(client.get('/api/car-contracts/').status_code, 200)
        r = client.post(
            '/api/car-settlements/',
            {
                'project_id': 'R001', 'period_start': '2026-02-01',
                'period_end': '2026-02-28', 'fee_type': _fee('服务费').id, 'amount': '10.00',
            },
            format='json',
        )
        self.assertEqual(r.status_code, 201)

    def test_clearing_roles_removes_access(self):
        """启用角色体系后清空角色 → 无权限，不回退旧布尔位"""
        user = self._make_user('rbac_cleared', [self.role_viewer])
        profile = user.profile
        profile.roles.clear()
        profile.rbac_enabled = True
        profile.save()

        client = self._client(user)
        self.assertEqual(client.get('/api/car-contracts/').status_code, 403)

    def test_legacy_fallback_without_roles(self):
        """未启用角色体系的老用户仍按布尔位放行"""
        user = self._make_user(
            'rbac_legacy', roles=(), rbac_enabled=False,
            can_view_car_contracts=True,
        )
        client = self._client(user)
        self.assertEqual(client.get('/api/car-contracts/').status_code, 200)

    def test_superuser_bypasses_matrix(self):
        client = self._client(self.admin)
        self.assertEqual(client.get('/api/car-contracts/').status_code, 200)
        self.assertEqual(client.get('/api/users/').status_code, 200)

    def test_import_requires_module_import_action(self):
        """只有项目导入权限，不能导入合同"""
        custom = Role.objects.create(
            code='project_importer',
            name='项目导入',
            permissions={'car_projects.view': 'all', 'car_projects.import': 'all'},
        )
        user = self._make_user('rbac_importer', [custom])
        client = self._client(user)

        self.assertEqual(client.get('/api/car-projects/template/').status_code, 200)
        self.assertEqual(client.get('/api/car-contracts/template/').status_code, 403)

    def test_scope_is_stored_for_later_filtering(self):
        matrix = rbac.permission_matrix(self._make_user('rbac_scope', [self.role_operator]))
        self.assertEqual(matrix.get('car_contracts.view'), 'all')
        self.assertEqual(rbac.scope_of(self._make_user('rbac_scope2', [self.role_viewer]),
                                       'car_contracts', 'view'), 'all')


class RoleApiTests(RbacBaseTests):
    def test_admin_can_list_and_update_role(self):
        client = self._client(self.admin)
        r = client.get('/api/roles/')
        self.assertEqual(r.status_code, 200)
        codes = [item['code'] for item in r.data['results']]
        self.assertIn('admin', codes)
        self.assertIn('viewer', codes)

        viewer = Role.objects.get(code='viewer')
        r = client.patch(
            f'/api/roles/{viewer.id}/',
            {'permissions': {'car_contracts.view': 'all'}},
            format='json',
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['permissions'], {'car_contracts.view': 'all'})

    def test_invalid_matrix_rejected(self):
        client = self._client(self.admin)
        r = client.post(
            '/api/roles/',
            {'code': 'bad', 'name': '错误', 'permissions': {'unknown.view': 'all'}},
            format='json',
        )
        self.assertEqual(r.status_code, 400)

        r = client.post(
            '/api/roles/',
            {'code': 'bad2', 'name': '错误2', 'permissions': {'car_contracts.view': 'huge'}},
            format='json',
        )
        self.assertEqual(r.status_code, 400)

    def test_system_role_cannot_be_deleted(self):
        client = self._client(self.admin)
        viewer = Role.objects.get(code='viewer')
        r = client.delete(f'/api/roles/{viewer.id}/')
        self.assertEqual(r.status_code, 400)

    def test_non_superuser_cannot_create_user_admin_role(self):
        """有用户管理权限的人也不能造出带 users.* 的角色，防止同级提权"""
        manager_role = Role.objects.create(
            code='user_manager',
            name='用户管理员',
            permissions={
                'users.view': 'all', 'users.create': 'all', 'users.update': 'all',
            },
        )
        user = self._make_user('rbac_manager', [manager_role])
        client = self._client(user)

        r = client.post(
            '/api/roles/',
            {
                'code': 'sneaky', 'name': '提权角色',
                'permissions': {'users.view': 'all', 'users.update': 'all'},
            },
            format='json',
        )
        self.assertEqual(r.status_code, 403)

    def test_users_management_is_superuser_only(self):
        """用户管理全部权限只给超管：角色里配满也不生效"""
        role = Role.objects.create(
            code='user_mgr', name='用户管理员',
            permissions={
                'users.view': 'all', 'users.create': 'all',
                'users.update': 'all', 'users.delete': 'all',
            },
        )
        user = self._make_user('rbac_umgr', [role])
        client = self._client(user)
        target = self._make_user('rbac_umgr_target', [self.role_viewer])

        # 用户 CRUD、角色、密码重置列表全部 403
        for method, path, data in (
            ('get', '/api/users/', None),
            ('post', '/api/users/', {'username': 'umgr_new', 'password': 'Passw0rd!x9'}),
            ('put', f'/api/users/{target.id}/', {'real_name': 'x'}),
            ('get', '/api/roles/', None),
            ('get', '/api/password-reset/list/', None),
        ):
            response = getattr(client, method)(path, data, format='json') if data \
                else getattr(client, method)(path)
            self.assertEqual(response.status_code, 403, f'{method} {path}')

        # 前端菜单与路由守卫依赖的 legacy 键同步关闭
        self.assertFalse(rbac.legacy_permissions(user)['can_manage_users'])
        # 负责人下拉是业务表单依赖，保持登录可用
        self.assertEqual(client.get('/api/users/options/').status_code, 200)


class UserRoleAssignmentTests(RbacBaseTests):
    def test_create_user_with_roles(self):
        client = self._client(self.admin)
        r = client.post(
            '/api/users/',
            {
                'username': 'rbac_new', 'password': 'Passw0rd!x',
                'real_name': '新同事', 'department': '财务部',
                'role_ids': [self.role_finance.id],
            },
            format='json',
        )
        self.assertEqual(r.status_code, 201)

        profile = UserProfile.objects.get(user__username='rbac_new')
        self.assertTrue(profile.rbac_enabled)
        self.assertEqual([role.code for role in profile.roles.all()], ['finance'])
        self.assertEqual(profile.department, '财务部')

    def test_create_user_without_roles_defaults_to_viewer(self):
        client = self._client(self.admin)
        r = client.post(
            '/api/users/',
            {'username': 'rbac_default', 'password': 'Passw0rd!x'},
            format='json',
        )
        self.assertEqual(r.status_code, 201)

        profile = UserProfile.objects.get(user__username='rbac_default')
        self.assertEqual([role.code for role in profile.roles.all()], ['viewer'])

    def test_user_list_returns_roles(self):
        self._make_user('rbac_listed', [self.role_operator])
        client = self._client(self.admin)
        r = client.get('/api/users/')
        self.assertEqual(r.status_code, 200)
        row = next(u for u in r.data['results'] if u['username'] == 'rbac_listed')
        self.assertEqual([role['code'] for role in row['roles']], ['operator'])

    def test_assign_roles_updates_access(self):
        user = self._make_user('rbac_assign', [self.role_viewer])
        client = self._client(self.admin)
        r = client.put(
            f'/api/users/{user.id}/',
            {'role_ids': [self.role_operator.id]},
            format='json',
        )
        self.assertEqual(r.status_code, 200)

        user.refresh_from_db()
        self.assertEqual([role.code for role in user.profile.roles.all()], ['operator'])


class UserAuditTests(RbacBaseTests):
    """用户与角色的变更必须留痕，否则权限被改都查不到"""

    def test_create_user_writes_audit(self):
        client = self._client(self.admin)
        r = client.post(
            '/api/users/',
            {
                'username': 'audit_user', 'password': 'Passw0rd!x',
                'real_name': '审计对象', 'role_ids': [self.role_finance.id],
            },
            format='json',
        )
        self.assertEqual(r.status_code, 201)

        log = OperationLog.objects.filter(
            table_name='user_profiles', action='create',
            record_desc__contains='audit_user',
        ).first()
        self.assertIsNotNone(log)
        self.assertIn('finance', log.changes)

    def test_update_user_roles_writes_audit(self):
        user = self._make_user('audit_target', [self.role_viewer])
        client = self._client(self.admin)
        client.put(
            f'/api/users/{user.id}/',
            {'role_ids': [self.role_operator.id]},
            format='json',
        )

        log = OperationLog.objects.filter(
            table_name='user_profiles', action='update', record_id=user.id,
        ).first()
        self.assertIsNotNone(log)
        self.assertIn('operator', log.changes)

    def test_delete_user_writes_audit(self):
        user = self._make_user('audit_deleted', [self.role_viewer])
        client = self._client(self.admin)
        client.delete(f'/api/users/{user.id}/')

        log = OperationLog.objects.filter(
            table_name='user_profiles', action='delete',
            record_desc__contains='audit_deleted',
        ).first()
        self.assertIsNotNone(log)

    def test_role_changes_write_audit(self):
        client = self._client(self.admin)
        created = client.post(
            '/api/roles/',
            {
                'code': 'audit_role', 'name': '审计角色',
                'permissions': {'car_contracts.view': 'all'},
            },
            format='json',
        )
        self.assertEqual(created.status_code, 201)
        role_id = created.data['id']

        client.patch(
            f'/api/roles/{role_id}/',
            {'permissions': {'car_contracts.view': 'own'}},
            format='json',
        )

        actions = list(
            OperationLog.objects.filter(table_name='roles', record_id=role_id)
            .order_by('created_at').values_list('action', flat=True)
        )
        self.assertEqual(actions, ['create', 'update'])

        client.delete(f'/api/roles/{role_id}/')
        self.assertTrue(
            OperationLog.objects.filter(
                table_name='roles', record_id=role_id, action='delete',
            ).exists()
        )


@override_settings(RBAC_ENABLED=False)
class RbacDisabledTests(RbacBaseTests):
    """权限总开关关闭：业务全开、数据不裁剪，账号与角色仍只归超管"""

    def setUp(self):
        super().setUp()
        self.other = self._make_user('off_other')
        self.own_user = self._make_user('off_own_user', [self._make_own_role()])
        # 两个项目分属两个负责人
        CarProject.objects.create(
            project_id='R002', project_name='别人负责的小区', owner=self.other,
        )

    def _make_own_role(self):
        return Role.objects.create(
            code='off_own_role', name='本人范围',
            permissions={
                'car_projects.view': 'own',
                'car_contracts.view': 'own',
                'car_contracts.create': 'own',
                'car_contracts.export': 'own',
            },
        )

    def test_business_data_is_not_scoped(self):
        """own 范围用户也能看到别人负责的项目"""
        client = self._client(self.own_user)
        response = client.get('/api/car-projects/', {'search': 'R00'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 2)

    def test_can_write_outside_own_scope(self):
        client = self._client(self.own_user)
        response = client.post(
            '/api/car-contracts/',
            {'project_id': 'R002', 'contract_code': 'OFF-HT1'},
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)

    def test_export_available_with_business_permission(self):
        client = self._client(self.own_user)
        self.assertEqual(
            client.get('/api/car-contracts/export-excel/').status_code, 200,
        )

    def test_user_and_role_management_still_superuser_only(self):
        client = self._client(self.own_user)
        self.assertEqual(client.get('/api/users/').status_code, 403)
        self.assertEqual(client.get('/api/roles/').status_code, 403)

    def test_userinfo_opens_business_permissions(self):
        client = self._client(self.own_user)
        permissions = client.get('/api/auth/userinfo/').data['permissions']
        self.assertTrue(permissions['can_view_car_projects'])
        self.assertTrue(permissions['can_import'])
        self.assertFalse(permissions['can_manage_users'])
        self.assertEqual(
            rbac.scope_of(self.own_user, 'car_projects', 'view'), 'all',
        )
