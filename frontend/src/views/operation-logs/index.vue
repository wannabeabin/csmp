<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Download, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'

import { getLogTables, getOperationLog, getOperationLogs } from '@/api/operation-logs'
import { getUserOptions } from '@/api/projects'
import { downloadFile } from '@/utils/download'
import { getErrorMessage } from '@/utils/errors'
import { formatDateTime } from '@/utils/format'
import {
  actionLabel,
  actionTag,
  buildLogParams,
  formatChangeRows,
  isMaskedPasswordField,
  LOG_ACTION_OPTIONS,
  logFormDefaults,
  recordIdError,
} from '@/utils/operation-log-params'

const filters = reactive(logFormDefaults())
const appliedFilters = ref({ ...logFormDefaults() })
const ordering = ref('-created_at')
const rows = ref([])
const count = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const listError = ref('')
const exporting = ref(false)
const filterError = ref('')
const tableOptions = ref([])
const tableUnavailable = ref(false)
const tableLoading = ref(false)
const userOptions = ref([])
const userLoading = ref(false)
const detailVisible = ref(false)
const detail = ref(null)
let requestSequence = 0
let searchTimer

const tableLabelMap = computed(() => {
  const map = {}
  for (const item of tableOptions.value) map[item.value] = item.label
  return map
})

function tableLabel(value) {
  return tableLabelMap.value[value] || value
}

async function loadLogTables() {
  tableLoading.value = true
  try {
    const data = await getLogTables()
    tableOptions.value = data.items
    tableUnavailable.value = data.unavailable
    if (data.truncated) ElMessage.warning({ message: '结果过多，请输入关键词缩小范围', grouping: true })
  } catch (error) {
    tableOptions.value = []
    tableUnavailable.value = true
    ElMessage.error(getErrorMessage(error, '日志表名加载失败'))
  } finally {
    tableLoading.value = false
  }
}

async function loadUsers(keyword = '') {
  userLoading.value = true
  try {
    const data = await getUserOptions(keyword)
    userOptions.value = data.items
    if (data.truncated) ElMessage.warning({ message: '结果过多，请输入关键词缩小范围', grouping: true })
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '操作人下拉加载失败'))
  } finally {
    userLoading.value = false
  }
}

function remoteUsers(keyword) {
  window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => loadUsers(keyword), 300)
}

async function loadLogs() {
  const sequence = ++requestSequence
  loading.value = true
  listError.value = ''
  try {
    const data = await getOperationLogs({
      ...appliedFilters.value,
      ordering: ordering.value,
      page: page.value,
      page_size: pageSize.value,
    })
    if (sequence !== requestSequence) return
    rows.value = data.results
    count.value = data.count
  } catch (error) {
    if (sequence !== requestSequence) return
    rows.value = []
    count.value = 0
    listError.value = getErrorMessage(error, '操作日志加载失败')
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function applyFilters() {
  const message = recordIdError(filters.record_id, filters.table_name)
  if (message) {
    filterError.value = message
    return
  }
  filterError.value = ''
  appliedFilters.value = { ...filters }
  page.value = 1
  void loadLogs()
}

function resetFilters() {
  Object.assign(filters, logFormDefaults())
  ordering.value = '-created_at'
  filterError.value = ''
  applyFilters()
}

function handleSortChange({ prop, order }) {
  ordering.value = prop && order ? `${order === 'descending' ? '-' : ''}${prop}` : '-created_at'
  page.value = 1
  void loadLogs()
}

function handlePageChange(value) {
  page.value = value
  void loadLogs()
}

function handleSizeChange(value) {
  pageSize.value = value
  page.value = 1
  void loadLogs()
}

async function openDetail(row) {
  detailVisible.value = true
  detail.value = row
  try {
    // 列表元素与详情同构；再取一次，避免列表省略的字段（如 changes 明细）缺失
    detail.value = await getOperationLog(row.id)
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '日志详情加载失败'))
  }
}

const detailChangeRows = computed(() => formatChangeRows(detail.value?.changes))

