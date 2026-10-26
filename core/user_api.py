"""
用户管理 API — 管理员创建/编辑/删除用户，配置权限
"""
from drf_spectacular.utils import (
    extend_schema, extend_schema_view, OpenApiTypes, OpenApiParameter,
)
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.authtoken.models import Token

from .models import UserProfile, Role, OperationLog
from .permissions import HasActionPermission
from . import rbac


def _permission_fields():
    """UserProfile 上可配置的权限字段（can_ 前缀的布尔字段）"""
    return {
        f.name for f in UserProfile._meta.get_fields()
        if f.name.startswith('can_')
    }


PERMISSION_FIELDS = _permission_fields()

PERMISSION_LABELS = {
    f.name: str(f.verbose_name) for f in UserProfile._meta.get_fields()
    if f.name.startswith('can_')
}


def _apply_roles(profile, role_ids, operator):
    """分配角色

    两条限制，都是防提权：
    1. 非超管不能**新增**带「用户管理」权限的角色，否则可借角色把账号
       提升为同级管理员，绕过「只有超管能管用户」的限制
    2. 非超管只能授予权限不超出自己的角色 —— 否则有用户管理权的人可以
       先造一个全权限角色，再分给自己

    注意两个容易踩的坑：
    1. 不能静默丢弃越权角色 —— 前端编辑用户时会原样回传 role_ids，
       静默过滤等于把对方的管理员角色悄悄摘掉；这里直接 403。
    2. 用户身上已有的越权角色允许保留，只是不能再授予别人。
    """
    if role_ids is None:
        return
    if not isinstance(role_ids, (list, tuple)):
        raise ValidationError({'role_ids': '角色 ID 必须是数组'})
    try:
        ids = {int(rid) for rid in role_ids}
    except (TypeError, ValueError):
        # 静默 return 会让接口返回 200、角色却没变，调用方以为保存成功
        raise ValidationError({'role_ids': '角色 ID 必须是整数'})

    requested = list(Role.objects.filter(id__in=ids))
    missing = ids - {role.id for role in requested}
    if missing:
        # 不存在的 ID 不能当成「空角色」静默处理，否则会把已有角色清空
        ids_text = '、'.join(str(i) for i in sorted(missing))
        raise ValidationError({'role_ids': f'角色不存在：{ids_text}'})
    if operator.is_superuser:
        chosen = requested
    else:
        owned = set(profile.roles.values_list('id', flat=True)) if profile.pk else set()
        ceiling = rbac.permission_matrix(operator)
        chosen = []
        blocked_user = []
        blocked_scope = []
        for role in requested:
            if role.id not in owned:
                if any(
                    key.startswith('users.') for key in (role.permissions or {})
                ):
                    blocked_user.append(role)
                    continue
                if not rbac.is_subset(role.permissions, ceiling):
                    blocked_scope.append(role)
                    continue
            chosen.append(role)
        if blocked_user:
            raise PermissionDenied(
                '不能分配包含用户管理权限的角色：'
                f'{"、".join(r.name for r in blocked_user)}'
            )
        if blocked_scope:
            raise PermissionDenied(
                '不能分配超出自身权限范围的角色：'
                f'{"、".join(r.name for r in blocked_scope)}'
            )

    profile.roles.set(chosen)
    # 只有真正分配了角色、或本来就启用角色体系时才打开开关。
    # 老用户没有角色、权限完全依赖旧布尔位，前端编辑用户时会原样回传
    # 空的 role_ids；在这里无条件打开 rbac_enabled 会把他们原有权限清零。
    if chosen or profile.rbac_enabled:
        profile.rbac_enabled = True
        profile.save(update_fields=['rbac_enabled'])


def _role_payload(profile):
    roles = list(profile.roles.all())
    return {
        'roles': [
            {'id': r.id, 'code': r.code, 'name': r.name}
            for r in roles
        ],
        'role_ids': [r.id for r in roles],
    }


def _default_role_ids():
    """新建用户的默认角色：只读

    早前不传权限位时布尔位默认全为 True，新账号一建出来就能
    看到全部合同金额与银行账号。有角色体系后改为最小权限。
    """
    return list(Role.objects.filter(code='viewer').values_list('id', flat=True))


