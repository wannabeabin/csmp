"""Excel 导出公共能力：单元格转义、行数上限、金额汇总、列表导出。

不依赖任何业务视图，只依赖 DRF 的 ViewSet 接口与权限函数；业务模块通过
Mixin 组合获得导出能力，不再被迫继承审计或文件上传。
"""

from __future__ import annotations

import logging
from datetime import datetime
from urllib.parse import quote

from django.http import HttpResponse
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response

from ..permissions import user_has_perm

logger = logging.getLogger(__name__)

# 单次导出的行数上限：openpyxl 会把整张表放在内存里，几十万行足以
# 让 worker 被 OOM 杀掉。超过上限时返回 400，让用户先缩小筛选范围。
MAX_EXPORT_ROWS = 50000


def excel_text(value):
    """把文本转成安全的 Excel 单元格内容

    openpyxl 会把以 = 开头的字符串写成真正的公式（data_type='f'），
    用户可控的备注、名称里写入 =HYPERLINK(...) 会在管理员打开导出表时
    执行；+ - @ 开头的值在部分表格软件里也会被当作公式起手符。
    前置单引号强制按文本展示。
    """
    text = str(value)
    if text.startswith(('=', '+', '-', '@')):
        return "'" + text
    return text


class AmountSummaryMixin:
    """列表接口附带「筛选后全量」金额合计

    前端拿当前页数据相加，会把某一页的合计当成总额（翻页数字就变），
    所以合计必须由后端对筛选后的整个查询集聚合。
    """

    SUMMARY_AMOUNT_FIELD = 'amount'
    # 有「是否已付」布尔字段时，额外给出已付/未付小计
    SUMMARY_PAID_FIELD = None

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            response = self.get_paginated_response(serializer.data)
        else:
            serializer = self.get_serializer(queryset, many=True)
            response = Response(serializer.data)

        field = self.SUMMARY_AMOUNT_FIELD
        aggregate_kwargs = {'total_amount': Sum(field)}
        if self.SUMMARY_PAID_FIELD:
            aggregate_kwargs['paid_amount'] = Sum(field, filter=Q(**{self.SUMMARY_PAID_FIELD: True}))
            aggregate_kwargs['unpaid_amount'] = Sum(field, filter=Q(**{self.SUMMARY_PAID_FIELD: False}))

        aggregate = queryset.aggregate(**aggregate_kwargs)
        summary = {'count': queryset.count()}
        summary.update({key: float(value or 0) for key, value in aggregate.items()})

        # 分页响应是 dict；未分页时是 list，此时不附加摘要，前端自行回退
        if isinstance(response.data, dict):
            response.data['summary'] = summary
        return response


class ExcelExportMixin:
    """把当前查询结果导出为 Excel

    依赖子类的 EXPORT_COLUMNS（字段名, 表头）与 EXPORT_FILENAME。
    只读视图也可复用，避免每个类各写一份导出实现。
    """

    # 需要以数值写入 Excel 的列：金额、数量这类列若写成文本，
    # 用户拿到表后无法直接求和，等于把汇总又推回给人工。
    EXPORT_NUMERIC_FIELDS = ()

    @action(detail=False, methods=['get'], url_path='export-excel')
    def export_excel(self, request):
        """导出当前查询结果为 Excel — 使用与 list 相同的过滤/搜索/排序逻辑"""
        import io
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill

        # 检查导出权限：全局开关 + 模块动作，与 /export/ 旧接口同口径。
        # 只查全局开关的话，「只有日志导出权」的用户能对任何业务线点导出，
        # 虽有数据范围兜底（空集），报 403 比导出一张空表更明确。
        if not user_has_perm(request.user, 'can_export'):
            return Response({'error': '没有导出权限'}, status=status.HTTP_403_FORBIDDEN)
        module = getattr(self, 'PERM_MODULE', None)
        if module:
            from ..rbac import has_action
            if not has_action(request.user, module, 'export'):
                return Response(
                    {'error': '没有该业务线的导出权限'},
                    status=status.HTTP_403_FORBIDDEN,
                )
            # 导出范围不能宽于查看范围：只给 export=all、view=own 的角色
            # 否则能导出全表（含银行账号），列表里却只看得到本人数据
            if not has_action(request.user, module, 'view'):
                return Response(
                    {'error': '没有该业务线的查看权限'},
                    status=status.HTTP_403_FORBIDDEN,
                )

        # 获取过滤后的查询集（与 list 使用相同的过滤逻辑）
        queryset = self.filter_queryset(self.get_queryset())
        if module:
            from ..scoping import scope_queryset
            # get_queryset() 按 export 范围裁剪过，这里再按 view 范围收一次
            queryset = scope_queryset(queryset, request.user, module, 'view')

        # 序列化数据
        total = queryset.count()
        if total > MAX_EXPORT_ROWS:
            return Response(
                {'error': (
                    f'本次导出 {total} 行，超过单次上限 {MAX_EXPORT_ROWS} 行；'
                    '请缩小筛选范围后重试'
                )},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = self.get_serializer(queryset, many=True)
        data = serializer.data

        # 生成 Excel
        wb = Workbook()
        ws = wb.active
        ws.title = '数据导出'

        # 写表头
        headers = [col[1] for col in self.EXPORT_COLUMNS]
        ws.append(headers)

        # 写数据
        for row_data in data:
            row = []
            for field_name, _ in self.EXPORT_COLUMNS:
                val = row_data.get(field_name, '')
                if val is None:
                    val = ''
                elif isinstance(val, bool):
                    val = '是' if val else '否'
                elif isinstance(val, datetime):
                    # openpyxl 不接受带时区的 datetime，转本地时区后去掉 tzinfo
                    val = timezone.localtime(val).replace(tzinfo=None) if timezone.is_aware(val) else val
                elif field_name in self.EXPORT_NUMERIC_FIELDS and str(val).strip():
                    try:
                        val = float(val)
                    except (TypeError, ValueError):
                        val = excel_text(val)
                else:
                    val = excel_text(val)
                row.append(val)
            ws.append(row)

        # 表头样式
        header_font = Font(bold=True, color='FFFFFF')
        header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
        for col in range(1, len(self.EXPORT_COLUMNS) + 1):
            cell = ws.cell(row=1, column=col)
            cell.font = header_font
            cell.fill = header_fill
            ws.column_dimensions[cell.column_letter].width = 18

        # 写入响应
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        today = timezone.localdate().strftime('%Y%m%d')
        filename = f'{self.EXPORT_FILENAME}_{today}.xlsx'
        encoded = quote(filename)

        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f"attachment; filename*=UTF-8''{encoded}"
        return response
