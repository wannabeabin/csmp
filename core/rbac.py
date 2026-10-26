"""
基于角色的动作级权限（RBAC）

设计要点
--------
权限键为 ``<模块>.<动作>``，值为数据范围枚举：
``none`` / ``own`` / ``dept`` / ``line`` / ``all``。

一个键同时表达「能不能做」与「能对哪些数据做」，避免为每个动作
再单独维护一套范围字段。

有效权限 = 该用户所有角色权限的并集（取最大范围）。
用户在兼容期内可以没有任何角色，此时回退到 ``UserProfile`` 上的
布尔位，保证老数据与老前端继续可用。
"""

from django.conf import settings

CORE_APP_LABEL = 'core'

# 数据范围，顺序即优先级：后面的范围包含前面的
SCOPE_ORDER = ['none', 'own', 'dept', 'line', 'all']
SCOPE_LABELS = {
    'none': '无',
    'own': '本人',
    'dept': '本部门',
    'line': '本业务线',
    'all': '全部',
}

# 动作定义（顺序即前端矩阵的列顺序）
ACTIONS = [
    ('view', '查看'),
    ('create', '新增'),
    ('update', '修改'),
    ('delete', '删除'),
    ('import', '导入'),
    ('export', '导出'),
]
ACTION_LABELS = dict(ACTIONS)

# 模块定义（顺序即前端矩阵的行顺序）
MODULES = [
    ('dashboard', '首页看板', ['view', 'export']),
    ('car_projects', '汽车项目', ['view', 'create', 'update', 'delete', 'import', 'export']),
    ('bike_projects', '单车项目', ['view', 'create', 'update', 'delete', 'import', 'export']),
    ('car_contracts', '汽车合同', ['view', 'create', 'update', 'delete', 'import', 'export']),
    ('bike_contracts', '单车合同', ['view', 'create', 'update', 'delete', 'import', 'export']),
    ('car_project_files', '汽车项目文件', ['view', 'create', 'update', 'delete', 'export']),
    ('bike_project_files', '单车项目文件', ['view', 'create', 'update', 'delete', 'export']),
    ('car_settlements', '汽车结算', ['view', 'create', 'update', 'delete', 'import', 'export']),
    ('bike_settlements', '单车结算', ['view', 'create', 'update', 'delete', 'import', 'export']),
    ('car_investments', '汽车投入', ['view', 'create', 'update', 'delete', 'export']),
    ('bike_investments', '单车投入', ['view', 'create', 'update', 'delete', 'export']),
    ('misc', '杂项备查', ['view', 'create', 'update', 'delete', 'export']),
    ('partners', '往来单位', ['view', 'create', 'update', 'delete', 'export']),
    ('logs', '操作日志', ['view', 'export']),
    ('users', '用户管理', ['view', 'create', 'update', 'delete']),
    ('settings', '类型字典', ['view', 'create', 'update', 'delete']),
]
MODULE_LABELS = {code: label for code, label, _ in MODULES}
MODULE_ACTIONS = {code: actions for code, _, actions in MODULES}

# 各模块实际支持的数据范围。没有项目归属的模块只能 all / none，
# 配成 own/dept 会被当成空集（安全侧），不会退化成全部可见。
MODULE_SCOPES = {
    'dashboard': ['none', 'own', 'dept', 'all'],
    # 杂项备查不挂项目，无法按负责人过滤，只能全有或全无
    'misc': ['none', 'all'],
    'partners': ['none', 'all'],
    'logs': ['none', 'all'],
    'users': ['none', 'all'],
    'settings': ['none', 'all'],
}
DEFAULT_MODULE_SCOPES = ['none', 'own', 'dept', 'all']


def supported_scopes(module):
    return MODULE_SCOPES.get(module, DEFAULT_MODULE_SCOPES)

# 旧布尔位 → 新权限键，用于兼容期回退
LEGACY_VIEW_MAP = {
    'can_view_dashboard': ['dashboard.view'],
    'can_view_car_projects': ['car_projects.view'],
    'can_view_bike_projects': ['bike_projects.view'],
    'can_view_car_contracts': ['car_contracts.view'],
    'can_view_bike_contracts': ['bike_contracts.view'],
    'can_view_car_settlements': ['car_settlements.view'],
    'can_view_bike_settlements': ['bike_settlements.view'],
    'can_view_investments': ['car_investments.view', 'bike_investments.view'],
    # 投入按业务线拆分后的细粒度键。UserProfile 上没有对应布尔位，
    # legacy_matrix 取不到时按 False 处理，不影响旧数据；这里定义是为了
    # 让 legacy_permissions 把它下发给前端（菜单/路由按此键判断）。
    'can_view_car_investments': ['car_investments.view'],
    'can_view_bike_investments': ['bike_investments.view'],
    'can_view_car_project_files': ['car_project_files.view'],
    'can_view_bike_project_files': ['bike_project_files.view'],
    # 「项目文件」旧位已被按业务线拆分的两个模块取代。保留映射，
    # 升级前勾过该位的老用户才不会突然失去项目文件访问权。
    'can_view_documents': ['car_project_files.view', 'bike_project_files.view'],
    'can_view_misc': ['misc.view'],
    'can_view_business_partners': ['partners.view'],
    'can_view_logs': ['logs.view'],
    'can_view_settings': ['settings.view'],
}

