<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import {
  getPasswordResetRequest,
  getPasswordResetRequests,
  handlePasswordResetRequest,
} from '@/api/password-reset'
import { getErrorMessage } from '@/utils/errors'
import { formatDateTime, hasLongRemark, truncateRemark } from '@/utils/format'
import {
  approveBlockedReason,
  approveConfirmText,
  rejectConfirmText,
  RESET_HANDLE_REMARK_MAX,
  RESET_STATUS_OPTIONS,
  resetStatusLabel,
  resetStatusTag,
} from '@/utils/password-reset-params'

const emptyFilters = () => ({ status: 'pending', search: '' })
const filters = reactive(emptyFilters())
const appliedFilters = ref({ status: 'pending', search: '' })
const rows = ref([])
const count = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const listError = ref('')
const handlingId = ref(null)
const detailVisible = ref(false)
const detailLoading = ref(false)
const detail = ref(null)
const detailError = ref('')
const handleRemark = ref('')
const detailHandling = ref('')
let requestSequence = 0

const pendingInPage = computed(() => rows.value.filter((row) => row.status === 'pending').length)

async function loadRequests() {
  const sequence = ++requestSequence
  loading.value = true
  listError.value = ''
  try {
    const data = await getPasswordResetRequests({
      ...appliedFilters.value,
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
    listError.value = getErrorMessage(error, '密码重置申请加载失败')
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function applyFilters() {
  appliedFilters.value = { ...filters }
  page.value = 1
  void loadRequests()
}

function resetFilters() {
  Object.assign(filters, emptyFilters())
  applyFilters()
}

function handlePageChange(value) {
  page.value = value
  void loadRequests()
}

function handleSizeChange(value) {
  pageSize.value = value
  page.value = 1
  void loadRequests()
}

async function openDetail(row) {
  detailVisible.value = true
  detail.value = { ...row }
  detailError.value = ''
  handleRemark.value = ''
  detailLoading.value = true
  try {
    // 8.5：详情比列表多 handled_by / handled_by_name / handled_at
    detail.value = await getPasswordResetRequest(row.id)
  } catch (error) {
    detailError.value = getErrorMessage(error, '申请详情加载失败')
  } finally {
    detailLoading.value = false
  }
}

async function handle(item, action, remark = '') {
  if (!item) return
  const blocked = approveBlockedReason(item)
  if (action === 'approve' && blocked) {
    ElMessage.warning(blocked)
    return
  }
  const key = `${action}-${item.id}`
  handlingId.value = key
  try {
    await handlePasswordResetRequest(item.id, action, remark)
    ElMessage.success(action === 'approve' ? '已批准，密码已重置为初始密码' : '已拒绝该申请')
    handleRemark.value = ''
    if (detailVisible.value && detail.value?.id === item.id) {
      await reloadDetail(item.id)
    }
    await loadRequests()
  } catch (error) {
    ElMessage.error(getErrorMessage(error, action === 'approve' ? '批准失败' : '拒绝失败'))
  } finally {
    handlingId.value = null
  }
}

async function reloadDetail(id) {
  detailLoading.value = true
  try {
    detail.value = await getPasswordResetRequest(id)
  } catch (error) {
    detailError.value = getErrorMessage(error, '申请详情加载失败')
  } finally {
    detailLoading.value = false
  }
}

async function confirmApprove(item, remark = '') {
  try {
    await ElMessageBox.confirm(approveConfirmText(item), '批准密码重置', {
      type: 'warning',
      confirmButtonText: '确认批准',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  await handle(item, 'approve', remark)
}

async function confirmReject(item, remark = '') {
  try {
    await ElMessageBox.confirm(rejectConfirmText(item), '拒绝申请', {
      type: 'warning',
      confirmButtonText: '确认拒绝',
      confirmButtonClass: 'el-button--danger',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  await handle(item, 'reject', remark)
}

// 列表上的快捷处理：附带处理备注（≤200），可留空
async function quickHandle(row, action) {
  const blocked = approveBlockedReason(row)
  if (action === 'approve' && blocked) {
    ElMessage.warning(blocked)
    return
  }
  let remark = ''
  try {
    const result = await ElMessageBox.prompt('可填写处理备注（选填，最多 200 字）', action === 'approve' ? '批准申请' : '拒绝申请', {
      confirmButtonText: '继续',
      cancelButtonText: '取消',
      inputPlaceholder: '处理备注（选填）',
      inputType: 'textarea',
      inputValidator: (value) => {
        if (value && Array.from(value).length > RESET_HANDLE_REMARK_MAX) {
          return `处理备注最长 ${RESET_HANDLE_REMARK_MAX} 字`
        }
        return true
      },
    })
    remark = result.value || ''
  } catch {
    return
  }
  if (action === 'approve') await confirmApprove(row, remark)
  else await confirmReject(row, remark)
}

async function detailApprove() {
  if (!detail.value) return
  detailHandling.value = 'approve'
  try {
    await confirmApprove(detail.value, handleRemark.value)
  } finally {
    detailHandling.value = ''
  }
}

async function detailReject() {
  if (!detail.value) return
  detailHandling.value = 'reject'
  try {
    await confirmReject(detail.value, handleRemark.value)
  } finally {
    detailHandling.value = ''
  }
}

function accountStateText(row) {
  if (!row?.is_active) return '已停用'
  return row.is_online ? '启用 · 在线' : '启用 · 离线'
}

onMounted(loadRequests)
</script>

<template>
  <section>
    <div class="page-heading">
      <div>
        <h1>密码重置申请</h1>
        <p>仅超级管理员可见：查看申请、批准（重置为初始密码并强制改密）或拒绝；不显示账号是否存在</p>
      </div>
    </div>

    <div class="content-card filter-panel">
      <div class="filter-grid cols-3">
        <div class="filter-item">
          <label>关键词</label>
          <el-input
            v-model="filters.search"
            clearable
            placeholder="用户名、申请原因"
            @keyup.enter="applyFilters"
            @clear="applyFilters"
          />
        </div>
        <div class="filter-item">
          <label>处理状态</label>
          <el-select v-model="filters.status" clearable placeholder="全部状态" @change="applyFilters">
            <el-option v-for="item in RESET_STATUS_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </div>
      </div>
      <div class="filter-footer">
        <span class="filter-hint">
          本页 {{ pendingInPage }} 条待处理。批准前会先校验账号状态：已停用、当前密码已是初始密码的申请只能拒绝。
        </span>
        <div class="filter-buttons">
          <el-button :icon="Refresh" @click="resetFilters">重置</el-button>
          <el-button type="primary" :icon="Search" @click="applyFilters">查询</el-button>
        </div>
      </div>
    </div>

    <div class="content-card table-card">
      <div class="table-toolbar">
        <strong>申请列表</strong>
        <span>共 {{ count }} 条 · 默认按申请时间倒序 · 不提供导出</span>
      </div>
      <el-alert v-if="listError" class="table-error" :title="listError" type="error" show-icon :closable="false">
        <el-button size="small" @click="loadRequests">重新加载</el-button>
      </el-alert>
      <el-table v-loading="loading" class="project-table" :data="rows" row-key="id" empty-text="暂无密码重置申请">
        <el-table-column prop="username" label="申请人" min-width="130" fixed="left">
          <template #default="{ row }">
            <span class="project-name">{{ row.username }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="reason" label="申请原因" min-width="220">
          <template #default="{ row }">
            <el-tooltip v-if="hasLongRemark(row.reason)" :content="row.reason" popper-class="remark-tooltip" placement="top" :show-after="250">
              <span class="remark-cell">{{ truncateRemark(row.reason) }}</span>
            </el-tooltip>
            <span v-else class="remark-cell">{{ row.reason }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag :type="resetStatusTag(row.status)" effect="light" class="status-tag">
              {{ resetStatusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="账号状态" width="130" align="center">
          <template #default="{ row }">
            <el-tag :type="row.is_active ? 'success' : 'info'" effect="plain" size="small">
              {{ accountStateText(row) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="申请时间" width="160">
          <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="handle_remark" label="处理备注" min-width="160">
          <template #default="{ row }">
            <el-tooltip v-if="hasLongRemark(row.handle_remark)" :content="row.handle_remark" popper-class="remark-tooltip" placement="top" :show-after="250">
              <span class="remark-cell">{{ truncateRemark(row.handle_remark) }}</span>
            </el-tooltip>
            <span v-else class="remark-cell">{{ row.handle_remark }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="190" fixed="right" align="center">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button text type="primary" @click="openDetail(row)">详情</el-button>
              <template v-if="row.status === 'pending'">
                <el-button
                  text
                  type="success"
                  :loading="handlingId === `approve-${row.id}`"
                  :disabled="!row.is_active"
                  @click="quickHandle(row, 'approve')"
                >
                  批准
                </el-button>
                <el-button
                  text
                  type="danger"
                  :loading="handlingId === `reject-${row.id}`"
                  @click="quickHandle(row, 'reject')"
                >
                  拒绝
                </el-button>
              </template>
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

    <el-dialog v-model="detailVisible" class="form-dialog" title="申请详情" width="640px">
      <el-alert v-if="detailError" class="form-error" :title="detailError" type="error" show-icon :closable="false" />
      <div v-loading="detailLoading">
        <el-descriptions v-if="detail" class="detail-descriptions" :column="2" border>
          <el-descriptions-item label="申请编号">{{ detail.id }}</el-descriptions-item>
          <el-descriptions-item label="申请人">{{ detail.username }}</el-descriptions-item>
          <el-descriptions-item label="申请状态">{{ resetStatusLabel(detail.status) }}</el-descriptions-item>
          <el-descriptions-item label="账号状态">{{ accountStateText(detail) }}</el-descriptions-item>
          <el-descriptions-item label="申请时间">{{ formatDateTime(detail.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="处理时间">{{ detail.handled_at ? formatDateTime(detail.handled_at) : '' }}</el-descriptions-item>
          <el-descriptions-item label="处理人">{{ detail.handled_by_name }}</el-descriptions-item>
          <el-descriptions-item label="处理备注">{{ detail.handle_remark }}</el-descriptions-item>
          <el-descriptions-item label="申请原因" :span="2">
            <span class="detail-pre">{{ detail.reason }}</span>
          </el-descriptions-item>
        </el-descriptions>

        <template v-if="detail?.status === 'pending'">
          <div class="form-section">处理</div>
          <p class="withdraw-copy">
            批准会把该用户密码重置为初始密码 123456，其全部登录令牌立即失效，下次登录必须先改密。
            <template v-if="!detail.is_active">该账号已停用，需先在用户管理中启用后才能批准。</template>
          </p>
          <el-form label-position="top">
            <el-form-item label="处理备注（选填）">
              <el-input
                v-model="handleRemark"
                type="textarea"
                :rows="2"
                :maxlength="RESET_HANDLE_REMARK_MAX"
                show-word-limit
                placeholder="最多 200 字"
              />
            </el-form-item>
          </el-form>
        </template>
      </div>
      <template #footer>
        <el-button @click="detailVisible = false">关闭</el-button>
        <template v-if="detail?.status === 'pending'">
          <el-button
            type="danger"
            :loading="detailHandling === 'reject'"
            @click="detailReject"
          >
            拒绝申请
          </el-button>
          <el-button
            type="primary"
            :loading="detailHandling === 'approve'"
            :disabled="!detail.is_active"
            @click="detailApprove"
          >
            批准并重置
          </el-button>
        </template>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.detail-pre { white-space: pre-wrap; word-break: break-word; }
</style>
