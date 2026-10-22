from django.contrib import admin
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
    SettlementFeeType,
)


# ============================================================
# 项目管理 Admin
# ============================================================

class BaseProjectAdmin(admin.ModelAdmin):
    """项目主数据通用 Admin"""
    list_display = [
        'project_id', 'project_name', 'platform_tag', 'cooperation_mode',
        'city', 'status', 'built_at', 'is_active',
    ]
    list_filter = ['status', 'is_active', 'city']
    search_fields = ['project_id', 'project_name', 'platform_tag', 'address']
    readonly_fields = ['created_at', 'updated_at']
    fieldsets = [
        ('平台信息', {
            'fields': ['project_id', 'project_name', 'platform_tag', 'cooperation_mode']
        }),
        ('地址', {
            'fields': [('province', 'city', 'district'), 'address']
        }),
        ('生命周期', {
            'fields': [('status', 'is_active'), ('built_at', 'end_at')]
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

class BaseContractAdmin(admin.ModelAdmin):
    """合同管理通用 Admin"""
    list_display = [
        'contract_code', 'project', 'contract_type', 'status',
        'department', 'project_owner', 'party_b',
        'sign_date', 'end_date', 'device_count',
        'contract_file_name',
    ]
    list_filter = ['status', 'contract_type', 'project__province', 'project__city', 'deposit_status', 'department']
    search_fields = ['contract_code', 'contract_name', 'project__project_name', 'party_b', 'salesman', 'project_owner', 'contract_file_name']
    date_hierarchy = 'sign_date'
    readonly_fields = ['created_at', 'updated_at', 'contract_file_uploaded_at']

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
        ('费用结算标准', {
            'fields': [
                'electricity_standard', 'site_standard',
                'service_standard', 'settlement_standard',
            ]
        }),
        ('分成相关', {
            'fields': [
                ('share_mode', 'share_form', 'share_ratio'),
            ]
        }),
        ('押金相关', {
            'fields': [
                ('deposit_amount', 'deposit_status'),
                ('deposit_paid_date', 'deposit_return_date'),
            ]
        }),
        ('其他', {
            'fields': ['department', 'project_owner', 'salesman', 'history_contract', 'remark']
        }),
        ('合同文件', {
            'fields': [
                'contract_file_name', 'contract_file_path',
                'contract_file_size', 'contract_file_uploaded_at',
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
        'project', 'fee_type', 'amount', 'payee_partner',
        'payer_partner', 'period_start', 'period_end', 'is_paid', 'paid_date',
    ]
    list_filter = ['fee_type', 'is_paid', 'period_start']
    search_fields = ['project__project_id', 'project__project_name', 'remark', 'payment_reference']
    date_hierarchy = 'period_end'
    readonly_fields = ['created_at', 'updated_at']

    fieldsets = [
        ('基本信息', {
            'fields': [
                'project',
                'contract_id',
                ('period_start', 'period_end'),
            ]
        }),
        ('费用信息', {
            'fields': [
                ('fee_type', 'amount'),
                'payee_partner',
            ]
        }),
        ('付款信息', {
            'fields': [
                'payer_partner',
                ('payment_method', 'payment_reference'),
                'payer_account_tail',
                ('is_paid', 'paid_date'),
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
        'payee_partner', 'payer_partner',
        'investment_date', 'paid_date',
        'contract_id',
    ]
    list_filter = ['investment_type', 'investment_date', 'paid_date']
    search_fields = ['project__project_id', 'project__project_name', 'remark', 'payment_reference']
    date_hierarchy = 'investment_date'
    readonly_fields = ['created_at', 'updated_at']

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
                ('investment_date', 'paid_date'),
            ]
        }),
        ('收款方', {
            'fields': [
                'payee_partner',
            ]
        }),
        ('支付方', {
            'fields': [
                'payer_partner',
                ('payment_method', 'payment_reference'),
                'payer_account_tail',
            ]
        }),
        ('关联', {
            'fields': ['contract_id']
        }),
        ('备注', {
            'fields': ['remark']
        }),
        ('系统字段', {
            'fields': [('created_at', 'updated_at')],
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

class ProjectDocumentLinkInline(admin.TabularInline):
    """文件-小区关联 内联编辑"""
    model = ProjectDocumentLink
    extra = 1
    fields = ['project_name']


@admin.register(ProjectDocumentMain)
class ProjectDocumentMainAdmin(admin.ModelAdmin):
    """项目关联文件 Admin"""
    list_display = ['document_name', 'document_type', 'document_no', 'sign_date', 'issuing_authority', 'file_name', 'file_uploaded_at', 'quick_code']
    list_filter = ['document_type', 'sign_date']
    search_fields = ['document_name', 'document_no', 'quick_code', 'issuing_authority']
    date_hierarchy = 'sign_date'
    inlines = [ProjectDocumentLinkInline]
    readonly_fields = ['created_at', 'updated_at', 'file_name', 'file_path', 'file_size', 'file_uploaded_at']

    fieldsets = [
        ('文件信息', {
            'fields': [
                'document_name', 'document_type', 'document_no',
                'sign_date', 'issuing_authority',
            ]
        }),
        ('文件存储', {
            'fields': ['file_name', 'file_path', 'file_size', 'file_uploaded_at', 'quick_code']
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
# 杂项备查 Admin
# ============================================================

@admin.register(MiscellaneousRecord)
class MiscellaneousRecordAdmin(admin.ModelAdmin):
    """杂项备查 Admin"""
    list_display = ['title', 'record_type', 'record_no', 'sign_date', 'counterparty', 'file_name', 'file_uploaded_at', 'quick_code']
    list_filter = ['record_type', 'sign_date']
    search_fields = ['title', 'record_no', 'quick_code', 'counterparty']
    date_hierarchy = 'sign_date'
    readonly_fields = ['created_at', 'updated_at', 'file_name', 'file_path', 'file_size', 'file_uploaded_at']

    fieldsets = [
        ('基本信息', {
            'fields': [
                'title', 'record_type', 'record_no',
                'sign_date', 'counterparty',
            ]
        }),
        ('文件存储', {
            'fields': ['file_name', 'file_path', 'file_size', 'file_uploaded_at', 'quick_code']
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
# 往来单位 Admin
# ============================================================

@admin.register(BusinessPartner)
class BusinessPartnerAdmin(admin.ModelAdmin):
    """往来单位 Admin"""
    list_display = [
        'name', 'short_name', 'account_label',
        'bank_name', 'bank_account', 'is_active',
    ]
    list_filter = ['is_active']
    search_fields = ['name', 'short_name', 'account_label', 'credit_code', 'bank_account']
    readonly_fields = ['created_at', 'updated_at']

    fieldsets = [
        ('基本信息', {
            'fields': [
                'name', 'short_name', 'account_label',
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
    search_fields = ['username', 'record_desc', 'record_id', 'ip_address']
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
# 费用类型字典 Admin
# ============================================================

@admin.register(SettlementFeeType)
class SettlementFeeTypeAdmin(admin.ModelAdmin):
    """费用类型 Admin —— 名称建立后不建议改名，避免历史单据对不上"""
    list_display = ['name', 'sort_order', 'is_active', 'remark', 'updated_at']
    list_editable = ['sort_order', 'is_active']
    search_fields = ['name']
    ordering = ['sort_order', 'id']
    readonly_fields = ['created_at', 'updated_at']

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None:
            fields.append('name')
        return fields
