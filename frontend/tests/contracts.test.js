import { describe, expect, it } from 'vitest'

import { settlementConfirmMessage } from '@/api/contracts'

describe('改站点结算确认（CT-20）', () => {
  it('识别 axios 错误中的结算确认消息', () => {
    const error = {
      response: {
        status: 400,
        data: { error: '该合同下有 3 条结算，改站点会将其一并迁到目标站点' },
      },
    }
    expect(settlementConfirmMessage(error)).toBe('该合同下有 3 条结算，改站点会将其一并迁到目标站点')
  })

  it('识别 ApiError 形状的错误', () => {
    const error = { status: 400, data: { error: '该合同下有 1 条结算，改站点会将其一并迁到目标站点' } }
    expect(settlementConfirmMessage(error)).toContain('该合同下有 1 条结算')
  })

  it('其他业务错误不触发确认', () => {
    expect(
      settlementConfirmMessage({
        response: { status: 400, data: { error: '目标站点 X 下已存在合同编号 Y' } },
      }),
    ).toBe('')
    expect(
      settlementConfirmMessage({ response: { status: 400, data: { contract_code: ['该字段必填'] } } }),
    ).toBe('')
    expect(settlementConfirmMessage(new Error('网络错误'))).toBe('')
    expect(settlementConfirmMessage(null)).toBe('')
  })
})
