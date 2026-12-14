import { describe, expect, it } from 'vitest'

import { ApiError, getErrorMessage, getFieldErrors } from '@/utils/errors'

describe('后端错误映射', () => {
  it('优先展示业务错误原文', () => {
    const error = new ApiError('', {
      status: 400,
      data: { error: '无法删除项目：合同 1 条、结算 2 条、投入 0 条、项目文件 0 条' },
    })
    expect(getErrorMessage(error)).toContain('合同 1 条')
    expect(getErrorMessage(error)).toContain('项目文件 0 条')
  })

  it('提取字段错误供表单控件展示', () => {
    const error = new ApiError('', {
      status: 400,
      data: { project_id: ['该站点ID已存在'], non_field_errors: ['请检查输入'] },
    })
    expect(getFieldErrors(error)).toEqual({
      project_id: '该站点ID已存在',
      non_field_errors: '请检查输入',
    })
    expect(getErrorMessage(error)).toContain('该站点ID已存在')
  })

  it('登录 401 与停用 403 不显示裸 JSON', () => {
    expect(getErrorMessage(new ApiError('', { status: 401, data: { error: '用户名或密码错误' } }))).toBe('用户名或密码错误')
    expect(getErrorMessage(new ApiError('', { status: 403, data: { error: '账号已停用' } }))).toBe('账号已停用')
  })

  it('为常见状态码和网络错误提供可读提示', () => {
    expect(getErrorMessage(new ApiError('', { status: 405 }))).toBe('该资源不支持此操作')
    expect(getErrorMessage(new ApiError('', { status: 429 }))).toContain('稍后重试')
    expect(getErrorMessage(new ApiError('', { code: 'NETWORK_ERROR' }))).toContain('无法连接服务器')
  })
})
