<template>
  <div class="page-container">
    <!-- 筛选栏 -->
    <el-card class="filter-card" shadow="never">
      <el-form :inline="true" :model="filterForm" @submit.prevent>
        <el-form-item label="投入类型">
          <el-select
            v-model="filterForm.investment_type"
            placeholder="全部"
            clearable
            no-data-text="暂无投入类型"
            style="width: 130px"
          >
            <el-option v-for="t in investmentTypeOptions" :key="t.id" :label="t.name" :value="t.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="小区名称">
          <el-input
            v-model="filterForm.project_name"
            placeholder="搜索小区"
            clearable
            style="width: 180px"
            @keyup.enter="loadList"
          />
        </el-form-item>
        <el-form-item label="日期范围">
          <el-date-picker
            v-model="filterForm.date_range"
            type="daterange"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            value-format="YYYY-MM-DD"
            style="width: 260px"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="loadList"><el-icon><Search /></el-icon>查询</el-button>
          <el-button @click="resetFilter"><el-icon><RefreshLeft /></el-icon>重置</el-button>
          <el-button type="success" :loading="exportLoading" @click="handleExport">
            <el-icon><Download /></el-icon>导出Excel
          </el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 操作栏 + 表格 -->
    <el-card class="table-card" shadow="never">
      <div class="table-toolbar">
        <div class="toolbar-left">
          <el-button
            v-if="canEdit"
            type="primary"
            @click="handleAdd"
          >
            <el-icon><Plus /></el-icon>新增投入
          </el-button>
        </div>
        <div class="toolbar-right">
          <span class="toolbar-count">
            共 {{ total }} 条 · 合计 ¥{{ totalAmount.toLocaleString('zh-CN', { minimumFractionDigits: 2 }) }}
          </span>
        </div>
      </div>

      <el-table :data="tableData" stripe v-loading="loading" style="width: 100%">
        <el-table-column prop="project_name" label="小区名称" min-width="140" show-overflow-tooltip />
        <el-table-column prop="investment_type_name" label="投入类型" width="100" align="center">
          <template #default="{ row }">
            <el-tag :type="investmentTypeTag(row.investment_type_name)" size="small">{{ row.investment_type_name }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="amount" label="金额" width="120" align="right">
          <template #default="{ row }">
            <span style="font-weight: 600">¥{{ Number(row.amount || 0).toLocaleString() }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="payee_partner_name" label="收款方" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.payee_partner_name || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="payer_partner_name" label="支付方" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.payer_partner_name || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="paid_date" label="付款日期" width="110" align="center">
          <template #default="{ row }">
            {{ row.paid_date || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="contract_id" label="关联合同ID" width="100" align="center" />
        <el-table-column prop="remark" label="备注" min-width="150" show-overflow-tooltip />
        <el-table-column label="操作" width="140" fixed="right" align="center">
          <template #default="{ row }">
            <el-button
              v-if="canEdit"
              link
              type="primary"
              size="small"
              @click="handleEdit(row)"
            >编辑</el-button>
            <el-button
              v-if="canEdit"
              link
              type="danger"
              size="small"
              @click="handleDelete(row)"
            >删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :page-sizes="[10, 20, 50, 100]"
          :total="total"
          layout="total, sizes, prev, pager, next, jumper"
          @size-change="handleSizeChange"
          @current-change="handlePageChange"
        />
      </div>
    </el-card>

    <!-- 新增/编辑弹窗 -->
    <el-dialog
      v-model="dialogVisible"
      :title="dialogMode === 'edit' ? '编辑投入' : '新增投入'"
      width="640px"
      :close-on-click-modal="false"
    >
      <el-form
        ref="formRef"
        :model="formData"
        :rules="formRules"
        label-width="110px"
      >
        <el-alert
          v-if="dialogMode === 'add' && !investmentTypeOptions.length"
          type="warning"
          :closable="false"
          show-icon
          title="还没有可用的投入类型"
          description="请先到「费用类型」页面新增，适用范围选「投入」；未维护类型时无法保存投入记录。"
          style="margin-bottom: 16px"
        />
        <el-row :gutter="16">
          <el-col :span="16">
            <el-form-item label="所属项目" prop="project_id">
              <el-select
                v-model="formData.project_id"
                filterable
                remote
                :remote-method="searchProjects"
                :loading="projectLoading"
                placeholder="请选择项目（必选）"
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
          </el-col>
          <el-col :span="8">
            <el-form-item label="项目信息">
              <span style="color: var(--el-text-color-secondary); font-size: 13px">
                {{ selectedProjectText }}
              </span>
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="投入类型" prop="investment_type">
              <el-select
                v-model="formData.investment_type"
                placeholder="请选择投入类型"
                no-data-text="暂无投入类型，请先在「费用类型」中维护"
                style="width: 100%"
              >
                <el-option v-for="t in investmentTypeOptions" :key="t.id" :label="t.name" :value="t.id" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="金额" prop="amount">
              <el-input-number v-model="formData.amount" :min="0" :precision="2" style="width: 100%" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="付款日期">
              <el-date-picker v-model="formData.paid_date" type="date" style="width: 100%" value-format="YYYY-MM-DD" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-divider content-position="left">收付款方信息</el-divider>
        <el-form-item label="收款方">
          <el-select
            v-model="formData.payee_partner"
            filterable
            clearable
            placeholder="选择收款单位（可留空）"
            style="width: 100%"
          >
            <el-option
              v-for="p in partnerOptions"
              :key="p.id"
              :label="partnerOptionLabel(p)"
              :value="p.id"
            />
          </el-select>
          <div v-if="selectedPayeePartner" class="form-hint">
            开户行：{{ selectedPayeePartner.bank_name || '-' }}　账号：{{ selectedPayeePartner.bank_account || '-' }}
          </div>
        </el-form-item>
        <el-form-item label="支付方">
          <el-select
            v-model="formData.payer_partner"
            filterable
            clearable
            placeholder="选择付款单位（可留空）"
            style="width: 100%"
          >
            <el-option
              v-for="p in partnerOptions"
              :key="p.id"
              :label="partnerOptionLabel(p)"
              :value="p.id"
            />
          </el-select>
          <div v-if="selectedPayerPartner" class="form-hint">
            开户行：{{ selectedPayerPartner.bank_name || '-' }}　账号：{{ selectedPayerPartner.bank_account || '-' }}
          </div>
        </el-form-item>
        <el-row :gutter="16">
          <el-col :span="8">
            <el-form-item label="付款方式">
              <el-select v-model="formData.payment_method" clearable placeholder="选择" style="width: 100%">
                <el-option v-for="m in paymentMethodOptions" :key="m" :label="m" :value="m" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="付款流水号">
              <el-input v-model="formData.payment_reference" placeholder="银行回单号" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="付款账号尾四位">
              <el-input v-model="formData.payer_account_tail" placeholder="如 1234" maxlength="20" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="关联合同ID">
              <el-input-number v-model="formData.contract_id" :min="0" style="width: 100%" />
              <div style="font-size: 12px; color: var(--el-text-color-secondary)">
                选填；填写时须为本项目下的合同记录ID
              </div>
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="备注">
          <el-input v-model="formData.remark" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button
          v-if="canEdit"
          type="primary"
          :loading="submitLoading"
          @click="handleSubmit"
        >确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useUserStore } from '@/stores/user'
import {
  getProjectOptions,
  getInvestmentList,
  createInvestment,
  updateInvestment,
  deleteInvestment,
  getActiveBusinessPartners,
  getSettlementFeeTypes,
  exportQueryExcel,
} from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'

const props = defineProps({
  investmentType: {
    type: String,
    default: 'car', // 'car' or 'bike'
  },
})

const userStore = useUserStore()
const canEdit = computed(() => userStore.hasPerm('can_edit_investments'))

const investmentTypeOptions = ref([])

// 投入类型走费用类型字典（scope=investment），与结算共用一套维护界面
const loadInvestmentTypes = async () => {
  try {
    const res = await getSettlementFeeTypes({ scope: 'investment' })
    investmentTypeOptions.value = res?.fee_types || []
    if (dialogMode.value === 'add' && !formData.investment_type && investmentTypeOptions.value.length) {
      formData.investment_type = investmentTypeOptions.value[0].id
    }
  } catch (e) {
    // 加载失败不影响主功能
  }
}
const paymentMethodOptions = ['银行转账', '微信', '支付宝', '现金', '其他']

const investmentTypeTag = (t) => {
  const map = {
    设备采购: 'primary',
    设备扩容: 'success',
    安装施工: 'warning',
    报批报建: 'danger',
    配电改造: 'info',
    运维维修: 'warning',
    其他: 'info',
  }
  return map[t] || 'info'
}

const partnerOptionLabel = (p) => {
  const label = p.account_label ? `（${p.account_label}）` : ''
  if (p.short_name) return `${p.short_name}${label} - ${p.name}`
  return `${p.name}${label}`
}

const projectOptions = ref([])
const projectLoading = ref(false)

const loadProjectOptions = async (keyword = '') => {
  projectLoading.value = true
  try {
    const res = await getProjectOptions(props.investmentType, keyword ? { search: keyword } : {})
    projectOptions.value = res || []
  } finally {
    projectLoading.value = false
  }
}

const searchProjects = (keyword) => {
  loadProjectOptions(keyword || '')
}

const selectedProjectText = computed(() => {
  const p = projectOptions.value.find((item) => item.project_id === formData.project_id)
  if (!p) return '选择项目后自动带出信息'
  const region = [p.province, p.city, p.district].filter(Boolean).join(' ')
  return [region, p.address].filter(Boolean).join(' ') || '该项目暂未填写地区与地址'
})

const partnerOptions = ref([])

const loadPartners = async () => {
  try {
    const res = await getActiveBusinessPartners()
    partnerOptions.value = res || []
  } catch (e) {
    // 加载失败不影响主功能
  }
}

// 列表
const loading = ref(false)
const tableData = ref([])
const total = ref(0)
const totalAmount = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)

const filterForm = reactive({
  investment_type: '',
  project_name: '',
  date_range: [],
})

const loadList = async () => {
  loading.value = true
  try {
    const params = {
      page: currentPage.value,
      page_size: pageSize.value,
    }
    if (filterForm.investment_type) params.investment_type = filterForm.investment_type
    if (filterForm.project_name) params.search = filterForm.project_name
    if (filterForm.date_range && filterForm.date_range.length === 2) {
      params.paid_date__gte = filterForm.date_range[0]
      params.paid_date__lte = filterForm.date_range[1]
    }

    const res = await getInvestmentList(props.investmentType, params)
    tableData.value = res.results || []
    total.value = res.count || 0

    // 合计由后端按筛选后的全部记录汇总，避免把当前页金额当成总额
    totalAmount.value =
      res.summary?.total_amount ??
      tableData.value.reduce((sum, item) => sum + Number(item.amount || 0), 0)
  } finally {
    loading.value = false
  }
}

const resetFilter = () => {
  filterForm.investment_type = ''
  filterForm.project_name = ''
  filterForm.date_range = []
  currentPage.value = 1
  loadList()
}

const handlePageChange = (page) => {
  currentPage.value = page
  loadList()
}

const handleSizeChange = (size) => {
  pageSize.value = size
  currentPage.value = 1
  loadList()
}

// 弹窗
const dialogVisible = ref(false)
const dialogMode = ref('add')
const formRef = ref(null)
const submitLoading = ref(false)

const defaultFormData = () => ({
  id: null,
  project_id: '',
  investment_type: null,
  amount: 0,
  paid_date: '',
  payee_partner: null,
  payer_partner: null,
  payment_method: '',
  payment_reference: '',
  payer_account_tail: '',
  contract_id: null,
  remark: '',
})

const formData = reactive(defaultFormData())

const formRules = {
  project_id: [{ required: true, message: '请选择项目', trigger: 'change' }],
  investment_type: [{ required: true, message: '请选择投入类型', trigger: 'change' }],
  amount: [{ required: true, message: '请输入金额', trigger: 'blur' }],
}

const selectedPayeePartner = computed(() => {
  if (!formData.payee_partner) return null
  return partnerOptions.value.find((p) => p.id === formData.payee_partner) || null
})

const selectedPayerPartner = computed(() => {
  if (!formData.payer_partner) return null
  return partnerOptions.value.find((p) => p.id === formData.payer_partner) || null
})

const handleAdd = () => {
  Object.assign(formData, defaultFormData())
  dialogMode.value = 'add'
  dialogVisible.value = true
  loadInvestmentTypes()
}

const handleEdit = (row) => {
  Object.assign(formData, defaultFormData(), row)
  dialogMode.value = 'edit'
  dialogVisible.value = true
  loadInvestmentTypes().then(() => {
    // 历史记录的类型可能已停用，补进选项避免下拉显示为空
    if (
      row.investment_type &&
      !investmentTypeOptions.value.some((t) => t.id === row.investment_type)
    ) {
      investmentTypeOptions.value.push({
        id: row.investment_type,
        name: row.investment_type_name,
      })
    }
  })
}

const handleSubmit = async () => {
  try {
    await formRef.value.validate()
  } catch (e) {
    return
  }

  submitLoading.value = true
  try {
    const submitData = { ...formData }
    // 去掉只读展示字段
    delete submitData.payee_partner_name
    delete submitData.payer_partner_name

    if (dialogMode.value === 'add') {
      await createInvestment(props.investmentType, submitData)
      ElMessage.success('新增成功')
    } else {
      await updateInvestment(props.investmentType, formData.id, submitData)
      ElMessage.success('更新成功')
    }
    dialogVisible.value = false
    loadList()
  } finally {
    submitLoading.value = false
  }
}

const handleDelete = (row) => {
  ElMessageBox.confirm(`确定要删除这条投入记录吗？`, '提示', {
    confirmButtonText: '确定',
    cancelButtonText: '取消',
    type: 'warning',
  })
    .then(async () => {
      await deleteInvestment(props.investmentType, row.id)
      ElMessage.success('删除成功')
      loadList()
    })
    .catch(() => {})
}

// 导出Excel
const exportLoading = ref(false)
const handleExport = async () => {
  exportLoading.value = true
  try {
    const params = {}
    if (filterForm.investment_type) params.investment_type = filterForm.investment_type
    if (filterForm.project_name) params.search = filterForm.project_name
    if (filterForm.date_range && filterForm.date_range.length === 2) {
      params.paid_date__gte = filterForm.date_range[0]
      params.paid_date__lte = filterForm.date_range[1]
    }
    const typeLabel = props.investmentType === 'car' ? '汽车' : '单车'
    await exportQueryExcel(`${props.investmentType}-investments`, params, `${typeLabel}项目投入导出`)
    ElMessage.success('导出成功')
  } catch (e) {
    ElMessage.error('导出失败')
  } finally {
    exportLoading.value = false
  }
}

onMounted(() => {
  loadList()
  loadProjectOptions()
  loadPartners()
  loadInvestmentTypes()
})
</script>
