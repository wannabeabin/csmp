<script setup>
import { onMounted, reactive, ref } from 'vue'
import { Download, Plus, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { deleteMiscRecord, getMiscRecords } from '@/api/misc-records'
import BusinessTypeSelect from '@/components/BusinessTypeSelect.vue'
import MiscRecordFormDialog from '@/components/MiscRecordFormDialog.vue'
import UploadFileDialog from '@/components/UploadFileDialog.vue'
import { buildMiscRecordParams } from '@/utils/misc-record-params'
import { downloadFile } from '@/utils/download'
import { getErrorMessage } from '@/utils/errors'
import { hasLongRemark, truncateRemark } from '@/utils/format'

const emptyFilters = () => ({ search: '', record_type: null })
const filters = reactive(emptyFilters())
const appliedFilters = ref({})
const ordering = ref('')
const rows = ref([])
const count = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const listError = ref('')
const exporting = ref(false)
const formVisible = ref(false)
const editingRecord = ref(null)
const replaceVisible = ref(false)
const replaceTarget = ref(null)
const downloadingId = ref(null)
let requestSequence = 0

const replacePath = ref('')

async function loadRecords() {
  const sequence = ++requestSequence
  loading.value = true
  listError.value = ''
  try {
    const data = await getMiscRecords({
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
    listError.value = getErrorMessage(error, '杂项备查列表加载失败')
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function applyFilters() {
  appliedFilters.value = { ...filters }
  page.value = 1
  void loadRecords()
}

function resetFilters() {
  Object.assign(filters, emptyFilters())
  ordering.value = ''
  applyFilters()
}

function handleSortChange({ prop, order }) {
  ordering.value = prop && order ? `${order === 'descending' ? '-' : ''}${prop}` : ''
  page.value = 1
  void loadRecords()
}

function handlePageChange(value) {
  page.value = value
  void loadRecords()
}

function handleSizeChange(value) {
  pageSize.value = value
  page.value = 1
  void loadRecords()
}

function openCreate() {
  editingRecord.value = null
  formVisible.value = true
}

function openEdit(row) {
  editingRecord.value = { ...row }
  formVisible.value = true
}

function openReplace(row) {
  replaceTarget.value = { ...row }
  replacePath.value = `/misc-records/${row.id}/upload-file/`
  replaceVisible.value = true
}

function isCancel(error) {
  return error === 'cancel' || error === 'close'
}

async function removeRecord(row) {
  try {
    await ElMessageBox.confirm(
      `确定删除杂项备查「${row.title}」吗？删除后不可恢复，附件仅在无其他记录引用时清理。`,
      '删除杂项备查',
      {
        type: 'warning',
        confirmButtonText: '确认删除',
        confirmButtonClass: 'el-button--danger',
        cancelButtonText: '取消',
      },
    )
    await deleteMiscRecord(row.id)
    ElMessage.success('杂项备查已删除')
    if (rows.value.length === 1 && page.value > 1) page.value -= 1
    await loadRecords()
  } catch (error) {
    if (!isCancel(error)) ElMessage.error(getErrorMessage(error, '杂项备查删除失败'))
  }
}

function handleSaved() {
  void loadRecords()
}

function handleUploaded() {
  void loadRecords()
}

async function exportRecords() {
  if (exporting.value) return
  exporting.value = true
  try {
    const params = buildMiscRecordParams(
      { ...appliedFilters.value, ordering: ordering.value },
      { paginate: false },
    )
    const filename = await downloadFile('/misc-records/export-excel/', {
      params,
      fallbackFilename: '杂项备查导出.xlsx',
    })
    ElMessage.success(`已下载 ${filename}`)
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '杂项备查导出失败'))
  } finally {
    exporting.value = false
  }
}

async function downloadAttachment(row) {
  if (downloadingId.value) return
  downloadingId.value = row.id
  try {
    const filename = await downloadFile(`/misc-records/${row.id}/download-file/`, {
      fallbackFilename: row.file_name || '杂项备查附件',
    })
    ElMessage.success(`已下载 ${filename}`)
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '附件下载失败'))
  } finally {
    downloadingId.value = null
  }
}

function partyText(row) {
  return [row.party_a, row.party_b, row.party_c].filter((value) => value && value.trim()).join(' / ')
}

onMounted(loadRecords)
</script>

<template>
  <section>
    <div class="page-heading">
      <div>
        <h1>杂项备查</h1>
        <p>公司级合同与资料台账，不关联小区；新增必须带附件，上传后只能替换</p>
      </div>
      <div class="page-actions">
        <el-button :icon="Download" :loading="exporting" @click="exportRecords">
          {{ exporting ? '正在导出…' : '导出 Excel' }}
        </el-button>
        <el-button type="primary" :icon="Plus" @click="openCreate">新建杂项备查</el-button>
      </div>
    </div>

    <div class="content-card filter-panel">
      <div class="filter-grid cols-3">
        <div class="filter-item">
          <label>关键词</label>
          <el-input
            v-model="filters.search"
            clearable
            placeholder="标题、编号、甲/乙/丙方、备注"
            @keyup.enter="applyFilters"
            @clear="applyFilters"
          />
        </div>
        <div class="filter-item">
          <label>类型</label>
          <BusinessTypeSelect v-model="filters.record_type" scope="misc" placeholder="全部类型" @change="applyFilters" />
        </div>
      </div>
      <div class="filter-footer">
        <span class="filter-hint">列表默认按签署日期、创建时间倒序；导出复用当前筛选结果。</span>
        <div class="filter-buttons">
          <el-button :icon="Refresh" @click="resetFilters">重置</el-button>
          <el-button type="primary" :icon="Search" @click="applyFilters">查询</el-button>
        </div>
      </div>
    </div>

    <div class="content-card table-card">
      <div class="table-toolbar">
        <strong>杂项备查列表</strong>
        <span>共 {{ count }} 条 · 默认按签署日期、创建时间倒序</span>
      </div>
      <el-alert v-if="listError" class="table-error" :title="listError" type="error" show-icon :closable="false">
        <el-button size="small" @click="loadRecords">重新加载</el-button>
      </el-alert>
      <el-table
        v-loading="loading"
        class="project-table"
        :data="rows"
        row-key="id"
        empty-text="暂无符合条件的杂项备查"
        @sort-change="handleSortChange"
      >
        <el-table-column prop="record_type_name" label="类型" width="100" fixed="left" />
        <el-table-column prop="title" label="标题" min-width="180" />
        <el-table-column prop="record_no" label="编号" width="120" />
        <el-table-column label="甲/乙/丙方" min-width="150">
          <template #default="{ row }">
            <span class="party-cell">{{ partyText(row) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="sign_date" label="签署日期" width="106" sortable="custom" />
        <el-table-column prop="valid_until" label="有效期至" width="106" sortable="custom" />
        <el-table-column prop="remark" label="备注" min-width="140">
          <template #default="{ row }">
            <el-tooltip v-if="hasLongRemark(row.remark)" :content="row.remark" popper-class="remark-tooltip" placement="top" :show-after="250">
              <span class="remark-cell">{{ truncateRemark(row.remark) }}</span>
            </el-tooltip>
            <span v-else class="remark-cell">{{ row.remark }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="file_name" label="文件名" min-width="150">
          <template #default="{ row }">
            <button
              class="file-link"
              type="button"
              :disabled="downloadingId === row.id"
              :title="`${row.file_name}（点击下载）`"
              @click="downloadAttachment(row)"
            >
              {{ row.file_name }}
            </button>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="230" fixed="right" align="center">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button text type="primary" @click="openEdit(row)">编辑</el-button>
              <el-button text type="primary" @click="openReplace(row)">替换附件</el-button>
              <el-button text type="danger" @click="removeRecord(row)">删除</el-button>
            </div>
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

    <MiscRecordFormDialog v-model="formVisible" :record="editingRecord" @saved="handleSaved" />
    <UploadFileDialog
      v-model="replaceVisible"
      :path="replacePath"
      :current-file-name="replaceTarget?.file_name || ''"
      :title="`替换杂项备查附件 · ${replaceTarget?.title || ''}`"
      @uploaded="handleUploaded"
    />
  </section>
</template>

<style scoped>
.filter-hint {
  color: #98a2b3;
  font-size: 11px;
}
.party-cell {
  display: block;
  overflow: hidden;
  color: #475467;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.file-link {
  max-width: 100%;
  padding: 0;
  overflow: hidden;
  color: #2563eb;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
  background: none;
  border: none;
}
.file-link:hover {
  text-decoration: underline;
}
.file-link:disabled {
  color: #98a2b3;
  cursor: wait;
}
</style>
