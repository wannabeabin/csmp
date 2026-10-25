from django import forms
from django.contrib import admin
from .models import (
    BusinessPartner,
    BusinessType,
    BikeContract,
    BikeProject,
    BikeProjectFile,
    BikeProjectInvestment,
    BikeSettlement,
    CarContract,
    CarProject,
    CarProjectFile,
    CarProjectInvestment,
    CarSettlement,
    MiscRecord,
    OperationLog,
    PasswordResetRequest,
    Role,
    UserProfile,
)


# ============================================================
# 项目管理 Admin
# ============================================================

class BaseProjectAdminForm(forms.ModelForm):
    """后台保存项目时复用与 API 一致的关键校验

    Admin 走的是 ModelForm，不经过 DRF 序列化器；不补这一层，后台就能
    把项目改成「已撤场却没有撤场时间」，或在还有进行中合同时直接撤场。
    """

    class Meta:
        fields = '__all__'

    def clean(self):
        cleaned = super().clean()
        status = cleaned.get('status') or getattr(self.instance, 'status', None)
        built = cleaned.get('built_at', getattr(self.instance, 'built_at', None))
        end = cleaned.get('end_at', getattr(self.instance, 'end_at', None))

        if built and end and end < built:
            self.add_error('end_at', '撤场时间不能早于建站时间')
        if status == '已撤场' and not end:
            self.add_error('end_at', '项目状态为「已撤场」时必须填写撤场时间')

        if (
            self.instance.pk
            and status == '已撤场'
            and self.instance.status != '已撤场'
        ):
            active = self.instance.contracts.filter(status='进行中')
            count = active.count()
            if count:
                codes = list(active.values_list('contract_code', flat=True)[:5])
                suffix = ' 等' if count > len(codes) else ''
                self.add_error(
                    'status',
                    f'该项目还有 {count} 份进行中的合同（{"、".join(codes)}{suffix}），'
                    '请先全部终止后再撤场',
                )
        return cleaned


class BaseProjectAdmin(admin.ModelAdmin):
    """项目主数据通用 Admin"""
    form = BaseProjectAdminForm
    list_display = [
        'project_id', 'project_name', 'platform_tag', 'cooperation_mode',
        'city', 'status', 'built_at', 'is_active',
    ]
    list_filter = ['status', 'is_active', 'city']
    search_fields = ['project_id', 'project_name', 'platform_tag', 'address']
    readonly_fields = ['created_at', 'updated_at']

    def get_readonly_fields(self, request, obj=None):
        """已有项目的小区ID只读

        它是合同、结算、投入、项目文件的关联依据，改了会让这些记录整体
        悬空；新增时仍要可填，所以只在编辑态加锁。
        """
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None:
            fields.append('project_id')
        return fields

    fieldsets = [
        ('平台信息', {
            'fields': [
                'project_id', 'project_name', 'platform_tag', 'cooperation_mode',
                'wechat_public', 'operating_company',
            ]
        }),
        ('地址', {
            'fields': [('province', 'city', 'district'), 'address']
        }),
        ('生命周期', {
            'fields': ['owner', ('status', 'is_active'), ('built_at', 'end_at')]
        }),
        ('其他', {
            'fields': ['remark', ('created_at', 'updated_at')],
            'classes': ['collapse'],
        }),
    ]


@admin.register(CarProject)
class CarProjectAdmin(BaseProjectAdmin):
    """汽车项目 Admin"""


@admin.register(BikeProject)
class BikeProjectAdmin(BaseProjectAdmin):
    """单车项目 Admin"""


# ============================================================
# 合同管理 Admin
# ============================================================

