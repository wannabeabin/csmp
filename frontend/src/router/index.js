import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/login/index.vue'),
    meta: { title: '登录', requiresAuth: false },
  },
  {
    path: '/',
    component: () => import('@/layout/index.vue'),
    redirect: '/dashboard',
    meta: { requiresAuth: true },
    children: [
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: () => import('@/views/dashboard/index.vue'),
        meta: { title: '首页看板', icon: 'DataAnalysis', perm: 'can_view_dashboard' },
      },
      {
        path: 'car-projects',
        name: 'CarProjects',
        component: () => import('@/views/projects/car.vue'),
        meta: { title: '汽车项目', icon: 'Location', perm: 'can_view_car_projects' },
      },
      {
        path: 'bike-projects',
        name: 'BikeProjects',
        component: () => import('@/views/projects/bike.vue'),
        meta: { title: '单车项目', icon: 'MapLocation', perm: 'can_view_bike_projects' },
      },
      {
        path: 'car-contracts',
        name: 'CarContracts',
        component: () => import('@/views/contracts/car.vue'),
        meta: { title: '汽车合同', icon: 'Van', perm: 'can_view_car_contracts' },
      },
      {
        path: 'bike-contracts',
        name: 'BikeContracts',
        component: () => import('@/views/contracts/bike.vue'),
        meta: { title: '单车合同', icon: 'Bicycle', perm: 'can_view_bike_contracts' },
      },
      {
        path: 'car-project-files',
        name: 'CarProjectFiles',
        component: () => import('@/views/project-files/car.vue'),
        meta: { title: '汽车项目文件', icon: 'Folder', perm: 'can_view_car_project_files' },
      },
      {
        path: 'bike-project-files',
        name: 'BikeProjectFiles',
        component: () => import('@/views/project-files/bike.vue'),
        meta: { title: '单车项目文件', icon: 'FolderOpened', perm: 'can_view_bike_project_files' },
      },
      {
        path: 'car-settlements',
        name: 'CarSettlements',
        component: () => import('@/views/settlements/car.vue'),
        meta: { title: '汽车结算', icon: 'Money', perm: 'can_view_car_settlements' },
      },
      {
        path: 'bike-settlements',
        name: 'BikeSettlements',
        component: () => import('@/views/settlements/bike.vue'),
        meta: { title: '单车结算', icon: 'Wallet', perm: 'can_view_bike_settlements' },
      },
      {
        path: 'car-investments',
        name: 'CarInvestments',
        component: () => import('@/views/investments/car.vue'),
        meta: { title: '汽车投入', icon: 'Coin', perm: 'can_view_investments' },
      },
      {
        path: 'bike-investments',
        name: 'BikeInvestments',
        component: () => import('@/views/investments/bike.vue'),
        meta: { title: '单车投入', icon: 'CreditCard', perm: 'can_view_investments' },
      },
      {
        path: 'misc',
        name: 'MiscRecords',
        component: () => import('@/views/misc/index.vue'),
        meta: { title: '杂项备查', icon: 'Files', perm: 'can_view_misc' },
      },
      {
        path: 'business-partners',
        name: 'BusinessPartners',
        component: () => import('@/views/business-partners/index.vue'),
        meta: { title: '往来单位', icon: 'OfficeBuilding', perm: 'can_view_business_partners' },
      },
      {
        path: 'business-types',
        name: 'BusinessTypes',
        component: () => import('@/views/settings/business-types.vue'),
        meta: { title: '类型字典', icon: 'PriceTag', perm: 'can_view_settings' },
      },
      {
        path: 'payback',
        name: 'Payback',
        component: () => import('@/views/payback/index.vue'),
        meta: { title: '回本预测', icon: 'TrendCharts', perm: 'can_view_payback' },
      },
      {
        path: 'roles',
        name: 'Roles',
        component: () => import('@/views/roles/index.vue'),
        meta: { title: '角色管理', icon: 'Avatar', perm: 'can_manage_users' },
      },
      {
        path: 'users',
        name: 'Users',
        component: () => import('@/views/users/index.vue'),
        meta: { title: '用户管理', icon: 'User', perm: 'can_manage_users' },
      },
      {
        path: 'logs',
        name: 'Logs',
        component: () => import('@/views/logs/index.vue'),
        meta: { title: '操作日志', icon: 'List', perm: 'can_view_logs' },
      },
      {
        path: 'profile',
        name: 'Profile',
        component: () => import('@/views/profile/index.vue'),
        meta: { title: '个人设置', hidden: true },
      },
    ],
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

// 找到当前用户第一个有权访问的页面，作为无权限时的落地页
const firstAllowedPath = (userStore) => {
  const children = routes.find((r) => r.path === '/')?.children || []
  const hit = children.find((child) => {
    if (child.meta?.hidden) return false
    const perm = child.meta?.perm
    return !perm || userStore.hasPerm(perm)
  })
  return hit ? `/${hit.path}` : ''
}

// 路由守卫
router.beforeEach((to, from, next) => {
  const userStore = useUserStore()

  // 设置页面标题
  if (to.meta?.title) {
    document.title = `${to.meta.title} - 充电桩合同管理系统`
  }

  // 不需要登录的页面
  if (to.meta?.requiresAuth === false) {
    if (to.path === '/login' && userStore.isLoggedIn) {
      next('/')
    } else {
      next()
    }
    return
  }

  // 需要登录的页面
  if (!userStore.isLoggedIn) {
    next({ path: '/login', query: { redirect: to.fullPath } })
    return
  }

  // 权限检查
  if (to.meta?.perm && !userStore.hasPerm(to.meta.perm)) {
    // 不能无条件跳 '/'：'/' 会重定向到 /dashboard，若该用户没有看板权限，
    // 就会形成 '/' → '/dashboard' → '/' 的无限重定向，页面直接白屏。
    const fallback = firstAllowedPath(userStore)
    next(fallback && fallback !== to.path ? fallback : '/profile')
    return
  }

  next()
})

export default router
