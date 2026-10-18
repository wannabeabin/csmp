import { defineStore } from 'pinia'
import { login, logout, getUserInfo } from '@/api'

export const useUserStore = defineStore('user', {
  state: () => ({
    token: localStorage.getItem('token') || '',
    userInfo: JSON.parse(localStorage.getItem('userInfo') || 'null'),
    permissions: JSON.parse(localStorage.getItem('permissions') || '{}'),
  }),

  getters: {
    isLoggedIn: (state) => !!state.token,
    hasPerm: (state) => (perm) => {
      if (state.userInfo?.is_superuser) return true
      return !!state.permissions[perm]
    },
  },

  actions: {
    async login(credentials) {
      const res = await login(credentials)
      this.token = res.token
      this.userInfo = res.user
      this.permissions = res.permissions
      localStorage.setItem('token', res.token)
      localStorage.setItem('userInfo', JSON.stringify(res.user))
      localStorage.setItem('permissions', JSON.stringify(res.permissions))
      return res
    },

    /** 只清理本地登录态，不调用后端（令牌已失效时使用） */
    clearAuth() {
      this.token = ''
      this.userInfo = null
      this.permissions = {}
      localStorage.removeItem('token')
      localStorage.removeItem('userInfo')
      localStorage.removeItem('permissions')
    },

    async logout() {
      try {
        await logout()
      } catch (e) {
        // 忽略错误
      }
      this.clearAuth()
    },

    async fetchUserInfo() {
      const res = await getUserInfo()
      this.userInfo = res.user
      this.permissions = res.permissions
      localStorage.setItem('userInfo', JSON.stringify(res.user))
      localStorage.setItem('permissions', JSON.stringify(res.permissions))
      return res
    },
  },
})
