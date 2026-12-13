<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { Download, Plus, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { deleteProjectFile, getProjectFiles } from '@/api/project-files'
import BusinessTypeSelect from '@/components/BusinessTypeSelect.vue'
import ProjectFileFormDialog from '@/components/ProjectFileFormDialog.vue'
import ProjectOptionsSelect from '@/components/ProjectOptionsSelect.vue'
import UploadFileDialog from '@/components/UploadFileDialog.vue'
import { buildProjectFileParams } from '@/utils/project-file-params'
import { downloadFile } from '@/utils/download'
import { getErrorMessage } from '@/utils/errors'
import { hasLongRemark, truncateRemark } from '@/utils/format'

const props = defineProps({
  line: { type: String, required: true },
})
const lineName = computed(() => (props.line === 'car' ? '汽车' : '单车'))
const emptyFilters = () => ({ search: '', file_type: null, project_id: '' })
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

const replacePath = computed(() =>
  replaceTarget.value ? `/${props.line}-project-files/${replaceTarget.value.id}/upload-file/` : '',
)

async function loadRecords() {
  const sequence = ++requestSequence
  loading.value = true
  listError.value = ''
  try {
    const data = await getProjectFiles(props.line, {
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
    listError.value = getErrorMessage(error, '项目文件列表加载失败')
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
  replaceVisible.value = true
}

function isCancel(error) {
  return error === 'cancel' || error === 'close'
}

async function removeRecord(row) {
  const label = `${row.project_name || row.project_id} · ${row.title}`
  try {
    await ElMessageBox.confirm(
      `确定删除项目文件「${label}」吗？删除后不可恢复，附件仅在无其他记录引用时清理。`,
      '删除项目文件',
      {
        type: 'warning',
        confirmButtonText: '确认删除',
        confirmButtonClass: 'el-button--danger',
        cancelButtonText: '取消',
      },
    )
    await deleteProjectFile(props.line, row.id)
    ElMessage.success('项目文件已删除')
    if (rows.value.length === 1 && page.value > 1) page.value -= 1
    await loadRecords()
  } catch (error) {
    if (!isCancel(error)) ElMessage.error(getErrorMessage(error, '项目文件删除失败'))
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
    // EX-01：导出复用当前筛选与排序，不受分页影响
    const params = buildProjectFileParams(
      { ...appliedFilters.value, ordering: ordering.value },
      { paginate: false },
    )
    const filename = await downloadFile(`/${props.line}-project-files/export-excel/`, {
      params,
      fallbackFilename: `${lineName.value}项目文件导出.xlsx`,
    })
    ElMessage.success(`已下载 ${filename}`)
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '项目文件导出失败'))
  } finally {
    exporting.value = false
  }
}

async function downloadAttachment(row) {
  if (downloadingId.value) return
  downloadingId.value = row.id
  try {
    const filename = await downloadFile(`/${props.line}-project-files/${row.id}/download-file/`, {
      fallbackFilename: row.file_name || '项目文件附件',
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
watch(
  () => props.line,
  () => resetFilters(),
)
</script>

<template>
  <section>
    <div class="page-heading">
      <div>
        <h1>{{ lineName }}项目文件</h1>
        <p>按小区归档{{ lineName }}站点的合同扫描件、产权证明与检测报告，新增必须带附件</p>
      </div>
      <div class="page-actions">
        <el-button :icon="Download" :loading="exporting" @click="exportRecords">
          {{ exporting ? '正在导出…' : '导出 Excel' }}
        </el-button>
        <el-button type="primary" :icon="Plus" @click="openCreate">新建项目文件</el-button>
      </div>
    </div>

    <div class="content-card filter-panel">
      <div class="filter-grid cols-3">
        <div class="filter-item">
          <label>关键词</label>
          <el-input
            v-model="filters.search"
            clearable
            placeholder="文件名称、编号、三方、小区名称/ID"
            @keyup.enter="applyFilters"
            @clear="applyFilters"
          />
        </div>
        <div class="filter-item">
          <label>文件性质</label>
          <BusinessTypeSelect v-model="filters.file_type" scope="project_file" placeholder="全部文件性质" @change="applyFilters" />
        </div>
        <div class="filter-item">
          <label>所属小区</label>
          <ProjectOptionsSelect
            v-model="filters.project_id"
            :line="line"
            placeholder="按小区ID或名称筛选"
            @change="applyFilters"
          />
        </div>
      </div>
      <div class="filter-footer">
        <span class="filter-hint">列表默认按签署/出具日期、创建时间倒序；导出复用当前筛选结果。</span>
        <div class="filter-buttons">
          <el-button :icon="Refresh" @click="resetFilters">重置</el-button>
          <el-button type="primary" :icon="Search" @click="applyFilters">查询</el-button>
        </div>
      </div>
    </div>

    <div class="content-card table-card">
      <div class="table-toolbar">
        <strong>{{ lineName }}项目文件列表</strong>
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
        empty-text="暂无符合条件的项目文件"
        @sort-change="handleSortChange"
      >
        <el-table-column label="小区ID" width="130" fixed="left">
          <template #default="{ row }">
            <span class="project-name">{{ row.project_id }}</span>
            <small class="cell-sub">{{ row.project_name }}</small>
          </template>
        </el-table-column>
        <el-table-column prop="file_type_name" label="文件性质" width="100" />
        <el-table-column prop="title" label="文件名称" min-width="150" />
        <el-table-column prop="file_no" label="文件编号" width="120" />
        <el-table-column label="甲/乙/丙方" min-width="140">
          <template #default="{ row }">
            <span class="party-cell">{{ partyText(row) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="file_date" label="签署/出具日期" width="122" sortable="custom" />
        <el-table-column prop="valid_until" label="有效期至" width="106" sortable="custom" />
        <el-table-column prop="remark" label="备注" min-width="110">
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

    <ProjectFileFormDialog v-model="formVisible" :line="line" :record="editingRecord" @saved="handleSaved" />
    <UploadFileDialog
      v-model="replaceVisible"
      :path="replacePath"
      :current-file-name="replaceTarget?.file_name || ''"
      :title="`替换项目文件附件 · ${replaceTarget?.title || ''}`"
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
