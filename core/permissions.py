"""
细粒度权限校验

UserProfile 上定义了 22 项布尔权限。前端路由守卫只负责「不显示入口」，
真正的访问控制必须由后端执行 —— 否则任何登录用户都能绕过界面直接调用 API
读写全部数据，前端权限配置形同虚设。

用法：在 ViewSet 上声明 VIEW_PERM / EDIT_PERM，并把 HasModelPermission 加入
permission_classes：

    class FooViewSet(viewsets.ModelViewSet):
        VIEW_PERM = 'can_view_foo'
        EDIT_PERM = 'can_edit_foo'
        permission_classes = [IsAuthenticated, HasModelPermission]

未声明 VIEW_PERM / EDIT_PERM 的视图不做额外校验（仅需登录）。
"""
from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import UserProfile


def user_has_perm(user, perm_name):
    """判断用户是否具备指定权限（超级管理员恒为 True）"""
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    if not perm_name:
        return True

    try:
        profile = user.profile
    except (UserProfile.DoesNotExist, AttributeError):
        # 历史用户可能没有 UserProfile，兜底创建后再判断
        profile, _ = UserProfile.objects.get_or_create(user=user)

    return bool(getattr(profile, perm_name, False))


class HasModelPermission(BasePermission):
    """把 HTTP 方法映射到 ViewSet 声明的查看/编辑权限"""

    message = '没有操作权限'

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False

        # 超级管理员直接放行，避免每个视图重复判断
        if user.is_superuser:
            return True

        if request.method in SAFE_METHODS:
            required = getattr(view, 'VIEW_PERM', None)
        else:
            # 写操作优先看 EDIT_PERM，未声明时回退到 VIEW_PERM
            required = getattr(view, 'EDIT_PERM', None) or getattr(view, 'VIEW_PERM', None)

        if not required:
            return True
        return user_has_perm(user, required)
