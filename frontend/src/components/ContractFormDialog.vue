<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { ATTACHMENT_EXTENSIONS, validateAttachment } from '@/api/attachments'
import { createContract, settlementConfirmMessage, updateContract } from '@/api/contracts'
import ContractFieldSet from '@/components/ContractFieldSet.vue'
import ProjectOptionsSelect from '@/components/ProjectOptionsSelect.vue'
import { getErrorMessage, getFieldErrors } from '@/utils/errors'
import { contractFieldRules, contractFormDefaults } from '@/utils/contract-rules'
import {
  buildContractPayload,
  DEFAULT_CONTRACT_STATUS,
  DEFAULT_END_DATE,
  DEFAULT_DEPOSIT,
} from '@/utils/contract-params'

const props = defineProps({
  line: { type: String, required: true },
  contract: { type: Object, default: null },
})
const emit = defineEmits(['saved'])
const visible = defineModel({ type: Boolean, default: false })
const formRef = ref()
const saving = ref(false)
const errorMessage = ref('')
const fieldErrors = ref({})
const fileList = ref([])
const selectedFile = ref(null)
const editing = computed(() => Boolean(props.contract?.id))
const title = computed(() => `${editing.value ? '编辑' : '新建'}${props.line === 'car' ? '汽车' : '单车'}合同`)
const accept = ATTACHMENT_EXTENSIONS.join(',')
const currentProject = computed(() =>
  props.contract?.project_id
    ? {
        project_id: props.contract.project_id,
        project_name: props.contract.project_name || props.contract.project_id,
        province: props.contract.province,
        city: props.contract.city,
        district: props.contract.district,
        status: props.contract.project_status || '运营中',
      }
    : null,
)
const currentType = computed(() =>
  props.contract?.contract_type
    ? { id: props.contract.contract_type, name: props.contract.contract_type_name }
    : null,
)

const form = reactive({
  project_id: '',
  ...contractFormDefaults(),
})

const rules = {
  project_id: [{ required: true, message: '请选择所属站点', trigger: 'change' }],
  ...contractFieldRules(form),
}

function resetForm() {
  const source = props.contract || {}
  Object.assign(form, {
    project_id: source.project_id || '',
    contract_code: source.contract_code || '',
    contract_name: source.contract_name || '',
    contract_type: source.contract_type ?? null,
    status: source.status || DEFAULT_CONTRACT_STATUS,
    device_count: source.device_count ?? 0,
    party_a: source.party_a || '',
    party_b: source.party_b || '',
    party_c: source.party_c || '',
    sign_date: source.sign_date || null,
    start_date: source.start_date || null,
    end_date: source.end_date || DEFAULT_END_DATE,
    deposit_amount: source.deposit_amount ?? DEFAULT_DEPOSIT,
    remark: source.remark || '',
  })
  fileList.value = []
  selectedFile.value = null
  errorMessage.value = ''
  fieldErrors.value = {}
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

async function submit(confirmed = false) {
  if (saving.value) return
  if (!confirmed) {
    const valid = await formRef.value.validate().catch(() => false)
    if (!valid) return
    if (!editing.value && !selectedFile.value) {
      fieldErrors.value = { file: '请选择合同附件（新增必带）' }
      return
    }
  }

  saving.value = true
  errorMessage.value = ''
  fieldErrors.value = {}
  try {
    const result = editing.value
      ? await updateContract(props.line, props.contract.id, {
          ...buildContractPayload(form),
          ...(confirmed ? { confirm: true } : {}),
        })
      : await createContract(props.line, form, selectedFile.value)
    ElMessage.success(editing.value ? '合同保存成功' : '合同创建成功')
    visible.value = false
    emit('saved', result)
  } catch (error) {
    // CT-20：改站点且合同下有结算时，后端返回确认消息；确认后带 confirm=true 重提
    const confirmMessage = editing.value && !confirmed ? settlementConfirmMessage(error) : ''
    if (confirmMessage) {
      saving.value = false
      try {
        await ElMessageBox.confirm(confirmMessage, '确认变更站点', {
          type: 'warning',
          confirmButtonText: '确认迁移',
          cancelButtonText: '取消',
        })
      } catch {
        return
      }
      await submit(true)
      return
    }
    fieldErrors.value = getFieldErrors(error)
    const hasFieldErrors = Object.keys(fieldErrors.value).length > 0
    errorMessage.value = hasFieldErrors && !error.response?.data?.error
      ? '请检查表单中的错误'
      : getErrorMessage(error, '合同保存失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    class="form-dialog"
    :title="title"
    width="780px"
    top="4vh"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
  >
    <el-alert v-if="errorMessage" class="form-error" :title="errorMessage" type="error" show-icon :closable="false" />
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" scroll-to-error>
      <ContractFieldSet :form="form" :field-errors="fieldErrors" :current-type="currentType">
        <template #project>
          <el-form-item label="所属站点" prop="project_id" :error="fieldErrors.project_id" required>
            <ProjectOptionsSelect
              v-model="form.project_id"
              :line="line"
              :current-project="currentProject"
              placeholder="搜索全部项目，已撤场项目不可选"
            />
          </el-form-item>
        </template>
      </ContractFieldSet>

      <div v-if="!editing" class="form-section">合同附件（新增必带，上传后只能替换）</div>
      <!-- 附件必填由 submit 中的 selectedFile 校验；form 没有 file 字段，
           不能给 el-form-item 加 required，否则会误报 file is required。 -->
      <el-form-item v-if="!editing" prop="file" :error="fieldErrors.file">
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
            <div class="el-upload__tip">单个文件不超过 66MB；允许类型：{{ accept }}</div>
          </template>
        </el-upload>
      </el-form-item>
      <p v-else class="form-tip">
        编辑只修改文本字段；更换附件请在详情或列表中使用「替换附件」。改站点时若合同下有结算，系统会要求确认后一并迁移。
      </p>
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit()">
        {{ saving ? '正在保存…' : editing ? '保存修改' : '创建合同' }}
      </el-button>
    </template>
  </el-dialog>
</template>
