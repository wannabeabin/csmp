<template>
  <div class="page-container">
    <!-- 筛选栏 -->
    <el-card class="filter-card" shadow="never">
      <el-form :inline="true" :model="filterForm" @submit.prevent>
        <el-form-item label="费用类型">
          <el-select v-model="filterForm.fee_type" placeholder="全部" clearable style="width: 120px">
            <el-option v-for="t in feeTypeOptions" :key="t.id" :label="t.name" :value="t.id" />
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
            @keyup.enter="handleQuery"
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
          <el-button type="primary" @click="handleQuery"><el-icon><Search /></el-icon>查询</el-button>
          <el-button @click="resetFilter"><el-icon><RefreshLeft /></el-icon>重置</el-button>
          <el-button
            v-if="canExport"
            type="success"
            :loading="exportLoading"
            @click="handleExportExcel"
          >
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
            v-if="canCreate"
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
        </div>
        <div class="toolbar-right">
          <span class="toolbar-count">
            共 {{ total }} 条 · 合计 ¥{{ totalAmount.toLocaleString('zh-CN', { minimumFractionDigits: 2 }) }}
          </span>
        </div>
      </div>

      <el-table :data="tableData" stripe v-loading="loading" style="width: 100%">
        <el-table-column prop="project_name" label="小区名称" min-width="140" show-overflow-tooltip />
        <el-table-column prop="fee_type_name" label="费用类型" width="90" align="center">
          <template #default="{ row }">
            <el-tag :type="feeTypeTag(row.fee_type_name)" size="small">{{ row.fee_type_name }}</el-tag>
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
        <el-table-column prop="payee_name" label="收款方" min-width="200" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.payee_name || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="payer_name" label="付款方" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.payer_name || '-' }}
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
        <el-table-column prop="created_by_name" label="录入人" width="90" align="center" />
        <el-table-column label="操作" width="140" fixed="right" align="center">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="handleView(row)">查看</el-button>
            <el-button
              v-if="canUpdate"
              link
              type="primary"
              size="small"
              @click="handleEdit(row)"
            >编辑</el-button>
            <el-button
              v-if="canDelete"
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
            <el-form-item label="费用类型" prop="fee_type">
              <el-select v-model="formData.fee_type" style="width: 100%">
                <el-option v-for="t in feeTypeOptions" :key="t.id" :label="t.name" :value="t.id" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="金额" prop="amount">
              <el-input-number v-model="formData.amount" :min="0" :precision="2" style="width: 100%" />
            </el-form-item>
          </el-col>
        </el-row>
        <!-- 收款方：下拉只是「从往来单位带一次」，三项落库后就是死数据 -->
        <el-divider content-position="left">收款方</el-divider>
        <el-form-item label="快速带入">
          <el-select
            v-model="payeePicker"
            filterable
            clearable
            placeholder="从往来单位选择，自动填充下方三项（也可直接手填）"
            style="width: 100%"
            @change="(id) => fillFromPartner('payee', id)"
          >
            <el-option
              v-for="p in partnerOptions"
              :key="p.id"
              :label="partnerOptionLabel(p)"
              :value="p.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="收款方名称">
          <el-input v-model="formData.payee_name" maxlength="200" placeholder="选填" />
        </el-form-item>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="开户行">
              <el-input v-model="formData.payee_bank_name" maxlength="200" placeholder="选填" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="账号">
              <el-input v-model="formData.payee_bank_account" maxlength="50" placeholder="选填" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-divider content-position="left">付款方</el-divider>
        <el-form-item label="快速带入">
          <el-select
            v-model="payerPicker"
            filterable
            clearable
            placeholder="从往来单位选择，自动填充下方三项（也可直接手填）"
            style="width: 100%"
            @change="(id) => fillFromPartner('payer', id)"
          >
            <el-option
              v-for="p in partnerOptions"
              :key="p.id"
              :label="partnerOptionLabel(p)"
              :value="p.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="付款方名称">
          <el-input v-model="formData.payer_name" maxlength="200" placeholder="选填" />
        </el-form-item>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="开户行">
              <el-input v-model="formData.payer_bank_name" maxlength="200" placeholder="选填" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="账号">
              <el-input v-model="formData.payer_bank_account" maxlength="50" placeholder="选填" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="付款方式">
              <el-select v-model="formData.payment_method" clearable placeholder="选择" style="width: 100%">
                <el-option v-for="m in paymentMethodOptions" :key="m" :label="m" :value="m" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="流水号">
              <el-input v-model="formData.payment_reference" placeholder="银行回单号/交易流水号" />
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
        <el-form-item label="是否已付">
          <el-switch v-model="formData.is_paid" />
        </el-form-item>
        <el-form-item v-if="formData.is_paid" label="付款日期" prop="paid_date">
          <el-date-picker v-model="formData.paid_date" type="date" style="width: 50%" value-format="YYYY-MM-DD" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="formData.remark" type="textarea" :rows="3" />
        </el-form-item>

        <el-form-item v-if="dialogMode !== 'add'" label="录入人">
          <span>{{ formData.created_by_name || '-' }}</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">{{ dialogMode === 'view' ? '关闭' : '取消' }}</el-button>
        <el-button
          v-if="dialogMode !== 'view' && (dialogMode === 'add' ? canCreate : canUpdate)"
          type="primary"
          :loading="submitLoading"
          @click="handleSubmit"
        >确定</el-button>
      </template>
    </el-dialog>

    <ImportDialog
      v-model:visible="importDialogVisible"
      :data-type="`${props.settlementType}-settlements`"
      title="导入结算数据"
      @success="loadList"
    />
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useUserStore } from '@/stores/user'
import {
  getProjectOptions,
  getSettlementList,
  createSettlement,
  updateSettlement,
  deleteSettlement,
  exportData,
  exportQueryExcel,
  getActiveBusinessPartners,
  getBusinessTypeOptions,
} from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'
import ImportDialog from '@/components/ImportDialog.vue'

