"""
系统选项字典 API

把后端定义的选项（类型字典、权限元数据、日志表名等）暴露给前端，
使前端下拉框的数据来源唯一，避免前后端各写一份导致不一致。
"""
from drf_spectacular.utils import extend_schema, OpenApiTypes
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from .models import BusinessType, UserProfile, OperationLog
from . import rbac
from django.db import connection
from django.utils import timezone
from rest_framework.permissions import AllowAny

# 权限分组：前端据此渲染配置表单，新增权限位只需改模型
PERMISSION_GROUP_TITLES = [
    ('view', '页面查看'),
    ('edit', '编辑权限'),
    ('other', '其他权限'),
]


def permission_groups():
    """按 can_view_ / can_edit_ / 其他 三组返回权限位元数据"""
    buckets = {key: [] for key, _ in PERMISSION_GROUP_TITLES}
    for field in UserProfile._meta.concrete_fields:
        if not field.name.startswith('can_'):
            continue
        if field.name.startswith('can_view_'):
            key = 'view'
        elif field.name.startswith('can_edit_'):
            key = 'edit'
        else:
            key = 'other'
        buckets[key].append({'name': field.name, 'label': str(field.verbose_name)})

    return [
        {'key': key, 'title': title, 'items': buckets[key]}
        for key, title in PERMISSION_GROUP_TITLES
        if buckets[key]
    ]


class BusinessTypeOptionsView(APIView):
    """类型字典选项 —— 结算、投入、文件性质、备查类型共用（仅启用项）

    scope 决定取哪一组，四类互不串台；业务表存的是 id，表单提交 id、
    展示用名称，因此这里只返回 id 与名称。
    """
    permission_classes = [IsAuthenticated]

    # 与 BusinessType.SCOPE_CHOICES 保持一致，避免拼错时静默回落到结算
    SCOPES = ('settlement', 'investment', 'project_file', 'misc')

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        scope = request.query_params.get('scope', 'settlement')
        if scope not in self.SCOPES:
            scope = 'settlement'
        items = list(
            BusinessType.objects.filter(is_active=True, scope=scope)
            .order_by('sort_order', 'id')
            .values('id', 'name')
        )
        return Response({'items': items, 'scope': scope})

class PermissionMetaView(APIView):
    """权限位元数据 —— 前端按此动态渲染用户权限配置表单"""
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response(permission_groups())


class OperationLogTableMetaView(APIView):
    """操作日志的表名选项 —— 数据源为 OperationLog.TABLE_CHOICES

    前端不再硬编码，新增业务表只需在模型 choices 里登记。
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response([
            {'value': value, 'label': label}
            for value, label in OperationLog.TABLE_CHOICES
        ])


class PermissionMatrixMetaView(APIView):
    """权限矩阵元数据 —— 模块、动作、范围定义 + 当前用户的授予上限

    前端角色编辑器据此渲染「模块 × 动作」表格，新增模块只改 rbac.MODULES；
    ceiling 用来把超出自己权限的选项灰掉，避免勾完保存才被拒。
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response(rbac.matrix_metadata(request.user))


class HealthView(APIView):
    """健康检查 — 供容器探活与监控轮询

    不做认证：探活请求不应该因为令牌过期而失败，也不应能读到业务数据。
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        db_ok = True
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1')
                cursor.fetchone()
        except Exception:
            db_ok = False

        return Response(
            {
                'status': 'ok' if db_ok else 'degraded',
                'database': 'ok' if db_ok else 'error',
                'version': '2.0.0',
                'time': timezone.now().isoformat(),
            },
            status=200 if db_ok else 503,
        )
