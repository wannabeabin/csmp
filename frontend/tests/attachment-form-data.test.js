import { describe, expect, it } from 'vitest'

import {
  ATTACHMENT_REQUIRED_MESSAGE,
  buildAttachmentFormData,
  validateAttachment,
} from '@/api/attachments'

function fakeFile(name, size = 1024) {
  return new File(['demo'], name, { size, type: 'application/pdf' })
}

describe('附件必填（PF-09 / MS-06 / CS-15a）', () => {
  it('缺文件给出「附件必填」', () => {
    expect(ATTACHMENT_REQUIRED_MESSAGE).toBe('附件必填')
    expect(validateAttachment(null)).not.toBe('')
  })

  it('新增 multipart 带 file，字段名固定为 file', () => {
    const file = fakeFile('产权证.pdf')
    const data = buildAttachmentFormData({ project_id: 'HZ-001', title: '产权证' }, file)
    expect(data).toBeInstanceOf(FormData)
    expect(data.get('project_id')).toBe('HZ-001')
    expect(data.get('title')).toBe('产权证')
    expect(data.get('file')).toBe(file)
  })

  it('可空字段为空时省略，由后端走缺省或 NULL', () => {
    const data = buildAttachmentFormData(
      { file_type: 3, file_no: null, party_a: '', party_b: undefined, title: '检测报告' },
      fakeFile('报告.pdf'),
    )
    expect(data.has('file_no')).toBe(false)
    expect(data.has('party_a')).toBe(false)
    expect(data.has('party_b')).toBe(false)
    expect(data.get('file_type')).toBe('3')
  })
})
