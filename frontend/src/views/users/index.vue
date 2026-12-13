<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Plus, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { getUser, getUsers, setUserActive } from '@/api/users'
import UserFormDialog from '@/components/UserFormDialog.vue'
import { useAuthStore } from '@/stores/auth'
import { getErrorMessage } from '@/utils/errors'
import { IS_ACTIVE_OPTIONS } from '@/utils/filter-options'
import { canDisableUser, userRoleText } from '@/utils/user-params'

const auth = useAuthStore()
const emptyFilters = () => ({ search: '', is_active: '' })
const filters = reactive(emptyFilters())
const appliedFilters = ref({})
const rows = ref([])
const count = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const listError = ref('')
const formVisible = ref(false)
const editingUser = ref(null)
const togglingId = ref(null)
let requestSequence = 0

const activeCount = computed(() => rows.value.filter((row) => row.is_active).length)
const onlineCount = computed(() => rows.value.filter((row) => row.is_online).length)

async function loadUsers() {
  const sequence = ++requestSequence
  loading.value = true
  listError.value = ''
  try {
    const data = await getUsers({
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
    listError.value = getErrorMessage(error, '用户列表加载失败')
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function applyFilters() {
  appliedFilters.value = { ...filters }
  page.value = 1
  void loadUsers()
}

function resetFilters() {
  Object.assign(filters, emptyFilters())
  applyFilters()
}

function handlePageChange(value) {
  page.value = value
  void loadUsers()
}

function handleSizeChange(value) {
  pageSize.value = value
  page.value = 1
  void loadUsers()
}

function openCreate() {
  editingUser.value = null
  formVisible.value = true
}

function openEdit(row) {
  editingUser.value = { ...row }
  formVisible.value = true
}

// AC-08 / AC-09：停用可逆，不提供删除；停用立即生效，该用户下一次请求即 403。
async function toggleActive(row) {
  if (togglingId.value) return
  const nextActive = !row.is_active
  if (!nextActive && !canDisableUser(row, auth.user?.id)) {
    ElMessage.warning('不能停用自己的账号')
    return
  }
  try {
    await ElMessageBox.confirm(
      nextActive
        ? `确定启用「${row.username}」吗？启用后该账号可立即恢复登录，历史单据与关联原样保留。`
        : `确定停用「${row.username}」吗？停用后该账号下一次请求即被拒绝，数据与关联不会删除，可随时启用。`,
      nextActive ? '启用用户' : '停用用户',
      {
        type: nextActive ? 'info' : 'warning',
        confirmButtonText: nextActive ? '确认启用' : '确认停用',
        cancelButtonText: '取消',
      },
    )
  } catch {
    return
  }

  togglingId.value = row.id
  try {
    // AC-08：PUT 必须提交五个可写字段；列表是简版（无 phone/department），
    // 先取详情再回传，避免把这两个字段当空值清空。
    const detail = await getUser(row.id)
    await setUserActive(row.id, detail, nextActive)
    ElMessage.success(nextActive ? '用户已启用' : '用户已停用')
    await loadUsers()
  } catch (error) {
    ElMessage.error(getErrorMessage(error, nextActive ? '启用失败' : '停用失败'))
  } finally {
    togglingId.value = null
  }
}

function handleSaved() {
  void loadUsers()
}

onMounted(loadUsers)
</script>

<template>
  <section>
    <div class="page-heading">
      <div>
        <h1>用户管理</h1>
        <p>仅超级管理员可见：创建账号、维护档案、停用与启用；系统不提供删除，人员离职用停用</p>
      </div>
      <div class="page-actions">
        <el-button type="primary" :icon="Plus" @click="openCreate">新建用户</el-button>
      </div>
    </div>

    <div class="content-card filter-panel">
      <div class="filter-grid cols-3">
        <div class="filter-item">
          <label>关键词</label>
          <el-input
            v-model="filters.search"
            clearable
            placeholder="用户名、姓名、手机"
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
        <div class="filter-item">
          <label>默认排序</label>
          <el-input model-value="用户名升序（后端默认）" disabled />
        </div>
      </div>
      <div class="filter-footer">
        <span class="filter-hint">
          本页 {{ activeCount }} 个启用、{{ onlineCount }} 个在线（按最近 15 分钟活动）。停用不删除数据，也不释放用户名。
        </span>
        <div class="filter-buttons">
          <el-button :icon="Refresh" @click="resetFilters">重置</el-button>
          <el-button type="primary" :icon="Search" @click="applyFilters">查询</el-button>
        </div>
      </div>
    </div>

    <div class="content-card table-card">
      <div class="table-toolbar">
        <strong>用户列表</strong>
        <span>共 {{ count }} 条 · 手机号与部门在编辑弹窗中查看（列表接口只返回简版字段）</span>
      </div>
      <el-alert v-if="listError" class="table-error" :title="listError" type="error" show-icon :closable="false">
        <el-button size="small" @click="loadUsers">重新加载</el-button>
      </el-alert>
      <el-table v-loading="loading" class="project-table" :data="rows" row-key="id" empty-text="暂无符合条件的用户">
        <el-table-column prop="username" label="用户名" min-width="150" fixed="left">
          <template #default="{ row }">
            <span class="project-name">{{ row.username }}</span>
            <small v-if="Number(row.id) === Number(auth.user?.id)" class="cell-sub">当前登录账号</small>
          </template>
        </el-table-column>
        <el-table-column prop="real_name" label="真实姓名" min-width="120" />
        <el-table-column prop="email" label="邮箱" min-width="180">
          <template #default="{ row }">{{ row.email }}</template>
        </el-table-column>
        <el-table-column prop="is_superuser" label="角色" width="110" align="center">
          <template #default="{ row }">
            <el-tag :type="row.is_superuser ? 'danger' : 'info'" effect="plain" size="small">
              {{ userRoleText(row.is_superuser) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="is_active" label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-tag :type="row.is_active ? 'success' : 'info'" effect="light" class="status-tag">
              {{ row.is_active ? '启用' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="is_online" label="在线" width="90" align="center">
          <template #default="{ row }">
            <span class="online-dot" :class="{ on: row.is_online }" />
            {{ row.is_online ? '在线' : '离线' }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="170" fixed="right" align="center">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button text type="primary" @click="openEdit(row)">编辑</el-button>
              <el-button
                text
                :type="row.is_active ? 'danger' : 'success'"
                :loading="togglingId === row.id"
                :disabled="row.is_active && Number(row.id) === Number(auth.user?.id)"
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

    <UserFormDialog v-model="formVisible" :user="editingUser" @saved="handleSaved" />
  </section>
</template>

<style scoped>
.online-dot {
  display: inline-block;
  width: 6px;
  height: 6px;
  margin-right: 5px;
  border-radius: 50%;
  background: #d0d5dd;
  vertical-align: middle;
}
.online-dot.on {
  background: #12b76a;
  box-shadow: 0 0 0 3px rgb(18 183 106 / 12%);
}
</style>
