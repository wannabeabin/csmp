"""类型字典接口与五类业务共用的类型闸门。"""
from __future__ import annotations

from collections import defaultdict

from django.db import IntegrityError, transaction
from django.db.models import Count, ProtectedError
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from csmp.audit import diff_changes, write_log
from csmp.errors import BusinessError
from csmp.models import (
    BikeContract,
    BikeProjectFile,
    BikeProjectInvestment,
    BikeSettlement,
    BusinessType,
    CarContract,
    CarProjectFile,
    CarProjectInvestment,
    CarSettlement,
    MiscRecord,
)
from csmp.pagination import StandardPagination

SCOPES = {value for value, _label in BusinessType.SCOPE_CHOICES}
WRITABLE_FIELDS = {"name", "scope", "sort_order", "is_active", "remark"}
READONLY_FIELDS = {"id", "created_at", "updated_at", "used_count"}
LIST_PARAMS = {"scope", "is_active", "search", "ordering", "page", "page_size"}
OPTION_PARAMS = {"scope", "search"}

# 九张引用表只在这里登记，列表统计与删除保护共用同一口径。
TYPE_REFERENCES = (
    (CarSettlement, "fee_type", "汽车结算"),
    (BikeSettlement, "fee_type", "单车结算"),
    (CarProjectInvestment, "investment_type", "汽车投入"),
    (BikeProjectInvestment, "investment_type", "单车投入"),
    (CarProjectFile, "file_type", "汽车项目文件"),
    (BikeProjectFile, "file_type", "单车项目文件"),
    (MiscRecord, "record_type", "杂项备查"),
    (CarContract, "contract_type", "汽车合同"),
    (BikeContract, "contract_type", "单车合同"),
)

TRUE_VALUES = {"true", "1", "yes", "on", "是"}
FALSE_VALUES = {"false", "0", "no", "off", "否"}


def _parse_bool(value):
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


def is_deposit_type(item: BusinessType | None) -> bool:
    """押金只按当前名称精确识别，不使用历史名称、别名或模糊匹配。"""
    return bool(
        item is not None
        and item.scope == BusinessType.SCOPE_SETTLEMENT
        and item.name.strip() == "押金"
    )


def validate_business_type(
    type_id,
    *,
    scope: str,
    field: str,
    label: str,
    current_id=None,
    empty_hint: str | None = None,
) -> BusinessType:
    """CS-05~CS-08 的唯一入口：原类型放行、scope 校验、启用校验。"""
    try:
        item = BusinessType.objects.filter(pk=type_id).first()
    except (TypeError, ValueError):
        item = None
    if item is None:
        raise ValidationError({field: ["类型不存在，请先在类型字典中创建"]})
    if current_id is not None and item.pk == current_id:
        return item
    if item.scope != scope:
        if not BusinessType.objects.filter(scope=scope).exists():
            message = empty_hint or f"还没有可用的{label}类型"
        else:
            message = f"该类型不适用于{label}"
        raise ValidationError({field: [message]})
    if not item.is_active:
        raise ValidationError({field: ["该类型已停用，请选择其他类型或先在类型字典中启用"]})
    return item


def _reference_breakdown(type_id: int) -> list[tuple[str, int]]:
    return [
        (label, model.objects.filter(**{field: type_id}).count())
        for model, field, label in TYPE_REFERENCES
    ]


def _used_counts(items: list[BusinessType]) -> dict[int, int]:
    ids = [item.pk for item in items]
    counts: dict[int, int] = defaultdict(int)
    if not ids:
        return counts
    for model, field, _label in TYPE_REFERENCES:
        rows = (
            model.objects.filter(**{f"{field}__in": ids})
            .values(field)
            .annotate(total=Count("pk"))
        )
        for row in rows:
            counts[row[field]] += row["total"]
    return counts


def _snapshot(item: BusinessType) -> dict:
    return {
        "name": item.name,
        "scope": item.scope,
        "sort_order": item.sort_order,
        "is_active": item.is_active,
        "remark": item.remark,
    }


