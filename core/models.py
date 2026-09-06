from django.db import models
from django.contrib.auth.models import User
from decimal import Decimal


# ============================================================
# 合同表抽象基类
# ============================================================

class BaseContract(models.Model):
    """合同表抽象基类 — 汽车合同、单车合同共用字段"""

    CONTRACT_TYPE_CHOICES = [
        ('项目合同', '项目合同'),
        ('框架协议', '框架协议'),
        ('补充协议', '补充协议'),
        ('施工', '施工'),
        ('借款', '借款'),
        ('通知', '通知'),
        ('撤场转让', '撤场转让'),
    ]

    STATUS_CHOICES = [
        ('待签约', '待签约'),
        ('进行中', '进行中'),
        ('运营中', '运营中'),
        ('已结束', '已结束'),
        ('已终止', '已终止'),
        ('已撤场', '已撤场'),
        ('无限期', '无限期'),
    ]

    SHARE_MODE_CHOICES = [
        ('消费', '消费分成'),
        ('固定管理费', '固定管理费'),
        ('无', '无'),
    ]

    SHARE_FORM_CHOICES = [
        ('线上分成', '线上分成'),
        ('线下分成', '线下分成'),
        ('无', '无'),
    ]

    DEPOSIT_STATUS_CHOICES = [
        ('未支付', '未支付'),
        ('已支付', '已支付'),
        ('已退还', '已退还'),
    ]

    # 基础信息
    project_id = models.CharField('项目ID', max_length=50, blank=True, null=True)
    project_name = models.CharField('小区名称', max_length=100)
    province = models.CharField('省份', max_length=30, blank=True, null=True)
    city = models.CharField('城市', max_length=30, blank=True, null=True)
    district = models.CharField('区县', max_length=30, blank=True, null=True)
    address = models.CharField('详细地址', max_length=200, blank=True, null=True)
    device_count = models.IntegerField('设备数量', default=0)
    wechat_public = models.CharField('所属公众号', max_length=50, blank=True, null=True)

    # 签约主体
    party_a = models.CharField('甲方', max_length=100, blank=True, null=True)
    party_b = models.CharField('乙方', max_length=100, blank=True, null=True)
    party_c = models.CharField('丙方', max_length=100, blank=True, null=True)

    # 合同信息
    contract_code = models.CharField('合同编号', max_length=50)
    contract_name = models.CharField('合同名称', max_length=200, blank=True, null=True)
    contract_type = models.CharField(
        '合同类型', max_length=30, choices=CONTRACT_TYPE_CHOICES, default='项目合同'
    )
    status = models.CharField(
        '状态', max_length=20, choices=STATUS_CHOICES, default='待签约'
    )

    # 日期相关
    sign_date = models.DateField('签订日期', blank=True, null=True)
    start_date = models.DateField('开始日期', blank=True, null=True)
    end_date = models.DateField('结束日期', blank=True, null=True)

    # 费用结算标准
    electricity_standard = models.CharField('电费结算标准', max_length=100, blank=True, null=True)
    site_standard = models.CharField('场地费结算标准', max_length=100, blank=True, null=True)
    service_standard = models.CharField('服务费结算标准', max_length=100, blank=True, null=True)
    settlement_standard = models.CharField('结算规则说明', max_length=200, blank=True, null=True)

    # 分成相关
    share_mode = models.CharField(
        '分成模式', max_length=30, choices=SHARE_MODE_CHOICES, blank=True, null=True
    )
    share_form = models.CharField(
        '分成形式', max_length=20, choices=SHARE_FORM_CHOICES, blank=True, null=True
    )
    share_ratio = models.DecimalField(
        '分成比例', max_digits=8, decimal_places=4, default=Decimal('0')
    )

    # 押金相关
    deposit_amount = models.DecimalField(
        '押金金额', max_digits=12, decimal_places=2, default=Decimal('0')
    )
    deposit_status = models.CharField(
        '押金状态', max_length=20, choices=DEPOSIT_STATUS_CHOICES, default='未支付'
    )
    deposit_paid_date = models.DateField('押金支付日期', blank=True, null=True)
    deposit_return_date = models.DateField('押金退还日期', blank=True, null=True)

    # 人员与历史
    salesman = models.CharField('业务员', max_length=50, blank=True, null=True)
    history_contract = models.CharField('历史合同编号', max_length=50, blank=True, null=True)

    # 备注
    remark = models.TextField('备注', blank=True, null=True)

    # 系统字段
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        abstract = True
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['project_name']),
            models.Index(fields=['contract_code']),
            models.Index(fields=['status']),
            models.Index(fields=['city']),
            models.Index(fields=['end_date']),
            models.Index(fields=['project_id']),
        ]

    def __str__(self):
        return f'{self.contract_code} - {self.project_name}'


