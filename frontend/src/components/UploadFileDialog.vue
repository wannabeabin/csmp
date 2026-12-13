<script setup>
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import { ATTACHMENT_EXTENSIONS, uploadAttachment, validateAttachment } from '@/api/attachments'
import { getErrorMessage, getFieldErrors } from '@/utils/errors'

const props = defineProps({
  // 替换附件端点，如 /car-contracts/5/upload-file/
  path: { type: String, required: true },
  currentFileName: { type: String, default: '' },
  title: { type: String, default: '替换附件' },
})
const emit = defineEmits(['uploaded'])
const visible = defineModel({ type: Boolean, default: false })
const fileList = ref([])
const selectedFile = ref(null)
const uploading = ref(false)
const errorMessage = ref('')
const accept = ATTACHMENT_EXTENSIONS.join(',')

watch(visible, (value) => {
  if (value) {
    fileList.value = []
    selectedFile.value = null
    errorMessage.value = ''
  }
})

function handleChange(uploadFile) {
  const message = validateAttachment(uploadFile.raw)
  if (message) {
    fileList.value = []
    selectedFile.value = null
    errorMessage.value = message
    return
  }
  errorMessage.value = ''
  selectedFile.value = uploadFile.raw
  fileList.value = [uploadFile]
}

function handleRemove() {
  selectedFile.value = null
}

async function submit() {
  if (uploading.value) return
  if (!selectedFile.value) {
    errorMessage.value = '请先选择要上传的文件'
    return
  }
  uploading.value = true
  errorMessage.value = ''
  try {
    await uploadAttachment(props.path, selectedFile.value)
    ElMessage.success('附件已替换')
    visible.value = false
    emit('uploaded')
  } catch (error) {
    const fieldErrors = getFieldErrors(error)
    errorMessage.value = fieldErrors.file || getErrorMessage(error, '附件替换失败')
  } finally {
    uploading.value = false
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    class="form-dialog"
    :title="title"
    width="520px"
    :close-on-click-modal="false"
    :close-on-press-escape="!uploading"
  >
    <el-alert v-if="errorMessage" class="form-error" :title="errorMessage" type="error" show-icon :closable="false" />
    <p class="form-tip">
      当前附件：<strong>{{ currentFileName || '未知文件' }}</strong><br />
      附件只支持替换，不支持移除。单个文件不超过 66MB。
    </p>
    <el-upload
      v-model:file-list="fileList"
      :auto-upload="false"
      :limit="1"
      :accept="accept"
      :on-change="handleChange"
      :on-remove="handleRemove"
    >
      <el-button type="primary" plain>选择文件</el-button>
      <template #tip>
        <div class="el-upload__tip">允许类型：{{ accept }}</div>
      </template>
    </el-upload>
    <template #footer>
      <el-button :disabled="uploading" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="uploading" @click="submit">
        {{ uploading ? '正在上传…' : '确认替换' }}
      </el-button>
    </template>
  </el-dialog>
</template>
