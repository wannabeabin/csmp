<script setup>
import { computed } from 'vue'

import { parseTypeReferenceError } from '@/utils/business-type-params'

// BT-08：类型删除被拒时展示引用合计与分布，不只给一句「请改为停用」。
const props = defineProps({
  message: { type: String, default: '' },
})
const visible = defineModel({ type: Boolean, default: false })
const parsed = computed(() => parseTypeReferenceError(props.message))
</script>

<template>
  <el-dialog v-model="visible" class="form-dialog" title="类型正在被引用，无法删除" width="520px">
    <p class="reference-summary">
      该类型已被
      <strong>{{ parsed.total }}</strong>
      条记录使用，请改为停用。
    </p>
    <el-table v-if="parsed.items.length" :data="parsed.items" size="small" class="reference-table" border>
      <el-table-column prop="label" label="引用的业务表" min-width="160" />
      <el-table-column prop="count" label="引用条数" width="110" align="right" />
    </el-table>
    <p v-else class="reference-fallback">{{ parsed.message }}</p>
    <p class="form-tip">
      引用口径为结算、投入、项目文件、杂项备查与合同共九张表；停用只影响新建时的下拉候选，历史记录保留原类型仍可编辑。
    </p>
    <template #footer>
      <el-button type="primary" @click="visible = false">知道了</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.reference-summary {
  margin: 0 0 14px;
  color: #475467;
  font-size: 13px;
  line-height: 1.8;
}
.reference-summary strong {
  color: #b42318;
  font-size: 16px;
}
.reference-fallback {
  margin: 0 0 14px;
  color: #b42318;
  font-size: 12px;
  line-height: 1.8;
}
.reference-table {
  margin-bottom: 8px;
}
</style>
