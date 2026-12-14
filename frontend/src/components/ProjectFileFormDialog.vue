<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import {
  ATTACHMENT_EXTENSIONS,
  ATTACHMENT_REQUIRED_MESSAGE,
  validateAttachment,
} from '@/api/attachments'
import { getProjectOptions } from '@/api/projects'
import { createProjectFile, updateProjectFile } from '@/api/project-files'
import BusinessTypeSelect from '@/components/BusinessTypeSelect.vue'
import ProjectOptionsSelect from '@/components/ProjectOptionsSelect.vue'
import { getErrorMessage, getFieldErrors } from '@/utils/errors'
import {
  buildProjectFilePayload,
  PROJECT_FILE_LIMITS,
  projectFileFormDefaults,
  validateProjectFileForm,
} from '@/utils/project-file-params'

const props = defineProps({
  line: { type: String, required: true },
  // 编辑时传入当前记录（列表行即可，含派生字段），新建为 null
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
const lineName = computed(() => (props.line === 'car' ? '汽车' : '单车'))
const title = computed(() => `${editing.value ? '编辑' : '新建'}${lineName.value}项目文件`)
const accept = ATTACHMENT_EXTENSIONS.join(',')
const limits = PROJECT_FILE_LIMITS
// 项目文件响应不带项目状态：编辑时补查一次下拉，已撤场项目才能正确置灰（PR-26）
const projectStatus = ref('')
const currentProject = computed(() =>
  props.record?.project_id
    ? {
        project_id: props.record.project_id,
        project_name: props.record.project_name || props.record.project_id,
        status: projectStatus.value || '运营中',
      }
    : null,
)

async function resolveProjectStatus() {
  projectStatus.value = ''
  const projectId = props.record?.project_id
  if (!projectId) return
  try {
    const data = await getProjectOptions(props.line, projectId)
    const match = (data.items || []).find((item) => item.project_id === projectId)
    if (match) projectStatus.value = match.status
  } catch {
    // 只影响下拉里的状态标记与置灰，后端仍会按撤场闸门裁决；不在这里打断编辑
  }
}
const currentType = computed(() =>
  props.record?.file_type
    ? { id: props.record.file_type, name: props.record.file_type_name }
    : null,
)

const form = reactive(projectFileFormDefaults())

const rules = {
  project_id: [{ required: true, message: '请选择所属站点', trigger: 'change' }],
  file_type: [{ required: true, message: '请选择文件性质', trigger: 'change' }],
  title: [{ required: true, message: '请输入文件名称', trigger: 'blur' }],
}

function resetForm() {
  const source = props.record || {}
  Object.assign(form, {
    project_id: source.project_id || '',
    file_type: source.file_type ?? null,
    title: source.title || '',
    file_no: source.file_no || '',
    party_a: source.party_a || '',
    party_b: source.party_b || '',
    party_c: source.party_c || '',
    file_date: source.file_date || null,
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
  if (!value) return
  resetForm()
  void resolveProjectStatus()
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
  // 一次把缺的东西都摆出来：表单规则 + 业务校验 + 附件必填（PF-09 / CS-15a）
  const localErrors = validateProjectFileForm(form)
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
      ? await updateProjectFile(props.line, props.record.id, buildProjectFilePayload(form))
      : await createProjectFile(props.line, form, selectedFile.value)
    ElMessage.success(editing.value ? '项目文件保存成功' : '项目文件创建成功')
    visible.value = false
    emit('saved', result)
  } catch (error) {
    fieldErrors.value = getFieldErrors(error)
    const hasFieldErrors = Object.keys(fieldErrors.value).length > 0
    errorMessage.value =
      hasFieldErrors && !error.response?.data?.error
        ? '请检查表单中的错误'
        : getErrorMessage(error, '项目文件保存失败')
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
        <el-form-item label="所属站点" prop="project_id" :error="fieldErrors.project_id" required>
          <ProjectOptionsSelect
            v-model="form.project_id"
            :line="line"
            :current-project="currentProject"
            placeholder="搜索全部项目，已撤场项目不可选"
          />
        </el-form-item>
        <el-form-item label="文件性质" prop="file_type" :error="fieldErrors.file_type" required>
          <BusinessTypeSelect
            v-model="form.file_type"
            scope="project_file"
            :current="currentType"
            placeholder="请选择文件性质"
          />
        </el-form-item>
        <el-form-item class="span-2" label="文件名称" prop="title" :error="fieldErrors.title" required>
          <el-input v-model="form.title" :maxlength="limits.title" show-word-limit placeholder="如：场地租赁协议扫描件" />
        </el-form-item>
        <el-form-item label="文件编号" prop="file_no" :error="fieldErrors.file_no">
          <el-input v-model="form.file_no" :maxlength="limits.file_no" placeholder="选填" />
        </el-form-item>
        <el-form-item label="签署/出具日期" prop="file_date" :error="fieldErrors.file_date">
          <el-date-picker v-model="form.file_date" type="date" value-format="YYYY-MM-DD" placeholder="选填" />
        </el-form-item>
        <el-form-item label="有效期至" prop="valid_until" :error="fieldErrors.valid_until">
          <el-date-picker v-model="form.valid_until" type="date" value-format="YYYY-MM-DD" placeholder="选填，不早于签署日期" />
        </el-form-item>
      </div>

      <div class="form-section">往来三方</div>
      <div class="form-grid">
        <el-form-item label="甲方" prop="party_a" :error="fieldErrors.party_a">
          <el-input v-model="form.party_a" :maxlength="limits.party_a" placeholder="单方文件只填甲方" />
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
        <!-- 附件必填在 submit 中校验：form 没有 file 字段，加 required 会误报 -->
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
      <p v-else class="form-tip">
        编辑只修改文本字段；更换附件请在列表中使用「替换附件」。已撤场项目不能新建或更换附件，文本字段仍可编辑。
      </p>
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">
        {{ saving ? '正在保存…' : editing ? '保存修改' : '创建项目文件' }}
      </el-button>
    </template>
  </el-dialog>
</template>
