"""单元格解析：Excel 值 → Python 值

只做无副作用的类型转换，不查库、不判权限。转换规则由字段契约的
``kind`` 决定，不再按字段名写分支——同一个「金额」类型在项目、合同、
结算里都走一套逻辑。

空单元格一律返回 ``None``：导入是「填了哪列才改哪列」，把空值折成
0 或 False 会让「只改备注」的一行把设备数量清零、把项目停用。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.utils import timezone

DATE_FORMATS = ('%Y-%m-%d', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M')
DATETIME_FORMATS = ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d')
TRUE_WORDS = ('是', 'Y', 'y', '1', 'true', 'True', 'TRUE')
# 导出把空值写成「未设置」便于阅读；重复导入时必须还原成空，
# 否则项目表里会真的存下这三个字，筛选和统计都不再认得出
BLANK_WORDS = ('未设置',)


def _is_empty(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _normalize_date_text(value):
    """兼容 2026/7/1、2026.7.1 这类写法

    只让 DRF 认 ISO 格式的话，从 WPS 复制出来的日期会整行失败。
    """
    return str(value).strip().replace('/', '-').replace('.', '-')


def _parse_date(value):
    if hasattr(value, 'date') and not isinstance(value, str):
        return value.date()
    text = _normalize_date_text(value)
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f'日期格式不正确：{value}')


def _parse_datetime(value):
    if isinstance(value, datetime):
        dt = value
    elif hasattr(value, 'year'):
        dt = datetime(value.year, value.month, value.day)
    else:
        text = _normalize_date_text(value)
        dt = None
        for fmt in DATETIME_FORMATS:
            try:
                dt = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        if dt is None:
            raise ValueError(f'时间格式不正确：{value}')
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


def _parse_int(value, label):
    try:
        number = float(value)
    except (ValueError, TypeError):
        raise ValueError(f'{label}应为整数：{value}')
    # 12.5 台静默截成 12 台会与现场对不上数，明确报错让用户改表
    if not number.is_integer():
        raise ValueError(f'{label}应为整数：{value}')
    return int(number)


def _parse_decimal(value, label):
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f'{label}格式不正确：{value}')
    if not number.is_finite():
        raise ValueError(f'{label}格式不正确：{value}')
    return number


def _parse_code(value):
    """编码类字段：去掉 Excel 把数字存成 float 后留下的 .0 尾巴

    银行账号会变成科学计数法、小区ID 会变成 10001.0 而查不到项目。
    """
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def parse_cell(value, spec):
    """按字段契约把一个单元格转成 Python 值"""
    if _is_empty(value):
        return None

    kind = spec.kind
    if kind == 'text':
        return str(value).strip()
    if kind == 'tag':
        text = str(value).strip()
        return None if text in BLANK_WORDS else text
    if kind == 'code':
        return _parse_code(value)
    if kind == 'int':
        return _parse_int(value, spec.label)
    if kind == 'decimal':
        return _parse_decimal(value, spec.label)
    if kind == 'bool':
        return value if isinstance(value, bool) else str(value).strip() in TRUE_WORDS
    if kind == 'date':
        return _parse_date(value)
    if kind == 'datetime':
        return _parse_datetime(value)
    # user / fee_type：这里只取文本，查库解析交给导入服务
    return str(value).strip()


def is_empty_row(row):
    """判断整行是否为空

    不能直接用 any(row)：设备数量 0、是否已付 False 这类值都是有效数据，
    用 any() 会把它们误判为空行整行跳过。
    """
    for value in row:
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return False
    return True


def is_marker_row(row):
    """判断某一行是否是模板的「*必填」标记行

    模板第 2 行只在必填列写 ``*必填``，其余列为空。用户自己做的表
    第 2 行就是数据，不能被当成标记行跳过。判定标准：非空单元格
    全部以 ``*`` 开头；整行全空也算标记行（非必填列全空的情况）。
    """
    for value in row:
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        if not (isinstance(value, str) and value.strip().startswith('*')):
            return False
    return True
