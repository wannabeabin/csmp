"""项目管理接口：汽车与单车两条线共用一套规则。"""
from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import F, ProtectedError, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from csmp.audit import diff_changes, write_log
from csmp.errors import BusinessError
from csmp.models import (
    BikeContract,
    BikeProject,
    BikeProjectFile,
    BikeProjectInvestment,
    BikeSettlement,
    CarContract,
    CarProject,
    CarProjectFile,
    CarProjectInvestment,
    CarSettlement,
    User,
)
from csmp.pagination import StandardPagination
from csmp.serializers import real_name_of

STATUS_OPERATING = "运营中"
STATUS_WITHDRAWN = "已撤场"
STATUSES = {STATUS_OPERATING, STATUS_WITHDRAWN}

WRITABLE_FIELDS = {
    "project_id",
    "project_name",
    "platform_tag",
    "cooperation_mode",
    "wechat_public",
    "operating_company",
    "province",
    "city",
    "district",
    "address",
    "status",
    "built_at",
    "end_at",
    "owner",
    "remark",
}
READONLY_FIELDS = {"id", "created_at", "updated_at", "owner_name"}
LIST_PARAMS = {"status", "city", "cooperation_mode", "search", "ordering", "page", "page_size"}
OPTION_PARAMS = {"search"}
ORDERING_FIELDS = {"built_at", "end_at", "created_at", "project_name"}
TEXT_LIMITS = {
    "platform_tag": 50,
    "cooperation_mode": 30,
    "wechat_public": 50,
    "operating_company": 100,
    "province": 30,
    "city": 30,
    "district": 30,
    "address": 200,
}
SPECIAL_EMPTY_FIELDS = {"platform_tag", "cooperation_mode"}
DIRECT_END_AT_MESSAGE = "撤场时间只能通过撤场或中止撤场修改"

# 四类项目引用只在这里登记；删除保护（PR-21）与撤场合同闸门（PR-14）共用。
LINE_CONFIG = {
    "car": {
        "model": CarProject,
        "table_name": "car_projects",
        "references": (
            (CarContract, "合同"),
            (CarSettlement, "结算"),
            (CarProjectInvestment, "投入"),
            (CarProjectFile, "项目文件"),
        ),
    },
    "bike": {
        "model": BikeProject,
        "table_name": "bike_projects",
        "references": (
            (BikeContract, "合同"),
            (BikeSettlement, "结算"),
            (BikeProjectInvestment, "投入"),
            (BikeProjectFile, "项目文件"),
        ),
    },
}


def _request_data(request) -> dict:
    if not isinstance(request.data, dict):
        raise BusinessError("请求体必须是 JSON 对象")
    return request.data


def _is_reserved_null(value: str) -> bool:
    return value.strip().lower() in {"null", "undefined"}


def _clean_required_text(value, *, field: str, max_length: int, strip: bool, errors: dict):
    if not isinstance(value, str) or _is_reserved_null(value):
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


def _clean_optional_text(value, *, field: str, max_length: int | None, errors: dict):
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        errors[field] = ["必须是字符串或 null"]
        return None
    if _is_reserved_null(value):
        errors[field] = ["必须是合法字符串"]
        return None
    if value.strip() == "" or (field in SPECIAL_EMPTY_FIELDS and value == "未设置"):
        return None
    if max_length is not None and len(value) > max_length:
        errors[field] = [f"最长 {max_length} 字"]
        return None
    return value


def _clean_datetime(value, *, field: str, errors: dict):
    if value is None or value == "":
        return None
    if not isinstance(value, str) or _is_reserved_null(value):
        errors[field] = ["时间格式不正确"]
        return None
    parsed = parse_datetime(value)
    if parsed is None:
        errors[field] = ["时间格式不正确"]
        return None
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed


def _clean_owner(value, *, errors: dict):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        errors["owner"] = ["负责人必须是用户 id"]
        return None
    if isinstance(value, int):
        user_id = value
    elif isinstance(value, str) and value.isdigit() and not _is_reserved_null(value):
        user_id = int(value)
    else:
        errors["owner"] = ["负责人必须是用户 id"]
        return None
    user = User.objects.filter(pk=user_id).first()
    if user is None:
        errors["owner"] = ["负责人不存在"]
        return None
    return user.pk


def _format_datetime(value) -> str:
    return timezone.localtime(value).isoformat()


