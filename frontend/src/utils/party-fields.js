// CS-09：结算与投入的收付方六列 + 付款方式/流水号完全同构。
// 字段名、长度上限只在这里登记一份，两张表单与两份校验规则都从这里取（原文 5.3、5.4）。
export const PARTY_BANK_LIMITS = {
  payee_name: 200,
  payee_bank_name: 200,
  payee_bank_account: 50,
  payer_name: 200,
  payer_bank_name: 200,
  payer_bank_account: 50,
  payment_method: 20,
  payment_reference: 100,
}

export const PARTY_FIELD_LABELS = {
  payee_name: '收款方名称',
  payee_bank_name: '收款方开户行',
  payee_bank_account: '收款方账号',
  payer_name: '付款方名称',
  payer_bank_name: '付款方开户行',
  payer_bank_account: '付款方账号',
  payment_method: '付款方式',
  payment_reference: '付款流水号',
}

// 收付方与付款信息一律是可选纯文本：只校验长度，不校验格式（ST-09 ~ ST-11、IV-08）。
export function partyFieldRules() {
  return Object.fromEntries(
    Object.entries(PARTY_BANK_LIMITS).map(([field, max]) => [
      field,
      [{ max, message: `${PARTY_FIELD_LABELS[field]}最长 ${max} 字`, trigger: 'blur' }],
    ]),
  )
}

// 表单默认值：八列都是可选纯文本，空串即可。
export function partyFormDefaults() {
  return Object.fromEntries(Object.keys(PARTY_BANK_LIMITS).map((field) => [field, '']))
}

// BP-07：从往来单位下拉选一条，把名称/开户行/账号带入对应收付方三列。
// 只是录入辅助——三列仍是可编辑纯文本，停用单位手填名称照常保存（BP-08）。
export function applyPartnerToParty(form, prefix, item) {
  if (!item) return form
  form[`${prefix}_name`] = item.name || ''
  form[`${prefix}_bank_name`] = item.bank_name || ''
  form[`${prefix}_bank_account`] = item.bank_account || ''
  return form
}

// 表单 → 请求体：收付方八列统一「空串落 null」。
export function buildPartyPayload(form) {
  return Object.fromEntries(
    Object.keys(PARTY_BANK_LIMITS).map((field) => {
      const text = String(form[field] ?? '').trim()
      return [field, text === '' ? null : text]
    }),
  )
}
