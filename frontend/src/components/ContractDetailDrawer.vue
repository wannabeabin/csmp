<script setup>
import { computed, ref, watch } from 'vue'
import { Delete, Download, Edit, Files, Upload } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'

import { getContract } from '@/api/contracts'
import { downloadFile } from '@/utils/download'
import { getErrorMessage } from '@/utils/errors'
import { formatDateTime, formatFileSize } from '@/utils/format'

const props = defineProps({
  line: { type: String, required: true },
  contractId: { type: Number, default: null },
})
const emit = defineEmits(['edit', 'delete', 'replace-file', 'batch-update'])
const visible = defineModel({ type: Boolean, default: false })
const loading = ref(false)
const errorMessage = ref('')
const detail = ref(null)
const downloading = ref(false)
const title = computed(() =>
  detail.value ? `合同详情 · ${detail.value.contract_code}` : '合同详情',
)
const location = computed(() => {
  if (!detail.value) return ''
  return [detail.value.province, detail.value.city, detail.value.district].filter(Boolean).join(' / ')
})

async function loadDetail() {
  if (!visible.value || !props.contractId) return
  loading.value = true
  errorMessage.value = ''
  try {
    detail.value = await getContract(props.line, props.contractId)
  } catch (error) {
    detail.value = null
    errorMessage.value = getErrorMessage(error, '合同详情加载失败')
  } finally {
    loading.value = false
  }
}

async function downloadAttachment() {
  if (!detail.value || downloading.value) return
  downloading.value = true
  try {
    const filename = await downloadFile(`/${props.line}-contracts/${detail.value.id}/download-file/`, {
      fallbackFilename: detail.value.file_name || '合同附件',
    })
    ElMessage.success(`已下载 ${filename}`)
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '附件下载失败'))
  } finally {
    downloading.value = false
  }
}

watch([visible, () => props.contractId], loadDetail)
defineExpose({ reload: loadDetail })
</script>

<template>
  <el-drawer v-model="visible" class="detail-drawer" :title="title" size="600px">
    <el-skeleton v-if="loading" class="detail-loading" :rows="10" animated />
    <el-alert v-else-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false">
      <el-button size="small" @click="loadDetail">重新加载</el-button>
    </el-alert>
    <template v-else-if="detail">
      <div class="detail-actions">
        <el-button type="primary" :icon="Edit" @click="emit('edit', detail)">编辑</el-button>
        <el-button :icon="Files" @click="emit('batch-update', detail)">批量改同编号</el-button>
        <el-button :icon="Upload" @click="emit('replace-file', detail)">替换附件</el-button>
        <el-button :icon="Download" :loading="downloading" @click="downloadAttachment">下载附件</el-button>
        <el-button type="danger" plain :icon="Delete" class="detail-delete" @click="emit('delete', detail)">删除</el-button>
      </div>
      <el-descriptions class="detail-descriptions" :column="1" border>
        <el-descriptions-item label="站点ID">{{ detail.project_id }}</el-descriptions-item>
        <el-descriptions-item label="站点名称">{{ detail.project_name }}</el-descriptions-item>
        <el-descriptions-item label="省 / 市 / 区县">{{ location }}</el-descriptions-item>
        <el-descriptions-item label="详细地址">{{ detail.address }}</el-descriptions-item>
        <el-descriptions-item label="公众号">{{ detail.wechat_public }}</el-descriptions-item>
        <el-descriptions-item label="合同编号">{{ detail.contract_code }}</el-descriptions-item>
        <el-descriptions-item label="合同名称">{{ detail.contract_name }}</el-descriptions-item>
        <el-descriptions-item label="合同类型">{{ detail.contract_type_name }}</el-descriptions-item>
        <el-descriptions-item label="状态">
          <el-tag :type="detail.status === '已终止' ? 'info' : 'success'" effect="light">
            {{ detail.status }}
          </el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="设备数量（本站点）">{{ detail.device_count }}</el-descriptions-item>
        <el-descriptions-item label="甲方">{{ detail.party_a }}</el-descriptions-item>
        <el-descriptions-item label="乙方">{{ detail.party_b }}</el-descriptions-item>
        <el-descriptions-item label="丙方">{{ detail.party_c }}</el-descriptions-item>
        <el-descriptions-item label="签订日期">{{ detail.sign_date }}</el-descriptions-item>
        <el-descriptions-item label="开始日期">{{ detail.start_date }}</el-descriptions-item>
        <el-descriptions-item label="结束日期">{{ detail.end_date }}</el-descriptions-item>
        <el-descriptions-item label="押金金额（本站点）">{{ detail.deposit_amount }}</el-descriptions-item>
        <el-descriptions-item label="结算条数">{{ detail.settlement_count }}</el-descriptions-item>
        <el-descriptions-item label="文件名">{{ detail.file_name }}</el-descriptions-item>
        <el-descriptions-item label="文件大小">{{ formatFileSize(detail.file_size) }}</el-descriptions-item>
        <el-descriptions-item label="上传时间">{{ formatDateTime(detail.file_uploaded_at) }}</el-descriptions-item>
        <el-descriptions-item label="录入人">{{ detail.created_by_name }}</el-descriptions-item>
        <el-descriptions-item label="创建时间">{{ formatDateTime(detail.created_at) }}</el-descriptions-item>
        <el-descriptions-item label="更新时间">{{ formatDateTime(detail.updated_at) }}</el-descriptions-item>
      </el-descriptions>
      <section class="detail-remark">
        <h3>备注</h3>
        <p class="detail-remark-content">{{ detail.remark }}</p>
      </section>
    </template>
  </el-drawer>
</template>

<style scoped>
.detail-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 18px;
}
.detail-actions .el-button {
  margin-left: 0;
}
.detail-delete {
  margin-left: auto;
}
</style>
