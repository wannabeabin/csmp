from rest_framework import serializers
from .models import (
    BaseContract,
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


def _scope_action(serializer):
    """序列化器当前所处的动作，用于取对应范围

    导入路径没有 ViewSet，无法从 ``view.action`` 推断动作；
    调用方通过 ``context['scope_action']`` 显式指定，否则默认按新增处理。
    """
    explicit = serializer.context.get('scope_action')
    if explicit:
        return explicit
    view = serializer.context.get('view')
    action = getattr(view, 'action', None)
    if action in ('update', 'partial_update', 'batch_update', 'upload_file', 'remove_file'):
        return 'update'
    if action == 'destroy':
        return 'delete'
    return 'create'


def _check_project_scope(serializer, project_id):
    """写入前校验项目是否在当前用户的数据范围内

    只校验「项目是否存在」是不够的：范围是 own 的用户可以拿别人的
    project_id 直接调接口写入。这里与列表查询用同一份范围定义。
    """
    module = getattr(serializer, 'MODULE', None)
    request = serializer.context.get('request')
    if not module or not request:
        return

    from .scoping import project_in_scope

    if not project_in_scope(request.user, module, project_id, _scope_action(serializer)):
        raise serializers.ValidationError('该项目不在你的数据范围内')


def _validate_contract_link(serializer, attrs):
    """校验软关联的 contract_id

    结算与投入的 contract_id 是普通整数列（没有数据库外键），界面上还是
    手填的。不校验的话可以填任意数字，留下指向不存在合同的悬空引用，
    而且能顺手把别人项目的合同挂到自己的单据上。
    """
    model = getattr(serializer, 'CONTRACT_MODEL', None)
    if model is None:
        return

    contract_id = attrs.get(
        'contract_id', getattr(serializer.instance, 'contract_id', None),
    )
    if not contract_id:
        return

    contract = model.objects.filter(pk=contract_id).first()
    if not contract:
        raise serializers.ValidationError({'contract_id': '关联合同不存在，请核对合同ID'})

    project_id = attrs.get(
        'project_id', getattr(serializer.instance, 'project_id', None),
    )
    if project_id and contract.project_id != project_id:
        raise serializers.ValidationError({'contract_id': '该合同不属于所选项目'})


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

    owner_name = serializers.SerializerMethodField()

    class Meta:
        abstract = True
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']

    def get_owner_name(self, obj) -> str:
        if not obj.owner:
            return ''
        profile = getattr(obj.owner, 'profile', None)
        if profile and profile.real_name:
            return profile.real_name
        return obj.owner.username

    def to_representation(self, instance):
        data = super().to_representation(instance)
        for field in self.UNSET_FIELDS:
            if not data.get(field):
                data[field] = self.UNSET_LABEL
        return data

    def to_internal_value(self, data):
        data = data.copy()
        # 空串与「未设置」都落成 NULL：库里不该同时存在两种「未设置」表示，
        # 否则按标识/合作模式筛选与统计会漏数据
        for field in self.UNSET_FIELDS:
            value = data.get(field)
            if isinstance(value, str) and value.strip() in ('', self.UNSET_LABEL):
                data[field] = None
        return super().to_internal_value(data)

    def validate(self, attrs):
        built = attrs.get('built_at', getattr(self.instance, 'built_at', None))
        end = attrs.get('end_at', getattr(self.instance, 'end_at', None))
        if built and end and end < built:
            raise serializers.ValidationError({'end_at': '撤场时间不能早于建站时间'})

        # 新建项目默认由创建人负责：否则范围是「本人」的用户建完自己都看不到
        if self.instance is None and not attrs.get('owner'):
            request = self.context.get('request')
            if request and request.user.is_authenticated:
                attrs['owner'] = request.user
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

    project_id = serializers.CharField(
        max_length=50, allow_blank=False, allow_null=False,
        error_messages={
            'required': '请选择项目',
            'blank': '请选择项目',
            'null': '请选择项目',
        },
    )
    project_name = serializers.CharField(source='project.project_name', read_only=True)
    province = serializers.CharField(source='project.province', read_only=True)
    city = serializers.CharField(source='project.city', read_only=True)
    district = serializers.CharField(source='project.district', read_only=True)
    address = serializers.CharField(source='project.address', read_only=True)
    wechat_public = serializers.CharField(source='project.wechat_public', read_only=True)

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
        """强制从项目表选择：未登记或不在数据范围内的小区ID一律拒绝"""
        related_model = self.Meta.model._meta.get_field('project').related_model
        if not related_model.objects.filter(project_id=value).exists():
            raise serializers.ValidationError('项目不存在，请先在项目表中创建该项目')
        _check_project_scope(self, value)
        return value


class CarContractSerializer(BaseContractSerializer):
    MODULE = 'car_contracts'

    class Meta(BaseContractSerializer.Meta):
        model = CarContract


class BikeContractSerializer(BaseContractSerializer):
    MODULE = 'bike_contracts'

    class Meta(BaseContractSerializer.Meta):
        model = BikeContract


class ContractBatchCreateSerializer(serializers.Serializer):
    """批量新增合同 — 一份合同 + 多个项目"""
    project_ids = serializers.ListField(
        child=serializers.CharField(max_length=50),
        help_text='平台小区ID列表，必须在对应项目表中已存在',
    )

    # 合同字段（小区名称、省市区地址、公众号均由项目表带出，不在此录入）
    device_count = serializers.IntegerField(required=False, default=0)

    party_a = serializers.CharField(max_length=100, required=False, allow_null=True)
    party_b = serializers.CharField(max_length=100, required=False, allow_null=True)
    party_c = serializers.CharField(max_length=100, required=False, allow_null=True)

    contract_code = serializers.CharField(max_length=50)
    contract_name = serializers.CharField(max_length=200, required=False, allow_null=True)
    # 必须用 ChoiceField：裸 CharField 会放行「进行中」这类已废弃状态，
    # 批量创建就成了绕过枚举约束的后门，看板与筛选都会跟着错乱
    contract_type = serializers.ChoiceField(
        choices=BaseContract.CONTRACT_TYPE_CHOICES, required=False, default='项目合同',
    )
    status = serializers.ChoiceField(
        choices=BaseContract.STATUS_CHOICES, required=False, default='运营中',
    )

    sign_date = serializers.DateField(required=False, allow_null=True)
    start_date = serializers.DateField(required=False, allow_null=True)
    end_date = serializers.DateField(required=False, allow_null=True)

    electricity_standard = serializers.CharField(max_length=100, required=False, allow_null=True)
    site_standard = serializers.CharField(max_length=100, required=False, allow_null=True)
    service_standard = serializers.CharField(max_length=100, required=False, allow_null=True)
    settlement_standard = serializers.CharField(max_length=200, required=False, allow_null=True)

    share_mode = serializers.ChoiceField(
        choices=BaseContract.SHARE_MODE_CHOICES, required=False, allow_null=True,
    )
    share_form = serializers.ChoiceField(
        choices=BaseContract.SHARE_FORM_CHOICES, required=False, allow_null=True,
    )
    share_ratio = serializers.DecimalField(
        max_digits=8, decimal_places=4, required=False, default=0
    )

    deposit_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, default=0
    )
    deposit_status = serializers.ChoiceField(
        choices=BaseContract.DEPOSIT_STATUS_CHOICES, required=False, default='未支付',
    )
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
# 收付双方信息展平（结算、投入共用）
# ============================================================

