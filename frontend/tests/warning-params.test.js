import { describe, expect, it } from 'vitest'

import {
  buildWarningParams,
  DEFAULT_WARNING_DAYS,
  isExpired,
  MAX_WARNING_DAYS,
  remainingDaysTagType,
  remainingDaysText,
  validateWarningDays,
  WARNING_DAYS_PRESETS,
  warningSummary,
} from '@/utils/warning-params'

describe('到期预警天数（WN-01 / 8.5）', () => {
  it('默认 60，范围 0 ~ 3650', () => {
    expect(DEFAULT_WARNING_DAYS).toBe(60)
    expect(MAX_WARNING_DAYS).toBe(3650)
    expect(WARNING_DAYS_PRESETS.every((value) => value >= 0 && value <= MAX_WARNING_DAYS)).toBe(true)
  })

  it('0 与 3650 合法，非整数、负数、超限都拒绝', () => {
    expect(validateWarningDays(0)).toBe('')
    expect(validateWarningDays('0')).toBe('')
    expect(validateWarningDays(3650)).toBe('')
    expect(validateWarningDays(3651)).toBe('预警天数必须在 0 到 3650 之间')
    expect(validateWarningDays(-1)).toBe('预警天数必须是 0 到 3650 之间的整数')
    expect(validateWarningDays('1.5')).toBe('预警天数必须是 0 到 3650 之间的整数')
    expect(validateWarningDays('')).toBe('请输入预警天数')
  })

  it('请求参数只带 days / page / page_size', () => {
    expect(buildWarningParams({ days: '30', page: 2, page_size: 50 })).toEqual({
      days: 30,
      page: 2,
      page_size: 50,
    })
    expect(() => buildWarningParams({ days: 5000 })).toThrow('预警天数必须在 0 到 3650 之间')
    expect(() => buildWarningParams({ page: 0 })).toThrow('页码必须是正整数')
  })
})

describe('剩余天数展示（WN-05）', () => {
  it('负数是已过期，不显示负数、不取绝对值', () => {
    expect(remainingDaysText(-3)).toBe('已过期 3 天')
    expect(remainingDaysText(-1)).toBe('已过期 1 天')
    expect(remainingDaysText(-3)).not.toContain('-3')
  })

  it('到期当天单独提示，正数显示剩余天数', () => {
    expect(remainingDaysText(0)).toBe('今天到期')
    expect(remainingDaysText(5)).toBe('剩余 5 天')
    expect(remainingDaysText(null)).toBe('')
    expect(remainingDaysText('abc')).toBe('')
  })

  it('负数用危险色、3 天内用警告色', () => {
    expect(remainingDaysTagType(-1)).toBe('danger')
    expect(remainingDaysTagType(0)).toBe('warning')
    expect(remainingDaysTagType(3)).toBe('warning')
    expect(remainingDaysTagType(30)).toBe('info')
    expect(isExpired(-1)).toBe(true)
    expect(isExpired(0)).toBe(false)
  })
})

describe('预警计数（WN-01）', () => {
  it('warning_days、total_count 与分车辆类型计数缺省为 0', () => {
    expect(warningSummary(null)).toEqual({
      warning_days: DEFAULT_WARNING_DAYS,
      total_count: 0,
      car_count: 0,
      bike_count: 0,
    })
    expect(warningSummary({ warning_days: 30, total_count: 3, car_count: 2, bike_count: 1 })).toEqual({
      warning_days: 30,
      total_count: 3,
      car_count: 2,
      bike_count: 1,
    })
  })
})
