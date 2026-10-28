"""导入模板下载：按字段契约生成一张只有表头的工作表

模板不含任何业务数据。第 1 行是列名（导入时用于核对），第 2 行是必填
标记，示例值写在表头批注里——早前示例单独占第 3 行，用户不删就会连同
真实数据一起被导入。
"""

from __future__ import annotations

from drf_spectacular.utils import OpenApiTypes, extend_schema
from openpyxl.comments import Comment
from openpyxl.styles import Font
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..rbac import has_action
from .contracts import get_config, template_filename
from .excel import new_sheet, xlsx_response

REQUIRED_FONT = Font(color='FF0000', bold=True)
# 账号列比其他列宽一些，并在 Excel 里标成文本格式
ACCOUNT_WIDTH = 24
DEFAULT_WIDTH = 18


class TemplateDownloadView(APIView):
    """下载导入模板"""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, data_type):
        config = get_config(data_type)
        if config is None:
            return Response({'error': '类型错误'}, status=status.HTTP_400_BAD_REQUEST)
        # 模板不含任何业务数据，只有列契约：为导入服务，因此「查看」或
        # 「导入」任一权限即可。只给 import 的角色拿不到模板，等于让人
        # 能导却不知道列怎么填。
        if not (
            has_action(request.user, config.module, 'view')
            or has_action(request.user, config.module, 'import')
        ):
            return Response(
                {'error': '没有该业务线的查看或导入权限'},
                status=status.HTTP_403_FORBIDDEN,
            )

        widths = [
            ACCOUNT_WIDTH if spec.name.endswith('bank_account') else DEFAULT_WIDTH
            for spec in config.fields
        ]
        workbook, sheet = new_sheet('数据模板', config.headers, widths)

        # 必填标记行
        sheet.append(['*必填' if spec.required else '' for spec in config.fields])
        for column, spec in enumerate(config.fields, start=1):
            if spec.required:
                sheet.cell(row=2, column=column).font = REQUIRED_FONT

        # 示例按字段生成，字段增减不会整体错位
        samples = [f'{spec.label}：{spec.sample}' for spec in config.fields if spec.sample]
        if samples:
            sheet.cell(row=1, column=1).comment = Comment(
                '示例（仅供参考，导入前请删除本批注）\n' + '\n'.join(samples),
                '系统', width=360, height=24 * len(samples) + 40,
            )

        # 账号列设为文本格式：否则 Excel 会把 16 位以上账号改写成
        # 科学计数法，粘回来就是一串 6.22202E+15
        for column, spec in enumerate(config.fields, start=1):
            if spec.name.endswith('bank_account'):
                letter = sheet.cell(row=1, column=column).column_letter
                sheet.column_dimensions[letter].number_format = '@'

        return xlsx_response(workbook, template_filename(data_type))
