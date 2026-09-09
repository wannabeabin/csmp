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
        <el-table-column label="电子文件" width="120" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.file_name" type="success" size="small">已上传</el-tag>
            <el-tag v-else type="info" size="small">无</el-tag>
          </template>
        </el-table-column>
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
        <el-table-column label="操作" width="180" fixed="right" align="center">
          <template #default="{ row }">
            <el-button
              v-if="row.file_name"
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
      width="620px"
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

        <!-- 文件上传区域 -->
        <el-form-item label="电子文件">
          <!-- 编辑模式：已有文件且未选择新文件 -->
          <div v-if="dialogMode === 'edit' && formData.file_name && !replaceMode" style="width: 100%">
            <div class="file-info-row">
              <el-icon color="#67c23a"><Document /></el-icon>
              <span class="file-name-text">{{ formData.file_name }}</span>
              <span class="file-size-text" v-if="formData.file_size">（{{ formatFileSize(formData.file_size) }}）</span>
            </div>
            <div style="margin-top: 8px; display: flex; gap: 8px">
              <el-button type="primary" size="small" @click="handleDownload(formData)">
                <el-icon><Download /></el-icon>下载
              </el-button>
              <el-button size="small" @click="handleStartReplace">
                <el-icon><Refresh /></el-icon>替换文件
              </el-button>
              <el-button link type="danger" size="small" @click="handleRemoveFile">移除文件</el-button>
            </div>
          </div>

          <!-- 新增模式 或 编辑替换 或 编辑无文件 -->
          <div v-else style="width: 100%">
            <el-upload
              drag
              :auto-upload="false"
              :show-file-list="false"
              :on-change="handleFileSelect"
            >
              <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
              <div class="el-upload__text">将文件拖到此处，或 <em>点击上传</em></div>
              <template #tip>
                <div class="el-upload__tip">格式不限，大小不超过 66MB</div>
              </template>
            </el-upload>
            <div v-if="selectedFile" class="selected-file-info">
              <el-icon color="#67c23a"><Document /></el-icon>
              <span>{{ selectedFile.name }}</span>
              <span class="file-size-text">（{{ formatFileSize(selectedFile.size) }}）</span>
              <el-button link type="danger" size="small" @click="selectedFile = null">移除</el-button>
            </div>
            <el-button
              v-if="replaceMode"
              link
              type="primary"
              size="small"
              style="margin-top: 8px"
              @click="handleCancelReplace"
            >取消替换，保留原文件</el-button>
          </div>
        </el-form-item>

        <el-row :gutter="16">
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
  uploadDocumentFile,
  downloadDocumentFile,
  removeDocumentFile,
  exportQueryExcel,
} from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Search, RefreshLeft, Plus, Document, Download, Refresh, UploadFilled,
} from '@element-plus/icons-vue'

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
const selectedFile = ref(null)
const replaceMode = ref(false)

const defaultForm = () => ({
  id: null,
  document_name: '',
  document_type: '',
  document_no: '',
  sign_date: '',
  issuing_authority: '',
  file_name: '',
  file_path: '',
  file_size: null,
  file_uploaded_at: null,
  quick_code: '',
  remark: '',
  project_links_input: [],
})
const formData = reactive(defaultForm())

const handleAdd = () => {
  Object.assign(formData, defaultForm())
  selectedFile.value = null
  replaceMode.value = false
  dialogMode.value = 'add'
  dialogVisible.value = true
}

const handleEdit = (row) => {
  Object.assign(formData, defaultForm(), row, {
    project_links_input: (row.project_links || []).map((l) => l.project_name),
  })
  selectedFile.value = null
  replaceMode.value = false
  dialogMode.value = 'edit'
  dialogVisible.value = true
}

const handleFileSelect = (file) => {
  const raw = file.raw
  if (raw && raw.size > 66 * 1024 * 1024) {
    ElMessage.error('文件大小不能超过 66MB')
    return
  }
  selectedFile.value = raw
}

const handleRemoveFile = () => {
  ElMessageBox.confirm('确定要移除当前文件吗？移除后不可恢复。', '提示', { type: 'warning' })
    .then(async () => {
      try {
        await removeDocumentFile(formData.id)
        formData.file_name = ''
        formData.file_path = ''
        formData.file_size = null
        formData.file_uploaded_at = null
        ElMessage.success('文件已移除')
        loadList()
      } catch (e) {
        ElMessage.error('文件移除失败')
      }
    })
    .catch(() => {})
}

const handleStartReplace = () => {
  selectedFile.value = null
  replaceMode.value = true
}

const handleCancelReplace = () => {
  selectedFile.value = null
  replaceMode.value = false
}

const formatFileSize = (bytes) => {
  if (!bytes) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

const handleSubmit = async () => {
  if (!formData.document_name) {
    ElMessage.warning('请输入文件名称')
    return
  }
  submitLoading.value = true
  try {
    // 提交数据（不含文件，文件单独上传）
    const payload = {
      document_name: formData.document_name,
      document_type: formData.document_type || null,
      document_no: formData.document_no || null,
      sign_date: formData.sign_date || null,
      issuing_authority: formData.issuing_authority || null,
      quick_code: formData.quick_code || null,
      remark: formData.remark || null,
      project_links_input: formData.project_links_input,
    }

    if (dialogMode.value === 'add') {
      const res = await createDocument(payload)
      if (selectedFile.value) {
        try {
          await uploadDocumentFile(res.id, selectedFile.value)
          ElMessage.success('新增成功，文件已上传')
        } catch {
          ElMessage.warning('记录已创建，但文件上传失败，请稍后在编辑中重新上传')
        }
      } else {
        ElMessage.success('新增成功')
      }
    } else {
      await updateDocument(formData.id, payload)
      if (selectedFile.value) {
        try {
          await uploadDocumentFile(formData.id, selectedFile.value)
          ElMessage.success('更新成功，文件已替换')
        } catch {
          ElMessage.warning('记录已更新，但文件上传失败，请稍后重新上传')
        }
      } else {
        ElMessage.success('更新成功')
      }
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

const handleDownload = async (row) => {
  try {
    await downloadDocumentFile(row.id)
  } catch {
    ElMessage.error('下载失败')
  }
}

// 导出Excel
const exportLoading = ref(false)
const handleExport = async () => {
  exportLoading.value = true
  try {
    const params = {
      document_type: filterForm.document_type,
      search: filterForm.search,
    }
    await exportQueryExcel('project-documents', params, '项目文件导出')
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

.file-info-row { display: flex; align-items: center; gap: 6px; }
.file-name-text { max-width: 260px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.file-size-text { color: #909399; font-size: 12px; }
.selected-file-info {
  display: flex; align-items: center; gap: 6px;
  margin-top: 8px; padding: 8px 12px;
  background: #f0f9eb; border-radius: 4px;
}
</style>
