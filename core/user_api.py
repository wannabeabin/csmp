"""
用户管理 API — 管理员创建/编辑/删除用户，配置权限
"""
from django.contrib.auth.models import User
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.exceptions import PermissionDenied

from .models import UserProfile


class UserViewSet(viewsets.ViewSet):
    """用户管理"""
    permission_classes = [IsAuthenticated]

    def _check_admin(self, request):
        """检查是否有用户管理权限"""
        if request.user.is_superuser:
            return True
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        if profile.can_manage_users:
            return True
        raise PermissionDenied('没有用户管理权限')

    def list(self, request):
        """用户列表"""
        self._check_admin(request)

        users = User.objects.all().order_by('-date_joined')
        result = []
        for u in users:
            profile, _ = UserProfile.objects.get_or_create(user=u)
            result.append({
                'id': u.id,
                'username': u.username,
                'real_name': profile.real_name or '',
                'email': u.email or '',
                'phone': profile.phone or '',
                'is_active': u.is_active,
                'is_staff': u.is_staff,
                'is_superuser': u.is_superuser,
                'date_joined': u.date_joined.strftime('%Y-%m-%d') if u.date_joined else '',
                'permissions': profile.get_permissions(),
            })
        return Response(result)

    def create(self, request):
        """创建用户"""
        self._check_admin(request)

        username = request.data.get('username')
        password = request.data.get('password')
        real_name = request.data.get('real_name', '')
        email = request.data.get('email', '')
        phone = request.data.get('phone', '')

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

        user = User.objects.create_user(
            username=username,
            password=password,
            email=email,
        )
        profile = UserProfile.objects.create(
            user=user,
            real_name=real_name,
            phone=phone,
        )

        # 权限配置
        perms = request.data.get('permissions', {})
        for key, value in perms.items():
            if hasattr(profile, key):
                setattr(profile, key, bool(value))
        profile.save()

        return Response({
            'message': '创建成功',
            'id': user.id,
            'username': user.username,
        }, status=status.HTTP_201_CREATED)

    def retrieve(self, request, pk=None):
        """获取单个用户详情"""
        self._check_admin(request)
        try:
            user = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({'error': '用户不存在'}, status=status.HTTP_404_NOT_FOUND)

        profile, _ = UserProfile.objects.get_or_create(user=user)
        return Response({
            'id': user.id,
            'username': user.username,
            'real_name': profile.real_name or '',
            'email': user.email or '',
            'phone': profile.phone or '',
            'is_active': user.is_active,
            'is_staff': user.is_staff,
            'is_superuser': user.is_superuser,
            'permissions': profile.get_permissions(),
        })

    def update(self, request, pk=None):
        """更新用户信息和权限"""
        self._check_admin(request)
        try:
            user = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({'error': '用户不存在'}, status=status.HTTP_404_NOT_FOUND)

        # 不能修改自己的管理员权限（防止把自己锁在外面）
        if user == request.user and not request.user.is_superuser:
            return Response(
                {'error': '不能修改自己的权限'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        profile, _ = UserProfile.objects.get_or_create(user=user)

        # 基本信息
        if 'real_name' in request.data:
            profile.real_name = request.data['real_name']
        if 'email' in request.data:
            user.email = request.data['email']
        if 'phone' in request.data:
            profile.phone = request.data['phone']
        if 'is_active' in request.data:
            # 不能禁用自己
            if user == request.user:
                return Response({'error': '不能禁用自己'}, status=status.HTTP_400_BAD_REQUEST)
            user.is_active = bool(request.data['is_active'])

        # 修改密码
        new_password = request.data.get('new_password')
        if new_password:
            user.set_password(new_password)

        # 权限配置（超管才能改超管权限）
        perms = request.data.get('permissions', {})
        for key, value in perms.items():
            if hasattr(profile, key):
                setattr(profile, key, bool(value))

        user.save()
        profile.save()

        return Response({'message': '更新成功'})

    def destroy(self, request, pk=None):
        """删除用户"""
        self._check_admin(request)
        try:
            user = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({'error': '用户不存在'}, status=status.HTTP_404_NOT_FOUND)

        if user == request.user:
            return Response({'error': '不能删除自己'}, status=status.HTTP_400_BAD_REQUEST)

        if user.is_superuser and not request.user.is_superuser:
            return Response({'error': '没有权限删除超级管理员'}, status=status.HTTP_403_FORBIDDEN)

        user.delete()
        return Response({'message': '删除成功'})