async function exportLogs() {
  if (exporting.value) return
  const message = recordIdError(appliedFilters.value.record_id, appliedFilters.value.table_name)
  if (message) {
    ElMessage.warning(message)
    return
  }
  exporting.value = true
  try {
    const params = buildLogParams(
      { ...appliedFilters.value, ordering: ordering.value },
      { paginate: false },
    )
    const filename = await downloadFile('/operation-logs/export-excel/', {
      params,
      fallbackFilename: '操作日志导出.xlsx',
    })
    ElMessage.success(`已下载 ${filename}`)
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '日志导出失败'))
  } finally {
    exporting.value = false
  }
}

onMounted(() => {
  void loadLogTables()
  void loadLogs()
})
</script>

<template>
  <section>
    <div class="page-heading">
      <div>
        <h1>操作日志</h1>
        <p>仅超级管理员可见：所有业务写入的统一出口，只读；回答「这条记录是怎么变成现在这样的」</p>
      </div>
      <div class="page-actions">
        <el-button :icon="Download" :loading="exporting" @click="exportLogs">
          {{ exporting ? '正在导出…' : '导出 Excel' }}
        </el-button>
      </div>
    </div>

    <el-alert
      v-if="tableUnavailable"
      class="table-error"
      type="warning"
      show-icon
      :closable="false"
      title="表名下拉不可用：后端未提供 /api/meta/log-tables/"
    >
      前端不硬编码表名清单（LG-13），此情况下请手动输入物理表名（如 car_contracts）；已登记为 F-59。
    </el-alert>

    <div class="content-card filter-panel">
      <div class="filter-grid cols-3">
        <div class="filter-item">
          <label>表名</label>
          <el-select
            v-if="!tableUnavailable"
            v-model="filters.table_name"
            clearable
            filterable
            :loading="tableLoading"
            placeholder="全部业务表"
          >
            <el-option v-for="item in tableOptions" :key="item.value" :label="item.label" :value="item.value">
              <span>{{ item.label }}</span>
              <span class="option-username">{{ item.value }}</span>
            </el-option>
          </el-select>
          <el-input v-else v-model="filters.table_name" clearable placeholder="物理表名，如 car_contracts" />
        </div>
        <div class="filter-item">
          <label>记录ID</label>
          <el-input v-model="filters.record_id" clearable placeholder="正整数，须与表名同时使用" />
        </div>
        <div class="filter-item">
          <label>动作</label>
          <el-select v-model="filters.action" clearable placeholder="全部动作">
            <el-option v-for="item in LOG_ACTION_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </div>
        <div class="filter-item">
          <label>操作人</label>
          <el-select
            v-model="filters.user"
            clearable
            filterable
            remote
            :remote-method="remoteUsers"
            :loading="userLoading"
            placeholder="搜索并选择用户名"
            @visible-change="(value) => value && loadUsers('')"
          >
            <el-option v-for="item in userOptions" :key="item.id" :label="item.name || item.username" :value="item.id">
              <span>{{ item.name || item.username }}</span>
              <span class="option-username">{{ item.username }}</span>
            </el-option>
          </el-select>
        </div>
        <div class="filter-item">
          <label>时间范围</label>
          <el-date-picker
            v-model="filters.created_range"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            unlink-panels
          />
        </div>
        <div class="filter-item">
          <label>关键词</label>
          <el-input
            v-model="filters.search"
            clearable
            placeholder="用户名、描述、IP"
            @keyup.enter="applyFilters"
            @clear="applyFilters"
          />
        </div>
      </div>
      <p v-if="filterError" class="filter-error">{{ filterError }}</p>
      <div class="filter-footer">
        <span class="filter-hint">
          记录ID 必须与表名一起使用（LG-12）；时间范围两端都含当日；导出复用当前筛选，不受分页影响。
        </span>
        <div class="filter-buttons">
          <el-button :icon="Refresh" @click="resetFilters">重置</el-button>
          <el-button type="primary" :icon="Search" @click="applyFilters">查询</el-button>
        </div>
      </div>
    </div>

    <div class="content-card table-card">
      <div class="table-toolbar">
        <strong>日志列表</strong>
        <span>共 {{ count }} 条 · 默认按时间倒序 · 日志只读，不提供新增/修改/删除</span>
      </div>
      <el-alert v-if="listError" class="table-error" :title="listError" type="error" show-icon :closable="false">
        <el-button size="small" @click="loadLogs">重新加载</el-button>
      </el-alert>
      <el-table
        v-loading="loading"
        class="project-table"
        :data="rows"
        row-key="id"
        empty-text="暂无符合条件的操作日志"
        @sort-change="handleSortChange"
      >
        <el-table-column prop="created_at" label="操作时间" width="170" sortable="custom">
          <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="username" label="操作人" width="130">
          <template #default="{ row }">{{ row.username }}</template>
        </el-table-column>
        <el-table-column prop="action" label="动作" width="110" sortable="custom">
          <template #default="{ row }">
            <el-tag :type="actionTag(row.action)" effect="light" size="small">{{ actionLabel(row.action) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="table_name" label="表名" min-width="180">
          <template #default="{ row }">
            <span>{{ tableLabel(row.table_name) }}</span>
            <small v-if="tableLabel(row.table_name) !== row.table_name" class="cell-sub">{{ row.table_name }}</small>
          </template>
        </el-table-column>
        <el-table-column prop="record_id" label="记录ID" width="100" align="right" />
        <el-table-column prop="record_desc" label="记录描述" min-width="200">
          <template #default="{ row }">{{ row.record_desc }}</template>
        </el-table-column>
        <el-table-column prop="ip_address" label="IP" width="140">
          <template #default="{ row }">{{ row.ip_address }}</template>
        </el-table-column>
        <el-table-column label="操作" width="90" fixed="right" align="center">
          <template #default="{ row }">
            <el-button text type="primary" @click="openDetail(row)">详情</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="pagination-bar">
        <el-pagination
          background
          :current-page="page"
          :page-size="pageSize"
          :page-sizes="[10, 20, 50, 100, 200]"
          :total="count"
          layout="total, sizes, prev, pager, next, jumper"
          @current-change="handlePageChange"
          @size-change="handleSizeChange"
        />
      </div>
    </div>

    <el-dialog v-model="detailVisible" class="form-dialog" title="日志详情" width="760px">
      <el-descriptions v-if="detail" class="detail-descriptions" :column="2" border>
        <el-descriptions-item label="操作时间">{{ formatDateTime(detail.created_at) }}</el-descriptions-item>
        <el-descriptions-item label="操作人">{{ detail.username }}</el-descriptions-item>
        <el-descriptions-item label="动作">{{ actionLabel(detail.action) }}</el-descriptions-item>
        <el-descriptions-item label="表名">
          <template v-if="tableLabel(detail.table_name) !== detail.table_name">
            {{ tableLabel(detail.table_name) }}（{{ detail.table_name }}）
          </template>
          <template v-else>{{ detail.table_name }}</template>
        </el-descriptions-item>
        <el-descriptions-item label="记录ID">{{ detail.record_id }}</el-descriptions-item>
        <el-descriptions-item label="IP">{{ detail.ip_address }}</el-descriptions-item>
        <el-descriptions-item label="记录描述" :span="2">{{ detail.record_desc }}</el-descriptions-item>
      </el-descriptions>

      <div class="form-section">变更内容</div>
      <p v-if="!detailChangeRows.length" class="form-tip">
        {{ detail?.action === 'create'
          ? '新建记录：changes 为 null（LG-04），不记录字段明细。'
          : detail?.action === 'delete'
            ? '删除记录：changes 为删除前快照。'
            : '本条日志没有字段级变更明细。' }}
      </p>
      <el-table v-else class="change-table" :data="detailChangeRows" size="small" border>
        <el-table-column prop="field" label="字段" width="180" />
        <el-table-column prop="old" label="原值" min-width="200">
          <template #default="{ row }">
            <span class="detail-pre">{{ row.old }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="new" label="新值" min-width="200">
          <template #default="{ row }">
            <span class="detail-pre">{{ row.new }}</span>
            <small v-if="isMaskedPasswordField(row.field)" class="cell-sub">密码已脱敏为 ***，不记录哈希或明文</small>
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <el-button @click="detailVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.option-username { float: right; color: #98a2b3; font-size: 11px; }
.filter-error { margin: 10px 0 0; color: #d92d20; font-size: 12px; }
.detail-pre { white-space: pre-wrap; word-break: break-word; }
.change-table { margin-bottom: 8px; }
</style>
