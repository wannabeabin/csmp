"""附件共享底座：合同、项目文件、杂项备查三张表共用，M09 后续复用。

集中实现：文件校验（FL-01/FL-02）、UUID 存储命名（FL-03）、文件名截断（FL-04）、
上传写盘、替换（FL-08/FL-09）、下载（FL-05~FL-07）、删除清理（FL-11）、上传审计（F-24 后只剩 upload），
以及三张表共用的「新增带附件 / 删除带附件」编排（F-17、CS-15a）。

编排只有这一份：三张表的差别只在数据（合同可能共享 `file_path`），不在逻辑（CS-15、D-08）。
"""
from __future__ import annotations

import logging
import os
import uuid
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.http import FileResponse
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from csmp.audit import write_log

logger = logging.getLogger(__name__)

# CS-15a：三张表新增必带 `file`，缺文件时字段与文案全系统只有这一处。
ATTACHMENT_REQUIRED = "附件必填"

MAX_FILE_SIZE = 66 * 1024 * 1024
ALLOWED_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff",
    ".txt", ".csv", ".zip", ".rar", ".7z", ".dwg", ".dxf",
}


def _extension(filename: str) -> str:
    return os.path.splitext(filename)[1].lower()


def require_file(request):
    """取出请求里的 `file`；缺失即 400（CS-15a、PF-09、MS-06），字段挂在 file 上。"""
    file = request.FILES.get("file")
    if file is None:
        raise ValidationError({"file": [ATTACHMENT_REQUIRED]})
    return file


def validate_upload(file) -> str | None:
    """返回错误消息；None 表示通过。缺文件的文案与 require_file 一致（F-18）。"""
    if file is None:
        return ATTACHMENT_REQUIRED
    if file.size > MAX_FILE_SIZE:
        return f"文件大小不能超过 66MB（当前 {file.size} 字节）"
    if _extension(file.name) not in ALLOWED_EXTENSIONS:
        return "不支持的文件类型"
    return None


def truncate_filename(name: str, limit: int = 255) -> str:
    if len(name) <= limit:
        return name
    ext = os.path.splitext(name)[1]
    return name[: limit - len(ext)] + ext


def store_uploaded_file(file, *, subdir: str) -> dict:
    """校验并落盘，返回附件四件套字段。失败抛出 ValidationError。"""
    error = validate_upload(file)
    if error:
        raise ValidationError({"file": [error]})
    ext = _extension(file.name)
    stored_name = f"{uuid.uuid4().hex}{ext}"
    relative = f"{subdir}/{stored_name}"
    absolute = Path(settings.MEDIA_ROOT) / subdir / stored_name
    absolute.parent.mkdir(parents=True, exist_ok=True)
    with open(absolute, "wb") as fh:
        for chunk in file.chunks():
            fh.write(chunk)
    return {
        "file_name": truncate_filename(file.name),
        "file_path": relative,
        "file_size": file.size,
        "file_uploaded_at": timezone.now(),
    }


def resolve_disk_path(file_path: str) -> Path | None:
    """解析并校验路径位于 MEDIA_ROOT 之内（FL-06）；越界返回 None。"""
    base = Path(settings.MEDIA_ROOT).resolve()
    candidate = (base / file_path).resolve()
    try:
        candidate.relative_to(base)
    except ValueError:
        return None
    return candidate


def remove_disk_file(file_path: str) -> None:
    """物理删除磁盘文件；失败吞掉，最多留孤儿文件（FL-11c）。"""
    try:
        absolute = resolve_disk_path(file_path)
        if absolute is not None and absolute.is_file():
            absolute.unlink()
    except OSError:
        logger.exception("删除附件文件失败，已忽略")


def path_referenced_by_others(model, file_path: str, *, exclude_pk=None) -> bool:
    """同表是否还有其他记录引用同一路径（CS-14、FL-09）。"""
    queryset = model.objects.filter(file_path=file_path)
    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)
    return queryset.exists()


def create_with_attachment(*, file, subdir: str, create):
    """新增带附件（CS-15a、F-17）：先写盘一次，再在单个事务里建记录。

    `create(attachment)` 负责真正的建记录——单条返回一条，批量返回一批，
    因此批量新增 N 条共用一个文件也只写盘一次（CT-28）。落库失败必须原样退出：
    记录没进库，新写的文件就地清理，不留孤儿（FL-08 的顺序反过来用）。
    """
    attachment = store_uploaded_file(file, subdir=subdir)
    try:
        with transaction.atomic():
            return create(attachment)
    except Exception:  # noqa: BLE001
        remove_disk_file(attachment["file_path"])
        raise


def delete_with_attachment(*, item, model, reference_check) -> bool:
    """删除带附件的记录（FL-11、F-17）：先查同表引用 → 删记录 → 最后一个引用消失才删盘。

    引用判定必须在删除记录之前（FL-11a）：判定时本条记录仍在库里，
    否则「自己」会被算成引用者，文件永远删不掉。返回是否删了盘，供调用方断言。
    """
    file_path = item.file_path
    should_delete_file = bool(file_path) and not reference_check(
        model, file_path, exclude_pk=item.pk
    )
    with transaction.atomic():
        item.delete()
    if should_delete_file:
        remove_disk_file(file_path)
    return should_delete_file


def replace_attachment(item, file, request, *, table_name: str, subdir: str) -> Response:
    """替换附件：写新文件 → 保存字段 → 删旧文件（FL-08）；共享时不删旧文件（FL-09）。

    保存失败必须原样退出：旧文件不动、记录仍指向旧路径（FL-08），新写的文件就地清理，
    以免留下无人引用的孤儿文件。
    """
    error = validate_upload(file)
    if error:
        raise ValidationError({"file": [error]})
    fields = store_uploaded_file(file, subdir=subdir)

    old_path = item.file_path
    old_name = item.file_name
    old_size = item.file_size

    item.file_name = fields["file_name"]
    item.file_path = fields["file_path"]
    item.file_size = fields["file_size"]
    item.file_uploaded_at = fields["file_uploaded_at"]
    try:
        item.save()
    except Exception:  # noqa: BLE001
        # 顺序的第一半保持成立：旧文件、旧记录都没动；新文件回滚掉（FL-08）。
        remove_disk_file(fields["file_path"])
        raise

    if old_path and not path_referenced_by_others(type(item), old_path, exclude_pk=item.pk):
        remove_disk_file(old_path)

    write_log(
        action="upload",
        table_name=table_name,
        record_id=item.pk,
        record_desc=item.file_name,
        changes={
            "file_name": {"old": old_name, "new": item.file_name},
            "file_size": {"old": old_size, "new": item.file_size},
        },
        user=request.user,
        request=request,
    )
    return Response({"message": "操作成功"})


def download_response(item, request, *, table_name: str):
    """下载附件（FL-05 ~ FL-07）：只读，不写日志。

    F-24 / 原文 E-14：FL-12 与 LG-07 冲突时以 LG-07 为准——只读操作不留痕，
    下载不写 `download` 日志，`download` 这个动作也不再被任何路径写入。
    """
    file_path = item.file_path
    if not file_path:
        raise NotFound("该记录未上传文件")
    absolute = resolve_disk_path(file_path)
    if absolute is None or not absolute.is_file():
        raise NotFound("文件不存在")

    response = FileResponse(open(absolute, "rb"), as_attachment=True, filename=item.file_name)
    response["Content-Length"] = absolute.stat().st_size
    response["X-Content-Type-Options"] = "nosniff"
    return response
