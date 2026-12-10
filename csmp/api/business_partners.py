"""往来单位接口（BP-01 ~ BP-10）。

定位：录入辅助表，不是主数据。唯一用途是在结算/投入表单里选一个单位，
一次带出开户行与账号；不承担对账、汇总、合并报表（BP-10、GL-24）。
"""
from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from csmp.api.types import _parse_bool
from csmp.audit import diff_changes, write_log
from csmp.errors import BusinessError
from csmp.models import BusinessPartner
from csmp.pagination import StandardPagination

TABLE_NAME = "business_partners"

# 5.7 的字段规格：remark 是 Text，不限长；其余按 Char 长度校验。
TEXT_LIMITS = {
    "credit_code": 50,
    "bank_name": 200,
    "bank_account": 50,
    "address": 200,
    "phone": 30,
    "contact_person": 50,
}
WRITABLE_FIELDS = {"name", "remark", "is_active", *TEXT_LIMITS}
READONLY_FIELDS = {"id", "created_at", "updated_at"}
LIST_PARAMS = {"is_active", "search", "ordering", "page", "page_size"}
ORDERING_FIELDS = {"name", "created_at"}
OPTION_PARAMS = {"search"}

DUPLICATE_ACCOUNT_MESSAGE = "同一公司下该账号已存在"
AMBIGUOUS_NAME_MESSAGE = "同一公司名已存在未填账号的记录，请补充账号以区分"
NAME_REQUIRED_MESSAGE = "请输入公司名称"
DELETE_REFUSED_MESSAGE = "往来单位不允许删除；如不再合作，请编辑并停用"

SNAPSHOT_FIELDS = (
    "name",
    "credit_code",
    "bank_name",
    "bank_account",
    "address",
    "phone",
    "contact_person",
    "remark",
    "is_active",
)


def _is_reserved_null(value) -> bool:
    return isinstance(value, str) and value.strip().lower() in {"null", "undefined"}


def _clean_optional_text(value, *, field: str, max_length: int | None, strip: bool, errors: dict):
    """可空文本：空串/纯空白落 NULL（GL-11、BP-02）。"""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        errors[field] = ["必须是字符串或 null"]
        return None
    if _is_reserved_null(value):
        errors[field] = ["必须是合法字符串"]
        return None
    text = value.strip() if strip else value
    if text.strip() == "":
        return None
    if max_length is not None and len(text) > max_length:
        errors[field] = [f"最长 {max_length} 字"]
        return None
    return text


def _uniqueness_error(candidate_name: str, candidate_account, *, current_pk=None, target: str):
    """(name, bank_account) 唯一：同账号重复拦 BP-03，双空账号拦 BP-05（GL-26）。"""
    duplicates = BusinessPartner.objects.filter(name=candidate_name)
    if current_pk is not None:
        duplicates = duplicates.exclude(pk=current_pk)
    if candidate_account is None:
        if duplicates.filter(bank_account__isnull=True).exists():
            return {target: [AMBIGUOUS_NAME_MESSAGE]}
        return {}
    if duplicates.filter(bank_account=candidate_account).exists():
        return {target: [DUPLICATE_ACCOUNT_MESSAGE]}
    return {}


