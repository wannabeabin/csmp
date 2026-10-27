"""
导入导出 API — 基于 openpyxl
支持：合同/结算的 Excel 模板下载、批量导入、按筛选条件导出
"""
from drf_spectacular.utils import extend_schema, OpenApiTypes
import io
import logging
import zipfile
from datetime import datetime
from decimal import Decimal, InvalidOperation
from django.contrib.auth.models import User
from django.db import models
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from urllib.parse import quote

from .models import (
    CarProject,
    BikeProject,
    CarContract,
    BikeContract,
    CarSettlement,
    BikeSettlement,
    OperationLog,
    BusinessType,
)
from .permissions import user_has_perm
from .platform.excel import MAX_EXPORT_ROWS, excel_text

logger = logging.getLogger(__name__)

# 单次导入行数上限：超过后请求会长时间占用 worker，且错误信息难以阅读
MAX_IMPORT_ROWS = 5000

# 导入文件大小上限：load_workbook 会把整个 zip 解压进内存，
# 一个几百 MB 的 xlsx 足以把 worker 拖死，必须在解析前拦截
MAX_IMPORT_FILE_SIZE = 10 * 1024 * 1024

# 解压后的总大小上限：xlsx 本质是 zip，10MB 的压缩包可能解压出
# 几 GB 内容（压缩炸弹），只看上传文件大小拦不住，必须看解压总大小。
MAX_IMPORT_UNCOMPRESSED_SIZE = 100 * 1024 * 1024


# 数据类型 → 操作日志的表名（与 OperationLog.TABLE_CHOICES 保持一致）
LOG_TABLE_NAMES = {
    'car-projects': 'car_projects',
    'bike-projects': 'bike_projects',
    'car-contracts': 'car_contracts',
    'bike-contracts': 'bike_contracts',
    'car-settlements': 'car_settlements',
    'bike-settlements': 'bike_settlements',
}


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


# 数据类型 → 权限模块，避免只有「导入/导出」权限的人越权操作其他业务线
TYPE_MODULES = {
    'car-projects': 'car_projects',
    'bike-projects': 'bike_projects',
    'car-contracts': 'car_contracts',
    'bike-contracts': 'bike_contracts',
    'car-settlements': 'car_settlements',
    'bike-settlements': 'bike_settlements',
}


def _check_type_perm(user, data_type, action='view'):
    """校验用户对该模块是否具备指定动作权限

    导入是独立动作（``<模块>.import``），查看类接口（模板/导出）
    要求 ``<模块>.view``。这样「只能导项目、不能导合同」可以单独授权。
    """
    module = TYPE_MODULES.get(data_type)
    if not module:
        return True
    from .rbac import has_action
    return has_action(user, module, action)


def _get_serializer_class(data_type):
    """按数据类型返回对应的 ModelSerializer"""
    from .serializers import (
        CarProjectSerializer, BikeProjectSerializer,
        CarContractSerializer, BikeContractSerializer,
        CarSettlementSerializer, BikeSettlementSerializer,
    )
    mapping = {
        'car-projects': CarProjectSerializer,
        'bike-projects': BikeProjectSerializer,
        'car-contracts': CarContractSerializer,
        'bike-contracts': BikeContractSerializer,
        'car-settlements': CarSettlementSerializer,
        'bike-settlements': BikeSettlementSerializer,
    }
    return mapping.get(data_type)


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


def _get_model_by_type(data_type):
    """根据类型获取 Model"""
    mapping = {
        'car-projects': CarProject,
        'bike-projects': BikeProject,
        'car-contracts': CarContract,
        'bike-contracts': BikeContract,
        'car-settlements': CarSettlement,
        'bike-settlements': BikeSettlement,
    }
    return mapping.get(data_type)


