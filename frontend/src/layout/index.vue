<script setup>
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowDown,
  Bell,
  Bicycle,
  Coin,
  Collection,
  Document,
  Expand,
  Files,
  Fold,
  Key,
  Money,
  OfficeBuilding,
  PriceTag,
  Setting,
  SwitchButton,
  Tickets,
  User,
  Van,
  Wallet,
} from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'

import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const collapsed = ref(window.innerWidth < 960)
const pageTitle = computed(() => route.meta.title || '项目台账')
const groupTitle = computed(() => route.meta.group || '项目管理')
const avatarText = computed(() => auth.displayName.slice(0, 1).toUpperCase())

async function logout() {
  try {
    await auth.logout()
  } catch {
    ElMessage.warning('服务端登出未完成，本地登录态已清除')
  } finally {
    auth.clearSession()
    await router.replace({ name: 'login' })
  }
}

function handleCommand(command) {
  if (command === 'logout') void logout()
  if (command === 'profile') void router.push({ name: 'profile' })
}
</script>

<template>
  <el-container class="app-shell">
    <el-aside class="app-sidebar" :width="collapsed ? '72px' : '232px'">
      <div class="sidebar-brand" :class="{ collapsed }">
        <span class="brand-mark small">C</span>
        <div v-if="!collapsed"><strong>CSMP</strong><span>站点经营台账</span></div>
      </div>
      <nav class="sidebar-nav">
        <div v-if="!collapsed" class="sidebar-section-label">项目管理</div>
        <el-menu
          class="sidebar-menu"
          :default-active="route.path"
          :collapse="collapsed"
          :collapse-transition="false"
          router
        >
          <el-menu-item index="/car-projects">
            <el-icon><Van /></el-icon>
            <template #title>汽车项目</template>
          </el-menu-item>
          <el-menu-item index="/bike-projects">
            <el-icon><Bicycle /></el-icon>
            <template #title>单车项目</template>
          </el-menu-item>
          <el-menu-item index="/car-contracts">
            <el-icon><Document /></el-icon>
            <template #title>汽车合同</template>
          </el-menu-item>
          <el-menu-item index="/bike-contracts">
            <el-icon><Tickets /></el-icon>
            <template #title>单车合同</template>
          </el-menu-item>
          <el-menu-item index="/warnings">
            <el-icon><Bell /></el-icon>
            <template #title>到期预警</template>
          </el-menu-item>
        </el-menu>

        <div v-if="!collapsed" class="sidebar-section-label">结算与投入</div>
        <el-menu
          class="sidebar-menu"
          :default-active="route.path"
          :collapse="collapsed"
          :collapse-transition="false"
          router
        >
          <el-menu-item index="/car-settlements">
            <el-icon><Money /></el-icon>
            <template #title>汽车结算</template>
          </el-menu-item>
          <el-menu-item index="/bike-settlements">
            <el-icon><Coin /></el-icon>
            <template #title>单车结算</template>
          </el-menu-item>
          <el-menu-item index="/car-investments">
            <el-icon><Wallet /></el-icon>
            <template #title>汽车投入</template>
          </el-menu-item>
          <el-menu-item index="/bike-investments">
            <el-icon><Coin /></el-icon>
            <template #title>单车投入</template>
          </el-menu-item>
        </el-menu>

        <div v-if="!collapsed" class="sidebar-section-label">档案与资料</div>
        <el-menu
          class="sidebar-menu"
          :default-active="route.path"
          :collapse="collapsed"
          :collapse-transition="false"
          router
        >
          <el-menu-item index="/car-project-files">
            <el-icon><Files /></el-icon>
            <template #title>汽车项目文件</template>
          </el-menu-item>
          <el-menu-item index="/bike-project-files">
            <el-icon><Files /></el-icon>
            <template #title>单车项目文件</template>
          </el-menu-item>
          <el-menu-item index="/misc-records">
            <el-icon><Collection /></el-icon>
            <template #title>杂项备查</template>
          </el-menu-item>
        </el-menu>

        <div v-if="!collapsed" class="sidebar-section-label">基础设置</div>
        <el-menu
          class="sidebar-menu"
          :default-active="route.path"
          :collapse="collapsed"
          :collapse-transition="false"
          router
        >
          <el-menu-item index="/business-partners">
            <el-icon><OfficeBuilding /></el-icon>
            <template #title>往来单位</template>
          </el-menu-item>
          <el-menu-item index="/business-types">
            <el-icon><PriceTag /></el-icon>
            <template #title>类型字典</template>
          </el-menu-item>
        </el-menu>

        <!-- AC-10 / GL-20：用户管理、操作日志、密码重置审批只有超管可见；
             普通用户直接访问由路由守卫拦回首页。 -->
        <template v-if="auth.isSuperuser">
          <div v-if="!collapsed" class="sidebar-section-label">系统管理</div>
          <el-menu
            class="sidebar-menu"
            :default-active="route.path"
            :collapse="collapsed"
            :collapse-transition="false"
            router
          >
            <el-menu-item index="/users">
              <el-icon><User /></el-icon>
              <template #title>用户管理</template>
            </el-menu-item>
            <el-menu-item index="/password-reset/manage">
              <el-icon><Key /></el-icon>
              <template #title>密码重置申请</template>
            </el-menu-item>
            <el-menu-item index="/operation-logs">
              <el-icon><Collection /></el-icon>
              <template #title>操作日志</template>
            </el-menu-item>
          </el-menu>
        </template>
      </nav>
      <div v-if="!collapsed" class="sidebar-context">
        <span class="context-dot" />
        <div><strong>项目主数据</strong><p>统一维护小区经营档案</p></div>
      </div>
      <div class="sidebar-version">{{ collapsed ? 'V1' : 'CSMP · FE03b' }}</div>
    </el-aside>

    <el-container class="app-workspace">
      <el-header class="app-header" height="68px">
        <div class="header-left">
          <button
            class="collapse-button"
            type="button"
            :aria-label="collapsed ? '展开菜单' : '收起菜单'"
            @click="collapsed = !collapsed"
          >
            <el-icon :size="19"><Expand v-if="collapsed" /><Fold v-else /></el-icon>
          </button>
          <div class="header-breadcrumb"><span>{{ groupTitle }}</span><b>/</b><strong>{{ pageTitle }}</strong></div>
        </div>
        <el-dropdown trigger="click" @command="handleCommand">
          <button class="user-trigger" type="button">
            <span class="user-avatar">{{ avatarText }}</span>
            <span class="user-summary"><strong>{{ auth.displayName }}</strong><small>{{ auth.isSuperuser ? '超级管理员' : '普通用户' }}</small></span>
            <el-icon class="user-arrow"><ArrowDown /></el-icon>
          </button>
          <template #dropdown>
            <el-dropdown-menu>
              <div class="dropdown-user"><strong>{{ auth.user?.username }}</strong><span>{{ auth.user?.email || '未设置邮箱' }}</span></div>
              <el-dropdown-item command="profile">
                <el-icon><Setting /></el-icon>个人设置
              </el-dropdown-item>
              <el-dropdown-item command="logout" divided>
                <el-icon><SwitchButton /></el-icon>退出登录
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </el-header>
      <el-main class="app-main">
        <router-view v-slot="{ Component }">
          <transition name="page-fade" mode="out-in"><component :is="Component" /></transition>
        </router-view>
      </el-main>
    </el-container>
  </el-container>
</template>

<style scoped>
/* 两组菜单共用同一个可滚动容器：项目（4 项）+ 结算与投入（4 项），矮屏不挤压脚注 */
.sidebar-nav {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  overflow-y: auto;
}
.sidebar-nav .sidebar-menu {
  flex: 0 0 auto;
}
.sidebar-nav .sidebar-menu.el-menu--collapse {
  padding: 8px 10px;
}
/* 菜单变多后会出现滚动条，深色侧栏里用细的浅色滑块，不让默认白条切开侧栏 */
.sidebar-nav {
  scrollbar-width: thin;
  scrollbar-color: rgb(255 255 255 / 18%) transparent;
}
.sidebar-nav::-webkit-scrollbar {
  width: 6px;
}
.sidebar-nav::-webkit-scrollbar-track {
  background: transparent;
}
.sidebar-nav::-webkit-scrollbar-thumb {
  border-radius: 3px;
  background: rgb(255 255 255 / 18%);
}
</style>
