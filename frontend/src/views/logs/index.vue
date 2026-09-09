<template>
  <div class="page-container">
    <el-card class="filter-card" shadow="never">
      <el-form :inline="true" :model="filterForm" @submit.prevent>
        <el-form-item label="操作类型">
          <el-select v-model="filterForm.action" placeholder="全部" clearable style="width: 120px">
            <el-option v-for="opt in actionOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="表名">
          <el-select v-model="filterForm.table_name" placeholder="全部" clearable style="width: 140px">
            <el-option v-for="opt in tableOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="操作人">
          <el-input v-model="filterForm.search" placeholder="用户名/描述/IP" clearable style="width: 200px" @keyup.enter="loadList" />
        </el-form-item>
        <el-form-item label="日期">
          <el-date-picker
            v-model="filterForm.date_range"
            type="daterange"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            value-format="YYYY-MM-DD"
            style="width: 240px"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="loadList"><el-icon><Search /></el-icon>查询</el-button>
          <el-button @click="resetFilter"><el-icon><RefreshLeft /></el-icon>重置</el-button>
          <el-button type="success" :loading="exportLoading" @click="handleExport">
            <el-icon><Download /></el-icon>导出Excel
          </el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card shadow="never">
      <div class="table-toolbar">
        <div class="toolbar-left">
          <span style="color: #909399; font-size: 13px; line-height: 32px">操作日志记录所有增删改和文件操作，用于审计追溯</span>
        </div>
        <div class="toolbar-right">
          <span style="color: #909399; font-size: 13px">共 {{ total }} 条</span>
        </div>
      </div>

      <el-table :data="tableData" stripe v-loading="loading">
        <el-table-column prop="created_at" label="时间" width="160" align="center">
          <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="username" label="操作人" width="120" />
        <el-table-column label="操作" width="80" align="center">
          <template #default="{ row }">
            <el-tag :type="getActionTagType(row.action)" size="small">{{ row.action_display }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="table_name_display" label="模块" width="120" />
        <el-table-column prop="record_id" label="记录ID" width="80" align="center" />
        <el-table-column prop="record_desc" label="记录描述" min-width="200" show-overflow-tooltip />
        <el-table-column prop="ip_address" label="IP" width="130" />
        <el-table-column label="变更详情" width="100" align="center">
          <template #default="{ row }">
            <el-button v-if="row.changes" link type="primary" size="small" @click="showChanges(row)">查看</el-button>
            <span v-else style="color: #c0c4cc">—</span>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :page-sizes="[20, 50, 100]"
          :total="total"
          layout="total, sizes, prev, pager, next, jumper"
          @size-change="handleSizeChange"
          @current-change="handlePageChange"
        />
      </div>
    </el-card>

    <!-- 变更详情弹窗 -->
    <el-dialog v-model="changesVisible" title="变更详情" width="700px">
      <pre class="changes-json">{{ changesText }}</pre>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { getLogList, exportQueryExcel } from '@/api'
import { Search, RefreshLeft, Download } from '@element-plus/icons-vue'

const loading = ref(false)
const tableData = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)

const actionOptions = [
  { value: 'create', label: '新增' },
  { value: 'update', label: '修改' },
  { value: 'delete', label: '删除' },
  { value: 'upload', label: '文件上传' },
  { value: 'download', label: '文件下载' },
  { value: 'remove_file', label: '文件移除' },
]

const tableOptions = [
  { value: 'car_contracts', label: '汽车合同' },
  { value: 'bike_contracts', label: '单车合同' },
  { value: 'car_settlements', label: '汽车结算' },
  { value: 'bike_settlements', label: '单车结算' },
  { value: 'project_documents', label: '项目文件' },
  { value: 'miscellaneous_records', label: '杂项备查' },
  { value: 'business_partners', label: '往来单位' },
]

const filterForm = reactive({
  action: '',
  table_name: '',
  search: '',
  date_range: null,
})

const loadList = async () => {
  loading.value = true
  try {
    const params = {
      page: currentPage.value,
      page_size: pageSize.value,
    }
    if (filterForm.action) params.action = filterForm.action
    if (filterForm.table_name) params.table_name = filterForm.table_name
    if (filterForm.search) params.search = filterForm.search
    if (filterForm.date_range && filterForm.date_range.length === 2) {
      params.created_at__gte = filterForm.date_range[0] + ' 00:00:00'
      params.created_at__lte = filterForm.date_range[1] + ' 23:59:59'
    }

    const res = await getLogList(params)
    tableData.value = res.results || []
    total.value = res.count || 0
  } finally {
    loading.value = false
  }
}

const resetFilter = () => {
  filterForm.action = ''
  filterForm.table_name = ''
  filterForm.search = ''
  filterForm.date_range = null
  currentPage.value = 1
  loadList()
}

const handlePageChange = (p) => { currentPage.value = p; loadList() }
const handleSizeChange = (s) => { pageSize.value = s; currentPage.value = 1; loadList() }

const getActionTagType = (action) => {
  const map = { create: 'success', update: 'warning', delete: 'danger', upload: '', download: 'info', remove_file: 'info' }
  return map[action] || ''
}

const formatDateTime = (dt) => {
  if (!dt) return '—'
  return dt.replace('T', ' ').slice(0, 19)
}

// 变更详情
const changesVisible = ref(false)
const changesText = ref('')

const showChanges = (row) => {
  try {
    const parsed = JSON.parse(row.changes)
    changesText.value = JSON.stringify(parsed, null, 2)
  } catch {
    changesText.value = row.changes
  }
  changesVisible.value = true
}

// 导出Excel
const exportLoading = ref(false)
const handleExport = async () => {
  exportLoading.value = true
  try {
    const params = {
      action: filterForm.action,
      table_name: filterForm.table_name,
      search: filterForm.search,
    }
    if (filterForm.date_range && filterForm.date_range.length === 2) {
      params.created_at__gte = filterForm.date_range[0] + ' 00:00:00'
      params.created_at__lte = filterForm.date_range[1] + ' 23:59:59'
    }
    await exportQueryExcel('operation-logs', params, '操作日志导出')
    ElMessage.success('导出成功')
  } catch (e) {
    ElMessage.error('导出失败')
  } finally {
    exportLoading.value = false
  }
}

onMounted(() => {
  loadList()
})
</script>

<style scoped>
.page-container { min-height: 100%; }
.filter-card { margin-bottom: 16px; }
.filter-card :deep(.el-card__body) { padding: 16px 20px 0; }
.table-toolbar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; }
.pagination { margin-top: 16px; display: flex; justify-content: flex-end; }
.changes-json {
  background: #f5f7fa;
  border-radius: 4px;
  padding: 16px;
  font-size: 13px;
  line-height: 1.6;
  max-height: 400px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