def _get_fields_by_type(data_type):
    """根据类型获取字段定义"""
    if data_type in ('car-projects', 'bike-projects'):
        return PROJECT_FIELDS
    if data_type in ('car-contracts', 'bike-contracts'):
        return CONTRACT_FIELDS
    if data_type in ('car-settlements', 'bike-settlements'):
        return SETTLEMENT_FIELDS
    return []


def _export_fields(data_type):
    """导出列 = 小区名称 + 报表字段

    小区名称不参与导入（导入以 project_id 为准），但导出时没有名称
    整张表只看得到一串ID，故只在导出路径补一列。
    """
    fields = list(_get_fields_by_type(data_type))
    if data_type in ('car-contracts', 'bike-contracts'):
        # 公众号已不落合同表，导出时从项目表带出
        return [
            ('project_name', '小区名称', False),
            ('wechat_public', '公众号', False),
        ] + fields
    if data_type in ('car-settlements', 'bike-settlements'):
        return [('project_name', '小区名称', False)] + fields
    return fields


def _parse_value(value, field_name):
    """根据字段名做类型转换"""
    is_empty = value is None or value == ''

    # 日期时间字段（平台格式 2023-12-09 09:38:47，按当前时区补 aware）
    if field_name in ('built_at', 'end_at'):
        if is_empty:
            return None
        if isinstance(value, datetime):
            dt = value
        elif hasattr(value, 'year'):
            dt = datetime(value.year, value.month, value.day)
        else:
            text = str(value).strip().replace('/', '-')
            dt = None
            for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
                try:
                    dt = datetime.strptime(text, fmt)
                    break
                except ValueError:
                    continue
            if dt is None:
                raise ValueError(f'时间格式不正确：{value}')
        if timezone.is_naive(dt):
            dt = timezone.make_aware(dt, timezone.get_current_timezone())
        return dt

    # 日期字段
    date_fields = [
        'sign_date', 'start_date', 'end_date',
        'deposit_paid_date', 'deposit_return_date',
        'period_start', 'period_end', 'paid_date',
    ]
    if field_name in date_fields:
        if is_empty:
            return None
        if hasattr(value, 'date'):
            return value.date()
        # 兼容 2026/7/1、2026.7.1、带时分秒等常见写法；
        # 交给 DRF 只认 ISO 格式，用户从 WPS 复制出来的日期会整行失败
        text = str(value).strip().replace('/', '-').replace('.', '-')
        for fmt in ('%Y-%m-%d', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        raise ValueError(f'日期格式不正确：{value}')

    # 数字字段：空值按 0 处理（列是 NOT NULL），但填了非法内容必须报错。
    # 早前一律静默返回 0，用户填「1200元」会变成 0 且毫无提示，金额就这么丢了。
    if field_name == 'device_count':
        if is_empty:
            return 0
        try:
            number = float(value)
        except (ValueError, TypeError):
            raise ValueError(f'设备数量应为整数：{value}')
        # 12.5 台静默截成 12 台会与现场对不上数，明确报错让用户改表
        if not number.is_integer():
            raise ValueError(f'设备数量应为整数：{value}')
        return int(number)

    if field_name in ('deposit_amount', 'amount'):
        if is_empty:
            return Decimal('0')
        try:
            number = Decimal(str(value).strip())
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError(f'金额格式不正确：{value}')
        if not number.is_finite():
            raise ValueError(f'金额格式不正确：{value}')
        return number

    # 布尔字段：空值取默认（未付 / 启用）
    if field_name in ('is_paid', 'is_active'):
        if is_empty:
            return False
        if isinstance(value, bool):
            return value
        return str(value).strip() in ('是', 'Y', 'y', '1', 'true', 'True', 'TRUE')

    # 银行账号：Excel 把纯数字账号存成 float，直接 str() 会多出「.0」，
    # 用户看到自己的账号被改写会怀疑数据出错，这里去掉多余小数尾巴
    if field_name in ('payee_bank_account', 'payer_bank_account'):
        if is_empty:
            return None
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value).strip()

    # 导出时空值写成「未设置」便于阅读，重复导入时若不还原成空值，
    # 项目表里就会真的存下「未设置」这三个字，筛选与统计都不再认得出
    if field_name in ('platform_tag', 'cooperation_mode'):
        if is_empty or str(value).strip() == '未设置':
            return None
        return str(value).strip()

    # 默认当字符串
    if is_empty:
        return None
    return str(value).strip()


