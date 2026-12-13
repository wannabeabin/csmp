<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { ATTACHMENT_EXTENSIONS, validateAttachment } from '@/api/attachments'
import { batchCreateContracts } from '@/api/contracts'
import BatchErrorList from '@/components/BatchErrorList.vue'
import ContractFieldSet from '@/components/ContractFieldSet.vue'
import ProjectMultiSelect from '@/components/ProjectMultiSelect.vue'
import { parseBatchError } from '@/utils/contract-batch'
import { contractFieldRules, contractFormDefaults } from '@/utils/contract-rules'
import { getFieldErrors } from '@/utils/errors'

// CT-23 ~ CT-28：一份合同信息 + N 个小区 → 一次请求建 N 条，共享一个附件。
// 前端不拆成 N 次单条请求；整批原子由后端保证。
const props = defineProps({
  line: { type: String, required: true },
})
const emit = defineEmits(['created'])
const visible = defineModel({ type: Boolean, default: false })
const formRef = ref()
const bodyAnchor = ref()
const form = reactive({
  project_ids: [],
  ...contractFormDefaults(),
})
const fieldErrors = ref({})
const errorMessage = ref('')
const batchRows = ref([])
const fileList = ref([])
const selectedFile = ref(null)
const submitting = ref(false)
const lineName = computed(() => (props.line === 'car' ? '汽车' : '单车'))
const accept = ATTACHMENT_EXTENSIONS.join(',')
const projectCount = computed(() => form.project_ids.length)
const rules = {
  project_ids: [
    { required: true, type: 'array', min: 1, message: '请至少选择一个小区', trigger: 'change' },
  ],
  ...contractFieldRules(form),
}

function resetForm() {
  Object.assign(form, { project_ids: [], ...contractFormDefaults() })
  fileList.value = []
  selectedFile.value = null
  fieldErrors.value = {}
  errorMessage.value = ''
  batchRows.value = []
  void nextTick(() => formRef.value?.clearValidate())
}

watch(visible, (value) => {
  if (value) resetForm()
})
watch(form, () => {
  fieldErrors.value = {}
})

function handleFileChange(uploadFile) {
  const message = validateAttachment(uploadFile.raw)
  if (message) {
    fileList.value = []
    selectedFile.value = null
    fieldErrors.value = { file: message }
    return
  }
  selectedFile.value = uploadFile.raw
  fileList.value = [uploadFile]
  fieldErrors.value = {}
}

function handleFileRemove() {
  selectedFile.value = null
}

// 错误提示在弹窗顶部，内容滚动后要能看见
async function scrollToTop() {
  await nextTick()
  const body = bodyAnchor.value?.closest('.el-dialog__body')
  if (body) body.scrollTop = 0
}

async function submit() {
  if (submitting.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  if (!selectedFile.value) {
    fieldErrors.value = { file: '请选择合同附件（新增必带）' }
    void scrollToTop()
    return
  }

  // 批量确认：先展示本次将创建的小区数量（CT-24）
  try {
    await ElMessageBox.confirm(
      `将向 ${projectCount.value} 个小区各创建 1 条合同，共 ${projectCount.value} 条：编号「${form.contract_code}」在每条记录中相同，N 条共享本次上传的同一个附件。任一小区校验失败则整批回滚、零条落库。`,
      '确认批量新增',
      {
        type: 'warning',
        confirmButtonText: `创建 ${projectCount.value} 条`,
        cancelButtonText: '取消',
      },
    )
  } catch {
    return
  }

  submitting.value = true
  errorMessage.value = ''
  batchRows.value = []
  fieldErrors.value = {}
  try {
    const result = await batchCreateContracts(props.line, form.project_ids, form, selectedFile.value)
    ElMessage.success(`已创建 ${result.count} 条${lineName.value}合同`)
    visible.value = false
    emit('created', result)
  } catch (error) {
    // 逐条错误原样展示（CT-25）；整批前置错误（如附件必填）落到对应字段
    const { message, rows } = parseBatchError(error, '批量新增失败')
    batchRows.value = rows
    fieldErrors.value = getFieldErrors(error)
    errorMessage.value = message
    void scrollToTop()
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    class="form-dialog"
    :title="`批量新增${lineName}合同`"
    width="820px"
    top="4vh"
    :close-on-click-modal="false"
    :close-on-press-escape="!submitting"
  >
    <div ref="bodyAnchor" class="dialog-body-anchor"></div>
    <el-alert v-if="errorMessage" class="form-error" :title="errorMessage" type="error" show-icon :closable="false" />
    <BatchErrorList :rows="batchRows" title="逐条失败明细" />
    <el-alert
      class="form-notice"
      type="info"
      :closable="false"
      show-icon
      title="本次提交的设备数量与押金金额会原样写入每一条合同（按小区各存一份）；各小区数值不同时，请先批量建、再逐条改。"
    />
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" scroll-to-error>
      <ContractFieldSet :form="form" :field-errors="fieldErrors">
        <template #project>
          <el-form-item label="小区（可多选）" prop="project_ids" :error="fieldErrors.project_ids" required>
            <ProjectMultiSelect v-model="form.project_ids" :line="line" />
            <div class="form-tip form-tip-inline">
              已选 {{ projectCount }} 个小区，将创建 {{ projectCount }} 条合同；已撤场项目显示但不可选。
            </div>
          </el-form-item>
        </template>
      </ContractFieldSet>

      <div class="form-section">合同附件（新增必带，N 条共享同一个文件）</div>
      <el-form-item prop="file" :error="fieldErrors.file">
        <el-upload
          v-model:file-list="fileList"
          :auto-upload="false"
          :limit="1"
          :accept="accept"
          :on-change="handleFileChange"
          :on-remove="handleFileRemove"
        >
          <el-button type="primary" plain>选择合同文件</el-button>
          <template #tip>
            <div class="el-upload__tip">只上传一次，整批共享；单个文件不超过 66MB；允许类型：{{ accept }}</div>
          </template>
        </el-upload>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="submitting" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">
        {{ submitting ? '正在创建…' : projectCount ? `创建 ${projectCount} 条合同` : '创建合同' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.form-notice {
  margin-bottom: 18px;
}
.form-tip-inline {
  margin: 6px 0 0;
}
</style>
