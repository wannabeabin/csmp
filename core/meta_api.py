"""
系统选项字典 API

把后端模型里定义的选项（如结算费用类型）暴露给前端，
使前端下拉框的数据来源唯一，避免前后端各写一份导致不一致。
"""
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from .models import BaseSettlement


class SettlementFeeTypeOptionsView(APIView):
    """结算费用类型选项 —— 数据源为 BaseSettlement.FEE_TYPE_CHOICES"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({
            'fee_types': [value for value, _label in BaseSettlement.FEE_TYPE_CHOICES],
        })