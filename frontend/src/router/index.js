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
        path: 'documents',
        name: 'Documents',
        component: () => import('@/views/documents/index.vue'),
        meta: { title: '项目文件', icon: 'Folder', perm: 'can_view_documents' },
      },
      {
        path: 'misc',
        name: 'Misc',
        component: () => import('@/views/misc/index.vue'),
        meta: { title: '杂项备查', icon: 'Collection', perm: 'can_view_misc' },
      },
      {
        path: 'payback',
        name: 'Payback',
        component: () => import('@/views/payback/index.vue'),
        meta: { title: '回本预测', icon: 'TrendCharts', perm: 'can_view_payback' },
      },
      {
        path: 'users',
        name: 'Users',
        component: () => import('@/views/users/index.vue'),
        meta: { title: '用户管理', icon: 'User', perm: 'can_manage_users' },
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
    // 没有权限，跳转到首页
    next('/')
    return
  }

  next()
})

export default router