def _as_bool(value):
    """把请求里的布尔值统一解析

    bool('false') 会得到 True，直接转换会把「禁用用户」写成启用。
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ('1', 'true', 'yes', 'on')
    return bool(value)


def _apply_permissions(profile, perms):
    """把请求中的权限字典写入 profile

    只接受白名单内的字段。原先用 hasattr(profile, key) 放行任意属性，
    传入 {"id": 1} / {"user_id": 5} 之类会直接污染 profile 数据。
    """
    if not isinstance(perms, dict):
        return
    for key, value in perms.items():
        if key in PERMISSION_FIELDS:
            # 与 is_active 一样按字符串语义解析：bool('false') 是 True
            setattr(profile, key, _as_bool(value))


def _filter_grantable(operator, perms, profile=None):
    """校验布尔位授予：非超管只能打开自己拥有的权限位

    布尔位没有「范围」概念，打开即「全部」。因此要求操作者在映射到的
    每个权限键上都达到 all，才算拥有这一位。

    编辑已有用户时，原本就开着的位允许原样保留 —— 前端会把整份权限
    对象回传，否则改个姓名都会被拒。这里从「静默丢弃」改为「明确拒绝」：
    丢掉的权限会让管理员以为设置成功，实际没生效。
    """
    if operator.is_superuser or not isinstance(perms, dict):
        return perms

    ceiling = rbac.permission_matrix(operator)
    kept = set()
    if profile is not None and profile.pk and not profile._state.adding:
        kept = {f for f in PERMISSION_FIELDS if getattr(profile, f, False)}

    blocked = []
    for key, value in perms.items():
        if key not in PERMISSION_FIELDS or not _as_bool(value) or key in kept:
            continue
        mapped = rbac.LEGACY_VIEW_MAP.get(key) or rbac.LEGACY_EDIT_MAP.get(key)
        if not mapped:
            # can_import / can_export 要配合业务写权限才生效，不单独构成权限
            continue
        if all(
            rbac.scope_rank(ceiling.get(k, 'none')) >= rbac.scope_rank('all')
            for k in mapped
        ):
            continue
        blocked.append(key)

    if blocked:
        labels = '、'.join(PERMISSION_LABELS.get(k, k) for k in blocked)
        raise PermissionDenied(f'不能授予自己没有的权限：{labels}')
    return perms


def _find_user(pk):
    """按主键取用户

    非整数主键（如 ``/users/abc/``）会让 ``get(pk=...)`` 抛 ValueError，
    只捕获 DoesNotExist 会变成 500；这里统一当作「不存在」返回 404。
    """
    try:
        return User.objects.get(pk=pk)
    except (User.DoesNotExist, ValueError, TypeError):
        return None


@extend_schema_view(
    list=extend_schema(operation_id='users_list', responses=OpenApiTypes.OBJECT),
    create=extend_schema(
        operation_id='users_create',
        request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT,
    ),
    retrieve=extend_schema(
        operation_id='users_retrieve',
        parameters=[OpenApiParameter('pk', str, OpenApiParameter.PATH)],
        responses=OpenApiTypes.OBJECT,
    ),
    update=extend_schema(
        operation_id='users_update',
        parameters=[OpenApiParameter('pk', str, OpenApiParameter.PATH)],
        request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT,
    ),
    destroy=extend_schema(
        operation_id='users_destroy',
        parameters=[OpenApiParameter('pk', str, OpenApiParameter.PATH)],
        responses=OpenApiTypes.OBJECT,
    ),
    user_options=extend_schema(operation_id='users_options', responses=OpenApiTypes.OBJECT),
)
class UserViewSet(viewsets.ViewSet):
    """用户管理"""
    permission_classes = [IsAuthenticated, HasActionPermission]
    PERM_MODULE = 'users'
    # 供 schema 生成推断路径参数类型，运行时不使用
    queryset = User.objects.all()

    def _check_admin(self, request):
        """二次防护：任何用户管理动作都要求具备 users.view 或对应写权限

        实际的动作级校验由 HasActionPermission 完成，这里只兜住
        「漏改某个 action」的情况。
        """
        if request.user.is_superuser:
            return True
        if any(rbac.has_action(request.user, 'users', action)
               for action in ('view', 'create', 'update', 'delete')):
            return True
        raise PermissionDenied('没有用户管理权限')

    @action(detail=False, methods=['get'], url_path='options',
            permission_classes=[IsAuthenticated])
    def user_options(self, request):
        """轻量用户下拉：只要 id 与显示名，供项目负责人选择

        项目表单的负责人字段需要读用户列表，但业务员没有用户管理权限，
        因此单独开一个只读接口，不暴露账号状态与权限信息。
        方法名不能叫 options，否则会覆盖 DRF 的 APIView.options。
        """
        users = (
            User.objects.filter(is_active=True)
            .select_related('profile')
            .order_by('username')[:500]
        )
        result = []
        for user in users:
            profile = getattr(user, 'profile', None)
            result.append({
                'id': user.id,
                'username': user.username,
                'name': (profile.real_name or user.username) if profile else user.username,
            })
        return Response(result)
    def list(self, request):
        """用户列表（分页）"""
        self._check_admin(request)

        try:
            page = int(request.query_params.get('page', 1))
            page_size = int(request.query_params.get('page_size', 20))
        except (ValueError, TypeError):
            page, page_size = 1, 20
        page = max(page, 1)
        page_size = min(max(page_size, 1), 200)

        queryset = (
            User.objects.select_related('profile')
            .prefetch_related('profile__roles')
            .order_by('-date_joined')
        )
        total = queryset.count()
        start = (page - 1) * page_size
        users = list(queryset[start:start + page_size])

        # 历史用户可能没有 profile，批量补齐后再取一次，避免逐条 get_or_create
        missing = [u for u in users if getattr(u, 'profile', None) is None]
        if missing:
            UserProfile.objects.bulk_create(
                [UserProfile(user=u) for u in missing], ignore_conflicts=True,
            )
            users = list(queryset[start:start + page_size])

        result = []
        for u in users:
            profile = u.profile
            result.append({
                'id': u.id,
                'username': u.username,
                'real_name': profile.real_name or '',
                'email': u.email or '',
                'phone': profile.phone or '',
                'is_active': u.is_active,
                'is_staff': u.is_staff,
                'is_superuser': u.is_superuser,
                'date_joined': (
                    timezone.localtime(u.date_joined).strftime('%Y-%m-%d')
                    if u.date_joined else ''
                ),
                'permissions': rbac.legacy_permissions(u),
                **_role_payload(profile),
            })
        return Response({'count': total, 'results': result})
    def create(self, request):
        """创建用户"""
        self._check_admin(request)

        username = request.data.get('username')
        password = request.data.get('password')
        real_name = request.data.get('real_name', '')
        email = request.data.get('email', '')
        phone = request.data.get('phone', '')
        department = request.data.get('department', '')

        if not username or not password:
            return Response(
                {'error': '用户名和密码不能为空'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if User.objects.filter(username=username).exists():
            return Response(
                {'error': '用户名已存在'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 新建账号同样要过密码强度校验：改密码有校验、建号没有，
        # 等于给弱口令留了一个后门
        try:
            validate_password(password)
        except DjangoValidationError as exc:
            return Response(
                {'error': '；'.join(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 建号与授权放在同一事务里：角色分配被拒时要整体回滚，
        # 否则会留下一个没有 profile、也没有角色的半成品账号。
        with transaction.atomic():
            user = User.objects.create_user(
                username=username,
                password=password,
                email=email,
            )
            profile = UserProfile.objects.create(
                user=user,
                real_name=real_name,
                phone=phone,
                department=department,
            )

            # 角色优先；未指定角色也未传旧权限位时，默认只读，避免新账号默认全开
            role_ids = request.data.get('role_ids')
            perms = request.data.get('permissions')
            if role_ids is not None:
                _apply_roles(profile, role_ids, request.user)
            elif perms is not None:
                # 显式清零，不依赖模型默认值：请求里没传的位必须是关闭的，
                # 否则建号人只要绕开 role_ids，就能造出一个全权限账号
                for field in PERMISSION_FIELDS:
                    setattr(profile, field, False)
                _apply_permissions(
                    profile, _filter_grantable(request.user, perms, profile),
                )
            else:
                # 默认只读角色同样要过授予上限：建号人自己没有 viewer 的
                # 查看权限时不分配（新号启用角色体系、暂无权限，等超管配置），
                # 而不是让整个建号请求被 403 卡死
                try:
                    _apply_roles(profile, _default_role_ids(), request.user)
                except PermissionDenied:
                    _apply_roles(profile, [], request.user)
            profile.save()

        OperationLog.log(
            request, 'create', 'user_profiles', user.id,
            f'{user.username}（{real_name or "未填姓名"}）',
            {'roles': [role.code for role in profile.roles.all()]},
        )

        return Response({
            'message': '创建成功',
            'id': user.id,
            'username': user.username,
        }, status=status.HTTP_201_CREATED)
    def retrieve(self, request, pk=None):
        """获取单个用户详情"""
        self._check_admin(request)
        user = _find_user(pk)
        if user is None:
            return Response({'error': '用户不存在'}, status=status.HTTP_404_NOT_FOUND)

        profile, _ = UserProfile.objects.get_or_create(user=user)
        return Response({
            'id': user.id,
            'username': user.username,
            'real_name': profile.real_name or '',
            'email': user.email or '',
            'phone': profile.phone or '',
            'department': profile.department or '',
            'is_active': user.is_active,
            'is_staff': user.is_staff,
            'is_superuser': user.is_superuser,
            'permissions': rbac.legacy_permissions(user),
            **_role_payload(profile),
        })
    def update(self, request, pk=None):
        """更新用户信息和权限"""
        self._check_admin(request)
        user = _find_user(pk)
        if user is None:
            return Response({'error': '用户不存在'}, status=status.HTTP_404_NOT_FOUND)

        # 不能修改自己的管理员权限（防止把自己锁在外面）
        if user == request.user and not request.user.is_superuser:
            return Response(
                {'error': '不能修改自己的权限'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 普通管理员不得改动超级管理员账号，否则可重置超管密码直接接管系统
        if user.is_superuser and not request.user.is_superuser:
            return Response(
                {'error': '没有权限修改超级管理员账号'},
                status=status.HTTP_403_FORBIDDEN,
            )

        # 基本信息、角色、令牌放在同一事务里：角色先落库、基本信息后落库，
        # 中途失败会留下「角色已改、资料没改」的半更新状态。
        with transaction.atomic():
            profile, _ = UserProfile.objects.get_or_create(user=user)

            # 基本信息
            if 'real_name' in request.data:
                profile.real_name = request.data['real_name']
            if 'email' in request.data:
                user.email = request.data['email']
            if 'phone' in request.data:
                profile.phone = request.data['phone']
            if 'department' in request.data:
                profile.department = request.data['department']
            deactivated = False
            if 'is_active' in request.data:
                new_active = _as_bool(request.data['is_active'])
                # 不能禁用自己
                if user == request.user and not new_active:
                    return Response({'error': '不能禁用自己'}, status=status.HTTP_400_BAD_REQUEST)
                user.is_active = new_active
                deactivated = not new_active

            # 修改密码
            new_password = request.data.get('new_password')
            password_changed = False
            if new_password:
                try:
                    validate_password(new_password, user=user)
                except DjangoValidationError as exc:
                    return Response(
                        {'error': '；'.join(exc.messages)},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                user.set_password(new_password)
                password_changed = True

            # 角色优先；只传旧权限位时按布尔字段写入（兼容期）
            role_ids = request.data.get('role_ids')
            if role_ids is not None:
                _apply_roles(profile, role_ids, request.user)
            elif 'permissions' in request.data:
                _apply_permissions(
                    profile,
                    _filter_grantable(request.user, request.data['permissions'], profile),
                )

            user.save()
            profile.save()

            # 改密码或禁用账号后，旧令牌必须立刻作废
            if password_changed or deactivated:
                Token.objects.filter(user=user).delete()

        # 审计：只记录关键变更，避免把普通资料修改也写成噪音
        changes = {}
        if password_changed:
            changes['password'] = '已重置'
        if 'is_active' in request.data:
            changes['is_active'] = {'new': user.is_active}
        if role_ids is not None:
            changes['roles'] = {'new': [role.code for role in profile.roles.all()]}
        if changes:
            OperationLog.log(
                request, 'update', 'user_profiles', user.id,
                f'{user.username}（{profile.real_name or "未填姓名"}）', changes,
            )

        return Response({'message': '更新成功'})
    def destroy(self, request, pk=None):
        """删除用户"""
        self._check_admin(request)
        user = _find_user(pk)
        if user is None:
            return Response({'error': '用户不存在'}, status=status.HTTP_404_NOT_FOUND)

        if user == request.user:
            return Response({'error': '不能删除自己'}, status=status.HTTP_400_BAD_REQUEST)

        if user.is_superuser and not request.user.is_superuser:
            return Response({'error': '没有权限删除超级管理员'}, status=status.HTTP_403_FORBIDDEN)

        # 先写审计再删除：删除后 username 字段仍冗余保留在日志里
        OperationLog.log(
            request, 'delete', 'user_profiles', user.id,
            f'{user.username}（{getattr(user.profile, "real_name", "") or "未填姓名"}）',
        )

        user.delete()
        return Response({'message': '删除成功'})