def _payload(item: BusinessType, used_count: int | None = None) -> dict:
    if used_count is None:
        used_count = sum(count for _label, count in _reference_breakdown(item.pk))
    return {
        "id": item.pk,
        "name": item.name,
        "scope": item.scope,
        "sort_order": item.sort_order,
        "is_active": item.is_active,
        "remark": item.remark,
        "used_count": used_count,
        "created_at": timezone.localtime(item.created_at).isoformat(),
        "updated_at": timezone.localtime(item.updated_at).isoformat(),
    }


def _request_data(request) -> dict:
    if not isinstance(request.data, dict):
        raise BusinessError("请求体必须是 JSON 对象")
    return request.data


def _validated_data(data: dict, *, instance: BusinessType | None = None, partial: bool = False) -> dict:
    unknown = {key: ["未知字段"] for key in data if key not in WRITABLE_FIELDS | READONLY_FIELDS}
    if unknown:
        raise ValidationError(unknown)
    readonly = {key: ["只读字段"] for key in data if key in READONLY_FIELDS}
    if readonly:
        raise ValidationError(readonly)

    creating = instance is None
    if not partial:
        required = WRITABLE_FIELDS if not creating else {"name"}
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
                errors["name"] = ["该字段必填"]
            elif len(name) > 30:
                errors["name"] = ["最长 30 字"]
            else:
                values["name"] = name
    elif creating:
        errors["name"] = ["该字段必填"]

    if "scope" in data:
        scope = data["scope"]
        if instance is not None and scope != instance.scope:
            errors["scope"] = ["适用范围创建后不可修改"]
        elif not isinstance(scope, str) or scope not in SCOPES:
            errors["scope"] = ["适用范围只能是 settlement、investment、project_file、misc、contract"]
        else:
            values["scope"] = scope
    elif creating:
        values["scope"] = BusinessType.SCOPE_SETTLEMENT

    if "sort_order" in data:
        sort_order = data["sort_order"]
        if isinstance(sort_order, bool) or not isinstance(sort_order, int):
            errors["sort_order"] = ["必须是整数"]
        else:
            values["sort_order"] = sort_order
    elif creating:
        values["sort_order"] = 0

    if "is_active" in data:
        is_active = _parse_bool(data["is_active"])
        if is_active is None:
            errors["is_active"] = ["只能是 true/false"]
        else:
            values["is_active"] = is_active
    elif creating:
        values["is_active"] = True

    if "remark" in data:
        remark = data["remark"]
        if remark is not None and not isinstance(remark, str):
            errors["remark"] = ["必须是字符串或 null"]
        else:
            values["remark"] = None if remark in (None, "") else remark
    elif creating:
        values["remark"] = None

    candidate_name = values.get("name", instance.name if instance is not None else None)
    candidate_scope = values.get("scope", instance.scope if instance is not None else None)
    if candidate_name is not None and candidate_scope in SCOPES:
        duplicates = BusinessType.objects.filter(name=candidate_name, scope=candidate_scope)
        if instance is not None:
            duplicates = duplicates.exclude(pk=instance.pk)
        if duplicates.exists():
            errors["name"] = ["同一适用范围下名称已存在"]

    if errors:
        raise ValidationError(errors)
    return values


