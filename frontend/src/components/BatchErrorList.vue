<script setup>
import { computed } from 'vue'

// 批量失败的逐条明细（原文 8 章错误体）：新增按 project_id、更新按 id + project_id。
// 一条都不吞：后端给几条就展示几条。
const props = defineProps({
  rows: { type: Array, default: () => [] },
  title: { type: String, default: '逐条错误' },
})
const hasId = computed(() => props.rows.some((row) => row.id !== null && row.id !== undefined))
</script>

<template>
  <div v-if="rows.length" class="batch-error">
    <div class="batch-error-title">{{ title }}（{{ rows.length }} 条）</div>
    <el-table :data="rows" size="small" border class="batch-error-table">
      <el-table-column v-if="hasId" prop="id" label="记录ID" width="90" />
      <el-table-column prop="project_id" label="小区ID" min-width="130" />
      <el-table-column label="明细" min-width="280">
        <template #default="{ row }">
          <ul v-if="row.details.length" class="batch-error-details">
            <li v-for="(line, index) in row.details" :key="index">{{ line }}</li>
          </ul>
          <span v-else class="batch-error-empty">（后端未给出字段明细）</span>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<style scoped>
.batch-error {
  margin: 0 0 18px;
}
.batch-error-title {
  margin-bottom: 8px;
  color: #b42318;
  font-size: 12px;
  font-weight: 650;
}
.batch-error-table {
  width: 100%;
}
.batch-error-details {
  margin: 0;
  padding-left: 16px;
  color: #b42318;
  font-size: 12px;
  line-height: 1.7;
}
.batch-error-empty {
  color: #98a2b3;
  font-size: 12px;
}
</style>
