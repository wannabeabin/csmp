"""合同管理接口：汽车与单车两条线共用一套规则。"""
from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Count, F, ProtectedError, Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from csmp.api.attachments import (
    download_response,
    path_referenced_by_others,
    remove_disk_file,
    replace_attachment,
    store_uploaded_file,
)
from csmp.api.types import validate_business_type
from csmp.audit import diff_changes, write_log
from csmp.errors import BusinessError
from csmp.models import (
    BikeContract,
    BikeProject,
    BikeSettlement,
    BusinessType,
    CarContract,
    CarProject,
    CarSettlement,
)
from csmp.pagination import StandardPagination
from csmp.serializers import real_name_of

STATUS_ACTIVE = "进行中"
STATUS_TERMINATED = "已终止"
STATUSES = {STATUS_ACTIVE, STATUS_TERMINATED}

WRITABLE_FIELDS = {
    "project_id", "contract_code", "contract_name", "contract_type", "status",
    "device_count", "party_a", "party_b", "party_c",
    "sign_date", "start_date", "end_date", "deposit_amount", "remark",
}
READONLY_FIELDS = {
    "id", "created_at", "updated_at", "created_by", "created_by_name",
    "project_name", "province", "city", "district", "address", "wechat_public",
    "contract_type_name", "settlement_count",
    "file_name", "file_path", "file_size", "file_uploaded_at",
}
LIST_PARAMS = {"status", "contract_type", "project_id", "search", "ordering", "page", "page_size"}
BY_CODE_PARAMS = {"contract_code", "page", "page_size"}
ORDERING_FIELDS = {"sign_date", "end_date", "created_at", "device_count"}
DEFAULT_END_DATE = date(2099, 12, 31)

