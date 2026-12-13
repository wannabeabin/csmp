<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ArrowDown, Download, Plus, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { deleteProject, getProjects, patchProject } from '@/api/projects'
import ProjectDetailDrawer from '@/components/ProjectDetailDrawer.vue'
import ProjectFormDialog from '@/components/ProjectFormDialog.vue'
import ProjectOptionsSelect from '@/components/ProjectOptionsSelect.vue'
import WithdrawDialog from '@/components/WithdrawDialog.vue'
import { downloadFile } from '@/utils/download'
import { getErrorMessage } from '@/utils/errors'
import { formatDateTime, hasLongRemark, truncateRemark } from '@/utils/format'
import { buildProjectParams, DEFAULT_PROJECT_ORDERING } from '@/utils/project-params'

const props = defineProps({
  line: { type: String, required: true },
})
const lineName = computed(() => (props.line === 'car' ? '汽车' : '单车'))
const filters = reactive({ status: '', city: '', cooperation_mode: '', search: '' })
const appliedFilters = ref({})
const ordering = ref(DEFAULT_PROJECT_ORDERING)
const rows = ref([])
const count = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const listError = ref('')
const exporting = ref(false)
const selectedProject = ref('')
const formVisible = ref(false)
const editingProject = ref(null)
const detailVisible = ref(false)
const detailId = ref(null)
const withdrawVisible = ref(false)
const withdrawProject = ref(null)
let requestSequence = 0

