import { describe, expect, it } from 'vitest'

import {
  buildProjectFileParams,
  buildProjectFilePayload,
  normalizeProjectFileOrdering,
  projectFileDateError,
  projectFileFormDefaults,
  PROJECT_FILE_ORDERING_FIELDS,
  validateProjectFileForm,
} from '@/utils/project-file-params'

describe('项目文件列表参数（AP-17 / AP-18）', () => {
  it('只传白名单内的非空参数', () => {
    expect(
      buildProjectFileParams({
        file_type: 12,
        project_id: '  HZ-001  ',
        search: '  产权证  ',
        ordering: '-file_date',
        page: 2,
        page_size: 50,
        file_date_from: '2026-01-01',
        unknown: '',
      }),
    ).toEqual({
      file_type: 12,
      project_id: 'HZ-001',
      search: '产权证',
      ordering: '-file_date',
      page: 2,
      page_size: 50,
    })
  })

  it('剔除空值；未指定排序时不传 ordering，交给后端默认排序', () => {
    expect(
      buildProjectFileParams({ file_type: null, project_id: '', search: '   ' }),
    ).toEqual({ page: 1, page_size: 20 })
  })

  it('导出不分页（EX-01）', () => {
    expect(
      buildProjectFileParams({ project_id: 'HZ-001', ordering: 'valid_until' }, { paginate: false }),
    ).toEqual({ project_id: 'HZ-001', ordering: 'valid_until' })
  })

  it('非法排序字段直接报错，不静默放行', () => {
    expect(() => normalizeProjectFileOrdering('-title')).toThrow('非法项目文件排序字段')
    expect(() => normalizeProjectFileOrdering('file_no')).toThrow()
    for (const field of PROJECT_FILE_ORDERING_FIELDS) {
      expect(normalizeProjectFileOrdering(`-${field}`)).toBe(`-${field}`)
    }
  })

  it('页码与每页条数越界报错', () => {
    expect(() => buildProjectFileParams({ page: 0 })).toThrow('页码必须是正整数')
    expect(() => buildProjectFileParams({ page_size: 201 })).toThrow('每页条数必须是 1 到 200 的整数')
  })
})

describe('项目文件表单（5.5 / PF-06 ~ PF-09）', () => {
  it('PUT 快照包含全部 10 个可写字段，可空字段以 null 清空', () => {
    const payload = buildProjectFilePayload({
      ...projectFileFormDefaults(),
      project_id: '  HZ-001 ',
      file_type: 3,
      title: '  产权证  ',
    })
    expect(Object.keys(payload).sort()).toEqual(
      [
        'file_type',
        'file_date',
        'file_no',
        'party_a',
        'party_b',
        'party_c',
        'project_id',
        'remark',
        'title',
        'valid_until',
      ].sort(),
    )
    expect(payload).toMatchObject({
      project_id: 'HZ-001',
      file_type: 3,
      title: '产权证',
      file_no: null,
      party_a: null,
      party_b: null,
      party_c: null,
      file_date: null,
      valid_until: null,
      remark: null,
    })
    expect(payload).not.toHaveProperty('file_name')
    expect(payload).not.toHaveProperty('project_name')
  })

  it('备注保留换行，只把纯空白落成 null', () => {
    expect(buildProjectFilePayload({ remark: '第一行\n第二行' }).remark).toBe('第一行\n第二行')
    expect(buildProjectFilePayload({ remark: '   ' }).remark).toBeNull()
  })

  it('有效期至不得早于签署日期（PF-08）', () => {
    expect(projectFileDateError({ file_date: '2026-03-01', valid_until: '2026-02-28' })).toBe(
      '有效期至不得早于签署/出具日期',
    )
    expect(projectFileDateError({ file_date: '2026-03-01', valid_until: '2026-03-01' })).toBe('')
    expect(projectFileDateError({ file_date: null, valid_until: '2026-03-01' })).toBe('')
    expect(validateProjectFileForm({ file_date: '2026-03-02', valid_until: '2026-03-01' }).valid_until).toBe(
      '有效期至不得早于签署/出具日期',
    )
  })

  it('必填项缺失给出字段级错误', () => {
    expect(validateProjectFileForm(projectFileFormDefaults())).toEqual({
      project_id: '请选择所属小区',
      file_type: '请选择文件性质',
      title: '请输入文件名称',
    })
    expect(validateProjectFileForm({ project_id: 'HZ-001', file_type: 1, title: '   ' }).title).toBe(
      '请输入文件名称',
    )
  })
})
