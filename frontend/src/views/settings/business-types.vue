<template>
  <div class="page-container">
    <el-card class="table-card" shadow="never">
      <el-tabs v-model="activeScope" @tab-change="handleScopeChange">
        <el-tab-pane
          v-for="group in scopeGroups"
          :key="group.value"
          :label="group.label"
          :name="group.value"
        />
      </el-tabs>

      <div class="table-toolbar">
        <div class="toolbar-left">
          <el-button v-if="canCreate" type="primary" @click="handleAdd">
            <el-icon><Plus /></el-icon>新增{{ currentGroup.label }}
          </el-button>
        </div>
        <div class="toolbar-right">
          <span class="toolbar-count">共 {{ total }} 项</span>
        </div>
      </div>

      <el-table :data="tableData" stripe v-loading="loading" style="width: 100%">
        <el-table-column prop="name" label="名称" min-width="160" />
        <el-table-column prop="sort_order" label="排序" width="90" align="center" />
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag :type="row.is_active ? 'success' : 'info'" size="small">
              {{ row.is_active ? '启用' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="已被引用" width="110" align="center">
          <template #default="{ row }">
            <span :class="{ 'used-count': row.used_count > 0 }">{{ row.used_count }} 条</span>
          </template>
        </el-table-column>
        <el-table-column prop="remark" label="备注" min-width="220" show-overflow-tooltip />
        <el-table-column label="操作" width="160" fixed="right" align="center">
          <template #default="{ row }">
            <el-button v-if="canUpdate" link type="primary" size="small" @click="handleEdit(row)">
              编辑
            </el-button>
            <el-button
              v-if="canDelete"
              link
              type="danger"
              size="small"
              :disabled="row.used_count > 0"
              @click="handleDelete(row)"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :page-sizes="[20, 50, 100, 200]"
          :total="total"
          layout="total, sizes, prev, pager, next"
          @size-change="handleScopeChange"
          @current-change="loadList"
        />
      </div>
    </el-card>

    <el-dialog
      v-model="dialogVisible"
      :title="dialogMode === 'add' ? `新增${currentGroup.label}` : `编辑${currentGroup.label}`"
      width="440px"
    >
      <el-form ref="formRef" :model="formData" :rules="rules" label-width="90px">
        <el-form-item label="适用范围" prop="scope">
          <el-select v-model="formData.scope" :disabled="dialogMode === 'edit'" style="width: 100%">
            <el-option
              v-for="group in scopeGroups"
              :key="group.value"
              :label="group.label"
              :value="group.value"
            />
          </el-select>
          <div v-if="dialogMode === 'edit'" class="form-hint">
            适用范围创建后不可修改
          </div>
        </el-form-item>
        <el-form-item label="名称" prop="name">
          <el-input
            v-model="formData.name"
            maxlength="30"
            :placeholder="currentGroup.placeholder"
          />
          <div v-if="dialogMode === 'edit'" class="form-hint">
            改名后历史单据自动同步（业务表存的是类型 ID）
          </div>
        </el-form-item>
        <el-form-item label="排序" prop="sort_order">
          <el-input-number v-model="formData.sort_order" :min="0" :max="9999" style="width: 100%" />
          <div class="form-hint">数值越小越靠前</div>
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="formData.is_active" />
          <span class="form-hint" style="margin-left: 120px">停用后新录入不可选，历史记录仍可查看</span>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="formData.remark" type="textarea" :rows="2" maxlength="200" />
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
  getBusinessTypeList,
  createBusinessType,
  updateBusinessType,
  deleteBusinessType,
} from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'

const userStore = useUserStore()
const canCreate = computed(() => userStore.hasModulePerm('settings', 'create'))
const canUpdate = computed(() => userStore.hasModulePerm('settings', 'update'))
const canDelete = computed(() => userStore.hasModulePerm('settings', 'delete'))

// 四类用途共用一张字典表，按适用范围分组展示
const scopeGroups = [
  { value: 'settlement', label: '结算费用', placeholder: '如：水费' },
  { value: 'investment', label: '投入类型', placeholder: '如：设备采购' },
  { value: 'project_file', label: '文件性质', placeholder: '如：消防验收' },
  { value: 'misc', label: '备查类型', placeholder: '如：专利证书' },
]

const activeScope = ref('settlement')
const currentGroup = computed(
  () => scopeGroups.find((g) => g.value === activeScope.value) || scopeGroups[0],
)

const loading = ref(false)
const tableData = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(50)

const loadList = async () => {
  loading.value = true
  try {
    const res = await getBusinessTypeList({
      scope: activeScope.value,
      page: currentPage.value,
      page_size: pageSize.value,
    })
    tableData.value = res.results || []
    total.value = res.count || 0
  } finally {
    loading.value = false
  }
}

const handleScopeChange = () => {
  // 切换分组 / 每页条数后回到第一页，避免停在越界页码
  currentPage.value = 1
  loadList()
}

const dialogVisible = ref(false)
const dialogMode = ref('add')
const formRef = ref(null)
const submitLoading = ref(false)
const formData = reactive({
  id: null,
  name: '',
  scope: 'settlement',
  sort_order: 0,
  is_active: true,
  remark: '',
})

const rules = {
  name: [{ required: true, message: '请输入名称', trigger: 'blur' }],
  sort_order: [{ required: true, message: '请输入排序', trigger: 'blur' }],
}

const resetForm = () => {
  Object.assign(formData, {
    id: null,
    name: '',
    // 新增时默认落在当前标签页，少一次选择
    scope: activeScope.value,
    sort_order: 0,
    is_active: true,
    remark: '',
  })
}

const handleAdd = () => {
  resetForm()
  dialogMode.value = 'add'
  dialogVisible.value = true
}

const handleEdit = (row) => {
  Object.assign(formData, {
    id: row.id,
    name: row.name,
    scope: row.scope || 'settlement',
    sort_order: row.sort_order,
    is_active: row.is_active,
    remark: row.remark || '',
  })
  dialogMode.value = 'edit'
  dialogVisible.value = true
}

const handleSubmit = async () => {
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  submitLoading.value = true
  try {
    const payload = {
      name: formData.name.trim(),
      sort_order: formData.sort_order,
      is_active: formData.is_active,
      remark: formData.remark,
    }
    if (dialogMode.value === 'add') {
      payload.scope = formData.scope
      await createBusinessType(payload)
      ElMessage.success('已新增')
      // 跳到刚建的分组，用户能立刻看到这一条
      activeScope.value = formData.scope
    } else {
      // 适用范围不可改，编辑时只提交名称与展示属性
      await updateBusinessType(formData.id, payload)
      ElMessage.success('已保存')
    }
    dialogVisible.value = false
    loadList()
  } finally {
    submitLoading.value = false
  }
}

const handleDelete = (row) => {
  ElMessageBox.confirm(
    `确定删除「${row.name}」吗？已被使用的类型不能删除，只能停用。`,
    '提示',
    { confirmButtonText: '确定', cancelButtonText: '取消', type: 'warning' },
  )
    .then(async () => {
      await deleteBusinessType(row.id)
      ElMessage.success('已删除')
      loadList()
    })
    .catch(() => {})
}

onMounted(loadList)
</script>

<style scoped>
.used-count {
  color: var(--el-color-primary);
  font-weight: 600;
}
</style>
