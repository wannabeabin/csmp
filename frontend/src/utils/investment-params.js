import { blankToNull, hasValue, isMoneyText } from './form-values'
import { buildPartyPayload, partyFormDefaults } from './party-fields'

// —— 列表筛选（AP-17 / AP-18，投入口径见原文 8.4 表格）——
// 投入没有周期、没有是否已付、不关联合同（IV-12、IV-14）：
// period_start / period_end / is_paid / contract_code 一律不得出现在筛选或请求体里。
export const INVESTMENT_FILTER_KEYS = [
  'investment_type',
  'project_id',
  'paid_date_from',
  'paid_date_to',
  'search',
]
export const INVESTMENT_ORDERING_FIELDS = ['paid_date', 'amount', 'created_at']
// IV-05：金额缺省 0；PUT 必须显式提交。
export const DEFAULT_INVESTMENT_AMOUNT = '0.00'

export function normalizeInvestmentOrdering(value) {
  if (!hasValue(value)) return ''
  const field = value.startsWith('-') ? value.slice(1) : value
  if (!INVESTMENT_ORDERING_FIELDS.includes(field)) {
    throw new Error('非法投入排序字段')
  }
  return value
}

export function buildInvestmentParams(filters = {}, { paginate = true } = {}) {
  const params = {}
  for (const key of INVESTMENT_FILTER_KEYS) {
    const value = filters[key]
    if (!hasValue(value)) continue
    const cleaned = typeof value === 'string' ? value.trim() : value
    if (cleaned === '') continue
    params[key] = cleaned
  }
  const ordering = normalizeInvestmentOrdering(filters.ordering)
  // 不传 ordering 时由后端应用默认排序（paid_date 降序、created_at 降序，IV-10）
  if (ordering) params.ordering = ordering

  if (paginate) {
    const page = filters.page ?? 1
    const pageSize = filters.page_size ?? 20
    if (!Number.isInteger(page) || page < 1) throw new Error('页码必须是正整数')
    if (!Number.isInteger(pageSize) || pageSize < 1 || pageSize > 200) {
      throw new Error('每页条数必须是 1 到 200 的整数')
    }
    params.page = page
    params.page_size = pageSize
  }
  return params
}

export function investmentFormDefaults() {
  return {
    project_id: '',
    investment_type: null,
    amount: DEFAULT_INVESTMENT_AMOUNT,
    paid_date: null,
    ...partyFormDefaults(),
    remark: '',
  }
}

// AP-07b：PUT 完整快照；可空字段以 null 表达清空；不出现 contract / period_* / is_paid。
export function buildInvestmentPayload(form) {
  return {
    project_id: String(form.project_id ?? '').trim(),
    investment_type: form.investment_type ?? null,
    amount: String(form.amount ?? '').trim(),
    paid_date: form.paid_date || null,
    ...buildPartyPayload(form),
    remark: blankToNull(form.remark, { trim: false }),
  }
}

// IV-05 / AP-10：非负、整数位不超过 10 位、小数位不超过 2 位。
export function investmentAmountError(form) {
  const text = String(form.amount ?? '').trim()
  if (!text) return '请输入金额，无金额填 0.00'
  if (!isMoneyText(text)) return '金额须为非负数值，整数位不超过 10 位、小数位不超过 2 位'
  return ''
}

// 付款日期区间：两端闭区间，只传一端时另一端不设限（AP-17）；先提示倒挂。
export function investmentPaidRangeError(filters) {
  if (!filters.paid_date_from || !filters.paid_date_to) return ''
  return filters.paid_date_to < filters.paid_date_from ? '付款日期终点不得早于起点' : ''
}

export function validateInvestmentForm(form) {
  const errors = {}
  if (!String(form.project_id ?? '').trim()) errors.project_id = '请选择所属小区'
  if (!form.investment_type) errors.investment_type = '请选择投入类型'
  const amountError = investmentAmountError(form)
  if (amountError) errors.amount = amountError
  return errors
}
