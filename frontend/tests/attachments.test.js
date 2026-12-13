import { describe, expect, it } from 'vitest'

import { ATTACHMENT_MAX_SIZE, validateAttachment } from '@/api/attachments'

function fakeFile(name, size = 1024) {
  return { name, size }
}

describe('附件预校验（FL-01 / FL-02）', () => {
  it('缺文件时报选择提示', () => {
    expect(validateAttachment(null)).toBe('请选择文件')
    expect(validateAttachment(undefined)).toBe('请选择文件')
  })

  it('拒绝无扩展名与白名单外类型', () => {
    expect(validateAttachment(fakeFile('合同'))).toContain('扩展名')
    expect(validateAttachment(fakeFile('.pdf'))).toContain('扩展名')
    expect(validateAttachment(fakeFile('页面.html'))).toContain('不支持的文件类型')
    expect(validateAttachment(fakeFile('脚本.js'))).toContain('不支持的文件类型')
    expect(validateAttachment(fakeFile('程序.exe'))).toContain('不支持的文件类型')
  })

  it('白名单内类型不区分大小写', () => {
    expect(validateAttachment(fakeFile('合同.pdf'))).toBe('')
    expect(validateAttachment(fakeFile('扫描件.PDF'))).toBe('')
    expect(validateAttachment(fakeFile('图纸.DWG'))).toBe('')
    expect(validateAttachment(fakeFile('照片.webp'))).toBe('')
  })

  it('66MB 恰好允许，超过拒绝并给出当前大小', () => {
    expect(validateAttachment(fakeFile('大文件.zip', ATTACHMENT_MAX_SIZE))).toBe('')
    expect(validateAttachment(fakeFile('大文件.zip', ATTACHMENT_MAX_SIZE + 1))).toContain('超过 66MB 上限')
  })
})
