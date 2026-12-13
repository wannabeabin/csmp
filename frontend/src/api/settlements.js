import client from './client'
import { buildSettlementParams } from '@/utils/settlement-params'

function resource(line) {
  if (!['car', 'bike'].includes(line)) throw new Error('未知结算业务线')
  return `/${line}-settlements`
}

// AP-05：列表响应在同一级追加 summary（count / total_amount / paid_amount / unpaid_amount），
// 口径是筛选后全量，不受分页影响。
export async function getSettlements(line, filters) {
  const { data } = await client.get(`${resource(line)}/`, {
    params: buildSettlementParams(filters),
  })
  return data
}

export async function getSettlement(line, id) {
  const { data } = await client.get(`${resource(line)}/${id}/`)
  return data
}

// AP-07a：单条新建 201、编辑 200，body 都是操作后的完整记录。
export async function createSettlement(line, payload) {
  const { data } = await client.post(`${resource(line)}/`, payload)
  return data
}

export async function updateSettlement(line, id, payload) {
  const { data } = await client.put(`${resource(line)}/${id}/`, payload)
  return data
}

export async function deleteSettlement(line, id) {
  await client.delete(`${resource(line)}/${id}/`)
}
