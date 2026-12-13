import axios from 'axios'

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')

const client = axios.create({
  baseURL: API_BASE_URL,
  timeout: 20000,
  headers: {
    Accept: 'application/json',
  },
})

let unauthorizedHandler = null
let pendingPasswordHandler = null

export function configureApiHandlers({ onUnauthorized, onMustChangePassword }) {
  unauthorizedHandler = onUnauthorized
  pendingPasswordHandler = onMustChangePassword
}

export function handleApiAuthError(status, data, { isLogin = false } = {}) {
  if (status === 401 && !isLogin) {
    unauthorizedHandler?.()
  }
  if (status === 403 && data?.error === '请先修改初始密码') {
    pendingPasswordHandler?.()
  }
}

client.interceptors.request.use((config) => {
  const token = localStorage.getItem('csmp_token')
  if (token) {
    config.headers.Authorization = `Token ${token}`
  }
  return config
})

client.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status
    const data = error.response?.data
    const isLogin = error.config?.url?.includes('/auth/login/')
    handleApiAuthError(status, data, { isLogin })
    return Promise.reject(error)
  },
)

export default client
