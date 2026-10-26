<template>
    <!-- 批量新增弹窗 -->
    <el-dialog
      v-model="dialogVisible"
      title="批量新增合同（一份合同 + 多个项目）"
      width="800px"
      :close-on-click-modal="false"
    >
      <el-alert
        title="填写合同基本信息并选择多个项目，系统会为每个项目生成一条合同记录"
        type="info"
        show-icon
        :closable="false"
        style="margin-bottom: 16px"
      />
      <el-form :model="batchForm" label-width="100px">
        <el-form-item label="合同编号" required>
          <el-input v-model="batchForm.contract_code" />
        </el-form-item>
        <el-form-item label="合同名称">
          <el-input v-model="batchForm.contract_name" />
        </el-form-item>
        <el-form-item label="项目列表" required>
          <el-select
            v-model="batchForm.project_ids"
            multiple
            filterable
            remote
            :remote-method="searchProjects"
            :loading="projectLoading"
            placeholder="搜索并选择项目"
            style="width: 100%"
          >
            <el-option
              v-for="p in projectOptions"
              :key="p.project_id"
              :label="`${p.project_name}（${p.project_id}）`"
              :value="p.project_id"
            />
          </el-select>
          <div class="form-hint">
            仅可选择项目表中已登记的项目；未登记的项目请先在「项目」页面创建
          </div>
        </el-form-item>
        <el-row :gutter="16">
          <el-col :span="8">
            <el-form-item label="合同类型">
              <el-select v-model="batchForm.contract_type" style="width: 100%">
                <el-option v-for="t in typeOptions" :key="t" :label="t" :value="t" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="状态">
              <el-select v-model="batchForm.status" style="width: 100%">
                <el-option v-for="s in statusOptions" :key="s" :label="s" :value="s" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="签订日期">
              <el-date-picker v-model="batchForm.sign_date" type="date" style="width: 100%" value-format="YYYY-MM-DD" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="甲方">
              <el-input v-model="batchForm.party_a" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="乙方">
              <el-input v-model="batchForm.party_b" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="合同文件">
          <el-alert
            title="合同记录创建后不可删除；附件可选，后续可在编辑时补充。"
            type="warning"
            show-icon
            :closable="false"
            style="margin-bottom: 8px"
          />
          <el-upload
            drag
            :auto-upload="false"
            :show-file-list="false"
            :on-change="handleFileSelect"
            style="width: 100%"
          >
            <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
            <div class="el-upload__text">
              将文件拖到此处，或 <em>点击上传</em>
            </div>
            <template #tip>
              <div class="el-upload__tip">
                支持 PDF、Word、Excel、PPT、图片、压缩包等常见格式，大小不超过 66MB。所有小区共享同一份文件
              </div>
            </template>
          </el-upload>
          <div v-if="batchFile" class="selected-file-info">
            <el-icon color="var(--el-color-success)"><Document /></el-icon>
            <span>{{ batchFile.name }}</span>
            <span class="file-size-text">（{{ formatFileSize(batchFile.size) }}）</span>
            <el-button link type="danger" size="small" @click="batchFile = null">移除</el-button>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="loading" @click="handleSubmit">
          批量创建
        </el-button>
      </template>
    </el-dialog>

</template>

<script setup>
import { ref, reactive, computed, watch } from 'vue'
import { getProjectOptions, batchCreateContract } from '@/api'
import { validateUploadFile } from '@/utils/upload'
import { ElMessage } from 'element-plus'

const props = defineProps({
  visible: { type: Boolean, default: false },
  contractType: { type: String, default: 'car' },
})
const emit = defineEmits(['update:visible', 'success'])

const dialogVisible = computed({
  get: () => props.visible,
  set: (value) => emit('update:visible', value),
})

const loading = ref(false)
const batchFile = ref(null)
const projectOptions = ref([])
const projectLoading = ref(false)

// 与合同列表页保持一致，供批量新增时选择类型与状态
const statusOptions = ['进行中', '已终止']
const typeOptions = ['项目合同', '框架协议', '补充协议', '施工', '借款', '通知', '撤场转让']

const defaultForm = () => ({
  contract_code: '',
  contract_name: '',
  project_ids: [],
  contract_type: '项目合同',
  status: '进行中',
  sign_date: '',
  party_a: '',
  party_b: '',
})

const batchForm = reactive(defaultForm())

const formatFileSize = (bytes) => {
  if (!bytes) return '—'
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / 1024 / 1024).toFixed(1) + ' MB'
}

const loadProjectOptions = async (keyword = '') => {
  projectLoading.value = true
  try {
    const res = await getProjectOptions(
      props.contractType,
      keyword ? { search: keyword } : {},
    )
    projectOptions.value = res || []
  } finally {
    projectLoading.value = false
  }
}

const searchProjects = (keyword) => loadProjectOptions(keyword || '')

const handleFileSelect = (file) => {
  const error = validateUploadFile(file)
  if (error) {
    ElMessage.error(error)
    return
  }
  batchFile.value = file.raw
}

// 每次打开重置表单并加载项目选项
watch(
  () => props.visible,
  (visible) => {
    if (!visible) return
    Object.assign(batchForm, defaultForm())
    batchFile.value = null
    loadProjectOptions()
  },
)

const handleSubmit = async () => {
  if (!batchForm.contract_code) {
    ElMessage.warning('请输入合同编号')
    return
  }
  if (!batchForm.project_ids || batchForm.project_ids.length === 0) {
    ElMessage.warning('请至少选择一个项目')
    return
  }

  loading.value = true
  try {
    const data = new FormData()
    data.append('project_ids', JSON.stringify(batchForm.project_ids))
    for (const [key, value] of Object.entries(batchForm)) {
      if (key === 'project_ids') continue
      if (value !== '' && value !== null && value !== undefined) {
        data.append(key, value)
      }
    }
    // 附件可选，未选择时不传 file 字段
    if (batchFile.value) {
      data.append('file', batchFile.value)
    }

    const res = await batchCreateContract(props.contractType, data)
    ElMessage.success(res.message || '批量创建成功')
    dialogVisible.value = false
    batchFile.value = null
    emit('success')
  } finally {
    loading.value = false
  }
}
</script>
