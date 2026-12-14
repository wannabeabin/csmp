import { describe, expect, it } from 'vitest'

import {
  buildInvestmentParams,
  buildInvestmentPayload,
  DEFAULT_INVESTMENT_AMOUNT,
  investmentAmountError,
  investmentFormDefaults,
  investmentPaidRangeError,
  INVESTMENT_ORDERING_FIELDS,
  normalizeInvestmentOrdering,
  validateInvestmentForm,
} from '@/utils/investment-params'

describe('投入列表参数（AP-17 / AP-18 / IV-12）', () => {
  it('只传白名单内的非空参数：周期与是否已付一律不出现', () => {
    expect(
      buildInvestmentParams({
        investment_type: 7,
        project_id: '  HZ-002  ',
        paid_date_from: '2026-01-01',
        paid_date_to: '2026-12-31',
        search: '  E-2026  ',
        ordering: '-paid_date',
        page: 3,
        page_size: 100,
        // IV-12：投入没有周期与是否已付，这些参数就算被误传也不得发给后端
        period_start: '2026-01-01',
        period_end: '2026-01-31',
        is_paid: 'true',
        contract_code: 'CT-1',
      }),
    ).toEqual({
      investment_type: 7,
      project_id: 'HZ-002',
      paid_date_from: '2026-01-01',
      paid_date_to: '2026-12-31',
      search: 'E-2026',
      ordering: '-paid_date',
      page: 3,
      page_size: 100,
    })
  })

  it('剔除空值；未指定排序时不传 ordering', () => {
    expect(
      buildInvestmentParams({ investment_type: null, project_id: '', paid_date_from: undefined }),
    ).toEqual({ page: 1, page_size: 20 })
  })

  it('导出复用筛选与排序但不含分页参数', () => {
    expect(
      buildInvestmentParams(
        { investment_type: 2, paid_date_to: '2026-06-30', ordering: 'amount', page: 2 },
        { paginate: false },
      ),
    ).toEqual({ investment_type: 2, paid_date_to: '2026-06-30', ordering: 'amount' })
  })

  it.each(INVESTMENT_ORDERING_FIELDS)('允许排序字段 %s 及倒序', (field) => {
    expect(normalizeInvestmentOrdering(field)).toBe(field)
    expect(normalizeInvestmentOrdering(`-${field}`)).toBe(`-${field}`)
  })

  it('拒绝非法排序与非法分页', () => {
    expect(() => normalizeInvestmentOrdering('paid_date_from')).toThrow('非法投入排序字段')
    expect(() => normalizeInvestmentOrdering('-investment_type')).toThrow('非法投入排序字段')
    expect(() => buildInvestmentParams({ page: -1 })).toThrow('页码必须是正整数')
    expect(() => buildInvestmentParams({ page_size: 0 })).toThrow('每页条数必须是 1 到 200 的整数')
  })
})

const baseForm = {
  ...investmentFormDefaults(),
  project_id: ' HZ-002 ',
  investment_type: 7,
  amount: ' 12000.00 ',
  paid_date: '2026-03-01',
  payee_name: ' 施工公司 ',
  payee_bank_name: '',
  payee_bank_account: ' 6222 1111 ',
  payer_name: '我司',
  payer_bank_name: null,
  payer_bank_account: '',
  payment_method: ' 银行转账 ',
  payment_reference: ' ',
  remark: '  首次投入  ',
}

describe('投入提交载荷（AP-07b / IV-12 / IV-14）', () => {
  it('PUT 全量快照：只含可写字段，空串转 null 表示清空', () => {
    expect(buildInvestmentPayload(baseForm)).toEqual({
      project_id: 'HZ-002',
      investment_type: 7,
      amount: '12000.00',
      paid_date: '2026-03-01',
      payee_name: '施工公司',
      payee_bank_name: null,
      payee_bank_account: '6222 1111',
      payer_name: '我司',
      payer_bank_name: null,
      payer_bank_account: null,
      payment_method: '银行转账',
      payment_reference: null,
      remark: '  首次投入  ',
    })
  })

  it('请求体永远不含 contract / period_* / is_paid', () => {
    const payload = buildInvestmentPayload({
      ...baseForm,
      contract_code: 'CT-1',
      period_start: '2026-01-01',
      period_end: '2026-01-31',
      is_paid: true,
    })
    for (const key of ['contract_code', 'period_start', 'period_end', 'is_paid', 'project_name']) {
      expect(payload).not.toHaveProperty(key)
    }
  })

  it('金额保持字符串，付款日期可空', () => {
    expect(buildInvestmentPayload({ ...baseForm, amount: '0.10' }).amount).toBe('0.10')
    expect(buildInvestmentPayload({ ...baseForm, paid_date: null }).paid_date).toBeNull()
  })

  it('备注保留换行与连续空格', () => {
    expect(buildInvestmentPayload({ ...baseForm, remark: '第一行\n  缩进' }).remark).toBe(
      '第一行\n  缩进',
    )
  })
})

describe('投入表单与筛选校验（IV-05 / IV-10）', () => {
  it('金额拒绝负数、三位小数与空值', () => {
    expect(investmentAmountError({ amount: '8000' })).toBe('')
    expect(investmentAmountError({ amount: '-0.01' })).toContain('非负')
    expect(investmentAmountError({ amount: '1.234' })).toContain('小数位不超过 2 位')
    expect(investmentAmountError({ amount: '' })).toContain('请输入金额')
  })

  it('付款日期区间倒挂先在前端提示', () => {
    expect(investmentPaidRangeError({ paid_date_from: '2026-05-01', paid_date_to: '2026-04-01' })).toBe(
      '付款日期终点不得早于起点',
    )
    expect(investmentPaidRangeError({ paid_date_from: '2026-04-01', paid_date_to: '2026-05-01' })).toBe('')
    expect(investmentPaidRangeError({ paid_date_from: '2026-04-01', paid_date_to: null })).toBe('')
  })

  it('整体校验给出必填项与金额错误', () => {
    const errors = validateInvestmentForm({ ...investmentFormDefaults(), amount: 'abc' })
    expect(errors.project_id).toBe('请选择所属站点')
    expect(errors.investment_type).toBe('请选择投入类型')
    expect(errors.amount).toContain('非负')
  })

  it('新建默认金额为 0.00，收付方为空串', () => {
    const defaults = investmentFormDefaults()
    expect(defaults.amount).toBe(DEFAULT_INVESTMENT_AMOUNT)
    expect(defaults.paid_date).toBeNull()
    expect(defaults.payee_name).toBe('')
    expect(defaults.payment_reference).toBe('')
  })
})
