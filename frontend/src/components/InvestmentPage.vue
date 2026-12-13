<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { Download, Plus, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { deleteInvestment, getInvestments } from '@/api/investments'
import BusinessTypeSelect from '@/components/BusinessTypeSelect.vue'
import InvestmentFormDialog from '@/components/InvestmentFormDialog.vue'
import ProjectOptionsSelect from '@/components/ProjectOptionsSelect.vue'
import { downloadFile } from '@/utils/download'
import { getErrorMessage } from '@/utils/errors'
import { hasLongRemark, truncateRemark } from '@/utils/format'
import {
  buildInvestmentParams,
  investmentPaidRangeError,
} from '@/utils/investment-params'

const props = defineProps({
  line: { type: String, required: true },
})
const lineName = computed(() => (props.line === 'car' ? '汽车' : '单车'))
const emptyFilters = () => ({
  search: '',
  investment_type: null,
  project_id: '',
  paid_date_from: null,
  paid_date_to: null,
})
const filters = reactive(emptyFilters())
const appliedFilters = ref({})
const ordering = ref('')
const rows = ref([])
const count = ref(0)
const summary = ref({ count: 0, total_amount: '0.00' })
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const listError = ref('')
const exporting = ref(false)
const formVisible = ref(false)
const editingInvestment = ref(null)
let requestSequence = 0

const summaryItems = computed(() => [
  { label: '记录数', value: String(count.value), suffix: '条' },
  { label: '合计金额', value: summary.value.total_amount ?? '0.00', suffix: '元' },
])

async function loadInvestments() {
  const sequence = ++requestSequence
  loading.value = true
  listError.value = ''
  try {
    const data = await getInvestments(props.line, {
      ...appliedFilters.value,
      ordering: ordering.value,
      page: page.value,
      page_size: pageSize.value,
    })
    if (sequence !== requestSequence) return
    rows.value = data.results
    count.value = data.count
    // IV-11：投入的 summary 只有 count 与 total_amount
    summary.value = { count: 0, total_amount: '0.00', ...(data.summary || {}) }
  } catch (error) {
    if (sequence !== requestSequence) return
    rows.value = []
    count.value = 0
    summary.value = { count: 0, total_amount: '0.00' }
    listError.value = getErrorMessage(error, '投入列表加载失败')
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function applyFilters() {
  // 区间先在前端提示，避免把倒挂区间发给后端
  const rangeError = investmentPaidRangeError(filters)
  if (rangeError) {
    ElMessage.warning(rangeError)
    return
  }
  appliedFilters.value = { ...filters }
  page.value = 1
  void loadInvestments()
}

function resetFilters() {
  Object.assign(filters, emptyFilters())
  ordering.value = ''
  applyFilters()
}

function handleSortChange({ prop, order }) {
  ordering.value = prop && order ? `${order === 'descending' ? '-' : ''}${prop}` : ''
  page.value = 1
  void loadInvestments()
}

function handlePageChange(value) {
  page.value = value
  void loadInvestments()
}

function handleSizeChange(value) {
  pageSize.value = value
  page.value = 1
  void loadInvestments()
}

function openCreate() {
  editingInvestment.value = null
  formVisible.value = true
}

function openEdit(row) {
  editingInvestment.value = { ...row }
  formVisible.value = true
}

function isCancel(error) {
  return error === 'cancel' || error === 'close'
}

async function removeInvestment(row) {
  const label = `${row.project_name || row.project_id} · ${row.investment_type_name || '投入'} · ${row.amount}`
  try {
    await ElMessageBox.confirm(`确定删除投入「${label}」吗？删除后不可恢复。`, '删除投入', {
      type: 'warning',
      confirmButtonText: '确认删除',
      confirmButtonClass: 'el-button--danger',
      cancelButtonText: '取消',
    })
    await deleteInvestment(props.line, row.id)
    ElMessage.success('投入已删除')
    if (rows.value.length === 1 && page.value > 1) page.value -= 1
    await loadInvestments()
  } catch (error) {
    if (!isCancel(error)) ElMessage.error(getErrorMessage(error, '投入删除失败'))
  }
}

function handleSaved() {
  void loadInvestments()
}

async function exportInvestments() {
  if (exporting.value) return
  exporting.value = true
  try {
    // EX-01 / 5.7：导出复用当前筛选与排序，不受分页影响
    const params = buildInvestmentParams(
      { ...appliedFilters.value, ordering: ordering.value },
      { paginate: false },
    )
    const filename = await downloadFile(`/${props.line}-investments/export-excel/`, {
      params,
      fallbackFilename: `${lineName.value}投入导出.xlsx`,
    })
    ElMessage.success(`已下载 ${filename}`)
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '投入导出失败'))
  } finally {
    exporting.value = false
  }
}

onMounted(loadInvestments)
watch(
  () => props.line,
  () => resetFilters(),
)
</script>

<template>
  <section>
    <div class="page-heading">
      <div>
        <h1>{{ lineName }}投入</h1>
        <p>登记{{ lineName }}站点的前期与偶发投入，按小区 + 投入类型 + 付款日期归类，用于回本分析</p>
      </div>
      <div class="page-actions">
        <el-button :icon="Download" :loading="exporting" @click="exportInvestments">
          {{ exporting ? '正在导出…' : '导出 Excel' }}
        </el-button>
        <el-button type="primary" :icon="Plus" @click="openCreate">新建投入</el-button>
      </div>
    </div>

    <div class="content-card filter-panel">
      <div class="filter-grid cols-3">
        <div class="filter-item">
          <label>关键词</label>
          <el-input
            v-model="filters.search"
            clearable
            placeholder="小区名称/ID、备注、付款流水号"
            @keyup.enter="applyFilters"
            @clear="applyFilters"
          />
        </div>
        <div class="filter-item">
          <label>投入类型</label>
          <BusinessTypeSelect v-model="filters.investment_type" scope="investment" placeholder="全部投入类型" />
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
        <div class="filter-item">
          <label>付款日期起（含当日）</label>
          <el-date-picker
            v-model="filters.paid_date_from"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="不填则不设下限"
            @change="applyFilters"
          />
        </div>
        <div class="filter-item">
          <label>付款日期止（含当日）</label>
          <el-date-picker
            v-model="filters.paid_date_to"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="不填则不设上限"
            @change="applyFilters"
          />
        </div>
      </div>
      <div class="filter-footer">
        <span class="filter-hint">付款日期两端都是闭区间，只填一端时另一端不设限；未填付款日期的记录不会被区间筛到。</span>
        <div class="filter-buttons">
          <el-button :icon="Refresh" @click="resetFilters">重置</el-button>
          <el-button type="primary" :icon="Search" @click="applyFilters">查询</el-button>
        </div>
      </div>
    </div>

    <div class="content-card summary-card">
      <div v-for="item in summaryItems" :key="item.label" class="summary-item">
        <span class="summary-label">{{ item.label }}</span>
        <strong class="summary-value">{{ item.value }}<small>{{ item.suffix }}</small></strong>
      </div>
      <p class="summary-note">汇总按当前筛选结果全量统计（不受分页影响）</p>
    </div>

    <div class="content-card table-card">
      <div class="table-toolbar">
        <strong>{{ lineName }}投入列表</strong>
        <span>共 {{ count }} 条 · 默认按付款日期、创建时间倒序</span>
      </div>
      <el-alert v-if="listError" class="table-error" :title="listError" type="error" show-icon :closable="false">
        <el-button size="small" @click="loadInvestments">重新加载</el-button>
      </el-alert>
      <el-table
        v-loading="loading"
        class="project-table"
        :data="rows"
        row-key="id"
        empty-text="暂无符合条件的投入"
        @sort-change="handleSortChange"
      >
        <el-table-column label="小区" min-width="150" fixed="left">
          <template #default="{ row }">
            <span class="project-name">{{ row.project_name }}</span>
            <small class="cell-sub">{{ row.project_id }}</small>
          </template>
        </el-table-column>
        <el-table-column prop="investment_type_name" label="投入类型" width="110" />
        <el-table-column prop="amount" label="金额" width="108" align="right" sortable="custom">
          <template #default="{ row }">{{ row.amount }}</template>
        </el-table-column>
        <el-table-column prop="paid_date" label="付款日期" width="110" sortable="custom" />
        <el-table-column prop="payee_name" label="收款方" min-width="110">
          <template #default="{ row }">
            <span>{{ row.payee_name }}</span>
            <small v-if="row.payee_bank_account" class="cell-sub">{{ row.payee_bank_account }}</small>
          </template>
        </el-table-column>
        <el-table-column prop="payer_name" label="付款方" min-width="110">
          <template #default="{ row }">
            <span>{{ row.payer_name }}</span>
            <small v-if="row.payer_bank_account" class="cell-sub">{{ row.payer_bank_account }}</small>
          </template>
        </el-table-column>
        <el-table-column prop="payment_method" label="付款方式" width="100" />
        <el-table-column prop="payment_reference" label="流水号" min-width="120" />
        <el-table-column prop="remark" label="备注" min-width="160">
          <template #default="{ row }">
            <el-tooltip v-if="hasLongRemark(row.remark)" :content="row.remark" popper-class="remark-tooltip" placement="top" :show-after="250">
              <span class="remark-cell">{{ truncateRemark(row.remark) }}</span>
            </el-tooltip>
            <span v-else class="remark-cell">{{ row.remark }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="120" fixed="right" align="center">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button text type="primary" @click="openEdit(row)">编辑</el-button>
              <el-button text type="danger" @click="removeInvestment(row)">删除</el-button>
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

    <InvestmentFormDialog
      v-model="formVisible"
      :line="line"
      :investment="editingInvestment"
      @saved="handleSaved"
    />
  </section>
</template>

