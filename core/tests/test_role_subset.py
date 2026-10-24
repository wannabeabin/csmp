"""权限授予的子集限制

非超管只能授出自己拥有的权限，否则有用户管理权的人可以造一个全权限
角色分给自己，一步完成提权。三条入口各有用例：

- 角色创建 / 更新（RoleSerializer）
- 给用户分配角色（_apply_roles）
- 勾选旧布尔位（_filter_grantable）
"""
from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIRequestFactory

from core import rbac
from core.models import Role, UserProfile
from core.role_api import RoleSerializer
from core.user_api import _apply_roles, _filter_grantable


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

    def test_non_superuser_cannot_edit_role(self):
        """users.update 只留给超管，编辑角色一并收走"""
        role = Role.objects.create(
            code='legacy_high', name='老角色',
            permissions={'car_settlements.delete': 'all'},
        )
        response = self._as(self.manager).patch(
            f'/api/roles/{role.id}/',
            {'name': '改个名字'},
            format='json',
        )
        self.assertEqual(response.status_code, 403)
        role.refresh_from_db()
        self.assertEqual(role.name, '老角色')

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

    def test_non_superuser_cannot_assign_roles(self):
        """分配角色走「编辑用户」入口，一并收归超管"""
        plain = Role.objects.create(
            code='plain_view', name='合同只读',
            permissions={'car_contracts.view': 'own'},
        )
        response = self._assign([plain])
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.target.profile.roles.exists())

    def test_create_user_rejects_role_beyond_own_scope(self):
        """建号入口仍在：显式分配超出自己权限的角色仍被子集检查拦住"""
        high = Role.objects.create(
            code='high_settlement', name='结算全权',
            permissions={'car_settlements.view': 'all'},
        )
        response = self._as(self.manager).post('/api/users/', {
            'username': 'subset_new', 'password': 'Passw0rd!x9',
            'role_ids': [high.id],
        }, format='json')
        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(username='subset_new').exists())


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

    def test_non_superuser_cannot_write_boolean_perms(self):
        """勾选旧布尔位走「编辑用户」入口，一并收归超管"""
        target = self._user('bit_api')
        UserProfile.objects.filter(user=target).update(can_edit_car_settlements=True)

        response = self._as(self.manager).put(
            f'/api/users/{target.id}/',
            {'permissions': {'can_edit_car_settlements': False}},
            format='json',
        )
        self.assertEqual(response.status_code, 403)
        target.profile.refresh_from_db()
        self.assertTrue(target.profile.can_edit_car_settlements)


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


class GrantLogicUnitTests(SubsetBaseTests):
    """授予入口收归超管后，用单元级测试锁住「保留与拒绝」规则

    _apply_roles / _filter_grantable / _check_grantable 的保留与降权
    放行逻辑，当前 API 上只有超管能触发（超管不受限），对非超管不可达。
    规则本身保留，将来放开入口时这些用例是安全网。
    """

    def setUp(self):
        super().setUp()
        self.high_role = Role.objects.create(
            code='unit_high', name='单元高权限',
            permissions={'car_settlements.delete': 'all'},
        )
        self.target = self._user('unit_target')
        self.target.profile.roles.set([self.high_role])
        self.target.profile.rbac_enabled = True
        self.target.profile.save(update_fields=['rbac_enabled'])

    def _fresh_profile(self, username):
        user = User.objects.create_user(username, password='Passw0rd!x')
        profile, _ = UserProfile.objects.get_or_create(user=user)
        return profile

    def test_apply_roles_keeps_owned_high_role(self):
        """编辑时回传用户已有的高权限角色，不被静默摘掉"""
        _apply_roles(self.target.profile, [self.high_role.id], self.manager)
        self.assertEqual(
            list(self.target.profile.roles.values_list('code', flat=True)),
            ['unit_high'],
        )

    def test_apply_roles_rejects_high_role_for_fresh_user(self):
        fresh = self._fresh_profile('unit_fresh')
        with self.assertRaises(PermissionDenied):
            _apply_roles(fresh, [self.high_role.id], self.manager)

    def test_apply_roles_rejects_user_management_role(self):
        fresh = self._fresh_profile('unit_fresh2')
        with self.assertRaises(PermissionDenied):
            _apply_roles(fresh, [self.manager_role.id], self.manager)

    def test_filter_grantable_keeps_bit_already_on(self):
        UserProfile.objects.filter(user=self.target).update(
            can_edit_car_settlements=True,
        )
        self.target.profile.refresh_from_db()
        result = _filter_grantable(
            self.manager, {'can_edit_car_settlements': True}, self.target.profile,
        )
        self.assertTrue(result['can_edit_car_settlements'])

    def test_filter_grantable_allows_turning_bit_off(self):
        result = _filter_grantable(
            self.manager, {'can_edit_car_settlements': False}, self.target.profile,
        )
        self.assertFalse(result['can_edit_car_settlements'])

    def test_filter_grantable_rejects_new_bit_not_owned(self):
        with self.assertRaises(PermissionDenied):
            _filter_grantable(
                self.manager,
                {'can_edit_bike_settlements': True},
                self.target.profile,
            )

    def test_serializer_grantable_keeps_existing_high_key(self):
        request = APIRequestFactory().put('/api/roles/1/')
        request.user = self.manager
        serializer = RoleSerializer(context={'request': request})
        serializer.instance = self.high_role

        serializer._check_grantable({'car_settlements.delete': 'all'})

        with self.assertRaises(ValidationError):
            serializer._check_grantable({
                'car_settlements.delete': 'all', 'misc.delete': 'all',
            })