def _snapshot(item) -> dict:
    return {
        "project_id": item.project_id,
        "project_name": item.project_name,
        "platform_tag": item.platform_tag,
        "cooperation_mode": item.cooperation_mode,
        "wechat_public": item.wechat_public,
        "operating_company": item.operating_company,
        "province": item.province,
        "city": item.city,
        "district": item.district,
        "address": item.address,
        "status": item.status,
        "built_at": item.built_at,
        "end_at": item.end_at,
        "owner": item.owner_id,
        "remark": item.remark,
    }


def _payload(item) -> dict:
    return {
        "id": item.pk,
        "project_id": item.project_id,
        "project_name": item.project_name,
        "platform_tag": item.platform_tag if item.platform_tag is not None else "未设置",
        "cooperation_mode": item.cooperation_mode if item.cooperation_mode is not None else "未设置",
        "wechat_public": item.wechat_public,
        "operating_company": item.operating_company,
        "province": item.province,
        "city": item.city,
        "district": item.district,
        "address": item.address,
        "status": item.status,
        "built_at": _format_datetime(item.built_at) if item.built_at else None,
        "end_at": _format_datetime(item.end_at) if item.end_at else None,
        "owner": item.owner_id,
        "owner_name": real_name_of(item.owner) if item.owner else "",
        "remark": item.remark,
        "created_at": _format_datetime(item.created_at),
        "updated_at": _format_datetime(item.updated_at),
    }


def _reference_breakdown(config: dict, project_pk: int) -> list[tuple[str, int]]:
    return [
        (label, model.objects.filter(project_id=project_pk).count())
        for model, label in config["references"]
    ]


def _reference_error(config: dict, project_pk: int) -> Response:
    breakdown = _reference_breakdown(config, project_pk)
    details = "、".join(f"{label} {count} 条" for label, count in breakdown)
    return Response({"error": f"无法删除项目：{details}"}, status=400)


def _active_contract_error(config: dict, project_pk: int) -> None:
    contract_model = config["references"][0][0]
    queryset = contract_model.objects.filter(project_id=project_pk, status="进行中").order_by("pk")
    count = queryset.count()
    if not count:
        return
    codes = list(queryset.values_list("contract_code", flat=True)[:5])
    suffix = "等" if count > 5 else ""
    raise BusinessError(
        f"项目名下仍有 {count} 份进行中合同：{'、'.join(codes)}{suffix}，请先终止这些合同"
    )


def _validate_lifecycle(
    config: dict, *, instance, values: dict, creating: bool, partial: bool, errors: dict
) -> None:
    if creating:
        final_status = values["status"]
        final_end_at = values["end_at"]
        if final_status == STATUS_WITHDRAWN and final_end_at is None:
            errors.setdefault("end_at", []).append("状态为已撤场时撤场时间必填")
        if final_status == STATUS_OPERATING and final_end_at is not None:
            errors.setdefault("end_at", []).append(DIRECT_END_AT_MESSAGE)
        return

    current_status = instance.status
    current_end_at = instance.end_at
    final_status = values.get("status", current_status)
    final_end_at = values.get("end_at", current_end_at)
    entering = current_status == STATUS_OPERATING and final_status == STATUS_WITHDRAWN
    leaving = current_status == STATUS_WITHDRAWN and final_status == STATUS_OPERATING

    if final_status == STATUS_WITHDRAWN and final_end_at is None:
        errors.setdefault("end_at", []).append("状态为已撤场时撤场时间必填")
        return

    if entering:
        if current_end_at is not None and final_end_at <= current_end_at:
            raise BusinessError(
                f"撤场时间必须晚于上次撤场时间 {_format_datetime(current_end_at)}"
            )
        _active_contract_error(config, instance.pk)
        return

    if leaving:
        if "end_at" not in values or values["end_at"] is None:
            # PATCH 省略 end_at 是“改回运营中”并保留历史；显式 null 是“中止撤场”。
            return
        if values["end_at"] != current_end_at:
            errors.setdefault("end_at", []).append(DIRECT_END_AT_MESSAGE)
        return

    if "end_at" in values:
        # PUT 中原样提交当前值合法；PATCH 在运营中显式提交 null 按直接清空拒绝。
        if values["end_at"] != current_end_at or (
            partial and current_status == STATUS_OPERATING and values["end_at"] is None
        ):
            errors.setdefault("end_at", []).append(DIRECT_END_AT_MESSAGE)