LEGACY_EDIT_MAP = {
    'can_edit_car_projects': ['car_projects.create', 'car_projects.update', 'car_projects.delete'],
    'can_edit_bike_projects': ['bike_projects.create', 'bike_projects.update', 'bike_projects.delete'],
    'can_edit_car_contracts': ['car_contracts.create', 'car_contracts.update', 'car_contracts.delete'],
    'can_edit_bike_contracts': ['bike_contracts.create', 'bike_contracts.update', 'bike_contracts.delete'],
    'can_edit_car_settlements': ['car_settlements.create', 'car_settlements.update', 'car_settlements.delete'],
    'can_edit_bike_settlements': ['bike_settlements.create', 'bike_settlements.update', 'bike_settlements.delete'],
    'can_edit_investments': [
        'car_investments.create', 'car_investments.update', 'car_investments.delete',
        'bike_investments.create', 'bike_investments.update', 'bike_investments.delete',
    ],
    # 与 can_view_car_investments 同理：仅供 legacy_permissions 下发前端
    'can_edit_car_investments': [
        'car_investments.create', 'car_investments.update', 'car_investments.delete',
    ],
    'can_edit_bike_investments': [
        'bike_investments.create', 'bike_investments.update', 'bike_investments.delete',
    ],
    'can_edit_car_project_files': [
        'car_project_files.create', 'car_project_files.update', 'car_project_files.delete',
    ],
    'can_edit_bike_project_files': [
        'bike_project_files.create', 'bike_project_files.update', 'bike_project_files.delete',
    ],
    'can_edit_documents': [
        'car_project_files.create', 'car_project_files.update', 'car_project_files.delete',
        'bike_project_files.create', 'bike_project_files.update', 'bike_project_files.delete',
    ],
    'can_edit_misc': ['misc.create', 'misc.update', 'misc.delete'],
    'can_edit_business_partners': ['partners.create', 'partners.update', 'partners.delete'],
    'can_manage_users': ['users.view', 'users.create', 'users.update', 'users.delete'],
    'can_edit_settings': ['settings.create', 'settings.update', 'settings.delete'],
}

# 全局开关作用于所有支持该动作的模块
IMPORT_MODULES = [code for code, _, actions in MODULES if 'import' in actions]
EXPORT_MODULES = [code for code, _, actions in MODULES if 'export' in actions]


def max_scope(a, b):
    """取两个范围中较大的一个"""
    ia = SCOPE_ORDER.index(a) if a in SCOPE_ORDER else 0
    ib = SCOPE_ORDER.index(b) if b in SCOPE_ORDER else 0
    return SCOPE_ORDER[max(ia, ib)]


def scope_rank(scope):
    """范围的大小序号，未知值按「无」处理

    权限矩阵里的值来自请求或历史数据，可能是拼错的范围名。直接
    ``SCOPE_ORDER.index`` 会抛 ValueError，把校验变成 500。
    """
    return SCOPE_ORDER.index(scope) if scope in SCOPE_ORDER else 0


def exceeds_permissions(matrix, ceiling):
    """列出超出上限的权限键

    返回 ``[(键, 请求范围, 上限范围), ...]``。用于「只能授予自己拥有的
    权限」——非超管新建角色、分配角色、勾选权限位时都要过这一关，
    否则有用户管理权的人可以造一个全权限角色分给自己，一步提权。
    """
    ceiling = ceiling or {}
    result = []
    for key, scope in (matrix or {}).items():
        if scope == 'none':
            continue
        allowed = ceiling.get(key, 'none')
        if scope_rank(scope) > scope_rank(allowed):
            result.append((key, scope, allowed))
    return result


def is_subset(matrix, ceiling):
    """判断一份权限矩阵是否被另一份完全覆盖"""
    return not exceeds_permissions(matrix, ceiling)


def describe_permission_key(key):
    """把 ``car_contracts.delete`` 转成「汽车合同·删除」，用于报错文案"""
    module, _, action = key.rpartition('.')
    return f'{MODULE_LABELS.get(module, module)}·{ACTION_LABELS.get(action, action)}'


def merge_permissions(*matrices):
    """合并多份权限矩阵，同一键取最大范围"""
    merged = {}
    for matrix in matrices:
        for key, scope in (matrix or {}).items():
            merged[key] = max_scope(merged.get(key, 'none'), scope)
    return merged


