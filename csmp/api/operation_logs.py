"""操作日志接口（M14）：只读审计查询，LG-01 ~ LG-13。

本模块只注册列表、详情、by-table 与日志表名下拉四个只读端点；写入、修改、删除、清理、
归档与保留期设置一律不提供（LG-10、LG-11、LG-12）。导出由 M10 的 `export_urls.py` 注册为
独立的只读端点（EX-14），本模块不为它增加任何写方法；日志只由 `csmp.audit.write_log`
在业务写入路径里落库——那是唯一落点（GL-22、E-03）。

`LOG_TABLE_CHOICES` 是 LG-01「日志表名共 15 张」的唯一登记处：元数据下拉
（`/api/meta/log-tables/`）与 LG-13 的新增登记都从这里取值，不另抄一份。
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, time

from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from csmp.models import OperationLog
from csmp.pagination import StandardPagination
from csmp.permissions import IsSuperUser

# LG-01 / LG-13：日志表名清单固定为 15 张，顺序即前端下拉顺序（不按名称重排）。
LOG_TABLE_CHOICES = (
    ("car_projects", "汽车-站点"),
    ("bike_projects", "单车-站点"),
    ("car_contracts", "汽车-合同"),
    ("bike_contracts", "单车-合同"),
    ("car_settlements", "汽车-结算"),
    ("bike_settlements", "单车-结算"),
    ("car_project_investments", "汽车-投入"),
    ("bike_project_investments", "单车-投入"),
    ("car_project_files", "汽车-项目文件"),
    ("bike_project_files", "单车-项目文件"),
    ("misc_records", "杂项备查"),
    ("business_partners", "往来单位"),
    ("business_types", "类型字典"),
    ("auth_user", "用户"),
    ("password_reset_requests", "密码重置申请"),
)

LOG_TABLES = frozenset(value for value, _label in LOG_TABLE_CHOICES)

# 资源类型固定为「站点 / 合同 / 结算 / 投入 / 项目文件 / 杂项 / 往来单位 / 类型字典 / 用户」。
# 一条资源类型对应一条或两条物理表（汽、单两线物理隔离，GL-01），
# `?resource_type=` 就是按这张映射展开成 `table_name__in`，前端不必知道汽/单拆表。
RESOURCE_TABLES: dict[str, tuple[str, ...]] = {
    "站点": ("car_projects", "bike_projects"),
    "合同": ("car_contracts", "bike_contracts"),
    "结算": ("car_settlements", "bike_settlements"),
    "投入": ("car_project_investments", "bike_project_investments"),
    "项目文件": ("car_project_files", "bike_project_files"),
    "杂项": ("misc_records",),
    "往来单位": ("business_partners",),
    "类型字典": ("business_types",),
    "用户": ("auth_user", "password_reset_requests"),
}

# AP-17 / AP-18：只认下面这些参数，多一个即 400。
LIST_PARAMS = frozenset(
    {
        "action",
        "table_name",
        "resource_type",
        "user",
        "operator",
        "record_id",
        "target_desc",
        "search",
        "ordering",
        "created_at_from",
        "created_at_to",
        "page",
        "page_size",
    }
)

# 8.4：操作日志的 ordering 只开放 created_at 与 action。
ORDERING_FIELDS = frozenset({"created_at", "action"})

# 8.5：日志表名下拉只认 search，多一个参数即 400（AP-18）。
OPTION_PARAMS = frozenset({"search"})

# 8.5：by-table 只认表名、记录 id 与分页；结构与列表一致。
BY_TABLE_PARAMS = frozenset({"table_name", "record_id", "page", "page_size"})

# LG-02 / LG-13：动作词表固定，`remove_file` 这类永远不会被写入的取值不得出现。
ACTION_CHOICES = tuple(value for value, _label in OperationLog.ACTION_CHOICES)
# 动作英文值 → 中文标签：导出（EX-14）与前端展示取同一份映射，不另抄一份。
ACTION_LABELS = dict(OperationLog.ACTION_CHOICES)

BIGINT_MAX = 2**63 - 1
RECORD_ID_RE = re.compile(r"^[1-9][0-9]*$")


def serialize_item(log: OperationLog) -> dict:
    """8.5：与详情同构的一条日志。`changes` 输出 JSON 对象（LG-17），时间按北京时间（AP-09）。"""
    return {
        "id": log.pk,
        "user": log.user_id,
        "username": log.username,
        "action": log.action,
        "table_name": log.table_name,
        "record_id": log.record_id,
        "record_desc": log.record_desc,
        "changes": _changes_of(log.changes),
        "ip_address": log.ip_address,
        "created_at": timezone.localtime(log.created_at).isoformat() if log.created_at else None,
    }


def serialize_items(logs) -> list[dict]:
    return [serialize_item(log) for log in logs]


def filtered_queryset(request, *, model=OperationLog):
    """EX-01：列表与导出共用同一个查询集（筛选、搜索、排序），忽略分页参数。"""
    unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in LIST_PARAMS}
    if unknown:
        raise ValidationError(unknown)

    queryset = model.objects.all()

    raw_action = request.query_params.get("action")
    if raw_action is not None:
        actions = _parse_actions(raw_action)
        if actions is None:
            raise ValidationError({"action": ["非法操作类型"]})
        queryset = queryset.filter(action__in=actions)

    table_name = request.query_params.get("table_name")
    resource_type = request.query_params.get("resource_type")
    if table_name is not None and resource_type is not None and resource_type not in RESOURCE_TABLES:
        raise ValidationError({"resource_type": ["非法资源类型"]})
    if (
        table_name is not None
        and resource_type is not None
        and table_name not in RESOURCE_TABLES[resource_type]
    ):
        # 参数冲突直接 400，不猜意图（E-07）。
        raise ValidationError({"resource_type": ["与 table_name 指向不同的资源，只能传一个"]})
    if resource_type is not None and table_name is None:
        if resource_type not in RESOURCE_TABLES:
            raise ValidationError({"resource_type": ["非法资源类型"]})
        queryset = queryset.filter(table_name__in=RESOURCE_TABLES[resource_type])
    if table_name is not None:
        if table_name not in LOG_TABLES:
            raise ValidationError({"table_name": ["非法表名"]})
        queryset = queryset.filter(table_name=table_name)

    raw_user = request.query_params.get("user")
    if raw_user is not None:
        user_id = _parse_positive_int(raw_user)
        if user_id is None:
            raise ValidationError({"user": ["必须传用户 id"]})
        queryset = queryset.filter(user_id=user_id)

    operator = request.query_params.get("operator")
    if operator:
        queryset = queryset.filter(username__icontains=operator)

    raw_record_id = request.query_params.get("record_id")
    if raw_record_id is not None:
        if table_name is None:
            # LG-12：按表 + 记录查历史必须同时提供 table_name 与 record_id。
            raise ValidationError({"record_id": ["必须同时提供 table_name"]})
        record_id = _parse_positive_int(raw_record_id)
        if record_id is None:
            raise ValidationError({"record_id": ["必须是 1 到 9223372036854775807 之间的整数"]})
        queryset = queryset.filter(record_id=record_id)

    target_desc = request.query_params.get("target_desc")
    if target_desc:
        queryset = queryset.filter(record_desc__icontains=target_desc)

    search = request.query_params.get("search")
    if search:
        # LG-11：搜索覆盖用户名、描述、IP。
        queryset = queryset.filter(
            Q(username__icontains=search)
            | Q(record_desc__icontains=search)
            | Q(ip_address__icontains=search)
        )

    raw_from = request.query_params.get("created_at_from")
    if raw_from is not None:
        try:
            start = _parse_bound(raw_from, end_of_day=False)
        except ValueError:
            raise ValidationError({"created_at_from": ["时间格式不正确"]}) from None
        queryset = queryset.filter(created_at__gte=start)

    raw_to = request.query_params.get("created_at_to")
    if raw_to is not None:
        try:
            end = _parse_bound(raw_to, end_of_day=True)
        except ValueError:
            raise ValidationError({"created_at_to": ["时间格式不正确"]}) from None
        queryset = queryset.filter(created_at__lte=end)

    raw_ordering = request.query_params.get("ordering")
    if raw_ordering is not None:
        expressions = _ordering_expression(raw_ordering)
        if expressions is None:
            raise ValidationError({"ordering": ["非法排序字段"]})
        return queryset.order_by(*expressions)
    # LG-09 / 8.4：默认 created_at 降序；同一秒内按 id 降序，翻页不重不漏。
    return queryset.order_by("-created_at", "-id")



def _changes_of(raw: str | None):
    """`changes` 存的是 JSON 文本；接口一律给 JSON 对象，解析不出来或不是对象时给 null。"""
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _parse_actions(raw: str):
    """`action` 支持逗号分隔多值（LG-11）；空段与非法取值都 400，不静默丢弃。"""
    values = [item.strip() for item in raw.split(",")]
    if any(not value for value in values):
        return None
    if any(value not in ACTION_CHOICES for value in values):
        return None
    return values


def _parse_positive_int(raw: str):
    """`record_id` 必须是正整数，且不得超出 64 位有符号整数（LG-12）。"""
    text = (raw or "").strip()
    if not RECORD_ID_RE.match(text):
        return None
    value = int(text)
    if value > BIGINT_MAX:
        return None
    return value


def _parse_bound(raw: str, *, end_of_day: bool):
    """`created_at` 区间端点：接受日期（按整天）或带时区的时刻；闭区间。"""
    text = (raw or "").strip()
    try:
        if len(text) == 10:
            day = date.fromisoformat(text)
            value = datetime.combine(day, time.max if end_of_day else time.min)
        else:
            value = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError("时间格式不正确") from None
    if timezone.is_naive(value):
        value = timezone.make_aware(value, timezone.get_current_timezone())
    return value


def _ordering_expression(raw: str):
    """`ordering` 支持逗号分隔多字段、`-` 前缀倒序；末尾补 `id` 升序兜底（GL-27）。"""
    expressions = []
    for raw_field in raw.split(","):
        descending = raw_field.startswith("-")
        field = raw_field[1:] if descending else raw_field
        if not field or field not in ORDERING_FIELDS:
            return None
        expressions.append(f"-{field}" if descending else field)
    expressions.append("id")
    return expressions


class OperationLogBaseView(APIView):
    """日志端点的公共部分：仅超管（LG-10）、只读（AP-07 / AP-12）。"""

    permission_classes = [IsSuperUser]
    model = OperationLog

    def http_method_not_allowed(self, request, *args, **kwargs):
        # LG-10 / LG-12：不提供新增、修改、删除、清理、归档；导出是独立的只读端点（EX-14）。
        return Response({"error": "操作日志只读，不提供新增、修改、删除或清理"}, status=405)

    def get_object(self, pk: int) -> OperationLog:
        item = self.model.objects.filter(pk=pk).first()
        if item is None:
            raise NotFound("操作日志不存在")
        return item


class OperationLogListView(OperationLogBaseView):
    def get(self, request):
        queryset = filtered_queryset(request, model=self.model)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request, self)
        return paginator.get_paginated_response(serialize_items(page))


class OperationLogDetailView(OperationLogBaseView):
    def get(self, request, pk: int):
        return Response(serialize_item(self.get_object(pk)))


class OperationLogByTableView(OperationLogBaseView):
    """8.5 / LG-12：按表 + 记录查单条历史，与列表同一结构；表名与记录 id 必填。"""

    def get(self, request):
        unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in BY_TABLE_PARAMS}
        if unknown:
            raise ValidationError(unknown)
        missing = {
            field: ["该字段必填"]
            for field in ("table_name", "record_id")
            if not request.query_params.get(field)
        }
        if missing:
            raise ValidationError(missing)
        # 表名清单与 record_id 的取值规则只在 filtered_queryset 里实现一次。
        queryset = filtered_queryset(request, model=self.model)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request, self)
        return paginator.get_paginated_response(serialize_items(page))


class LogTableOptionsView(APIView):
    """8.5 / LG-13：日志表名下拉，仅超管；按登记顺序返回，`truncated` 恒为 false。"""

    permission_classes = [IsSuperUser]

    def get(self, request):
        unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in OPTION_PARAMS}
        if unknown:
            return Response(unknown, status=400)
        search = (request.query_params.get("search") or "").strip().lower()
        # search 同时匹配物理表名与中文标签，不改变清单顺序。
        items = [
            {"value": value, "label": label}
            for value, label in LOG_TABLE_CHOICES
            if not search or search in value.lower() or search in label.lower()
        ]
        return Response({"items": items, "truncated": False})
