import axios from 'axios'
import { ElMessage } from 'element-plus'
import router from '@/router'

const request = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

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
    const bizError = error.response?.data?.error

    if (status === 401) {
      // 登录接口 401 表示账号或密码错误，不是 token 过期
      if (url.includes('/auth/login/')) {
        ElMessage.error(bizError || '用户名或密码错误')
        return Promise.reject(error)
      }
      // token 失效，跳转到登录
      localStorage.removeItem('token')
      localStorage.removeItem('userInfo')
      localStorage.removeItem('permissions')
      ElMessage.error('登录已过期，请重新登录')
      router.push('/login')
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
