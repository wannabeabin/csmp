// 用户资源（原文 5.10、AC-07、AC-08、8.4）
// 用户资源不是一张表：id/username/email/is_active/is_superuser 取自用户表，
// real_name/phone/department 取自档案；写入按 AC-07 与 AC-08 分派，前端只负责把
// 「两张表拼出来的字段」按端点要求一次提交。
import { blankToNull } from './form-values'

// 8.4：用户列表只声明 is_active 与 search；后端不接受排序参数，前端也不送。
export const USER_FILTER_KEYS = ['is_active', 'search']

// AC-08：username 与 is_superuser 不可改，出现在请求体里 400（AP-16 只读字段）。
export const USER_READONLY_FIELDS = ['username', 'is_superuser', 'is_online', 'last_active_at']

// 只做「像不像邮箱」的提示，最终由后端 validate_email 裁决（不另造一套规则）。
const EMAIL_HINT = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

function hasValue(value) {
  return value !== '' && value !== undefined && value !== null
}

function textLength(value) {
  return Array.from(String(value ?? '')).length
}

export function userFormDefaults() {
  return {
    username: '',
    password: '',
    real_name: '',
    email: '',
    phone: '',
    department: '',
    is_active: true,
  }
}

// 列表筛选：空值不传（AP-18 未声明参数会 400，undefined 也不能带进查询串）。
export function buildUserParams(filters = {}, { paginate = true } = {}) {
  const params = {}
  for (const key of USER_FILTER_KEYS) {
    const value = filters[key]
    if (!hasValue(value)) continue
    const cleaned = typeof value === 'string' ? value.trim() : value
    if (cleaned === '') continue
    params[key] = cleaned
  }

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

// AC-07：新建只接受 username、password、real_name、email、phone、department、is_active；
// 不得出现 is_superuser（出现即 400），密码不设强度校验。
export function buildCreateUserPayload(form) {
  return {
    username: String(form.username ?? '').trim(),
    password: String(form.password ?? ''),
    real_name: blankToNull(form.real_name),
    email: String(form.email ?? '').trim(),
    phone: blankToNull(form.phone),
    department: blankToNull(form.department),
    is_active: Boolean(form.is_active),
  }
}

// AC-08 / AP-07b：PUT 必须提交 real_name、email、phone、department、is_active 五个可写字段；
// password 不传即不改（传空串会被判「该字段必填」），所以为空时整键省略。
export function buildUpdateUserPayload(form) {
  const payload = {
    real_name: blankToNull(form.real_name),
    email: String(form.email ?? '').trim(),
    phone: blankToNull(form.phone),
    department: blankToNull(form.department),
    is_active: Boolean(form.is_active),
  }
  const password = String(form.password ?? '')
  if (password !== '') payload.password = password
  return payload
}

export function validateUserForm(form, { creating = true } = {}) {
  const errors = {}
  const username = String(form.username ?? '').trim()
  if (creating) {
    if (!username) errors.username = '请输入用户名'
    else if (textLength(username) > 150) errors.username = '用户名最长 150 字'
  }

  const password = String(form.password ?? '')
  if (creating && !password) errors.password = '请输入初始密码'
  else if (!creating && password !== '' && textLength(password) === 0) {
    errors.password = '密码不能为空'
  }

  if (textLength(form.real_name) > 50) errors.real_name = '真实姓名最长 50 字'
  if (textLength(form.phone) > 20) errors.phone = '手机号最长 20 字'
  if (textLength(form.department) > 50) errors.department = '部门最长 50 字'

  const email = String(form.email ?? '').trim()
  if (email && !EMAIL_HINT.test(email)) errors.email = '邮箱格式不正确'

  return errors
}

// AC-08：不得停用自己；界面上直接禁用开关，并给出原因（后端仍会兜底 400）。
export function canDisableUser(row, currentUserId) {
  if (!row || !row.is_active) return false
  return Number(row.id) !== Number(currentUserId)
}

export function userRoleText(isSuperuser) {
  return isSuperuser ? '超级管理员' : '普通用户'
}
