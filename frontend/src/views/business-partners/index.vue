<script setup>
import { onMounted, reactive, ref } from 'vue'
import { Download, Plus, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import {
  getBusinessPartners,
  setBusinessPartnerActive,
} from '@/api/business-partners'
import BusinessPartnerFormDialog from '@/components/BusinessPartnerFormDialog.vue'
import { buildBusinessPartnerParams } from '@/utils/business-partner-params'
import { IS_ACTIVE_OPTIONS } from '@/utils/filter-options'
import { downloadFile } from '@/utils/download'
import { getErrorMessage } from '@/utils/errors'
import { hasLongRemark, truncateRemark } from '@/utils/format'

const emptyFilters = () => ({ search: '', is_active: '' })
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
const editingPartner = ref(null)
const togglingId = ref(null)
let requestSequence = 0

async function loadPartners() {
  const sequence = ++requestSequence
  loading.value = true
  listError.value = ''
  try {
    const data = await getBusinessPartners({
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
    listError.value = getErrorMessage(error, '往来单位列表加载失败')
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function applyFilters() {
  appliedFilters.value = { ...filters }
  page.value = 1
  void loadPartners()
}

function resetFilters() {
  Object.assign(filters, emptyFilters())
  ordering.value = ''
  applyFilters()
}

function handleSortChange({ prop, order }) {
  ordering.value = prop && order ? `${order === 'descending' ? '-' : ''}${prop}` : ''
  page.value = 1
  void loadPartners()
}

function handlePageChange(value) {
  page.value = value
  void loadPartners()
}

function handleSizeChange(value) {
  pageSize.value = value
  page.value = 1
  void loadPartners()
}

function openCreate() {
  editingPartner.value = null
  formVisible.value = true
}

function openEdit(row) {
  editingPartner.value = { ...row }
  formVisible.value = true
}

function isCancel(error) {
  return error === 'cancel' || error === 'close'
}

// BP-06：往来单位不允许删除，只提供启用/停用；停用只影响下拉候选（BP-08）。
async function toggleActive(row) {
  if (togglingId.value) return
  const nextActive = !row.is_active
  try {
    await ElMessageBox.confirm(
      nextActive
        ? `确定启用「${row.name}」吗？启用后会重新出现在结算与投入的收付方下拉中。`
        : `确定停用「${row.name}」吗？停用后不再出现在收付方下拉，历史单据不受影响。`,
      nextActive ? '启用往来单位' : '停用往来单位',
      {
        type: 'warning',
        confirmButtonText: nextActive ? '确认启用' : '确认停用',
        cancelButtonText: '取消',
      },
    )
    togglingId.value = row.id
    await setBusinessPartnerActive(row.id, nextActive)
    ElMessage.success(nextActive ? '往来单位已启用' : '往来单位已停用')
    await loadPartners()
  } catch (error) {
    if (!isCancel(error)) ElMessage.error(getErrorMessage(error, '往来单位状态更新失败'))
  } finally {
    togglingId.value = null
  }
}

function handleSaved() {
  void loadPartners()
}

async function exportPartners() {
  if (exporting.value) return
  exporting.value = true
  try {
    const params = buildBusinessPartnerParams(
      { ...appliedFilters.value, ordering: ordering.value },
      { paginate: false },
    )
    const filename = await downloadFile('/business-partners/export-excel/', {
      params,
      fallbackFilename: '往来单位导出.xlsx',
    })
    ElMessage.success(`已下载 ${filename}`)
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '往来单位导出失败'))
  } finally {
    exporting.value = false
  }
}

onMounted(loadPartners)
</script>

<template>
  <section>
    <div class="page-heading">
      <div>
        <h1>往来单位</h1>
        <p>录入辅助表：在结算与投入表单里选一个单位，一次带出开户行与账号；不参与任何统计口径</p>
      </div>
      <div class="page-actions">
        <el-button :icon="Download" :loading="exporting" @click="exportPartners">
          {{ exporting ? '正在导出…' : '导出 Excel' }}
        </el-button>
        <el-button type="primary" :icon="Plus" @click="openCreate">新建往来单位</el-button>
      </div>
    </div>

    <div class="content-card filter-panel">
      <div class="filter-grid cols-3">
        <div class="filter-item">
          <label>关键词</label>
          <el-input
            v-model="filters.search"
            clearable
            placeholder="公司名称、信用代码、账号"
            @keyup.enter="applyFilters"
            @clear="applyFilters"
          />
        </div>
        <div class="filter-item">
          <label>启用状态</label>
          <el-select v-model="filters.is_active" clearable placeholder="全部" @change="applyFilters">
            <el-option v-for="item in IS_ACTIVE_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </div>
      </div>
      <div class="filter-footer">
        <span class="filter-hint">往来单位不提供删除；不再合作时改为停用，历史单据保存的是纯文本快照，不受影响。</span>
        <div class="filter-buttons">
          <el-button :icon="Refresh" @click="resetFilters">重置</el-button>
          <el-button type="primary" :icon="Search" @click="applyFilters">查询</el-button>
        </div>
      </div>
    </div>

    <div class="content-card table-card">
      <div class="table-toolbar">
        <strong>往来单位列表</strong>
        <span>共 {{ count }} 条 · 默认按公司名称升序</span>
      </div>
      <el-alert v-if="listError" class="table-error" :title="listError" type="error" show-icon :closable="false">
        <el-button size="small" @click="loadPartners">重新加载</el-button>
      </el-alert>
      <el-table
        v-loading="loading"
        class="project-table"
        :data="rows"
        row-key="id"
        empty-text="暂无符合条件的往来单位"
        @sort-change="handleSortChange"
      >
        <el-table-column prop="name" label="公司名称" min-width="190" sortable="custom" fixed="left">
          <template #default="{ row }">
            <span class="project-name">{{ row.name }}</span>
            <small v-if="row.credit_code" class="cell-sub">{{ row.credit_code }}</small>
          </template>
        </el-table-column>
        <el-table-column prop="bank_name" label="开户行" min-width="170" />
        <el-table-column prop="bank_account" label="账号" min-width="160" />
        <el-table-column prop="contact_person" label="联系人" width="100" />
        <el-table-column prop="phone" label="联系电话" width="130" />
        <el-table-column prop="address" label="公司地址" min-width="180" />
        <el-table-column prop="remark" label="备注" min-width="150">
          <template #default="{ row }">
            <el-tooltip v-if="hasLongRemark(row.remark)" :content="row.remark" popper-class="remark-tooltip" placement="top" :show-after="250">
              <span class="remark-cell">{{ truncateRemark(row.remark) }}</span>
            </el-tooltip>
            <span v-else class="remark-cell">{{ row.remark }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="is_active" label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-tag class="status-tag" :type="row.is_active ? 'success' : 'info'" effect="light">
              {{ row.is_active ? '启用' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right" align="center">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button text type="primary" @click="openEdit(row)">编辑</el-button>
              <el-button
                text
                :type="row.is_active ? 'danger' : 'success'"
                :loading="togglingId === row.id"
                @click="toggleActive(row)"
              >
                {{ row.is_active ? '停用' : '启用' }}
              </el-button>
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

    <BusinessPartnerFormDialog v-model="formVisible" :partner="editingPartner" @saved="handleSaved" />
  </section>
</template>

<style scoped>
.filter-hint {
  color: #98a2b3;
  font-size: 11px;
}
</style>