LINE_CONFIG = {
    "car": {
        "model": CarContract,
        "project_model": CarProject,
        "settlement_model": CarSettlement,
        "table_name": "car_contracts",
        "settlement_table_name": "car_settlements",
        "label": "汽车",
        "subdir": "contracts",
    },
    "bike": {
        "model": BikeContract,
        "project_model": BikeProject,
        "settlement_model": BikeSettlement,
        "table_name": "bike_contracts",
        "settlement_table_name": "bike_settlements",
        "label": "单车",
        "subdir": "contracts",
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


def _clean_int(value, *, field, errors):
    if isinstance(value, bool):
        errors[field] = ["设备数量必须是非负整数"]
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        s = value.strip()
        if s and (s.isdigit() or (s.startswith("-") and s[1:].isdigit())):
            return int(s)
    errors[field] = ["设备数量必须是非负整数"]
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


def _confirm_true(value) -> bool:
    return value is True or value == "true"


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


def _json_dict(request) -> dict:
    data = request.data
    if hasattr(data, "getlist") or not isinstance(data, dict):
        raise BusinessError("请求体必须是 JSON 对象")
    return data


def _form_data(request) -> dict:
    data = request.data
    if hasattr(data, "getlist"):
        # QueryDict（multipart）：每个字段取第一个值，跳过文件字段。
        result = {key: data.get(key) for key in data.keys() if key != "file"}
    else:
        result = dict(data)
        result.pop("file", None)
    return result


def _parse_project_ids(request) -> list[str]:
    data = request.data
    if hasattr(data, "getlist"):
        raw_list = data.getlist("project_ids")
    else:
        raw = data.get("project_ids")
        raw_list = [] if raw is None else [raw]

    ids: list[str] = []
    for raw in raw_list:
        if isinstance(raw, str):
            s = raw.strip()
            if s.startswith("["):
                try:
                    parsed = json.loads(s)
                    if isinstance(parsed, list):
                        ids.extend(str(x).strip() for x in parsed)
                        continue
                except (ValueError, TypeError):
                    pass
            ids.append(s)
        else:
            ids.append(str(raw).strip())

    seen: set[str] = set()
    result: list[str] = []
    for item in ids:
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def _snapshot(item, project) -> dict:
    return {
        "project_id": project.project_id if project is not None else None,
        "contract_code": item.contract_code,
        "contract_name": item.contract_name,
        "contract_type": item.contract_type.name if item.contract_type_id else None,
        "status": item.status,
        "device_count": item.device_count,
        "party_a": item.party_a,
        "party_b": item.party_b,
        "party_c": item.party_c,
        "sign_date": item.sign_date,
        "start_date": item.start_date,
        "end_date": item.end_date,
        "deposit_amount": item.deposit_amount,
        "remark": item.remark,
        "file_name": item.file_name,
        "file_path": item.file_path,
        "file_size": item.file_size,
        "file_uploaded_at": item.file_uploaded_at,
    }


def _payload(item, *, project, contract_type, settlement_count) -> dict:
    return {
        "id": item.pk,
        "project_id": project.project_id if project is not None else None,
        "contract_code": item.contract_code,
        "contract_name": item.contract_name,
        "contract_type": item.contract_type_id,
        "contract_type_name": contract_type.name if contract_type is not None else None,
        "status": item.status,
        "device_count": item.device_count,
        "party_a": item.party_a,
        "party_b": item.party_b,
        "party_c": item.party_c,
        "sign_date": _format_date(item.sign_date),
        "start_date": _format_date(item.start_date),
        "end_date": _format_date(item.end_date),
        "deposit_amount": str(item.deposit_amount),
        "project_name": project.project_name if project is not None else None,
        "province": project.province if project is not None else None,
        "city": project.city if project is not None else None,
        "district": project.district if project is not None else None,
        "address": project.address if project is not None else None,
        "wechat_public": project.wechat_public if project is not None else None,
        "file_name": item.file_name,
        "file_path": item.file_path,
        "file_size": item.file_size,
        "file_uploaded_at": _format_datetime(item.file_uploaded_at),
        "remark": item.remark,
        "created_by": item.created_by_id,
        "created_by_name": real_name_of(item.created_by) if item.created_by_id else "",
        "settlement_count": settlement_count,
        "created_at": _format_datetime(item.created_at),
        "updated_at": _format_datetime(item.updated_at),
    }


def _settlement_counts(settlement_model, contract_ids) -> dict:
    if not contract_ids:
        return {}
    rows = (
        settlement_model.objects.filter(contract_id__in=contract_ids)
        .values("contract_id")
        .annotate(c=Count("pk"))
    )
    return {row["contract_id"]: row["c"] for row in rows}


def _resolve_projects(project_model, project_ids) -> dict:
    if not project_ids:
        return {}
    return {p.pk: p for p in project_model.objects.filter(pk__in=project_ids)}


def _resolve_types(type_ids) -> dict:
    if not type_ids:
        return {}
    return {t.pk: t for t in BusinessType.objects.filter(pk__in=type_ids)}


def _validated_data(data, *, config, instance=None, partial=False, actor=None) -> dict:
    model = config["model"]
    project_model = config["project_model"]

    unknown = {key: ["未知字段"] for key in data if key not in WRITABLE_FIELDS | READONLY_FIELDS}
    if unknown:
        raise ValidationError(unknown)
    readonly = {key: ["只读字段"] for key in data if key in READONLY_FIELDS}
    if readonly:
        raise ValidationError(readonly)

    creating = instance is None
    if not partial:
        required = {"project_id", "contract_code", "contract_type"} if creating else WRITABLE_FIELDS
        missing = {field: ["该字段必填"] for field in sorted(required) if field not in data}
        if "contract_type" in missing:
            missing["contract_type"] = ["请选择合同类型"]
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
                    if creating and project.status == "已撤场":
                        errors["project_id"] = [f"项目「{project.project_name}」已撤场，不能新增合同"]
    elif creating:
        errors["project_id"] = ["该字段必填"]

    # contract_code
    if "contract_code" in data:
        code = data["contract_code"]
        if not isinstance(code, str) or _is_reserved_null(code):
            errors["contract_code"] = ["该字段必填" if code in (None, "") else "必须是合法字符串"]
        else:
            cleaned = code.strip()
            if not cleaned:
                errors["contract_code"] = ["该字段必填"]
            elif len(cleaned) > 50:
                errors["contract_code"] = ["最长 50 字"]
            else:
                values["contract_code"] = cleaned
    elif creating:
        errors["contract_code"] = ["该字段必填"]

    # contract_type
    if "contract_type" in data:
        type_raw = data["contract_type"]
        if type_raw in (None, ""):
            errors["contract_type"] = ["请选择合同类型"]
        else:
            type_id = _clean_id(type_raw, field="contract_type", errors=errors)
            if type_id is not None and "contract_type" not in errors:
                current_id = instance.contract_type_id if instance is not None else None
                try:
                    type_obj = validate_business_type(
                        type_id, scope="contract", field="contract_type", label="合同", current_id=current_id
                    )
                    values["contract_type"] = type_obj
                except ValidationError as exc:
                    errors["contract_type"] = list(exc.detail.get("contract_type", ["请选择合同类型"]))
    elif creating:
        errors["contract_type"] = ["请选择合同类型"]

    # contract_name
    if "contract_name" in data:
        cleaned = _clean_optional_text(data["contract_name"], field="contract_name", max_length=200, errors=errors)
        if "contract_name" not in errors:
            values["contract_name"] = cleaned
    elif creating:
        values["contract_name"] = None

    # status
    if "status" in data:
        v = data["status"]
        if v in (None, ""):
            errors["status"] = ["该字段不能为空，请给出值或省略"]
        elif not isinstance(v, str) or v not in STATUSES:
            errors["status"] = ["状态只能是进行中或已终止"]
        else:
            values["status"] = v
    elif creating:
        values["status"] = STATUS_ACTIVE

    # device_count
    if "device_count" in data:
        v = data["device_count"]
        if v in (None, ""):
            errors["device_count"] = ["该字段不能为空，请给出值或省略"]
        else:
            dc = _clean_int(v, field="device_count", errors=errors)
            if dc is not None and "device_count" not in errors:
                if dc < 0:
                    errors["device_count"] = ["设备数量必须是非负整数"]
                else:
                    values["device_count"] = dc
    elif creating:
        values["device_count"] = 0

    # party_a/b/c
    for field in ("party_a", "party_b", "party_c"):
        if field in data:
            cleaned = _clean_optional_text(data[field], field=field, max_length=100, errors=errors)
            if field not in errors:
                values[field] = cleaned
        elif creating:
            values[field] = None

    # sign_date, start_date
    for field in ("sign_date", "start_date"):
        if field in data:
            v = data[field]
            if v in (None, ""):
                values[field] = None
            else:
                d = _clean_date(v, field=field, errors=errors)
                if field not in errors:
                    values[field] = d
        elif creating:
            values[field] = None

    # end_date
    if "end_date" in data:
        v = data["end_date"]
        if v in (None, ""):
            errors["end_date"] = ["该字段不能为空，请给出值或省略"]
        else:
            d = _clean_date(v, field="end_date", errors=errors)
            if "end_date" not in errors:
                values["end_date"] = d
    elif creating:
        values["end_date"] = DEFAULT_END_DATE

    # deposit_amount
    if "deposit_amount" in data:
        v = data["deposit_amount"]
        if v in (None, ""):
            errors["deposit_amount"] = ["该字段不能为空，请给出值或省略"]
        else:
            amt = _clean_decimal(v, field="deposit_amount", errors=errors)
            if "deposit_amount" not in errors:
                values["deposit_amount"] = amt
    elif creating:
        values["deposit_amount"] = Decimal("0.00")

    # remark
    if "remark" in data:
        v = data["remark"]
        if v is not None and not isinstance(v, str):
            errors["remark"] = ["必须是字符串或 null"]
        else:
            if v in (None, ""):
                values["remark"] = None
            elif isinstance(v, str) and v.strip() == "":
                values["remark"] = None
            else:
                values["remark"] = v
    elif creating:
        values["remark"] = None

    # 同小区唯一（CT-02 / CT-02a / CT-20 目标冲突）
    candidate_project = values.get("project")
    if candidate_project is None and instance is not None:
        candidate_project = instance.project
    candidate_code = values.get("contract_code", instance.contract_code if instance is not None else None)
    if (
        candidate_project is not None
        and candidate_code is not None
        and "contract_code" not in errors
        and "project_id" not in errors
    ):
        queryset = model.objects.filter(project_id=candidate_project.pk, contract_code=candidate_code)
        if instance is not None:
            queryset = queryset.exclude(pk=instance.pk)
        if queryset.exists():
            errors["contract_code"] = [f"小区 {candidate_project.project_id} 下已存在合同编号 {candidate_code}"]

    # 日期顺序（CT-06）
    candidate_start = values.get("start_date", instance.start_date if instance is not None else None)
    candidate_end = values.get("end_date", instance.end_date if instance is not None else None)
    if candidate_start is not None and candidate_end is not None and candidate_end < candidate_start:
        errors.setdefault("end_date", []).append("结束日期不得早于开始日期")

    # 撤场项目不得恢复进行中（CT-21）
    if instance is not None:
        final_status = values.get("status", instance.status)
        status_project = values.get("project")
        if status_project is None:
            status_project = instance.project
        if (
            final_status == STATUS_ACTIVE
            and instance.status == STATUS_TERMINATED
            and status_project is not None
            and status_project.status == "已撤场"
        ):
            errors["status"] = ["项目已撤场，不能将合同恢复为进行中"]

    if creating:
        values["created_by"] = actor

    if errors:
        raise ValidationError(errors)
    return values


class ContractBaseView(APIView):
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
    def settlement_model(self):
        return self.config["settlement_model"]

    def get_object(self, pk: int):
        item = (
            self.model.objects.select_related("created_by", "created_by__profile")
            .filter(pk=pk)
            .first()
        )
        if item is None:
            raise NotFound("合同不存在")
        return item


class ContractListView(ContractBaseView):
    def get(self, request):
        unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in LIST_PARAMS}
        if unknown:
            return Response(unknown, status=400)

        queryset = self.model.objects.select_related("created_by", "created_by__profile").all()

        status = request.query_params.get("status")
        if status is not None:
            if status not in STATUSES:
                return Response({"status": ["非法状态"]}, status=400)
            queryset = queryset.filter(status=status)

        if "contract_type" in request.query_params:
            type_id = _parse_int_or_none(request.query_params.get("contract_type"))
            if type_id is None:
                return Response({"contract_type": ["必须传类型 id"]}, status=400)
            queryset = queryset.filter(contract_type_id=type_id)

        if "project_id" in request.query_params:
            project_id = request.query_params.get("project_id", "").strip()
            queryset = queryset.filter(project__project_id=project_id)

        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                Q(contract_code__icontains=search)
                | Q(contract_name__icontains=search)
                | Q(project__project_name__icontains=search)
                | Q(project__project_id__icontains=search)
                | Q(party_b__icontains=search)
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
                F("sign_date").desc(nulls_last=True), F("created_at").desc(nulls_last=True), "id"
            )

        paginator = StandardPagination()
        page = list(paginator.paginate_queryset(queryset, request, self))
        project_map = _resolve_projects(self.project_model, [i.project_id for i in page])
        type_map = _resolve_types([i.contract_type_id for i in page])
        counts = _settlement_counts(self.settlement_model, [i.pk for i in page])
        payloads = [
            _payload(
                i,
                project=project_map.get(i.project_id),
                contract_type=type_map.get(i.contract_type_id),
                settlement_count=counts.get(i.pk, 0),
            )
            for i in page
        ]
        return paginator.get_paginated_response(payloads)

    def post(self, request):
        data = _form_data(request)
        file = request.FILES.get("file")
        if file is None:
            return Response({"file": ["请上传文件"]}, status=400)

        values = _validated_data(data, config=self.config, actor=request.user)
        attachment = store_uploaded_file(file, subdir=self.config["subdir"])
        try:
            with transaction.atomic():
                item = self.model.objects.create(**values, **attachment)
        except IntegrityError:
            remove_disk_file(attachment["file_path"])
            raise ValidationError({"contract_code": ["合同编号冲突"]})

        project = values["project"]
        contract_type = values["contract_type"]
        snapshot = _snapshot(item, project)
        write_log(
            action="create",
            table_name=self.config["table_name"],
            record_id=item.pk,
            record_desc=f"{item.contract_code} - {project.project_name}",
            changes=diff_changes({key: None for key in snapshot}, snapshot),
            user=request.user,
            request=request,
        )
        settlement_count = self.settlement_model.objects.filter(contract_id=item.pk).count()
        return Response(
            _payload(item, project=project, contract_type=contract_type, settlement_count=settlement_count),
            status=201,
        )


