import { describe, expect, it } from 'vitest'
import type { SettingType } from '../src/core/api/types'
import { makeSetting } from './settingFactory'
import { draftOf, groupSettings, isDirty, matchesSearch, parseDraft } from '../src/core/domain/settings'
import { visibleNav } from '../src/core/domain/adminNav'


describe('settings value parsing', () => {
  const cases: [SettingType, string, ReturnType<typeof parseDraft>][] = [
    ['int', '42', { ok: true, value: 42 }],
    ['int', ' -7 ', { ok: true, value: -7 }],
    ['int', '4.5', { ok: false, reason: 'invalid_type' }],
    ['int', '', { ok: false, reason: 'invalid_type' }],
    ['int', '12abc', { ok: false, reason: 'invalid_type' }],
    ['int', '99999999999999999999', { ok: false, reason: 'out_of_range' }],
    ['int', '9007199254740991', { ok: true, value: 9007199254740991 }],
    ['decimal', '0.70', { ok: true, value: '0.70' }],
    ['decimal', '0,75', { ok: true, value: '0.75' }],
    ['decimal', '3', { ok: true, value: '3' }],
    ['decimal', 'x', { ok: false, reason: 'invalid_type' }],
    ['bool', 'true', { ok: true, value: true }],
    ['bool', 'false', { ok: true, value: false }],
    ['bool', 'yes', { ok: false, reason: 'invalid_type' }],
    ['str', ' Yetkaz ', { ok: true, value: ' Yetkaz ' }],
    ['enum', 'Asia/Tashkent', { ok: true, value: 'Asia/Tashkent' }],
    ['text', 'line\nline', { ok: true, value: 'line\nline' }],
    ['json', '{"a": [1, 2]}', { ok: true, value: { a: [1, 2] } }],
    ['json', '{a:', { ok: false, reason: 'invalid_json' }]
  ]

  it.each(cases)('parses %s %j', (type, draft, expected) => {
    expect(parseDraft(type, draft)).toEqual(expected)
  })

  const drafts: [SettingType, unknown, string][] = [
    ['int', 5, '5'],
    ['decimal', '0.70', '0.70'],
    ['bool', true, 'true'],
    ['str', 'Yetkaz', 'Yetkaz'],
    ['json', { a: 1 }, '{\n  "a": 1\n}'],
    ['str', null, '']
  ]

  it.each(drafts)('serialises %s %j to a draft', (type, value, expected) => {
    expect(draftOf(type, value)).toBe(expected)
  })

  it('round-trips every type through draft and parse', () => {
    const values: [SettingType, unknown][] = [['int', 9], ['decimal', '1.5'], ['bool', false], ['json', [1, { b: null }]]]
    for (const [type, value] of values) expect(parseDraft(type, draftOf(type, value))).toEqual({ ok: true, value })
  })

  it('is dirty only when the parsed draft differs from the value', () => {
    const setting = makeSetting({ value: 10 })
    expect(isDirty(setting, '10')).toBe(false)
    expect(isDirty(setting, ' 10 ')).toBe(false)
    expect(isDirty(setting, '11')).toBe(true)
  })
})

describe('settings search and grouping', () => {
  it('matches key, label and description ignoring case and apostrophes', () => {
    const setting = makeSetting({ description: 'Eng kichik buyurtma toʻlovi' })
    expect(matchesSearch(setting, 'MIN_TOTAL')).toBe(true)
    expect(matchesSearch(setting, 'minimum')).toBe(true)
    expect(matchesSearch(setting, "to'lovi")).toBe(true)
    expect(matchesSearch(setting, 'courier')).toBe(false)
    expect(matchesSearch(setting, '  ')).toBe(true)
  })

  it('orders groups as the skill lists them', () => {
    const items = [
      makeSetting({ key: 'auth.a', group: 'auth' }),
      makeSetting({ key: 'store.a', group: 'store' }),
      makeSetting({ key: 'system.a', group: 'system' }),
      makeSetting({ key: 'orders.a', group: 'orders' }),
      makeSetting({ key: 'store.b', group: 'store' })
    ]
    const sections = groupSettings(items)
    expect(sections.map((s) => s.group)).toEqual(['store', 'orders', 'auth', 'system'])
    expect(sections[0]?.items.map((s) => s.key)).toEqual(['store.a', 'store.b'])
  })

  it('shows the settings nav entry to owner and admin only', () => {
    expect(visibleNav(['admin']).map((i) => i.to)).toContain('/admin/settings')
    expect(visibleNav(['owner']).map((i) => i.to)).toContain('/admin/settings')
    expect(visibleNav(['operator']).map((i) => i.to)).not.toContain('/admin/settings')
  })
})
