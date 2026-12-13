import { describe, expect, it } from 'vitest'

import { routeAccessDecision, SUPERUSER_ONLY_MESSAGE } from '@/utils/access'

const session = (overrides = {}) => ({
  name: 'car-projects',
  isAuthenticated: true,
  isSuperuser: false,
  mustChangePassword: false,
  ...overrides,
})

describe('路由权限边界（AC-10 / AC-15a / GL-20）', () => {
  it('普通用户访问用户管理、操作日志、密码重置审批被拦', () => {
    for (const name of ['users', 'operation-logs', 'password-reset-manage']) {
      expect(routeAccessDecision({ superuser: true }, session({ name })).type).toBe('forbidden')
    }
  })

  it('超管可进入超管路由', () => {
    expect(
      routeAccessDecision({ superuser: true }, session({ name: 'users', isSuperuser: true })).type,
    ).toBe('allow')
  })

  it('普通业务页对两种角色都开放', () => {
    expect(routeAccessDecision({}, session({ name: 'warnings' })).type).toBe('allow')
    expect(
      routeAccessDecision({}, session({ name: 'warnings', isSuperuser: true })).type,
    ).toBe('allow')
  })

  it('未登录访问业务页跳登录，登录页本身放行', () => {
    expect(routeAccessDecision({}, session({ name: 'car-projects', isAuthenticated: false })).type).toBe(
      'login',
    )
    expect(routeAccessDecision({}, session({ name: 'login', isAuthenticated: false })).type).toBe(
      'allow',
    )
  })

  it('忘记密码页公开，不需要登录', () => {
    expect(
      routeAccessDecision({ public: true }, session({ name: 'password-reset-request', isAuthenticated: false }))
        .type,
    ).toBe('allow')
  })

  it('待改密账号只能去改密页', () => {
    expect(
      routeAccessDecision({ superuser: true }, session({ name: 'users', isSuperuser: true, mustChangePassword: true }))
        .type,
    ).toBe('change-password')
    expect(
      routeAccessDecision({}, session({ name: 'change-password', mustChangePassword: true })).type,
    ).toBe('allow')
    expect(routeAccessDecision({}, session({ name: 'login' })).type).toBe('home')
  })

  it('提示文案固定', () => {
    expect(SUPERUSER_ONLY_MESSAGE).toBe('该页面仅超级管理员可访问')
  })
})
