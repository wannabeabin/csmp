"""费用类型字典 API

结算表的 `fee_type` 按名称存储，可选值由本模块维护：
新增类型、调整排序、停用（不再出现在下拉里，历史单据仍可查看）。
名称创建后不允许修改 —— 改名会让历史单据的类型对不上。
"""
from rest_framework import serializers, status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import BikeSettlement, CarSettlement, OperationLog, SettlementFeeType
from .permissions import HasActionPermission


class SettlementFeeTypeSerializer(serializers.ModelSerializer):
    used_count = serializers.SerializerMethodField()

    class Meta:
        model = SettlementFeeType
        fields = [
            'id', 'name', 'sort_order', 'is_active', 'remark',
            'used_count', 'created_at', 'updated_at',
        ]
        read_only_fields = ['created_at', 'updated_at', 'used_count']

    def get_used_count(self, obj) -> int:
        """已被多少条结算记录使用，用于提示「不能直接删」"""
        return (
            CarSettlement.objects.filter(fee_type=obj.name).count()
            + BikeSettlement.objects.filter(fee_type=obj.name).count()
        )

    def validate_name(self, value):
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError('名称不能为空')
        if self.instance is not None and self.instance.name != value:
            raise serializers.ValidationError(
                '费用类型名称创建后不可修改；如需调整，请停用后新增一个'
            )
        return value


class SettlementFeeTypeViewSet(viewsets.ModelViewSet):
    """费用类型的增删改查"""

    permission_classes = [IsAuthenticated, HasActionPermission]
    PERM_MODULE = 'settings'
    queryset = SettlementFeeType.objects.all()
    serializer_class = SettlementFeeTypeSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        active = self.request.query_params.get('active')
        if active in ('1', 'true', 'True'):
            queryset = queryset.filter(is_active=True)
        return queryset

    def _used_count(self, name):
        return (
            CarSettlement.objects.filter(fee_type=name).count()
            + BikeSettlement.objects.filter(fee_type=name).count()
        )

    def perform_create(self, serializer):
        instance = serializer.save()
        OperationLog.log(
            self.request, 'create', 'settlement_fee_types',
            instance.id, instance.name, {'sort_order': instance.sort_order},
        )

    def perform_update(self, serializer):
        instance = serializer.save()
        OperationLog.log(
            self.request, 'update', 'settlement_fee_types',
            instance.id, instance.name,
            {'is_active': instance.is_active, 'sort_order': instance.sort_order},
        )

    def destroy(self, request, *args, **kwargs):
        """已被结算引用时只能停用，不能删除

        物理删除会让历史单据的 fee_type 变成字典里的孤儿值，
        下拉、筛选、统计都会出现「查得到但解释不了」的项。
        """
        instance = self.get_object()
        used = self._used_count(instance.name)
        if used:
            return Response(
                {'error': f'该类型已被 {used} 条结算记录使用，请改为停用'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        OperationLog.log(
            request, 'delete', 'settlement_fee_types', instance.id, instance.name,
        )
        return super().destroy(request, *args, **kwargs)
