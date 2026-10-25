"""
密码重置相关 API
- 用户提交重置申请（无需登录）
- 管理员查看申请列表、处理申请（重置密码/拒绝）
"""
from drf_spectacular.utils import extend_schema, OpenApiTypes
import logging
import secrets
import string
from datetime import timedelta
from django.contrib.auth.models import User
from django.core import signing
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework import status
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.exceptions import PermissionDenied
from rest_framework.authtoken.models import Token
from rest_framework.throttling import ScopedRateThrottle

from .models import OperationLog, PasswordResetRequest

logger = logging.getLogger(__name__)

# 临时密码在库中只保存签名封装后的值，避免数据库备份/误查泄露可直接登录的口令
TEMP_PASSWORD_SALT = 'csmp.password-reset.temp'


def _seal_temp_password(password):
    """把临时密码签名封装后入库（同一密码输出稳定，便于登录时反查）"""
    return signing.dumps(password, salt=TEMP_PASSWORD_SALT)


def _reveal_temp_password(value):
    """还原临时密码

    升级前写入的历史记录是明文，解密失败时按原值返回，保证仍能展示；
    新产生的记录都是封装值。
    """
    if not value:
        return None
    try:
        return signing.loads(value, salt=TEMP_PASSWORD_SALT)
    except signing.BadSignature:
        return value


def _write_log(request, req, action_desc, changes):
    """写操作日志；审计失败不能影响重置密码本身"""
    try:
        OperationLog.log(
            request,
            'update',
            'password_reset_requests',
            req.id,
            record_desc=f'{action_desc}：{req.requester.username}',
            changes=changes,
        )
    except Exception:
        logger.warning('密码重置操作日志写入失败（申请 #%s）', req.id, exc_info=True)


def _is_admin(user, action='view'):
    """检查是否具备处理密码重置的权限

    列表只要求 users.view，真正重置密码要求 users.update：
    只有查看权的人若能重置他人密码，等于绕过角色限制直接接管账号。
    """
    if user.is_superuser:
        return True
    from .rbac import has_action
    return has_action(user, 'users', action)


def _generate_temp_password(length=8):
    """生成随机临时密码"""
    alphabet = string.ascii_letters + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(length))


