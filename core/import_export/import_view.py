"""Excel 批量导入视图：流式读取、逐行校验、幂等更新。"""

from __future__ import annotations

import logging
import zipfile

from django.contrib.auth.models import User
from drf_spectacular.utils import OpenApiTypes, extend_schema
from openpyxl import load_workbook
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..platform.audit import log_many
from ..permissions import user_has_perm
from ..rbac import scope_of
from ..scoping import project_in_scope
from .parsing import (
    _is_empty_row,
    _is_marker_row,
    _parse_value,
    _record_desc,
    _resolve_fee_type,
)
from .schema import (
    LOG_TABLE_NAMES,
    MAX_IMPORT_FILE_SIZE,
    MAX_IMPORT_ROWS,
    MAX_IMPORT_UNCOMPRESSED_SIZE,
    TYPE_MODULES,
    _check_type_perm,
    _format_serializer_errors,
    _get_fields_by_type,
    _get_model_by_type,
    _get_serializer_class,
)

logger = logging.getLogger(__name__)


class ImportView(APIView):
    """批量导入 Excel"""
    permission_classes = [IsAuthenticated]

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    def post(self, request, data_type):
        model_class = _get_model_by_type(data_type)
        fields = _get_fields_by_type(data_type)
        serializer_class = _get_serializer_class(data_type)
        if not model_class or not fields or not serializer_class:
            return Response({'error': '类型错误'}, status=status.HTTP_400_BAD_REQUEST)

        # 检查权限：既要有导入权限，也要有该业务线的编辑权限
        user = request.user
        if not user_has_perm(user, 'can_import'):
            return Response({'error': '没有导入权限'}, status=status.HTTP_403_FORBIDDEN)
        if not _check_type_perm(user, data_type, 'import'):
            return Response({'error': '没有该业务线的编辑权限'}, status=status.HTTP_403_FORBIDDEN)

        file_obj = request.FILES.get('file')
        if not file_obj:
            return Response({'error': '请上传文件'}, status=status.HTTP_400_BAD_REQUEST)
        if file_obj.size and file_obj.size > MAX_IMPORT_FILE_SIZE:
            return Response(
                {'error': f'文件不能超过 {MAX_IMPORT_FILE_SIZE // (1024 * 1024)}MB，请拆分后分批导入'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            # xlsx 是 zip 容器：先看解压后的总大小，防止 10MB 的压缩炸弹
            # 在 load_workbook 里膨胀成几 GB
            file_obj.seek(0)
            with zipfile.ZipFile(file_obj) as archive:
                uncompressed = sum(item.file_size for item in archive.infolist())
            if uncompressed > MAX_IMPORT_UNCOMPRESSED_SIZE:
                return Response(
                    {'error': (
                        f'文件解压后超过 {MAX_IMPORT_UNCOMPRESSED_SIZE // (1024 * 1024)}MB，'
                        '请拆分后分批导入'
                    )},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            file_obj.seek(0)
            # read_only 模式按行流式读取，避免把整张工作表一次性载入内存
            wb = load_workbook(file_obj, data_only=True, read_only=True)
            ws = wb.active
        except Exception as e:
            return Response({'error': f'文件解析失败: {str(e)}'}, status=status.HTTP_400_BAD_REQUEST)

        # 流式读取：表头单独取，之后只收集非空行，并保留真实行号。
        # 两个坑：
        # 1. 不能硬编码「数据从第 3 行开始」——用户按模板删掉第 2 行
        #    「*必填」标记后（很常见），真实数据会被整段跳过。
        # 2. 不能把表格里的空行算进 5000 行上限——Excel 常因格式残留
        #    留下几千个空行（max_row 虚高），只有几行数据的文件会被
        #    误判「超过 5000 行」。空行直接跳过，行号单独计数。
        iterator = ws.iter_rows(values_only=True)
        try:
            header_row = next(iterator)
        except StopIteration:
            wb.close()
            return Response({'error': '文件中没有数据'}, status=status.HTTP_400_BAD_REQUEST)

        rows = []
        for row_number, row in enumerate(iterator, start=2):
            # 第 2 行若是模板的「*必填」标记行则跳过
            if row_number == 2 and _is_marker_row(row):
                continue
            if _is_empty_row(row):
                continue
            rows.append((row_number, row))
            if len(rows) > MAX_IMPORT_ROWS:
                break
        wb.close()
        if not rows:
            return Response({'error': '文件中没有数据'}, status=status.HTTP_400_BAD_REQUEST)
        if len(rows) > MAX_IMPORT_ROWS:
            return Response(
                {'error': f'单次最多导入 {MAX_IMPORT_ROWS} 行，请分批导入'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 按表头名匹配字段，而不是按列位置：模板增列、用户调换列序都不会错位
        label_to_field = {label: name for name, label, _ in fields}
        col_map = {}
        for idx, label in enumerate(header_row):
            field = label_to_field.get(str(label).strip() if label is not None else '')
            if field and field not in col_map.values():
                col_map[idx] = field

        missing_required = [
            label for name, label, required in fields
            if required and name not in col_map.values()
        ]
        if missing_required:
            return Response(
                {'error': f'表头缺少必填列：{"、".join(missing_required)}，请下载最新模板'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        created_count = 0
        skipped_count = 0
        errors = []
        # 按动作分组：项目/合同走「已存在则更新」的幂等导入，
        # 全部记成 create 会让审计看不出哪些行是覆盖
        log_items = {'create': [], 'update': []}

        # 已存在的记录必须在自己范围内才能覆盖，否则等于越权改写他人数据
        module = TYPE_MODULES.get(data_type)

        for row_idx, row in rows:
            try:
                data = {}
                for i, field_name in col_map.items():
                    if i < len(row):
                        data[field_name] = _parse_value(row[i], field_name)

                # 空单元格统一丢弃，让序列化器的默认值生效；
                # 必填字段被丢弃后会由序列化器报「必填」，不会被静默写入
                data = {k: v for k, v in data.items() if v is not None}

                # 必填列存在但单元格为空：序列化器对「模型有 default」的字段
                # 不报必填（金额默认 0），会静默写成 0。这里按字段契约补一次
                # 显式校验，保证模板里标 * 的列真的不能留空。
                missing_values = [
                    label for name, label, required in fields
                    if required and name not in data
                ]
                if missing_values:
                    errors.append(
                        f'第{row_idx}行：{"、".join(missing_values)} 不能为空'
                    )
                    continue

                # 结算的「费用类型」在 Excel 里填名称，库里存的是字典外键
                if 'fee_type' in data:
                    data['fee_type'] = _resolve_fee_type(data['fee_type'])

                # 负责人按登录用户名匹配（填 id 没人记得住）
                if 'owner' in data:
                    owner_name = str(data['owner']).strip()
                    owner = User.objects.filter(username=owner_name).first()
                    if owner is None:
                        errors.append(
                            f'第{row_idx}行：负责人「{owner_name}」不存在，'
                            '请填写登录用户名'
                        )
                        continue
                    # 非全量范围只能把自己设为负责人：否则导入后项目
                    # 立刻落到自己的可见范围之外，用户会以为数据丢了
                    if (scope_of(user, module, 'import') not in ('all', 'line')
                            and owner.pk != user.pk):
                        errors.append(
                            f'第{row_idx}行：你只能把负责人设为自己'
                        )
                        continue
                    data['owner'] = owner.pk

                # 项目表按小区ID幂等更新，便于反复导入平台数据
                instance = None
                if data_type in ('car-projects', 'bike-projects') and data.get('project_id'):
                    instance = model_class.objects.filter(
                        project_id=data['project_id']
                    ).first()

                    # 只在覆盖已有项目时校验范围：新项目还没落到任何人名下，
                    # project_in_scope 在库里查不到它，会把「新建」误判成越权，
                    # 导致 own/dept 范围的人永远无法用导入新建项目。
                    if instance is not None and module and not project_in_scope(
                        user, module, data['project_id'], 'import',
                    ):
                        errors.append(
                            f"第{row_idx}行：项目「{data['project_id']}」不在你的数据范围内"
                        )
                        continue

                # 合同没有唯一约束，重复导入会整批再插一遍；
                # 「项目 + 合同编号」可以唯一确定一份合同，命中则更新
                elif data_type in ('car-contracts', 'bike-contracts'):
                    if data.get('project_id') and data.get('contract_code'):
                        instance = model_class.objects.filter(
                            project_id=data['project_id'],
                            contract_code=data['contract_code'],
                        ).first()
                        if instance is not None and module and not project_in_scope(
                            user, module, data['project_id'], 'import',
                        ):
                            errors.append(
                                f"第{row_idx}行：合同「{data['contract_code']}」不在你的数据范围内"
                            )
                            continue

                # 结算没有编号，用业务键（项目/类型/周期/金额/收款方）判重：
                # 完全相同的一行视为重复导入，直接跳过
                elif data_type in ('car-settlements', 'bike-settlements'):
                    dedup_keys = (
                        'project_id', 'fee_type', 'period_start', 'period_end', 'amount',
                    )
                    if all(k in data for k in dedup_keys):
                        filters = {k: data[k] for k in dedup_keys}
                        filters['payee_name'] = data.get('payee_name')
                        if model_class.objects.filter(**filters).exists():
                            skipped_count += 1
                            continue

                # 新建项目默认由导入人负责，避免「本人」范围的人导完看不到
                if data_type in ('car-projects', 'bike-projects') and instance is None:
                    data.setdefault('owner', user.id)

                # 统一走序列化器：枚举值、类型、必填、项目存在性全部由此保证。
                # 早前直接 create(**data) 会绕过 choices，把「进行中」这类
                # 已废弃状态重新写进库里，后续筛选与统计都会错乱。
                # context 必须传 request：范围校验依赖当前用户；
                # scope_action 显式传 import，否则会按「新增」范围判断，
                # 只有导入权限、没有新增权限的用户会被整批拒绝。
                serializer = serializer_class(
                    instance=instance, data=data,
                    context={'request': request, 'scope_action': 'import'},
                )
                if not serializer.is_valid():
                    errors.append(
                        f'第{row_idx}行：{_format_serializer_errors(serializer.errors)}'
                    )
                    continue

                save_kwargs = {}
                if data_type in ('car-settlements', 'bike-settlements'):
                    save_kwargs['created_by'] = user

                obj = serializer.save(**save_kwargs)
                created_count += 1
                action = 'update' if instance is not None else 'create'
                log_items[action].append((obj.id, _record_desc(obj, data_type), None))

            except Exception as e:
                errors.append(f'第{row_idx}行：{str(e)}')

        # 批量补写操作日志，保持「全表增删改自动审计」的一致性
        for action, items in log_items.items():
            if not items:
                continue
            try:
                log_many(
                    request, action,
                    LOG_TABLE_NAMES.get(data_type, data_type),
                    items,
                )
            except Exception:
                logger.warning(
                    '导入操作日志写入失败（%s）', data_type, exc_info=True,
                )

        return Response({
            'message': (
                f'导入完成，成功 {created_count} 条'
                + (f'，跳过重复 {skipped_count} 条' if skipped_count else '')
                + f'，失败 {len(errors)} 条'
            ),
            'success_count': created_count,
            'skipped_count': skipped_count,
            'error_count': len(errors),
            'errors': errors[:100],  # 最多返回100条错误
        })
