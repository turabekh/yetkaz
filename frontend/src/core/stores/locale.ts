import { defineStore } from 'pinia'
import type { Locale } from '../i18n'
import { browserStorage, type KeyValueStorage } from '../storage'

export type Surface = 'customer' | 'staff' | 'admin'

export const surfaceLocales: Record<Surface, { default: Locale; choices: readonly Locale[] }> = {
  customer: { default: 'uz', choices: ['uz', 'ru'] },
  staff: { default: 'uz', choices: ['uz', 'ru'] },
  admin: { default: 'en', choices: ['uz', 'ru', 'en'] }
}

export function localeStorageKey(surface: Surface): string {
  return `yetkaz.locale.${surface}`
}

function isChoice(surface: Surface, value: string | null): value is Locale {
  return value !== null && (surfaceLocales[surface].choices as readonly string[]).includes(value)
}

export const useLocaleStore = defineStore('locale', {
  state: () => ({
    surface: 'customer' as Surface,
    locale: surfaceLocales.customer.default as Locale
  }),
  getters: {
    choices: (state): readonly Locale[] => surfaceLocales[state.surface].choices
  },
  actions: {
    enter(surface: Surface, storage: KeyValueStorage = browserStorage()) {
      const stored = storage.read(localeStorageKey(surface))
      this.surface = surface
      this.locale = isChoice(surface, stored) ? stored : surfaceLocales[surface].default
    },
    choose(locale: Locale, storage: KeyValueStorage = browserStorage()) {
      if (!isChoice(this.surface, locale)) return
      this.locale = locale
      storage.write(localeStorageKey(this.surface), locale)
    }
  }
})
