"""
结算单 Excel 生成 — 基于模板引擎
按选定的模板填充数据生成结算单 Excel
"""
from drf_spectacular.utils import extend_schema, OpenApiTypes
import os
from decimal import Decimal

from django.http import HttpResponse
from django.utils import timezone
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status
from urllib.parse import quote

from .models import CarContract, BikeContract, CarSettlement, BikeSettlement, BusinessPartner
from .permissions import user_has_perm
from .template_engine import fill_template, list_templates, get_template_path


# 模板目录
TEMPLATE_DIR = os.path.join(settings.BASE_DIR, 'templates', 'settlement')
META_PATH = os.path.join(TEMPLATE_DIR, '_meta.json')


def _get_contract_info(contract_model, project_id):
    """获取项目的合同信息（取最新一份项目合同）"""
    try:
        contract = contract_model.objects.filter(
            project_id=project_id,
            contract_type='项目合同',
            status='运营中',
        ).order_by('-sign_date').first()
        if not contract:
            contract = contract_model.objects.filter(
                project_id=project_id,
            ).order_by('-sign_date').first()
        return contract
    except Exception:
        return None


def _format_period_text(record):
    """格式化结算周期显示文本"""
    ps = record.period_start
    pe = record.period_end
    if ps and pe:
        return f'{ps.strftime("%Y/%m/%d")}-{pe.strftime("%Y/%m/%d")}'
    if ps:
        return ps.strftime('%Y-%m-%d')
    if pe:
        return pe.strftime('%Y-%m-%d')
    return ''


def _sum_or_blank(records, field_name):
    """合计指定字段；当所有记录该字段均为空时返回空字符串

    不能用 `sum(...) or ''`：Decimal('0') 是 falsy，
    会把「合计恰好为 0」也当成空值，导致结算单合计栏显示空白。
    """
    values = [
        getattr(r, field_name) for r in records
        if getattr(r, field_name) is not None
    ]
    if not values:
        return ''
    return sum(values, Decimal('0'))


def _build_row_data(records):
    """将结算记录列表转换为模板行数据"""
    rows = []
    for r in records:
        row = {
            'period_text': _format_period_text(r),
            'previous_reading': r.previous_reading,
            'current_reading': r.current_reading,
            'usage_amount': r.usage_amount,
            'electricity_unit_price': r.electricity_unit_price,
            'electricity_amount': r.electricity_amount,
            'service_unit_price': r.service_unit_price,
            'service_amount': r.service_amount,
            'service_share_amount': r.service_share_amount,
            'amount': r.amount,
            'is_paid_text': '已付' if r.is_paid else '未付',
            'paid_date': r.paid_date,
            'remark': r.remark or '',
        }
        rows.append(row)
    return rows


def _build_context(project_name, records, contract, payee_partner, fee_type_label=None):
    """构建单值上下文"""
    # 制单日期用本地时间：localtime 后 strftime 才是北京时间当天
    now = timezone.localtime()

    # 我方公司：合同甲方（party_a）是付款方，即我方；
    # 收款方取自乙方/往来单位，两者不要混用。
    our_company = ''
    if contract:
        our_company = contract.party_a or ''

    # 收款方信息
    payee_name = ''
    payee_bank_account = ''
    payee_bank_name = ''
    if payee_partner:
        payee_name = payee_partner.name
        payee_bank_account = payee_partner.bank_account or ''
        payee_bank_name = payee_partner.bank_name or ''
    elif contract:
        payee_name = contract.party_b or ''

    return {
        'project_name': project_name,
        'send_date': now.strftime('%Y-%m-%d'),
        'our_company': our_company,
        'payee_name': payee_name,
        'payee_bank_account': payee_bank_account,
        'payee_bank_name': payee_bank_name,
        'fee_type_label': fee_type_label or '',
        'total_electricity_amount': _sum_or_blank(records, 'electricity_amount'),
        'total_service_amount': _sum_or_blank(records, 'service_amount'),
        'total_service_share_amount': _sum_or_blank(records, 'service_share_amount'),
        'total_amount': _sum_or_blank(records, 'amount'),
    }


