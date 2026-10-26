"""类型字典 API

结算费用、投入类型、项目文件性质、杂项备查类型共用这一张表，可选值由
本模块维护：新增、改名、排序、停用。业务表通过外键引用，只存 id 不存
名称，改名后历史单据自动跟随；停用只是不再出现在新建下拉里，历史单据
仍可查看与编辑。
"""
from django.db.models.deletion import ProtectedError
from rest_framework import serializers, status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import (
    BikeProjectFile,
    BikeProjectInvestment,
    BikeSettlement,
    BusinessType,
    CarProjectFile,
    CarProjectInvestment,
    CarSettlement,
    MiscRecord,
    OperationLog,
)
from .permissions import HasActionPermission


class BusinessTypeSerializer(serializers.ModelSerializer):
    used_count = serializers.SerializerMethodField()

    class Meta:
        model = BusinessType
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
        """已被多少条业务记录使用，用于提示「不能直接删」"""
        # 列表接口已用子查询批量标注，避免每条类型各打 7 次 COUNT
        annotated = getattr(obj, 'used_total', None)
        if annotated is not None:
            return annotated
        return _used_count(obj)

    def validate_name(self, value):
        return (value or '').strip()

    def validate(self, attrs):
        """名称在「适用范围内」唯一：结算和投入各可以有一个「其他」"""
        name = attrs.get('name', getattr(self.instance, 'name', ''))
        scope = attrs.get('scope', getattr(self.instance, 'scope', 'settlement'))
        queryset = BusinessType.objects.filter(name=name, scope=scope)
        if self.instance is not None:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            label = dict(BusinessType.SCOPE_CHOICES).get(scope, scope)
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


def _used_count(biz_type):
    """被各业务表引用的总次数，停用/删除前提示用"""
    return (
        CarSettlement.objects.filter(fee_type=biz_type).count()
        + BikeSettlement.objects.filter(fee_type=biz_type).count()
        + CarProjectInvestment.objects.filter(investment_type=biz_type).count()
        + BikeProjectInvestment.objects.filter(investment_type=biz_type).count()
        + CarProjectFile.objects.filter(file_type=biz_type).count()
        + BikeProjectFile.objects.filter(file_type=biz_type).count()
        + MiscRecord.objects.filter(record_type=biz_type).count()
    )


# (业务模型, 指向 BusinessType 的字段)
_TYPE_REFERENCES = [
    (CarSettlement, 'fee_type'),
    (BikeSettlement, 'fee_type'),
    (CarProjectInvestment, 'investment_type'),
    (BikeProjectInvestment, 'investment_type'),
    (CarProjectFile, 'file_type'),
    (BikeProjectFile, 'file_type'),
    (MiscRecord, 'record_type'),
]


def _with_used_count(queryset):
    """用相关子查询给列表批量标注引用次数

    列表一页可能几十条类型，逐条调用 ``_used_count`` 就是几十 × 7 次
    COUNT；这里每条类型只跑一次带子查询的 SELECT。
    """
    from django.db.models import Count, IntegerField, OuterRef, Subquery, Value
    from django.db.models.functions import Coalesce

    def count_for(model, field):
        return Coalesce(
            Subquery(
                model.objects.filter(**{field: OuterRef('pk')})
                .values(field)
                .annotate(total=Count('pk'))
                .values('total'),
                output_field=IntegerField(),
            ),
            Value(0),
        )

    total = count_for(*_TYPE_REFERENCES[0])
    for model, field in _TYPE_REFERENCES[1:]:
        total = total + count_for(model, field)
    return queryset.annotate(used_total=total)


class BusinessTypeViewSet(viewsets.ModelViewSet):
    """类型字典的增删改查"""

    permission_classes = [IsAuthenticated, HasActionPermission]
    PERM_MODULE = 'settings'
    queryset = BusinessType.objects.all()
    serializer_class = BusinessTypeSerializer

    def get_queryset(self):
        queryset = _with_used_count(super().get_queryset())
        scope = self.request.query_params.get('scope')
        if scope in dict(BusinessType.SCOPE_CHOICES):
            queryset = queryset.filter(scope=scope)
        active = self.request.query_params.get('active')
        if active in ('1', 'true', 'True'):
            queryset = queryset.filter(is_active=True)
        return queryset

    def perform_create(self, serializer):
        instance = serializer.save()
        OperationLog.log(
            self.request, 'create', 'business_types',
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
            self.request, 'update', 'business_types',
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
                {'error': f'该类型已被 {used} 条记录使用，请改为停用'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # 统计与删除之间仍可能插入新引用（并发写入），PROTECT 会抛异常。
        # 不捕获就是 500，这里按同样的口径返回可读的 400。
        try:
            response = super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response(
                {'error': '该类型已被业务记录使用，请改为停用'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # 删除成功后再记日志：删除失败时日志不能写成「已删除」
        OperationLog.log(
            request, 'delete', 'business_types', instance.id, instance.name,
        )
        return response
