<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import { getProjectOptions } from '@/api/projects'
import { getErrorMessage } from '@/utils/errors'

// 批量新增的小区多选：与单条合同的项目下拉同一数据源（/options/，含已撤场），
// 已撤场项目仍显示但置灰不可选（原文 5.1 / 前端任务书 5.1）。
const props = defineProps({
  line: { type: String, required: true },
  placeholder: { type: String, default: '搜索小区ID或名称，可多选' },
})
const emit = defineEmits(['select'])
const model = defineModel({ type: Array, default: () => [] })
const options = ref([])
const selected = ref([])
const loading = ref(false)
let searchTimer

// 远程搜索结果会随关键词变化；已选项要留在列表里，标签才能显示名称而不是裸 ID
const mergedOptions = computed(() => {
  const inResult = new Set(options.value.map((item) => item.project_id))
  return [...selected.value.filter((item) => !inResult.has(item.project_id)), ...options.value]
})

function rememberSelected() {
  const byId = new Map(mergedOptions.value.map((item) => [item.project_id, item]))
  selected.value = model.value
    .map((projectId) => byId.get(projectId))
    .filter(Boolean)
    .map((item) => ({ ...item }))
}

async function loadOptions(keyword = '') {
  loading.value = true
  try {
    const data = await getProjectOptions(props.line, keyword)
    options.value = data.items
    rememberSelected()
    if (data.truncated) {
      ElMessage.warning({ message: '结果过多，请输入关键词缩小范围', grouping: true })
    }
  } catch (error) {
    options.value = []
    ElMessage.error(getErrorMessage(error, '小区下拉加载失败'))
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

function handleChange(values) {
  rememberSelected()
  emit(
    'select',
    values
      .map((projectId) => mergedOptions.value.find((item) => item.project_id === projectId))
      .filter(Boolean),
  )
}

watch(
  () => props.line,
  () => {
    options.value = []
    selected.value = []
  },
)
watch(model, () => rememberSelected())

onBeforeUnmount(() => window.clearTimeout(searchTimer))
</script>

<template>
  <el-select
    v-model="model"
    multiple
    filterable
    remote
    clearable
    collapse-tags
    collapse-tags-tooltip
    :max-collapse-tags="3"
    :remote-method="remoteSearch"
    :remote-show-suffix="true"
    :loading="loading"
    :placeholder="placeholder"
    no-data-text="没有匹配的项目"
    @visible-change="handleVisible"
    @change="handleChange"
  >
    <el-option
      v-for="item in mergedOptions"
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
