import { describe, expect, it } from 'vitest'

import { formatFileSize, hasLongRemark, truncateRemark } from '@/utils/format'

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

describe('文件大小展示', () => {
  it('字节、KB、MB 分档展示', () => {
    expect(formatFileSize(0)).toBe('0 B')
    expect(formatFileSize(512)).toBe('512 B')
    expect(formatFileSize(2048)).toBe('2.0 KB')
    expect(formatFileSize(66 * 1024 * 1024)).toBe('66.0 MB')
  })

  it('非法输入返回空串', () => {
    expect(formatFileSize(null)).toBe('')
    expect(formatFileSize('abc')).toBe('')
    expect(formatFileSize(-1)).toBe('')
  })
})