class ContractDetailView(ContractBaseView):
    def get(self, request, pk: int):
        item = self.get_object(pk)
        project = self.project_model.objects.filter(pk=item.project_id).first()
        contract_type = BusinessType.objects.filter(pk=item.contract_type_id).first()
        settlement_count = self.settlement_model.objects.filter(contract_id=item.pk).count()
        return Response(
            _payload(item, project=project, contract_type=contract_type, settlement_count=settlement_count)
        )

    def put(self, request, pk: int):
        return self._update(request, pk, partial=False)

    def patch(self, request, pk: int):
        return self._update(request, pk, partial=True)

    def _update(self, request, pk: int, *, partial: bool):
        item = self.get_object(pk)
        data = _json_dict(request)
        confirm_raw = data.pop("confirm", None)
        if confirm_raw is not None and not _confirm_true(confirm_raw):
            raise ValidationError({"confirm": ["confirm 只能是 true"]})

        old_project = self.project_model.objects.filter(pk=item.project_id).first()
        settlement_count = self.settlement_model.objects.filter(contract_id=item.pk).count()
        before = _snapshot(item, old_project)
        values = _validated_data(data, config=self.config, instance=item, partial=partial)

        new_project = values.get("project")
        project_changed = new_project is not None and (old_project is None or new_project.pk != old_project.pk)

        settlements = []
        if project_changed:
            if old_project is not None and old_project.status == "已撤场":
                raise ValidationError(
                    {"project_id": [f"项目「{old_project.project_name}」已撤场，不能迁出合同"]}
                )
            if new_project.status == "已撤场":
                raise ValidationError(
                    {"project_id": [f"项目「{new_project.project_name}」已撤场，不能迁入合同"]}
                )
            if settlement_count and not _confirm_true(confirm_raw):
                raise BusinessError(
                    f"该合同下有 {settlement_count} 条结算，改小区会将其一并迁到目标小区"
                )
            settlements = list(
                self.settlement_model.objects.filter(contract_id=item.pk).select_related("project")
            )

        for field, value in values.items():
            setattr(item, field, value)

        after_project = new_project or old_project
        changes = diff_changes(before, _snapshot(item, after_project))
        if not changes:
            return Response(
                _payload(
                    item,
                    project=after_project,
                    contract_type=item.contract_type,
                    settlement_count=settlement_count,
                )
            )

        if project_changed and settlements:
            migration_logs = [
                (st.pk, st.project.project_id if st.project is not None else None) for st in settlements
            ]
            try:
                with transaction.atomic():
                    for st in settlements:
                        st.contract_id = None
                        st.save()
                    for st in settlements:
                        st.project_id = new_project.pk
                        st.save()
                    item.save()
                    for st in settlements:
                        st.contract_id = item.pk
                        st.save()
            except IntegrityError:
                raise ValidationError({"contract_code": ["合同编号冲突"]})
        else:
            try:
                with transaction.atomic():
                    item.save()
            except IntegrityError:
                raise ValidationError({"contract_code": ["合同编号冲突"]})

        write_log(
            action="update",
            table_name=self.config["table_name"],
            record_id=item.pk,
            record_desc=f"{item.contract_code} - {after_project.project_name if after_project else ''}",
            changes=changes,
            user=request.user,
            request=request,
        )
        if project_changed and settlements:
            for st_pk, old_pid in migration_logs:
                write_log(
                    action="update",
                    table_name=self.config["settlement_table_name"],
                    record_id=st_pk,
                    record_desc=f"{new_project.project_name} - {st.fee_type.name}",
                    changes={"project_id": {"old": old_pid, "new": new_project.project_id}},
                    user=request.user,
                    request=request,
                )

        return Response(
            _payload(
                item,
                project=after_project,
                contract_type=item.contract_type,
                settlement_count=settlement_count,
            )
        )

    def delete(self, request, pk: int):
        item = self.get_object(pk)
        settlement_count = self.settlement_model.objects.filter(contract_id=item.pk).count()
        if settlement_count:
            label = self.config["label"]
            return Response(
                {"error": f"该{label}合同下还有 {settlement_count} 条{label}结算记录，请先删除这些记录"},
                status=400,
            )

        project = self.project_model.objects.filter(pk=item.project_id).first()
        before = _snapshot(item, project)
        file_path = item.file_path
        should_delete_file = bool(file_path) and not path_referenced_by_others(
            self.model, file_path, exclude_pk=item.pk
        )
        try:
            with transaction.atomic():
                item.delete()
        except (ProtectedError, IntegrityError):
            settlement_count = self.settlement_model.objects.filter(contract_id=pk).count()
            if settlement_count:
                label = self.config["label"]
                return Response(
                    {"error": f"该{label}合同下还有 {settlement_count} 条{label}结算记录，请先删除这些记录"},
                    status=400,
                )
            return Response({"error": "合同刚被其他记录引用，无法删除"}, status=400)

        if should_delete_file:
            remove_disk_file(file_path)

        write_log(
            action="delete",
            table_name=self.config["table_name"],
            record_id=pk,
            record_desc=f"{before['contract_code']} - {project.project_name if project else ''}",
            changes=diff_changes(before, {key: None for key in before}),
            user=request.user,
            request=request,
        )
        return Response(status=204)


