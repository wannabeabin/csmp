from django.contrib import admin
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
# 合同管理 Admin
# ============================================================

class BaseContractAdmin(admin.ModelAdmin):
    """合同管理通用 Admin"""
    list_display = [
        'contract_code', 'project_name', 'contract_type', 'status',
        'party_b', 'sign_date', 'end_date', 'device_count',
    ]
    list_filter = ['status', 'contract_type', 'province', 'city', 'deposit_status']
    search_fields = ['contract_code', 'contract_name', 'project_name', 'party_b', 'salesman']
    date_hierarchy = 'sign_date'
    readonly_fields = ['created_at', 'updated_at']

    fieldsets = [
        ('基础信息', {
            'fields': [
                'project_id', 'project_name',
                ('province', 'city', 'district'),
                'address', 'device_count', 'wechat_public',
            ]
        }),
        ('签约主体', {
            'fields': [('party_a', 'party_b', 'party_c')]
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
            'fields': ['salesman', 'history_contract', 'remark']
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
        'project_name', 'fee_type', 'amount', 'period_start', 'period_end',
        'is_paid', 'paid_date', 'contract_id',
    ]
    list_filter = ['fee_type', 'is_paid', 'period_start']
    search_fields = ['project_name', 'remark']
    date_hierarchy = 'period_end'
    readonly_fields = ['created_at', 'updated_at']

    fieldsets = [
        ('基本信息', {
            'fields': [
                'project_name', 'contract_id',
                ('period_start', 'period_end'),
            ]
        }),
        ('费用信息', {
            'fields': [
                ('fee_type', 'amount'),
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
    list_display = ['document_name', 'document_type', 'document_no', 'sign_date', 'issuing_authority', 'quick_code']
    list_filter = ['document_type', 'sign_date']
    search_fields = ['document_name', 'document_no', 'quick_code', 'issuing_authority']
    date_hierarchy = 'sign_date'
    inlines = [ProjectDocumentLinkInline]
    readonly_fields = ['created_at', 'updated_at']

    fieldsets = [
        ('文件信息', {
            'fields': [
                'document_name', 'document_type', 'document_no',
                'sign_date', 'issuing_authority',
            ]
        }),
        ('文件存储', {
            'fields': ['file_path', 'quick_code']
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
    list_display = ['title', 'record_type', 'record_no', 'sign_date', 'counterparty', 'quick_code']
    list_filter = ['record_type', 'sign_date']
    search_fields = ['title', 'record_no', 'quick_code', 'counterparty']
    date_hierarchy = 'sign_date'
    readonly_fields = ['created_at', 'updated_at']

    fieldsets = [
        ('基本信息', {
            'fields': [
                'title', 'record_type', 'record_no',
                'sign_date', 'counterparty',
            ]
        }),
        ('文件存储', {
            'fields': ['file_path', 'quick_code']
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