def _validated_data(
    data: dict,
    *,
    config: dict,
    instance=None,
    partial: bool = False,
    actor=None,
) -> dict:
    unknown = {key: ["未知字段"] for key in data if key not in WRITABLE_FIELDS | READONLY_FIELDS}
    if unknown:
        raise ValidationError(unknown)
    readonly = {key: ["只读字段"] for key in data if key in READONLY_FIELDS}
    if readonly:
        raise ValidationError(readonly)

    creating = instance is None
    if not partial:
        required = {"project_id", "project_name"} if creating else WRITABLE_FIELDS
        missing = {field: ["该字段必填"] for field in sorted(required) if field not in data}
        if missing:
            raise ValidationError(missing)
    elif not data:
        raise BusinessError("没有需要更新的字段")

    model = config["model"]
    values: dict = {}
    errors: dict[str, list[str]] = {}

    if "project_id" in data:
        project_id = _clean_required_text(
            data["project_id"], field="project_id", max_length=50, strip=True, errors=errors
        )
        if project_id is not None:
            values["project_id"] = project_id
    elif creating:
        errors["project_id"] = ["该字段必填"]

    if "project_name" in data:
        project_name = _clean_required_text(
            data["project_name"], field="project_name", max_length=100, strip=False, errors=errors
        )
        if project_name is not None:
            values["project_name"] = project_name
    elif creating:
        errors["project_name"] = ["该字段必填"]

    for field, max_length in TEXT_LIMITS.items():
        if field in data:
            cleaned = _clean_optional_text(
                data[field], field=field, max_length=max_length, errors=errors
            )
            if field not in errors:
                values[field] = cleaned
        elif creating:
            values[field] = None

    if "remark" in data:
        remark = _clean_optional_text(data["remark"], field="remark", max_length=None, errors=errors)
        if "remark" not in errors:
            values["remark"] = remark
    elif creating:
        values["remark"] = None

    if "status" in data:
        status = data["status"]
        if not isinstance(status, str) or status not in STATUSES:
            errors["status"] = ["状态只能是运营中或已撤场"]
        else:
            values["status"] = status
    elif creating:
        values["status"] = STATUS_OPERATING

    for field in ("built_at", "end_at"):
        if field in data:
            cleaned = _clean_datetime(data[field], field=field, errors=errors)
            if field not in errors:
                values[field] = cleaned
        elif creating:
            values[field] = None

    if "owner" in data:
        owner_id = _clean_owner(data["owner"], errors=errors)
        if "owner" not in errors:
            values["owner_id"] = owner_id
    elif creating:
        values["owner_id"] = actor.pk if actor is not None else None

    candidate_project_id = values.get(
        "project_id", instance.project_id if instance is not None else None
    )
    if candidate_project_id and "project_id" not in errors:
        duplicates = model.objects.filter(project_id=candidate_project_id)
        if instance is not None:
            duplicates = duplicates.exclude(pk=instance.pk)
        if duplicates.exists():
            errors["project_id"] = ["该小区ID已存在"]

    candidate_built_at = values.get("built_at", instance.built_at if instance is not None else None)
    candidate_end_at = values.get("end_at", instance.end_at if instance is not None else None)
    candidate_status = values.get("status", instance.status if instance is not None else STATUS_OPERATING)
    if (
        candidate_built_at is not None
        and candidate_end_at is not None
        and candidate_end_at < candidate_built_at
    ):
        errors.setdefault("end_at", []).append("撤场时间不得早于建站时间")

    if not errors and candidate_status in STATUSES:
        _validate_lifecycle(
            config,
            instance=instance,
            values=values,
            creating=creating,
            partial=partial,
            errors=errors,
        )

    if errors:
        raise ValidationError(errors)
    return values


class ProjectBaseView(APIView):
    line = ""

    @property
    def config(self) -> dict:
        return LINE_CONFIG[self.line]

    @property
    def model(self):
        return self.config["model"]


