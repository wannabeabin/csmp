"""权限授予的子集限制

非超管只能授出自己拥有的权限，否则有用户管理权的人可以造一个全权限
角色分给自己，一步完成提权。三条入口各有用例：

- 角色创建 / 更新（RoleSerializer）
- 给用户分配角色（_apply_roles）
- 勾选旧布尔位（_filter_grantable）
"""
from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from core import rbac
from core.models import Role, UserProfile


class SubsetBaseTests(APITestCase):
    def setUp(self):
        # 项目管理员：汽车合同可看可建、范围「本人」，外加用户管理
        self.manager_role = Role.objects.create(
            code='subset_manager', name='项目经理',
            permissions={
                'users.view': 'all', 'users.create': 'all', 'users.update': 'all',
                'car_contracts.view': 'own', 'car_contracts.create': 'own',
            },
        )
        self.manager = self._user('subset_mgr', [self.manager_role])

    def _user(self, username, roles=()):
        user = User.objects.create_user(username, password='Passw0rd!x')
        profile, _ = UserProfile.objects.get_or_create(user=user)
        if roles:
            profile.roles.set(roles)
            profile.rbac_enabled = True
            profile.save(update_fields=['rbac_enabled'])
        return user

    def _as(self, user):
        self.client.force_authenticate(user)
        return self.client

    def _create_role(self, code, permissions):
        return self._as(self.manager).post(
            '/api/roles/',
            {'code': code, 'name': code, 'permissions': permissions},
            format='json',
        )


