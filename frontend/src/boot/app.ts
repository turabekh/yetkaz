import { defineBoot } from '#q-app'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { defaultLocale, fallbackLocale, messages } from '../core/i18n'
import { outlinedIcon } from '../core/icons'
import { watch } from 'vue'
import { useBrandStore } from '../core/stores/brand'
import { applyBrandToDocument } from './brandDom'
import { useFlagsStore } from '../core/stores/flags'
import { useInstallStore } from '../core/stores/install'
import { loadTelegramScript } from '../core/telegram'
import { takeOverNavigation } from '../core/pwa/appUpdate'

export default defineBoot(async ({ app, router }) => {
  const quasar = app.config.globalProperties.$q as { iconMapFn?: typeof outlinedIcon } | undefined
  if (quasar) quasar.iconMapFn = outlinedIcon
  const pinia = createPinia()
  app.use(pinia)
  app.use(createI18n({ legacy: false, locale: defaultLocale, fallbackLocale, messages }))
  void useFlagsStore(pinia).load()
  const brand = useBrandStore(pinia)
  const platformArea = typeof window !== 'undefined' && /^\/platform(\/|$)/.test(window.location.pathname)
  if (typeof document !== 'undefined' && !platformArea) {
    watch(
      () => brand.brand,
      (value) => {
        if (value) applyBrandToDocument(document, value)
      }
    )
    brand.restore()
    void brand.load()
  }
  if (typeof window !== 'undefined') useInstallStore(pinia).listen(window)
  if (typeof window !== 'undefined') router.beforeEach((to) => !takeOverNavigation(router.resolve(to).href, window.location))
  if (typeof document !== 'undefined' && typeof window !== 'undefined') await loadTelegramScript(document, window.location)
})
