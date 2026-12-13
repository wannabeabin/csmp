<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import { createUser, getUser, updateUser } from '@/api/users'
import { useAuthStore } from '@/stores/auth'
import { getErrorMessage, getFieldErrors } from '@/utils/errors'
import {
  userFormDefaults,
  validateUserForm,
} from '@/utils/user-params'

const props = defineProps({
  // 编辑时传入列表行，新建为 null
  user: { type: Object, default: null },
})
const emit = defineEmits(['saved'])
const visible = defineModel({ type: Boolean, default: false })
const auth = useAuthStore()
const formRef = ref()
const saving = ref(false)
const loadingDetail = ref(false)
const errorMessage = ref('')
const fieldErrors = ref({})
const editing = computed(() => Boolean(props.user?.id))
const title = computed(() => (editing.value ? '编辑用户' : '新建用户'))
const isSelf = computed(() => Number(props.user?.id) === Number(auth.user?.id))
const form = reactive(userFormDefaults())

const rules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [
    {
      validator: (_rule, value, callback) => {
        if (!editing.value && !value) callback(new Error('请输入初始密码'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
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

function applySource(source) {
  Object.assign(form, userFormDefaults(), {
    username: source.username || '',
    password: '',
    real_name: source.real_name || '',
    email: source.email || '',
    phone: source.phone || '',
    department: source.department || '',
    is_active: source.is_active ?? true,
  })
}

// 列表行不带 phone / department（8.5 列表是简版），编辑前先取详情，
// 否则 PUT 会把这两个字段当空值提交、静默清空档案。
async function loadDetail() {
  if (!editing.value) return
  loadingDetail.value = true
  try {
    const detail = await getUser(props.user.id)
    applySource(detail)
  } catch (error) {
    errorMessage.value = getErrorMessage(error, '用户详情加载失败')
  } finally {
    loadingDetail.value = false
  }
}

function resetForm() {
  applySource(props.user || {})
  errorMessage.value = ''
  fieldErrors.value = {}
  void nextTick(() => formRef.value?.clearValidate())
}

watch(visible, (value) => {
  if (!value) return
  resetForm()
  void loadDetail()
})
watch(form, () => {
  fieldErrors.value = {}
})

async function submit() {
  if (saving.value) return
  const valid = await formRef.value.validate().catch(() => false)
  const localErrors = validateUserForm(form, { creating: !editing.value })
  if (Object.keys(localErrors).length) fieldErrors.value = localErrors
  if (!valid || Object.keys(localErrors).length) return

  saving.value = true
  errorMessage.value = ''
  fieldErrors.value = {}
  try {
    const result = editing.value ? await updateUser(props.user.id, form) : await createUser(form)
    ElMessage.success(editing.value ? '用户保存成功' : '用户创建成功')
    visible.value = false
    emit('saved', result)
  } catch (error) {
    fieldErrors.value = getFieldErrors(error)
    const hasFieldErrors = Object.keys(fieldErrors.value).length > 0
    errorMessage.value =
      hasFieldErrors && !error.response?.data?.error
        ? '请检查表单中的错误'
        : getErrorMessage(error, '用户保存失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    class="form-dialog"
    :title="title"
    width="640px"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
  >
    <el-alert v-if="errorMessage" class="form-error" :title="errorMessage" type="error" show-icon :closable="false" />
    <el-form
      ref="formRef"
      v-loading="loadingDetail"
      :model="form"
      :rules="rules"
      label-position="top"
      scroll-to-error
    >
      <div class="form-section">账号</div>
      <div class="form-grid">
        <el-form-item label="用户名" prop="username" :error="fieldErrors.username" required>
          <!-- AC-08：用户名是登录标识，创建后不可改 -->
          <el-input v-model="form.username" :disabled="editing" maxlength="150" placeholder="登录用户名，创建后不可修改" />
        </el-form-item>
        <el-form-item
          :label="editing ? '重置密码（选填）' : '初始密码'"
          prop="password"
          :error="fieldErrors.password"
          :required="!editing"
        >
          <el-input
            v-model="form.password"
            type="password"
            show-password
            autocomplete="new-password"
            :placeholder="editing ? '留空表示不修改密码' : '不设强度校验'"
          />
        </el-form-item>
      </div>
      <p class="form-tip">
        密码不做强度校验；把密码设为初始密码 123456 等同于重置，该用户下次登录会被强制改密。
        <template v-if="editing">留空则不改密码；改密后该用户此前的登录令牌立即失效。</template>
      </p>

      <div class="form-section">档案</div>
      <div class="form-grid">
        <el-form-item label="真实姓名" prop="real_name" :error="fieldErrors.real_name">
          <el-input v-model="form.real_name" maxlength="50" placeholder="选填，展示优先于用户名" />
        </el-form-item>
        <el-form-item label="邮箱" prop="email" :error="fieldErrors.email">
          <el-input v-model="form.email" maxlength="254" placeholder="选填" />
        </el-form-item>
        <el-form-item label="手机号" prop="phone" :error="fieldErrors.phone">
          <el-input v-model="form.phone" maxlength="20" placeholder="选填" />
        </el-form-item>
        <el-form-item label="部门" prop="department" :error="fieldErrors.department">
          <el-input v-model="form.department" maxlength="50" placeholder="选填，仅展示" />
        </el-form-item>
      </div>

      <div class="form-section">状态</div>
      <el-form-item prop="is_active">
        <el-switch
          v-model="form.is_active"
          active-text="启用"
          inactive-text="停用"
          :disabled="editing && isSelf"
        />
        <span class="form-inline-tip">
          {{ editing && isSelf ? '不能停用自己的账号（AC-08）' : '停用后该账号下一次请求即被拒绝，数据与关联原样保留。' }}
        </span>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">
        {{ saving ? '正在保存…' : editing ? '保存修改' : '创建用户' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.form-inline-tip {
  margin-left: 12px;
  color: #98a2b3;
  font-size: 11px;
}
</style>
