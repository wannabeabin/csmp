"""收付双方：6 个纯文本列

结算与投入在单据上各存收款方、付款方两份信息（名称 / 开户行 / 账号），
共 6 列，都不引用往来单位外键。前端可从「往来单位」下拉带出，但保存后
就是死数据：对方改名、换账户都不回写历史单据，报表也不必回查字典表。
"""
from decimal import Decimal

from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from core.models import (
    BusinessPartner,
    CarProject,
    CarProjectInvestment,
    CarSettlement,
    SettlementFeeType,
)

SIX_FIELDS = (
    'payee_name', 'payee_bank_name', 'payee_bank_account',
    'payer_name', 'payer_bank_name', 'payer_bank_account',
)

SIX_VALUES = {
    'payee_name': '甲公司',
    'payee_bank_name': '工商银行北京分行',
    'payee_bank_account': '6222001111',
    'payer_name': '乙公司',
    'payer_bank_name': '建设银行朝阳支行',
    'payer_bank_account': '6227002222',
}


class SixColumnBaseTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            'six_admin', 'a@a.com', 'Passw0rd!x',
        )
        self.client.force_authenticate(self.admin)
        CarProject.objects.create(project_id='SP1', project_name='六列测试')
        self.fee = SettlementFeeType.objects.get(name='电费', scope='settlement')
        self.investment_type = SettlementFeeType.objects.get(
            name='施工费', scope='investment',
        )
        # 往来单位只是下拉候选，单据不再持有它的引用
        self.partner = BusinessPartner.objects.create(
            name='甲公司', bank_name='工商银行北京分行',
            bank_account='6222001111',
        )

    def _settlement_payload(self, **extra):
        payload = {
            'project_id': 'SP1',
            'period_start': '2026-01-01',
            'period_end': '2026-01-31',
            'fee_type': self.fee.id,
            'amount': 100,
        }
        payload.update(extra)
        return payload

    def _investment_payload(self, **extra):
        payload = {
            'project_id': 'SP1',
            'investment_type': self.investment_type.id,
            'amount': 5000,
        }
        payload.update(extra)
        return payload


