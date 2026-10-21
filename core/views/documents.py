"""项目文件与杂项视图"""

from .common import (
    BikeProject,
    CarProject,
    DjangoFilterBackend,
    FileUploadDownloadMixin,
    HasModelPermission,
    IsAuthenticated,
    MiscellaneousRecord,
    MiscellaneousRecordSerializer,
    OperationLogMixin,
    OrderingFilter,
    ProjectDocumentLink,
    ProjectDocumentMain,
    ProjectDocumentMainSerializer,
    Response,
    ScopedQuerysetMixin,
    SearchFilter,
    action,
    extend_schema,
    status,
    transaction,
    viewsets,
)


# ============================================================
# 项目文件 ViewSet
# ============================================================

@extend_schema(tags=['文件'])
class ProjectDocumentViewSet(OperationLogMixin, ScopedQuerysetMixin, FileUploadDownloadMixin, viewsets.ModelViewSet):
    """项目关联文件 API"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    PERM_MODULE = 'documents'
    queryset = ProjectDocumentMain.objects.prefetch_related('project_links')
    serializer_class = ProjectDocumentMainSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['document_type']
    search_fields = ['document_name', 'document_no', 'quick_code', 'issuing_authority']
    ordering_fields = ['sign_date', 'created_at']
    FILE_SUB_DIR = 'project_docs'
    LOG_TABLE_NAME = 'project_documents_main'
    LOG_DESC_FIELDS = ['document_name']

    EXPORT_COLUMNS = [
        ('document_name', '文件名称'),
        ('document_type', '文件性质'),
        ('document_no', '文件编号'),
        ('sign_date', '签署日期'),
        ('issuing_authority', '出具单位'),
        ('quick_code', '快速查询码'),
        ('remark', '备注'),
    ]
    EXPORT_FILENAME = '项目文件导出'

    # ---- 关联小区同步（一份文件可关联多个小区）----
    def _sync_project_links(self, instance, links):
        """同步「文件-项目」关联：先校验再重建，按（业务线, 小区ID）去重

        project_name 由项目表回填，避免文件里存的小区名与项目表长期不一致。
        项目不仅要存在，还必须在当前用户的数据范围内 —— 否则可以把文件
        「挂」到别人的项目下，对方的文件列表里就会凭空多出这条记录。
        """
        from rest_framework.exceptions import ValidationError as DRFValidationError

        from ..permissions import resolve_action
        from ..scoping import project_in_scope

        action = resolve_action(self.request, self)
        rows = []
        seen = set()
        for item in links or []:
            business_line = (item.get('business_line') or '').strip()
            project_id = str(item.get('project_id') or '').strip()
            if not business_line or not project_id:
                continue
            key = (business_line, project_id)
            if key in seen:
                continue
            project_model = CarProject if business_line == 'car' else BikeProject
            project = project_model.objects.filter(project_id=project_id).first()
            if not project:
                raise DRFValidationError(
                    {'error': f'项目「{project_id}」不存在，请先在项目表中创建'}
                )
            if not project_in_scope(self.request.user, self.PERM_MODULE, project_id, action):
                raise DRFValidationError(
                    {'error': f'项目「{project_id}」不在你的数据范围内'}
                )
            seen.add(key)
            rows.append(ProjectDocumentLink(
                document=instance,
                business_line=business_line,
                project_id=project_id,
                project_name=project.project_name,
            ))

        ProjectDocumentLink.objects.filter(document=instance).delete()
        if rows:
            ProjectDocumentLink.objects.bulk_create(rows)

    def perform_create(self, serializer):
        # 关联小区是写入端字段，不能落到 ProjectDocumentMain 上，需先取出
        links = serializer.validated_data.pop('project_links_input', None)
        with transaction.atomic():
            instance = serializer.save()
            if links is not None:
                self._sync_project_links(instance, links)
        self._log_create(instance)

    def perform_update(self, serializer):
        links = serializer.validated_data.pop('project_links_input', None)
        old_snapshot = self._snapshot(serializer.instance) if serializer.instance else None
        with transaction.atomic():
            instance = serializer.save()
            # 仅当请求显式带了该字段才同步，避免局部更新误清空关联
            if links is not None:
                self._sync_project_links(instance, links)
        self._log_update(instance, old_snapshot)

    def perform_destroy(self, instance):
        self._delete_stored_file(instance)
        super().perform_destroy(instance)

    @action(detail=False, methods=['get'], url_path='by-project')
    def by_project(self, request):
        """查询某个项目关联的所有文件

        主参数为 business_line + project_id；为兼容旧调用仍接受 project_name。
        """
        business_line = (request.query_params.get('business_line') or '').strip()
        project_id = (request.query_params.get('project_id') or '').strip()
        project_name = (request.query_params.get('project_name') or '').strip()

        links = ProjectDocumentLink.objects.all()
        if business_line and project_id:
            links = links.filter(business_line=business_line, project_id=project_id)
        elif project_name:
            links = links.filter(project_name=project_name)
        else:
            return Response(
                {'error': '请提供 business_line + project_id，或兼容参数 project_name'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        document_ids = links.values_list('document_id', flat=True)
        queryset = self.get_queryset().filter(id__in=document_ids)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)


# ============================================================
# 杂项备查 ViewSet
# ============================================================

@extend_schema(tags=['文件'])
class MiscellaneousRecordViewSet(OperationLogMixin, ScopedQuerysetMixin, FileUploadDownloadMixin, viewsets.ModelViewSet):
    """杂项备查 API"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    PERM_MODULE = 'misc'
    queryset = MiscellaneousRecord.objects.all()
    serializer_class = MiscellaneousRecordSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['record_type']
    search_fields = ['title', 'record_no', 'quick_code', 'counterparty']
    ordering_fields = ['sign_date', 'created_at']
    FILE_SUB_DIR = 'misc'
    LOG_TABLE_NAME = 'miscellaneous_records'
    LOG_DESC_FIELDS = ['title']

    def perform_destroy(self, instance):
        self._delete_stored_file(instance)
        super().perform_destroy(instance)

    EXPORT_COLUMNS = [
        ('title', '标题'),
        ('record_type', '记录类型'),
        ('record_no', '编号'),
        ('sign_date', '日期'),
        ('counterparty', '对方单位'),
        ('quick_code', '快速查询码'),
        ('remark', '备注'),
    ]
    EXPORT_FILENAME = '杂项备查导出'
