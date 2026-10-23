<template>
  <div class="page-container">
    <el-card class="table-card" shadow="never">
      <div class="table-toolbar">
        <div class="toolbar-left">
          <el-button v-if="canEdit" type="primary" @click="handleAdd">
            <el-icon><Plus /></el-icon>新增类型
          </el-button>
        </div>
        <div class="toolbar-right">
          <span class="toolbar-count">共 {{ total }} 个类型</span>
        </div>
      </div>

      <el-table :data="tableData" stripe v-loading="loading" style="width: 100%">
        <el-table-column prop="name" label="名称" min-width="140" />
        <el-table-column label="适用范围" width="110" align="center">
          <template #default="{ row }">
            <el-tag :type="row.scope === 'investment' ? 'warning' : 'primary'" size="small">
              {{ row.scope === 'investment' ? '投入' : '结算' }}
            </el-tag>
          </template>
        </el-table-column>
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
            <el-button v-if="canEdit" link type="primary" size="small" @click="handleEdit(row)">
              编辑
            </el-button>
            <el-button
              v-if="canEdit"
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
    </el-card>

    <el-dialog
      v-model="dialogVisible"
      :title="dialogMode === 'add' ? '新增费用类型' : '编辑费用类型'"
      width="440px"
    >
      <el-form ref="formRef" :model="formData" :rules="rules" label-width="90px">
        <el-form-item label="适用范围" prop="scope">
          <el-select v-model="formData.scope" :disabled="dialogMode === 'edit'" style="width: 100%">
            <el-option label="结算（电费/服务费等）" value="settlement" />
            <el-option label="投入（设备采购/施工等）" value="investment" />
          </el-select>
          <div v-if="dialogMode === 'edit'" class="form-hint">
            适用范围创建后不可修改
          </div>
        </el-form-item>
        <el-form-item label="名称" prop="name">
          <el-input
            v-model="formData.name"
            maxlength="30"
            placeholder="如：水费"
          />
          <div v-if="dialogMode === 'edit'" class="form-hint">
            改名后历史单据自动同步（结算表存的是类型 ID）
          </div>
        </el-form-item>
        <el-form-item label="排序" prop="sort_order">
          <el-input-number v-model="formData.sort_order" :min="0" :max="9999" style="width: 100%" />
          <div class="form-hint">数值越小越靠前</div>
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="formData.is_active" />
          <span class="form-hint" style="margin-left: 200px">停用后新录入不可选，历史单据仍可查看</span>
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
import { getFeeTypeList, createFeeType, updateFeeType, deleteFeeType } from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'

const userStore = useUserStore()
const canEdit = computed(() => userStore.hasPerm('can_edit_settings'))

const loading = ref(false)
const tableData = ref([])
const total = ref(0)

const loadList = async () => {
  loading.value = true
  try {
    const res = await getFeeTypeList({ page_size: 200 })
    tableData.value = res.results || []
    total.value = res.count || 0
  } finally {
    loading.value = false
  }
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
    scope: 'settlement',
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
      await createFeeType(payload)
      ElMessage.success('已新增')
    } else {
      // 适用范围不可改，编辑时只提交名称与展示属性（名称可改，历史单据自动跟随）
      await updateFeeType(formData.id, payload)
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
    `确定删除费用类型「${row.name}」吗？已被使用的类型不能删除，只能停用。`,
    '提示',
    { confirmButtonText: '确定', cancelButtonText: '取消', type: 'warning' },
  )
    .then(async () => {
      await deleteFeeType(row.id)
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