class SettlementSixColumnTests(SixColumnBaseTests):
    def test_six_columns_saved_together(self):
        """一笔收付的两端同时记录，不再要求二选一"""
        response = self.client.post(
            '/api/car-settlements/', self._settlement_payload(**SIX_VALUES),
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        for field in SIX_FIELDS:
            self.assertEqual(response.data[field], SIX_VALUES[field], field)

        row = CarSettlement.objects.get()
        self.assertEqual(row.payee_name, '甲公司')
        self.assertEqual(row.payer_bank_account, '6227002222')

    def test_all_six_columns_are_optional(self):
        """6 列全可空：历史数据补录、只有金额的草稿都能存"""
        response = self.client.post(
            '/api/car-settlements/', self._settlement_payload(), format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        for field in SIX_FIELDS:
            self.assertIsNone(response.data[field], field)

    def test_no_partner_foreign_key_in_payload(self):
        """响应里不该再有 partner 外键，收付双方只以文本形式存在"""
        response = self.client.post(
            '/api/car-settlements/', self._settlement_payload(**SIX_VALUES),
            format='json',
        )
        self.assertNotIn('payee_partner', response.data)
        self.assertNotIn('payer_partner', response.data)
        self.assertNotIn('payer_account_tail', response.data)

    def test_partner_rename_does_not_affect_history(self):
        """对方改名换账户，历史单据原样不动"""
        created = self.client.post(
            '/api/car-settlements/', self._settlement_payload(**SIX_VALUES),
            format='json',
        )
        sid = created.data['id']

        self.partner.name = '甲公司（已更名）'
        self.partner.bank_name = '招商银行'
        self.partner.bank_account = '9999999999'
        self.partner.save()

        response = self.client.get(f'/api/car-settlements/{sid}/')
        for field in SIX_FIELDS:
            self.assertEqual(response.data[field], SIX_VALUES[field], field)

    def test_columns_editable_one_by_one(self):
        """6 列各自独立，只改账号不会连带改掉名称和开户行"""
        created = self.client.post(
            '/api/car-settlements/', self._settlement_payload(**SIX_VALUES),
            format='json',
        )
        sid = created.data['id']

        response = self.client.patch(
            f'/api/car-settlements/{sid}/',
            {'payee_bank_account': '6222009999'},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['payee_bank_account'], '6222009999')
        self.assertEqual(response.data['payee_name'], SIX_VALUES['payee_name'])
        self.assertEqual(
            response.data['payee_bank_name'], SIX_VALUES['payee_bank_name'],
        )

    def test_columns_cleared_independently(self):
        """清空其中一列不影响另一列"""
        created = self.client.post(
            '/api/car-settlements/', self._settlement_payload(**SIX_VALUES),
            format='json',
        )
        sid = created.data['id']

        response = self.client.patch(
            f'/api/car-settlements/{sid}/', {'payee_name': None}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(response.data['payee_name'])
        self.assertEqual(
            response.data['payee_bank_account'], SIX_VALUES['payee_bank_account'],
        )

    def test_export_contains_six_columns(self):
        from core.views.settlements import CarSettlementViewSet

        headers = [label for _, label in CarSettlementViewSet.EXPORT_COLUMNS]
        for label in (
            '收款方名称', '收款开户行', '收款账号',
            '付款方名称', '付款开户行', '付款账号',
        ):
            self.assertIn(label, headers)
        self.assertNotIn('付款账号末四位', headers)


class InvestmentSixColumnTests(SixColumnBaseTests):
    def test_six_columns_saved_together(self):
        response = self.client.post(
            '/api/car-investments/', self._investment_payload(**SIX_VALUES),
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        for field in SIX_FIELDS:
            self.assertEqual(response.data[field], SIX_VALUES[field], field)

        row = CarProjectInvestment.objects.get()
        self.assertEqual(row.amount, Decimal('5000.00'))
        self.assertEqual(row.payee_name, '甲公司')

    def test_all_six_columns_are_optional(self):
        response = self.client.post(
            '/api/car-investments/', self._investment_payload(), format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        for field in SIX_FIELDS:
            self.assertIsNone(response.data[field], field)

    def test_both_sides_allowed(self):
        """投入单同样是「一笔转账」，付款方与收款方可以同时存在"""
        response = self.client.post(
            '/api/car-investments/', self._investment_payload(**SIX_VALUES),
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['payer_name'], '乙公司')
        self.assertEqual(response.data['payee_name'], '甲公司')

    def test_export_contains_six_columns(self):
        from core.views.investments import CarProjectInvestmentViewSet

        headers = [label for _, label in CarProjectInvestmentViewSet.EXPORT_COLUMNS]
        for label in (
            '收款方名称', '收款开户行', '收款账号',
            '付款方名称', '付款开户行', '付款账号',
        ):
            self.assertIn(label, headers)


# ============================================================
# 导入模板与导入落库
# ============================================================

SETTLEMENT_HEADERS = [
    '小区ID', '关联合同ID', '结算开始日期', '结算结束日期', '费用类型', '金额',
    '收款方名称', '收款开户行', '收款账号',
    '付款方名称', '付款开户行', '付款账号',
    '是否已付(是/否)', '付款日期', '备注',
]


def _build_xlsx(headers, rows):
    import io

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    ws.append([''] * len(headers))  # 必填标记行，导入时跳过
    for row in rows:
        ws.append(row)
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer.getvalue()


class SettlementImportSixColumnsTests(SixColumnBaseTests):
    def _upload(self, content):
        import io

        from django.core.files.uploadedfile import SimpleUploadedFile

        f = SimpleUploadedFile('settlements.xlsx', content)
        return self.client.post(
            '/api/car-settlements/import/', {'file': f}, format='multipart',
        )

    def test_template_lists_six_columns(self):
        import io

        from openpyxl import load_workbook

        response = self.client.get('/api/car-settlements/template/')
        self.assertEqual(response.status_code, 200)
        ws = load_workbook(io.BytesIO(response.content)).active
        headers = [cell.value for cell in ws[1]]
        for label in (
            '收款方名称', '收款开户行', '收款账号',
            '付款方名称', '付款开户行', '付款账号',
        ):
            self.assertIn(label, headers)

    def test_import_writes_six_columns(self):
        content = _build_xlsx(
            SETTLEMENT_HEADERS,
            [[
                'SP1', '', '2026-02-01', '2026-02-28', '电费', 800,
                '丙公司', '农业银行', '6228480000007777',
                '丁公司', '交通银行', '6222600000006666',
                '否', '', '导入测试',
            ]],
        )
        response = self._upload(content)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['success_count'], 1)

        row = CarSettlement.objects.get()
        self.assertEqual(row.payee_name, '丙公司')
        self.assertEqual(row.payee_bank_account, '6228480000007777')
        self.assertEqual(row.payer_name, '丁公司')
        self.assertEqual(row.payer_bank_account, '6222600000006666')

    def test_numeric_account_keeps_no_decimal_tail(self):
        """Excel 把账号存成数字时，不能写成 6222020000001234.0"""
        content = _build_xlsx(
            SETTLEMENT_HEADERS,
            [[
                'SP1', '', '2026-03-01', '2026-03-31', '电费', 800,
                '戊公司', '农业银行', 6222020000001234,
                '', '', '',
                '否', '', '',
            ]],
        )
        response = self._upload(content)
        self.assertEqual(response.status_code, 200, response.data)
        row = CarSettlement.objects.get()
        self.assertEqual(row.payee_bank_account, '6222020000001234')
        self.assertIsNone(row.payer_name)
