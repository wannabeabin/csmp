import client from './client'
import { buildContractBatchFormData } from '@/utils/contract-batch'
import { buildContractFormData, buildContractParams } from '@/utils/contract-params'

const SETTLEMENT_CONFIRM_PATTERN = /该合同下有\s*\d+\s*条结算/

function resource(line) {
  if (!['car', 'bike'].includes(line)) throw new Error('未知合同业务线')
  return `/${line}-contracts`
}

export async function getContracts(line, filters) {
  const { data } = await client.get(`${resource(line)}/`, {
    params: buildContractParams(filters),
  })
  return data
}

// CT-35：按编号查全部副本，返回与列表同一分页结构；空结果 200，不报错
export async function getContractsByCode(line, contractCode, { page = 1, pageSize = 20 } = {}) {
  const { data } = await client.get(`${resource(line)}/by-code/`, {
    params: { contract_code: contractCode, page, page_size: pageSize },
  })
  return data
}

export async function getContract(line, id) {
  const { data } = await client.get(`${resource(line)}/${id}/`)
  return data
}

export async function createContract(line, form, file) {
  const { data } = await client.post(`${resource(line)}/`, buildContractFormData(form, file))
  return data
}

export async function updateContract(line, id, payload) {
  const { data } = await client.put(`${resource(line)}/${id}/`, payload)
  return data
}

export async function deleteContract(line, id) {
  await client.delete(`${resource(line)}/${id}/`)
}

// CT-23 / CT-27 / CT-28：一次请求建 N 条（一个站点的 1 条），共享同一个附件；
// 成功返回 {message, created_ids, count}，失败返回 {error, errors:[{project_id, detail}]}。
export async function batchCreateContracts(line, projectIds, form, file) {
  const { data } = await client.post(
    `${resource(line)}/batch-create/`,
    buildContractBatchFormData(projectIds, form, file),
  )
  return data
}

// CT-29 ~ CT-32：按编号批量改，data 增量；成功返回更新后的记录数组（按 id 升序）。
export async function batchUpdateContracts(line, payload) {
  const { data } = await client.put(`${resource(line)}/batch-update/`, payload)
  return data
}

// CT-20：改站点且合同下有结算时，后端返回 400 确认消息；
// 命中时返回该消息供前端弹确认，否则返回空串。
export function settlementConfirmMessage(error) {
  const axiosBody = error && error.response ? error.response.data : null
  const body = axiosBody ?? (error && typeof error === 'object' ? error.data : null)
  if (body && typeof body.error === 'string' && SETTLEMENT_CONFIRM_PATTERN.test(body.error)) {
    return body.error
  }
  return ''
}
