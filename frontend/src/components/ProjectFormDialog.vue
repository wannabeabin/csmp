<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import { createProject, updateProject } from '@/api/projects'
import UserOptionsSelect from '@/components/UserOptionsSelect.vue'
import { useAuthStore } from '@/stores/auth'
import { getErrorMessage, getFieldErrors } from '@/utils/errors'

const props = defineProps({
  line: { type: String, required: true },
  project: { type: Object, default: null },
})
const emit = defineEmits(['saved'])
const visible = defineModel({ type: Boolean, default: false })
const auth = useAuthStore()
const formRef = ref()
const saving = ref(false)
const errorMessage = ref('')
const fieldErrors = ref({})
const editing = computed(() => Boolean(props.project?.id))
const title = computed(() => `${editing.value ? '编辑' : '新建'}${props.line === 'car' ? '汽车' : '单车'}项目`)
const endAtEditable = computed(() => !editing.value && form.status === '已撤场')
const currentUser = computed(() =>
  props.project?.owner
    ? { id: props.project.owner, username: props.project.owner_name, name: props.project.owner_name }
    : null,
)

const form = reactive({
  project_id: '',
  project_name: '',
  platform_tag: '',
  cooperation_mode: '',
  wechat_public: '',
  operating_company: '',
  province: '',
  city: '',
  district: '',
  address: '',
  status: '运营中',
  built_at: null,
  end_at: null,
  owner: null,
  remark: '',
})

const rules = {
  project_id: [
    { required: true, whitespace: true, message: '请输入小区ID', trigger: 'blur' },
    { max: 50, message: '小区ID最长 50 字', trigger: 'blur' },
  ],
  project_name: [
    { required: true, whitespace: true, message: '请输入小区名称', trigger: 'blur' },
    { max: 100, message: '小区名称最长 100 字', trigger: 'blur' },
  ],
  status: [{ required: true, message: '请选择状态', trigger: 'change' }],
  platform_tag: [{ max: 50, message: '标识最长 50 字', trigger: 'blur' }],
  cooperation_mode: [{ max: 30, message: '合作模式最长 30 字', trigger: 'blur' }],
  wechat_public: [{ max: 50, message: '公众号最长 50 字', trigger: 'blur' }],
  operating_company: [{ max: 100, message: '运营公司最长 100 字', trigger: 'blur' }],
  province: [{ max: 30, message: '省最长 30 字', trigger: 'blur' }],
  city: [{ max: 30, message: '市最长 30 字', trigger: 'blur' }],
  district: [{ max: 30, message: '区县最长 30 字', trigger: 'blur' }],
  address: [{ max: 200, message: '详细地址最长 200 字', trigger: 'blur' }],
  end_at: [
    {
      validator: (_rule, value, callback) => {
        if (!editing.value && form.status === '已撤场' && !value) {
          return callback(new Error('状态为已撤场时撤场时间必填'))
        }
        if (value && form.built_at && new Date(value) < new Date(form.built_at)) {
          return callback(new Error('撤场时间不得早于建站时间'))
        }
        callback()
      },
      trigger: 'change',
    },
  ],
}

function resetForm() {
  const source = props.project || {}
  Object.assign(form, {
    project_id: source.project_id || '',
    project_name: source.project_name || '',
    platform_tag: source.platform_tag === '未设置' ? '' : source.platform_tag || '',
    cooperation_mode: source.cooperation_mode === '未设置' ? '' : source.cooperation_mode || '',
    wechat_public: source.wechat_public || '',
    operating_company: source.operating_company || '',
    province: source.province || '',
    city: source.city || '',
    district: source.district || '',
    address: source.address || '',
    status: source.status || '运营中',
    built_at: source.built_at || null,
    end_at: source.end_at || null,
    owner: source.owner ?? auth.user?.id ?? null,
    remark: source.remark || '',
  })
  errorMessage.value = ''
  fieldErrors.value = {}
  void nextTick(() => formRef.value?.clearValidate())
}

watch(visible, (value) => {
  if (value) resetForm()
})
watch(
  () => form.status,
  (value) => {
    if (!editing.value && value === '运营中') form.end_at = null
  },
)
watch(form, () => {
  fieldErrors.value = {}
})

function payload() {
  return {
    project_id: form.project_id.trim(),
    project_name: form.project_name,
    platform_tag: form.platform_tag,
    cooperation_mode: form.cooperation_mode,
    wechat_public: form.wechat_public,
    operating_company: form.operating_company,
    province: form.province,
    city: form.city,
    district: form.district,
    address: form.address,
    status: editing.value ? props.project.status : form.status,
    built_at: form.built_at || null,
    end_at: editing.value ? props.project.end_at : form.status === '已撤场' ? form.end_at : null,
    owner: form.owner ?? null,
    remark: form.remark,
  }
}

