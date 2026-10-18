<template>
  <div class="page-container">
    <el-row :gutter="20">
      <el-col :span="8">
        <el-card shadow="never" class="user-card">
          <div class="avatar-section">
            <el-avatar :size="80" style="background: var(--el-color-primary); font-size: 32px">
              {{ userInfo?.real_name?.charAt(0) || userInfo?.username?.charAt(0) }}
            </el-avatar>
            <div class="user-name">{{ userInfo?.real_name || userInfo?.username }}</div>
            <div class="user-role">
              <el-tag v-if="userInfo?.is_superuser" type="danger" size="small">超级管理员</el-tag>
              <el-tag v-else size="small">普通用户</el-tag>
            </div>
          </div>
          <el-divider />
          <div class="info-list">
            <div class="info-item">
              <span class="label">用户名</span>
              <span class="value">{{ userInfo?.username }}</span>
            </div>
            <div class="info-item">
              <span class="label">邮箱</span>
              <span class="value">{{ userInfo?.email || '-' }}</span>
            </div>
          </div>
        </el-card>
      </el-col>

      <el-col :span="16">
        <el-card shadow="never">
          <template #header>
            <span style="font-weight: 600">个人设置</span>
          </template>

          <el-tabs v-model="activeTab">
            <el-tab-pane label="基本信息" name="basic">
              <el-form :model="formData" label-width="100px" style="max-width: 480px">
                <el-form-item label="姓名">
                  <el-input v-model="formData.real_name" />
                </el-form-item>
                <el-form-item label="邮箱">
                  <el-input v-model="formData.email" />
                </el-form-item>
                <el-form-item>
                  <el-button type="primary" :loading="submitLoading" @click="handleSaveBasic">
                    保存修改
                  </el-button>
                </el-form-item>
              </el-form>
            </el-tab-pane>

            <el-tab-pane label="修改密码" name="password">
              <el-form :model="pwdForm" ref="pwdFormRef" :rules="pwdRules" label-width="100px" style="max-width: 480px">
                <el-form-item label="原密码" prop="old_password">
                  <el-input v-model="pwdForm.old_password" type="password" show-password />
                </el-form-item>
                <el-form-item label="新密码" prop="new_password">
                  <el-input v-model="pwdForm.new_password" type="password" show-password />
                </el-form-item>
                <el-form-item label="确认密码" prop="confirm_password">
                  <el-input v-model="pwdForm.confirm_password" type="password" show-password />
                </el-form-item>
                <el-form-item>
                  <el-button type="primary" :loading="pwdLoading" @click="handleChangePwd">
                    修改密码
                  </el-button>
                </el-form-item>
              </el-form>
            </el-tab-pane>

            <el-tab-pane label="我的权限" name="perms">
              <el-descriptions :column="2" border>
                <el-descriptions-item label="首页看板">
                  <el-tag :type="permissions.can_view_dashboard ? 'success' : 'info'" size="small">
                    {{ permissions.can_view_dashboard ? '有权限' : '无权限' }}
                  </el-tag>
                </el-descriptions-item>
                <el-descriptions-item label="汽车合同">
                  <el-tag :type="permissions.can_view_car_contracts ? 'success' : 'info'" size="small">
                    {{ permissions.can_view_car_contracts ? '有权限' : '无权限' }}
                  </el-tag>
                </el-descriptions-item>
                <el-descriptions-item label="单车合同">
                  <el-tag :type="permissions.can_view_bike_contracts ? 'success' : 'info'" size="small">
                    {{ permissions.can_view_bike_contracts ? '有权限' : '无权限' }}
                  </el-tag>
                </el-descriptions-item>
                <el-descriptions-item label="汽车结算">
                  <el-tag :type="permissions.can_view_car_settlements ? 'success' : 'info'" size="small">
                    {{ permissions.can_view_car_settlements ? '有权限' : '无权限' }}
                  </el-tag>
                </el-descriptions-item>
                <el-descriptions-item label="单车结算">
                  <el-tag :type="permissions.can_view_bike_settlements ? 'success' : 'info'" size="small">
                    {{ permissions.can_view_bike_settlements ? '有权限' : '无权限' }}
                  </el-tag>
                </el-descriptions-item>
                <el-descriptions-item label="项目文件">
                  <el-tag :type="permissions.can_view_documents ? 'success' : 'info'" size="small">
                    {{ permissions.can_view_documents ? '有权限' : '无权限' }}
                  </el-tag>
                </el-descriptions-item>
                <el-descriptions-item label="杂项备查">
                  <el-tag :type="permissions.can_view_misc ? 'success' : 'info'" size="small">
                    {{ permissions.can_view_misc ? '有权限' : '无权限' }}
                  </el-tag>
                </el-descriptions-item>
                <el-descriptions-item label="批量导入">
                  <el-tag :type="permissions.can_import ? 'success' : 'info'" size="small">
                    {{ permissions.can_import ? '有权限' : '无权限' }}
                  </el-tag>
                </el-descriptions-item>
                <el-descriptions-item label="导出Excel">
                  <el-tag :type="permissions.can_export ? 'success' : 'info'" size="small">
                    {{ permissions.can_export ? '有权限' : '无权限' }}
                  </el-tag>
                </el-descriptions-item>
                <el-descriptions-item label="回本预测">
                  <el-tag :type="permissions.can_view_payback ? 'success' : 'info'" size="small">
                    {{ permissions.can_view_payback ? '有权限' : '无权限' }}
                  </el-tag>
                </el-descriptions-item>
              </el-descriptions>
            </el-tab-pane>
          </el-tabs>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useUserStore } from '@/stores/user'
