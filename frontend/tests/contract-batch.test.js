import { describe, expect, it } from 'vitest'

import {
  BATCH_UPDATE_FIELDS,
  buildContractBatchFormData,
  buildContractBatchUpdatePayload,
  buildContractPatchData,
  formatBatchDetail,
  parseBatchError,
} from '@/utils/contract-batch'
import { contractFormDefaults } from '@/utils/contract-rules'

function batchForm(overrides = {}) {
  return { ...contractFormDefaults(), ...overrides }
}

function fieldKeys(data) {
  return [...data.keys()]
}

describe('批量新增请求（CT-24 / CT-28）', () => {
  it('project_ids 以重复字段提交，且不带 project_id', () => {
    const file = new File(['x'], '合同.pdf', { type: 'application/pdf' })
    const data = buildContractBatchFormData(['P001', 'P002', 'P001'], batchForm({ contract_code: 'HT-1' }), file)

    expect(data.getAll('project_ids')).toEqual(['P001', 'P002', 'P001'])
    expect(data.has('project_id')).toBe(false)
    expect(data.get('contract_code')).toBe('HT-1')
    expect(data.get('file')).toBe(file)
  })

  it('附件只出现一次，字段名固定 file', () => {
    const file = new File(['x'], 'a.pdf')
    const data = buildContractBatchFormData(['P001', 'P002'], batchForm(), file)
    expect(data.getAll('file')).toHaveLength(1)
    expect(data.getAll('project_ids')).toHaveLength(2)
  })

  it('可空字段为空时省略，由后端缺省值落库', () => {
    const data = buildContractBatchFormData(['P001'], batchForm({ contract_code: 'HT-1' }), new File(['x'], 'a.pdf'))
    const keys = fieldKeys(data)
    expect(keys).not.toContain('contract_name')
    expect(keys).not.toContain('party_a')
    expect(keys).not.toContain('remark')
    expect(keys).not.toContain('sign_date')
    // 有缺省值的字段照常提交
    expect(data.get('status')).toBe('进行中')
    expect(data.get('device_count')).toBe('0')
    expect(data.get('end_date')).toBe('2099-12-31')
    expect(data.get('deposit_amount')).toBe('0.00')
  })

  it('不修改传入的表单对象', () => {
    const form = batchForm({ contract_code: 'HT-1' })
    buildContractBatchFormData(['P001'], form, new File(['x'], 'a.pdf'))
    expect(form).toEqual({ ...contractFormDefaults(), contract_code: 'HT-1' })
    expect('project_id' in form).toBe(false)
  })
})

describe('批量更新 data（CT-29 / CT-31）', () => {
  it('只提交被勾选的字段', () => {
    const data = buildContractPatchData(
      { contract_code: 'HT-2', contract_name: '新名称', device_count: 8, remark: '  原样  ' },
      ['contract_name'],
    )
    expect(data).toEqual({ contract_name: '新名称' })
  })

  it('data 永远不含 project_id', () => {
    const form = { project_id: 'P001', contract_name: 'A', remark: 'B' }
    const data = buildContractPatchData(form, ['contract_name', 'remark'])
    expect('project_id' in data).toBe(false)
    expect(Object.keys(data).sort()).toEqual(['contract_name', 'remark'])
  })

  it('空白可空文本提交空串表示清空，日期清空传 null', () => {
    const data = buildContractPatchData({ contract_name: '   ', sign_date: null, remark: '' }, [
      'contract_name',
      'sign_date',
      'remark',
    ])
    expect(data.contract_name).toBe('')
    expect(data.sign_date).toBeNull()
    expect(data.remark).toBe('')
  })

  it('备注保留换行与连续空格', () => {
    const remark = '第一行\n  缩进  两空格  '
    const data = buildContractPatchData({ remark }, ['remark'])
    expect(data.remark).toBe(remark)
  })

  it('字段清单不含 project_id，也不含附件与系统字段', () => {
    const keys = BATCH_UPDATE_FIELDS.map((field) => field.key)
    expect(keys).not.toContain('project_id')
    expect(keys).not.toContain('file_name')
    expect(keys).not.toContain('created_by')
    expect(keys).toContain('contract_code')
    expect(keys).toContain('deposit_amount')
  })
})

