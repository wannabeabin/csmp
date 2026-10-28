"""模板下载视图：只生成表头与必填标记，不含业务数据。"""

from __future__ import annotations

import io
from urllib.parse import quote

from django.http import HttpResponse
from drf_spectacular.utils import OpenApiTypes, extend_schema
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .schema import _check_type_perm, _get_fields_by_type, template_name


class TemplateDownloadView(APIView):
    """下载导入模板"""
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, data_type):
        fields = _get_fields_by_type(data_type)
        if not fields:
            return Response({'error': '类型错误'}, status=status.HTTP_400_BAD_REQUEST)
        # 模板不含任何业务数据，只有列契约：为导入服务，因此「查看」或
        # 「导入」任一权限即可。只给 import 的角色拿不到模板，等于让人
        # 能导却不知道列怎么填。
        if not (
            _check_type_perm(request.user, data_type, 'view')
            or _check_type_perm(request.user, data_type, 'import')
        ):
            return Response(
                {'error': '没有该业务线的查看或导入权限'},
                status=status.HTTP_403_FORBIDDEN,
            )

        wb = Workbook()
        ws = wb.active
        ws.title = '数据模板'

        # 表头
        headers = [f[1] for f in fields]
        ws.append(headers)

        # 必填标记行（第2行，红色提示）
        required_row = ['*必填' if f[2] else '' for f in fields]
        ws.append(required_row)

        # 示例行（第3行）
        if data_type in ('car-projects', 'bike-projects'):
            sample = [
                '10001', '示例小区', '未设置', '未设置', '66物联', '示例运营公司',
                '云南省', '昆明市', '五华区', '示例路1号',
                '运营中', '2023-12-09 09:38:47', '', 'zhangsan', '是', '备注内容',
            ]
        elif data_type in ('car-contracts', 'bike-contracts'):
            sample = [
                '10001', 10,
                '我方公司', '对方公司', '',
                'HT-2026-001', '示例合同', '项目合同', '进行中',
                '2026-01-01', '2026-01-01', '2028-12-31',
                10000, '已支付', '2026-01-15', '', '备注内容',
            ]
        else:
            # 顺序必须与 SETTLEMENT_FIELDS 严格一致：批注按列拼接展示，
            # 多一个占位值就会让「2026-07-01」出现在「结算开始日期」之外
            sample = [
                '10001', '2026-07-01', '2026-07-31',
                '电费', 1200.50,
                'XX物业', '中国银行昆明分行', '6222020000001234',
                '我方运营公司', '工商银行昆明分行', '6222080000008888',
                '否', '', '银行转账', 'LS2026001',
                '备注',
            ]
        # 示例写在表头批注里，不再单独占一行：
        # 早前示例固定在第 3 行，用户不删除就会连同真实数据一起被导入
        ws.cell(row=1, column=1).comment = Comment(
            '示例：' + '，'.join('' if v is None else str(v) for v in sample),
            '系统', width=420, height=180,
        )

        # 调整列宽；账号列额外设为文本格式，否则 Excel 会把 16 位以上
        # 账号改写成科学计数法，粘回来就是一串 6.22202E+15
        for i in range(1, len(fields) + 1):
            letter = ws.cell(row=1, column=i).column_letter
            ws.column_dimensions[letter].width = 18
            if fields[i - 1][0].endswith('bank_account'):
                ws.column_dimensions[letter].number_format = '@'

        # 第1行加粗
        from openpyxl.styles import Font, PatternFill
        header_font = Font(bold=True, color='FFFFFF')
        header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
        for col in range(1, len(fields) + 1):
            cell = ws.cell(row=1, column=col)
            cell.font = header_font
            cell.fill = header_fill

        # 必填行标红
        required_font = Font(color='FF0000', bold=True)
        for col in range(1, len(fields) + 1):
            if fields[col - 1][2]:
                ws.cell(row=2, column=col).font = required_font

        # 写入响应
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        filename = template_name(data_type) + '.xlsx'

        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename*=UTF-8\'\'{quote(filename)}'
        return response
