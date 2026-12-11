"""字段解析与归一：全部写入路径共用的唯一实现（F-10、F-14、GL-22）。

这里集中放「一个值怎么从请求变成库里的值」的判定：可空/必填文本、日期、
时间、金额、整数、类型 id、布尔、查询日期、请求体形态与输出格式化。

各业务模块（合同、项目、结算、投入、项目文件、杂项备查、往来单位、类型字典）
一律调用本模块，不得各留一份同名助手——分开实现的几份代码开始时几乎逐行相同，
随后就变成「改一处必须记得改另外几处」（E-03）。
"""
from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from csmp.errors import BusinessError

# 前端偶尔会把 JS 的 null / undefined 序列化成字符串提交，这类值不是合法业务文本。
RESERVED_NULLS = {"null", "undefined"}

# GL-13：布尔按语义解析，字符串 false / 0 / no / off 不得被当成真。
TRUE_VALUES = {"true", "1", "yes", "on", "是"}
FALSE_VALUES = {"false", "0", "no", "off", "否"}

# GL-08：金额 12 位总长、2 位小数，非负；10 位整数部分 + 2 位小数正好 12 位。
MONEY_PATTERN = re.compile(r"[0-9]{1,10}(\.[0-9]{1,2})?")

TYPE_ID_MESSAGE = "必须是类型 id"

# CS-09：结算与投入的收付方六列（外加付款方式/流水号）必须完全同构——
# 字段名、长度、可空性、校验规则一致。两张表引用同一个常量，单独改一边就不可能编译通过。
PARTY_BANK_LIMITS = {
    "payee_name": 200,
    "payee_bank_name": 200,
    "payee_bank_account": 50,
    "payer_name": 200,
    "payer_bank_name": 200,
    "payer_bank_account": 50,
    "payment_method": 20,
    "payment_reference": 100,
}


def is_reserved_null(value) -> bool:
    """字符串形态的 null / undefined 视为非法输入，而不是「清空」。"""
    return isinstance(value, str) and value.strip().lower() in RESERVED_NULLS


def clean_optional_text(
    value,
    *,
    field: str,
    errors: dict,
    max_length: int | None = None,
    strip: bool = False,
    unset_values: tuple[str, ...] = (),
):
    """可空文本：空串与纯空白落 NULL（GL-11），超长报字段级错误。

    strip=True 时先去掉首尾空白再比较与落库（BP-02 的账号判重口径）；
    unset_values 是「等同于未设置」的展示值（项目「标识」「合作模式」的「未设置」）。
    """
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        errors[field] = ["必须是字符串或 null"]
        return None
    if is_reserved_null(value):
        errors[field] = ["必须是合法字符串"]
        return None
    text = value.strip() if strip else value
    if text.strip() == "" or (unset_values and text in unset_values):
        return None
    if max_length is not None and len(text) > max_length:
        errors[field] = [f"最长 {max_length} 字"]
        return None
    return text


def clean_required_text(value, *, field: str, max_length: int, strip: bool, errors: dict):
    """必填文本：非字符串、保留字、纯空白都算缺失。"""
    if not isinstance(value, str) or is_reserved_null(value):
        errors[field] = ["该字段必填" if value in (None, "") else "必须是合法字符串"]
        return None
    cleaned = value.strip() if strip else value
    if not cleaned.strip():
        errors[field] = ["该字段必填"]
        return None
    if len(cleaned) > max_length:
        errors[field] = [f"最长 {max_length} 字"]
        return None
    return cleaned


def clean_date(value, *, field: str, errors: dict):
    """纯日期：只认 ISO 8601（YYYY-MM-DD），不带时区（GL-05）。"""
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    errors[field] = ["日期格式不正确"]
    return None


def clean_datetime(value, *, field: str, errors: dict):
    """时间点：裸时间按当前时区解释（GL-06），不做整体偏移。"""
    if value is None or value == "":
        return None
    if not isinstance(value, str) or is_reserved_null(value):
        errors[field] = ["时间格式不正确"]
        return None
    parsed = None
    try:
        parsed = parse_datetime(value)
    except (ValueError, OverflowError):
        parsed = None
    if parsed is None:
        errors[field] = ["时间格式不正确"]
        return None
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed


