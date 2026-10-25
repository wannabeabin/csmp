from django.conf import settings
from django.db import models
from django.contrib.auth.models import User
from django.core.exceptions import ObjectDoesNotExist
from django.core.validators import MinValueValidator
from decimal import Decimal


# ============================================================
# 往来单位
# ============================================================

class BusinessPartner(models.Model):
    """往来单位 — 常用收付单位的账户清单

    结算表与投入表只把它当作录入时的下拉候选，不持有外键：选中后把
    名称、开户行、账号写进单据自己的 6 个文本列，此后本表改名、换账户
    都不影响历史单据。
    """

    name = models.CharField('公司名称', max_length=200)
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
        ordering = ['name']
        indexes = [
            models.Index(fields=['name']),
            models.Index(fields=['is_active']),
            models.Index(fields=['bank_account']),
        ]
        constraints = [
            # 公司名可以重名（不同分公司、同名主体），账号才是区分账户的关键。
            # 空账号不参与唯一约束（NULL 在 SQLite/PG 中互不相等），
            # 这类由序列化器按「同名且都未填账号」拦下。
            models.UniqueConstraint(
                fields=['name', 'bank_account'],
                condition=models.Q(bank_account__isnull=False),
                name='uniq_partner_name_account',
            ),
        ]

    def __str__(self):
        return self.name


# ============================================================
# 附件（合同、项目文件、杂项备查共用）
# ============================================================

class FileAttachment(models.Model):
    """电子附件四件套 —— 原始文件名、存储路径、大小、上传时间

    合同、项目文件、杂项备查都是一条记录带一个文件，字段与处理逻辑完全
    相同，抽到一处避免三份拷贝各自漂移。路径用 POSIX 分隔符存相对
    MEDIA_ROOT 的地址，Windows 录入的数据换到 Linux 也能打开。
    """

    file_name = models.CharField(
        '文件名', max_length=255, blank=True, null=True,
        help_text='用户上传时的原始文件名',
    )
    file_path = models.CharField(
        '文件路径', max_length=500, blank=True, null=True,
        help_text='存储路径（相对 MEDIA_ROOT），UUID 命名防重名',
    )
    file_size = models.BigIntegerField(
        '文件大小', blank=True, null=True, help_text='文件大小（字节）',
    )
    file_uploaded_at = models.DateTimeField('文件上传时间', blank=True, null=True)

    class Meta:
        abstract = True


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
        '小区ID', max_length=50, unique=True,
        help_text='平台建站生成的小区ID，纯数字；合同/结算/投入都靠它关联，所以必填',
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

class BaseContract(FileAttachment):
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
        ('进行中', '进行中'),
        ('已终止', '已终止'),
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
        '状态', max_length=20, choices=STATUS_CHOICES, default='进行中'
    )

    # 日期相关
    sign_date = models.DateField('签订日期', blank=True, null=True)
    start_date = models.DateField('开始日期', blank=True, null=True)
    end_date = models.DateField('结束日期', blank=True, null=True)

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

class BusinessType(models.Model):
    """业务类型字典 —— 四类用途共用一张表

    结算费用、投入类型、项目文件性质、杂项备查类型都从这里选，业务表只存
    id 不存名称：改名后历史单据自动跟随，也不会出现「电费 / 电费 」这类
    同义异写把统计拆成两项。

    scope 区分适用范围：结算下拉只看 settlement，文件性质只看 project_file，
    互不串台。各范围都可能有「其他」，因此唯一约束是（名称 + 适用范围），
    而不是名称全局唯一。
    """

    SCOPE_CHOICES = [
        ('settlement', '结算'),
        ('investment', '投入'),
        ('project_file', '项目文件'),
        ('misc', '杂项备查'),
    ]

    name = models.CharField('名称', max_length=30)
    scope = models.CharField(
        '适用范围', max_length=20, choices=SCOPE_CHOICES, default='settlement',
    )
    sort_order = models.IntegerField('排序', default=0)
    is_active = models.BooleanField('启用', default=True)
    remark = models.CharField('备注', max_length=200, blank=True, null=True)

    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'business_types'
        verbose_name = '类型字典'
        verbose_name_plural = '类型字典'
        ordering = ['scope', 'sort_order', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=['name', 'scope'], name='uniq_type_name_scope',
            ),
        ]
        indexes = [
            models.Index(fields=['sort_order']),
            models.Index(fields=['is_active']),
        ]

    def __str__(self):
        return self.name


