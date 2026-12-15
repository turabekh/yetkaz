import { describe, expect, it } from 'vitest'
import { createI18n } from 'vue-i18n'
import { elapsedParts, formatElapsed } from '../src/core/domain/elapsed'
import { messages } from '../src/core/i18n'

function translator(locale: 'uz' | 'ru' | 'en') {
  const i18n = createI18n({ legacy: false, locale, fallbackLocale: 'ru', messages })
  return (key: string, params: Record<string, unknown>) => i18n.global.t(key, params)
}

describe('elapsed time', () => {
  it('picks the two largest units and drops a zero remainder', () => {
    const cases: [number, string][] = [
      [0, '0 daq'],
      [12, '12 daq'],
      [59, '59 daq'],
      [60, '1 soat'],
      [200, '3 soat 20 daq'],
      [1439, '23 soat 59 daq'],
      [1440, '1 kun'],
      [1590, '1 kun 2 soat'],
      [1645, '1 kun 3 soat'],
      [4320, '3 kun']
    ]
    const t = translator('uz')
    for (const [minutes, text] of cases) expect(formatElapsed(t, minutes)).toBe(text)
  })

  it('renders the same shape in Russian and English', () => {
    expect(formatElapsed(translator('ru'), 12)).toBe('12 мин')
    expect(formatElapsed(translator('ru'), 200)).toBe('3 ч 20 мин')
    expect(formatElapsed(translator('ru'), 1645)).toBe('1 дн 3 ч')
    expect(formatElapsed(translator('en'), 12)).toBe('12 min')
    expect(formatElapsed(translator('en'), 200)).toBe('3 h 20 min')
    expect(formatElapsed(translator('en'), 1645)).toBe('1 d 3 h')
  })

  it('treats negative, fractional and broken input as whole non-negative minutes', () => {
    expect(elapsedParts(-5)).toEqual({ key: 'minutes', d: 0, h: 0, m: 0 })
    expect(elapsedParts(61.9)).toEqual({ key: 'hoursMinutes', d: 0, h: 1, m: 1 })
    expect(elapsedParts(Number.NaN)).toEqual({ key: 'minutes', d: 0, h: 0, m: 0 })
  })
})
