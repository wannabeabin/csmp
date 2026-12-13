import { blankToNull, remarkToNull } from './form-values'

// ——— 列表筛选（AP-17 / AP-18，原文 8.4 往来单位一行）———
// 只有 is_active 与 search；is_active 是布尔参数，按 GL-13 传 true/false。
export const BUSINESS_PARTNER_FILTER_KEYS = ['is_active', 'search']
export const BUSINESS_PARTNER_ORDERING_FIELDS = ['name', 'created_at']

// 5.7 的文本长度：remark 是 Text 不限长。
export const BUSINESS_PARTNER_LIMITS = {
  name: 200,
  credit_code: 50,
  bank_name: 200,
  bank_account: 50,
  address: 200,
  phone: 30,
  contact_person: 50,
}

function hasValue(value) {
  return value !== '' && value !== undefined && value !== null
}

export function normalizeBusinessPartnerOrdering(value) {
  if (!hasValue(value)) return ''
  const field = value.startsWith('-') ? value.slice(1) : value
  if (!BUSINESS_PARTNER_ORDERING_FIELDS.includes(field)) {
    throw new Error('非法往来单位排序字段')
  }
  return value
}

export function buildBusinessPartnerParams(filters = {}, { paginate = true } = {}) {
  const params = {}
  for (const key of BUSINESS_PARTNER_FILTER_KEYS) {
    const value = filters[key]
    if (!hasValue(value)) continue
    const cleaned = typeof value === 'string' ? value.trim() : value
    if (cleaned === '') continue
    params[key] = cleaned
  }
  const ordering = normalizeBusinessPartnerOrdering(filters.ordering)
  // 不传 ordering 时由后端应用默认排序（name 升序、id 升序）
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

export function businessPartnerFormDefaults() {
  return {
    name: '',
    credit_code: '',
    bank_name: '',
    bank_account: '',
    address: '',
    phone: '',
    contact_person: '',
    remark: '',
    is_active: true,
  }
}

// AP-07b：PUT 是完整快照，9 个可写字段全部出现；可空字段以 null 表达清空。
export function buildBusinessPartnerPayload(form) {
  return {
    name: String(form.name ?? '').trim(),
    credit_code: blankToNull(form.credit_code),
    bank_name: blankToNull(form.bank_name),
    bank_account: blankToNull(form.bank_account),
    address: blankToNull(form.address),
    phone: blankToNull(form.phone),
    contact_person: blankToNull(form.contact_person),
    remark: remarkToNull(form.remark),
    is_active: Boolean(form.is_active),
  }
}

// BP-01：名称必填且去首尾空白；同名同账号的唯一性由后端裁决（BP-03 / BP-05）。
export function validateBusinessPartnerForm(form) {
  const errors = {}
  if (!String(form.name ?? '').trim()) errors.name = '请输入公司名称'
  return errors
}
