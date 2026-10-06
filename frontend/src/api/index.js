import request from '@/utils/request'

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
export const getUserList = () => request.get('/users/')
export const getUserDetail = (id) => request.get(`/users/${id}/`)
export const createUser = (data) => request.post('/users/', data)
export const updateUser = (id, data) => request.put(`/users/${id}/`, data)
export const deleteUser = (id) => request.delete(`/users/${id}/`)

// ============================================================
// 合同管理
// ============================================================
export const getContractList = (type, params) => request.get(`/${type}-contracts/`, { params })
export const getContractDetail = (type, id) => request.get(`/${type}-contracts/${id}/`)
export const createContract = (type, data) => request.post(`/${type}-contracts/`, data)
export const updateContract = (type, id, data) => request.put(`/${type}-contracts/${id}/`, data)
export const deleteContract = (type, id) => request.delete(`/${type}-contracts/${id}/`)
export const batchCreateContract = (type, data) => request.post(`/${type}-contracts/batch-create/`, data)
export const batchUpdateContract = (type, data) => request.put(`/${type}-contracts/batch-update/`, data)
export const getContractsByCode = (type, contractCode) =>
  request.get(`/${type}-contracts/by-code/`, { params: { contract_code: contractCode } })

// 合同文件上传/下载
export const uploadContractFile = (type, id, file) => {
  const formData = new FormData()
  formData.append('file', file)
  return request.post(`/${type}-contracts/${id}/upload-file/`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export const downloadContractFile = (type, id) => {
  const token = localStorage.getItem('token')
  return fetch(`/api/${type}-contracts/${id}/download-file/`, {
    headers: { 'Authorization': `Token ${token}` },
  }).then((res) => {
    if (!res.ok) throw new Error('下载失败')
    // 在 res 仍处于作用域内时解析文件名
    let filename = '合同文件'
    const disposition = res.headers.get('Content-Disposition')
    if (disposition) {
      const match = disposition.match(/filename\*=UTF-8''(.+)/)
      if (match) {
        try {
          filename = decodeURIComponent(match[1])
        } catch (e) {
          filename = '合同文件'
        }
      }
    }
    return res.blob().then((blob) => ({ blob, filename }))
  }).then(({ blob, filename }) => {
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    window.URL.revokeObjectURL(url)
  })
}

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
export const getDocumentsByProject = (projectName) =>
  request.get('/project-documents/by-project/', { params: { project_name: projectName } })

// 项目文件上传/下载
export const uploadDocumentFile = (id, file) => {
  const formData = new FormData()
  formData.append('file', file)
  return request.post(`/project-documents/${id}/upload-file/`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export const downloadDocumentFile = (id) => {
  const token = localStorage.getItem('token')
  return fetch(`/api/project-documents/${id}/download-file/`, {
    headers: { 'Authorization': `Token ${token}` },
  }).then((res) => {
    if (!res.ok) throw new Error('下载失败')
    let filename = '项目文件'
    const disposition = res.headers.get('Content-Disposition')
    if (disposition) {
      const match = disposition.match(/filename\*=UTF-8''(.+)/)
      if (match) {
        try {
          filename = decodeURIComponent(match[1])
        } catch (e) {
          filename = '项目文件'
        }
      }
    }
    return res.blob().then((blob) => ({ blob, filename }))
  }).then(({ blob, filename }) => {
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    window.URL.revokeObjectURL(url)
  })
}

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

export const downloadMiscFile = (id) => {
  const token = localStorage.getItem('token')
  return fetch(`/api/misc-records/${id}/download-file/`, {
    headers: { 'Authorization': `Token ${token}` },
  }).then((res) => {
    if (!res.ok) throw new Error('下载失败')
    let filename = '杂项文件'
    const disposition = res.headers.get('Content-Disposition')
    if (disposition) {
      const match = disposition.match(/filename\*=UTF-8''(.+)/)
      if (match) {
        try {
          filename = decodeURIComponent(match[1])
        } catch (e) {
          filename = '杂项文件'
        }
      }
    }
    return res.blob().then((blob) => ({ blob, filename }))
  }).then(({ blob, filename }) => {
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    window.URL.revokeObjectURL(url)
  })
}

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

// ============================================================
// 导入导出
// ============================================================

// 下载导入模板
export const downloadTemplate = (dataType) => {
  const token = localStorage.getItem('token')
  return fetch(`/api/${dataType}/template/`, {
    headers: { 'Authorization': `Token ${token}` },
  }).then((res) => {
    if (!res.ok) throw new Error('下载失败')
    const disposition = res.headers.get('Content-Disposition')
    let filename = '导入模板.xlsx'
    if (disposition) {
      const match = disposition.match(/filename="?([^";]+)"?/)
      if (match) {
        try {
          filename = decodeURIComponent(match[1])
        } catch (e) {
          filename = match[1]
        }
      }
    }
    return res.blob().then((blob) => {
      const blobUrl = window.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = blobUrl
      link.download = filename
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      window.URL.revokeObjectURL(blobUrl)
    })
  })
}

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
  const token = localStorage.getItem('token')
  const queryStr = new URLSearchParams(params || {}).toString()
  const url = `/api/${apiPath}/export-excel/?${queryStr}`
  return fetch(url, {
    headers: { 'Authorization': `Token ${token}` },
  }).then((res) => {
    if (!res.ok) throw new Error('导出失败')
    const disposition = res.headers.get('Content-Disposition')
    let filename = defaultFilename || '数据导出'
    if (disposition) {
      const match = disposition.match(/filename\*=UTF-8''(.+)/)
      if (match) {
        filename = decodeURIComponent(match[1])
      }
    }
    return res.blob().then((blob) => {
      const blobUrl = window.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = blobUrl
      link.download = filename
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      window.URL.revokeObjectURL(blobUrl)
    })
  })
}

// 导出数据（按筛选条件）
export const exportData = (dataType, params) => {
  // 构造带 token 的下载链接
  const token = localStorage.getItem('token')
  const queryStr = new URLSearchParams(params || {}).toString()
  const url = `/api/${dataType}/export/?${queryStr}`

  // 使用 fetch 下载以支持 token 认证
  return fetch(url, {
    headers: { 'Authorization': `Token ${token}` },
  }).then((res) => {
    if (!res.ok) throw new Error('导出失败')
    return res.blob()
  }).then((blob) => {
    const disposition = blob.type // 简化处理
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    // 从 headers 拿文件名比较麻烦，这里用默认
    const typeNames = {
      'car-contracts': '汽车合同',
      'bike-contracts': '单车合同',
      'car-settlements': '汽车结算',
      'bike-settlements': '单车结算',
    }
    const today = new Date().toISOString().slice(0, 10).replace(/-/g, '')
    link.download = `${typeNames[dataType] || '数据'}导出_${today}.xlsx`
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    window.URL.revokeObjectURL(url)
  })
}

// 生成项目结算单
export const generateSettlementSheet = (dataType, params) => {
  const token = localStorage.getItem('token')
  const queryStr = new URLSearchParams(params || {}).toString()
  const url = `/api/${dataType}/settlement-sheet/?${queryStr}`

  return fetch(url, {
    headers: { 'Authorization': `Token ${token}` },
  }).then((res) => {
    if (!res.ok) {
      return res.json().then((data) => {
        throw new Error(data.error || '生成失败')
      }).catch(() => {
        throw new Error('生成失败')
      })
    }
    return res.blob()
  }).then((blob) => {
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = params?.project_name ? `${params.project_name}_结算单.xlsx` : '结算单.xlsx'
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    window.URL.revokeObjectURL(url)
  })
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
