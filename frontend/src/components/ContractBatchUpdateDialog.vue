<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { batchUpdateContracts, getContractsByCode } from '@/api/contracts'
import BatchErrorList from '@/components/BatchErrorList.vue'
import BusinessTypeSelect from '@/components/BusinessTypeSelect.vue'
import {
  BATCH_UPDATE_FIELDS,
  buildContractBatchUpdatePayload,
  buildContractPatchData,
  parseBatchError,
} from '@/utils/contract-batch'
import { CONTRACT_STATUSES } from '@/utils/contract-params'
import { getErrorMessage } from '@/utils/errors'
import { formatDateTime } from '@/utils/format'

// CT-29 ~ CT-32：一个编号定位多条副本，默认只改一条，显式选择才改全部。
// data 是增量语义（同单条 PATCH）：只提交勾选的字段，没勾的保持原值。
const props = defineProps({
  line: { type: String, required: true },
  // 从列表行或详情打开时带当前合同，用来预填定位键与默认目标
  contract: { type: Object, default: null },
})
const emit = defineEmits(['updated'])
const visible = defineModel({ type: Boolean, default: false })
const bodyAnchor = ref()
const lineName = computed(() => (props.line === 'car' ? '汽车' : '单车'))

const contractCode = ref('')
const scope = ref('one')
const targetId = ref(null)
const copies = ref([])
const copiesTotal = ref(0)
const copiesError = ref('')
const loadingCopies = ref(false)
const copiesTableRef = ref()
const enabled = reactive({})
const values = reactive({})
const submitting = ref(false)
const errorMessage = ref('')
const batchRows = ref([])

const FIELD_DEFAULTS = {
  text: '',
  textarea: '',
  money: '0.00',
  int: 0,
  date: null,
  status: '进行中',
  'business-type': null,
}
const ALL = 'all'
const targetCopy = computed(() => copies.value.find((item) => item.id === targetId.value) || null)
const changeAll = computed(() => scope.value === ALL)
const enabledKeys = computed(() => BATCH_UPDATE_FIELDS.filter((field) => enabled[field.key]).map((field) => field.key))
const conflictVisible = computed(() => changeAll.value && targetId.value !== null)
const missingTargetVisible = computed(() => !changeAll.value && targetId.value === null)

function reset() {
  contractCode.value = props.contract?.contract_code || ''
  scope.value = 'one'
  targetId.value = props.contract?.id || null
  copies.value = []
  copiesTotal.value = 0
  copiesError.value = ''
  errorMessage.value = ''
  batchRows.value = []
  submitting.value = false
  for (const field of BATCH_UPDATE_FIELDS) {
    enabled[field.key] = false
    values[field.key] = FIELD_DEFAULTS[field.control]
  }
}

function display(value) {
  if (value === null || value === undefined || value === '') return '（空）'
  return String(value)
}

// 当前值来源：只改一条取该副本；改全部时只有各副本一致才给出唯一值
function currentValueOf(key) {
  if (!copies.value.length) return undefined
  if (!changeAll.value) {
    if (!targetCopy.value) return undefined
    return targetCopy.value[key]
  }
  const distinct = new Set(copies.value.map((item) => display(item[key])))
  return distinct.size === 1 ? copies.value[0][key] : undefined
}

function currentText(key) {
  if (!copies.value.length) return '未查询副本'
  if (!changeAll.value && !targetCopy.value) return '未选择副本'
  const value = currentValueOf(key)
  if (value === undefined) return '多条副本值不同'
  // 合同类型在记录上是 id，展示用名称
  if (key === 'contract_type') {
    const copy = changeAll.value ? copies.value[0] : targetCopy.value
    return display(copy?.contract_type_name ?? value)
  }
  return display(value)
}

function toggleField(field, checked) {
  enabled[field.key] = checked
  errorMessage.value = ''
  if (!checked) return
  // 勾选时以当前值为起点，避免「只改一项」却把其余字段改成默认值
  const current = currentValueOf(field.key)
  values[field.key] =
    current === undefined || current === null ? FIELD_DEFAULTS[field.control] : current
}

async function loadCopies() {
  const code = contractCode.value.trim()
  if (!code) {
    ElMessage.warning('请先填写要定位的合同编号')
    return
  }
  loadingCopies.value = true
  copiesError.value = ''
  try {
    const data = await getContractsByCode(props.line, code, { pageSize: 200 })
    copies.value = data.results
    copiesTotal.value = data.count
    if (targetId.value && !copies.value.some((item) => item.id === targetId.value)) {
      targetId.value = null
    }
    if (!copies.value.length) {
      ElMessage.warning(`编号「${code}」下没有副本`)
    } else {
      await nextTick()
      copiesTableRef.value?.setCurrentRow(copies.value.find((item) => item.id === targetId.value))
    }
  } catch (error) {
    copies.value = []
    copiesTotal.value = 0
    copiesError.value = getErrorMessage(error, '副本查询失败')
  } finally {
    loadingCopies.value = false
  }
}

