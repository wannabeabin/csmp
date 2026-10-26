<template>
  <div class="page-container">
    <!-- 筛选栏 -->
    <el-card class="filter-card" shadow="never">
      <el-form :inline="true" :model="filterForm" @submit.prevent>
        <el-form-item label="文件性质">
          <el-select
            v-model="filterForm.file_type"
            placeholder="全部"
            clearable
            style="width: 140px"
          >
            <el-option v-for="t in fileTypeOptions" :key="t.id" :label="t.name" :value="t.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="小区/文件">
          <el-input
            v-model="filterForm.search"
            placeholder="小区名、文件名称、编号、签署方"
            clearable
            style="width: 240px"
            @keyup.enter="handleQuery"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleQuery"><el-icon><Search /></el-icon>查询</el-button>
          <el-button @click="resetFilter"><el-icon><RefreshLeft /></el-icon>重置</el-button>
          <el-button
            v-if="canExport"
            type="success"
            :loading="exportLoading"
            @click="handleExportExcel"
          >
            <el-icon><Download /></el-icon>导出Excel
          </el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 操作栏 + 表格 -->
    <el-card class="table-card" shadow="never">
      <div class="table-toolbar">
        <div class="toolbar-left">
          <el-button v-if="canCreate" type="primary" @click="handleAdd">
            <el-icon><Plus /></el-icon>新增文件
          </el-button>
        </div>
        <div class="toolbar-right">
          <span class="toolbar-count">共 {{ total }} 条</span>
        </div>
      </div>

      <el-table :data="tableData" stripe v-loading="loading" style="width: 100%">
        <el-table-column prop="project_name" label="小区名称" min-width="140" show-overflow-tooltip />
        <el-table-column prop="project_id" label="小区ID" width="100" />
        <el-table-column prop="file_type_name" label="文件性质" width="110" align="center">
          <template #default="{ row }">
            <el-tag size="small">{{ row.file_type_name || '-' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="title" label="文件名称" min-width="180" show-overflow-tooltip />
        <el-table-column prop="file_no" label="编号" width="130" show-overflow-tooltip>
          <template #default="{ row }">{{ row.file_no || '-' }}</template>
        </el-table-column>
        <el-table-column label="签署双方" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">
            {{ partiesText(row) }}
          </template>
        </el-table-column>
        <el-table-column prop="file_date" label="签署日期" width="110" align="center">
          <template #default="{ row }">{{ row.file_date || '-' }}</template>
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

    <!-- 新增/编辑/查看 -->
    <el-dialog
      v-model="dialogVisible"
      :title="dialogTitle"
      width="640px"
      :close-on-click-modal="false"
    >
      <el-form
        ref="formRef"
        :model="formData"
        :rules="formRules"
        label-width="110px"
        :disabled="dialogMode === 'view'"
      >
        <el-row :gutter="16">
          <el-col :span="14">
            <el-form-item label="所属项目" prop="project_id">
              <el-select
                v-model="formData.project_id"
                filterable
                remote
                :remote-method="searchProjects"
                :loading="projectLoading"
                placeholder="请选择项目（必选）"
                style="width: 100%"
              >
                <el-option
                  v-for="p in projectOptions"
                  :key="p.project_id"
                  :label="`${p.project_name}（${p.project_id}）`"
                  :value="p.project_id"
                />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="10">
            <el-form-item label="文件性质" prop="file_type">
              <el-select v-model="formData.file_type" style="width: 100%">
                <el-option v-for="t in fileTypeOptions" :key="t.id" :label="t.name" :value="t.id" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>

        <el-row :gutter="16">
          <el-col :span="14">
            <el-form-item label="文件名称" prop="title">
              <el-input v-model="formData.title" maxlength="200" placeholder="如：XX 小区产权证" />
            </el-form-item>
          </el-col>
          <el-col :span="10">
            <el-form-item label="文件编号">
              <el-input v-model="formData.file_no" maxlength="50" placeholder="选填" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-divider content-position="left">签署双方</el-divider>
        <el-row :gutter="16">
          <el-col :span="8">
            <el-form-item label="甲方">
              <el-input v-model="formData.party_a" maxlength="100" placeholder="选填" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="乙方">
              <el-input v-model="formData.party_b" maxlength="100" placeholder="选填" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="丙方">
              <el-input v-model="formData.party_c" maxlength="100" placeholder="选填" />
            </el-form-item>
          </el-col>
        </el-row>
        <div class="form-hint" style="margin: -8px 0 12px 110px">
          单方出具的文件（产权证、检测报告）只填甲方，填出具单位
        </div>

        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="签署/出具日期">
              <el-date-picker
                v-model="formData.file_date"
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
        <div style="padding-left: 110px">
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
                <div class="el-upload__tip">纸质档案可先登记，附件后补；单个不超过 66MB</div>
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
  getProjectFileList,
  createProjectFile,
  updateProjectFile,
  deleteProjectFile,
  uploadProjectFile,
  downloadProjectFile,
  removeProjectFile,
  getProjectOptions,
  getBusinessTypeOptions,
  exportQueryExcel,
} from '@/api'
import { validateUploadFile } from '@/utils/upload'
import { ElMessage, ElMessageBox } from 'element-plus'

const props = defineProps({
  fileType: {
    type: String,
    default: 'car', // 'car' or 'bike'
  },
})

const userStore = useUserStore()
// 汽车/单车项目文件是两个独立权限模块（car_project_files / bike_project_files）
const fileModule = computed(() =>
  props.fileType === 'car' ? 'car_project_files' : 'bike_project_files'
)
const canCreate = computed(() => userStore.hasModulePerm(fileModule.value, 'create'))
const canUpdate = computed(() => userStore.hasModulePerm(fileModule.value, 'update'))
const canDelete = computed(() => userStore.hasModulePerm(fileModule.value, 'delete'))
const canExport = computed(() => userStore.hasModulePerm(fileModule.value, 'export'))

const isCar = computed(() => props.fileType === 'car')

// ---------------- 下拉选项 ----------------
// 新增时默认选中的文件性质；改名或停用后自动退回第一项
const DEFAULT_FILE_TYPE = '结算表单'
const fileTypeOptions = ref([])
const projectOptions = ref([])
const projectLoading = ref(false)

const loadFileTypes = async () => {
  try {
    const res = await getBusinessTypeOptions('project_file')
    fileTypeOptions.value = res?.items || []
    // 历史记录的性质可能已停用：补进选项，否则下拉显示空白，
    // 用户会以为数据丢了，甚至随手改成别的类型
    if (
      dialogMode.value === 'edit' &&
      formData.file_type &&
      !fileTypeOptions.value.some((t) => t.id === formData.file_type)
    ) {
      fileTypeOptions.value.push({
        id: formData.file_type,
        name: formData.file_type_name || '（已停用）',
      })
    }
    if (dialogMode.value === 'add' && !formData.file_type && fileTypeOptions.value.length) {
      const preferred = fileTypeOptions.value.find((t) => t.name === DEFAULT_FILE_TYPE)
      formData.file_type = (preferred || fileTypeOptions.value[0]).id
    }
  } catch (e) {
    // 下拉加载失败不影响列表
  }
}

const loadProjectOptions = async (keyword = '') => {
  projectLoading.value = true
  try {
    const res = await getProjectOptions(props.fileType, keyword ? { search: keyword } : {})
    projectOptions.value = res || []
  } finally {
    projectLoading.value = false
  }
}

const searchProjects = (keyword) => loadProjectOptions(keyword || '')

// ---------------- 列表 ----------------
const loading = ref(false)
const tableData = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)