const props = defineProps({
  settlementType: {
    type: String,
    default: 'car', // 'car' or 'bike'
  },
})

const userStore = useUserStore()

// 汽车/单车结算是两个独立权限模块（car_settlements / bike_settlements）
const settlementModule = computed(() =>
  props.settlementType === 'car' ? 'car_settlements' : 'bike_settlements'
)
const canCreate = computed(() => userStore.hasModulePerm(settlementModule.value, 'create'))
const canUpdate = computed(() => userStore.hasModulePerm(settlementModule.value, 'update'))
const canDelete = computed(() => userStore.hasModulePerm(settlementModule.value, 'delete'))
const canImport = computed(() => userStore.hasModulePerm(settlementModule.value, 'import'))
const canExport = computed(() => userStore.hasModulePerm(settlementModule.value, 'export'))
const feeTypeOptions = ref([])

const paymentMethodOptions = ['银行转账', '微信', '支付宝', '现金', '其他']

const feeTypeTag = (type) => {
  const map = {
    电费: 'primary',
    服务费: 'success',
    场地费: 'warning',
    押金: 'info',
  }
  return map[type] || 'info'
}

const partnerOptionLabel = (p) => {
  // 公司名允许重名，下拉里用账号后四位区分同一公司的不同账户
  const tail = p.bank_account ? String(p.bank_account).slice(-4) : ''
  return tail ? `${p.name}（尾号${tail}）` : p.name
}

// 下拉只是录入辅助：选一次把名称/开户行/账号填进表单，之后三项与下拉无关。
// 编辑已有单据时下拉为空，因为库里存的是文本快照，没有指向任何一条往来单位。
const payeePicker = ref(null)
const payerPicker = ref(null)

const fillFromPartner = (side, id) => {
  const p = partnerOptions.value.find((item) => item.id === id)
  if (!p) return
  formData[`${side}_name`] = p.name || ''
  // 没有往来单位查看权限时后端只下发名称，开户行/账号字段不存在。
  // 此时保留用户手填的内容，不能用空值覆盖。
  if ('bank_name' in p) formData[`${side}_bank_name`] = p.bank_name || ''
  if ('bank_account' in p) formData[`${side}_bank_account`] = p.bank_account || ''
}

const resetPickers = () => {
  payeePicker.value = null
  payerPicker.value = null
}

const loadPartners = async () => {
  try {
    const res = await getActiveBusinessPartners()
    partnerOptions.value = res || []
  } catch (e) {
    // 加载失败不影响主功能
  }
}

