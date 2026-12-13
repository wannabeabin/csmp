// 密码重置申请（原文 5.10、AC-11 ~ AC-14、8.5）
// 提交端点匿名可用；成功文案固定，不能透露账号是否存在。
import { blankToNull, remarkToNull } from './form-values'

export const RESET_STATUS_OPTIONS = [
  { value: 'pending', label: '待处理', tag: 'warning' },
  { value: 'approved', label: '已批准', tag: 'success' },
  { value: 'rejected', label: '已拒绝', tag: 'danger' },
  { value: 'cancelled', label: '已取消', tag: 'info' },
]

// AC-11：成功文案固定「申请已提交」，账号不存在、已达 3 条上限都返回同一句。
export const RESET_SUCCESS_TEXT = '申请已提交'
export const RESET_SUCCESS_HINT = '无论账号是否存在，提交结果一致；请等待管理员处理或联系管理员。'
export const RESET_SUPERUSER_HINT =
  '超级管理员没有申请通道，忘记密码只能由服务器上的部署脚本重置（AC-15b）。'

export const RESET_REASON_MAX = 500
export const RESET_HANDLE_REMARK_MAX = 200

export function resetStatusLabel(value) {
  return RESET_STATUS_OPTIONS.find((item) => item.value === value)?.label || value || ''
}

export function resetStatusTag(value) {
  return RESET_STATUS_OPTIONS.find((item) => item.value === value)?.tag || 'info'
}

export function resetRequestFormDefaults() {
  return { username: '', reason: '' }
}

// AC-11：请求体只接受 username 与 reason；reason 为纯空白时省略，落 NULL。
export function buildResetRequestPayload(form) {
  const payload = { username: String(form.username ?? '').trim() }
  const reason = remarkToNull(form.reason)
  if (reason !== null) payload.reason = reason
  return payload
}

export function validateResetRequest(form) {
  const errors = {}
  const username = String(form.username ?? '').trim()
  if (!username) errors.username = '请输入用户名'
  const reason = String(form.reason ?? '')
  if (Array.from(reason).length > RESET_REASON_MAX) {
    errors.reason = `申请原因最长 ${RESET_REASON_MAX} 字`
  }
  return errors
}

// 8.4 / 8.5：列表只声明 status 与 search（用户名、申请原因）。
export function buildResetListParams(filters = {}, { paginate = true } = {}) {
  const params = {}
  const status = filters.status
  if (status !== '' && status !== undefined && status !== null) params.status = status
  const search = String(filters.search ?? '').trim()
  if (search) params.search = search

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

// AC-13 / AC-14：action 只能是 approve 或 reject；handle_remark ≤200，空值省略。
export function buildHandlePayload(action, remark) {
  if (!['approve', 'reject'].includes(action)) throw new Error('非法处理动作')
  const payload = { action }
  // 处理备注是单行说明，去掉首尾空白；申请原因保留原文（可能带换行）。
  const text = blankToNull(remark)
  if (text !== null) payload.handle_remark = text
  return payload
}

// AC-13：批准前先看账号状态；已停用禁止批准，否则会留下一条无法兑现的 approved。
export function approveBlockedReason(item) {
  if (!item) return '申请不存在'
  if (item.status !== 'pending') return '该申请已处理'
  if (!item.is_active) return '该账号已停用，请先在用户管理中启用'
  return ''
}

// 批准会把密码重置为固定初始口令 123456，该用户全部令牌立即失效（AC-04a、AC-13）。
export function approveConfirmText(item) {
  const username = item?.username || '该用户'
  return `确定批准 ${username} 的密码重置申请吗？\n\n批准后密码将被重置为初始密码 123456，${username} 此前签发的全部登录令牌立即失效，下次登录必须先改密；该用户其余待处理申请会一并置为已取消。`
}

export function rejectConfirmText(item) {
  const username = item?.username || '该用户'
  return `确定拒绝 ${username} 的密码重置申请吗？拒绝后账号密码保持不变，该申请不可再次处理。`
}