def _is_empty_row(row):
    """判断整行是否为空

    不能直接用 any(row)：设备数量 0、是否已付 False 这类值都是有效数据，
    用 any() 会把它们误判为空行整行跳过。
    """
    for value in row:
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return False
    return True


def _is_marker_row(row):
    """判断某一行是否是模板的「*必填」标记行

    模板第 2 行只在必填列写 ``*必填``，其余列为空。用户自己做的表
    第 2 行就是数据，不能被当成标记行跳过。判定标准：非空单元格
    全部以 ``*`` 开头；整行全空也算标记行（非必填列全空的情况）。
    """
    for value in row:
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        if not (isinstance(value, str) and value.strip().startswith('*')):
            return False
    return True


def _resolve_fee_type(value):
    """把导入表里的费用类型名称解析成字典外键 id

    结算表已改为外键关联字典，Excel 里仍让用户填名称（比填 id 直观），
    这里做一次转换。名称不存在或已停用时明确报错，不静默丢弃。
    """
    if isinstance(value, int):
        return value
    name = str(value).strip()
    # 必须限定 scope：不同适用范围可以有同名类型（如两组的「其他」），
    # 只按名称查会取到投入组的那条，结算导入便被判「类型不适用」
    fee_type = BusinessType.objects.filter(
        name=name, scope='settlement',
    ).first()
    if not fee_type:
        raise ValueError(
            f'结算费用类型「{name}」不存在，请先在「类型字典」的「结算」分组中维护'
        )
    if not fee_type.is_active:
        raise ValueError(
            f'结算费用类型「{name}」已停用，请先在「类型字典」中启用或改用其他类型'
        )
    return fee_type.id


def _record_desc(obj, data_type):
    """生成可读的记录描述，与各 ViewSet 的 LOG_DESC_FIELDS 保持一致"""
    if data_type.endswith('projects'):
        return f'{getattr(obj, "project_id", "") or ""} - {getattr(obj, "project_name", "") or ""}'
    if data_type.endswith('contracts'):
        return f'{getattr(obj, "contract_code", "") or ""} - {getattr(obj, "project_name", "") or ""}'
    return f'{getattr(obj, "project_name", "") or ""} - {getattr(obj, "fee_type", "") or ""}'


# ============================================================
# 模板下载
# ============================================================

