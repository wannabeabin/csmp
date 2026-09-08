<template>
  <div class="page-container">
    <el-card class="filter-card" shadow="never">
      <el-form :inline="true" :model="filterForm" @submit.prevent>
        <el-form-item label="状态">
          <el-select v-model="filterForm.is_active" placeholder="全部" clearable style="width: 120px">
            <el-option label="启用" :value="true" />
            <el-option label="停用" :value="false" />
          </el-select>
        </el-form-item>
        <el-form-item label="关键词">
          <el-input
            v-model="filterForm.search"
            placeholder="公司名称/简称/账户标签/信用代码"
            clearable
            style="width: 240px"
            @keyup.enter="loadList"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="loadList"><el-icon><Search /></el-icon>查询</el-button>
          <el-button @click="resetFilter"><el-icon><RefreshLeft /></el-icon>重置</el-button>
          <el-button type="success" :loading="exportLoading" @click="handleExport">
            <el-icon><Download /></el-icon>导出Excel
          </el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card shadow="never">
      <div class="table-toolbar">
        <div class="toolbar-left">
          <el-button v-if="canEdit" type="primary" @click="handleAdd">
            <el-icon><Plus /></el-icon>新增往来单位
          </el-button>
        </div>
        <div class="toolbar-right">
          <span style="color: #909399; font-size: 13px">共 {{ total }} 条</span>
        </div>
      </div>

      <el-table :data="tableData" stripe v-loading="loading">
        <el-table-column prop="name" label="公司名称" min-width="220" show-overflow-tooltip />
        <el-table-column prop="short_name" label="简称" width="100" show-overflow-tooltip />
        <el-table-column prop="account_label" label="账户标签" width="110" show-overflow-tooltip />
        <el-table-column prop="bank_name" label="开户行" min-width="180" show-overflow-tooltip />
        <el-table-column prop="bank_account" label="账号" width="180" show-overflow-tooltip />
        <el-table-column prop="contact_person" label="联系人" width="100" />
        <el-table-column prop="phone" label="联系电话" width="130" />
        <el-table-column label="状态" width="80" align="center">
          <template #default="{ row }">
            <el-tag :type="row.is_active ? 'success' : 'info'" size="small">
              {{ row.is_active ? '启用' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="160" fixed="right" align="center">
          <template #default="{ row }">
            <el-button v-if="canEdit" link type="primary" size="small" @click="handleEdit(row)">编辑</el-button>
            <el-button v-if="canEdit" link type="danger" size="small" @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :page-sizes="[10, 20, 50]"
          :total="total"
          layout="total, sizes, prev, pager, next, jumper"
          @size-change="handleSizeChange"
          @current-change="handlePageChange"
        />
      </div>
    </el-card>

    <el-dialog
      v-model="dialogVisible"
      :title="dialogMode === 'edit' ? '编辑往来单位' : '新增往来单位'"
      width="680px"
      :close-on-click-modal="false"
    >
      <el-form :model="formData" label-width="110px">
        <el-form-item label="公司名称" required>
          <el-input v-model="formData.name" placeholder="请输入公司全称" />
        </el-form-item>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="简称">
              <el-input v-model="formData.short_name" placeholder="选填" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="账户标签">
              <el-input v-model="formData.account_label" placeholder="如：基本户、一般户" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="统一社会信用代码">
              <el-input v-model="formData.credit_code" placeholder="选填" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="状态">
              <el-switch v-model="formData.is_active" active-text="启用" inactive-text="停用" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-divider content-position="left">银行账户</el-divider>
        <el-form-item label="开户行">
          <el-input v-model="formData.bank_name" placeholder="请输入开户银行名称" />
        </el-form-item>
        <el-form-item label="账号">
          <el-input v-model="formData.bank_account" placeholder="请输入银行账号" />
        </el-form-item>
        <el-divider content-position="left">联系方式</el-divider>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="联系人">
              <el-input v-model="formData.contact_person" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="联系电话">
              <el-input v-model="formData.phone" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="公司地址">
          <el-input v-model="formData.address" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="formData.remark" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitLoading" @click="handleSubmit">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useUserStore } from '@/stores/user'
import {
  getBusinessPartnerList,
  createBusinessPartner,
  updateBusinessPartner,
  deleteBusinessPartner,
  exportQueryExcel,
} from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'

const userStore = useUserStore()
const canEdit = computed(() => userStore.hasPerm('can_edit_business_partners'))

const loading = ref(false)
const tableData = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)

const filterForm = reactive({
  is_active: '',
  search: '',
})

const loadList = async () => {
  loading.value = true
  try {
    const params = {
      page: currentPage.value,
      page_size: pageSize.value,
    }
    if (filterForm.is_active !== '') params.is_active = filterForm.is_active
    if (filterForm.search) params.search = filterForm.search

    const res = await getBusinessPartnerList(params)
    tableData.value = res.results || []
    total.value = res.count || 0
  } finally {
    loading.value = false
  }
}

const resetFilter = () => {
  filterForm.is_active = ''
  filterForm.search = ''
  currentPage.value = 1
  loadList()
}

const handlePageChange = (p) => { currentPage.value = p; loadList() }
const handleSizeChange = (s) => { pageSize.value = s; currentPage.value = 1; loadList() }

const dialogVisible = ref(false)
const dialogMode = ref('add')
const submitLoading = ref(false)

const defaultForm = () => ({
  id: null,
  name: '',
  short_name: '',
  account_label: '',
  credit_code: '',
  bank_name: '',
  bank_account: '',
  address: '',
  phone: '',
  contact_person: '',
  remark: '',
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
  if (!formData.name) {
    ElMessage.warning('请输入公司名称')
    return
  }
  submitLoading.value = true
  try {
    if (dialogMode.value === 'add') {
      await createBusinessPartner(formData)
      ElMessage.success('新增成功')
    } else {
      await updateBusinessPartner(formData.id, formData)
      ElMessage.success('更新成功')
    }
    dialogVisible.value = false
    loadList()
  } finally {
    submitLoading.value = false
  }
}

const handleDelete = (row) => {
  ElMessageBox.confirm(`确定要删除「${row.name}」吗？`, '提示', { type: 'warning' })
    .then(async () => {
      await deleteBusinessPartner(row.id)
      ElMessage.success('删除成功')
      loadList()
    })
    .catch(() => {})
}

// 导出Excel
const exportLoading = ref(false)
const handleExport = async () => {
  exportLoading.value = true
  try {
    const params = {
      is_active: filterForm.is_active,
      search: filterForm.search,
    }
    await exportQueryExcel('business-partners', params, '往来单位导出')
    ElMessage.success('导出成功')
  } catch (e) {
    ElMessage.error('导出失败')
  } finally {
    exportLoading.value = false
  }
}

onMounted(() => {
  loadList()
})
</script>

<style scoped>
.page-container { min-height: 100%; }
.filter-card { margin-bottom: 16px; }
.filter-card :deep(.el-card__body) { padding: 16px 20px 0; }
.table-toolbar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; }
.pagination { margin-top: 16px; display: flex; justify-content: flex-end; }
</style>
