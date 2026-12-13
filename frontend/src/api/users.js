import client from './client'
import { buildCreateUserPayload, buildUpdateUserPayload, buildUserParams } from '@/utils/user-params'

const RESOURCE = '/users'

// AC-10：列表与详情仅超管；非超管后端 403，前端由路由守卫先拦。
export async function getUsers(filters) {
  const { data } = await client.get(`${RESOURCE}/`, { params: buildUserParams(filters) })
  return data
}

export async function getUser(id) {
  const { data } = await client.get(`${RESOURCE}/${id}/`)
  return data
}

export async function createUser(form) {
  const { data } = await client.post(`${RESOURCE}/`, buildCreateUserPayload(form))
  return data
}

// AC-08：用户只接受 PUT（没有 PATCH，出现即 405），PUT 必须提交五个可写字段。
export async function updateUser(id, form) {
  const { data } = await client.put(`${RESOURCE}/${id}/`, buildUpdateUserPayload(form))
  return data
}

// AC-09：不提供删除，停用/启用都走 updateUser 的 is_active。
export async function setUserActive(id, form, isActive) {
  return updateUser(id, { ...form, is_active: isActive })
}
