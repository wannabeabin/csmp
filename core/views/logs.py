"""操作日志视图"""

from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ..models import OperationLog
from ..permissions import HasModelPermission
from ..platform.excel import ExcelExportMixin
from ..platform.scoping import ScopedQuerysetMixin
from ..serializers import OperationLogSerializer


# ============================================================
# 操作日志 API
# ============================================================

@extend_schema(tags=['系统'])
class OperationLogViewSet(ExcelExportMixin, ScopedQuerysetMixin, viewsets.ReadOnlyModelViewSet):
    """操作日志 API（只读）"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    PERM_MODULE = 'logs'
    queryset = OperationLog.objects.all()
    serializer_class = OperationLogSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    # created_at 用区间筛选：前端按「起止日期」传 created_at__gte/lte。
    # 之前只列了 action/table_name/user，django-filter 会静默丢掉
    # 未声明的参数，日期筛选看起来生效、实际返回全部日志。
    filterset_fields = {
        'action': ['exact'],
        'table_name': ['exact'],
        'user': ['exact'],
        'created_at': ['gte', 'lte'],
    }
    search_fields = ['username', 'record_desc', 'ip_address']
    ordering_fields = ['created_at']
    ordering = ['-created_at']

    EXPORT_COLUMNS = [
        ('username', '操作人'),
        ('action_display', '操作类型'),
        ('table_name_display', '表名'),
        ('record_id', '记录ID'),
        ('record_desc', '记录描述'),
        ('ip_address', 'IP地址'),
        ('created_at', '操作时间'),
    ]
    EXPORT_FILENAME = '操作日志导出'

    @action(detail=False, methods=['get'], url_path='by-table')
    def by_table(self, request):
        """查询某张表某条记录的操作历史"""
        table_name = request.query_params.get('table_name')
        record_id = request.query_params.get('record_id')
        if not table_name or not record_id:
            return Response(
                {'error': '请提供 table_name 和 record_id 参数'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            record_id = int(record_id)
        except (TypeError, ValueError):
            # record_id 是整数列，直接把 'abc' 丢给 ORM 在 PG 上会 500
            return Response(
                {'error': 'record_id 必须是整数'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # record_id 是 32 位整数列，超出 int4 的取值在 PG/MySQL 上同样会 500
        if not 1 <= record_id <= 2147483647:
            return Response(
                {'error': 'record_id 超出有效范围'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        queryset = self.get_queryset().filter(
            table_name=table_name,
            record_id=record_id,
        )
        # 一条记录被反复编辑时历史可能很长，与列表接口保持同样的分页
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)
