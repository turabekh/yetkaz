import { describe, expect, it } from 'vitest'
import { defaultLocale, messages } from '../src/core/i18n'

function keysOf(value: object, prefix = ''): string[] {
  return Object.entries(value).flatMap(([key, child]) =>
    typeof child === 'object' && child !== null ? keysOf(child, `${prefix}${key}.`) : [`${prefix}${key}`]
  )
}

function valuesOf(value: object): string[] {
  return Object.values(value).flatMap((child: unknown) =>
    typeof child === 'object' && child !== null ? valuesOf(child) : [String(child)]
  )
}

describe('i18n catalogues', () => {
  it('defaults to Uzbek', () => {
    expect(defaultLocale).toBe('uz')
  })

  it('writes the Uzbek oʻ and gʻ with U+02BB only', () => {
    const offenders = valuesOf(messages.uz).filter((text) => /[oOgG][‘’'`]/.test(text))
    expect(offenders).toEqual([])
    expect(messages.uz.money.unit).toBe('soʻm')
  })

  it.each(['ru', 'en'] as const)('%s has the same keys as uz', (locale) => {
    expect(keysOf(messages[locale]).sort()).toEqual(keysOf(messages.uz).sort())
  })
})
