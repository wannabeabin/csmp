"""
导入导出 API — 基于 openpyxl
支持：合同/结算的 Excel 模板下载、批量导入、按筛选条件导出
"""
import io
from datetime import datetime
from decimal import Decimal, InvalidOperation
from django.db import models
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status
from openpyxl import Workbook, load_workbook
from urllib.parse import quote

from .models import (
    CarProject,
    BikeProject,
    CarContract,
    BikeContract,
    CarSettlement,
    BikeSettlement,
    OperationLog,
)
from .permissions import user_has_perm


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
    ('province', '省份', False),
    ('city', '城市', False),
    ('district', '区县', False),
    ('address', '详细地址', False),
    ('status', '状态', False),
    ('built_at', '建站时间', False),
    ('end_at', '撤场时间', False),
    ('remark', '备注', False),
]

CONTRACT_FIELDS = [
    ('project_id', '小区ID', True),
    ('device_count', '设备数量', False),
    ('wechat_public', '所属公众号', False),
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
    ('electricity_standard', '电费结算标准', False),
    ('site_standard', '场地费结算标准', False),
    ('service_standard', '服务费结算标准', False),
    ('settlement_standard', '结算规则说明', False),
    ('share_mode', '分成模式', False),
    ('share_form', '分成形式', False),
    ('share_ratio', '分成比例', False),
    ('deposit_amount', '押金金额', False),
    ('deposit_status', '押金状态', False),
    ('deposit_paid_date', '押金支付日期', False),
    ('deposit_return_date', '押金退还日期', False),
    ('salesman', '业务员', False),
    ('history_contract', '历史合同编号', False),
    ('remark', '备注', False),
]

SETTLEMENT_FIELDS = [
    ('project_id', '小区ID', True),
    ('contract_id', '关联合同ID', False),
    ('period_start', '结算开始日期', True),
    ('period_end', '结算结束日期', True),
    ('fee_type', '费用类型', True),
    ('amount', '金额', True),
    ('is_paid', '是否已付(是/否)', False),
    ('paid_date', '付款日期', False),
    ('remark', '备注', False),
]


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
        return str(value).strip()[:10]

    # 数字字段：空值返回默认 0，避免 NOT NULL 约束报错
    if field_name == 'device_count':
        if is_empty:
            return 0
        try:
            return int(float(value))
        except (ValueError, TypeError):
            return 0

    if field_name in ('share_ratio', 'deposit_amount', 'amount'):
        if is_empty:
            return Decimal('0')
        try:
            return Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError):
            return Decimal('0')

    # 布尔字段：空值默认未付
    if field_name == 'is_paid':
        if is_empty:
            return False
        if isinstance(value, bool):
            return value
        return str(value).strip() in ('是', 'Y', 'y', '1', 'true', 'True', 'TRUE')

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


