"""项目文件接口：汽车与单车两条线共用一套规则。

项目档案，新增必带附件（PF-09、CS-15a）；附件只能替换、不能移除（FL-10）。
撤场闸门、类型校验、附件处理一律复用公共实现，本模块不内联第二套（GL-22、E-03、E-17）。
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
    is_reserved_null,
    json_dict,
    parse_int_or_none,
)
from csmp.api.gates import project_gate_violation, project_withdrawn
from csmp.api.types import validate_business_type
from csmp.audit import diff_changes, write_log
from csmp.errors import BusinessError
from csmp.models import BikeProject, BikeProjectFile, CarProject, CarProjectFile
from csmp.pagination import StandardPagination
from csmp.serializers import real_name_of

# 5.5 的可写字段：附件四件套不在其中，只能由上传环节写入（AP-16、GL-15）。
WRITABLE_FIELDS = {
    "project_id",
    "file_type",
    "title",
    "file_no",
    "party_a",
    "party_b",
    "party_c",
    "file_date",
    "valid_until",
    "remark",
}
READONLY_FIELDS = {
    "id",
    "created_at",
    "updated_at",
    "created_by",
    "created_by_name",
    "project_name",
    "file_type_name",
    "file_name",
    "file_path",
    "file_size",
    "file_uploaded_at",
}
# AP-17：项目文件的筛选只有文件性质、小区；多一个参数即 400（AP-18）。
LIST_PARAMS = {"file_type", "project_id", "search", "ordering", "page", "page_size"}
ORDERING_FIELDS = {"file_date", "valid_until", "created_at"}

# 5.5 的文本长度：file_no 50，甲乙丙方各 100。
TEXT_LIMITS = {"file_no": 50, "party_a": 100, "party_b": 100, "party_c": 100}

SUBDIR = "project_files"
EMPTY_TYPE_HINT = "还没有可用的文件性质，请先在类型字典中新增（适用范围选文件性质）"

LINE_CONFIG = {
    "car": {
        "model": CarProjectFile,
        "project_model": CarProject,
        "table_name": "car_project_files",
        "label": "汽车",
    },
    "bike": {
        "model": BikeProjectFile,
        "project_model": BikeProject,
        "table_name": "bike_project_files",
        "label": "单车",
    },
}


def _snapshot(item) -> dict:
    """审计用业务值：小区ID 与类型名称，不用外键 id（任务卡「审计业务值」）。"""
    project = item.project if item.project_id else None
    return {
        "project_id": project.project_id if project is not None else None,
        "file_type": item.file_type.name if item.file_type_id else None,
        "title": item.title,
        "file_no": item.file_no,
        "party_a": item.party_a,
        "party_b": item.party_b,
        "party_c": item.party_c,
        "file_date": item.file_date,
        "valid_until": item.valid_until,
        "file_name": item.file_name,
        "file_path": item.file_path,
        "file_size": item.file_size,
        "file_uploaded_at": item.file_uploaded_at,
        "remark": item.remark,
    }


def serialize_item(item) -> dict:
    """接口输出形态（EX-03）：列表、详情与导出都只用这一个形状。"""
    project = item.project if item.project_id else None
    file_type = item.file_type if item.file_type_id else None
    return {
        "id": item.pk,
        "project_id": project.project_id if project is not None else None,
        "project_name": project.project_name if project is not None else None,
        "file_type": item.file_type_id,
        "file_type_name": file_type.name if file_type is not None else None,
        "title": item.title,
        "file_no": item.file_no,
        "party_a": item.party_a,
        "party_b": item.party_b,
        "party_c": item.party_c,
        "file_date": format_date(item.file_date),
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


def filtered_queryset(request, *, model):
    """EX-01：列表与导出共用同一个查询集（筛选、搜索、排序），忽略分页参数。"""
    unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in LIST_PARAMS}
    if unknown:
        raise ValidationError(unknown)

    queryset = model.objects.select_related(
        "project", "file_type", "created_by", "created_by__profile"
    ).all()

    if "file_type" in request.query_params:
        type_id = parse_int_or_none(request.query_params.get("file_type"))
        if type_id is None:
            raise ValidationError({"file_type": ["必须传类型 id"]})
        queryset = queryset.filter(file_type_id=type_id)

    if "project_id" in request.query_params:
        project_id = request.query_params.get("project_id", "").strip()
        queryset = queryset.filter(project__project_id=project_id)

    # PF-12：搜索覆盖文件名称、编号、三方、小区名称/ID。
    search = request.query_params.get("search")
    if search:
        queryset = queryset.filter(
            Q(title__icontains=search)
            | Q(file_no__icontains=search)
            | Q(party_a__icontains=search)
            | Q(party_b__icontains=search)
            | Q(party_c__icontains=search)
            | Q(project__project_name__icontains=search)
            | Q(project__project_id__icontains=search)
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
    # PF-12 默认排序：file_date 降序、created_at 降序，id 兜底（GL-27）。
    return queryset.order_by(
        F("file_date").desc(nulls_last=True), F("created_at").desc(nulls_last=True), "id"
    )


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
        # POST 只需三个必填项；PUT 必须提交全部可写字段（AP-07b）。
        required = {"project_id", "file_type", "title"} if creating else WRITABLE_FIELDS
        missing = {field: ["该字段必填"] for field in sorted(required) if field not in data}
        if "file_type" in missing:
            missing["file_type"] = ["请选择文件性质"]
        if missing:
            raise ValidationError(missing)
    elif not data:
        raise BusinessError("没有需要更新的字段")

    values: dict = {}
    errors: dict[str, list[str]] = {}

    # project_id（PF-01、GL-04）：接口收编号，库里存 id，只在本处转换一次。
    if "project_id" in data:
        pid = data["project_id"]
        if not isinstance(pid, str) or is_reserved_null(pid):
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

    # file_type（PF-03 ~ PF-05）：复用类型闸门，不另写一套 scope 与启用校验。
    if "file_type" in data:
        raw = data["file_type"]
        if raw in (None, ""):
            errors["file_type"] = ["请选择文件性质"]
        else:
            type_id = clean_id(raw, field="file_type", errors=errors)
            if type_id is not None and "file_type" not in errors:
                current_id = instance.file_type_id if instance is not None else None
                try:
                    values["file_type"] = validate_business_type(
                        type_id,
                        scope="project_file",
                        field="file_type",
                        label="项目文件",
                        current_id=current_id,
                        empty_hint=EMPTY_TYPE_HINT,
                    )
                except ValidationError as exc:
                    errors["file_type"] = list(exc.detail.get("file_type", ["请选择文件性质"]))
    elif creating:
        errors["file_type"] = ["请选择文件性质"]

    # title（PF-06）：必填、最长 200。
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

    # file_no、甲/乙/丙方（PF-06、PF-07）：全部可空、彼此独立、纯文本。
    for field, max_length in TEXT_LIMITS.items():
        if field in data:
            cleaned = clean_optional_text(data[field], field=field, max_length=max_length, errors=errors)
            if field not in errors:
                values[field] = cleaned
        elif creating:
            values[field] = None

    # file_date / valid_until（PF-08）：可空，各自独立解析。
    for field in ("file_date", "valid_until"):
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

    # 撤场闸门（PF-02，复用 gates：新建看所属项目，迁入/迁出看两端）
    old_project = instance.project if instance is not None else None
    new_project = values.get("project")
    violation = project_gate_violation(
        creating=creating, old_project=old_project, new_project=new_project, business="文件"
    )
    if violation is not None:
        field, message = violation
        errors.setdefault(field, []).append(message)

    # 有效期不得早于签署/出具日期（PF-08），跨字段，看最终值。
    candidate_file_date = values.get("file_date", instance.file_date if instance is not None else None)
    candidate_valid_until = values.get("valid_until", instance.valid_until if instance is not None else None)
    if (
        candidate_file_date is not None
        and candidate_valid_until is not None
        and candidate_valid_until < candidate_file_date
        and "file_date" not in errors
        and "valid_until" not in errors
    ):
        errors.setdefault("valid_until", []).append("有效期至不得早于签署/出具日期")

    if creating:
        values["created_by"] = actor

    if errors:
        raise ValidationError(errors)
    return values


class ProjectFileBaseView(APIView):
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
                "project", "file_type", "created_by", "created_by__profile"
            )
            .filter(pk=pk)
            .first()
        )
        if item is None:
            raise NotFound("项目文件不存在")
        return item

    def _record_desc(self, project, title: str) -> str:
        return f"{project.project_name if project is not None else ''} - {title or ''}"


class ProjectFileListView(ProjectFileBaseView):
    def get(self, request):
        queryset = filtered_queryset(request, model=self.model)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request, self)
        return paginator.get_paginated_response(serialize_items(page))

    def post(self, request):
        data = form_data(request)
        values = _validated_data(data, config=self.config, actor=request.user)

        # PF-09 / CS-15a：新增必须在同一次请求里带文件，缺文件即 400「附件必填」。
        item = create_with_attachment(
            file=require_file(request),
            subdir=SUBDIR,
            create=lambda attachment: self.model.objects.create(**values, **attachment),
        )

        project = values["project"]
        snapshot = _snapshot(item)
        write_log(
            action="create",
            table_name=self.config["table_name"],
            record_id=item.pk,
            record_desc=self._record_desc(project, item.title),
            changes=diff_changes({key: None for key in snapshot}, snapshot),
            user=request.user,
            request=request,
        )
        return Response(serialize_item(item), status=201)


class ProjectFileDetailView(ProjectFileBaseView):
    def get(self, request, pk: int):
        return Response(serialize_item(self.get_object(pk)))

    def put(self, request, pk: int):
        return self._update(request, pk, partial=False)

    def patch(self, request, pk: int):
        return self._update(request, pk, partial=True)

    def _update(self, request, pk: int, *, partial: bool):
        item = self.get_object(pk)
        before = _snapshot(item)
        values = _validated_data(
            json_dict(request), config=self.config, instance=item, partial=partial
        )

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
            table_name=self.config["table_name"],
            record_id=item.pk,
            record_desc=self._record_desc(item.project, item.title),
            changes=changes,
            user=request.user,
            request=request,
        )
        return Response(serialize_item(item))

    def delete(self, request, pk: int):
        item = self.get_object(pk)
        project = item.project
        before = _snapshot(item)

        # PF-13 / FL-11：删除前先查同表引用，最后一个引用消失才删盘（FL-11a）。
        delete_with_attachment(
            item=item, model=self.model, reference_check=path_referenced_by_others
        )

        write_log(
            action="delete",
            table_name=self.config["table_name"],
            record_id=pk,
            record_desc=self._record_desc(project, before["title"]),
            changes=diff_changes(before, {key: None for key in before}),
            user=request.user,
            request=request,
        )
        return Response(status=204)


class ProjectFileUploadFileView(ProjectFileBaseView):
    def post(self, request, pk: int):
        item = self.get_object(pk)
        project = item.project
        # PF-02：项目已撤场时不得补传或更换附件（文本字段仍可编辑，CS-03 例外）。
        if project_withdrawn(project):
            return Response(
                {"error": f"项目「{project.project_name}」已撤场，不能更换文件附件"}, status=400
            )
        return replace_attachment(
            item,
            require_file(request),
            request,
            table_name=self.config["table_name"],
            subdir=SUBDIR,
        )


class ProjectFileDownloadFileView(ProjectFileBaseView):
    def get(self, request, pk: int):
        item = self.get_object(pk)
        return download_response(item, request, table_name=self.config["table_name"])


class CarProjectFileListView(ProjectFileListView):
    line = "car"


class CarProjectFileDetailView(ProjectFileDetailView):
    line = "car"


class CarProjectFileUploadFileView(ProjectFileUploadFileView):
    line = "car"


class CarProjectFileDownloadFileView(ProjectFileDownloadFileView):
    line = "car"


class BikeProjectFileListView(ProjectFileListView):
    line = "bike"


class BikeProjectFileDetailView(ProjectFileDetailView):
    line = "bike"


class BikeProjectFileUploadFileView(ProjectFileUploadFileView):
    line = "bike"


class BikeProjectFileDownloadFileView(ProjectFileDownloadFileView):
    line = "bike"