function handleCopySelect(row) {
  targetId.value = row ? row.id : null
}

function scopeChanged() {
  errorMessage.value = ''
  if (changeAll.value && !copies.value.length && contractCode.value.trim()) {
    void loadCopies()
  }
}

function confirmText() {
  const data = buildContractPatchData(values, enabledKeys.value)
  const fields = BATCH_UPDATE_FIELDS.filter((field) => enabled[field.key])
    .map((field) => `${field.label} → ${display(data[field.key])}`)
    .join('；')
  const range = changeAll.value
    ? copies.value.length
      ? `编号「${contractCode.value.trim()}」下的全部 ${copies.value.length} 条副本（涉及 ${copies.value.length} 个站点）`
      : `编号「${contractCode.value.trim()}」下的全部副本（数量以后端为准）`
    : `编号「${contractCode.value.trim()}」的一条记录${
        targetId.value ? `（记录ID ${targetId.value}，站点 ${targetCopy.value?.project_id || '—'}）` : '（未指定记录）'
      }`
  return `将修改${range}。\n本次提交字段：${fields}。\n影响多条副本无法撤销，请确认范围无误。`
}

// 错误提示在弹窗顶部，内容滚动后要能看见
async function scrollToTop() {
  await nextTick()
  const body = bodyAnchor.value?.closest('.el-dialog__body')
  if (body) body.scrollTop = 0
}