class BaseContractAdminForm(forms.ModelForm):
    """后台保存合同时复用与 API 一致的关键校验

    合同编号在同一项目内必须唯一（导入按「项目 + 编号」定位记录），
    日期与押金字段的自洽关系也不能只在 API 层拦。
    """

    class Meta:
        fields = '__all__'

    def clean(self):
        cleaned = super().clean()
        project = cleaned.get('project') or getattr(self.instance, 'project', None)
        code = cleaned.get('contract_code', getattr(self.instance, 'contract_code', ''))

        start = cleaned.get('start_date', getattr(self.instance, 'start_date', None))
        end = cleaned.get('end_date', getattr(self.instance, 'end_date', None))
        if start and end and end < start:
            self.add_error('end_date', '结束日期不能早于开始日期')

        deposit_status = (
            cleaned.get('deposit_status')
            or getattr(self.instance, 'deposit_status', '未支付')
        )
        amount = cleaned.get(
            'deposit_amount', getattr(self.instance, 'deposit_amount', None),
        )
        paid = cleaned.get(
            'deposit_paid_date', getattr(self.instance, 'deposit_paid_date', None),
        )
        returned = cleaned.get(
            'deposit_return_date', getattr(self.instance, 'deposit_return_date', None),
        )
        if deposit_status != '未支付' and amount is not None and amount <= 0:
            self.add_error('deposit_amount', '押金状态不是「未支付」时，押金金额必须大于 0')
        if deposit_status in ('已支付', '已退还') and not paid:
            self.add_error('deposit_paid_date', '押金已支付或已退还时必须填写支付日期')
        if deposit_status == '已退还' and not returned:
            self.add_error('deposit_return_date', '押金已退还时必须填写退还日期')
        if paid and returned and returned < paid:
            self.add_error('deposit_return_date', '押金退还日期不能早于支付日期')

        if project and code:
            duplicates = self._meta.model.objects.filter(
                project=project, contract_code=code,
            )
            if self.instance.pk:
                duplicates = duplicates.exclude(pk=self.instance.pk)
            if duplicates.exists():
                self.add_error('contract_code', '同一项目下已存在相同合同编号')

        # 已撤场项目不再接受新合同；编辑历史合同不受限
        if project and project.status == '已撤场' and not self.instance.pk:
            self.add_error(
                'project', f'项目「{project.project_name}」已撤场，不能新增合同',
            )
        return cleaned


class BaseContractAdmin(admin.ModelAdmin):
    """合同管理通用 Admin"""
    form = BaseContractAdminForm
    list_display = [
        'contract_code', 'project', 'contract_type', 'status', 'party_b',
        'sign_date', 'end_date', 'device_count',
        'file_name',
    ]
    list_filter = ['status', 'contract_type', 'project__province', 'project__city', 'deposit_status']
    search_fields = ['contract_code', 'contract_name', 'project__project_name', 'party_b', 'file_name']
    date_hierarchy = 'sign_date'
    # 附件三件套由上传接口写入：手工改 file_path 会指向不存在的文件，
    # 改 file_size/name 则与磁盘上的真实文件不一致
    readonly_fields = [
        'created_at', 'updated_at', 'file_uploaded_at',
        'file_name', 'file_path', 'file_size',
    ]

    fieldsets = [
        ('基础信息', {
            'fields': [
                # 公众号已不落合同表，统一取自项目表；此处不能再列该字段，
                # 否则 admin 表单抛 FieldError（Unknown field wechat_public）
                'project', 'device_count',
            ]
        }),
        ('签约主体', {
            'fields': [
                ('party_a', 'party_b', 'party_c'),
            ]
        }),
        ('合同信息', {
            'fields': [
                'contract_code', 'contract_name',
                ('contract_type', 'status'),
            ]
        }),
        ('日期信息', {
            'fields': [('sign_date', 'start_date', 'end_date')]
        }),
        ('押金相关', {
            'fields': [
                ('deposit_amount', 'deposit_status'),
                ('deposit_paid_date', 'deposit_return_date'),
            ]
        }),
        ('其他', {
            'fields': ['remark']
        }),
        ('合同文件', {
            'fields': [
                'file_name', 'file_path',
                'file_size', 'file_uploaded_at',
            ],
            'classes': ['collapse'],
            'description': '合同扫描件/电子版文件信息',
        }),
        ('系统字段', {
            'fields': [('created_at', 'updated_at')],
            'classes': ['collapse'],
        }),
    ]


