"""导入导出的类型注册表：字段契约、模型、序列化器、权限模块。

新增一种可导入/导出的类型，只需在 ``DATA_TYPES`` 里加一条配置，不再改
模型映射、序列化器映射、字段定义、权限模块、文件名五处 if/elif。
"""

from __future__ import annotations

from dataclasses import dataclass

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

# 单次导入行数上限：超过后请求会长时间占用 worker，且错误信息难以阅读
MAX_IMPORT_ROWS = 5000

# 导入文件大小上限：load_workbook 会把整个 zip 解压进内存，
# 一个几百 MB 的 xlsx 足以把 worker 拖死，必须在解析前拦截
MAX_IMPORT_FILE_SIZE = 10 * 1024 * 1024

# 解压后的总大小上限：xlsx 本质是 zip，10MB 的压缩包可能解压出
# 几 GB 内容（压缩炸弹），只看上传文件大小拦不住，必须看解压总大小。
MAX_IMPORT_UNCOMPRESSED_SIZE = 100 * 1024 * 1024


# ============================================================
# 字段定义（用于模板生成、导入解析、导出）
# ============================================================

PROJECT_FIELDS = [
    ('project_id', '小区ID', True),
    ('project_name', '小区名称', True),
    ('platform_tag', '标识', False),
    ('cooperation_mode', '合作模式', False),
    ('wechat_public', '公众号', False),
    ('operating_company', '运营公司', False),
    ('province', '省份', False),
    ('city', '城市', False),
    ('district', '区县', False),
    ('address', '详细地址', False),
    ('status', '状态', False),
    ('built_at', '建站时间', False),
    ('end_at', '撤场时间', False),
    # 负责人按登录用户名匹配：Excel 里填 id 没人记得住
    ('owner', '负责人(用户名)', False),
    ('is_active', '启用(是/否)', False),
    ('remark', '备注', False),
]

CONTRACT_FIELDS = [
    ('project_id', '小区ID', True),
    ('device_count', '设备数量', False),
    ('party_a', '甲方', False),
    ('party_b', '乙方', False),
    ('party_c', '丙方', False),
    ('contract_code', '合同编号', True),
    ('contract_name', '合同名称', False),
    ('contract_type', '合同类型', False),
    ('status', '状态', False),
    ('sign_date', '签订日期', False),
    ('start_date', '开始日期', False),
    ('end_date', '结束日期', False),
    ('deposit_amount', '押金金额', False),
    ('deposit_status', '押金状态', False),
    ('deposit_paid_date', '押金支付日期', False),
    ('deposit_return_date', '押金退还日期', False),
    ('remark', '备注', False),
]

SETTLEMENT_FIELDS = [
    ('project_id', '小区ID', True),
    ('period_start', '结算开始日期', True),
    ('period_end', '结算结束日期', True),
    ('fee_type', '费用类型', True),
    ('amount', '金额', True),
    # 收付双方是 6 个纯文本列，导入时原样落库，不与往来单位表关联
    ('payee_name', '收款方名称', False),
    ('payee_bank_name', '收款开户行', False),
    ('payee_bank_account', '收款账号', False),
    ('payer_name', '付款方名称', False),
    ('payer_bank_name', '付款开户行', False),
    ('payer_bank_account', '付款账号', False),
    ('is_paid', '是否已付(是/否)', False),
    ('paid_date', '付款日期', False),
    ('payment_method', '付款方式', False),
    ('payment_reference', '付款流水号', False),
    ('remark', '备注', False),
]


@dataclass(frozen=True)
class DataTypeConfig:
    """一种可导入/导出的数据类型

    ``export_prefix`` 是只在导出时补的列（如小区名称、公众号），
    不参与导入；``name`` 用于导出文件名，``template_name`` 用于模板文件名。
    """

    key: str
    model: type
    serializer: type
    fields: tuple
    module: str
    log_table: str
    export_prefix: tuple = ()
    name: str = '数据'
    template_name: str = '导入模板'