def legacy_matrix(profile):
    """把旧布尔位翻译成权限矩阵（兼容期使用）"""
    matrix = {}
    for field, keys in LEGACY_VIEW_MAP.items():
        if getattr(profile, field, False):
            for key in keys:
                matrix[key] = 'all'
    for field, keys in LEGACY_EDIT_MAP.items():
        if getattr(profile, field, False):
            for key in keys:
                matrix[key] = 'all'
    if getattr(profile, 'can_import', False):
        for code in IMPORT_MODULES:
            # 旧语义是「全局导入开关 + 该业务线可编辑」，两者同时成立才能导入。
            # 直接映射成 import=all 会让只有导入权限的人绕过业务线写权限。
            if any(
                matrix.get(f'{code}.{action}', 'none') != 'none'
                for action in ('create', 'update', 'delete')
            ):
                matrix[f'{code}.import'] = 'all'
    if getattr(profile, 'can_export', False):
        for code in EXPORT_MODULES:
            # 同理：导出需要全局导出开关 + 该业务线可查看
            if matrix.get(f'{code}.view', 'none') != 'none':
                matrix[f'{code}.export'] = 'all'
    return matrix


def full_matrix():
    """超级管理员：所有模块的所有动作都是全部范围"""
    return {
        f'{code}.{action}': 'all'
        for code, _, actions in MODULES
        for action in actions
    }


def get_profile(user):
    """取用户扩展信息，缺失时补建（历史用户可能没有）"""
    from .models import UserProfile

    if not user or not user.is_authenticated:
        return None
    try:
        return user.profile
    except (UserProfile.DoesNotExist, AttributeError):
        profile, _ = UserProfile.objects.get_or_create(user=user)
        return profile


def is_enabled():
    """权限总开关（settings.RBAC_ENABLED）

    关闭时所有登录用户拥有全部业务权限与全量数据范围；用户与角色管理
    仍只留给超级管理员——它控制谁能登录、谁能授权，不属于业务数据。
    """
    return getattr(settings, 'RBAC_ENABLED', True)


def permission_matrix(user):
    """计算用户的最终权限矩阵

    优先级：
    1. 权限总开关关闭 → 业务模块全量（用户管理仍归超管）
    2. 超级管理员 → 全量
    3. 有角色 → 所有角色的并集（取最大范围）
    4. 无角色 → 回退到旧布尔位

    第 4 条是兼容策略：迁移期间老用户不会被突然剥夺权限，
    等所有人都分配角色后即可移除。
    """
    if not user or not user.is_authenticated:
        return {}

    if not is_enabled():
        if user.is_superuser:
            return full_matrix()
        full = full_matrix()
        return {key: scope for key, scope in full.items()
                if not key.startswith('users.')}

    if user.is_superuser:
        return full_matrix()

    profile = get_profile(user)
    if profile is None:
        return {}

    roles = list(profile.roles.all())
    if roles:
        matrix = merge_permissions(*(role.permissions for role in roles))
    # 已启用角色体系但没分配角色 → 无权限。
    # 否则「分配过角色又清空」会回退到旧的布尔位（默认全开），反而提权。
    elif profile.rbac_enabled:
        matrix = {}
    else:
        matrix = legacy_matrix(profile)

    # 用户管理的全部权限只留给超级管理员：无论角色矩阵里怎么配。
    # users.view/create/update/delete 同时控制用户 CRUD、角色管理与
    # 密码重置处理，交给非超管等于把账号与授权权整个交出去。
    for key in [k for k in matrix if k.startswith('users.')]:
        del matrix[key]
    return matrix


def has_action(user, module, action):
    """判断用户是否可以对某模块执行某动作（不区分数据范围）"""
    matrix = permission_matrix(user)
    return matrix.get(f'{module}.{action}', 'none') != 'none'


def scope_of(user, module, action):
    """取某动作的数据范围，供二期查询过滤使用"""
    return permission_matrix(user).get(f'{module}.{action}', 'none')


def legacy_permissions(user):
    """把权限矩阵还原成旧布尔键

    前端路由守卫、菜单与现有页面都读这些键，保留它们可以让
    权限模型升级不影响已上线的界面。
    """
    matrix = permission_matrix(user)

    def allowed(module, action):
        return matrix.get(f'{module}.{action}', 'none') != 'none'

    def any_of(module, actions):
        return any(allowed(module, action) for action in actions)

    result = {}
    for field, keys in LEGACY_VIEW_MAP.items():
        result[field] = any(allowed(*key.rsplit('.', 1)) for key in keys)
    for field, keys in LEGACY_EDIT_MAP.items():
        # 编辑类只要有一个写动作可用就算「可编辑」，与旧的粗粒度语义一致
        result[field] = any(
            allowed(*key.rsplit('.', 1))
            for key in keys
            if not key.endswith('.view')
        )
    result['can_import'] = any(allowed(code, 'import') for code in IMPORT_MODULES)
    result['can_export'] = any(allowed(code, 'export') for code in EXPORT_MODULES)
    return result


