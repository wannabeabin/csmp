import { createRouter, createWebHistory } from 'vue-router'
import { ElMessage } from 'element-plus'

import { useAuthStore } from '@/stores/auth'
import { routeAccessDecision, SUPERUSER_ONLY_MESSAGE } from '@/utils/access'

const routes = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/login/index.vue'),
    meta: { title: '登录' },
  },
  {
    // AC-11：提交密码重置申请不需要登录，登录页的「忘记密码」直接进这里。
    path: '/password-reset',
    name: 'password-reset-request',
    component: () => import('@/views/password-reset/request.vue'),
    meta: { title: '忘记密码', public: true },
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
      {
        path: 'car-project-files',
        name: 'car-project-files',
        component: () => import('@/views/project-files/car.vue'),
        meta: { title: '汽车项目文件', group: '档案与资料' },
      },
      {
        path: 'bike-project-files',
        name: 'bike-project-files',
        component: () => import('@/views/project-files/bike.vue'),
        meta: { title: '单车项目文件', group: '档案与资料' },
      },
      {
        path: 'misc-records',
        name: 'misc-records',
        component: () => import('@/views/misc-records/index.vue'),
        meta: { title: '杂项备查', group: '档案与资料' },
      },
      {
        path: 'business-partners',
        name: 'business-partners',
        component: () => import('@/views/business-partners/index.vue'),
        meta: { title: '往来单位', group: '基础设置' },
      },
      {
        path: 'business-types',
        name: 'business-types',
        component: () => import('@/views/business-types/index.vue'),
        meta: { title: '类型字典', group: '基础设置' },
      },
      {
        // WN：到期预警对所有登录账号开放，只有超管菜单是例外（GL-20）。
        path: 'warnings',
        name: 'warnings',
        component: () => import('@/views/warnings/index.vue'),
        meta: { title: '到期预警', group: '项目管理' },
      },
      {
        path: 'profile',
        name: 'profile',
        component: () => import('@/views/profile/index.vue'),
        meta: { title: '个人设置', group: '账号' },
      },
      {
        // AC-10：用户管理仅超管；前端只是体验层，后端仍是最终裁决。
        path: 'users',
        name: 'users',
        component: () => import('@/views/users/index.vue'),
        meta: { title: '用户管理', group: '系统管理', superuser: true },
      },
      {
        path: 'password-reset/manage',
        name: 'password-reset-manage',
        component: () => import('@/views/password-reset/index.vue'),
        meta: { title: '密码重置申请', group: '系统管理', superuser: true },
      },
      {
        path: 'operation-logs',
        name: 'operation-logs',
        component: () => import('@/views/operation-logs/index.vue'),
        meta: { title: '操作日志', group: '系统管理', superuser: true },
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

  // AC-11：忘记密码页不登录也能进，已登录也照常进。
  if (to.meta?.public) return true

  if (!auth.isAuthenticated) {
    if (to.name === 'login') return true
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  // 刷新页面后本地只有令牌：先补一次 userinfo，再按真实角色判定。
  if (!auth.initialized) {
    try {
      await auth.fetchUser()
    } catch {
      return { name: 'login', query: { redirect: to.fullPath, reason: 'expired' } }
    }
  }

  const decision = routeAccessDecision(to.meta || {}, {
    name: to.name,
    isAuthenticated: auth.isAuthenticated,
    isSuperuser: auth.isSuperuser,
    mustChangePassword: auth.mustChangePassword,
  })

  if (decision.type === 'allow') return true
  if (decision.type === 'change-password') return { name: 'change-password' }
  if (decision.type === 'home') {
    return auth.mustChangePassword
      ? { name: 'change-password' }
      : safeRedirect(to.query.redirect)
  }
  if (decision.type === 'forbidden') {
    // AC-10 / GL-20：普通用户直接访问超管路由时跳回首页并提示，不显示裸 403。
    ElMessage.warning({ message: SUPERUSER_ONLY_MESSAGE, grouping: true })
    return { name: 'car-projects' }
  }
  return { name: 'login', query: { redirect: to.fullPath } }
})

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} · CSMP` : 'CSMP 站点经营台账'
})

export default router