class ContractBatchCreateView(ContractBaseView):
    def post(self, request):
        project_ids = _parse_project_ids(request)
        if not project_ids:
            return Response({"error": "请至少选择一个项目"}, status=400)

        data = _form_data(request)
        data.pop("project_ids", None)
        file = request.FILES.get("file")
        if file is None:
            return Response({"file": ["请上传文件"]}, status=400)

        validated = []
        errors_list = []
        for pid in project_ids:
            per_data = dict(data)
            per_data["project_id"] = pid
            try:
                values = _validated_data(per_data, config=self.config, actor=request.user)
                validated.append((pid, values))
            except ValidationError as exc:
                errors_list.append({"project_id": pid, "detail": exc.detail})
            except BusinessError as exc:
                errors_list.append({"project_id": pid, "detail": {"error": [str(exc.detail)]}})

        if errors_list:
            return Response({"error": "批量新增失败", "errors": errors_list}, status=400)

        attachment = store_uploaded_file(file, subdir=self.config["subdir"])
        created = []
        try:
            with transaction.atomic():
                for pid, values in validated:
                    item = self.model.objects.create(**values, **attachment)
                    created.append(item)
        except IntegrityError:
            remove_disk_file(attachment["file_path"])
            raise ValidationError({"contract_code": ["合同编号冲突"]})

        for item in created:
            project = item.project
            snapshot = _snapshot(item, project)
            write_log(
                action="create",
                table_name=self.config["table_name"],
                record_id=item.pk,
                record_desc=f"{item.contract_code} - {project.project_name}",
                changes=diff_changes({key: None for key in snapshot}, snapshot),
                user=request.user,
                request=request,
            )
        return Response(
            {"message": "创建成功", "created_ids": [item.pk for item in created], "count": len(created)},
            status=201,
        )


