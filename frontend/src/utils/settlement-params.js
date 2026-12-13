import { blankToNull, hasValue, isMoneyText, isZeroMoneyText } from './form-values'
import { buildPartyPayload, partyFormDefaults } from './party-fields'

// —— 列表筛选（AP-17 / AP-18，结算口径见原文 8.4 表格）——
// 只有这四个等值筛选、两个周期筛选与 search；contract_code 不是后端声明的筛选参数，
// 传了会被 400 拒绝，因此不进白名单（见交付说明的 F-ID）。
export const SETTLEMENT_FILTER_KEYS = [
  'fee_type',
  'is_paid',
  'project_id',
  'period_start',
  'period_end',
  'search',
]
export const SETTLEMENT_ORDERING_FIELDS = ['period_start', 'period_end', 'amount', 'created_at']
export const IS_PAID_OPTIONS = [
  { label: '已付', value: 'true' },
  { label: '未付', value: 'false' },
]
// ST-02：新增允许省略金额（按 0 落库）；PUT 必须显式提交，因此表单默认 0.00。
export const DEFAULT_SETTLEMENT_AMOUNT = '0.00'
// CT-11：押金只按类型名称精确识别，与后端 is_deposit_type 同一口径。
export const DEPOSIT_TYPE_NAME = '押金'
// CT-18：金额被改小时给出的备注占位提示，不校验、不强制。
export const DEPOSIT_REFUND_HINT = '如需退还，可在此写明退还日期与金额，例：2025-03-15 退还押金 8000 元'

export function isDepositFeeType(name) {
  return String(name ?? '').trim() === DEPOSIT_TYPE_NAME
}

export function normalizeSettlementOrdering(value) {
  if (!hasValue(value)) return ''
  const field = value.startsWith('-') ? value.slice(1) : value
  if (!SETTLEMENT_ORDERING_FIELDS.includes(field)) {
    throw new Error('非法结算排序字段')
  }
  return value
}

export function buildSettlementParams(filters = {}, { paginate = true } = {}) {
  const params = {}
  for (const key of SETTLEMENT_FILTER_KEYS) {
    const value = filters[key]
    if (!hasValue(value)) continue
    const cleaned = typeof value === 'string' ? value.trim() : value
    if (cleaned === '') continue
    params[key] = cleaned
  }
  const ordering = normalizeSettlementOrdering(filters.ordering)
  // 不传 ordering 时由后端应用默认排序（period_end 降序、created_at 降序，ST-19）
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

export function settlementFormDefaults() {
  return {
    project_id: '',
    contract_code: '',
    period_start: null,
    period_end: null,
    fee_type: null,
    amount: DEFAULT_SETTLEMENT_AMOUNT,
    is_paid: false,
    paid_date: null,
    ...partyFormDefaults(),
    remark: '',
  }
}

// AP-07b：PUT 完整快照，全部可写字段都要出现；
// 可空字段以 null 表达清空，只读字段（project_name、fee_type_name、created_by 等）一律不提交。
// ST-17：contract_code 必须显式出现，传 null/空串才是解除关联。
export function buildSettlementPayload(form) {
  const isPaid = Boolean(form.is_paid)
  return {
    project_id: String(form.project_id ?? '').trim(),
    contract_code: blankToNull(form.contract_code),
    period_start: form.period_start || null,
    period_end: form.period_end || null,
    fee_type: form.fee_type ?? null,
    amount: String(form.amount ?? '').trim(),
    ...buildPartyPayload(form),
    is_paid: isPaid,
    // ST-13：未付时付款日期必须为空，提交前统一按 is_paid 归一
    paid_date: isPaid ? form.paid_date || null : null,
    remark: blankToNull(form.remark, { trim: false }),
  }
}

// —— 表单校验（前端先提示，后端仍是最终裁决）——

// ST-01：period_end 不得早于 period_start，错误指向 period_end。
export function settlementPeriodError(form) {
  if (!form.period_start || !form.period_end) return ''
  return form.period_end < form.period_start ? '结束日期不得早于开始日期' : ''
}

// ST-13：已付必须有付款日期；未付时付款日期必须为空（表单在切换时已清空）。
export function settlementPaidDateError(form, { requireWhenPaid = true } = {}) {
  if (form.is_paid) {
    if (!form.paid_date) return requireWhenPaid ? '已付时付款日期必填' : ''
    return ''
  }
  return form.paid_date ? '未付时付款日期必须为空' : ''
}

// ST-02 / AP-10：非负、整数位不超过 10 位、小数位不超过 2 位。
export function settlementAmountError(form) {
  const text = String(form.amount ?? '').trim()
  if (!text) return '请输入金额，无金额填 0.00'
  if (!isMoneyText(text)) return '金额须为非负数值，整数位不超过 10 位、小数位不超过 2 位'
  return ''
}

// CT-11：押金结算未付时金额必须为 0（正数 + 未付的组合在押金上不存在）。
export function settlementDepositError(form, feeTypeName) {
  if (!isDepositFeeType(feeTypeName)) return ''
  if (form.is_paid) return ''
  const text = String(form.amount ?? '').trim()
  if (!text || !isMoneyText(text)) return ''
  return isZeroMoneyText(text) ? '' : '押金未付时金额必须为 0'
}

// 提交前的整体校验：返回 {字段: 消息}，用于在对应控件下展示（不吞字段级错误）。
export function validateSettlementForm(form, feeTypeName) {
  const errors = {}
  if (!String(form.project_id ?? '').trim()) errors.project_id = '请选择所属小区'
  if (!form.period_start) errors.period_start = '请选择结算开始日期'
  if (!form.period_end) errors.period_end = '请选择结算结束日期'
  const periodError = settlementPeriodError(form)
  if (periodError) errors.period_end = periodError
  if (!form.fee_type) errors.fee_type = '请选择费用类型'
  const amountError = settlementAmountError(form)
  if (amountError) errors.amount = amountError
  const depositError = settlementDepositError(form, feeTypeName)
  if (depositError) errors.amount = depositError
  const paidDateError = settlementPaidDateError(form)
  if (paidDateError) errors.paid_date = paidDateError
  return errors
}
