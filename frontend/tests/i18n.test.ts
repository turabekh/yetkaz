import { describe, expect, it } from 'vitest'
import { defaultLocale, locales, messages } from '../src/core/i18n'
import { keysOf, missingKeys } from '../src/core/i18n/keys'

function valuesOf(value: object): string[] {
  return Object.values(value).flatMap((child: unknown) =>
    typeof child === 'object' && child !== null ? valuesOf(child) : [String(child)]
  )
}

describe('i18n catalogues', () => {
  it('has a label for every unit the backend sends', () => {
    for (const locale of locales) {
      const units = (messages[locale] as { units: Record<string, string> }).units
      for (const unit of ['piece', 'kg', 'l', 'pack']) expect(units[unit], ` `).toBeTruthy()
    }
  })

  it('defaults to Uzbek', () => {
    expect(defaultLocale).toBe('uz')
  })

  it('writes the Uzbek oʻ and gʻ with U+02BB only', () => {
    const offenders = valuesOf(messages.uz).filter((text) => /[oOgG][‘’'`]/.test(text))
    expect(offenders).toEqual([])
    expect(messages.uz.money.unit).toBe('soʻm')
  })

  it.each(locales.flatMap((a) => locales.filter((b) => b !== a).map((b) => [a, b] as const)))(
    'every key in %s exists in %s',
    (reference, candidate) => {
      expect(missingKeys(messages[reference], messages[candidate])).toEqual([])
    }
  )
})

describe('missingKeys', () => {
  const complete = { a: 'A', group: { b: 'B', deep: { c: 'C' } } }

  it('reports nothing for matching catalogues', () => {
    expect(missingKeys(complete, { a: 'x', group: { b: 'y', deep: { c: 'z' } } })).toEqual([])
  })

  it('reports a key missing from the other catalogue by its dotted path', () => {
    const broken = { a: 'x', group: { b: 'y', deep: {} } }
    expect(missingKeys(complete, broken)).toEqual(['group.deep.c'])
  })

  it('reports a whole missing group key by key', () => {
    expect(missingKeys(complete, { a: 'x' })).toEqual(['group.b', 'group.deep.c'])
  })

  it('treats a group where a message was expected as missing', () => {
    expect(missingKeys({ a: 'A' }, { a: { b: 'B' } })).toEqual(['a'])
  })

  it('lists keys as dotted paths', () => {
    expect(keysOf(complete)).toEqual(['a', 'group.b', 'group.deep.c'])
  })
})
