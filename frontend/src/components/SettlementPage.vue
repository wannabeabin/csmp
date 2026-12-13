<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { Download, Plus, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { deleteSettlement, getSettlements } from '@/api/settlements'
import BusinessTypeSelect from '@/components/BusinessTypeSelect.vue'
import ProjectOptionsSelect from '@/components/ProjectOptionsSelect.vue'
import SettlementFormDialog from '@/components/SettlementFormDialog.vue'
import { downloadFile } from '@/utils/download'
import { getErrorMessage } from '@/utils/errors'
import { hasLongRemark, truncateRemark } from '@/utils/format'
import {
  buildSettlementParams,
  IS_PAID_OPTIONS,
} from '@/utils/settlement-params'

const props = defineProps({
  line: { type: String, required: true },
})
const lineName = computed(() => (props.line === 'car' ? '汽车' : '单车'))
const emptyFilters = () => ({
  search: '',
  fee_type: null,
  is_paid: '',
  project_id: '',
  period_start: null,
  period_end: null,
})
const filters = reactive(emptyFilters())
const appliedFilters = ref({})
const ordering = ref('')
const rows = ref([])
const count = ref(0)
const summary = ref(emptySummary())
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const listError = ref('')
const exporting = ref(false)
const formVisible = ref(false)
const editingSettlement = ref(null)
let requestSequence = 0

function emptySummary() {
  return { count: 0, total_amount: '0.00', paid_amount: '0.00', unpaid_amount: '0.00' }
}

const summaryItems = computed(() => [
  { label: '记录数', value: String(count.value), suffix: '条' },
  { label: '合计金额', value: summary.value.total_amount ?? '0.00', suffix: '元' },
  { label: '已付金额', value: summary.value.paid_amount ?? '0.00', suffix: '元' },
  { label: '未付金额', value: summary.value.unpaid_amount ?? '0.00', suffix: '元' },
])

async function loadSettlements() {
  const sequence = ++requestSequence
  loading.value = true
  listError.value = ''
  try {
    const data = await getSettlements(props.line, {
      ...appliedFilters.value,
      ordering: ordering.value,
      page: page.value,
      page_size: pageSize.value,
    })
    if (sequence !== requestSequence) return
    rows.value = data.results
    count.value = data.count
    // AP-05：summary 与 count 同级，口径是筛选后全量，不受分页影响
    summary.value = { ...emptySummary(), ...(data.summary || {}) }
  } catch (error) {
    if (sequence !== requestSequence) return
    rows.value = []
    count.value = 0
    summary.value = emptySummary()
    listError.value = getErrorMessage(error, '结算列表加载失败')
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function applyFilters() {
  appliedFilters.value = { ...filters }
  page.value = 1
  void loadSettlements()
}

function resetFilters() {
  Object.assign(filters, emptyFilters())
  ordering.value = ''
  applyFilters()
}

function handleSortChange({ prop, order }) {
  ordering.value = prop && order ? `${order === 'descending' ? '-' : ''}${prop}` : ''
  page.value = 1
  void loadSettlements()
}

function handlePageChange(value) {
  page.value = value
  void loadSettlements()
}

function handleSizeChange(value) {
  pageSize.value = value
  page.value = 1
  void loadSettlements()
}

function openCreate() {
  editingSettlement.value = null
  formVisible.value = true
}

function openEdit(row) {
  editingSettlement.value = { ...row }
  formVisible.value = true
}

function isCancel(error) {
  return error === 'cancel' || error === 'close'
}

async function removeSettlement(row) {
  const label = `${row.project_name || row.project_id} · ${row.fee_type_name || '结算'} · ${row.period_start} 至 ${row.period_end}`
  try {
    await ElMessageBox.confirm(`确定删除结算「${label}」吗？删除后不可恢复。`, '删除结算', {
      type: 'warning',
      confirmButtonText: '确认删除',
      confirmButtonClass: 'el-button--danger',
      cancelButtonText: '取消',
    })
    await deleteSettlement(props.line, row.id)
    ElMessage.success('结算已删除')
    if (rows.value.length === 1 && page.value > 1) page.value -= 1
    await loadSettlements()
  } catch (error) {
    // AP-12：删除被拒时后端返回带引用数量的消息，原样展示
    if (!isCancel(error)) ElMessage.error(getErrorMessage(error, '结算删除失败'))
  }
}

function handleSaved() {
  void loadSettlements()
}

async function exportSettlements() {
  if (exporting.value) return
  exporting.value = true
  try {
    // EX-01 / 5.7：导出复用当前筛选与排序，不受分页影响
    const params = buildSettlementParams(
      { ...appliedFilters.value, ordering: ordering.value },
      { paginate: false },
    )
    const filename = await downloadFile(`/${props.line}-settlements/export-excel/`, {
      params,
      fallbackFilename: `${lineName.value}结算导出.xlsx`,
    })
    ElMessage.success(`已下载 ${filename}`)
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '结算导出失败'))
  } finally {
    exporting.value = false
  }
}

onMounted(loadSettlements)
watch(
  () => props.line,
  () => resetFilters(),
)
</script>

<template>
  <section>
    <div class="page-heading">
      <div>
        <h1>{{ lineName }}结算</h1>
        <p>按周期登记{{ lineName }}站点的费用结算、押金收退与付款状态，汇总口径为当前筛选结果</p>
      </div>
      <div class="page-actions">
        <el-button :icon="Download" :loading="exporting" @click="exportSettlements">
          {{ exporting ? '正在导出…' : '导出 Excel' }}
        </el-button>
        <el-button type="primary" :icon="Plus" @click="openCreate">新建结算</el-button>
      </div>
    </div>

    <div class="content-card filter-panel">
      <div class="filter-grid cols-3">
        <div class="filter-item">
          <label>关键词</label>
          <el-input
            v-model="filters.search"
            clearable
            placeholder="小区名称/ID、备注"
            @keyup.enter="applyFilters"
            @clear="applyFilters"
          />
        </div>
        <div class="filter-item">
          <label>费用类型</label>
          <BusinessTypeSelect v-model="filters.fee_type" scope="settlement" placeholder="全部费用类型" />
        </div>
        <div class="filter-item">
          <label>是否已付</label>
          <el-select v-model="filters.is_paid" clearable placeholder="全部" @change="applyFilters">
            <el-option v-for="item in IS_PAID_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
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
          <label>周期起（含当日）</label>
          <el-date-picker
            v-model="filters.period_start"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="筛选周期结束不早于此日"
            @change="applyFilters"
          />
        </div>
        <div class="filter-item">
          <label>周期止（含当日）</label>
          <el-date-picker
            v-model="filters.period_end"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="筛选周期开始不晚于此日"
            @change="applyFilters"
          />
        </div>
      </div>
      <div class="filter-footer">
        <span class="filter-hint">周期筛选是重叠语义：跨月单据在任一端点都能被筛到，不是包含关系。</span>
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
        <strong>{{ lineName }}结算列表</strong>
        <span>共 {{ count }} 条 · 默认按周期结束、创建时间倒序</span>
      </div>
      <el-alert v-if="listError" class="table-error" :title="listError" type="error" show-icon :closable="false">
        <el-button size="small" @click="loadSettlements">重新加载</el-button>
      </el-alert>
      <el-table
        v-loading="loading"
        class="project-table"
        :data="rows"
        row-key="id"
        empty-text="暂无符合条件的结算"
        @sort-change="handleSortChange"
      >
        <el-table-column label="小区" min-width="150" fixed="left">
          <template #default="{ row }">
            <span class="project-name">{{ row.project_name }}</span>
            <small class="cell-sub">{{ row.project_id }}</small>
          </template>
        </el-table-column>
        <el-table-column prop="contract_code" label="合同编号" width="120">
          <template #default="{ row }">{{ row.contract_code }}</template>
        </el-table-column>
        <el-table-column prop="period_end" label="结算周期" width="180" sortable="custom">
          <template #default="{ row }">{{ row.period_start }} 至 {{ row.period_end }}</template>
        </el-table-column>
        <el-table-column prop="fee_type_name" label="费用类型" width="100" />
        <el-table-column prop="amount" label="金额" width="108" align="right" sortable="custom">
          <template #default="{ row }">{{ row.amount }}</template>
        </el-table-column>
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
        <el-table-column prop="is_paid" label="是否已付" width="90" align="center">
          <template #default="{ row }">
            <el-tag class="status-tag" :type="row.is_paid ? 'success' : 'warning'" effect="light">
              {{ row.is_paid ? '已付' : '未付' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="paid_date" label="付款日期" width="105" />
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
              <el-button text type="danger" @click="removeSettlement(row)">删除</el-button>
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

    <SettlementFormDialog
      v-model="formVisible"
      :line="line"
      :settlement="editingSettlement"
      @saved="handleSaved"
    />
  </section>
</template>

