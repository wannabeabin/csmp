import { request } from './client'

// ============================================================
// 认证
// ============================================================
export const login = (data) => request.post('/auth/login/', data)
export const logout = () => request.post('/auth/logout/')
export const getUserInfo = () => request.get('/auth/userinfo/')
export const updateUserInfo = (data) => request.put('/auth/userinfo/', data)

// ============================================================
// 密码重置
// ============================================================
export const submitPasswordResetRequest = (data) =>
  request.post('/password-reset/request/', data)

export const getPasswordResetList = (params) =>
  request.get('/password-reset/list/', { params })

export const handlePasswordReset = (id, data) =>
  request.post(`/password-reset/${id}/handle/`, data)
