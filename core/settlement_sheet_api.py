"""
结算单 Excel 生成
按项目生成结算单，不同费用类型分 sheet 展示
"""
import io
from decimal import Decimal
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

from .models import CarContract, BikeContract, CarSettlement, BikeSettlement


# ============================================================
# 样式定义
# ============================================================

thin_border = Border(
    left=Side(style='thin'),
    right=Side(style='thin'),
    top=Side(style='thin'),
    bottom=Side(style='thin'),
)

title_font = Font(name='微软雅黑', size=16, bold=True)
subtitle_font = Font(name='微软雅黑', size=11, bold=True)
header_font = Font(name='微软雅黑', size=10, bold=True, color='FFFFFF')
normal_font = Font(name='微软雅黑', size=10)
small_font = Font(name='微软雅黑', size=9)
bold_font = Font(name='微软雅黑', size=10, bold=True)
total_font = Font(name='微软雅黑', size=10, bold=True, color='C00000')

header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
light_fill = PatternFill(start_color='D9E2F3', end_color='D9E2F3', fill_type='solid')
total_fill = PatternFill(start_color='FFF2CC', end_color='FFF2CC', fill_type='solid')

center_align = Alignment(horizontal='center', vertical='center', wrap_text=True)
left_align = Alignment(horizontal='left', vertical='center', wrap_text=True)
right_align = Alignment(horizontal='right', vertical='center', wrap_text=True)


def _get_contract_info(contract_model, project_name):
    """获取项目的合同信息（取最新一份项目合同）"""
    try:
        contract = contract_model.objects.filter(
            project_name=project_name,
            contract_type='项目合同',
            status__in=('进行中', '运营中'),
        ).order_by('-sign_date').first()
        if not contract:
            contract = contract_model.objects.filter(
                project_name=project_name,
            ).order_by('-sign_date').first()
        return contract
    except Exception:
        return None


def _set_cell(ws, row, col, value, font=None, fill=None, align=None, border=None):
    """设置单元格内容和样式"""
    cell = ws.cell(row=row, column=col, value=value)
    if font:
        cell.font = font
    if fill:
        cell.fill = fill
    if align:
        cell.alignment = align
    if border:
        cell.border = border
    return cell


def _apply_border_range(ws, start_row, end_row, start_col, end_col):
    """给一片区域加边框"""
    for r in range(start_row, end_row + 1):
        for c in range(start_col, end_col + 1):
            ws.cell(row=r, column=c).border = thin_border


