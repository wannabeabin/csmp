from decimal import Decimal

from django.db.models import Q
from rest_framework import serializers

from .models import (
    BaseContract,
    BikeProject,
    BikeProjectFile,
    BikeProjectInvestment,
    BikeSettlement,
    BusinessPartner,
    BusinessType,
    CarProject,
    CarProjectFile,
    CarProjectInvestment,
    CarSettlement,
    CarContract,
    BikeContract,
    MiscRecord,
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
        extra_kwargs = {
            'project_id': {
                'error_messages': {
                    'required': '请填写小区ID',
                    'blank': '小区ID不能为空',
                },
            },
        }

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
        # 小区ID 是业务主键：合同、结算、投入、项目文件全靠它关联。
        # 允许改会让这些记录整体悬空（接口返回 200，关联却已断裂），
        # 因此创建后锁死，要换编号只能新建项目再迁移。
        if self.instance is not None:
            incoming = attrs.get('project_id')
            if incoming is not None and incoming != self.instance.project_id:
                raise serializers.ValidationError({
                    'project_id': (
                        '小区ID创建后不可修改；如需更换编号，'
                        '请新建项目并把业务数据迁过去'
                    ),
                })

        built = attrs.get('built_at', getattr(self.instance, 'built_at', None))
        end = attrs.get('end_at', getattr(self.instance, 'end_at', None))
        if built and end and end < built:
            raise serializers.ValidationError({'end_at': '撤场时间不能早于建站时间'})

        # 栈式退出：合同后进，必须先出；项目才能撤场
        new_status = attrs.get('status', getattr(self.instance, 'status', None))
        # 状态是撤场时必须有撤场时间：否则「已撤场」成了没有时间锚点的状态，
        # 报表无法按月份统计退出项目，也无法判断建站/撤场的先后。
        if new_status == '已撤场' and not end:
            raise serializers.ValidationError({
                'end_at': '项目状态为「已撤场」时必须填写撤场时间',
            })
        if (self.instance is not None
                and new_status == '已撤场'
                and self.instance.status != '已撤场'):
            active = self.instance.contracts.filter(status='进行中')
            count = active.count()
            if count:
                codes = list(active.values_list('contract_code', flat=True)[:5])
                suffix = ' 等' if count > len(codes) else ''
                raise serializers.ValidationError({
                    'status': (
                        f'该项目还有 {count} 份进行中的合同'
                        f'（{"、".join(codes)}{suffix}），请先全部终止后再撤场'
                    ),
                })

        # 新建项目默认由创建人负责：否则范围是「本人」的用户建完自己都看不到
        if self.instance is None and not attrs.get('owner'):
            request = self.context.get('request')
            if request and request.user.is_authenticated:
                attrs['owner'] = request.user
        return attrs

    def validate_project_id(self, value):
        """小区ID 必填且全局唯一

        它是业务主键：合同、结算、投入、文件都通过 project_id 关联项目，
        允许为空会造出永远挂不上业务的孤立项目。
        """
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError('请填写小区ID')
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
        # 附件四件套只能由上传接口写，PATCH 改文件名/大小会与磁盘上的实际文件对不上
        read_only_fields = [
            'created_at', 'updated_at',
            'file_name', 'file_path', 'file_size', 'file_uploaded_at',
        ]

    def validate(self, attrs):
        start = attrs.get('start_date', getattr(self.instance, 'start_date', None))
        end = attrs.get('end_date', getattr(self.instance, 'end_date', None))
        if start and end and end < start:
            raise serializers.ValidationError({'end_date': '结束日期不能早于开始日期'})

        # 押金状态与金额/日期必须自洽：只改状态、不填日期会让「已支付」
        # 「已退还」成为无法核对的空壳，财务报表按状态汇总时全部失真。
        deposit_status = attrs.get(
            'deposit_status', getattr(self.instance, 'deposit_status', '未支付'),
        )
        deposit_amount = attrs.get(
            'deposit_amount', getattr(self.instance, 'deposit_amount', None),
        )
        deposit_paid = attrs.get(
            'deposit_paid_date', getattr(self.instance, 'deposit_paid_date', None),
        )
        deposit_returned = attrs.get(
            'deposit_return_date', getattr(self.instance, 'deposit_return_date', None),
        )
        if deposit_status != '未支付' and deposit_amount is not None and deposit_amount <= 0:
            raise serializers.ValidationError({
                'deposit_amount': '押金状态不是「未支付」时，押金金额必须大于 0',
            })
        if deposit_status in ('已支付', '已退还') and not deposit_paid:
            raise serializers.ValidationError({
                'deposit_paid_date': '押金已支付或已退还时必须填写支付日期',
            })
        if deposit_status == '已退还' and not deposit_returned:
            raise serializers.ValidationError({
                'deposit_return_date': '押金已退还时必须填写退还日期',
            })
        if deposit_paid and deposit_returned and deposit_returned < deposit_paid:
            raise serializers.ValidationError({
                'deposit_return_date': '押金退还日期不能早于支付日期',
            })

        # 项目已撤场是终态：合同不能从「已终止」恢复为「进行中」，
        # 否则会绕过「项目撤场前必须终止全部合同」的约束
        if (self.instance is not None
                and attrs.get('status') == '进行中'
                and self.instance.status == '已终止'):
            # 同时换项目时，要按目标项目判断，否则从运营中项目挪到
            # 已撤场项目并恢复「进行中」会绕过栈式退出约束
            target_project_id = attrs.get('project_id') or self.instance.project_id
            project_model = self.Meta.model._meta.get_field('project').related_model
            project = project_model.objects.filter(
                project_id=target_project_id
            ).first()
            if project is not None and project.status == '已撤场':
                raise serializers.ValidationError({
                    'status': '项目已撤场，合同不能恢复为「进行中」',
                })
        return attrs

    def validate_project_id(self, value):
        """强制从项目表选择：未登记或不在数据范围内的小区ID一律拒绝

        已撤场的项目不再接受新合同；但编辑历史合同不受限制 —— 否则
        项目撤场后连把合同置为「已终止」都做不到。
        """
        related_model = self.Meta.model._meta.get_field('project').related_model
        project = related_model.objects.filter(project_id=value).first()
        if not project:
            raise serializers.ValidationError('项目不存在，请先在项目表中创建该项目')
        # 先判权限再判状态，避免向无权限用户泄露项目是否已撤场
        _check_project_scope(self, value)
        # 新建，或编辑时把合同换到另一个项目，都等于往目标项目新增一份合同；
        # 只有「保留在原来的撤场项目下」才放行，否则撤场后连终止都做不到
        changed = self.instance is None or value != self.instance.project_id
        if changed and project.status == '已撤场':
            raise serializers.ValidationError(
                f'项目「{project.project_name}」已撤场，不能新增合同'
            )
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
    # min_value 与模型层的 MinValueValidator 保持一致：批量入口不能成为
    # 写入负数设备数的后门，否则看板设备数汇总会被污染
    device_count = serializers.IntegerField(required=False, default=0, min_value=0)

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
        choices=BaseContract.STATUS_CHOICES, required=False, default='进行中',
    )

    sign_date = serializers.DateField(required=False, allow_null=True)
    start_date = serializers.DateField(required=False, allow_null=True)
    end_date = serializers.DateField(required=False, allow_null=True)

    deposit_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, default=0,
        min_value=Decimal('0'),
    )
    deposit_status = serializers.ChoiceField(
        choices=BaseContract.DEPOSIT_STATUS_CHOICES, required=False, default='未支付',
    )
    deposit_paid_date = serializers.DateField(required=False, allow_null=True)
    deposit_return_date = serializers.DateField(required=False, allow_null=True)
    remark = serializers.CharField(required=False, allow_null=True)

    def validate(self, attrs):
        # 单条序列化器有这条校验，批量入口也不能漏，
        # 否则一次请求就能造出一批日期倒挂的合同
        start = attrs.get('start_date')
        end = attrs.get('end_date')
        if start and end and end < start:
            raise serializers.ValidationError(
                {'end_date': '结束日期不能早于开始日期'}
            )
        return attrs