class RoleSubsetTests(SubsetBaseTests):
    """新建与修改角色时的上限"""

    def test_cannot_create_role_beyond_own_scope(self):
        response = self._create_role('too_high', {'car_contracts.delete': 'all'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('不能授予自己没有的权限', str(response.data))
        self.assertIn('汽车合同', str(response.data))
        self.assertFalse(Role.objects.filter(code='too_high').exists())

    def test_cannot_widen_scope_beyond_own(self):
        """自己有「本人」，不能授出「全部」"""
        response = self._create_role('wider', {'car_contracts.view': 'all'})
        self.assertEqual(response.status_code, 400)

    def test_can_create_role_within_own_scope(self):
        response = self._create_role('same_level', {'car_contracts.view': 'own'})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            Role.objects.get(code='same_level').permissions,
            {'car_contracts.view': 'own'},
        )

    def test_can_keep_existing_high_permission_when_editing(self):
        """既有角色里有自己无权的高位权限，改名字不能被卡住"""
        role = Role.objects.create(
            code='legacy_high', name='老角色',
            permissions={'car_settlements.delete': 'all'},
        )
        response = self._as(self.manager).patch(
            f'/api/roles/{role.id}/',
            {'name': '改个名字', 'permissions': {'car_settlements.delete': 'all'}},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        role.refresh_from_db()
        self.assertEqual(role.name, '改个名字')
        self.assertEqual(role.permissions, {'car_settlements.delete': 'all'})

    def test_cannot_raise_existing_high_permission(self):
        role = Role.objects.create(
            code='legacy_raise', name='老角色',
            permissions={'car_contracts.view': 'own'},
        )
        response = self._as(self.manager).patch(
            f'/api/roles/{role.id}/',
            {'permissions': {'car_contracts.view': 'all'}},
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        role.refresh_from_db()
        self.assertEqual(role.permissions, {'car_contracts.view': 'own'})

    def test_can_lower_existing_high_permission(self):
        role = Role.objects.create(
            code='legacy_lower', name='老角色',
            permissions={'car_settlements.delete': 'all'},
        )
        response = self._as(self.manager).patch(
            f'/api/roles/{role.id}/',
            {'permissions': {'car_settlements.delete': 'own'}},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)

    def test_superuser_not_limited(self):
        admin = User.objects.create_superuser('subset_admin', 'a@a.com', 'Passw0rd!x')
        response = self._as(admin).post(
            '/api/roles/',
            {
                'code': 'admin_made', 'name': '超管建的角色',
                'permissions': {'car_contracts.delete': 'all', 'misc.delete': 'all'},
            },
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)

    def test_user_management_still_stricter(self):
        """users.* 连「子集」都不允许，即便操作者自己拥有"""
        response = self._create_role(
            'user_perm', {'users.view': 'all'},
        )
        self.assertEqual(response.status_code, 403)
        self.assertIn('用户管理', str(response.data))


class RoleAssignSubsetTests(SubsetBaseTests):
    """给用户分配角色时的上限"""

    def setUp(self):
        super().setUp()
        self.target = self._user('subset_target')

    def _assign(self, roles, user=None):
        return self._as(user or self.manager).put(
            f'/api/users/{self.target.id}/',
            {'role_ids': [role.id for role in roles]},
            format='json',
        )

    def test_cannot_assign_role_beyond_own_scope(self):
        high = Role.objects.create(
            code='high_settlement', name='结算全权',
            permissions={'car_settlements.view': 'all'},
        )
        response = self._assign([high])
        self.assertEqual(response.status_code, 403)
        self.assertIn('超出自身权限范围', str(response.data))
        self.assertFalse(self.target.profile.roles.exists())

    def test_can_assign_role_within_own_scope(self):
        plain = Role.objects.create(
            code='plain_view', name='合同只读',
            permissions={'car_contracts.view': 'own'},
        )
        response = self._assign([plain])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            list(self.target.profile.roles.values_list('code', flat=True)),
            ['plain_view'],
        )

    def test_cannot_assign_high_role_to_self(self):
        """自己改自己先撞上「不能修改自己的权限」，轮不到子集检查

        两层防护都在：这里断言角色确实没加上，无论被哪一层拦住。
        """
        high = Role.objects.create(
            code='high_self', name='高权限',
            permissions={'car_settlements.delete': 'all'},
        )
        response = self._as(self.manager).put(
            f'/api/users/{self.manager.id}/',
            {'role_ids': [self.manager_role.id, high.id]},
            format='json',
        )
        self.assertIn(response.status_code, (400, 403))
        self.assertNotIn(
            'high_self',
            self.manager.profile.roles.values_list('code', flat=True),
        )

    def test_keeps_existing_high_role(self):
        """编辑已有高权限用户时，原样回传不报错，也不会被悄悄摘掉"""
        high = Role.objects.create(
            code='existing_high', name='既有高权限',
            permissions={'car_settlements.delete': 'all'},
        )
        self.target.profile.roles.set([high])
        self.target.profile.rbac_enabled = True
        self.target.profile.save(update_fields=['rbac_enabled'])

        response = self._as(self.manager).put(
            f'/api/users/{self.target.id}/',
            {'real_name': '只改姓名', 'role_ids': [high.id]},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            list(self.target.profile.roles.values_list('code', flat=True)),
            ['existing_high'],
        )


class BooleanPermissionSubsetTests(SubsetBaseTests):
    """旧布尔位的授予上限与最小权限默认值"""

    def _create_user(self, username, permissions):
        return self._as(self.manager).post(
            '/api/users/',
            {'username': username, 'password': 'Passw0rd!x9',
             'permissions': permissions},
            format='json',
        )

    def test_cannot_grant_bit_not_owned(self):
        response = self._create_user('bit_denied', {'can_edit_car_settlements': True})
        self.assertEqual(response.status_code, 403)
        self.assertIn('不能授予自己没有的权限', str(response.data))
        self.assertFalse(User.objects.filter(username='bit_denied').exists())

    def test_can_grant_bit_owned_at_all_scope(self):
        role = Role.objects.create(
            code='contract_all', name='合同全权',
            permissions={'car_contracts.view': 'all'},
        )
        manager = self._user('subset_mgr_all', [self.manager_role, role])
        response = self._as(manager).post(
            '/api/users/',
            {'username': 'bit_allowed', 'password': 'Passw0rd!x9',
             'permissions': {'can_view_car_contracts': True}},
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)

    def test_untouched_bits_default_to_false(self):
        """建号时没传的位必须关闭，不能沿用模型历史默认值"""
        role = Role.objects.create(
            code='contract_all2', name='合同全权',
            permissions={'car_contracts.view': 'all'},
        )
        manager = self._user('subset_mgr_all2', [self.manager_role, role])
        response = self._as(manager).post(
            '/api/users/',
            {'username': 'bit_default', 'password': 'Passw0rd!x9',
             'permissions': {'can_view_car_contracts': True}},
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        profile = User.objects.get(username='bit_default').profile
        self.assertTrue(profile.can_view_car_contracts)
        self.assertFalse(profile.can_edit_car_contracts)
        self.assertFalse(profile.can_view_car_settlements)
        self.assertFalse(profile.can_manage_users)

    def test_keeps_bit_already_on(self):
        """编辑已有用户时，原本开着的位允许原样回传"""
        target = self._user('bit_kept')
        UserProfile.objects.filter(user=target).update(can_edit_car_settlements=True)

        response = self._as(self.manager).put(
            f'/api/users/{target.id}/',
            {'real_name': '改个名', 'permissions': {'can_edit_car_settlements': True}},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        target.profile.refresh_from_db()
        self.assertTrue(target.profile.can_edit_car_settlements)

    def test_turning_bit_off_is_always_allowed(self):
        """降权不需要上限，否则管理员连收权都做不到"""
        target = self._user('bit_off')
        UserProfile.objects.filter(user=target).update(can_edit_car_settlements=True)

        response = self._as(self.manager).put(
            f'/api/users/{target.id}/',
            {'permissions': {'can_edit_car_settlements': False}},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        target.profile.refresh_from_db()
        self.assertFalse(target.profile.can_edit_car_settlements)

    def test_cannot_turn_on_new_bit_not_owned(self):
        target = self._user('bit_new')
        response = self._as(self.manager).put(
            f'/api/users/{target.id}/',
            {'permissions': {'can_edit_bike_settlements': True}},
            format='json',
        )
        self.assertEqual(response.status_code, 403)


class CeilingMetaTests(SubsetBaseTests):
    def test_meta_returns_own_ceiling(self):
        response = self._as(self.manager).get('/api/meta/permission-matrix/')
        self.assertEqual(response.status_code, 200)
        ceiling = response.data['ceiling']
        self.assertEqual(ceiling['car_contracts.view'], 'own')
        self.assertEqual(ceiling['car_contracts.create'], 'own')
        self.assertNotIn('car_contracts.delete', ceiling)
        self.assertFalse(response.data['is_superuser'])

    def test_superuser_ceiling_is_full(self):
        admin = User.objects.create_superuser('subset_admin2', 'a@a.com', 'Passw0rd!x')
        response = self._as(admin).get('/api/meta/permission-matrix/')
        self.assertTrue(response.data['is_superuser'])
        self.assertEqual(response.data['ceiling']['users.delete'], 'all')


class SubsetHelperTests(APITestCase):
    """公共判断函数本身"""

    def test_unknown_scope_treated_as_none(self):
        self.assertTrue(rbac.is_subset({'a.b': 'huge'}, {'a.b': 'all'}))
        self.assertFalse(rbac.is_subset({'a.b': 'own'}, {'a.b': 'huge'}))

    def test_exceeds_reports_requested_and_allowed(self):
        result = rbac.exceeds_permissions(
            {'car_contracts.delete': 'all'}, {'car_contracts.delete': 'dept'},
        )
        self.assertEqual(result, [('car_contracts.delete', 'all', 'dept')])

    def test_describe_key_is_readable(self):
        self.assertEqual(
            rbac.describe_permission_key('car_contracts.delete'), '汽车合同·删除',
        )
