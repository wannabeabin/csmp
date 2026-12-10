"""结算管理接口：汽车与单车两条线共用一套规则。

唯一带「是否已付」的单据；与投入共有收付方六列（CS-09 ~ CS-11）。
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
from csmp.api.types import is_deposit_type, validate_business_type
from csmp.audit import diff_changes, write_log
from csmp.errors import BusinessError
from csmp.models import (
    BikeContract,
    BikeProject,
    BikeSettlement,
    CarContract,
    CarProject,
    CarSettlement,
)
from csmp.pagination import StandardPagination
from csmp.serializers import real_name_of

WRITABLE_FIELDS = {
    "project_id", "contract_code", "period_start", "period_end", "fee_type",
    "amount", "payee_name", "payee_bank_name", "payee_bank_account",
    "is_paid", "paid_date", "payer_name", "payer_bank_name", "payer_bank_account",
    "payment_method", "payment_reference", "remark",
}
READONLY_FIELDS = {
    "id", "created_at", "updated_at", "created_by", "created_by_name",
    "project_name", "fee_type_name",
}
LIST_PARAMS = {
    "fee_type", "is_paid", "project_id", "period_start", "period_end",
    "search", "ordering", "page", "page_size",
}
ORDERING_FIELDS = {"period_start", "period_end", "amount", "created_at"}

# 收付方六列与付款方式/流水号的长度，对应 5.3。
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

LINE_CONFIG = {
    "car": {
        "model": CarSettlement,
        "project_model": CarProject,
        "contract_model": CarContract,
        "table_name": "car_settlements",
        "label": "汽车",
    },
    "bike": {
        "model": BikeSettlement,
        "project_model": BikeProject,
        "contract_model": BikeContract,
        "table_name": "bike_settlements",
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
    if not re.fullmatch(r"\d{1,10}(\.\d{1,2})?", s):
        if "." in s and len(s.split(".", 1)[1]) > 2:
            errors[field] = ["金额最多两位小数"]
        elif "." not in s and s.isdigit() and len(s) > 10:
            errors[field] = ["金额超出范围"]
        else:
            errors[field] = ["金额格式不正确"]
        return None
    return Decimal(s).quantize(Decimal("0.01"))


def _parse_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "on", "是"}:
            return True
        if normalized in {"false", "0", "no", "off", "否"}:
            return False
    return None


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
    return {
        "project_id": item.project.project_id if item.project_id else None,
        "contract_code": item.contract.contract_code if item.contract_id else None,
        "period_start": item.period_start,
        "period_end": item.period_end,
        "fee_type": item.fee_type.name if item.fee_type_id else None,
        "amount": item.amount,
        "payee_name": item.payee_name,
        "payee_bank_name": item.payee_bank_name,
        "payee_bank_account": item.payee_bank_account,
        "is_paid": item.is_paid,
        "paid_date": item.paid_date,
        "payer_name": item.payer_name,
        "payer_bank_name": item.payer_bank_name,
        "payer_bank_account": item.payer_bank_account,
        "payment_method": item.payment_method,
        "payment_reference": item.payment_reference,
        "remark": item.remark,
    }


def _payload(item) -> dict:
    project = item.project
    fee_type = item.fee_type
    contract = item.contract
    return {
        "id": item.pk,
        "project_id": project.project_id if project is not None else None,
        "project_name": project.project_name if project is not None else None,
        "contract_code": contract.contract_code if contract is not None else None,
        "fee_type": item.fee_type_id,
        "fee_type_name": fee_type.name if fee_type is not None else None,
        "period_start": _format_date(item.period_start),
        "period_end": _format_date(item.period_end),
        "amount": str(item.amount),
        "payee_name": item.payee_name,
        "payee_bank_name": item.payee_bank_name,
        "payee_bank_account": item.payee_bank_account,
        "is_paid": item.is_paid,
        "paid_date": _format_date(item.paid_date),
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


def _resolve_contract(value, *, contract_model, project, errors):
    """ST-15/ST-16：用「小区 + 合同编号」定位合同，合同必须属于同一项目。"""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        errors["contract_code"] = ["必须是字符串或 null"]
        return None
    if _is_reserved_null(value):
        errors["contract_code"] = ["必须是合法字符串"]
        return None
    code = value.strip()
    if not code:
        return None
    if len(code) > 50:
        errors["contract_code"] = ["最长 50 字"]
        return None
    if project is None:
        return None
    candidates = contract_model.objects.filter(contract_code=code)
    if not candidates.exists():
        errors["contract_code"] = ["合同不存在"]
        return None
    match = candidates.filter(project_id=project.pk).first()
    if match is None:
        errors["contract_code"] = [f"合同 {code} 不属于所选项目，请检查小区与合同编号"]
        return None
    return match


def _validated_data(data, *, config, instance=None, partial=False, actor=None) -> dict:
    model = config["model"]
    project_model = config["project_model"]
    contract_model = config["contract_model"]

    unknown = {key: ["未知字段"] for key in data if key not in WRITABLE_FIELDS | READONLY_FIELDS}
    if unknown:
        raise ValidationError(unknown)
    readonly = {key: ["只读字段"] for key in data if key in READONLY_FIELDS}
    if readonly:
        raise ValidationError(readonly)

    creating = instance is None
    if not partial:
        required = {"project_id", "period_start", "period_end", "fee_type"} if creating else WRITABLE_FIELDS
        missing = {field: ["该字段必填"] for field in sorted(required) if field not in data}
        if "fee_type" in missing:
            missing["fee_type"] = ["请选择费用类型"]
        if missing:
            raise ValidationError(missing)
    elif not data:
        raise BusinessError("没有需要更新的字段")

    values: dict = {}
    errors: dict[str, list[str]] = {}

    # project_id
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

    # 合同定位所需的项目：优先取本次解析出的项目，编辑未提交 project_id 时回退当前项目。
    contract_project = values.get("project")
    if contract_project is None and instance is not None:
        contract_project = instance.project

    # contract_code（可空关联，ST-14 ~ ST-17）
    if "contract_code" in data:
        values["contract"] = _resolve_contract(
            data["contract_code"], contract_model=contract_model, project=contract_project, errors=errors
        )
    elif creating:
        values["contract"] = None

    # period_start / period_end（ST-01）
    for field in ("period_start", "period_end"):
        if field in data:
            v = data[field]
            if v in (None, ""):
                errors[field] = ["该字段必填"]
            else:
                d = _clean_date(v, field=field, errors=errors)
                if field not in errors:
                    values[field] = d
        elif creating:
            errors[field] = ["该字段必填"]

    # fee_type（ST-04 ~ ST-08，复用类型闸门）
    if "fee_type" in data:
        raw = data["fee_type"]
        if raw in (None, ""):
            errors["fee_type"] = ["请选择费用类型"]
        else:
            type_id = _clean_id(raw, field="fee_type", errors=errors)
            if type_id is not None and "fee_type" not in errors:
                current_id = instance.fee_type_id if instance is not None else None
                try:
                    values["fee_type"] = validate_business_type(
                        type_id,
                        scope="settlement",
                        field="fee_type",
                        label="结算",
                        current_id=current_id,
                        empty_hint="还没有可用的结算费用类型，请先在类型字典中新增（适用范围选结算）",
                    )
                except ValidationError as exc:
                    errors["fee_type"] = list(exc.detail.get("fee_type", ["请选择费用类型"]))
    elif creating:
        errors["fee_type"] = ["请选择费用类型"]

    # amount（ST-02）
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

    # 收付方六列与付款方式/流水号（ST-09 ~ ST-12）
    for field, max_length in TEXT_LIMITS.items():
        if field in data:
            cleaned = _clean_optional_text(data[field], field=field, max_length=max_length, errors=errors)
            if field not in errors:
                values[field] = cleaned
        elif creating:
            values[field] = None

    # is_paid（ST-13）
    if "is_paid" in data:
        p = _parse_bool(data["is_paid"])
        if p is None:
            errors["is_paid"] = ["只能是 true/false"]
        else:
            values["is_paid"] = p
    elif creating:
        values["is_paid"] = False

    # paid_date（ST-13）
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

    # remark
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

    # 周期顺序（ST-01）
    candidate_start = values.get("period_start", instance.period_start if instance is not None else None)
    candidate_end = values.get("period_end", instance.period_end if instance is not None else None)
    if (
        candidate_start is not None
        and candidate_end is not None
        and candidate_end < candidate_start
        and "period_start" not in errors
        and "period_end" not in errors
    ):
        errors.setdefault("period_end", []).append("结束日期不得早于开始日期")

    # is_paid 与 paid_date 的一致性（ST-13）
    final_is_paid = values.get("is_paid", instance.is_paid if instance is not None else False)
    final_paid_date = values.get("paid_date", instance.paid_date if instance is not None else None)
    if "is_paid" not in errors and "paid_date" not in errors:
        if final_is_paid and final_paid_date is None:
            errors["paid_date"] = ["已付时付款日期必填"]
        elif not final_is_paid and final_paid_date is not None:
            errors["paid_date"] = ["未付时付款日期必须为空"]

    # 押金规则（CT-11，任务卡第 6 条）
    final_type = values.get("fee_type", instance.fee_type if instance is not None else None)
    final_amount = values.get("amount", instance.amount if instance is not None else Decimal("0.00"))
    if "amount" not in errors and is_deposit_type(final_type) and final_is_paid is False and final_amount > 0:
        errors["amount"] = ["押金未付时金额必须为 0"]

    # 合同必须与最终项目一致（ST-16）：改小区但未重新指定合同时不能留下跨项目合同。
    final_project = values.get("project", instance.project if instance is not None else None)
    final_contract = values.get("contract", instance.contract if instance is not None else None)
    if (
        final_contract is not None
        and final_project is not None
        and final_contract.project_id != final_project.pk
        and "contract_code" not in errors
    ):
        errors["contract_code"] = [
            f"合同 {final_contract.contract_code} 不属于所选项目，请检查小区与合同编号"
        ]

    # 撤场闸门（ST-17a，复用 gates）
    old_project = instance.project if instance is not None else None
    new_project = values.get("project")
    gate = project_gate_violation(
        creating=creating, old_project=old_project, new_project=new_project, business="结算"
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
    total = Decimal("0.00")
    paid = Decimal("0.00")
    unpaid = Decimal("0.00")
    count = 0
    for amount, is_paid in queryset.values_list("amount", "is_paid"):
        value = amount if isinstance(amount, Decimal) else Decimal(str(amount))
        value = value.quantize(Decimal("0.01"))
        total += value
        if is_paid:
            paid += value
        else:
            unpaid += value
        count += 1
    return {
        "count": count,
        "total_amount": str(total.quantize(Decimal("0.01"))),
        "paid_amount": str(paid.quantize(Decimal("0.01"))),
        "unpaid_amount": str(unpaid.quantize(Decimal("0.01"))),
    }


class SettlementBaseView(APIView):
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

    @property
    def contract_model(self):
        return self.config["contract_model"]

    def get_object(self, pk: int):
        item = (
            self.model.objects.select_related(
                "project", "fee_type", "contract", "created_by", "created_by__profile"
            )
            .filter(pk=pk)
            .first()
        )
        if item is None:
            raise NotFound("结算不存在")
        return item


class SettlementListView(SettlementBaseView):
    def get(self, request):
        unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in LIST_PARAMS}
        if unknown:
            return Response(unknown, status=400)

        queryset = self.model.objects.select_related(
            "project", "fee_type", "contract", "created_by", "created_by__profile"
        ).all()

        if "fee_type" in request.query_params:
            type_id = _parse_int_or_none(request.query_params.get("fee_type"))
            if type_id is None:
                return Response({"fee_type": ["必须传类型 id"]}, status=400)
            queryset = queryset.filter(fee_type_id=type_id)

        if "is_paid" in request.query_params:
            is_paid = _parse_bool(request.query_params.get("is_paid"))
            if is_paid is None:
                return Response({"is_paid": ["只能是 true/false"]}, status=400)
            queryset = queryset.filter(is_paid=is_paid)

        if "project_id" in request.query_params:
            project_id = request.query_params.get("project_id", "").strip()
            queryset = queryset.filter(project__project_id=project_id)

        # 周期筛选是重叠语义（ST-20）
        if "period_start" in request.query_params:
            d = _parse_query_date(request.query_params.get("period_start"))
            if d is None:
                return Response({"period_start": ["日期格式不正确"]}, status=400)
            queryset = queryset.filter(period_end__gte=d)

        if "period_end" in request.query_params:
            d = _parse_query_date(request.query_params.get("period_end"))
            if d is None:
                return Response({"period_end": ["日期格式不正确"]}, status=400)
            queryset = queryset.filter(period_start__lte=d)

        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                Q(project__project_id__icontains=search)
                | Q(project__project_name__icontains=search)
                | Q(remark__icontains=search)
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
            queryset = queryset.order_by(
                F("period_end").desc(nulls_last=True), F("created_at").desc(nulls_last=True), "id"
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
        fee_type = values["fee_type"]
        snapshot = _snapshot(item)
        write_log(
            action="create",
            table_name=self.config["table_name"],
            record_id=item.pk,
            record_desc=f"{project.project_name} - {fee_type.name}",
            changes=diff_changes({key: None for key in snapshot}, snapshot),
            user=request.user,
            request=request,
        )
        return Response(_payload(item), status=201)


class SettlementDetailView(SettlementBaseView):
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
        fee_type = item.fee_type
        write_log(
            action="update",
            table_name=self.config["table_name"],
            record_id=item.pk,
            record_desc=f"{project.project_name if project else ''} - {fee_type.name if fee_type else ''}",
            changes=changes,
            user=request.user,
            request=request,
        )
        return Response(_payload(item))

    def delete(self, request, pk: int):
        item = self.get_object(pk)
        project = item.project
        fee_type_name = item.fee_type.name if item.fee_type_id else ""
        before = _snapshot(item)
        with transaction.atomic():
            item.delete()
        write_log(
            action="delete",
            table_name=self.config["table_name"],
            record_id=pk,
            record_desc=f"{project.project_name if project else ''} - {fee_type_name}",
            changes=diff_changes(before, {key: None for key in before}),
            user=request.user,
            request=request,
        )
        return Response(status=204)


class CarSettlementListView(SettlementListView):
    line = "car"


class CarSettlementDetailView(SettlementDetailView):
    line = "car"


class BikeSettlementListView(SettlementListView):
    line = "bike"


class BikeSettlementDetailView(SettlementDetailView):
    line = "bike"