class BusinessTypeListView(APIView):
    def get(self, request):
        unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in LIST_PARAMS}
        if unknown:
            return Response(unknown, status=400)

        queryset = BusinessType.objects.all()
        scope = request.query_params.get("scope")
        if scope is not None:
            if scope not in SCOPES:
                return Response({"scope": ["非法适用范围"]}, status=400)
            queryset = queryset.filter(scope=scope)
        if "is_active" in request.query_params:
            is_active = _parse_bool(request.query_params.get("is_active"))
            if is_active is None:
                return Response({"is_active": ["只能是 true/false"]}, status=400)
            queryset = queryset.filter(is_active=is_active)
        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(name__icontains=search)

        ordering = request.query_params.get("ordering")
        if ordering is not None:
            fields = []
            for raw_field in ordering.split(","):
                field = raw_field[1:] if raw_field.startswith("-") else raw_field
                if field not in {"sort_order", "created_at"}:
                    return Response({"ordering": ["非法排序字段"]}, status=400)
                fields.append(raw_field)
            queryset = queryset.order_by(*fields, "id")
        else:
            queryset = queryset.order_by("sort_order", "id")

        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request, self)
        counts = _used_counts(page)
        return paginator.get_paginated_response([_payload(item, counts[item.pk]) for item in page])

    def post(self, request):
        values = _validated_data(_request_data(request))
        try:
            with transaction.atomic():
                item = BusinessType.objects.create(**values)
        except IntegrityError:
            raise ValidationError({"name": ["同一适用范围下名称已存在"]})
        write_log(
            action="create",
            table_name="business_types",
            record_id=item.pk,
            record_desc=item.name,
            changes={key: {"old": None, "new": value} for key, value in _snapshot(item).items()},
            user=request.user,
            request=request,
        )
        return Response(_payload(item), status=201)


class BusinessTypeDetailView(APIView):
    def get_object(self, pk: int) -> BusinessType:
        item = BusinessType.objects.filter(pk=pk).first()
        if item is None:
            raise NotFound("类型不存在，请检查类型字典")
        return item

    def get(self, request, pk: int):
        return Response(_payload(self.get_object(pk)))

    def put(self, request, pk: int):
        return self._update(request, pk, partial=False)

    def patch(self, request, pk: int):
        return self._update(request, pk, partial=True)

    def _update(self, request, pk: int, *, partial: bool):
        item = self.get_object(pk)
        before = _snapshot(item)
        values = _validated_data(_request_data(request), instance=item, partial=partial)
        try:
            with transaction.atomic():
                for field, value in values.items():
                    setattr(item, field, value)
                item.save()
        except IntegrityError:
            raise ValidationError({"name": ["同一适用范围下名称已存在"]})
        changes = diff_changes(before, _snapshot(item))
        if changes:
            write_log(
                action="update",
                table_name="business_types",
                record_id=item.pk,
                record_desc=item.name,
                changes=changes,
                user=request.user,
                request=request,
            )
        return Response(_payload(item))

    def delete(self, request, pk: int):
        item = self.get_object(pk)
        breakdown = _reference_breakdown(item.pk)
        total = sum(count for _label, count in breakdown)
        if total:
            distribution = "、".join(f"{label} {count} 条" for label, count in breakdown if count)
            return Response(
                {"error": f"该类型已被 {total} 条记录使用，请改为停用；{distribution}"},
                status=400,
            )

        before = _snapshot(item)
        try:
            with transaction.atomic():
                item.delete()
        except (ProtectedError, IntegrityError):
            breakdown = _reference_breakdown(pk)
            total = sum(count for _label, count in breakdown)
            message = (
                f"该类型已被 {total} 条记录使用，请改为停用"
                if total
                else "该类型刚被其他记录使用，请改为停用"
            )
            return Response({"error": message}, status=400)
        write_log(
            action="delete",
            table_name="business_types",
            record_id=pk,
            record_desc=before["name"],
            changes={key: {"old": value, "new": None} for key, value in before.items()},
            user=request.user,
            request=request,
        )
        return Response(status=204)


class BusinessTypeOptionsView(APIView):
    def get(self, request):
        unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in OPTION_PARAMS}
        if unknown:
            return Response(unknown, status=400)
        scope = request.query_params.get("scope")
        if scope not in SCOPES:
            return Response({"scope": ["scope 必填且必须是五个合法值之一"]}, status=400)

        search = request.query_params.get("search") or ""
        queryset = BusinessType.objects.filter(scope=scope, is_active=True)
        if search:
            queryset = queryset.filter(name__icontains=search)
        limit = 500 if search else 200
        rows = list(queryset.order_by("sort_order", "id")[: limit + 1])
        truncated = len(rows) > limit
        return Response(
            {
                "items": [{"id": item.pk, "name": item.name} for item in rows[:limit]],
                "truncated": truncated,
            }
        )
