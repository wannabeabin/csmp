import { defineStore } from 'pinia'
import { login, logout, getUserInfo } from '@/api'

export const useUserStore = defineStore('user', {
  state: () => ({
    token: localStorage.getItem('token') || '',
    userInfo: JSON.parse(localStorage.getItem('userInfo') || 'null'),
    permissions: JSON.parse(localStorage.getItem('permissions') || '{}'),
    matrix: JSON.parse(localStorage.getItem('matrix') || '{}'),
  }),

  getters: {
    isLoggedIn: (state) => !!state.token,
    hasPerm: (state) => (perm) => {
      if (state.userInfo?.is_superuser) return true
      return !!state.permissions[perm]
    },
    /**
     * 模块化权限判断：优先读权限矩阵 `<module>.<action>`，
     * 矩阵中没有该键时回退到旧版布尔权限位
     */
    hasModulePerm: (state) => (module, action) => {
      if (state.userInfo?.is_superuser) return true
      const matrix = state.matrix || {}
      const key = `${module}.${action}`
      if (Object.prototype.hasOwnProperty.call(matrix, key)) {
        return matrix[key] !== 'none'
      }
      let legacyKey = ''
      if (action === 'view') legacyKey = `can_view_${module}`
      else if (['create', 'update', 'delete'].includes(action)) legacyKey = `can_edit_${module}`
      else if (action === 'import') legacyKey = 'can_import'
      else if (action === 'export') legacyKey = 'can_export'
      return legacyKey ? !!state.permissions[legacyKey] : false
    },
  },

  actions: {
    async login(credentials) {
      const res = await login(credentials)
      this.token = res.token
      this.userInfo = res.user
      this.permissions = res.permissions
      this.matrix = res.matrix || {}
      localStorage.setItem('token', res.token)
      localStorage.setItem('userInfo', JSON.stringify(res.user))
      localStorage.setItem('permissions', JSON.stringify(res.permissions))
      localStorage.setItem('matrix', JSON.stringify(this.matrix))
      return res
    },

    /** 只清理本地登录态，不调用后端（令牌已失效时使用） */
    clearAuth() {
      this.token = ''
      this.userInfo = null
      this.permissions = {}
      this.matrix = {}
      localStorage.removeItem('token')
      localStorage.removeItem('userInfo')
      localStorage.removeItem('permissions')
      localStorage.removeItem('matrix')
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
      this.matrix = res.matrix || {}
      localStorage.setItem('userInfo', JSON.stringify(res.user))
      localStorage.setItem('permissions', JSON.stringify(res.permissions))
      localStorage.setItem('matrix', JSON.stringify(this.matrix))
      return res
    },
  },
})
