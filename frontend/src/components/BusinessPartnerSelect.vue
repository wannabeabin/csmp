<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import { getActiveBusinessPartners } from '@/api/business-partners'
import { getErrorMessage } from '@/utils/errors'

// BP-07 / AP-19：收付方下拉只取启用项，形状 {items, truncated}；
// 它是「录入辅助」，选中后只把名称/开户行/账号带入三列文本，不改变可编辑性。
const props = defineProps({
  placeholder: { type: String, default: '从往来单位带入（可手填）' },
  // 编辑回显：已停用的单位不在启用选项里，需要补入才能显示当前值
  current: { type: Object, default: null },
})
const emit = defineEmits(['select'])
const model = defineModel({ type: [Number, String], default: null })
const options = ref([])
const loading = ref(false)
let searchTimer

async function loadOptions(keyword = '') {
  loading.value = true
  try {
    const data = await getActiveBusinessPartners(keyword)
    options.value = data.items
    if (data.truncated) {
      ElMessage.warning({ message: '结果过多，请输入关键词缩小范围', grouping: true })
    }
  } catch (error) {
    options.value = []
    ElMessage.error(getErrorMessage(error, '往来单位下拉加载失败'))
  } finally {
    loading.value = false
  }
}

function remoteSearch(keyword) {
  window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => loadOptions(keyword), 300)
}

function optionLabel(item) {
  return item.bank_account ? `${item.name}（${item.bank_account}）` : item.name
}

function handleChange(value) {
  emit('select', options.value.find((item) => item.id === value) || null)
}

watch(
  () => props.current,
  (current) => {
    if (!current?.id) return
    const id = Number(current.id)
    if (!options.value.some((item) => item.id === id)) {
      options.value.unshift({
        id,
        name: current.name || `#${id}`,
        bank_name: current.bank_name || null,
        bank_account: current.bank_account || null,
      })
    }
  },
  { immediate: true, deep: true },
)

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
    no-data-text="没有匹配的启用单位"
    @visible-change="(visible) => visible && loadOptions('')"
    @change="handleChange"
  >
    <el-option v-for="item in options" :key="item.id" :label="optionLabel(item)" :value="item.id">
      <span class="option-partner">
        <strong>{{ item.name }}</strong>
        <small>{{ [item.bank_name, item.bank_account].filter(Boolean).join(' · ') || '未填写开户行与账号' }}</small>
      </span>
    </el-option>
  </el-select>
</template>

<style scoped>
.option-partner {
  display: flex;
  flex-direction: column;
  gap: 2px;
  line-height: 1.4;
}
.option-partner small {
  color: #98a2b3;
  font-size: 11px;
}
</style>
