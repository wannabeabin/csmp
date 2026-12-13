<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import { patchProject } from '@/api/projects'
import { getErrorMessage, getFieldErrors } from '@/utils/errors'

const props = defineProps({
  line: { type: String, required: true },
  project: { type: Object, default: null },
})
const emit = defineEmits(['saved'])
const visible = defineModel({ type: Boolean, default: false })
const formRef = ref()
const saving = ref(false)
const errorMessage = ref('')
const fieldErrors = ref({})
const form = reactive({ end_at: null })
const title = computed(() => `撤场 · ${props.project?.project_name || ''}`)
const rules = {
  end_at: [
    { required: true, message: '状态为已撤场时撤场时间必填', trigger: 'change' },
    {
      validator: (_rule, value, callback) => {
        if (!value) return callback()
        if (props.project?.built_at && new Date(value) < new Date(props.project.built_at)) {
          return callback(new Error('撤场时间不得早于建站时间'))
        }
        if (props.project?.end_at && new Date(value) <= new Date(props.project.end_at)) {
          return callback(new Error('撤场时间必须晚于上次撤场时间'))
        }
        callback()
      },
      trigger: 'change',
    },
  ],
}

watch(visible, (value) => {
  if (value) {
    form.end_at = null
    errorMessage.value = ''
    fieldErrors.value = {}
    formRef.value?.clearValidate()
  }
})

async function submit() {
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid || saving.value) return
  saving.value = true
  errorMessage.value = ''
  fieldErrors.value = {}
  try {
    const result = await patchProject(props.line, props.project.id, {
      status: '已撤场',
      end_at: form.end_at,
    })
    ElMessage.success('项目已撤场')
    visible.value = false
    emit('saved', result)
  } catch (error) {
    fieldErrors.value = getFieldErrors(error)
    const fields = Object.keys(fieldErrors.value)
    errorMessage.value = fields.length && !error.response?.data?.error
      ? '请检查表单中的错误'
      : getErrorMessage(error, '撤场失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <el-dialog v-model="visible" :title="title" width="500px" :close-on-click-modal="false">
    <p class="withdraw-copy">
      小区ID：<strong>{{ project?.project_id }}</strong><br />
      撤场前请确认名下没有进行中合同。撤场后项目仍会保留在项目下拉中，但不可选择。
    </p>
    <el-alert v-if="errorMessage" class="form-error" :title="errorMessage" type="error" show-icon :closable="false" />
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
      <el-form-item label="撤场时间" prop="end_at" :error="fieldErrors.end_at">
        <el-date-picker
          v-model="form.end_at"
          type="datetime"
          value-format="YYYY-MM-DDTHH:mm:ssZ"
          placeholder="请选择实际撤场时间"
          style="width: 100%"
        />
      </el-form-item>
      <p v-if="project?.end_at" class="form-tip">再次撤场时，新撤场时间必须严格晚于上一次撤场时间。</p>
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="warning" :loading="saving" @click="submit">确认撤场</el-button>
    </template>
  </el-dialog>
</template>
