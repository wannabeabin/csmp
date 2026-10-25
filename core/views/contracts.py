"""合同视图"""

import posixpath

from django.core.exceptions import ValidationError as DjangoValidationError

from .common import (
    BikeContract,
    BikeContractSerializer,
    CarContract,
    CarContractSerializer,
    ContractBatchCreateSerializer,
    ContractBatchUpdateSerializer,
    DjangoFilterBackend,
    FileUploadDownloadMixin,
    FileResponse,
    FormParser,
    HasModelPermission,
    Http404,
    IsAuthenticated,
    MultiPartParser,
    OperationLog,
    OperationLogMixin,
    OrderingFilter,
    Response,
    ScopedQuerysetMixin,
    SearchFilter,
    _check_upload_ext,
    action,
    extend_schema,
    json,
    os,
    quote,
    settings,
    status,
    timezone,
    transaction,
    uuid,
    viewsets,
)


# ============================================================
# 合同 ViewSet 基类
# ============================================================



class BaseContractViewSet(FileUploadDownloadMixin, OperationLogMixin,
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

    # 批量更新不得触碰的字段：录入人与附件四件套都是系统维护的，
    # 允许写入等于绕过单条接口的只读限制、伪造审计信息。
    READ_ONLY_UPDATE_FIELDS = {
        'created_by', 'created_by_id',
        'file_name', 'file_path', 'file_size', 'file_uploaded_at',
    }

    @classmethod
    def _updatable_fields(cls, model_class):
        """可经 update() 直接写入的字段名集合

        排除主键、不可编辑字段、auto_now / auto_now_add 自动维护字段，
        以及录入人与附件。外键只放 attname（project_id），不放 project ——
        放主键名会绕过项目存在性、数据范围与撤场状态三项校验，
        一条 PUT 就能把合同挂到任意小区甚至已撤场小区下面。
        """
        names = set()
        for field in model_class._meta.concrete_fields:
            if field.primary_key or not field.editable:
                continue
            if getattr(field, 'auto_now', False) or getattr(field, 'auto_now_add', False):
                continue
            if field.name in cls.READ_ONLY_UPDATE_FIELDS:
                continue
            if field.is_relation and field.many_to_one:
                if field.attname in cls.READ_ONLY_UPDATE_FIELDS:
                    continue
                names.add(field.attname)
            else:
                names.add(field.name)
        return names

    @action(detail=False, methods=['post'], url_path='batch-create',
            parser_classes=[MultiPartParser, FormParser])
    def batch_create(self, request):
        """
        批量新增合同 — 一份合同信息 + 多个项目
        自动生成多条记录，每条关联的项目不同，其他字段相同
        支持同时上传合同文件，所有记录共享同一份文件
        """
        # project_ids 在 multipart 下是 JSON 字符串，先统一还原为列表
        project_ids = self._parse_project_ids(request.data.get('project_ids'))
        if not project_ids:
            return Response({'error': '请至少选择一个项目'},
                            status=status.HTTP_400_BAD_REQUEST)

        model_class = self.get_queryset().model

        # 收集合同字段（排除文件与 project_ids），跳过空值
        raw_data = {}
        for k, v in request.data.items():
            if k == 'file':
                continue
            if v in ('', 'null', None):
                continue
            raw_data[k] = v
        raw_data['project_ids'] = project_ids

        # 交给序列化器统一校验，未知字段直接拒绝（避免静默丢弃）
        serializer = ContractBatchCreateSerializer(data=raw_data)
        unknown = sorted(set(raw_data) - set(serializer.fields))
        if unknown:
            return Response(
                {'error': f'不支持的字段：{"、".join(unknown)}'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer.is_valid(raise_exception=True)
        contract_data = dict(serializer.validated_data)
        # 去重，避免同一个项目被重复生成多条合同
        project_ids = list(dict.fromkeys(contract_data.pop('project_ids')))

        # 强制从项目表选择：任一小区ID未登记则整批拒绝
        project_model = model_class._meta.get_field('project').related_model
        existing_ids = set(
            project_model.objects.filter(project_id__in=project_ids)
            .values_list('project_id', flat=True)
        )
        missing = [pid for pid in project_ids if pid not in existing_ids]
        if missing:
            return Response(
                {'error': f'以下项目不存在，请先在项目表中创建：{"、".join(missing)}'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 数据范围：不能借批量接口写入自己看不到的项目
        from ..scoping import project_in_scope
        module = getattr(self, 'PERM_MODULE', None)
        denied = [
            pid for pid in project_ids
            if not project_in_scope(request.user, module, pid, 'create')
        ]
        if denied:
            return Response(
                {'error': f'以下项目不在你的数据范围内：{"、".join(denied)}'},
                status=status.HTTP_403_FORBIDDEN,
            )

        # 已撤场项目不再接受新合同，与单条新增、导入保持同一口径
        archived = list(
            project_model.objects.filter(project_id__in=project_ids, status='已撤场')
            .values_list('project_name', flat=True)
        )
        if archived:
            return Response(
                {'error': f'以下项目已撤场，不能新增合同：{"、".join(archived)}'},
                status=status.HTTP_400_BAD_REQUEST,
            )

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
                    model_class.objects.create(
                        project_id=project_id, **contract_data, **file_info,
                    )
                    for project_id in project_ids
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
        """
        serializer = ContractBatchUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        contract_code = serializer.validated_data['contract_code']
        update_all = serializer.validated_data['update_all']
        update_data = dict(serializer.validated_data['data'])
        record_id = serializer.validated_data.get('id')
        model_class = self.get_queryset().model

        if not update_data:
            return Response(
                {'error': '没有需要更新的字段'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 字段白名单：防止非法字段名直接触发 FieldError 500
        allowed = self._updatable_fields(model_class)
        invalid = sorted(set(update_data) - allowed)
        if invalid:
            return Response(
                {'error': f'不支持的字段：{"、".join(invalid)}'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 逐字段走模型转换，把类型/格式错误转成 400 而不是落到数据库层
        attname_fields = {
            f.attname: f for f in model_class._meta.concrete_fields
            if f.is_relation and f.many_to_one
        }
        cleaned = {}
        field_errors = {}
        for name, value in update_data.items():
            try:
                # project_id 这类外键 attname 取不到 get_field，需要按外键字段转换
                field = attname_fields.get(name) or model_class._meta.get_field(name)
                converted = field.to_python(value)
                # update() 不触发数据库约束前的模型校验，也不检查 null/blank：
                # JSON null 落到非空列会直接 IntegrityError 500，必须在这里拦
                if converted is None:
                    if not field.null:
                        raise ValueError('该字段不能为空')
                else:
                    if (isinstance(converted, str) and not converted.strip()
                            and not field.blank):
                        raise ValueError('该字段不能为空')
                    # 模型层校验器（min_value 等）在 update() 下同样不会执行
                    field.run_validators(converted)
                cleaned[name] = converted
            except DjangoValidationError as exc:
                field_errors[name] = '；'.join(exc.messages)
            except Exception as exc:
                field_errors[name] = str(exc)

        # 枚举值校验：queryset.update() 绕过模型层的 choices，
        # 不拦的话「进行中」这类废弃状态会被重新写进库里
        choices_map = {
            f.name: [choice[0] for choice in f.choices]
            for f in model_class._meta.concrete_fields
            if getattr(f, 'choices', None)
        }
        for name, value in cleaned.items():
            allowed_values = choices_map.get(name)
            if allowed_values and value not in (None, '') and value not in allowed_values:
                field_errors[name] = f'只能是：{"、".join(allowed_values)}'

        if field_errors:
            return Response(
                {'error': '字段值非法', 'detail': field_errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 批量改项目时校验目标项目存在且在数据范围内，避免写入悬空或越界的项目
        if 'project_id' in cleaned:
            project_model = model_class._meta.get_field('project').related_model
            project = project_model.objects.filter(
                project_id=cleaned['project_id'],
            ).first()
            if not project:
                return Response(
                    {'error': f'项目「{cleaned["project_id"]}」不存在，请先在项目表中创建'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            # 换项目等于往新项目新增一份合同，已撤场的一律拒绝；
            # 只拦「换到撤场项目」，历史合同留在原撤场项目下仍可编辑
            if project.status == '已撤场':
                return Response(
                    {'error': f'项目「{project.project_name}」已撤场，不能把合同改到该项目'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            from ..scoping import project_in_scope
            module = getattr(self, 'PERM_MODULE', None)
            if not project_in_scope(request.user, module, cleaned['project_id'], 'update'):
                return Response(
                    {'error': f'项目「{cleaned["project_id"]}」不在你的数据范围内'},
                    status=status.HTTP_403_FORBIDDEN,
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

        # 日期顺序：update() 绕过序列化器的 validate，必须自己比一次
        for obj in targets:
            start = cleaned.get('start_date', obj.start_date)
            end = cleaned.get('end_date', obj.end_date)
            if start and end and end < start:
                return Response(
                    {'error': f'合同「{obj.contract_code}」的结束日期不能早于开始日期'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # 项目已撤场是终态：批量也不能把合同改回「进行中」
        if cleaned.get('status') == '进行中':
            project_model = model_class._meta.get_field('project').related_model
            live_pids = {
                cleaned.get('project_id') or obj.project_id for obj in targets
                if cleaned.get('project_id') or obj.project_id
            }
            archived = list(
                project_model.objects
                .filter(project_id__in=live_pids, status='已撤场')
                .values_list('project_name', flat=True)
            )
            if archived:
                return Response(
                    {'error': f'项目已撤场，合同不能恢复为「进行中」：{"、".join(archived)}'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        old_snapshots = {obj.id: self._snapshot(obj) for obj in targets}

        # auto_now 不会被 update() 触发，必须显式写入 updated_at
        with transaction.atomic():
            updated = queryset.update(**cleaned, updated_at=timezone.now())

        # update() 绕过实例，需重新取库后再补写操作日志
        for obj in targets:
            obj.refresh_from_db()
            self._log_update(obj, old_snapshots.get(obj.id))

        return Response({
            'message': f'已更新 {updated} 条合同记录（contract_code={contract_code}）',
            'updated_count': updated,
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
