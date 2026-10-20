<template>
    <!-- 导入弹窗 -->
    <el-dialog v-model="dialogVisible" :title="props.title" width="500px">
      <el-alert
        title="请下载模板，按模板格式填写后上传"
        type="info"
        show-icon
        :closable="false"
        style="margin-bottom: 16px"
      />
      <el-button type="primary" plain @click="downloadTemplate(props.dataType)">
        <el-icon><Download /></el-icon>下载导入模板
      </el-button>
      <el-upload
        class="upload-area"
        drag
        :auto-upload="false"
        :limit="1"
        accept=".xlsx,.xls"
        :on-change="handleFileChange"
      >
        <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
        <div class="el-upload__text">
          将 Excel 文件拖到此处，或 <em>点击上传</em>
        </div>
        <template #tip>
          <div class="el-upload__tip">仅支持 .xlsx 格式文件</div>
        </template>
      </el-upload>
      <div v-if="importResult" class="import-result">
        <el-alert
          :title="importResult.message"
          :type="importResult.error_count > 0 ? 'warning' : 'success'"
          show-icon
        />
        <div v-if="importResult.errors?.length" class="error-list">
          <div v-for="(err, i) in importResult.errors.slice(0, 10)" :key="i" class="error-item">
            {{ err }}
          </div>
          <div v-if="importResult.errors.length > 10" class="error-more">
            ...还有 {{ importResult.errors.length - 10 }} 条错误
          </div>
        </div>
      </div>
      <template #footer>
        <el-button @click="dialogVisible = false">关闭</el-button>
        <el-button
          type="primary"
          :disabled="!uploadFile"
          :loading="loading"
          @click="handleSubmit"
        >开始导入</el-button>
      </template>
    </el-dialog>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { downloadTemplate, importData } from '@/api'
import { ElMessage } from 'element-plus'

const props = defineProps({
  visible: { type: Boolean, default: false },
  dataType: { type: String, required: true },
  title: { type: String, default: '导入数据' },
})
const emit = defineEmits(['update:visible', 'success'])

const dialogVisible = computed({
  get: () => props.visible,
  set: (value) => emit('update:visible', value),
})

const loading = ref(false)
const uploadFile = ref(null)
const importResult = ref(null)

watch(
  () => props.visible,
  (visible) => {
    if (visible) {
      uploadFile.value = null
      importResult.value = null
    }
  },
)

const handleFileChange = (file) => {
  uploadFile.value = file.raw
  importResult.value = null
}

const handleSubmit = async () => {
  if (!uploadFile.value) {
    ElMessage.warning('请选择文件')
    return
  }
  loading.value = true
  try {
    const res = await importData(props.dataType, uploadFile.value)
    importResult.value = res
    if (res.success_count > 0) {
      emit('success')
    }
  } finally {
    loading.value = false
  }
}
</script>
