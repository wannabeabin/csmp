<template>
  <el-container class="layout-container">
    <!-- 侧边栏 -->
    <el-aside :width="isCollapse ? '64px' : '220px'" class="sidebar">
      <div class="logo">
        <el-icon size="24" color="#fff"><Lightning /></el-icon>
        <span v-if="!isCollapse" class="logo-text">充电桩管理系统</span>
      </div>
      <el-menu
        :default-active="activeMenu"
        :collapse="isCollapse"
        :collapse-transition="false"
        background-color="#001529"
        text-color="#b7c0cc"
        active-text-color="var(--el-color-primary)"
        router
      >
        <template v-for="item in menuList" :key="item.path">
          <el-menu-item :index="item.path" v-if="hasPerm(item.perm)">
            <el-icon><component :is="item.icon" /></el-icon>
            <template #title>{{ item.title }}</template>
          </el-menu-item>
        </template>
      </el-menu>
    </el-aside>

    <!-- 主区域 -->
    <el-container>
      <!-- 顶部 -->
      <el-header class="header">
        <div class="header-left">
          <el-icon class="collapse-btn" @click="isCollapse = !isCollapse">
            <component :is="isCollapse ? 'Expand' : 'Fold'" />
          </el-icon>
          <el-breadcrumb separator="/">
            <el-breadcrumb-item :to="{ path: '/dashboard' }">首页</el-breadcrumb-item>
            <el-breadcrumb-item v-if="currentPageTitle">{{ currentPageTitle }}</el-breadcrumb-item>
          </el-breadcrumb>
        </div>
        <div class="header-right">
          <el-dropdown @command="handleCommand">
            <span class="user-info">
              <el-avatar :size="32" style="background: var(--el-color-primary)">
                {{ userStore.userInfo?.real_name?.charAt(0) || userStore.userInfo?.username?.charAt(0) }}
              </el-avatar>
              <span class="username">{{ userStore.userInfo?.real_name || userStore.userInfo?.username }}</span>
              <el-icon><ArrowDown /></el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="profile">
                  <el-icon><Setting /></el-icon>个人设置
                </el-dropdown-item>
                <el-dropdown-item command="logout" divided>
                  <el-icon><SwitchButton /></el-icon>退出登录
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>

      <!-- 内容区 -->
      <el-main class="main-content">
        <router-view v-slot="{ Component }">
          <transition name="fade" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { ElMessageBox, ElMessage } from 'element-plus'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const isCollapse = ref(false)

// 窄屏自动收起侧边栏，避免遮挡内容区
const handleResize = () => {
  if (window.innerWidth <= 768) {
    isCollapse.value = true
  }
}

onMounted(() => {
  handleResize()
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
})

const activeMenu = computed(() => route.path)

const currentPageTitle = computed(() => route.meta?.title || '')

// 菜单配置
const menuList = [
  { path: '/dashboard', title: '首页看板', icon: 'DataAnalysis', perm: 'can_view_dashboard' },
  { path: '/car-projects', title: '汽车项目', icon: 'Location', perm: 'can_view_car_projects' },
  { path: '/bike-projects', title: '单车项目', icon: 'MapLocation', perm: 'can_view_bike_projects' },
  { path: '/car-contracts', title: '汽车合同', icon: 'Van', perm: 'can_view_car_contracts' },
  { path: '/bike-contracts', title: '单车合同', icon: 'Bicycle', perm: 'can_view_bike_contracts' },
  { path: '/car-project-files', title: '汽车项目文件', icon: 'Folder', perm: 'can_view_car_project_files' },
  { path: '/bike-project-files', title: '单车项目文件', icon: 'FolderOpened', perm: 'can_view_bike_project_files' },
  { path: '/car-settlements', title: '汽车结算', icon: 'Money', perm: 'can_view_car_settlements' },
  { path: '/bike-settlements', title: '单车结算', icon: 'Wallet', perm: 'can_view_bike_settlements' },
  { path: '/car-investments', title: '汽车投入', icon: 'Coin', perm: 'can_view_investments' },
  { path: '/bike-investments', title: '单车投入', icon: 'CreditCard', perm: 'can_view_investments' },
  { path: '/misc', title: '杂项备查', icon: 'Files', perm: 'can_view_misc' },
  { path: '/business-partners', title: '往来单位', icon: 'OfficeBuilding', perm: 'can_view_business_partners' },
  { path: '/business-types', title: '类型字典', icon: 'PriceTag', perm: 'can_view_settings' },
  { path: '/payback', title: '回本预测', icon: 'TrendCharts', perm: 'can_view_payback' },
  { path: '/roles', title: '角色管理', icon: 'Avatar', perm: 'can_manage_users' },
  { path: '/users', title: '用户管理', icon: 'User', perm: 'can_manage_users' },
  { path: '/logs', title: '操作日志', icon: 'List', perm: 'can_view_logs' },
]

const hasPerm = (perm) => userStore.hasPerm(perm)

const handleCommand = async (command) => {
  if (command === 'profile') {
    router.push('/profile')
  } else if (command === 'logout') {
    try {
      await ElMessageBox.confirm('确定要退出登录吗？', '提示', {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        type: 'warning',
      })
      await userStore.logout()
      ElMessage.success('已退出登录')
      router.push('/login')
    } catch (e) {
      // 取消
    }
  }
}
</script>

<style scoped>
.layout-container {
  height: 100vh;
}

.sidebar {
  background: #001529;
  transition: width 0.2s;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.logo {
  height: 60px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: #fff;
  font-size: 16px;
  font-weight: 600;
  border-bottom: 1px solid #1f2d3d;
}

.logo-text {
  white-space: nowrap;
}

:deep(.el-menu) {
  border-right: none;
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
  --el-menu-item-height: 36px;
}

.header {
  background: #fff;
  border-bottom: 1px solid var(--el-border-color-light);
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0 20px;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 16px;
}

.collapse-btn {
  font-size: 20px;
  cursor: pointer;
  color: var(--el-text-color-regular);
}

.collapse-btn:hover {
  color: var(--el-color-primary);
}

.header-right {
  display: flex;
  align-items: center;
}

.user-info {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  color: var(--el-text-color-regular);
}

.username {
  font-size: 14px;
}

.main-content {
  padding: 20px;
  background: var(--el-bg-color-page);
  overflow-y: auto;
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.2s;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}

/* 小屏：收紧内边距，隐藏用户名文字只留头像 */
@media (max-width: 768px) {
  .header {
    padding: 0 12px;
  }

  .main-content {
    padding: 12px;
  }

  .username {
    display: none;
  }
}
</style>
