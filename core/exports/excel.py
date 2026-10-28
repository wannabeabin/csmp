"""Excel 工作簿构建：单元格转义、表头样式、行写入、文件响应。

只做「数据 → .xlsx 字节流」的机械工作，不知道业务表长什么样；
导出列与模板列由调用方给出。
"""

from __future__ import annotations

import io
from datetime import datetime
from urllib.parse import quote

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

# 单次导出的行数上限：openpyxl 会把整张表放在内存里，几十万行足以
# 让 worker 被 OOM 杀掉。超过上限时返回 400，让用户先缩小筛选范围。
MAX_EXPORT_ROWS = 50000

HEADER_FONT = Font(bold=True, color='FFFFFF')
HEADER_FILL = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
XLSX_CONTENT_TYPE = (
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
)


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


def cell_value(value, numeric=False):
    """把一个字段值转成 openpyxl 能写的单元格值"""
    if value is None:
        return ''
    if isinstance(value, bool):
        return '是' if value else '否'
    if isinstance(value, datetime):
        # openpyxl 不接受带时区的 datetime，转本地时区后去掉 tzinfo
        return timezone.localtime(value).replace(tzinfo=None) if timezone.is_aware(value) else value
    if numeric and str(value).strip():
        try:
            return float(value)
        except (TypeError, ValueError):
            return excel_text(value)
    return excel_text(value)


def new_sheet(title, headers, widths=None):
    """建一个只有表头的工作簿"""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = title
    sheet.append(headers)
    for index in range(1, len(headers) + 1):
        cell = sheet.cell(row=1, column=index)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        sheet.column_dimensions[cell.column_letter].width = (
            widths[index - 1] if widths else 18
        )
    return workbook, sheet


def xlsx_response(workbook, filename):
    """把工作簿包装成带中文文件名的下载响应"""
    buffer = io.BytesIO()
    workbook.save(buffer)
    response = HttpResponse(buffer.getvalue(), content_type=XLSX_CONTENT_TYPE)
    response['Content-Disposition'] = (
        f"attachment; filename*=UTF-8''{quote(filename)}"
    )
    return response


def today_tag():
    return timezone.localdate().strftime('%Y%m%d')