class PasswordResetRequestView(APIView):
    """提交密码重置申请（无需登录）"""
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'password-reset'

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        username = request.data.get('username')
        reason = request.data.get('reason', '')

        # 非字符串的 username/reason 会在 ORM 过滤或 reason[:500] 处抛
        # TypeError 500；且「用户名存在→500、不存在→200」可被用来枚举账号
        if not isinstance(username, str):
            return Response(
                {'error': '请输入用户名'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if reason is not None and not isinstance(reason, str):
            return Response(
                {'error': '申请原因格式不正确'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not username:
            return Response(
                {'error': '请输入用户名'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            # 安全考虑：不提示用户是否存在，直接返回成功
            return Response({
                'message': '申请已提交，管理员会尽快处理',
            })

        # 检查是否有待处理的申请，避免重复提交
        pending_count = PasswordResetRequest.objects.filter(
            requester=user,
            status='pending',
        ).count()
        if pending_count >= 3:
            # 静默丢弃，返回与成功一致的结果：
            # 若在此报错，攻击者可用「是否存在待处理申请」反推用户名是否有效
            return Response({'message': '申请已提交，管理员会尽快处理'})

        PasswordResetRequest.objects.create(
            requester=user,
            reason=reason[:500] if reason else '',
        )

        return Response({
            'message': '申请已提交，管理员会尽快处理',
        })


class PasswordResetListView(APIView):
    """管理员查看重置申请列表"""
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        if not _is_admin(request.user, 'view'):
            raise PermissionDenied('没有权限')

        status_filter = request.query_params.get('status', '')
        qs = PasswordResetRequest.objects.select_related(
            'requester', 'requester__profile', 'handled_by', 'handled_by__profile',
        ).order_by('-created_at')

        if status_filter in ('pending', 'approved', 'rejected'):
            qs = qs.filter(status=status_filter)

        # 分页
        try:
            page = int(request.query_params.get('page', 1))
            page_size = int(request.query_params.get('page_size', 20))
        except (ValueError, TypeError):
            page, page_size = 1, 20

        page = max(page, 1)
        page_size = min(max(page_size, 1), 200)
        total = qs.count()
        start = (page - 1) * page_size
        end = start + page_size
        items = qs[start:end]

        # 临时密码只在处理完成后 7 天内可查看，避免长期明文留存被翻出来
        reveal_deadline = timezone.now() - timedelta(days=7)

        result = []
        for req in items:
            profile = getattr(req.requester, 'profile', None)
            real_name = profile.real_name if profile and profile.real_name else ''
            handled_by_name = ''
            if req.handled_by:
                h_profile = getattr(req.handled_by, 'profile', None)
                handled_by_name = h_profile.real_name if h_profile and h_profile.real_name else req.handled_by.username

            result.append({
                'id': req.id,
                'requester_username': req.requester.username,
                'requester_real_name': real_name,
                'reason': req.reason,
                'status': req.status,
                'status_label': req.get_status_display(),
                'temp_password': (
                    _reveal_temp_password(req.temp_password)
                    if req.status == 'approved' and req.handled_at and req.handled_at >= reveal_deadline
                    else None
                ),
                'handled_by': handled_by_name,
                'handled_at': (
                    timezone.localtime(req.handled_at).strftime('%Y-%m-%d %H:%M')
                    if req.handled_at else ''
                ),
                'handle_remark': req.handle_remark,
                'created_at': timezone.localtime(req.created_at).strftime('%Y-%m-%d %H:%M'),
            })

        return Response({
            'count': total,
            'results': result,
            'pending_count': PasswordResetRequest.objects.filter(status='pending').count(),
        })


class PasswordResetHandleView(APIView):
    """管理员处理重置申请：重置密码或拒绝"""
    permission_classes = [IsAuthenticated]

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        if not _is_admin(request.user, 'update'):
            raise PermissionDenied('没有权限')

        try:
            req = PasswordResetRequest.objects.get(pk=pk)
        except PasswordResetRequest.DoesNotExist:
            return Response({'error': '申请不存在'}, status=status.HTTP_404_NOT_FOUND)

        # 普通管理员不得处理超级管理员的申请，否则可借「重置密码」接管超管账号
        if req.requester.is_superuser and not request.user.is_superuser:
            raise PermissionDenied('没有权限处理超级管理员的申请')

        if req.status != 'pending':
            return Response({'error': '该申请已处理'}, status=status.HTTP_400_BAD_REQUEST)

        action = request.data.get('action')  # 'approve' or 'reject'
        remark = request.data.get('remark', '')

        if action == 'approve':
            # 生成临时密码
            temp_pwd = _generate_temp_password()
            req.requester.set_password(temp_pwd)
            req.requester.save()
            # 重置密码后旧令牌立即作废，防止原持有者继续使用
            Token.objects.filter(user=req.requester).delete()

            req.status = 'approved'
            req.temp_password = _seal_temp_password(temp_pwd)
            req.handled_by = request.user
            req.handled_at = timezone.now()
            req.handle_remark = remark[:200]
            req.save()

            _write_log(request, req, '重置密码', {
                'status': ['pending', 'approved'],
                'requester': req.requester.username,
            })

            return Response({
                'message': '密码已重置',
                'temp_password': temp_pwd,
            })

        elif action == 'reject':
            req.status = 'rejected'
            req.handled_by = request.user
            req.handled_at = timezone.now()
            req.handle_remark = remark[:200]
            req.save()

            _write_log(request, req, '拒绝重置申请', {
                'status': ['pending', 'rejected'],
                'requester': req.requester.username,
                'remark': req.handle_remark,
            })

            return Response({'message': '已拒绝该申请'})

        else:
            return Response({'error': '无效操作'}, status=status.HTTP_400_BAD_REQUEST)
