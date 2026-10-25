import axios from 'axios'
import { ElMessage } from 'element-plus'
import router from '@/router'
import { useUserStore } from '@/stores/user'

// 从后端错误响应中提取可读的错误信息（兼容 DRF 字段级错误格式）
const extractBizError = (data) => {
  if (!data) return null
  if (typeof data === 'string') return data
  if (data.error) return data.error
  if (data.detail) return data.detail
  // DRF 字段级错误: { field: [msg] } 或 { non_field_errors: [msg] }
  const entries = Object.entries(data)
  if (entries.length) {
    const [field, value] = entries[0]
    const msg = Array.isArray(value) ? value[0] : value
    return `${field}: ${msg}`
  }
  return null
}

const request = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

// 401 并发去重：多个请求同时失效时只提示一次、只跳转一次
let redirectingToLogin = false

// 请求拦截器
request.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('token')
    if (token) {
      config.headers['Authorization'] = `Token ${token}`
    }
    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

// 响应拦截器
request.interceptors.response.use(
  (response) => {
    return response.data
  },
  (error) => {
    const status = error.response?.status
    const url = error.config?.url || ''
    const bizError = extractBizError(error.response?.data)

    if (status === 401) {
      // 登录接口 401 表示账号或密码错误，不是 token 过期
      if (url.includes('/auth/login/')) {
        ElMessage.error(bizError || '用户名或密码错误')
        return Promise.reject(error)
      }
      // token 失效，清理登录态并跳转到登录
      // 必须走 store.clearAuth()：只删 localStorage 时 Pinia 内存里的
      // token 仍在，isLoggedIn 依旧为 true，路由守卫会把跳回 /login 的
      // 请求再次弹回业务页，形成「已过期却退不出去」的状态
      useUserStore().clearAuth()
      if (!redirectingToLogin) {
        redirectingToLogin = true
        ElMessage.error('登录已过期，请重新登录')
        const redirect = router.currentRoute.value.fullPath
        router
          .replace({ path: '/login', query: redirect && redirect !== '/login' ? { redirect } : {} })
          .finally(() => {
            redirectingToLogin = false
          })
      }
    } else if (status === 403) {
      ElMessage.error(bizError || '没有操作权限')
    } else if (status === 400) {
      ElMessage.error(bizError || '请求参数错误')
    } else if (status === 500) {
      ElMessage.error('服务器错误，请稍后重试')
    } else {
      ElMessage.error(error.message || '网络错误')
    }

    return Promise.reject(error)
  }
)

export default request
