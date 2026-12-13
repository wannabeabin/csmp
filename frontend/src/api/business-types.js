import client from './client'

// AP-19 / 8.5：类型下拉，scope 必填，返回 {items: [{id, name}], truncated}
export async function getBusinessTypeOptions(scope, search = '') {
  const params = { scope }
  if (search.trim()) params.search = search.trim()
  const { data } = await client.get('/meta/business-types/', { params })
  return data
}
