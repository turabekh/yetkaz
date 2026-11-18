import { describe, expect, it } from 'vitest'
import { defaultLocale, messages } from '../src/core/i18n'

function keysOf(value: object, prefix = ''): string[] {
  return Object.entries(value).flatMap(([key, child]) =>
    typeof child === 'object' && child !== null ? keysOf(child, `${prefix}${key}.`) : [`${prefix}${key}`]
  )
}

describe('i18n catalogues', () => {
  it('defaults to Uzbek', () => {
    expect(defaultLocale).toBe('uz')
  })

  it.each(['ru', 'en'] as const)('%s has the same keys as uz', (locale) => {
    expect(keysOf(messages[locale]).sort()).toEqual(keysOf(messages.uz).sort())
  })
})
