import { describe, expect, it } from 'vitest'
import { formatMoney, formatMoneyAmount } from '../src/core/domain/money'
import { messages } from '../src/core/i18n'

describe('formatMoney', () => {
  it.each([
    [0, '0'],
    [7, '7'],
    [999, '999'],
    [1000, '1 000'],
    [12000, '12 000'],
    [1250000, '1 250 000'],
    [-45000, '-45 000'],
    [9007199254740993n, '9 007 199 254 740 993']
  ] as const)('%s groups as %s', (amount, expected) => {
    expect(formatMoneyAmount(amount)).toBe(expected)
  })

  it.each([12000.9, Number.NaN, Number.POSITIVE_INFINITY, 2 ** 53])('refuses %s because money is whole soʻm', (amount) => {
    expect(() => formatMoneyAmount(amount)).toThrow()
  })

  it('uses a regular space between groups', () => {
    expect(formatMoneyAmount(1234567)).not.toMatch(/[\u00a0\u202f]/)
  })

  it('adds the unit from the catalogue', () => {
    expect(formatMoney(12000, messages.uz.money.unit)).toBe('12 000 soʻm')
    expect(formatMoney(12000, messages.ru.money.unit)).toBe('12 000 сум')
  })
})