const filterForm = reactive({
  file_type: null,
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
    const params = { page: currentPage.value, page_size: pageSize.value }
    if (filterForm.file_type) params.file_type = filterForm.file_type
    if (filterForm.search) params.search = filterForm.search

    const res = await getProjectFileList(props.fileType, params)
    tableData.value = res.results || []
    total.value = res.count || 0
  } finally {
    loading.value = false
  }
}

const resetFilter = () => {
  filterForm.file_type = null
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

// ---------------- 展示辅助 ----------------
const partiesText = (row) => {
  const parts = [row.party_a, row.party_b, row.party_c].filter(Boolean)
  return parts.length ? parts.join(' / ') : '-'
}

// 有效期 90 天内到期标黄，已过期标红
const expireTagType = (date) => {
  if (!date) return 'info'
  const today = new Date()
  const target = new Date(date)
  const days = Math.floor((target - today) / 86400000)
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
  project_id: '',
  file_type: null,
  title: '',
  file_no: '',
  party_a: '',
  party_b: '',
  party_c: '',
  file_date: '',
  valid_until: '',
  remark: '',
  // 附件与展示字段：由接口或行数据带出，声明出来便于重置与阅读
  file_name: '',
  file_size: null,
  file_type_name: '',
})

const formData = reactive(defaultFormData())

const dialogTitle = computed(() => {
  const label = isCar.value ? '汽车项目文件' : '单车项目文件'
  if (dialogMode.value === 'view') return `${label}详情`
  return dialogMode.value === 'edit' ? `编辑${label}` : `新增${label}`
})

const formRules = {
  project_id: [{ required: true, message: '请选择项目', trigger: 'change' }],
  file_type: [{ required: true, message: '请选择文件性质', trigger: 'change' }],
  title: [{ required: true, message: '请输入文件名称', trigger: 'blur' }],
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
  loadFileTypes()
}

const handleEdit = (row) => {
  Object.assign(formData, defaultFormData(), row)
  resetFileState()
  dialogMode.value = 'edit'
  dialogVisible.value = true
  loadFileTypes()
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
  // 后端 remove-file 只清空字段，不动记录本身
  try {
    await removeProjectFile(props.fileType, formData.id)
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
  await uploadProjectFile(props.fileType, recordId, selectedFile.value)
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
    // 空字符串统一转 null，避免后端日期字段解析报 400
    Object.keys(payload).forEach((k) => {
      if (payload[k] === '') payload[k] = null
    })

    const isAdd = dialogMode.value === 'add'
    let recordId = formData.id
    if (isAdd) {
      const res = await createProjectFile(props.fileType, payload)
      recordId = res.id
    } else {
      await updateProjectFile(props.fileType, formData.id, payload)
    }

    // 附件单独兜底：记录已经存好了，上传失败不能把整单判成失败，
    // 否则用户以为没保存，再点一次就多出一条重复记录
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
    `确定删除文件「${row.title}」吗？附件会一并删除。`,
    '提示',
    { confirmButtonText: '确定', cancelButtonText: '取消', type: 'warning' },
  )
    .then(async () => {
      await deleteProjectFile(props.fileType, row.id)
      ElMessage.success('删除成功')
      loadList()
    })
    .catch(() => {})
}

const handleDownloadFile = async (row) => {
  try {
    await downloadProjectFile(props.fileType, row.id)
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
    if (filterForm.file_type) params.file_type = filterForm.file_type
    if (filterForm.search) params.search = filterForm.search
    const label = isCar.value ? '汽车项目文件' : '单车项目文件'
    await exportQueryExcel(`${props.fileType}-project-files`, params, label)
    ElMessage.success('导出成功')
  } catch (e) {
    ElMessage.error('导出失败')
  } finally {
    exportLoading.value = false
  }
}

onMounted(() => {
  loadList()
  loadProjectOptions()
  loadFileTypes()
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
