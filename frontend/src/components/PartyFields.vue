<script setup>
import { nextTick, ref } from 'vue'

import BusinessPartnerSelect from '@/components/BusinessPartnerSelect.vue'
import { applyPartnerToParty, PARTY_BANK_LIMITS } from '@/utils/party-fields'

// 收付方六列 + 付款方式/流水号：结算与投入规则完全同构（CS-09、ST-09 ~ ST-12、IV-08），
// 因此共用同一份字段区块，避免两张表单各写一遍长度与布局。
// BP-07：每个收付方前面加一个「从往来单位带入」下拉，选中后填三列文本，仍可手改。
const props = defineProps({
  form: { type: Object, required: true },
  fieldErrors: { type: Object, default: () => ({}) },
  // 流水号占位提示按业务线不同：结算强调付款流水，投入强调采购/施工付款凭证
  referencePlaceholder: { type: String, default: '选填，自由文本' },
})
const form = props.form
const limits = PARTY_BANK_LIMITS

// 下拉是「带入动作」而不是绑定字段：选完立即清空选中值，三列文本才是唯一真源。
// 这样手改名称、编辑回显都不会与下拉选中值互相打架。
const payeePartnerId = ref(null)
const payerPartnerId = ref(null)

function handlePick(prefix, item, modelRef) {
  applyPartnerToParty(form, prefix, item)
  void nextTick(() => {
    modelRef.value = null
  })
}
</script>

<template>
  <div class="form-section">收款方</div>
  <div class="form-grid">
    <el-form-item class="span-2" label="从往来单位带入">
      <BusinessPartnerSelect
        v-model="payeePartnerId"
        placeholder="搜索启用的往来单位，选中后带入收款方名称、开户行与账号"
        @select="(item) => handlePick('payee', item, payeePartnerId)"
      />
    </el-form-item>
    <el-form-item label="收款方名称" prop="payee_name" :error="fieldErrors.payee_name">
      <el-input v-model="form.payee_name" :maxlength="limits.payee_name" placeholder="选填，可直接手填" />
    </el-form-item>
    <el-form-item label="收款方开户行" prop="payee_bank_name" :error="fieldErrors.payee_bank_name">
      <el-input v-model="form.payee_bank_name" :maxlength="limits.payee_bank_name" placeholder="选填" />
    </el-form-item>
    <el-form-item label="收款方账号" prop="payee_bank_account" :error="fieldErrors.payee_bank_account">
      <el-input v-model="form.payee_bank_account" :maxlength="limits.payee_bank_account" placeholder="选填，不校验格式" />
    </el-form-item>
  </div>

  <div class="form-section">付款方</div>
  <div class="form-grid">
    <el-form-item class="span-2" label="从往来单位带入">
      <BusinessPartnerSelect
        v-model="payerPartnerId"
        placeholder="搜索启用的往来单位，选中后带入付款方名称、开户行与账号"
        @select="(item) => handlePick('payer', item, payerPartnerId)"
      />
    </el-form-item>
    <el-form-item label="付款方名称" prop="payer_name" :error="fieldErrors.payer_name">
      <el-input v-model="form.payer_name" :maxlength="limits.payer_name" placeholder="选填，可直接手填" />
    </el-form-item>
    <el-form-item label="付款方开户行" prop="payer_bank_name" :error="fieldErrors.payer_bank_name">
      <el-input v-model="form.payer_bank_name" :maxlength="limits.payer_bank_name" placeholder="选填" />
    </el-form-item>
    <el-form-item label="付款方账号" prop="payer_bank_account" :error="fieldErrors.payer_bank_account">
      <el-input v-model="form.payer_bank_account" :maxlength="limits.payer_bank_account" placeholder="选填，不校验格式" />
    </el-form-item>
  </div>

  <div class="form-section">付款信息</div>
  <div class="form-grid">
    <el-form-item label="付款方式" prop="payment_method" :error="fieldErrors.payment_method">
      <el-input v-model="form.payment_method" :maxlength="limits.payment_method" placeholder="如：银行转账 / 微信 / 支付宝 / 现金" />
    </el-form-item>
    <el-form-item label="付款流水号" prop="payment_reference" :error="fieldErrors.payment_reference">
      <el-input v-model="form.payment_reference" :maxlength="limits.payment_reference" :placeholder="referencePlaceholder" />
    </el-form-item>
  </div>
</template>