class ContractBatchUpdateSerializer(serializers.Serializer):
    """批量更新合同 — 按 contract_code 更新副本"""
    contract_code = serializers.CharField(max_length=50)
    # 默认只更新单条：同一编号可能在不同项目下存在多份副本，
    # 未显式确认就批量覆盖会把别的小区的合同一起改掉。
    update_all = serializers.BooleanField(
        default=False,
        help_text='true: 更新所有相同编号的副本; false: 仅更新单条（需传 id）',
    )
    id = serializers.IntegerField(required=False, allow_null=True)
    data = serializers.DictField()


# ============================================================
# 录单人展平（结算、投入共用）
# ============================================================

class AuditInfoMixin:
    """把录入人展平成可读姓名

    结算与投入两张表结构一致，早前各写了一份完全相同的方法，
    这里收敛到一处，改字段时只需改一次。
    """

    def get_created_by_name(self, obj) -> str:
        if obj.created_by:
            profile = getattr(obj.created_by, 'profile', None)
            if profile and profile.real_name:
                return profile.real_name
            return obj.created_by.username
        return None


# ============================================================
# 结算 Serializers
# ============================================================

class BaseSettlementSerializer(AuditInfoMixin, serializers.ModelSerializer):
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

    class Meta:
        abstract = True
        exclude = ['project']
        # 收付双方 6 列是普通文本，可自由填写与修改，因此不在只读列表里
        read_only_fields = ['created_at', 'updated_at', 'created_by']
        extra_kwargs = {
            'fee_type': {
                'error_messages': {
                    'does_not_exist': '该费用类型不存在，请先在「类型字典」中维护',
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

        # 已付必须有付款日期：否则「已付」只是勾选状态，无法对账
        is_paid = attrs.get('is_paid', getattr(self.instance, 'is_paid', False))
        paid_date = attrs.get('paid_date', getattr(self.instance, 'paid_date', None))
        if is_paid and not paid_date:
            raise serializers.ValidationError({
                'paid_date': '标记为已付时必须填写付款日期',
            })
        return attrs

    def validate_fee_type(self, value):
        """费用类型必须是字典里的启用项

        编辑历史单据时允许保留原值（即使该类型后来被停用），
        否则老单据连备注都改不了。
        """
        if self.instance is not None and self.instance.fee_type_id == value.id:
            return value
        if value.scope != 'settlement':
            if not BusinessType.objects.filter(scope='settlement').exists():
                raise serializers.ValidationError(
                    '还没有可用的结算费用类型，请先在「类型字典」中新增'
                    '（适用范围选「结算」）'
                )
            raise serializers.ValidationError('该类型不适用于结算')
        if not value.is_active:
            raise serializers.ValidationError(
                '该费用类型已停用，请选择其他类型或先在「类型字典」中启用'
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

    class Meta(BaseSettlementSerializer.Meta):
        model = CarSettlement


class BikeSettlementSerializer(BaseSettlementSerializer):
    MODULE = 'bike_settlements'

    class Meta(BaseSettlementSerializer.Meta):
        model = BikeSettlement


# ============================================================
# 项目投入 Serializers
# ============================================================

class BaseProjectInvestmentSerializer(AuditInfoMixin, serializers.ModelSerializer):
    project_id = serializers.CharField(
        max_length=50, allow_blank=False, allow_null=False,
        error_messages={
            'required': '请选择项目',
            'blank': '请选择项目',
            'null': '请选择项目',
        },
    )
    project_name = serializers.CharField(source='project.project_name', read_only=True)
    investment_type_name = serializers.CharField(
        source='investment_type.name', read_only=True,
    )
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        abstract = True
        exclude = ['project']
        # 收付双方 6 列是普通文本，可自由填写与修改，因此不在只读列表里
        read_only_fields = ['created_at', 'updated_at', 'created_by']
        extra_kwargs = {
            'investment_type': {
                'error_messages': {
                    'does_not_exist': '该投入类型不存在，请先在「类型字典」中维护',
                    'incorrect_type': '投入类型参数错误',
                    'required': '请选择投入类型',
                    'null': '请选择投入类型',
                },
            },
        }

    def validate(self, attrs):
        return attrs

    def validate_investment_type(self, value):
        """只能选「投入」范围的类型；编辑历史记录时允许保留已停用的类型"""
        if self.instance is not None and self.instance.investment_type_id == value.id:
            return value
        if value.scope != 'investment':
            # 投入类型初始为空，此时传任何 id 都不对；直接说清该去维护字典，
            # 比「该类型不适用于投入」更容易定位
            if not BusinessType.objects.filter(scope='investment').exists():
                raise serializers.ValidationError(
                    '还没有可用的投入类型，请先在「类型字典」中新增（适用范围选「投入」）'
                )
            raise serializers.ValidationError('该类型不适用于投入')
        if not value.is_active:
            raise serializers.ValidationError(
                '该投入类型已停用，请选择其他类型或先在「类型字典」中启用'
            )
        return value

    def validate_project_id(self, value):
        related_model = self.Meta.model._meta.get_field('project').related_model
        if not related_model.objects.filter(project_id=value).exists():
            raise serializers.ValidationError('项目不存在，请先在项目表中创建该项目')
        _check_project_scope(self, value)
        return value


class CarProjectInvestmentSerializer(BaseProjectInvestmentSerializer):
    MODULE = 'car_investments'

    class Meta(BaseProjectInvestmentSerializer.Meta):
        model = CarProjectInvestment


class BikeProjectInvestmentSerializer(BaseProjectInvestmentSerializer):
    MODULE = 'bike_investments'

    class Meta(BaseProjectInvestmentSerializer.Meta):
        model = BikeProjectInvestment


# ============================================================
# 项目文件 Serializers
# ============================================================

class BusinessPartnerSerializer(serializers.ModelSerializer):
    class Meta:
        model = BusinessPartner
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']
        # 唯一性在 validate 里按「公司名 + 账号」自己判断：提示用中文，
        # 也避免 DRF 为可空字段生成会误伤的校验器
        validators = []

    def validate(self, attrs):
        """公司名可重名，同名 + 同账号才算重复

        - 同名不同账号：允许（同一公司多个账户）
        - 同名且都未填账号：拒绝（两条完全同名的记录无法区分）
        """
        name = (attrs.get('name', getattr(self.instance, 'name', '')) or '').strip()
        if not name:
            raise serializers.ValidationError({'name': '请输入公司名称'})

        bank = attrs.get('bank_account', getattr(self.instance, 'bank_account', None))
        bank = (bank or '').strip() or None

        queryset = BusinessPartner.objects.filter(name=name)
        if self.instance is not None:
            queryset = queryset.exclude(pk=self.instance.pk)
        if bank:
            queryset = queryset.filter(bank_account=bank)
        else:
            queryset = queryset.filter(Q(bank_account__isnull=True) | Q(bank_account=''))
        if queryset.exists():
            message = (
                '同一公司下该账号已存在' if bank
                else '该公司已有未填账号的记录，请补充账号以区分'
            )
            raise serializers.ValidationError({'bank_account': message})

        attrs['name'] = name
        attrs['bank_account'] = bank
        return attrs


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


# ============================================================
# 项目文件 Serializers
# ============================================================

class BaseProjectFileSerializer(AuditInfoMixin, serializers.ModelSerializer):
    """项目文件 — 一条记录挂一个小区，附件四件套由上传接口写入"""

    project_id = serializers.CharField(
        max_length=50, allow_blank=False, allow_null=False,
        error_messages={
            'required': '请选择项目',
            'blank': '请选择项目',
            'null': '请选择项目',
        },
    )
    project_name = serializers.CharField(source='project.project_name', read_only=True)
    file_type_name = serializers.CharField(source='file_type.name', read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        abstract = True
        exclude = ['project']
        read_only_fields = [
            'created_at', 'updated_at', 'created_by',
            'file_name', 'file_path', 'file_size', 'file_uploaded_at',
        ]
        extra_kwargs = {
            'file_type': {
                'error_messages': {
                    'does_not_exist': '该文件性质不存在，请先在「类型字典」中维护',
                    'incorrect_type': '文件性质参数错误',
                    'required': '请选择文件性质',
                    'null': '请选择文件性质',
                },
            },
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 模型上的 limit_choices_to 会把 DRF 的 queryset 也收窄到本范围，
        # 于是「选了结算的『电费』」会报「该文件性质不存在」——用户看到的是
        # 下拉里明明有这一项。放开 queryset，交给 validate_file_type 说清楚。
        self.fields['file_type'].queryset = BusinessType.objects.all()

    def validate(self, attrs):
        file_date = attrs.get('file_date', getattr(self.instance, 'file_date', None))
        valid_until = attrs.get(
            'valid_until', getattr(self.instance, 'valid_until', None),
        )
        if file_date and valid_until and valid_until < file_date:
            raise serializers.ValidationError(
                {'valid_until': '有效期不能早于签署/出具日期'}
            )
        return attrs

    def validate_file_type(self, value):
        """只能选「项目文件」范围的性质；编辑历史记录时允许保留已停用的类型

        与结算的费用类型同一套规则：停用只影响新建下拉，老单据要能改备注。
        """
        if self.instance is not None and self.instance.file_type_id == value.id:
            return value
        if value.scope != 'project_file':
            if not BusinessType.objects.filter(scope='project_file').exists():
                raise serializers.ValidationError(
                    '还没有可用的文件性质，请先在「类型字典」中新增（适用范围选「项目文件」）'
                )
            raise serializers.ValidationError('该类型不适用于项目文件')
        if not value.is_active:
            raise serializers.ValidationError(
                '该文件性质已停用，请选择其他类型或先在「类型字典」中启用'
            )
        return value

    def validate_project_id(self, value):
        """项目必须已登记且在数据范围内；已撤场项目不再接收新文件

        编辑历史文件不受状态限制，否则撤场后连补一句备注都做不到。
        """
        related_model = self.Meta.model._meta.get_field('project').related_model
        project = related_model.objects.filter(project_id=value).first()
        if not project:
            raise serializers.ValidationError('项目不存在，请先在项目表中创建该项目')
        # 先判权限再判状态，避免向无权限用户泄露项目是否已撤场
        _check_project_scope(self, value)
        # 换项目等于在新项目下新增文件，已撤场的一律拒绝
        changed = self.instance is None or value != self.instance.project_id
        if changed and project.status == '已撤场':
            raise serializers.ValidationError('项目已撤场，不能再新增文件')
        return value


class CarProjectFileSerializer(BaseProjectFileSerializer):
    MODULE = 'car_project_files'

    class Meta(BaseProjectFileSerializer.Meta):
        model = CarProjectFile


class BikeProjectFileSerializer(BaseProjectFileSerializer):
    MODULE = 'bike_project_files'

    class Meta(BaseProjectFileSerializer.Meta):
        model = BikeProjectFile


# ============================================================
# 杂项备查 Serializer
# ============================================================

class MiscRecordSerializer(AuditInfoMixin, serializers.ModelSerializer):
    """杂项备查 — 公司级资料，不关联项目"""

    record_type_name = serializers.CharField(source='record_type.name', read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = MiscRecord
        fields = '__all__'
        read_only_fields = [
            'created_at', 'updated_at', 'created_by',
            'file_name', 'file_path', 'file_size', 'file_uploaded_at',
        ]
        extra_kwargs = {
            'record_type': {
                'error_messages': {
                    'does_not_exist': '该类型不存在，请先在「类型字典」中维护',
                    'incorrect_type': '类型参数错误',
                    'required': '请选择类型',
                    'null': '请选择类型',
                },
            },
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 同项目文件：放开 limit_choices_to 的收窄，让类型不匹配的报错可读
        self.fields['record_type'].queryset = BusinessType.objects.all()

    def validate(self, attrs):
        sign_date = attrs.get('sign_date', getattr(self.instance, 'sign_date', None))
        valid_until = attrs.get(
            'valid_until', getattr(self.instance, 'valid_until', None),
        )
        if sign_date and valid_until and valid_until < sign_date:
            raise serializers.ValidationError(
                {'valid_until': '有效期不能早于签署日期'}
            )
        return attrs

    def validate_record_type(self, value):
        if self.instance is not None and self.instance.record_type_id == value.id:
            return value
        if value.scope != 'misc':
            if not BusinessType.objects.filter(scope='misc').exists():
                raise serializers.ValidationError(
                    '还没有可用的备查类型，请先在「类型字典」中新增（适用范围选「杂项备查」）'
                )
            raise serializers.ValidationError('该类型不适用于杂项备查')
        if not value.is_active:
            raise serializers.ValidationError(
                '该类型已停用，请选择其他类型或先在「类型字典」中启用'
            )
        return value
