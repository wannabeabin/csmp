"""数据交换契约：每种可导入类型有哪些列、列怎么填、示例值是什么。

这里是**唯一**的表头事实源：导入模板由它生成，导入时的表头核对也读它。
模板示例值跟着字段走，不再按位置拼列表——早前示例是三条硬编码数组，
字段一增减就整体错位，用户照着示例填会把日期写进错误的列。

新增一种可导入类型只需在 ``DATA_TYPES`` 加一条配置；新增一列只需在
对应的 ``*_FIELDS`` 里加一个 ``FieldSpec``。字段名是否真实存在于模型，
由 ``core.tests.test_contracts`` 与 ``scripts/docs.py check`` 共同把关。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..models import (
    BikeContract,
    BikeProject,
    BikeSettlement,
    CarContract,
    CarProject,
    CarSettlement,
)
from ..serializers import (
    BikeContractSerializer,
    BikeProjectSerializer,
    BikeSettlementSerializer,
    CarContractSerializer,
    CarProjectSerializer,
    CarSettlementSerializer,
)


@dataclass(frozen=True)
class FieldSpec:
    """一列的定义

    ``kind`` 决定导入时怎么把单元格文本转成 Python 值：

    ==========  ================================================
    kind        说明
    ==========  ================================================
    text        普通文本，去首尾空格
    tag         平台标识类，导出把空值写成「未设置」，导入还原为空
    code        编码类（小区ID、合同编号、银行账号），去掉 Excel 的 .0 尾巴
    int         整数，小数直接报错而不是静默截断
    decimal     金额，转 Decimal
    bool        是/否
    date        日期
    datetime    日期时间
    user        登录用户名，由导入服务解析成 User
    fee_type    结算费用类型名称，由导入服务解析成字典外键
    ==========  ================================================

    ``sample`` 写进模板表头的批注，只在模板里展示，不参与导入。
    """

    name: str
    label: str
    kind: str = 'text'
    required: bool = False
    sample: str = ''


# ============================================================
# 字段契约
# ============================================================

PROJECT_FIELDS = (
    FieldSpec('project_id', '小区ID', 'code', True, '10001'),
    FieldSpec('project_name', '小区名称', 'text', True, '示例小区'),
    FieldSpec('platform_tag', '标识', 'tag', sample='未设置'),
    FieldSpec('cooperation_mode', '合作模式', 'tag', sample='未设置'),
    FieldSpec('wechat_public', '公众号', sample='66物联'),
    FieldSpec('operating_company', '运营公司', sample='示例运营公司'),
    FieldSpec('province', '省份', sample='云南省'),
    FieldSpec('city', '城市', sample='昆明市'),
    FieldSpec('district', '区县', sample='五华区'),
    FieldSpec('address', '详细地址', sample='示例路1号'),
    FieldSpec('status', '状态', sample='运营中'),
    FieldSpec('built_at', '建站时间', 'datetime', sample='2023-12-09 09:38:47'),
    FieldSpec('end_at', '撤场时间', 'datetime'),
    # 负责人按登录用户名匹配：Excel 里填 id 没人记得住
    FieldSpec('owner', '负责人(用户名)', 'user', sample='zhangsan'),
    FieldSpec('is_active', '启用(是/否)', 'bool', sample='是'),
    FieldSpec('remark', '备注', sample='备注内容'),
)

CONTRACT_FIELDS = (
    FieldSpec('project_id', '小区ID', 'code', True, '10001'),
    FieldSpec('device_count', '设备数量', 'int', sample='10'),
    FieldSpec('party_a', '甲方', sample='我方公司'),
    FieldSpec('party_b', '乙方', sample='对方公司'),
    FieldSpec('party_c', '丙方'),
    FieldSpec('contract_code', '合同编号', 'code', True, 'HT-2026-001'),
    FieldSpec('contract_name', '合同名称', sample='示例合同'),
    FieldSpec('contract_type', '合同类型', sample='项目合同'),
    FieldSpec('status', '状态', sample='进行中'),
    FieldSpec('sign_date', '签订日期', 'date', sample='2026-01-01'),
    FieldSpec('start_date', '开始日期', 'date', sample='2026-01-01'),
    FieldSpec('end_date', '结束日期', 'date', sample='2028-12-31'),
    FieldSpec('deposit_amount', '押金金额', 'decimal', sample='10000'),
    FieldSpec('deposit_status', '押金状态', sample='已支付'),
    FieldSpec('deposit_paid_date', '押金支付日期', 'date', sample='2026-01-15'),
    FieldSpec('deposit_return_date', '押金退还日期', 'date'),
    FieldSpec('remark', '备注', sample='备注内容'),
)

SETTLEMENT_FIELDS = (
    FieldSpec('project_id', '小区ID', 'code', True, '10001'),
    FieldSpec('period_start', '结算开始日期', 'date', True, '2026-07-01'),
    FieldSpec('period_end', '结算结束日期', 'date', True, '2026-07-31'),
    FieldSpec('fee_type', '费用类型', 'fee_type', True, '电费'),
    FieldSpec('amount', '金额', 'decimal', True, '1200.50'),
    # 收付双方是 6 个纯文本列，导入时原样落库，不与往来单位表关联
    FieldSpec('payee_name', '收款方名称', sample='XX物业'),
    FieldSpec('payee_bank_name', '收款开户行', sample='中国银行昆明分行'),
    FieldSpec('payee_bank_account', '收款账号', 'code', sample='6222020000001234'),
    FieldSpec('payer_name', '付款方名称', sample='我方运营公司'),
    FieldSpec('payer_bank_name', '付款开户行', sample='工商银行昆明分行'),
    FieldSpec('payer_bank_account', '付款账号', 'code', sample='6222080000008888'),
    FieldSpec('is_paid', '是否已付(是/否)', 'bool', sample='否'),
    FieldSpec('paid_date', '付款日期', 'date'),
    FieldSpec('payment_method', '付款方式', sample='银行转账'),
    FieldSpec('payment_reference', '付款流水号', sample='LS2026001'),
    FieldSpec('remark', '备注', sample='备注'),
)


@dataclass(frozen=True)
class DataTypeConfig:
    """一种可导入的数据类型

    ``label`` 用于导出与模板的文件名，``module`` 是权限矩阵里的模块键，
    ``log_table`` 是审计日志里记的表名。

    ``lookup_fields`` 是重复导入时的定位键：命中则走更新，满足「同一份
    表重复导不出重复数据」。``dedup_fields`` 用于没有业务唯一键的表
    （结算）：完全相同的一行直接跳过，不新建也不覆盖。
    """

    key: str
    model: type
    serializer: type
    fields: tuple
    module: str
    log_table: str
    label: str
    lookup_fields: tuple = ()
    dedup_fields: tuple = ()
    # 审计日志里的记录描述，取这些字段拼成「A - B」
    desc_fields: tuple = ()
    # 新建时补写的字段（结算要记录入人）
    create_extra: dict = field(default_factory=dict)

    @property
    def headers(self) -> list[str]:
        return [spec.label for spec in self.fields]

    @property
    def required_labels(self) -> list[str]:
        return [spec.label for spec in self.fields if spec.required]


DATA_TYPES: dict[str, DataTypeConfig] = {
    'car-projects': DataTypeConfig(
        'car-projects', CarProject, CarProjectSerializer, PROJECT_FIELDS,
        'car_projects', 'car_projects', '汽车项目',
        lookup_fields=('project_id',),
        desc_fields=('project_id', 'project_name'),
    ),
    'bike-projects': DataTypeConfig(
        'bike-projects', BikeProject, BikeProjectSerializer, PROJECT_FIELDS,
        'bike_projects', 'bike_projects', '单车项目',
        lookup_fields=('project_id',),
        desc_fields=('project_id', 'project_name'),
    ),
    'car-contracts': DataTypeConfig(
        'car-contracts', CarContract, CarContractSerializer, CONTRACT_FIELDS,
        'car_contracts', 'car_contracts', '汽车合同',
        lookup_fields=('project_id', 'contract_code'),
        desc_fields=('contract_code', 'project_name'),
    ),
    'bike-contracts': DataTypeConfig(
        'bike-contracts', BikeContract, BikeContractSerializer, CONTRACT_FIELDS,
        'bike_contracts', 'bike_contracts', '单车合同',
        lookup_fields=('project_id', 'contract_code'),
        desc_fields=('contract_code', 'project_name'),
    ),
    'car-settlements': DataTypeConfig(
        'car-settlements', CarSettlement, CarSettlementSerializer, SETTLEMENT_FIELDS,
        'car_settlements', 'car_settlements', '汽车结算',
        dedup_fields=(
            'project_id', 'fee_type', 'period_start', 'period_end', 'amount', 'payee_name',
        ),
        desc_fields=('project_name', 'fee_type'),
        create_extra={'created_by': 'request_user'},
    ),
    'bike-settlements': DataTypeConfig(
        'bike-settlements', BikeSettlement, BikeSettlementSerializer, SETTLEMENT_FIELDS,
        'bike_settlements', 'bike_settlements', '单车结算',
        dedup_fields=(
            'project_id', 'fee_type', 'period_start', 'period_end', 'amount', 'payee_name',
        ),
        desc_fields=('project_name', 'fee_type'),
        create_extra={'created_by': 'request_user'},
    ),
}


def get_config(data_type: str) -> DataTypeConfig | None:
    return DATA_TYPES.get(data_type)


def type_label(data_type: str) -> str:
    config = get_config(data_type)
    return config.label if config else '数据'


def template_filename(data_type: str) -> str:
    return f'{type_label(data_type)}导入模板.xlsx'
