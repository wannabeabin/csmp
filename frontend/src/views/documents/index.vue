<template>
  <div class="page-container">
    <el-card class="filter-card" shadow="never">
      <el-form :inline="true" :model="filterForm" @submit.prevent>
        <el-form-item label="文件类型">
          <el-input v-model="filterForm.document_type" placeholder="全部" clearable style="width: 140px" />
        </el-form-item>
        <el-form-item label="关键词">
          <el-input
            v-model="filterForm.search"
            placeholder="文件名/编号/出具单位"
            clearable
            style="width: 220px"
            @keyup.enter="loadList"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="loadList"><el-icon><Search /></el-icon>查询</el-button>
          <el-button @click="resetFilter"><el-icon><RefreshLeft /></el-icon>重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card shadow="never">
      <div class="table-toolbar">
        <div class="toolbar-left">
          <el-button v-if="canEdit" type="primary" @click="handleAdd">
            <el-icon><Plus /></el-icon>新增文件
          </el-button>
        </div>
        <div class="toolbar-right">
          <span style="color: #909399; font-size: 13px">共 {{ total }} 条</span>
        </div>
      </div>

      <el-table :data="tableData" stripe v-loading="loading">
        <el-table-column prop="document_name" label="文件名称" min-width="180" show-overflow-tooltip />
        <el-table-column prop="document_type" label="文件性质" width="100" />
        <el-table-column prop="document_no" label="文件编号" width="140" />
        <el-table-column prop="sign_date" label="日期" width="110" align="center" />
        <el-table-column prop="issuing_authority" label="出具单位" width="140" show-overflow-tooltip />
        <el-table-column prop="quick_code" label="快速查询码" width="110" />
        <el-table-column label="关联小区" min-width="150">
          <template #default="{ row }">
            <el-tag
              v-for="link in row.project_links"
              :key="link.id"
              size="small"
              style="margin-right: 4px; margin-bottom: 4px"
            >{{ link.project_name }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="160" fixed="right" align="center">
          <template #default="{ row }">
            <el-button
              v-if="row.file_path"
              link
              type="primary"
              size="small"
              @click="handleDownload(row)"
            >下载</el-button>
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
      :title="dialogMode === 'edit' ? '编辑文件' : '新增文件'"
      width="600px"
      :close-on-click-modal="false"
    >
      <el-form :model="formData" label-width="100px">
        <el-form-item label="文件名称">
          <el-input v-model="formData.document_name" />
        </el-form-item>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="文件性质">
              <el-input v-model="formData.document_type" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="文件编号">
              <el-input v-model="formData.document_no" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="签署日期">
              <el-date-picker v-model="formData.sign_date" type="date" style="width: 100%" value-format="YYYY-MM-DD" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="出具单位">
              <el-input v-model="formData.issuing_authority" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="上传文件">
              <el-upload
                :auto-upload="false"
                :limit="1"
                :on-change="handleFileChange"
              >
                <el-button>选择文件</el-button>
              </el-upload>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="快速查询码">
              <el-input v-model="formData.quick_code" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="关联小区">
          <el-select
            v-model="formData.project_links_input"
            multiple
            filterable
            allow-create
            default-first-option
            placeholder="输入小区名，回车添加"
            style="width: 100%"
          >
            <el-option v-for="p in projects" :key="p" :label="p" :value="p" />
          </el-select>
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
  getDocumentList,
  createDocument,
  updateDocument,
  deleteDocument,
} from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'

const userStore = useUserStore()
const canEdit = computed(() => userStore.hasPerm('can_edit_documents'))

const loading = ref(false)
const tableData = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)
const projects = ref([])

const filterForm = reactive({
  document_type: '',
  search: '',
})

const loadList = async () => {
  loading.value = true
  try {
    const params = {
      page: currentPage.value,
      page_size: pageSize.value,
    }
    if (filterForm.document_type) params.document_type = filterForm.document_type
    if (filterForm.search) params.search = filterForm.search

    const res = await getDocumentList(params)
    tableData.value = res.results || []
    total.value = res.count || 0

    // 收集小区名
    const all = new Set()
    tableData.value.forEach((d) => {
      ;(d.project_links || []).forEach((l) => all.add(l.project_name))
    })
    projects.value = [...all]
  } finally {
    loading.value = false
  }
}

const resetFilter = () => {
  filterForm.document_type = ''
  filterForm.search = ''
  currentPage.value = 1
  loadList()
}

const handlePageChange = (p) => {
  currentPage.value = p
  loadList()
}

const handleSizeChange = (s) => {
  pageSize.value = s
  currentPage.value = 1
  loadList()
}

// 弹窗
const dialogVisible = ref(false)
const dialogMode = ref('add')
const submitLoading = ref(false)
const uploadFile = ref(null)

const defaultForm = () => ({
  id: null,
  document_name: '',
  document_type: '',
  document_no: '',
  sign_date: '',
  issuing_authority: '',
  quick_code: '',
  remark: '',
  project_links_input: [],
})
const formData = reactive(defaultForm())

const handleAdd = () => {
  Object.assign(formData, defaultForm())
  uploadFile.value = null
  dialogMode.value = 'add'
  dialogVisible.value = true
}

const handleEdit = (row) => {
  Object.assign(formData, defaultForm(), row, {
    project_links_input: (row.project_links || []).map((l) => l.project_name),
  })
  uploadFile.value = null
  dialogMode.value = 'edit'
  dialogVisible.value = true
}

const handleFileChange = (file) => {
  uploadFile.value = file.raw
}

const handleSubmit = async () => {
  if (!formData.document_name) {
    ElMessage.warning('请输入文件名称')
    return
  }
  submitLoading.value = true
  try {
    // 用 FormData 提交（支持文件上传）
    const fd = new FormData()
    Object.keys(formData).forEach((key) => {
      if (key === 'project_links_input' || key === 'id' || formData[key] === undefined || formData[key] === null) return
      fd.append(key, formData[key])
    })
    // 关联小区
    formData.project_links_input.forEach((name, idx) => {
      fd.append(`project_links_input[${idx}]`, name)
    })
    if (uploadFile.value) {
      fd.append('file_path', uploadFile.value)
    }

    // 注意：文件上传需要单独处理 API，这里简化用现有的接口
    if (dialogMode.value === 'add') {
      await createDocument(Object.fromEntries(fd))
      ElMessage.success('新增成功')
    } else {
      await updateDocument(formData.id, Object.fromEntries(fd))
      ElMessage.success('更新成功')
    }
    dialogVisible.value = false
    loadList()
  } finally {
    submitLoading.value = false
  }
}

const handleDelete = (row) => {
  ElMessageBox.confirm(`确定要删除「${row.document_name}」吗？`, '提示', {
    type: 'warning',
  })
    .then(async () => {
      await deleteDocument(row.id)
      ElMessage.success('删除成功')
      loadList()
    })
    .catch(() => {})
}

const handleDownload = (row) => {
  if (row.file_path) {
    window.open(row.file_path, '_blank')
  }
}

onMounted(() => {
  loadList()
})
</script>

<style scoped>
.page-container {
  min-height: 100%;
}

.filter-card {
  margin-bottom: 16px;
}

.filter-card :deep(.el-card__body) {
  padding: 16px 20px 0;
}

.table-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.pagination {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}
</style>
