// 操作日志（原文 5.9、LG-01 ~ LG-13、8.4、8.5）
// 只读、仅超管；表名下拉走 /api/meta/log-tables/，前端**不硬编码表名清单**（LG-13）。
export const LOG_ACTION_OPTIONS = [
  { value: 'create', label: '新建' },
  { value: 'update', label: '修改' },
  { value: 'delete', label: '删除' },
  { value: 'upload', label: '上传附件' },
  { value: 'download', label: '下载附件' },
]

export const LOG_ORDERING_OPTIONS = [
  { value: '-created_at', label: '时间倒序' },
  { value: 'created_at', label: '时间正序' },
  { value: 'action', label: '动作升序' },
  { value: '-action', label: '动作倒序' },
]

// 8.4：action、table_name、user、created_at 区间 + search；record_id 必须与 table_name 同时出现。
export const LOG_FILTER_KEYS = ['action', 'table_name', 'user', 'record_id', 'search']

// 64 位有符号整数上限写成字符串：2^63-1 超出 Number 精度，写成数字常量会被静默取整。
export const LOG_BIGINT_MAX = '9223372036854775807'

const POSITIVE_INT = /^[1-9][0-9]*$/

export function actionLabel(value) {
  return LOG_ACTION_OPTIONS.find((item) => item.value === value)?.label || value || ''
}

export function actionTag(value) {
  if (value === 'delete') return 'danger'
  if (value === 'create') return 'success'
  if (value === 'upload' || value === 'download') return 'info'
  return 'warning'
}

export function logFormDefaults() {
  return {
    table_name: '',
    record_id: '',
    action: '',
    user: null,
    search: '',
    created_range: null,
    ordering: '-created_at',
  }
}

// LG-12：record_id 必须是正整数；且必须同时提供 table_name，否则后端 400。
// 64 位边界用 BigInt 比较：Number 在 2^53 以上会丢精度，2^63-1 与 2^63 会变成同一个值。
export function recordIdError(recordId, tableName) {
  const text = String(recordId ?? '').trim()
  if (text === '') return ''
  if (text && !tableName) return '按记录查历史必须同时选择表名'
  if (!POSITIVE_INT.test(text)) return '记录ID 必须是正整数'
  if (BigInt(text) > BigInt(LOG_BIGINT_MAX)) return '记录ID 超出 64 位整数范围'
  return ''
}

// 日期区间 → created_at_from / created_at_to（闭区间，AP-17）；只传一端时另一端不设限。
export function rangeToParams(range) {
  const params = {}
  if (Array.isArray(range) && range.length === 2) {
    if (range[0]) params.created_at_from = range[0]
    if (range[1]) params.created_at_to = range[1]
  }
  return params
}

export function buildLogParams(filters = {}, { paginate = true } = {}) {
  const params = {}
  for (const key of LOG_FILTER_KEYS) {
    const value = filters[key]
    if (value === '' || value === undefined || value === null) continue
    params[key] = typeof value === 'string' ? value.trim() : value
  }
  if (params.record_id !== undefined) {
    const message = recordIdError(params.record_id, params.table_name)
    if (message) throw new Error(message)
    params.record_id = String(params.record_id).trim()
    params.table_name = String(params.table_name).trim()
  }
  Object.assign(params, rangeToParams(filters.created_range))

  const ordering = filters.ordering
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

// AP-19：{items: [{value, label}], truncated}；表名固定且有限，truncated 恒为 false。
// 后端未注册该端点时（F-59）返回 unavailable=true，由页面提示并退回手填表名，不硬编码清单。
export function normalizeLogTables(data) {
  if (!data || !Array.isArray(data.items)) {
    return { items: [], truncated: false, unavailable: true }
  }
  return {
    items: data.items
      .filter((item) => item && typeof item.value === 'string')
      .map((item) => ({ value: item.value, label: item.label || item.value })),
    truncated: Boolean(data.truncated),
    unavailable: false,
  }
}

// LG-04 / LG-05：changes 是 {字段: {old, new}}，键用接口字段名；create 为 null，delete 为 {before}。
export function formatChangeRows(changes) {
  if (!changes || typeof changes !== 'object') return []
  if (changes.before && typeof changes.before === 'object') {
    return Object.entries(changes.before).map(([field, value]) => ({
      field,
      old: formatChangeValue(value),
      new: '',
    }))
  }
  return Object.entries(changes).map(([field, pair]) => ({
    field,
    old: formatChangeValue(pair?.old),
    new: formatChangeValue(pair?.new),
  }))
}

export function formatChangeValue(value) {
  if (value === null || value === undefined) return ''
  if (typeof value === 'boolean') return value ? '是' : '否'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

// LG-04：密码一律以 *** 记录，界面不得出现哈希或明文。
export function isMaskedPasswordField(field) {
  return String(field) === 'password'
}
