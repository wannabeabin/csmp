<script setup>
import { computed, onMounted, ref } from 'vue'
import { Refresh, Search } from '@element-plus/icons-vue'

import { getContractExpiryWarning } from '@/api/warnings'
import { getErrorMessage } from '@/utils/errors'
import {
  DEFAULT_WARNING_DAYS,
  isExpired,
  remainingDaysTagType,
  remainingDaysText,
  validateWarningDays,
  WARNING_DAYS_PRESETS,
  warningSummary,
} from '@/utils/warning-params'

const days = ref(DEFAULT_WARNING_DAYS)
const appliedDays = ref(DEFAULT_WARNING_DAYS)
const rows = ref([])
const summary = ref(warningSummary(null))
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const listError = ref('')
const dayError = ref('')
let requestSequence = 0

const expiredCount = computed(() => rows.value.filter((row) => isExpired(row.remaining_days)).length)

async function loadWarning() {
  const sequence = ++requestSequence
  loading.value = true
  listError.value = ''
  try {
    const data = await getContractExpiryWarning({
      days: appliedDays.value,
      page: page.value,
      page_size: pageSize.value,
    })
    if (sequence !== requestSequence) return
    rows.value = data.list || []
    summary.value = warningSummary(data)
  } catch (error) {
    if (sequence !== requestSequence) return
    rows.value = []
    summary.value = warningSummary(null)
    listError.value = getErrorMessage(error, '到期预警加载失败')
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function applyDays() {
  const message = validateWarningDays(days.value)
  if (message) {
    dayError.value = message
    return
  }
  dayError.value = ''
  appliedDays.value = Number(days.value)
  page.value = 1
  void loadWarning()
}

function pickPreset(value) {
  days.value = value
  applyDays()
}

function resetDays() {
  days.value = DEFAULT_WARNING_DAYS
  applyDays()
}

function handlePageChange(value) {
  page.value = value
  void loadWarning()
}

function handleSizeChange(value) {
  pageSize.value = value
  page.value = 1
  void loadWarning()
}

onMounted(loadWarning)
</script>

<template>
  <section>
    <div class="page-heading">
      <div>
        <h1>到期预警</h1>
        <p>汽车与单车合并的进行中合同：结束日期在「今天 + N 天」以内的都必须处理，已过期的排在最前</p>
      </div>
      <div class="page-actions">
        <el-button :icon="Refresh" @click="resetDays">恢复默认 60 天</el-button>
      </div>
    </div>

    <div class="content-card filter-panel">
      <div class="filter-grid cols-3">
        <div class="filter-item">
          <label>预警天数（0 ~ 3650）</label>
          <el-input-number v-model="days" :min="0" :max="3650" :step="1" step-strictly controls-position="right" />
          <p v-if="dayError" class="filter-error">{{ dayError }}</p>
        </div>
        <div class="filter-item">
          <label>常用区间</label>
          <div class="preset-row">
            <el-button
              v-for="preset in WARNING_DAYS_PRESETS"
              :key="preset"
              size="small"
              :type="appliedDays === preset ? 'primary' : 'default'"
              @click="pickPreset(preset)"
            >
              {{ preset }} 天
            </el-button>
          </div>
        </div>
      </div>
      <div class="filter-footer">
        <span class="filter-hint">
          到期当天一定出现；剩余天数为负表示合同已过结束日期但状态仍未闭环，界面显示「已过期 N 天」。
        </span>
        <div class="filter-buttons">
          <el-button type="primary" :icon="Search" @click="applyDays">查询</el-button>
        </div>
      </div>
    </div>

    <div class="content-card summary-card">
      <div class="summary-item">
        <span class="summary-label">预警区间</span>
        <strong class="summary-value">{{ summary.warning_days }}<small>天</small></strong>
      </div>
      <div class="summary-item">
        <span class="summary-label">合计（合同-小区行）</span>
        <strong class="summary-value">{{ summary.total_count }}<small>条</small></strong>
      </div>
      <div class="summary-item">
        <span class="summary-label">汽车</span>
        <strong class="summary-value">{{ summary.car_count }}<small>条</small></strong>
      </div>
      <div class="summary-item">
        <span class="summary-label">单车</span>
        <strong class="summary-value">{{ summary.bike_count }}<small>条</small></strong>
      </div>
      <p class="summary-note">本页已过期 {{ expiredCount }} 条 · 计数按合同-小区副本行，不是按合同编号去重</p>
    </div>

    <div class="content-card table-card">
      <div class="table-toolbar">
        <strong>预警列表</strong>
        <span>共 {{ summary.total_count }} 条 · 按剩余天数升序（负数最前），同日按车辆类型、合同编号、小区ID</span>
      </div>
      <el-alert v-if="listError" class="table-error" :title="listError" type="error" show-icon :closable="false">
        <el-button size="small" @click="loadWarning">重新加载</el-button>
      </el-alert>
      <el-table
        v-loading="loading"
        class="project-table"
        :data="rows"
        :row-key="(row) => `${row.vehicle_type}-${row.contract_code}-${row.project_id}`"
        empty-text="该区间内没有需要处理的进行中合同"
      >
        <el-table-column prop="vehicle_type" label="车辆类型" width="100" align="center">
          <template #default="{ row }">
            <el-tag :type="row.vehicle_type === '汽车' ? 'primary' : 'info'" effect="plain" size="small">
              {{ row.vehicle_type }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="project_id" label="小区ID" width="140" fixed="left">
          <template #default="{ row }">
            <span class="project-name">{{ row.project_id }}</span>
            <small class="cell-sub">{{ row.project_name }}</small>
          </template>
        </el-table-column>
        <el-table-column prop="contract_code" label="合同编号" min-width="150">
          <template #default="{ row }">{{ row.contract_code }}</template>
        </el-table-column>
        <el-table-column prop="contract_name" label="合同名称" min-width="180">
          <template #default="{ row }">{{ row.contract_name }}</template>
        </el-table-column>
        <el-table-column prop="contract_type_name" label="合同类型" width="110" />
        <el-table-column prop="end_date" label="结束日期" width="120" />
        <el-table-column prop="remaining_days" label="剩余天数" width="130" align="center">
          <template #default="{ row }">
            <el-tag :type="remainingDaysTagType(row.remaining_days)" effect="light" class="status-tag">
              {{ remainingDaysText(row.remaining_days) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100" align="center">
          <template #default="{ row }">{{ row.status }}</template>
        </el-table-column>
        <el-table-column prop="party_b" label="乙方" min-width="150">
          <template #default="{ row }">{{ row.party_b }}</template>
        </el-table-column>
      </el-table>
      <div class="pagination-bar">
        <el-pagination
          background
          :current-page="page"
          :page-size="pageSize"
          :page-sizes="[10, 20, 50, 100, 200]"
          :total="summary.total_count"
          layout="total, sizes, prev, pager, next, jumper"
          @current-change="handlePageChange"
          @size-change="handleSizeChange"
        />
      </div>
    </div>
  </section>
</template>

<style scoped>
.preset-row { display: flex; flex-wrap: wrap; gap: 8px; }
.preset-row .el-button + .el-button { margin-left: 0; }
.filter-error { margin: 6px 0 0; color: #d92d20; font-size: 12px; }
</style>
