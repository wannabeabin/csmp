"""合同视图"""

import json
import os
import posixpath
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ..models import BikeContract, CarContract
from ..permissions import HasModelPermission
from ..platform.audit import OperationLogMixin
from ..platform.excel import ExcelExportMixin
from ..platform.files import FileUploadDownloadMixin, _check_upload_ext
from ..platform.scoping import ScopedQuerysetMixin
from ..serializers import (
    BikeContractSerializer,
    CarContractSerializer,
    ContractBatchUpdateSerializer,
)


# ============================================================
# 合同 ViewSet 基类
# ============================================================



class BaseContractViewSet(FileUploadDownloadMixin, ExcelExportMixin, OperationLogMixin,
                          ScopedQuerysetMixin, viewsets.ModelViewSet):
    """合同管理通用 ViewSet"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['status', 'contract_type', 'deposit_status', 'project']
    search_fields = ['contract_code', 'contract_name', 'project__project_name', 'project__project_id', 'party_b']
    ordering_fields = ['sign_date', 'end_date', 'created_at', 'device_count']
    LOG_DESC_FIELDS = ['contract_code', 'project_name']

    EXPORT_COLUMNS = [
        ('contract_code', '合同编号'),
        ('project_name', '小区名称'),
        ('project_id', '小区ID'),
        ('province', '省份'),
        ('city', '城市'),
        ('party_a', '甲方'),
        ('party_b', '乙方'),
        ('party_c', '丙方'),
        ('contract_type', '合同类型'),
        ('status', '状态'),
        ('sign_date', '签订日期'),
        ('start_date', '开始日期'),
        ('end_date', '结束日期'),
        ('device_count', '设备数量'),
        ('deposit_amount', '押金金额'),
        ('deposit_status', '押金状态'),
        ('remark', '备注'),
    ]
    EXPORT_FILENAME = '合同导出'
    EXPORT_NUMERIC_FIELDS = ('device_count', 'deposit_amount')

    @staticmethod
    def _parse_project_ids(raw):
        """把 project_ids 统一解析为列表

        multipart 下前端用 JSON.stringify 提交，这里兼容 JSON 字符串、
        单值字符串、原生列表三种形态。
        """
        if raw is None:
            return []
        if isinstance(raw, str):
            text = raw.strip()
            if not text:
                return []
            if text.startswith('['):
                try:
                    parsed = json.loads(text)
                except (json.JSONDecodeError, TypeError):
                    parsed = None
                if isinstance(parsed, list):
                    return parsed
            return [text]
        if isinstance(raw, (list, tuple)):
            return list(raw)
        return [str(raw)]

    @action(detail=False, methods=['post'], url_path='batch-create',
            parser_classes=[MultiPartParser, FormParser])
    def batch_create(self, request):
        """批量新增合同 — 一份合同信息 + 多个项目

        逐个项目走单条序列化器，不另维护一份字段清单与校验规则：
        单条能拦住的（押金自洽、日期顺序、撤场禁入、数据范围），批量
        入口一定同样拦住，将来给合同加字段也只改一处。
        文件由所有记录共享，事务失败时回收。
        """
        project_ids = self._parse_project_ids(request.data.get('project_ids'))
        if not project_ids:
            return Response({'error': '请至少选择一个项目'},
                            status=status.HTTP_400_BAD_REQUEST)
        # 同一个项目只生成一条
        project_ids = list(dict.fromkeys(project_ids))

        # 收集合同字段（排除文件与 project_ids），跳过空值
        base_data = {}
        for key, value in request.data.items():
            if key in ('file', 'project_ids'):
                continue
            if value in ('', 'null', None):
                continue
            base_data[key] = value

        # 未知或只读字段直接拒绝：DRF 对未声明的字段是静默忽略，
        # 拼错的名字会悄悄不生效，用户还以为填了
        writable = {
            name for name, field in self.get_serializer().fields.items()
            if not field.read_only
        }
        unknown = sorted(set(base_data) - writable)
        if unknown:
            return Response(
                {'error': f'不支持的字段：{"、".join(unknown)}'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 先逐个项目校验，任一不通过则整批拒绝，并指明是哪个小区
        serializers = []
        for project_id in project_ids:
            serializer = self.get_serializer(
                data={**base_data, 'project_id': project_id},
            )
            if not serializer.is_valid():
                return Response(
                    {
                        'error': f'项目「{project_id}」校验未通过',
                        'project_id': project_id,
                        'detail': serializer.errors,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            serializers.append(serializer)

        # 处理文件上传（先落盘，事务失败时回收，避免留下孤儿文件）
        uploaded_file = request.FILES.get('file')
        file_info = {}
        abs_path = None
        if uploaded_file:
            if uploaded_file.size > self.MAX_FILE_SIZE:
                return Response(
                    {'error': f'文件大小不能超过 66MB（当前 {uploaded_file.size / 1024 / 1024:.1f}MB）'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            ext, allowed = _check_upload_ext(uploaded_file.name)
            if not allowed:
                return Response(
                    {'error': f'不支持的文件类型 {ext or "（无扩展名）"}，请上传文档、图片或压缩包'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            stored_name = f'{uuid.uuid4().hex}{ext}'
            rel_dir = self.FILE_SUB_DIR
            abs_dir = os.path.join(settings.MEDIA_ROOT, rel_dir)
            os.makedirs(abs_dir, exist_ok=True)
            rel_path = posixpath.join(rel_dir, stored_name)
            abs_path = os.path.join(settings.MEDIA_ROOT, rel_path)

            with open(abs_path, 'wb') as f:
                for chunk in uploaded_file.chunks():
                    f.write(chunk)

            file_info = {
                'file_name': uploaded_file.name[:255],
                'file_path': rel_path,
                'file_size': uploaded_file.size,
                'file_uploaded_at': timezone.now(),
            }

        try:
            # 多条记录要么全部成功，要么全部回滚，避免留下半截数据
            with transaction.atomic():
                created = [
                    serializer.save(**file_info) for serializer in serializers
                ]
        except Exception as exc:
            if abs_path and os.path.exists(abs_path):
                try:
                    os.remove(abs_path)
                except OSError:
                    pass
            return Response(
                {'error': f'批量创建失败：{exc}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        # 事务提交后再补写操作日志，避免日志记录到已回滚的数据
        for obj in created:
            self._log_create(obj)

        return Response(
            {
                'message': f'成功创建 {len(created)} 条合同记录',
                'created_ids': [obj.id for obj in created],
                'count': len(created),
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=['put'], url_path='batch-update')
    def batch_update(self, request):
        """
        批量更新合同
        - update_all=true: 按 contract_code 更新所有相同编号的记录
        - update_all=false: 仅更新指定 id 的单条记录

        每条记录都走单条序列化器（partial），校验规则与单条编辑一致：
        日期顺序、押金自洽、撤场恢复限制、数据范围都不会被批量绕过。
        """
        envelope = ContractBatchUpdateSerializer(data=request.data)
        envelope.is_valid(raise_exception=True)

        contract_code = envelope.validated_data['contract_code']
        update_all = envelope.validated_data['update_all']
        update_data = dict(envelope.validated_data['data'])
        record_id = envelope.validated_data.get('id')

        if not update_data:
            return Response(
                {'error': '没有需要更新的字段'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 只允许单条接口的可写字段：外键只能用 project_id（project 主键
        # 会绕开存在性、数据范围与撤场三项校验），附件与录入人只读，
        # 拼错的字段名直接拒绝而不是静默忽略
        writable = {
            name for name, field in self.get_serializer().fields.items()
            if not field.read_only
        }
        invalid = sorted(set(update_data) - writable)
        if invalid:
            return Response(
                {'error': f'不支持的字段：{"、".join(invalid)}'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 必须从裁剪后的查询集出发：直接用 model_class.objects 会绕过数据范围，
        # 让「只能改本人项目」的用户改掉任意同编号合同。
        queryset = self.get_queryset().filter(contract_code=contract_code)
        if not update_all:
            if not record_id:
                return Response(
                    {'error': '单条更新时必须提供 id'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            queryset = queryset.filter(id=record_id)

        targets = list(queryset)
        if not targets:
            # 带 id 却查不到，说明 id 与合同编号不匹配，属于参数冲突（400）；
            # 只有整份合同编号都不存在时才是 404
            if not update_all:
                return Response(
                    {'error': f'合同「{contract_code}」下不存在 id={record_id} 的记录'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            return Response(
                {'error': '记录不存在'},
                status=status.HTTP_404_NOT_FOUND,
            )

        # 先逐条校验、全部通过后再写：避免改了一半才发现某条不合法
        pairs = []
        errors = []
        for obj in targets:
            serializer = self.get_serializer(obj, data=update_data, partial=True)
            if serializer.is_valid():
                pairs.append((obj, serializer))
            else:
                errors.append({
                    'id': obj.id,
                    'project_id': obj.project_id,
                    'detail': serializer.errors,
                })
        if errors:
            return Response(
                {
                    'error': '部分记录校验未通过，未做任何修改',
                    'detail': errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        old_snapshots = {obj.id: self._snapshot(obj) for obj in targets}

        with transaction.atomic():
            for _obj, serializer in pairs:
                serializer.save()

        for obj in targets:
            obj.refresh_from_db()
            self._log_update(obj, old_snapshots.get(obj.id))

        return Response({
            'message': f'已更新 {len(pairs)} 条合同记录（contract_code={contract_code}）',
            'updated_count': len(pairs),
        })

    @action(detail=False, methods=['get'], url_path='by-code')
    def by_contract_code(self, request):
        """根据合同编号查询所有关联的小区记录"""
        contract_code = request.query_params.get('contract_code')
        if not contract_code:
            return Response(
                {'error': '请提供 contract_code 参数'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        queryset = self.get_queryset().filter(contract_code=contract_code)
        # 批量新增按项目逐条建合同，同一编号可能对应上百条记录，需分页
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)


    def perform_destroy(self, instance):
        """删除合同时清理磁盘文件

        批量新增的多条合同共用同一份文件，必须确认没有其他记录仍引用
        该路径才能删除，否则会把别人还在用的附件一并删掉。
        """
        file_path = instance.file_path
        model_class = type(instance)
        super().perform_destroy(instance)
        if not file_path:
            return
        if model_class.objects.filter(file_path=file_path).exists():
            return
        try:
            abs_path = self._resolve_media_path(file_path)
        except Http404:
            return
        try:
            if os.path.exists(abs_path):
                os.remove(abs_path)
        except OSError:
            pass


@extend_schema(tags=['合同'])
class CarContractViewSet(BaseContractViewSet):
    """汽车合同 API"""
    queryset = CarContract.objects.select_related('project')
    serializer_class = CarContractSerializer
    LOG_TABLE_NAME = 'car_contracts'
    PERM_MODULE = 'car_contracts'
    FILE_SUB_DIR = 'contracts/car'
    # 批量新增的多条合同共用一份文件，删文件要先确认没人再用
    DELETE_FILE_ON_DESTROY = False


@extend_schema(tags=['合同'])
class BikeContractViewSet(BaseContractViewSet):
    """单车合同 API"""
    queryset = BikeContract.objects.select_related('project')
    serializer_class = BikeContractSerializer
    LOG_TABLE_NAME = 'bike_contracts'
    PERM_MODULE = 'bike_contracts'
    FILE_SUB_DIR = 'contracts/bike'
    DELETE_FILE_ON_DESTROY = False
