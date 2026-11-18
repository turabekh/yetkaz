import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { localeStorageKey, useLocaleStore } from '../src/core/stores/locale'
import { browserStorage, type KeyValueStorage } from '../src/core/storage'

function memoryStorage(): KeyValueStorage & { data: Map<string, string> } {
  const data = new Map<string, string>()
  return { data, read: (key) => data.get(key) ?? null, write: (key, value) => void data.set(key, value) }
}

describe('locale store', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => vi.unstubAllGlobals())

  it.each([
    ['customer', 'uz', ['uz', 'ru']],
    ['staff', 'uz', ['uz', 'ru']],
    ['admin', 'en', ['uz', 'ru', 'en']]
  ] as const)('%s defaults to %s with choices %j', (surface, locale, choices) => {
    const store = useLocaleStore()
    store.enter(surface, memoryStorage())
    expect(store.locale).toBe(locale)
    expect(store.choices).toEqual(choices)
  })

  it('remembers the choice per surface across a fresh store', () => {
    const storage = memoryStorage()
    const first = useLocaleStore()
    first.enter('customer', storage)
    first.choose('ru', storage)

    setActivePinia(createPinia())
    const second = useLocaleStore()
    second.enter('customer', storage)
    expect(second.locale).toBe('ru')

    second.enter('admin', storage)
    expect(second.locale).toBe('en')
    expect(storage.data.get(localeStorageKey('customer'))).toBe('ru')
  })

  it('ignores a choice the surface does not offer', () => {
    const storage = memoryStorage()
    const store = useLocaleStore()
    store.enter('customer', storage)
    store.choose('en', storage)
    expect(store.locale).toBe('uz')
    expect(storage.data.size).toBe(0)
  })

  it('ignores a stored value the surface does not offer', () => {
    const storage = memoryStorage()
    storage.write(localeStorageKey('staff'), 'en')
    const store = useLocaleStore()
    store.enter('staff', storage)
    expect(store.locale).toBe('uz')
  })

  it('keeps working when browser storage throws', () => {
    const throwing = {
      getItem: () => {
        throw new Error('denied')
      },
      setItem: () => {
        throw new Error('quota')
      }
    }
    vi.stubGlobal('localStorage', throwing)
    const store = useLocaleStore()

    expect(() => store.enter('admin', browserStorage())).not.toThrow()
    expect(store.locale).toBe('en')
    expect(() => store.choose('ru', browserStorage())).not.toThrow()
    expect(store.locale).toBe('ru')
  })

  it('keeps working when browser storage is missing', () => {
    vi.stubGlobal('localStorage', undefined)
    expect(browserStorage().read('x')).toBeNull()
    expect(() => browserStorage().write('x', 'y')).not.toThrow()
  })
})
