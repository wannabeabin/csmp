<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { createBusinessType, updateBusinessType } from '@/api/business-types'
import { getErrorMessage, getFieldErrors } from '@/utils/errors'
import {
  BUSINESS_TYPE_SCOPES,
  buildBusinessTypePayload,
  businessTypeFormDefaults,
  DEPOSIT_WARNING,
  isDepositBusinessType,
  validateBusinessTypeForm,
} from '@/utils/business-type-params'

const props = defineProps({
  // 编辑时传入当前记录（列表行即可），新建为 null
  type: { type: Object, default: null },
})
const emit = defineEmits(['saved'])
const visible = defineModel({ type: Boolean, default: false })
const formRef = ref()
const saving = ref(false)
const errorMessage = ref('')
const fieldErrors = ref({})
const editing = computed(() => Boolean(props.type?.id))
const title = computed(() => (editing.value ? '编辑类型' : '新建类型'))

const form = reactive(businessTypeFormDefaults())

const rules = {
  name: [{ required: true, message: '请输入类型名称', trigger: 'blur' }],
  scope: [{ required: true, message: '请选择适用范围', trigger: 'change' }],
}

function resetForm() {
  const source = props.type || {}
  Object.assign(form, {
    name: source.name || '',
    scope: source.scope || 'settlement',
    sort_order: source.sort_order ?? 0,
    is_active: source.is_active ?? true,
    remark: source.remark || '',
  })
  errorMessage.value = ''
  fieldErrors.value = {}
  void nextTick(() => formRef.value?.clearValidate())
}

watch(visible, (value) => {
  if (value) resetForm()
})
watch(form, () => {
  fieldErrors.value = {}
})

// BT-06：改名或删除押金类型必须提示「押金相关结算规则将失效」，系统不做硬拦截。
async function confirmDepositRename() {
  if (!editing.value || !isDepositBusinessType(props.type)) return true
  if (String(form.name ?? '').trim() === String(props.type.name ?? '')) return true
  try {
    await ElMessageBox.confirm(
      `当前类型是押金类型，改名后${DEPOSIT_WARNING}（既有结算仍指向本类型，不会自动改挂新类型）。确定改名吗？`,
      '押金类型改名',
      { type: 'warning', confirmButtonText: '确认改名', cancelButtonText: '取消' },
    )
    return true
  } catch {
    return false
  }
}

async function submit() {
  if (saving.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  const localErrors = validateBusinessTypeForm(form, { creating: !editing.value })
  if (Object.keys(localErrors).length) {
    fieldErrors.value = localErrors
    return
  }
  if (!(await confirmDepositRename())) return

  saving.value = true
  errorMessage.value = ''
  fieldErrors.value = {}
  try {
    const payload = buildBusinessTypePayload(form)
    const result = editing.value
      ? await updateBusinessType(props.type.id, payload)
      : await createBusinessType(payload)
    ElMessage.success(editing.value ? '类型保存成功' : '类型创建成功')
    visible.value = false
    emit('saved', result)
  } catch (error) {
    fieldErrors.value = getFieldErrors(error)
    const hasFieldErrors = Object.keys(fieldErrors.value).length > 0
    errorMessage.value =
      hasFieldErrors && !error.response?.data?.error
        ? '请检查表单中的错误'
        : getErrorMessage(error, '类型保存失败')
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
    width="560px"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
  >
    <el-alert v-if="errorMessage" class="form-error" :title="errorMessage" type="error" show-icon :closable="false" />
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" scroll-to-error>
      <div class="form-grid">
        <el-form-item class="span-2" label="名称" prop="name" :error="fieldErrors.name" required>
          <el-input v-model="form.name" maxlength="30" show-word-limit placeholder="请输入类型名称" />
        </el-form-item>
        <el-form-item label="适用范围" prop="scope" :error="fieldErrors.scope" required>
          <!-- BT-03：scope 创建后不可改，编辑时只读展示原值，PUT 原样提交 -->
          <el-select v-model="form.scope" :disabled="editing" placeholder="请选择适用范围">
            <el-option v-for="item in BUSINESS_TYPE_SCOPES" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="排序" prop="sort_order" :error="fieldErrors.sort_order">
          <el-input-number v-model="form.sort_order" :step="1" step-strictly controls-position="right" />
        </el-form-item>
        <el-form-item class="span-2" label="启用状态" prop="is_active">
          <el-switch v-model="form.is_active" active-text="启用" inactive-text="停用" />
        </el-form-item>
        <el-form-item class="span-2" label="备注" prop="remark" :error="fieldErrors.remark">
          <el-input v-model="form.remark" type="textarea" :rows="3" placeholder="选填" />
        </el-form-item>
      </div>
      <p class="form-tip">
        同一适用范围下名称唯一，跨适用范围可以同名。停用只影响新建时的下拉候选，历史记录保留原类型仍可编辑。
      </p>
      <p v-if="editing" class="form-tip">适用范围创建后不可修改；排序值越小越靠前。</p>
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">
        {{ saving ? '正在保存…' : editing ? '保存修改' : '创建类型' }}
      </el-button>
    </template>
  </el-dialog>
</template>
