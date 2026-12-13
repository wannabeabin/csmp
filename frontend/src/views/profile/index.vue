<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { useAuthStore } from '@/stores/auth'
import { getErrorMessage, getFieldErrors } from '@/utils/errors'
import { userRoleText } from '@/utils/user-params'

const router = useRouter()
const auth = useAuthStore()
const activeTab = ref('profile')

const profileRef = ref()
const profileSaving = ref(false)
const profileError = ref('')
const profileFieldErrors = ref({})
const profile = reactive({ real_name: '', email: '' })

const passwordRef = ref()
const passwordSaving = ref(false)
const passwordError = ref('')
const password = reactive({ old_password: '', new_password: '', confirm_password: '' })

const username = computed(() => auth.user?.username || '')
const roleText = computed(() => userRoleText(Boolean(auth.user?.is_superuser)))

function syncProfile() {
  profile.real_name = auth.user?.real_name || ''
  profile.email = auth.user?.email || ''
  profileError.value = ''
  profileFieldErrors.value = {}
}

// 已登录后才拿得到 user；userinfo 刷新时同步一次
watch(
  () => auth.user,
  () => syncProfile(),
  { immediate: true, deep: true },
)

const profileRules = {
  email: [
    {
      validator: (_rule, value, callback) => {
        if (value && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(value).trim())) {
          callback(new Error('邮箱格式不正确'))
        } else callback()
      },
      trigger: 'blur',
    },
  ],
}

// AP-07b 例外④：只改资料时 real_name、email 必须完整提交；不带改密三件套。
async function saveProfile() {
  if (profileSaving.value) return
  const valid = await profileRef.value.validate().catch(() => false)
  if (!valid) return
  profileSaving.value = true
  profileError.value = ''
  profileFieldErrors.value = {}
  try {
    const data = await auth.updateProfile({
      real_name: String(profile.real_name ?? '').trim(),
      email: String(profile.email ?? '').trim(),
    })
    syncProfile()
    ElMessage.success(`资料已保存${data?.user?.real_name ? `：${data.user.real_name}` : ''}`)
  } catch (error) {
    profileFieldErrors.value = getFieldErrors(error)
    profileError.value =
      Object.keys(profileFieldErrors.value).length && !error.response?.data?.error
        ? '请检查表单中的错误'
        : getErrorMessage(error, '资料保存失败')
  } finally {
    profileSaving.value = false
  }
}

const passwordRules = {
  old_password: [{ required: true, message: '请输入原密码', trigger: 'blur' }],
  new_password: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    {
      validator: (_rule, value, callback) => {
        if (value && value === password.old_password) callback(new Error('新密码不能与原密码相同'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
  confirm_password: [
    { required: true, message: '请再次输入新密码', trigger: 'blur' },
    {
      validator: (_rule, value, callback) => {
        if (value && value !== password.new_password) callback(new Error('两次输入的新密码不一致'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
}

// AC-06 / AC-04a：改密成功后旧令牌全部失效，当前会话也不例外，必须用新密码重新登录。
async function savePassword() {
  if (passwordSaving.value) return
  const valid = await passwordRef.value.validate().catch(() => false)
  if (!valid) return
  passwordSaving.value = true
  passwordError.value = ''
  try {
    await auth.changePassword({ ...password })
    password.old_password = ''
    password.new_password = ''
    password.confirm_password = ''
    ElMessage.success('密码修改成功，请用新密码重新登录')
    await router.replace({ name: 'login' })
  } catch (error) {
    passwordError.value = getErrorMessage(error, '密码修改失败')
  } finally {
    passwordSaving.value = false
  }
}
</script>

<template>
  <section>
    <div class="page-heading">
      <div>
        <h1>个人设置</h1>
        <p>维护本人真实姓名与邮箱，或修改登录密码；姓名会作为项目负责人、录入人等展示名</p>
      </div>
    </div>

    <div class="content-card profile-card">
      <el-tabs v-model="activeTab">
        <el-tab-pane label="个人资料" name="profile">
          <el-alert v-if="profileError" class="form-error" :title="profileError" type="error" show-icon :closable="false" />
          <el-form ref="profileRef" :model="profile" :rules="profileRules" label-position="top" class="profile-form">
            <el-form-item label="用户名">
              <el-input :model-value="username" disabled />
            </el-form-item>
            <el-form-item label="角色">
              <el-input :model-value="roleText" disabled />
            </el-form-item>
            <el-form-item label="真实姓名" prop="real_name" :error="profileFieldErrors.real_name">
              <el-input v-model="profile.real_name" maxlength="50" placeholder="选填，展示优先于用户名" />
            </el-form-item>
            <el-form-item label="邮箱" prop="email" :error="profileFieldErrors.email">
              <el-input v-model="profile.email" maxlength="254" placeholder="选填" />
            </el-form-item>
            <p class="form-tip">
              用户名与角色由超级管理员维护，本人不能修改；手机号与部门请让管理员在用户管理中维护。
            </p>
            <div class="profile-actions">
              <el-button :disabled="profileSaving" @click="syncProfile">撤销修改</el-button>
              <el-button type="primary" :loading="profileSaving" @click="saveProfile">
                {{ profileSaving ? '正在保存…' : '保存资料' }}
              </el-button>
            </div>
          </el-form>
        </el-tab-pane>

        <el-tab-pane label="修改密码" name="password">
          <el-alert v-if="passwordError" class="form-error" :title="passwordError" type="error" show-icon :closable="false" />
          <el-form ref="passwordRef" :model="password" :rules="passwordRules" label-position="top" class="profile-form">
            <el-form-item label="原密码" prop="old_password">
              <el-input v-model="password.old_password" type="password" show-password autocomplete="current-password" placeholder="请输入原密码" />
            </el-form-item>
            <el-form-item label="新密码" prop="new_password">
              <el-input v-model="password.new_password" type="password" show-password autocomplete="new-password" placeholder="不得与原密码相同，不做强度校验" />
            </el-form-item>
            <el-form-item label="确认新密码" prop="confirm_password">
              <el-input v-model="password.confirm_password" type="password" show-password autocomplete="new-password" placeholder="请再次输入新密码" />
            </el-form-item>
            <p class="form-tip">
              修改成功后，本人此前签发的全部登录令牌立即失效，需要用新密码重新登录；待处理的重置申请会自动取消。
            </p>
            <div class="profile-actions">
              <el-button type="primary" :loading="passwordSaving" @click="savePassword">
                {{ passwordSaving ? '正在提交…' : '修改密码并重新登录' }}
              </el-button>
            </div>
          </el-form>
        </el-tab-pane>
      </el-tabs>
    </div>
  </section>
</template>

<style scoped>
.profile-card { padding: 8px 24px 24px; }
.profile-form { max-width: 520px; padding-top: 8px; }
.profile-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 6px; }
</style>
