from django.db import models
from django.contrib.auth.models import User
from django.core.exceptions import ObjectDoesNotExist
from django.core.validators import MinValueValidator
from decimal import Decimal


# ============================================================
# 往来单位
# ============================================================

class BusinessPartner(models.Model):
    """往来单位 — 公司账户信息登记表，不区分收付角色，角色由引用方字段位置决定"""

    name = models.CharField('公司名称', max_length=200)
    short_name = models.CharField('简称', max_length=50, blank=True, null=True)
    account_label = models.CharField('账户标签', max_length=50, blank=True, null=True, help_text='如：基本户、一般户、农行账户等')
    credit_code = models.CharField('统一社会信用代码', max_length=50, blank=True, null=True)
    bank_name = models.CharField('开户行', max_length=200, blank=True, null=True)
    bank_account = models.CharField('账号', max_length=50, blank=True, null=True)
    address = models.CharField('公司地址', max_length=200, blank=True, null=True)
    phone = models.CharField('联系电话', max_length=30, blank=True, null=True)
    contact_person = models.CharField('联系人', max_length=50, blank=True, null=True)
    remark = models.TextField('备注', blank=True, null=True)
    is_active = models.BooleanField('启用', default=True)

    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'business_partners'
        verbose_name = '往来单位'
        verbose_name_plural = '往来单位'
        ordering = ['name', 'account_label']
        indexes = [
            models.Index(fields=['name']),
            models.Index(fields=['is_active']),
            models.Index(fields=['short_name']),
            models.Index(fields=['bank_account']),
        ]

    def __str__(self):
        label = f'（{self.account_label}）' if self.account_label else ''
        if self.short_name:
            return f'{self.short_name}{label} - {self.name}'
        return f'{self.name}{label}'


# ============================================================
# 项目（小区）主数据抽象基类
# ============================================================

class BaseProject(models.Model):
    """项目（小区）主数据抽象基类 — 汽车、单车各一张表

    合同、结算、项目投入均以 project_id 关联本表，小区名称与省市区地址
    统一在此维护，业务表不再冗余存储，避免多表录入不一致。

    两条业务线在平台上各自建站、独立发号，project_id 属于两套独立号段：
    不同表之间的 project_id 数值相同不代表同一小区，也无需跨表关联。
    """

    STATUS_CHOICES = [
        ('运营中', '运营中'),
        ('已撤场', '已撤场'),
    ]

    # 平台信息
    project_id = models.CharField(
        '小区ID', max_length=50, unique=True, null=True, blank=True,
        help_text='平台建站生成的小区ID，纯数字；未接入平台的临时项目留空',
    )
    project_name = models.CharField('小区名称', max_length=100)

    # 自定义标记
    platform_tag = models.CharField(
        '标识', max_length=50, blank=True, null=True,
        help_text='平台标识，允许重复；未填写表示未设置',
    )
    cooperation_mode = models.CharField(
        '合作模式', max_length=30, blank=True, null=True,
        help_text='自行标记的合作方式；未填写表示未设置',
    )
    wechat_public = models.CharField(
        '公众号', max_length=50, blank=True, null=True,
        help_text='平台公众号，如 66物联',
    )
    operating_company = models.CharField(
        '运营公司', max_length=100, blank=True, null=True,
        help_text='平台上的运营公司主体',
    )

    # 地址
    province = models.CharField('省份', max_length=30, blank=True, null=True)
    city = models.CharField('城市', max_length=30, blank=True, null=True)
    district = models.CharField('区县', max_length=30, blank=True, null=True)
    address = models.CharField('详细地址', max_length=200, blank=True, null=True)

    # 生命周期
    status = models.CharField(
        '状态', max_length=20, choices=STATUS_CHOICES, default='运营中'
    )
    built_at = models.DateTimeField(
        '建站时间', blank=True, null=True,
        help_text='与平台系统建站时间保持一致，格式 2023-12-09 09:38:47',
    )
    end_at = models.DateTimeField('撤场时间', blank=True, null=True)

    # 责任人：数据范围取「本人 / 本部门」时按此字段过滤
    owner = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', db_constraint=False, verbose_name='项目负责人',
        help_text='用于数据范围控制：本人只看自己负责的项目，本部门看同部门负责的项目',
    )

    # 系统
    is_active = models.BooleanField('启用', default=True)
    remark = models.TextField('备注', blank=True, null=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        abstract = True
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['project_id']),
            models.Index(fields=['project_name']),
            models.Index(fields=['status']),
            models.Index(fields=['city']),
            models.Index(fields=['is_active']),
            models.Index(fields=['wechat_public']),
            models.Index(fields=['operating_company']),
            models.Index(fields=['owner']),
        ]

    def __str__(self):
        return self.project_name