def _is_missing(value):
    """判断必填字段是否缺失

    只有 None 与空白字符串算缺失。注意金额 0、是否已付 False 都是有效值，
    用 `not value` 会把它们一并判成缺失，导致「金额为 0」的行无法导入。
    """
    return value is None or (isinstance(value, str) and not value.strip())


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

    def get(self, request, data_type):
        fields = _get_fields_by_type(data_type)
        if not fields:
            return Response({'error': '类型错误'}, status=status.HTTP_400_BAD_REQUEST)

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
                '10001', '示例小区', '未设置', '未设置',
                '云南省', '昆明市', '五华区', '示例路1号',
                '运营中', '2023-12-09 09:38:47', '', '备注内容',
            ]
        elif data_type in ('car-contracts', 'bike-contracts'):
            sample = [
                '10001', 10, '示例公众号',
                '我方公司', '对方公司', '',
                'HT-2026-001', '示例合同', '项目合同', '运营中',
                '2026-01-01', '2026-01-01', '2028-12-31',
                '1.2元/度', '500元/月', '0.3元/度', '按月结算',
                '消费', '线上分成', '0.15',
                10000, '已支付', '2026-01-15', '',
                '张三', '', '备注内容',
            ]
        else:
            sample = [
                '10001', '',
                '2026-07-01', '2026-07-31',
                '电费', 1200.50,
                '否', '',
                '备注',
            ]
        ws.append(sample)

        # 调整列宽
        for i in range(1, len(fields) + 1):
            ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = 18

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

    def post(self, request, data_type):
        model_class = _get_model_by_type(data_type)
        fields = _get_fields_by_type(data_type)
        if not model_class or not fields:
            return Response({'error': '类型错误'}, status=status.HTTP_400_BAD_REQUEST)

        # 检查权限
        user = request.user
        if not user_has_perm(user, 'can_import'):
            return Response({'error': '没有导入权限'}, status=status.HTTP_403_FORBIDDEN)

        file_obj = request.FILES.get('file')
        if not file_obj:
            return Response({'error': '请上传文件'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            wb = load_workbook(file_obj, data_only=True)
            ws = wb.active
        except Exception as e:
            return Response({'error': f'文件解析失败: {str(e)}'}, status=status.HTTP_400_BAD_REQUEST)

        rows = list(ws.iter_rows(min_row=3, values_only=True))  # 跳过表头和必填行
        if not rows:
            return Response({'error': '文件中没有数据'}, status=status.HTTP_400_BAD_REQUEST)

        field_names = [f[0] for f in fields]
        required_fields = [f for f in fields if f[2]]
        created_count = 0
        errors = []
        log_items = []  # (record_id, record_desc, changes)，用于批量补写操作日志

        for row_idx, row in enumerate(rows, start=3):
            # 跳过真正的空行（注意别把「全 0 / False」这类有效数据行判成空行）
            if _is_empty_row(row):
                continue

            try:
                data = {}
                for i, field_name in enumerate(field_names):
                    if i < len(row):
                        data[field_name] = _parse_value(row[i], field_name)

                # 必填校验（0 / False 属于有效值，不能被判成缺失）
                missing = [f[0] for f in required_fields if _is_missing(data.get(f[0]))]
                if missing:
                    missing_labels = [f[1] for f in required_fields if f[0] in missing]
                    errors.append(f'第{row_idx}行：缺少必填字段 {", ".join(missing_labels)}')
                    continue

                # 「未设置」还原为 NULL，保持库内语义干净
                for unset_field in ('platform_tag', 'cooperation_mode'):
                    if data.get(unset_field) == '未设置':
                        data[unset_field] = None

                # 项目表：按小区ID幂等更新，便于反复导入平台导出的数据
                if data_type in ('car-projects', 'bike-projects'):
                    pid = data.pop('project_id', None)
                    if pid:
                        obj, _ = model_class.objects.update_or_create(
                            project_id=pid, defaults=data,
                        )
                    else:
                        obj = model_class.objects.create(**data)
                    created_count += 1
                    log_items.append((obj.id, _record_desc(obj, data_type), None))
                    continue

                # 业务表：小区ID必须已在项目表中登记，杜绝凭空造项目
                pid = data.get('project_id')
                project_model = model_class._meta.get_field('project').related_model
                if not pid or not project_model.objects.filter(project_id=pid).exists():
                    errors.append(f'第{row_idx}行：小区ID「{pid or ""}」未在项目表中登记')
                    continue

                # 结算记录自动记录录入人
                if data_type in ('car-settlements', 'bike-settlements'):
                    data['created_by_id'] = user.id

                obj = model_class.objects.create(**data)
                created_count += 1
                log_items.append((obj.id, _record_desc(obj, data_type), None))

            except Exception as e:
                errors.append(f'第{row_idx}行：{str(e)}')

        # 批量补写操作日志，保持「全表增删改自动审计」的一致性
        if log_items:
            try:
                OperationLog.log_many(
                    request, 'create',
                    LOG_TABLE_NAMES.get(data_type, data_type),
                    log_items,
                )
            except Exception:
                pass

        return Response({
            'message': f'导入完成，成功 {created_count} 条，失败 {len(errors)} 条',
            'success_count': created_count,
            'error_count': len(errors),
            'errors': errors[:100],  # 最多返回100条错误
        })


# ============================================================
# 按筛选条件导出 Excel
# ============================================================

class ExportView(APIView):
    """按筛选条件导出 Excel"""
    permission_classes = [IsAuthenticated]

    def get(self, request, data_type):
        model_class = _get_model_by_type(data_type)
        fields = _get_fields_by_type(data_type)
        if not model_class or not fields:
            return Response({'error': '类型错误'}, status=status.HTTP_400_BAD_REQUEST)

        # 检查权限
        if not user_has_perm(request.user, 'can_export'):
            return Response({'error': '没有导出权限'}, status=status.HTTP_403_FORBIDDEN)

        # 构造查询（支持简单筛选）
        queryset = model_class.objects.all()
        if data_type not in ('car-projects', 'bike-projects'):
            queryset = queryset.select_related('project')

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

        # 结算：按费用类型、是否已付筛选
        if data_type in ('car-settlements', 'bike-settlements'):
            fee_type = request.query_params.get('fee_type')
            is_paid = request.query_params.get('is_paid')
            if fee_type:
                queryset = queryset.filter(fee_type=fee_type)
            if is_paid is not None and is_paid != '':
                queryset = queryset.filter(is_paid=(is_paid == 'true' or is_paid == '1'))

        # 搜索
        search = request.query_params.get('search')
        if search:
            if data_type in ('car-projects', 'bike-projects'):
                queryset = queryset.filter(
                    models.Q(project_name__icontains=search)
                    | models.Q(project_id__icontains=search)
                    | models.Q(address__icontains=search)
                )
            elif data_type in ('car-contracts', 'bike-contracts'):
                queryset = queryset.filter(
                    models.Q(project__project_name__icontains=search)
                    | models.Q(contract_code__icontains=search)
                    | models.Q(contract_name__icontains=search)
                    | models.Q(party_b__icontains=search)
                )
            else:
                queryset = queryset.filter(
                    models.Q(project__project_name__icontains=search)
                    | models.Q(remark__icontains=search)
                )

        queryset = queryset.order_by('-id')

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
        today = timezone.now().strftime('%Y%m%d')
        filename = f'{type_names.get(data_type, "数据")}导出_{today}.xlsx'

        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename*=UTF-8\'\'{quote(filename)}'
        return response
