export const PROJECT_FILTER_KEYS = ['status', 'city', 'cooperation_mode', 'search']
export const PROJECT_ORDERING_FIELDS = ['built_at', 'end_at', 'created_at', 'project_name']
export const DEFAULT_PROJECT_ORDERING = '-created_at'

function hasValue(value) {
  return value !== '' && value !== undefined && value !== null
}

export function normalizeProjectOrdering(value) {
  if (!hasValue(value)) return DEFAULT_PROJECT_ORDERING
  const field = value.startsWith('-') ? value.slice(1) : value
  if (!PROJECT_ORDERING_FIELDS.includes(field)) {
    throw new Error('非法项目排序字段')
  }
  return value
}

export function buildProjectParams(filters = {}, { paginate = true } = {}) {
  const params = {}
  for (const key of PROJECT_FILTER_KEYS) {
    if (hasValue(filters[key])) {
      params[key] = String(filters[key]).trim()
    }
  }
  for (const key of PROJECT_FILTER_KEYS) {
    if (params[key] === '') delete params[key]
  }
  params.ordering = normalizeProjectOrdering(filters.ordering)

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

export function toQueryString(params = {}) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (hasValue(value)) query.append(key, String(value))
  }
  const result = query.toString()
  return result ? `?${result}` : ''
}
