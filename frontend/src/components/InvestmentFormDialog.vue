<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import { createInvestment, updateInvestment } from '@/api/investments'
import BusinessTypeSelect from '@/components/BusinessTypeSelect.vue'
import PartyFields from '@/components/PartyFields.vue'
import ProjectOptionsSelect from '@/components/ProjectOptionsSelect.vue'
import { getErrorMessage, getFieldErrors } from '@/utils/errors'
import { partyFieldRules } from '@/utils/party-fields'
import {
  buildInvestmentPayload,
  investmentAmountError,
  investmentFormDefaults,
  validateInvestmentForm,
} from '@/utils/investment-params'

const props = defineProps({
  line: { type: String, required: true },
  investment: { type: Object, default: null },
})
const emit = defineEmits(['saved'])
const visible = defineModel({ type: Boolean, default: false })
const formRef = ref()
const saving = ref(false)
const errorMessage = ref('')
const fieldErrors = ref({})
const editing = computed(() => Boolean(props.investment?.id))
const lineName = computed(() => (props.line === 'car' ? '汽车' : '单车'))
const title = computed(() => `${editing.value ? '编辑' : '新建'}${lineName.value}投入`)

const currentProject = computed(() =>
  props.investment?.project_id
    ? {
        project_id: props.investment.project_id,
        project_name: props.investment.project_name || props.investment.project_id,
        status: '运营中',
      }
    : null,
)
const currentType = computed(() =>
  props.investment?.investment_type
    ? { id: props.investment.investment_type, name: props.investment.investment_type_name }
    : null,
)

const form = reactive(investmentFormDefaults())

const rules = {
  project_id: [{ required: true, message: '请选择所属站点', trigger: 'change' }],
  investment_type: [{ required: true, message: '请选择投入类型', trigger: 'change' }],
  amount: [
    { required: true, message: '请输入金额，无金额填 0.00', trigger: 'blur' },
    {
      validator: (_rule, _value, callback) => {
        const message = investmentAmountError(form)
        return message ? callback(new Error(message)) : callback()
      },
      trigger: 'blur',
    },
  ],
  ...partyFieldRules(),
}

function resetForm() {
  const source = props.investment || {}
  Object.assign(form, investmentFormDefaults(), {
    project_id: source.project_id || '',
    investment_type: source.investment_type ?? null,
    amount: source.amount ?? investmentFormDefaults().amount,
    paid_date: source.paid_date || null,
    payee_name: source.payee_name || '',
    payee_bank_name: source.payee_bank_name || '',
    payee_bank_account: source.payee_bank_account || '',
    payer_name: source.payer_name || '',
    payer_bank_name: source.payer_bank_name || '',
    payer_bank_account: source.payer_bank_account || '',
    payment_method: source.payment_method || '',
    payment_reference: source.payment_reference || '',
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

async function submit() {
  if (saving.value) return
  const valid = await formRef.value?.validate().catch(() => false)
  const preflight = validateInvestmentForm(form)
  if (!valid || Object.keys(preflight).length) {
    fieldErrors.value = { ...fieldErrors.value, ...preflight }
    if (!errorMessage.value) errorMessage.value = '请检查表单中的错误'
    return
  }

  saving.value = true
  errorMessage.value = ''
  fieldErrors.value = {}
  try {
    const payload = buildInvestmentPayload(form)
    const result = editing.value
      ? await updateInvestment(props.line, props.investment.id, payload)
      : await createInvestment(props.line, payload)
    ElMessage.success(editing.value ? '投入保存成功' : '投入创建成功')
    visible.value = false
    emit('saved', result)
  } catch (error) {
    fieldErrors.value = getFieldErrors(error)
    const hasFieldErrors = Object.keys(fieldErrors.value).length > 0
    errorMessage.value = hasFieldErrors && !error.response?.data?.error
      ? '请检查表单中的错误'
      : getErrorMessage(error, '投入保存失败')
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
    width="800px"
    top="4vh"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
  >
    <el-alert v-if="errorMessage" class="form-error" :title="errorMessage" type="error" show-icon :closable="false" />
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" scroll-to-error>
      <div class="form-section">基本信息</div>
      <div class="form-grid">
        <el-form-item label="所属站点" prop="project_id" :error="fieldErrors.project_id" required>
          <ProjectOptionsSelect
            v-model="form.project_id"
            :line="line"
            :current-project="currentProject"
            placeholder="搜索全部项目，已撤场项目不可选"
          />
        </el-form-item>
        <el-form-item label="投入类型" prop="investment_type" :error="fieldErrors.investment_type" required>
          <BusinessTypeSelect
            v-model="form.investment_type"
            scope="investment"
            :current="currentType"
            placeholder="请选择投入类型"
          />
        </el-form-item>
        <el-form-item label="金额" prop="amount" :error="fieldErrors.amount" required>
          <el-input v-model="form.amount" placeholder="非负，最多两位小数，如 8000.00" />
        </el-form-item>
        <el-form-item label="付款日期" prop="paid_date" :error="fieldErrors.paid_date">
          <el-date-picker v-model="form.paid_date" type="date" value-format="YYYY-MM-DD" placeholder="选填，用于现金流与对账" />
        </el-form-item>
      </div>
      <p class="form-tip">投入是项目成本台账：只出不进，没有结算周期，也不关联合同。</p>

      <PartyFields :form="form" :field-errors="fieldErrors" reference-placeholder="选填，如付款凭证号" />

      <div class="form-section">备注</div>
      <el-form-item prop="remark" :error="fieldErrors.remark">
        <el-input
          v-model="form.remark"
          type="textarea"
          :rows="3"
          resize="vertical"
          placeholder="选填，可输入换行与连续空格；列表仅展示前 50 字"
        />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">
        {{ saving ? '正在保存…' : editing ? '保存修改' : '创建投入' }}
      </el-button>
    </template>
  </el-dialog>
</template>
