<script setup>
import { computed, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowLeft, Key } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'

import { submitPasswordReset } from '@/api/password-reset'
import { useAuthStore } from '@/stores/auth'
import { getErrorMessage } from '@/utils/errors'
import {
  RESET_REASON_MAX,
  RESET_SUCCESS_HINT,
  RESET_SUCCESS_TEXT,
  resetRequestFormDefaults,
  validateResetRequest,
} from '@/utils/password-reset-params'

const router = useRouter()
const auth = useAuthStore()
const formRef = ref()
const submitting = ref(false)
const submitted = ref(false)
const errorMessage = ref('')
const fieldErrors = ref({})
const form = reactive(resetRequestFormDefaults())
const rules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
}
// 超管没有申请通道（AC-11）；已登录的超管直接指路到处理页。
const superuserSignedIn = computed(() => auth.isAuthenticated && auth.isSuperuser)

function resetFormState() {
  submitted.value = false
  errorMessage.value = ''
  fieldErrors.value = {}
}

async function submit() {
  if (submitting.value) return
  const valid = await formRef.value.validate().catch(() => false)
  const localErrors = validateResetRequest(form)
  fieldErrors.value = localErrors
  if (!valid || Object.keys(localErrors).length) return

  submitting.value = true
  errorMessage.value = ''
  try {
    const data = await submitPasswordReset(form)
    // AC-11：成功文案固定，不因账号是否存在而变化
    submitted.value = true
    if (data?.message && data.message !== RESET_SUCCESS_TEXT) {
      ElMessage.info(data.message)
    }
  } catch (error) {
    // 400：超管指路文案、已停用账号；429：提交过于频繁
    errorMessage.value = getErrorMessage(error, '提交失败，请稍后重试')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <main class="password-page">
    <section class="password-card reset-card">
      <div class="password-brand"><span class="brand-mark small">C</span> CSMP</div>
      <div class="password-icon" aria-hidden="true"><el-icon><Key /></el-icon></div>
      <span class="auth-card-kicker">账号找回</span>
      <h1>{{ submitted ? '申请已提交' : '忘记密码' }}</h1>

      <template v-if="submitted">
        <p class="password-copy">{{ RESET_SUCCESS_HINT }}</p>
        <el-result icon="success" :title="RESET_SUCCESS_TEXT" sub-title="请等待管理员处理。管理员批准后，密码会重置为初始密码并需要重新设置。">
          <template #extra>
            <el-button type="primary" @click="resetFormState">再提交一条申请</el-button>
            <el-button @click="router.replace({ name: 'login' })">返回登录</el-button>
          </template>
        </el-result>
      </template>

      <template v-else>
        <p class="password-copy">
          提交后由超级管理员在「密码重置申请」中处理。系统不支持自助改密，也不会提示该账号是否存在。
        </p>
        <el-alert
          v-if="superuserSignedIn"
          class="form-error"
          type="warning"
          show-icon
          :closable="false"
          title="当前登录的是超级管理员"
        >
          超级管理员没有申请通道，忘记密码只能由服务器上的部署脚本重置（AC-15b）。
          <router-link class="inline-link" :to="{ name: 'password-reset-manage' }">前往处理申请</router-link>
        </el-alert>
        <el-alert v-if="errorMessage" class="form-error" :title="errorMessage" type="error" show-icon :closable="false" />
        <el-form ref="formRef" :model="form" :rules="rules" label-position="top" size="large">
          <el-form-item label="用户名" prop="username" :error="fieldErrors.username">
            <el-input v-model="form.username" maxlength="150" autocomplete="username" placeholder="请输入需要重置密码的用户名" />
          </el-form-item>
          <el-form-item label="申请原因（选填）" prop="reason" :error="fieldErrors.reason">
            <el-input
              v-model="form.reason"
              type="textarea"
              :rows="3"
              :maxlength="RESET_REASON_MAX"
              show-word-limit
              placeholder="如：忘记密码、换手机号后无法登录"
            />
          </el-form-item>
          <el-button class="auth-submit" type="primary" :loading="submitting" @click="submit">
            {{ submitting ? '正在提交…' : '提交申请' }}
          </el-button>
        </el-form>
      </template>

      <button class="password-logout" type="button" @click="router.replace({ name: 'login' })">
        <el-icon><ArrowLeft /></el-icon> 返回登录
      </button>
    </section>
  </main>
</template>

<style scoped>
.reset-card :deep(.el-result) { padding: 10px 0 6px; }
.inline-link { margin-left: 6px; color: #175cd3; }
.inline-link:hover { text-decoration: underline; }
.password-logout { display: inline-flex; align-items: center; gap: 6px; }
</style>
