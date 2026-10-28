"""导入导出测试的公共工具

导入会核对「上传文件的表头 == 模板表头」，所以测试文件必须按契约的
完整表头生成。这里按列名映射补空，测试只需声明关心的那几列。
"""

from __future__ import annotations

import io

from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook

from core.exports.contracts import get_config

XLSX_CONTENT_TYPE = (
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
)


def contract_headers(data_type):
    """某个类型的完整表头（与下载到的模板完全一致）"""
    return get_config(data_type).headers


def build_workbook(data_type, rows, headers=None, marker_row=True):
    """按契约表头建工作簿

    :param rows: 每行是 ``{表头: 值}``，或与 ``headers`` 等长的列表
    :param headers: 行数据的列顺序，默认取契约顺序
    """
    full = contract_headers(data_type)
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(full)
    if marker_row:
        sheet.append([''] * len(full))  # 模板的必填标记行，导入时跳过
    for row in rows:
        values = row if isinstance(row, dict) else dict(zip(headers or full, row))
        sheet.append([values.get(label, '') for label in full])
    return workbook


def build_xlsx(data_type, rows, headers=None, marker_row=True):
    buffer = io.BytesIO()
    build_workbook(data_type, rows, headers, marker_row).save(buffer)
    return buffer.getvalue()


def build_upload(data_type, rows, headers=None, name='import.xlsx', marker_row=True):
    return SimpleUploadedFile(
        name, build_xlsx(data_type, rows, headers, marker_row),
        content_type=XLSX_CONTENT_TYPE,
    )
