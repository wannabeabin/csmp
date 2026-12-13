import { getErrorMessage } from './errors'
import { buildContractPayload } from './contract-params'

// 批量更新 data 的字段清单（CT-31）：只允许合同自身的业务字段与 contract_code。
// project_id 不在其中——批量层没有逐条确认改小区的对象，出现即被后端 400（改小区走单条编辑）。
export const BATCH_UPDATE_FIELDS = [
  { key: 'contract_code', label: '合同编号', control: 'text', maxlength: 50 },
  { key: 'contract_name', label: '合同名称', control: 'text', maxlength: 200 },
  { key: 'contract_type', label: '合同类型', control: 'business-type' },
  { key: 'status', label: '状态', control: 'status' },
  { key: 'device_count', label: '设备数量', control: 'int' },
  { key: 'party_a', label: '甲方', control: 'text', maxlength: 100 },
  { key: 'party_b', label: '乙方', control: 'text', maxlength: 100 },
  { key: 'party_c', label: '丙方', control: 'text', maxlength: 100 },
  { key: 'sign_date', label: '签订日期', control: 'date' },
  { key: 'start_date', label: '开始日期', control: 'date' },
  { key: 'end_date', label: '结束日期', control: 'date' },
  { key: 'deposit_amount', label: '押金金额', control: 'money' },
  { key: 'remark', label: '备注', control: 'textarea' },
]

export const BATCH_UPDATE_FIELD_KEYS = BATCH_UPDATE_FIELDS.map((field) => field.key)

// 错误明细里的字段名 → 中文名；批量错误可能夹带信封字段与附件字段
const FIELD_LABELS = Object.fromEntries(
  BATCH_UPDATE_FIELDS.map((field) => [field.key, field.label]),
)
Object.assign(FIELD_LABELS, {
  project_id: '小区ID',
  project_ids: '小区',
  file: '附件',
  id: '记录ID',
  data: '更新内容',
  update_all: '更新范围',
  contract_code_new: '新合同编号',
  non_field_errors: '整体',
})

// CT-24 / CT-28：project_ids 以重复字段提交，业务字段与附件之外不带 project_id。
// 请求只发一次，整批原子，前端不拆分（CT-27）。
export function buildContractBatchFormData(projectIds, form, file) {
  const data = new FormData()
  for (const projectId of projectIds ?? []) {
    const value = String(projectId ?? '').trim()
    if (value) data.append('project_ids', value)
  }

  const payload = buildContractPayload(form)
  delete payload.project_id
  for (const [key, value] of Object.entries(payload)) {
    // 新增路径：可空字段为空时省略，由后端缺省值/NULL 落库（与单条新增一致）
    if (value === null || value === '') continue
    data.append(key, String(value))
  }
  if (file) data.append('file', file)
  return data
}

// CT-29：data 是增量语义，只提交被勾选（要改）的字段；
// 空串用于清空可空文本（AP-11），日期清空传 null，其余原样交给后端校验。
export function buildContractPatchData(form, enabledKeys = []) {
  const enabled = new Set(enabledKeys)
  const data = {}
  for (const field of BATCH_UPDATE_FIELDS) {
    if (!enabled.has(field.key)) continue
    const raw = form[field.key]
    switch (field.control) {
      case 'date':
        data[field.key] = raw ? String(raw) : null
        break
      case 'text':
      case 'money':
        data[field.key] = String(raw ?? '').trim()
        break
      case 'textarea':
        data[field.key] = raw === null || raw === undefined ? null : String(raw)
        break
      default:
        data[field.key] = raw ?? null
    }
  }
  return data
}

// 批量更新的请求信封（CT-29 / CT-30）：
// update_all=true 时不得出现 id，update_all=false 时必须带 id。
// 这里按声明拼装，不做「悄悄丢掉 id」的兜底——真出现冲突由后端报错，前端原样展示。
export function buildContractBatchUpdatePayload({ contractCode, updateAll, id, data }) {
  const payload = {
    contract_code: String(contractCode ?? '').trim(),
    update_all: Boolean(updateAll),
    data,
  }
  if (updateAll) return payload
  if (id !== null && id !== undefined && id !== '') payload.id = id
  return payload
}

function formatMessages(value) {
  if (Array.isArray(value)) return value.map((item) => String(item)).filter(Boolean)
  if (value === null || value === undefined || value === '') return []
  if (typeof value === 'object') {
    return Object.values(value).flatMap((item) => formatMessages(item))
  }
  return [String(value)]
}

// 逐条明细：{"contract_code": ["该字段必填"]} → ["合同编号：该字段必填"]
export function formatBatchDetail(detail) {
  if (!detail || typeof detail !== 'object') return formatMessages(detail)
  const lines = []
  for (const [field, value] of Object.entries(detail)) {
    const messages = formatMessages(value)
    if (!messages.length) continue
    if (field === 'error' || field === 'non_field_errors') {
      lines.push(...messages)
      continue
    }
    const label = FIELD_LABELS[field] || field
    lines.push(...messages.map((message) => `${label}：${message}`))
  }
  return lines
}

// 批量失败体：{error, errors:[{id?, project_id?, detail}]}；只有 error 时按单条错误展示
export function parseBatchError(error, fallback = '批量操作失败') {
  const body = error?.response?.data ?? error?.data ?? null
  const list = Array.isArray(body?.errors) ? body.errors : []
  const rows = list.map((item) => ({
    id: item?.id ?? null,
    project_id: item?.project_id ?? '',
    details: formatBatchDetail(item?.detail),
  }))
  return {
    message: getErrorMessage(error, fallback),
    rows,
  }
}
