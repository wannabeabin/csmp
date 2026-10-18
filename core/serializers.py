from rest_framework import serializers
from .models import (
    CarProject,
    BikeProject,
    CarContract,
    BikeContract,
    CarSettlement,
    BikeSettlement,
    CarProjectInvestment,
    BikeProjectInvestment,
    ProjectDocumentMain,
    ProjectDocumentLink,
    MiscellaneousRecord,
    BusinessPartner,
    OperationLog,
)


# ============================================================
# 项目（小区）Serializers
# ============================================================

class BaseProjectSerializer(serializers.ModelSerializer):
    """项目主数据序列化器

    「标识」「合作模式」在库中用 NULL 表示未设置，对外统一输出「未设置」，
    提交「未设置」时还原为 NULL，保证数据库里不出现无意义的字符串。
    """

    UNSET_FIELDS = ('platform_tag', 'cooperation_mode')
    UNSET_LABEL = '未设置'

    class Meta:
        abstract = True
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        for field in self.UNSET_FIELDS:
            if not data.get(field):
                data[field] = self.UNSET_LABEL
        return data

    def to_internal_value(self, data):
        data = data.copy()
        for field in self.UNSET_FIELDS:
            if isinstance(data.get(field), str) and data[field].strip() == self.UNSET_LABEL:
                data[field] = None
        return super().to_internal_value(data)

    def validate(self, attrs):
        built = attrs.get('built_at', getattr(self.instance, 'built_at', None))
        end = attrs.get('end_at', getattr(self.instance, 'end_at', None))
        if built and end and end < built:
            raise serializers.ValidationError({'end_at': '撤场时间不能早于建站时间'})
        return attrs

    def validate_project_id(self, value):
        """小区ID 全局唯一，空串统一转 NULL（否则第二条空值会撞唯一约束）"""
        if value is None or not str(value).strip():
            return None
        value = str(value).strip()
        queryset = self.Meta.model.objects.filter(project_id=value)
        if self.instance is not None:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError('该小区ID已存在')
        return value


class CarProjectSerializer(BaseProjectSerializer):
    class Meta(BaseProjectSerializer.Meta):
        model = CarProject


class BikeProjectSerializer(BaseProjectSerializer):
    class Meta(BaseProjectSerializer.Meta):
        model = BikeProject


# ============================================================
# 合同 Serializers
# ============================================================

class BaseContractSerializer(serializers.ModelSerializer):
    """合同序列化器

    project_id 以平台小区ID字符串读写，指向项目表的外键；
    小区名称与省市区地址不再落库，由关联项目表只读带出。
    """

    project_id = serializers.CharField(max_length=50, allow_blank=False, allow_null=False)
    project_name = serializers.CharField(source='project.project_name', read_only=True)
    province = serializers.CharField(source='project.province', read_only=True)
    city = serializers.CharField(source='project.city', read_only=True)
    district = serializers.CharField(source='project.district', read_only=True)
    address = serializers.CharField(source='project.address', read_only=True)

    class Meta:
        abstract = True
        exclude = ['project']
        read_only_fields = ['created_at', 'updated_at', 'contract_file_path', 'contract_file_uploaded_at']

    def validate(self, attrs):
        start = attrs.get('start_date', getattr(self.instance, 'start_date', None))
        end = attrs.get('end_date', getattr(self.instance, 'end_date', None))
        if start and end and end < start:
            raise serializers.ValidationError({'end_date': '结束日期不能早于开始日期'})
        return attrs

    def validate_project_id(self, value):
        """强制从项目表选择：未登记的小区ID一律拒绝"""
        related_model = self.Meta.model._meta.get_field('project').related_model
        if not related_model.objects.filter(project_id=value).exists():
            raise serializers.ValidationError('项目不存在，请先在项目表中创建该项目')
        return value


class CarContractSerializer(BaseContractSerializer):
    class Meta(BaseContractSerializer.Meta):
        model = CarContract


