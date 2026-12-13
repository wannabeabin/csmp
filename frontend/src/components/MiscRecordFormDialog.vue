<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import {
  ATTACHMENT_EXTENSIONS,
  ATTACHMENT_REQUIRED_MESSAGE,
  validateAttachment,
} from '@/api/attachments'
import { createMiscRecord, updateMiscRecord } from '@/api/misc-records'
import BusinessTypeSelect from '@/components/BusinessTypeSelect.vue'
import { getErrorMessage, getFieldErrors } from '@/utils/errors'
import {
  buildMiscRecordPayload,
  MISC_RECORD_LIMITS,
  miscRecordFormDefaults,
  validateMiscRecordForm,
} from '@/utils/misc-record-params'

const props = defineProps({
  // 编辑时传入当前记录（列表行即可），新建为 null
  record: { type: Object, default: null },
})
const emit = defineEmits(['saved'])
const visible = defineModel({ type: Boolean, default: false })
const formRef = ref()
const fileItemRef = ref()
const saving = ref(false)
const errorMessage = ref('')
const fieldErrors = ref({})
const fileList = ref([])
const selectedFile = ref(null)
const editing = computed(() => Boolean(props.record?.id))
const title = computed(() => (editing.value ? '编辑杂项备查' : '新建杂项备查'))
const accept = ATTACHMENT_EXTENSIONS.join(',')
const limits = MISC_RECORD_LIMITS
const currentType = computed(() =>
  props.record?.record_type
    ? { id: props.record.record_type, name: props.record.record_type_name }
    : null,
)

const form = reactive(miscRecordFormDefaults())

const rules = {
  record_type: [{ required: true, message: '请选择类型', trigger: 'change' }],
  title: [{ required: true, message: '请输入标题', trigger: 'blur' }],
}

function resetForm() {
  const source = props.record || {}
  Object.assign(form, {
    record_type: source.record_type ?? null,
    title: source.title || '',
    record_no: source.record_no || '',
    party_a: source.party_a || '',
    party_b: source.party_b || '',
    party_c: source.party_c || '',
    sign_date: source.sign_date || null,
    valid_until: source.valid_until || null,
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

async function submit() {
  if (saving.value) return
  // 一次把缺的东西都摆出来：表单规则 + 业务校验 + 附件必填（MS-06 / CS-15a）
  const localErrors = validateMiscRecordForm(form)
  const missingFile = !editing.value && !selectedFile.value
  if (missingFile) localErrors.file = ATTACHMENT_REQUIRED_MESSAGE
  fieldErrors.value = localErrors
  const valid = await formRef.value.validate().catch(() => false)
  if (missingFile) {
    // 附件在表单底部，滚到可见位置，避免「点了没反应」
    await nextTick()
    fileItemRef.value?.$el?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }
  if (!valid || Object.keys(localErrors).length) return

  saving.value = true
  errorMessage.value = ''
  fieldErrors.value = {}
  try {
    const result = editing.value
      ? await updateMiscRecord(props.record.id, buildMiscRecordPayload(form))
      : await createMiscRecord(form, selectedFile.value)
    ElMessage.success(editing.value ? '杂项备查保存成功' : '杂项备查创建成功')
    visible.value = false
    emit('saved', result)
  } catch (error) {
    fieldErrors.value = getFieldErrors(error)
    const hasFieldErrors = Object.keys(fieldErrors.value).length > 0
    errorMessage.value =
      hasFieldErrors && !error.response?.data?.error
        ? '请检查表单中的错误'
        : getErrorMessage(error, '杂项备查保存失败')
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
    width="760px"
    top="4vh"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
  >
    <el-alert v-if="errorMessage" class="form-error" :title="errorMessage" type="error" show-icon :closable="false" />
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" scroll-to-error>
      <div class="form-section">基本资料</div>
      <div class="form-grid">
        <el-form-item label="类型" prop="record_type" :error="fieldErrors.record_type" required>
          <BusinessTypeSelect
            v-model="form.record_type"
            scope="misc"
            :current="currentType"
            placeholder="请选择类型"
          />
        </el-form-item>
        <el-form-item label="编号" prop="record_no" :error="fieldErrors.record_no">
          <el-input v-model="form.record_no" :maxlength="limits.record_no" placeholder="选填" />
        </el-form-item>
        <el-form-item class="span-2" label="标题" prop="title" :error="fieldErrors.title" required>
          <el-input v-model="form.title" :maxlength="limits.title" show-word-limit placeholder="如：总部办公楼框架合同" />
        </el-form-item>
        <el-form-item label="签署日期" prop="sign_date" :error="fieldErrors.sign_date">
          <el-date-picker v-model="form.sign_date" type="date" value-format="YYYY-MM-DD" placeholder="选填" />
        </el-form-item>
        <el-form-item label="有效期至" prop="valid_until" :error="fieldErrors.valid_until">
          <el-date-picker v-model="form.valid_until" type="date" value-format="YYYY-MM-DD" placeholder="选填，不早于签署日期" />
        </el-form-item>
      </div>

      <div class="form-section">往来三方</div>
      <div class="form-grid">
        <el-form-item label="甲方" prop="party_a" :error="fieldErrors.party_a">
          <el-input v-model="form.party_a" :maxlength="limits.party_a" placeholder="选填" />
        </el-form-item>
        <el-form-item label="乙方" prop="party_b" :error="fieldErrors.party_b">
          <el-input v-model="form.party_b" :maxlength="limits.party_b" placeholder="选填" />
        </el-form-item>
        <el-form-item class="span-2" label="丙方" prop="party_c" :error="fieldErrors.party_c">
          <el-input v-model="form.party_c" :maxlength="limits.party_c" placeholder="选填" />
        </el-form-item>
      </div>

      <div class="form-section">备注</div>
      <el-form-item prop="remark" :error="fieldErrors.remark">
        <el-input v-model="form.remark" type="textarea" :rows="3" placeholder="选填，保留换行" />
      </el-form-item>

      <template v-if="!editing">
        <div class="form-section">附件（新增必带，上传后只能替换）</div>
        <el-form-item ref="fileItemRef" prop="file" :error="fieldErrors.file">
          <el-upload
            v-model:file-list="fileList"
            :auto-upload="false"
            :limit="1"
            :accept="accept"
            :on-change="handleFileChange"
            :on-remove="handleFileRemove"
          >
            <el-button type="primary" plain>选择文件</el-button>
            <template #tip>
              <div class="el-upload__tip">单个文件不超过 66MB；允许类型：{{ accept }}</div>
            </template>
          </el-upload>
        </el-form-item>
      </template>
      <p v-else class="form-tip">编辑只修改文本字段；更换附件请在列表中使用「替换附件」。杂项备查不关联项目。</p>
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">
        {{ saving ? '正在保存…' : editing ? '保存修改' : '创建杂项备查' }}
      </el-button>
    </template>
  </el-dialog>
</template>