def generate_settlement_excel(vehicle_type, project_name, period_start=None, period_end=None):
    """
    生成项目结算单 Excel
    :param vehicle_type: 'car' 或 'bike'
    :param project_name: 项目名称
    :param period_start: 结算开始日期（可选，筛选范围）
    :param period_end: 结算结束日期（可选，筛选范围）
    :return: (文件名, BytesIO buffer)
    """
    # 获取模型
    if vehicle_type == 'car':
        contract_model = CarContract
        settlement_model = CarSettlement
        type_label = '汽车充电'
    else:
        contract_model = BikeContract
        settlement_model = BikeSettlement
        type_label = '单车充电'

    # 查询结算记录
    queryset = settlement_model.objects.filter(project_name=project_name)
    if period_start:
        queryset = queryset.filter(period_end__gte=period_start)
    if period_end:
        queryset = queryset.filter(period_start__lte=period_end)
    queryset = queryset.order_by('fee_type', 'period_start')

    if not queryset.exists():
        return None, None

    # 获取合同信息
    contract = _get_contract_info(contract_model, project_name)

    # 按费用类型分组
    fee_type_data = {}
    for s in queryset:
        ft = s.fee_type or '其他'
        if ft not in fee_type_data:
            fee_type_data[ft] = []
        fee_type_data[ft].append(s)

    # 计算日期范围
    all_starts = [s.period_start for s in queryset if s.period_start]
    all_ends = [s.period_end for s in queryset if s.period_end]
    min_date = min(all_starts) if all_starts else None
    max_date = max(all_ends) if all_ends else None

    # 创建工作簿
    wb = Workbook()

    # ============================================================
    # Sheet 1: 封面/汇总
    # ============================================================
    ws_summary = wb.active
    ws_summary.title = '汇总'

    # 列宽
    ws_summary.column_dimensions['A'].width = 18
    ws_summary.column_dimensions['B'].width = 40
    ws_summary.column_dimensions['C'].width = 18
    ws_summary.column_dimensions['D'].width = 18

    # 标题
    ws_summary.merge_cells('A1:D2')
    _set_cell(ws_summary, 1, 1, f'{project_name} 结算汇总单',
              font=title_font, align=center_align)

    # 基本信息
    row = 4
    info_items = [
        ('项目类型', f'{type_label}项目'),
        ('项目名称', project_name),
        ('收款单位', contract.party_b if contract and contract.party_b else ''),
        ('付款单位', contract.party_a if contract and contract.party_a else ''),
        ('丙方', contract.party_c if contract and contract.party_c else ''),
        ('合同编号', contract.contract_code if contract else ''),
        ('结算周期', f'{min_date.strftime("%Y-%m-%d") if min_date else ""} 至 {max_date.strftime("%Y-%m-%d") if max_date else ""}'),
        ('生成日期', timezone.now().strftime('%Y-%m-%d')),
    ]
    for label, value in info_items:
        _set_cell(ws_summary, row, 1, label, font=bold_font, fill=light_fill, align=center_align, border=thin_border)
        ws_summary.merge_cells(start_row=row, start_column=2, end_row=row, end_column=4)
        _set_cell(ws_summary, row, 2, value, font=normal_font, align=left_align, border=thin_border)
        row += 1

    row += 1

    # 费用汇总表标题
    _set_cell(ws_summary, row, 1, '费用汇总', font=subtitle_font, align=left_align)
    row += 1

    # 汇总表头
    summary_headers = ['费用类型', '笔数', '金额（元）', '备注']
    for i, h in enumerate(summary_headers, 1):
        _set_cell(ws_summary, row, i, h, font=header_font, fill=header_fill, align=center_align, border=thin_border)
    row += 1

    grand_total = Decimal('0')
    for fee_type, records in fee_type_data.items():
        total = sum((r.amount or Decimal('0')) for r in records)
        grand_total += total
        _set_cell(ws_summary, row, 1, fee_type, font=normal_font, align=center_align, border=thin_border)
        _set_cell(ws_summary, row, 2, len(records), font=normal_font, align=center_align, border=thin_border)
        _set_cell(ws_summary, row, 3, float(total), font=normal_font, align=right_align, border=thin_border)
        ws_summary.cell(row=row, column=3).number_format = '#,##0.00'
        _set_cell(ws_summary, row, 4, '', font=normal_font, align=left_align, border=thin_border)
        row += 1

    # 合计行
    _set_cell(ws_summary, row, 1, '合计', font=total_font, fill=total_fill, align=center_align, border=thin_border)
    _set_cell(ws_summary, row, 2, len(queryset), font=total_font, fill=total_fill, align=center_align, border=thin_border)
    _set_cell(ws_summary, row, 3, float(grand_total), font=total_font, fill=total_fill, align=right_align, border=thin_border)
    ws_summary.cell(row=row, column=3).number_format = '#,##0.00'
    _set_cell(ws_summary, row, 4, '', font=total_font, fill=total_fill, align=left_align, border=thin_border)
    row += 2

    # 签字区域
    _set_cell(ws_summary, row, 1, '制单人：', font=normal_font, align=left_align)
    _set_cell(ws_summary, row, 2, '', font=normal_font, align=left_align)
    _set_cell(ws_summary, row, 3, '审核人：', font=normal_font, align=left_align)
    _set_cell(ws_summary, row, 4, '', font=normal_font, align=left_align)

    # 行高
    for r in range(1, row):
        ws_summary.row_dimensions[r].height = 22
    ws_summary.row_dimensions[1].height = 36

    # ============================================================
    # 各费用类型明细 Sheet
    # ============================================================
    detail_headers = ['序号', '结算开始日期', '结算结束日期', '金额（元）', '是否已付', '付款日期', '备注']

    for fee_type, records in fee_type_data.items():
        # Sheet 名不能超过 31 字符
        sheet_name = fee_type[:31] if len(fee_type) <= 31 else fee_type[:28] + '...'
        ws = wb.create_sheet(title=sheet_name)

        # 列宽
        col_widths = [8, 16, 16, 14, 10, 14, 30]
        for i, w in enumerate(col_widths, 1):
            ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w

        # 标题
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=7)
        _set_cell(ws, 1, 1, f'{project_name} - {fee_type}结算明细',
                  font=title_font, align=center_align)
        ws.row_dimensions[1].height = 32

        # 项目信息行
        info_row = 3
        ws.merge_cells(start_row=info_row, start_column=1, end_row=info_row, end_column=2)
        _set_cell(ws, info_row, 1, '项目名称：', font=bold_font, align=right_align)
        ws.merge_cells(start_row=info_row, start_column=3, end_row=info_row, end_column=7)
        _set_cell(ws, info_row, 3, project_name, font=normal_font, align=left_align)

        info_row += 1
        ws.merge_cells(start_row=info_row, start_column=1, end_row=info_row, end_column=2)
        _set_cell(ws, info_row, 1, '收款单位：', font=bold_font, align=right_align)
        ws.merge_cells(start_row=info_row, start_column=3, end_row=info_row, end_column=7)
        _set_cell(ws, info_row, 3, contract.party_b if contract and contract.party_b else '', font=normal_font, align=left_align)

        info_row += 1
        ws.merge_cells(start_row=info_row, start_column=1, end_row=info_row, end_column=2)
        _set_cell(ws, info_row, 1, '付款单位：', font=bold_font, align=right_align)
        ws.merge_cells(start_row=info_row, start_column=3, end_row=info_row, end_column=7)
        _set_cell(ws, info_row, 3, contract.party_a if contract and contract.party_a else '', font=normal_font, align=left_align)

        info_row += 1
        ws.merge_cells(start_row=info_row, start_column=1, end_row=info_row, end_column=2)
        _set_cell(ws, info_row, 1, '结算周期：', font=bold_font, align=right_align)
        ws.merge_cells(start_row=info_row, start_column=3, end_row=info_row, end_column=7)
        _set_cell(ws, info_row, 3,
                  f'{min_date.strftime("%Y-%m-%d") if min_date else ""} 至 {max_date.strftime("%Y-%m-%d") if max_date else ""}',
                  font=normal_font, align=left_align)

        info_row += 1
        ws.merge_cells(start_row=info_row, start_column=1, end_row=info_row, end_column=2)
        _set_cell(ws, info_row, 1, '合同编号：', font=bold_font, align=right_align)
        ws.merge_cells(start_row=info_row, start_column=3, end_row=info_row, end_column=7)
        _set_cell(ws, info_row, 3, contract.contract_code if contract else '', font=normal_font, align=left_align)

        # 明细表头
        header_row = info_row + 2
        for i, h in enumerate(detail_headers, 1):
            _set_cell(ws, header_row, i, h, font=header_font, fill=header_fill, align=center_align, border=thin_border)
        ws.row_dimensions[header_row].height = 24

        # 明细数据
        total_amount = Decimal('0')
        data_start = header_row + 1
        for idx, record in enumerate(records, 1):
            r = data_start + idx - 1
            total_amount += record.amount or Decimal('0')

            _set_cell(ws, r, 1, idx, font=normal_font, align=center_align, border=thin_border)
            _set_cell(ws, r, 2, record.period_start.strftime('%Y-%m-%d') if record.period_start else '',
                      font=normal_font, align=center_align, border=thin_border)
            _set_cell(ws, r, 3, record.period_end.strftime('%Y-%m-%d') if record.period_end else '',
                      font=normal_font, align=center_align, border=thin_border)
            _set_cell(ws, r, 4, float(record.amount) if record.amount else 0,
                      font=normal_font, align=right_align, border=thin_border)
            ws.cell(row=r, column=4).number_format = '#,##0.00'
            _set_cell(ws, r, 5, '已付' if record.is_paid else '未付',
                      font=normal_font, align=center_align, border=thin_border)
            _set_cell(ws, r, 6, record.paid_date.strftime('%Y-%m-%d') if record.paid_date else '',
                      font=normal_font, align=center_align, border=thin_border)
            _set_cell(ws, r, 7, record.remark or '', font=small_font, align=left_align, border=thin_border)
            ws.row_dimensions[r].height = 20

        # 合计行
        total_row = data_start + len(records)
        ws.merge_cells(start_row=total_row, start_column=1, end_row=total_row, end_column=3)
        _set_cell(ws, total_row, 1, f'合计（{len(records)} 笔）',
                  font=total_font, fill=total_fill, align=right_align, border=thin_border)
        _set_cell(ws, total_row, 4, float(total_amount),
                  font=total_font, fill=total_fill, align=right_align, border=thin_border)
        ws.cell(row=total_row, column=4).number_format = '#,##0.00'
        for c in range(5, 8):
            _set_cell(ws, total_row, c, '', font=total_font, fill=total_fill, align=center_align, border=thin_border)
        ws.row_dimensions[total_row].height = 22

        # 签字区域
        sign_row = total_row + 2
        ws.merge_cells(start_row=sign_row, start_column=1, end_row=sign_row, end_column=3)
        _set_cell(ws, sign_row, 1, '制单人：', font=normal_font, align=left_align)
        ws.merge_cells(start_row=sign_row, start_column=5, end_row=sign_row, end_column=7)
        _set_cell(ws, sign_row, 5, '审核人：', font=normal_font, align=left_align)

        # 设置信息行的行高
        for r in range(3, info_row + 1):
            ws.row_dimensions[r].height = 20

    # ============================================================
    # 返回结果
    # ============================================================
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    today = timezone.now().strftime('%Y%m%d')
    filename = f'{project_name}_结算单_{today}.xlsx'

    return filename, buffer


