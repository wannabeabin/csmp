<template>
  <div class="login-container">
    <div class="login-bg"></div>
    <div class="login-box">
      <div class="login-header">
        <el-icon size="40" color="var(--el-color-primary)"><Lightning /></el-icon>
        <h1>充电桩合同与结算管理系统</h1>
        <p>Charging Pile Contract Management</p>
      </div>
      <el-form
        ref="loginFormRef"
        :model="loginForm"
        :rules="loginRules"
        class="login-form"
        @keyup.enter="handleLogin"
      >
        <el-form-item prop="username">
          <el-input
            v-model="loginForm.username"
            placeholder="请输入用户名"
            size="large"
            :prefix-icon="User"
          />
        </el-form-item>
        <el-form-item prop="password">
          <el-input
            v-model="loginForm.password"
            type="password"
            placeholder="请输入密码"
            size="large"
            :prefix-icon="Lock"
            show-password
          />
        </el-form-item>
        <el-form-item>
          <el-button
            type="primary"
            size="large"
            class="login-btn"
            :loading="loading"
            @click="handleLogin"
          >
            登 录
          </el-button>
        </el-form-item>
        <div class="forgot-password">
          <el-link type="primary" :underline="false" @click="showForgotDialog = true">
            忘记密码？申请重置
          </el-link>
        </div>
      </el-form>
      <div class="login-footer">
        <p>© 2026 充电桩合同管理系统 v1.0</p>
      </div>
    </div>

    <!-- 忘记密码弹窗 -->
    <el-dialog
      v-model="showForgotDialog"
      title="申请重置密码"
      width="420px"
      :close-on-click-modal="false"
    >
      <el-alert
        title="请输入您的用户名，管理员会尽快处理您的申请"
        type="info"
        show-icon
        :closable="false"
        style="margin-bottom: 16px"
      />
      <el-form
        ref="forgotFormRef"
        :model="forgotForm"
        :rules="forgotRules"
        label-width="80px"
      >
        <el-form-item label="用户名" prop="username">
          <el-input v-model="forgotForm.username" placeholder="请输入用户名" />
        </el-form-item>
        <el-form-item label="申请原因">
          <el-input
            v-model="forgotForm.reason"
            type="textarea"
            :rows="3"
            placeholder="请简要说明原因（选填）"
            maxlength="200"
            show-word-limit
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showForgotDialog = false">取消</el-button>
        <el-button type="primary" :loading="forgotLoading" @click="handleForgotSubmit">
          提交申请
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { ElMessage } from 'element-plus'
import { User, Lock } from '@element-plus/icons-vue'
import { submitPasswordResetRequest } from '@/api'

const router = useRouter()
const route = useRoute()
const userStore = useUserStore()

const loginFormRef = ref(null)
const loading = ref(false)

const loginForm = ref({
  username: '',
  password: '',
})

const loginRules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

const handleLogin = async () => {
  try {
    await loginFormRef.value.validate()
  } catch (e) {
    return
  }

  loading.value = true
  try {
    await userStore.login(loginForm.value)
    ElMessage.success('登录成功')
    const redirect = route.query.redirect || '/dashboard'
    router.push(redirect)
  } catch (e) {
    // 错误已在拦截器中提示
  } finally {
    loading.value = false
  }
}

// 忘记密码
const showForgotDialog = ref(false)
const forgotFormRef = ref(null)
const forgotLoading = ref(false)
const forgotForm = ref({
  username: '',
  reason: '',
})
const forgotRules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
}

const handleForgotSubmit = async () => {
  try {
    await forgotFormRef.value.validate()
  } catch (e) {
    return
  }
  forgotLoading.value = true
  try {
    await submitPasswordResetRequest(forgotForm.value)
    ElMessage.success('申请已提交，管理员会尽快处理')
    showForgotDialog.value = false
    forgotForm.value = { username: '', reason: '' }
  } finally {
    forgotLoading.value = false
  }
}
</script>

<style scoped>
.login-container {
  position: relative;
  width: 100%;
  height: 100vh;
  overflow: hidden;
}

.login-bg {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  background: linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%);
  z-index: 0;
}

.login-bg::before {
  content: '';
  position: absolute;
  top: -50%;
  left: -50%;
  width: 200%;
  height: 200%;
  background: radial-gradient(circle, rgba(64, 158, 255, 0.1) 0%, transparent 50%);
  animation: pulse 8s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { transform: scale(1); opacity: 0.5; }
  50% { transform: scale(1.2); opacity: 0.8; }
}

.login-box {
  position: relative;
  z-index: 1;
  width: 420px;
  padding: 40px;
  background: rgba(255, 255, 255, 0.95);
  border-radius: 12px;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.3);
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
}

.login-header {
  text-align: center;
  margin-bottom: 30px;
}

.login-header h1 {
  font-size: 22px;
  font-weight: 600;
  color: var(--el-text-color-primary);
  margin: 12px 0 6px;
}

.login-header p {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  margin: 0;
}

.login-form {
  margin-top: 20px;
}

.login-btn {
  width: 100%;
  height: 44px;
  font-size: 16px;
  letter-spacing: 4px;
}

.forgot-password {
  text-align: right;
  margin-top: -8px;
  margin-bottom: 8px;
}

.login-footer {
  margin-top: 20px;
  text-align: center;
}

.login-footer p {
  font-size: 12px;
  color: var(--el-text-color-disabled);
  margin: 0;
}

/* 小屏：登录框改为自适应宽度，避免超出屏幕 */
@media (max-width: 480px) {
  .login-box {
    width: calc(100% - 32px);
    padding: 28px 20px;
  }
}
</style>
