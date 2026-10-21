"""
结算单 Excel 模板引擎
通过占位符 {{field}} 和 {{row:field}} 实现通用填充

占位符规则：
  {{field_name}}           — 单值替换（项目名、收款方、日期等）
  {{row:field_name}}       — 行数据替换（按结算记录逐行填充）
  {{row:field_name|fmt:number:2}} — 带格式化器的行数据

行数据区识别：
  模板中第一行包含 {{row:xxx}} 的行即为数据行起始，
  引擎会按实际记录数复制该行，并逐行填充数据。
"""

import re
import copy
from decimal import Decimal
from datetime import date, datetime
from io import BytesIO

import openpyxl


# 占位符正则
_SINGLE_PATTERN = re.compile(r'\{\{(\w+)\}\}')
_ROW_PATTERN = re.compile(r'\{\{row:(\w+)(?:\|(\w+):([\w.]+))?\}\}')
# 整格只有一个占位符时，写入原始类型（数字/日期），而不是转成字符串
_SINGLE_ONLY_PATTERN = re.compile(r'^\s*\{\{(\w+)\}\}\s*$')
_ROW_ONLY_PATTERN = re.compile(r'^\s*\{\{row:(\w+)(?:\|(\w+):([\w.]+))?\}\}\s*$')


def _excel_value(value):
    """把数据转成 openpyxl 能写入的类型

    Decimal 直接写会抛异常，转 float 后才是真正的数值单元格 ——
    否则金额列是文本，财务拿到结算单也没法求和。
    """
    if isinstance(value, Decimal):
        return float(value)
    return value


def _format_value(value, fmt_type=None, fmt_arg=None):
    """格式化单元格值"""
    if value is None:
        return None
    if fmt_type == 'number' and fmt_arg:
        try:
            return round(Decimal(str(value)), int(fmt_arg))
        except Exception:
            return value
    if fmt_type == 'date':
        if isinstance(value, (date, datetime)):
            return value.strftime(fmt_arg or '%Y-%m-%d')
    return value


def _replace_placeholders(cell_value, data_map):
    """替换单值占位符 {{field}}

    整格只有占位符时返回原始类型，日期与金额才能保持可计算；
    与文字混排（如「合计：{{total}} 元」）才退化为字符串拼接。
    """
    if cell_value is None:
        return None
    if not isinstance(cell_value, str):
        return cell_value

    only = _SINGLE_ONLY_PATTERN.match(cell_value)
    if only:
        value = data_map.get(only.group(1))
        return '' if value is None else _excel_value(value)

    def replacer(m):
        key = m.group(1)
        val = data_map.get(key)
        if val is None:
            return ''
        if isinstance(val, (date, datetime)):
            return val.strftime('%Y-%m-%d')
        return str(val)

    return _SINGLE_PATTERN.sub(replacer, cell_value)


def _extract_row_fields(cell_value):
    """提取单元格中的所有 row 占位符字段"""
    if cell_value is None or not isinstance(cell_value, str):
        return []
    return [(m.group(1), m.group(2), m.group(3)) for m in _ROW_PATTERN.finditer(cell_value)]


def _fill_row_cell(cell_value, record, fields):
    """填充行单元格

    整格只有一个 row 占位符时写入原始类型：金额保持数值、日期保持日期，
    这样结算单里的金额列可以直接求和，也不会被 Excel 当成文本左对齐。
    """
    if cell_value is None or not isinstance(cell_value, str):
        return cell_value

    only = _ROW_ONLY_PATTERN.match(cell_value)
    if only:
        value = record.get(only.group(1))
        if value is None:
            return ''
        return _excel_value(_format_value(value, only.group(2), only.group(3)))

    def replacer(m):
        field_name = m.group(1)
        fmt_type = m.group(2)
        fmt_arg = m.group(3)
        val = record.get(field_name)
        if val is None:
            return ''
        val = _format_value(val, fmt_type, fmt_arg)
        if isinstance(val, (date, datetime)):
            return val.strftime('%Y-%m-%d')
        if isinstance(val, Decimal):
            return str(val)
        return str(val)

    return _ROW_PATTERN.sub(replacer, cell_value)


