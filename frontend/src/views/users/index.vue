<template>
  <div class="page-container">
    <el-card shadow="never">
      <el-tabs v-model="activeTab" @tab-change="handleTabChange">
        <el-tab-pane label="用户列表" name="users">
          <div class="table-toolbar">
            <div class="toolbar-left">
              <el-button
                v-if="userStore.hasModulePerm('users', 'create')"
                type="primary"
                @click="handleAdd"
              >
                <el-icon><Plus /></el-icon>新增用户
              </el-button>
            </div>
            <div class="toolbar-right">
              <span class="toolbar-count">共 {{ total }} 个用户</span>
            </div>
          </div>

          <el-table :data="userList" stripe v-loading="loading">
        <el-table-column prop="username" label="用户名" width="120" />
        <el-table-column prop="real_name" label="姓名" width="100" />
        <el-table-column prop="email" label="邮箱" width="180" />
        <el-table-column prop="phone" label="手机号" width="130" />
        <el-table-column label="状态" width="80" align="center">
          <template #default="{ row }">
            <el-tag :type="row.is_active ? 'success' : 'info'" size="small">
              {{ row.is_active ? '启用' : '禁用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="角色" min-width="170" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.is_superuser" type="danger" size="small">超级管理员</el-tag>
            <template v-else>
              <el-tag
                v-for="role in row.roles || []"
                :key="role.id"
                size="small"
                style="margin-right: 4px"
              >{{ role.name }}</el-tag>
              <span v-if="!(row.roles || []).length" class="text-disabled">未分配</span>
            </template>
          </template>
        </el-table-column>
        <el-table-column prop="date_joined" label="创建时间" width="120" align="center" />
        <el-table-column label="操作" width="180" fixed="right" align="center">
          <template #default="{ row }">
            <template v-if="userStore.hasModulePerm('users', 'update')">
              <el-button link type="primary" size="small" @click="handleEdit(row)">编辑</el-button>
              <el-button link type="primary" size="small" @click="handlePerm(row)">角色</el-button>
            </template>
            <el-button
              v-if="userStore.hasModulePerm('users', 'delete') && !row.is_superuser && row.id !== userStore.userInfo?.id"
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
          :page-sizes="[10, 20, 50]"
          :total="total"
          layout="total, sizes, prev, pager, next"
          @size-change="handleSizeChange"
          @current-change="handlePageChange"
        />
      </div>
        </el-tab-pane>

        <el-tab-pane :label="'重置申请' + (pendingCount > 0 ? ' (' + pendingCount + ')' : '')" name="reset">
          <div class="table-toolbar">
            <div class="toolbar-left">
              <el-radio-group v-model="resetFilter" size="small" @change="handleResetFilterChange">
                <el-radio-button label="">全部</el-radio-button>
                <el-radio-button label="pending">待处理</el-radio-button>
                <el-radio-button label="approved">已重置</el-radio-button>
                <el-radio-button label="rejected">已拒绝</el-radio-button>
              </el-radio-group>
            </div>
          </div>
          <el-table :data="resetList" stripe v-loading="resetLoading">
            <el-table-column prop="requester_username" label="用户名" width="120" />
            <el-table-column prop="requester_real_name" label="姓名" width="100" />
            <el-table-column prop="reason" label="申请原因" min-width="180" show-overflow-tooltip />
            <el-table-column label="状态" width="90" align="center">
              <template #default="{ row }">
                <el-tag
                  :type="row.status === 'pending' ? 'warning' : row.status === 'approved' ? 'success' : 'info'"
                  size="small"
                >{{ row.status_label }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="temp_password" label="临时密码" width="110" align="center">
              <template #default="{ row }">
                <span v-if="row.temp_password" style="font-family: monospace; font-weight: 600; color: var(--el-color-success)">
                  {{ row.temp_password }}
                </span>
                <span v-else class="text-disabled">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="handled_by" label="处理人" width="100" align="center" />
            <el-table-column prop="created_at" label="申请时间" width="150" align="center" />
            <el-table-column prop="handled_at" label="处理时间" width="150" align="center" />
            <el-table-column label="操作" width="180" fixed="right" align="center">
              <template #default="{ row }">
                <template v-if="row.status === 'pending' && isSuperuser">
                  <el-button link type="success" size="small" @click="handleApprove(row)">
                    重置密码
                  </el-button>
                  <el-button link type="danger" size="small" @click="handleReject(row)">
                    拒绝
                  </el-button>
                </template>
                <span v-else-if="row.status === 'pending'" class="text-disabled">仅超管可处理</span>
                <span v-else class="text-disabled">已处理</span>
              </template>
            </el-table-column>
          </el-table>

          <div class="pagination">
            <el-pagination
              v-model:current-page="resetPage"
              v-model:page-size="resetPageSize"
              :page-sizes="[10, 20, 50]"
              :total="resetTotal"
              layout="total, sizes, prev, pager, next, jumper"
              @size-change="handleResetPageSizeChange"
              @current-change="handleResetPageChange"
            />
          </div>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <!-- 新增/编辑用户弹窗 -->
    <el-dialog
      v-model="dialogVisible"
      :title="dialogMode === 'edit' ? '编辑用户' : '新增用户'"
      width="500px"
      :close-on-click-modal="false"
    >
      <el-form :model="formData" label-width="100px">
        <el-form-item label="用户名">
          <el-input v-model="formData.username" :disabled="dialogMode === 'edit'" />
        </el-form-item>
        <el-form-item v-if="dialogMode === 'add'" label="密码">
          <el-input v-model="formData.password" type="password" show-password />
        </el-form-item>
        <el-form-item v-if="dialogMode === 'edit'" label="重置密码">
          <el-input v-model="formData.new_password" type="password" show-password placeholder="不修改请留空" />
        </el-form-item>
        <el-form-item label="姓名">
          <el-input v-model="formData.real_name" />
        </el-form-item>
        <el-form-item label="邮箱">
          <el-input v-model="formData.email" />
        </el-form-item>
        <el-form-item label="手机号">
          <el-input v-model="formData.phone" />
        </el-form-item>
        <el-form-item label="部门">
          <el-input v-model="formData.department" placeholder="用于「本部门」数据范围" />
        </el-form-item>
        <el-form-item label="角色">
          <el-select
            v-model="formData.role_ids"
            multiple
            placeholder="请选择角色"
            style="width: 100%"
            :disabled="dialogMode === 'edit' && formData.is_superuser"
          >
            <el-option v-for="r in roleOptions" :key="r.id" :label="r.name" :value="r.id" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="dialogMode === 'edit'" label="账号状态">
          <el-switch v-model="formData.is_active" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitLoading" @click="handleSubmit">确定</el-button>
      </template>
    </el-dialog>

    <!-- 角色分配弹窗 -->
    <el-dialog
      v-model="permDialogVisible"
      :title="`角色分配 - ${currentUser?.real_name || currentUser?.username}`"
      width="520px"
      :close-on-click-modal="false"
    >
      <el-alert
        v-if="currentUser?.is_superuser"
        title="超级管理员拥有全部权限，无需分配角色"
        type="info"
        show-icon
        :closable="false"
        style="margin-bottom: 16px"
      />
      <el-form label-width="90px">
        <el-form-item label="角色">
          <el-select
            v-model="permForm.role_ids"
            multiple
            placeholder="请选择角色"
            style="width: 100%"
            :disabled="currentUser?.is_superuser"
          >
            <el-option v-for="r in roleOptions" :key="r.id" :label="r.name" :value="r.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="部门">
          <el-input
            v-model="permForm.department"
            placeholder="用于「本部门」数据范围"
            :disabled="currentUser?.is_superuser"
          />
        </el-form-item>
      </el-form>
      <el-alert
        type="info"
        :closable="false"
        show-icon
        title="用户权限由所选角色决定，多个角色取并集；清空角色即无任何业务权限。"
      />
      <template #footer>
        <el-button @click="permDialogVisible = false">取消</el-button>
        <el-button
          v-if="!currentUser?.is_superuser"
          type="primary"
          :loading="submitLoading"
          @click="handlePermSubmit"
        >保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { getUserList, createUser, updateUser, deleteUser, getPasswordResetList, handlePasswordReset, getRoleList } from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
// users.update 收归超管：编辑用户、分配角色、处理重置申请都只有超管能做
const isSuperuser = computed(() => !!userStore.userInfo?.is_superuser)

const loading = ref(false)
const userList = ref([])

const activeTab = ref('users')
const resetFilter = ref('')
const resetLoading = ref(false)
const resetList = ref([])
const pendingCount = ref(0)
const resetPage = ref(1)
const resetPageSize = ref(20)
const resetTotal = ref(0)

const handleTabChange = (tab) => {
  if (tab === 'reset') {
    loadResetList()
  }
}

const loadResetList = async () => {
  resetLoading.value = true
  try {
    const params = {
      page: resetPage.value,
      page_size: resetPageSize.value,
    }
    if (resetFilter.value) params.status = resetFilter.value
    const res = await getPasswordResetList(params)
    resetList.value = res.results || []
    resetTotal.value = res.count || 0
    pendingCount.value = res.pending_count || 0
  } finally {
    resetLoading.value = false
  }
}

// 切换筛选条件时回到第一页
const handleResetFilterChange = () => {
  resetPage.value = 1
  loadResetList()
}

const handleResetPageChange = (page) => {
  resetPage.value = page
  loadResetList()
}

const handleResetPageSizeChange = (size) => {
  resetPageSize.value = size
  resetPage.value = 1
  loadResetList()
}

const handleApprove = async (row) => {
  try {
    await ElMessageBox.confirm(
      `确定要为用户「${row.requester_username}」重置密码吗？`,
      '提示',
      { type: 'warning' }
    )
  } catch (e) {
    return
  }
  try {
    const res = await handlePasswordReset(row.id, { action: 'approve' })
    ElMessage.success(`密码已重置为：${res.temp_password}`)
    loadResetList()
  } catch (e) {
    //
  }
}

const handleReject = async (row) => {
  let remark
  try {
    const { value } = await ElMessageBox.prompt(
      '请输入拒绝原因（选填）',
      '拒绝申请',
      {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        inputPlaceholder: '选填',
        type: 'warning',
      }
    )
    remark = value || ''
  } catch (e) {
    // 用户取消
    return
  }
  try {
    await handlePasswordReset(row.id, { action: 'reject', remark })
    ElMessage.success('已拒绝')
    loadResetList()
  } catch (e) {
    // 错误已在拦截器中提示
  }
}

onMounted(() => {
  loadUsers()
  loadRoleOptions()
})

const currentPage = ref(1)
const pageSize = ref(20)
const total = ref(0)

// 角色选项：用户权限由角色决定，表单只做分配
const roleOptions = ref([])

const loadRoleOptions = async () => {
  try {
    const res = await getRoleList({ page_size: 200 })
    roleOptions.value = res.results || res || []
  } catch (e) {
    roleOptions.value = []
  }
}

const loadUsers = async () => {
  loading.value = true
  try {
    const res = await getUserList({
      page: currentPage.value,
      page_size: pageSize.value,
    })
    userList.value = res.results || []
    total.value = res.count || 0
  } finally {
    loading.value = false
  }
}

const handlePageChange = (page) => {
  currentPage.value = page
  loadUsers()
}

const handleSizeChange = (size) => {
  pageSize.value = size
  currentPage.value = 1
  loadUsers()
}

// 新增/编辑
const dialogVisible = ref(false)
const dialogMode = ref('add')
const submitLoading = ref(false)
const currentUser = ref(null)

const defaultForm = () => ({
  id: null,
  username: '',
  password: '',
  new_password: '',
  real_name: '',
  email: '',
  phone: '',
  department: '',
  role_ids: [],
  is_active: true,
})
const formData = reactive(defaultForm())

const handleAdd = () => {
  Object.assign(formData, defaultForm())
  dialogMode.value = 'add'
  dialogVisible.value = true
}

const handleEdit = (row) => {
  Object.assign(formData, defaultForm(), row)
  dialogMode.value = 'edit'
  dialogVisible.value = true
}

const handleSubmit = async () => {
  if (!formData.username) {
    ElMessage.warning('请输入用户名')
    return
  }
  if (dialogMode.value === 'add' && !formData.password) {
    ElMessage.warning('请输入密码')
    return
  }
  submitLoading.value = true
  try {
    if (dialogMode.value === 'add') {
      await createUser(formData)
      ElMessage.success('创建成功')
    } else {
      const updateData = {
        real_name: formData.real_name,
        email: formData.email,
        phone: formData.phone,
        department: formData.department,
        role_ids: formData.role_ids,
        is_active: formData.is_active,
      }
      if (formData.new_password) {
        updateData.new_password = formData.new_password
      }
      await updateUser(formData.id, updateData)
      ElMessage.success('更新成功')
    }
    dialogVisible.value = false
    loadUsers()
  } finally {
    submitLoading.value = false
  }
}

const handleDelete = (row) => {
  ElMessageBox.confirm(`确定要删除用户「${row.username}」吗？`, '提示', { type: 'warning' })
    .then(async () => {
      await deleteUser(row.id)
      ElMessage.success('删除成功')
      loadUsers()
    })
    .catch(() => {})
}

// 权限配置
const permDialogVisible = ref(false)
const permForm = reactive({})

const handlePerm = (row) => {
  currentUser.value = row
  permForm.role_ids = [...(row.role_ids || [])]
  permForm.department = row.department || ''
  permDialogVisible.value = true
}

const handlePermSubmit = async () => {
  submitLoading.value = true
  try {
    await updateUser(currentUser.value.id, {
      role_ids: permForm.role_ids,
      department: permForm.department,
    })
    ElMessage.success('权限保存成功')
    permDialogVisible.value = false
    loadUsers()
  } finally {
    submitLoading.value = false
  }
}
</script>