class BaseSettlement(models.Model):
    """结算表抽象基类 — 汽车结算、单车结算共用字段"""

    period_start = models.DateField('结算开始日期')
    period_end = models.DateField('结算结束日期')
    # 外键关联类型字典（scope=settlement）：改名不影响历史单据，删除受 PROTECT 保护
    fee_type = models.ForeignKey(
        BusinessType,
        on_delete=models.PROTECT,
        related_name='%(class)s_settlements',
        verbose_name='费用类型',
    )

    # 金额（通用字段，用于统计汇总）
    amount = models.DecimalField(
        '金额', max_digits=12, decimal_places=2, default=0,
        validators=[MinValueValidator(Decimal('0'))],
    )

    # ---- 收付双方：6 个纯文本列，不引用往来单位外键 ----
    # 前端从「往来单位」下拉选一次即填入名称/开户行/账号，确认录入后就是
    # 死数据：对方改名、换账户都不回写历史单据，报表统计也不必回查字典表。
    payee_name = models.CharField('收款方名称', max_length=200, blank=True, null=True)
    payee_bank_name = models.CharField('收款开户行', max_length=200, blank=True, null=True)
    payee_bank_account = models.CharField('收款账号', max_length=50, blank=True, null=True)
    is_paid = models.BooleanField('是否已付', default=False)
    paid_date = models.DateField('付款日期', blank=True, null=True)

    payer_name = models.CharField('付款方名称', max_length=200, blank=True, null=True)
    payer_bank_name = models.CharField('付款开户行', max_length=200, blank=True, null=True)
    payer_bank_account = models.CharField('付款账号', max_length=50, blank=True, null=True)
    payment_method = models.CharField(
        '付款方式', max_length=20, blank=True, null=True,
        help_text='银行转账/微信/支付宝/现金/其他',
    )
    payment_reference = models.CharField(
        '付款流水号', max_length=100, blank=True, null=True,
        help_text='银行回单号/交易流水号，用于对账查证',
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
            # fee_type 是外键，Django 已自动建索引，这里不再重复声明；
            # 收付双方按名称检索（对账、按单位汇总）用得较多，各补一条
            models.Index(fields=['payee_name']),
            models.Index(fields=['payer_name']),
            models.Index(fields=['period_start']),
            models.Index(fields=['is_paid']),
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


# ============================================================
# 项目投入表抽象基类
# ============================================================

class BaseProjectInvestment(models.Model):
    """项目投入表抽象基类 — 汽车投入、单车投入共用字段

    记录前期一次性固定成本（设备采购、安装施工等）和偶发性运维维修支出。
    与结算表（每期变动成本）分开存储，用于回本分析。
    """

    # 投入类型走类型字典（scope=investment），改名后历史记录自动同步
    investment_type = models.ForeignKey(
        BusinessType,
        on_delete=models.PROTECT,
        related_name='%(class)s_investments',
        verbose_name='投入类型',
    )

    # 金额
    amount = models.DecimalField(
        '金额', max_digits=12, decimal_places=2, default=0,
        validators=[MinValueValidator(Decimal('0'))],
    )

    # 日期：回本的起点是项目建站时间（开始产生收入），不是某笔支出的到货日，
    # 因此这里只记付款日期，用于现金流与对账
    paid_date = models.DateField('付款日期', blank=True, null=True,
                                 help_text='实际付款日期，历史数据可空；回本起点取项目建站时间')

    # 收付双方：6 个纯文本列，与结算表一致，不引用往来单位外键
    payee_name = models.CharField('收款方名称', max_length=200, blank=True, null=True)
    payee_bank_name = models.CharField('收款开户行', max_length=200, blank=True, null=True)
    payee_bank_account = models.CharField('收款账号', max_length=50, blank=True, null=True)

    payer_name = models.CharField('付款方名称', max_length=200, blank=True, null=True)
    payer_bank_name = models.CharField('付款开户行', max_length=200, blank=True, null=True)
    payer_bank_account = models.CharField('付款账号', max_length=50, blank=True, null=True)
    payment_method = models.CharField(
        '付款方式', max_length=20, blank=True, null=True,
        help_text='银行转账/微信/支付宝/现金/其他',
    )
    payment_reference = models.CharField(
        '付款流水号', max_length=100, blank=True, null=True,
        help_text='银行回单号/交易流水号，用于对账查证',
    )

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
        ordering = ['-paid_date', '-created_at']
        indexes = [
            # investment_type 是外键，Django 自动建索引，这里只声明普通列
            models.Index(fields=['payee_name']),
            models.Index(fields=['payer_name']),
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


# ============================================================
# 项目文件
# ============================================================

class BaseProjectFile(FileAttachment):
    """项目文件表抽象基类 — 汽车、单车各一张

    一条记录 = 某个小区的一份文件，项目外键必填。与合同表的区别只在
    元信息：文件性质、名称、编号、签署双方、有效期。

    签署双方全部可空：租赁合同、验收单这类双方文件填甲方乙方，
    产权证、检测报告这类单方文件只填甲方（出具单位）。
    """

    file_type = models.ForeignKey(
        BusinessType,
        on_delete=models.PROTECT,
        related_name='%(class)s_files',
        verbose_name='文件性质',
        limit_choices_to={'scope': 'project_file'},
    )
    title = models.CharField('文件名称', max_length=200)
    file_no = models.CharField('文件编号', max_length=50, blank=True, null=True)

    party_a = models.CharField(
        '甲方', max_length=100, blank=True, null=True,
        help_text='签署双方；单方出具的文件（产权证、检测报告）填出具单位',
    )
    party_b = models.CharField('乙方', max_length=100, blank=True, null=True)
    party_c = models.CharField('丙方', max_length=100, blank=True, null=True)

    file_date = models.DateField('签署/出具日期', blank=True, null=True)
    valid_until = models.DateField(
        '有效期至', blank=True, null=True,
        help_text='证照、租赁合同等有期限的文件填写，便于到期提醒',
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
        ordering = ['-file_date', '-created_at']
        indexes = [
            # file_type 是外键，Django 自动建索引，这里只声明普通列
            models.Index(fields=['file_no']),
            models.Index(fields=['file_date']),
            models.Index(fields=['valid_until']),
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
        return f'{self.project_name} - {self.title}'


class CarProjectFile(BaseProjectFile):
    """汽车项目文件"""

    project = models.ForeignKey(
        CarProject,
        to_field='project_id',
        on_delete=models.PROTECT,
        db_constraint=False,
        related_name='files',
        verbose_name='项目',
    )

    class Meta(BaseProjectFile.Meta):
        db_table = 'car_project_files'
        verbose_name = '汽车项目文件'
        verbose_name_plural = '汽车项目文件'


class BikeProjectFile(BaseProjectFile):
    """单车项目文件"""

    project = models.ForeignKey(
        BikeProject,
        to_field='project_id',
        on_delete=models.PROTECT,
        db_constraint=False,
        related_name='files',
        verbose_name='项目',
    )

    class Meta(BaseProjectFile.Meta):
        db_table = 'bike_project_files'
        verbose_name = '单车项目文件'
        verbose_name_plural = '单车项目文件'


# ============================================================
# 杂项备查
# ============================================================

class MiscRecord(FileAttachment):
    """杂项备查 — 公司级资料台账

    不关联项目：营业执照、资质证书、保险单、办公租赁这类资料不属于任何
    一个小区，需要挂到小区上的文件走「项目文件」两张表。
    """

    record_type = models.ForeignKey(
        BusinessType,
        on_delete=models.PROTECT,
        related_name='misc_records',
        verbose_name='类型',
        limit_choices_to={'scope': 'misc'},
    )
    title = models.CharField('标题', max_length=200)
    record_no = models.CharField('编号', max_length=50, blank=True, null=True)

    party_a = models.CharField('甲方', max_length=100, blank=True, null=True)
    party_b = models.CharField('乙方', max_length=100, blank=True, null=True)
    party_c = models.CharField('丙方', max_length=100, blank=True, null=True)

    sign_date = models.DateField('签署日期', blank=True, null=True)
    valid_until = models.DateField(
        '有效期至', blank=True, null=True,
        help_text='证照、保险单等到期后需要续期，填了才能提醒',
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
        db_table = 'misc_records'
        verbose_name = '杂项备查'
        verbose_name_plural = '杂项备查'
        ordering = ['-sign_date', '-created_at']
        indexes = [
            models.Index(fields=['record_no']),
            models.Index(fields=['sign_date']),
            models.Index(fields=['valid_until']),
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

    ``roles`` 是新的权限来源；``can_*`` 布尔位仅为兼容保留，用户没有
    分配任何角色时才会回退使用。

    默认值全部为 False（最小权限）：新建账号在分配角色之前什么都看不到。
    历史上这些位默认 True，导致「新建用户先拥有全部权限、再靠管理员收回」，
    与按需授权的方向相反。存量数据不受影响，仍保留库里的原值。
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
    can_view_dashboard = models.BooleanField('查看首页看板', default=False)
    can_view_car_contracts = models.BooleanField('查看汽车合同', default=False)
    can_edit_car_contracts = models.BooleanField('编辑汽车合同', default=False)
    can_view_bike_contracts = models.BooleanField('查看单车合同', default=False)
    can_edit_bike_contracts = models.BooleanField('编辑单车合同', default=False)
    can_view_car_settlements = models.BooleanField('查看汽车结算', default=False)
    can_edit_car_settlements = models.BooleanField('编辑汽车结算', default=False)
    can_view_bike_settlements = models.BooleanField('查看单车结算', default=False)
    can_edit_bike_settlements = models.BooleanField('编辑单车结算', default=False)
    can_view_documents = models.BooleanField('查看项目文件', default=False)
    can_edit_documents = models.BooleanField('编辑项目文件', default=False)
    can_view_misc = models.BooleanField('查看杂项备查', default=False)
    can_edit_misc = models.BooleanField('编辑杂项备查', default=False)
    can_view_business_partners = models.BooleanField('查看往来单位', default=False)
    can_edit_business_partners = models.BooleanField('编辑往来单位', default=False)
    can_view_investments = models.BooleanField('查看项目投入', default=False)
    can_edit_investments = models.BooleanField('编辑项目投入', default=False)
    can_view_car_projects = models.BooleanField('查看汽车项目', default=False)
    can_edit_car_projects = models.BooleanField('编辑汽车项目', default=False)
    can_view_bike_projects = models.BooleanField('查看单车项目', default=False)
    can_edit_bike_projects = models.BooleanField('编辑单车项目', default=False)
    can_import = models.BooleanField('批量导入', default=False)
    can_export = models.BooleanField('导出Excel', default=False)
    can_manage_users = models.BooleanField('用户管理', default=False)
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

    # 临时密码用 Django signing 封装后存储，不在库里留明文；
    # 处理完成 7 天内管理员列表仍可解密查看，逾期不再下发。
    temp_password = models.TextField(
        '临时密码', blank=True, null=True,
        help_text='签名封装后的临时密码，仅处理完成 7 天内可解密展示',
    )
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
        ('business_partners', '往来单位'),
        ('car_project_files', '汽车项目文件'),
        ('bike_project_files', '单车项目文件'),
        ('misc_records', '杂项备查'),
        ('user_profiles', '用户账号'),
        ('roles', '角色权限'),
        ('business_types', '类型字典'),
        ('password_reset_requests', '密码重置申请'),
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
        """从请求中提取操作人与来源 IP

        X-Forwarded-For 是客户端可伪造的请求头。只有部署在可信反向代理
        后、并显式设置 NUM_PROXIES（代理层数）时才采信，且按层数从右往左
        取，不能直接拿第一段——否则攻击者填一个假 IP 就能污染审计记录。
        """
        user = request.user if request.user.is_authenticated else None
        username = user.username if user else '匿名'
        num_proxies = getattr(settings, 'REQUEST_NUM_PROXIES', 0)
        xff = request.META.get('HTTP_X_FORWARDED_FOR')
        if xff and num_proxies > 0:
            parts = [part.strip() for part in xff.split(',') if part.strip()]
            if len(parts) >= num_proxies:
                ip = parts[-num_proxies]
            else:
                ip = parts[0] if parts else ''
        else:
            ip = request.META.get('REMOTE_ADDR', '')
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

