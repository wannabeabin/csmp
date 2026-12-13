import client from './client'
import { buildBusinessPartnerParams } from '@/utils/business-partner-params'

const RESOURCE = '/business-partners'

export async function getBusinessPartners(filters) {
  const { data } = await client.get(`${RESOURCE}/`, {
    params: buildBusinessPartnerParams(filters),
  })
  return data
}

export async function getBusinessPartner(id) {
  const { data } = await client.get(`${RESOURCE}/${id}/`)
  return data
}

export async function createBusinessPartner(payload) {
  const { data } = await client.post(`${RESOURCE}/`, payload)
  return data
}

export async function updateBusinessPartner(id, payload) {
  const { data } = await client.put(`${RESOURCE}/${id}/`, payload)
  return data
}

// BP-06：不提供删除；停用只改 is_active（PATCH 增量，省略即不改，AP-07b）。
export async function setBusinessPartnerActive(id, isActive) {
  const { data } = await client.patch(`${RESOURCE}/${id}/`, { is_active: Boolean(isActive) })
  return data
}

// BP-07：收付方下拉只返回启用项，形状 {items, truncated}（AP-19）。
export async function getActiveBusinessPartners(search = '') {
  const params = {}
  if (search.trim()) params.search = search.trim()
  const { data } = await client.get(`${RESOURCE}/active/`, { params })
  return data
}