async function submit() {
  if (submitting.value) return
  const code = contractCode.value.trim()
  if (!code) {
    errorMessage.value = '请填写要定位的合同编号（定位键是旧编号）'
    void scrollToTop()
    return
  }
  if (!enabledKeys.value.length) {
    errorMessage.value = '请至少勾选一个要修改的字段（data 为空时后端会返回「没有需要更新的字段」）'
    void scrollToTop()
    return
  }

  try {
    await ElMessageBox.confirm(confirmText(), changeAll.value ? '确认批量更新（多条）' : '确认批量更新', {
      type: 'warning',
      confirmButtonText: changeAll.value ? '改全部副本' : '确认修改',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }

  const payload = buildContractBatchUpdatePayload({
    contractCode: code,
    updateAll: changeAll.value,
    id: targetId.value,
    data: buildContractPatchData(values, enabledKeys.value),
  })

  submitting.value = true
  errorMessage.value = ''
  batchRows.value = []
  try {
    const rows = await batchUpdateContracts(props.line, payload)
    ElMessage.success(`已更新 ${rows.length} 条${lineName.value}合同`)
    visible.value = false
    emit('updated', rows)
  } catch (error) {
    // 参数冲突、目标不存在、逐条字段错误一律按后端消息展示，不吞错（CT-30、CT-32）
    const { message, rows } = parseBatchError(error, '批量更新失败')
    batchRows.value = rows
    errorMessage.value = message
    void scrollToTop()
  } finally {
    submitting.value = false
  }
}

watch(visible, (value) => {
  if (!value) return
  reset()
  if (contractCode.value) void loadCopies()
})
</script>

<template>
  <el-dialog
    v-model="visible"
    class="form-dialog"
    :title="`批量更新${lineName}合同`"
    width="900px"
    top="4vh"
    :close-on-click-modal="false"
    :close-on-press-escape="!submitting"
  >
    <div ref="bodyAnchor" class="dialog-body-anchor"></div>
    <el-alert v-if="errorMessage" class="form-error" :title="errorMessage" type="error" show-icon :closable="false" />
    <BatchErrorList :rows="batchRows" title="逐条失败明细" />

    <div class="form-section">定位合同</div>
    <div class="batch-locator">
      <el-input
        v-model="contractCode"
        clearable
        placeholder="输入合同编号（旧值），用于定位副本"
        @keyup.enter="loadCopies"
      />
      <el-button :icon="Search" :loading="loadingCopies" @click="loadCopies">查询副本</el-button>
    </div>
    <p class="form-tip batch-locator-tip">
      这里是定位键（旧编号）。要改编号，请勾选下面的「合同编号」并填写新值；改完后旧编号不再能定位到该记录。
    </p>

    <el-alert v-if="copiesError" class="form-error" :title="copiesError" type="error" show-icon :closable="false" />
    <div v-if="copies.length" class="batch-copies">
      <div class="batch-copies-head">
        该编号共 {{ copiesTotal }} 条副本<template v-if="copiesTotal > copies.length">
          （仅列出前 {{ copies.length }} 条）</template
        >，点击行选择「只改一条」时修改的目标
      </div>
      <el-table
        ref="copiesTableRef"
        :data="copies"
        size="small"
        border
        highlight-current-row
        max-height="220"
        @current-change="handleCopySelect"
      >
        <el-table-column prop="id" label="记录ID" width="90" />
        <el-table-column prop="project_id" label="站点ID" width="130" />
        <el-table-column prop="project_name" label="站点名称" min-width="150" />
        <el-table-column prop="status" label="状态" width="90" />
        <el-table-column label="更新时间" width="160">
          <template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template>
        </el-table-column>
      </el-table>
    </div>

    <div class="form-section">修改范围</div>
    <el-radio-group v-model="scope" class="batch-scope" :disabled="submitting" @change="scopeChanged">
      <el-radio-button value="one">只改一条</el-radio-button>
      <el-radio-button value="all">改全部副本</el-radio-button>
    </el-radio-group>
    <el-alert
      v-if="conflictVisible"
      class="form-notice"
      type="warning"
      :closable="false"
      show-icon
      title="update_all 与 id 不能同时提交：本次请求不会带 id，改动会作用到该编号的全部副本。"
    />
    <el-alert
      v-else-if="missingTargetVisible"
      class="form-notice"
      type="info"
      :closable="false"
      show-icon
      title="尚未指定要改的记录：本次请求不带 id，后端会按 update_all=false 要求 id 并返回错误。"
    />

    <div class="form-section">要修改的字段（只提交勾选项）</div>
    <el-table :data="BATCH_UPDATE_FIELDS" size="small" border class="batch-fields-table">
      <el-table-column prop="label" label="字段" width="120" />
      <el-table-column label="当前值" width="190">
        <template #default="{ row }">
          <span class="batch-current">{{ currentText(row.key) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="改为" min-width="330">
        <template #default="{ row }">
          <div class="batch-field-control">
            <el-checkbox
              :model-value="enabled[row.key]"
              :disabled="submitting"
              @change="(checked) => toggleField(row, checked)"
            >
              修改
            </el-checkbox>
            <el-input
              v-if="row.control === 'text'"
              v-model="values[row.key]"
              :maxlength="row.maxlength"
              :disabled="!enabled[row.key] || submitting"
              placeholder="留空表示清空"
            />
            <el-input
              v-else-if="row.control === 'money'"
              v-model="values[row.key]"
              :disabled="!enabled[row.key] || submitting"
              placeholder="无押金填 0.00"
            />
            <el-input-number
              v-else-if="row.control === 'int'"
              v-model="values[row.key]"
              :min="0"
              :precision="0"
              :disabled="!enabled[row.key] || submitting"
              controls-position="right"
            />
            <el-select
              v-else-if="row.control === 'status'"
              v-model="values[row.key]"
              :disabled="!enabled[row.key] || submitting"
            >
              <el-option v-for="item in CONTRACT_STATUSES" :key="item" :label="item" :value="item" />
            </el-select>
            <BusinessTypeSelect
              v-else-if="row.control === 'business-type'"
              v-model="values[row.key]"
              scope="contract"
              :disabled="!enabled[row.key] || submitting"
              placeholder="选择合同类型"
            />
            <el-date-picker
              v-else-if="row.control === 'date'"
              v-model="values[row.key]"
              type="date"
              value-format="YYYY-MM-DD"
              :disabled="!enabled[row.key] || submitting"
              placeholder="留空表示清空"
            />
            <el-input
              v-else-if="row.control === 'textarea'"
              v-model="values[row.key]"
              type="textarea"
              :rows="2"
              :disabled="!enabled[row.key] || submitting"
              placeholder="留空表示清空"
            />
          </div>
        </template>
      </el-table-column>
    </el-table>
    <p class="form-tip">
      站点（project_id）不在可改字段内：批量层没有逐条确认改站点的对象，改站点请用单条编辑。
    </p>

    <template #footer>
      <el-button :disabled="submitting" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">
        {{ submitting ? '正在更新…' : changeAll ? '更新全部副本' : '更新选定记录' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.batch-locator {
  display: flex;
  gap: 10px;
}
.batch-locator-tip {
  margin: 8px 0 14px;
}
.batch-locator .el-input {
  flex: 1;
}
.batch-copies {
  margin-bottom: 4px;
}
.batch-copies-head {
  margin-bottom: 8px;
  color: #667085;
  font-size: 11px;
}
.batch-scope {
  margin-bottom: 12px;
}
.batch-fields-table {
  width: 100%;
}
.batch-field-control {
  display: flex;
  align-items: center;
  gap: 10px;
}
.batch-field-control .el-checkbox {
  flex: 0 0 auto;
  margin-right: 0;
}
.batch-field-control .el-input,
.batch-field-control .el-select,
.batch-field-control .el-date-editor,
.batch-field-control .el-input-number {
  flex: 1;
  width: auto;
}
.batch-current {
  color: #667085;
  font-size: 12px;
  word-break: break-word;
}
</style>
