"""杂项备查接口：全系统唯一不关联项目的业务表（MS-01）。

公司级合同与资料台账，框架合同签给公司、不签给某个小区，所以这里**没有**
`project_id`，也不做任何项目维度校验、筛选或统计（MS-01、MS-10）。

结构与项目文件同构（MS-09）：类型校验复用 `types.validate_business_type`，
附件四件套全部走 `attachments` 底座，本模块不内联第二套（GL-22、E-03、E-17）。
"""
from __future__ import annotations

from django.db import transaction
from django.db.models import F, Q
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from csmp.api.attachments import (
    create_with_attachment,
    delete_with_attachment,
    download_response,
    path_referenced_by_others,
    remove_disk_file,  # noqa: F401  三张表共用同一个删盘实现（FL-11b）
    replace_attachment,
    require_file,
)
from csmp.api.fields import (
    clean_date,
    clean_id,
    clean_optional_text,
    form_data,
    format_date,
    format_datetime,
    json_dict,
    parse_int_or_none,
)
from csmp.api.types import validate_business_type
from csmp.audit import diff_changes, write_log
from csmp.errors import BusinessError
from csmp.models import MiscRecord
from csmp.pagination import StandardPagination
from csmp.serializers import real_name_of

# 5.6 的可写字段：附件四件套不在其中，只能由上传环节写入（AP-16、GL-15）。
WRITABLE_FIELDS = {
    "record_type",
    "title",
    "record_no",
    "party_a",
    "party_b",
    "party_c",
    "sign_date",
    "valid_until",
    "remark",
}
READONLY_FIELDS = {
    "id",
    "created_at",
    "updated_at",
    "created_by",
    "created_by_name",
    "record_type_name",
    "file_name",
    "file_path",
    "file_size",
    "file_uploaded_at",
}
# AP-17：杂项备查只有 record_type 一个筛选，多一个参数即 400（AP-18）。
LIST_PARAMS = {"record_type", "search", "ordering", "page", "page_size"}
ORDERING_FIELDS = {"sign_date", "valid_until", "created_at"}

# 5.6 的文本长度：record_no 50，甲乙丙方各 100。
TEXT_LIMITS = {"record_no": 50, "party_a": 100, "party_b": 100, "party_c": 100}

TABLE_NAME = "misc_records"
SUBDIR = "misc_records"
EMPTY_TYPE_HINT = "还没有可用的杂项类型，请先在类型字典中新增（适用范围选杂项备查）"
NOT_FOUND_MESSAGE = "杂项备查不存在"


def _snapshot(item: MiscRecord) -> dict:
    """审计用业务值：类型名称，不用外键 id（任务卡「审计业务值」）。"""
    record_type = item.record_type if item.record_type_id else None
    return {
        "record_type": record_type.name if record_type is not None else None,
        "title": item.title,
        "record_no": item.record_no,
        "party_a": item.party_a,
        "party_b": item.party_b,
        "party_c": item.party_c,
        "sign_date": item.sign_date,
        "valid_until": item.valid_until,
        "file_name": item.file_name,
        "file_path": item.file_path,
        "file_size": item.file_size,
        "file_uploaded_at": item.file_uploaded_at,
        "remark": item.remark,
    }


def serialize_item(item: MiscRecord) -> dict:
    """接口输出形态（EX-03）：列表、详情与导出都只用这一个形状。"""
    record_type = item.record_type if item.record_type_id else None
    return {
        "id": item.pk,
        "record_type": item.record_type_id,
        "record_type_name": record_type.name if record_type is not None else None,
        "title": item.title,
        "record_no": item.record_no,
        "party_a": item.party_a,
        "party_b": item.party_b,
        "party_c": item.party_c,
        "sign_date": format_date(item.sign_date),
        "valid_until": format_date(item.valid_until),
        "file_name": item.file_name,
        "file_path": item.file_path,
        "file_size": item.file_size,
        "file_uploaded_at": format_datetime(item.file_uploaded_at),
        "remark": item.remark,
        "created_by": item.created_by_id,
        "created_by_name": real_name_of(item.created_by) if item.created_by_id else "",
        "created_at": format_datetime(item.created_at),
        "updated_at": format_datetime(item.updated_at),
    }


def serialize_items(items) -> list[dict]:
    return [serialize_item(item) for item in items]