class CarProject(BaseProject):
    """汽车充电桩项目（小区）表"""

    class Meta(BaseProject.Meta):
        db_table = 'car_projects'
        verbose_name = '汽车项目'
        verbose_name_plural = '汽车项目'


class BikeProject(BaseProject):
    """单车/电单车充电桩项目（小区）表"""

    class Meta(BaseProject.Meta):
        db_table = 'bike_projects'
        verbose_name = '单车项目'
        verbose_name_plural = '单车项目'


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
        ('运营中', '运营中'),
        ('已撤场', '已撤场'),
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

    # 基础信息（小区名称、省市区、地址统一由项目表维护）
    device_count = models.IntegerField(
        '设备数量', default=0, validators=[MinValueValidator(0)]
    )

    # 签约主体
    party_a = models.CharField('甲方（付款方）', max_length=100, blank=True, null=True)
    party_b = models.CharField('乙方（收款方）', max_length=100, blank=True, null=True)
    party_c = models.CharField('丙方', max_length=100, blank=True, null=True)

    # 合同信息
    contract_code = models.CharField('合同编号', max_length=50)
    contract_name = models.CharField('合同名称', max_length=200, blank=True, null=True)
    contract_type = models.CharField(
        '合同类型', max_length=30, choices=CONTRACT_TYPE_CHOICES, default='项目合同'
    )
    status = models.CharField(
        '状态', max_length=20, choices=STATUS_CHOICES, default='运营中'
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
        '分成比例', max_digits=8, decimal_places=4, default=Decimal('0'),
        validators=[MinValueValidator(Decimal('0'))],
    )

    # 押金相关
    deposit_amount = models.DecimalField(
        '押金金额', max_digits=12, decimal_places=2, default=Decimal('0'),
        validators=[MinValueValidator(Decimal('0'))],
    )
    deposit_status = models.CharField(
        '押金状态', max_length=20, choices=DEPOSIT_STATUS_CHOICES, default='未支付'
    )
    deposit_paid_date = models.DateField('押金支付日期', blank=True, null=True)
    deposit_return_date = models.DateField('押金退还日期', blank=True, null=True)

    # 人员与历史
    department = models.CharField('部门', max_length=50, blank=True, null=True)
    project_owner = models.CharField('项目负责人', max_length=50, blank=True, null=True)
    salesman = models.CharField('业务员', max_length=50, blank=True, null=True)
    history_contract = models.CharField('历史合同编号', max_length=50, blank=True, null=True)

    # 合同文件
    contract_file_name = models.CharField('合同文件名', max_length=255, blank=True, null=True,
                                         help_text='用户上传时的原始文件名')
    contract_file_path = models.CharField('合同文件路径', max_length=500, blank=True, null=True,
                                          help_text='存储路径（相对 MEDIA_ROOT），UUID 命名防重名')
    contract_file_size = models.BigIntegerField('合同文件大小', blank=True, null=True,
                                                help_text='文件大小（字节）')
    contract_file_uploaded_at = models.DateTimeField('合同文件上传时间', blank=True, null=True)

    # 备注
    remark = models.TextField('备注', blank=True, null=True)

    # 系统字段
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        abstract = True
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['contract_code']),
            models.Index(fields=['status']),
            models.Index(fields=['end_date']),
        ]

    @property
    def project_name(self):
        """项目名称（只读，来源于项目表，供日志描述与导出复用）

        外键是 db_constraint=False 的软约束，历史脏数据可能指向已不存在的
        项目；这里吞掉异常，避免整张列表因为一条坏数据直接 500。
        """
        if not self.project_id:
            return ''
        try:
            return self.project.project_name
        except ObjectDoesNotExist:
            return ''

    @property
    def wechat_public(self):
        """公众号（只读，统一取自项目表）"""
        if not self.project_id:
            return None
        try:
            return self.project.wechat_public
        except ObjectDoesNotExist:
            return None

    def __str__(self):
        return f'{self.contract_code} - {self.project_name}'


