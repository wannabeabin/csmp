"""
合同到期预警 API
"""
from drf_spectacular.utils import extend_schema, OpenApiTypes
from datetime import timedelta
from django.utils import timezone
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from . import rbac
from .models import CarContract, BikeContract
from .scoping import scope_queryset


class ContractExpiryWarningView(APIView):
    """
    合同到期预警
    返回未来 N 天内到期的合同（汽车 + 单车）
    N 从 settings.CONTRACT_EXPIRE_WARNING_DAYS 读取，默认 60 天
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        try:
            days = int(request.query_params.get('days', settings.CONTRACT_EXPIRE_WARNING_DAYS))
        except (ValueError, TypeError):
            days = settings.CONTRACT_EXPIRE_WARNING_DAYS
        # 负数会让区间倒挂（返回空列表），过大则退化成全表扫描
        days = max(0, min(days, 3650))
        # 本地日期，避免北京时间凌晨按 UTC 算成前一天，到期天数整体偏一天
        today = timezone.localdate()
        end_date = today + timedelta(days=days)

        # 汽车合同：先看业务线权限，再按数据范围过滤
        # 预警列表含小区名、合同编号、乙方，口径必须与合同列表一致，
        # 否则会成为绕过权限的旁路。
        car_list = []
        if rbac.has_action(request.user, 'car_contracts', 'view'):
            car_qs = scope_queryset(
                CarContract.objects.select_related('project').filter(
                    end_date__gte=today,
                    end_date__lte=end_date,
                    status='进行中',
                ).order_by('end_date'),
                request.user, 'car_contracts', 'view',
            )
        else:
            car_qs = []

        for c in car_qs:
            days_left = (c.end_date - today).days
            car_list.append({
                'id': c.id,
                'vehicle_type': 'car',
                'vehicle_type_label': '汽车',
                'project_name': c.project_name,
                'contract_code': c.contract_code,
                'contract_name': c.contract_name,
                'contract_type': c.contract_type,
                'end_date': c.end_date,
                'days_left': days_left,
                'status': c.status,
                'party_b': c.party_b,
            })

        # 单车合同：同汽车，无权限则不查询
        bike_list = []
        if rbac.has_action(request.user, 'bike_contracts', 'view'):
            bike_qs = scope_queryset(
                BikeContract.objects.select_related('project').filter(
                    end_date__gte=today,
                    end_date__lte=end_date,
                    status='进行中',
                ).order_by('end_date'),
                request.user, 'bike_contracts', 'view',
            )
        else:
            bike_qs = []

        for c in bike_qs:
            days_left = (c.end_date - today).days
            bike_list.append({
                'id': c.id,
                'vehicle_type': 'bike',
                'vehicle_type_label': '单车',
                'project_name': c.project_name,
                'contract_code': c.contract_code,
                'contract_name': c.contract_name,
                'contract_type': c.contract_type,
                'end_date': c.end_date,
                'days_left': days_left,
                'status': c.status,
                'party_b': c.party_b,
            })

        all_list = car_list + bike_list
        # 按剩余天数升序排列
        all_list.sort(key=lambda x: x['days_left'])

        # 预警名单可能很长（一次到期几十上百个小区），分页返回避免整包撑大响应
        try:
            page = int(request.query_params.get('page', 1))
            page_size = int(request.query_params.get('page_size', 50))
        except (ValueError, TypeError):
            page, page_size = 1, 50
        page = max(page, 1)
        page_size = min(max(page_size, 1), 200)

        total = len(all_list)
        start = (page - 1) * page_size

        return Response({
            'warning_days': days,
            'total_count': total,
            'car_count': len(car_list),
            'bike_count': len(bike_list),
            'page': page,
            'page_size': page_size,
            'list': all_list[start:start + page_size],
        })
