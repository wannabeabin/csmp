"""数据范围裁剪 Mixin：把 rbac 的范围落到 ViewSet 的 get_queryset。"""

from __future__ import annotations


class ScopedQuerysetMixin:
    """按角色的数据范围裁剪查询集

    读操作按 view 范围，写操作按 create/update/delete 各自的范围，
    这样「能看全部、但只能改自己的」也能准确表达。
    """

    def get_queryset(self):
        queryset = super().get_queryset()
        module = getattr(self, 'PERM_MODULE', None)
        if not module:
            return queryset

        from ..permissions import resolve_action
        from ..scoping import scope_queryset

        action = resolve_action(self.request, self)
        return scope_queryset(queryset, self.request.user, module, action)
