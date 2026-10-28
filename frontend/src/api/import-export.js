import { downloadWithToken, request } from './client'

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

// 导出当前查询结果为 Excel：后端复用列表的筛选与数据范围，
// 因此导出的一定是用户当前看到的那一屏
export const exportQueryExcel = (apiPath, params, defaultFilename) => {
  const queryStr = toQueryString(params)
  return downloadWithToken(
    `/api/${apiPath}/export-excel/?${queryStr}`,
    defaultFilename || '数据导出',
  )
}
