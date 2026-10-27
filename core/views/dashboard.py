"""首页看板视图"""

import hashlib
import json

from django.core.cache import cache
from django.db.models import Q, Sum
from django.utils import timezone
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ..models import BikeContract, BikeSettlement, CarContract, CarSettlement
from ..permissions import HasModelPermission


# ============================================================
# 首页看板 API
# ============================================================

def _contract_stats(queryset):
    """按合同编号去重统计总数、进行中数量与状态分布

    一份合同可能关联多个小区（每个小区一条记录），顶部「合同数」按
    编号去重；状态分布也必须按编号归类，否则同一编号在不同小区状态
    不一致时会被重复计入多个状态，分布之和大于合同总数。

    同一编号出现多个状态时按「进行中优先」归类，与 active_contracts
    的口径保持一致。
    """
    status_by_code = {}
    for code, status in queryset.values_list('contract_code', 'status'):
        if code not in status_by_code or status == '进行中':
            status_by_code[code] = status

    counts = {}
    for status in status_by_code.values():
        counts[status] = counts.get(status, 0) + 1

    breakdown = [
        {'status': status, 'count': count}
        for status, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]
    return breakdown, counts.get('进行中', 0), len(status_by_code)


@extend_schema(tags=['看板'])
class DashboardViewSet(viewsets.ViewSet):
    """首页看板统计数据"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    PERM_MODULE = 'dashboard'

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def list(self, request):
        """看板数据：聚合查询较重，缓存 60 秒；带 refresh=1 可强制刷新

        缓存键带上用户 ID 与权限矩阵指纹：不同数据范围的用户看到的是
        不同的数字，共用同一个键会把 A 的统计结果返回给 B；只带用户 ID
        时，权限被收回后最长 60 秒内仍会返回旧口径。
        """
        from .. import rbac

        matrix = rbac.permission_matrix(request.user)
        signature = hashlib.md5(
            json.dumps(matrix, sort_keys=True).encode('utf-8')
        ).hexdigest()[:12]
        cache_key = f'dashboard:v2:u{request.user.id}:{signature}'
        if request.query_params.get('refresh') == '1':
            cache.delete(cache_key)

        payload = cache.get(cache_key)
        if payload is None:
            payload = self._build_payload()
            cache.set(cache_key, payload, 60)
        return Response(payload)

    def _build_payload(self):
        from .. import rbac
        from ..scoping import scope_queryset, visible_ids_by_module

        # 必须用本地日期：timezone.now() 是 UTC，北京时间每月 1 号 0-8 点
        # 取到的还是上月最后一天，「本月已付」会整段错到上个月
        today = timezone.localdate()
        first_day_of_month = today.replace(day=1)

        # 两层过滤缺一不可：
        # 1. 看板自己的范围决定能看哪些项目，None 表示该业务线不限制；
        # 2. 业务模块的 view 权限决定这些数据能不能出现在看板上。
        # 只做第 1 层的话，仅授 dashboard.view 的人也能看到合同数、
        # 结算金额与费用分布 —— 等于绕过了业务模块的权限。
        user = self.request.user
        car_ids, bike_ids = visible_ids_by_module(user, 'dashboard')

        def visible(queryset, module, project_ids):
            if not rbac.has_action(user, module, 'view'):
                return queryset.none()
            queryset = scope_queryset(queryset, user, module, 'view')
            if project_ids is not None:
                queryset = queryset.filter(project_id__in=project_ids)
            return queryset

        car_contract_qs = visible(CarContract.objects, 'car_contracts', car_ids)
        bike_contract_qs = visible(BikeContract.objects, 'bike_contracts', bike_ids)
        car_settlement_qs = visible(CarSettlement.objects, 'car_settlements', car_ids)
        bike_settlement_qs = visible(BikeSettlement.objects, 'bike_settlements', bike_ids)

        # 本月已付（按付款日期）
        car_paid_this_month = car_settlement_qs.filter(
            paid_date__gte=first_day_of_month,
            paid_date__lte=today,
            is_paid=True,
        ).aggregate(total=Sum('amount'))['total'] or 0
        bike_paid_this_month = bike_settlement_qs.filter(
            paid_date__gte=first_day_of_month,
            paid_date__lte=today,
            is_paid=True,
        ).aggregate(total=Sum('amount'))['total'] or 0

        # —— 汽车合同统计 ——
        car_status_breakdown, car_active, car_total = _contract_stats(car_contract_qs)
        car_devices = car_contract_qs.filter(
            status='进行中'
        ).aggregate(total=Sum('device_count'))['total'] or 0

        # —— 单车合同统计 ——
        bike_status_breakdown, bike_active, bike_total = _contract_stats(bike_contract_qs)
        bike_devices = bike_contract_qs.filter(
            status='进行中'
        ).aggregate(total=Sum('device_count'))['total'] or 0

        # —— 汽车结算统计 ——
        car_agg = car_settlement_qs.aggregate(
            total_amount=Sum('amount'),
            unpaid_amount=Sum('amount', filter=Q(is_paid=False)),
            paid_amount=Sum('amount', filter=Q(is_paid=True)),
        )
        car_settlements = {k: (v or 0) for k, v in car_agg.items()}

        # —— 单车结算统计 ——
        bike_agg = bike_settlement_qs.aggregate(
            total_amount=Sum('amount'),
            unpaid_amount=Sum('amount', filter=Q(is_paid=False)),
            paid_amount=Sum('amount', filter=Q(is_paid=True)),
        )
        bike_settlements = {k: (v or 0) for k, v in bike_agg.items()}

        # —— 汽车费用类型分布 ——
        # 输出键仍是 fee_type（值为类型名称），前端图表无需改动
        car_fee_breakdown = [
            {'fee_type': row['fee_type__name'], 'amount': row['amount'] or 0}
            for row in car_settlement_qs.values('fee_type__name')
            .annotate(amount=Sum('amount'))
            .order_by('-amount')
        ]

        # —— 单车费用类型分布 ——
        bike_fee_breakdown = [
            {'fee_type': row['fee_type__name'], 'amount': row['amount'] or 0}
            for row in bike_settlement_qs.values('fee_type__name')
            .annotate(amount=Sum('amount'))
            .order_by('-amount')
        ]

        # —— 合同状态分布 ——
        # 已在 _contract_stats 中按合同编号去重，口径与顶部「合同数」一致

        return {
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
                    'paid_this_month': car_paid_this_month,
                },
                'bike': {
                    'total_amount': bike_settlements['total_amount'] or 0,
                    'paid_amount': bike_settlements['paid_amount'] or 0,
                    'unpaid_amount': bike_settlements['unpaid_amount'] or 0,
                    'paid_this_month': bike_paid_this_month,
                },
                'combined': {
                    'total_amount': (car_settlements['total_amount'] or 0) + (bike_settlements['total_amount'] or 0),
                    'paid_amount': (car_settlements['paid_amount'] or 0) + (bike_settlements['paid_amount'] or 0),
                    'unpaid_amount': (car_settlements['unpaid_amount'] or 0) + (bike_settlements['unpaid_amount'] or 0),
                    'paid_this_month': car_paid_this_month + bike_paid_this_month,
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
        }
