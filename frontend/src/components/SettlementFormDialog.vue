<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import { createSettlement, updateSettlement } from '@/api/settlements'
import BusinessTypeSelect from '@/components/BusinessTypeSelect.vue'
import PartyFields from '@/components/PartyFields.vue'
import ProjectOptionsSelect from '@/components/ProjectOptionsSelect.vue'
import { getErrorMessage, getFieldErrors } from '@/utils/errors'
import { partyFieldRules } from '@/utils/party-fields'
import {
  buildSettlementPayload,
  DEPOSIT_REFUND_HINT,
  isDepositFeeType,
  settlementAmountError,
  settlementDepositError,
  settlementFormDefaults,
  settlementPaidDateError,
  settlementPeriodError,
  validateSettlementForm,
} from '@/utils/settlement-params'

const props = defineProps({
  line: { type: String, required: true },
  settlement: { type: Object, default: null },
})
const emit = defineEmits(['saved'])
const visible = defineModel({ type: Boolean, default: false })
const formRef = ref()
const saving = ref(false)
const errorMessage = ref('')
const fieldErrors = ref({})
// 费用类型名称：CT-11 的押金规则只按名称「押金」识别，需要跟着下拉选择一起更新
const feeTypeName = ref('')
const editing = computed(() => Boolean(props.settlement?.id))
const lineName = computed(() => (props.line === 'car' ? '汽车' : '单车'))
const title = computed(() => `${editing.value ? '编辑' : '新建'}${lineName.value}结算`)
const isDeposit = computed(() => isDepositFeeType(feeTypeName.value))

const currentProject = computed(() =>
  props.settlement?.project_id
    ? {
        project_id: props.settlement.project_id,
        project_name: props.settlement.project_name || props.settlement.project_id,
        status: '运营中',
      }
    : null,
)
const currentType = computed(() =>
  props.settlement?.fee_type
    ? { id: props.settlement.fee_type, name: props.settlement.fee_type_name }
    : null,
)

const form = reactive(settlementFormDefaults())

const rules = {
  project_id: [{ required: true, message: '请选择所属小区', trigger: 'change' }],
  period_start: [{ required: true, message: '请选择结算开始日期', trigger: 'change' }],
  period_end: [
    { required: true, message: '请选择结算结束日期', trigger: 'change' },
    {
      validator: (_rule, _value, callback) => {
        const message = settlementPeriodError(form)
        return message ? callback(new Error(message)) : callback()
      },
      trigger: 'change',
    },
  ],
  fee_type: [{ required: true, message: '请选择费用类型', trigger: 'change' }],
  amount: [
    { required: true, message: '请输入金额，无金额填 0.00', trigger: 'blur' },
    {
      validator: (_rule, _value, callback) => {
        const message = settlementAmountError(form) || settlementDepositError(form, feeTypeName.value)
        return message ? callback(new Error(message)) : callback()
      },
      trigger: 'blur',
    },
  ],
  paid_date: [
    {
      validator: (_rule, _value, callback) => {
        const message = settlementPaidDateError(form)
        return message ? callback(new Error(message)) : callback()
      },
      trigger: 'change',
    },
  ],
  ...partyFieldRules(),
}

