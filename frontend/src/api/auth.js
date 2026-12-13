import client from './client'

export async function login(credentials) {
  const { data } = await client.post('/auth/login/', credentials)
  return data
}

export async function logout() {
  const { data } = await client.post('/auth/logout/')
  return data
}

export async function getUserInfo() {
  const { data } = await client.get('/auth/userinfo/')
  return data
}

export async function changePassword(payload) {
  const { data } = await client.put('/auth/userinfo/', payload)
  return data
}

// AP-07b 例外④：只改资料时 real_name、email 必须完整提交；
// 带三件套时这两个字段不传即不改。两种请求体共用一个端点。
export async function updateUserInfo(payload) {
  const { data } = await client.put('/auth/userinfo/', payload)
  return data
}
