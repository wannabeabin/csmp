import { describe, expect, it } from 'vitest'

import {
  BUSINESS_TYPE_SCOPES,
  buildBusinessTypeParams,
  buildBusinessTypePayload,
  businessTypeFormDefaults,
  DEPOSIT_WARNING,
  isDepositBusinessType,
  normalizeBusinessTypeOrdering,
  parseTypeReferenceError,
  scopeLabel,
  validateBusinessTypeForm,
} from '@/utils/business-type-params'

describe('类型字典列表参数（AP-17 / AP-18）', () => {
  it('只传 scope、is_active 与 search', () => {
    expect(
      buildBusinessTypeParams({
        scope: 'project_file',
        is_active: 'true',
        search: ' 结算 ',
        ordering: 'sort_order',
        page: 2,
        page_size: 100,
        used_count: 3,
      }),
    ).toEqual({
      scope: 'project_file',
      is_active: 'true',
      search: '结算',
      ordering: 'sort_order',
      page: 2,
      page_size: 100,
    })
  })

  it('剔除空值；未传 ordering 交给后端默认排序（BT-05）', () => {
    expect(buildBusinessTypeParams({ scope: '', is_active: '' })).toEqual({ page: 1, page_size: 20 })
  })

  it('非法排序字段报错', () => {
    expect(() => normalizeBusinessTypeOrdering('name')).toThrow('非法类型字典排序字段')
    expect(normalizeBusinessTypeOrdering('-created_at')).toBe('-created_at')
  })
})

describe('类型字典作用范围（BT-03）', () => {
  it('五个 scope 的标签固定', () => {
    expect(BUSINESS_TYPE_SCOPES.map((item) => item.value)).toEqual([
      'settlement',
      'investment',
      'project_file',
      'misc',
      'contract',
    ])
    expect(scopeLabel('project_file')).toBe('项目文件')
    expect(scopeLabel('misc')).toBe('杂项备查')
    expect(scopeLabel('unknown')).toBe('unknown')
    expect(scopeLabel(null)).toBe('')
  })
})

describe('类型字典表单（5.8 / BT-01 ~ BT-03）', () => {
  it('PUT 快照包含 5 个可写字段，scope 原样提交，不带 used_count', () => {
    const payload = buildBusinessTypePayload({
      ...businessTypeFormDefaults(),
      name: ' 电费 ',
      scope: 'settlement',
      sort_order: 3,
    })
    expect(payload).toEqual({
      name: '电费',
      scope: 'settlement',
      sort_order: 3,
      is_active: true,
      remark: null,
    })
  })

  it('名称必填且不超过 30 字', () => {
    expect(validateBusinessTypeForm({ ...businessTypeFormDefaults(), name: '  ' }).name).toBe(
      '请输入类型名称',
    )
    expect(validateBusinessTypeForm({ ...businessTypeFormDefaults(), name: '押'.repeat(31) }).name).toBe(
      '名称最长 30 字',
    )
    expect(validateBusinessTypeForm({ ...businessTypeFormDefaults(), name: '押'.repeat(30) })).toEqual({})
  })

  it('非法 scope 拦住；排序必须是整数', () => {
    expect(validateBusinessTypeForm({ name: '电费', scope: 'bad' }).scope).toBe('请选择适用范围')
    expect(validateBusinessTypeForm({ name: '电费', scope: 'misc', sort_order: 1.5 }).sort_order).toBe(
      '排序必须是整数',
    )
  })
})

describe('押金类型识别与删除被拒（BT-06 / BT-08）', () => {
  it('只有结算范围且名称精确等于押金才算押金类型', () => {
    expect(isDepositBusinessType({ name: '押金', scope: 'settlement' })).toBe(true)
    expect(isDepositBusinessType({ name: ' 押金 ', scope: 'settlement' })).toBe(true)
    expect(isDepositBusinessType({ name: '押金', scope: 'misc' })).toBe(false)
    expect(isDepositBusinessType({ name: '押金费', scope: 'settlement' })).toBe(false)
    expect(isDepositBusinessType(null)).toBe(false)
  })

  it('解析引用合计与分布', () => {
    const parsed = parseTypeReferenceError(
      '该类型已被 5 条记录使用，请改为停用；汽车结算 2 条、汽车合同 3 条',
    )
    expect(parsed.total).toBe(5)
    expect(parsed.items).toEqual([
      { label: '汽车结算', count: 2 },
      { label: '汽车合同', count: 3 },
    ])
    expect(parsed.message).toContain('请改为停用')
  })

  it('解析不出来时原样保留消息，分布为空', () => {
    expect(parseTypeReferenceError('该类型刚被其他记录使用，请改为停用')).toEqual({
      total: 0,
      items: [],
      message: '该类型刚被其他记录使用，请改为停用',
    })
    expect(parseTypeReferenceError(undefined).total).toBe(0)
  })

  it('押金改名提示文案固定', () => {
    expect(DEPOSIT_WARNING).toBe('押金相关结算规则将失效')
  })
})
