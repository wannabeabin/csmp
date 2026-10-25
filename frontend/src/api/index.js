import request from '@/utils/request'

// ============================================================
// 文件下载通用逻辑
// ============================================================

/** 触发浏览器下载 */
const triggerDownload = (blob, filename) => {
  const url = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.URL.revokeObjectURL(url)
}

/** 解析 Content-Disposition 中的文件名，兼容 RFC 5987 与普通 filename 写法 */
const parseFilename = (disposition, fallback) => {
  if (!disposition) return fallback
  const star = disposition.match(/filename\*=UTF-8''([^;]+)/)
  if (star) {
    try {
      return decodeURIComponent(star[1])
    } catch (e) {
      return fallback
    }
  }
  const plain = disposition.match(/filename="?([^";]+)"?/)
  if (plain) {
    try {
      return decodeURIComponent(plain[1])
    } catch (e) {
      return plain[1]
    }
  }
  return fallback
}

/** 从下载错误响应中提取可读信息（error / detail / message） */
const extractDownloadError = async (res) => {
  try {
    const data = await res.json()
    const message = data?.error || data?.detail || data?.message
    return typeof message === 'string' ? message : ''
  } catch (e) {
    return ''
  }
}

/** 带 Token 拉取文件并触发下载 */
const downloadWithToken = async (url, fallbackFilename) => {
  const token = localStorage.getItem('token')
  const res = await fetch(url, {
    headers: { Authorization: `Token ${token}` },
  })
  if (res.status === 401) {
    // 下载用 fetch 绕过了 axios 拦截器，401 时需自行清理登录态并跳登录页
    localStorage.removeItem('token')
    localStorage.removeItem('userInfo')
    localStorage.removeItem('permissions')
    localStorage.removeItem('matrix')
    if (window.location.pathname !== '/login') {
      window.location.href = '/login'
    }
    throw new Error('登录已过期，请重新登录')
  }
  if (!res.ok) {
    const message = await extractDownloadError(res)
    throw new Error(message || `下载失败（HTTP ${res.status}）`)
  }
  const filename = parseFilename(res.headers.get('Content-Disposition'), fallbackFilename)
  triggerDownload(await res.blob(), filename)
}

// ============================================================
// 认证
// ============================================================
export const login = (data) => request.post('/auth/login/', data)
export const logout = () => request.post('/auth/logout/')
export const getUserInfo = () => request.get('/auth/userinfo/')
export const updateUserInfo = (data) => request.put('/auth/userinfo/', data)

// ============================================================
// 用户管理
// ============================================================
export const getUserList = (params) => request.get('/users/', { params })
export const createUser = (data) => request.post('/users/', data)
export const updateUser = (id, data) => request.put(`/users/${id}/`, data)
export const deleteUser = (id) => request.delete(`/users/${id}/`)
export const getUserOptions = () => request.get('/users/options/')

// ============================================================
// 角色管理
// ============================================================
export const getRoleList = (params) => request.get('/roles/', { params })
export const createRole = (data) => request.post('/roles/', data)
export const updateRole = (id, data) => request.put(`/roles/${id}/`, data)
export const deleteRole = (id) => request.delete(`/roles/${id}/`)

// ============================================================
// 类型字典（结算费用、投入类型、文件性质、备查类型共用）
// ============================================================
export const getBusinessTypeList = (params) => request.get('/business-types/', { params })
export const createBusinessType = (data) => request.post('/business-types/', data)
export const updateBusinessType = (id, data) => request.put(`/business-types/${id}/`, data)
export const deleteBusinessType = (id) => request.delete(`/business-types/${id}/`)

// ============================================================
// 项目管理
// ============================================================
export const getProjectList = (type, params) => request.get(`/${type}-projects/`, { params })
export const createProject = (type, data) => request.post(`/${type}-projects/`, data)
export const updateProject = (type, id, data) => request.put(`/${type}-projects/${id}/`, data)
export const deleteProject = (type, id) => request.delete(`/${type}-projects/${id}/`)
export const getProjectOptions = (type, params) =>
  request.get(`/${type}-projects/options/`, { params })

// ============================================================
// 合同管理
// ============================================================
export const getContractList = (type, params) => request.get(`/${type}-contracts/`, { params })
export const createContract = (type, data) => request.post(`/${type}-contracts/`, data)
export const updateContract = (type, id, data) => request.put(`/${type}-contracts/${id}/`, data)
export const deleteContract = (type, id) => request.delete(`/${type}-contracts/${id}/`)
export const batchCreateContract = (type, data) => request.post(`/${type}-contracts/batch-create/`, data)
// 通用附件上传：不要手动指定 Content-Type，浏览器需要自己补 multipart 的 boundary
const postFile = (url, file) => {
  const formData = new FormData()
  formData.append('file', file)
  return request.post(url, formData)
}

// 合同文件上传/下载
export const uploadContractFile = (type, id, file) =>
  postFile(`/${type}-contracts/${id}/upload-file/`, file)

export const downloadContractFile = (type, id) =>
  downloadWithToken(`/api/${type}-contracts/${id}/download-file/`, '合同文件')


// ============================================================
// 项目文件
// ============================================================
export const getProjectFileList = (type, params) =>
  request.get(`/${type}-project-files/`, { params })
export const createProjectFile = (type, data) => request.post(`/${type}-project-files/`, data)
export const updateProjectFile = (type, id, data) =>
  request.put(`/${type}-project-files/${id}/`, data)
export const deleteProjectFile = (type, id) => request.delete(`/${type}-project-files/${id}/`)
export const uploadProjectFile = (type, id, file) =>
  postFile(`/${type}-project-files/${id}/upload-file/`, file)
