// 到期预警（原文 12 章 WN-01 ~ WN-05、8.5）
// 「今天」由后端用本地日期计算，前端只展示 remaining_days，不自己算天数差。
export const DEFAULT_WARNING_DAYS = 60
export const MAX_WARNING_DAYS = 3650
export const WARNING_DAYS_PRESETS = [7, 30, 60, 90, 180, 365]

// WN-01：days 必须是 0 ~ 3650 的整数，非整数、负数、超限一律 400（前端先提示）。
export function validateWarningDays(value) {
  const text = String(value ?? '').trim()
  if (text === '') return '请输入预警天数'
  if (!/^\d+$/.test(text)) return '预警天数必须是 0 到 3650 之间的整数'
  const days = Number(text)
  if (days < 0 || days > MAX_WARNING_DAYS) return `预警天数必须在 0 到 ${MAX_WARNING_DAYS} 之间`
  return ''
}

export function buildWarningParams({ days = DEFAULT_WARNING_DAYS, page = 1, page_size = 20 } = {}) {
  const message = validateWarningDays(days)
  if (message) throw new Error(message)
  if (!Number.isInteger(page) || page < 1) throw new Error('页码必须是正整数')
  if (!Number.isInteger(page_size) || page_size < 1 || page_size > 200) {
    throw new Error('每页条数必须是 1 到 200 的整数')
  }
  return { days: Number(days), page, page_size }
}

// WN-05：负数是「已过期」，界面显示「已过期 N 天」，不得显示负数或「剩余 -N 天」。
export function remainingDaysText(days) {
  if (days === null || days === undefined || days === '') return ''
  const value = Number(days)
  if (!Number.isFinite(value)) return ''
  if (value < 0) return `已过期 ${Math.abs(value)} 天`
  if (value === 0) return '今天到期'
  return `剩余 ${value} 天`
}

// 负数（状态没闭环）最该处理，用危险色；3 天内用警告色；其余普通。
export function remainingDaysTagType(days) {
  const value = Number(days)
  if (!Number.isFinite(value)) return 'info'
  if (value < 0) return 'danger'
  if (value <= 3) return 'warning'
  return 'info'
}

export function isExpired(days) {
  const value = Number(days)
  return Number.isFinite(value) && value < 0
}

// WN-01：总数按「合同-站点副本行」计，一份合同覆盖三个站点就是三行。
export function warningSummary(data) {
  return {
    warning_days: data?.warning_days ?? DEFAULT_WARNING_DAYS,
    total_count: data?.total_count ?? 0,
    car_count: data?.car_count ?? 0,
    bike_count: data?.bike_count ?? 0,
  }
}