class BikeContractSerializer(BaseContractSerializer):
    class Meta(BaseContractSerializer.Meta):
        model = BikeContract


class ContractBatchCreateSerializer(serializers.Serializer):
    """批量新增合同 — 一份合同 + 多个项目"""
    project_ids = serializers.ListField(
        child=serializers.CharField(max_length=50),
        help_text='平台小区ID列表，必须在对应项目表中已存在',
    )

    # 合同字段（小区名称与省市区地址由项目表带出，不在此录入）
    device_count = serializers.IntegerField(required=False, default=0)
    wechat_public = serializers.CharField(max_length=50, required=False, allow_null=True)

    party_a = serializers.CharField(max_length=100, required=False, allow_null=True)
    party_b = serializers.CharField(max_length=100, required=False, allow_null=True)
    party_c = serializers.CharField(max_length=100, required=False, allow_null=True)

    contract_code = serializers.CharField(max_length=50)
    contract_name = serializers.CharField(max_length=200, required=False, allow_null=True)
    contract_type = serializers.CharField(max_length=30, required=False, default='项目合同')
    status = serializers.CharField(max_length=20, required=False, default='运营中')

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

    department = serializers.CharField(max_length=50, required=False, allow_null=True)
    project_owner = serializers.CharField(max_length=50, required=False, allow_null=True)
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
    project_id = serializers.CharField(max_length=50, allow_blank=False, allow_null=False)
    project_name = serializers.CharField(source='project.project_name', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    payee_partner_name = serializers.SerializerMethodField()
    payee_bank_name = serializers.SerializerMethodField()
    payee_bank_account = serializers.SerializerMethodField()
    payer_partner_name = serializers.SerializerMethodField()
    payer_bank_name = serializers.SerializerMethodField()
    payer_bank_account = serializers.SerializerMethodField()

    class Meta:
        abstract = True
        exclude = ['project']
        read_only_fields = ['created_at', 'updated_at', 'created_by']

    def validate(self, attrs):
        start = attrs.get('period_start', getattr(self.instance, 'period_start', None))
        end = attrs.get('period_end', getattr(self.instance, 'period_end', None))
        if start and end and end < start:
            raise serializers.ValidationError({'period_end': '结算结束日期不能早于开始日期'})
        return attrs

    def validate_project_id(self, value):
        related_model = self.Meta.model._meta.get_field('project').related_model
        if not related_model.objects.filter(project_id=value).exists():
            raise serializers.ValidationError('项目不存在，请先在项目表中创建该项目')
        return value

    def get_created_by_name(self, obj):
        if obj.created_by:
            profile = getattr(obj.created_by, 'profile', None)
            if profile and profile.real_name:
                return profile.real_name
            return obj.created_by.username
        return None

    def get_payee_partner_name(self, obj):
        if obj.payee_partner:
            return str(obj.payee_partner)
        return None

    def get_payee_bank_name(self, obj):
        if obj.payee_partner:
            return obj.payee_partner.bank_name
        return None

    def get_payee_bank_account(self, obj):
        if obj.payee_partner:
            return obj.payee_partner.bank_account
        return None

    def get_payer_partner_name(self, obj):
        if obj.payer_partner:
            return str(obj.payer_partner)
        return None

    def get_payer_bank_name(self, obj):
        if obj.payer_partner:
            return obj.payer_partner.bank_name
        return None

    def get_payer_bank_account(self, obj):
        if obj.payer_partner:
            return obj.payer_partner.bank_account
        return None


class CarSettlementSerializer(BaseSettlementSerializer):
    class Meta(BaseSettlementSerializer.Meta):
        model = CarSettlement


class BikeSettlementSerializer(BaseSettlementSerializer):
    class Meta(BaseSettlementSerializer.Meta):
        model = BikeSettlement


# ============================================================
# 项目投入 Serializers
# ============================================================

class BaseProjectInvestmentSerializer(serializers.ModelSerializer):
    project_id = serializers.CharField(max_length=50, allow_blank=False, allow_null=False)
    project_name = serializers.CharField(source='project.project_name', read_only=True)
    payee_partner_name = serializers.SerializerMethodField()
    payee_bank_name = serializers.SerializerMethodField()
    payee_bank_account = serializers.SerializerMethodField()
    payer_partner_name = serializers.SerializerMethodField()
    payer_bank_name = serializers.SerializerMethodField()
    payer_bank_account = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        abstract = True
        exclude = ['project']
        read_only_fields = ['created_at', 'updated_at', 'created_by']

    def validate_project_id(self, value):
        related_model = self.Meta.model._meta.get_field('project').related_model
        if not related_model.objects.filter(project_id=value).exists():
            raise serializers.ValidationError('项目不存在，请先在项目表中创建该项目')
        return value

    def get_payee_partner_name(self, obj):
        if obj.payee_partner:
            return str(obj.payee_partner)
        return None

    def get_payee_bank_name(self, obj):
        if obj.payee_partner:
            return obj.payee_partner.bank_name
        return None

    def get_payee_bank_account(self, obj):
        if obj.payee_partner:
            return obj.payee_partner.bank_account
        return None

    def get_payer_partner_name(self, obj):
        if obj.payer_partner:
            return str(obj.payer_partner)
        return None

    def get_payer_bank_name(self, obj):
        if obj.payer_partner:
            return obj.payer_partner.bank_name
        return None

    def get_payer_bank_account(self, obj):
        if obj.payer_partner:
            return obj.payer_partner.bank_account
        return None

    def get_created_by_name(self, obj):
        if obj.created_by:
            profile = getattr(obj.created_by, 'profile', None)
            if profile and profile.real_name:
                return profile.real_name
            return obj.created_by.username
        return None


class CarProjectInvestmentSerializer(BaseProjectInvestmentSerializer):
    class Meta(BaseProjectInvestmentSerializer.Meta):
        model = CarProjectInvestment


class BikeProjectInvestmentSerializer(BaseProjectInvestmentSerializer):
    class Meta(BaseProjectInvestmentSerializer.Meta):
        model = BikeProjectInvestment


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
    # 关联小区名称列表 — 写入端字段，实际落库由 ProjectDocumentViewSet 同步到
    # project_document_links 表（原实现缺少该字段，导致前端提交的关联小区被静默丢弃）
    project_links_input = serializers.ListField(
        child=serializers.DictField(),
        required=False,
        write_only=True,
        help_text='关联项目列表，元素形如 {business_line: car/bike, project_id: 平台小区ID}',
    )

    def validate_project_links_input(self, value):
        """校验业务线与小区ID格式，存在性由 ViewSet 在写入时确认"""
        cleaned = []
        for item in value:
            business_line = (item.get('business_line') or '').strip()
            project_id = str(item.get('project_id') or '').strip()
            if business_line not in ('car', 'bike'):
                raise serializers.ValidationError('业务线只能是 car 或 bike')
            if not project_id:
                raise serializers.ValidationError('关联项目缺少小区ID')
            cleaned.append({'business_line': business_line, 'project_id': project_id})
        return cleaned

    class Meta:
        model = ProjectDocumentMain
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at', 'file_path', 'file_uploaded_at']


# ============================================================
# 杂项备查 Serializers
# ============================================================

class MiscellaneousRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = MiscellaneousRecord
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at', 'file_path', 'file_uploaded_at']


# ============================================================
# 往来单位 Serializers
# ============================================================

class BusinessPartnerSerializer(serializers.ModelSerializer):
    class Meta:
        model = BusinessPartner
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']


# ============================================================
# 操作日志 Serializer
# ============================================================

class OperationLogSerializer(serializers.ModelSerializer):
    action_display = serializers.SerializerMethodField()
    table_name_display = serializers.SerializerMethodField()

    class Meta:
        model = OperationLog
        fields = '__all__'
        read_only_fields = ['created_at']

    def get_action_display(self, obj):
        return obj.get_action_display()

    def get_table_name_display(self, obj):
        return obj.get_table_name_display()
