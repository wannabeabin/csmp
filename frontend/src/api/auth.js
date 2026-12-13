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
