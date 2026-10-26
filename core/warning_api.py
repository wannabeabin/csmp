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
        has_car = rbac.has_action(request.user, 'car_contracts', 'view')
        car_qs = CarContract.objects.none()
        if has_car:
            car_qs = scope_queryset(
                CarContract.objects.select_related('project').filter(
                    end_date__gte=today,
                    end_date__lte=end_date,
                    status='进行中',
                ).order_by('end_date'),
                request.user, 'car_contracts', 'view',
            )

        # 单车合同：同汽车，无权限则不查询
        has_bike = rbac.has_action(request.user, 'bike_contracts', 'view')
        bike_qs = BikeContract.objects.none()
        if has_bike:
            bike_qs = scope_queryset(
                BikeContract.objects.select_related('project').filter(
                    end_date__gte=today,
                    end_date__lte=end_date,
                    status='进行中',
                ).order_by('end_date'),
                request.user, 'bike_contracts', 'view',
            )

        # 预警名单可能很长（一次到期几十上百个小区），分页在数据库侧完成：
        # 先算出需要覆盖的条数，两侧各取前 N 条再合并，避免把全量合同
        # 加载进内存后才切片 —— 那样 page_size 并不能降低查询开销。
        try:
            page = int(request.query_params.get('page', 1))
            page_size = int(request.query_params.get('page_size', 50))
        except (ValueError, TypeError):
            page, page_size = 1, 50
        page = max(page, 1)
        page_size = min(max(page_size, 1), 200)

        car_count = car_qs.count() if has_car else 0
        bike_count = bike_qs.count() if has_bike else 0
        total = car_count + bike_count

        start = (page - 1) * page_size
        end = start + page_size
        # 合并排序后前 end 条，每侧最多贡献 end 条 —— 取这么多就够覆盖本页
        limit = min(end, total)

        def serialize(queryset, vehicle_type, label):
            rows = []
            for c in queryset[:limit]:
                rows.append({
                    'id': c.id,
                    'vehicle_type': vehicle_type,
                    'vehicle_type_label': label,
                    'project_name': c.project_name,
                    'contract_code': c.contract_code,
                    'contract_name': c.contract_name,
                    'contract_type': c.contract_type,
                    'end_date': c.end_date,
                    'days_left': (c.end_date - today).days,
                    'status': c.status,
                    'party_b': c.party_b,
                })
            return rows

        all_list = serialize(car_qs, 'car', '汽车') + serialize(bike_qs, 'bike', '单车')
        # 按剩余天数升序排列
        all_list.sort(key=lambda x: x['days_left'])

        return Response({
            'warning_days': days,
            'total_count': total,
            'car_count': car_count,
            'bike_count': bike_count,
            'page': page,
            'page_size': page_size,
            'list': all_list[start:end],
        })
