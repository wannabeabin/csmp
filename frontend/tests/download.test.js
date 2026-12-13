import { describe, expect, it } from 'vitest'

import { parseDownloadFilename } from '@/utils/download'

describe('下载文件名', () => {
  it('优先解析 RFC 5987 UTF-8 文件名', () => {
    const disposition = "attachment; filename=export.xlsx; filename*=UTF-8''%E6%B1%BD%E8%BD%A6%E9%A1%B9%E7%9B%AE%E5%AF%BC%E5%87%BA_20261212.xlsx"
    expect(parseDownloadFilename(disposition)).toBe('汽车项目导出_20261212.xlsx')
  })

  it('支持带引号的普通文件名', () => {
    expect(parseDownloadFilename('attachment; filename="projects.xlsx"')).toBe('projects.xlsx')
  })

  it('响应头缺失时使用回退文件名', () => {
    expect(parseDownloadFilename(null, '项目导出.xlsx')).toBe('项目导出.xlsx')
  })
})
