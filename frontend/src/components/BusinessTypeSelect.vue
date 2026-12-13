<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import { getBusinessTypeOptions } from '@/api/business-types'
import { getErrorMessage } from '@/utils/errors'

const props = defineProps({
  scope: { type: String, required: true },
  placeholder: { type: String, default: '请选择类型' },
  clearable: { type: Boolean, default: true },
  // 编辑回显：当前类型可能已停用、不在启用选项里，需要补入保证正常显示与提交
  current: { type: Object, default: null },
})
const model = defineModel({ type: [Number, String], default: null })
// 把选中的整条类型带出去：结算需要按名称识别「押金」（CT-11），不能只看 id。
const emit = defineEmits(['select'])
const options = ref([])
const loading = ref(false)
let searchTimer

function appendCurrent() {
  const current = props.current
  if (!current?.id) return
  const id = Number(current.id)
  if (!options.value.some((item) => item.id === id)) {
    options.value.unshift({ id, name: current.name || `#${id}` })
  }
}

async function loadOptions(keyword = '') {
  loading.value = true
  try {
    const data = await getBusinessTypeOptions(props.scope, keyword)
    options.value = data.items
    appendCurrent()
    if (data.truncated) {
      ElMessage.warning({ message: '结果过多，请输入关键词缩小范围', grouping: true })
    }
  } catch (error) {
    options.value = []
    ElMessage.error(getErrorMessage(error, '类型下拉加载失败'))
  } finally {
    loading.value = false
  }
}

function remoteSearch(keyword) {
  window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => loadOptions(keyword), 300)
}

function handleChange(value) {
  emit('select', options.value.find((item) => item.id === value) || null)
}

watch(
  () => props.current,
  () => appendCurrent(),
  { immediate: true, deep: true },
)

onBeforeUnmount(() => window.clearTimeout(searchTimer))
</script>

<template>
  <el-select
    v-model="model"
    filterable
    remote
    :clearable="clearable"
    :remote-method="remoteSearch"
    :remote-show-suffix="true"
    :loading="loading"
    :placeholder="placeholder"
    no-data-text="没有匹配的类型"
    @visible-change="(visible) => visible && loadOptions('')"
    @change="handleChange"
  >
    <el-option v-for="item in options" :key="item.id" :label="item.name" :value="item.id" />
  </el-select>
</template>