export const downloadProjectFile = (type, id) =>
  downloadWithToken(`/api/${type}-project-files/${id}/download-file/`, '项目文件')
export const removeProjectFile = (type, id) =>
  request.post(`/${type}-project-files/${id}/remove-file/`)

// ============================================================
// 杂项备查
// ============================================================
export const getMiscRecordList = (params) => request.get('/misc-records/', { params })
export const createMiscRecord = (data) => request.post('/misc-records/', data)
export const updateMiscRecord = (id, data) => request.put(`/misc-records/${id}/`, data)
export const deleteMiscRecord = (id) => request.delete(`/misc-records/${id}/`)
export const uploadMiscFile = (id, file) => postFile(`/misc-records/${id}/upload-file/`, file)
export const downloadMiscFile = (id) =>
  downloadWithToken(`/api/misc-records/${id}/download-file/`, '备查文件')
export const removeMiscFile = (id) => request.post(`/misc-records/${id}/remove-file/`)

// ============================================================
// 结算管理
// ============================================================
export const getSettlementList = (type, params) => request.get(`/${type}-settlements/`, { params })
export const createSettlement = (type, data) => request.post(`/${type}-settlements/`, data)
export const updateSettlement = (type, id, data) => request.put(`/${type}-settlements/${id}/`, data)
export const deleteSettlement = (type, id) => request.delete(`/${type}-settlements/${id}/`)

// ============================================================
// 项目投入
// ============================================================
export const getInvestmentList = (type, params) => request.get(`/${type}-investments/`, { params })
export const createInvestment = (type, data) => request.post(`/${type}-investments/`, data)
export const updateInvestment = (type, id, data) => request.put(`/${type}-investments/${id}/`, data)
export const deleteInvestment = (type, id) => request.delete(`/${type}-investments/${id}/`)

// ============================================================
// 往来单位
// ============================================================
export const getBusinessPartnerList = (params) => request.get('/business-partners/', { params })
export const createBusinessPartner = (data) => request.post('/business-partners/', data)
export const updateBusinessPartner = (id, data) => request.put(`/business-partners/${id}/`, data)
export const getActiveBusinessPartners = () => request.get('/business-partners/active/')

// ============================================================
// 首页看板
// ============================================================
export const getDashboard = () => request.get('/dashboard/')

// ============================================================
// 到期预警
// ============================================================
export const getExpiryWarning = (days) =>
  request.get('/warning/contract-expiry/', { params: days ? { days } : {} })

// ============================================================
// 选项字典
// ============================================================
// 各业务表单的下拉：传 scope 取对应的一组
export const getBusinessTypeOptions = (scope, params) =>
  request.get('/meta/business-types/', { params: { scope, ...params } })

// 权限位元数据（旧版布尔开关，保留兼容）

// 权限矩阵元数据（角色编辑器：模块 × 动作 × 范围）
export const getPermissionMatrixMeta = () => request.get('/meta/permission-matrix/')

// 操作日志的表名选项（由后端 TABLE_CHOICES 下发）
export const getLogTableOptions = () => request.get('/meta/log-tables/')

// ============================================================
// 导入导出
// ============================================================

// 数据类型 → 中文名（用于拼下载文件名）
const TYPE_NAMES = {
  'car-projects': '汽车项目',
  'bike-projects': '单车项目',
  'car-contracts': '汽车合同',
  'bike-contracts': '单车合同',
  'car-settlements': '汽车结算',
  'bike-settlements': '单车结算',
}

// 下载导入模板
export const downloadTemplate = (dataType) =>
  downloadWithToken(`/api/${dataType}/template/`, `${TYPE_NAMES[dataType] || '数据'}导入模板.xlsx`)

// 导入数据
export const importData = (dataType, file) => {
  const formData = new FormData()
  formData.append('file', file)
  return request.post(`/${dataType}/import/`, formData)
}

// 只保留有值的参数：URLSearchParams 会把 undefined / null 原样
// 序列化成字符串 "undefined" / "null" 传给后端，筛选条件因此被当成
// 真实值（例如 project_name=undefined 查不到任何数据，导出空表）
const toQueryString = (params = {}) => {
  const search = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') return
    search.append(key, value)
  })
  return search.toString()
}

// 导出当前查询结果为 Excel（通用）
export const exportQueryExcel = (apiPath, params, defaultFilename) => {
  const queryStr = toQueryString(params)
  return downloadWithToken(
    `/api/${apiPath}/export-excel/?${queryStr}`,
    defaultFilename || '数据导出',
  )
}

// 导出数据（按筛选条件，走后端模板字段）
export const exportData = (dataType, params) => {
  const queryStr = toQueryString(params)
  // 用本地日期拼文件名：toISOString 是 UTC，北京时间 8 点前会写成昨天
  const now = new Date()
  const today = [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, '0'),
    String(now.getDate()).padStart(2, '0'),
  ].join('')
  return downloadWithToken(
    `/api/${dataType}/export/?${queryStr}`,
    `${TYPE_NAMES[dataType] || '数据'}导出_${today}.xlsx`,
  )
}

// ============================================================
// 密码重置
// ============================================================
export const submitPasswordResetRequest = (data) =>
  request.post('/password-reset/request/', data)

export const getPasswordResetList = (params) =>
  request.get('/password-reset/list/', { params })

export const handlePasswordReset = (id, data) =>
  request.post(`/password-reset/${id}/handle/`, data)

// ============================================================
// 操作日志
// ============================================================
export const getLogList = (params) => request.get('/operation-logs/', { params })
