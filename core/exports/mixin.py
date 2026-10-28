"""列表导出：把「当前查询结果」原样写成 Excel

导出的数据就是列表那一屏的数据——同一个 ``get_queryset()``（自带数据范围）、
同一个 ``filter_queryset()``（自带全部筛选与搜索）、同一个序列化器
（自带派生字段与枚举名称）。导出不另建查询，因此不会出现
「列表看不到、导出全都有」或「列表能筛、导出筛不到」的漂移。
"""

from __future__ import annotations

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response

from ..permissions import user_has_perm
from .excel import MAX_EXPORT_ROWS, cell_value, new_sheet, today_tag, xlsx_response


class ExcelExportMixin:
    """给 ViewSet 加一个 ``export-excel`` 动作

    子类只需声明 ``EXPORT_COLUMNS``（序列化器字段名, 表头），其余全部复用
    列表的查询链路。权限要求 ``<模块>.export`` 且不宽于 ``<模块>.view``。
    """

    # 需要以数值写入的列：金额、数量写成文本后无法直接求和
    EXPORT_NUMERIC_FIELDS = ()
    EXPORT_FILENAME = '数据导出'
    EXPORT_SHEET_TITLE = '数据导出'

    @action(detail=False, methods=['get'], url_path='export-excel')
    def export_excel(self, request):
        denied = self._check_export_permission(request)
        if denied is not None:
            return denied

        queryset = self.filter_queryset(self.get_queryset())
        module = getattr(self, 'PERM_MODULE', None)
        if module:
            from ..scoping import scope_queryset
            # get_queryset() 按 export 范围裁剪过，这里再按 view 范围收一次：
            # 只给 export=all、view=own 的角色不能借导出拿到全表
            queryset = scope_queryset(queryset, request.user, module, 'view')

        total = queryset.count()
        if total > MAX_EXPORT_ROWS:
            return Response(
                {'error': (
                    f'本次导出 {total} 行，超过单次上限 {MAX_EXPORT_ROWS} 行；'
                    '请缩小筛选范围后重试'
                )},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 走序列化器而不是模型属性：小区名称、费用类型名称、负责人用户名
        # 这些派生字段由序列化器给出，与页面看到的完全一致
        data = self.get_serializer(queryset, many=True).data
        columns = self.EXPORT_COLUMNS
        workbook, sheet = new_sheet(
            self.EXPORT_SHEET_TITLE, [label for _, label in columns],
        )
        for row_data in data:
            sheet.append([
                cell_value(row_data.get(name), numeric=name in self.EXPORT_NUMERIC_FIELDS)
                for name, _ in columns
            ])

        filename = f'{self.EXPORT_FILENAME}_{today_tag()}.xlsx'
        return xlsx_response(workbook, filename)

    def _check_export_permission(self, request):
        """返回 None 表示放行，否则返回拒绝响应

        全局开关只说明「这个账号能做导出」，还要确认「能导这条业务线」，
        否则只有日志导出权的人可以对任意业务线点导出。
        """
        if not user_has_perm(request.user, 'can_export'):
            return Response({'error': '没有导出权限'}, status=status.HTTP_403_FORBIDDEN)
        module = getattr(self, 'PERM_MODULE', None)
        if not module:
            return None
        from ..rbac import has_action
        if not has_action(request.user, module, 'export'):
            return Response(
                {'error': '没有该业务线的导出权限'},
                status=status.HTTP_403_FORBIDDEN,
            )
        if not has_action(request.user, module, 'view'):
            return Response(
                {'error': '没有该业务线的查看权限'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None
