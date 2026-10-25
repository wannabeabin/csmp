<template>
  <div class="page-container">
    <!-- 概览卡片 -->
    <el-row :gutter="16" class="stat-cards">
      <el-col :xs="24" :sm="12" :md="6">
        <el-card shadow="hover" class="stat-card card-blue">
          <div class="card-icon"><el-icon><Document /></el-icon></div>
          <div class="card-content">
            <div class="card-label">合同总数</div>
            <div class="card-value">{{ dashboard?.overview?.combined?.total_contracts || 0 }}</div>
            <div class="card-sub">
              汽车 {{ dashboard?.overview?.car?.total_contracts || 0 }} / 
              单车 {{ dashboard?.overview?.bike?.total_contracts || 0 }}
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="6">
        <el-card shadow="hover" class="stat-card card-green">
          <div class="card-icon"><el-icon><CircleCheck /></el-icon></div>
          <div class="card-content">
            <div class="card-label">进行中合同</div>
            <div class="card-value">{{ dashboard?.overview?.combined?.active_contracts || 0 }}</div>
            <div class="card-sub">
              汽车 {{ dashboard?.overview?.car?.active_contracts || 0 }} / 
              单车 {{ dashboard?.overview?.bike?.active_contracts || 0 }}
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="6">
        <el-card shadow="hover" class="stat-card card-orange">
          <div class="card-icon"><el-icon><Coin /></el-icon></div>
          <div class="card-content">
            <div class="card-label">本月已付</div>
            <div class="card-value">¥{{ formatMoney(dashboard?.settlements?.combined?.paid_this_month) }}</div>
            <div class="card-sub">
              汽车 ¥{{ formatMoney(dashboard?.settlements?.car?.paid_this_month) }} / 
              单车 ¥{{ formatMoney(dashboard?.settlements?.bike?.paid_this_month) }}
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="6">
        <el-card shadow="hover" class="stat-card card-red">
          <div class="card-icon"><el-icon><Warning /></el-icon></div>
          <div class="card-content">
            <div class="card-label">未付金额</div>
            <div class="card-value">¥{{ formatMoney(dashboard?.settlements?.combined?.unpaid_amount) }}</div>
            <div class="card-sub">
              汽车 ¥{{ formatMoney(dashboard?.settlements?.car?.unpaid_amount) }} / 
              单车 ¥{{ formatMoney(dashboard?.settlements?.bike?.unpaid_amount) }}
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 图表区域 -->
    <el-row :gutter="16" class="mt-16">
      <el-col :xs="24" :md="12">
        <el-card shadow="hover">
          <template #header>
            <span class="card-title">费用类型分布</span>
          </template>
          <div ref="feeChartRef" class="chart-box"></div>
        </el-card>
      </el-col>
      <el-col :xs="24" :md="12">
        <el-card shadow="hover">
          <template #header>
            <span class="card-title">合同状态分布</span>
          </template>
          <div ref="statusChartRef" class="chart-box"></div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 支出汇总 -->
    <el-row :gutter="16" class="mt-16">
      <el-col :span="24">
        <el-card shadow="hover">
          <template #header>
            <span class="card-title">支出汇总</span>
          </template>
          <el-row :gutter="16">
            <el-col :xs="24" :sm="8">
              <div class="summary-item">
                <div class="summary-label">总支出金额</div>
                <div class="summary-value">¥{{ formatMoney(dashboard?.settlements?.combined?.total_amount) }}</div>
              </div>
            </el-col>
            <el-col :xs="24" :sm="8">
              <div class="summary-item">
                <div class="summary-label">已付金额</div>
                <div class="summary-value paid">¥{{ formatMoney(dashboard?.settlements?.combined?.paid_amount) }}</div>
              </div>
            </el-col>
            <el-col :xs="24" :sm="8">
              <div class="summary-item">
                <div class="summary-label">未付金额</div>
                <div class="summary-value unpaid">¥{{ formatMoney(dashboard?.settlements?.combined?.unpaid_amount) }}</div>
              </div>
            </el-col>
          </el-row>
        </el-card>
      </el-col>
    </el-row>

    <!-- 到期预警弹窗 -->
    <el-dialog
      v-model="warningVisible"
      title="合同到期提醒"
      width="700px"
      :close-on-click-modal="false"
      :close-on-press-escape="false"
    >
      <el-alert
        :title="`您有 ${warningTotal} 份合同将在 ${warningDays} 天内到期，请及时处理`"
        type="warning"
        show-icon
        style="margin-bottom: 16px"
      />
      <el-table :data="warningList" size="small" stripe>
        <el-table-column prop="vehicle_type_label" label="类型" width="70" align="center" />
        <el-table-column prop="project_name" label="小区名称" min-width="140" />
        <el-table-column prop="contract_type" label="合同类型" width="100" />
        <el-table-column prop="contract_code" label="合同编号" width="140" />
        <el-table-column prop="end_date" label="到期日期" width="110" align="center" />
        <el-table-column label="剩余天数" width="100" align="center">
          <template #default="{ row }">
            <el-tag :type="row.days_left <= 30 ? 'danger' : row.days_left <= warningDays ? 'warning' : 'info'">
              {{ row.days_left }} 天
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="80" align="center" />
      </el-table>
      <div v-if="warningTotal > warningList.length" class="warning-more-tip">
        共 {{ warningTotal }} 条，此处仅展示最近到期的 {{ warningList.length }} 条，完整名单请到合同列表按到期日筛选。
      </div>
      <template #footer>
        <el-button type="primary" @click="warningVisible = false">我知道了</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount, nextTick } from 'vue'
import * as echarts from 'echarts'
import { getDashboard, getExpiryWarning } from '@/api'

