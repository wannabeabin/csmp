<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { Download, EditPen, Files, Plus, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { deleteContract, getContracts, getContractsByCode } from '@/api/contracts'
import BusinessTypeSelect from '@/components/BusinessTypeSelect.vue'
import ContractBatchCreateDialog from '@/components/ContractBatchCreateDialog.vue'
import ContractBatchUpdateDialog from '@/components/ContractBatchUpdateDialog.vue'
import ContractDetailDrawer from '@/components/ContractDetailDrawer.vue'
import ContractFormDialog from '@/components/ContractFormDialog.vue'
import ProjectOptionsSelect from '@/components/ProjectOptionsSelect.vue'
import UploadFileDialog from '@/components/UploadFileDialog.vue'
import { buildContractParams, CONTRACT_STATUSES } from '@/utils/contract-params'
import { downloadFile } from '@/utils/download'
import { getErrorMessage } from '@/utils/errors'
import { hasLongRemark, truncateRemark } from '@/utils/format'

const props = defineProps({
  line: { type: String, required: true },
})
const lineName = computed(() => (props.line === 'car' ? '汽车' : '单车'))
const filters = reactive({ search: '', status: '', contract_type: null, project_id: '' })
const appliedFilters = ref({})
const ordering = ref('')
const rows = ref([])
const count = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const listError = ref('')
const exporting = ref(false)
const byCodeInput = ref('')
const activeByCode = ref('')
const formVisible = ref(false)
const editingContract = ref(null)
const detailVisible = ref(false)
const detailId = ref(null)
const detailRef = ref()
const replaceVisible = ref(false)
const replaceTarget = ref(null)
const downloadingId = ref(null)
const batchCreateVisible = ref(false)
const batchUpdateVisible = ref(false)
const batchUpdateTarget = ref(null)
let requestSequence = 0

const replacePath = computed(() =>
  replaceTarget.value ? `/${props.line}-contracts/${replaceTarget.value.id}/upload-file/` : '',
)

async function loadContracts() {
  const sequence = ++requestSequence
  loading.value = true
  listError.value = ''
  try {
    const data = activeByCode.value
      ? await getContractsByCode(props.line, activeByCode.value, { page: page.value, pageSize: pageSize.value })
      : await getContracts(props.line, {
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
    listError.value = getErrorMessage(error, '合同列表加载失败')
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function applyFilters() {
  appliedFilters.value = { ...filters }
  activeByCode.value = ''
  page.value = 1
  void loadContracts()
}

function resetFilters() {
  Object.assign(filters, { search: '', status: '', contract_type: null, project_id: '' })
  ordering.value = ''
  byCodeInput.value = ''
  applyFilters()
}

function runByCode() {
  const code = byCodeInput.value.trim()
  if (!code) {
    ElMessage.warning('请输入要查询的合同编号')
    return
  }
  activeByCode.value = code
  page.value = 1
  void loadContracts()
}

function exitByCode() {
  activeByCode.value = ''
  byCodeInput.value = ''
  page.value = 1
  void loadContracts()
}

function handleSortChange({ prop, order }) {
  if (activeByCode.value) return
  ordering.value = prop && order ? `${order === 'descending' ? '-' : ''}${prop}` : ''
  page.value = 1
  void loadContracts()
}

function handlePageChange(value) {
  page.value = value
  void loadContracts()
}

function handleSizeChange(value) {
  pageSize.value = value
  page.value = 1
  void loadContracts()
}

function openCreate() {
  editingContract.value = null
  formVisible.value = true
}

function openEdit(row) {
  editingContract.value = { ...row }
  formVisible.value = true
}

function openDetail(row) {
  detailId.value = row.id
  detailVisible.value = true
}

function openReplace(row) {
  replaceTarget.value = { ...row }
  replaceVisible.value = true
}

function openBatchCreate() {
  batchCreateVisible.value = true
}

// 列表行的「批量改」直接把定位键与目标记录带进对话框；工具栏入口不带目标
function openBatchUpdate(row = null) {
  batchUpdateTarget.value = row ? { ...row } : null
  batchUpdateVisible.value = true
}

// 批量新增成功后回到第 1 页重新拉取；创建数量由对话框在成功时提示
function handleBatchCreated() {
  page.value = 1
  activeByCode.value = ''
  void loadContracts()
}

function handleBatchUpdated() {
  void loadContracts()
  detailRef.value?.reload()
}

function isCancel(error) {
  return error === 'cancel' || error === 'close'
}

async function removeContract(row) {
  try {
    await ElMessageBox.confirm(
      `确定删除${lineName.value}合同「${row.contract_name || row.contract_code}（${row.contract_code}）」吗？删除前请确认没有结算引用。`,
      '删除合同',
      {
        type: 'warning',
        confirmButtonText: '确认删除',
        confirmButtonClass: 'el-button--danger',
        cancelButtonText: '取消',
      },
    )
    await deleteContract(props.line, row.id)
    ElMessage.success('合同已删除')
    if (rows.value.length === 1 && page.value > 1) page.value -= 1
    await loadContracts()
  } catch (error) {
    // CT-36：被结算引用时后端返回含条数的错误消息，原样展示
    if (!isCancel(error)) ElMessage.error(getErrorMessage(error, '合同删除失败'))
  }
}

function handleSaved() {
  void loadContracts()
  detailRef.value?.reload()
}

function handleUploaded() {
  void loadContracts()
  detailRef.value?.reload()
}

async function exportContracts() {
  if (exporting.value) return
  exporting.value = true
  try {
    const params = buildContractParams(
      { ...appliedFilters.value, ordering: ordering.value },
      { paginate: false },
    )
    const filename = await downloadFile(`/${props.line}-contracts/export-excel/`, {
      params,
      fallbackFilename: `${lineName.value}合同导出.xlsx`,
    })
    ElMessage.success(`已下载 ${filename}`)
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '合同导出失败'))
  } finally {
    exporting.value = false
  }
}

async function downloadAttachment(row) {
  if (downloadingId.value) return
  downloadingId.value = row.id
  try {
    const filename = await downloadFile(`/${props.line}-contracts/${row.id}/download-file/`, {
      fallbackFilename: row.file_name || '合同附件',
    })
    ElMessage.success(`已下载 ${filename}`)
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '附件下载失败'))
  } finally {
    downloadingId.value = null
  }
}

onMounted(loadContracts)
watch(() => props.line, () => {
  resetFilters()
})
</script>

<template>
  <section>
    <div class="page-heading">
      <div>
        <h1>{{ lineName }}合同</h1>
        <p>维护{{ lineName }}充电站点的合同台账、押金约定与附件扫描件</p>
      </div>
      <div class="page-actions">
        <el-button :icon="Download" :loading="exporting" :disabled="Boolean(activeByCode)" @click="exportContracts">
          {{ exporting ? '正在导出…' : '导出 Excel' }}
        </el-button>
        <el-button :icon="Files" @click="openBatchCreate">批量新增</el-button>
        <el-button :icon="EditPen" @click="openBatchUpdate()">批量更新</el-button>
        <el-button type="primary" :icon="Plus" @click="openCreate">新建合同</el-button>
      </div>
    </div>

    <div class="content-card filter-panel">
      <div class="filter-grid">
        <div class="filter-item">
          <label>关键词</label>
          <el-input
            v-model="filters.search"
            clearable
            placeholder="合同编号、名称、站点或乙方"
            @keyup.enter="applyFilters"
            @clear="applyFilters"
          />
        </div>
        <div class="filter-item">
          <label>状态</label>
          <el-select v-model="filters.status" clearable placeholder="全部状态" @change="applyFilters">
            <el-option v-for="item in CONTRACT_STATUSES" :key="item" :label="item" :value="item" />
          </el-select>
        </div>
        <div class="filter-item">
          <label>合同类型</label>
          <BusinessTypeSelect
            v-model="filters.contract_type"
            scope="contract"
            placeholder="全部类型"
            @change="applyFilters"
          />
        </div>
        <div class="filter-item">
          <label>所属站点</label>
          <ProjectOptionsSelect
            v-model="filters.project_id"
            :line="line"
            placeholder="按站点ID或名称筛选"
            @change="applyFilters"
          />
        </div>
      </div>
      <div class="filter-footer">
        <div class="contract-locator">
          <span>按编号查询</span>
          <el-input
            v-model="byCodeInput"
            clearable
            placeholder="输入合同编号，查全部站点副本"
            @keyup.enter="runByCode"
          />
          <el-button :icon="Search" @click="runByCode">查询副本</el-button>
        </div>
        <div class="filter-buttons">
          <el-button :icon="Refresh" @click="resetFilters">重置</el-button>
          <el-button type="primary" :icon="Search" @click="applyFilters">查询</el-button>
        </div>
      </div>
    </div>

    <div class="content-card table-card">
      <div class="table-toolbar">
        <strong>{{ activeByCode ? `编号「${activeByCode}」的合同副本` : `${lineName}合同列表` }}</strong>
        <span>
          共 {{ count }} 条 · {{ activeByCode ? '按编号精确查询' : '默认按签订日期、创建时间倒序' }}
          <el-button v-if="activeByCode" class="exit-by-code" size="small" @click="exitByCode">返回筛选列表</el-button>
        </span>
      </div>
      <el-alert v-if="listError" class="table-error" :title="listError" type="error" show-icon :closable="false">
        <el-button size="small" @click="loadContracts">重新加载</el-button>
      </el-alert>
      <el-table
        v-loading="loading"
        class="contract-table"
        :data="rows"
        row-key="id"
        empty-text="暂无符合条件的合同"
        @sort-change="handleSortChange"
      >
        <el-table-column prop="project_id" label="站点ID" width="130" fixed="left" />
        <el-table-column prop="contract_code" label="合同编号" width="150" fixed="left">
          <template #default="{ row }">
            <button class="project-id-link" type="button" @click="openDetail(row)">{{ row.contract_code }}</button>
          </template>
        </el-table-column>
        <el-table-column prop="contract_name" label="合同名称" min-width="170" />
        <el-table-column prop="contract_type_name" label="合同类型" width="120" />
        <el-table-column prop="status" label="状态" width="96" align="center">
          <template #default="{ row }">
            <el-tag class="status-tag" :type="row.status === '已终止' ? 'info' : 'success'" effect="light">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="device_count" label="设备数量" width="100" align="right" sortable="custom" />
        <el-table-column prop="sign_date" label="签订日期" width="112" sortable="custom" />
        <el-table-column prop="start_date" label="开始日期" width="112" />
        <el-table-column prop="end_date" label="结束日期" width="112" sortable="custom" />
        <el-table-column prop="deposit_amount" label="押金" width="110" align="right" />
        <el-table-column prop="file_name" label="文件名" min-width="180">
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
        <el-table-column prop="remark" label="备注" min-width="220">
          <template #default="{ row }">
            <el-tooltip v-if="hasLongRemark(row.remark)" :content="row.remark" popper-class="remark-tooltip" placement="top" :show-after="250">
              <span class="remark-cell">{{ truncateRemark(row.remark) }}</span>
            </el-tooltip>
            <span v-else class="remark-cell">{{ row.remark }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="320" fixed="right" align="center">
          <template #default="{ row }">
            <el-button text type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button text type="primary" @click="openBatchUpdate(row)">批量改</el-button>
            <el-button text type="primary" @click="openReplace(row)">替换附件</el-button>
            <el-button text type="danger" @click="removeContract(row)">删除</el-button>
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

    <ContractFormDialog v-model="formVisible" :line="line" :contract="editingContract" @saved="handleSaved" />
    <ContractBatchCreateDialog v-model="batchCreateVisible" :line="line" @created="handleBatchCreated" />
    <ContractBatchUpdateDialog
      v-model="batchUpdateVisible"
      :line="line"
      :contract="batchUpdateTarget"
      @updated="handleBatchUpdated"
    />
    <ContractDetailDrawer
      ref="detailRef"
      v-model="detailVisible"
      :line="line"
      :contract-id="detailId"
      @edit="openEdit"
      @delete="removeContract"
      @replace-file="openReplace"
      @batch-update="openBatchUpdate"
    />
    <UploadFileDialog
      v-model="replaceVisible"
      :path="replacePath"
      :current-file-name="replaceTarget?.file_name || ''"
      :title="`替换合同附件 · ${replaceTarget?.contract_code || ''}`"
      @uploaded="handleUploaded"
    />
  </section>
</template>

<style scoped>
.contract-locator {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.contract-locator > span {
  flex-shrink: 0;
  color: #667085;
  font-size: 11px;
  font-weight: 600;
}
.contract-locator .el-input {
  max-width: 260px;
}
.exit-by-code {
  margin-left: 8px;
}
.file-link {
  padding: 0;
  overflow: hidden;
  color: #2563eb;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
  background: none;
  border: none;
  max-width: 100%;
}
.file-link:hover {
  text-decoration: underline;
}
.file-link:disabled {
  color: #98a2b3;
  cursor: wait;
}
</style>
