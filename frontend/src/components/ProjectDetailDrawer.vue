<script setup>
import { computed, ref, watch } from 'vue'

import { getProject } from '@/api/projects'
import { getErrorMessage } from '@/utils/errors'
import { formatDateTime } from '@/utils/format'

const props = defineProps({
  line: { type: String, required: true },
  projectId: { type: Number, default: null },
})
const visible = defineModel({ type: Boolean, default: false })
const loading = ref(false)
const errorMessage = ref('')
const detail = ref(null)
const title = computed(() => detail.value?.project_name || '项目详情')

async function loadDetail() {
  if (!visible.value || !props.projectId) return
  loading.value = true
  errorMessage.value = ''
  try {
    detail.value = await getProject(props.line, props.projectId)
  } catch (error) {
    detail.value = null
    errorMessage.value = getErrorMessage(error, '项目详情加载失败')
  } finally {
    loading.value = false
  }
}

watch([visible, () => props.projectId], loadDetail)
</script>

<template>
  <el-drawer v-model="visible" class="detail-drawer" :title="title" size="560px">
    <el-skeleton v-if="loading" class="detail-loading" :rows="10" animated />
    <el-alert v-else-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false">
      <el-button size="small" @click="loadDetail">重新加载</el-button>
    </el-alert>
    <template v-else-if="detail">
      <el-descriptions class="detail-descriptions" :column="1" border>
        <el-descriptions-item label="小区ID">{{ detail.project_id }}</el-descriptions-item>
        <el-descriptions-item label="小区名称">{{ detail.project_name }}</el-descriptions-item>
        <el-descriptions-item label="状态">
          <el-tag :type="detail.status === '已撤场' ? 'info' : 'success'" effect="light">
            {{ detail.status }}
          </el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="标识">{{ detail.platform_tag }}</el-descriptions-item>
        <el-descriptions-item label="合作模式">{{ detail.cooperation_mode }}</el-descriptions-item>
        <el-descriptions-item label="公众号">{{ detail.wechat_public }}</el-descriptions-item>
        <el-descriptions-item label="运营公司">{{ detail.operating_company }}</el-descriptions-item>
        <el-descriptions-item label="省">{{ detail.province }}</el-descriptions-item>
        <el-descriptions-item label="市">{{ detail.city }}</el-descriptions-item>
        <el-descriptions-item label="区县">{{ detail.district }}</el-descriptions-item>
        <el-descriptions-item label="详细地址">{{ detail.address }}</el-descriptions-item>
        <el-descriptions-item label="建站时间">{{ formatDateTime(detail.built_at) }}</el-descriptions-item>
        <el-descriptions-item label="撤场时间">{{ formatDateTime(detail.end_at) }}</el-descriptions-item>
        <el-descriptions-item label="项目负责人">{{ detail.owner_name }}</el-descriptions-item>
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