async function submit() {
  if (saving.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  saving.value = true
  errorMessage.value = ''
  fieldErrors.value = {}
  try {
    const result = editing.value
      ? await updateProject(props.line, props.project.id, payload())
      : await createProject(props.line, payload())
    ElMessage.success(editing.value ? '项目保存成功' : '项目创建成功')
    visible.value = false
    emit('saved', result)
  } catch (error) {
    fieldErrors.value = getFieldErrors(error)
    const hasFieldErrors = Object.keys(fieldErrors.value).length > 0
    errorMessage.value = hasFieldErrors && !error.response?.data?.error
      ? '请检查表单中的错误'
      : getErrorMessage(error, '项目保存失败')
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
    width="780px"
    top="4vh"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
  >
    <el-alert v-if="errorMessage" class="form-error" :title="errorMessage" type="error" show-icon :closable="false" />
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" scroll-to-error>
      <div class="form-section">基本信息</div>
      <div class="form-grid">
        <el-form-item label="小区ID" prop="project_id" :error="fieldErrors.project_id" required>
          <el-input v-model="form.project_id" maxlength="50" placeholder="同一业务线内唯一" />
        </el-form-item>
        <el-form-item label="小区名称" prop="project_name" :error="fieldErrors.project_name" required>
          <el-input v-model="form.project_name" maxlength="100" placeholder="允许重名" />
        </el-form-item>
        <el-form-item label="状态" prop="status" :error="fieldErrors.status">
          <el-select v-model="form.status" :disabled="editing" placeholder="请选择状态">
            <el-option label="运营中" value="运营中" />
            <el-option label="已撤场" value="已撤场" />
          </el-select>
        </el-form-item>
        <el-form-item label="项目负责人" prop="owner" :error="fieldErrors.owner">
          <UserOptionsSelect v-model="form.owner" :current-user="currentUser" />
        </el-form-item>
        <el-form-item label="标识" prop="platform_tag" :error="fieldErrors.platform_tag">
          <el-input v-model="form.platform_tag" maxlength="50" placeholder="选填，空值显示为未设置" />
        </el-form-item>
        <el-form-item label="合作模式" prop="cooperation_mode" :error="fieldErrors.cooperation_mode">
          <el-input v-model="form.cooperation_mode" maxlength="30" placeholder="选填，空值显示为未设置" />
        </el-form-item>
        <el-form-item label="建站时间" prop="built_at" :error="fieldErrors.built_at">
          <el-date-picker
            v-model="form.built_at"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ssZ"
            placeholder="选填"
          />
        </el-form-item>
        <el-form-item label="撤场时间" prop="end_at" :error="fieldErrors.end_at">
          <el-date-picker
            v-model="form.end_at"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ssZ"
            :disabled="!endAtEditable"
            placeholder="仅新建已撤场项目时填写"
          />
        </el-form-item>
      </div>
      <p v-if="editing" class="form-tip">
        状态与撤场时间不能通过普通编辑修改；请使用列表中的撤场、改回或中止撤场操作。小区ID允许修改。
      </p>

      <div class="form-section">站点与运营信息</div>
      <div class="form-grid">
        <el-form-item label="省" prop="province" :error="fieldErrors.province">
          <el-input v-model="form.province" maxlength="30" placeholder="选填" />
        </el-form-item>
        <el-form-item label="市" prop="city" :error="fieldErrors.city">
          <el-input v-model="form.city" maxlength="30" placeholder="选填" />
        </el-form-item>
        <el-form-item label="区县" prop="district" :error="fieldErrors.district">
          <el-input v-model="form.district" maxlength="30" placeholder="选填" />
        </el-form-item>
        <el-form-item label="公众号" prop="wechat_public" :error="fieldErrors.wechat_public">
          <el-input v-model="form.wechat_public" maxlength="50" placeholder="选填" />
        </el-form-item>
        <el-form-item label="运营公司" prop="operating_company" :error="fieldErrors.operating_company">
          <el-input v-model="form.operating_company" maxlength="100" placeholder="选填" />
        </el-form-item>
        <el-form-item class="span-2" label="详细地址" prop="address" :error="fieldErrors.address">
          <el-input v-model="form.address" maxlength="200" placeholder="选填" />
        </el-form-item>
      </div>

      <div class="form-section">备注</div>
      <el-form-item prop="remark" :error="fieldErrors.remark">
        <el-input
          v-model="form.remark"
          type="textarea"
          :rows="4"
          resize="vertical"
          placeholder="选填，可输入换行与连续空格；列表仅展示前 50 字"
        />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">
        {{ saving ? '正在保存…' : editing ? '保存修改' : '创建项目' }}
      </el-button>
    </template>
  </el-dialog>
</template>
