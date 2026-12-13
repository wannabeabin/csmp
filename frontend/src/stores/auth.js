import { defineStore } from 'pinia'

import {
  changePassword as changePasswordRequest,
  getUserInfo,
  login as loginRequest,
  logout as logoutRequest,
  updateUserInfo,
} from '@/api/auth'

function readStoredUser() {
  try {
    return JSON.parse(localStorage.getItem('csmp_user') || 'null')
  } catch {
    return null
  }
}

export const useAuthStore = defineStore('auth', {
  state: () => {
    const token = localStorage.getItem('csmp_token') || ''
    return {
      token,
      user: token ? readStoredUser() : null,
      mustChangePassword: token ? localStorage.getItem('csmp_mcp') === 'true' : false,
      initialized: false,
    }
  },
  getters: {
    isAuthenticated: (state) => Boolean(state.token),
    isSuperuser: (state) => Boolean(state.user?.is_superuser),
    displayName: (state) => state.user?.real_name || state.user?.username || '用户',
  },
  actions: {
    setSession({ token, user, must_change_password: mustChangePassword }) {
      this.token = token
      this.user = user
      this.mustChangePassword = Boolean(mustChangePassword)
      this.initialized = true
      localStorage.setItem('csmp_token', token)
      localStorage.setItem('csmp_user', JSON.stringify(user))
      localStorage.setItem('csmp_mcp', String(this.mustChangePassword))
    },
    setMustChangePassword(value) {
      this.mustChangePassword = Boolean(value)
      localStorage.setItem('csmp_mcp', String(this.mustChangePassword))
    },
    clearSession() {
      this.token = ''
      this.user = null
      this.mustChangePassword = false
      this.initialized = false
      localStorage.removeItem('csmp_token')
      localStorage.removeItem('csmp_user')
      localStorage.removeItem('csmp_mcp')
    },
    async login(credentials) {
      const data = await loginRequest(credentials)
      this.setSession(data)
      return data
    },
    async fetchUser() {
      const data = await getUserInfo()
      this.user = data.user
      this.mustChangePassword = Boolean(data.must_change_password)
      this.initialized = true
      localStorage.setItem('csmp_user', JSON.stringify(data.user))
      localStorage.setItem('csmp_mcp', String(this.mustChangePassword))
      return data
    },
    async logout() {
      try {
        await logoutRequest()
      } finally {
        this.clearSession()
      }
    },
    async changePassword(payload) {
      const data = await changePasswordRequest(payload)
      this.clearSession()
      return data
    },
    // 个人设置：只改 real_name 与 email。
    // PUT 的响应可能带回改前快照（F-62），保存后再取一次 userinfo，确保展示名与档案一致。
    async updateProfile(payload) {
      await updateUserInfo(payload)
      const data = await getUserInfo()
      if (data?.user) {
        this.user = data.user
        localStorage.setItem('csmp_user', JSON.stringify(data.user))
      }
      return data
    },
  },
})
