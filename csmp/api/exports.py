"""数据导出（EX-01 ~ EX-14）。

三条硬约束决定本模块的形状：

1. **列由接口输出派生，不另维护列清单**（EX-11、EX-12）。列集合 = `serialize_item()`
   输出的键集合，减去排除项；`*_name` 回显列由对应的外键列承载，避免「费用类型」
   与「费用类型 ID」两列并存。派生出的键必须在 `Domain.order` / `Domain.labels` 里
   登记过顺序与中文名，**没登记就报错**，绝不静默丢列。
2. **列表与导出同源**（EX-01、EX-03）。查询集走各模块新提取的 `filtered_queryset()`，
   值走各模块新提取的 `serialize_item()` / `serialize_items()`；本模块不读模型字段拼列。
3. **单元格类型按列语义决定**（EX-04）。金额、设备数量、押金金额写成数值单元格，
   布尔写「是 / 否」，文本以 `= + - @` 开头时前置单引号（EX-05）。

导出是只读动作：不写操作日志，不改变列表行为。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from functools import partial
from io import BytesIO
from typing import Callable
from urllib.parse import quote

from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from rest_framework.views import APIView

from csmp.api import (
    business_partners,
    contracts,
    investments,
    misc_records,
    operation_logs,
    project_files,
    projects,
    settlements,
)
from csmp.errors import BusinessError
from csmp.models import (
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
)
from csmp.permissions import IsSuperUser

# EX-02：单次上限；恰好 50000 允许，超过 400 并给出实际行数。
MAX_EXPORT_ROWS = 50000

# EX-12 的排除清单：主键、系统时间、录入人与其展示名、日志的操作人 id、
# 附件三件套（文件名 file_name 例外，见下）、派生计数、日志的记录主键。
BASE_EXCLUDED = frozenset(
    {
        "id",
        "created_at",
        "updated_at",
        "created_by",
        "created_by_name",
        "user",
        "file_path",
        "file_size",
        "file_uploaded_at",
        "settlement_count",
        "record_id",
    }
)

# EX-12：项目派生字段只随项目资源导出，其他资源一律不出现。
PROJECT_DERIVED = frozenset(
    {"project_name", "province", "city", "district", "address", "wechat_public"}
)

# EX-12：外键列导出名称、不导出 id——列挂在外键字段上，值取对应的 *_name 回显。
FOREIGN_KEY_NAME_FIELDS = {
    "fee_type": "fee_type_name",
    "investment_type": "investment_type_name",
    "file_type": "file_type_name",
    "record_type": "record_type_name",
    "contract_type": "contract_type_name",
    "owner": "owner_name",
}

# EX-04：写数值单元格的列。金额按两位小数，设备数量按整数。
MONEY_FIELDS = frozenset({"amount", "deposit_amount"})
INTEGER_FIELDS = frozenset({"device_count"})

# EX-06：布尔列导出「是 / 否」，空值为空单元格。
BOOLEAN_FIELDS = frozenset({"is_paid", "is_active"})

# EX-10：列宽默认 18，账号列更宽。
DEFAULT_COLUMN_WIDTH = 18
ACCOUNT_COLUMN_WIDTH = 30
ACCOUNT_FIELDS = frozenset({"payee_bank_account", "payer_bank_account", "bank_account"})

# 文本单元格长度上限：xlsx 单个单元格最多 32767 个字符；超限报 400，不静默截断（F-47）。
MAX_CELL_TEXT_LENGTH = 32767

# EX-05：这些前缀会被 Excel 当公式执行，写入前前置单引号按文本处理。
FORMULA_PREFIXES = ("=", "+", "-", "@")


class ExportSchemaError(ImproperlyConfigured):
    """payload 出现未登记的导出字段（EX-11）：宁可报错，不得静默丢列。"""


@dataclass(frozen=True)
class Domain:
    """一类资源的列元数据：顺序、中文名、排除项。"""

    order: tuple[str, ...]
    labels: dict[str, str]
    excluded: frozenset[str]


@dataclass(frozen=True)
class Resource:
    """一个导出端点的资源描述；权限不在这里，由视图类声明。"""

    name: str
    domain: Domain
    queryset: Callable
    serialize: Callable


# 第 5.1 节：项目字段表顺序与中文名。
PROJECT_DOMAIN = Domain(
    order=(
        "project_id",
        "project_name",
        "platform_tag",
        "cooperation_mode",
        "wechat_public",
        "operating_company",
        "province",
        "city",
        "district",
        "address",
        "status",
        "built_at",
        "end_at",
        "owner",
        "remark",
    ),
    labels={
        "project_id": "站点ID",
        "project_name": "站点名称",
        "platform_tag": "标识",
        "cooperation_mode": "合作模式",
        "wechat_public": "公众号",
        "operating_company": "运营公司",
        "province": "省",
        "city": "市",
        "district": "区县",
        "address": "详细地址",
        "status": "状态",
        "built_at": "建站时间",
        "end_at": "撤场时间",
        "owner": "项目负责人",
        "remark": "备注",
    },
    excluded=BASE_EXCLUDED,
)

# 第 5.2 节：合同字段表顺序与中文名。
CONTRACT_DOMAIN = Domain(
    order=(
        "project_id",
        "contract_code",
        "contract_name",
        "contract_type",
        "status",
        "device_count",
        "party_a",
        "party_b",
        "party_c",
        "sign_date",
        "start_date",
        "end_date",
        "deposit_amount",
        "file_name",
        "remark",
    ),
    labels={
        "project_id": "站点ID",
        "contract_code": "合同编号",
        "contract_name": "合同名称",
        "contract_type": "合同类型",
        "status": "状态",
        "device_count": "设备数量",
        "party_a": "甲方",
        "party_b": "乙方",
        "party_c": "丙方",
        "sign_date": "签订日期",
        "start_date": "开始日期",
        "end_date": "结束日期",
        "deposit_amount": "押金金额",
        "file_name": "文件名",
        "remark": "备注",
    },
    excluded=BASE_EXCLUDED | PROJECT_DERIVED,
)

# 第 5.3 节：结算字段表顺序与中文名（含「合同编号」，EX-13）。
SETTLEMENT_DOMAIN = Domain(
    order=(
        "project_id",
        "contract_code",
        "period_start",
        "period_end",
        "fee_type",
        "amount",
        "payee_name",
        "payee_bank_name",
        "payee_bank_account",
        "is_paid",
        "paid_date",
        "payer_name",
        "payer_bank_name",
        "payer_bank_account",
        "payment_method",
        "payment_reference",
        "remark",
    ),
    labels={
        "project_id": "站点ID",
        "contract_code": "合同编号",
        "period_start": "结算开始日期",
        "period_end": "结算结束日期",
        "fee_type": "费用类型",
        "amount": "金额",
        "payee_name": "收款方名称",
        # 5.3 里收付双方的同名列都叫「开户行」「账号」，两两重名就无法定位来源（EX-11），
        # 因此带上收/付前缀——已登记 F-45。
        "payee_bank_name": "收款方开户行",
        "payee_bank_account": "收款方账号",
        "is_paid": "是否已付",
        "paid_date": "付款日期",
        "payer_name": "付款方名称",
        "payer_bank_name": "付款方开户行",
        "payer_bank_account": "付款方账号",
        "payment_method": "付款方式",
        "payment_reference": "付款流水号",
        "remark": "备注",
    },
    excluded=BASE_EXCLUDED | PROJECT_DERIVED,
)

# 第 5.4 节：投入字段表顺序与中文名。
INVESTMENT_DOMAIN = Domain(
    order=(
        "project_id",
        "investment_type",
        "amount",
        "paid_date",
        "payee_name",
        "payee_bank_name",
        "payee_bank_account",
        "payer_name",
        "payer_bank_name",
        "payer_bank_account",
        "payment_method",
        "payment_reference",
        "remark",
    ),
    labels={
        "project_id": "站点ID",
        "investment_type": "投入类型",
        "amount": "金额",
        "paid_date": "付款日期",
        "payee_name": "收款方名称",
        "payee_bank_name": "收款方开户行",
        "payee_bank_account": "收款方账号",
        "payer_name": "付款方名称",
        "payer_bank_name": "付款方开户行",
        "payer_bank_account": "付款方账号",
        "payment_method": "付款方式",
        "payment_reference": "付款流水号",
        "remark": "备注",
    },
    excluded=BASE_EXCLUDED | PROJECT_DERIVED,
)

# 第 5.5 节：项目文件字段表顺序与中文名（file_name 表头统一「文件名」）。
PROJECT_FILE_DOMAIN = Domain(
    order=(
        "project_id",
        "file_type",
        "title",
        "file_no",
        "party_a",
        "party_b",
        "party_c",
        "file_date",
        "valid_until",
        "remark",
        "file_name",
    ),
    labels={
        "project_id": "站点ID",
        "file_type": "文件性质",
        "title": "文件名称",
        "file_no": "文件编号",
        "party_a": "甲方",
        "party_b": "乙方",
        "party_c": "丙方",
        "file_date": "签署/出具日期",
        "valid_until": "有效期至",
        "remark": "备注",
        "file_name": "文件名",
    },
    excluded=BASE_EXCLUDED | PROJECT_DERIVED,
)

# 第 5.6 节：杂项备查字段表顺序与中文名（无项目字段）。
MISC_DOMAIN = Domain(
    order=(
        "record_type",
        "title",
        "record_no",
        "party_a",
        "party_b",
        "party_c",
        "sign_date",
        "valid_until",
        "remark",
        "file_name",
    ),
    labels={
        "record_type": "类型",
        "title": "标题",
        "record_no": "编号",
        "party_a": "甲方",
        "party_b": "乙方",
        "party_c": "丙方",
        "sign_date": "签署日期",
        "valid_until": "有效期至",
        "remark": "备注",
        "file_name": "文件名",
    },
    excluded=BASE_EXCLUDED | PROJECT_DERIVED,
)

# 第 5.7 节：往来单位字段表顺序与中文名（address 是「公司地址」，与项目不同）。
PARTNER_DOMAIN = Domain(
    order=(
        "name",
        "credit_code",
        "bank_name",
        "bank_account",
        "address",
        "phone",
        "contact_person",
        "remark",
        "is_active",
    ),
    labels={
        "name": "公司名称",
        "credit_code": "统一社会信用代码",
        "bank_name": "开户行",
        "bank_account": "账号",
        "address": "公司地址",
        "phone": "联系电话",
        "contact_person": "联系人",
        "remark": "备注",
        "is_active": "启用",
    },
    # 往来单位的 address 是它自己的「公司地址」（5.7），不是项目派生字段（AP-16）。
    excluded=BASE_EXCLUDED,
)

# 第 5.9 节：操作日志字段表顺序与中文名；created_at 是日志唯一的操作时间，
# 属业务字段，按 EX-12 的日志例外照常导出，因此从排除项里去掉。
LOG_DOMAIN = Domain(
    order=(
        "username",
        "action",
        "table_name",
        "record_desc",
        "changes",
        "ip_address",
        "created_at",
    ),
    labels={
        "username": "操作人用户名",
        "action": "操作类型",
        "table_name": "表名",
        "record_desc": "记录描述",
        "changes": "变更内容",
        "ip_address": "IP地址",
        "created_at": "操作时间",
    },
    excluded=BASE_EXCLUDED - {"created_at"},
)

# 导出端点白名单：只有这 13 个资源（EX-14：类型字典、用户、密码重置不提供导出）。
RESOURCES: dict[str, Resource] = {
    "car-projects": Resource(
        name="汽车项目",
        domain=PROJECT_DOMAIN,
        queryset=partial(projects.filtered_queryset, model=CarProject),
        serialize=projects.serialize_items,
    ),
    "bike-projects": Resource(
        name="单车项目",
        domain=PROJECT_DOMAIN,
        queryset=partial(projects.filtered_queryset, model=BikeProject),
        serialize=projects.serialize_items,
    ),
    "car-contracts": Resource(
        name="汽车合同",
        domain=CONTRACT_DOMAIN,
        queryset=partial(contracts.filtered_queryset, model=CarContract),
        serialize=partial(
            contracts.serialize_items,
            project_model=CarProject,
            settlement_model=CarSettlement,
            include_settlement_count=False,
        ),
    ),
    "bike-contracts": Resource(
        name="单车合同",
        domain=CONTRACT_DOMAIN,
        queryset=partial(contracts.filtered_queryset, model=BikeContract),
        serialize=partial(
            contracts.serialize_items,
            project_model=BikeProject,
            settlement_model=BikeSettlement,
            include_settlement_count=False,
        ),
    ),
    "car-settlements": Resource(
        name="汽车结算",
        domain=SETTLEMENT_DOMAIN,
        queryset=partial(settlements.filtered_queryset, model=CarSettlement),
        serialize=settlements.serialize_items,
    ),
    "bike-settlements": Resource(
        name="单车结算",
        domain=SETTLEMENT_DOMAIN,
        queryset=partial(settlements.filtered_queryset, model=BikeSettlement),
        serialize=settlements.serialize_items,
    ),
    "car-investments": Resource(
        name="汽车投入",
        domain=INVESTMENT_DOMAIN,
        queryset=partial(investments.filtered_queryset, model=CarProjectInvestment),
        serialize=investments.serialize_items,
    ),
    "bike-investments": Resource(
        name="单车投入",
        domain=INVESTMENT_DOMAIN,
        queryset=partial(investments.filtered_queryset, model=BikeProjectInvestment),
        serialize=investments.serialize_items,
    ),
    "car-project-files": Resource(
        name="汽车项目文件",
        domain=PROJECT_FILE_DOMAIN,
        queryset=partial(project_files.filtered_queryset, model=CarProjectFile),
        serialize=project_files.serialize_items,
    ),
    "bike-project-files": Resource(
        name="单车项目文件",
        domain=PROJECT_FILE_DOMAIN,
        queryset=partial(project_files.filtered_queryset, model=BikeProjectFile),
        serialize=project_files.serialize_items,
    ),
    "misc-records": Resource(
        name="杂项备查",
        domain=MISC_DOMAIN,
        queryset=misc_records.filtered_queryset,
        serialize=misc_records.serialize_items,
    ),
    "business-partners": Resource(
        name="往来单位",
        domain=PARTNER_DOMAIN,
        queryset=business_partners.filtered_queryset,
        serialize=business_partners.serialize_items,
    ),
    "operation-logs": Resource(
        name="操作日志",
        domain=LOG_DOMAIN,
        queryset=operation_logs.filtered_queryset,
        serialize=operation_logs.serialize_items,
    ),
}



def column_keys(domain: Domain, payload: dict | None = None) -> list[str]:
    """导出列：空结果用登记的顺序，有数据时由 payload 键推导再按登记顺序排。

    payload 里出现未登记的键 → `ExportSchemaError`（EX-11：不得静默丢列）。
    """
    if payload is None:
        return list(domain.order)

    excluded = domain.excluded
    present: list[str] = []
    for key in payload:
        if key in excluded:
            continue
        if key in FOREIGN_KEY_NAME_FIELDS:
            # 外键列只在有 *_name 回显时导出，避免出现整列空值。
            if FOREIGN_KEY_NAME_FIELDS[key] not in payload:
                continue
        elif key.endswith("_name") and key[: -len("_name")] in FOREIGN_KEY_NAME_FIELDS:
            # *_name 已被外键列承载，不再单独占一列。
            continue
        if key not in domain.labels or key not in domain.order:
            raise ExportSchemaError(f"导出列 {key} 缺少中文名或顺序登记（EX-11）")
        present.append(key)

    if len(set(present)) != len(present):  # pragma: no cover - 由登记表结构保证
        raise ExportSchemaError("导出列重复（EX-11）")
    return [key for key in domain.order if key in present]


def column_labels(domain: Domain, payload: dict | None = None) -> list[str]:
    return [domain.labels[key] for key in column_keys(domain, payload)]


def _value_of(key: str, payload: dict):
    """取值：外键列取 *_name，其余取自身（EX-12）。"""
    source = FOREIGN_KEY_NAME_FIELDS.get(key, key)
    return payload.get(source)


def _text_cell(value) -> str:
    """文本单元格：先清掉 xlsx 不接受的控制字符（EX-05 的转义在写入时做）。"""
    return ILLEGAL_CHARACTERS_RE.sub("", str(value))


def _escape_formula(text: str) -> str:
    """EX-05：以 = + - @ 开头时前置单引号，按文本写入。"""
    return "'" + text if text.startswith(FORMULA_PREFIXES) else text


def _changes_text(value) -> str:
    """Q-09：`changes` 原样导出 JSON 字符串（表头「变更内容」）。"""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _action_text(value) -> str:
    """EX-14：动作导出中文值。"""
    if value is None:
        return ""
    return operation_logs.ACTION_LABELS.get(value, value)


# 需要改写取值的列：只登记两处，都在 EX-14 的日志导出里。
VALUE_TRANSFORMS = {
    "action": _action_text,
    "changes": _changes_text,
}


def _write_value(cell, key: str, payload: dict, label: str) -> None:
    value = _value_of(key, payload)
    if key in VALUE_TRANSFORMS:
        value = VALUE_TRANSFORMS[key](value)
    if value is None or value == "":
        return
    if key in MONEY_FIELDS:
        cell.value = Decimal(str(value)).quantize(Decimal("0.01"))
        cell.number_format = "0.00"
        return
    if key in INTEGER_FIELDS:
        cell.value = int(value)
        cell.number_format = "0"
        return
    if key in BOOLEAN_FIELDS:
        cell.value = "是" if value else "否"
        return
    text = _text_cell(value)
    if len(text) > MAX_CELL_TEXT_LENGTH:
        raise BusinessError(
            f"字段「{label}」内容 {len(text)} 字符，超过 Excel 单元格上限 "
            f"{MAX_CELL_TEXT_LENGTH} 字符，请缩短后再导出"
        )
    cell.value = _escape_formula(text)


def _column_width(key: str) -> float:
    return ACCOUNT_COLUMN_WIDTH if key in ACCOUNT_FIELDS else DEFAULT_COLUMN_WIDTH


def build_workbook(domain: Domain, sheet_name: str, payloads: list[dict]) -> Workbook:
    """把 payload 列表写成一张表；空结果也返回只有表头的表（EX-08）。"""
    keys = column_keys(domain, payloads[0] if payloads else None)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sheet_name[:31]

    header_fill = PatternFill("solid", fgColor="D9E1F2")
    header_font = Font(bold=True)
    for index, key in enumerate(keys, start=1):
        cell = sheet.cell(row=1, column=index, value=domain.labels[key])
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        sheet.column_dimensions[get_column_letter(index)].width = _column_width(key)

    for row_index, payload in enumerate(payloads, start=2):
        for column_index, key in enumerate(keys, start=1):
            _write_value(
                sheet.cell(row=row_index, column=column_index), key, payload, domain.labels[key]
            )

    return workbook


def _row_count(queryset) -> int:
    """EX-02：对筛选后的查询集计数（测试可 mock 它，避免造 5 万行）。"""
    return queryset.count()


def export_filename(resource_name: str) -> str:
    """EX-09：`{资源}导出_{YYYYMMDDHHMMSS}.xlsx`，时间戳取本地时间、精确到秒。"""
    return f"{resource_name}导出_{timezone.localtime():%Y%m%d%H%M%S}.xlsx"


def excel_response(workbook: Workbook, filename: str) -> HttpResponse:
    """xlsx 二进制响应；中文文件名按 RFC 5987 编码，不乱码也不做头注入。"""
    buffer = BytesIO()
    workbook.save(buffer)
    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    ascii_fallback = "export.xlsx"
    response["Content-Disposition"] = (
        f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quote(filename)}'
    )
    return response


class ExportView(APIView):
    """GET /api/{资源}/export-excel/：与列表同一查询集，不受分页影响。

    认证与权限沿用全局默认（登录即可用、待改密账号拒绝）；操作日志的导出
    在子类上收紧为仅超管（LG-10）。
    """

    resource = ""

    def get(self, request):
        spec = RESOURCES[self.resource]
        queryset = spec.queryset(request)
        total = _row_count(queryset)
        if total > MAX_EXPORT_ROWS:
            raise BusinessError(
                f"本次筛选结果 {total} 行，超过单次导出上限 {MAX_EXPORT_ROWS} 行，"
                "请缩小筛选范围后再导出"
            )

        payloads = spec.serialize(queryset)
        workbook = build_workbook(spec.domain, spec.name, payloads)
        return excel_response(workbook, export_filename(spec.name))


class CarProjectExportView(ExportView):
    resource = "car-projects"


class BikeProjectExportView(ExportView):
    resource = "bike-projects"


class CarContractExportView(ExportView):
    resource = "car-contracts"


class BikeContractExportView(ExportView):
    resource = "bike-contracts"


class CarSettlementExportView(ExportView):
    resource = "car-settlements"


class BikeSettlementExportView(ExportView):
    resource = "bike-settlements"


class CarInvestmentExportView(ExportView):
    resource = "car-investments"


class BikeInvestmentExportView(ExportView):
    resource = "bike-investments"


class CarProjectFileExportView(ExportView):
    resource = "car-project-files"


class BikeProjectFileExportView(ExportView):
    resource = "bike-project-files"


class MiscRecordExportView(ExportView):
    resource = "misc-records"


class BusinessPartnerExportView(ExportView):
    resource = "business-partners"


class OperationLogExportView(ExportView):
    """操作日志是只读列表，导出同样只读；仅超管（LG-10、EX-14）。"""

    resource = "operation-logs"
    permission_classes = [IsSuperUser]