def filtered_queryset(request, *, model=MiscRecord):
    """EX-01：列表与导出共用同一个查询集（筛选、搜索、排序），忽略分页参数。"""
    unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in LIST_PARAMS}
    if unknown:
        raise ValidationError(unknown)

    queryset = model.objects.select_related(
        "record_type", "created_by", "created_by__profile"
    ).all()

    if "record_type" in request.query_params:
        type_id = parse_int_or_none(request.query_params.get("record_type"))
        if type_id is None:
            raise ValidationError({"record_type": ["必须传类型 id"]})
        queryset = queryset.filter(record_type_id=type_id)

    # MS-08：搜索覆盖标题、编号、甲乙丙方、备注（没有项目可搜）。
    search = request.query_params.get("search")
    if search:
        queryset = queryset.filter(
            Q(title__icontains=search)
            | Q(record_no__icontains=search)
            | Q(party_a__icontains=search)
            | Q(party_b__icontains=search)
            | Q(party_c__icontains=search)
            | Q(remark__icontains=search)
        )

    ordering = request.query_params.get("ordering")
    if ordering is not None:
        expressions = []
        for raw_field in ordering.split(","):
            if not raw_field:
                raise ValidationError({"ordering": ["非法排序字段"]})
            descending = raw_field.startswith("-")
            field = raw_field[1:] if descending else raw_field
            if field not in ORDERING_FIELDS:
                raise ValidationError({"ordering": ["非法排序字段"]})
            expressions.append(
                F(field).desc(nulls_last=True) if descending else F(field).asc(nulls_last=True)
            )
        return queryset.order_by(*expressions, "id")
    # MS-08 默认排序：sign_date 降序、created_at 降序，id 兜底（GL-27）。
    return queryset.order_by(
        F("sign_date").desc(nulls_last=True), F("created_at").desc(nulls_last=True), "id"
    )


def _validated_data(data, *, instance: MiscRecord | None = None, partial=False, actor=None) -> dict:
    unknown = {key: ["未知字段"] for key in data if key not in WRITABLE_FIELDS | READONLY_FIELDS}
    if unknown:
        raise ValidationError(unknown)
    readonly = {key: ["只读字段"] for key in data if key in READONLY_FIELDS}
    if readonly:
        raise ValidationError(readonly)

    creating = instance is None
    if not partial:
        # POST 只需两个必填项；PUT 必须提交全部可写字段（AP-07b）。
        required = {"record_type", "title"} if creating else WRITABLE_FIELDS
        missing = {field: ["该字段必填"] for field in sorted(required) if field not in data}
        if "record_type" in missing:
            missing["record_type"] = ["请选择类型"]
        if missing:
            raise ValidationError(missing)
    elif not data:
        raise BusinessError("没有需要更新的字段")

    values: dict = {}
    errors: dict[str, list[str]] = {}

    # record_type（MS-02）：复用类型闸门，不另写一套 scope 与启用校验。
    if "record_type" in data:
        raw = data["record_type"]
        if raw in (None, ""):
            errors["record_type"] = ["请选择类型"]
        else:
            type_id = clean_id(raw, field="record_type", errors=errors)
            if type_id is not None and "record_type" not in errors:
                current_id = instance.record_type_id if instance is not None else None
                try:
                    values["record_type"] = validate_business_type(
                        type_id,
                        scope="misc",
                        field="record_type",
                        label="杂项备查",
                        current_id=current_id,
                        empty_hint=EMPTY_TYPE_HINT,
                    )
                except ValidationError as exc:
                    errors["record_type"] = list(exc.detail.get("record_type", ["请选择类型"]))
    elif creating:
        errors["record_type"] = ["请选择类型"]

    # title（MS-03）：必填、最长 200。
    if "title" in data:
        raw_title = data["title"]
        if raw_title is None or raw_title == "":
            errors["title"] = ["该字段必填"]
        elif not isinstance(raw_title, str):
            errors["title"] = ["必须是字符串"]
        elif raw_title.strip() == "":
            errors["title"] = ["该字段必填"]
        elif len(raw_title) > 200:
            errors["title"] = ["最长 200 字"]
        else:
            values["title"] = raw_title
    elif creating:
        errors["title"] = ["该字段必填"]

    # record_no、甲/乙/丙方（MS-03、MS-05）：全部可空、彼此独立、纯文本。
    for field, max_length in TEXT_LIMITS.items():
        if field in data:
            cleaned = clean_optional_text(data[field], field=field, max_length=max_length, errors=errors)
            if field not in errors:
                values[field] = cleaned
        elif creating:
            values[field] = None

    # sign_date / valid_until（MS-04）：可空，各自独立解析。
    for field in ("sign_date", "valid_until"):
        if field in data:
            v = data[field]
            if v in (None, ""):
                values[field] = None
            else:
                d = clean_date(v, field=field, errors=errors)
                if field not in errors:
                    values[field] = d
        elif creating:
            values[field] = None

    # remark（GL-28）：自由文本，空串/纯空白落 NULL（GL-11）。
    if "remark" in data:
        v = data["remark"]
        if v is not None and not isinstance(v, str):
            errors["remark"] = ["必须是字符串或 null"]
        elif v in (None, "") or (isinstance(v, str) and v.strip() == ""):
            values["remark"] = None
        else:
            values["remark"] = v
    elif creating:
        values["remark"] = None

    # 有效期不得早于签署日期（MS-04），跨字段，看最终值。
    candidate_sign_date = values.get("sign_date", instance.sign_date if instance is not None else None)
    candidate_valid_until = values.get(
        "valid_until", instance.valid_until if instance is not None else None
    )
    if (
        candidate_sign_date is not None
        and candidate_valid_until is not None
        and candidate_valid_until < candidate_sign_date
        and "sign_date" not in errors
        and "valid_until" not in errors
    ):
        errors.setdefault("valid_until", []).append("有效期至不得早于签署日期")

    if creating:
        values["created_by"] = actor

    if errors:
        raise ValidationError(errors)
    return values


