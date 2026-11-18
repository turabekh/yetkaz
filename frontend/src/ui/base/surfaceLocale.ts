import { watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useLocaleStore, type Surface } from '../../core/stores/locale'

export function useSurfaceLocale(surface: Surface) {
  const store = useLocaleStore()
  const { locale } = useI18n({ useScope: 'global' })
  store.enter(surface)
  watch(
    () => store.locale,
    (value) => {
      locale.value = value
      if (typeof document !== 'undefined') document.documentElement.lang = value
    },
    { immediate: true }
  )
  return store
}
