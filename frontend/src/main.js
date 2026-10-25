import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/dist/locale/zh-cn.mjs'
import 'element-plus/dist/index.css'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'

import App from './App.vue'
import router from './router'
import { useUserStore } from '@/stores/user'
import './styles/global.css'

const app = createApp(App)

// 注册所有图标
for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(key, component)
}

const pinia = createPinia()
app.use(pinia)

const bootstrap = async () => {
  // 刷新权限：localStorage 里的矩阵/权限位可能是旧角色留下的，
  // 先拉一次最新 userinfo，路由守卫才能按当前权限放行
  if (localStorage.getItem('token')) {
    const userStore = useUserStore(pinia)
    try {
      await userStore.fetchUserInfo()
    } catch (e) {
      // 401 时清空登录态，继续挂载，由路由守卫跳到登录页
      if (e?.response?.status === 401) {
        userStore.clearAuth()
      }
    }
  }

  app.use(router)
  app.use(ElementPlus, { locale: zhCn })

  app.mount('#app')
}

bootstrap()
