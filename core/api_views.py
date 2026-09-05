from django.db.models import Sum, Count, Q
from django.utils import timezone
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser, AllowAny
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter

from .models import (
    CarContract,
    BikeContract,
    CarSettlement,
    BikeSettlement,
    ProjectDocumentMain,
    ProjectDocumentLink,
    MiscellaneousRecord,
)
from .serializers import (
    CarContractSerializer,
    BikeContractSerializer,
    CarSettlementSerializer,
    BikeSettlementSerializer,
    ProjectDocumentMainSerializer,
    MiscellaneousRecordSerializer,
    ContractBatchCreateSerializer,
    ContractBatchUpdateSerializer,
)


# ============================================================
# 合同 ViewSet 基类
# ============================================================

class BaseContractViewSet(viewsets.ModelViewSet):
    """合同管理通用 ViewSet"""
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['status', 'contract_type', 'province', 'city', 'deposit_status']
    search_fields = ['contract_code', 'contract_name', 'project_name', 'party_b', 'salesman']
    ordering_fields = ['sign_date', 'end_date', 'created_at', 'device_count']

    def _get_contract_fields(self, validated_data):
        """从批量创建请求中提取合同字段（去掉 project_names）"""
        exclude_fields = {'project_names'}
        return {k: v for k, v in validated_data.items() if k not in exclude_fields}

    @action(detail=False, methods=['post'], url_path='batch-create')
    def batch_create(self, request):
        """
        批量新增合同 — 一份合同信息 + 多个小区名称
        自动生成多条记录，每条的小区不同，其他字段相同
        """
        serializer = ContractBatchCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        project_names = serializer.validated_data.pop('project_names')
        contract_data = serializer.validated_data
        model_class = self.get_queryset().model

        created = []
        for project_name in project_names:
            contract_data['project_name'] = project_name
            obj = model_class.objects.create(**contract_data)
            created.append(obj.id)

        return Response(
            {
                'message': f'成功创建 {len(created)} 条合同记录',
                'created_ids': created,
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
        update_data = serializer.validated_data['data']
        record_id = serializer.validated_data.get('id')
        model_class = self.get_queryset().model

        if update_all:
            queryset = model_class.objects.filter(contract_code=contract_code)
            count = queryset.update(**update_data)
            return Response(
                {
                    'message': f'已更新 {count} 条合同记录（contract_code={contract_code}）',
                    'updated_count': count,
                }
            )
        else:
            if not record_id:
                return Response(
                    {'error': '单条更新时必须提供 id'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                obj = model_class.objects.get(id=record_id, contract_code=contract_code)
            except model_class.DoesNotExist:
                return Response(
                    {'error': '记录不存在'},
                    status=status.HTTP_404_NOT_FOUND,
                )
            for key, value in update_data.items():
                setattr(obj, key, value)
            obj.save()
            return Response(
                {
                    'message': '已更新 1 条合同记录',
                    'updated_count': 1,
                    'id': obj.id,
                }
            )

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
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)


class CarContractViewSet(BaseContractViewSet):
    """汽车合同 API"""
    queryset = CarContract.objects.all()
    serializer_class = CarContractSerializer


class BikeContractViewSet(BaseContractViewSet):
    """单车合同 API"""
    queryset = BikeContract.objects.all()
    serializer_class = BikeContractSerializer


# ============================================================
# 结算 ViewSet 基类
# ============================================================

class BaseSettlementViewSet(viewsets.ModelViewSet):
    """结算管理通用 ViewSet"""
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['fee_type', 'is_paid', 'project_name', 'contract_id']
    search_fields = ['project_name', 'remark']
    ordering_fields = ['period_start', 'period_end', 'amount', 'created_at']

    def perform_create(self, serializer):
        """创建时自动记录录入人"""
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        """更新时不修改录入人"""
        serializer.save()


class CarSettlementViewSet(BaseSettlementViewSet):
    """汽车结算 API"""
    queryset = CarSettlement.objects.all()
    serializer_class = CarSettlementSerializer


class BikeSettlementViewSet(BaseSettlementViewSet):
    """单车结算 API"""
    queryset = BikeSettlement.objects.all()
    serializer_class = BikeSettlementSerializer


# ============================================================
# 项目文件 ViewSet
# ============================================================

class ProjectDocumentViewSet(viewsets.ModelViewSet):
    """项目关联文件 API"""
    queryset = ProjectDocumentMain.objects.all()
    serializer_class = ProjectDocumentMainSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['document_type']
    search_fields = ['document_name', 'document_no', 'quick_code', 'issuing_authority']
    ordering_fields = ['sign_date', 'created_at']

    @action(detail=False, methods=['get'], url_path='by-project')
    def by_project(self, request):
        """查询某个小区关联的所有文件"""
        project_name = request.query_params.get('project_name')
        if not project_name:
            return Response(
                {'error': '请提供 project_name 参数'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        document_ids = ProjectDocumentLink.objects.filter(
            project_name=project_name
        ).values_list('document_id', flat=True)
        queryset = self.get_queryset().filter(id__in=document_ids)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)


# ============================================================
# 杂项备查 ViewSet
# ============================================================

class MiscellaneousRecordViewSet(viewsets.ModelViewSet):
    """杂项备查 API"""
    queryset = MiscellaneousRecord.objects.all()
    serializer_class = MiscellaneousRecordSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['record_type']
    search_fields = ['title', 'record_no', 'quick_code', 'counterparty']
    ordering_fields = ['sign_date', 'created_at']


# ============================================================
# 首页看板 API
# ============================================================

class DashboardViewSet(viewsets.ViewSet):
    """首页看板统计数据"""

    def list(self, request):
        today = timezone.now().date()
        first_day_of_month = today.replace(day=1)

        # —— 汽车合同统计 ——
        car_total = CarContract.objects.values('contract_code').distinct().count()
        car_active = CarContract.objects.filter(
            status__in=['进行中', '运营中']
        ).values('contract_code').distinct().count()
        car_devices = CarContract.objects.filter(
            status__in=['进行中', '运营中']
        ).aggregate(total=Sum('device_count'))['total'] or 0

        # —— 单车合同统计 ——
        bike_total = BikeContract.objects.values('contract_code').distinct().count()
        bike_active = BikeContract.objects.filter(
            status__in=['进行中', '运营中']
        ).values('contract_code').distinct().count()
        bike_devices = BikeContract.objects.filter(
            status__in=['进行中', '运营中']
        ).aggregate(total=Sum('device_count'))['total'] or 0

        # —— 汽车结算统计 ——
        car_agg = CarSettlement.objects.aggregate(
            total_amount=Sum('amount'),
            unpaid_amount=Sum('amount', filter=Q(is_paid=False)),
            paid_amount=Sum('amount', filter=Q(is_paid=True)),
        )
        car_settlements = {k: (v or 0) for k, v in car_agg.items()}

        car_payable_this_month = CarSettlement.objects.filter(
            period_end__gte=first_day_of_month, is_paid=False
        ).aggregate(total=Sum('amount'))['total'] or 0
        car_overdue = CarSettlement.objects.filter(
            period_end__lt=today, is_paid=False
        ).aggregate(total=Sum('amount'))['total'] or 0

        # —— 单车结算统计 ——
        bike_agg = BikeSettlement.objects.aggregate(
            total_amount=Sum('amount'),
            unpaid_amount=Sum('amount', filter=Q(is_paid=False)),
            paid_amount=Sum('amount', filter=Q(is_paid=True)),
        )
        bike_settlements = {k: (v or 0) for k, v in bike_agg.items()}

        bike_payable_this_month = BikeSettlement.objects.filter(
            period_end__gte=first_day_of_month, is_paid=False
        ).aggregate(total=Sum('amount'))['total'] or 0
        bike_overdue = BikeSettlement.objects.filter(
            period_end__lt=today, is_paid=False
        ).aggregate(total=Sum('amount'))['total'] or 0

        # —— 汽车费用类型分布 ——
        car_fee_breakdown = list(
            CarSettlement.objects.values('fee_type')
            .annotate(amount=Sum('amount'))
            .order_by('-amount')
        )

        # —— 单车费用类型分布 ——
        bike_fee_breakdown = list(
            BikeSettlement.objects.values('fee_type')
            .annotate(amount=Sum('amount'))
            .order_by('-amount')
        )

        # —— 汽车合同状态分布 ——
        car_status_breakdown = list(
            CarContract.objects.values('status')
            .annotate(count=Count('id'))
            .order_by('-count')
        )

        # —— 单车合同状态分布 ——
        bike_status_breakdown = list(
            BikeContract.objects.values('status')
            .annotate(count=Count('id'))
            .order_by('-count')
        )

        return Response({
            'overview': {
                'car': {
                    'total_contracts': car_total,
                    'active_contracts': car_active,
                    'total_devices': car_devices,
                },
                'bike': {
                    'total_contracts': bike_total,
                    'active_contracts': bike_active,
                    'total_devices': bike_devices,
                },
                'combined': {
                    'total_contracts': car_total + bike_total,
                    'active_contracts': car_active + bike_active,
                    'total_devices': car_devices + bike_devices,
                },
            },
            'settlements': {
                'car': {
                    'total_amount': car_settlements['total_amount'] or 0,
                    'paid_amount': car_settlements['paid_amount'] or 0,
                    'unpaid_amount': car_settlements['unpaid_amount'] or 0,
                    'payable_this_month': car_payable_this_month,
                    'overdue_amount': car_overdue,
                },
                'bike': {
                    'total_amount': bike_settlements['total_amount'] or 0,
                    'paid_amount': bike_settlements['paid_amount'] or 0,
                    'unpaid_amount': bike_settlements['unpaid_amount'] or 0,
                    'payable_this_month': bike_payable_this_month,
                    'overdue_amount': bike_overdue,
                },
                'combined': {
                    'total_amount': (car_settlements['total_amount'] or 0) + (bike_settlements['total_amount'] or 0),
                    'paid_amount': (car_settlements['paid_amount'] or 0) + (bike_settlements['paid_amount'] or 0),
                    'unpaid_amount': (car_settlements['unpaid_amount'] or 0) + (bike_settlements['unpaid_amount'] or 0),
                    'payable_this_month': car_payable_this_month + bike_payable_this_month,
                    'overdue_amount': car_overdue + bike_overdue,
                },
            },
            'fee_breakdown': {
                'car': car_fee_breakdown,
                'bike': bike_fee_breakdown,
            },
            'status_breakdown': {
                'car': car_status_breakdown,
                'bike': bike_status_breakdown,
            },
        })
