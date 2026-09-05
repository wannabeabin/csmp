<template>
  <el-card shadow="never" class="payback-page">
    <template #header>
      <span style="font-weight: 600; font-size: 16px">回本预测</span>
    </template>
    <el-empty description="功能开发中，敬请期待">
      <template #image>
        <el-icon size="80" color="#dcdfe6"><TrendCharts /></el-icon>
      </template>
      <el-button type="primary">后续完善</el-button>
    </el-empty>
  </el-card>
</template>

<script setup>
</script>

<style scoped>
.payback-page {
  min-height: 100%;
}
</style>