class TemplateDownloadView(APIView):
    """下载导入模板"""
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, data_type):
        fields = _get_fields_by_type(data_type)
        if not fields:
            return Response({'error': '类型错误'}, status=status.HTTP_400_BAD_REQUEST)
        # 模板不含任何业务数据，只有列契约：为导入服务，因此「查看」或
        # 「导入」任一权限即可。只给 import 的角色拿不到模板，等于让人
        # 能导却不知道列怎么填。
        if not (
            _check_type_perm(request.user, data_type, 'view')
            or _check_type_perm(request.user, data_type, 'import')
        ):
            return Response(
                {'error': '没有该业务线的查看或导入权限'},
                status=status.HTTP_403_FORBIDDEN,
            )

        wb = Workbook()
        ws = wb.active
        ws.title = '数据模板'

        # 表头
        headers = [f[1] for f in fields]
        ws.append(headers)

        # 必填标记行（第2行，红色提示）
        required_row = ['*必填' if f[2] else '' for f in fields]
        ws.append(required_row)

        # 示例行（第3行）
        if data_type in ('car-projects', 'bike-projects'):
            sample = [
                '10001', '示例小区', '未设置', '未设置', '66物联', '示例运营公司',
                '云南省', '昆明市', '五华区', '示例路1号',
                '运营中', '2023-12-09 09:38:47', '', 'zhangsan', '是', '备注内容',
            ]
        elif data_type in ('car-contracts', 'bike-contracts'):
            sample = [
                '10001', 10,
                '我方公司', '对方公司', '',
                'HT-2026-001', '示例合同', '项目合同', '进行中',
                '2026-01-01', '2026-01-01', '2028-12-31',
                10000, '已支付', '2026-01-15', '', '备注内容',
            ]
        else:
            sample = [
                '10001', '',
                '2026-07-01', '2026-07-31',
                '电费', 1200.50,
                'XX物业', '中国银行昆明分行', '6222020000001234',
                '我方运营公司', '工商银行昆明分行', '6222080000008888',
                '否', '', '银行转账', 'LS2026001',
                '备注',
            ]
        # 示例写在表头批注里，不再单独占一行：
        # 早前示例固定在第 3 行，用户不删除就会连同真实数据一起被导入
        ws.cell(row=1, column=1).comment = Comment(
            '示例：' + '，'.join('' if v is None else str(v) for v in sample),
            '系统', width=420, height=180,
        )

        # 调整列宽；账号列额外设为文本格式，否则 Excel 会把 16 位以上
        # 账号改写成科学计数法，粘回来就是一串 6.22202E+15
        for i in range(1, len(fields) + 1):
            letter = ws.cell(row=1, column=i).column_letter
            ws.column_dimensions[letter].width = 18
            if fields[i - 1][0].endswith('bank_account'):
                ws.column_dimensions[letter].number_format = '@'

        # 第1行加粗
        from openpyxl.styles import Font, PatternFill
        header_font = Font(bold=True, color='FFFFFF')
        header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
        for col in range(1, len(fields) + 1):
            cell = ws.cell(row=1, column=col)
            cell.font = header_font
            cell.fill = header_fill

        # 必填行标红
        required_font = Font(color='FF0000', bold=True)
        for col in range(1, len(fields) + 1):
            if fields[col - 1][2]:
                ws.cell(row=2, column=col).font = required_font

        # 写入响应
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        type_names = {
            'car-projects': '汽车项目导入模板',
            'bike-projects': '单车项目导入模板',
            'car-contracts': '汽车合同导入模板',
            'bike-contracts': '单车合同导入模板',
            'car-settlements': '汽车结算导入模板',
            'bike-settlements': '单车结算导入模板',
        }
        filename = type_names.get(data_type, '导入模板') + '.xlsx'

        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename*=UTF-8\'\'{quote(filename)}'
        return response


# ============================================================
# 批量导入
# ============================================================

