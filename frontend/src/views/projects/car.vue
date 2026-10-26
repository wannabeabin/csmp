<template>
  <div class="page-container">
    <el-card class="filter-card" shadow="never">
      <el-form :inline="true" :model="filterForm" @submit.prevent>
        <el-form-item label="状态">
          <el-select v-model="filterForm.status" placeholder="全部" clearable style="width: 120px">
            <el-option label="运营中" value="运营中" />
            <el-option label="已撤场" value="已撤场" />
          </el-select>
        </el-form-item>
        <el-form-item label="城市">
          <el-input v-model="filterForm.city" placeholder="城市" clearable style="width: 120px" />
        </el-form-item>
        <el-form-item label="关键词">
          <el-input
            v-model="filterForm.search"
            placeholder="小区名称 / 小区ID / 地址 / 标识"
            clearable
            style="width: 240px"
            @keyup.enter="handleQuery"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleQuery"><el-icon><Search /></el-icon>查询</el-button>
          <el-button @click="resetFilter"><el-icon><RefreshLeft /></el-icon>重置</el-button>
          <el-button
            v-if="canExport"
            type="success"
            :loading="exportLoading"
            @click="handleExport"
          >
            <el-icon><Download /></el-icon>导出Excel
          </el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card shadow="never">
      <div class="table-toolbar">
        <div class="toolbar-left">
          <el-button v-if="canCreate" type="primary" @click="handleAdd">
            <el-icon><Plus /></el-icon>新增项目
          </el-button>
        </div>
        <div class="toolbar-right">
          <span class="toolbar-count">共 {{ total }} 条</span>
        </div>
      </div>

      <el-table :data="tableData" stripe v-loading="loading">
        <el-table-column prop="project_id" label="小区ID" width="120" show-overflow-tooltip />
        <el-table-column prop="project_name" label="小区名称" min-width="180" show-overflow-tooltip />
        <el-table-column prop="platform_tag" label="标识" width="120" show-overflow-tooltip />
        <el-table-column prop="owner_name" label="负责人" width="110" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.owner_name">{{ row.owner_name }}</span>
            <span v-else class="text-disabled">未指定</span>
          </template>
        </el-table-column>
        <el-table-column prop="cooperation_mode" label="合作模式" width="130" show-overflow-tooltip />
        <el-table-column prop="wechat_public" label="公众号" width="120" show-overflow-tooltip />
        <el-table-column prop="operating_company" label="运营公司" min-width="180" show-overflow-tooltip />
        <el-table-column label="地区" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            {{ [row.province, row.city, row.district].filter(Boolean).join(' ') || '—' }}
          </template>
        </el-table-column>
        <el-table-column prop="address" label="详细地址" min-width="200" show-overflow-tooltip />
        <el-table-column label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-tag :type="row.status === '运营中' ? 'success' : 'warning'" size="small">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="建站时间" width="160">
          <template #default="{ row }">{{ formatDateTime(row.built_at) }}</template>
        </el-table-column>
        <el-table-column label="启用" width="70" align="center">
          <template #default="{ row }">
            <el-tag :type="row.is_active ? 'success' : 'info'" size="small">
              {{ row.is_active ? '是' : '否' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="140" fixed="right" align="center">
          <template #default="{ row }">
            <el-button v-if="canUpdate" link type="primary" size="small" @click="handleEdit(row)">编辑</el-button>
            <el-button v-if="canDelete" link type="danger" size="small" @click="handleDelete(row)">删除</el-button>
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

    <el-dialog
      v-model="dialogVisible"
      :title="dialogMode === 'edit' ? '编辑项目' : '新增项目'"
      width="720px"
      :close-on-click-modal="false"
    >
      <el-form ref="formRef" :model="formData" :rules="formRules" label-width="110px">
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="小区ID" prop="project_id">
              <el-input
                v-model="formData.project_id"
                :disabled="dialogMode === 'edit'"
                placeholder="平台建站生成的小区ID"
              />
              <div v-if="dialogMode === 'edit'" class="form-hint">
                小区ID是合同、结算、投入、文件的关联依据，创建后不可修改
              </div>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="小区名称" prop="project_name">
              <el-input v-model="formData.project_name" placeholder="请输入小区名称" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="标识">
              <el-input v-model="formData.platform_tag" placeholder="未设置" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="合作模式">
              <el-input v-model="formData.cooperation_mode" placeholder="未设置" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="24">
            <el-form-item label="项目负责人">
              <el-select
                v-model="formData.owner"
                filterable
                clearable
                placeholder="用于数据范围：本人只看自己负责的项目"
                style="width: 100%"
              >
                <el-option
                  v-for="u in ownerOptions"
                  :key="u.id"
                  :label="u.name"
                  :value="u.id"
                />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="公众号">
              <el-input v-model="formData.wechat_public" placeholder="如 66物联" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="运营公司">
              <el-input v-model="formData.operating_company" placeholder="平台上的运营主体" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="8">
            <el-form-item label="省份">
              <el-input v-model="formData.province" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="城市">
              <el-input v-model="formData.city" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="区县">
              <el-input v-model="formData.district" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="详细地址">
          <el-input v-model="formData.address" />
        </el-form-item>
        <el-row :gutter="16">
          <el-col :span="8">
            <el-form-item label="状态">
              <el-select v-model="formData.status" style="width: 100%">
                <el-option label="运营中" value="运营中" />
                <el-option label="已撤场" value="已撤场" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="建站时间">
              <el-date-picker
                v-model="formData.built_at"
                type="datetime"
                value-format="YYYY-MM-DD HH:mm:ss"
                placeholder="与平台保持一致"
                style="width: 100%"
              />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="撤场时间">
              <el-date-picker
                v-model="formData.end_at"
                type="datetime"
                value-format="YYYY-MM-DD HH:mm:ss"
                placeholder="未撤场留空"
                style="width: 100%"
              />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="启用">
          <el-switch v-model="formData.is_active" active-text="启用" inactive-text="停用" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="formData.remark" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitLoading" @click="handleSubmit">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useUserStore } from '@/stores/user'
import {
  getProjectList,
  createProject,
  updateProject,
  deleteProject,
  exportQueryExcel,
  getUserOptions,
} from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'

const props = defineProps({
  projectType: {
    type: String,
    default: 'car', // 'car' or 'bike'
  },
})

const userStore = useUserStore()
// 汽车/单车项目是两个独立权限模块（car_projects / bike_projects）
const projectModule = computed(() =>
  props.projectType === 'car' ? 'car_projects' : 'bike_projects'
)
const canCreate = computed(() => userStore.hasModulePerm(projectModule.value, 'create'))
const canUpdate = computed(() => userStore.hasModulePerm(projectModule.value, 'update'))
const canDelete = computed(() => userStore.hasModulePerm(projectModule.value, 'delete'))
const canExport = computed(() => userStore.hasModulePerm(projectModule.value, 'export'))

const loading = ref(false)
const tableData = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)

const filterForm = reactive({
  status: '',
  city: '',
  search: '',
})

// 查询时回到第一页，避免在第 N 页查到空结果
const handleQuery = () => {
  currentPage.value = 1
  loadList()
}

const loadList = async () => {
  loading.value = true
  try {
    const params = {
      page: currentPage.value,
      page_size: pageSize.value,
    }
    if (filterForm.status) params.status = filterForm.status
    if (filterForm.city) params.city = filterForm.city
    if (filterForm.search) params.search = filterForm.search

    const res = await getProjectList(props.projectType, params)
    tableData.value = res.results || []
    total.value = res.count || 0
  } finally {
    loading.value = false
  }
}

const resetFilter = () => {
  filterForm.status = ''
  filterForm.city = ''
  filterForm.search = ''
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

const formatDateTime = (value) => {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return value
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

// 新增/编辑弹窗
const dialogVisible = ref(false)
const dialogMode = ref('add')
const formRef = ref(null)
const submitLoading = ref(false)

const defaultFormData = () => ({
  project_id: '',
  project_name: '',
  platform_tag: '',
  cooperation_mode: '',
  wechat_public: '',
  operating_company: '',
  owner: null,
  province: '',
  city: '',
  district: '',
  address: '',
  status: '运营中',
  built_at: '',
  end_at: '',
  is_active: true,
  remark: '',
})

const formData = reactive(defaultFormData())

// 项目负责人下拉：任何登录用户都可读取轻量用户列表
const ownerOptions = ref([])

const loadOwnerOptions = async () => {
  try {
    ownerOptions.value = await getUserOptions()
  } catch (e) {
    ownerOptions.value = []
  }
}

const formRules = {
  project_id: [{ required: true, message: '请输入小区ID', trigger: 'blur' }],
  project_name: [{ required: true, message: '请输入小区名称', trigger: 'blur' }],
}

const handleAdd = () => {
  Object.assign(formData, defaultFormData())
  dialogMode.value = 'add'
  dialogVisible.value = true
}

const handleEdit = (row) => {
  Object.assign(formData, defaultFormData(), {
    ...row,
    // 后端返回 ISO 时间，转成日期选择器可识别的格式
    built_at: row.built_at ? formatDateTime(row.built_at) + ':00' : '',
    end_at: row.end_at ? formatDateTime(row.end_at) + ':00' : '',
  })
  dialogMode.value = 'edit'
  dialogVisible.value = true
}

const handleSubmit = async () => {
  if (!formRef.value) return
  await formRef.value.validate(async (valid) => {
    if (!valid) return
    submitLoading.value = true
    try {
      const payload = { ...formData }
      delete payload.id
      delete payload.created_at
      delete payload.updated_at
      Object.keys(payload).forEach((k) => {
        if (payload[k] === '') payload[k] = null
      })

      if (dialogMode.value === 'edit') {
        await updateProject(props.projectType, formData.id, payload)
        ElMessage.success('更新成功')
      } else {
        await createProject(props.projectType, payload)
        ElMessage.success('新增成功')
      }
      dialogVisible.value = false
      loadList()
    } finally {
      submitLoading.value = false
    }
  })
}

const handleDelete = (row) => {
  ElMessageBox.confirm(
    `确定要删除项目「${row.project_name}」吗？已关联合同、结算、投入或文件的项目无法删除。`,
    '提示',
    { confirmButtonText: '确定', cancelButtonText: '取消', type: 'warning' }
  )
    .then(async () => {
      // 失败提示由请求拦截器统一弹出（带后端的具体原因），
      // 这里再弹一次 e.message 只会显示「status code 400」
      await deleteProject(props.projectType, row.id)
      ElMessage.success('删除成功')
      loadList()
    })
    .catch(() => {})
}

const exportLoading = ref(false)
const handleExport = async () => {
  exportLoading.value = true
  try {
    const params = {}
    if (filterForm.city) params.city = filterForm.city
    if (filterForm.status) params.status = filterForm.status
    if (filterForm.search) params.search = filterForm.search
    const typeLabel = props.projectType === 'car' ? '汽车' : '单车'
    await exportQueryExcel(`${props.projectType}-projects`, params, `${typeLabel}项目`)
    ElMessage.success('导出成功')
  } catch (e) {
    ElMessage.error('导出失败')
  } finally {
    exportLoading.value = false
  }
}

onMounted(() => {
  loadList()
  loadOwnerOptions()
})
</script>
