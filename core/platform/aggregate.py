"""列表聚合：给分页列表附上「筛选后全量」的金额合计

前端拿当前页数据相加，会把某一页的合计当成总额（翻页数字就变），
所以合计必须由后端对筛选后的整个查询集聚合。
"""

from __future__ import annotations

from django.db.models import Q, Sum
from rest_framework.response import Response


class AmountSummaryMixin:
    """在列表响应里附加 summary

    ``SUMMARY_AMOUNT_FIELD`` 是求和字段；``SUMMARY_PAID_FIELD`` 有值时
    额外给出已付/未付小计（结算、投入用）。
    """

    SUMMARY_AMOUNT_FIELD = 'amount'
    SUMMARY_PAID_FIELD = None

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            response = self.get_paginated_response(serializer.data)
        else:
            serializer = self.get_serializer(queryset, many=True)
            response = Response(serializer.data)

        field = self.SUMMARY_AMOUNT_FIELD
        aggregate_kwargs = {'total_amount': Sum(field)}
        if self.SUMMARY_PAID_FIELD:
            aggregate_kwargs['paid_amount'] = Sum(
                field, filter=Q(**{self.SUMMARY_PAID_FIELD: True}),
            )
            aggregate_kwargs['unpaid_amount'] = Sum(
                field, filter=Q(**{self.SUMMARY_PAID_FIELD: False}),
            )

        aggregate = queryset.aggregate(**aggregate_kwargs)
        summary = {'count': queryset.count()}
        summary.update({key: float(value or 0) for key, value in aggregate.items()})

        # 分页响应是 dict；未分页时是 list，此时不附加摘要，前端自行回退
        if isinstance(response.data, dict):
            response.data['summary'] = summary
        return response
