<template>
  <div class="settlement-page">
    <!-- 筛选栏 -->
    <el-card class="filter-card" shadow="never">
      <el-form :inline="true" :model="filterForm" @submit.prevent>
        <el-form-item label="费用类型">
          <el-select v-model="filterForm.fee_type" placeholder="全部" clearable style="width: 120px">
            <el-option v-for="t in feeTypeOptions" :key="t" :label="t" :value="t" />
          </el-select>
        </el-form-item>
        <el-form-item label="付款状态">
          <el-select v-model="filterForm.is_paid" placeholder="全部" clearable style="width: 120px">
            <el-option label="未付款" value="false" />
            <el-option label="已付款" value="true" />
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
        <el-form-item label="结算周期">
          <el-date-picker
            v-model="filterForm.period_range"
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
          <el-button type="success" :loading="exportLoading" @click="handleExportExcel">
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
            <el-icon><Plus /></el-icon>新增结算
          </el-button>
          <el-button
            v-if="canImport"
            @click="handleImport"
          >
            <el-icon><Upload /></el-icon>导入
          </el-button>
          <el-button
            v-if="canExport"
            type="success"
            @click="handleExport"
          >
            <el-icon><Download /></el-icon>导出
          </el-button>
          <el-button
            v-if="canExport"
            type="warning"
            @click="sheetDialogVisible = true"
          >
            <el-icon><Document /></el-icon>生成结算单
          </el-button>
        </div>
        <div class="toolbar-right">
          <span style="color: #909399; font-size: 13px">
            共 {{ total }} 条 · 合计 ¥{{ totalAmount.toLocaleString('zh-CN', { minimumFractionDigits: 2 }) }}
          </span>
        </div>
      </div>

      <el-table :data="tableData" stripe v-loading="loading" style="width: 100%">
        <el-table-column prop="project_name" label="小区名称" min-width="140" show-overflow-tooltip />
        <el-table-column prop="fee_type" label="费用类型" width="90" align="center">
          <template #default="{ row }">
            <el-tag :type="feeTypeTag(row.fee_type)" size="small">{{ row.fee_type }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="amount" label="金额" width="110" align="right">
          <template #default="{ row }">
            <span style="font-weight: 600">¥{{ Number(row.amount || 0).toLocaleString() }}</span>
          </template>
        </el-table-column>
        <el-table-column label="结算周期" width="220" align="center">
          <template #default="{ row }">
            {{ row.period_start }} ~ {{ row.period_end }}
          </template>
        </el-table-column>
        <el-table-column prop="payee_partner_name" label="收款方" min-width="200" show-overflow-tooltip />
        <el-table-column prop="payer_partner_name" label="支付方" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.payer_partner_name || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="payment_method" label="付款方式" width="100" align="center">
          <template #default="{ row }">
            {{ row.payment_method || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="is_paid" label="付款状态" width="90" align="center">
          <template #default="{ row }">
            <el-tag :type="row.is_paid ? 'success' : 'warning'" size="small">
              {{ row.is_paid ? '已付' : '未付' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="paid_date" label="付款日期" width="110" align="center" />
        <el-table-column prop="contract_id" label="关联合同ID" width="100" align="center" />
        <el-table-column prop="created_by_name" label="录入人" width="90" align="center" />
        <el-table-column label="操作" width="140" fixed="right" align="center">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="handleView(row)">查看</el-button>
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

    <!-- 新增/编辑/查看弹窗 -->
    <el-dialog
      v-model="dialogVisible"
      :title="dialogMode === 'view' ? '结算详情' : dialogMode === 'edit' ? '编辑结算' : '新增结算'"
      width="600px"
      :close-on-click-modal="false"
    >
      <el-form
        ref="formRef"
        :model="formData"
        :rules="formRules"
        label-width="100px"
        :disabled="dialogMode === 'view'"
      >
        <el-row :gutter="16">
          <el-col :span="8">
            <el-form-item label="小区ID" prop="project_id">
              <el-input v-model="formData.project_id" placeholder="平台小区ID" />
            </el-form-item>
          </el-col>
          <el-col :span="16">
            <el-form-item label="小区名称" prop="project_name">
              <el-select
                v-model="formData.project_name"
                filterable
                allow-create
                default-first-option
                placeholder="输入或选择小区名称"
                style="width: 100%"
              >
                <el-option
                  v-for="name in existingProjects"
                  :key="name"
                  :label="name"
                  :value="name"
                />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="费用类型" prop="fee_type">
              <el-select v-model="formData.fee_type" style="width: 100%">
                <el-option v-for="t in feeTypeOptions" :key="t" :label="t" :value="t" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="金额" prop="amount">
              <el-input-number v-model="formData.amount" :min="0" :precision="2" style="width: 100%" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="收款方" prop="payee_partner">
          <el-select
            v-model="formData.payee_partner"
            filterable
            placeholder="选择收款单位及账户"
            style="width: 100%"
          >
            <el-option
              v-for="p in partnerOptions"
              :key="p.id"
              :label="partnerOptionLabel(p)"
              :value="p.id"
            />
          </el-select>
          <div v-if="selectedPartner" style="font-size: 12px; color: #909399; margin-top: 4px">
            开户行：{{ selectedPartner.bank_name || '-' }}　账号：{{ selectedPartner.bank_account || '-' }}
          </div>
        </el-form-item>

        <!-- 支付方信息（v1.9 新增） -->
        <el-divider content-position="left">支付方信息</el-divider>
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
          <div v-if="selectedPayerPartner" style="font-size: 12px; color: #909399; margin-top: 4px">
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
              <el-input v-model="formData.payment_reference" placeholder="银行回单号/交易流水号" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="付款账号末四位">
              <el-input v-model="formData.payer_account_tail" placeholder="如 1234" maxlength="20" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-form-item label="结算周期" required>
          <el-date-picker
            v-model="formData.period_range"
            type="daterange"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            value-format="YYYY-MM-DD"
            style="width: 100%"
          />
        </el-form-item>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="关联合同ID">
              <el-input-number v-model="formData.contract_id" :min="0" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="是否已付">
              <el-switch v-model="formData.is_paid" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item v-if="formData.is_paid" label="付款日期">
          <el-date-picker v-model="formData.paid_date" type="date" style="width: 50%" value-format="YYYY-MM-DD" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="formData.remark" type="textarea" :rows="3" />
        </el-form-item>

        <!-- 电表读数与明细（可选） -->
        <el-collapse style="margin-top: 8px">
          <el-collapse-item title="电表读数与费用明细（选填）" name="detail">
            <el-row :gutter="16">
              <el-col :span="8">
                <el-form-item label="上期读数">
                  <el-input-number v-model="formData.previous_reading" :precision="2" :controls="false" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="本期读数">
                  <el-input-number v-model="formData.current_reading" :precision="2" :controls="false" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="用电量">
                  <el-input-number v-model="formData.usage_amount" :precision="2" :controls="false" style="width: 100%" />
                </el-form-item>
              </el-col>
            </el-row>
            <el-row :gutter="16">
              <el-col :span="8">
                <el-form-item label="电费单价">
                  <el-input-number v-model="formData.electricity_unit_price" :precision="4" :controls="false" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="电费金额">
                  <el-input-number v-model="formData.electricity_amount" :precision="2" :controls="false" style="width: 100%" />
                </el-form-item>
              </el-col>
            </el-row>
            <el-row :gutter="16">
              <el-col :span="8">
                <el-form-item label="服务费单价">
                  <el-input-number v-model="formData.service_unit_price" :precision="4" :controls="false" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="服务费金额">
                  <el-input-number v-model="formData.service_amount" :precision="2" :controls="false" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="服务费分成">
                  <el-input-number v-model="formData.service_share_amount" :precision="2" :controls="false" style="width: 100%" />
                </el-form-item>
              </el-col>
            </el-row>
          </el-collapse-item>
        </el-collapse>

        <el-form-item v-if="dialogMode !== 'add'" label="录入人">
          <span>{{ formData.created_by_name || '-' }}</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">{{ dialogMode === 'view' ? '关闭' : '取消' }}</el-button>
        <el-button
          v-if="dialogMode !== 'view' && canEdit"
          type="primary"
          :loading="submitLoading"
          @click="handleSubmit"
        >确定</el-button>
      </template>
    </el-dialog>

    <!-- 导入弹窗 -->
    <el-dialog v-model="importDialogVisible" title="导入结算数据" width="500px">
      <el-alert
        title="请下载模板，按模板格式填写后上传"
        type="info"
        show-icon
        :closable="false"
        style="margin-bottom: 16px"
      />
      <el-button type="primary" plain @click="downloadTemplate(`${props.settlementType}-settlements`)">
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
        <el-button @click="importDialogVisible = false">关闭</el-button>
        <el-button
          type="primary"
          :disabled="!uploadFile"
          :loading="submitLoading"
          @click="handleImportSubmit"
        >开始导入</el-button>
      </template>
    </el-dialog>

    <!-- 生成结算单弹窗 -->
    <el-dialog v-model="sheetDialogVisible" title="生成项目结算单" width="480px">
      <el-alert
        title="选择项目和日期范围，系统将自动生成结算单 Excel（每个费用类型一个 Sheet）"
        type="info"
        show-icon
        :closable="false"
        style="margin-bottom: 16px"
      />
      <el-form :model="sheetForm" label-width="100px">
        <el-form-item label="项目名称" required>
          <el-select
            v-model="sheetForm.project_name"
            filterable
            placeholder="选择或输入项目名称"
            style="width: 100%"
          >
            <el-option
              v-for="name in allProjectNames"
              :key="name"
              :label="name"
              :value="name"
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
          <div style="font-size: 12px; color: #909399; margin-top: 4px">不选则包含该项目全部结算记录</div>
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
                <span style="color: #909399; font-size: 12px">{{ t.description }}</span>
              </div>
            </el-option>
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="sheetDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="sheetLoading" @click="handleGenerateSheet">
          生成并下载
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useUserStore } from '@/stores/user'
import {
  getSettlementList,
  createSettlement,
  updateSettlement,
  deleteSettlement,
  downloadTemplate,
  importData,
  exportData,
  exportQueryExcel,
  generateSettlementSheet,
  getSettlementTemplates,
  getContractList,
  getActiveBusinessPartners,
  getSettlementFeeTypes,
} from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'

const props = defineProps({
  settlementType: {
    type: String,
    default: 'car', // 'car' or 'bike'
  },
})

const userStore = useUserStore()

const canEdit = computed(() =>
  props.settlementType === 'car'
    ? userStore.hasPerm('can_edit_car_settlements')
    : userStore.hasPerm('can_edit_bike_settlements')
)
const canImport = computed(() => userStore.hasPerm('can_import'))
const canExport = computed(() => userStore.hasPerm('can_export'))

const feeTypeOptions = ref([])

const paymentMethodOptions = ['银行转账', '微信', '支付宝', '现金', '其他']

const feeTypeTag = (type) => {
  const map = {
    电费: 'primary',
    服务费: 'success',
    场地费: 'warning',
    分成: 'danger',
    押金: 'info',
    其他: 'info',
  }
  return map[type] || 'info'
}

const partnerOptionLabel = (p) => {
  const label = p.account_label ? `（${p.account_label}）` : ''
  if (p.short_name) return `${p.short_name}${label} - ${p.name}`
  return `${p.name}${label}`
}

const selectedPartner = computed(() => {
  if (!formData.payee_partner) return null
  return partnerOptions.value.find((p) => p.id === formData.payee_partner) || null
})

const selectedPayerPartner = computed(() => {
  if (!formData.payer_partner) return null
  return partnerOptions.value.find((p) => p.id === formData.payer_partner) || null
})

const loadPartners = async () => {
  try {
    const res = await getActiveBusinessPartners()
    partnerOptions.value = res || []
  } catch (e) {
    // 加载失败不影响主功能
  }
}

// 费用类型选项来自后端，保证与模型 FEE_TYPE_CHOICES 一致
const loadFeeTypes = async () => {
  try {
    const res = await getSettlementFeeTypes()
    feeTypeOptions.value = res?.fee_types || []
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
const existingProjects = ref([])
const partnerOptions = ref([])

const filterForm = reactive({
  fee_type: '',
  is_paid: '',
  project_name: '',
  period_range: [],
})

const loadList = async () => {
  loading.value = true
  try {
    const params = {
      page: currentPage.value,
      page_size: pageSize.value,
    }
    if (filterForm.fee_type) params.fee_type = filterForm.fee_type
    if (filterForm.is_paid !== '') params.is_paid = filterForm.is_paid
    if (filterForm.project_name) params.search = filterForm.project_name

    const res = await getSettlementList(props.settlementType, params)
    tableData.value = res.results || []
    total.value = res.count || 0

    // 累计金额（当前页）
    totalAmount.value = tableData.value.reduce((sum, item) => sum + Number(item.amount || 0), 0)

    // 收集小区名
    const names = [...new Set(tableData.value.map((item) => item.project_name))]
    existingProjects.value = [...new Set([...existingProjects.value, ...names])]
  } finally {
    loading.value = false
  }
}

const resetFilter = () => {
  filterForm.fee_type = ''
  filterForm.is_paid = ''
  filterForm.project_name = ''
  filterForm.period_range = []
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
  project_name: '',
  contract_id: null,
  period_start: '',
  period_end: '',
  period_range: [],
  fee_type: '电费',
  amount: 0,
  previous_reading: null,
  current_reading: null,
  usage_amount: null,
  electricity_unit_price: null,
  electricity_amount: null,
  service_unit_price: null,
  service_amount: null,
  service_share_amount: null,
  payee_partner: null,
  is_paid: false,
  paid_date: '',
  // 支付方信息（v1.9 新增）
  payer_partner: null,
  payment_method: '',
  payment_reference: '',
  payer_account_tail: '',
  remark: '',
  created_by_name: '',
  payee_partner_name: '',
  payee_bank_name: '',
  payee_bank_account: '',
  payer_partner_name: '',
  payer_bank_name: '',
  payer_bank_account: '',
})

const formData = reactive(defaultFormData())

const formRules = {
  project_id: [{ required: true, message: '请输入小区ID', trigger: 'blur' }],
  project_name: [{ required: true, message: '请输入小区名称', trigger: 'blur' }],
  fee_type: [{ required: true, message: '请选择费用类型', trigger: 'change' }],
  amount: [{ required: true, message: '请输入金额', trigger: 'blur' }],
  payee_partner: [{ required: true, message: '请选择收款方', trigger: 'change' }],
}

const handleAdd = () => {
  Object.assign(formData, defaultFormData())
  dialogMode.value = 'add'
  dialogVisible.value = true
}

const handleEdit = (row) => {
  Object.assign(formData, defaultFormData(), row, {
    period_range: row.period_start && row.period_end ? [row.period_start, row.period_end] : [],
  })
  dialogMode.value = 'edit'
  dialogVisible.value = true
}

const handleView = (row) => {
  Object.assign(formData, defaultFormData(), row, {
    period_range: row.period_start && row.period_end ? [row.period_start, row.period_end] : [],
  })
  dialogMode.value = 'view'
  dialogVisible.value = true
}

const handleSubmit = async () => {
  // 处理日期范围
  if (formData.period_range && formData.period_range.length === 2) {
    formData.period_start = formData.period_range[0]
    formData.period_end = formData.period_range[1]
  }
  if (!formData.period_start || !formData.period_end) {
    ElMessage.warning('请选择结算周期')
    return
  }

  try {
    await formRef.value.validate()
  } catch (e) {
    return
  }

  submitLoading.value = true
  try {
    // 提交时去掉 period_range 和只读展示字段
    const submitData = { ...formData }
    delete submitData.period_range
    delete submitData.created_by_name
    delete submitData.payee_partner_name
    delete submitData.payee_bank_name
    delete submitData.payee_bank_account
    delete submitData.payer_partner_name
    delete submitData.payer_bank_name
    delete submitData.payer_bank_account

    // 清理空字符串字段，避免后端日期/数字字段解析报 400
    Object.keys(submitData).forEach((k) => {
      if (submitData[k] === '') submitData[k] = null
    })

    if (dialogMode.value === 'add') {
      await createSettlement(props.settlementType, submitData)
      ElMessage.success('新增成功')
    } else {
      await updateSettlement(props.settlementType, formData.id, submitData)
      ElMessage.success('更新成功')
    }
    dialogVisible.value = false
    loadList()
  } finally {
    submitLoading.value = false
  }
}

const handleDelete = (row) => {
  ElMessageBox.confirm(`确定要删除这条结算记录吗？`, '提示', {
    confirmButtonText: '确定',
    cancelButtonText: '取消',
    type: 'warning',
  })
    .then(async () => {
      await deleteSettlement(props.settlementType, row.id)
      ElMessage.success('删除成功')
      loadList()
    })
    .catch(() => {})
}

// 导入
const importDialogVisible = ref(false)
const uploadFile = ref(null)
const importResult = ref(null)

const handleImport = () => {
  uploadFile.value = null
  importResult.value = null
  importDialogVisible.value = true
}

const handleFileChange = (file) => {
  uploadFile.value = file.raw
  importResult.value = null
}

const handleImportSubmit = async () => {
  if (!uploadFile.value) return
  submitLoading.value = true
  try {
    const dataType = `${props.settlementType}-settlements`
    const res = await importData(dataType, uploadFile.value)
    importResult.value = res
    if (res.success_count > 0) {
      loadList()
    }
  } finally {
    submitLoading.value = false
  }
}

// 导出
const handleExport = () => {
  const dataType = `${props.settlementType}-settlements`
  const params = {
    fee_type: filterForm.fee_type,
    is_paid: filterForm.is_paid,
    search: filterForm.project_name,
  }
  exportData(dataType, params)
  ElMessage.success('导出中，请稍候...')
}

// 导出Excel（查询结果）
const exportLoading = ref(false)
const handleExportExcel = async () => {
  exportLoading.value = true
  try {
    const params = {
      fee_type: filterForm.fee_type,
      is_paid: filterForm.is_paid,
      search: filterForm.project_name,
    }
    const typeLabel = props.settlementType === 'car' ? '汽车' : '单车'
    await exportQueryExcel(`${props.settlementType}-settlements`, params, `${typeLabel}结算导出`)
    ElMessage.success('导出成功')
  } catch (e) {
    ElMessage.error('导出失败')
  } finally {
    exportLoading.value = false
  }
}

// 生成结算单
const sheetDialogVisible = ref(false)
const sheetLoading = ref(false)
const allProjectNames = ref([])
const templateOptions = ref([])
const sheetForm = reactive({
  project_name: '',
  period_range: [],
  fee_type: '',
  template_id: '',
})

const loadAllProjects = async () => {
  try {
    const res = await getContractList(props.settlementType, { page_size: 1000 })
    const names = [...new Set((res.results || []).map((item) => item.project_name))]
    allProjectNames.value = names
  } catch (e) {
    allProjectNames.value = existingProjects.value
  }
}

const loadTemplates = async () => {
  try {
    const res = await getSettlementTemplates()
    templateOptions.value = res || []
  } catch (e) {
    // 加载失败不影响主功能
  }
}

const handleGenerateSheet = async () => {
  if (!sheetForm.project_name) {
    ElMessage.warning('请选择项目名称')
    return
  }
  if (!sheetForm.template_id) {
    ElMessage.warning('请选择导出模板')
    return
  }
  sheetLoading.value = true
  try {
    const dataType = `${props.settlementType}-settlements`
    const params = {
      project_name: sheetForm.project_name,
      template_id: sheetForm.template_id,
    }
    if (sheetForm.period_range && sheetForm.period_range.length === 2) {
      params.period_start = sheetForm.period_range[0]
      params.period_end = sheetForm.period_range[1]
    }
    if (sheetForm.fee_type) {
      params.fee_type = sheetForm.fee_type
    }
    await generateSettlementSheet(dataType, params)
    ElMessage.success('结算单生成成功')
    sheetDialogVisible.value = false
  } catch (e) {
    ElMessage.error(e.message || '生成失败')
  } finally {
    sheetLoading.value = false
  }
}

onMounted(() => {
  loadList()
  loadAllProjects()
  loadPartners()
  loadTemplates()
  loadFeeTypes()
})
</script>

<style scoped>
.settlement-page {
  min-height: 100%;
}

.filter-card {
  margin-bottom: 16px;
}

.filter-card :deep(.el-card__body) {
  padding: 16px 20px 0;
}

.table-card {
  margin-bottom: 16px;
}

.table-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.toolbar-left {
  display: flex;
  gap: 8px;
}

.pagination {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}

.upload-area {
  margin-top: 16px;
}

.import-result {
  margin-top: 16px;
}

.error-list {
  margin-top: 12px;
  max-height: 200px;
  overflow-y: auto;
  background: #fdf6ec;
  border-radius: 4px;
  padding: 8px 12px;
}

.error-item {
  font-size: 12px;
  color: #e6a23c;
  line-height: 1.8;
}

.error-more {
  font-size: 12px;
  color: #909399;
  text-align: center;
  margin-top: 4px;
}
</style>