def _record_desc(title, type_name) -> str:
    """审计描述固定为「标题 - 类型名称」（任务卡「审计业务值」）。"""
    return f"{title or ''} - {type_name or ''}"


class MiscRecordBaseView(APIView):
    model = MiscRecord

    def get_object(self, pk: int) -> MiscRecord:
        item = (
            self.model.objects.select_related("record_type", "created_by", "created_by__profile")
            .filter(pk=pk)
            .first()
        )
        if item is None:
            raise NotFound(NOT_FOUND_MESSAGE)
        return item

    def _desc(self, item: MiscRecord) -> str:
        type_name = item.record_type.name if item.record_type_id else None
        return _record_desc(item.title, type_name)


class MiscRecordListView(MiscRecordBaseView):
    def get(self, request):
        queryset = filtered_queryset(request, model=self.model)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request, self)
        return paginator.get_paginated_response(serialize_items(page))

    def post(self, request):
        data = form_data(request)
        values = _validated_data(data, actor=request.user)

        # MS-06 / CS-15a：新增必须在同一次请求里带文件，缺文件即 400「附件必填」。
        item = create_with_attachment(
            file=require_file(request),
            subdir=SUBDIR,
            create=lambda attachment: self.model.objects.create(**values, **attachment),
        )

        snapshot = _snapshot(item)
        write_log(
            action="create",
            table_name=TABLE_NAME,
            record_id=item.pk,
            record_desc=self._desc(item),
            changes=diff_changes({key: None for key in snapshot}, snapshot),
            user=request.user,
            request=request,
        )
        return Response(serialize_item(item), status=201)


class MiscRecordDetailView(MiscRecordBaseView):
    def get(self, request, pk: int):
        return Response(serialize_item(self.get_object(pk)))

    def put(self, request, pk: int):
        return self._update(request, pk, partial=False)

    def patch(self, request, pk: int):
        return self._update(request, pk, partial=True)

    def _update(self, request, pk: int, *, partial: bool):
        item = self.get_object(pk)
        before = _snapshot(item)
        values = _validated_data(json_dict(request), instance=item, partial=partial)

        for field, value in values.items():
            setattr(item, field, value)

        changes = diff_changes(before, _snapshot(item))
        if not changes:
            # 值都没变属合法 200，但不写 update 日志（LG-06a、E-08）。
            return Response(serialize_item(item))

        with transaction.atomic():
            item.save()

        write_log(
            action="update",
            table_name=TABLE_NAME,
            record_id=item.pk,
            record_desc=self._desc(item),
            changes=changes,
            user=request.user,
            request=request,
        )
        return Response(serialize_item(item))

    def delete(self, request, pk: int):
        item = self.get_object(pk)
        before = _snapshot(item)
        desc = self._desc(item)

        # MS-06 / FL-11：删除前先查同表引用，最后一个引用消失才删盘（FL-11a）。
        delete_with_attachment(
            item=item, model=self.model, reference_check=path_referenced_by_others
        )

        write_log(
            action="delete",
            table_name=TABLE_NAME,
            record_id=pk,
            record_desc=desc,
            changes=diff_changes(before, {key: None for key in before}),
            user=request.user,
            request=request,
        )
        return Response(status=204)


class MiscRecordUploadFileView(MiscRecordBaseView):
    def post(self, request, pk: int):
        item = self.get_object(pk)
        # MS-06：没有项目，也就没有撤场闸门；附件只能替换，不能移除（FL-10）。
        return replace_attachment(
            item, require_file(request), request, table_name=TABLE_NAME, subdir=SUBDIR
        )


class MiscRecordDownloadFileView(MiscRecordBaseView):
    def get(self, request, pk: int):
        item = self.get_object(pk)
        return download_response(item, request, table_name=TABLE_NAME)
