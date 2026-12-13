import client from './client'
import { buildAttachmentFormData } from './attachments'
import { buildMiscRecordParams, buildMiscRecordPayload } from '@/utils/misc-record-params'

const RESOURCE = '/misc-records'

export async function getMiscRecords(filters) {
  const { data } = await client.get(`${RESOURCE}/`, {
    params: buildMiscRecordParams(filters),
  })
  return data
}

export async function getMiscRecord(id) {
  const { data } = await client.get(`${RESOURCE}/${id}/`)
  return data
}

// MS-06 / CS-15a：新增必须 multipart 且带 file；四件套由服务端生成（AP-16）。
export async function createMiscRecord(form, file) {
  const { data } = await client.post(
    `${RESOURCE}/`,
    buildAttachmentFormData(buildMiscRecordPayload(form), file),
  )
  return data
}

export async function updateMiscRecord(id, payload) {
  const { data } = await client.put(`${RESOURCE}/${id}/`, payload)
  return data
}

export async function deleteMiscRecord(id) {
  await client.delete(`${RESOURCE}/${id}/`)
}
