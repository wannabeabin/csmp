"""费用类型字典 API

结算表通过外键引用本表，可选值由本模块维护：新增、改名、排序、停用。
改名后历史单据自动跟随（结算表只存 id）；停用只是不再出现在新建下拉里，
历史单据仍可查看与编辑。
"""
from rest_framework import serializers, status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import (
    BikeProjectInvestment,
    BikeSettlement,
    CarProjectInvestment,
    CarSettlement,
    OperationLog,
    SettlementFeeType,
)
from .permissions import HasActionPermission


class SettlementFeeTypeSerializer(serializers.ModelSerializer):
    used_count = serializers.SerializerMethodField()

    class Meta:
        model = SettlementFeeType
        fields = [
            'id', 'name', 'scope', 'sort_order', 'is_active', 'remark',
            'used_count', 'created_at', 'updated_at',
        ]
        read_only_fields = ['created_at', 'updated_at', 'used_count']
        extra_kwargs = {
            'name': {
                'error_messages': {
                    'blank': '名称不能为空',
                    'required': '请输入名称',
                },
            },
        }

    def get_used_count(self, obj) -> int:
        """已被多少条结算记录使用，用于提示「不能直接删」"""
        return _used_count(obj)

    def validate_name(self, value):
        return (value or '').strip()

    def validate(self, attrs):
        """名称在「适用范围内」唯一：结算和投入各可以有一个「其他」"""
        name = attrs.get('name', getattr(self.instance, 'name', ''))
        scope = attrs.get('scope', getattr(self.instance, 'scope', 'settlement'))
        queryset = SettlementFeeType.objects.filter(name=name, scope=scope)
        if self.instance is not None:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            label = dict(SettlementFeeType.SCOPE_CHOICES).get(scope, scope)
            raise serializers.ValidationError(
                {'name': f'「{label}」范围内已存在同名类型'}
            )
        if (
            self.instance is not None
            and 'scope' in attrs
            and attrs['scope'] != self.instance.scope
        ):
            raise serializers.ValidationError(
                {'scope': '适用范围创建后不可修改；如需调整请新建一条'}
            )
        return attrs


def _used_count(fee_type):
    """被结算或投入引用的总次数，停用/删除前提示用"""
    return (
        CarSettlement.objects.filter(fee_type=fee_type).count()
        + BikeSettlement.objects.filter(fee_type=fee_type).count()
        + CarProjectInvestment.objects.filter(investment_type=fee_type).count()
        + BikeProjectInvestment.objects.filter(investment_type=fee_type).count()
    )


class SettlementFeeTypeViewSet(viewsets.ModelViewSet):
    """费用类型的增删改查"""

    permission_classes = [IsAuthenticated, HasActionPermission]
    PERM_MODULE = 'settings'
    queryset = SettlementFeeType.objects.all()
    serializer_class = SettlementFeeTypeSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        scope = self.request.query_params.get('scope')
        if scope in ('settlement', 'investment'):
            queryset = queryset.filter(scope=scope)
        active = self.request.query_params.get('active')
        if active in ('1', 'true', 'True'):
            queryset = queryset.filter(is_active=True)
        return queryset

    def perform_create(self, serializer):
        instance = serializer.save()
        OperationLog.log(
            self.request, 'create', 'settlement_fee_types',
            instance.id, instance.name, {'sort_order': instance.sort_order},
        )

    def perform_update(self, serializer):
        old_name = serializer.instance.name
        old_active = serializer.instance.is_active
        instance = serializer.save()
        changes = {}
        if old_name != instance.name:
            changes['name'] = {'old': old_name, 'new': instance.name}
        if old_active != instance.is_active:
            changes['is_active'] = {'old': old_active, 'new': instance.is_active}
        OperationLog.log(
            self.request, 'update', 'settlement_fee_types',
            instance.id, instance.name,
            changes or {'sort_order': instance.sort_order},
        )

    def destroy(self, request, *args, **kwargs):
        """已被结算引用时只能停用，不能删除

        外键是 PROTECT，硬删会直接抛 ProtectedError；这里先给出可读提示。
        """
        instance = self.get_object()
        used = _used_count(instance)
        if used:
            return Response(
                {'error': f'该类型已被 {used} 条结算记录使用，请改为停用'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        OperationLog.log(
            request, 'delete', 'settlement_fee_types', instance.id, instance.name,
        )
        return super().destroy(request, *args, **kwargs)
