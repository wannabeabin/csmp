import client from './client'
import { ApiError } from '@/utils/errors'
import { buildLogParams, normalizeLogTables } from '@/utils/operation-log-params'

const RESOURCE = '/operation-logs'

// LG-10：日志端点在业务详情页也不提供入口；列表、详情、导出全部仅超管。
export async function getOperationLogs(filters) {
  const { data } = await client.get(`${RESOURCE}/`, { params: buildLogParams(filters) })
  return data
}

export async function getOperationLog(id) {
  const { data } = await client.get(`${RESOURCE}/${id}/`)
  return data
}

// 8.5 / LG-13：表名下拉只从元数据接口取，前端不硬编码 15 张表。
// 该端点目前后端未注册（F-59）：404 时返回 unavailable，页面提示后允许手填物理表名。
export async function getLogTables(search = '') {
  const params = search.trim() ? { search: search.trim() } : {}
  try {
    const { data } = await client.get('/meta/log-tables/', { params })
    return normalizeLogTables(data)
  } catch (error) {
    if (error.response?.status === 404) return normalizeLogTables(null)
    if (error.response?.status === 403) {
      throw new ApiError('仅超级管理员可访问日志表名', { status: 403, data: error.response.data })
    }
    throw error
  }
}
