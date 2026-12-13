import { remarkToNull } from './form-values'
import { DEPOSIT_TYPE_NAME } from './settlement-params'

// ——— 列表筛选（AP-17 / AP-18，原文 8.4 类型字典一行）———
export const BUSINESS_TYPE_FILTER_KEYS = ['scope', 'is_active', 'search']
export const BUSINESS_TYPE_ORDERING_FIELDS = ['sort_order', 'created_at']

// BT-03：scope 五选一；顺序按 5.8 表格排列，与初始化数据一致。
export const BUSINESS_TYPE_SCOPES = [
  { value: 'settlement', label: '结算' },
  { value: 'investment', label: '投入' },
  { value: 'project_file', label: '项目文件' },
  { value: 'misc', label: '杂项备查' },
  { value: 'contract', label: '合同' },
]

// BT-06：押金类型只按 scope=settlement 且名称精确等于「押金」识别；
// 改名或删除必须提示，系统不做硬拦截。
export const DEPOSIT_WARNING = '押金相关结算规则将失效'

export function scopeLabel(value) {
  return BUSINESS_TYPE_SCOPES.find((item) => item.value === value)?.label || value || ''
}

export function isDepositBusinessType(item) {
  return Boolean(
    item &&
      item.scope === 'settlement' &&
      String(item.name ?? '').trim() === DEPOSIT_TYPE_NAME,
  )
}

function hasValue(value) {
  return value !== '' && value !== undefined && value !== null
}

export function normalizeBusinessTypeOrdering(value) {
  if (!hasValue(value)) return ''
  const field = value.startsWith('-') ? value.slice(1) : value
  if (!BUSINESS_TYPE_ORDERING_FIELDS.includes(field)) {
    throw new Error('非法类型字典排序字段')
  }
  return value
}

export function buildBusinessTypeParams(filters = {}, { paginate = true } = {}) {
  const params = {}
  for (const key of BUSINESS_TYPE_FILTER_KEYS) {
    const value = filters[key]
    if (!hasValue(value)) continue
    const cleaned = typeof value === 'string' ? value.trim() : value
    if (cleaned === '') continue
    params[key] = cleaned
  }
  const ordering = normalizeBusinessTypeOrdering(filters.ordering)
  // 不传 ordering 时由后端应用默认排序（sort_order 升序、id 升序，BT-05）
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

export function businessTypeFormDefaults() {
  return {
    name: '',
    scope: 'settlement',
    sort_order: 0,
    is_active: true,
    remark: '',
  }
}

// BT-03：scope 创建后不可改，PUT 必须原样提交当前值；其余字段可改。
// AP-07b：PUT 是完整快照，5 个可写字段全部出现；used_count 与系统字段不提交（AP-16）。
export function buildBusinessTypePayload(form) {
  return {
    name: String(form.name ?? '').trim(),
    scope: form.scope,
    sort_order: Number(form.sort_order ?? 0),
    is_active: Boolean(form.is_active),
    remark: remarkToNull(form.remark),
  }
}

export function validateBusinessTypeForm(form, { creating = true } = {}) {
  const errors = {}
  const name = String(form.name ?? '').trim()
  if (!name) errors.name = '请输入类型名称'
  else if (Array.from(name).length > 30) errors.name = '名称最长 30 字'
  if (!BUSINESS_TYPE_SCOPES.some((item) => item.value === form.scope)) {
    errors.scope = creating ? '请选择适用范围' : '适用范围创建后不可修改'
  }
  const sortOrder = Number(form.sort_order ?? 0)
  if (!Number.isInteger(sortOrder)) errors.sort_order = '排序必须是整数'
  return errors
}

// BT-08：删除被拒时后端消息为
// 「该类型已被 5 条记录使用，请改为停用；汽车结算 2 条、汽车合同 3 条」。
// 解析出合计与分布用于界面展示；解析不出来时原样展示整条消息。
export function parseTypeReferenceError(message) {
  const text = String(message ?? '')
  const totalMatch = text.match(/该类型已被\s*(\d+)\s*条记录使用/)
  if (!totalMatch) return { total: 0, items: [], message: text }

  const distribution = text.split('；').slice(1).join('')
  const items = distribution
    .split('、')
    .map((segment) => {
      const match = segment.trim().match(/^(.+?)\s*(\d+)\s*条$/)
      return match ? { label: match[1].trim(), count: Number(match[2]) } : null
    })
    .filter((item) => item && item.count > 0)

  return { total: Number(totalMatch[1]), items, message: text }
}
