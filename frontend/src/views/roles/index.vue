<template>
  <div class="page-container">
    <el-card shadow="never">
      <div class="table-toolbar">
        <div class="toolbar-left">
          <el-button v-if="canCreate" type="primary" @click="handleAdd">
            <el-icon><Plus /></el-icon>新增角色
          </el-button>
          <span class="toolbar-count">共 {{ total }} 个角色</span>
        </div>
        <div class="toolbar-right">
          <el-button :loading="loading" @click="loadRoles">
            <el-icon><Refresh /></el-icon>刷新
          </el-button>
        </div>
      </div>

      <el-table v-loading="loading" :data="roles" stripe>
        <el-table-column prop="name" label="角色名称" width="140" />
        <el-table-column prop="code" label="编码" width="130">
          <template #default="{ row }">
            <code>{{ row.code }}</code>
          </template>
        </el-table-column>
        <el-table-column prop="description" label="说明" min-width="240" show-overflow-tooltip />
        <el-table-column prop="user_count" label="用户数" width="90" align="center" />
        <el-table-column label="类型" width="100" align="center">
          <template #default="{ row }">
            <el-tag :type="row.is_system ? 'info' : 'success'" size="small">
              {{ row.is_system ? '内置' : '自定义' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right" align="center">
          <template #default="{ row }">
            <!-- 内置角色只有超级管理员能改，其余人点了也会被后端 403 -->
            <el-button
              v-if="canUpdate && (!row.is_system || meta.isSuperuser)"
              link
              type="primary"
              size="small"
              @click="handleEdit(row)"
            >编辑</el-button>
            <el-button
              v-if="canDelete && !row.is_system"
              link
              type="danger"
              size="small"
              @click="handleDelete(row)"
            >删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :page-sizes="[10, 20, 50, 100]"
          :total="total"
          layout="total, sizes, prev, pager, next, jumper"
          @size-change="handleSizeChange"
          @current-change="handlePageChange"
        />
      </div>
    </el-card>

    <el-dialog
      v-model="dialogVisible"
      :title="dialogMode === 'edit' ? '编辑角色' : '新增角色'"
      width="1000px"
      :close-on-click-modal="false"
    >
      <el-form :model="form" label-width="90px">
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="角色名称" required>
              <el-input v-model="form.name" placeholder="如：项目经理" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="角色编码" required>
              <el-input
                v-model="form.code"
                :disabled="form.is_system"
                placeholder="唯一标识，如 pm"
              />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="说明">
          <el-input v-model="form.description" placeholder="这个角色负责什么" />
        </el-form-item>
      </el-form>

      <el-alert
        type="info"
        :closable="false"
        show-icon
        style="margin-bottom: 12px"
        title="无 = 禁止；本人 = 只看自己负责的项目；本部门 = 同部门负责人；全部 = 不过滤。没有项目归属的模块只支持「无 / 全部」。你只能授出自己不超出的范围，超出的选项不会出现。"
      />

      <el-table
        :data="matrixRows"
        border
        size="small"
        max-height="440"
        v-loading="metaLoading"
        class="matrix-table"
      >
        <el-table-column prop="label" label="模块" width="120" fixed />
        <el-table-column
          v-for="action in meta.actions"
          :key="action.code"
          :label="action.label"
          width="112"
          align="center"
        >
          <template #default="{ row }">
            <el-select
              v-if="row.actions.includes(action.code)"
              v-model="form.permissions[`${row.code}.${action.code}`]"
              size="small"
              style="width: 100%"
            >
              <el-option
                v-for="scope in scopesFor(row, action.code)"
                :key="scope.code"
                :label="scope.label"
                :value="scope.code"
              />
            </el-select>
            <span v-else class="text-disabled">—</span>
          </template>
        </el-table-column>
      </el-table>

      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitLoading" @click="handleSubmit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useUserStore } from '@/stores/user'
import {
  getRoleList,
  createRole,
  updateRole,
  deleteRole,
  getPermissionMatrixMeta,
} from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'

const userStore = useUserStore()
const canCreate = computed(() => userStore.hasModulePerm('users', 'create'))
const canUpdate = computed(() => userStore.hasModulePerm('users', 'update'))
const canDelete = computed(() => userStore.hasModulePerm('users', 'delete'))

const loading = ref(false)
const metaLoading = ref(false)
const submitLoading = ref(false)
const roles = ref([])
const currentPage = ref(1)
const pageSize = ref(20)
const total = ref(0)

const meta = reactive({ modules: [], actions: [], scopes: [], ceiling: {}, isSuperuser: true })
const matrixRows = computed(() =>
  meta.modules.map((m) => ({ ...m }))
)

// 范围的大小序号，与后端 SCOPE_ORDER 一致
const scopeRank = (code) => {
  const index = meta.scopes.findIndex((s) => s.code === code)
  return index < 0 ? 0 : index
}

// 自己在该「模块·动作」上最多能授到哪一档
const maxScopeFor = (moduleCode, actionCode) => {
  if (meta.isSuperuser) return 'all'
  return meta.ceiling[`${moduleCode}.${actionCode}`] || 'none'
}

// 只展示该模块真正支持、且不超出自己权限的范围
// 既有角色里高于自己的那一档要保留可见，否则编辑时下拉显示空白
const scopesFor = (row, actionCode) => {
  const supported = row.scopes || meta.scopes.map((s) => s.code)
  const maxRank = scopeRank(maxScopeFor(row.code, actionCode))
  const list = meta.scopes.filter(
    (s) => supported.includes(s.code) && scopeRank(s.code) <= maxRank,
  )
  const current = form.permissions[`${row.code}.${actionCode}`]
  if (current && current !== 'none' && !list.some((s) => s.code === current)) {
    const item = meta.scopes.find((s) => s.code === current)
    if (item) {
      list.push({ ...item, label: `${item.label}（超出你的权限）` })
    }
  }
  return list
}

const dialogVisible = ref(false)
const dialogMode = ref('add')
const form = reactive({
  id: null,
  name: '',
  code: '',
  description: '',
  is_system: false,
  permissions: {},
})

const loadMeta = async () => {
  metaLoading.value = true
  try {
    const res = await getPermissionMatrixMeta()
    meta.modules = res.modules || []
    meta.actions = res.actions || []
    meta.scopes = res.scopes || []
    meta.ceiling = res.ceiling || {}
    meta.isSuperuser = !!res.is_superuser
  } finally {
    metaLoading.value = false
  }
}

const loadRoles = async () => {
  loading.value = true
  try {
    const res = await getRoleList({
      page: currentPage.value,
      page_size: pageSize.value,
    })
    roles.value = res.results || res || []
    total.value = res.count ?? roles.value.length
  } finally {
    loading.value = false
  }
}

const handlePageChange = (page) => {
  currentPage.value = page
  loadRoles()
}

const handleSizeChange = (size) => {
  pageSize.value = size
  currentPage.value = 1
  loadRoles()
}

/** 把已保存的矩阵补齐成完整表格：未设置的键一律 'none' */
const buildMatrix = (saved = {}) => {
  const matrix = {}
  meta.modules.forEach((module) => {
    module.actions.forEach((action) => {
      const key = `${module.code}.${action}`
      matrix[key] = saved[key] || 'none'
    })
  })
  return matrix
}

const resetForm = () => {
  form.id = null
  form.name = ''
  form.code = ''
  form.description = ''
  form.is_system = false
  form.permissions = buildMatrix()
}

const handleAdd = () => {
  dialogMode.value = 'add'
  resetForm()
  dialogVisible.value = true
}

const handleEdit = (row) => {
  dialogMode.value = 'edit'
  form.id = row.id
  form.name = row.name
  form.code = row.code
  form.description = row.description || ''
  form.is_system = row.is_system
  form.permissions = buildMatrix(row.permissions || {})
  dialogVisible.value = true
}

const handleSubmit = async () => {
  if (!form.name || !form.code) {
    ElMessage.warning('请填写角色名称和编码')
    return
  }

  // 只提交非 none 的键，保持矩阵精简
  const permissions = {}
  Object.entries(form.permissions).forEach(([key, scope]) => {
    if (scope && scope !== 'none') permissions[key] = scope
  })

  const payload = {
    code: form.code,
    name: form.name,
    description: form.description,
    permissions,
  }

  submitLoading.value = true
  try {
    if (dialogMode.value === 'edit') {
      await updateRole(form.id, payload)
      ElMessage.success('角色已更新，相关用户重新登录后生效')
    } else {
      await createRole(payload)
      ElMessage.success('角色创建成功')
    }
    dialogVisible.value = false
    loadRoles()
  } finally {
    submitLoading.value = false
  }
}

const handleDelete = async (row) => {
  try {
    await ElMessageBox.confirm(
      `确定删除角色「${row.name}」吗？`,
      '删除确认',
      { type: 'warning' },
    )
  } catch (e) {
    return
  }
  try {
    await deleteRole(row.id)
  } catch (e) {
    // 错误提示已由请求拦截器统一弹出
    return
  }
  ElMessage.success('已删除')
  loadRoles()
}

onMounted(async () => {
  await loadMeta()
  await loadRoles()
})
</script>

<style scoped>
.matrix-table :deep(.el-select) {
  font-size: 12px;
}
</style>