describe('批量更新信封（CT-30）', () => {
  it('update_all=true 时不带 id', () => {
    const payload = buildContractBatchUpdatePayload({
      contractCode: ' HT-1 ',
      updateAll: true,
      id: 5,
      data: { remark: 'x' },
    })
    expect(payload).toEqual({ contract_code: 'HT-1', update_all: true, data: { remark: 'x' } })
    expect('id' in payload).toBe(false)
  })

  it('update_all=false 且指定 id 时带上 id', () => {
    const payload = buildContractBatchUpdatePayload({
      contractCode: 'HT-1',
      updateAll: false,
      id: 7,
      data: { remark: 'x' },
    })
    expect(payload.update_all).toBe(false)
    expect(payload.id).toBe(7)
  })

  it('未指定 id 时不补默认值，交给后端返回「请提供 id」', () => {
    const payload = buildContractBatchUpdatePayload({
      contractCode: 'HT-1',
      updateAll: false,
      id: null,
      data: { remark: 'x' },
    })
    expect('id' in payload).toBe(false)
    expect(payload.update_all).toBe(false)
  })
})

describe('批量错误展示（CT-25 / CT-32）', () => {
  it('批量新增逐条给 project_id 与明细', () => {
    const error = {
      response: {
        status: 400,
        data: {
          error: '批量新增失败',
          errors: [
            { project_id: 'P001', detail: { contract_code: ['站点 P001 下已存在合同编号 HT-1'] } },
            { project_id: 'P002', detail: { device_count: ['设备数量必须是非负整数'] } },
          ],
        },
      },
    }
    const { message, rows } = parseBatchError(error, '批量新增失败')
    expect(message).toBe('批量新增失败')
    expect(rows).toHaveLength(2)
    expect(rows[0]).toEqual({
      id: null,
      project_id: 'P001',
      details: ['合同编号：站点 P001 下已存在合同编号 HT-1'],
    })
    expect(rows[1].details[0]).toBe('设备数量：设备数量必须是非负整数')
  })

  it('批量更新逐条给 id、project_id 与明细', () => {
    const error = {
      response: {
        status: 400,
        data: {
          error: '批量更新失败',
          errors: [{ id: 12, project_id: 'P003', detail: { end_date: ['结束日期不得早于开始日期'] } }],
        },
      },
    }
    const { rows } = parseBatchError(error)
    expect(rows[0].id).toBe(12)
    expect(rows[0].project_id).toBe('P003')
    expect(rows[0].details).toEqual(['结束日期：结束日期不得早于开始日期'])
  })

  it('参数冲突与 404 用后端消息，不显示裸 JSON', () => {
    const conflict = {
      response: { status: 400, data: { error: 'update_all 为 true 时不能同时提供 id' } },
    }
    expect(parseBatchError(conflict).message).toBe('update_all 为 true 时不能同时提供 id')

    const missingId = { response: { status: 400, data: { id: ['请提供 id'] } } }
    expect(parseBatchError(missingId).message).toBe('请提供 id')

    const notFound = { response: { status: 404, data: { error: '未找到该合同编号的副本' } } }
    expect(parseBatchError(notFound).message).toBe('未找到该合同编号的副本')
    expect(parseBatchError(notFound).rows).toEqual([])
  })

  it('无响应体时给出可读兜底', () => {
    const { message, rows } = parseBatchError({ response: { status: 500, data: null } }, '批量更新失败')
    expect(message).toBe('服务器暂时无法处理请求，请稍后重试')
    expect(rows).toEqual([])
    expect(parseBatchError(null, '批量更新失败').message).toBe('批量更新失败')
  })

  it('明细支持嵌套数组与 error 键', () => {
    expect(formatBatchDetail({ error: ['改站点请用单条编辑'] })).toEqual(['改站点请用单条编辑'])
    expect(formatBatchDetail({ file: ['附件必填'] })).toEqual(['附件：附件必填'])
    expect(formatBatchDetail({ unknown_field: ['x'] })).toEqual(['unknown_field：x'])
    expect(formatBatchDetail(null)).toEqual([])
  })
})