const dashboard = ref(null)
const warningList = ref([])
const warningTotal = ref(0)
const warningVisible = ref(false)
// 预警天数由后端 settings.CONTRACT_EXPIRE_WARNING_DAYS 决定，前端不要再写死
const warningDays = ref(60)
const feeChartRef = ref(null)
const statusChartRef = ref(null)

let feeChart = null
let statusChart = null

const formatMoney = (val) => {
  if (!val) return '0.00'
  return Number(val).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

const loadDashboard = async () => {
  try {
    dashboard.value = await getDashboard()
    await nextTick()
    renderFeeChart()
    renderStatusChart()
  } catch (e) {
    //
  }
}

const loadWarning = async () => {
  try {
    const res = await getExpiryWarning()
    warningDays.value = res.warning_days ?? 60
    warningList.value = res.list || []
    warningTotal.value = res.total_count ?? warningList.value.length
    if (warningTotal.value > 0) {
      warningVisible.value = true
    }
  } catch (e) {
    //
  }
}

const renderFeeChart = () => {
  if (!feeChartRef.value) return
  if (feeChart) feeChart.dispose()
  feeChart = echarts.init(feeChartRef.value)

  const carData = dashboard.value?.fee_breakdown?.car || []
  const bikeData = dashboard.value?.fee_breakdown?.bike || []

  const allTypes = [...new Set([...carData.map((d) => d.fee_type), ...bikeData.map((d) => d.fee_type)])]

  const option = {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
    },
    legend: {
      data: ['汽车', '单车'],
      bottom: 0,
    },
    grid: {
      left: '3%',
      right: '4%',
      bottom: '15%',
      containLabel: true,
    },
    xAxis: {
      type: 'category',
      data: allTypes,
    },
    yAxis: {
      type: 'value',
      name: '金额 (元)',
    },
    series: [
      {
        name: '汽车',
        type: 'bar',
        data: allTypes.map((t) => carData.find((d) => d.fee_type === t)?.amount || 0),
        itemStyle: { color: '#409eff' },
      },
      {
        name: '单车',
        type: 'bar',
        data: allTypes.map((t) => bikeData.find((d) => d.fee_type === t)?.amount || 0),
        itemStyle: { color: '#67c23a' },
      },
    ],
  }
  feeChart.setOption(option)
}

const renderStatusChart = () => {
  if (!statusChartRef.value) return
  if (statusChart) statusChart.dispose()
  statusChart = echarts.init(statusChartRef.value)

  const carData = dashboard.value?.status_breakdown?.car || []
  const bikeData = dashboard.value?.status_breakdown?.bike || []


  const option = {
    tooltip: {
      trigger: 'item',
    },
    legend: {
      bottom: 0,
    },
    series: [
      {
        name: '汽车合同',
        type: 'pie',
        radius: ['35%', '60%'],
        center: ['30%', '45%'],
        avoidLabelOverlap: false,
        label: { show: false },
        data: carData.map((d) => ({ name: d.status, value: d.count })),
      },
      {
        name: '单车合同',
        type: 'pie',
        radius: ['35%', '60%'],
        center: ['70%', '45%'],
        avoidLabelOverlap: false,
        label: { show: false },
        data: bikeData.map((d) => ({ name: d.status, value: d.count })),
      },
    ],
    graphic: [
      { type: 'text', left: '22%', top: '48%', style: { text: '汽车', fontSize: 14, fill: '#666' } },
      { type: 'text', left: '62%', top: '48%', style: { text: '单车', fontSize: 14, fill: '#666' } },
    ],
  }
  statusChart.setOption(option)
}

const handleResize = () => {
  feeChart?.resize()
  statusChart?.resize()
}

onMounted(() => {
  loadDashboard()
  loadWarning()
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  // 移除非匿名监听并销毁图表实例，否则反复进出看板会累积监听与内存
  window.removeEventListener('resize', handleResize)
  feeChart?.dispose()
  statusChart?.dispose()
  feeChart = null
  statusChart = null
})
</script>

<style scoped>
.card-title {
  font-weight: 600;
}

.chart-box {
  height: 320px;
}

.stat-cards {
  margin-bottom: 4px;
}

.stat-card {
  border-radius: 8px;
  overflow: hidden;
}

.stat-card :deep(.el-card__body) {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 20px;
}

.card-icon {
  width: 56px;
  height: 56px;
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 28px;
  color: #fff;
  flex-shrink: 0;
}

.card-blue .card-icon {
  background: linear-gradient(135deg, var(--el-color-primary), var(--el-color-primary-light-3));
}

.card-green .card-icon {
  background: linear-gradient(135deg, var(--el-color-success), var(--el-color-success-light-3));
}

.card-orange .card-icon {
  background: linear-gradient(135deg, var(--el-color-warning), var(--el-color-warning-light-3));
}

.card-red .card-icon {
  background: linear-gradient(135deg, var(--el-color-danger), var(--el-color-danger-light-3));
}

.card-content {
  flex: 1;
  min-width: 0;
}

.card-label {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  margin-bottom: 4px;
}

.card-value {
  font-size: 26px;
  font-weight: 600;
  color: var(--el-text-color-primary);
  margin-bottom: 4px;
}

.card-sub {
  font-size: 12px;
  color: var(--el-text-color-disabled);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.summary-item {
  text-align: center;
  padding: 10px 0;
}

.summary-label {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  margin-bottom: 8px;
}

.summary-value {
  font-size: 24px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.summary-value.paid {
  color: var(--el-color-success);
}

.summary-value.unpaid {
  color: var(--el-color-danger);
}

.warning-more-tip {
  margin-top: 12px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
</style>