// 费用类型选项来自后端字典（仅启用项）
const loadFeeTypes = async () => {
  try {
    const res = await getBusinessTypeOptions('settlement')
    feeTypeOptions.value = res?.items || []
    // 新增时默认选中第一个类型，避免用户漏填
    if (dialogMode.value === 'add' && !formData.fee_type && feeTypeOptions.value.length) {
      formData.fee_type = feeTypeOptions.value[0].id
    }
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
const projectOptions = ref([])
const projectLoading = ref(false)
const partnerOptions = ref([])

const loadProjectOptions = async (keyword = '') => {
  projectLoading.value = true
  try {
    const res = await getProjectOptions(props.settlementType, keyword ? { search: keyword } : {})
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
  return p ? `${p.project_name}（${p.project_id}）` : '请选择项目'
})

const filterForm = reactive({
  fee_type: null,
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
    if (filterForm.period_range?.length === 2) {
      params.period_start = filterForm.period_range[0]
      params.period_end = filterForm.period_range[1]
    }

    const res = await getSettlementList(props.settlementType, params)
    tableData.value = res.results || []
    total.value = res.count || 0

    // 合计由后端按筛选后的全部记录汇总；没有 summary 的旧响应才退回当前页相加
    totalAmount.value =
      res.summary?.total_amount ??
      tableData.value.reduce((sum, item) => sum + Number(item.amount || 0), 0)
  } finally {
    loading.value = false
  }
}

// 查询时回到第一页，避免在第 N 页查到空结果
const handleQuery = () => {
  currentPage.value = 1
  loadList()
}

const resetFilter = () => {
  filterForm.fee_type = null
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
  period_start: '',
  period_end: '',
  period_range: [],
  fee_type: null,
  amount: 0,
  is_paid: false,
  paid_date: '',
  // 收付双方各 3 列纯文本，落库后不再随往来单位变化
  payee_name: '',
  payee_bank_name: '',
  payee_bank_account: '',
  payer_name: '',
  payer_bank_name: '',
  payer_bank_account: '',
  payment_method: '',
  payment_reference: '',
  remark: '',
  created_by_name: '',
})

const formData = reactive(defaultFormData())

const formRules = {
  project_id: [{ required: true, message: '请选择项目', trigger: 'change' }],
  fee_type: [{ required: true, message: '请选择费用类型', trigger: 'change' }],
  amount: [{ required: true, message: '请输入金额', trigger: 'blur' }],
  // 与后端一致：标记为已付时必须有付款日期
  paid_date: [{
    validator: (rule, value, callback) => {
      if (formData.is_paid && !value) {
        callback(new Error('标记为已付时必须填写付款日期'))
        return
      }
      callback()
    },
    trigger: 'change',
  }],
}

const handleAdd = () => {
  Object.assign(formData, defaultFormData())
  resetPickers()
  dialogMode.value = 'add'
  dialogVisible.value = true
  // 费用类型可能在另一个页面刚维护过，打开表单时刷新一次下拉
  loadFeeTypes()
}

const handleEdit = (row) => {
  Object.assign(formData, defaultFormData(), row, {
    period_range: row.period_start && row.period_end ? [row.period_start, row.period_end] : [],
  })
  resetPickers()
  dialogMode.value = 'edit'
  dialogVisible.value = true
  loadFeeTypes().then(() => addHistoricalFeeType(row))
}

const handleView = (row) => {
  Object.assign(formData, defaultFormData(), row, {
    period_range: row.period_start && row.period_end ? [row.period_start, row.period_end] : [],
  })
  resetPickers()
  dialogMode.value = 'view'
  dialogVisible.value = true
  loadFeeTypes().then(() => addHistoricalFeeType(row))
}

// 字典下拉只返回启用项；历史单据若用了已停用的类型，
// 不补进选项编辑/查看时下拉就是空白，用户会以为数据丢了
const addHistoricalFeeType = (row) => {
  if (
    row.fee_type &&
    !feeTypeOptions.value.some((t) => t.id === row.fee_type)
  ) {
    feeTypeOptions.value.push({
      id: row.fee_type,
      name: row.fee_type_name,
    })
  }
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

// 导入：上传与结果展示在通用 ImportDialog 内
const importDialogVisible = ref(false)

const handleImport = () => {
  importDialogVisible.value = true
}

// 导出
const settleFilterParams = () => {
  const params = {
    fee_type: filterForm.fee_type,
    is_paid: filterForm.is_paid,
    search: filterForm.project_name,
  }
  if (filterForm.period_range?.length === 2) {
    params.period_start = filterForm.period_range[0]
    params.period_end = filterForm.period_range[1]
  }
  return params
}

const handleExport = async () => {
  const dataType = `${props.settlementType}-settlements`
  try {
    // 必须等下载真正完成再提示：原实现同步弹「导出中」，
    // 后端 403/参数错误时同样提示成功，用户拿不到文件也不知道原因
    await exportData(dataType, settleFilterParams())
    ElMessage.success('导出成功')
  } catch (e) {
    // 错误提示由请求拦截器统一弹出
  }
}

// 导出Excel（查询结果）
const exportLoading = ref(false)
const handleExportExcel = async () => {
  exportLoading.value = true
  try {
    const typeLabel = props.settlementType === 'car' ? '汽车' : '单车'
    await exportQueryExcel(
      `${props.settlementType}-settlements`,
      settleFilterParams(),
      `${typeLabel}结算导出`
    )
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
  loadFeeTypes()
})
</script>
