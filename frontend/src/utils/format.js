export function formatDateTime(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)

  const parts = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).formatToParts(date)
  const values = Object.fromEntries(parts.map((part) => [part.type, part.value]))
  return `${values.year}-${values.month}-${values.day} ${values.hour}:${values.minute}:${values.second}`
}

export function truncateRemark(value, limit = 50) {
  if (!value) return ''
  const characters = Array.from(value)
  return characters.length > limit ? `${characters.slice(0, limit).join('')}…` : value
}

export function hasLongRemark(value, limit = 50) {
  return Boolean(value) && Array.from(value).length > limit
}

export function formatFileSize(value) {
  if (value === null || value === undefined || value === '') return ''
  const size = Number(value)
  if (!Number.isFinite(size) || size < 0) return ''
  if (size < 1024) return `${size} B`
  const units = ['KB', 'MB', 'GB']
  let current = size
  let unit = 'B'
  for (const next of units) {
    if (current < 1024) break
    current /= 1024
    unit = next
  }
  return `${current.toFixed(current >= 100 ? 0 : 1)} ${unit}`
}
