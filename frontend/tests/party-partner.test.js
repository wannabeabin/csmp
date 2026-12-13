import { describe, expect, it } from 'vitest'

import { applyPartnerToParty, partyFormDefaults } from '@/utils/party-fields'

describe('往来单位带入收付方（BP-07 / BP-08）', () => {
  it('选一条单位，把名称、开户行、账号带入对应三列', () => {
    const form = partyFormDefaults()
    applyPartnerToParty(form, 'payee', {
      id: 3,
      name: '杭州某某科技有限公司',
      bank_name: '工商银行杭州分行',
      bank_account: '6222000000000001',
    })
    expect(form.payee_name).toBe('杭州某某科技有限公司')
    expect(form.payee_bank_name).toBe('工商银行杭州分行')
    expect(form.payee_bank_account).toBe('6222000000000001')
    // 只影响收款方，付款方保持空
    expect(form.payer_name).toBe('')
    expect(form.payer_bank_account).toBe('')
  })

  it('单位没填开户行与账号时带入空串，三列仍是可编辑纯文本', () => {
    const form = partyFormDefaults()
    applyPartnerToParty(form, 'payer', { id: 4, name: '只有名称的单位' })
    expect(form.payer_name).toBe('只有名称的单位')
    expect(form.payer_bank_name).toBe('')
    expect(form.payer_bank_account).toBe('')
  })

  it('未选择单位时不改动表单（清空下拉不抹掉手填内容）', () => {
    const form = { ...partyFormDefaults(), payee_name: '手填单位' }
    applyPartnerToParty(form, 'payee', null)
    expect(form.payee_name).toBe('手填单位')
  })
})
