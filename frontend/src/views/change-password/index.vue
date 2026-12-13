<script setup>
import { computed, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Lock } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'

import { useAuthStore } from '@/stores/auth'
import { getErrorMessage } from '@/utils/errors'

const router = useRouter()
const auth = useAuthStore()
const formRef = ref()
const loading = ref(false)
const logoutLoading = ref(false)
const errorMessage = ref('')
const form = reactive({ old_password: '', new_password: '', confirm_password: '' })
const title = computed(() => (auth.mustChangePassword ? '请先修改初始密码' : '修改密码'))
const rules = {
  old_password: [{ required: true, message: '请输入原密码', trigger: 'blur' }],
  new_password: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    {
      validator: (_rule, value, callback) => {
        if (value && value === form.old_password) callback(new Error('新密码不能与原密码相同'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
  confirm_password: [
    { required: true, message: '请再次输入新密码', trigger: 'blur' },
    {
      validator: (_rule, value, callback) => {
        if (value && value !== form.new_password) callback(new Error('两次输入的新密码不一致'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
}

async function submit() {
  if (loading.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  loading.value = true
  errorMessage.value = ''
  try {
    await auth.changePassword({ ...form })
    form.old_password = ''
    form.new_password = ''
    form.confirm_password = ''
    ElMessage.success('密码修改成功，请使用新密码重新登录')
    await router.replace({ name: 'login' })
  } catch (error) {
    errorMessage.value = getErrorMessage(error, '密码修改失败')
  } finally {
    loading.value = false
  }
}

async function logout() {
  logoutLoading.value = true
  try {
    await auth.logout()
  } catch {
    // 服务端不可达时也必须允许用户清理本地登录态。
  } finally {
    auth.clearSession()
    await router.replace({ name: 'login' })
  }
}
</script>

<template>
  <main class="password-page">
    <section class="password-card">
      <div class="password-brand"><span class="brand-mark small">C</span> CSMP</div>
      <div class="password-icon" aria-hidden="true"><el-icon><Lock /></el-icon></div>
      <span class="auth-card-kicker">账号安全</span>
      <h1>{{ title }}</h1>
      <p class="password-copy">
        {{ auth.mustChangePassword ? '为保障账号安全，修改密码前无法访问其他页面。' : '修改成功后，需要使用新密码重新登录。' }}
      </p>
      <el-alert v-if="errorMessage" :title="errorMessage" type="error" :closable="false" show-icon />
      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        label-position="top"
        size="large"
        @keyup.enter="submit"
      >
        <el-form-item label="原密码" prop="old_password">
          <el-input
            v-model="form.old_password"
            type="password"
            autocomplete="current-password"
            placeholder="请输入原密码"
            show-password
          />
        </el-form-item>
        <el-form-item label="新密码" prop="new_password">
          <el-input
            v-model="form.new_password"
            type="password"
            autocomplete="new-password"
            placeholder="请输入新密码"
            show-password
          />
        </el-form-item>
        <el-form-item label="确认新密码" prop="confirm_password">
          <el-input
            v-model="form.confirm_password"
            type="password"
            autocomplete="new-password"
            placeholder="请再次输入新密码"
            show-password
          />
        </el-form-item>
        <el-button class="auth-submit" type="primary" :loading="loading" @click="submit">
          确认修改并重新登录
        </el-button>
      </el-form>
      <button class="password-logout" type="button" :disabled="logoutLoading" @click="logout">
        {{ logoutLoading ? '正在退出…' : '退出当前账号' }}
      </button>
    </section>
  </main>
</template>