def generate_settlement_excel(vehicle_type, project_id, template_id,
                               period_start=None, period_end=None, fee_type=None):
    """
    基于模板生成项目结算单 Excel

    :param vehicle_type: 'car' 或 'bike'
    :param project_id: 平台小区ID
    :param template_id: 模板ID
    :param period_start: 结算开始日期（可选筛选）
    :param period_end: 结算结束日期（可选筛选）
    :param fee_type: 费用类型（可选筛选）
    :return: (文件名, BytesIO buffer) 或 (None, None)
    """
    # 获取模型
    if vehicle_type == 'car':
        contract_model = CarContract
        settlement_model = CarSettlement
    else:
        contract_model = BikeContract
        settlement_model = BikeSettlement

    # 获取模板文件路径
    template_path = get_template_path(template_id, META_PATH)
    if not template_path:
        return None, None

    # 查询结算记录
    queryset = settlement_model.objects.filter(project_id=project_id)
    if period_start:
        queryset = queryset.filter(period_end__gte=period_start)
    if period_end:
        queryset = queryset.filter(period_start__lte=period_end)
    if fee_type:
        queryset = queryset.filter(fee_type=fee_type)
    queryset = queryset.order_by('period_start')

    if not queryset.exists():
        return None, None

    # 获取合同信息
    contract = _get_contract_info(contract_model, project_id)

    # 获取收款方信息（取第一条记录的收款方，或按往来单位）
    payee_partner = None
    first_record = queryset.first()
    if first_record and first_record.payee_partner_id:
        try:
            payee_partner = BusinessPartner.objects.get(id=first_record.payee_partner_id)
        except BusinessPartner.DoesNotExist:
            payee_partner = None

    # 构建数据
    fee_type_label = fee_type or (first_record.fee_type if first_record else '结算')
    project_name = first_record.project_name if first_record else project_id
    context = _build_context(project_name, list(queryset), contract, payee_partner, fee_type_label)
    row_data = _build_row_data(list(queryset))

    # 调用模板引擎填充
    buffer = fill_template(template_path, context, row_data)

    today = timezone.localdate().strftime('%Y%m%d')
    filename = f'{project_name}_{fee_type_label}结算单_{today}.xlsx'

    return filename, buffer


class SettlementTemplateListView(APIView):
    """获取可用模板列表"""
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        templates = list_templates(META_PATH)
        return Response(templates)


class SettlementSheetView(APIView):
    """基于模板生成项目结算单 Excel"""
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, data_type):
        """
        data_type: car-settlements 或 bike-settlements
        参数:
          - project_id: 平台小区ID（必填）
          - template_id: 模板ID（必填）
          - period_start: 结算开始日期（可选）
          - period_end: 结算结束日期（可选）
          - fee_type: 费用类型（可选）
        """
        if data_type not in ('car-settlements', 'bike-settlements'):
            return Response({'error': '类型错误'}, status=status.HTTP_400_BAD_REQUEST)

        # 结算单含收付双方账户与金额明细，按业务线校验查看权限
        required_perm = (
            'can_view_car_settlements' if data_type == 'car-settlements'
            else 'can_view_bike_settlements'
        )
        if not user_has_perm(request.user, required_perm):
            return Response({'error': '没有操作权限'}, status=status.HTTP_403_FORBIDDEN)

        project_id = request.query_params.get('project_id', '').strip()
        if not project_id:
            return Response({'error': '请指定项目'}, status=status.HTTP_400_BAD_REQUEST)

        # 数据范围：结算单含金额明细，必须与列表口径一致
        from .scoping import project_in_scope
        if not project_in_scope(request.user, data_type.replace('-', '_'), project_id, 'view'):
            return Response(
                {'error': '该项目不在你的数据范围内'},
                status=status.HTTP_403_FORBIDDEN,
            )

        template_id = request.query_params.get('template_id', '').strip()
        if not template_id:
            return Response({'error': '请选择模板'}, status=status.HTTP_400_BAD_REQUEST)

        # 提前校验模板存在，避免与「没有结算记录」混成同一个 404
        if not get_template_path(template_id, META_PATH):
            return Response(
                {'error': f'模板「{template_id}」不存在，请刷新模板列表'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        vehicle_type = 'car' if data_type == 'car-settlements' else 'bike'
        period_start = request.query_params.get('period_start') or None
        period_end = request.query_params.get('period_end') or None
        fee_type = request.query_params.get('fee_type') or None

        filename, buffer = generate_settlement_excel(
            vehicle_type, project_id, template_id,
            period_start, period_end, fee_type,
        )

        if buffer is None:
            return Response(
                {'error': '生成失败：模板不存在或该项目暂无结算数据'},
                status=status.HTTP_404_NOT_FOUND,
            )

        encoded_filename = quote(filename)
        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = (
            f'attachment; filename="{encoded_filename}"; '
            f"filename*=UTF-8''{encoded_filename}"
        )
        return response