class CarContract(BaseContract):
    """汽车充电桩合同表"""

    project = models.ForeignKey(
        CarProject,
        to_field='project_id',
        on_delete=models.PROTECT,
        db_constraint=False,
        related_name='contracts',
        verbose_name='项目',
        help_text='关联汽车项目表，小区名称与地址统一取自项目表',
    )

    class Meta(BaseContract.Meta):
        db_table = 'car_contracts'
        verbose_name = '汽车合同'
        verbose_name_plural = '汽车合同'
        indexes = [
            models.Index(fields=['contract_code']),
            models.Index(fields=['status']),
            models.Index(fields=['end_date']),
        ]


class BikeContract(BaseContract):
    """单车/电单车充电桩合同表"""

    project = models.ForeignKey(
        BikeProject,
        to_field='project_id',
        on_delete=models.PROTECT,
        db_constraint=False,
        related_name='contracts',
        verbose_name='项目',
        help_text='关联单车项目表，小区名称与地址统一取自项目表',
    )

    class Meta(BaseContract.Meta):
        db_table = 'bike_contracts'
        verbose_name = '单车合同'
        verbose_name_plural = '单车合同'
        indexes = [
            models.Index(fields=['contract_code']),
            models.Index(fields=['status']),
            models.Index(fields=['end_date']),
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
    period_start = models.DateField('结算开始日期')
    period_end = models.DateField('结算结束日期')
    fee_type = models.CharField('费用类型', max_length=30, choices=FEE_TYPE_CHOICES)

    # 金额（通用字段，用于统计汇总）
    amount = models.DecimalField(
        '金额', max_digits=12, decimal_places=2, default=0,
        validators=[MinValueValidator(Decimal('0'))],
    )

    # ---- 计算过程字段（全部可选，按项目结算方式选用）----
    previous_reading = models.DecimalField(
        '上期读数', max_digits=12, decimal_places=2, blank=True, null=True,
    )
    current_reading = models.DecimalField(
        '本期读数', max_digits=12, decimal_places=2, blank=True, null=True,
    )
    usage_amount = models.DecimalField(
        '用量', max_digits=12, decimal_places=2, blank=True, null=True,
        help_text='用电量/使用量，可由本期读数-上期读数自动计算',
    )
    electricity_unit_price = models.DecimalField(
        '电费单价', max_digits=8, decimal_places=4, blank=True, null=True,
        validators=[MinValueValidator(Decimal('0'))],
    )
    electricity_amount = models.DecimalField(
        '电费金额', max_digits=12, decimal_places=2, blank=True, null=True,
        validators=[MinValueValidator(Decimal('0'))],
    )
    service_unit_price = models.DecimalField(
        '服务费单价', max_digits=8, decimal_places=4, blank=True, null=True,
        validators=[MinValueValidator(Decimal('0'))],
    )
    service_amount = models.DecimalField(
        '服务费金额', max_digits=12, decimal_places=2, blank=True, null=True,
        validators=[MinValueValidator(Decimal('0'))],
    )
    service_share_amount = models.DecimalField(
        '服务费分成金额', max_digits=12, decimal_places=2, blank=True, null=True,
        validators=[MinValueValidator(Decimal('0'))],
    )

    payee_partner = models.ForeignKey(
        BusinessPartner,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        db_constraint=False,
        verbose_name='收款方（往来单位）',
    )
    is_paid = models.BooleanField('是否已付', default=False)
    paid_date = models.DateField('付款日期', blank=True, null=True)

    # ---- 支付方信息（v1.9 新增）----
    payer_partner = models.ForeignKey(
        BusinessPartner,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        db_constraint=False,
        verbose_name='支付方（往来单位）',
        help_text='关联往来单位，自动带出付款方公司名、银行、账号',
    )
    payment_method = models.CharField(
        '付款方式', max_length=20, blank=True, null=True,
        help_text='银行转账/微信/支付宝/现金/其他',
    )
    payment_reference = models.CharField(
        '付款流水号', max_length=100, blank=True, null=True,
        help_text='银行回单号/交易流水号，用于对账查证',
    )
    payer_account_tail = models.CharField(
        '付款账号末四位', max_length=20, blank=True, null=True,
        help_text='记录从哪个账号付出，末四位足够识别且不暴露完整账号',
    )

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
            models.Index(fields=['fee_type']),
            models.Index(fields=['period_start']),
            models.Index(fields=['is_paid']),
            models.Index(fields=['contract_id']),
            models.Index(fields=['payee_partner']),
            models.Index(fields=['payer_partner']),
        ]

    @property
    def project_name(self):
        if not self.project_id:
            return ''
        try:
            return self.project.project_name
        except ObjectDoesNotExist:
            return ''

    def __str__(self):
        return f'{self.project_name} - {self.fee_type} - {self.amount}'


