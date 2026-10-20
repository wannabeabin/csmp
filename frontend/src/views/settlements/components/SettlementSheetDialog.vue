<template>
    <!-- 生成结算单弹窗 -->
    <el-dialog v-model="dialogVisible" title="生成项目结算单" width="480px">
      <el-alert
        title="选择项目和日期范围，系统将自动生成结算单 Excel（每个费用类型一个 Sheet）"
        type="info"
        show-icon
        :closable="false"
        style="margin-bottom: 16px"
      />
      <el-form :model="sheetForm" label-width="100px">
        <el-form-item label="所属项目" required>
          <el-select
            v-model="sheetForm.project_id"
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
        </el-form-item>
        <el-form-item label="结算周期">
          <el-date-picker
            v-model="sheetForm.period_range"
            type="daterange"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            value-format="YYYY-MM-DD"
            style="width: 100%"
          />
          <div class="form-hint">不选则包含该项目全部结算记录</div>
        </el-form-item>
        <el-form-item label="费用类型">
          <el-select v-model="sheetForm.fee_type" placeholder="全部" clearable style="width: 100%">
            <el-option v-for="t in feeTypeOptions" :key="t" :label="t" :value="t" />
          </el-select>
        </el-form-item>
        <el-form-item label="导出模板" required>
          <el-select v-model="sheetForm.template_id" placeholder="选择模板" style="width: 100%">
            <el-option
              v-for="t in templateOptions"
              :key="t.id"
              :label="t.name"
              :value="t.id"
            >
              <div style="display: flex; justify-content: space-between">
                <span>{{ t.name }}</span>
                <span class="form-hint">{{ t.description }}</span>
              </div>
            </el-option>
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="loading" @click="handleGenerate">
          生成并下载
        </el-button>
      </template>
    </el-dialog>
</template>

<script setup>
import { ref, reactive, computed, watch } from 'vue'
import {
  getProjectOptions,
  getSettlementFeeTypes,
  getSettlementTemplates,
  generateSettlementSheet,
} from '@/api'
import { ElMessage } from 'element-plus'

const props = defineProps({
  visible: { type: Boolean, default: false },
  settlementType: { type: String, default: 'car' },
})
const emit = defineEmits(['update:visible'])

const dialogVisible = computed({
  get: () => props.visible,
  set: (value) => emit('update:visible', value),
})

const loading = ref(false)
const projectOptions = ref([])
const projectLoading = ref(false)
const feeTypeOptions = ref([])
const templateOptions = ref([])

const sheetForm = reactive({
  project_id: '',
  period_range: [],
  fee_type: '',
  template_id: '',
})

const loadProjectOptions = async (keyword = '') => {
  projectLoading.value = true
  try {
    const res = await getProjectOptions(
      props.settlementType,
      keyword ? { search: keyword } : {},
    )
    projectOptions.value = res || []
  } finally {
    projectLoading.value = false
  }
}

const searchProjects = (keyword) => loadProjectOptions(keyword || '')

const loadTemplates = async () => {
  try {
    const res = await getSettlementTemplates()
    templateOptions.value = res || []
  } catch (e) {
    templateOptions.value = []
  }
}

const loadFeeTypes = async () => {
  try {
    const res = await getSettlementFeeTypes()
    feeTypeOptions.value = res?.fee_types || []
  } catch (e) {
    feeTypeOptions.value = []
  }
}

watch(
  () => props.visible,
  (visible) => {
    if (!visible) return
    sheetForm.project_id = ''
    sheetForm.period_range = []
    sheetForm.fee_type = ''
    sheetForm.template_id = ''
    loadProjectOptions()
    if (!templateOptions.value.length) loadTemplates()
    if (!feeTypeOptions.value.length) loadFeeTypes()
  },
)

const handleGenerate = async () => {
  if (!sheetForm.project_id) {
    ElMessage.warning('请选择项目')
    return
  }
  if (!sheetForm.template_id) {
    ElMessage.warning('请选择导出模板')
    return
  }

  loading.value = true
  try {
    const params = {
      project_id: sheetForm.project_id,
      template_id: sheetForm.template_id,
    }
    if (sheetForm.period_range && sheetForm.period_range.length === 2) {
      params.period_start = sheetForm.period_range[0]
      params.period_end = sheetForm.period_range[1]
    }
    if (sheetForm.fee_type) {
      params.fee_type = sheetForm.fee_type
    }

    await generateSettlementSheet(`${props.settlementType}-settlements`, params)
    ElMessage.success('结算单生成成功')
    dialogVisible.value = false
  } catch (e) {
    ElMessage.error(e.message || '生成失败')
  } finally {
    loading.value = false
  }
}
</script>
