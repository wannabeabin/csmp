<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import { getUserOptions } from '@/api/projects'
import { getErrorMessage } from '@/utils/errors'

const props = defineProps({
  currentUser: { type: Object, default: null },
})
const model = defineModel({ type: [Number, String], default: null })
const options = ref([])
const loading = ref(false)
let searchTimer

function appendCurrentUser() {
  if (!props.currentUser?.id) return
  const id = Number(props.currentUser.id)
  if (!options.value.some((item) => item.id === id)) {
    options.value.unshift({
      id,
      username: props.currentUser.username || props.currentUser.name,
      name: props.currentUser.name || props.currentUser.username,
    })
  }
}

async function loadOptions(keyword = '') {
  loading.value = true
  try {
    const data = await getUserOptions(keyword)
    options.value = data.items
    appendCurrentUser()
    if (data.truncated) {
      ElMessage.warning({ message: '结果过多，请输入关键词缩小范围', grouping: true })
    }
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '负责人下拉加载失败'))
  } finally {
    loading.value = false
  }
}

function remoteSearch(keyword) {
  window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => loadOptions(keyword), 300)
}

watch(
  () => props.currentUser,
  () => appendCurrentUser(),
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
    :loading="loading"
    placeholder="搜索并选择负责人，默认创建人"
    @visible-change="(visible) => visible && loadOptions('')"
  >
    <el-option
      v-for="item in options"
      :key="item.id"
      :label="item.name || item.username"
      :value="item.id"
    >
      <span>{{ item.name || item.username }}</span>
      <span class="option-username">{{ item.username }}</span>
    </el-option>
  </el-select>
</template>

<style scoped>
.option-username { float: right; color: #98a2b3; font-size: 11px; }
</style>