class CarSettlement(BaseSettlement):
    """汽车合同结算表"""

    project = models.ForeignKey(
        CarProject,
        to_field='project_id',
        on_delete=models.PROTECT,
        db_constraint=False,
        related_name='settlements',
        verbose_name='项目',
    )

    class Meta(BaseSettlement.Meta):
        db_table = 'car_settlements'
        verbose_name = '汽车结算'
        verbose_name_plural = '汽车结算'
        indexes = [
            models.Index(fields=['fee_type']),
            models.Index(fields=['period_start']),
            models.Index(fields=['is_paid']),
            models.Index(fields=['contract_id']),
            models.Index(fields=['payee_partner']),
            models.Index(fields=['payer_partner']),
        ]


class BikeSettlement(BaseSettlement):
    """单车合同结算表"""

    project = models.ForeignKey(
        BikeProject,
        to_field='project_id',
        on_delete=models.PROTECT,
        db_constraint=False,
        related_name='settlements',
        verbose_name='项目',
    )

    class Meta(BaseSettlement.Meta):
        db_table = 'bike_settlements'
        verbose_name = '单车结算'
        verbose_name_plural = '单车结算'
        indexes = [
            models.Index(fields=['fee_type']),
            models.Index(fields=['period_start']),
            models.Index(fields=['is_paid']),
            models.Index(fields=['contract_id']),
            models.Index(fields=['payee_partner']),
            models.Index(fields=['payer_partner']),
        ]


# ============================================================
# 项目投入表抽象基类
# ============================================================

class BaseProjectInvestment(models.Model):
    """项目投入表抽象基类 — 汽车投入、单车投入共用字段

    记录前期一次性固定成本（设备采购、安装施工等）和偶发性运维维修支出。
    与结算表（每期变动成本）分开存储，用于回本分析。
    """

    INVESTMENT_TYPE_CHOICES = [
        ('设备采购', '设备采购'),
        ('设备扩容', '设备扩容'),
        ('安装施工', '安装施工'),
        ('报批报建', '报批报建'),
        ('配电改造', '配电改造'),
        ('运维维修', '运维维修'),
        ('其他', '其他'),
    ]

    # 项目信息（小区名称由项目表带出）
    investment_type = models.CharField('投入类型', max_length=30, choices=INVESTMENT_TYPE_CHOICES)

    # 金额
    amount = models.DecimalField(
        '金额', max_digits=12, decimal_places=2, default=0,
        validators=[MinValueValidator(Decimal('0'))],
    )

    # 日期
    investment_date = models.DateField('投入发生日期', blank=True, null=True,
                                      help_text='到货/完工日期，用于确定回本计算起点')
    paid_date = models.DateField('付款日期', blank=True, null=True,
                                 help_text='实际付款日期，历史数据可空')

    # 收款方
    payee_partner = models.ForeignKey(
        BusinessPartner,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        db_constraint=False,
        verbose_name='收款方（往来单位）',
        help_text='供应商/施工方',
    )

    # 支付方
    payer_partner = models.ForeignKey(
        BusinessPartner,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        db_constraint=False,
        verbose_name='支付方（往来单位）',
        help_text='我方付款单位',
    )
    payment_method = models.CharField(
        '付款方式', max_length=20, blank=True, null=True,
        help_text='银行转账/微信/支付宝/现金/其他',
    )
    payment_reference = models.CharField(
        '付款流水号', max_length=100, blank=True, null=True,
        help_text='银行回单号/交易流水号，用于对账查证',
    )
    payer_account_tail = models.CharField(
        '付款账号末四位', max_length=20, blank=True, null=True,
        help_text='记录从哪个账号付出，末四位足够识别且不暴露完整账号',
    )

    # 关联
    contract_id = models.IntegerField('关联合同ID', blank=True, null=True)

    # 系统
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
        ordering = ['-investment_date', '-created_at']
        indexes = [
            models.Index(fields=['investment_type']),
            models.Index(fields=['payee_partner']),
            models.Index(fields=['payer_partner']),
            models.Index(fields=['contract_id']),
        ]

    @property
    def project_name(self):
        if not self.project_id:
            return ''
        try:
            return self.project.project_name
        except ObjectDoesNotExist:
            return ''

    def __str__(self):
        return f'{self.project_name} - {self.investment_type} - {self.amount}'


