import { describe, expect, it } from 'vitest'

import { hasLongRemark, truncateRemark } from '@/utils/format'

describe('备注展示', () => {
  it('50 字以内保留原文', () => {
    const value = '第一行\n  连续空格'
    expect(truncateRemark(value)).toBe(value)
    expect(hasLongRemark(value)).toBe(false)
  })

  it('超过 50 字才截断并添加省略号', () => {
    const value = '项'.repeat(51)
    expect(truncateRemark(value)).toBe(`${'项'.repeat(50)}…`)
    expect(hasLongRemark(value)).toBe(true)
  })

  it('空值不使用占位符', () => {
    expect(truncateRemark(null)).toBe('')
    expect(truncateRemark('')).toBe('')
  })
})