class ContractBatchUpdateView(ContractBaseView):
    def put(self, request):
        data = _json_dict(request)
        allowed = {"contract_code", "update_all", "id", "data"}
        unknown = {key: ["未知字段"] for key in data if key not in allowed}
        if unknown:
            return Response(unknown, status=400)

        contract_code = data.get("contract_code")
        if not isinstance(contract_code, str) or not contract_code.strip():
            return Response({"contract_code": ["该字段必填"]}, status=400)
        contract_code = contract_code.strip()

        update_all = _parse_bool(data.get("update_all", False))
        if update_all is None:
            return Response({"update_all": ["只能是 true/false"]}, status=400)

        has_id = "id" in data
        id_value = data.get("id")
        if update_all and has_id:
            return Response({"error": "update_all 为 true 时不能同时提供 id"}, status=400)
        if not update_all and not has_id:
            return Response({"id": ["请提供 id"]}, status=400)

        payload = data.get("data")
        if not isinstance(payload, dict):
            return Response({"data": ["data 必须是对象"]}, status=400)

        if not update_all:
            record_id = _parse_int_or_none(id_value)
            if record_id is None:
                return Response({"id": ["id 必须是整数"]}, status=400)
            record = (
                self.model.objects.select_related("created_by", "created_by__profile")
                .filter(pk=record_id)
                .first()
            )
            if record is None:
                return Response({"error": "记录不存在"}, status=404)
            if record.contract_code != contract_code:
                return Response({"error": "该记录不属于此合同编号"}, status=400)
            targets = [record]
        else:
            targets = list(
                self.model.objects.select_related("created_by", "created_by__profile")
                .filter(contract_code=contract_code)
                .order_by("id")
            )
            if not targets:
                return Response({"error": "未找到该合同编号的副本"}, status=404)

        if not payload:
            return Response({"error": "没有需要更新的字段"}, status=400)

        if "project_id" in payload:
            return Response({"error": "改小区请用单条编辑"}, status=400)

        validated = []
        errors_list = []
        for record in targets:
            try:
                values = _validated_data(payload, config=self.config, instance=record, partial=True)
                validated.append((record, values))
            except ValidationError as exc:
                errors_list.append(
                    {"id": record.pk, "project_id": record.project.project_id, "detail": exc.detail}
                )
            except BusinessError as exc:
                errors_list.append(
                    {
                        "id": record.pk,
                        "project_id": record.project.project_id,
                        "detail": {"error": [str(exc.detail)]},
                    }
                )

        if errors_list:
            return Response({"error": "批量更新失败", "errors": errors_list}, status=400)

        changed = []
        result = []
        try:
            with transaction.atomic():
                for record, values in validated:
                    before_project = self.project_model.objects.filter(pk=record.project_id).first()
                    before = _snapshot(record, before_project)
                    for field, value in values.items():
                        setattr(record, field, value)
                    after_project = values.get("project") or before_project
                    changes = diff_changes(before, _snapshot(record, after_project))
                    if changes:
                        record.save()
                        changed.append((record, changes))
                    result.append(record)
        except IntegrityError:
            raise ValidationError({"contract_code": ["合同编号冲突"]})

        for record, changes in changed:
            write_log(
                action="update",
                table_name=self.config["table_name"],
                record_id=record.pk,
                record_desc=f"{record.contract_code} - {record.project.project_name if record.project else ''}",
                changes=changes,
                user=request.user,
                request=request,
            )

        result.sort(key=lambda r: r.pk)
        project_map = _resolve_projects(self.project_model, [r.project_id for r in result])
        type_map = _resolve_types([r.contract_type_id for r in result])
        counts = _settlement_counts(self.settlement_model, [r.pk for r in result])
        return Response(
            [
                _payload(
                    r,
                    project=project_map.get(r.project_id),
                    contract_type=type_map.get(r.contract_type_id),
                    settlement_count=counts.get(r.pk, 0),
                )
                for r in result
            ]
        )