@admin.register(CarContract)
class CarContractAdmin(BaseContractAdmin):
    """汽车合同 Admin"""
    pass


@admin.register(BikeContract)
class BikeContractAdmin(BaseContractAdmin):
    """单车合同 Admin"""
    pass


# ============================================================
# 结算管理 Admin
# ============================================================

class BaseSettlementAdmin(admin.ModelAdmin):
    """结算管理通用 Admin"""
    list_display = [
        'project', 'fee_type', 'amount', 'payee_name',
        'payer_name', 'period_start', 'period_end', 'is_paid', 'paid_date',
    ]
    list_filter = ['fee_type', 'is_paid', 'period_start']
    search_fields = [
        'project__project_id', 'project__project_name', 'remark',
        'payment_reference', 'payee_name', 'payer_name',
    ]
    date_hierarchy = 'period_end'
    # 录入人由接口按登录用户写入，后台不允许改写
    readonly_fields = ['created_at', 'updated_at', 'created_by']

    fieldsets = [
        ('基本信息', {
            'fields': [
                'project',
                ('period_start', 'period_end'),
            ]
        }),
        ('费用信息', {
            'fields': [
                ('fee_type', 'amount'),
                ('payee_name', 'payee_bank_name'),
                'payee_bank_account',
            ]
        }),
        ('付款信息', {
            'fields': [
                ('payer_name', 'payer_bank_name'),
                'payer_bank_account',
                ('payment_method', 'payment_reference'),
                ('is_paid', 'paid_date'),
            ]
        }),
        ('备注', {
            'fields': ['remark']
        }),
        ('系统字段', {
            'fields': ['created_by', ('created_at', 'updated_at')],
            'classes': ['collapse'],
        }),
    ]


@admin.register(CarSettlement)
class CarSettlementAdmin(BaseSettlementAdmin):
    """汽车结算 Admin"""
    pass


@admin.register(BikeSettlement)
class BikeSettlementAdmin(BaseSettlementAdmin):
    """单车结算 Admin"""
    pass


# ============================================================
# 项目投入 Admin
# ============================================================

class BaseProjectInvestmentAdmin(admin.ModelAdmin):
    """项目投入通用 Admin"""
    list_display = [
        'project', 'investment_type', 'amount',
        'payee_name', 'payer_name',
        'paid_date',
    ]
    list_filter = ['investment_type', 'paid_date']
    search_fields = [
        'project__project_id', 'project__project_name', 'remark',
        'payment_reference', 'payee_name', 'payer_name',
    ]
    date_hierarchy = 'paid_date'
    # 录入人由接口按登录用户写入，后台不允许改写
    readonly_fields = ['created_at', 'updated_at', 'created_by']

    fieldsets = [
        ('项目信息', {
            'fields': [
                'project',
                'investment_type',
            ]
        }),
        ('金额与日期', {
            'fields': [
                'amount',
                'paid_date',
            ]
        }),
        ('收款方', {
            'fields': [
                ('payee_name', 'payee_bank_name'),
                'payee_bank_account',
            ]
        }),
        ('付款方', {
            'fields': [
                ('payer_name', 'payer_bank_name'),
                'payer_bank_account',
                ('payment_method', 'payment_reference'),
            ]
        }),
        ('备注', {
            'fields': ['remark']
        }),
        ('系统字段', {
            'fields': ['created_by', ('created_at', 'updated_at')],
            'classes': ['collapse'],
        }),
    ]


@admin.register(CarProjectInvestment)
class CarProjectInvestmentAdmin(BaseProjectInvestmentAdmin):
    """汽车项目投入 Admin"""
    pass