def clean_int(value, *, field: str, errors: dict, message: str):
    """整数：拒绝布尔（bool 是 int 的子类）、拒绝小数，字符串按十进制解析。"""
    if isinstance(value, bool):
        errors[field] = [message]
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text and (text.isdigit() or (text.startswith("-") and text[1:].isdigit())):
            return int(text)
    errors[field] = [message]
    return None


def clean_id(value, *, field: str, errors: dict, message: str = TYPE_ID_MESSAGE):
    """类型 id：接受整数或纯数字字符串，负号与布尔都不算。"""
    if isinstance(value, bool):
        errors[field] = [message]
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            return int(text)
    errors[field] = [message]
    return None


def clean_decimal(value, *, field: str, errors: dict):
    """金额：只接受字符串（GL-09 请求侧不许 float），非负、两位小数。"""
    if isinstance(value, bool) or not isinstance(value, str):
        errors[field] = ["金额请用字符串"]
        return None
    text = value.strip()
    if text.startswith("-"):
        errors[field] = ["金额不能为负数"]
        return None
    if not MONEY_PATTERN.fullmatch(text):
        if "." in text and len(text.split(".", 1)[1]) > 2:
            errors[field] = ["金额最多两位小数"]
        elif "." not in text and text.isdigit() and len(text) > 10:
            errors[field] = ["金额超出范围"]
        else:
            errors[field] = ["金额格式不正确"]
        return None
    return Decimal(text).quantize(Decimal("0.01"))


def parse_bool(value):
    """布尔语义解析（GL-13）：认不出返回 None，由调用方决定文案。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in TRUE_VALUES:
            return True
        if normalized in FALSE_VALUES:
            return False
    return None


def parse_int_or_none(value):
    """查询参数里的整数：不合法返回 None（由调用方给 400）。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            return int(text)
    return None


def parse_query_date(value):
    """查询参数里的日期：不合法返回 None（由调用方给 400）。"""
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def format_date(value) -> str | None:
    return value.isoformat() if value else None


def format_datetime(value) -> str | None:
    """时间点按 Asia/Shanghai 输出（GL-05），库里仍是 UTC。"""
    return timezone.localtime(value).isoformat() if value else None


def json_dict(request, *, reject_form: bool = True) -> dict:
    """JSON 请求体：表单（multipart/urlencoded）不是 JSON 对象，按 400 处理。

    reject_form=False 只用于历史上未拒绝表单形态的资源（项目、类型字典），
    保持其原有行为不变。
    """
    data = request.data
    if not isinstance(data, dict) or (reject_form and hasattr(data, "getlist")):
        raise BusinessError("请求体必须是 JSON 对象")
    return data


def form_data(request) -> dict:
    """multipart 的业务字段（AP-02）：每列取第一个值，附件走 request.FILES。"""
    data = request.data
    if hasattr(data, "getlist"):
        return {key: data.get(key) for key in data.keys() if key != "file"}
    result = dict(data)
    result.pop("file", None)
    return result


def confirm_true(value) -> bool:
    """显式确认只认 true / "true"，其余一律视为未确认（CT-20、CT-28）。"""
    return value is True or value == "true"


def parse_project_ids(request) -> list[str]:
    """批量新增的 project_ids：支持重复键与 JSON 数组字符串，去重后保持原序。"""
    data = request.data
    if hasattr(data, "getlist"):
        raw_list = data.getlist("project_ids")
    else:
        raw = data.get("project_ids")
        raw_list = [] if raw is None else [raw]

    ids: list[str] = []
    for raw in raw_list:
        if isinstance(raw, str):
            text = raw.strip()
            if text.startswith("["):
                try:
                    parsed = json.loads(text)
                    if isinstance(parsed, list):
                        ids.extend(str(item).strip() for item in parsed)
                        continue
                except (ValueError, TypeError):
                    pass
            ids.append(text)
        else:
            ids.append(str(raw).strip())

    seen: set[str] = set()
    result: list[str] = []
    for item in ids:
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result
