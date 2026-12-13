// 空值、金额文本的统一处理：结算与投入共用，避免两个模块各写一份。
// 金额永远是字符串（AP-10、GL-08），这里不做任何 Number 转换与浮点运算。

export function hasValue(value) {
  return value !== '' && value !== undefined && value !== null
}

// AP-11：可空字段传 null 或空串表示清空；不做 trim 时保留原文（备注要保留换行）。
export function blankToNull(value, { trim = true } = {}) {
  if (value === undefined || value === null) return null
  const text = trim ? String(value).trim() : String(value)
  return text === '' ? null : text
}

// 备注类自由文本：保留换行与连续空格，但纯空白视为空（GL-11 空串与纯空白都落 NULL）。
export function remarkToNull(value) {
  if (value === undefined || value === null) return null
  const text = String(value)
  return text.trim() === '' ? null : text
}

// AP-10：整数位不超过 10 位、小数位不超过 2 位，非负。
export const MONEY_PATTERN = /^\d{1,10}(\.\d{1,2})?$/

export function isMoneyText(value) {
  return MONEY_PATTERN.test(String(value ?? '').trim())
}

// 判断「金额是否为 0」不经过浮点：去掉符号与小数部分的 0 后只剩空串即为 0。
export function isZeroMoneyText(value) {
  const text = String(value ?? '').trim()
  if (!MONEY_PATTERN.test(text)) return false
  return /^0+(\.0+)?$/.test(text)
}
