import { describe, expect, it } from 'vitest'

import { isZeroMoneyText } from '@/utils/form-values'
import {
  buildSettlementParams,
  buildSettlementPayload,
  DEFAULT_SETTLEMENT_AMOUNT,
  isDepositFeeType,
  normalizeSettlementOrdering,
  SETTLEMENT_ORDERING_FIELDS,
  settlementAmountError,
  settlementDepositError,
  settlementFormDefaults,
  settlementPaidDateError,
  settlementPeriodError,
  validateSettlementForm,
} from '@/utils/settlement-params'

describe('结算列表参数（AP-17 / AP-18）', () => {
  it('只传白名单内的非空参数', () => {
    expect(
      buildSettlementParams({
        fee_type: 4,
        is_paid: 'true',
        project_id: '  HZ-001  ',
        period_start: '2026-01-01',
        period_end: '2026-03-31',
        search: '  备注  ',
        ordering: '-period_end',
        page: 2,
        page_size: 50,
        contract_code: 'CT-1',
        unknown: '',
      }),
    ).toEqual({
      fee_type: 4,
      is_paid: 'true',
      project_id: 'HZ-001',
      period_start: '2026-01-01',
      period_end: '2026-03-31',
      search: '备注',
      ordering: '-period_end',
      page: 2,
      page_size: 50,
    })
  })

  it('剔除空值；未指定排序时不传 ordering，交给后端默认排序', () => {
    expect(
      buildSettlementParams({
        fee_type: null,
        is_paid: '',
        project_id: '   ',
        period_start: null,
        search: undefined,
      }),
    ).toEqual({ page: 1, page_size: 20 })
  })

  it('导出复用筛选与排序但不含分页参数', () => {
    expect(
      buildSettlementParams(
        { fee_type: 2, is_paid: 'false', period_end: '2026-06-30', ordering: 'amount', page: 3 },
        { paginate: false },
      ),
    ).toEqual({ fee_type: 2, is_paid: 'false', period_end: '2026-06-30', ordering: 'amount' })
  })

  it.each(SETTLEMENT_ORDERING_FIELDS)('允许排序字段 %s 及倒序', (field) => {
    expect(normalizeSettlementOrdering(field)).toBe(field)
    expect(normalizeSettlementOrdering(`-${field}`)).toBe(`-${field}`)
  })

  it('拒绝非法排序、非法分页与越界每页条数', () => {
    expect(() => normalizeSettlementOrdering('paid_date')).toThrow('非法结算排序字段')
    expect(() => normalizeSettlementOrdering('-fee_type')).toThrow('非法结算排序字段')
    expect(() => buildSettlementParams({ page: 0 })).toThrow('页码必须是正整数')
    expect(() => buildSettlementParams({ page_size: 201 })).toThrow('每页条数必须是 1 到 200 的整数')
  })
})

const baseForm = {
  ...settlementFormDefaults(),
  project_id: ' HZ-001 ',
  contract_code: ' CT-2026-001 ',
  period_start: '2026-01-01',
  period_end: '2026-01-31',
  fee_type: 3,
  amount: ' 8000.50 ',
  is_paid: true,
  paid_date: '2026-02-05',
  payee_name: '  收款公司  ',
  payee_bank_name: '  某银行  ',
  payee_bank_account: ' 6222 0000 ',
  payer_name: '',
  payer_bank_name: null,
  payer_bank_account: '   ',
  payment_method: ' 银行转账 ',
  payment_reference: ' 20260205001 ',
  remark: '第一行\n  缩进',
}

describe('结算提交载荷（AP-07b / ST-13 / ST-17）', () => {
  it('PUT 全量快照：只含可写字段，空串转 null 表示清空', () => {
    expect(buildSettlementPayload(baseForm)).toEqual({
      project_id: 'HZ-001',
      contract_code: 'CT-2026-001',
      period_start: '2026-01-01',
      period_end: '2026-01-31',
      fee_type: 3,
      amount: '8000.50',
      payee_name: '收款公司',
      payee_bank_name: '某银行',
      payee_bank_account: '6222 0000',
      payer_name: null,
      payer_bank_name: null,
      payer_bank_account: null,
      payment_method: '银行转账',
      payment_reference: '20260205001',
      is_paid: true,
      paid_date: '2026-02-05',
      remark: '第一行\n  缩进',
    })
  })

  it('金额保持字符串，不转 JS 浮点', () => {
    const payload = buildSettlementPayload({ ...baseForm, amount: '0.10' })
    expect(payload.amount).toBe('0.10')
    expect(typeof payload.amount).toBe('string')
  })

  it('未付时付款日期一律提交 null，即使表单残留日期', () => {
    expect(buildSettlementPayload({ ...baseForm, is_paid: false }).paid_date).toBeNull()
  })

  it('合同编号清空即解除关联（ST-17），编辑时字段仍然出现', () => {
    const payload = buildSettlementPayload({ ...baseForm, contract_code: '   ' })
    expect('contract_code' in payload).toBe(true)
    expect(payload.contract_code).toBeNull()
  })

  it('载荷不携带只读字段与派生字段', () => {
    const payload = buildSettlementPayload({
      ...baseForm,
      project_name: '派生',
      fee_type_name: '物业费',
      created_by: 1,
      created_by_name: 'admin',
      created_at: '2026-01-01T00:00:00+08:00',
    })
    for (const key of ['project_name', 'fee_type_name', 'created_by', 'created_by_name', 'created_at']) {
      expect(payload).not.toHaveProperty(key)
    }
  })
})