function resetForm() {
  const source = props.settlement || {}
  Object.assign(form, settlementFormDefaults(), {
    project_id: source.project_id || '',
    contract_code: source.contract_code || '',
    period_start: source.period_start || null,
    period_end: source.period_end || null,
    fee_type: source.fee_type ?? null,
    amount: source.amount ?? settlementFormDefaults().amount,
    is_paid: Boolean(source.is_paid),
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
  feeTypeName.value = source.fee_type_name || ''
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
// ST-13：未付时付款日期必须为空，切换开关时一并清空，避免提交后被后端拒绝
watch(
  () => form.is_paid,
  (isPaid) => {
    if (!isPaid) form.paid_date = null
    void revalidate('paid_date')
  },
)

async function revalidate(field) {
  try {
    await formRef.value?.validateField(field)
  } catch {
    // 校验结果已显示在对应控件下方，无需额外提示
  }
}

function handleTypeSelect(item) {
  feeTypeName.value = item?.name || ''
  // 换成押金或从押金换走时，金额规则随之变化，立即复核
  void revalidate('amount')
}

async function submit() {
  if (saving.value) return
  const valid = await formRef.value?.validate().catch(() => false)
  const preflight = validateSettlementForm(form, feeTypeName.value)
  if (!valid || Object.keys(preflight).length) {
    fieldErrors.value = { ...fieldErrors.value, ...preflight }
    if (!errorMessage.value) errorMessage.value = '请检查表单中的错误'
    return
  }

  saving.value = true
  errorMessage.value = ''
  fieldErrors.value = {}
  try {
    const payload = buildSettlementPayload(form)
    const result = editing.value
      ? await updateSettlement(props.line, props.settlement.id, payload)
      : await createSettlement(props.line, payload)
    ElMessage.success(editing.value ? '结算保存成功' : '结算创建成功')
    visible.value = false
    emit('saved', result)
  } catch (error) {
    fieldErrors.value = getFieldErrors(error)
    const hasFieldErrors = Object.keys(fieldErrors.value).length > 0
    errorMessage.value = hasFieldErrors && !error.response?.data?.error
      ? '请检查表单中的错误'
      : getErrorMessage(error, '结算保存失败')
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
    width="820px"
    top="4vh"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
  >
    <el-alert v-if="errorMessage" class="form-error" :title="errorMessage" type="error" show-icon :closable="false" />
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" scroll-to-error>
      <div class="form-section">基本信息</div>
      <div class="form-grid">
        <el-form-item label="所属小区" prop="project_id" :error="fieldErrors.project_id" required>
          <ProjectOptionsSelect
            v-model="form.project_id"
            :line="line"
            :current-project="currentProject"
            placeholder="搜索全部项目，已撤场项目不可选"
          />
        </el-form-item>
        <el-form-item label="合同编号" prop="contract_code" :error="fieldErrors.contract_code">
          <el-input v-model="form.contract_code" maxlength="50" placeholder="留空表示按项目整体结算" />
        </el-form-item>
        <el-form-item label="费用类型" prop="fee_type" :error="fieldErrors.fee_type" required>
          <BusinessTypeSelect
            v-model="form.fee_type"
            scope="settlement"
            :current="currentType"
            placeholder="请选择结算费用类型"
            @select="handleTypeSelect"
          />
        </el-form-item>
      </div>
      <p class="form-tip">
        合同按「小区 + 合同编号」定位：编号必须属于所选小区，否则保存时会被拒绝；同一编号在不同小区可重复。
      </p>

      <div class="form-section">结算周期与金额</div>
      <div class="form-grid">
        <el-form-item label="结算开始日期" prop="period_start" :error="fieldErrors.period_start" required>
          <el-date-picker v-model="form.period_start" type="date" value-format="YYYY-MM-DD" placeholder="必填" />
        </el-form-item>
        <el-form-item label="结算结束日期" prop="period_end" :error="fieldErrors.period_end" required>
          <el-date-picker v-model="form.period_end" type="date" value-format="YYYY-MM-DD" placeholder="不得早于开始日期" />
        </el-form-item>
        <el-form-item
          :label="isDeposit ? '金额（当前押金余额）' : '金额'"
          prop="amount"
          :error="fieldErrors.amount"
          required
        >
          <el-input v-model="form.amount" placeholder="非负，最多两位小数，如 8000.00" />
        </el-form-item>
        <el-form-item label="是否已付" prop="is_paid" :error="fieldErrors.is_paid">
          <el-switch v-model="form.is_paid" active-text="已付" inactive-text="未付" />
        </el-form-item>
        <el-form-item label="付款日期" prop="paid_date" :error="fieldErrors.paid_date" :required="form.is_paid">
          <el-date-picker
            v-model="form.paid_date"
            type="date"
            value-format="YYYY-MM-DD"
            :disabled="!form.is_paid"
            :placeholder="form.is_paid ? '已付时必填' : '未付时不可填写'"
          />
        </el-form-item>
      </div>
      <p class="form-tip">周期结束不得早于开始；已付必须有付款日期，未付时付款日期留空。</p>

      <el-alert
        v-if="isDeposit"
        class="form-error"
        type="info"
        show-icon
        :closable="false"
        title="押金结算：金额表示当前实际押着的钱；未付时金额必须为 0；退还时把金额改为 0 即可，不新增记录。"
      />

      <PartyFields :form="form" :field-errors="fieldErrors" reference-placeholder="选填，如银行回单号" />

      <div class="form-section">备注</div>
      <el-form-item prop="remark" :error="fieldErrors.remark">
        <el-input
          v-model="form.remark"
          type="textarea"
          :rows="3"
          resize="vertical"
          :placeholder="isDeposit ? DEPOSIT_REFUND_HINT : '选填，可输入换行与连续空格；列表仅展示前 50 字'"
        />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">
        {{ saving ? '正在保存…' : editing ? '保存修改' : '创建结算' }}
      </el-button>
    </template>
  </el-dialog>
</template>
