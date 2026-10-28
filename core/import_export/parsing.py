"""导入值解析：日期、金额、布尔、账号与空行判断。

只做「Excel 单元格 → Python 值」的转换，不查业务权限，也不写库；
解析失败抛 ValueError，由导入视图按行收集成可读错误。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.utils import timezone

from ..models import BusinessType


def _parse_value(value, field_name):
    """根据字段名做类型转换"""
    is_empty = value is None or value == ''

    # 日期时间字段（平台格式 2023-12-09 09:38:47，按当前时区补 aware）
    if field_name in ('built_at', 'end_at'):
        if is_empty:
            return None
        if isinstance(value, datetime):
            dt = value
        elif hasattr(value, 'year'):
            dt = datetime(value.year, value.month, value.day)
        else:
            text = str(value).strip().replace('/', '-')
            dt = None
            for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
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

    # 日期字段
    date_fields = [
        'sign_date', 'start_date', 'end_date',
        'deposit_paid_date', 'deposit_return_date',
        'period_start', 'period_end', 'paid_date',
    ]
    if field_name in date_fields:
        if is_empty:
            return None
        if hasattr(value, 'date'):
            return value.date()
        # 兼容 2026/7/1、2026.7.1、带时分秒等常见写法；
        # 交给 DRF 只认 ISO 格式，用户从 WPS 复制出来的日期会整行失败
        text = str(value).strip().replace('/', '-').replace('.', '-')
        for fmt in ('%Y-%m-%d', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        raise ValueError(f'日期格式不正确：{value}')

    # 数字字段：空单元格返回 None，由上层丢弃，不折成 0。
    # 导入是「填了哪列才改哪列」：只改备注的一行若把空列折成 0，
    # 设备数量会被静默清零。None 被过滤后，更新时保留原值，
    # 新建时由模型默认值兜底。填了非法内容仍然报错。
    # 早前一律静默返回 0，用户填「1200元」会变成 0 且毫无提示，金额就这么丢了。
    if field_name == 'device_count':
        if is_empty:
            return None
        try:
            number = float(value)
        except (ValueError, TypeError):
            raise ValueError(f'设备数量应为整数：{value}')
        # 12.5 台静默截成 12 台会与现场对不上数，明确报错让用户改表
        if not number.is_integer():
            raise ValueError(f'设备数量应为整数：{value}')
        return int(number)

    if field_name in ('deposit_amount', 'amount'):
        if is_empty:
            return None
        try:
            number = Decimal(str(value).strip())
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError(f'金额格式不正确：{value}')
        if not number.is_finite():
            raise ValueError(f'金额格式不正确：{value}')
        return number

    # 布尔字段：空单元格同样返回 None。若折成 False，更新「启用」或
    # 「是否已付」时，没填这两列的行会把它们关掉。
    if field_name in ('is_paid', 'is_active'):
        if is_empty:
            return None
        if isinstance(value, bool):
            return value
        return str(value).strip() in ('是', 'Y', 'y', '1', 'true', 'True', 'TRUE')

    # 纯数字单元格会被 Excel 存成 float，直接 str() 会多出「.0」：
    # 银行账号变成科学计数法、小区ID 变成 10001.0 查不到项目。
    # 整数值统一去掉小数尾巴，其余按原文本保留。
    if field_name in (
        'payee_bank_account', 'payer_bank_account', 'project_id', 'contract_code',
    ):
        if is_empty:
            return None
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value).strip()

    # 导出时空值写成「未设置」便于阅读，重复导入时若不还原成空值，
    # 项目表里就会真的存下「未设置」这三个字，筛选与统计都不再认得出
    if field_name in ('platform_tag', 'cooperation_mode'):
        if is_empty or str(value).strip() == '未设置':
            return None
        return str(value).strip()

    # 默认当字符串
    if is_empty:
        return None
    return str(value).strip()


def _is_empty_row(row):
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


def _is_marker_row(row):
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


def _resolve_fee_type(value):
    """把导入表里的费用类型名称解析成字典外键 id

    结算表已改为外键关联字典，Excel 里仍让用户填名称（比填 id 直观），
    这里做一次转换。名称不存在或已停用时明确报错，不静默丢弃。
    """
    if isinstance(value, int):
        return value
    name = str(value).strip()
    # 必须限定 scope：不同适用范围可以有同名类型（如两组的「其他」），
    # 只按名称查会取到投入组的那条，结算导入便被判「类型不适用」
    fee_type = BusinessType.objects.filter(
        name=name, scope='settlement',
    ).first()
    if not fee_type:
        raise ValueError(
            f'结算费用类型「{name}」不存在，请先在「类型字典」的「结算」分组中维护'
        )
    if not fee_type.is_active:
        raise ValueError(
            f'结算费用类型「{name}」已停用，请先在「类型字典」中启用或改用其他类型'
        )
    return fee_type.id


def _record_desc(obj, data_type):
    """生成可读的记录描述，与各 ViewSet 的 LOG_DESC_FIELDS 保持一致"""
    if data_type.endswith('projects'):
        return f'{getattr(obj, "project_id", "") or ""} - {getattr(obj, "project_name", "") or ""}'
    if data_type.endswith('contracts'):
        return f'{getattr(obj, "contract_code", "") or ""} - {getattr(obj, "project_name", "") or ""}'
    return f'{getattr(obj, "project_name", "") or ""} - {getattr(obj, "fee_type", "") or ""}'