describe('结算表单校验（ST-01 / ST-13 / CT-11）', () => {
  it('押金类型只按名称精确识别', () => {
    expect(isDepositFeeType('押金')).toBe(true)
    expect(isDepositFeeType(' 押金 ')).toBe(true)
    expect(isDepositFeeType('押金退还')).toBe(false)
    expect(isDepositFeeType(null)).toBe(false)
  })

  it('周期结束早于开始时指向 period_end', () => {
    expect(settlementPeriodError({ period_start: '2026-02-01', period_end: '2026-01-31' })).toBe(
      '结束日期不得早于开始日期',
    )
    expect(settlementPeriodError({ period_start: '2026-01-01', period_end: '2026-01-01' })).toBe('')
    expect(settlementPeriodError({ period_start: null, period_end: '2026-01-01' })).toBe('')
  })

  it('已付必须有付款日期，未付不能有付款日期', () => {
    expect(settlementPaidDateError({ is_paid: true, paid_date: null })).toBe('已付时付款日期必填')
    expect(settlementPaidDateError({ is_paid: true, paid_date: '2026-02-01' })).toBe('')
    expect(settlementPaidDateError({ is_paid: false, paid_date: '2026-02-01' })).toBe(
      '未付时付款日期必须为空',
    )
    expect(settlementPaidDateError({ is_paid: false, paid_date: null })).toBe('')
  })

  it('金额拒绝负数、三位小数、超过 10 位整数与空值', () => {
    expect(settlementAmountError({ amount: '8000.00' })).toBe('')
    expect(settlementAmountError({ amount: '0' })).toBe('')
    expect(settlementAmountError({ amount: '-1' })).toContain('非负')
    expect(settlementAmountError({ amount: '8000.001' })).toContain('小数位不超过 2 位')
    expect(settlementAmountError({ amount: '12345678901' })).toContain('10 位')
    expect(settlementAmountError({ amount: '' })).toContain('请输入金额')
  })

  it('押金未付金额非 0 时被拦截，为 0 或已付时放行', () => {
    expect(settlementDepositError({ is_paid: false, amount: '8000.00' }, '押金')).toBe(
      '押金未付时金额必须为 0',
    )
    expect(settlementDepositError({ is_paid: false, amount: '0.00' }, '押金')).toBe('')
    expect(settlementDepositError({ is_paid: false, amount: '0' }, '押金')).toBe('')
    expect(settlementDepositError({ is_paid: true, amount: '8000.00' }, '押金')).toBe('')
    // 非押金类型不受这条限制
    expect(settlementDepositError({ is_paid: false, amount: '8000.00' }, '物业费')).toBe('')
  })

  it('金额为 0 的判定不走浮点', () => {
    expect(isZeroMoneyText('0')).toBe(true)
    expect(isZeroMoneyText('0.00')).toBe(true)
    expect(isZeroMoneyText('000.00')).toBe(true)
    expect(isZeroMoneyText('0.01')).toBe(false)
    expect(isZeroMoneyText('10.00')).toBe(false)
  })

  it('整体校验一次给出全部字段错误', () => {
    const errors = validateSettlementForm(
      { ...settlementFormDefaults(), period_start: '2026-02-01', period_end: '2026-01-01', amount: '8000' },
      '押金',
    )
    expect(errors.project_id).toBe('请选择所属站点')
    expect(errors.fee_type).toBe('请选择费用类型')
    expect(errors.period_end).toBe('结束日期不得早于开始日期')
    expect(errors.amount).toBe('押金未付时金额必须为 0')
  })

  it('新建默认金额为 0.00，其余可空字段为空串', () => {
    const defaults = settlementFormDefaults()
    expect(defaults.amount).toBe(DEFAULT_SETTLEMENT_AMOUNT)
    expect(defaults.is_paid).toBe(false)
    expect(defaults.contract_code).toBe('')
    expect(defaults.payee_bank_account).toBe('')
  })
})
