"""项目投入接口：汽车与单车两条线共用一套规则。

投入是项目成本台账：只出不进，没有「是否已付」，也没有结算周期，
不关联合同（IV-12、IV-14）。收付方六列与结算同构（CS-09 ~ CS-11）。
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from csmp.api.gates import project_gate_violation
from csmp.api.types import validate_business_type
from csmp.audit import diff_changes, write_log
from csmp.errors import BusinessError
from csmp.models import (
    BikeProject,
    BikeProjectInvestment,
    CarProject,
    CarProjectInvestment,
)
from csmp.pagination import StandardPagination
from csmp.serializers import real_name_of

# 5.4 的可写字段：没有 contract / period_start / period_end / is_paid（IV-12、IV-14）。
WRITABLE_FIELDS = {
    "project_id",
    "investment_type",
    "amount",
    "paid_date",
    "payee_name",
    "payee_bank_name",
    "payee_bank_account",
    "payer_name",
    "payer_bank_name",
    "payer_bank_account",
    "payment_method",
    "payment_reference",
    "remark",
}
READONLY_FIELDS = {
    "id",
    "created_at",
    "updated_at",
    "created_by",
    "created_by_name",
    "project_name",
    "investment_type_name",
}
# AP-17：投入的筛选只有类型、小区、付款日期区间；多一个参数即 400（AP-18）。
LIST_PARAMS = {
    "investment_type",
    "project_id",
    "paid_date_from",
    "paid_date_to",
    "search",
    "ordering",
    "page",
    "page_size",
}
ORDERING_FIELDS = {"paid_date", "amount", "created_at"}

# 收付方六列与付款方式/流水号的长度，对应 5.4；与结算完全一致（CS-09）。
TEXT_LIMITS = {
    "payee_name": 200,
    "payee_bank_name": 200,
    "payee_bank_account": 50,
    "payer_name": 200,
    "payer_bank_name": 200,
    "payer_bank_account": 50,
    "payment_method": 20,
    "payment_reference": 100,
}

EMPTY_TYPE_HINT = "还没有可用的投入类型，请先在类型字典中新增（适用范围选投入）"

LINE_CONFIG = {
    "car": {
        "model": CarProjectInvestment,
        "project_model": CarProject,
        "table_name": "car_project_investments",
        "label": "汽车",
    },
    "bike": {
        "model": BikeProjectInvestment,
        "project_model": BikeProject,
        "table_name": "bike_project_investments",
        "label": "单车",
    },
}


def _format_date(value) -> str | None:
    return value.isoformat() if value else None


def _format_datetime(value) -> str | None:
    return timezone.localtime(value).isoformat() if value else None


def _is_reserved_null(value) -> bool:
    return isinstance(value, str) and value.strip().lower() in {"null", "undefined"}


def _clean_optional_text(value, *, field, max_length, errors):
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        errors[field] = ["必须是字符串或 null"]
        return None
    if _is_reserved_null(value):
        errors[field] = ["必须是合法字符串"]
        return None
    if value.strip() == "":
        return None
    if max_length is not None and len(value) > max_length:
        errors[field] = [f"最长 {max_length} 字"]
        return None
    return value


def _clean_date(value, *, field, errors):
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    errors[field] = ["日期格式不正确"]
    return None


def _clean_id(value, *, field, errors):
    if isinstance(value, bool):
        errors[field] = ["必须是类型 id"]
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        s = value.strip()
        if s.isdigit():
            return int(s)
    errors[field] = ["必须是类型 id"]
    return None


def _clean_decimal(value, *, field, errors):
    if isinstance(value, bool) or not isinstance(value, str):
        errors[field] = ["金额请用字符串"]
        return None
    s = value.strip()
    if s.startswith("-"):
        errors[field] = ["金额不能为负数"]
        return None
    if not re.fullmatch(r"[0-9]{1,10}(\.[0-9]{1,2})?", s):
        if "." in s and len(s.split(".", 1)[1]) > 2:
            errors[field] = ["金额最多两位小数"]
        elif "." not in s and s.isdigit() and len(s) > 10:
            errors[field] = ["金额超出范围"]
        else:
            errors[field] = ["金额格式不正确"]
        return None
    return Decimal(s).quantize(Decimal("0.01"))


def _parse_int_or_none(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        s = value.strip()
        if s.isdigit():
            return int(s)
    return None


def _parse_query_date(value):
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _json_dict(request) -> dict:
    data = request.data
    if hasattr(data, "getlist") or not isinstance(data, dict):
        raise BusinessError("请求体必须是 JSON 对象")
    return data


def _snapshot(item) -> dict:
    """审计用业务值：小区ID 与类型名称，不用外键 id（任务卡「审计业务值」）。"""
    return {
        "project_id": item.project.project_id if item.project_id else None,
        "investment_type": item.investment_type.name if item.investment_type_id else None,
        "amount": item.amount,
        "paid_date": item.paid_date,
        "payee_name": item.payee_name,
        "payee_bank_name": item.payee_bank_name,
        "payee_bank_account": item.payee_bank_account,
        "payer_name": item.payer_name,
        "payer_bank_name": item.payer_bank_name,
        "payer_bank_account": item.payer_bank_account,
        "payment_method": item.payment_method,
        "payment_reference": item.payment_reference,
        "remark": item.remark,
    }


def _payload(item) -> dict:
    project = item.project
    investment_type = item.investment_type
    return {
        "id": item.pk,
        "project_id": project.project_id if project is not None else None,
        "project_name": project.project_name if project is not None else None,
        "investment_type": item.investment_type_id,
        "investment_type_name": investment_type.name if investment_type is not None else None,
        "amount": str(item.amount),
        "paid_date": _format_date(item.paid_date),
        "payee_name": item.payee_name,
        "payee_bank_name": item.payee_bank_name,
        "payee_bank_account": item.payee_bank_account,
        "payer_name": item.payer_name,
        "payer_bank_name": item.payer_bank_name,
        "payer_bank_account": item.payer_bank_account,
        "payment_method": item.payment_method,
        "payment_reference": item.payment_reference,
        "remark": item.remark,
        "created_by": item.created_by_id,
        "created_by_name": real_name_of(item.created_by) if item.created_by_id else "",
        "created_at": _format_datetime(item.created_at),
        "updated_at": _format_datetime(item.updated_at),
    }


def _validated_data(data, *, config, instance=None, partial=False, actor=None) -> dict:
    project_model = config["project_model"]

    unknown = {key: ["未知字段"] for key in data if key not in WRITABLE_FIELDS | READONLY_FIELDS}
    if unknown:
        raise ValidationError(unknown)
    readonly = {key: ["只读字段"] for key in data if key in READONLY_FIELDS}
    if readonly:
        raise ValidationError(readonly)

    creating = instance is None
    if not partial:
        # POST 只需两个必填项，其余走 5.4 的缺省值；PUT 必须提交全部可写字段（AP-07b）。
        required = {"project_id", "investment_type"} if creating else WRITABLE_FIELDS
        missing = {field: ["该字段必填"] for field in sorted(required) if field not in data}
        if "investment_type" in missing:
            missing["investment_type"] = ["请选择投入类型"]
        if missing:
            raise ValidationError(missing)
    elif not data:
        raise BusinessError("没有需要更新的字段")

    values: dict = {}
    errors: dict[str, list[str]] = {}

    # project_id（IV-01、GL-04）：接口收编号，库里存 id。
    if "project_id" in data:
        pid = data["project_id"]
        if not isinstance(pid, str) or _is_reserved_null(pid):
            errors["project_id"] = ["该字段必填" if pid in (None, "") else "必须是合法字符串"]
        else:
            cleaned = pid.strip()
            if not cleaned:
                errors["project_id"] = ["该字段必填"]
            elif len(cleaned) > 50:
                errors["project_id"] = ["最长 50 字"]
            else:
                project = project_model.objects.filter(project_id=cleaned).first()
                if project is None:
                    errors["project_id"] = ["项目不存在，请先在项目表中创建该项目"]
                else:
                    values["project"] = project
    elif creating:
        errors["project_id"] = ["该字段必填"]

    # investment_type（IV-02 ~ IV-04，复用类型闸门，不另写一套 scope 校验）
    if "investment_type" in data:
        raw = data["investment_type"]
        if raw in (None, ""):
            errors["investment_type"] = ["请选择投入类型"]
        else:
            type_id = _clean_id(raw, field="investment_type", errors=errors)
            if type_id is not None and "investment_type" not in errors:
                current_id = instance.investment_type_id if instance is not None else None
                try:
                    values["investment_type"] = validate_business_type(
                        type_id,
                        scope="investment",
                        field="investment_type",
                        label="投入",
                        current_id=current_id,
                        empty_hint=EMPTY_TYPE_HINT,
                    )
                except ValidationError as exc:
                    errors["investment_type"] = list(
                        exc.detail.get("investment_type", ["请选择投入类型"])
                    )
    elif creating:
        errors["investment_type"] = ["请选择投入类型"]

    # amount（IV-05）：非负 Decimal 字符串，缺省 0。
    if "amount" in data:
        v = data["amount"]
        if v in (None, ""):
            errors["amount"] = ["该字段不能为空，请给出值或省略"]
        else:
            amt = _clean_decimal(v, field="amount", errors=errors)
            if "amount" not in errors:
                values["amount"] = amt
    elif creating:
        values["amount"] = Decimal("0.00")

    # paid_date（IV-06）：可空，只用于现金流与对账。
    if "paid_date" in data:
        v = data["paid_date"]
        if v in (None, ""):
            values["paid_date"] = None
        else:
            d = _clean_date(v, field="paid_date", errors=errors)
            if "paid_date" not in errors:
                values["paid_date"] = d
    elif creating:
        values["paid_date"] = None

    # 收付方六列与付款方式/流水号（IV-08、CS-09 ~ CS-11）：全部可空、彼此独立、纯文本。
    for field, max_length in TEXT_LIMITS.items():
        if field in data:
            cleaned = _clean_optional_text(data[field], field=field, max_length=max_length, errors=errors)
            if field not in errors:
                values[field] = cleaned
        elif creating:
            values[field] = None

    # remark（GL-28）
    if "remark" in data:
        v = data["remark"]
        if v is not None and not isinstance(v, str):
            errors["remark"] = ["必须是字符串或 null"]
        else:
            if v in (None, "") or (isinstance(v, str) and v.strip() == ""):
                values["remark"] = None
            else:
                values["remark"] = v
    elif creating:
        values["remark"] = None

    # 撤场闸门（IV-13，复用 gates：新建看所属项目，迁入/迁出看两端）
    old_project = instance.project if instance is not None else None
    new_project = values.get("project")
    gate = project_gate_violation(
        creating=creating, old_project=old_project, new_project=new_project, business="投入"
    )
    if gate is not None:
        field, message = gate
        errors.setdefault(field, []).append(message)

    if creating:
        values["created_by"] = actor

    if errors:
        raise ValidationError(errors)
    return values


def _summary(queryset) -> dict:
    """IV-11：只有 count 与 total_amount；按筛选后全量、Python Decimal 相加（GL-10、E-05）。"""
    total = Decimal("0.00")
    count = 0
    for amount in queryset.values_list("amount", flat=True):
        value = amount if isinstance(amount, Decimal) else Decimal(str(amount))
        total += value.quantize(Decimal("0.01"))
        count += 1
    return {
        "count": count,
        "total_amount": str(total.quantize(Decimal("0.01"))),
    }


class InvestmentBaseView(APIView):
    line = ""

    @property
    def config(self):
        return LINE_CONFIG[self.line]

    @property
    def model(self):
        return self.config["model"]

    @property
    def project_model(self):
        return self.config["project_model"]

    def get_object(self, pk: int):
        item = (
            self.model.objects.select_related(
                "project", "investment_type", "created_by", "created_by__profile"
            )
            .filter(pk=pk)
            .first()
        )
        if item is None:
            raise NotFound("投入记录不存在")
        return item


class InvestmentListView(InvestmentBaseView):
    def get(self, request):
        # IV-12：period_start / period_end / is_paid 一出现即 400，不得静默忽略（AP-18）。
        unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in LIST_PARAMS}
        if unknown:
            return Response(unknown, status=400)

        queryset = self.model.objects.select_related(
            "project", "investment_type", "created_by", "created_by__profile"
        ).all()

        if "investment_type" in request.query_params:
            type_id = _parse_int_or_none(request.query_params.get("investment_type"))
            if type_id is None:
                return Response({"investment_type": ["必须传类型 id"]}, status=400)
            queryset = queryset.filter(investment_type_id=type_id)

        if "project_id" in request.query_params:
            project_id = request.query_params.get("project_id", "").strip()
            queryset = queryset.filter(project__project_id=project_id)

        # IV-10：付款日期区间，两端闭区间，各可选（AP-17）。
        if "paid_date_from" in request.query_params:
            d = _parse_query_date(request.query_params.get("paid_date_from"))
            if d is None:
                return Response({"paid_date_from": ["日期格式不正确"]}, status=400)
            queryset = queryset.filter(paid_date__gte=d)

        if "paid_date_to" in request.query_params:
            d = _parse_query_date(request.query_params.get("paid_date_to"))
            if d is None:
                return Response({"paid_date_to": ["日期格式不正确"]}, status=400)
            queryset = queryset.filter(paid_date__lte=d)

        # 搜索覆盖小区名称/ID、备注、付款流水号（AP-17）。
        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                Q(project__project_id__icontains=search)
                | Q(project__project_name__icontains=search)
                | Q(remark__icontains=search)
                | Q(payment_reference__icontains=search)
            )

        ordering = request.query_params.get("ordering")
        if ordering is not None:
            expressions = []
            for raw_field in ordering.split(","):
                if not raw_field:
                    return Response({"ordering": ["非法排序字段"]}, status=400)
                descending = raw_field.startswith("-")
                field = raw_field[1:] if descending else raw_field
                if field not in ORDERING_FIELDS:
                    return Response({"ordering": ["非法排序字段"]}, status=400)
                expressions.append(
                    F(field).desc(nulls_last=True) if descending else F(field).asc(nulls_last=True)
                )
            queryset = queryset.order_by(*expressions, "id")
        else:
            # IV-10 默认排序：paid_date 降序、created_at 降序，id 兜底（GL-27）。
            queryset = queryset.order_by(
                F("paid_date").desc(nulls_last=True), F("created_at").desc(nulls_last=True), "id"
            )

        summary = _summary(queryset)
        paginator = StandardPagination()
        page = list(paginator.paginate_queryset(queryset, request, self))
        response = paginator.get_paginated_response([_payload(item) for item in page])
        response.data["summary"] = summary
        return response

    def post(self, request):
        values = _validated_data(_json_dict(request), config=self.config, actor=request.user)
        with transaction.atomic():
            item = self.model.objects.create(**values)
        project = values["project"]
        investment_type = values["investment_type"]
        snapshot = _snapshot(item)
        write_log(
            action="create",
            table_name=self.config["table_name"],
            record_id=item.pk,
            record_desc=f"{project.project_name} - {investment_type.name}",
            changes=diff_changes({key: None for key in snapshot}, snapshot),
            user=request.user,
            request=request,
        )
        return Response(_payload(item), status=201)


class InvestmentDetailView(InvestmentBaseView):
    def get(self, request, pk: int):
        return Response(_payload(self.get_object(pk)))

    def put(self, request, pk: int):
        return self._update(request, pk, partial=False)

    def patch(self, request, pk: int):
        return self._update(request, pk, partial=True)

    def _update(self, request, pk: int, *, partial: bool):
        item = self.get_object(pk)
        before = _snapshot(item)
        values = _validated_data(_json_dict(request), config=self.config, instance=item, partial=partial)
        for field, value in values.items():
            setattr(item, field, value)
        changes = diff_changes(before, _snapshot(item))
        if not changes:
            return Response(_payload(item))

        with transaction.atomic():
            item.save()

        project = item.project
        investment_type = item.investment_type
        write_log(
            action="update",
            table_name=self.config["table_name"],
            record_id=item.pk,
            record_desc=(
                f"{project.project_name if project else ''} - "
                f"{investment_type.name if investment_type else ''}"
            ),
            changes=changes,
            user=request.user,
            request=request,
        )
        return Response(_payload(item))

    def delete(self, request, pk: int):
        item = self.get_object(pk)
        project = item.project
        type_name = item.investment_type.name if item.investment_type_id else ""
        before = _snapshot(item)
        with transaction.atomic():
            item.delete()
        write_log(
            action="delete",
            table_name=self.config["table_name"],
            record_id=pk,
            record_desc=f"{project.project_name if project else ''} - {type_name}",
            changes=diff_changes(before, {key: None for key in before}),
            user=request.user,
            request=request,
        )
        return Response(status=204)


class CarInvestmentListView(InvestmentListView):
    line = "car"


class CarInvestmentDetailView(InvestmentDetailView):
    line = "car"


class BikeInvestmentListView(InvestmentListView):
    line = "bike"


class BikeInvestmentDetailView(InvestmentDetailView):
    line = "bike"
