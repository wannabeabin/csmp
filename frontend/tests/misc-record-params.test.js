import { describe, expect, it } from 'vitest'

import {
  buildMiscRecordParams,
  buildMiscRecordPayload,
  miscRecordDateError,
  miscRecordFormDefaults,
  normalizeMiscRecordOrdering,
  MISC_RECORD_ORDERING_FIELDS,
  validateMiscRecordForm,
} from '@/utils/misc-record-params'

describe('杂项备查列表参数（AP-17 / AP-18）', () => {
  it('只有 record_type 与 search，不传项目参数（MS-01）', () => {
    expect(
      buildMiscRecordParams({
        record_type: 7,
        search: '  框架合同 ',
        project_id: 'HZ-001',
        ordering: '-sign_date',
        page: 3,
        page_size: 10,
      }),
    ).toEqual({
      record_type: 7,
      search: '框架合同',
      ordering: '-sign_date',
      page: 3,
      page_size: 10,
    })
  })

  it('剔除空值；导出不分页', () => {
    expect(buildMiscRecordParams({ record_type: null, search: '' })).toEqual({ page: 1, page_size: 20 })
    expect(buildMiscRecordParams({ record_type: 7 }, { paginate: false })).toEqual({ record_type: 7 })
  })

  it('非法排序字段报错', () => {
    expect(() => normalizeMiscRecordOrdering('-title')).toThrow('非法杂项备查排序字段')
    for (const field of MISC_RECORD_ORDERING_FIELDS) {
      expect(normalizeMiscRecordOrdering(field)).toBe(field)
    }
  })
})

describe('杂项备查表单（5.6 / MS-02 ~ MS-06）', () => {
  it('PUT 快照包含全部 9 个可写字段，可空字段以 null 清空', () => {
    const payload = buildMiscRecordPayload({
      ...miscRecordFormDefaults(),
      record_type: 2,
      title: ' 总部框架合同 ',
    })
    expect(Object.keys(payload).sort()).toEqual(
      [
        'party_a',
        'party_b',
        'party_c',
        'record_no',
        'record_type',
        'remark',
        'sign_date',
        'title',
        'valid_until',
      ].sort(),
    )
    expect(payload).toMatchObject({
      record_type: 2,
      title: '总部框架合同',
      record_no: null,
      sign_date: null,
      valid_until: null,
      remark: null,
    })
    expect(payload).not.toHaveProperty('project_id')
    expect(payload).not.toHaveProperty('file_name')
  })

  it('有效期至不得早于签署日期（MS-04）', () => {
    expect(miscRecordDateError({ sign_date: '2026-05-01', valid_until: '2026-04-30' })).toBe(
      '有效期至不得早于签署日期',
    )
    expect(miscRecordDateError({ sign_date: '2026-05-01', valid_until: null })).toBe('')
    expect(validateMiscRecordForm({ sign_date: '2026-05-02', valid_until: '2026-05-01' }).valid_until).toBe(
      '有效期至不得早于签署日期',
    )
  })

  it('必填项缺失给出字段级错误', () => {
    expect(validateMiscRecordForm(miscRecordFormDefaults())).toEqual({
      record_type: '请选择类型',
      title: '请输入标题',
    })
  })
})
