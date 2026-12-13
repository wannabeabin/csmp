import { describe, expect, it } from 'vitest'

import {
  approveBlockedReason,
  approveConfirmText,
  buildHandlePayload,
  buildResetListParams,
  buildResetRequestPayload,
  rejectConfirmText,
  resetStatusLabel,
  resetStatusTag,
  RESET_SUCCESS_HINT,
  RESET_SUCCESS_TEXT,
  resetRequestFormDefaults,
  validateResetRequest,
} from '@/utils/password-reset-params'

describe('密码重置申请提交（AC-11 / AC-12）', () => {
  it('成功文案固定为「申请已提交」，不区分账号是否存在', () => {
    expect(RESET_SUCCESS_TEXT).toBe('申请已提交')
    expect(RESET_SUCCESS_HINT).toContain('无论账号是否存在')
  })

  it('用户名去空白；原因为纯空白时省略，落 NULL', () => {
    expect(buildResetRequestPayload({ username: ' lisi ', reason: '   ' })).toEqual({ username: 'lisi' })
    expect(buildResetRequestPayload({ username: 'lisi', reason: '忘记密码\n换手机了' })).toEqual({
      username: 'lisi',
      reason: '忘记密码\n换手机了',
    })
  })

  it('用户名必填，原因最长 500 字', () => {
    expect(validateResetRequest(resetRequestFormDefaults()).username).toBe('请输入用户名')
    expect(validateResetRequest({ username: 'a', reason: '原'.repeat(501) }).reason).toBe(
      '申请原因最长 500 字',
    )
    expect(validateResetRequest({ username: 'a', reason: '原'.repeat(500) })).toEqual({})
  })
})

describe('密码重置申请列表（8.4 / 8.5）', () => {
  it('只传 status 与 search', () => {
    expect(
      buildResetListParams({ status: 'pending', search: ' 张三 ', page: 1, page_size: 20, ordering: 'created_at' }),
    ).toEqual({ status: 'pending', search: '张三', page: 1, page_size: 20 })
  })

  it('空状态不传，默认查全部', () => {
    expect(buildResetListParams({ status: '', search: '' })).toEqual({ page: 1, page_size: 20 })
  })

  it('分页越界报错', () => {
    expect(() => buildResetListParams({ page_size: 0 })).toThrow('每页条数必须是 1 到 200 的整数')
  })
})

describe('处理申请（AC-13 / AC-14）', () => {
  it('action 只能是 approve / reject', () => {
    expect(() => buildHandlePayload('delete')).toThrow('非法处理动作')
    expect(buildHandlePayload('approve', '  已核实 ')).toEqual({
      action: 'approve',
      handle_remark: '已核实',
    })
    expect(buildHandlePayload('reject', '')).toEqual({ action: 'reject' })
  })

  it('已停用账号禁止批准', () => {
    expect(approveBlockedReason({ status: 'pending', is_active: false })).toBe(
      '该账号已停用，请先在用户管理中启用',
    )
    expect(approveBlockedReason({ status: 'approved', is_active: true })).toBe('该申请已处理')
    expect(approveBlockedReason({ status: 'pending', is_active: true })).toBe('')
  })

  it('批准确认文案说明固定初始口令与令牌失效', () => {
    const text = approveConfirmText({ username: 'lisi' })
    expect(text).toContain('lisi')
    expect(text).toContain('123456')
    expect(text).toContain('全部登录令牌立即失效')
    expect(rejectConfirmText({ username: 'lisi' })).toContain('密码保持不变')
  })
})

describe('申请状态展示（5.10）', () => {
  it('四种状态都有中文与标签色', () => {
    expect(resetStatusLabel('pending')).toBe('待处理')
    expect(resetStatusLabel('approved')).toBe('已批准')
    expect(resetStatusLabel('rejected')).toBe('已拒绝')
    expect(resetStatusLabel('cancelled')).toBe('已取消')
    expect(resetStatusTag('pending')).toBe('warning')
    expect(resetStatusTag('approved')).toBe('success')
    expect(resetStatusTag('unknown')).toBe('info')
    expect(resetStatusLabel(null)).toBe('')
  })
})
