import { describe, expect, it } from 'vitest'

import {
  buildCreateUserPayload,
  buildUpdateUserPayload,
  buildUserParams,
  canDisableUser,
  userFormDefaults,
  userRoleText,
  validateUserForm,
} from '@/utils/user-params'

describe('用户列表参数（8.4 / AP-18）', () => {
  it('只传 is_active 与 search，不送后端未声明的排序参数', () => {
    expect(
      buildUserParams({ search: ' 张 ', is_active: 'true', page: 2, page_size: 50, ordering: 'username' }),
    ).toEqual({ search: '张', is_active: 'true', page: 2, page_size: 50 })
  })

  it('空值不传，只用默认分页', () => {
    expect(buildUserParams({ search: '', is_active: '' })).toEqual({ page: 1, page_size: 20 })
  })

  it('分页参数越界直接报错，不静默回落到默认值', () => {
    expect(() => buildUserParams({ page: 0 })).toThrow('页码必须是正整数')
    expect(() => buildUserParams({ page_size: 201 })).toThrow('每页条数必须是 1 到 200 的整数')
  })
})

describe('新建用户请求体（AC-07）', () => {
  it('用户名去首尾空白，可空文本落 null，密码原样提交', () => {
    const payload = buildCreateUserPayload({
      ...userFormDefaults(),
      username: '  zhangsan ',
      password: ' 123456 ',
      real_name: '   ',
      email: ' zhang@example.com ',
      phone: '',
      department: ' 运营部 ',
      is_active: false,
    })
    expect(payload).toEqual({
      username: 'zhangsan',
      password: ' 123456 ',
      real_name: null,
      email: 'zhang@example.com',
      phone: null,
      department: '运营部',
      is_active: false,
    })
  })

  it('不得提交 is_superuser（出现即 400）', () => {
    const payload = buildCreateUserPayload({ ...userFormDefaults(), username: 'a', password: 'b' })
    expect(Object.keys(payload)).not.toContain('is_superuser')
  })
})

describe('编辑用户请求体（AC-08 / AP-07b）', () => {
  it('PUT 固定包含五个可写字段，不含 username 与只读字段', () => {
    const payload = buildUpdateUserPayload({
      username: 'zhangsan',
      password: '',
      real_name: '张三',
      email: 'zhang@example.com',
      phone: '13800000000',
      department: '运营部',
      is_active: true,
    })
    expect(payload).toEqual({
      real_name: '张三',
      email: 'zhang@example.com',
      phone: '13800000000',
      department: '运营部',
      is_active: true,
    })
    expect(payload).not.toHaveProperty('password')
    expect(payload).not.toHaveProperty('username')
    expect(payload).not.toHaveProperty('is_superuser')
  })

  it('填写密码才提交 password（不传即不改）', () => {
    expect(buildUpdateUserPayload({ real_name: null, email: '', password: 'newpass' })).toHaveProperty(
      'password',
      'newpass',
    )
  })
})

describe('用户表单校验（5.10 长度与必填）', () => {
  it('新建必填用户名与初始密码', () => {
    expect(validateUserForm(userFormDefaults()).username).toBe('请输入用户名')
    expect(validateUserForm(userFormDefaults()).password).toBe('请输入初始密码')
  })

  it('编辑不要求密码；用户名不参与校验', () => {
    const errors = validateUserForm(
      { ...userFormDefaults(), real_name: '张三', email: '' },
      { creating: false },
    )
    expect(errors).toEqual({})
  })

  it('长度与邮箱格式按 5.10 提示', () => {
    const errors = validateUserForm({
      ...userFormDefaults(),
      username: 'a',
      password: 'b',
      real_name: '名'.repeat(51),
      phone: '1'.repeat(21),
      department: '部'.repeat(51),
      email: 'not-an-email',
    })
    expect(errors.real_name).toBe('真实姓名最长 50 字')
    expect(errors.phone).toBe('手机号最长 20 字')
    expect(errors.department).toBe('部门最长 50 字')
    expect(errors.email).toBe('邮箱格式不正确')
  })
})

describe('停用与角色展示（AC-08 / AC-09）', () => {
  it('不能停用自己，也不能重复停用', () => {
    expect(canDisableUser({ id: 1, is_active: true }, 1)).toBe(false)
    expect(canDisableUser({ id: 2, is_active: true }, 1)).toBe(true)
    expect(canDisableUser({ id: 2, is_active: false }, 1)).toBe(false)
    expect(canDisableUser(null, 1)).toBe(false)
  })

  it('角色只有两种', () => {
    expect(userRoleText(true)).toBe('超级管理员')
    expect(userRoleText(false)).toBe('普通用户')
  })
})
