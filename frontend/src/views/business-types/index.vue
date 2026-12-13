<script setup>
import { onMounted, reactive, ref } from 'vue'
import { Plus, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { deleteBusinessType, getBusinessTypes } from '@/api/business-types'
import BusinessTypeFormDialog from '@/components/BusinessTypeFormDialog.vue'
import TypeReferenceDialog from '@/components/TypeReferenceDialog.vue'
import {
  BUSINESS_TYPE_SCOPES,
  DEPOSIT_WARNING,
  isDepositBusinessType,
  scopeLabel,
} from '@/utils/business-type-params'
import { getErrorMessage } from '@/utils/errors'
import { IS_ACTIVE_OPTIONS } from '@/utils/filter-options'
import { hasLongRemark, truncateRemark } from '@/utils/format'

const emptyFilters = () => ({ search: '', scope: '', is_active: '' })
const filters = reactive(emptyFilters())
const appliedFilters = ref({})
const ordering = ref('')
const rows = ref([])
const count = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const listError = ref('')
const formVisible = ref(false)
const editingType = ref(null)
const referenceVisible = ref(false)
const referenceMessage = ref('')
const deletingId = ref(null)
let requestSequence = 0

async function loadTypes() {
  const sequence = ++requestSequence
  loading.value = true
  listError.value = ''
  try {
    const data = await getBusinessTypes({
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
    listError.value = getErrorMessage(error, '类型字典列表加载失败')
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function applyFilters() {
  appliedFilters.value = { ...filters }
  page.value = 1
  void loadTypes()
}

function resetFilters() {
  Object.assign(filters, emptyFilters())
  ordering.value = ''
  applyFilters()
}

function handleSortChange({ prop, order }) {
  ordering.value = prop && order ? `${order === 'descending' ? '-' : ''}${prop}` : ''
  page.value = 1
  void loadTypes()
}

function handlePageChange(value) {
  page.value = value
  void loadTypes()
}

function handleSizeChange(value) {
  pageSize.value = value
  page.value = 1
  void loadTypes()
}

function openCreate() {
  editingType.value = null
  formVisible.value = true
}

function openEdit(row) {
  editingType.value = { ...row }
  formVisible.value = true
}

async function removeType(row) {
  if (deletingId.value) return
  // BT-06：删除押金类型必须提示规则失效
  const depositHint = isDepositBusinessType(row) ? `\n\n注意：该类型是押金类型，删除后${DEPOSIT_WARNING}。` : ''
  try {
    await ElMessageBox.confirm(
      `确定删除类型「${row.name}」（${scopeLabel(row.scope)}）吗？删除后不可恢复，若已被引用将被拒绝。${depositHint}`,
      '删除类型',
      {
        type: 'warning',
        confirmButtonText: '确认删除',
        confirmButtonClass: 'el-button--danger',
        cancelButtonText: '取消',
      },
    )
  } catch {
    return
  }

  deletingId.value = row.id
  try {
    await deleteBusinessType(row.id)
    ElMessage.success('类型已删除')
    if (rows.value.length === 1 && page.value > 1) page.value -= 1
    await loadTypes()
  } catch (error) {
    // BT-08：有引用时 400 且消息含合计与分布，用对话框展示，不用一句 toast 打发
    const message = error.response?.data?.error
    if (error.response?.status === 400 && typeof message === 'string' && message) {
      referenceMessage.value = message
      referenceVisible.value = true
    } else {
      ElMessage.error(getErrorMessage(error, '类型删除失败'))
    }
  } finally {
    deletingId.value = null
  }
}

function handleSaved() {
  void loadTypes()
}

function statusText(value) {
  return value ? '启用' : '停用'
}

onMounted(loadTypes)
</script>

<template>
  <section>
    <div class="page-heading">
      <div>
        <h1>类型字典</h1>
        <p>五套枚举的唯一来源：结算、投入、项目文件、杂项备查、合同；按适用范围隔离，跨范围可同名</p>
      </div>
      <div class="page-actions">
        <el-button type="primary" :icon="Plus" @click="openCreate">新建类型</el-button>
      </div>
    </div>

    <div class="content-card filter-panel">
      <div class="filter-grid cols-3">
        <div class="filter-item">
          <label>关键词</label>
          <el-input
            v-model="filters.search"
            clearable
            placeholder="类型名称"
            @keyup.enter="applyFilters"
            @clear="applyFilters"
          />
        </div>
        <div class="filter-item">
          <label>适用范围</label>
          <el-select v-model="filters.scope" clearable placeholder="全部范围" @change="applyFilters">
            <el-option v-for="item in BUSINESS_TYPE_SCOPES" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </div>
        <div class="filter-item">
          <label>启用状态</label>
          <el-select v-model="filters.is_active" clearable placeholder="全部" @change="applyFilters">
            <el-option v-for="item in IS_ACTIVE_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </div>
      </div>
      <div class="filter-footer">
        <span class="filter-hint">引用数统计结算、投入、项目文件、杂项备查与合同共九张表；被引用的类型只能停用，不能删除。</span>
        <div class="filter-buttons">
          <el-button :icon="Refresh" @click="resetFilters">重置</el-button>
          <el-button type="primary" :icon="Search" @click="applyFilters">查询</el-button>
        </div>
      </div>
    </div>

    <div class="content-card table-card">
      <div class="table-toolbar">
        <strong>类型列表</strong>
        <span>共 {{ count }} 条 · 默认按排序值、创建顺序升序 · 类型字典不提供导出</span>
      </div>
      <el-alert v-if="listError" class="table-error" :title="listError" type="error" show-icon :closable="false">
        <el-button size="small" @click="loadTypes">重新加载</el-button>
      </el-alert>
      <el-table
        v-loading="loading"
        class="project-table"
        :data="rows"
        row-key="id"
        empty-text="暂无符合条件的类型"
        @sort-change="handleSortChange"
      >
        <el-table-column prop="name" label="名称" min-width="170" fixed="left">
          <template #default="{ row }">
            <span class="project-name">{{ row.name }}</span>
            <small v-if="isDepositBusinessType(row)" class="cell-sub">押金类型 · 影响结算押金规则</small>
          </template>
        </el-table-column>
        <el-table-column prop="scope" label="适用范围" width="120">
          <template #default="{ row }">
            <el-tag effect="plain" size="small">{{ scopeLabel(row.scope) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="sort_order" label="排序" width="90" align="right" sortable="custom" />
        <el-table-column prop="used_count" label="引用数" width="90" align="right">
          <template #default="{ row }">{{ row.used_count }}</template>
        </el-table-column>
        <el-table-column prop="is_active" label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-tag class="status-tag" :type="row.is_active ? 'success' : 'info'" effect="light">
              {{ statusText(row.is_active) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="remark" label="备注" min-width="200">
          <template #default="{ row }">
            <el-tooltip v-if="hasLongRemark(row.remark)" :content="row.remark" popper-class="remark-tooltip" placement="top" :show-after="250">
              <span class="remark-cell">{{ truncateRemark(row.remark) }}</span>
            </el-tooltip>
            <span v-else class="remark-cell">{{ row.remark }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right" align="center">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button text type="primary" @click="openEdit(row)">编辑</el-button>
              <el-button text type="danger" :loading="deletingId === row.id" @click="removeType(row)">删除</el-button>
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

    <BusinessTypeFormDialog v-model="formVisible" :type="editingType" @saved="handleSaved" />
    <TypeReferenceDialog v-model="referenceVisible" :message="referenceMessage" />
  </section>
</template>

<style scoped>
.filter-hint {
  color: #98a2b3;
  font-size: 11px;
}
</style>
