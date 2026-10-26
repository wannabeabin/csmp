<template>
  <div class="page-container">
    <el-card class="filter-card" shadow="never">
      <el-form :inline="true" :model="filterForm" @submit.prevent>
        <el-form-item label="类型">
          <el-select v-model="filterForm.record_type" placeholder="全部" clearable style="width: 140px">
            <el-option v-for="t in typeOptions" :key="t.id" :label="t.name" :value="t.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="关键字">
          <el-input
            v-model="filterForm.search"
            placeholder="标题、编号、签署方"
            clearable
            style="width: 240px"
            @keyup.enter="handleQuery"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleQuery"><el-icon><Search /></el-icon>查询</el-button>
          <el-button @click="resetFilter"><el-icon><RefreshLeft /></el-icon>重置</el-button>
          <el-button
            v-if="userStore.hasModulePerm('misc', 'export')"
            type="success"
            :loading="exportLoading"
            @click="handleExportExcel"
          >
            <el-icon><Download /></el-icon>导出Excel
          </el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card class="table-card" shadow="never">
      <div class="table-toolbar">
        <div class="toolbar-left">
          <el-button v-if="canCreate" type="primary" @click="handleAdd">
            <el-icon><Plus /></el-icon>新增备查
          </el-button>
        </div>
        <div class="toolbar-right">
          <span class="toolbar-count">共 {{ total }} 条</span>
        </div>
      </div>

      <el-table :data="tableData" stripe v-loading="loading" style="width: 100%">
        <el-table-column prop="record_type_name" label="类型" width="110" align="center">
          <template #default="{ row }">
            <el-tag size="small">{{ row.record_type_name || '-' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="title" label="标题" min-width="180" show-overflow-tooltip />
        <el-table-column prop="record_no" label="编号" width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ row.record_no || '-' }}</template>
        </el-table-column>
        <el-table-column label="签署双方" min-width="200" show-overflow-tooltip>
          <template #default="{ row }">{{ partiesText(row) }}</template>
        </el-table-column>
        <el-table-column prop="sign_date" label="签署日期" width="110" align="center">
          <template #default="{ row }">{{ row.sign_date || '-' }}</template>
        </el-table-column>
        <el-table-column label="有效期至" width="120" align="center">
          <template #default="{ row }">
            <span v-if="!row.valid_until">-</span>
            <el-tag v-else :type="expireTagType(row.valid_until)" size="small">
              {{ row.valid_until }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="附件" width="80" align="center">
          <template #default="{ row }">
            <el-tooltip v-if="row.file_name" :content="row.file_name" placement="top">
              <el-button link type="primary" size="small" @click="handleDownloadFile(row)">
                <el-icon><Document /></el-icon>
              </el-button>
            </el-tooltip>
            <span v-else class="text-muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="140" fixed="right" align="center">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="handleView(row)">查看</el-button>
            <el-button v-if="canUpdate" link type="primary" size="small" @click="handleEdit(row)">
              编辑
            </el-button>
            <el-button v-if="canDelete" link type="danger" size="small" @click="handleDelete(row)">
              删除
            </el-button>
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
      :title="dialogMode === 'view' ? '备查详情' : dialogMode === 'edit' ? '编辑备查' : '新增备查'"
      width="620px"
      :close-on-click-modal="false"
    >
      <el-form
        ref="formRef"
        :model="formData"
        :rules="formRules"
        label-width="100px"
        :disabled="dialogMode === 'view'"
      >
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="类型" prop="record_type">
              <el-select v-model="formData.record_type" style="width: 100%">
                <el-option v-for="t in typeOptions" :key="t.id" :label="t.name" :value="t.id" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="编号">
              <el-input v-model="formData.record_no" maxlength="50" placeholder="选填" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="标题" prop="title">
          <el-input v-model="formData.title" maxlength="200" placeholder="如：营业执照（正本）" />
        </el-form-item>

        <el-divider content-position="left">签署双方</el-divider>
        <el-row :gutter="16">
          <el-col :span="8">
            <el-form-item label="甲方">
              <el-input v-model="formData.party_a" maxlength="100" placeholder="我方签约主体" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="乙方">
              <el-input v-model="formData.party_b" maxlength="100" placeholder="对方单位" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="丙方">
              <el-input v-model="formData.party_c" maxlength="100" placeholder="选填" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="签署日期">
              <el-date-picker
                v-model="formData.sign_date"
                type="date"
                value-format="YYYY-MM-DD"
                style="width: 100%"
              />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="有效期至">
              <el-date-picker
                v-model="formData.valid_until"
                type="date"
                value-format="YYYY-MM-DD"
                style="width: 100%"
              />
            </el-form-item>
          </el-col>
        </el-row>

        <el-form-item label="备注">
          <el-input v-model="formData.remark" type="textarea" :rows="2" />
        </el-form-item>

        <el-divider content-position="left">电子附件</el-divider>
        <div style="padding-left: 100px">
          <div v-if="formData.file_name && !replaceMode" class="current-file">
            <el-icon><Document /></el-icon>
            <span>{{ formData.file_name }}</span>
            <span class="file-size-text">（{{ formatFileSize(formData.file_size) }}）</span>
            <template v-if="dialogMode === 'edit'">
              <el-button link type="primary" size="small" @click="startReplace">
                <el-icon><Refresh /></el-icon>替换
              </el-button>
              <el-button link type="danger" size="small" @click="handleRemoveFile">移除</el-button>
            </template>
            <el-button
              v-else-if="dialogMode === 'view'"
              link
              type="primary"
              size="small"
              @click="handleDownloadFile(formData)"
            >下载</el-button>
          </div>

          <div v-else-if="dialogMode !== 'view'">
            <el-upload
              drag
              :auto-upload="false"
              :show-file-list="false"
              :on-change="handleFileSelect"
            >
              <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
              <div class="el-upload__text">将文件拖到此处，或 <em>点击上传</em></div>
              <template #tip>
                <div class="el-upload__tip">纸质资料可先登记，附件后补；单个不超过 66MB</div>
              </template>
            </el-upload>
            <div v-if="selectedFile" class="selected-file-info">
              <el-icon color="var(--el-color-success)"><Document /></el-icon>
              <span>{{ selectedFile.name }}</span>
              <span class="file-size-text">（{{ formatFileSize(selectedFile.size) }}）</span>
              <el-button link type="danger" size="small" @click="selectedFile = null">移除</el-button>
            </div>
          </div>
          <div v-else class="text-muted">未上传附件</div>
        </div>
      </el-form>

      <template #footer>
        <el-button @click="dialogVisible = false">{{ dialogMode === 'view' ? '关闭' : '取消' }}</el-button>
        <el-button
          v-if="dialogMode !== 'view' && (dialogMode === 'add' ? canCreate : canUpdate)"
          type="primary"
          :loading="submitLoading"
          @click="handleSubmit"
        >确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useUserStore } from '@/stores/user'
