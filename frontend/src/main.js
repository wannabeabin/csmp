import { createPinia } from 'pinia'
import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'

import 'element-plus/dist/index.css'
import '@/styles/main.css'

import App from './App.vue'
import { configureApiHandlers } from '@/api/client'
import router from '@/router'
import { useAuthStore } from '@/stores/auth'

const app = createApp(App)
const pinia = createPinia()
app.use(pinia)

const auth = useAuthStore()
configureApiHandlers({
  onUnauthorized: () => {
    auth.clearSession()
    const current = router.currentRoute.value
    if (current.name !== 'login') {
      void router.replace({
        name: 'login',
        query: { redirect: current.fullPath, reason: 'expired' },
      })
    }
  },
  onMustChangePassword: () => {
    auth.setMustChangePassword(true)
    if (router.currentRoute.value.name !== 'change-password') {
      void router.replace({ name: 'change-password' })
    }
  },
})

app.use(router)
app.use(ElementPlus, { locale: zhCn })
app.mount('#app')
