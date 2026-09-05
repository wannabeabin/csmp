from rest_framework import serializers
from .models import (
    CarContract,
    BikeContract,
    CarSettlement,
    BikeSettlement,
    ProjectDocumentMain,
    ProjectDocumentLink,
    MiscellaneousRecord,
)


# ============================================================
# 合同 Serializers
# ============================================================

class BaseContractSerializer(serializers.ModelSerializer):
    class Meta:
        abstract = True
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']


class CarContractSerializer(BaseContractSerializer):
    class Meta(BaseContractSerializer.Meta):
        model = CarContract


class BikeContractSerializer(BaseContractSerializer):
    class Meta(BaseContractSerializer.Meta):
        model = BikeContract


class ContractBatchCreateSerializer(serializers.Serializer):
    """批量新增合同 — 一份合同 + 多个小区"""
    project_names = serializers.ListField(
        child=serializers.CharField(max_length=100),
        help_text='小区名称列表',
    )

    # 合同字段（与 BaseContract 一致，但不含 project_name）
    project_id = serializers.CharField(max_length=50, required=False, allow_null=True)
    province = serializers.CharField(max_length=30, required=False, allow_null=True)
    city = serializers.CharField(max_length=30, required=False, allow_null=True)
    district = serializers.CharField(max_length=30, required=False, allow_null=True)
    address = serializers.CharField(max_length=200, required=False, allow_null=True)
    device_count = serializers.IntegerField(required=False, default=0)
    wechat_public = serializers.CharField(max_length=50, required=False, allow_null=True)

    party_a = serializers.CharField(max_length=100, required=False, allow_null=True)
    party_b = serializers.CharField(max_length=100, required=False, allow_null=True)
    party_c = serializers.CharField(max_length=100, required=False, allow_null=True)

    contract_code = serializers.CharField(max_length=50)
    contract_name = serializers.CharField(max_length=200, required=False, allow_null=True)
    contract_type = serializers.CharField(max_length=30, required=False, default='项目合同')
    status = serializers.CharField(max_length=20, required=False, default='待签约')

    sign_date = serializers.DateField(required=False, allow_null=True)
    start_date = serializers.DateField(required=False, allow_null=True)
    end_date = serializers.DateField(required=False, allow_null=True)

    electricity_standard = serializers.CharField(max_length=100, required=False, allow_null=True)
    site_standard = serializers.CharField(max_length=100, required=False, allow_null=True)
    service_standard = serializers.CharField(max_length=100, required=False, allow_null=True)
    settlement_standard = serializers.CharField(max_length=200, required=False, allow_null=True)

    share_mode = serializers.CharField(max_length=30, required=False, allow_null=True)
    share_form = serializers.CharField(max_length=20, required=False, allow_null=True)
    share_ratio = serializers.DecimalField(
        max_digits=8, decimal_places=4, required=False, default=0
    )

    deposit_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, default=0
    )
    deposit_status = serializers.CharField(max_length=20, required=False, default='未支付')
    deposit_paid_date = serializers.DateField(required=False, allow_null=True)
    deposit_return_date = serializers.DateField(required=False, allow_null=True)

    salesman = serializers.CharField(max_length=50, required=False, allow_null=True)
    history_contract = serializers.CharField(max_length=50, required=False, allow_null=True)
    remark = serializers.CharField(required=False, allow_null=True)


class ContractBatchUpdateSerializer(serializers.Serializer):
    """批量更新合同 — 按 contract_code 更新所有副本"""
    contract_code = serializers.CharField(max_length=50)
    update_all = serializers.BooleanField(
        default=True,
        help_text='true: 更新所有相同编号的副本; false: 仅更新单条（需传 id）',
    )
    id = serializers.IntegerField(required=False, allow_null=True)
    data = serializers.DictField()


# ============================================================
# 结算 Serializers
# ============================================================

class BaseSettlementSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        abstract = True
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at', 'created_by']

    def get_created_by_name(self, obj):
        if obj.created_by:
            profile = getattr(obj.created_by, 'profile', None)
            if profile and profile.real_name:
                return profile.real_name
            return obj.created_by.username
        return None


class CarSettlementSerializer(BaseSettlementSerializer):
    class Meta(BaseSettlementSerializer.Meta):
        model = CarSettlement


class BikeSettlementSerializer(BaseSettlementSerializer):
    class Meta(BaseSettlementSerializer.Meta):
        model = BikeSettlement


# ============================================================
# 项目文件 Serializers
# ============================================================

class ProjectDocumentLinkSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectDocumentLink
        fields = '__all__'
        read_only_fields = ['created_at']


class ProjectDocumentMainSerializer(serializers.ModelSerializer):
    project_links = ProjectDocumentLinkSerializer(many=True, read_only=True)

    class Meta:
        model = ProjectDocumentMain
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']


# ============================================================
# 杂项备查 Serializers
# ============================================================

class MiscellaneousRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = MiscellaneousRecord
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']
