<script setup>
import BusinessTypeSelect from '@/components/BusinessTypeSelect.vue'
import { CONTRACT_STATUSES } from '@/utils/contract-params'

// 合同业务字段区块：所属小区由调用方通过 #project 插槽提供，
// 单条新建/编辑与批量新增因此共用同一份字段清单与布局（字段口径见原文 5.2）。
const props = defineProps({
  form: { type: Object, required: true },
  fieldErrors: { type: Object, default: () => ({}) },
  // 编辑回显：当前合同类型可能已停用、不在可选结果里
  currentType: { type: Object, default: null },
})
const form = props.form
</script>

<template>
  <div class="form-section">基本信息</div>
  <div class="form-grid">
    <slot name="project" />
    <el-form-item label="合同编号" prop="contract_code" :error="fieldErrors.contract_code" required>
      <el-input v-model="form.contract_code" maxlength="50" placeholder="同一小区内唯一，不同小区可重复" />
    </el-form-item>
    <el-form-item label="合同名称" prop="contract_name" :error="fieldErrors.contract_name">
      <el-input v-model="form.contract_name" maxlength="200" placeholder="选填" />
    </el-form-item>
    <el-form-item label="合同类型" prop="contract_type" :error="fieldErrors.contract_type" required>
      <BusinessTypeSelect
        v-model="form.contract_type"
        scope="contract"
        :current="currentType"
        placeholder="请选择合同类型"
      />
    </el-form-item>
    <el-form-item label="状态" prop="status" :error="fieldErrors.status">
      <el-select v-model="form.status" placeholder="请选择状态">
        <el-option v-for="item in CONTRACT_STATUSES" :key="item" :label="item" :value="item" />
      </el-select>
    </el-form-item>
    <el-form-item label="设备数量（本小区）" prop="device_count" :error="fieldErrors.device_count">
      <el-input-number
        v-model="form.device_count"
        :min="0"
        :max="999999999"
        :precision="0"
        controls-position="right"
      />
    </el-form-item>
  </div>

  <div class="form-section">三方与日期</div>
  <div class="form-grid">
    <el-form-item label="甲方" prop="party_a" :error="fieldErrors.party_a">
      <el-input v-model="form.party_a" maxlength="100" placeholder="选填" />
    </el-form-item>
    <el-form-item label="乙方" prop="party_b" :error="fieldErrors.party_b">
      <el-input v-model="form.party_b" maxlength="100" placeholder="选填" />
    </el-form-item>
    <el-form-item label="丙方" prop="party_c" :error="fieldErrors.party_c">
      <el-input v-model="form.party_c" maxlength="100" placeholder="选填" />
    </el-form-item>
    <el-form-item label="押金金额（本小区）" prop="deposit_amount" :error="fieldErrors.deposit_amount">
      <el-input v-model="form.deposit_amount" placeholder="无押金填 0.00" />
    </el-form-item>
    <el-form-item label="签订日期" prop="sign_date" :error="fieldErrors.sign_date">
      <el-date-picker v-model="form.sign_date" type="date" value-format="YYYY-MM-DD" placeholder="选填" />
    </el-form-item>
    <el-form-item label="开始日期" prop="start_date" :error="fieldErrors.start_date">
      <el-date-picker v-model="form.start_date" type="date" value-format="YYYY-MM-DD" placeholder="选填" />
    </el-form-item>
    <el-form-item label="结束日期" prop="end_date" :error="fieldErrors.end_date" required>
      <el-date-picker
        v-model="form.end_date"
        type="date"
        value-format="YYYY-MM-DD"
        placeholder="默认 2099-12-31（长期有效）"
      />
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
</template>
