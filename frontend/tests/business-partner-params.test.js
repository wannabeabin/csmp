import { describe, expect, it } from 'vitest'

import {
  buildBusinessPartnerParams,
  buildBusinessPartnerPayload,
  businessPartnerFormDefaults,
  normalizeBusinessPartnerOrdering,
  validateBusinessPartnerForm,
} from '@/utils/business-partner-params'
import { IS_ACTIVE_OPTIONS } from '@/utils/filter-options'

describe('往来单位列表参数（AP-17 / AP-18）', () => {
  it('只传 is_active 与 search，布尔按 true/false（GL-13）', () => {
    expect(
      buildBusinessPartnerParams({
        is_active: 'false',
        search: '  杭州 ',
        ordering: 'name',
        page: 2,
        page_size: 50,
        credit_code: '91330100',
      }),
    ).toEqual({ is_active: 'false', search: '杭州', ordering: 'name', page: 2, page_size: 50 })
  })

  it('剔除空值；导出不分页', () => {
    expect(buildBusinessPartnerParams({ is_active: '', search: null })).toEqual({ page: 1, page_size: 20 })
    expect(buildBusinessPartnerParams({ is_active: 'true' }, { paginate: false })).toEqual({
      is_active: 'true',
    })
  })

  it('启用/停用选项就是 true/false 两个值', () => {
    expect(IS_ACTIVE_OPTIONS.map((item) => item.value)).toEqual(['true', 'false'])
  })

  it('非法排序字段报错', () => {
    expect(() => normalizeBusinessPartnerOrdering('bank_account')).toThrow('非法往来单位排序字段')
    expect(normalizeBusinessPartnerOrdering('-created_at')).toBe('-created_at')
  })
})

describe('往来单位表单（5.7 / BP-01 ~ BP-05）', () => {
  it('PUT 快照包含全部 9 个可写字段，可空字段以 null 清空', () => {
    const payload = buildBusinessPartnerPayload({
      ...businessPartnerFormDefaults(),
      name: '  杭州某某科技有限公司 ',
    })
    expect(Object.keys(payload).sort()).toEqual(
      [
        'address',
        'bank_account',
        'bank_name',
        'contact_person',
        'credit_code',
        'is_active',
        'name',
        'phone',
        'remark',
      ].sort(),
    )
    expect(payload).toMatchObject({
      name: '杭州某某科技有限公司',
      credit_code: null,
      bank_name: null,
      bank_account: null,
      address: null,
      phone: null,
      contact_person: null,
      remark: null,
      is_active: true,
    })
  })

  it('新增默认启用；停用状态按布尔提交', () => {
    expect(businessPartnerFormDefaults().is_active).toBe(true)
    expect(buildBusinessPartnerPayload({ name: 'A', is_active: false }).is_active).toBe(false)
  })

  it('名称必填，空或纯空白拦住（BP-01）', () => {
    expect(validateBusinessPartnerForm(businessPartnerFormDefaults())).toEqual({
      name: '请输入公司名称',
    })
    expect(validateBusinessPartnerForm({ name: '   ' })).toEqual({ name: '请输入公司名称' })
    expect(validateBusinessPartnerForm({ name: '杭州某某' })).toEqual({})
  })
})
