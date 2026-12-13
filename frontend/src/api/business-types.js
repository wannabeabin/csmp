import client from './client'
import { buildBusinessTypeParams } from '@/utils/business-type-params'

const RESOURCE = '/business-types'

export async function getBusinessTypes(filters) {
  const { data } = await client.get(`${RESOURCE}/`, {
    params: buildBusinessTypeParams(filters),
  })
  return data
}

export async function getBusinessType(id) {
  const { data } = await client.get(`${RESOURCE}/${id}/`)
  return data
}

export async function createBusinessType(payload) {
  const { data } = await client.post(`${RESOURCE}/`, payload)
  return data
}

// BT-03：scope 创建后不可改，PUT 必须原样提交当前值。
export async function updateBusinessType(id, payload) {
  const { data } = await client.put(`${RESOURCE}/${id}/`, payload)
  return data
}

// BT-08 / BT-09：有引用时 400 并带引用数量与分布，无引用 204。
export async function deleteBusinessType(id) {
  await client.delete(`${RESOURCE}/${id}/`)
}

// AP-19 / 8.5：类型下拉，scope 必填，返回 {items: [{id, name}], truncated}
export async function getBusinessTypeOptions(scope, search = '') {
  const params = { scope }
  if (search.trim()) params.search = search.trim()
  const { data } = await client.get('/meta/business-types/', { params })
  return data
}