import { updateUserInfo } from '@/api'
import { ElMessage } from 'element-plus'

const userStore = useUserStore()
const userInfo = ref(userStore.userInfo)
const permissions = ref(userStore.permissions)

const activeTab = ref('basic')
const submitLoading = ref(false)
const pwdLoading = ref(false)

const formData = reactive({
  real_name: userInfo.value?.real_name || '',
  email: userInfo.value?.email || '',
})

const pwdForm = reactive({
  old_password: '',
  new_password: '',
  confirm_password: '',
})

const pwdFormRef = ref(null)
const pwdRules = {
  old_password: [{ required: true, message: '请输入原密码', trigger: 'blur' }],
  new_password: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 6, message: '密码至少6位', trigger: 'blur' },
  ],
  confirm_password: [
    { required: true, message: '请确认新密码', trigger: 'blur' },
    {
      validator: (rule, value, callback) => {
        if (value !== pwdForm.new_password) {
          callback(new Error('两次输入的密码不一致'))
        } else {
          callback()
        }
      },
      trigger: 'blur',
    },
  ],
}

const handleSaveBasic = async () => {
  submitLoading.value = true
  try {
    await updateUserInfo(formData)
    await userStore.fetchUserInfo()
    userInfo.value = userStore.userInfo
    permissions.value = userStore.permissions
    ElMessage.success('保存成功')
  } finally {
    submitLoading.value = false
  }
}

const handleChangePwd = async () => {
  try {
    await pwdFormRef.value.validate()
  } catch (e) {
    return
  }
  pwdLoading.value = true
  try {
    await updateUserInfo({
      old_password: pwdForm.old_password,
      new_password: pwdForm.new_password,
    })
    ElMessage.success('密码修改成功，请重新登录')
    // 后端已作废旧令牌，这里只清理本地状态，避免再调登出接口触发 401 提示
    userStore.clearAuth()
    window.location.href = '/login'
  } finally {
    pwdLoading.value = false
  }
}

onMounted(async () => {
  if (!userInfo.value) {
    await userStore.fetchUserInfo()
    userInfo.value = userStore.userInfo
    permissions.value = userStore.permissions
  }
})
</script>

<style scoped>
.user-card {
  text-align: center;
}

.avatar-section {
  padding: 20px 0;
}

.user-name {
  font-size: 18px;
  font-weight: 600;
  margin-top: 12px;
  color: var(--el-text-color-primary);
}

.user-role {
  margin-top: 8px;
}

.info-list {
  padding: 0 10px;
}

.info-item {
  display: flex;
  justify-content: space-between;
  padding: 8px 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.info-item:last-child {
  border-bottom: none;
}

.info-item .label {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.info-item .value {
  color: var(--el-text-color-primary);
  font-size: 13px;
}
</style>
