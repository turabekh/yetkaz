import { defineBoot } from '#q-app'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { defaultLocale, fallbackLocale, messages } from '../core/i18n'

export default defineBoot(({ app }) => {
  app.use(createPinia())
  app.use(createI18n({ legacy: false, locale: defaultLocale, fallbackLocale, messages }))
})