class ImportView(APIView):
    """批量导入 Excel"""
    permission_classes = [IsAuthenticated]

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    def post(self, request, data_type):
        model_class = _get_model_by_type(data_type)
        fields = _get_fields_by_type(data_type)
        serializer_class = _get_serializer_class(data_type)
        if not model_class or not fields or not serializer_class:
            return Response({'error': '类型错误'}, status=status.HTTP_400_BAD_REQUEST)

        # 检查权限：既要有导入权限，也要有该业务线的编辑权限
        user = request.user
        if not user_has_perm(user, 'can_import'):
            return Response({'error': '没有导入权限'}, status=status.HTTP_403_FORBIDDEN)
        if not _check_type_perm(user, data_type, 'import'):
            return Response({'error': '没有该业务线的编辑权限'}, status=status.HTTP_403_FORBIDDEN)

        file_obj = request.FILES.get('file')
        if not file_obj:
            return Response({'error': '请上传文件'}, status=status.HTTP_400_BAD_REQUEST)
        if file_obj.size and file_obj.size > MAX_IMPORT_FILE_SIZE:
            return Response(
                {'error': f'文件不能超过 {MAX_IMPORT_FILE_SIZE // (1024 * 1024)}MB，请拆分后分批导入'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            # xlsx 是 zip 容器：先看解压后的总大小，防止 10MB 的压缩炸弹
            # 在 load_workbook 里膨胀成几 GB
            file_obj.seek(0)
            with zipfile.ZipFile(file_obj) as archive:
                uncompressed = sum(item.file_size for item in archive.infolist())
            if uncompressed > MAX_IMPORT_UNCOMPRESSED_SIZE:
                return Response(
                    {'error': (
                        f'文件解压后超过 {MAX_IMPORT_UNCOMPRESSED_SIZE // (1024 * 1024)}MB，'
                        '请拆分后分批导入'
                    )},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            file_obj.seek(0)
            # read_only 模式按行流式读取，避免把整张工作表一次性载入内存
            wb = load_workbook(file_obj, data_only=True, read_only=True)
            ws = wb.active
        except Exception as e:
            return Response({'error': f'文件解析失败: {str(e)}'}, status=status.HTTP_400_BAD_REQUEST)

        # 流式读取：表头单独取，之后只收集非空行，并保留真实行号。
        # 两个坑：
        # 1. 不能硬编码「数据从第 3 行开始」——用户按模板删掉第 2 行
        #    「*必填」标记后（很常见），真实数据会被整段跳过。
        # 2. 不能把表格里的空行算进 5000 行上限——Excel 常因格式残留
        #    留下几千个空行（max_row 虚高），只有几行数据的文件会被
        #    误判「超过 5000 行」。空行直接跳过，行号单独计数。
        iterator = ws.iter_rows(values_only=True)
        try:
            header_row = next(iterator)
        except StopIteration:
            wb.close()
            return Response({'error': '文件中没有数据'}, status=status.HTTP_400_BAD_REQUEST)

        rows = []
        for row_number, row in enumerate(iterator, start=2):
            # 第 2 行若是模板的「*必填」标记行则跳过
            if row_number == 2 and _is_marker_row(row):
                continue
            if _is_empty_row(row):
                continue
            rows.append((row_number, row))
            if len(rows) > MAX_IMPORT_ROWS:
                break
        wb.close()
        if not rows:
            return Response({'error': '文件中没有数据'}, status=status.HTTP_400_BAD_REQUEST)
        if len(rows) > MAX_IMPORT_ROWS:
            return Response(
                {'error': f'单次最多导入 {MAX_IMPORT_ROWS} 行，请分批导入'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 按表头名匹配字段，而不是按列位置：模板增列、用户调换列序都不会错位
        label_to_field = {label: name for name, label, _ in fields}
        col_map = {}
        for idx, label in enumerate(header_row):
            field = label_to_field.get(str(label).strip() if label is not None else '')
            if field and field not in col_map.values():
                col_map[idx] = field

        missing_required = [
            label for name, label, required in fields
            if required and name not in col_map.values()
        ]
        if missing_required:
            return Response(
                {'error': f'表头缺少必填列：{"、".join(missing_required)}，请下载最新模板'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        created_count = 0
        skipped_count = 0
        errors = []
        # 按动作分组：项目/合同走「已存在则更新」的幂等导入，
        # 全部记成 create 会让审计看不出哪些行是覆盖
        log_items = {'create': [], 'update': []}

        # 已存在的记录必须在自己范围内才能覆盖，否则等于越权改写他人数据
        from .scoping import project_in_scope
        module = TYPE_MODULES.get(data_type)

        for row_idx, row in rows:
            try:
                data = {}
                for i, field_name in col_map.items():
                    if i < len(row):
                        data[field_name] = _parse_value(row[i], field_name)

                # 空单元格统一丢弃，让序列化器的默认值生效；
                # 必填字段被丢弃后会由序列化器报「必填」，不会被静默写入
                data = {k: v for k, v in data.items() if v is not None}

                # 结算的「费用类型」在 Excel 里填名称，库里存的是字典外键
                if 'fee_type' in data:
                    data['fee_type'] = _resolve_fee_type(data['fee_type'])

                # 负责人按登录用户名匹配（填 id 没人记得住）
                if 'owner' in data:
                    owner_name = str(data['owner']).strip()
                    owner = User.objects.filter(username=owner_name).first()
                    if owner is None:
                        errors.append(
                            f'第{row_idx}行：负责人「{owner_name}」不存在，'
                            '请填写登录用户名'
                        )
                        continue
                    # 非全量范围只能把自己设为负责人：否则导入后项目
                    # 立刻落到自己的可见范围之外，用户会以为数据丢了
                    from .rbac import scope_of
                    if (scope_of(user, module, 'import') not in ('all', 'line')
                            and owner.pk != user.pk):
                        errors.append(
                            f'第{row_idx}行：你只能把负责人设为自己'
                        )
                        continue
                    data['owner'] = owner.pk

                # 项目表按小区ID幂等更新，便于反复导入平台数据
                instance = None
                if data_type in ('car-projects', 'bike-projects') and data.get('project_id'):
                    instance = model_class.objects.filter(
                        project_id=data['project_id']
                    ).first()

                    # 已存在的项目必须在自己的数据范围内，否则拒绝覆盖
                    if module and not project_in_scope(
                        user, module, data['project_id'], 'import',
                    ):
                        errors.append(
                            f"第{row_idx}行：项目「{data['project_id']}」不在你的数据范围内"
                        )
                        continue

                # 合同没有唯一约束，重复导入会整批再插一遍；
                # 「项目 + 合同编号」可以唯一确定一份合同，命中则更新
                elif data_type in ('car-contracts', 'bike-contracts'):
                    if data.get('project_id') and data.get('contract_code'):
                        instance = model_class.objects.filter(
                            project_id=data['project_id'],
                            contract_code=data['contract_code'],
                        ).first()
                        if instance is not None and module and not project_in_scope(
                            user, module, data['project_id'], 'import',
                        ):
                            errors.append(
                                f"第{row_idx}行：合同「{data['contract_code']}」不在你的数据范围内"
                            )
                            continue

                # 结算没有编号，用业务键（项目/类型/周期/金额/收款方）判重：
                # 完全相同的一行视为重复导入，直接跳过
                elif data_type in ('car-settlements', 'bike-settlements'):
                    dedup_keys = (
                        'project_id', 'fee_type', 'period_start', 'period_end', 'amount',
                    )
                    if all(k in data for k in dedup_keys):
                        filters = {k: data[k] for k in dedup_keys}
                        filters['payee_name'] = data.get('payee_name')
                        if model_class.objects.filter(**filters).exists():
                            skipped_count += 1
                            continue

                # 新建项目默认由导入人负责，避免「本人」范围的人导完看不到
                if data_type in ('car-projects', 'bike-projects') and instance is None:
                    data.setdefault('owner', user.id)

                # 统一走序列化器：枚举值、类型、必填、项目存在性全部由此保证。
                # 早前直接 create(**data) 会绕过 choices，把「进行中」这类
                # 已废弃状态重新写进库里，后续筛选与统计都会错乱。
                # context 必须传 request：范围校验依赖当前用户；
                # scope_action 显式传 import，否则会按「新增」范围判断，
                # 只有导入权限、没有新增权限的用户会被整批拒绝。
                serializer = serializer_class(
                    instance=instance, data=data,
                    context={'request': request, 'scope_action': 'import'},
                )
                if not serializer.is_valid():
                    errors.append(
                        f'第{row_idx}行：{_format_serializer_errors(serializer.errors)}'
                    )
                    continue

                save_kwargs = {}
                if data_type in ('car-settlements', 'bike-settlements'):
                    save_kwargs['created_by'] = user

                obj = serializer.save(**save_kwargs)
                created_count += 1
                action = 'update' if instance is not None else 'create'
                log_items[action].append((obj.id, _record_desc(obj, data_type), None))

            except Exception as e:
                errors.append(f'第{row_idx}行：{str(e)}')

        # 批量补写操作日志，保持「全表增删改自动审计」的一致性
        for action, items in log_items.items():
            if not items:
                continue
            try:
                OperationLog.log_many(
                    request, action,
                    LOG_TABLE_NAMES.get(data_type, data_type),
                    items,
                )
            except Exception:
                logger.warning(
                    '导入操作日志写入失败（%s）', data_type, exc_info=True,
                )

        return Response({
            'message': (
                f'导入完成，成功 {created_count} 条'
                + (f'，跳过重复 {skipped_count} 条' if skipped_count else '')
                + f'，失败 {len(errors)} 条'
            ),
            'success_count': created_count,
            'skipped_count': skipped_count,
            'error_count': len(errors),
            'errors': errors[:100],  # 最多返回100条错误
        })


# ============================================================
# 按筛选条件导出 Excel
# ============================================================

class ExportView(APIView):
    """按筛选条件导出 Excel"""
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, data_type):
        model_class = _get_model_by_type(data_type)
        base_fields = _get_fields_by_type(data_type)
        if not model_class or not base_fields:
            return Response({'error': '类型错误'}, status=status.HTTP_400_BAD_REQUEST)
        fields = _export_fields(data_type)

        # 检查权限：导出是模块级动作，不能只看全局开关 ——
        # 否则「能导项目」就等于「能导所有业务线」。
        if not _check_type_perm(request.user, data_type, 'export'):
            return Response({'error': '没有该业务线的导出权限'}, status=status.HTTP_403_FORBIDDEN)
        if not _check_type_perm(request.user, data_type, 'view'):
            return Response({'error': '没有该业务线的查看权限'}, status=status.HTTP_403_FORBIDDEN)

        # 构造查询（支持简单筛选）
        queryset = model_class.objects.all()
        if data_type in ('car-settlements', 'bike-settlements'):
            queryset = queryset.select_related('project', 'fee_type')
        elif data_type in ('car-projects', 'bike-projects'):
            queryset = queryset.select_related('owner')
        else:
            queryset = queryset.select_related('project')

        # 数据范围：导出口径必须与列表一致，否则会出现「列表看不到、导出全都有」
        from .scoping import scope_queryset
        module = TYPE_MODULES.get(data_type)
        if module:
            queryset = scope_queryset(queryset, request.user, module, 'view')

        # 支持按项目名称筛选
        project_name = request.query_params.get('project_name')
        if project_name:
            if data_type in ('car-projects', 'bike-projects'):
                queryset = queryset.filter(project_name__icontains=project_name)
            else:
                queryset = queryset.filter(project__project_name__icontains=project_name)

        # 合同：按状态、类型筛选
        if data_type in ('car-contracts', 'bike-contracts'):
            status_val = request.query_params.get('status')
            contract_type = request.query_params.get('contract_type')
            if status_val:
                queryset = queryset.filter(status=status_val)
            if contract_type:
                queryset = queryset.filter(contract_type=contract_type)

        # 结算：按费用类型、是否已付、结算周期筛选
        if data_type in ('car-settlements', 'bike-settlements'):
            fee_type = request.query_params.get('fee_type')
            is_paid = request.query_params.get('is_paid')
            if fee_type:
                # 前端传的是字典 id；兼容旧链接里的类型名称
                try:
                    queryset = queryset.filter(fee_type_id=int(fee_type))
                except (TypeError, ValueError):
                    queryset = queryset.filter(fee_type__name=fee_type)
            if is_paid is not None and is_paid != '':
                queryset = queryset.filter(is_paid=(is_paid == 'true' or is_paid == '1'))
            # 区间语义与列表一致：与所选周期有重叠即命中
            period_start = request.query_params.get('period_start')
            period_end = request.query_params.get('period_end')
            if period_start:
                queryset = queryset.filter(period_end__gte=period_start)
            if period_end:
                queryset = queryset.filter(period_start__lte=period_end)

        # 搜索
        search = request.query_params.get('search')
        if search:
            if data_type in ('car-projects', 'bike-projects'):
                queryset = queryset.filter(
                    models.Q(project_name__icontains=search)
                    | models.Q(project_id__icontains=search)
                    | models.Q(address__icontains=search)
                    | models.Q(platform_tag__icontains=search)
                )
            elif data_type in ('car-contracts', 'bike-contracts'):
                queryset = queryset.filter(
                    models.Q(project__project_name__icontains=search)
                    | models.Q(project__project_id__icontains=search)
                    | models.Q(contract_code__icontains=search)
                    | models.Q(contract_name__icontains=search)
                    | models.Q(party_b__icontains=search)
                )
            else:
                queryset = queryset.filter(
                    models.Q(project__project_name__icontains=search)
                    | models.Q(project__project_id__icontains=search)
                    | models.Q(remark__icontains=search)
                )

        queryset = queryset.order_by('-id')

        # 行数上限：openpyxl 会整表驻留内存，超过上限先让用户缩小范围
        total = queryset.count()
        if total > MAX_EXPORT_ROWS:
            return Response(
                {'error': (
                    f'本次导出 {total} 行，超过单次上限 {MAX_EXPORT_ROWS} 行；'
                    '请缩小筛选范围后重试'
                )},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 生成 Excel
        wb = Workbook()
        ws = wb.active
        ws.title = '数据导出'

        # 表头
        headers = [f[1] for f in fields]
        ws.append(headers)

        # 数据行
        for obj in queryset:
            row = []
            for field_name, _, _ in fields:
                # 外键直接取是模型实例，openpyxl 无法写入会 500；导出列
                # 要的是可读名称（费用类型名称 / 负责人用户名）
                if field_name == 'owner':
                    row.append(obj.owner.username if obj.owner else '')
                    continue
                if field_name == 'fee_type':
                    row.append(excel_text(obj.fee_type.name) if obj.fee_type else '')
                    continue
                val = getattr(obj, field_name, '')
                if field_name in ('platform_tag', 'cooperation_mode') and not val:
                    val = '未设置'
                elif val is None:
                    val = ''
                elif isinstance(val, bool):
                    val = '是' if val else '否'
                elif isinstance(val, datetime):
                    # openpyxl 不接受带时区的 datetime，统一转本地时区后去掉 tzinfo
                    val = timezone.localtime(val).replace(tzinfo=None) if timezone.is_aware(val) else val
                elif isinstance(val, str):
                    # 备注、名称等用户可控文本以 = 开头会被写成公式，
                    # 管理员打开导出表即在本机执行
                    val = excel_text(val)
                row.append(val)
            ws.append(row)

        # 表头样式
        from openpyxl.styles import Font, PatternFill
        header_font = Font(bold=True, color='FFFFFF')
        header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
        for col in range(1, len(fields) + 1):
            cell = ws.cell(row=1, column=col)
            cell.font = header_font
            cell.fill = header_fill
            ws.column_dimensions[cell.column_letter].width = 18

        # 写入响应
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        type_names = {
            'car-projects': '汽车项目',
            'bike-projects': '单车项目',
            'car-contracts': '汽车合同',
            'bike-contracts': '单车合同',
            'car-settlements': '汽车结算',
            'bike-settlements': '单车结算',
        }
        today = timezone.localdate().strftime('%Y%m%d')
        filename = f'{type_names.get(data_type, "数据")}导出_{today}.xlsx'

        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename*=UTF-8\'\'{quote(filename)}'
        return response
