"""附件共享底座：合同、项目文件、杂项备查三张表共用，M09 后续复用。

集中实现：文件校验（FL-01/FL-02）、UUID 存储命名（FL-03）、文件名截断（FL-04）、
上传写盘、替换（FL-08/FL-09）、下载（FL-05~FL-07）、删除清理（FL-11）、审计（FL-12）。
"""
from __future__ import annotations

import logging
import os
import uuid
from pathlib import Path

from django.conf import settings
from django.http import FileResponse
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from csmp.audit import write_log

logger = logging.getLogger(__name__)

MAX_FILE_SIZE = 66 * 1024 * 1024
ALLOWED_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff",
    ".txt", ".csv", ".zip", ".rar", ".7z", ".dwg", ".dxf",
}


def _extension(filename: str) -> str:
    return os.path.splitext(filename)[1].lower()


def validate_upload(file) -> str | None:
    """返回错误消息；None 表示通过。"""
    if file is None:
        return "请上传文件"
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
    file_path = item.file_path
    if not file_path:
        raise NotFound("该记录未上传文件")
    absolute = resolve_disk_path(file_path)
    if absolute is None or not absolute.is_file():
        raise NotFound("文件不存在")

    write_log(
        action="download",
        table_name=table_name,
        record_id=item.pk,
        record_desc=item.file_name,
        # F-02：下载不改变任何业务值，changes 置空；文件名已在 record_desc 里。
        changes={},
        user=request.user,
        request=request,
    )

    response = FileResponse(open(absolute, "rb"), as_attachment=True, filename=item.file_name)
    response["Content-Length"] = absolute.stat().st_size
    response["X-Content-Type-Options"] = "nosniff"
    return response
