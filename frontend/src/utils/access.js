// 路由访问判定（AC-10、AC-15a、GL-20）
// 只决定「去哪」，不负责取用户信息；抽成纯函数便于测试权限边界。
// 结论只是体验层，后端仍是最终裁决（普通账号直接请求管理端点仍是 403）。
export const SUPERUSER_ONLY_MESSAGE = '该页面仅超级管理员可访问'

/**
 * @param {{ public?: boolean, superuser?: boolean }} meta 目标路由元信息
 * @param {{ name?: string, isAuthenticated: boolean, isSuperuser: boolean, mustChangePassword: boolean }} session
 * @returns {{ type: 'allow' | 'login' | 'change-password' | 'forbidden' | 'home' }}
 */
export function routeAccessDecision(meta = {}, session = {}) {
  const { name } = session
  const isAuthenticated = Boolean(session.isAuthenticated)
  const isSuperuser = Boolean(session.isSuperuser)
  const mustChangePassword = Boolean(session.mustChangePassword)

  // 忘记密码页对未登录开放（AC-11），已登录也允许进入。
  if (meta.public) return { type: 'allow' }
  if (name === 'login' && !isAuthenticated) return { type: 'allow' }
  if (!isAuthenticated) return { type: 'login' }

  // AC-15a：待改密账号只能访问改密页；登录页也先去改密。
  if (mustChangePassword && name !== 'change-password') return { type: 'change-password' }
  if (name === 'login') return { type: 'home' }

  // AC-10：用户管理、操作日志、密码重置审批仅超管。
  if (meta.superuser && !isSuperuser) return { type: 'forbidden' }
  return { type: 'allow' }
}
