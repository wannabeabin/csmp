import { describe, expect, it } from 'vitest'

import {
  actionLabel,
  actionTag,
  buildLogParams,
  formatChangeRows,
  formatChangeValue,
  isMaskedPasswordField,
  logFormDefaults,
  normalizeLogTables,
  recordIdError,
} from '@/utils/operation-log-params'

describe('操作日志筛选参数（8.4 / LG-11 / LG-12）', () => {
  it('只传声明过的筛选参数，时间区间拆成 _from / _to', () => {
    expect(
      buildLogParams({
        ...logFormDefaults(),
        table_name: 'car_contracts',
        action: 'update',
        user: 2,
        search: ' 张 ',
        created_range: ['2026-01-01', '2026-01-31'],
        page: 3,
        page_size: 50,
      }),
    ).toEqual({
      table_name: 'car_contracts',
      action: 'update',
      user: 2,
      search: '张',
      created_at_from: '2026-01-01',
      created_at_to: '2026-01-31',
      ordering: '-created_at',
      page: 3,
      page_size: 50,
    })
  })

  it('只传一端时间也允许（该端无边界）', () => {
    const params = buildLogParams(
      { created_range: ['2026-01-01', null], ordering: '-created_at' },
      { paginate: false },
    )
    expect(params).toEqual({ created_at_from: '2026-01-01', ordering: '-created_at' })
  })

  it('record_id 必须与 table_name 同时出现', () => {
    expect(() => buildLogParams({ record_id: '12' })).toThrow('按记录查历史必须同时选择表名')
    expect(buildLogParams({ table_name: 'car_contracts', record_id: '12' }, { paginate: false })).toMatchObject({
      table_name: 'car_contracts',
      record_id: '12',
    })
  })

  it('record_id 必须是正整数且不超 64 位（LG-12）', () => {
    expect(recordIdError('0', 'car_contracts')).toBe('记录ID 必须是正整数')
    expect(recordIdError('-1', 'car_contracts')).toBe('记录ID 必须是正整数')
    expect(recordIdError('1.5', 'car_contracts')).toBe('记录ID 必须是正整数')
    expect(recordIdError('9223372036854775808', 'car_contracts')).toBe('记录ID 超出 64 位整数范围')
    expect(recordIdError('12', 'car_contracts')).toBe('')
    expect(recordIdError('12', '')).toBe('按记录查历史必须同时选择表名')
    expect(recordIdError('', '')).toBe('')
  })

  it('导出不传分页参数', () => {
    const params = buildLogParams({ action: 'delete' }, { paginate: false })
    expect(params).not.toHaveProperty('page')
    expect(params.page_size).toBeUndefined()
  })
})

describe('日志表名下拉（AP-19 / LG-13）', () => {
  it('正常响应转成统一形状', () => {
    expect(normalizeLogTables({ items: [{ value: 'auth_user', label: '用户' }, { value: 'misc_records' }], truncated: false }))
      .toEqual({ items: [{ value: 'auth_user', label: '用户' }, { value: 'misc_records', label: 'misc_records' }], truncated: false, unavailable: false })
  })

  it('端点缺失（404）时标记 unavailable，由页面退回手填，不硬编码表名', () => {
    expect(normalizeLogTables(null)).toEqual({ items: [], truncated: false, unavailable: true })
    expect(normalizeLogTables({ detail: '不存在' })).toEqual({ items: [], truncated: false, unavailable: true })
  })
})

describe('日志展示（LG-02 / LG-04 / LG-05）', () => {
  it('动作标签与颜色', () => {
    expect(actionLabel('create')).toBe('新建')
    expect(actionLabel('update')).toBe('修改')
    expect(actionLabel('delete')).toBe('删除')
    expect(actionTag('delete')).toBe('danger')
    expect(actionTag('create')).toBe('success')
    expect(actionTag('unknown')).toBe('warning')
  })

  it('create 的 changes 为 null，不产生明细行', () => {
    expect(formatChangeRows(null)).toEqual([])
    expect(formatChangeRows(undefined)).toEqual([])
  })

  it('update 按字段展开 old / new', () => {
    expect(
      formatChangeRows({
        amount: { old: '100.00', new: '200.00' },
        is_paid: { old: false, new: true },
        password: { old: '***', new: '***' },
      }),
    ).toEqual([
      { field: 'amount', old: '100.00', new: '200.00' },
      { field: 'is_paid', old: '否', new: '是' },
      { field: 'password', old: '***', new: '***' },
    ])
  })

  it('delete 展示 before 快照，new 留空', () => {
    expect(formatChangeRows({ before: { status: '进行中', device_count: 6 } })).toEqual([
      { field: 'status', old: '进行中', new: '' },
      { field: 'device_count', old: '6', new: '' },
    ])
  })

  it('布尔与空值转可读文本', () => {
    expect(formatChangeValue(true)).toBe('是')
    expect(formatChangeValue(false)).toBe('否')
    expect(formatChangeValue(null)).toBe('')
    expect(formatChangeValue({ a: 1 })).toBe('{"a":1}')
    expect(isMaskedPasswordField('password')).toBe(true)
    expect(isMaskedPasswordField('amount')).toBe(false)
  })
})