DATA_TYPES = {
    'car-projects': DataTypeConfig(
        'car-projects', CarProject, CarProjectSerializer, tuple(PROJECT_FIELDS),
        'car_projects', 'car_projects', (), '汽车项目', '汽车项目导入模板',
    ),
    'bike-projects': DataTypeConfig(
        'bike-projects', BikeProject, BikeProjectSerializer, tuple(PROJECT_FIELDS),
        'bike_projects', 'bike_projects', (), '单车项目', '单车项目导入模板',
    ),
    'car-contracts': DataTypeConfig(
        'car-contracts', CarContract, CarContractSerializer, tuple(CONTRACT_FIELDS),
        'car_contracts', 'car_contracts',
        (('project_name', '小区名称', False), ('wechat_public', '公众号', False)),
        '汽车合同', '汽车合同导入模板',
    ),
    'bike-contracts': DataTypeConfig(
        'bike-contracts', BikeContract, BikeContractSerializer, tuple(CONTRACT_FIELDS),
        'bike_contracts', 'bike_contracts',
        (('project_name', '小区名称', False), ('wechat_public', '公众号', False)),
        '单车合同', '单车合同导入模板',
    ),
    'car-settlements': DataTypeConfig(
        'car-settlements', CarSettlement, CarSettlementSerializer, tuple(SETTLEMENT_FIELDS),
        'car_settlements', 'car_settlements',
        (('project_name', '小区名称', False),),
        '汽车结算', '汽车结算导入模板',
    ),
    'bike-settlements': DataTypeConfig(
        'bike-settlements', BikeSettlement, BikeSettlementSerializer, tuple(SETTLEMENT_FIELDS),
        'bike_settlements', 'bike_settlements',
        (('project_name', '小区名称', False),),
        '单车结算', '单车结算导入模板',
    ),
}

TYPE_MODULES = {key: config.module for key, config in DATA_TYPES.items()}
LOG_TABLE_NAMES = {key: config.log_table for key, config in DATA_TYPES.items()}


def _get_config(data_type):
    return DATA_TYPES.get(data_type)


def _get_model_by_type(data_type):
    config = _get_config(data_type)
    return config.model if config else None


def _get_serializer_class(data_type):
    config = _get_config(data_type)
    return config.serializer if config else None


def _get_fields_by_type(data_type):
    config = _get_config(data_type)
    return list(config.fields) if config else []


def _export_fields(data_type):
    """导出列 = 类型自带的导出前缀 + 导入字段

    小区名称不参与导入（导入以 project_id 为准），但导出时没有名称
    整张表只看得到一串ID，故只在导出路径补一列。
    """
    config = _get_config(data_type)
    if not config:
        return []
    return list(config.export_prefix) + list(config.fields)


def _check_type_perm(user, data_type, action='view'):
    """校验用户对该模块是否具备指定动作权限

    导入是独立动作（``<模块>.import``），查看类接口（模板/导出）
    要求 ``<模块>.view``。这样「只能导项目、不能导合同」可以单独授权。
    类型不存在时按无权限处理：调用方虽然会先判 400，但这里不能 fail-open，
    否则将来新增入口漏掉类型校验就会直接放行。
    """
    config = _get_config(data_type)
    if not config:
        return False
    from ..rbac import has_action
    return has_action(user, config.module, action)


def _format_serializer_errors(errors):
    """把 DRF 的错误字典拍平成一行可读文本"""
    parts = []
    for field, value in errors.items():
        if isinstance(value, (list, tuple)):
            text = '；'.join(str(v) for v in value)
        elif isinstance(value, dict):
            text = '；'.join(str(v) for v in value.values())
        else:
            text = str(value)
        parts.append(text if field == 'non_field_errors' else f'{field}: {text}')
    return '；'.join(parts)


def type_name(data_type):
    config = _get_config(data_type)
    return config.name if config else '数据'


def template_name(data_type):
    config = _get_config(data_type)
    return config.template_name if config else '导入模板'