class CarContract(BaseContract):
    """汽车充电桩合同表"""
    class Meta:
        db_table = 'car_contracts'
        verbose_name = '汽车合同'
        verbose_name_plural = '汽车合同'
        indexes = [
            models.Index(fields=['project_name']),
            models.Index(fields=['contract_code']),
            models.Index(fields=['status']),
            models.Index(fields=['city']),
            models.Index(fields=['end_date']),
            models.Index(fields=['project_id']),
        ]


class BikeContract(BaseContract):
    """单车/电单车充电桩合同表"""
    class Meta:
        db_table = 'bike_contracts'
        verbose_name = '单车合同'
        verbose_name_plural = '单车合同'
        indexes = [
            models.Index(fields=['project_name']),
            models.Index(fields=['contract_code']),
            models.Index(fields=['status']),
            models.Index(fields=['city']),
            models.Index(fields=['end_date']),
            models.Index(fields=['project_id']),
        ]


# ============================================================
# 结算表抽象基类
# ============================================================

class BaseSettlement(models.Model):
    """结算表抽象基类 — 汽车结算、单车结算共用字段"""

    FEE_TYPE_CHOICES = [
        ('电费', '电费'),
        ('服务费', '服务费'),
        ('场地费', '场地费'),
        ('分成', '分成'),
        ('押金', '押金'),
        ('其他', '其他'),
    ]

    contract_id = models.IntegerField('关联合同ID', blank=True, null=True)
    project_name = models.CharField('小区名称', max_length=100)
    period_start = models.DateField('结算开始日期')
    period_end = models.DateField('结算结束日期')
    fee_type = models.CharField('费用类型', max_length=30, choices=FEE_TYPE_CHOICES)
    amount = models.DecimalField('金额', max_digits=12, decimal_places=2)
    is_paid = models.BooleanField('是否已付', default=False)
    paid_date = models.DateField('付款日期', blank=True, null=True)
    remark = models.TextField('备注', blank=True, null=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        db_constraint=False,
        verbose_name='录入人',
    )

    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        abstract = True
        ordering = ['-period_end', '-created_at']
        indexes = [
            models.Index(fields=['project_name']),
            models.Index(fields=['fee_type']),
            models.Index(fields=['project_name', 'fee_type']),
            models.Index(fields=['period_start']),
            models.Index(fields=['is_paid']),
            models.Index(fields=['contract_id']),
        ]

    def __str__(self):
        return f'{self.project_name} - {self.fee_type} - {self.amount}'


class CarSettlement(BaseSettlement):
    """汽车合同结算表"""
    class Meta:
        db_table = 'car_settlements'
        verbose_name = '汽车结算'
        verbose_name_plural = '汽车结算'
        indexes = [
            models.Index(fields=['project_name']),
            models.Index(fields=['fee_type']),
            models.Index(fields=['project_name', 'fee_type']),
            models.Index(fields=['period_start']),
            models.Index(fields=['is_paid']),
            models.Index(fields=['contract_id']),
        ]


class BikeSettlement(BaseSettlement):
    """单车合同结算表"""
    class Meta:
        db_table = 'bike_settlements'
        verbose_name = '单车结算'
        verbose_name_plural = '单车结算'
        indexes = [
            models.Index(fields=['project_name']),
            models.Index(fields=['fee_type']),
            models.Index(fields=['project_name', 'fee_type']),
            models.Index(fields=['period_start']),
            models.Index(fields=['is_paid']),
            models.Index(fields=['contract_id']),
        ]


# ============================================================
# 项目关联文件
# ============================================================

class ProjectDocumentMain(models.Model):
    """项目关联文件主表"""

    document_name = models.CharField('文件名称', max_length=200)
    document_type = models.CharField('文件性质', max_length=50, blank=True, null=True)
    document_no = models.CharField('文件编号', max_length=50, blank=True, null=True)
    sign_date = models.DateField('签署/出具日期', blank=True, null=True)
    issuing_authority = models.CharField('出具单位', max_length=100, blank=True, null=True)
    file_path = models.FileField('电子文件', upload_to='project_docs/', blank=True, null=True)
    quick_code = models.CharField('快速查询码', max_length=50, blank=True, null=True)
    remark = models.TextField('备注', blank=True, null=True)

    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'project_documents_main'
        verbose_name = '项目关联文件'
        verbose_name_plural = '项目关联文件'
        ordering = ['-created_at']

    def __str__(self):
        return self.document_name


class ProjectDocumentLink(models.Model):
    """项目关联文件-小区关联表（多对多）"""

    document = models.ForeignKey(
        ProjectDocumentMain,
        on_delete=models.CASCADE,
        related_name='project_links',
        db_constraint=False,
        verbose_name='关联文件',
    )
    project_name = models.CharField('小区名称', max_length=100)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        db_table = 'project_document_links'
        verbose_name = '文件-小区关联'
        verbose_name_plural = '文件-小区关联'
        indexes = [
            models.Index(fields=['document']),
            models.Index(fields=['project_name']),
        ]

    def __str__(self):
        return f'{self.document.document_name} → {self.project_name}'


# ============================================================
# 杂项备查
# ============================================================

