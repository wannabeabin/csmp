"""导入接口：接收文件 → 核对表头 → 逐条写入

视图只负责「HTTP 与文件」：权限、文件大小、解压炸弹、打开工作簿；
解析与写库全部交给 :mod:`core.imports.service`，便于脱离请求单测。
"""

from __future__ import annotations

import zipfile

from drf_spectacular.utils import OpenApiTypes, extend_schema
from openpyxl import load_workbook
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..exports.contracts import get_config
from ..permissions import user_has_perm
from ..rbac import has_action
from .config import (
    MAX_IMPORT_FILE_SIZE,
    MAX_IMPORT_UNCOMPRESSED_SIZE,
    MAX_REPORTED_ERRORS,
)
from .service import ImportRejected, run_import


class ImportView(APIView):
    """批量导入 Excel"""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    def post(self, request, data_type):
        config = get_config(data_type)
        if config is None:
            return Response({'error': '类型错误'}, status=status.HTTP_400_BAD_REQUEST)

        # 两种权限都要：全局「能导入」开关，以及这条业务线的导入动作
        if not user_has_perm(request.user, 'can_import'):
            return Response({'error': '没有导入权限'}, status=status.HTTP_403_FORBIDDEN)
        if not has_action(request.user, config.module, 'import'):
            return Response(
                {'error': '没有该业务线的导入权限'},
                status=status.HTTP_403_FORBIDDEN,
            )

        file_obj = request.FILES.get('file')
        if not file_obj:
            return Response({'error': '请上传文件'}, status=status.HTTP_400_BAD_REQUEST)
        if file_obj.size and file_obj.size > MAX_IMPORT_FILE_SIZE:
            return Response(
                {'error': f'文件不能超过 {MAX_IMPORT_FILE_SIZE // (1024 * 1024)}MB，请拆分后分批导入'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        workbook, error = self._open_workbook(file_obj)
        if error is not None:
            return error

        try:
            outcome = run_import(request, config, workbook)
        except ImportRejected as rejection:
            # 整批拒绝，一行都没写：表头对不上、没有数据、超过行数上限
            return Response(
                {'error': str(rejection), 'errors': [str(rejection)]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({
            'message': outcome.message,
            'success_count': outcome.created,
            'created_count': outcome.created,
            'skipped_count': outcome.skipped,
            'skipped': outcome.skipped_rows[:MAX_REPORTED_ERRORS],
            'error_count': len(outcome.errors),
            'errors': outcome.errors[:MAX_REPORTED_ERRORS],
        })

    @staticmethod
    def _open_workbook(file_obj):
        """打开工作簿，返回 (workbook, 错误响应)"""
        try:
            # xlsx 是 zip 容器：先看解压后的总大小，防止 10MB 的压缩炸弹
            # 在 load_workbook 里膨胀成几 GB
            file_obj.seek(0)
            with zipfile.ZipFile(file_obj) as archive:
                uncompressed = sum(item.file_size for item in archive.infolist())
            if uncompressed > MAX_IMPORT_UNCOMPRESSED_SIZE:
                return None, Response(
                    {'error': (
                        f'文件解压后超过 {MAX_IMPORT_UNCOMPRESSED_SIZE // (1024 * 1024)}MB，'
                        '请拆分后分批导入'
                    )},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            file_obj.seek(0)
            # read_only 模式按行流式读取，避免把整张工作表一次性载入内存
            workbook = load_workbook(file_obj, data_only=True, read_only=True)
            return workbook, None
        except Exception as error:
            return None, Response(
                {'error': f'文件解析失败: {error}'},
                status=status.HTTP_400_BAD_REQUEST,
            )
