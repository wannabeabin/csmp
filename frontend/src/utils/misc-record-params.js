import { blankToNull, remarkToNull } from './form-values'

// ——— 列表筛选（AP-17 / AP-18，原文 8.4 杂项备查一行）———
// 杂项备查没有 project_id（MS-01），筛选只有 record_type 与 search。
export const MISC_RECORD_FILTER_KEYS = ['record_type', 'search']
export const MISC_RECORD_ORDERING_FIELDS = ['sign_date', 'valid_until', 'created_at']

// 5.6 的文本长度：record_no 50，甲/乙/丙方各 100，title 200。
export const MISC_RECORD_LIMITS = {
  title: 200,
  record_no: 50,
  party_a: 100,
  party_b: 100,
  party_c: 100,
}

function hasValue(value) {
  return value !== '' && value !== undefined && value !== null
}

export function normalizeMiscRecordOrdering(value) {
  if (!hasValue(value)) return ''
  const field = value.startsWith('-') ? value.slice(1) : value
  if (!MISC_RECORD_ORDERING_FIELDS.includes(field)) {
    throw new Error('非法杂项备查排序字段')
  }
  return value
}

export function buildMiscRecordParams(filters = {}, { paginate = true } = {}) {
  const params = {}
  for (const key of MISC_RECORD_FILTER_KEYS) {
    const value = filters[key]
    if (!hasValue(value)) continue
    const cleaned = typeof value === 'string' ? value.trim() : value
    if (cleaned === '') continue
    params[key] = cleaned
  }
  const ordering = normalizeMiscRecordOrdering(filters.ordering)
  // 不传 ordering 时由后端应用默认排序（sign_date 降序、created_at 降序，MS-08）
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

export function miscRecordFormDefaults() {
  return {
    record_type: null,
    title: '',
    record_no: '',
    party_a: '',
    party_b: '',
    party_c: '',
    sign_date: null,
    valid_until: null,
    remark: '',
  }
}

// AP-07b：PUT 是完整快照，9 个可写字段全部出现；可空字段以 null 表达清空。
export function buildMiscRecordPayload(form) {
  return {
    record_type: form.record_type ?? null,
    title: String(form.title ?? '').trim(),
    record_no: blankToNull(form.record_no),
    party_a: blankToNull(form.party_a),
    party_b: blankToNull(form.party_b),
    party_c: blankToNull(form.party_c),
    sign_date: form.sign_date || null,
    valid_until: form.valid_until || null,
    remark: remarkToNull(form.remark),
  }
}

// MS-04：有效期至不得早于签署日期，错误指向 valid_until。
export function miscRecordDateError(form) {
  if (!form.sign_date || !form.valid_until) return ''
  return form.valid_until < form.sign_date ? '有效期至不得早于签署日期' : ''
}

export function validateMiscRecordForm(form) {
  const errors = {}
  if (!form.record_type) errors.record_type = '请选择类型'
  if (!String(form.title ?? '').trim()) errors.title = '请输入标题'
  const dateError = miscRecordDateError(form)
  if (dateError) errors.valid_until = dateError
  return errors
}