class MiscellaneousRecord(models.Model):
    """杂项备查表"""

    record_type = models.CharField('记录类型', max_length=30, blank=True, null=True)
    title = models.CharField('标题', max_length=200)
    record_no = models.CharField('编号', max_length=50, blank=True, null=True)
    sign_date = models.DateField('日期', blank=True, null=True)
    counterparty = models.CharField('对方单位', max_length=100, blank=True, null=True)
    file_path = models.FileField('电子文件', upload_to='misc/', blank=True, null=True)
    quick_code = models.CharField('快速查询码', max_length=50, blank=True, null=True)
    remark = models.TextField('备注', blank=True, null=True)

    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'miscellaneous_records'
        verbose_name = '杂项备查'
        verbose_name_plural = '杂项备查'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['record_type']),
            models.Index(fields=['sign_date']),
            models.Index(fields=['quick_code']),
        ]

    def __str__(self):
        return self.title


# ============================================================
# 用户权限扩展
# ============================================================

class UserProfile(models.Model):
    """用户扩展信息 — 页面权限配置"""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='profile',
        db_constraint=False,
        verbose_name='用户',
    )
    real_name = models.CharField('真实姓名', max_length=50, blank=True, null=True)
    phone = models.CharField('手机号', max_length=20, blank=True, null=True)

    # 页面权限（布尔值，True=可访问）
    can_view_dashboard = models.BooleanField('查看首页看板', default=True)
    can_view_car_contracts = models.BooleanField('查看汽车合同', default=True)
    can_edit_car_contracts = models.BooleanField('编辑汽车合同', default=True)
    can_view_bike_contracts = models.BooleanField('查看单车合同', default=True)
    can_edit_bike_contracts = models.BooleanField('编辑单车合同', default=True)
    can_view_car_settlements = models.BooleanField('查看汽车结算', default=True)
    can_edit_car_settlements = models.BooleanField('编辑汽车结算', default=True)
    can_view_bike_settlements = models.BooleanField('查看单车结算', default=True)
    can_edit_bike_settlements = models.BooleanField('编辑单车结算', default=True)
    can_view_documents = models.BooleanField('查看项目文件', default=True)
    can_edit_documents = models.BooleanField('编辑项目文件', default=True)
    can_view_misc = models.BooleanField('查看杂项备查', default=True)
    can_edit_misc = models.BooleanField('编辑杂项备查', default=True)
    can_import = models.BooleanField('批量导入', default=True)
    can_export = models.BooleanField('导出Excel', default=True)
    can_manage_users = models.BooleanField('用户管理', default=False)
    can_view_payback = models.BooleanField('回本预测', default=False)

    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'user_profiles'
        verbose_name = '用户扩展'
        verbose_name_plural = '用户扩展'

    def __str__(self):
        return f'{self.user.username} - {self.real_name or ""}'

    def get_permissions(self):
        """返回权限字典"""
        return {
            'can_view_dashboard': self.can_view_dashboard,
            'can_view_car_contracts': self.can_view_car_contracts,
            'can_edit_car_contracts': self.can_edit_car_contracts,
            'can_view_bike_contracts': self.can_view_bike_contracts,
            'can_edit_bike_contracts': self.can_edit_bike_contracts,
            'can_view_car_settlements': self.can_view_car_settlements,
            'can_edit_car_settlements': self.can_edit_car_settlements,
            'can_view_bike_settlements': self.can_view_bike_settlements,
            'can_edit_bike_settlements': self.can_edit_bike_settlements,
            'can_view_documents': self.can_view_documents,
            'can_edit_documents': self.can_edit_documents,
            'can_view_misc': self.can_view_misc,
            'can_edit_misc': self.can_edit_misc,
            'can_import': self.can_import,
            'can_export': self.can_export,
            'can_manage_users': self.can_manage_users,
            'can_view_payback': self.can_view_payback,
        }


# ============================================================
# 密码重置申请
# ============================================================

class PasswordResetRequest(models.Model):
    """密码重置申请 — 普通用户向管理员申请重置密码"""

    STATUS_CHOICES = [
        ('pending', '待处理'),
        ('approved', '已重置'),
        ('rejected', '已拒绝'),
    ]

    requester = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='password_reset_requests',
        db_constraint=False,
        verbose_name='申请人',
    )
    reason = models.TextField('申请原因', max_length=500, blank=True, null=True)
    status = models.CharField('状态', max_length=20, choices=STATUS_CHOICES, default='pending')

    # 处理结果
    temp_password = models.CharField('临时密码', max_length=50, blank=True, null=True)
    handled_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        db_constraint=False,
        verbose_name='处理人',
    )
    handled_at = models.DateTimeField('处理时间', blank=True, null=True)
    handle_remark = models.TextField('处理备注', max_length=200, blank=True, null=True)

    created_at = models.DateTimeField('申请时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'password_reset_requests'
        verbose_name = '密码重置申请'
        verbose_name_plural = '密码重置申请'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['requester']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f'{self.requester.username} - {self.get_status_display()}'