async function loadProjects() {
  const sequence = ++requestSequence
  loading.value = true
  listError.value = ''
  try {
    const data = await getProjects(props.line, {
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
    listError.value = getErrorMessage(error, '项目列表加载失败')
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function applyFilters() {
  appliedFilters.value = { ...filters }
  page.value = 1
  selectedProject.value = ''
  void loadProjects()
}

function resetFilters() {
  Object.assign(filters, { status: '', city: '', cooperation_mode: '', search: '' })
  ordering.value = DEFAULT_PROJECT_ORDERING
  applyFilters()
}

function locateProject(item) {
  if (!item) return
  filters.search = item.project_id
  applyFilters()
  ElMessage.info(`已按小区ID「${item.project_id}」筛选`)
}

function handleSortChange({ prop, order }) {
  ordering.value = prop && order
    ? `${order === 'descending' ? '-' : ''}${prop}`
    : DEFAULT_PROJECT_ORDERING
  page.value = 1
  void loadProjects()
}

function handlePageChange(value) {
  page.value = value
  void loadProjects()
}

function handleSizeChange(value) {
  pageSize.value = value
  page.value = 1
  void loadProjects()
}

function openCreate() {
  editingProject.value = null
  formVisible.value = true
}

function openEdit(row) {
  editingProject.value = { ...row }
  formVisible.value = true
}

function openDetail(row) {
  detailId.value = row.id
  detailVisible.value = true
}

function openWithdraw(row) {
  withdrawProject.value = { ...row }
  withdrawVisible.value = true
}

function isCancel(error) {
  return error === 'cancel' || error === 'close'
}

async function returnToOperating(row, cancelWithdrawal = false) {
  try {
    await ElMessageBox.confirm(
      cancelWithdrawal
        ? `中止撤场将同时把「${row.project_name}」改回运营中并清空撤场时间，此操作表示本次撤场未成立。是否继续？`
        : `将「${row.project_name}」改回运营中？撤场时间会保留，用于记录上一次撤场。`,
      cancelWithdrawal ? '确认中止撤场' : '确认改回运营中',
      {
        type: 'warning',
        confirmButtonText: cancelWithdrawal ? '中止撤场' : '改回运营中',
        cancelButtonText: '取消',
      },
    )
    const payload = cancelWithdrawal
      ? { status: '运营中', end_at: null }
      : { status: '运营中' }
    await patchProject(props.line, row.id, payload)
    ElMessage.success(cancelWithdrawal ? '已中止撤场并清空撤场时间' : '已改回运营中，撤场时间已保留')
    await loadProjects()
  } catch (error) {
    if (!isCancel(error)) ElMessage.error(getErrorMessage(error, '状态修改失败'))
  }
}

function handleWithdrawnCommand(command, row) {
  if (command === 'return') void returnToOperating(row, false)
  if (command === 'cancel') void returnToOperating(row, true)
}

async function removeProject(row) {
  try {
    await ElMessageBox.confirm(
      `确定删除项目「${row.project_name}（${row.project_id}）」吗？删除前请确认没有合同、结算、投入或项目文件引用。`,
      '删除项目',
      {
        type: 'warning',
        confirmButtonText: '确认删除',
        confirmButtonClass: 'el-button--danger',
        cancelButtonText: '取消',
      },
    )
    await deleteProject(props.line, row.id)
    ElMessage.success('项目已删除')
    if (rows.value.length === 1 && page.value > 1) page.value -= 1
    await loadProjects()
  } catch (error) {
    if (!isCancel(error)) ElMessage.error(getErrorMessage(error, '项目删除失败'))
  }
}

async function exportProjects() {
  if (exporting.value) return
  exporting.value = true
  try {
    const params = buildProjectParams(
      { ...appliedFilters.value, ordering: ordering.value },
      { paginate: false },
    )
    const filename = await downloadFile(`/${props.line}-projects/export-excel/`, {
      params,
      fallbackFilename: `${lineName.value}项目导出.xlsx`,
    })
    ElMessage.success(`已下载 ${filename}`)
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '项目导出失败'))
  } finally {
    exporting.value = false
  }
}

onMounted(loadProjects)
watch(() => props.line, () => {
  resetFilters()
})
</script>

<template>
  <section>
    <div class="page-heading">
      <div>
        <h1>{{ lineName }}项目</h1>
        <p>维护{{ lineName }}充电站点的小区主数据、经营状态与负责人信息</p>
      </div>
      <div class="page-actions">
        <el-button :icon="Download" :loading="exporting" @click="exportProjects">
          {{ exporting ? '正在导出…' : '导出 Excel' }}
        </el-button>
        <el-button type="primary" :icon="Plus" @click="openCreate">新建项目</el-button>
      </div>
    </div>

    <div class="content-card filter-panel">
      <div class="filter-grid">
        <div class="filter-item">
          <label>关键词</label>
          <el-input
            v-model="filters.search"
            clearable
            placeholder="小区ID、名称、地址或标识"
            @keyup.enter="applyFilters"
            @clear="applyFilters"
          />
        </div>
        <div class="filter-item">
          <label>状态</label>
          <el-select v-model="filters.status" clearable placeholder="全部状态" @change="applyFilters">
            <el-option label="运营中" value="运营中" />
            <el-option label="已撤场" value="已撤场" />
          </el-select>
        </div>
        <div class="filter-item">
          <label>城市（精确匹配）</label>
          <el-input v-model="filters.city" clearable placeholder="输入完整城市名" @keyup.enter="applyFilters" @clear="applyFilters" />
        </div>
        <div class="filter-item">
          <label>合作模式（精确匹配）</label>
          <el-input v-model="filters.cooperation_mode" clearable placeholder="输入合作模式或未设置" @keyup.enter="applyFilters" @clear="applyFilters" />
        </div>
      </div>
      <div class="filter-footer">
        <div class="project-locator">
          <span>项目定位</span>
          <ProjectOptionsSelect
            v-model="selectedProject"
            :line="line"
            placeholder="搜索全部项目，已撤场项目不可选"
            @select="locateProject"
          />
        </div>
        <div class="filter-buttons">
          <el-button :icon="Refresh" @click="resetFilters">重置</el-button>
          <el-button type="primary" :icon="Search" @click="applyFilters">查询</el-button>
        </div>
      </div>
    </div>

    <div class="content-card table-card">
      <div class="table-toolbar">
        <strong>{{ lineName }}项目列表</strong>
        <span>共 {{ count }} 个项目 · 默认按创建时间倒序</span>
      </div>
      <el-alert v-if="listError" class="table-error" :title="listError" type="error" show-icon :closable="false">
        <el-button size="small" @click="loadProjects">重新加载</el-button>
      </el-alert>
      <el-table
        v-loading="loading"
        class="project-table"
        :data="rows"
        row-key="id"
        empty-text="暂无符合条件的项目"
        @sort-change="handleSortChange"
      >
        <el-table-column prop="project_id" label="小区ID" width="155" fixed="left">
          <template #default="{ row }">
            <button class="project-id-link" type="button" @click="openDetail(row)">{{ row.project_id }}</button>
          </template>
        </el-table-column>
        <el-table-column prop="project_name" label="小区名称" min-width="180" fixed="left" sortable="custom">
          <template #default="{ row }"><span class="project-name">{{ row.project_name }}</span></template>
        </el-table-column>
        <el-table-column prop="platform_tag" label="标识" width="115" />
        <el-table-column prop="cooperation_mode" label="合作模式" width="125" />
        <el-table-column prop="wechat_public" label="公众号" width="140" />
        <el-table-column prop="operating_company" label="运营公司" min-width="160" />
        <el-table-column prop="province" label="省" width="105" />
        <el-table-column prop="city" label="市" width="105" />
        <el-table-column prop="district" label="区县" width="110" />
        <el-table-column prop="address" label="详细地址" min-width="210">
          <template #default="{ row }"><span class="address-cell" :title="row.address || ''">{{ row.address }}</span></template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag class="status-tag" :type="row.status === '已撤场' ? 'info' : 'success'" effect="light">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="built_at" label="建站时间" width="172" sortable="custom">
          <template #default="{ row }">{{ formatDateTime(row.built_at) }}</template>
        </el-table-column>
        <el-table-column prop="end_at" label="撤场时间" width="172" sortable="custom">
          <template #default="{ row }">{{ formatDateTime(row.end_at) }}</template>
        </el-table-column>
        <el-table-column prop="owner_name" label="项目负责人" width="130" />
        <el-table-column prop="remark" label="备注" min-width="260">
          <template #default="{ row }">
            <el-tooltip v-if="hasLongRemark(row.remark)" :content="row.remark" popper-class="remark-tooltip" placement="top" :show-after="250">
              <span class="remark-cell">{{ truncateRemark(row.remark) }}</span>
            </el-tooltip>
            <span v-else class="remark-cell">{{ row.remark }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="245" fixed="right" align="center">
          <template #default="{ row }">
            <el-button text type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button v-if="row.status === '运营中'" text type="warning" @click="openWithdraw(row)">撤场</el-button>
            <el-dropdown v-else @command="(command) => handleWithdrawnCommand(command, row)">
              <el-button text type="primary">改回<el-icon><ArrowDown /></el-icon></el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="return">改回运营中（保留撤场时间）</el-dropdown-item>
                  <el-dropdown-item command="cancel">中止撤场（清空撤场时间）</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <el-button text type="danger" @click="removeProject(row)">删除</el-button>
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

    <ProjectFormDialog v-model="formVisible" :line="line" :project="editingProject" @saved="loadProjects" />
    <ProjectDetailDrawer v-model="detailVisible" :line="line" :project-id="detailId" />
    <WithdrawDialog v-model="withdrawVisible" :line="line" :project="withdrawProject" @saved="loadProjects" />
  </section>
</template>
