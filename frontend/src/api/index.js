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

/** 带 Token 拉取文件并触发下载 */
const downloadWithToken = async (url, fallbackFilename) => {
  const token = localStorage.getItem('token')
  const res = await fetch(url, {
    headers: { Authorization: `Token ${token}` },
  })
  if (!res.ok) throw new Error('下载失败')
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
export const getUserDetail = (id) => request.get(`/users/${id}/`)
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
export const getContractDetail = (type, id) => request.get(`/${type}-contracts/${id}/`)
export const createContract = (type, data) => request.post(`/${type}-contracts/`, data)
export const updateContract = (type, id, data) => request.put(`/${type}-contracts/${id}/`, data)
export const deleteContract = (type, id) => request.delete(`/${type}-contracts/${id}/`)
export const batchCreateContract = (type, data) => request.post(`/${type}-contracts/batch-create/`, data)
// 合同文件上传/下载
export const uploadContractFile = (type, id, file) => {
  const formData = new FormData()
  formData.append('file', file)
  return request.post(`/${type}-contracts/${id}/upload-file/`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export const downloadContractFile = (type, id) =>
  downloadWithToken(`/api/${type}-contracts/${id}/download-file/`, '合同文件')

// ============================================================
// 结算管理
// ============================================================
export const getSettlementList = (type, params) => request.get(`/${type}-settlements/`, { params })
export const getSettlementDetail = (type, id) => request.get(`/${type}-settlements/${id}/`)
export const createSettlement = (type, data) => request.post(`/${type}-settlements/`, data)
export const updateSettlement = (type, id, data) => request.put(`/${type}-settlements/${id}/`, data)
export const deleteSettlement = (type, id) => request.delete(`/${type}-settlements/${id}/`)

// ============================================================
// 项目投入
// ============================================================
export const getInvestmentList = (type, params) => request.get(`/${type}-investments/`, { params })
export const getInvestmentDetail = (type, id) => request.get(`/${type}-investments/${id}/`)
export const createInvestment = (type, data) => request.post(`/${type}-investments/`, data)
export const updateInvestment = (type, id, data) => request.put(`/${type}-investments/${id}/`, data)
export const deleteInvestment = (type, id) => request.delete(`/${type}-investments/${id}/`)

// ============================================================
// 项目文件
// ============================================================
export const getDocumentList = (params) => request.get('/project-documents/', { params })
export const getDocumentDetail = (id) => request.get(`/project-documents/${id}/`)
export const createDocument = (data) => request.post('/project-documents/', data)
export const updateDocument = (id, data) => request.put(`/project-documents/${id}/`, data)
export const deleteDocument = (id) => request.delete(`/project-documents/${id}/`)
// 项目文件上传/下载
export const uploadDocumentFile = (id, file) => {
  const formData = new FormData()
  formData.append('file', file)
  return request.post(`/project-documents/${id}/upload-file/`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export const downloadDocumentFile = (id) =>
  downloadWithToken(`/api/project-documents/${id}/download-file/`, '项目文件')

export const removeDocumentFile = (id) => request.post(`/project-documents/${id}/remove-file/`)

// ============================================================
// 杂项备查
// ============================================================
export const getMiscList = (params) => request.get('/misc-records/', { params })
export const getMiscDetail = (id) => request.get(`/misc-records/${id}/`)
export const createMisc = (data) => request.post('/misc-records/', data)
export const updateMisc = (id, data) => request.put(`/misc-records/${id}/`, data)
export const deleteMisc = (id) => request.delete(`/misc-records/${id}/`)

// 杂项备查文件上传/下载
export const uploadMiscFile = (id, file) => {
  const formData = new FormData()
  formData.append('file', file)
  return request.post(`/misc-records/${id}/upload-file/`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export const downloadMiscFile = (id) =>
  downloadWithToken(`/api/misc-records/${id}/download-file/`, '杂项文件')

export const removeMiscFile = (id) => request.post(`/misc-records/${id}/remove-file/`)

// ============================================================
// 往来单位
// ============================================================
export const getBusinessPartnerList = (params) => request.get('/business-partners/', { params })
export const getBusinessPartnerDetail = (id) => request.get(`/business-partners/${id}/`)
export const createBusinessPartner = (data) => request.post('/business-partners/', data)
export const updateBusinessPartner = (id, data) => request.put(`/business-partners/${id}/`, data)
export const deleteBusinessPartner = (id) => request.delete(`/business-partners/${id}/`)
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
export const getSettlementFeeTypes = () => request.get('/meta/settlement-fee-types/')

// 权限位元数据（旧版布尔开关，保留兼容）
export const getPermissionMeta = () => request.get('/meta/permissions/')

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
  return request.post(`/${dataType}/import/`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

// 导出当前查询结果为 Excel（通用）
export const exportQueryExcel = (apiPath, params, defaultFilename) => {
  const queryStr = new URLSearchParams(params || {}).toString()
  return downloadWithToken(
    `/api/${apiPath}/export-excel/?${queryStr}`,
    defaultFilename || '数据导出',
  )
}

// 导出数据（按筛选条件，走后端模板字段）
export const exportData = (dataType, params) => {
  const queryStr = new URLSearchParams(params || {}).toString()
  const today = new Date().toISOString().slice(0, 10).replace(/-/g, '')
  return downloadWithToken(
    `/api/${dataType}/export/?${queryStr}`,
    `${TYPE_NAMES[dataType] || '数据'}导出_${today}.xlsx`,
  )
}

// 生成项目结算单
export const generateSettlementSheet = async (dataType, params) => {
  const token = localStorage.getItem('token')
  const queryStr = new URLSearchParams(params || {}).toString()
  const url = `/api/${dataType}/settlement-sheet/?${queryStr}`

  const res = await fetch(url, {
    headers: { Authorization: `Token ${token}` },
  })
  if (!res.ok) {
    // 生成失败时后端返回 JSON 错误信息，尽量把它透出来
    let message = '生成失败'
    try {
      const data = await res.json()
      message = data.error || message
    } catch (e) {
      // 响应不是 JSON，沿用默认提示
    }
    throw new Error(message)
  }
  // 文件名以后端返回的 Content-Disposition 为准，避免前端拼错或参数改名后失效
  const filename = parseFilename(res.headers.get('Content-Disposition'), '结算单.xlsx')
  triggerDownload(await res.blob(), filename)
}

// 获取结算单模板列表
export const getSettlementTemplates = () => request.get('/settlement-templates/')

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
export const getLogDetail = (id) => request.get(`/operation-logs/${id}/`)
export const getLogsByTable = (tableName, recordId) =>
  request.get('/operation-logs/by-table/', { params: { table_name: tableName, record_id: recordId } })
