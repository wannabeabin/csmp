import { createRouter, createWebHistory } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

const routes = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/login/index.vue'),
    meta: { title: '登录' },
  },
  {
    path: '/change-password',
    name: 'change-password',
    component: () => import('@/views/change-password/index.vue'),
    meta: { title: '修改密码' },
  },
  {
    path: '/',
    component: () => import('@/layout/index.vue'),
    redirect: '/car-projects',
    children: [
      {
        path: 'car-projects',
        name: 'car-projects',
        component: () => import('@/views/projects/car.vue'),
        meta: { title: '汽车项目', group: '项目管理' },
      },
      {
        path: 'bike-projects',
        name: 'bike-projects',
        component: () => import('@/views/projects/bike.vue'),
        meta: { title: '单车项目', group: '项目管理' },
      },
      {
        path: 'car-contracts',
        name: 'car-contracts',
        component: () => import('@/views/contracts/car.vue'),
        meta: { title: '汽车合同', group: '合同管理' },
      },
      {
        path: 'bike-contracts',
        name: 'bike-contracts',
        component: () => import('@/views/contracts/bike.vue'),
        meta: { title: '单车合同', group: '合同管理' },
      },
      {
        path: 'car-settlements',
        name: 'car-settlements',
        component: () => import('@/views/settlements/car.vue'),
        meta: { title: '汽车结算', group: '结算与投入' },
      },
      {
        path: 'bike-settlements',
        name: 'bike-settlements',
        component: () => import('@/views/settlements/bike.vue'),
        meta: { title: '单车结算', group: '结算与投入' },
      },
      {
        path: 'car-investments',
        name: 'car-investments',
        component: () => import('@/views/investments/car.vue'),
        meta: { title: '汽车投入', group: '结算与投入' },
      },
      {
        path: 'bike-investments',
        name: 'bike-investments',
        component: () => import('@/views/investments/bike.vue'),
        meta: { title: '单车投入', group: '结算与投入' },
      },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/car-projects' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

export function safeRedirect(value) {
  return typeof value === 'string' && value.startsWith('/') && !value.startsWith('//')
    ? value
    : '/car-projects'
}

router.beforeEach(async (to) => {
  const auth = useAuthStore()

  if (to.name === 'login' && !auth.isAuthenticated) return true
  if (!auth.isAuthenticated) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  if (!auth.initialized) {
    try {
      await auth.fetchUser()
    } catch {
      if (to.name === 'login') return true
      return { name: 'login', query: { redirect: to.fullPath, reason: 'expired' } }
    }
  }

  if (auth.mustChangePassword && to.name !== 'change-password') {
    return { name: 'change-password' }
  }
  if (to.name === 'login') {
    return auth.mustChangePassword
      ? { name: 'change-password' }
      : safeRedirect(to.query.redirect)
  }
  return true
})

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} · CSMP` : 'CSMP 站点经营台账'
})

export default router
