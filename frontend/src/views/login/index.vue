<script setup>
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Lock, User } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'

import { safeRedirect } from '@/router'
import { useAuthStore } from '@/stores/auth'
import { getErrorMessage } from '@/utils/errors'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const formRef = ref()
const loading = ref(false)
const errorMessage = ref('')
const form = reactive({ username: '', password: '' })
const sessionNotice = computed(() =>
  route.query.reason === 'expired' ? '登录状态已失效，请重新登录。' : '',
)
const rules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

async function submit() {
  if (loading.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  loading.value = true
  errorMessage.value = ''
  try {
    const result = await auth.login({ username: form.username.trim(), password: form.password })
    form.password = ''
    if (result.must_change_password) {
      ElMessage.warning('首次登录或密码已重置，请先修改密码')
      await router.replace({ name: 'change-password' })
    } else {
      ElMessage.success('登录成功')
      await router.replace(safeRedirect(route.query.redirect))
    }
  } catch (error) {
    errorMessage.value = getErrorMessage(error, '登录失败，请稍后重试')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <main class="auth-page">
    <section class="auth-brand">
      <div class="brand-mark" aria-hidden="true">C</div>
      <p class="auth-eyebrow">CHARGING STATION MANAGEMENT</p>
      <h1>让每一处站点，<br />都有清晰的经营档案。</h1>
      <p class="auth-brand-copy">
        汽车与两轮车充电桩站点经营关系台账，<br />以站点为主线，统一管理项目全生命周期。
      </p>
      <div class="auth-feature-row">
        <span>项目台账</span><i />
        <span>双线管理</span><i />
        <span>全程留痕</span>
      </div>
    </section>

    <section class="auth-panel">
      <div class="auth-card">
        <div class="auth-card-heading">
          <span class="auth-card-kicker">欢迎回来</span>
          <h2>登录 CSMP</h2>
          <p>使用您的系统账号继续</p>
        </div>
        <el-alert v-if="sessionNotice" :title="sessionNotice" type="warning" :closable="false" />
        <el-alert v-if="errorMessage" :title="errorMessage" type="error" :closable="false" show-icon />
        <el-form
          ref="formRef"
          :model="form"
          :rules="rules"
          label-position="top"
          size="large"
          @keyup.enter="submit"
        >
          <el-form-item label="用户名" prop="username">
            <el-input
              v-model="form.username"
              :prefix-icon="User"
              autocomplete="username"
              placeholder="请输入用户名"
              maxlength="150"
              autofocus
            />
          </el-form-item>
          <el-form-item label="密码" prop="password">
            <el-input
              v-model="form.password"
              :prefix-icon="Lock"
              type="password"
              autocomplete="current-password"
              placeholder="请输入密码"
              show-password
            />
          </el-form-item>
          <el-button class="auth-submit" type="primary" :loading="loading" @click="submit">
            {{ loading ? '正在登录…' : '登 录' }}
          </el-button>
        </el-form>
        <div class="auth-links">
          <!-- AC-11：忘记密码走密码重置申请，不需要登录，也不暴露账号是否存在 -->
          <router-link class="auth-link" :to="{ name: 'password-reset-request' }">忘记密码？</router-link>
        </div>
        <p class="auth-security">登录即表示您同意仅在授权范围内使用本系统</p>
      </div>
      <footer class="auth-footer">CSMP · 站点经营关系台账</footer>
    </section>
  </main>
</template>