@admin.register(BikeProjectInvestment)
class BikeProjectInvestmentAdmin(BaseProjectInvestmentAdmin):
    """单车项目投入 Admin"""
    pass


# ============================================================
# 项目关联文件 Admin
# ============================================================

# ============================================================
# 往来单位 Admin
# ============================================================

@admin.register(BusinessPartner)
class BusinessPartnerAdmin(admin.ModelAdmin):
    """往来单位 Admin"""
    list_display = [
        'name', 'bank_name', 'bank_account', 'is_active',
    ]
    list_filter = ['is_active']
    search_fields = ['name', 'credit_code', 'bank_account']
    readonly_fields = ['created_at', 'updated_at']

    def has_delete_permission(self, request, obj=None):
        """往来单位只允许停用，不允许删除（历史单据依赖这些引用）"""
        return False

    fieldsets = [
        ('基本信息', {
            'fields': [
                'name',
                ('is_active',),
                'credit_code',
            ]
        }),
        ('银行账户', {
            'fields': [
                'bank_name', 'bank_account',
            ]
        }),
        ('联系方式', {
            'fields': [
                'address', 'phone', 'contact_person',
            ]
        }),
        ('备注', {
            'fields': ['remark']
        }),
        ('系统字段', {
            'fields': [('created_at', 'updated_at')],
            'classes': ['collapse'],
        }),
    ]


# ============================================================
# Admin 站点标题
# ============================================================

admin.site.site_header = '充电桩合同与结算管理系统'
admin.site.site_title = '充电桩管理系统'
admin.site.index_title = '系统首页'


# ============================================================
# 操作日志 Admin
# ============================================================

@admin.register(OperationLog)
class OperationLogAdmin(admin.ModelAdmin):
    """操作日志 Admin"""
    list_display = ['username', 'action', 'table_name', 'record_id', 'record_desc', 'ip_address', 'created_at']
    list_filter = ['action', 'table_name', 'created_at']
    # record_id 是整数列，放进 search_fields 会生成 LIKE/icontains，
    # 在 PostgreSQL 上直接类型不匹配 500
    search_fields = ['username', 'record_desc', 'ip_address']
    date_hierarchy = 'created_at'
    readonly_fields = ['user', 'username', 'action', 'table_name', 'record_id', 'record_desc', 'changes', 'ip_address', 'created_at']
    ordering = ['-created_at']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


# ============================================================
# 类型字典 Admin
# ============================================================

@admin.register(BusinessType)
class BusinessTypeAdmin(admin.ModelAdmin):
    """类型字典 Admin —— 业务表存的是外键，改名后历史单据自动同步"""
    list_display = ['name', 'scope', 'sort_order', 'is_active', 'remark', 'updated_at']
    list_editable = ['sort_order', 'is_active']
    list_filter = ['scope', 'is_active']
    search_fields = ['name']
    ordering = ['scope', 'sort_order', 'id']
    readonly_fields = ['created_at', 'updated_at']


# ============================================================
# 项目文件 Admin
# ============================================================

class BaseProjectFileAdmin(admin.ModelAdmin):
    """项目文件通用 Admin"""
    list_display = [
        'title', 'project', 'file_type', 'party_a', 'party_b',
        'file_date', 'valid_until', 'file_name',
    ]
    list_filter = ['file_type', 'file_date']
    search_fields = [
        'title', 'file_no', 'party_a', 'party_b', 'party_c',
        'project__project_name', 'project__project_id',
    ]
    date_hierarchy = 'file_date'
    readonly_fields = ['created_at', 'updated_at', 'file_path', 'file_uploaded_at']

    fieldsets = [
        ('归属', {
            'fields': ['project', 'file_type', 'title', 'file_no'],
        }),
        ('签署信息', {
            'fields': [
                ('party_a', 'party_b'),
                'party_c',
                ('file_date', 'valid_until'),
            ],
        }),
        ('附件', {
            'fields': ['file_name', 'file_path', 'file_size', 'file_uploaded_at'],
        }),
        ('备注', {
            'fields': ['remark'],
        }),
        ('系统字段', {
            'fields': [('created_at', 'updated_at')],
            'classes': ['collapse'],
        }),
    ]


