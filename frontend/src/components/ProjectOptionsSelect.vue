<script setup>
import { onBeforeUnmount, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { getProjectOptions } from '@/api/projects'
import { getErrorMessage } from '@/utils/errors'

const props = defineProps({
  line: { type: String, required: true },
  placeholder: { type: String, default: '输入小区ID或名称搜索' },
})
const emit = defineEmits(['select'])
const model = defineModel({ type: String, default: '' })
const options = ref([])
const loading = ref(false)
let searchTimer

async function loadOptions(keyword = '') {
  loading.value = true
  try {
    const data = await getProjectOptions(props.line, keyword)
    options.value = data.items
    if (data.truncated) {
      ElMessage.warning({ message: '结果过多，请输入关键词缩小范围', grouping: true })
    }
  } catch (error) {
    options.value = []
    ElMessage.error(getErrorMessage(error, '项目下拉加载失败'))
  } finally {
    loading.value = false
  }
}

function remoteSearch(keyword) {
  window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => loadOptions(keyword), 300)
}

function handleVisible(visible) {
  if (visible) void loadOptions('')
}

function handleChange(value) {
  emit('select', options.value.find((item) => item.project_id === value) || null)
}

onBeforeUnmount(() => window.clearTimeout(searchTimer))
</script>

<template>
  <el-select
    v-model="model"
    filterable
    remote
    clearable
    :remote-method="remoteSearch"
    :remote-show-suffix="true"
    :loading="loading"
    :placeholder="placeholder"
    no-data-text="没有匹配的项目"
    @visible-change="handleVisible"
    @change="handleChange"
  >
    <el-option
      v-for="item in options"
      :key="item.project_id"
      :label="`${item.project_name}（${item.project_id}）`"
      :value="item.project_id"
      :disabled="item.status === '已撤场'"
      class="option-project"
      :class="{ 'is-disabled': item.status === '已撤场' }"
    >
      <span class="option-project-main">
        <strong>{{ item.project_name }}（{{ item.project_id }}）</strong>
        <small>{{ [item.province, item.city, item.district].filter(Boolean).join(' · ') }}</small>
      </span>
      <el-tag :type="item.status === '已撤场' ? 'info' : 'success'" size="small" effect="plain">
        {{ item.status }}
      </el-tag>
    </el-option>
  </el-select>
</template>