def _validated_data(data: dict, *, instance: BusinessPartner | None = None, partial: bool = False) -> dict:
    # 校验顺序固定：未知字段 → 只读字段 → 完整性 → 空更新 → 字段规则（AP-07b、AP-07c）。
    unknown = {key: ["未知字段"] for key in data if key not in WRITABLE_FIELDS | READONLY_FIELDS}
    if unknown:
        raise ValidationError(unknown)
    readonly = {key: ["只读字段"] for key in data if key in READONLY_FIELDS}
    if readonly:
        raise ValidationError(readonly)

    creating = instance is None
    if not partial:
        if creating:
            # 新增时 name 的必填文案由字段规则统一给出（BP-01「请输入公司名称」）。
            required = set()
        else:
            required = WRITABLE_FIELDS
        missing = {field: ["该字段必填"] for field in sorted(required) if field not in data}
        if missing:
            raise ValidationError(missing)
    elif not data:
        raise BusinessError("没有需要更新的字段")

    values: dict = {}
    errors: dict[str, list[str]] = {}

    if "name" in data:
        raw_name = data["name"]
        if not isinstance(raw_name, str):
            errors["name"] = ["必须是字符串"]
        else:
            name = raw_name.strip()
            if not name:
                errors["name"] = [NAME_REQUIRED_MESSAGE]
            elif len(name) > 200:
                errors["name"] = ["最长 200 字"]
            else:
                values["name"] = name
    elif creating:
        errors["name"] = [NAME_REQUIRED_MESSAGE]

    if "is_active" in data:
        is_active = _parse_bool(data["is_active"])
        if is_active is None:
            errors["is_active"] = ["只能是 true/false"]
        else:
            values["is_active"] = is_active
    elif creating:
        values["is_active"] = True

    if "remark" in data:
        values["remark"] = _clean_optional_text(
            data["remark"], field="remark", max_length=None, strip=False, errors=errors
        )
    elif creating:
        values["remark"] = None

    for field, max_length in TEXT_LIMITS.items():
        if field in data:
            values[field] = _clean_optional_text(
                data[field],
                field=field,
                max_length=max_length,
                strip=field == "bank_account",
                errors=errors,
            )
        elif creating:
            values[field] = None

    candidate_name = values.get("name", instance.name if instance is not None else None)
    if "name" not in errors and candidate_name is not None:
        candidate_account = (
            values["bank_account"]
            if "bank_account" in values
            else (instance.bank_account if instance is not None else None)
        )
        target = "bank_account" if "bank_account" in data else "name"
        conflict = _uniqueness_error(
            candidate_name,
            candidate_account,
            current_pk=instance.pk if instance is not None else None,
            target=target,
        )
        for field, messages in conflict.items():
            errors.setdefault(field, [])
            for message in messages:
                if message not in errors[field]:
                    errors[field].append(message)

    if errors:
        raise ValidationError(errors)
    return values


def _snapshot(item: BusinessPartner) -> dict:
    return {field: getattr(item, field) for field in SNAPSHOT_FIELDS}


def _payload(item: BusinessPartner) -> dict:
    # 备注必须可见（GL-28）；列表与详情同一形状（AP-07a）。
    return {
        "id": item.pk,
        "name": item.name,
        "credit_code": item.credit_code,
        "bank_name": item.bank_name,
        "bank_account": item.bank_account,
        "address": item.address,
        "phone": item.phone,
        "contact_person": item.contact_person,
        "remark": item.remark,
        "is_active": item.is_active,
        "created_at": timezone.localtime(item.created_at).isoformat(),
        "updated_at": timezone.localtime(item.updated_at).isoformat(),
    }


def _request_data(request) -> dict:
    data = request.data
    if not isinstance(data, dict) or hasattr(data, "getlist"):
        raise BusinessError("请求体必须是 JSON 对象")
    return data


def _ordering(queryset, raw: str | None):
    """排序只保证稳定（GL-27）：显式声明字段后一律追加 id 兜底。"""
    if raw is None:
        return queryset.order_by(F("name").asc(nulls_last=True), "id")
    expressions = []
    for raw_field in raw.split(","):
        if not raw_field:
            return None
        descending = raw_field.startswith("-")
        field = raw_field[1:] if descending else raw_field
        if field not in ORDERING_FIELDS:
            return None
        expressions.append(
            F(field).desc(nulls_last=True) if descending else F(field).asc(nulls_last=True)
        )
    return queryset.order_by(*expressions, "id")


