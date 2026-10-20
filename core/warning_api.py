"""
合同到期预警 API
"""
from drf_spectacular.utils import extend_schema, OpenApiTypes
from datetime import timedelta
from django.utils import timezone
from django.conf import settings
from django.db.models import Q
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from .models import CarContract, BikeContract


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
        today = timezone.now().date()
        end_date = today + timedelta(days=days)

        # 汽车合同 — 只看运营中的合同
        car_qs = CarContract.objects.select_related('project').filter(
            end_date__gte=today,
            end_date__lte=end_date,
            status='运营中',
        ).order_by('end_date')

        car_list = []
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

        # 单车合同
        bike_qs = BikeContract.objects.select_related('project').filter(
            end_date__gte=today,
            end_date__lte=end_date,
            status='运营中',
        ).order_by('end_date')

        bike_list = []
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

        return Response({
            'warning_days': days,
            'total_count': len(all_list),
            'car_count': len(car_list),
            'bike_count': len(bike_list),
            'list': all_list,
        })
