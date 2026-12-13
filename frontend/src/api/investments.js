import client from './client'
import { buildInvestmentParams } from '@/utils/investment-params'

function resource(line) {
  if (!['car', 'bike'].includes(line)) throw new Error('未知投入业务线')
  return `/${line}-investments`
}

// AP-05 / IV-11：投入的 summary 只有 count 与 total_amount。
export async function getInvestments(line, filters) {
  const { data } = await client.get(`${resource(line)}/`, {
    params: buildInvestmentParams(filters),
  })
  return data
}

export async function getInvestment(line, id) {
  const { data } = await client.get(`${resource(line)}/${id}/`)
  return data
}

export async function createInvestment(line, payload) {
  const { data } = await client.post(`${resource(line)}/`, payload)
  return data
}

export async function updateInvestment(line, id, payload) {
  const { data } = await client.put(`${resource(line)}/${id}/`, payload)
  return data
}

export async function deleteInvestment(line, id) {
  await client.delete(`${resource(line)}/${id}/`)
}
