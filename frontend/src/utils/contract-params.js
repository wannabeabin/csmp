export const CONTRACT_FILTER_KEYS = ['status', 'contract_type', 'project_id', 'search']
export const CONTRACT_ORDERING_FIELDS = ['sign_date', 'end_date', 'created_at', 'device_count']
export const CONTRACT_STATUSES = ['进行中', '已终止']
export const DEFAULT_CONTRACT_STATUS = '进行中'
export const DEFAULT_END_DATE = '2099-12-31'
export const DEFAULT_DEPOSIT = '0.00'

// AP-10：金额用十进制字符串，整数位不超过 10 位、小数位不超过 2 位
export const MONEY_PATTERN = /^\d{1,10}(\.\d{1,2})?$/

function hasValue(value) {
  return value !== '' && value !== undefined && value !== null
}

export function normalizeContractOrdering(value) {
  if (!hasValue(value)) return ''
  const field = value.startsWith('-') ? value.slice(1) : value
  if (!CONTRACT_ORDERING_FIELDS.includes(field)) {
    throw new Error('非法合同排序字段')
  }
  return value
}

export function buildContractParams(filters = {}, { paginate = true } = {}) {
  const params = {}
  for (const key of CONTRACT_FILTER_KEYS) {
    const value = filters[key]
    if (!hasValue(value)) continue
    params[key] = typeof value === 'string' ? value.trim() : value
    if (params[key] === '') delete params[key]
  }
  const ordering = normalizeContractOrdering(filters.ordering)
  // 不传 ordering 时由后端应用默认排序（sign_date 降序、created_at 降序）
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

function blankToNull(value, { trim = true } = {}) {
  if (value === undefined || value === null) return null
  const text = trim ? String(value).trim() : String(value)
  return text === '' ? null : text
}

// AP-07b：PUT 完整快照只含可写字段；可空字段以 null 表达清空（AP-11）；
// 只读字段（派生字段、附件四件套、created_by 等）一律不出现在请求体里。
export function buildContractPayload(form) {
  return {
    project_id: String(form.project_id ?? '').trim(),
    contract_code: String(form.contract_code ?? '').trim(),
    contract_name: blankToNull(form.contract_name),
    contract_type: form.contract_type ?? null,
    status: form.status,
    device_count: form.device_count,
    party_a: blankToNull(form.party_a),
    party_b: blankToNull(form.party_b),
    party_c: blankToNull(form.party_c),
    sign_date: form.sign_date || null,
    start_date: form.start_date || null,
    end_date: form.end_date,
    deposit_amount: String(form.deposit_amount ?? '').trim(),
    remark: blankToNull(form.remark, { trim: false }),
  }
}

// CS-15a / AP-02：新增必须 multipart 且必带 file 字段；
// 可空字段为空时省略，由后端按缺省值或 NULL 落库（默认值只对新增生效）。
export function buildContractFormData(form, file) {
  const payload = buildContractPayload(form)
  const data = new FormData()
  for (const [key, value] of Object.entries(payload)) {
    if (value === null || value === '') continue
    data.append(key, String(value))
  }
  data.append('file', file)
  return data
}
