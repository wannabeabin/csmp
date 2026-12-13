<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import { createBusinessPartner, updateBusinessPartner } from '@/api/business-partners'
import { getErrorMessage, getFieldErrors } from '@/utils/errors'
import {
  BUSINESS_PARTNER_LIMITS,
  buildBusinessPartnerPayload,
  businessPartnerFormDefaults,
  validateBusinessPartnerForm,
} from '@/utils/business-partner-params'

const props = defineProps({
  // 编辑时传入当前记录（列表行即可），新建为 null
  partner: { type: Object, default: null },
})
const emit = defineEmits(['saved'])
const visible = defineModel({ type: Boolean, default: false })
const formRef = ref()
const saving = ref(false)
const errorMessage = ref('')
const fieldErrors = ref({})
const editing = computed(() => Boolean(props.partner?.id))
const title = computed(() => (editing.value ? '编辑往来单位' : '新建往来单位'))
const limits = BUSINESS_PARTNER_LIMITS

const form = reactive(businessPartnerFormDefaults())

const rules = {
  name: [{ required: true, message: '请输入公司名称', trigger: 'blur' }],
}

function resetForm() {
  const source = props.partner || {}
  Object.assign(form, {
    name: source.name || '',
    credit_code: source.credit_code || '',
    bank_name: source.bank_name || '',
    bank_account: source.bank_account || '',
    address: source.address || '',
    phone: source.phone || '',
    contact_person: source.contact_person || '',
    remark: source.remark || '',
    is_active: source.is_active ?? true,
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

async function submit() {
  if (saving.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  const localErrors = validateBusinessPartnerForm(form)
  if (Object.keys(localErrors).length) {
    fieldErrors.value = localErrors
    return
  }

  saving.value = true
  errorMessage.value = ''
  fieldErrors.value = {}
  try {
    const payload = buildBusinessPartnerPayload(form)
    const result = editing.value
      ? await updateBusinessPartner(props.partner.id, payload)
      : await createBusinessPartner(payload)
    ElMessage.success(editing.value ? '往来单位保存成功' : '往来单位创建成功')
    visible.value = false
    emit('saved', result)
  } catch (error) {
    fieldErrors.value = getFieldErrors(error)
    const hasFieldErrors = Object.keys(fieldErrors.value).length > 0
    errorMessage.value =
      hasFieldErrors && !error.response?.data?.error
        ? '请检查表单中的错误'
        : getErrorMessage(error, '往来单位保存失败')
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
    width="720px"
    top="6vh"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
  >
    <el-alert v-if="errorMessage" class="form-error" :title="errorMessage" type="error" show-icon :closable="false" />
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" scroll-to-error>
      <div class="form-section">公司资料</div>
      <div class="form-grid">
        <el-form-item class="span-2" label="公司名称" prop="name" :error="fieldErrors.name" required>
          <el-input v-model="form.name" :maxlength="limits.name" placeholder="请输入公司名称" />
        </el-form-item>
        <el-form-item label="统一社会信用代码" prop="credit_code" :error="fieldErrors.credit_code">
          <el-input v-model="form.credit_code" :maxlength="limits.credit_code" placeholder="选填" />
        </el-form-item>
        <el-form-item label="联系人" prop="contact_person" :error="fieldErrors.contact_person">
          <el-input v-model="form.contact_person" :maxlength="limits.contact_person" placeholder="选填" />
        </el-form-item>
        <el-form-item label="联系电话" prop="phone" :error="fieldErrors.phone">
          <el-input v-model="form.phone" :maxlength="limits.phone" placeholder="选填" />
        </el-form-item>
        <el-form-item label="公司地址" prop="address" :error="fieldErrors.address">
          <el-input v-model="form.address" :maxlength="limits.address" placeholder="选填" />
        </el-form-item>
      </div>

      <div class="form-section">收付信息</div>
      <div class="form-grid">
        <el-form-item label="开户行" prop="bank_name" :error="fieldErrors.bank_name">
          <el-input v-model="form.bank_name" :maxlength="limits.bank_name" placeholder="选填" />
        </el-form-item>
        <el-form-item label="账号" prop="bank_account" :error="fieldErrors.bank_account">
          <el-input v-model="form.bank_account" :maxlength="limits.bank_account" placeholder="选填，不校验格式" />
        </el-form-item>
      </div>
      <p class="form-tip">
        同一公司名 + 同一账号只能有一条；同一公司多个账户可各建一条，但同名记录不能都不填账号，请补充账号以区分。
      </p>

      <div class="form-section">其他</div>
      <el-form-item label="启用状态" prop="is_active">
        <el-switch v-model="form.is_active" active-text="启用" inactive-text="停用" />
      </el-form-item>
      <el-form-item label="备注" prop="remark" :error="fieldErrors.remark">
        <el-input v-model="form.remark" type="textarea" :rows="3" placeholder="选填，保留换行" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">
        {{ saving ? '正在保存…' : editing ? '保存修改' : '创建往来单位' }}
      </el-button>
    </template>
  </el-dialog>
</template>
