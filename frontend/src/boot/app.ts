import { defineBoot } from '#q-app'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { defaultLocale, fallbackLocale, messages } from '../core/i18n'
import { useFlagsStore } from '../core/stores/flags'
import { loadTelegramScript } from '../core/telegram'

export default defineBoot(async ({ app }) => {
  const pinia = createPinia()
  app.use(pinia)
  app.use(createI18n({ legacy: false, locale: defaultLocale, fallbackLocale, messages }))
  void useFlagsStore(pinia).load()
  if (typeof document !== 'undefined' && typeof window !== 'undefined') await loadTelegramScript(document, window.location)
})