@admin.register(CarProjectFile)
class CarProjectFileAdmin(BaseProjectFileAdmin):
    """汽车项目文件 Admin"""
    pass


@admin.register(BikeProjectFile)
class BikeProjectFileAdmin(BaseProjectFileAdmin):
    """单车项目文件 Admin"""
    pass


# ============================================================
# 杂项备查 Admin
# ============================================================

@admin.register(MiscRecord)
class MiscRecordAdmin(admin.ModelAdmin):
    """杂项备查 Admin — 公司级资料，不关联项目"""
    list_display = [
        'title', 'record_type', 'record_no', 'party_a', 'party_b',
        'sign_date', 'valid_until', 'file_name',
    ]
    list_filter = ['record_type', 'sign_date']
    search_fields = ['title', 'record_no', 'party_a', 'party_b', 'remark']
    date_hierarchy = 'sign_date'
    readonly_fields = ['created_at', 'updated_at', 'file_path', 'file_uploaded_at']

    fieldsets = [
        ('基本信息', {
            'fields': ['record_type', 'title', 'record_no'],
        }),
        ('签署信息', {
            'fields': [
                ('party_a', 'party_b'),
                'party_c',
                ('sign_date', 'valid_until'),
            ],
        }),
        ('附件', {
            'fields': ['file_name', 'file_path', 'file_size', 'file_uploaded_at'],
        }),
        ('备注', {
            'fields': ['remark'],
        }),
        ('系统字段', {
            'fields': [('created_at', 'updated_at')],
            'classes': ['collapse'],
        }),
    ]


# ============================================================
# 用户权限 / 角色 / 密码重置 Admin
# ============================================================

class SuperuserOnlyAdmin(admin.ModelAdmin):
    """用户权限与角色只允许超管维护

    普通 staff 被授予 core.change_userprofile / core.change_role 的 model
    权限后，可以在后台给自己挂角色或直接改权限矩阵 —— 等同于绕过 RBAC
    自我提权，因此这两个模型在后台直接限定超管。
    """

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(UserProfile)
class UserProfileAdmin(SuperuserOnlyAdmin):
    """用户扩展信息 —— 兼容期的旧权限位仍需要后台入口"""
    list_display = ['user', 'real_name', 'department', 'rbac_enabled']
    list_filter = ['rbac_enabled', 'department']
    search_fields = ['user__username', 'real_name', 'phone']
    filter_horizontal = ['roles']
    readonly_fields = ['created_at', 'updated_at']


@admin.register(Role)
class RoleAdmin(SuperuserOnlyAdmin):
    """角色 Admin —— 与前端角色页共用同一份权限矩阵"""
    list_display = ['name', 'code', 'is_system', 'sort_order', 'user_count']
    list_filter = ['is_system']
    search_fields = ['name', 'code']
    readonly_fields = ['created_at', 'updated_at']

    def user_count(self, obj):
        return obj.users.count()

    user_count.short_description = '用户数'


@admin.register(PasswordResetRequest)
class PasswordResetRequestAdmin(admin.ModelAdmin):
    """密码重置申请 —— 处理流程在前端完成，后台只查看与清理"""
    list_display = ['requester', 'status', 'handled_by', 'created_at']
    list_filter = ['status', 'created_at']
    search_fields = ['requester__username', 'reason']
    # 库里存的是签名封装值，后台不展示原始字段，改为解密后只读展示
    exclude = ['temp_password']
    readonly_fields = ['created_at', 'updated_at', 'temp_password_display']

    def temp_password_display(self, obj):
        from .password_reset_api import _reveal_temp_password

        return _reveal_temp_password(obj.temp_password) or '—'

    temp_password_display.short_description = '临时密码'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