class PartnerInfoMixin:
    """把收款方/支付方/录入人展平成可读字段

    结算与投入两张表结构一致，早前各写了一份完全相同的 7 个方法，
    这里收敛到一处，改字段时只需改一次。
    """

    def get_created_by_name(self, obj) -> str:
        if obj.created_by:
            profile = getattr(obj.created_by, 'profile', None)
            if profile and profile.real_name:
                return profile.real_name
            return obj.created_by.username
        return None

    def get_payee_partner_name(self, obj) -> str:
        return str(obj.payee_partner) if obj.payee_partner else None

    def get_payee_bank_name(self, obj) -> str:
        return obj.payee_partner.bank_name if obj.payee_partner else None

    def get_payee_bank_account(self, obj) -> str:
        return obj.payee_partner.bank_account if obj.payee_partner else None

    def get_payer_partner_name(self, obj) -> str:
        return str(obj.payer_partner) if obj.payer_partner else None

    def get_payer_bank_name(self, obj) -> str:
        return obj.payer_partner.bank_name if obj.payer_partner else None

    def get_payer_bank_account(self, obj) -> str:
        return obj.payer_partner.bank_account if obj.payer_partner else None


# ============================================================
# 结算 Serializers
# ============================================================

class BaseSettlementSerializer(PartnerInfoMixin, serializers.ModelSerializer):
    project_id = serializers.CharField(
        max_length=50, allow_blank=False, allow_null=False,
        error_messages={
            'required': '请选择项目',
            'blank': '请选择项目',
            'null': '请选择项目',
        },
    )
    project_name = serializers.CharField(source='project.project_name', read_only=True)
    fee_type_name = serializers.CharField(source='fee_type.name', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    payee_partner_name = serializers.SerializerMethodField()
    payee_bank_name = serializers.SerializerMethodField()
    payee_bank_account = serializers.SerializerMethodField()
    payer_partner_name = serializers.SerializerMethodField()
    payer_bank_name = serializers.SerializerMethodField()
    payer_bank_account = serializers.SerializerMethodField()

    # 关联合同是软关联（整数列，没有数据库外键），写入时必须显式校验
    CONTRACT_MODEL = None

    class Meta:
        abstract = True
        exclude = ['project']
        read_only_fields = ['created_at', 'updated_at', 'created_by']
        extra_kwargs = {
            'fee_type': {
                'error_messages': {
                    'does_not_exist': '该费用类型不存在，请先在「费用类型」中维护',
                    'incorrect_type': '费用类型参数错误',
                    'required': '请选择费用类型',
                    'null': '请选择费用类型',
                },
            },
        }

    def validate(self, attrs):
        start = attrs.get('period_start', getattr(self.instance, 'period_start', None))
        end = attrs.get('period_end', getattr(self.instance, 'period_end', None))
        if start and end and end < start:
            raise serializers.ValidationError({'period_end': '结算结束日期不能早于开始日期'})
        _validate_contract_link(self, attrs)
        return attrs

    def validate_fee_type(self, value):
        """费用类型必须是字典里的启用项

        编辑历史单据时允许保留原值（即使该类型后来被停用），
        否则老单据连备注都改不了。
        """
        if self.instance is not None and self.instance.fee_type_id == value.id:
            return value
        if not value.is_active:
            raise serializers.ValidationError(
                '该费用类型已停用，请选择其他类型或先在「费用类型」中启用'
            )
        return value

    def validate_project_id(self, value):
        related_model = self.Meta.model._meta.get_field('project').related_model
        if not related_model.objects.filter(project_id=value).exists():
            raise serializers.ValidationError('项目不存在，请先在项目表中创建该项目')
        _check_project_scope(self, value)
        return value


class CarSettlementSerializer(BaseSettlementSerializer):
    MODULE = 'car_settlements'
    CONTRACT_MODEL = CarContract

    class Meta(BaseSettlementSerializer.Meta):
        model = CarSettlement


class BikeSettlementSerializer(BaseSettlementSerializer):
    MODULE = 'bike_settlements'
    CONTRACT_MODEL = BikeContract

    class Meta(BaseSettlementSerializer.Meta):
        model = BikeSettlement


# ============================================================
# 项目投入 Serializers
# ============================================================

class BaseProjectInvestmentSerializer(PartnerInfoMixin, serializers.ModelSerializer):
    project_id = serializers.CharField(
        max_length=50, allow_blank=False, allow_null=False,
        error_messages={
            'required': '请选择项目',
            'blank': '请选择项目',
            'null': '请选择项目',
        },
    )
    project_name = serializers.CharField(source='project.project_name', read_only=True)
    payee_partner_name = serializers.SerializerMethodField()
    payee_bank_name = serializers.SerializerMethodField()
    payee_bank_account = serializers.SerializerMethodField()
    payer_partner_name = serializers.SerializerMethodField()
    payer_bank_name = serializers.SerializerMethodField()
    payer_bank_account = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    # 与结算一致：contract_id 是软关联，写入时校验
    CONTRACT_MODEL = None

    class Meta:
        abstract = True
        exclude = ['project']
        read_only_fields = ['created_at', 'updated_at', 'created_by']

    def validate(self, attrs):
        _validate_contract_link(self, attrs)
        return attrs

    def validate_project_id(self, value):
        related_model = self.Meta.model._meta.get_field('project').related_model
        if not related_model.objects.filter(project_id=value).exists():
            raise serializers.ValidationError('项目不存在，请先在项目表中创建该项目')
        _check_project_scope(self, value)
        return value


class CarProjectInvestmentSerializer(BaseProjectInvestmentSerializer):
    MODULE = 'car_investments'
    CONTRACT_MODEL = CarContract

    class Meta(BaseProjectInvestmentSerializer.Meta):
        model = CarProjectInvestment


class BikeProjectInvestmentSerializer(BaseProjectInvestmentSerializer):
    MODULE = 'bike_investments'
    CONTRACT_MODEL = BikeContract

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

    def get_action_display(self, obj) -> str:
        return obj.get_action_display()

    def get_table_name_display(self, obj) -> str:
        return obj.get_table_name_display()
