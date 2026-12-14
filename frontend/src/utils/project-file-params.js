import { blankToNull, remarkToNull } from './form-values'

// ——— 列表筛选（AP-17 / AP-18，原文 8.4 项目文件一行）———
// 声明过的只有 file_type、project_id 与 search。日期区间不是项目文件的筛选参数：
// 传未声明参数后端一律 400（AP-18），因此不列入白名单（见交付说明的 F-ID）。
export const PROJECT_FILE_FILTER_KEYS = ['file_type', 'project_id', 'search']
export const PROJECT_FILE_ORDERING_FIELDS = ['file_date', 'valid_until', 'created_at']

// 5.5 的文本长度：file_no 50，甲/乙/丙方各 100，title 200。
export const PROJECT_FILE_LIMITS = {
  title: 200,
  file_no: 50,
  party_a: 100,
  party_b: 100,
  party_c: 100,
}

function hasValue(value) {
  return value !== '' && value !== undefined && value !== null
}

export function normalizeProjectFileOrdering(value) {
  if (!hasValue(value)) return ''
  const field = value.startsWith('-') ? value.slice(1) : value
  if (!PROJECT_FILE_ORDERING_FIELDS.includes(field)) {
    throw new Error('非法项目文件排序字段')
  }
  return value
}

export function buildProjectFileParams(filters = {}, { paginate = true } = {}) {
  const params = {}
  for (const key of PROJECT_FILE_FILTER_KEYS) {
    const value = filters[key]
    if (!hasValue(value)) continue
    const cleaned = typeof value === 'string' ? value.trim() : value
    if (cleaned === '') continue
    params[key] = cleaned
  }
  const ordering = normalizeProjectFileOrdering(filters.ordering)
  // 不传 ordering 时由后端应用默认排序（file_date 降序、created_at 降序，PF-12）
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

export function projectFileFormDefaults() {
  return {
    project_id: '',
    file_type: null,
    title: '',
    file_no: '',
    party_a: '',
    party_b: '',
    party_c: '',
    file_date: null,
    valid_until: null,
    remark: '',
  }
}

// AP-07b：PUT 是完整快照，10 个可写字段全部出现；
// 可空字段以 null 表达清空；附件四件套与派生字段一律不提交（AP-16）。
export function buildProjectFilePayload(form) {
  return {
    project_id: String(form.project_id ?? '').trim(),
    file_type: form.file_type ?? null,
    title: String(form.title ?? '').trim(),
    file_no: blankToNull(form.file_no),
    party_a: blankToNull(form.party_a),
    party_b: blankToNull(form.party_b),
    party_c: blankToNull(form.party_c),
    file_date: form.file_date || null,
    valid_until: form.valid_until || null,
    remark: remarkToNull(form.remark),
  }
}

// PF-08：有效期至不得早于签署/出具日期，错误指向 valid_until。
export function projectFileDateError(form) {
  if (!form.file_date || !form.valid_until) return ''
  return form.valid_until < form.file_date ? '有效期至不得早于签署/出具日期' : ''
}

// 提交前整体校验：返回 {字段: 消息}，由表单在对应控件下展示。
export function validateProjectFileForm(form) {
  const errors = {}
  if (!String(form.project_id ?? '').trim()) errors.project_id = '请选择所属站点'
  if (!form.file_type) errors.file_type = '请选择文件性质'
  if (!String(form.title ?? '').trim()) errors.title = '请输入文件名称'
  const dateError = projectFileDateError(form)
  if (dateError) errors.valid_until = dateError
  return errors
}
