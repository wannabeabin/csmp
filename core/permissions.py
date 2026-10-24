"""
动作级权限校验

权限模型见 ``core/rbac.py``：权限键为 ``<模块>.<动作>``，值为数据范围。
视图只需声明 ``PERM_MODULE``，由本模块把 HTTP 方法与 ViewSet action
映射成具体动作：

- list / retrieve / options / by_* / download_file → view
- create / batch_create                            → create
- update / partial_update / upload_file / remove_file → update
- destroy                                          → delete
- export_excel                                     → export

未声明 ``PERM_MODULE`` 的视图，若仍带旧的 ``VIEW_PERM`` / ``EDIT_PERM``，
回退到布尔位校验，避免改造过程中出现「漏改即放行」。
"""
from rest_framework.permissions import SAFE_METHODS, BasePermission

from . import rbac


ACTION_BY_METHOD = {
    'GET': 'view',
    'HEAD': 'view',
    'OPTIONS': 'view',
    'POST': 'create',
    'PUT': 'update',
    'PATCH': 'update',
    'DELETE': 'delete',
}

# ViewSet 自定义 action → 权限动作
VIEWSET_ACTION_MAP = {
    'list': 'view',
    'retrieve': 'view',
    'create': 'create',
    'batch_create': 'create',
    'update': 'update',
    'partial_update': 'update',
    'destroy': 'delete',
    'options': 'view',
    'project_options': 'view',
    'user_options': 'view',
    'active': 'view',
    'by_code': 'view',
    'by_contract_code': 'view',
    'by_project': 'view',
    'by_table': 'view',
    'download_file': 'view',
    'upload_file': 'update',
    'remove_file': 'update',
    'batch_update': 'update',
    'export_excel': 'export',
    'import_data': 'import',
}


def resolve_action(request, view):
    """把当前请求翻译成权限动作"""
    viewset_action = getattr(view, 'action', None)
    if viewset_action:
        if viewset_action in VIEWSET_ACTION_MAP:
            return VIEWSET_ACTION_MAP[viewset_action]
        # 未登记的自定义 action：读操作按 view，写操作按 update
        return 'view' if request.method in SAFE_METHODS else 'update'
    return ACTION_BY_METHOD.get(request.method, 'view')


def user_has_perm(user, perm_name):
    """兼容旧调用：接受 ``can_*`` 键名

    密码重置、导入导出等非 ViewSet 入口仍在用这种方式，
    内部统一走权限矩阵，避免新旧两套判断并存。
    """
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    return bool(rbac.legacy_permissions(user).get(perm_name, False))


class HasActionPermission(BasePermission):
    """按模块 + 动作校验权限"""

    message = '没有操作权限'

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False

        if user.is_superuser:
            return True

        module = getattr(view, 'PERM_MODULE', None)
        if module:
            return rbac.has_action(user, module, resolve_action(request, view))

        # 兼容期：仍声明旧权限位的视图按布尔位判断
        if request.method in SAFE_METHODS:
            required = getattr(view, 'VIEW_PERM', None)
        else:
            required = getattr(view, 'EDIT_PERM', None) or getattr(view, 'VIEW_PERM', None)
        if required:
            return user_has_perm(user, required)

        # 既没有 PERM_MODULE 也没有旧权限位：按拒绝处理（fail-closed）。
        # 早前这里返回 True，新增视图只要忘记声明权限，就会对全体登录用户
        # 开放；宁可 403 让人发现漏配，也不能默认放行。
        return False


# 旧类名保留，外部引用不会断
HasModelPermission = HasActionPermission
