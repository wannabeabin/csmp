"""
认证相关 API：登录、登出、获取当前用户信息
"""
import logging
from datetime import timedelta

from drf_spectacular.utils import extend_schema, OpenApiTypes
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.authtoken.models import Token
from rest_framework.throttling import ScopedRateThrottle

from .models import OperationLog, PasswordResetRequest, UserProfile
from .password_reset_api import _seal_temp_password
from . import rbac

logger = logging.getLogger(__name__)


def get_user_permissions(user):
    """旧版权限键（can_*），由角色权限矩阵推导

    前端路由守卫、菜单与已上线页面都读这些键，保留可以避免
    权限模型升级时大面积改动界面。
    """
    return rbac.legacy_permissions(user)


def get_permission_matrix(user):
    """动作级权限矩阵：{``<模块>.<动作>``: 范围}"""
    return rbac.permission_matrix(user)


def get_roles(user):
    try:
        return [
            {'id': r.id, 'code': r.code, 'name': r.name}
            for r in user.profile.roles.all()
        ]
    except (UserProfile.DoesNotExist, AttributeError):
        return []


class LoginView(APIView):
    """登录 — 返回 Token 和用户信息"""
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'login'

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        username = request.data.get('username')
        password = request.data.get('password')

        # 非字符串的密码会让 ModelBackend 在「用户不存在」分支走
        # set_password 而抛 TypeError 500，但「用户存在」分支只会返回 401，
        # 形成稳定的用户名枚举信号；同时匿名请求可被稳定打出 500
        if not isinstance(username, str) or not isinstance(password, str):
            return Response(
                {'error': '用户名或密码格式不正确'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not username or not password:
            return Response(
                {'error': '请输入用户名和密码'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = authenticate(request, username=username, password=password)
        if not user:
            # Django 的 ModelBackend 会直接拒绝未激活账号（authenticate 返回 None），
            # 所以「账号已被禁用」分支原本永远命中不到。
            # 这里只在密码正确的前提下补判一次，避免无条件暴露账号是否存在。
            candidate = User.objects.filter(username=username).first()
            if candidate and candidate.check_password(password) and not candidate.is_active:
                return Response(
                    {'error': '账号已被禁用'},
                    status=status.HTTP_403_FORBIDDEN,
                )
            return Response(
                {'error': '用户名或密码错误'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        # 临时密码只能在一周内使用，且用过即从库里清掉：
        # 原实现只在申请列表里隐藏 7 天后的明文，认证侧没有过期判断，
        # 数据库里的明文也永久保留，泄露后可以长期登录
        # 库中存的是签名封装值；同时匹配明文分支以兼容升级前的历史记录
        temp_req = PasswordResetRequest.objects.filter(
            requester=user, status='approved',
        ).filter(
            Q(temp_password=_seal_temp_password(password)) | Q(temp_password=password)
        ).order_by('-handled_at').first()
        if temp_req:
            deadline = timezone.now() - timedelta(days=7)
            if temp_req.handled_at and temp_req.handled_at < deadline:
                return Response(
                    {'error': '临时密码已过期，请重新提交密码重置申请'},
                    status=status.HTTP_401_UNAUTHORIZED,
                )
            PasswordResetRequest.objects.filter(pk=temp_req.pk).update(temp_password='')

        # 生成/获取 Token
        token, created = Token.objects.get_or_create(user=user)
        if not created:
            # 重新登录即续期。Token.created 是 auto_now_add，get_or_create
            # 不会刷新它；不更新的话有效期始终从第一次登录算起，
            # 天天使用的账号也会在第 30 天被强制踢下线。
            Token.objects.filter(pk=token.pk).update(created=timezone.now())
            token.refresh_from_db(fields=['created'])

        # 确保有 profile
        profile, _ = UserProfile.objects.get_or_create(user=user)

        return Response({
            'token': token.key,
            'user': {
                'id': user.id,
                'username': user.username,
                'real_name': profile.real_name or user.username,
                'email': user.email,
                'is_staff': user.is_staff,
                'is_superuser': user.is_superuser,
            },
            'permissions': get_user_permissions(user),
            'matrix': get_permission_matrix(user),
            'roles': get_roles(user),
        })


class LogoutView(APIView):
    """登出 — 销毁 Token"""
    permission_classes = [IsAuthenticated]

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        try:
            request.user.auth_token.delete()
        except Token.DoesNotExist:
            pass
        return Response({'message': '登出成功'})


class UserInfoView(APIView):
    """获取当前用户信息和权限"""
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        user = request.user
        profile, _ = UserProfile.objects.get_or_create(user=user)

        return Response({
            'user': {
                'id': user.id,
                'username': user.username,
                'real_name': profile.real_name or user.username,
                'email': user.email,
                'is_staff': user.is_staff,
                'is_superuser': user.is_superuser,
            },
            'permissions': get_user_permissions(user),
            'matrix': get_permission_matrix(user),
            'roles': get_roles(user),
        })

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    def put(self, request):
        """修改当前用户基本信息（姓名、密码等）"""
        user = request.user
        profile, _ = UserProfile.objects.get_or_create(user=user)

        real_name = request.data.get('real_name')
        email = request.data.get('email')
        old_password = request.data.get('old_password')
        new_password = request.data.get('new_password')

        if real_name is not None:
            profile.real_name = real_name
        if email is not None:
            user.email = email

        # 修改密码
        if old_password and new_password:
            if not user.check_password(old_password):
                return Response(
                    {'error': '原密码错误'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                validate_password(new_password, user=user)
            except DjangoValidationError as exc:
                return Response(
                    {'error': '；'.join(exc.messages)},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user.set_password(new_password)
            user.save()
            # 密码变更后旧令牌一律作废，强制重新登录
            Token.objects.filter(user=user).delete()
            profile.save()

            # 改密属于账号安全操作，必须留痕；审计失败不影响改密结果
            try:
                OperationLog.log(
                    request, 'update', 'user_profiles', user.id,
                    record_desc=f'修改密码：{user.username}',
                    changes={'password': ['已修改', '已修改']},
                )
            except Exception:
                logger.warning('修改密码操作日志写入失败（%s）', user.username, exc_info=True)

            return Response({'message': '密码修改成功，请重新登录'})

        user.save()
        profile.save()
        return Response({
            'message': '更新成功',
            'user': {
                'id': user.id,
                'username': user.username,
                'real_name': profile.real_name or user.username,
                'email': user.email,
            },
        })