class CarProjectInvestment(BaseProjectInvestment):
    """汽车充电桩项目投入表"""

    project = models.ForeignKey(
        CarProject,
        to_field='project_id',
        on_delete=models.PROTECT,
        db_constraint=False,
        related_name='investments',
        verbose_name='项目',
    )

    class Meta(BaseProjectInvestment.Meta):
        db_table = 'car_project_investments'
        verbose_name = '汽车项目投入'
        verbose_name_plural = '汽车项目投入'
        indexes = [
            models.Index(fields=['investment_type']),
            models.Index(fields=['payee_partner']),
            models.Index(fields=['payer_partner']),
            models.Index(fields=['contract_id']),
        ]


class BikeProjectInvestment(BaseProjectInvestment):
    """单车/电单车充电桩项目投入表"""

    project = models.ForeignKey(
        BikeProject,
        to_field='project_id',
        on_delete=models.PROTECT,
        db_constraint=False,
        related_name='investments',
        verbose_name='项目',
    )

    class Meta(BaseProjectInvestment.Meta):
        db_table = 'bike_project_investments'
        verbose_name = '单车项目投入'
        verbose_name_plural = '单车项目投入'
        indexes = [
            models.Index(fields=['investment_type']),
            models.Index(fields=['payee_partner']),
            models.Index(fields=['payer_partner']),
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
    # 电子文件（UUID 命名防重名）
    file_name = models.CharField('文件名', max_length=255, blank=True, null=True,
                                 help_text='用户上传时的原始文件名')
    file_path = models.CharField('文件路径', max_length=500, blank=True, null=True,
                                  help_text='存储路径（相对 MEDIA_ROOT），UUID 命名防重名')
    file_size = models.BigIntegerField('文件大小', blank=True, null=True,
                                       help_text='文件大小（字节）')
    file_uploaded_at = models.DateTimeField('文件上传时间', blank=True, null=True)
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
    """项目关联文件-项目关联表（多对多）

    一份文件可能同时关联汽车与单车项目，而两张项目表彼此独立，
    因此无法用单个外键表达，这里用「业务线 + 平台小区ID」软关联，
    project_name 仅作快照冗余，写入时由项目表回填。
    """

    BUSINESS_LINE_CHOICES = [
        ('car', '汽车'),
        ('bike', '单车'),
    ]

    document = models.ForeignKey(
        ProjectDocumentMain,
        on_delete=models.CASCADE,
        related_name='project_links',
        db_constraint=False,
        verbose_name='关联文件',
    )
    business_line = models.CharField(
        '业务线', max_length=10, choices=BUSINESS_LINE_CHOICES,
        blank=True, null=True,
        help_text='历史数据可能为空',
    )
    project_id = models.CharField(
        '小区ID', max_length=50, blank=True, null=True,
        help_text='对应项目表中的 platform project_id',
    )
    project_name = models.CharField(
        '小区名称', max_length=100,
        help_text='写入时由项目表回填，仅作快照',
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        db_table = 'project_document_links'
        verbose_name = '文件-项目关联'
        verbose_name_plural = '文件-项目关联'
        indexes = [
            models.Index(fields=['document']),
            models.Index(fields=['project_name']),
            models.Index(fields=['business_line', 'project_id']),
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
    # 电子文件（UUID 命名防重名）
    file_name = models.CharField('文件名', max_length=255, blank=True, null=True,
                                 help_text='用户上传时的原始文件名')
    file_path = models.CharField('文件路径', max_length=500, blank=True, null=True,
                                  help_text='存储路径（相对 MEDIA_ROOT），UUID 命名防重名')
    file_size = models.BigIntegerField('文件大小', blank=True, null=True,
                                       help_text='文件大小（字节）')
    file_uploaded_at = models.DateTimeField('文件上传时间', blank=True, null=True)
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

class Role(models.Model):
    """角色 — 一组动作级权限的预设组合

    permissions 的结构为 {``<模块>.<动作>``: ``<范围>``}，
    范围为 none / own / dept / line / all，一个键同时表达
    「能不能做」与「能对哪些数据做」。
    """

    code = models.CharField('角色编码', max_length=50, unique=True)
    name = models.CharField('角色名称', max_length=50)
    description = models.CharField('说明', max_length=200, blank=True, null=True)
    permissions = models.JSONField('权限矩阵', default=dict, blank=True)
    is_system = models.BooleanField('系统内置', default=False)
    sort_order = models.IntegerField('排序', default=0)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'roles'
        verbose_name = '角色'
        verbose_name_plural = '角色'
        ordering = ['sort_order', 'id']
        indexes = [
            models.Index(fields=['code']),
            models.Index(fields=['sort_order']),
        ]

    def __str__(self):
        return self.name


class UserProfile(models.Model):
    """用户扩展信息 — 角色与旧版权限位

    ``roles`` 是新的权限来源；26 个 ``can_*`` 布尔位仅为兼容保留，
    用户没有分配任何角色时才会回退使用。
    """

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='profile',
        db_constraint=False,
        verbose_name='用户',
    )
    real_name = models.CharField('真实姓名', max_length=50, blank=True, null=True)
    phone = models.CharField('手机号', max_length=20, blank=True, null=True)
    department = models.CharField(
        '部门', max_length=50, blank=True, null=True,
        help_text='数据范围取「本部门」时按此字段匹配',
    )
    roles = models.ManyToManyField(
        Role, related_name='users', blank=True, verbose_name='角色',
    )
    rbac_enabled = models.BooleanField(
        '启用角色权限', default=False,
        help_text='为 True 时权限完全由角色决定；清空角色即无权限，不再回退旧布尔位',
    )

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
    can_view_business_partners = models.BooleanField('查看往来单位', default=True)
    can_edit_business_partners = models.BooleanField('编辑往来单位', default=True)
    can_view_investments = models.BooleanField('查看项目投入', default=True)
    can_edit_investments = models.BooleanField('编辑项目投入', default=True)
    can_view_car_projects = models.BooleanField('查看汽车项目', default=True)
    can_edit_car_projects = models.BooleanField('编辑汽车项目', default=True)
    can_view_bike_projects = models.BooleanField('查看单车项目', default=True)
    can_edit_bike_projects = models.BooleanField('编辑单车项目', default=True)
    can_import = models.BooleanField('批量导入', default=True)
    can_export = models.BooleanField('导出Excel', default=True)
    can_manage_users = models.BooleanField('用户管理', default=False)
    can_view_payback = models.BooleanField('回本预测', default=False)
    can_view_logs = models.BooleanField('查看操作日志', default=False)

    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'user_profiles'
        verbose_name = '用户扩展'
        verbose_name_plural = '用户扩展'

    def __str__(self):
        return f'{self.user.username} - {self.real_name or ""}'

    def get_permissions(self):
        """返回权限字典

        从模型字段动态生成，新增权限位时无需再同步修改本方法。
        """
        return {
            field.name: bool(getattr(self, field.name))
            for field in self._meta.concrete_fields
            if field.name.startswith('can_')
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


# ============================================================
# 操作日志
# ============================================================

class OperationLog(models.Model):
    """操作日志 — 记录用户对各业务表的增删改操作，用于审计追溯"""

    ACTION_CHOICES = [
        ('create', '新增'),
        ('update', '修改'),
        ('delete', '删除'),
        ('upload', '文件上传'),
        ('download', '文件下载'),
        ('remove_file', '文件移除'),
    ]

    TABLE_CHOICES = [
        ('car_projects', '汽车项目'),
        ('bike_projects', '单车项目'),
        ('car_contracts', '汽车合同'),
        ('bike_contracts', '单车合同'),
        ('car_settlements', '汽车结算'),
        ('bike_settlements', '单车结算'),
        ('car_project_investments', '汽车项目投入'),
        ('bike_project_investments', '单车项目投入'),
        ('project_documents_main', '项目文件'),
        ('miscellaneous_records', '杂项备查'),
        ('business_partners', '往来单位'),
        ('user_profiles', '用户账号'),
        ('roles', '角色权限'),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        db_constraint=False,
        verbose_name='操作人',
    )
    username = models.CharField('操作人用户名', max_length=150, help_text='冗余存储，用户删除后仍可查')
    action = models.CharField('操作类型', max_length=20, choices=ACTION_CHOICES)
    table_name = models.CharField('表名', max_length=50, choices=TABLE_CHOICES)
    record_id = models.IntegerField('记录ID', help_text='被操作的记录主键')
    record_desc = models.CharField('记录描述', max_length=200, blank=True, null=True,
                                   help_text='记录的可读描述，如合同编号+小区名')
    changes = models.TextField('变更内容', blank=True, null=True,
                               help_text='JSON 格式的变更前后快照')
    ip_address = models.CharField('IP地址', max_length=50, blank=True, null=True)
    created_at = models.DateTimeField('操作时间', auto_now_add=True)

    class Meta:
        db_table = 'operation_logs'
        verbose_name = '操作日志'
        verbose_name_plural = '操作日志'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user']),
            models.Index(fields=['action']),
            models.Index(fields=['table_name']),
            models.Index(fields=['created_at']),
            models.Index(fields=['table_name', 'record_id']),
        ]

    def __str__(self):
        return f'{self.username} {self.get_action_display()} {self.get_table_name_display()}#{self.record_id}'

    @staticmethod
    def _request_meta(request):
        """从请求中提取操作人与来源 IP"""
        user = request.user if request.user.is_authenticated else None
        username = user.username if user else '匿名'
        xff = request.META.get('HTTP_X_FORWARDED_FOR')
        ip = xff.split(',')[0].strip() if xff else request.META.get('REMOTE_ADDR', '')
        return user, username, ip

    @staticmethod
    def _dump_changes(changes):
        """把变更内容序列化为 JSON 字符串"""
        if not changes:
            return None
        import json
        try:
            return json.dumps(changes, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            return str(changes)

    @classmethod
    def log(cls, request, action, table_name, record_id, record_desc='', changes=None):
        """快捷方法：记录一条操作日志"""
        user, username, ip = cls._request_meta(request)
        return cls.objects.create(
            user=user,
            username=username,
            action=action,
            table_name=table_name,
            record_id=record_id,
            record_desc=record_desc,
            changes=cls._dump_changes(changes),
            ip_address=ip,
        )

    @classmethod
    def log_many(cls, request, action, table_name, items):
        """批量记录操作日志（单次 INSERT）

        用于 Excel 导入等一次性产生大量记录的场景，避免逐条写入拖慢响应。

        :param items: 可迭代的 (record_id, record_desc, changes) 元组
        :return: 实际写入条数
        """
        user, username, ip = cls._request_meta(request)
        objs = [
            cls(
                user=user,
                username=username,
                action=action,
                table_name=table_name,
                record_id=record_id,
                record_desc=record_desc,
                changes=cls._dump_changes(changes),
                ip_address=ip,
            )
            for record_id, record_desc, changes in items
        ]
        if objs:
            cls.objects.bulk_create(objs)
        return len(objs)