import {
  getMiscRecordList,
  createMiscRecord,
  updateMiscRecord,
  deleteMiscRecord,
  uploadMiscFile,
  downloadMiscFile,
  removeMiscFile,
  getBusinessTypeOptions,
  exportQueryExcel,
} from '@/api'
import { validateUploadFile } from '@/utils/upload'
import { ElMessage, ElMessageBox } from 'element-plus'

const userStore = useUserStore()
const canCreate = computed(() => userStore.hasModulePerm('misc', 'create'))
const canUpdate = computed(() => userStore.hasModulePerm('misc', 'update'))
const canDelete = computed(() => userStore.hasModulePerm('misc', 'delete'))

// ---------------- 类型下拉 ----------------
// 新增时默认选中的备查类型；改名或停用后自动退回第一项
const DEFAULT_RECORD_TYPE = '框架合同'
const typeOptions = ref([])
const loadTypes = async () => {
  try {
    const res = await getBusinessTypeOptions('misc')
    typeOptions.value = res?.items || []
    // 历史记录的备查类型可能已停用，补进选项避免下拉空白
    if (
      dialogMode.value === 'edit' &&
      formData.record_type &&
      !typeOptions.value.some((t) => t.id === formData.record_type)
    ) {
      typeOptions.value.push({
        id: formData.record_type,
        name: formData.record_type_name || '（已停用）',
      })
    }
    if (dialogMode.value === 'add' && !formData.record_type && typeOptions.value.length) {
      const preferred = typeOptions.value.find((t) => t.name === DEFAULT_RECORD_TYPE)
      formData.record_type = (preferred || typeOptions.value[0]).id
    }
  } catch (e) {
    // 下拉加载失败不影响列表
  }
}

// ---------------- 列表 ----------------
const loading = ref(false)
const tableData = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)

const filterForm = reactive({ record_type: null, search: '' })

// 查询时回到第一页，避免在第 N 页查到空结果
const handleQuery = () => {
  currentPage.value = 1
  loadList()
}

const loadList = async () => {
  loading.value = true
  try {
    const params = { page: currentPage.value, page_size: pageSize.value }
    if (filterForm.record_type) params.record_type = filterForm.record_type
    if (filterForm.search) params.search = filterForm.search

    const res = await getMiscRecordList(params)
    tableData.value = res.results || []
    total.value = res.count || 0
  } finally {
    loading.value = false
  }
}

const resetFilter = () => {
  filterForm.record_type = null
  filterForm.search = ''
  currentPage.value = 1
  loadList()
}

const handlePageChange = (page) => {
  currentPage.value = page
  loadList()
}

const handleSizeChange = (size) => {
  pageSize.value = size
  currentPage.value = 1
  loadList()
}

const partiesText = (row) => {
  const parts = [row.party_a, row.party_b, row.party_c].filter(Boolean)
  return parts.length ? parts.join(' / ') : '-'
}

const expireTagType = (date) => {
  if (!date) return 'info'
  const days = Math.floor((new Date(date) - new Date()) / 86400000)
  if (days < 0) return 'danger'
  if (days <= 90) return 'warning'
  return 'success'
}