def matrix_metadata(user=None):
    """前端矩阵编辑器所需的元数据

    带 ``user`` 时额外下发 ``ceiling``：该用户能授予的范围上限。前端据此
    把超出的选项灰掉，避免用户勾完一整张表、点保存才被拒。
    """
    data = {
        'modules': [
            {
                'code': code,
                'label': label,
                'actions': actions,
                'scopes': supported_scopes(code),
            }
            for code, label, actions in MODULES
        ],
        'actions': [{'code': code, 'label': label} for code, label in ACTIONS],
        'scopes': [
            {'code': code, 'label': SCOPE_LABELS[code]}
            for code in SCOPE_ORDER
        ],
    }
    if user is not None:
        data['is_superuser'] = bool(user.is_superuser)
        data['ceiling'] = full_matrix() if user.is_superuser else permission_matrix(user)
    return data


# ============================================================
# 内置角色
# ============================================================

def _grant(matrix, module, actions, scope='all'):
    for action in actions:
        if action in MODULE_ACTIONS.get(module, []):
            matrix[f'{module}.{action}'] = scope


def _build_admin():
    return full_matrix()


def _build_finance():
    m = {}
    _grant(m, 'dashboard', ['view', 'export'])
    for mod in ('car_projects', 'bike_projects'):
        _grant(m, mod, ['view'])
    for mod in ('car_contracts', 'bike_contracts'):
        _grant(m, mod, ['view', 'export'])
    for mod in ('car_project_files', 'bike_project_files'):
        _grant(m, mod, ['view', 'export'])
    _grant(m, 'misc', ['view', 'export'])
    for mod in ('car_settlements', 'bike_settlements'):
        _grant(m, mod, ['view', 'create', 'update', 'delete', 'import', 'export'])
    for mod in ('car_investments', 'bike_investments'):
        _grant(m, mod, ['view', 'create', 'update', 'delete', 'export'])
    _grant(m, 'partners', ['view'])
    _grant(m, 'logs', ['view', 'export'])
    # 财务需要维护费用类型（不授予删除，避免误删被引用的类型）
    _grant(m, 'settings', ['view', 'create', 'update'])
    return m


def _build_operator():
    m = {}
    _grant(m, 'dashboard', ['view'])
    for mod in ('car_projects', 'bike_projects'):
        _grant(m, mod, ['view', 'create', 'update'])
    for mod in ('car_contracts', 'bike_contracts'):
        _grant(m, mod, ['view', 'create', 'update'])
    for mod in ('car_project_files', 'bike_project_files'):
        _grant(m, mod, ['view', 'create', 'update'])
    _grant(m, 'misc', ['view', 'create', 'update'])
    for mod in ('car_settlements', 'bike_settlements'):
        _grant(m, mod, ['view'])
    for mod in ('car_investments', 'bike_investments'):
        _grant(m, mod, ['view'])
    _grant(m, 'partners', ['view'])
    return m


def _build_viewer():
    m = {}
    for code, _, actions in MODULES:
        if code == 'users':
            continue
        for action in actions:
            if action in ('view', 'export'):
                m[f'{code}.{action}'] = 'all'
    return m


BUILTIN_ROLES = [
    {
        'code': 'admin',
        'name': '管理员',
        'description': '全部模块的完整权限，含用户管理',
        'permissions': _build_admin(),
        'sort_order': 10,
    },
    {
        'code': 'finance',
        'name': '财务',
        'description': '结算与投入可编辑，合同只读可导出',
        'permissions': _build_finance(),
        'sort_order': 20,
    },
    {
        'code': 'operator',
        'name': '业务员',
        'description': '项目与合同可录入修改，不能删除',
        'permissions': _build_operator(),
        'sort_order': 30,
    },
    {
        'code': 'viewer',
        'name': '只读',
        'description': '全部数据只读，可导出',
        'permissions': _build_viewer(),
        'sort_order': 40,
    },
]


def assign_legacy_role(profile):
    """按旧布尔位推断最接近的内置角色

    迁移时使用：权限全开 → 管理员；能编辑结算 → 财务；
    能编辑合同/项目 → 业务员；其余 → 只读。
    """
    if profile.can_manage_users:
        return 'admin'
    if profile.can_edit_car_settlements or profile.can_edit_bike_settlements:
        return 'finance'
    if (
        profile.can_edit_car_contracts or profile.can_edit_bike_contracts
        or profile.can_edit_car_projects or profile.can_edit_bike_projects
    ):
        return 'operator'
    return 'viewer'