# ============================================================
# API 视图
# ============================================================

class SettlementSheetView(APIView):
    """生成项目结算单 Excel"""
    permission_classes = [IsAuthenticated]

    def get(self, request, data_type):
        """
        data_type: car-settlements 或 bike-settlements
        参数:
          - project_name: 项目名称（必填）
          - period_start: 结算开始日期（可选）
          - period_end: 结算结束日期（可选）
        """
        if data_type not in ('car-settlements', 'bike-settlements'):
            return Response({'error': '类型错误'}, status=status.HTTP_400_BAD_REQUEST)

        project_name = request.query_params.get('project_name', '').strip()
        if not project_name:
            return Response({'error': '请指定项目名称'}, status=status.HTTP_400_BAD_REQUEST)

        vehicle_type = 'car' if data_type == 'car-settlements' else 'bike'
        period_start = request.query_params.get('period_start') or None
        period_end = request.query_params.get('period_end') or None

        filename, buffer = generate_settlement_excel(
            vehicle_type, project_name, period_start, period_end
        )

        if buffer is None:
            return Response({'error': '该项目暂无结算数据'}, status=status.HTTP_404_NOT_FOUND)

        # 中文文件名编码
        from urllib.parse import quote
        encoded_filename = quote(filename)

        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename="{encoded_filename}"; filename*=UTF-8\'\'{encoded_filename}'
        return response
