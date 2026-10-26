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
            placeholder="公司名称/账号/信用代码"
            clearable
            style="width: 240px"
            @keyup.enter="handleQuery"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleQuery"><el-icon><Search /></el-icon>查询</el-button>
          <el-button @click="resetFilter"><el-icon><RefreshLeft /></el-icon>重置</el-button>
          <el-button
            v-if="userStore.hasModulePerm('partners', 'export')"
            type="success"
            :loading="exportLoading"
            @click="handleExport"
          >
            <el-icon><Download /></el-icon>导出Excel
          </el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card shadow="never">
      <div class="table-toolbar">
        <div class="toolbar-left">
          <el-button v-if="canCreate" type="primary" @click="handleAdd">
            <el-icon><Plus /></el-icon>新增往来单位
          </el-button>
        </div>
        <div class="toolbar-right">
          <span class="toolbar-count">共 {{ total }} 条</span>
        </div>
      </div>

      <el-table :data="tableData" stripe v-loading="loading">
        <el-table-column prop="name" label="公司名称" min-width="220" show-overflow-tooltip />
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
        <el-table-column label="操作" width="90" fixed="right" align="center">
          <template #default="{ row }">
            <el-button v-if="canUpdate" link type="primary" size="small" @click="handleEdit(row)">编辑</el-button>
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
      <el-form ref="formRef" :model="formData" :rules="formRules" label-width="110px">
        <el-form-item label="公司名称" prop="name" required>
          <el-input v-model="formData.name" placeholder="请输入公司全称" maxlength="200" />
        </el-form-item>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="统一社会信用代码" prop="credit_code">
              <el-input v-model="formData.credit_code" placeholder="选填" maxlength="50" />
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
        <el-form-item label="开户行" prop="bank_name">
          <el-input v-model="formData.bank_name" placeholder="请输入开户银行名称" maxlength="200" />
        </el-form-item>
        <el-form-item label="账号" prop="bank_account">
          <el-input v-model="formData.bank_account" placeholder="请输入银行账号" maxlength="50" />
        </el-form-item>
        <el-divider content-position="left">联系方式</el-divider>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="联系人" prop="contact_person">
              <el-input v-model="formData.contact_person" maxlength="50" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="联系电话" prop="phone">
              <el-input v-model="formData.phone" maxlength="30" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="公司地址" prop="address">
          <el-input v-model="formData.address" maxlength="200" />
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
  exportQueryExcel,
} from '@/api'
import { ElMessage } from 'element-plus'

const userStore = useUserStore()
const canCreate = computed(() => userStore.hasModulePerm('partners', 'create'))
const canUpdate = computed(() => userStore.hasModulePerm('partners', 'update'))

const formRef = ref(null)

// 长度与后端模型字段保持一致，超长直接在前端拦下，避免提交后 400
const formRules = {
  name: [
    { required: true, message: '请输入公司名称', trigger: 'blur' },
    { max: 200, message: '公司名称不能超过 200 个字符', trigger: 'blur' },
  ],
  credit_code: [{ max: 50, message: '统一社会信用代码不能超过 50 个字符', trigger: 'blur' }],
  bank_name: [{ max: 200, message: '开户行不能超过 200 个字符', trigger: 'blur' }],
  bank_account: [{ max: 50, message: '账号不能超过 50 个字符', trigger: 'blur' }],
  contact_person: [{ max: 50, message: '联系人不能超过 50 个字符', trigger: 'blur' }],
  phone: [{ max: 30, message: '联系电话不能超过 30 个字符', trigger: 'blur' }],
  address: [{ max: 200, message: '公司地址不能超过 200 个字符', trigger: 'blur' }],
}

const loading = ref(false)
const tableData = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)

const filterForm = reactive({
  is_active: '',
  search: '',
})

// 查询时回到第一页，避免在第 N 页查到空结果
const handleQuery = () => {
  currentPage.value = 1
  loadList()
}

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
  try {
    await formRef.value.validate()
  } catch (e) {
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
