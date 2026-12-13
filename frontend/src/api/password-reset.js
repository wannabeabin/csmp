import client from './client'
import {
  buildHandlePayload,
  buildResetListParams,
  buildResetRequestPayload,
} from '@/utils/password-reset-params'

// AC-11：匿名提交；成功文案固定「申请已提交」，不暴露账号是否存在。
export async function submitPasswordReset(form) {
  const { data } = await client.post('/password-reset/request/', buildResetRequestPayload(form))
  return data
}

// AC-10：列表与详情仅超管。
export async function getPasswordResetRequests(filters) {
  const { data } = await client.get('/password-reset/list/', {
    params: buildResetListParams(filters),
  })
  return data
}

export async function getPasswordResetRequest(id) {
  const { data } = await client.get(`/password-reset/${id}/`)
  return data
}

// AC-13 / AC-14：action = approve / reject；只能处理 pending。
export async function handlePasswordResetRequest(id, action, remark = '') {
  const { data } = await client.post(`/password-reset/${id}/handle/`, buildHandlePayload(action, remark))
  return data
}