class ProjectListView(ProjectBaseView):
    def get(self, request):
        unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in LIST_PARAMS}
        if unknown:
            return Response(unknown, status=400)

        queryset = self.model.objects.select_related("owner").all()
        status = request.query_params.get("status")
        if status is not None:
            if status not in STATUSES:
                return Response({"status": ["非法状态"]}, status=400)
            queryset = queryset.filter(status=status)
        city = request.query_params.get("city")
        if city is not None:
            queryset = queryset.filter(city=city)
        if "cooperation_mode" in request.query_params:
            cooperation_mode = request.query_params.get("cooperation_mode")
            if cooperation_mode in (None, "", "未设置"):
                queryset = queryset.filter(cooperation_mode__isnull=True)
            else:
                queryset = queryset.filter(cooperation_mode=cooperation_mode)
        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                Q(project_id__icontains=search)
                | Q(project_name__icontains=search)
                | Q(address__icontains=search)
                | Q(platform_tag__icontains=search)
            )

        ordering = request.query_params.get("ordering")
        if ordering is not None:
            expressions = []
            for raw_field in ordering.split(","):
                if not raw_field:
                    return Response({"ordering": ["非法排序字段"]}, status=400)
                descending = raw_field.startswith("-")
                field = raw_field[1:] if descending else raw_field
                if field not in ORDERING_FIELDS or field.startswith("-") or field.endswith("-"):
                    return Response({"ordering": ["非法排序字段"]}, status=400)
                expressions.append(
                    F(field).desc(nulls_last=True) if descending else F(field).asc(nulls_last=True)
                )
            queryset = queryset.order_by(*expressions, "id")
        else:
            queryset = queryset.order_by(F("created_at").desc(nulls_last=True), "id")

        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request, self)
        return paginator.get_paginated_response([_payload(item) for item in page])

    def post(self, request):
        values = _validated_data(
            _request_data(request), config=self.config, actor=request.user
        )
        try:
            with transaction.atomic():
                item = self.model.objects.create(**values)
        except IntegrityError:
            raise ValidationError({"project_id": ["该小区ID已存在"]})
        snapshot = _snapshot(item)
        write_log(
            action="create",
            table_name=self.config["table_name"],
            record_id=item.pk,
            record_desc=f"{item.project_id} - {item.project_name}",
            changes=diff_changes({key: None for key in snapshot}, snapshot),
            user=request.user,
            request=request,
        )
        return Response(_payload(item), status=201)


class ProjectDetailView(ProjectBaseView):
    def get_object(self, pk: int):
        item = self.model.objects.select_related("owner").filter(pk=pk).first()
        if item is None:
            raise NotFound("项目不存在")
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
        values = _validated_data(
            _request_data(request), config=self.config, instance=item, partial=partial
        )
        for field, value in values.items():
            setattr(item, field, value)
        changes = diff_changes(before, _snapshot(item))
        if not changes:
            return Response(_payload(item))

        try:
            with transaction.atomic():
                item.save()
        except IntegrityError:
            raise ValidationError({"project_id": ["该小区ID已存在"]})
        write_log(
            action="update",
            table_name=self.config["table_name"],
            record_id=item.pk,
            record_desc=f"{item.project_id} - {item.project_name}",
            changes=changes,
            user=request.user,
            request=request,
        )
        return Response(_payload(item))

    def delete(self, request, pk: int):
        item = self.get_object(pk)
        if sum(count for _label, count in _reference_breakdown(self.config, item.pk)):
            return _reference_error(self.config, item.pk)

        before = _snapshot(item)
        try:
            with transaction.atomic():
                item.delete()
        except (ProtectedError, IntegrityError):
            if sum(count for _label, count in _reference_breakdown(self.config, item.pk)):
                return _reference_error(self.config, item.pk)
            return Response({"error": "项目刚被其他记录引用，无法删除"}, status=400)
        write_log(
            action="delete",
            table_name=self.config["table_name"],
            record_id=pk,
            record_desc=f"{before['project_id']} - {before['project_name']}",
            changes=diff_changes(before, {key: None for key in before}),
            user=request.user,
            request=request,
        )
        return Response(status=204)


class ProjectOptionsView(ProjectBaseView):
    def get(self, request):
        unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in OPTION_PARAMS}
        if unknown:
            return Response(unknown, status=400)
        search = request.query_params.get("search") or ""
        queryset = self.model.objects.all()
        if search:
            queryset = queryset.filter(
                Q(project_id__icontains=search) | Q(project_name__icontains=search)
            )
        limit = 500 if search else 200
        rows = list(queryset.order_by("project_id", "id")[: limit + 1])
        truncated = len(rows) > limit
        return Response(
            {
                "items": [
                    {
                        "project_id": item.project_id,
                        "project_name": item.project_name,
                        "province": item.province,
                        "city": item.city,
                        "district": item.district,
                        "address": item.address,
                        "status": item.status,
                    }
                    for item in rows[:limit]
                ],
                "truncated": truncated,
            }
        )


class CarProjectListView(ProjectListView):
    line = "car"


class CarProjectDetailView(ProjectDetailView):
    line = "car"


class CarProjectOptionsView(ProjectOptionsView):
    line = "car"


class BikeProjectListView(ProjectListView):
    line = "bike"


class BikeProjectDetailView(ProjectDetailView):
    line = "bike"


class BikeProjectOptionsView(ProjectOptionsView):
    line = "bike"
