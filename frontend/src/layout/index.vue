<script setup>
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowDown,
  Bicycle,
  Document,
  Expand,
  Fold,
  SwitchButton,
  Tickets,
  Van,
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
}
</script>

<template>
  <el-container class="app-shell">
    <el-aside class="app-sidebar" :width="collapsed ? '72px' : '232px'">
      <div class="sidebar-brand" :class="{ collapsed }">
        <span class="brand-mark small">C</span>
        <div v-if="!collapsed"><strong>CSMP</strong><span>站点经营台账</span></div>
      </div>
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
      </el-menu>
      <div v-if="!collapsed" class="sidebar-context">
        <span class="context-dot" />
        <div><strong>项目主数据</strong><p>统一维护小区经营档案</p></div>
      </div>
      <div class="sidebar-version">{{ collapsed ? 'V1' : 'CSMP · FE02a' }}</div>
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
