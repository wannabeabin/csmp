<template>
  <div class="page-container">
    <el-card shadow="never">
      <el-tabs v-model="activeTab" @tab-change="handleTabChange">
        <el-tab-pane label="用户列表" name="users">
          <div class="table-toolbar">
            <div class="toolbar-left">
              <el-button type="primary" @click="handleAdd">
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
        <el-table-column label="角色" width="100" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.is_superuser" type="danger" size="small">超管</el-tag>
            <el-tag v-else size="small">普通</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="date_joined" label="创建时间" width="120" align="center" />
        <el-table-column label="操作" width="180" fixed="right" align="center">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="handleEdit(row)">编辑</el-button>
            <el-button link type="primary" size="small" @click="handlePerm(row)">权限</el-button>
            <el-button
              v-if="!row.is_superuser"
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
              <el-radio-group v-model="resetFilter" size="small" @change="loadResetList">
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
                <template v-if="row.status === 'pending'">
                  <el-button link type="success" size="small" @click="handleApprove(row)">
                    重置密码
                  </el-button>
                  <el-button link type="danger" size="small" @click="handleReject(row)">
                    拒绝
                  </el-button>
                </template>
                <span v-else class="text-disabled">已处理</span>
              </template>
            </el-table-column>
          </el-table>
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
        <el-form-item v-if="dialogMode === 'edit'" label="账号状态">
          <el-switch v-model="formData.is_active" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitLoading" @click="handleSubmit">确定</el-button>
      </template>
    </el-dialog>

    <!-- 权限配置弹窗 -->
    <el-dialog
      v-model="permDialogVisible"
      :title="`权限配置 - ${currentUser?.real_name || currentUser?.username}`"
      width="600px"
      :close-on-click-modal="false"
    >
      <el-alert
        v-if="currentUser?.is_superuser"
        title="超级管理员拥有全部权限，无需配置"
        type="info"
        show-icon
        :closable="false"
        style="margin-bottom: 16px"
      />
      <div v-if="!currentUser?.is_superuser">
        <el-form label-width="120px">
          <el-divider content-position="left">页面查看</el-divider>
          <el-row :gutter="16">
            <el-col :span="12">
              <el-form-item label="首页看板">
                <el-switch v-model="permForm.can_view_dashboard" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="汽车项目">
                <el-switch v-model="permForm.can_view_car_projects" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="单车项目">
                <el-switch v-model="permForm.can_view_bike_projects" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="汽车合同">
                <el-switch v-model="permForm.can_view_car_contracts" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="单车合同">
                <el-switch v-model="permForm.can_view_bike_contracts" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="汽车结算">
                <el-switch v-model="permForm.can_view_car_settlements" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="单车结算">
                <el-switch v-model="permForm.can_view_bike_settlements" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="项目投入">
                <el-switch v-model="permForm.can_view_investments" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="项目文件">
                <el-switch v-model="permForm.can_view_documents" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="杂项备查">
                <el-switch v-model="permForm.can_view_misc" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="往来单位">
                <el-switch v-model="permForm.can_view_business_partners" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="回本预测">
                <el-switch v-model="permForm.can_view_payback" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="操作日志">
                <el-switch v-model="permForm.can_view_logs" />
              </el-form-item>
            </el-col>
          </el-row>

          <el-divider content-position="left">编辑权限</el-divider>
          <el-row :gutter="16">
            <el-col :span="12">
              <el-form-item label="编辑汽车项目">
                <el-switch v-model="permForm.can_edit_car_projects" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="编辑单车项目">
                <el-switch v-model="permForm.can_edit_bike_projects" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="编辑汽车合同">
                <el-switch v-model="permForm.can_edit_car_contracts" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="编辑单车合同">
                <el-switch v-model="permForm.can_edit_bike_contracts" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="编辑汽车结算">
                <el-switch v-model="permForm.can_edit_car_settlements" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="编辑单车结算">
                <el-switch v-model="permForm.can_edit_bike_settlements" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="编辑项目投入">
                <el-switch v-model="permForm.can_edit_investments" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="编辑项目文件">
                <el-switch v-model="permForm.can_edit_documents" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="编辑杂项备查">
                <el-switch v-model="permForm.can_edit_misc" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="编辑往来单位">
                <el-switch v-model="permForm.can_edit_business_partners" />
              </el-form-item>
            </el-col>
          </el-row>

          <el-divider content-position="left">其他权限</el-divider>
          <el-row :gutter="16">
            <el-col :span="12">
              <el-form-item label="批量导入">
                <el-switch v-model="permForm.can_import" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="导出Excel">
                <el-switch v-model="permForm.can_export" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="用户管理">
                <el-switch v-model="permForm.can_manage_users" />
              </el-form-item>
            </el-col>
          </el-row>
        </el-form>
      </div>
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
import { ref, reactive, onMounted } from 'vue'
import { getUserList, createUser, updateUser, deleteUser, getPasswordResetList, handlePasswordReset } from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'

const loading = ref(false)
const userList = ref([])

const activeTab = ref('users')
const resetFilter = ref('')
const resetLoading = ref(false)
const resetList = ref([])
const pendingCount = ref(0)

const handleTabChange = (tab) => {
  if (tab === 'reset') {
    loadResetList()
  }
}

const loadResetList = async () => {
  resetLoading.value = true
  try {
    const params = {}
    if (resetFilter.value) params.status = resetFilter.value
    const res = await getPasswordResetList(params)
    resetList.value = res.results || []
    pendingCount.value = res.pending_count || 0
  } finally {
    resetLoading.value = false
  }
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
  let remark = ''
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
})

const currentPage = ref(1)
const pageSize = ref(20)
const total = ref(0)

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
  Object.assign(permForm, row.permissions || {})
  permDialogVisible.value = true
}

const handlePermSubmit = async () => {
  submitLoading.value = true
  try {
    await updateUser(currentUser.value.id, { permissions: permForm })
    ElMessage.success('权限保存成功')
    permDialogVisible.value = false
    loadUsers()
  } finally {
    submitLoading.value = false
  }
}
</script>
