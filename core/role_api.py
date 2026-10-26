"""
角色管理 API

角色是一组动作级权限的预设组合。用户可分配多个角色，
最终权限取并集（范围取最大值）。
"""
from django.db.models import Count
from rest_framework import serializers, status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from . import rbac
from .models import Role, OperationLog
from .permissions import HasActionPermission


class RoleSerializer(serializers.ModelSerializer):
    user_count = serializers.SerializerMethodField()

    class Meta:
        model = Role
        fields = [
            'id', 'code', 'name', 'description', 'permissions',
            'is_system', 'sort_order', 'user_count', 'created_at', 'updated_at',
        ]
        read_only_fields = ['is_system', 'created_at', 'updated_at', 'user_count']

    def get_user_count(self, obj) -> int:
        # 列表接口已用 annotate 批量统计，避免每个角色各打一次 COUNT
        annotated = getattr(obj, 'user_count', None)
        if annotated is not None:
            return annotated
        return obj.users.count()

    def validate_permissions(self, value):
        """只接受已定义的模块与动作，范围值必须合法"""
        if not isinstance(value, dict):
            raise serializers.ValidationError('权限矩阵必须是对象')

        cleaned = {}
        for key, scope in value.items():
            if not isinstance(key, str) or '.' not in key:
                raise serializers.ValidationError(f'权限键格式错误：{key}')
            module, action = key.rsplit('.', 1)
            if module not in rbac.MODULE_ACTIONS:
                raise serializers.ValidationError(f'未知模块：{module}')
            if action not in rbac.MODULE_ACTIONS[module]:
                raise serializers.ValidationError(f'模块 {module} 不支持动作 {action}')
            if scope not in rbac.SCOPE_ORDER:
                raise serializers.ValidationError(f'未知范围：{scope}')
            # 只有项目归属的模块才支持按人/按部门过滤。给「杂项备查」配
            # 「本业务线」之类会退化成全部可见，与界面上表达的范围不符。
            if scope not in rbac.supported_scopes(module):
                supported = '、'.join(
                    rbac.SCOPE_LABELS[item]
                    for item in rbac.supported_scopes(module)
                )
                raise serializers.ValidationError(
                    f'模块「{rbac.MODULE_LABELS.get(module, module)}」'
                    f'只支持范围：{supported}'
                )
            # none 不落库，保持矩阵精简
            if scope != 'none':
                cleaned[key] = scope

        self._check_grantable(cleaned)
        return cleaned

    def _check_grantable(self, cleaned):
        """非超管只能授出自己拥有的权限

        更新角色时允许「保持不变或降权」，哪怕该键原本就超出自己的权限
        —— 否则一个只有只读权限的管理员，连给角色改个备注都做不到。
        但新增键、抬高范围一律拒绝，堵住「造一个全权限角色分给自己」。
        """
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if user is None or not user.is_authenticated or user.is_superuser:
            return

        ceiling = rbac.permission_matrix(user)
        previous = (self.instance.permissions or {}) if self.instance is not None else {}
        blocked = []
        for key, scope in cleaned.items():
            if rbac.scope_rank(scope) <= rbac.scope_rank(ceiling.get(key, 'none')):
                continue
            if rbac.scope_rank(scope) <= rbac.scope_rank(previous.get(key, 'none')):
                continue
            blocked.append((key, scope, ceiling.get(key, 'none')))

        if not blocked:
            return
        detail = '、'.join(
            f'{rbac.describe_permission_key(key)}'
            f'（想授「{rbac.SCOPE_LABELS.get(scope, scope)}」，'
            f'你最高「{rbac.SCOPE_LABELS.get(allowed, "无")}」）'
            for key, scope, allowed in blocked
        )
        raise serializers.ValidationError(
            f'不能授予自己没有的权限：{detail}'
        )

    def validate_code(self, value):
        if self.instance and self.instance.is_system and self.instance.code != value:
            raise serializers.ValidationError('系统内置角色不允许修改编码')
        return value

    def update(self, instance, validated_data):
        # 内置角色可以调整权限，但不能改编码
        if instance.is_system:
            validated_data.pop('code', None)
        return super().update(instance, validated_data)


class RoleViewSet(viewsets.ModelViewSet):
    """角色管理"""

    permission_classes = [IsAuthenticated, HasActionPermission]
    PERM_MODULE = 'users'

    queryset = Role.objects.all()
    serializer_class = RoleSerializer

    def get_queryset(self):
        # 列表要展示每个角色的用户数，逐行 users.count() 是 N+1
        return Role.objects.annotate(user_count=Count('users', distinct=True))

    def perform_create(self, serializer):
        role = serializer.save()
        OperationLog.log(
            self.request, 'create', 'roles', role.id, role.name,
            {'permissions': role.permissions},
        )

    def perform_update(self, serializer):
        before = dict(serializer.instance.permissions or {})
        role = serializer.save()
        OperationLog.log(
            self.request, 'update', 'roles', role.id, role.name,
            {'permissions': {'old': before, 'new': role.permissions}},
        )

    def perform_destroy(self, instance):
        # 先记日志再删除，角色名冗余保留在日志里
        OperationLog.log(
            self.request, 'delete', 'roles', instance.id, instance.name,
            {'permissions': instance.permissions},
        )
        super().perform_destroy(instance)

    def _guard_escalation(self, permissions):
        """非超管不得创建或修改出带「用户管理」权限的角色

        这一条比「权限子集」更严：即使某人自己有 users.view，也不允许
        把它授出去。用户管理是横向提权的入口，只留给超管。
        """
        user = self.request.user
        if user.is_superuser:
            return True
        # 类型不对时交给序列化器报 400，这里不能对列表/字符串调 startswith
        if not isinstance(permissions, dict):
            return True
        return not any(key.startswith('users.') for key in permissions)

    def create(self, request, *args, **kwargs):
        if not self._guard_escalation(request.data.get('permissions')):
            return Response(
                {'error': '不能创建包含用户管理权限的角色'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        # 内置角色（admin/finance/operator/viewer）只允许超管维护：
        # 否则有 users.update 的人可以把 viewer 改成全业务权限再分配给自己，
        # 绕过「不能授予 users.*」的限制实现提权。
        if instance.is_system and not request.user.is_superuser:
            return Response(
                {'error': '内置角色只能由超级管理员修改'},
                status=status.HTTP_403_FORBIDDEN,
            )
        if not self._guard_escalation(request.data.get('permissions')):
            return Response(
                {'error': '不能授予用户管理权限'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.is_system:
            return Response(
                {'error': '系统内置角色不能删除'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if instance.users.exists():
            return Response(
                {'error': f'该角色还有 {instance.users.count()} 个用户，请先解除分配'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)
