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