def fill_template(template_path, context, row_data, sheet_name=None):
    """
    填充模板

    :param template_path: 模板文件路径
    :param context: 单值字典 {field: value}
    :param row_data: 行数据列表 [{field: value, ...}, ...]
    :param sheet_name: 指定填充的 sheet 名（默认第一个）
    :return: BytesIO buffer
    """
    wb = openpyxl.load_workbook(template_path)

    ws = wb[sheet_name] if sheet_name else wb[wb.sheetnames[0]]

    # ---- 第一步：找到数据行（包含 {{row:xxx}} 的行）----
    data_row_idx = None

    for row in ws.iter_rows(min_row=1, max_row=ws.max_row):
        for cell in row:
            if _extract_row_fields(cell.value):
                data_row_idx = cell.row
                break
        if data_row_idx is not None:
            break

    # ---- 第二步：填充行数据 ----
    if data_row_idx is not None and row_data:
        _fill_data_rows(ws, data_row_idx, row_data, ws.max_column)

    # ---- 第三步：填充单值占位符 ----
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row):
        for cell in row:
            if cell.value is not None and isinstance(cell.value, str):
                new_val = _replace_placeholders(cell.value, context)
                if new_val != cell.value:
                    cell.value = new_val

    # ---- 第四步：清理残留的 {{row:xxx}} 占位符 ----
    # 没有任何数据、或记录数少于模板预留行时，未填充的占位符会原样输出到成品里
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row):
        for cell in row:
            if isinstance(cell.value, str) and _ROW_PATTERN.search(cell.value):
                cell.value = _ROW_PATTERN.sub('', cell.value)

    # 输出
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


def _fill_data_rows(ws, start_row, row_data, max_col):
    """
    在指定起始行填充行数据，自动复制行

    :param ws: 工作表
    :param start_row: 数据起始行
    :param row_data: 记录列表
    :param max_col: 最大列数
    """
    num_records = len(row_data)
    if num_records == 0:
        return

    # 计算需要填充的行数（含模板已有的行）
    template_row = start_row

    # 如果需要更多行，在模板行后插入
    rows_needed = num_records - 1  # 模板已有1行，需要额外插入的行数
    if rows_needed > 0:
        ws.insert_rows(start_row + 1, rows_needed)

        # 复制模板行的样式到新行
        for col in range(1, max_col + 1):
            template_cell = ws.cell(row=template_row, column=col)
            for i in range(1, rows_needed + 1):
                new_cell = ws.cell(row=template_row + i, column=col)
                new_cell.font = copy.copy(template_cell.font)
                new_cell.fill = copy.copy(template_cell.fill)
                new_cell.alignment = copy.copy(template_cell.alignment)
                new_cell.border = copy.copy(template_cell.border)
                new_cell.number_format = template_cell.number_format

        # 复制行高
        template_height = ws.row_dimensions[template_row].height
        if template_height:
            for i in range(1, rows_needed + 1):
                ws.row_dimensions[template_row + i].height = template_height

    # 填充数据（多余的占位符统一由 fill_template 第四步清理）
    for idx, record in enumerate(row_data):
        current_row = start_row + idx
        for col in range(1, max_col + 1):
            cell = ws.cell(row=current_row, column=col)
            if cell.value is not None and isinstance(cell.value, str):
                cell.value = _fill_row_cell(cell.value, record, None)


def list_templates(meta_path):
    """
    读取模板清单 _meta.json

    :param meta_path: _meta.json 文件路径
    :return: 模板列表 [{id, name, file, description, fee_type}, ...]
    """
    import json
    import os

    if not os.path.exists(meta_path):
        return []

    with open(meta_path, 'r', encoding='utf-8') as f:
        meta = json.load(f)

    templates = meta.get('templates', [])
    # 验证模板文件是否存在
    base_dir = os.path.dirname(meta_path)
    for t in templates:
        file_path = os.path.join(base_dir, t.get('file', ''))
        t['exists'] = os.path.exists(file_path)

    return templates


def get_template_path(template_id, meta_path):
    """
    根据 template_id 获取模板文件路径

    :param template_id: 模板ID
    :param meta_path: _meta.json 文件路径
    :return: 模板文件绝对路径，不存在返回 None
    """
    import os

    templates = list_templates(meta_path)
    for t in templates:
        if t.get('id') == template_id and t.get('exists'):
            base_dir = os.path.dirname(meta_path)
            return os.path.join(base_dir, t['file'])
    return None
