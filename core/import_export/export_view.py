"""按筛选条件导出 Excel 的旧接口（结算页「按筛选导出」使用）。"""

from __future__ import annotations

import io
from datetime import datetime
from urllib.parse import quote

from django.db import models
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import OpenApiTypes, extend_schema
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..platform.excel import MAX_EXPORT_ROWS, excel_text
from .schema import (
    TYPE_MODULES,
    _check_type_perm,
    _export_fields,
    _get_fields_by_type,
    _get_model_by_type,
    type_name,
)


class ExportView(APIView):
    """按筛选条件导出 Excel"""
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, data_type):
        model_class = _get_model_by_type(data_type)
        base_fields = _get_fields_by_type(data_type)
        if not model_class or not base_fields:
            return Response({'error': '类型错误'}, status=status.HTTP_400_BAD_REQUEST)
        fields = _export_fields(data_type)

        # 检查权限：导出是模块级动作，不能只看全局开关 ——
        # 否则「能导项目」就等于「能导所有业务线」。
        if not _check_type_perm(request.user, data_type, 'export'):
            return Response({'error': '没有该业务线的导出权限'}, status=status.HTTP_403_FORBIDDEN)
        if not _check_type_perm(request.user, data_type, 'view'):
            return Response({'error': '没有该业务线的查看权限'}, status=status.HTTP_403_FORBIDDEN)

        # 构造查询（支持简单筛选）
        queryset = model_class.objects.all()
        if data_type in ('car-settlements', 'bike-settlements'):
            queryset = queryset.select_related('project', 'fee_type')
        elif data_type in ('car-projects', 'bike-projects'):
            queryset = queryset.select_related('owner')
        else:
            queryset = queryset.select_related('project')

        # 数据范围：导出口径必须与列表一致，否则会出现「列表看不到、导出全都有」
        from ..scoping import scope_queryset
        module = TYPE_MODULES.get(data_type)
        if module:
            queryset = scope_queryset(queryset, request.user, module, 'view')

        # 支持按项目名称筛选
        project_name = request.query_params.get('project_name')
        if project_name:
            if data_type in ('car-projects', 'bike-projects'):
                queryset = queryset.filter(project_name__icontains=project_name)
            else:
                queryset = queryset.filter(project__project_name__icontains=project_name)

        # 合同：按状态、类型筛选
        if data_type in ('car-contracts', 'bike-contracts'):
            status_val = request.query_params.get('status')
            contract_type = request.query_params.get('contract_type')
            if status_val:
                queryset = queryset.filter(status=status_val)
            if contract_type:
                queryset = queryset.filter(contract_type=contract_type)

        # 结算：按费用类型、是否已付、结算周期筛选
        if data_type in ('car-settlements', 'bike-settlements'):
            fee_type = request.query_params.get('fee_type')
            is_paid = request.query_params.get('is_paid')
            if fee_type:
                # 前端传的是字典 id；兼容旧链接里的类型名称
                try:
                    queryset = queryset.filter(fee_type_id=int(fee_type))
                except (TypeError, ValueError):
                    queryset = queryset.filter(fee_type__name=fee_type)
            if is_paid is not None and is_paid != '':
                queryset = queryset.filter(is_paid=(is_paid == 'true' or is_paid == '1'))
            # 区间语义与列表一致：与所选周期有重叠即命中
            period_start = request.query_params.get('period_start')
            period_end = request.query_params.get('period_end')
            if period_start:
                queryset = queryset.filter(period_end__gte=period_start)
            if period_end:
                queryset = queryset.filter(period_start__lte=period_end)

        # 搜索
        search = request.query_params.get('search')
        if search:
            if data_type in ('car-projects', 'bike-projects'):
                queryset = queryset.filter(
                    models.Q(project_name__icontains=search)
                    | models.Q(project_id__icontains=search)
                    | models.Q(address__icontains=search)
                    | models.Q(platform_tag__icontains=search)
                )
            elif data_type in ('car-contracts', 'bike-contracts'):
                queryset = queryset.filter(
                    models.Q(project__project_name__icontains=search)
                    | models.Q(project__project_id__icontains=search)
                    | models.Q(contract_code__icontains=search)
                    | models.Q(contract_name__icontains=search)
                    | models.Q(party_b__icontains=search)
                )
            else:
                queryset = queryset.filter(
                    models.Q(project__project_name__icontains=search)
                    | models.Q(project__project_id__icontains=search)
                    | models.Q(remark__icontains=search)
                )

        queryset = queryset.order_by('-id')

        # 行数上限：openpyxl 会整表驻留内存，超过上限先让用户缩小范围
        total = queryset.count()
        if total > MAX_EXPORT_ROWS:
            return Response(
                {'error': (
                    f'本次导出 {total} 行，超过单次上限 {MAX_EXPORT_ROWS} 行；'
                    '请缩小筛选范围后重试'
                )},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 生成 Excel
        wb = Workbook()
        ws = wb.active
        ws.title = '数据导出'

        # 表头
        headers = [f[1] for f in fields]
        ws.append(headers)

        # 数据行
        for obj in queryset:
            row = []
            for field_name, _, _ in fields:
                # 外键直接取是模型实例，openpyxl 无法写入会 500；导出列
                # 要的是可读名称（费用类型名称 / 负责人用户名）
                if field_name == 'owner':
                    row.append(obj.owner.username if obj.owner else '')
                    continue
                if field_name == 'fee_type':
                    row.append(excel_text(obj.fee_type.name) if obj.fee_type else '')
                    continue
                val = getattr(obj, field_name, '')
                if field_name in ('platform_tag', 'cooperation_mode') and not val:
                    val = '未设置'
                elif val is None:
                    val = ''
                elif isinstance(val, bool):
                    val = '是' if val else '否'
                elif isinstance(val, datetime):
                    # openpyxl 不接受带时区的 datetime，统一转本地时区后去掉 tzinfo
                    val = timezone.localtime(val).replace(tzinfo=None) if timezone.is_aware(val) else val
                elif isinstance(val, str):
                    # 备注、名称等用户可控文本以 = 开头会被写成公式，
                    # 管理员打开导出表即在本机执行
                    val = excel_text(val)
                row.append(val)
            ws.append(row)

        # 表头样式
        from openpyxl.styles import Font, PatternFill
        header_font = Font(bold=True, color='FFFFFF')
        header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
        for col in range(1, len(fields) + 1):
            cell = ws.cell(row=1, column=col)
            cell.font = header_font
            cell.fill = header_fill
            ws.column_dimensions[cell.column_letter].width = 18

        # 写入响应
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        today = timezone.localdate().strftime('%Y%m%d')
        filename = f'{type_name(data_type)}导出_{today}.xlsx'

        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename*=UTF-8\'\'{quote(filename)}'
        return response
