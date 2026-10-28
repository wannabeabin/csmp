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
        ref="uploadRef"
        class="upload-area"
        drag
        :auto-upload="false"
        :limit="1"
        accept=".xlsx"
        :on-change="handleFileChange"
        :on-exceed="handleExceed"
      >
        <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
        <div class="el-upload__text">
          将 Excel 文件拖到此处，或 <em>点击上传</em>
        </div>
        <template #tip>
          <div class="el-upload__tip">仅支持 .xlsx（Excel 2007 及以上）；重新选择会替换已选文件</div>
        </template>
      </el-upload>
      <div v-if="importResult" class="import-result">
        <el-alert :title="importResult.message" :type="resultType" show-icon />
        <div v-if="importResult.skipped?.length" class="skip-list">
          <div class="skip-title">以下数据在库中已存在，已弃用、未写入：</div>
          <div v-for="(item, i) in importResult.skipped" :key="i" class="skip-item">
            {{ item }}
          </div>
        </div>
        <div v-if="importResult.errors?.length" class="error-list">
          <div v-for="(err, i) in importResult.errors" :key="i" class="error-item">
            {{ err }}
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

// 跳过（重复弃用）不是错误，但要显眼到用户能看见，否则会以为数据全进去了
const resultType = computed(() => {
  const result = importResult.value
  if (!result) return 'success'
  if (result.error_count > 0) return 'warning'
  if (result.skipped_count > 0) return 'info'
  return 'success'
})

watch(
  () => props.visible,
  (visible) => {
    if (visible) {
      uploadFile.value = null
      importResult.value = null
    }
  },
)

const uploadRef = ref(null)

const handleFileChange = (file) => {
  uploadFile.value = file.raw
  importResult.value = null
}

// limit=1 时再选文件默认被拒；改为直接替换已选文件，
// 用户选错了不用先手动删除再重选
const handleExceed = (files) => {
  uploadRef.value?.clearFiles()
  const file = files[0]
  if (file) {
    uploadRef.value?.handleStart(file)
    uploadFile.value = file
    importResult.value = null
  }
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
      // 已消费的文件不能留着：重复点「开始导入」会把同一批数据再提交一次
      uploadFile.value = null
      uploadRef.value?.clearFiles()
      emit('success')
    }
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
/* 后端最多返回 100 条错误，全部展示并限制高度，避免弹窗被撑爆 */
.error-list {
  margin-top: 8px;
  max-height: 240px;
  overflow-y: auto;
  font-size: 13px;
  color: var(--el-color-danger);
  line-height: 1.6;
}

.error-item {
  padding: 2px 0;
}

/* 被弃用的重复行：与「失败」区分开，用中性色而不是红色 */
.skip-list {
  margin-top: 8px;
  max-height: 200px;
  overflow-y: auto;
  font-size: 13px;
  color: var(--el-text-color-regular);
  line-height: 1.6;
}

.skip-title {
  color: var(--el-text-color-secondary);
  margin-bottom: 2px;
}

.skip-item {
  padding: 2px 0;
}
</style>