class ContractByCodeView(ContractBaseView):
    def get(self, request):
        unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in BY_CODE_PARAMS}
        if unknown:
            return Response(unknown, status=400)
        code = request.query_params.get("contract_code")
        if code is None:
            return Response({"contract_code": ["请提供 contract_code"]}, status=400)
        code = code.strip()
        if not code:
            return Response({"contract_code": ["请提供 contract_code"]}, status=400)

        queryset = self.model.objects.select_related("created_by", "created_by__profile").filter(
            contract_code=code
        )
        queryset = queryset.order_by(
            F("sign_date").desc(nulls_last=True), F("created_at").desc(nulls_last=True), "id"
        )
        paginator = StandardPagination()
        page = list(paginator.paginate_queryset(queryset, request, self))
        project_map = _resolve_projects(self.project_model, [i.project_id for i in page])
        type_map = _resolve_types([i.contract_type_id for i in page])
        counts = _settlement_counts(self.settlement_model, [i.pk for i in page])
        payloads = [
            _payload(
                i,
                project=project_map.get(i.project_id),
                contract_type=type_map.get(i.contract_type_id),
                settlement_count=counts.get(i.pk, 0),
            )
            for i in page
        ]
        return paginator.get_paginated_response(payloads)


class ContractUploadFileView(ContractBaseView):
    def post(self, request, pk: int):
        item = self.get_object(pk)
        project = self.project_model.objects.filter(pk=item.project_id).first()
        if project is not None and project.status == "已撤场":
            return Response({"error": "项目已撤场，不能更换合同附件"}, status=400)
        file = request.FILES.get("file")
        if file is None:
            return Response({"file": ["请上传文件"]}, status=400)
        return replace_attachment(
            item, file, request, table_name=self.config["table_name"], subdir=self.config["subdir"]
        )


class ContractDownloadFileView(ContractBaseView):
    def get(self, request, pk: int):
        item = self.get_object(pk)
        return download_response(item, request, table_name=self.config["table_name"])


class CarContractListView(ContractListView):
    line = "car"


class CarContractDetailView(ContractDetailView):
    line = "car"


class CarContractBatchCreateView(ContractBatchCreateView):
    line = "car"


class CarContractBatchUpdateView(ContractBatchUpdateView):
    line = "car"


class CarContractByCodeView(ContractByCodeView):
    line = "car"


class CarContractUploadFileView(ContractUploadFileView):
    line = "car"


class CarContractDownloadFileView(ContractDownloadFileView):
    line = "car"


class BikeContractListView(ContractListView):
    line = "bike"


class BikeContractDetailView(ContractDetailView):
    line = "bike"


class BikeContractBatchCreateView(ContractBatchCreateView):
    line = "bike"


class BikeContractBatchUpdateView(ContractBatchUpdateView):
    line = "bike"


class BikeContractByCodeView(ContractByCodeView):
    line = "bike"


class BikeContractUploadFileView(ContractUploadFileView):
    line = "bike"


class BikeContractDownloadFileView(ContractDownloadFileView):
    line = "bike"