const formatFileSize = (bytes) => {
  if (!bytes) return '—'
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / 1024 / 1024).toFixed(1) + ' MB'
}

// ---------------- 弹窗 ----------------
const dialogVisible = ref(false)
const dialogMode = ref('add')
const formRef = ref(null)
const submitLoading = ref(false)
const selectedFile = ref(null)
const replaceMode = ref(false)

const defaultFormData = () => ({
  id: null,
  record_type: null,
  title: '',
  record_no: '',
  party_a: '',
  party_b: '',
  party_c: '',
  sign_date: '',
  valid_until: '',
  remark: '',
  // 附件与展示字段：由接口或行数据带出，声明出来便于重置与阅读
  file_name: '',
  file_size: null,
  record_type_name: '',
})

const formData = reactive(defaultFormData())

const formRules = {
  record_type: [{ required: true, message: '请选择类型', trigger: 'change' }],
  title: [{ required: true, message: '请输入标题', trigger: 'blur' }],
}

const resetFileState = () => {
  selectedFile.value = null
  replaceMode.value = false
}

const handleAdd = () => {
  Object.assign(formData, defaultFormData())
  resetFileState()
  dialogMode.value = 'add'
  dialogVisible.value = true
  loadTypes()
}

const handleEdit = (row) => {
  Object.assign(formData, defaultFormData(), row)
  resetFileState()
  dialogMode.value = 'edit'
  dialogVisible.value = true
  loadTypes()
}

const handleView = (row) => {
  Object.assign(formData, defaultFormData(), row)
  resetFileState()
  dialogMode.value = 'view'
  dialogVisible.value = true
}

const handleFileSelect = (file) => {
  const error = validateUploadFile(file)
  if (error) {
    ElMessage.error(error)
    return
  }
  selectedFile.value = file.raw
}

const startReplace = () => {
  selectedFile.value = null
  replaceMode.value = true
}

const handleRemoveFile = async () => {
  try {
    await ElMessageBox.confirm('确定移除该附件吗？文件将从服务器删除。', '提示', {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'warning',
    })
  } catch {
    return
  }
  try {
    await removeMiscFile(formData.id)
  } catch (e) {
    // 错误提示已由请求拦截器统一弹出
    return
  }
  formData.file_name = ''
  formData.file_size = null
  ElMessage.success('已移除')
  loadList()
}

const uploadSelected = async (recordId) => {
  if (!selectedFile.value) return
  await uploadMiscFile(recordId, selectedFile.value)
  selectedFile.value = null
  replaceMode.value = false
}

const handleSubmit = async () => {
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  submitLoading.value = true
  try {
    const payload = { ...formData }
    delete payload.id
    delete payload.file_name
    delete payload.file_size
    Object.keys(payload).forEach((k) => {
      if (payload[k] === '') payload[k] = null
    })

    const isAdd = dialogMode.value === 'add'
    let recordId = formData.id
    if (isAdd) {
      const res = await createMiscRecord(payload)
      recordId = res.id
    } else {
      await updateMiscRecord(formData.id, payload)
    }

    // 附件单独兜底：记录已保存，上传失败只提示附件问题，避免重复提交
    let uploadFailed = false
    if (selectedFile.value) {
      try {
        await uploadSelected(recordId)
      } catch (e) {
        uploadFailed = true
      }
    }

    dialogVisible.value = false
    loadList()
    if (uploadFailed) {
      ElMessage.warning('记录已保存，但附件上传失败，请编辑该记录重新上传')
    } else {
      ElMessage.success(isAdd ? '新增成功' : '更新成功')
    }
  } finally {
    submitLoading.value = false
  }
}

const handleDelete = (row) => {
  ElMessageBox.confirm(
    `确定删除「${row.title}」吗？附件会一并删除。`,
    '提示',
    { confirmButtonText: '确定', cancelButtonText: '取消', type: 'warning' },
  )
    .then(async () => {
      await deleteMiscRecord(row.id)
      ElMessage.success('删除成功')
      loadList()
    })
    .catch(() => {})
}

const handleDownloadFile = async (row) => {
  try {
    await downloadMiscFile(row.id)
  } catch (e) {
    ElMessage.error('下载失败')
  }
}

// ---------------- 导出 ----------------
const exportLoading = ref(false)
const handleExportExcel = async () => {
  exportLoading.value = true
  try {
    const params = {}
    if (filterForm.record_type) params.record_type = filterForm.record_type
    if (filterForm.search) params.search = filterForm.search
    await exportQueryExcel('misc-records', params, '杂项备查')
    ElMessage.success('导出成功')
  } catch (e) {
    ElMessage.error('导出失败')
  } finally {
    exportLoading.value = false
  }
}

onMounted(() => {
  loadList()
  loadTypes()
})
</script>

<style scoped>
.text-muted {
  color: var(--el-text-color-placeholder);
}
.current-file,
.selected-file-info {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
}
.file-size-text {
  color: var(--el-text-color-secondary);
}
</style>