class BusinessPartnerListView(APIView):
    def get(self, request):
        unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in LIST_PARAMS}
        if unknown:
            return Response(unknown, status=400)

        queryset = BusinessPartner.objects.all()
        if "is_active" in request.query_params:
            is_active = _parse_bool(request.query_params.get("is_active"))
            if is_active is None:
                return Response({"is_active": ["只能是 true/false"]}, status=400)
            queryset = queryset.filter(is_active=is_active)

        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search)
                | Q(credit_code__icontains=search)
                | Q(bank_account__icontains=search)
            )

        ordered = _ordering(queryset, request.query_params.get("ordering"))
        if ordered is None:
            return Response({"ordering": ["非法排序字段"]}, status=400)

        paginator = StandardPagination()
        page = paginator.paginate_queryset(ordered, request, self)
        return paginator.get_paginated_response([_payload(item) for item in page])

    def post(self, request):
        values = _validated_data(_request_data(request))
        try:
            with transaction.atomic():
                item = BusinessPartner.objects.create(**values)
        except IntegrityError:
            raise ValidationError({"bank_account": [DUPLICATE_ACCOUNT_MESSAGE]})
        snapshot = _snapshot(item)
        write_log(
            action="create",
            table_name=TABLE_NAME,
            record_id=item.pk,
            record_desc=item.name,
            changes={key: {"old": None, "new": value} for key, value in snapshot.items()},
            user=request.user,
            request=request,
        )
        return Response(_payload(item), status=201)


class BusinessPartnerDetailView(APIView):
    def get_object(self, pk: int) -> BusinessPartner:
        item = BusinessPartner.objects.filter(pk=pk).first()
        if item is None:
            raise NotFound("往来单位不存在")
        return item

    def get(self, request, pk: int):
        return Response(_payload(self.get_object(pk)))

    def put(self, request, pk: int):
        return self._update(request, pk, partial=False)

    def patch(self, request, pk: int):
        return self._update(request, pk, partial=True)

    def http_method_not_allowed(self, request, *args, **kwargs):
        # BP-06：方法本身不提供，用 405 而不是 400（AP-07、AP-12）。
        if request.method.upper() == "DELETE":
            return Response({"error": DELETE_REFUSED_MESSAGE}, status=405)
        return super().http_method_not_allowed(request, *args, **kwargs)

    def _update(self, request, pk: int, *, partial: bool):
        item = self.get_object(pk)
        before = _snapshot(item)
        values = _validated_data(_request_data(request), instance=item, partial=partial)
        for field, value in values.items():
            setattr(item, field, value)
        changes = diff_changes(before, _snapshot(item))
        if not changes:
            # 变更集为空不写日志（LG-06a、E-08）。
            return Response(_payload(item))
        try:
            with transaction.atomic():
                item.save()
        except IntegrityError:
            raise ValidationError({"bank_account": [DUPLICATE_ACCOUNT_MESSAGE]})
        write_log(
            action="update",
            table_name=TABLE_NAME,
            record_id=item.pk,
            record_desc=item.name,
            changes=changes,
            user=request.user,
            request=request,
        )
        return Response(_payload(item))


class BusinessPartnerActiveView(APIView):
    """BP-07 下拉：只含启用项，字段只 4 个，上限两档（AP-19）。"""

    def get(self, request):
        unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in OPTION_PARAMS}
        if unknown:
            return Response(unknown, status=400)

        search = (request.query_params.get("search") or "").strip()
        queryset = BusinessPartner.objects.filter(is_active=True)
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search) | Q(bank_account__icontains=search)
            )
        limit = 500 if search else 200
        rows = list(queryset.order_by(F("name").asc(nulls_last=True), "id")[: limit + 1])
        truncated = len(rows) > limit
        return Response(
            {
                "items": [
                    {
                        "id": item.pk,
                        "name": item.name,
                        "bank_name": item.bank_name,
                        "bank_account": item.bank_account,
                    }
                    for item in rows[:limit]
                ],
                "truncated": truncated,
            }
        )
