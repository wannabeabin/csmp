import { describe, expect, it } from 'vitest'

import {
  buildProjectParams,
  DEFAULT_PROJECT_ORDERING,
  normalizeProjectOrdering,
  PROJECT_ORDERING_FIELDS,
} from '@/utils/project-params'

describe('项目列表参数', () => {
  it('只传白名单内的非空参数', () => {
    expect(
      buildProjectParams({
        status: '运营中',
        city: '杭州市',
        cooperation_mode: '未设置',
        search: '  站点  ',
        ordering: '-project_name',
        page: 2,
        page_size: 50,
        project_id: '禁止传递',
        is_active: true,
        unknown: '',
      }),
    ).toEqual({
      status: '运营中',
      city: '杭州市',
      cooperation_mode: '未设置',
      search: '站点',
      ordering: '-project_name',
      page: 2,
      page_size: 50,
    })
  })

  it('剔除空串、null、undefined 和纯空白', () => {
    expect(
      buildProjectParams({ status: '', city: null, cooperation_mode: undefined, search: '   ' }),
    ).toEqual({ ordering: DEFAULT_PROJECT_ORDERING, page: 1, page_size: 20 })
  })

  it('导出复用筛选与排序但不含分页参数', () => {
    expect(
      buildProjectParams(
        { status: '已撤场', city: '杭州市', page: 3, page_size: 100 },
        { paginate: false },
      ),
    ).toEqual({ status: '已撤场', city: '杭州市', ordering: '-created_at' })
  })

  it.each(PROJECT_ORDERING_FIELDS)('允许排序字段 %s 及倒序', (field) => {
    expect(normalizeProjectOrdering(field)).toBe(field)
    expect(normalizeProjectOrdering(`-${field}`)).toBe(`-${field}`)
  })

  it('拒绝非法排序和分页', () => {
    expect(() => normalizeProjectOrdering('id')).toThrow('非法项目排序字段')
    expect(() => normalizeProjectOrdering('-owner')).toThrow('非法项目排序字段')
    expect(() => buildProjectParams({ page: 0 })).toThrow('页码必须是正整数')
    expect(() => buildProjectParams({ page_size: 201 })).toThrow('每页条数必须是 1 到 200 的整数')
  })
})
