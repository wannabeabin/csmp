import { describe, expect, it } from 'vitest'

import {
  buildContractFormData,
  buildContractParams,
  buildContractPayload,
  CONTRACT_ORDERING_FIELDS,
  MONEY_PATTERN,
  normalizeContractOrdering,
} from '@/utils/contract-params'

describe('合同列表参数', () => {
  it('只传白名单内的非空参数', () => {
    expect(
      buildContractParams({
        status: '进行中',
        contract_type: 3,
        project_id: '  HZ-001  ',
        search: ' 框架 ',
        ordering: '-sign_date',
        page: 2,
        page_size: 50,
        contract_code: '不允许作为筛选参数',
        page_size_extra: 1,
        unknown: '',
      }),
    ).toEqual({
      status: '进行中',
      contract_type: 3,
      project_id: 'HZ-001',
      search: '框架',
      ordering: '-sign_date',
      page: 2,
      page_size: 50,
    })
  })

  it('剔除空值；未指定排序时不传 ordering，交给后端默认排序', () => {
    expect(
      buildContractParams({ status: '', contract_type: null, project_id: '  ', search: undefined }),
    ).toEqual({ page: 1, page_size: 20 })
  })

  it('导出复用筛选与排序但不含分页参数', () => {
    expect(
      buildContractParams(
        { status: '已终止', search: '编号', ordering: 'device_count', page: 3, page_size: 100 },
        { paginate: false },
      ),
    ).toEqual({ status: '已终止', search: '编号', ordering: 'device_count' })
  })

  it.each(CONTRACT_ORDERING_FIELDS)('允许排序字段 %s 及倒序', (field) => {
    expect(normalizeContractOrdering(field)).toBe(field)
    expect(normalizeContractOrdering(`-${field}`)).toBe(`-${field}`)
  })

  it('拒绝非法排序和分页', () => {
    expect(() => normalizeContractOrdering('id')).toThrow('非法合同排序字段')
    expect(() => normalizeContractOrdering('-deposit_amount')).toThrow('非法合同排序字段')
    expect(() => buildContractParams({ page: 0 })).toThrow('页码必须是正整数')
    expect(() => buildContractParams({ page_size: 201 })).toThrow('每页条数必须是 1 到 200 的整数')
  })
})

describe('合同金额格式', () => {
  it('接受整数十进制字符串，小数最多两位', () => {
    expect(MONEY_PATTERN.test('0')).toBe(true)
    expect(MONEY_PATTERN.test('0.00')).toBe(true)
    expect(MONEY_PATTERN.test('8000')).toBe(true)
    expect(MONEY_PATTERN.test('8000.5')).toBe(true)
    expect(MONEY_PATTERN.test('1234567890.99')).toBe(true)
  })

  it('拒绝负数、超位与非法字符', () => {
    expect(MONEY_PATTERN.test('-1')).toBe(false)
    expect(MONEY_PATTERN.test('8000.001')).toBe(false)
    expect(MONEY_PATTERN.test('12345678901')).toBe(false)
    expect(MONEY_PATTERN.test('abc')).toBe(false)
    expect(MONEY_PATTERN.test('')).toBe(false)
  })
})

const baseForm = {
  project_id: ' HZ-001 ',
  contract_code: ' HT-2026-001 ',
  contract_name: '  框架合同  ',
  contract_type: 2,
  status: '进行中',
  device_count: 12,
  party_a: '甲方公司',
  party_b: '',
  party_c: null,
  sign_date: '2026-01-01',
  start_date: '',
  end_date: '2099-12-31',
  deposit_amount: ' 8000.00 ',
  remark: '',
}

describe('合同提交载荷', () => {
  it('PUT 全量快照：只含可写字段，空串转 null 表示清空', () => {
    expect(buildContractPayload(baseForm)).toEqual({
      project_id: 'HZ-001',
      contract_code: 'HT-2026-001',
      contract_name: '框架合同',
      contract_type: 2,
      status: '进行中',
      device_count: 12,
      party_a: '甲方公司',
      party_b: null,
      party_c: null,
      sign_date: '2026-01-01',
      start_date: null,
      end_date: '2099-12-31',
      deposit_amount: '8000.00',
      remark: null,
    })
  })

  it('载荷不携带只读字段与附件四件套', () => {
    const payload = buildContractPayload({
      ...baseForm,
      project_name: '派生字段',
      settlement_count: 3,
      file_name: 'a.pdf',
      created_by_name: 'admin',
    })
    expect(payload).not.toHaveProperty('project_name')
    expect(payload).not.toHaveProperty('settlement_count')
    expect(payload).not.toHaveProperty('file_name')
    expect(payload).not.toHaveProperty('created_by_name')
    expect(payload).not.toHaveProperty('confirm')
  })

  it('备注保留换行与连续空格', () => {
    const payload = buildContractPayload({ ...baseForm, remark: '第一行\n  缩进' })
    expect(payload.remark).toBe('第一行\n  缩进')
  })

  it('multipart 新增必带 file 字段，空值字段省略', () => {
    const file = new File(['hello'], '合同.pdf', { type: 'application/pdf' })
    const data = buildContractFormData(baseForm, file)
    expect(data.get('file')).toBe(file)
    expect(data.get('project_id')).toBe('HZ-001')
    expect(data.get('contract_code')).toBe('HT-2026-001')
    expect(data.get('deposit_amount')).toBe('8000.00')
    expect(data.has('party_b')).toBe(false)
    expect(data.has('start_date')).toBe(false)
    expect(data.has('remark')).toBe(false)
  })
})
